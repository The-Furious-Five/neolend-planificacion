from educacion import dominio as d

SHAP_BRUNO = [
    {"variable": "buro_moras_12m", "valor": 4.0, "contribucion": 1.05, "efecto": "AUMENTA_RIESGO"},
    {"variable": "buro_puntaje_norm", "valor": 0.3273, "contribucion": 0.5568, "efecto": "AUMENTA_RIESGO"},
    {"variable": "servicios_puntualidad", "valor": 0.6, "contribucion": 0.4, "efecto": "AUMENTA_RIESGO"},
    {"variable": "ecommerce_devoluciones", "valor": 0.4, "contribucion": 0.36, "efecto": "AUMENTA_RIESGO"},
    {"variable": "sin_historial_buro", "valor": 0.0, "contribucion": -0.12, "efecto": "REDUCE_RIESGO"},
]


def test_top3_factores_de_riesgo_ordenados():
    top = d.factores_de_riesgo(SHAP_BRUNO)
    assert [f["variable"] for f in top] == ["buro_moras_12m", "buro_puntaje_norm", "servicios_puntualidad"]


def test_solo_cuentan_los_que_aumentan_el_riesgo():
    shap = [{"variable": "carga_cuota_ingreso", "valor": 0.1, "contribucion": -0.5, "efecto": "REDUCE_RIESGO"}]
    assert d.factores_de_riesgo(shap) == []


def test_recomendaciones_bruno():
    top = d.factores_de_riesgo(SHAP_BRUNO)
    assert d.cursos_recomendados(top) == [("CUR-002", ["buro_moras_12m", "buro_puntaje_norm"]), ("CUR-001", ["servicios_puntualidad"])]


def test_mapeo_de_la_tarea():
    assert d.CURSO_POR_VARIABLE["carga_cuota_ingreso"] == "CUR-002"
    assert d.CURSO_POR_VARIABLE["buro_moras_12m"] == "CUR-002"
    assert d.CURSO_POR_VARIABLE["servicios_puntualidad"] == "CUR-001"
    assert d.CURSO_POR_VARIABLE["ecommerce_devoluciones"] == "CUR-003"


def test_semana_iso():
    assert d.semana_de("2026-12-07") == d.semana_de("2026-12-13") == "2026-W50"
    assert d.semana_de("2026-12-14") == "2026-W51"


def test_reto_semanal():
    assert d.reto_cumplido(1) is False
    assert d.reto_cumplido(2) is True
