import pytest

from educacion import dominio as d


@pytest.fixture
def catalogo():
    return d.cargar_catalogo()


def test_catalogo_tiene_3_cursos_de_3_lecciones_y_3_preguntas(catalogo):
    assert [c["curso_id"] for c in catalogo["cursos"]] == ["CUR-001", "CUR-002", "CUR-003"]
    for c in catalogo["cursos"]:
        assert len(c["lecciones"]) == 3 and len(c["preguntas"]) == 3


def test_puntos_3_lecciones_mas_aprobar_son_80():
    assert d.puntos(lecciones_completadas=3, cursos_aprobados=0) == 30
    assert d.puntos(lecciones_completadas=3, cursos_aprobados=1) == 80


def test_niveles_por_puntos():
    assert d.nivel(0) == "BRONCE"
    assert d.nivel(149) == "BRONCE"
    assert d.nivel(150) == "PLATA"
    assert d.nivel(299) == "PLATA"
    assert d.nivel(300) == "ORO"


def test_dos_de_tres_no_aprueba(catalogo):
    curso = d.buscar_curso(catalogo, "CUR-001")
    r = d.calificar(curso, [2, 1, 2], catalogo["nota_minima_aprobacion"])
    assert r["correctas"] == 2 and r["nota"] == 0.67 and r["aprobado"] is False


def test_tres_de_tres_aprueba(catalogo):
    curso = d.buscar_curso(catalogo, "CUR-001")
    r = d.calificar(curso, [2, 1, 0], catalogo["nota_minima_aprobacion"])
    assert r["nota"] == 1.0 and r["aprobado"] is True
    assert r["detalle"] == [True, True, True]


def test_calificar_rechaza_cantidad_incorrecta_de_respuestas(catalogo):
    curso = d.buscar_curso(catalogo, "CUR-001")
    with pytest.raises(d.ErrorDominio) as e:
        d.calificar(curso, [2, 1], 0.7)
    assert e.value.codigo == "RESPUESTAS_INVALIDAS"


def test_insignias():
    assert d.insignias(0, 1) == []
    assert d.insignias(1, 1) == ["PRIMER_CURSO"]
    assert d.insignias(2, 2) == ["PRIMER_CURSO", "CONSTANTE"]
    assert d.insignias(3, 3) == ["PRIMER_CURSO", "CONSTANTE", "EXPERTO_FINANCIERO", "RACHA_3_DIAS"]
    assert d.insignias(0, 3) == ["RACHA_3_DIAS"]


def test_no_se_puede_rendir_sin_completar_las_lecciones():
    with pytest.raises(d.ErrorDominio) as e:
        d.verificar_puede_rendir({1, 2}, 3)
    assert e.value.codigo == "LECCIONES_PENDIENTES" and e.value.http == 409
    d.verificar_puede_rendir({1, 2, 3}, 3)  # no lanza


def test_bonificacion_tope_3_cursos():
    assert d.bonificacion_tasa_pp(1) == 0.1
    assert d.bonificacion_tasa_pp(3) == 0.3
    assert d.bonificacion_tasa_pp(5) == 0.3


def test_curso_publico_no_expone_respuestas(catalogo):
    pub = d.curso_publico(d.buscar_curso(catalogo, "CUR-001"))
    assert "correcta" not in str(pub)
    assert len(pub["lecciones"]) == 3 and pub["lecciones"][0]["contenido"]


def test_dia_de_fecha():
    assert d.dia_de("2026-12-08") == "2026-12-08"
    assert d.dia_de("2026-12-08T23:30:00Z") == "2026-12-08"
    with pytest.raises(d.ErrorDominio):
        d.dia_de("ayer")
