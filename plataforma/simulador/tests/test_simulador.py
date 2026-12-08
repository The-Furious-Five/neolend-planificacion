import pytest
from fastapi.testclient import TestClient

from neolend_common.personas import imagen_documento_base64
from simulador.main import Config, create_app

SOAP = ('<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:bur="http://buro.example/consulta">'
        "<soapenv:Body><bur:ConsultarHistorial><bur:documento>{}</bur:documento></bur:ConsultarHistorial></soapenv:Body></soapenv:Envelope>")


@pytest.fixture
def c():
    with TestClient(create_app(Config(buro_modo="rapido", latencia_otros=(0, 0), callback_espera_s=0))) as cl:
        yield cl


def buro(c, doc):
    return c.post("/v1/buro/consulta", content=SOAP.format(doc), headers={"Content-Type": "text/xml"})


def test_buro_ana_y_elena(c):
    r = buro(c, "10000001")
    assert r.status_code == 200 and "<bur:puntaje>720</bur:puntaje>" in r.text
    assert "<bur:encontrado>false</bur:encontrado>" in buro(c, "10000005").text


def test_buro_gabriela_falla_y_modo_caido(c):
    assert "SERVICIO_NO_DISPONIBLE" in buro(c, "10000007").text
    c.post("/v1/control/buro", json={"modo": "caido"})
    r = buro(c, "10000001")
    assert r.status_code == 500 and "SERVICIO_NO_DISPONIBLE" in r.text


def test_buro_limite_10_por_segundo(c):
    c.post("/v1/control/buro", json={"modo": "rapido", "latencia_min_s": 0.0001, "latencia_max_s": 0.0002})
    codigos = [buro(c, "10000001").status_code for _ in range(14)]
    assert codigos.count(500) >= 3 and c.get("/v1/control/estado").json()["rechazos_limite"] >= 3


def test_fuentes_alternativas(c):
    assert c.get("/v1/servicios-publicos/10000001").json()["pagos_puntuales_12m"] == 35
    assert c.get("/v1/billeteras/10000001/resumen").json()["ingreso_mensual_promedio_usd"] == 900.0
    assert c.get("/v1/ecommerce/10000001/resumen").json()["compras_12m"] == 15


def test_ocr_y_biometria(c):
    r = c.post("/v1/identidad/ocr", json={"imagen_base64": imagen_documento_base64("ANA")}).json()
    assert r["legible"] and r["documento_numero"] == "10000001"
    assert c.post("/v1/identidad/ocr", json={"imagen_base64": "aG9sYQ=="}).json()["legible"] is False
    assert len(c.post("/v1/identidad/biometria", json={"documento_numero": "10000004"}).json()["plantilla_biometrica"]) == 8


def test_rieles_idempotencia_falla_y_corresponsal(c):
    t = {"idempotency_key": "CRE-1", "proveedor": "BILLETERA_A", "cuenta": "70000001", "monto_usd": 300}
    a = c.post("/v1/rieles/billetera/transferencias", json=t).json(); b = c.post("/v1/rieles/billetera/transferencias", json=t).json()
    assert a["referencia"] == b["referencia"] and a["estado"] == "COMPLETADA"
    assert c.post("/v1/rieles/billetera/transferencias", json={**t, "idempotency_key": "X", "cuenta": "FALLA-1"}).status_code == 502
    r = c.post("/v1/rieles/corresponsal/ordenes-retiro", json={**t, "idempotency_key": "CRE-2"}).json()
    assert len(r["codigo_retiro"]) == 6
    assert c.get(f"/v1/rieles/corresponsal/transferencias/{r['referencia']}").status_code == 200


def test_notificaciones_y_reportes(c):
    assert c.post("/v1/notificaciones/whatsapp", json={"destino": "+59170000001", "plantilla": "X", "mensaje": "Hola"}).status_code == 200
    assert c.get("/v1/notificaciones").json()[0]["canal"] == "WHATSAPP"
    assert c.post("/v1/notificaciones/fax", json={"destino": "1", "plantilla": "X", "mensaje": "x"}).status_code == 422
    assert c.post("/v1/buro/reportes", json={"periodo": "2026-12", "registros": [{}]}).json()["recibidos"] == 1
    assert c.post("/v1/regulador/reportes", json={"periodo": "2026-12", "tipo": "MENSUAL", "contenido": {}, "firma": {"x": 1}}).json()["acuse"].startswith("SUP-ACK-")
