import json
import sqlite3
import uuid
from copy import deepcopy

import pytest

from neolend_common.contratos import validar
from neolend_common.cripto import verificar_firma
from neolend_common.eventos import ejemplo, validar_evento

ORDEN = ["SolicitudRecibida", "FraudeEvaluado", "ScoreCalculado", "DecisionCreditoTomada", "CreditoAprobado"]


def enviar_ejemplos(cliente, tipos=ORDEN, prefijo_evento=None):
    enviados = []
    for i, tipo in enumerate(tipos):
        evento = ejemplo(tipo)
        if prefijo_evento:
            evento["evento_id"] = f"{prefijo_evento}-{i}"
        r = cliente.post("/v1/eventos/entrantes", json=evento)
        assert r.status_code == 200, r.text
        enviados.append(evento)
    return enviados


def claves(cliente):
    return {c["clave_id"]: c["clave_publica_b64"] for c in cliente.get("/v1/claves-publicas").json()["claves"]}


def test_salud(cliente):
    r = cliente.get("/salud")
    assert r.status_code == 200
    assert r.json() == {"servicio": "auditoria", "estado": "ok", "region": "region-a"}


def test_traza_completa_contrato_y_firma_paquete(cliente):
    enviar_ejemplos(cliente)
    r = cliente.get("/v1/trazas/SOL-0a1b2c3d4e5f")
    assert r.status_code == 200, r.text
    traza = r.json()
    validar("auditoria.traza.respuesta", traza)
    assert len(traza["registros"]) == 5
    assert [x["tipo"] for x in traza["registros"]] == ORDEN
    d = traza["dictamen"]
    assert len(d["pesos_modelo"]) == 11 and len(d["variables_entrada"]) == 11
    assert d["firma_scoring_valida"] is True
    assert d["modelo_version"] == "v1"
    assert d["decision_final"] == "APROBADA"
    assert d["tipo_decision"] == "AUTOMATICA"
    assert d["analista_id"] is None
    assert d["explicacion_shap"] and len(d["explicacion_shap"]) == 11
    assert traza["cadena_valida"] is True
    paquete = {k: v for k, v in traza.items() if k != "firma_paquete"}
    clave = claves(cliente)[traza["firma_paquete"]["clave_id"]]
    assert verificar_firma(clave, paquete, traza["firma_paquete"]) is True


def test_traza_inexistente_404(cliente):
    r = cliente.get("/v1/trazas/SOL-000000000000")
    assert r.status_code == 404
    assert r.json()["error"]["codigo"] == "TRAZA_NO_ENCONTRADA"


def test_consumo_idempotente_mismo_evento_dos_veces(cliente):
    evento = ejemplo("SolicitudRecibida")
    assert cliente.post("/v1/eventos/entrantes", json=evento).json()["estado"] == "REGISTRADO"
    r = cliente.post("/v1/eventos/entrantes", json=evento)
    assert r.status_code == 200 and r.json()["estado"] == "DUPLICADO"
    assert cliente.get("/v1/verificacion/cadena").json()["registros"] == 1


def test_libro_es_append_only(cliente):
    enviar_ejemplos(cliente, ["SolicitudRecibida"])
    con = cliente.app.state.db
    with pytest.raises(sqlite3.DatabaseError):
        con.execute("UPDATE registros SET hash_evento = 'x'")
    with pytest.raises(sqlite3.DatabaseError):
        con.execute("DELETE FROM registros")
    con.rollback()


def test_evento_invalido_devuelve_error_400(cliente):
    r = cliente.post("/v1/eventos/entrantes", json={"evento_id": "x", "tipo": "SolicitudRecibida", "datos": {}})
    assert r.status_code == 400
    assert r.json()["error"]["codigo"] == "CONTRATO_INVALIDO"


def test_verificacion_de_cadena_valida(cliente):
    enviar_ejemplos(cliente)
    r = cliente.get("/v1/verificacion/cadena").json()
    assert r == {"valida": True, "registros": 5, "primer_error": None}


def test_firma_scoring_invalida_queda_registrada(cliente):
    evento = ejemplo("ScoreCalculado")
    evento["datos"]["puntaje"] = 850  # se altera después de firmar
    validar_evento(evento)  # el contrato sigue siendo válido
    cliente.post("/v1/eventos/entrantes", json=evento)
    traza = cliente.get("/v1/trazas/SOL-0a1b2c3d4e5f").json()
    assert traza["dictamen"]["firma_scoring_valida"] is False
    assert any(r["verificacion_origen"] == "FIRMA_SCORING_INVALIDA" for r in traza["registros"])


def test_dictamen_usa_la_ultima_decision_manual(cliente):
    enviar_ejemplos(cliente, ["ScoreCalculado", "DecisionCreditoTomada"])
    manual = ejemplo("DecisionCreditoTomada")
    manual["evento_id"] = str(uuid.uuid4())
    manual["datos"]["decision"] = "RECHAZADA"
    manual["datos"]["tipo"] = "MANUAL"
    manual["datos"]["analista_id"] = "beto.risk"
    manual["datos"]["motivos"] = ["DECISION_ANALISTA"]
    cliente.post("/v1/eventos/entrantes", json=manual)
    d = cliente.get("/v1/trazas/SOL-0a1b2c3d4e5f").json()["dictamen"]
    assert d["decision_final"] == "RECHAZADA"
    assert d["tipo_decision"] == "MANUAL"
    assert d["analista_id"] == "beto.risk"


def _evento_solicitud(correlacion, genero, decision):
    sol = deepcopy(ejemplo("SolicitudRecibida"))
    sol["evento_id"] = str(uuid.uuid4())
    sol["correlacion_id"] = correlacion
    sol["agregado_id"] = correlacion
    sol["datos"]["solicitud_id"] = correlacion
    sol["datos"]["solicitante"]["segmento"] = {"genero": genero, "rango_edad": "26-35", "zona": "URBANA"}
    dec = deepcopy(ejemplo("DecisionCreditoTomada"))
    dec["evento_id"] = str(uuid.uuid4())
    dec["correlacion_id"] = correlacion
    dec["agregado_id"] = correlacion
    dec["datos"]["solicitud_id"] = correlacion
    dec["datos"]["decision"] = decision
    return sol, dec
