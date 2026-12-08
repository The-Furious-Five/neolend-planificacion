"""Consistencia entre el modelo de lectura y el bus: quien ve un estado por la API ya encuentra sus eventos
publicados (evita carreras en las E2E), la proyección es monótona y se pone al día al arrancar."""
import sqlite3
from dataclasses import replace

import pytest

from fabricas import ALIAS, cuerpo_solicitud
from neolend_common.bus import BusEnMemoria
from solicitudes import dominio as d
from solicitudes import proyecciones
from solicitudes.db import inicializar
from solicitudes.event_store import a_evento_dominio


class BusQueMiraLaLectura(BusEnMemoria):
    """Al publicar cada evento anota qué estado mostraba en ese instante el modelo de lectura."""

    def __init__(self):
        super().__init__()
        self.db = None
        self.estado_visible = {}

    def publicar(self, evento):
        fila = self.db.consultar_uno("SELECT estado FROM rm_solicitudes WHERE solicitud_id = ?", (evento["agregado_id"],))
        self.estado_visible[evento["tipo"]] = fila["estado"] if fila else None
        return super().publicar(evento)


def test_los_eventos_se_publican_antes_de_que_la_api_muestre_el_estado(config, nuevo_cliente):
    bus = BusQueMiraLaLectura()
    c = nuevo_cliente(config, bus_=bus)
    bus.db = c.app.state.db
    s = c.post("/v1/solicitudes", json=cuerpo_solicitud("ANA")).json()
    assert s["estado"] == "APROBADA"
    assert bus.estado_visible == {"SolicitudRecibida": None, "DecisionCreditoTomada": "EN_EVALUACION",
                                  "CreditoAprobado": "EN_EVALUACION"}


@pytest.mark.parametrize("alias", ALIAS)
def test_vista_pura_igual_a_la_lectura(cliente, alias):
    s = cliente.post("/v1/solicitudes", json=cuerpo_solicitud(alias)).json()
    estado = cliente.app.state.store.cargar(s["solicitud_id"])
    assert proyecciones.vista_solicitud(estado) == cliente.get(f"/v1/solicitudes/{s['solicitud_id']}").json()


def test_proyeccion_monotona(cliente):
    sid = cliente.post("/v1/solicitudes", json=cuerpo_solicitud("CARLA")).json()["solicitud_id"]
    store, db = cliente.app.state.store, cliente.app.state.db
    nuevo = store.cargar(sid)
    viejo = d.reconstruir(a_evento_dominio(f) for f in store.eventos_de(sid) if f["version"] <= 2)
    with db.transaccion() as con:
        proyecciones.proyectar(con, viejo)  # llega tarde una proyección vieja
    assert cliente.get(f"/v1/solicitudes/{sid}").json()["version"] == nuevo.version
    assert cliente.get(f"/v1/solicitudes/{sid}").json()["estado"] == "EN_REVISION"


def test_puesta_al_dia_al_arrancar(config, nuevo_cliente):
    c1 = nuevo_cliente(config)
    sid = c1.post("/v1/solicitudes", json=cuerpo_solicitud("ANA")).json()["solicitud_id"]
    c1.app.state.db.con.execute("DELETE FROM rm_solicitudes")  # simula una caída antes de proyectar
    c2 = nuevo_cliente(replace(config))
    assert c2.get(f"/v1/solicitudes/{sid}").json()["estado"] == "APROBADA"


def test_migracion_de_columnas_en_una_base_anterior(tmp_path):
    ruta = str(tmp_path / "vieja.db")
    con = sqlite3.connect(ruta)
    con.executescript("""
      CREATE TABLE rm_solicitudes (solicitud_id TEXT PRIMARY KEY, documento_numero TEXT, nombre_completo TEXT, monto_usd REAL,
        plazo_meses INTEGER, estado TEXT, decision TEXT, tipo_decision TEXT, motivos TEXT, puntaje INTEGER, banda TEXT,
        tasa_mensual REAL, cuota_mensual REAL, credito_id TEXT, recibida_en TEXT, decidida_en TEXT,
        segundos_hasta_decision REAL, version INTEGER);
      CREATE TABLE rm_revisiones (solicitud_id TEXT PRIMARY KEY, estado TEXT, prioridad INTEGER, motivos TEXT, evidencia TEXT,
        analista_id TEXT, creada_en TEXT, resuelta_en TEXT);""")
    con.close()
    db = inicializar(ruta)
    columnas = {t: {f[1] for f in db.con.execute(f"PRAGMA table_info({t})")} for t in ("rm_solicitudes", "rm_revisiones")}
    assert "comercio_id" in columnas["rm_solicitudes"] and {"vence_sla_en", "version"} <= columnas["rm_revisiones"]
    db.cerrar()


def test_sin_publicacion_inmediata_la_proyeccion_es_atomica(config, nuevo_cliente):
    bus = BusEnMemoria()
    c = nuevo_cliente(replace(config, publicar_inmediato=False), bus_=bus)
    s = c.post("/v1/solicitudes", json=cuerpo_solicitud("ANA")).json()
    assert s["estado"] == "APROBADA" and bus.eventos == []
