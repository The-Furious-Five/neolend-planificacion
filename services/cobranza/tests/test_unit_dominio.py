from datetime import date

from cobranza import dominio as d


def test_cronograma_ana():
    c = d.cronograma(300.0, 0.02, 6, date(2026, 12, 8))
    assert [x["cuota"] for x in c[:5]] == [53.56] * 5
    assert c[5]["cuota"] == 53.55  # la última ajusta el residuo
    assert round(sum(x["capital"] for x in c), 2) == 300.0
    assert c[-1]["saldo_despues"] == 0.0
    intereses = [x["interes"] for x in c]
    assert intereses == sorted(intereses, reverse=True) and len(set(intereses)) == 6
    assert c[0]["vence_en"] == "2027-01-07" and c[1]["vence_en"] == "2027-02-06"
    assert c[0] == {"numero": 1, "vence_en": "2027-01-07", "capital": 47.56, "interes": 6.0, "cuota": 53.56, "saldo_despues": 252.44}


def test_cronograma_elena_cuota():
    assert d.cronograma(250.0, 0.02, 6, date(2026, 12, 8))[0]["cuota"] == 44.63


def test_cronograma_numeracion_inicial():
    c = d.cronograma(100.0, 0.02, 3, date(2027, 1, 1), primer_numero=4)
    assert [x["numero"] for x in c] == [4, 5, 6]


def test_reglas_por_dia():
    esperado = {-3: [(-3, "WHATSAPP", "PREVENTIVO_3_DIAS")], 0: [(0, "SMS", "VENCE_HOY")],
                1: [(1, "WHATSAPP", "MORA_TEMPRANA"), (1, "EMAIL", "MORA_TEMPRANA")],
                7: [(7, "SMS", "MORA_7_DIAS")], 15: [(15, "EMAIL", "AVISO_FORMAL")], 30: [(30, "EMAIL", "PRE_REPORTE_BURO")]}
    enviados = set()
    for dia in (-3, 0, 1, 7, 15, 30):
        nuevos = d.recordatorios_pendientes(dia, enviados)
        assert nuevos == esperado[dia]
        enviados |= {(u, c) for u, c, _ in nuevos}


def test_salto_de_menos5_a_mas8_sin_duplicar():
    enviados = set()
    assert d.recordatorios_pendientes(-5, enviados) == []
    nuevos = d.recordatorios_pendientes(8, enviados)
    assert sorted({u for u, _, _ in nuevos}) == [-3, 0, 1, 7]
    enviados |= {(u, c) for u, c, _ in nuevos}
    assert d.recordatorios_pendientes(8, enviados) == []


def test_regla_extra_riesgo():
    assert d.recordatorios_pendientes(-5, set(), extra_riesgo=True) == [(-5, "WHATSAPP", "PREVENTIVO_5_DIAS")]


def test_tramos_mora():
    assert [d.tramo_mora(x) for x in (0, 1, 30, 31, 60, 61, 90, 91, 400)] == [None, "1-30", "1-30", "31-60", "31-60", "61-90", "61-90", "90+", "90+"]


def test_division_acuerdo_suma_exacta():
    for total, n in ((107.12, 3), (53.56, 7), (100.0, 12), (0.05, 2)):
        partes = d.dividir_monto(total, n)
        assert len(partes) == n and round(sum(partes), 2) == total
    assert d.dividir_monto(107.12, 3) == [35.71, 35.71, 35.70]


def test_bonificacion_minimo_y_tope():
    assert d.tasa_bonificada(0.02, 0) == 0.019
    assert d.tasa_bonificada(0.0155, 0) == 0.015
    assert d.tasa_bonificada(0.015, 1) == 0.015
    assert d.tasa_bonificada(0.04, 3) == 0.04


def test_estrategia_determinista_y_balanceada():
    ids = [f"CRE-{i:012x}" for i in range(400)]
    asignadas = [d.estrategia_de(x) for x in ids]
    assert asignadas == [d.estrategia_de(x) for x in ids]
    assert 150 < asignadas.count("CHAMPION") < 250
    assert d.tono_de("C") == "FIRME" and d.tono_de("A") == "AMABLE"


def test_moratorio_con_tope():
    assert d.moratorio(53.56, 0) == 0.0
    assert d.moratorio(53.56, 10) == 0.54
    assert d.moratorio(100.0, 30) == d.moratorio(100.0, 90) == 3.0


def test_imputacion_moratorio_interes_capital():
    assert d.imputar(2.0, 1.0, 6.0, 47.56) == (1.0, 1.0, 0.0, 0.0)
    assert d.imputar(10.0, 1.0, 6.0, 47.56) == (1.0, 6.0, 3.0, 0.0)
    assert d.imputar(60.0, 1.0, 6.0, 47.56) == (1.0, 6.0, 47.56, 5.44)


def test_archivo_buro_ancho_fijo():
    regs = [{"credito_id": "CRE-0a1b2c3d4e5f", "documento_numero": "10000001", "saldo": 252.44, "dias_mora_max": 12,
             "dias_mora_actual": 12, "estado": "EN_MORA"}]
    texto = d.archivo_buro("2026-12", regs)
    lineas = texto.splitlines()
    assert all(len(x) == d.ANCHO_BURO for x in lineas) and len(lineas) == 3
    assert lineas[0].startswith("H202612000001000001")
    assert lineas[1] == "DCRE-0a1b2c3d4e5f000010000001000000025244" + "0012" + "EN_MORA   "
    assert lineas[2].startswith("T000001000000000025244")


def test_mensaje_en_espanol():
    m = d.mensaje("PREVENTIVO_3_DIAS", None, 53.56, "2027-01-07", -3)
    assert "53.56 USD" in m and "07/01/2027" in m
