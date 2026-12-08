"""T6 (evaluar-cartera), A4 (champion/challenger), A6 (promesas) y A7 (castigo)."""
from ayudas import credito_con_estrategia, crear_prestamo, evaluar, pagar


def _plantillas(bus):
    return [(e["datos"]["plantilla"], e["datos"]["canal"]) for e in bus.de_tipo("RecordatorioEnviado")]


def test_viaje_en_el_tiempo(cliente, bus):
    cid = crear_prestamo(cliente, credito_con_estrategia("CHAMPION"))
    assert evaluar(cliente, "2027-01-04")["recordatorios_enviados"] == 1  # -3
    assert evaluar(cliente, "2027-01-04")["recordatorios_enviados"] == 0  # no repite
    assert evaluar(cliente, "2027-01-07")["recordatorios_enviados"] == 1  # 0
    r = evaluar(cliente, "2027-01-08")  # +1: WhatsApp y email
    assert r["recordatorios_enviados"] == 2 and r["cuotas_vencidas"] == 1 and r["prestamos_en_mora"] == 1
    assert _plantillas(bus) == [("PREVENTIVO_3_DIAS", "WHATSAPP"), ("VENCE_HOY", "SMS"), ("MORA_TEMPRANA", "WHATSAPP"), ("MORA_TEMPRANA", "EMAIL")]
    notis = cliente.app.state.externos.notificaciones
    assert len(notis) == 4 and notis[0]["destino"] == "+59170000001" and notis[3]["destino"] == "ana@example.com"
    assert "53.56 USD" in notis[0]["mensaje"] and "07/01/2027" in notis[0]["mensaje"]
    assert cliente.get(f"/v1/prestamos/{cid}").json()["estado"] == "EN_MORA"
    assert len(cliente.get("/v1/recordatorios", params={"credito_id": cid}).json()) == 4
    assert [p["credito_id"] for p in cliente.get("/v1/prestamos", params={"estado": "EN_MORA"}).json()] == [cid]


def test_diez_dias_despues_cuota_vencida_sin_duplicar(cliente, bus):
    cid = crear_prestamo(cliente, credito_con_estrategia("CHAMPION"))
    r = evaluar(cliente, "2027-01-17")
    assert r["eventos_cuota_vencida"] == 1 and r["recordatorios_enviados"] == 5  # -3, 0, +1 x2, +7
    [cv] = bus.de_tipo("CuotaVencida")
    assert cv["datos"] == {**cv["datos"], "credito_id": cid, "cuota_numero": 1, "dias_mora": 10, "tramo_mora": "1-30",
                           "monto_vencido_usd": 53.56, "fecha_corte": "2027-01-17", "documento_numero": "10000001"}
    antes = len(bus.eventos)
    r = evaluar(cliente, "2027-01-17")
    assert r["eventos_cuota_vencida"] == 0 and r["recordatorios_enviados"] == 0 and len(bus.eventos) == antes
    # cambio de tramo -> nuevo CuotaVencida
    evaluar(cliente, "2027-02-10")
    assert [e["datos"]["tramo_mora"] for e in bus.de_tipo("CuotaVencida") if e["datos"]["cuota_numero"] == 1] == ["1-30", "31-60"]


def test_cuota_pagada_no_recibe_recordatorio(cliente, bus):
    cid = crear_prestamo(cliente, credito_con_estrategia("CHAMPION"))
    pagar(cliente, cid, 53.56, fecha="2027-01-01")
    assert evaluar(cliente, "2027-01-08")["recordatorios_enviados"] == 0
    assert cliente.get(f"/v1/prestamos/{cid}").json()["estado"] == "ACTIVO"


def test_pago_saca_de_mora(cliente):
    cid = crear_prestamo(cliente, credito_con_estrategia("CHAMPION"))
    evaluar(cliente, "2027-01-10")
    b = pagar(cliente, cid, 53.56 + 0.16, fecha="2027-01-10").json()  # cuota + 3 días de moratorio
    assert b["cuotas_cubiertas"] == [1] and b["estado_prestamo"] == "ACTIVO"


def test_challenger_banda_c_recibe_menos5_y_plantilla_firme(cliente, bus):
    cliente.app.state.externos.solicitud_fake["banda"] = "C"
    crear_prestamo(cliente, credito_con_estrategia("CHALLENGER"))
    crear_prestamo(cliente, credito_con_estrategia("CHAMPION"))
    evaluar(cliente, "2027-01-02")  # -5
    assert _plantillas(bus) == [("PREVENTIVO_5_DIAS_FIRME", "WHATSAPP")]
    evaluar(cliente, "2027-01-04")  # -3
    assert sorted(_plantillas(bus)[1:]) == [("PREVENTIVO_3_DIAS", "WHATSAPP"), ("PREVENTIVO_3_DIAS_FIRME", "WHATSAPP")]


def test_challenger_banda_a_plantilla_amable(cliente, bus):
    crear_prestamo(cliente, credito_con_estrategia("CHALLENGER"))
    evaluar(cliente, "2027-01-04")
    assert _plantillas(bus) == [("PREVENTIVO_3_DIAS_AMABLE", "WHATSAPP")]
    assert "Gracias" in cliente.app.state.externos.notificaciones[0]["mensaje"]


def test_resultados_por_estrategia(cliente):
    champ = crear_prestamo(cliente, credito_con_estrategia("CHAMPION"))
    chall = crear_prestamo(cliente, credito_con_estrategia("CHALLENGER"))
    evaluar(cliente, "2027-01-04")           # un recordatorio a cada uno
    pagar(cliente, champ, 53.56, fecha="2027-01-06")  # 2 días después -> cuenta
    pagar(cliente, chall, 53.56, fecha="2027-01-10")  # 6 días después -> no cuenta
    r = cliente.get("/v1/estrategias/resultados").json()
    assert r["CHAMPION"] == {"recordatorios": 1, "pagados_5_dias": 1, "tasa_pago": 1.0}
    assert r["CHALLENGER"] == {"recordatorios": 1, "pagados_5_dias": 0, "tasa_pago": 0.0}


def test_promesa_incumplida_envia_whatsapp(cliente, bus):
    cid = crear_prestamo(cliente, credito_con_estrategia("CHAMPION"))
    r = cliente.post("/v1/promesas-pago", json={"credito_id": cid, "fecha": "2027-01-20", "monto": 53.56})
    assert r.status_code == 201 and r.json()["estado"] == "PENDIENTE"
    evaluar(cliente, "2027-01-20")  # aún no venció la promesa
    assert cliente.get("/v1/promesas-pago", params={"credito_id": cid}).json()[0]["estado"] == "PENDIENTE"
    bus.limpiar()
    r = evaluar(cliente, "2027-01-21")
    assert r["promesas_incumplidas"] == 1
    assert ("PROMESA_INCUMPLIDA", "WHATSAPP") in _plantillas(bus)
    assert cliente.get("/v1/promesas-pago", params={"credito_id": cid}).json()[0]["estado"] == "INCUMPLIDA"
    assert evaluar(cliente, "2027-01-22")["promesas_incumplidas"] == 0


def test_promesa_cumplida(cliente):
    cid = crear_prestamo(cliente)
    cliente.post("/v1/promesas-pago", json={"credito_id": cid, "fecha": "2027-01-20", "monto": 50})
    pagar(cliente, cid, 50, fecha="2027-01-15")
    assert cliente.get("/v1/promesas-pago", params={"credito_id": cid}).json()[0]["estado"] == "CUMPLIDA"
    assert evaluar(cliente, "2027-01-25")["promesas_incumplidas"] == 0
    assert cliente.post("/v1/promesas-pago", json={"credito_id": "CRE-000000000000", "fecha": "2027-01-20", "monto": 5}).status_code == 404


def test_castigo_a_180_dias(cliente):
    cid = crear_prestamo(cliente)
    assert evaluar(cliente, "2027-07-05")["castigados"] == 0  # 179 días
    assert evaluar(cliente, "2027-07-06")["castigados"] == 1  # 180 días
    p = cliente.get(f"/v1/prestamos/{cid}").json()
    assert p["estado"] == "CASTIGADO" and p["castigado_en"] == "2027-07-06"
    assert evaluar(cliente, "2027-08-01")["recordatorios_enviados"] == 0
