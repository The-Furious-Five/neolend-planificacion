"""T4: blue/green del modelo (registro_modelos.py + /v1/modelos, /desplegar, /activar, /rollback + ModeloActivado)."""
import json
import shutil
import threading
import uuid

import pytest
from fastapi.testclient import TestClient

from neolend_common.eventos import validar_evento
from scoring.main import create_app
from scoring.modelo_referencia import DIR_MODELOS


def _evaluar(cliente, doc="10000001"):
    return cliente.post("/v1/evaluaciones", json={"solicitud_id": f"SOL-{uuid.uuid4().hex[:12]}", "documento_numero": doc,
                                                   "monto_usd": 300, "plazo_meses": 6})


def test_estado_inicial_blue_v1(cliente):
    m = cliente.get("/v1/modelos").json()
    assert m["activo"] == "BLUE"
    assert m["ranuras"]["BLUE"]["version"] == "v1" and len(m["ranuras"]["BLUE"]["hash_sha256"]) == 64
    assert m["ranuras"]["GREEN"] is None


def test_desplegar_activar_y_rollback(cliente, bus):
    r = cliente.post("/v1/modelos/desplegar", json={"version": "v2"})
    assert r.status_code == 200, r.text
    assert r.json()["ranuras"]["GREEN"]["version"] == "v2"
    assert r.json()["activo"] == "BLUE"                     # desplegar no activa
    assert _evaluar(cliente).json()["modelo"]["version"] == "v1"

    r = cliente.post("/v1/modelos/activar", json={"color": "GREEN", "activado_por": "nicole", "motivo": "prueba"})
    assert r.status_code == 200 and r.json()["activo"] == "GREEN"
    e = _evaluar(cliente).json()
    assert e["modelo"]["version"] == "v2" and e["modelo"]["color"] == "GREEN"

    ev = bus.de_tipo("ModeloActivado")[-1]
    validar_evento(ev)
    assert ev["datos"]["modelo_version"] == "v2" and ev["datos"]["version_anterior"] == "v1"
    assert ev["datos"]["activado_por"] == "nicole" and ev["correlacion_id"] == "MODELO-v2"

    r = cliente.post("/v1/modelos/rollback")
    assert r.status_code == 200 and r.json()["activo"] == "BLUE"
    ev = bus.de_tipo("ModeloActivado")[-1]
    assert ev["datos"]["motivo"] == "ROLLBACK" and ev["datos"]["modelo_version"] == "v1"
    assert _evaluar(cliente).json()["modelo"]["version"] == "v1"


def test_redesplegar_recarga_la_ranura_inactiva(cliente):
    cliente.post("/v1/modelos/desplegar", json={"version": "v2"})
    antes = cliente.get("/v1/modelos").json()["ranuras"]["GREEN"]["cargado_en"]
    r = cliente.post("/v1/modelos/desplegar", json={"version": "v2"})
    assert r.status_code == 200 and r.json()["ranuras"]["GREEN"]["cargado_en"] >= antes


def test_activar_ranura_vacia_409(cliente):
    r = cliente.post("/v1/modelos/activar", json={"color": "GREEN", "activado_por": "x", "motivo": "y"})
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "RANURA_VACIA"
    r = cliente.post("/v1/modelos/rollback")
    assert r.status_code == 409


def test_activar_color_invalido_422(cliente):
    r = cliente.post("/v1/modelos/activar", json={"color": "ROJO", "activado_por": "x", "motivo": "y"})
    assert r.status_code == 422


def test_version_inexistente_404(cliente):
    r = cliente.post("/v1/modelos/desplegar", json={"version": "v99"})
    assert r.status_code == 404 and r.json()["error"]["codigo"] == "MODELO_NO_ENCONTRADO"


@pytest.fixture
def cliente_modelos_propios(tmp_path, config, bus):
    d = tmp_path / "modelos"
    shutil.copytree(DIR_MODELOS, d)
    roto = json.loads((d / "modelo_v2.json").read_text())
    roto["version"] = "v8"
    del roto["pesos"]["cursos_educacion"]
    (d / "modelo_v8.json").write_text(json.dumps(roto))
    config.dir_modelos = str(d)
    with TestClient(create_app(config, bus=bus)) as c:
        yield c


def test_smoke_test_fallido_422_y_ranura_intacta(cliente_modelos_propios):
    c = cliente_modelos_propios
    assert c.post("/v1/modelos/desplegar", json={"version": "v2"}).status_code == 200
    r = c.post("/v1/modelos/desplegar", json={"version": "v8"})
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "SMOKE_TEST_FALLIDO"
    assert c.get("/v1/modelos").json()["ranuras"]["GREEN"]["version"] == "v2"


def test_20_evaluaciones_concurrentes_durante_el_cambio_sin_errores(cliente):
    assert cliente.post("/v1/modelos/desplegar", json={"version": "v2"}).status_code == 200
    errores, versiones = [], []
    barrera = threading.Barrier(21)

    def una():
        barrera.wait()
        r = _evaluar(cliente)
        if r.status_code != 200:
            errores.append(r.status_code)
        else:
            m = r.json()["modelo"]
            versiones.append((m["color"], m["version"]))

    hilos = [threading.Thread(target=una) for _ in range(20)]
    [h.start() for h in hilos]
    barrera.wait()
    a = cliente.post("/v1/modelos/activar", json={"color": "GREEN", "activado_por": "prueba", "motivo": "concurrencia"})
    [h.join() for h in hilos]
    assert a.status_code == 200
    assert errores == [] and len(versiones) == 20
    assert all(v in {("BLUE", "v1"), ("GREEN", "v2")} for v in versiones)   # cada una con el modelo que tomó
    assert cliente.get("/v1/modelos").json()["activo"] == "GREEN"
