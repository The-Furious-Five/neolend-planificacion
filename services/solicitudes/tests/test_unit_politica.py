"""T1: política POL-2026-12 y precio (funciones puras)."""
import pytest

from fabricas import ALIAS, esperado
from solicitudes import dominio as d


@pytest.mark.parametrize("alias", ALIAS)
def test_decision_v1_de_las_8_personas(alias):
    e = esperado(alias)
    scoring = e["scoring_v1"]
    decision = d.decidir(e["solicitud_demo"]["monto_usd"], e["fraude"], scoring)
    assert decision.decision == e["decision_v1"]["decision"]
    assert decision.motivos == e["decision_v1"]["motivos"]
    assert decision.tipo == e["decision_v1"]["tipo"]


@pytest.mark.parametrize("alias", [a for a in ALIAS if esperado(a)["decision_v1"]["decision"] == "APROBADA"])
def test_tasa_y_cuota_de_las_aprobadas(alias):
    e = esperado(alias)
    tasa = d.tasa_para(e["scoring_v1"]["banda"], 0)
    assert tasa == e["decision_v1"]["tasa_mensual"]
    assert d.cuota_para(e["solicitud_demo"]["monto_usd"], tasa, e["solicitud_demo"]["plazo_meses"]) == e["decision_v1"]["cuota_mensual"]


def test_cuota_de_ana_es_53_56():
    assert d.cuota_para(300, d.tasa_para("A", 0), 6) == 53.56


@pytest.mark.parametrize("banda,cursos,tasa", [
    ("A", 0, 0.02), ("A", 1, 0.019), ("A", 3, 0.017), ("A", 10, 0.017),
    ("B", 0, 0.03), ("C", 2, 0.038), ("D", 0, 0.05), ("D", 3, 0.047),
])
def test_tasa_para(banda, cursos, tasa):
    assert d.tasa_para(banda, cursos) == tasa


@pytest.mark.parametrize("banda", ["A", "B", "C", "D"])
@pytest.mark.parametrize("cursos", [0, 1, 2, 3, 4, 50])
def test_tasa_nunca_menor_que_el_minimo(banda, cursos):
    assert d.tasa_para(banda, cursos) >= 0.015


def test_tasa_banda_desconocida():
    with pytest.raises(ValueError):
        d.tasa_para("Z", 0)


def test_fraude_no_disponible_escala():
    decision = d.decidir(300, None, esperado("ANA")["scoring_v1"])
    assert (decision.decision, decision.motivos) == ("EN_REVISION", ["FRAUDE_NO_DISPONIBLE"])
    assert d.decidir(300, {"resultado": None}, esperado("ANA")["scoring_v1"]).motivos == ["FRAUDE_NO_DISPONIBLE"]


def test_scoring_no_disponible_escala():
    decision = d.decidir(300, esperado("ANA")["fraude"], None)
    assert (decision.decision, decision.motivos) == ("EN_REVISION", ["SCORING_NO_DISPONIBLE"])


def test_fraude_gana_aunque_no_haya_scoring():
    assert d.decidir(5000, {"resultado": "FRAUDE"}, None).motivos == ["FRAUDE_IDENTIDAD"]


def test_banda_d_con_otros_motivos_va_a_revision_en_orden():
    decision = d.decidir(900, {"resultado": "SOSPECHOSO"}, {"banda": "D", "puntaje": 400, "datos_degradados": True})
    assert decision.decision == "EN_REVISION"
    assert decision.motivos == ["MONTO_SUPERA_LIMITE_AUTOMATICO", "FRAUDE_SOSPECHOSO", "PUNTAJE_INSUFICIENTE", "DATOS_DEGRADADOS"]


def test_datos_degradados_con_puntaje_alto_no_escala():
    decision = d.decidir(200, {"resultado": "LIMPIO"}, {"banda": "A", "puntaje": 700, "datos_degradados": True})
    assert decision.decision == "APROBADA"


def test_limite_automatico_es_inclusivo_en_500():
    assert d.decidir(500, {"resultado": "LIMPIO"}, {"banda": "A", "puntaje": 800}).decision == "APROBADA"
    assert d.decidir(500.01, {"resultado": "LIMPIO"}, {"banda": "A", "puntaje": 800}).motivos == ["MONTO_SUPERA_LIMITE_AUTOMATICO"]


def test_documento_ilegible_va_a_revision_por_fraude_sospechoso():
    assert d.decidir_documento_ilegible(300).motivos == ["FRAUDE_SOSPECHOSO"]
    assert d.decidir_documento_ilegible(800).motivos == ["MONTO_SUPERA_LIMITE_AUTOMATICO", "FRAUDE_SOSPECHOSO"]
