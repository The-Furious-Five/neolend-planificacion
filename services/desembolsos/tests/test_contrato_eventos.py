from neolend_common.eventos import ejemplo, validar_evento

from conftest import credito_aprobado


def test_eventos_publicados_cumplen_contrato(cliente, bus):
    cliente.post("/v1/eventos/entrantes", json=ejemplo("CreditoAprobado"))
    cliente.post("/v1/eventos/entrantes", json=credito_aprobado(cuenta="FALLA-1"))
    cliente.post("/v1/eventos/entrantes", json=credito_aprobado(tipo="CORRESPONSAL", cuenta="FALLA"))
    assert {e["tipo"] for e in bus.eventos} == {"DesembolsoRealizado", "DesembolsoFallido"}
    for e in bus.eventos:
        validar_evento(e)
        assert e["fuente"] == "desembolsos" and e["region"] == "region-a"


def test_eventos_sin_numero_de_cuenta(cliente, bus):
    cliente.post("/v1/eventos/entrantes", json=credito_aprobado(cuenta="70001234"))
    assert "70001234" not in str(bus.eventos)


def test_salud_contrato(cliente):
    assert cliente.get("/salud").json() == {"servicio": "desembolsos", "estado": "ok", "region": "region-a"}
