"""A2: durante el canary, si la ranura nueva tiene > 5 % de errores o su PD media se desvía > 0,15 de la activa
(últimas 50) -> rollback automático: canary 0 y ModeloActivado con motivo ROLLBACK_AUTOMATICO."""
import json
import shutil

import pytest
from fastapi.testclient import TestClient

from neolend_common.eventos import validar_evento
from scoring.main import create_app
from scoring.modelo_referencia import DIR_MODELOS


@pytest.fixture
def cliente_malo(tmp_path, config, bus):
    d = tmp_path / "modelos"
    shutil.copytree(DIR_MODELOS, d)
    malo = json.loads((d / "modelo_v2.json").read_text())
    malo["version"] = "v9"
    malo["intercepto"] = 9          # modelo "malo": PD ~ 1 para todos
    (d / "modelo_v9.json").write_text(json.dumps(malo))
    roto = json.loads((d / "modelo_v2.json").read_text())
    roto["version"] = "v7"
    (d / "modelo_v7.json").write_text(json.dumps(roto))
    config.dir_modelos = str(d)
    with TestClient(create_app(config, bus=bus)) as c:
        yield c


def _evaluar(c, i, doc="10000001"):
    r = c.post("/v1/evaluaciones", json={"solicitud_id": f"SOL-{i:012x}", "documento_numero": doc, "monto_usd": 300, "plazo_meses": 6})
    assert r.status_code == 200, r.text      # nunca un error para el cliente
    return r.json()


def test_modelo_malo_provoca_rollback_automatico(cliente_malo, bus):
    c = cliente_malo
    assert c.post("/v1/modelos/desplegar", json={"version": "v9"}).status_code == 200   # pasa el smoke test
    assert c.post("/v1/modelos/canary", json={"porcentaje": 50}).json()["canary_porcentaje"] == 50
    for i in range(60):
        _evaluar(c, i)
    m = c.get("/v1/modelos").json()
    assert m["canary_porcentaje"] == 0 and m["activo"] == "BLUE"
    assert m["ultimo_rollback_automatico"]["motivo_detalle"].startswith("PD media")
    ev = [e for e in bus.de_tipo("ModeloActivado") if e["datos"]["motivo"] == "ROLLBACK_AUTOMATICO"]
    assert len(ev) == 1
    validar_evento(ev[0])
    assert ev[0]["datos"]["modelo_version"] == "v1" and ev[0]["datos"]["version_anterior"] == "v9"
    assert ev[0]["datos"]["color"] == "BLUE"
    # después del rollback todo va a BLUE
    assert all(_evaluar(c, 1000 + i)["modelo"]["color"] == "BLUE" for i in range(20))


def test_modelo_bueno_no_hace_rollback(cliente_malo, bus):
    c = cliente_malo
    c.post("/v1/modelos/desplegar", json={"version": "v2"})
    c.post("/v1/modelos/canary", json={"porcentaje": 50})
    for i in range(60):
        _evaluar(c, i)
    assert c.get("/v1/modelos").json()["canary_porcentaje"] == 50
    assert not [e for e in bus.de_tipo("ModeloActivado") if e["datos"]["motivo"] == "ROLLBACK_AUTOMATICO"]


def test_errores_del_canary_provocan_rollback(cliente_malo, bus):
    c = cliente_malo
    c.post("/v1/modelos/desplegar", json={"version": "v7"})
    c.post("/v1/modelos/canary", json={"porcentaje": 50})
    # el modelo se rompe en caliente (p. ej., archivo corrupto): puntuar lanza excepción
    svc = c.app.state.servicio
    del svc.registro.ranuras["GREEN"]["pesos"]["billetera_recargas"]
    for i in range(60):
        e = _evaluar(c, i)
        assert e["modelo"]["color"] == "BLUE"   # el cliente nunca ve el error: se usa el activo
    m = c.get("/v1/modelos").json()
    assert m["canary_porcentaje"] == 0
    assert m["ultimo_rollback_automatico"]["motivo_detalle"].startswith("errores")
    assert c.get("/v1/modelos/comparacion").json()["colores"]["GREEN"]["errores"] >= 1
