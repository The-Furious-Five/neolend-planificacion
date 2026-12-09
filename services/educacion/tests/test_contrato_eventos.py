from neolend_common.eventos import validar_evento


def test_curso_completado_cumple_el_contrato(cliente, bus):
    for n in (1, 2, 3):
        cliente.post(f"/v1/cursos/CUR-002/lecciones/{n}/completar", json={"documento_numero": "10000006"})
    r = cliente.post("/v1/cursos/CUR-002/evaluacion", json={"documento_numero": "10000006", "respuestas": [0, 1, 0]})
    assert r.json()["evento_publicado"] is True
    (evento,) = bus.de_tipo("CursoCompletado")
    validar_evento(evento)  # lanza ContratoInvalido si no cumple
    assert evento["region"] == "region-a"


def test_tres_cursos_publican_eventos_validos_y_coherentes(cliente, bus):
    respuestas = {"CUR-001": [2, 1, 0], "CUR-002": [0, 1, 0], "CUR-003": [1, 0, 0]}
    for curso, resp in respuestas.items():
        for n in (1, 2, 3):
            cliente.post(f"/v1/cursos/{curso}/lecciones/{n}/completar", json={"documento_numero": "10000006"})
        cliente.post(f"/v1/cursos/{curso}/evaluacion", json={"documento_numero": "10000006", "respuestas": resp})
    eventos = bus.de_tipo("CursoCompletado")
    assert len(eventos) == 3
    for i, ev in enumerate(eventos, start=1):
        validar_evento(ev)
        # contracts/README.md §1: sin solicitud ni crédito, correlacion_id = documento_numero
        assert ev["correlacion_id"] == ev["agregado_id"] == ev["datos"]["documento_numero"] == "10000006"
        assert ev["datos"]["cursos_completados_total"] == i and ev["datos"]["bonificacion_tasa_pp"] == 0.1
    assert round(sum(e["datos"]["bonificacion_tasa_pp"] for e in eventos), 2) == 0.3  # beneficio máximo
    assert len({e["evento_id"] for e in eventos}) == 3


def test_consumidor_acepta_el_ejemplo_oficial_de_score_calculado(cliente):
    from neolend_common.eventos import ejemplo
    r = cliente.post("/v1/eventos/entrantes", json=ejemplo("ScoreCalculado"))
    assert r.status_code == 200 and r.json()["estado"] == "PROCESADO"
    otro = ejemplo("CursoCompletado")  # tipo válido que no me toca: 2xx sin procesar
    r = cliente.post("/v1/eventos/entrantes", json=otro)
    assert r.status_code == 200 and r.json()["estado"] == "IGNORADO"
