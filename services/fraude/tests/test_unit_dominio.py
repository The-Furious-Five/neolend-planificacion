import pytest

from fraude import dominio as d


def test_similitud_coseno():
    assert d.similitud_coseno([1, 2, 3], [1, 2, 3]) == pytest.approx(1)
    assert d.similitud_coseno([1, 0], [0, 1]) == pytest.approx(0)
    assert d.similitud_coseno([1, 0], [-2, 0]) == pytest.approx(-1)
    with pytest.raises(ValueError):
        d.similitud_coseno([0, 0], [1, 0])


@pytest.mark.parametrize("sim,robado,resultado,riesgo,reglas", [
    (0.95, False, "FRAUDE", 1.0, [d.BIO_COINCIDE]),
    (0.92, False, "FRAUDE", 1.0, [d.BIO_COINCIDE]),
    (0.88, False, "SOSPECHOSO", 0.7, [d.BIO_SIMILAR]),
    (0.85, False, "SOSPECHOSO", 0.7, [d.BIO_SIMILAR]),
    (0.5, False, "LIMPIO", 0.25, []),
    (-0.4, False, "LIMPIO", 0.0, []),
    (0.1, True, "FRAUDE", 1.0, [d.DOC_ROBADO]),
])
def test_tabla_de_reglas(sim, robado, resultado, riesgo, reglas):
    r = d.evaluar_reglas(sim, documento_robado=robado)
    assert (r["resultado"], r["puntaje_riesgo"], r["reglas_activadas"]) == (resultado, riesgo, reglas)


def test_velocidad_red_e_ilegible():
    assert d.evaluar_reglas(0, verificaciones_recientes=19)["resultado"] == "LIMPIO"
    r = d.evaluar_reglas(0, verificaciones_recientes=20)
    assert (r["resultado"], r["puntaje_riesgo"], r["reglas_activadas"]) == ("SOSPECHOSO", 0.6, [d.VELOCIDAD])
    assert d.evaluar_reglas(0, documentos_por_contacto=2)["resultado"] == "LIMPIO"
    assert d.evaluar_reglas(0, documentos_por_contacto=3)["puntaje_riesgo"] == 0.65
    assert d.evaluar_reglas(0, ilegible=True)["puntaje_riesgo"] == 0.5
    r = d.evaluar_reglas(0.95, verificaciones_recientes=20, ilegible=True)  # FRAUDE gana a SOSPECHOSO
    assert r["resultado"] == "FRAUDE" and len(r["reglas_activadas"]) == 3


def test_componente_conexa():
    g = {"a": ["t"], "t": ["a", "b"], "b": ["t"], "z": []}
    nodos, aristas = d.componente_conexa("a", g.get)
    assert nodos == {"a", "t", "b"} and aristas == {("a", "t"), ("b", "t")}


def test_enmascarar_y_percentil():
    assert d.enmascarar("10000004") == "*****004"
    assert d.percentil(list(range(1, 101)), 0.95) == 95 and d.percentil([], 0.95) == 0
