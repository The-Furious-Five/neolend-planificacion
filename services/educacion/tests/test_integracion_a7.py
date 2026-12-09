import copy

from neolend_common.contratos import cargar_json
from neolend_common.eventos import ejemplo, nuevo_evento

BRUNO, FABIO = "10000002", "10000006"


def score_calculado(doc, calculado_en="2026-12-08T23:30:00.000Z", shap=None):
    """ScoreCalculado válido con la explicación SHAP real de resultados_esperados.json."""
    base = ejemplo("ScoreCalculado")["datos"]
    esperado = cargar_json("datos-prueba/resultados_esperados.json")["personas"][doc]["scoring_v1"]
    datos = copy.deepcopy(base)
    datos.update(documento_numero=doc, variables_entrada=esperado["variables_entrada"],
                 explicacion_shap=shap or esperado["explicacion_shap"], puntaje=esperado["puntaje"],
                 banda=esperado["banda"], probabilidad_incumplimiento=esperado["probabilidad_incumplimiento"],
                 calculado_en=calculado_en)
    return nuevo_evento("ScoreCalculado", "scoring", datos, correlacion_id=datos["solicitud_id"])


def test_recomendaciones_bruno(cliente):
    r = cliente.post("/v1/eventos/entrantes", json=score_calculado(BRUNO))
    assert r.status_code == 200 and r.json()["estado"] == "PROCESADO"
    j = cliente.get(f"/v1/estudiantes/{BRUNO}/recomendaciones").json()
    assert [f["variable"] for f in j["factores_riesgo"]] == ["buro_moras_12m", "buro_puntaje_norm", "servicios_puntualidad"]
    assert [c["curso_id"] for c in j["recomendaciones"]] == ["CUR-002", "CUR-001"]
    assert j["recomendaciones"][0]["titulo"] == "Crédito responsable"
    assert j["recomendaciones"][0]["motivos"] == ["buro_moras_12m", "buro_puntaje_norm"]


def test_recomendaciones_omite_cursos_aprobados(cliente):
    cliente.post("/v1/eventos/entrantes", json=score_calculado(BRUNO))
    for n in (1, 2, 3):
        cliente.post(f"/v1/cursos/CUR-002/lecciones/{n}/completar", json={"documento_numero": BRUNO})
    cliente.post("/v1/cursos/CUR-002/evaluacion", json={"documento_numero": BRUNO, "respuestas": [0, 1, 0]})
    j = cliente.get(f"/v1/estudiantes/{BRUNO}/recomendaciones").json()
    assert [c["curso_id"] for c in j["recomendaciones"]] == ["CUR-001"]


def test_un_score_viejo_no_pisa_al_nuevo(cliente):
    cliente.post("/v1/eventos/entrantes", json=score_calculado(BRUNO, "2026-12-08T23:30:00.000Z"))
    viejo = [{"variable": "ecommerce_devoluciones", "valor": 0.4, "contribucion": 2.0, "efecto": "AUMENTA_RIESGO"}]
    ev = score_calculado(BRUNO, "2026-12-01T10:00:00.000Z")
    ev["datos"]["explicacion_shap"] = [viejo[0]] + [x for x in ev["datos"]["explicacion_shap"] if x["variable"] != "ecommerce_devoluciones"]
    assert cliente.post("/v1/eventos/entrantes", json=ev).status_code == 200
    j = cliente.get(f"/v1/estudiantes/{BRUNO}/recomendaciones").json()
    assert j["factores_riesgo"][0]["variable"] == "buro_moras_12m"


def test_sin_score_recomienda_el_catalogo(cliente):
    j = cliente.get(f"/v1/estudiantes/{FABIO}/recomendaciones").json()
    assert j["factores_riesgo"] == [] and [c["curso_id"] for c in j["recomendaciones"]] == ["CUR-001", "CUR-002", "CUR-003"]


def test_reto_semanal_suma_30_una_sola_vez(cliente):
    def leccion(curso, n, fecha):
        return cliente.post(f"/v1/cursos/{curso}/lecciones/{n}/completar", json={"documento_numero": FABIO, "fecha": fecha}).json()

    r1 = leccion("CUR-001", 1, "2026-12-07")
    assert r1["puntos_totales"] == 10 and r1["reto_semanal"]["cumplido"] is False
    r2 = leccion("CUR-001", 2, "2026-12-08")
    assert r2["puntos_totales"] == 10 + 10 + 30 and r2["reto_semanal"] == {
        "semana": "2026-W50", "lecciones": 2, "meta": 2, "cumplido": True, "puntos": 30}
    assert leccion("CUR-001", 3, "2026-12-09")["puntos_totales"] == 60   # 3.ª lección de la semana: no repite el bono
    assert leccion("CUR-001", 3, "2026-12-09")["puntos_totales"] == 60   # repetir lección: nada
    leccion("CUR-002", 1, "2026-12-14")  # semana siguiente, 1 lección: aún no
    assert leccion("CUR-002", 2, "2026-12-15")["puntos_totales"] == 60 + 20 + 30
    p = cliente.get(f"/v1/estudiantes/{FABIO}/progreso").json()
    assert p["puntos_totales"] == 110 and p["retos_semanales"] == ["2026-W50", "2026-W51"]


def test_ranking_por_zona(cliente):
    # ANA URBANA, BRUNO PERIURBANA, ELENA RURAL (personas.json)
    cliente.post("/v1/cursos/CUR-001/lecciones/1/completar", json={"documento_numero": "10000001"})
    cliente.post("/v1/cursos/CUR-001/lecciones/1/completar", json={"documento_numero": BRUNO})
    cliente.post("/v1/cursos/CUR-001/lecciones/2/completar", json={"documento_numero": BRUNO})
    cliente.post("/v1/cursos/CUR-001/lecciones/1/completar", json={"documento_numero": "10000005"})
    filas = cliente.get("/v1/ranking", params={"zona": "PERIURBANA"}).json()["ranking"]
    assert len(filas) == 1 and filas[0]["documento"].endswith("0002") and filas[0]["zona"] == "PERIURBANA"
    zonas = {z["zona"]: z for z in cliente.get("/v1/ranking/zonas").json()["zonas"]}
    assert zonas["PERIURBANA"]["puntos_totales"] == 20 + 30 and zonas["URBANA"]["estudiantes"] == 1
    assert [z["zona"] for z in cliente.get("/v1/ranking/zonas").json()["zonas"]][0] == "PERIURBANA"
    assert cliente.get("/v1/ranking", params={"zona": "LUNAR"}).status_code == 422


def test_score_viejo_del_mismo_segundo_con_otro_formato_no_pisa(cliente):
    """calculado_en admite fracción opcional: 23:30:00Z es ANTERIOR a 23:30:00.500Z (no se compara como texto)."""
    cliente.post("/v1/eventos/entrantes", json=score_calculado(BRUNO, "2026-12-08T23:30:00.500Z"))
    viejo = score_calculado(BRUNO, "2026-12-08T23:30:00Z")
    viejo["datos"]["explicacion_shap"] = [
        {**x, "contribucion": 5.0 if x["variable"] == "ecommerce_devoluciones" else x["contribucion"]} for x in viejo["datos"]["explicacion_shap"]]
    assert cliente.post("/v1/eventos/entrantes", json=viejo).status_code == 200
    j = cliente.get(f"/v1/estudiantes/{BRUNO}/recomendaciones").json()
    assert j["factores_riesgo"][0]["variable"] == "buro_moras_12m"


def test_score_mas_nuevo_si_reemplaza(cliente):
    cliente.post("/v1/eventos/entrantes", json=score_calculado(BRUNO, "2026-12-08T23:30:00.000Z"))
    nuevo = score_calculado(BRUNO, "2026-12-09T10:00:00.000Z")
    nuevo["datos"]["explicacion_shap"] = [
        {**x, "contribucion": 5.0 if x["variable"] == "ecommerce_devoluciones" else x["contribucion"]} for x in nuevo["datos"]["explicacion_shap"]]
    cliente.post("/v1/eventos/entrantes", json=nuevo)
    j = cliente.get(f"/v1/estudiantes/{BRUNO}/recomendaciones").json()
    assert j["factores_riesgo"][0]["variable"] == "ecommerce_devoluciones"
    assert [c["curso_id"] for c in j["recomendaciones"]][0] == "CUR-003"
