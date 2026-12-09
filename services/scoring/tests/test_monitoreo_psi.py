"""A4: PSI de la distribución de puntajes (10 cubetas de 300 a 850) entre la referencia (500 sintéticos)
y las últimas N evaluaciones; alerta si PSI > 0,25."""
import uuid

from fastapi.testclient import TestClient

from neolend_common.personas import perfil_externo
from scoring.main import create_app
from scoring.monitoreo import cubeta_puntaje, distribucion, psi
from scoring.sesgo import DOCS_SINTETICOS


def test_cubetas_extremos():
    assert cubeta_puntaje(300) == 0 and cubeta_puntaje(354) == 0 and cubeta_puntaje(355) == 1
    assert cubeta_puntaje(849) == 9 and cubeta_puntaje(850) == 9
    assert abs(sum(distribucion([300, 500, 850])) - 1.0) < 1e-9


def test_psi_misma_muestra_es_cero():
    muestra = [300 + (i * 7) % 551 for i in range(500)]
    assert psi(muestra, muestra) == 0.0
    assert psi(muestra, list(reversed(muestra))) == 0.0


def test_psi_muestra_sesgada_supera_umbral():
    ref = [300 + (i * 7) % 551 for i in range(500)]
    sesgada = [320 + i % 30 for i in range(200)]       # todo en las cubetas bajas
    assert psi(ref, sesgada) > 0.25


def _evaluar(cliente, doc, monto=300, plazo=6):
    r = cliente.post("/v1/evaluaciones", json={"solicitud_id": f"SOL-{uuid.uuid4().hex[:12]}", "documento_numero": doc,
                                               "monto_usd": monto, "plazo_meses": plazo})
    assert r.status_code == 200
    return r.json()


def test_endpoint_sin_evaluaciones(cliente):
    r = cliente.get("/v1/monitoreo/psi").json()
    assert r["psi"] is None and r["alerta"] is False and r["referencia"] == 500 and r["muestras"] == 0


def test_endpoint_misma_poblacion_psi_cero(config, bus):
    # 500 documentos distintos: sin subir el límite, el rate limiter del buró (9/s) haría tardar ~55 s la prueba
    config.buro_tokens_por_s = 10000
    with TestClient(create_app(config, bus=bus)) as cliente:
        for doc in DOCS_SINTETICOS:
            sol = perfil_externo(doc)["solicitud_demo"]
            _evaluar(cliente, doc, sol["monto_usd"], sol["plazo_meses"])
        r = cliente.get("/v1/monitoreo/psi", params={"n": 500}).json()
    assert r["muestras"] == 500 and r["psi"] < 0.01 and r["alerta"] is False
    assert len(r["cubetas"]) == 10


def test_endpoint_muestra_sesgada_alerta(cliente):
    for _ in range(30):
        _evaluar(cliente, "10000002", 400, 12)            # BRUNO: 344 D
    r = cliente.get("/v1/monitoreo/psi", params={"n": 30}).json()
    assert r["muestras"] == 30 and r["psi"] > 0.25 and r["alerta"] is True


def test_endpoint_n_invalido(cliente):
    assert cliente.get("/v1/monitoreo/psi", params={"n": 0}).status_code == 422
