"""POST /v1/eventos/entrantes: consumidor de CursoCompletado (SPEC §4). Idempotente por evento_id.
2xx = procesado o ignorado a propósito; 400 = contrato inválido (DLQ); 5xx = el bus reintenta."""
from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse

from neolend_common.contratos import ContratoInvalido
from neolend_common.eventos import validar_evento
from neolend_common.tiempo import ahora_iso

router = APIRouter()
TIPOS = {"CursoCompletado"}


@router.post("/v1/eventos/entrantes")
def eventos_entrantes(request: Request, evento: dict = Body(...)):
    if evento.get("tipo") not in TIPOS:
        return {"estado": "IGNORADO"}
    try:
        validar_evento(evento)
    except ContratoInvalido as e:
        return JSONResponse(status_code=400, content={"error": {"codigo": "EVENTO_INVALIDO", "mensaje": str(e)[:500]}})
    svc = request.app.state.servicio
    with svc.db_lock:
        db = svc.db
        if db.execute("SELECT 1 FROM eventos_procesados WHERE evento_id = ?", (evento["evento_id"],)).fetchone():
            return {"estado": "DUPLICADO"}
        datos = evento["datos"]
        ahora = ahora_iso()
        db.execute("""INSERT INTO cursos (documento, cursos_completados_total, actualizado_en) VALUES (?, ?, ?)
                      ON CONFLICT(documento) DO UPDATE SET
                        cursos_completados_total = MAX(cursos_completados_total, excluded.cursos_completados_total),
                        actualizado_en = excluded.actualizado_en""",
                   (datos["documento_numero"], int(datos["cursos_completados_total"]), ahora))
        db.execute("INSERT INTO eventos_procesados (evento_id, procesado_en) VALUES (?, ?)", (evento["evento_id"], ahora))
        db.commit()
    return {"estado": "PROCESADO"}
