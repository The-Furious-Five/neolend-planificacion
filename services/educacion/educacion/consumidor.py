"""POST /v1/eventos/entrantes: el bus entrega ScoreCalculado (suscripciones.json). Idempotente por evento_id."""
from fastapi import APIRouter, Request

from neolend_common.contratos import ContratoInvalido
from neolend_common.eventos import validar_evento
from neolend_common.tiempo import ahora_iso

from .api import error

router = APIRouter()


@router.post("/v1/eventos/entrantes")
def recibir(evento: dict, request: Request):
    st = request.app.state
    try:
        validar_evento(evento)
    except (ContratoInvalido, KeyError) as e:
        return error(400, "EVENTO_INVALIDO", str(e))  # 4xx -> DLQ
    if evento["tipo"] != "ScoreCalculado":
        return {"estado": "IGNORADO"}
    with st.lock, st.db as con:
        if con.execute("SELECT 1 FROM eventos_procesados WHERE evento_id=?", (evento["evento_id"],)).fetchone():
            return {"estado": "DUPLICADO"}
        con.execute("INSERT INTO eventos_procesados VALUES (?,?)", (evento["evento_id"], ahora_iso()))
    return {"estado": "PROCESADO"}
