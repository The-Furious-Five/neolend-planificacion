import httpx
import pytest

from desembolsos import adaptadores
from desembolsos.adaptadores import ErrorRiel, RielesHttp

from conftest import credito_aprobado, desembolso_de

BANCO = dict(tipo="BANCO", proveedor="BANCO_UNION", cuenta="CTA-100-10000003", monto=1500.0)


@pytest.fixture
def config(config):
    config.banco_asincrono = True
    return config


def _banco(cliente):
    ev = credito_aprobado(**BANCO)
    cliente.post("/v1/eventos/entrantes", json=ev)
    return desembolso_de(cliente, ev["datos"]["credito_id"])


def test_banco_queda_procesando_y_callback_completa(cliente, bus):
    d = _banco(cliente)
    assert d["estado"] == "PROCESANDO" and d["referencia_externa"].startswith("ACH-")
    assert bus.eventos == []

    r = cliente.post("/v1/rieles/callbacks", json={"referencia": d["referencia_externa"], "estado": "COMPLETADA"})
    assert r.status_code == 200 and r.json()["estado"] == "COMPLETADO"
    ev = bus.de_tipo("DesembolsoRealizado")
    assert len(ev) == 1 and ev[0]["datos"]["canal"] == "BANCO" and ev[0]["datos"]["uso_canal_respaldo"] is False

    # callback repetido: idempotente, sin segundo evento
    r = cliente.post("/v1/rieles/callbacks", json={"referencia": d["referencia_externa"], "estado": "COMPLETADA"})
    assert r.status_code == 200 and len(bus.de_tipo("DesembolsoRealizado")) == 1
    assert cliente.get("/v1/canales").json()["canales"]["BANCO"]["exitos"] == 1


def test_callback_fallido_sigue_con_respaldo_billetera(cliente, bus):
    d = _banco(cliente)
    cliente.post("/v1/rieles/callbacks", json={"referencia": d["referencia_externa"], "estado": "FALLIDA"})
    ev = bus.de_tipo("DesembolsoRealizado")[0]["datos"]
    assert ev["canal"] == "BILLETERA" and ev["uso_canal_respaldo"] is True and ev["intentos"] == 2


def test_callback_referencia_desconocida_404(cliente):
    r = cliente.post("/v1/rieles/callbacks", json={"referencia": "ACH-nada", "estado": "COMPLETADA"})
    assert r.status_code == 404


def test_conciliacion_resuelve_el_que_no_recibio_callback(cliente, bus, config):
    d = _banco(cliente)
    assert cliente.post("/v1/procesos/conciliar").json() == {"revisados": 0, "resueltos": 0}  # aún no pasan 60 s
    config.conciliar_tras_s = 0
    assert cliente.post("/v1/procesos/conciliar").json() == {"revisados": 1, "resueltos": 1}
    assert cliente.get(f"/v1/desembolsos/{d['desembolso_id']}").json()["estado"] == "COMPLETADO"
    assert len(bus.de_tipo("DesembolsoRealizado")) == 1


# --- adaptador http (contrato con el simulador) ---
def test_http_envia_callback_url_e_idempotency_key(monkeypatch):
    llamadas = []

    def falso(metodo, url, **kw):
        llamadas.append((metodo, url, kw.get("json")))
        return httpx.Response(200, json={"referencia": "ACH-1", "estado": "PROCESANDO"})

    monkeypatch.setattr(adaptadores.httpx, "request", falso)
    r = RielesHttp("http://sim:8009").transferir("BANCO", "BANCO_UNION", "CTA-1", 10.0, "CRE-1", "http://d/v1/rieles/callbacks")
    assert r["estado"] == "PROCESANDO"
    assert llamadas == [("POST", "http://sim:8009/v1/rieles/banco/transferencias",
                         {"idempotency_key": "CRE-1", "proveedor": "BANCO_UNION", "cuenta": "CTA-1", "monto_usd": 10.0,
                          "callback_url": "http://d/v1/rieles/callbacks"})]


def test_http_502_es_error_de_riel(monkeypatch):
    monkeypatch.setattr(adaptadores.httpx, "request", lambda *a, **k: httpx.Response(
        502, json={"error": {"codigo": "RIEL_NO_DISPONIBLE"}}))
    with pytest.raises(ErrorRiel, match="RIEL_NO_DISPONIBLE"):
        RielesHttp("http://sim").transferir("BILLETERA", "BILLETERA_A", "FALLA-1", 1.0, "CRE-1")
