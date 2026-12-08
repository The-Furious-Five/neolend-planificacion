FABIO = "10000006"


def completar_lecciones(cliente, doc, curso="CUR-001", fecha=None):
    for n in (1, 2, 3):
        body = {"documento_numero": doc}
        if fecha:
            body["fecha"] = fecha
        r = cliente.post(f"/v1/cursos/{curso}/lecciones/{n}/completar", json=body)
        assert r.status_code == 200, r.text
    return r.json()


def test_catalogo_sin_respuestas(cliente):
    r = cliente.get("/v1/cursos")
    assert r.status_code == 200
    assert len(r.json()["cursos"]) == 3
    assert "correcta" not in r.text
    d = cliente.get("/v1/cursos/CUR-001")
    assert d.status_code == 200 and "correcta" not in d.text
    assert len(d.json()["preguntas"]) == 3


def test_curso_inexistente_404(cliente):
    r = cliente.get("/v1/cursos/CUR-999")
    assert r.status_code == 404 and r.json()["error"]["codigo"] == "CURSO_NO_ENCONTRADO"


def test_leccion_inexistente_404(cliente):
    r = cliente.post("/v1/cursos/CUR-001/lecciones/4/completar", json={"documento_numero": FABIO})
    assert r.status_code == 404 and r.json()["error"]["codigo"] == "LECCION_NO_ENCONTRADA"


def test_documento_invalido_422(cliente):
    r = cliente.post("/v1/cursos/CUR-001/lecciones/1/completar", json={"documento_numero": "abc"})
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "DATOS_INVALIDOS"


def test_leccion_suma_10_una_sola_vez(cliente):
    r1 = cliente.post("/v1/cursos/CUR-001/lecciones/1/completar", json={"documento_numero": FABIO}).json()
    r2 = cliente.post("/v1/cursos/CUR-001/lecciones/1/completar", json={"documento_numero": FABIO}).json()
    for r in (r1, r2):
        assert {k: r[k] for k in ("puntos_totales", "nivel", "lecciones_completadas")} == {"puntos_totales": 10, "nivel": "BRONCE", "lecciones_completadas": [1]}


def test_evaluacion_sin_lecciones_409(cliente, bus):
    cliente.post("/v1/cursos/CUR-001/lecciones/1/completar", json={"documento_numero": FABIO})
    r = cliente.post("/v1/cursos/CUR-001/evaluacion", json={"documento_numero": FABIO, "respuestas": [2, 1, 0]})
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "LECCIONES_PENDIENTES"
    assert bus.de_tipo("CursoCompletado") == []


def test_fabio_completa_cur001_publica_un_curso_completado(cliente, bus):
    completar_lecciones(cliente, FABIO)
    mal = cliente.post("/v1/cursos/CUR-001/evaluacion", json={"documento_numero": FABIO, "respuestas": [2, 1, 2]})
    assert mal.status_code == 200 and mal.json()["aprobado"] is False and mal.json()["evento_publicado"] is False
    r = cliente.post("/v1/cursos/CUR-001/evaluacion", json={"documento_numero": FABIO, "respuestas": [2, 1, 0]})
    assert r.status_code == 200, r.text
    j = r.json()
    # 3 lecciones (30) + aprobar (50) = 80 de la SPEC, + 30 del reto semanal de A7 (las 3 lecciones caen en la misma semana)
    assert j["aprobado"] is True and j["nota"] == 1.0 and j["puntos_totales"] == 80 + 30
    assert j["nivel"] == "BRONCE" and j["insignias"] == ["PRIMER_CURSO"] and j["evento_publicado"] is True
    eventos = bus.de_tipo("CursoCompletado")
    assert len(eventos) == 1
    datos = eventos[0]["datos"]
    assert datos["documento_numero"] == FABIO and datos["curso_id"] == "CUR-001"
    assert datos["cursos_completados_total"] == 1 and datos["bonificacion_tasa_pp"] == 0.1
    assert datos["puntos_obtenidos"] == 80 and datos["nivel_alcanzado"] == "BRONCE"
    assert eventos[0]["correlacion_id"] == FABIO and eventos[0]["fuente"] == "educacion"
    # repetir el curso: no publica otro ni vuelve a dar los 50 puntos
    r2 = cliente.post("/v1/cursos/CUR-001/evaluacion", json={"documento_numero": FABIO, "respuestas": [2, 1, 0]}).json()
    assert r2["aprobado"] is True and r2["evento_publicado"] is False and r2["puntos_totales"] == 80 + 30
    assert len(bus.de_tipo("CursoCompletado")) == 1


def test_tres_cursos_oro_no_y_bonificacion(cliente, bus):
    respuestas = {"CUR-001": [2, 1, 0], "CUR-002": [0, 1, 0], "CUR-003": [1, 0, 0]}
    for i, (curso, resp) in enumerate(respuestas.items()):
        completar_lecciones(cliente, FABIO, curso, fecha=f"2026-12-0{i + 1}")
        assert cliente.post(f"/v1/cursos/{curso}/evaluacion", json={"documento_numero": FABIO, "respuestas": resp}).json()["aprobado"]
    p = cliente.get(f"/v1/estudiantes/{FABIO}/progreso").json()
    assert p["puntos_totales"] == 240 + 30 and p["nivel"] == "PLATA"  # 3 × 80 + un reto semanal (A7): 1 a 3 de dic. son la misma semana
    assert p["cursos_completados"] == ["CUR-001", "CUR-002", "CUR-003"]
    assert p["bonificacion_tasa_pp"] == 0.3
    assert p["insignias"] == ["PRIMER_CURSO", "CONSTANTE", "EXPERTO_FINANCIERO", "RACHA_3_DIAS"]
    assert [e["datos"]["cursos_completados_total"] for e in bus.de_tipo("CursoCompletado")] == [1, 2, 3]


def test_progreso_de_estudiante_sin_actividad(cliente):
    p = cliente.get("/v1/estudiantes/10000001/progreso").json()
    assert p["puntos_totales"] == 0 and p["nivel"] == "BRONCE" and p["insignias"] == [] and p["bonificacion_tasa_pp"] == 0


def test_ranking_ordena_por_puntos(cliente):
    completar_lecciones(cliente, FABIO)
    cliente.post("/v1/cursos/CUR-001/evaluacion", json={"documento_numero": FABIO, "respuestas": [2, 1, 0]})  # 80 + 30 reto (A7)
    cliente.post("/v1/cursos/CUR-002/lecciones/1/completar", json={"documento_numero": "10000001"})  # 10
    completar_lecciones(cliente, "10000002", "CUR-003")  # 30 + 30 reto (A7)
    r = cliente.get("/v1/ranking", params={"limite": 10})
    assert r.status_code == 200
    filas = r.json()["ranking"]
    assert [f["puntos_totales"] for f in filas] == [110, 60, 10]
    assert [f["posicion"] for f in filas] == [1, 2, 3]
    assert filas[0]["documento"].endswith("0006")
    assert len(cliente.get("/v1/ranking", params={"limite": 2}).json()["ranking"]) == 2


def test_academia_html_sin_respuestas(cliente):
    r = cliente.get("/academia")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert "Academia" in r.text and "correcta" not in r.text


def test_consumidor_acepta_e_ignora_duplicados(cliente):
    from neolend_common.eventos import ejemplo
    ev = ejemplo("ScoreCalculado")
    assert cliente.post("/v1/eventos/entrantes", json=ev).status_code == 200
    r = cliente.post("/v1/eventos/entrantes", json=ev)
    assert r.status_code == 200 and r.json()["estado"] == "DUPLICADO"
    assert cliente.post("/v1/eventos/entrantes", json={"tipo": "x"}).status_code == 400
