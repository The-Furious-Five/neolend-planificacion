"""T5: consumidor CursoCompletado (tabla cursos, idempotente) -> variable cursos_educacion."""
import uuid

from neolend_common.eventos import ejemplo, nuevo_evento


def curso_completado(doc, total, curso="CUR-001"):
    return nuevo_evento("CursoCompletado", "educacion", {
        "documento_numero": doc, "curso_id": curso, "titulo": "Finanzas personales", "puntos_obtenidos": 100,
        "nivel_alcanzado": "BRONCE", "cursos_completados_total": total, "bonificacion_tasa_pp": 0.1,
        "completado_en": "2026-12-08T23:30:00.000Z"}, doc)


def evaluar_fabio(cliente):
    r = cliente.post("/v1/evaluaciones", json={"solicitud_id": f"SOL-{uuid.uuid4().hex[:12]}", "documento_numero": "10000006",
                                               "monto_usd": 450, "plazo_meses": 9})
    assert r.status_code == 200, r.text
    return r.json()


def test_fabio_v2_sin_curso_590_C_y_con_curso_624_B(cliente):
    assert cliente.post("/v1/modelos/desplegar", json={"version": "v2"}).status_code == 200
    assert cliente.post("/v1/modelos/activar", json={"color": "GREEN", "activado_por": "nicole", "motivo": "educación"}).status_code == 200
    antes = evaluar_fabio(cliente)
    assert (antes["puntaje"], antes["banda"]) == (590, "C")
    r = cliente.post("/v1/eventos/entrantes", json=curso_completado("10000006", 1))
    assert r.status_code == 200
    despues = evaluar_fabio(cliente)
    assert (despues["puntaje"], despues["banda"]) == (624, "B")
    assert despues["variables_entrada"]["cursos_educacion"] == 1.0
    # rollback -> v1: el curso no pondera (peso 0)
    cliente.post("/v1/modelos/rollback")
    v1 = evaluar_fabio(cliente)
    assert v1["modelo"]["version"] == "v1" and v1["puntaje"] == 586


def test_idempotente_por_evento_id(cliente):
    ev = curso_completado("10000006", 1)
    assert cliente.post("/v1/eventos/entrantes", json=ev).json()["estado"] == "PROCESADO"
    assert cliente.post("/v1/eventos/entrantes", json=ev).json()["estado"] == "DUPLICADO"
    assert cliente.app.state.servicio.cursos_de("10000006") == 1


def test_total_no_retrocede_y_se_limita_a_3_en_la_variable(cliente):
    for total in (2, 1, 5):
        cliente.post("/v1/eventos/entrantes", json=curso_completado("10000006", total))
    assert cliente.app.state.servicio.cursos_de("10000006") == 5
    assert evaluar_fabio(cliente)["variables_entrada"]["cursos_educacion"] == 3.0


def test_ejemplo_del_contrato_se_procesa(cliente):
    ev = ejemplo("CursoCompletado")
    assert cliente.post("/v1/eventos/entrantes", json=ev).status_code == 200
    doc = ev["datos"]["documento_numero"]
    assert cliente.app.state.servicio.cursos_de(doc) == ev["datos"]["cursos_completados_total"]


def test_tipo_no_suscrito_se_ignora_con_200(cliente):
    r = cliente.post("/v1/eventos/entrantes", json=ejemplo("PagoRegistrado"))
    assert r.status_code == 200 and r.json()["estado"] == "IGNORADO"


def test_evento_invalido_400_va_a_la_dlq(cliente):
    ev = curso_completado("10000006", 1)
    del ev["datos"]["curso_id"]
    r = cliente.post("/v1/eventos/entrantes", json=ev)
    assert r.status_code == 400 and r.json()["error"]["codigo"] == "EVENTO_INVALIDO"
