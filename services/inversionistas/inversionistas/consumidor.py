"""POST /v1/eventos/entrantes: alimenta el modelo de lectura (idempotente por evento_id)."""
from fastapi import APIRouter, Request

from neolend_common.contratos import ContratoInvalido
from neolend_common.eventos import validar_evento

from . import proyeccion
from .api import error

router = APIRouter()


@router.post("/v1/eventos/entrantes")
def eventos_entrantes(evento: dict, request: Request):
    st = request.app.state
    if evento.get("tipo") not in proyeccion.TIPOS:
        return {"estado": "IGNORADO"}
    try:
        validar_evento(evento)
    except ContratoInvalido as e:
        return error(400, "EVENTO_INVALIDO", str(e))  # 4xx -> DLQ del bus
    with st.lock:
        estado = proyeccion.procesar(st.db, evento)
    if estado == "PROCESADO":
        st.notificador.notificar()
    return {"estado": estado}
