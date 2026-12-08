"""T7 (acuerdos y reestructuración), T8 (buró y bonificación), A7 (archivo posicional) y A3 (outbox)."""
import hashlib
import uuid

from neolend_common.eventos import ejemplo

from ayudas import crear_prestamo, evaluar, pagar


def test_acuerdo_divide_el_vencido(cliente, bus):
    cid = crear_prestamo(cliente)
    body = {"credito_id": cid, "numero_cuotas": 3, "primera_fecha": "2027-02-15", "fecha_corte": "2027-02-10"}
    r = cliente.post("/v1/acuerdos-pago", json=body)
    assert r.status_code == 200, r.text
    a = r.json()
    assert a["monto_total_usd"] == 107.12  # cuotas 1 y 2 vencidas
    assert [x["monto_usd"] for x in a["pagos"]] == [35.71, 35.71, 35.70]
    assert [x["fecha"] for x in a["pagos"]] == ["2027-02-15", "2027-03-17", "2027-04-16"]
    [ev] = bus.de_tipo("AcuerdoPagoCreado")
    assert ev["datos"]["monto_total_usd"] == 107.12
    assert cliente.get(f"/v1/prestamos/{cid}").json()["estado"] == "EN_ACUERDO"


def test_acuerdo_sin_vencido_409(cliente):
    cid = crear_prestamo(cliente)
    r = cliente.post("/v1/acuerdos-pago", json={"credito_id": cid, "numero_cuotas": 3, "primera_fecha": "2027-01-15", "fecha_corte": "2027-01-01"})
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "SIN_MONTO_VENCIDO"
    r = cliente.post("/v1/acuerdos-pago", json={"credito_id": cid, "numero_cuotas": 13, "primera_fecha": "2027-01-15"})
    assert r.status_code == 422


def test_acuerdo_se_mantiene_en_evaluacion(cliente):
    cid = crear_prestamo(cliente)
    cliente.post("/v1/acuerdos-pago", json={"credito_id": cid, "numero_cuotas": 2, "primera_fecha": "2027-01-20", "fecha_corte": "2027-01-10"})
    evaluar(cliente, "2027-01-12")
    assert cliente.get(f"/v1/prestamos/{cid}").json()["estado"] == "EN_ACUERDO"


def test_reestructuracion(cliente, bus):
    cid = crear_prestamo(cliente)
    pagar(cliente, cid, 53.56)
    body = {"credito_id": cid, "plazo_nuevo": 9, "motivo": "PERDIDA_DE_INGRESOS", "fecha": "2027-01-10"}
    r = cliente.post("/v1/reestructuraciones", json=body)
    assert r.status_code == 200, r.text
    p = r.json()
    [re] = bus.de_tipo("CreditoReestructurado")
    assert re["datos"]["saldo_reestructurado_usd"] == 252.44 and re["datos"]["plazo_anterior"] == 6 and re["datos"]["plazo_nuevo"] == 9
    crono = bus.de_tipo("CronogramaGenerado")[-1]["datos"]
    assert crono["motivo"] == "REESTRUCTURACION" and len(crono["cuotas"]) == 9
    assert round(sum(c["capital"] for c in crono["cuotas"]), 2) == 252.44
    assert crono["cuotas"][0]["vence_en"] == "2027-02-09" and crono["cuotas"][0]["numero"] == 7
    vigentes = [c for c in p["cuotas"] if c["estado"] == "PENDIENTE"]
    assert len(vigentes) == 9 and p["saldo_capital_usd"] == 252.44 and p["plazo_meses"] == 9
    r = cliente.post("/v1/reestructuraciones", json=body)
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "YA_REESTRUCTURADO"


def test_reestructuracion_con_tasa_nueva(cliente, bus):
    cid = crear_prestamo(cliente)
    r = cliente.post("/v1/reestructuraciones", json={"credito_id": cid, "plazo_nuevo": 12, "tasa_nueva": 0.015, "motivo": "X", "fecha": "2026-12-08"})
    assert r.status_code == 200
    crono = bus.de_tipo("CronogramaGenerado")[-1]["datos"]
    assert crono["tasa_mensual"] == 0.015 and crono["monto_usd"] == 300.0
    assert cliente.post("/v1/reestructuraciones", json={"credito_id": "CRE-000000000000", "plazo_nuevo": 3, "motivo": "X"}).status_code == 404


def _curso(doc="10000001", curso="CUR-001"):
    ev = ejemplo("CursoCompletado")
    ev["evento_id"] = str(uuid.uuid4())
    ev["datos"]["documento_numero"] = doc
    ev["datos"]["curso_id"] = curso
    return ev


def test_bonificacion_por_curso(cliente, bus):
    cid = crear_prestamo(cliente)
    pagar(cliente, cid, 53.56)
    ev = _curso()
    r = cliente.post("/v1/eventos/entrantes", json=ev)
    assert r.status_code == 200 and r.json()["bonificaciones"][0]["tasa_nueva"] == 0.019
    [b] = bus.de_tipo("BonificacionTasaAplicada")
    assert b["datos"]["tasa_anterior"] == 0.02 and b["datos"]["tasa_nueva"] == 0.019
    crono = bus.de_tipo("CronogramaGenerado")[-1]["datos"]
    assert crono["motivo"] == "BONIFICACION_TASA" and len(crono["cuotas"]) == 5
    assert crono["cuotas"][0]["numero"] == 2 and crono["cuotas"][0]["vence_en"] == "2027-02-06"
    assert round(sum(c["capital"] for c in crono["cuotas"]), 2) == 252.44
    assert crono["cuotas"][0]["cuota"] < 53.56
    # duplicado (mismo evento) y mismo curso con otro evento: no se aplica dos veces
    assert cliente.post("/v1/eventos/entrantes", json=ev).json()["estado"] == "DUPLICADO"
    cliente.post("/v1/eventos/entrantes", json=_curso())
    assert len(bus.de_tipo("BonificacionTasaAplicada")) == 1


def test_bonificacion_maximo_3_y_minimo(cliente, bus):
    crear_prestamo(cliente)
    for curso in ("CUR-001", "CUR-002", "CUR-003", "CUR-004"):
        cliente.post("/v1/eventos/entrantes", json=_curso(curso=curso))
    assert [e["datos"]["tasa_nueva"] for e in bus.de_tipo("BonificacionTasaAplicada")] == [0.019, 0.018, 0.017]


def test_bonificacion_otro_documento_no_aplica(cliente, bus):
    crear_prestamo(cliente)
    assert cliente.post("/v1/eventos/entrantes", json=_curso(doc="10000006")).json()["bonificaciones"] == []
    assert bus.de_tipo("BonificacionTasaAplicada") == []


def test_reporte_buro(cliente, bus, tmp_path):
    al_dia = crear_prestamo(cliente)
    moroso = crear_prestamo(cliente)
    pagar(cliente, al_dia, 53.56, fecha="2027-01-07")
    r = cliente.post("/v1/reportes/buro", json={"periodo": "2027-01"})
    assert r.status_code == 200, r.text
    rep = r.json()
    assert len(rep["hash_sha256"]) == 64 and int(rep["hash_sha256"], 16) >= 0
    assert rep["total_creditos"] == 2 and rep["en_mora"] == 1 and rep["acuse_buro"].startswith("BURO-ACK-")
    regs = {x["credito_id"]: x for x in rep["registros"]}
    assert regs[moroso] == {"credito_id": moroso, "documento_numero": "10000001", "saldo": 300.0, "dias_mora_max": 24, "estado": "ACTIVO"}
    assert regs[al_dia]["dias_mora_max"] == 0 and regs[al_dia]["saldo"] == 252.44
    [ev] = bus.de_tipo("ReporteBuroGenerado")
    assert ev["datos"]["hash_sha256"] == rep["hash_sha256"]
    from neolend_common.cripto import sha256_hex
    assert sha256_hex(rep["registros"]) == rep["hash_sha256"]
    assert cliente.app.state.externos.reportes_buro[0]["registros"] == rep["registros"]
    assert cliente.get(f"/v1/reportes/buro/{rep['reporte_id']}").json()["registros"] == rep["registros"]


def test_reporte_buro_periodo_sin_creditos_y_validacion(cliente):
    crear_prestamo(cliente)
    rep = cliente.post("/v1/reportes/buro", json={"periodo": "2026-11"}).json()
    assert rep["total_creditos"] == 0 and rep["en_mora"] == 0
    assert cliente.post("/v1/reportes/buro", json={"periodo": "2026-13"}).status_code == 422


def test_reporte_posicional_ancho_fijo_y_hash(cliente):
    """A7: archivo de ancho fijo; el SHA-256 coincide con el archivo en disco y con el endpoint."""
    cid = crear_prestamo(cliente)
    evaluar(cliente, "2027-07-06")  # castigo
    rep = cliente.post("/v1/reportes/buro", json={"periodo": "2027-07"}).json()
    assert rep["registros"][0]["estado"] == "CASTIGADO"
    assert "archivo_posicional" not in rep  # no exponer rutas del servidor
    contenido = cliente.get(f"/v1/reportes/buro/{rep['reporte_id']}/posicional").content
    assert hashlib.sha256(contenido).hexdigest() == rep["hash_posicional_sha256"]
    lineas = contenido.decode("ascii").splitlines()
    assert len(lineas) == 3 and all(len(x) == 55 for x in lineas)
    assert lineas[1][1:17] == cid and lineas[1][45:55] == "CASTIGADO "
    r = cliente.get(f"/v1/reportes/buro/{rep['reporte_id']}/posicional")
    assert r.status_code == 200 and r.headers["X-SHA256"] == rep["hash_posicional_sha256"]
    assert hashlib.sha256(r.content).hexdigest() == rep["hash_posicional_sha256"]


class BusIntermitente:
    """Bus que está caído hasta que se 'levanta'."""
    def __init__(self):
        self.arriba = False
        self.eventos = []

    def publicar(self, evento):
        if not self.arriba:
            return False
        self.eventos.append(evento)
        return True


def test_outbox_bus_caido_publica_despues(config):
    from fastapi.testclient import TestClient
    from cobranza.main import create_app
    bus = BusIntermitente()
    with TestClient(create_app(config, bus=bus)) as c:
        cid = crear_prestamo(c)
        pagar(c, cid, 53.56)
        # el cambio de estado está hecho aunque el bus esté caído
        assert c.get(f"/v1/prestamos/{cid}").json()["cuotas"][0]["estado"] == "PAGADA"
        assert bus.eventos == []
        assert c.post("/v1/admin/outbox/publicar").json() == {"publicados": 0, "pendientes": 2}
        bus.arriba = True
        assert c.post("/v1/admin/outbox/publicar").json() == {"publicados": 2, "pendientes": 0}
        assert [e["tipo"] for e in bus.eventos] == ["CronogramaGenerado", "PagoRegistrado"]  # en orden
        assert c.post("/v1/admin/outbox/publicar").json() == {"publicados": 0, "pendientes": 0}


def test_outbox_evento_invalido_revierte_el_cambio(cliente, monkeypatch):
    """Evento y cambio de estado en la misma transacción: si el evento no se puede guardar, no hay cambio."""
    cid = crear_prestamo(cliente)
    from cobranza import api
    original = api.encolar

    def roto(con, config, tipo, datos, *a, **k):
        return original(con, config, tipo, {**datos, "campo_extra": 1}, *a, **k)
    monkeypatch.setattr(api, "encolar", roto)
    import pytest
    from neolend_common.contratos import ContratoInvalido
    with pytest.raises(ContratoInvalido):
        pagar(cliente, cid, 53.56)
    assert cliente.get(f"/v1/prestamos/{cid}").json()["cuotas"][0]["estado"] == "PENDIENTE"
    assert cliente.app.state.db.execute("SELECT COUNT(*) FROM pagos").fetchone()[0] == 0
