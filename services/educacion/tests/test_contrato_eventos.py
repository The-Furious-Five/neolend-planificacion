from neolend_common.eventos import validar_evento


def test_curso_completado_cumple_el_contrato(cliente, bus):
    for n in (1, 2, 3):
        cliente.post(f"/v1/cursos/CUR-002/lecciones/{n}/completar", json={"documento_numero": "10000006"})
    r = cliente.post("/v1/cursos/CUR-002/evaluacion", json={"documento_numero": "10000006", "respuestas": [0, 1, 0]})
    assert r.json()["evento_publicado"] is True
    (evento,) = bus.de_tipo("CursoCompletado")
    validar_evento(evento)  # lanza ContratoInvalido si no cumple
    assert evento["region"] == "region-a"
