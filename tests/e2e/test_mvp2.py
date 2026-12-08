"""MVP 2 (70 %): desembolso multicanal y cobranza (cronograma, pagos, recordatorios, reestructuración, reporte a buró)."""
from datetime import date, timedelta

from conftest import PERIODO, U, eventos_de, esperar, solicitar


def _credito(http, alias):
    s = solicitar(http, alias)
    assert s["estado"] in ("APROBADA", "DESEMBOLSADA"), s
    return s


def test_mvp2_desembolso_billetera_y_cronograma(http):
    s = _credito(http, "ANA")
    cid = s["credito_id"]
    d = esperar(lambda: [x for x in http.get(f"{U['desembolsos']}/v1/desembolsos", params={"credito_id": cid}).json() if x["estado"] == "COMPLETADO"],
                timeout=30, mensaje="desembolso COMPLETADO")
    assert len(d) == 1 and d[0]["canal"] == "BILLETERA"
    p = esperar(lambda: http.get(f"{U['cobranza']}/v1/prestamos/{cid}").json() if http.get(f"{U['cobranza']}/v1/prestamos/{cid}").status_code == 200 else None,
                timeout=30, mensaje="préstamo en cobranza")
    assert len(p["cuotas"]) == 6 and p["cuotas"][0]["cuota"] == 53.56
    tipos = [e["tipo"] for e in eventos_de(http, s["solicitud_id"])]
    assert "DesembolsoRealizado" in tipos


def test_mvp2_corresponsal_con_codigo_de_retiro(http):
    s = _credito(http, "ELENA")
    d = esperar(lambda: [x for x in http.get(f"{U['desembolsos']}/v1/desembolsos", params={"credito_id": s["credito_id"]}).json() if x["estado"] in ("COMPLETADO", "RETIRADO")],
                timeout=30, mensaje="desembolso por corresponsal")
    ev = [e for e in eventos_de(http, s["solicitud_id"]) if e["tipo"] == "DesembolsoRealizado"][0]
    codigo = ev["datos"]["codigo_retiro"]
    assert ev["datos"]["canal"] == "CORRESPONSAL" and len(codigo) == 6
    r = http.post(f"{U['desembolsos']}/v1/corresponsales/retiros/confirmar", json={"codigo_retiro": codigo, "corresponsal_id": "AG-001"})
    assert r.status_code == 200 and d


def test_mvp2_pago_recordatorios_mora_y_reestructuracion(http):
    s = _credito(http, "ANA")
    cid = s["credito_id"]
    p = esperar(lambda: http.get(f"{U['cobranza']}/v1/prestamos/{cid}").json() if http.get(f"{U['cobranza']}/v1/prestamos/{cid}").status_code == 200 else None, timeout=30)
    r = http.post(f"{U['cobranza']}/v1/pagos", json={"credito_id": cid, "monto_usd": 53.56, "canal_pago": "BILLETERA", "fecha": p["cuotas"][0]["vence_en"]})
    assert r.status_code == 200, r.text
    antes = len(http.get(f"{U['simulador']}/v1/notificaciones", params={"limite": 10000}).json())
    corte = (date.fromisoformat(p["cuotas"][1]["vence_en"]) + timedelta(days=10)).isoformat()
    r = http.post(f"{U['cobranza']}/v1/procesos/evaluar-cartera", json={"fecha_corte": corte})
    assert r.status_code == 200 and r.json()["cuotas_vencidas"] >= 1
    assert len(http.get(f"{U['simulador']}/v1/notificaciones", params={"limite": 10000}).json()) > antes
    tipos = [e["tipo"] for e in http.get(f"{U['bus']}/v1/eventos", params={"correlacion_id": s["solicitud_id"], "limite": 500}).json()]
    r = http.post(f"{U['cobranza']}/v1/reestructuraciones", json={"credito_id": cid, "plazo_nuevo": 9, "motivo": "PERDIDA_DE_INGRESOS"})
    assert r.status_code == 200, r.text
    assert http.post(f"{U['cobranza']}/v1/reestructuraciones", json={"credito_id": cid, "plazo_nuevo": 10, "motivo": "OTRA"}).status_code == 409
    assert tipos  # hay eventos correlacionados


def test_mvp2_reporte_buro(http):
    r = http.post(f"{U['cobranza']}/v1/reportes/buro", json={"periodo": PERIODO})
    assert r.status_code == 200, r.text
    assert http.get(f"{U['simulador']}/v1/buro/reportes").json()
