"""Consumidor del bus (`POST /v1/eventos/entrantes`): CursoCompletado, DesembolsoRealizado y DesembolsoFallido.
Idempotente por `evento_id`. 2xx = procesado o ignorado a propósito; 4xx = contrato inválido (DLQ);
5xx = error transitorio (el bus reintenta)."""
from __future__ import annotations

from fastapi import APIRouter, Body, Depends

from neolend_common.contratos import ContratoInvalido

from .api import servicio
from .errores import ErrorAPI
from .event_store import ConflictoConcurrencia
from .servicio import ServicioSolicitudes

router = APIRouter()


@router.post("/v1/eventos/entrantes", tags=["eventos"])
def recibir_evento(evento: dict = Body(...), srv: ServicioSolicitudes = Depends(servicio)):
    try:
        resultado = srv.consumir(evento)
    except ContratoInvalido as e:
        raise ErrorAPI(400, "EVENTO_INVALIDO", str(e)) from e
    except ConflictoConcurrencia as e:  # transitorio: que el bus reintente (un 409 lo mandaría a la DLQ)
        raise ErrorAPI(503, "CONFLICTO_CONCURRENCIA", str(e)) from e
    return {"evento_id": evento.get("evento_id"), "resultado": resultado}
