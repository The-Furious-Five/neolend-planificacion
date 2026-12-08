"""POST /v1/eventos/entrantes: consume CreditoAprobado (idempotente por evento_id y por credito_id)."""
from fastapi import APIRouter, BackgroundTasks, Request

from neolend_common.contratos import ContratoInvalido
from neolend_common.eventos import validar_evento

from . import servicio
from .api import error

router = APIRouter()


@router.post("/v1/eventos/entrantes")
def eventos_entrantes(evento: dict, request: Request, tareas: BackgroundTasks):
    st = request.app.state
    if evento.get("tipo") != "CreditoAprobado":
        return {"estado": "IGNORADO"}
    try:
        validar_evento(evento)
    except ContratoInvalido as e:
        return error(400, "EVENTO_INVALIDO", str(e))  # 4xx -> DLQ del bus
    des_id = servicio.registrar_credito(st, evento)
    if des_id is None:
        return {"estado": "DUPLICADO"}
    if st.config.procesamiento_sincrono:
        servicio.ejecutar(st, des_id)
    else:  # los reintentos pueden tardar segundos: no bloquear la entrega del bus
        tareas.add_task(servicio.ejecutar, st, des_id)
    return {"estado": "ACEPTADO", "desembolso_id": des_id}
