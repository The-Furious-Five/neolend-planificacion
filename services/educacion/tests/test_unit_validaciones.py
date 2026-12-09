"""Revisión de T6/A7: validaciones de entrada y coherencia con el catálogo del contrato."""
import pytest

from educacion import dominio as d


@pytest.mark.parametrize("fecha", ["2026-13-45", "2026-02-30", "2026-12-08basura", "08/12/2026", "", "ayer"])
def test_dia_de_rechaza_fechas_invalidas(fecha):
    with pytest.raises(d.ErrorDominio) as e:
        d.dia_de(fecha)
    assert e.value.http == 422 and e.value.codigo == "DATOS_INVALIDOS"


def test_dia_de_acepta_fecha_y_fecha_hora_utc():
    assert d.dia_de("2026-12-08") == "2026-12-08"
    assert d.dia_de("2026-12-08T23:30:00.123Z") == "2026-12-08"
    assert d.dia_de("2026-12-08T23:30:00-04:00") == "2026-12-09"  # se normaliza a UTC


def test_calificar_rechaza_opcion_inexistente():
    curso = d.buscar_curso(d.cargar_catalogo(), "CUR-001")
    for respuestas in ([7, 1, 0], [2, 1, -1]):
        with pytest.raises(d.ErrorDominio) as e:
            d.calificar(curso, respuestas, 0.7)
        assert e.value.codigo == "RESPUESTAS_INVALIDAS" and e.value.http == 422


def test_minimo_de_aciertos_para_aprobar():
    assert d.minimo_correctas(3, 0.7) == 3
    assert d.minimo_correctas(10, 0.7) == 7
    assert d.minimo_correctas(3, 2 / 3) == 2


def test_constantes_coinciden_con_el_catalogo_del_contrato():
    cat = d.cargar_catalogo()
    for c in cat["cursos"]:
        assert c["puntos_por_leccion"] == d.PUNTOS_POR_LECCION
        assert c["puntos_por_aprobar"] == d.PUNTOS_POR_APROBAR
        assert set(d.CONTENIDO_LECCIONES[c["curso_id"]]) and len(d.CONTENIDO_LECCIONES[c["curso_id"]]) == len(c["lecciones"])
    assert dict(d.NIVELES) == cat["niveles"]
    assert cat["bonificacion_tasa_pp_por_curso"] == d.BONIFICACION_POR_CURSO
    assert cat["max_cursos_con_beneficio"] == d.MAX_CURSOS_CON_BENEFICIO
