import pytest

from ayudas import aprobar, desembolsar, enviar, evento
from inversionistas import proyeccion
from neolend_common.eventos import ejemplo
from neolend_common.ids import nuevo_id


def metricas(cliente):
    return cliente.get("/v1/metricas").json()


def test_secuencia_de_ejemplos_e_idempotencia(cliente):
    for tipo in ("CreditoAprobado", "DesembolsoRealizado", "CronogramaGenerado"):
        enviar(cliente, ejemplo(tipo))
    m = metricas(cliente)
    assert m["cartera_vigente_usd"] == 300 and m["creditos_activos"] == m["creditos_desembolsados"] == 1
    assert m["tir_proyectada_anual"] == pytest.approx(0.2682, abs=1e-3)
    enviar(cliente, ejemplo("PagoRegistrado"))
    m = metricas(cliente)
    assert m["cartera_vigente_usd"] == 252.44
    assert m["tir_proyectada_anual"] == pytest.approx(0.2682, abs=1e-3)
    for tipo in ("CreditoAprobado", "DesembolsoRealizado", "CronogramaGenerado", "PagoRegistrado"):
        enviar(cliente, ejemplo(tipo), "DUPLICADO")
    assert {**metricas(cliente), "actualizado_en": 0} == {**m, "actualizado_en": 0}


def test_aprobado_no_es_cartera_y_desembolso_ya_tiene_tir(cliente):
    cid = aprobar(cliente)
    assert metricas(cliente)["cartera_vigente_usd"] == 0
    enviar(cliente, evento("DesembolsoRealizado", cid, canal="CORRESPONSAL"))
    m = metricas(cliente)  # antes de CronogramaGenerado
    assert m["cartera_vigente_usd"] == 300 and m["tir_proyectada_anual"] is not None
    assert "CORRESPONSAL" in m["morosidad"]["por_segmento"]["canal"]


def test_desembolso_fallido_libera_el_fondo(cliente):
    cid = aprobar(cliente)
    assert cliente.get("/v1/fondos").json()[0]["exposicion_usd"] == 300
    enviar(cliente, evento("DesembolsoFallido", cid))
    assert cliente.get("/v1/fondos").json()[0]["exposicion_usd"] == 0
    assert metricas(cliente)["creditos_desembolsados"] == 0


def test_mora_y_pago_que_la_limpia(cliente):
    cid = desembolsar(cliente)
    enviar(cliente, evento("CuotaVencida", cid, dias_mora=40, tramo_mora="31-60", fecha_corte="2027-02-16"))
    assert metricas(cliente)["morosidad"]["par30_global"] == 1
    assert max(x["par30"] for x in cliente.get("/v1/cosechas").json()[0]["par30_por_mes"]) == 1
    enviar(cliente, evento("PagoRegistrado", cid))
    assert metricas(cliente)["morosidad"]["par30_global"] == 0
    assert cliente.app.state.db.execute("SELECT estado FROM creditos").fetchone()[0] == "VIGENTE"


def test_credito_cancelado_sale_de_la_cartera(cliente):
    cid = desembolsar(cliente)
    enviar(cliente, evento("PagoRegistrado", cid, credito_cancelado=True, saldo_pendiente_usd=0, cuotas_cubiertas=[1, 2, 3, 4, 5, 6]))
    m = metricas(cliente)
    assert m["cartera_vigente_usd"] == 0 and m["creditos_activos"] == 0 and m["creditos_desembolsados"] == 1


@pytest.mark.parametrize("primer_numero", [1, 2])
def test_reestructuracion_conserva_las_pagadas(cliente, primer_numero):
    """La numeración nueva puede continuar (2, 3...) o volver a empezar en 1."""
    cid = desembolsar(cliente)
    enviar(cliente, evento("CronogramaGenerado", cid))
    enviar(cliente, evento("PagoRegistrado", cid))
    enviar(cliente, evento("CuotaVencida", cid, cuota_numero=2, dias_mora=45, tramo_mora="31-60", fecha_corte="2027-03-23"))
    enviar(cliente, evento("CreditoReestructurado", cid))
    cuotas = [{"numero": primer_numero + i, "vence_en": f"2027-{4 + i:02d}-10", "capital": 126.22, "interes": 3.0, "cuota": 129.22,
               "saldo_despues": 0.0} for i in range(2)]
    enviar(cliente, evento("CronogramaGenerado", cid, motivo="REESTRUCTURACION", cuotas=cuotas))
    m = metricas(cliente)
    assert m["cartera_vigente_usd"] == 252.44 and m["morosidad"]["par30_global"] == 0
    assert cliente.app.state.db.execute("SELECT COUNT(*) FROM cuotas WHERE pagada = 1").fetchone()[0] == 1
    enviar(cliente, evento("PagoRegistrado", cid, pago_id=nuevo_id("PAG"), cuotas_cubiertas=[primer_numero]))
    assert metricas(cliente)["cartera_vigente_usd"] == 126.22


def test_bonificacion_de_tasa_no_borra_la_mora(cliente):
    cid = desembolsar(cliente)
    enviar(cliente, evento("CronogramaGenerado", cid))
    enviar(cliente, evento("CuotaVencida", cid, dias_mora=40, tramo_mora="31-60"))
    enviar(cliente, evento("CronogramaGenerado", cid, motivo="BONIFICACION_TASA", tasa_mensual=0.019))
    assert metricas(cliente)["morosidad"]["par30_global"] == 1


def test_acuerdo_sigue_en_cartera(cliente):
    cid = desembolsar(cliente)
    enviar(cliente, evento("AcuerdoPagoCreado", cid))
    assert metricas(cliente)["creditos_activos"] == 1


def test_evento_adelantado_se_aplica_al_llegar_el_credito(cliente):
    enviar(cliente, ejemplo("DesembolsoRealizado"), "EN_ESPERA")
    enviar(cliente, ejemplo("CreditoAprobado"))
    assert metricas(cliente)["cartera_vigente_usd"] == 300


def test_evento_invalido_va_a_dlq_y_ajeno_se_ignora(cliente):
    malo = ejemplo("PagoRegistrado")
    del malo["datos"]["pago_id"]
    r = cliente.post("/v1/eventos/entrantes", json=malo)
    assert r.status_code == 400 and r.json()["error"]["codigo"] == "EVENTO_INVALIDO"
    enviar(cliente, ejemplo("ScoreCalculado"), "IGNORADO")


def test_fallo_a_mitad_no_marca_el_evento(cliente, monkeypatch):
    ev = ejemplo("CreditoAprobado")
    with monkeypatch.context() as m:
        m.setattr(proyeccion.dominio, "par30", lambda _: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            cliente.post("/v1/eventos/entrantes", json=ev)
    assert cliente.app.state.db.execute("SELECT COUNT(*) FROM creditos").fetchone()[0] == 0
    enviar(cliente, ev)
