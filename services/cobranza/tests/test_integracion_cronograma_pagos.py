"""T4 (cronograma) y T5 (pagos) + A5 (moratorio e imputación)."""
from ayudas import VENCE_1, crear_prestamo, desembolso, pagar


def test_desembolso_genera_cronograma(cliente, bus):
    ev = desembolso()
    r = cliente.post("/v1/eventos/entrantes", json=ev)
    assert r.status_code == 200 and r.json()["estado"] == "PROCESADO"
    [crono] = bus.de_tipo("CronogramaGenerado")
    d = crono["datos"]
    assert d["motivo"] == "DESEMBOLSO" and d["tasa_mensual"] == 0.02 and d["plazo_meses"] == 6
    assert [c["cuota"] for c in d["cuotas"]] == [53.56] * 5 + [53.55]
    assert round(sum(c["capital"] for c in d["cuotas"]), 2) == 300.0
    assert d["cuotas"][0]["vence_en"] == VENCE_1
    assert crono["correlacion_id"] == ev["datos"]["solicitud_id"] and crono["agregado_id"] == ev["datos"]["credito_id"]
    p = cliente.get(f"/v1/prestamos/{ev['datos']['credito_id']}").json()
    assert p["estado"] == "ACTIVO" and p["saldo_capital_usd"] == 300.0 and len(p["cuotas"]) == 6


def test_evento_duplicado_es_idempotente(cliente, bus):
    ev = desembolso()
    assert cliente.post("/v1/eventos/entrantes", json=ev).json()["estado"] == "PROCESADO"
    r = cliente.post("/v1/eventos/entrantes", json=ev)
    assert r.status_code == 200 and r.json()["estado"] == "DUPLICADO"
    # otro evento_id para el mismo crédito tampoco duplica el cronograma
    otro = desembolso(ev["datos"]["credito_id"])
    assert cliente.post("/v1/eventos/entrantes", json=otro).json()["estado"] == "IGNORADO"
    assert len(bus.de_tipo("CronogramaGenerado")) == 1


def test_evento_invalido_400_y_tipo_ajeno_200(cliente):
    ev = desembolso()
    del ev["datos"]["monto_usd"]
    r = cliente.post("/v1/eventos/entrantes", json=ev)
    assert r.status_code == 400 and r.json()["error"]["codigo"] == "EVENTO_INVALIDO"
    from neolend_common.eventos import ejemplo
    assert cliente.post("/v1/eventos/entrantes", json=ejemplo("CreditoAprobado")).json()["estado"] == "IGNORADO"


def test_solicitudes_caido_responde_503(cliente):
    def caido(_):
        from cobranza.adaptadores import ExternoNoDisponible
        raise ExternoNoDisponible("sin conexión")
    cliente.app.state.externos.datos_solicitud = caido
    r = cliente.post("/v1/eventos/entrantes", json=desembolso())
    assert r.status_code == 503


def test_solicitud_inexistente_va_a_dlq_y_no_bloquea_la_cola(cliente):
    """Un 404 de solicitudes no es transitorio: 4xx (DLQ) en vez de 503, o el bus reintenta para siempre en orden."""
    def no_existe(_):
        from cobranza.adaptadores import SolicitudNoEncontrada
        raise SolicitudNoEncontrada("No existe la solicitud")
    cliente.app.state.externos.datos_solicitud = no_existe
    r = cliente.post("/v1/eventos/entrantes", json=desembolso())
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "SOLICITUD_NO_ENCONTRADA"


def test_pagar_cuota_1(cliente, bus):
    cid = crear_prestamo(cliente)
    r = pagar(cliente, cid, 53.56)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["cuotas_cubiertas"] == [1] and b["saldo_pendiente_usd"] == 252.44 and b["dias_mora_al_pagar"] == 0
    assert b["credito_cancelado"] is False
    [ev] = bus.de_tipo("PagoRegistrado")
    assert ev["datos"]["pago_id"] == b["pago_id"]
    p = cliente.get(f"/v1/prestamos/{cid}").json()
    assert p["cuotas"][0]["estado"] == "PAGADA" and p["cuotas"][1]["estado"] == "PENDIENTE"
    assert p["cuotas"][0]["pagada"] is True and p["cuotas"][1]["pagada"] is False


def test_prestamo_expone_campos_de_la_spec(cliente):
    cid = crear_prestamo(cliente)
    p = cliente.get(f"/v1/prestamos/{cid}?fecha=2027-01-17").json()
    c = p["cuotas"][0]
    for k in ("numero", "vence_en", "capital", "interes", "cuota", "saldo_despues", "pagada", "dias_mora"):
        assert k in c
    assert c["dias_mora"] == 10 and p["cuotas"][1]["dias_mora"] == 0


def test_excedente_abona_la_siguiente(cliente):
    cid = crear_prestamo(cliente)
    b = pagar(cliente, cid, 60.0).json()
    assert b["cuotas_cubiertas"] == [1]
    c2 = cliente.get(f"/v1/prestamos/{cid}").json()["cuotas"][1]
    assert c2["estado"] == "PENDIENTE" and c2["pagado_usd"] == 6.44 and c2["pendiente_usd"] == 47.12


def test_pago_total_cancela(cliente):
    cid = crear_prestamo(cliente)
    b = pagar(cliente, cid, 53.56 * 5 + 53.55).json()
    assert b["credito_cancelado"] is True and b["saldo_pendiente_usd"] == 0 and b["cuotas_cubiertas"] == [1, 2, 3, 4, 5, 6]
    assert cliente.get(f"/v1/prestamos/{cid}").json()["estado"] == "CANCELADO"
    assert pagar(cliente, cid, 1).status_code == 409


def test_errores_de_pago(cliente):
    cid = crear_prestamo(cliente)
    assert pagar(cliente, "CRE-000000000000", 10).status_code == 404
    r = pagar(cliente, cid, 10000)
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "MONTO_EXCEDE_DEUDA"
    r = cliente.post("/v1/pagos", json={"credito_id": cid, "monto_usd": -1, "canal_pago": "BILLETERA"})
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "DATOS_INVALIDOS"


def test_pago_tardio_imputa_moratorio_interes_capital(cliente):
    """A5: 10 días de atraso -> moratorio 0,54; pago parcial de 3 -> 0,54 moratorio, 2,46 interés, 0 capital."""
    cid = crear_prestamo(cliente)
    p = cliente.get(f"/v1/prestamos/{cid}", params={"fecha": "2027-01-17"}).json()
    assert p["cuotas"][0]["moratorio_usd"] == 0.54
    b = pagar(cliente, cid, 3.0, fecha="2027-01-17").json()
    assert b["imputacion"] == {"moratorio_usd": 0.54, "interes_usd": 2.46, "capital_usd": 0.0}
    assert b["dias_mora_al_pagar"] == 10 and b["cuotas_cubiertas"] == []
    b = pagar(cliente, cid, 10.0, fecha="2027-01-17").json()
    assert b["imputacion"] == {"moratorio_usd": 0.0, "interes_usd": 3.54, "capital_usd": 6.46}


def test_moratorio_tope_30_dias(cliente):
    cid = crear_prestamo(cliente)
    a30 = cliente.get(f"/v1/prestamos/{cid}", params={"fecha": "2027-02-06"}).json()["cuotas"][0]["moratorio_usd"]
    a50 = cliente.get(f"/v1/prestamos/{cid}", params={"fecha": "2027-02-26"}).json()["cuotas"][0]["moratorio_usd"]
    assert a30 == a50 == round(53.56 * 0.001 * 30, 2)
