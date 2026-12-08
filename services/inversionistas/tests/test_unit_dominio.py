from datetime import date

import pytest

from ayudas import credito
from inversionistas import dominio as d
from inversionistas.proyeccion import fondos

HOY = date(2026, 12, 8)


def test_tir_credito_simple():
    flujos = [-300] + [53.56] * 6
    assert d.tir_mensual(flujos) == pytest.approx(0.02, abs=1e-4)
    assert d.tir_anual(flujos) == pytest.approx(0.2682, abs=1e-3)
    assert d.tir_anual(d.flujos_cartera([credito()])) == pytest.approx(0.2682, abs=1e-3)


def test_tir_sin_cambio_de_signo_es_none():
    assert d.tir_mensual([100, 50, 50]) is None
    assert d.tir_mensual([-100, 0, 0]) is None
    assert d.tir_mensual([]) is None


def test_tir_de_perdida_es_negativa():
    assert d.tir_mensual([-100, 50]) == pytest.approx(-0.5, abs=1e-6)


def test_cronograma_provisional_suma_el_capital():
    cuotas = d.cronograma_provisional(300, 0.02, 6, HOY)
    assert sum(q["capital"] for q in cuotas) == pytest.approx(300)
    assert cuotas[0]["cuota"] == 53.56 and cuotas[0]["vence_en"] == "2027-01-07"


def test_par30_es_la_participacion_del_credito_en_mora():
    cartera = [credito("a", monto=300), credito("b", monto=100, mora=40, banda="B")]
    assert d.par30(cartera) == pytest.approx(0.25)
    bandas = d.morosidad_por_segmento(cartera)["banda"]
    assert bandas["A"]["par30"] == 0 and bandas["B"] == {"cartera_usd": 100.0, "par30": 1.0, "creditos": 1}


def test_par30_no_incluye_30_dias_exactos():
    assert d.par30([credito(mora=30)]) == 0
    assert d.par30([credito(mora=31)]) == 1
    assert d.par30([]) == 0


def test_tir_ajustada_solo_cambia_con_mora_mayor_a_90():
    def m(mora):
        return d.metricas([credito("a"), credito("b", mora=mora)], HOY, "x")
    assert m(90)["tir_ajustada_mora_anual"] == m(90)["tir_proyectada_anual"]
    assert m(91)["tir_ajustada_mora_anual"] < m(91)["tir_proyectada_anual"]


def test_perdida_esperada():
    assert d.perdida_esperada([credito(monto=1000, pd=0.1)]) == pytest.approx(1000 * 0.1 * 0.6)


def test_flujo_proyectado_12_meses_ponderado_por_pd():
    flujo = d.flujo_proyectado([credito(pd=0.1)], HOY)
    assert len(flujo) == 12 and flujo[0]["mes"] == "2026-12" and flujo[-1]["mes"] == "2027-11"
    assert flujo[1] == {"mes": "2027-01", "monto_usd": round(53.56 * 0.9, 2)}


def test_concentracion_agrupa_por_deudor():
    cartera = [credito(str(i), documento=str(i), monto=100) for i in range(20)]
    assert d.exposicion(cartera)["concentracion_top10"] == pytest.approx(0.5)
    for c in cartera:
        c["documento"] = "1"
    assert d.exposicion(cartera)["concentracion_top10"] == 1


def test_asignacion_por_apetito_exposicion_y_empate():
    fs = fondos()
    assert d.asignar_fondo(fs, [], "A", "1", 300) == "FON-01"
    assert d.asignar_fondo(fs, [credito(fondo_id="FON-01")], "A", "1", 300) == "FON-02"
    assert d.asignar_fondo(fs, [], "C", "1", 300) == "FON-03"
    assert d.asignar_fondo(fs, [credito(fondo_id="FON-03", banda="C")], "C", "1", 300) == "FON-04"
    assert d.asignar_fondo(fs, [], "D", "1", 300) == "FON-04"


def test_limite_banda_c_pasa_al_siguiente_fondo():
    fs = [{"fondo_id": "F1", "apetito": ["A", "C"], "capital_comprometido_usd": 10000},
          {"fondo_id": "F2", "apetito": ["A", "C"], "capital_comprometido_usd": 100000}]
    cartera = [credito(str(i), banda="C", documento=str(i), monto=400, fondo_id="F1") for i in range(6)]  # 2400 de 2500
    cartera.append(credito("z", monto=5000, documento="z", fondo_id="F2"))  # F1 sigue siendo el menos expuesto
    assert d.asignar_fondo(fs, cartera, "C", "n", 90) == "F1"
    assert d.asignar_fondo(fs, cartera, "C", "n", 200) == "F2"
    assert d.asignar_fondo(fs, cartera, "A", "n", 200) == "F1"


def test_limite_por_deudor_y_sin_fondo_elegible():
    fs = [{"fondo_id": "F1", "apetito": ["A"], "capital_comprometido_usd": 10000},
          {"fondo_id": "F2", "apetito": ["A"], "capital_comprometido_usd": 20000}]
    assert d.asignar_fondo(fs, [], "A", "1", 500) == "F1"
    assert d.asignar_fondo(fs, [], "A", "1", 501) == "F2"
    assert d.asignar_fondo(fs, [], "A", "1", 1001) is None


def test_escenario_neutro_igual_a_la_base_y_estres_peor():
    cartera = [credito(pd=0.4), credito("b", pd=0.1)]
    base = d.escenario(cartera, HOY)
    assert d.escenario(cartera, HOY, 1.0, 0.6) == base
    assert base["perdida_esperada_usd"] == d.perdida_esperada(cartera)
    assert base["flujo_caja_proyectado"] == d.flujo_proyectado(cartera, HOY)
    peor = d.escenario(cartera, HOY, 1.5, 0.7)
    assert peor["perdida_esperada_usd"] > base["perdida_esperada_usd"]
    assert peor["tir_ajustada_anual"] < base["tir_ajustada_anual"]
    assert d.escenario(cartera, HOY, 20, 1)["perdida_esperada_usd"] == 600  # pd limitada a 1


def test_cosechas():
    cartera = [credito("a", monto=300, desembolsado_en="2026-09-10T00:00:00.000Z"),
               credito("b", monto=100, desembolsado_en="2026-09-20T00:00:00.000Z"),
               credito("c", monto=200, desembolsado_en="2026-11-01T00:00:00.000Z")]
    periodos = [{"credito_id": "b", "desde": "2026-11-20", "hasta": "2026-12-05", "capital": 100}]
    sep, nov = d.cosechas(cartera, periodos, HOY)
    assert sep["cohorte"] == "2026-09" and sep["capital_desembolsado_usd"] == 400 and sep["creditos"] == 2
    assert [x["par30"] for x in sep["par30_por_mes"]] == [0, 0, 0.25, 0]
    assert nov["cohorte"] == "2026-11" and nov["par30_por_mes"] == [{"mes": 0, "par30": 0}, {"mes": 1, "par30": 0}]
