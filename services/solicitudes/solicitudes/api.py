"""Rutas HTTP del servicio (SPEC §4). Las rutas solo traducen HTTP ⇄ casos de uso; la lógica vive en
`servicio`, `comandos` (escritura), `consultas` (lectura) y `dominio`."""
from __future__ import annotations

import asyncio
import json
import time
from typing import Literal

from fastapi import APIRouter, Body, Depends, Header, Query, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from neolend_common.personas import cargar_personas

from . import dominio as d
from .consultas import Consultas
from .errores import ErrorAPI
from .servicio import ServicioSolicitudes

router = APIRouter()

ESTADOS_FIN_STREAM = d.ESTADOS_FINALES
INTERVALO_STREAM_S = 0.25
DURACION_MAXIMA_STREAM_S = 600
LATIDO_STREAM_S = 15


def servicio(request: Request) -> ServicioSolicitudes:
    return request.app.state.servicio


def consultas(request: Request) -> Consultas:
    return request.app.state.consultas


def _no_encontrada(solicitud_id: str) -> ErrorAPI:
    return ErrorAPI(404, "SOLICITUD_NO_ENCONTRADA", f"No existe la solicitud {solicitud_id}")


# ------------------------------------------------------------------------------------ modelos
class PeticionAsignacion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    analista_id: str = Field(min_length=1, max_length=80)


class PeticionDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    analista_id: str = Field(min_length=1, max_length=80)
    decision: Literal["APROBAR", "RECHAZAR"]
    comentario: str | None = Field(default=None, max_length=1000)


class PeticionComercio(BaseModel):
    model_config = ConfigDict(extra="forbid")
    documento_numero: str = Field(pattern=r"^\d{6,12}$")
    monto_usd: float = Field(ge=50, le=5000)
    plazo_meses: int = Field(default=6, ge=1, le=24)
    telefono: str | None = None
    email: str | None = None
    documento_imagen_base64: str | None = None


# -------------------------------------------------------------------------------- solicitudes
@router.post("/v1/solicitudes", tags=["solicitudes"], status_code=202,
             summary="Crea una solicitud (202 en modo asíncrono; 200 con el estado final en modo síncrono)")
def crear_solicitud(cuerpo: dict = Body(...), idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
                    srv: ServicioSolicitudes = Depends(servicio)):
    r = srv.solicitar(cuerpo, idempotency_key)
    return JSONResponse(status_code=r.codigo_http, content=r.cuerpo)


@router.get("/v1/solicitudes", tags=["solicitudes"])
def listar_solicitudes(estado: str | None = None, documento: str | None = None, limite: int = Query(100, ge=1, le=1000),
                       q: Consultas = Depends(consultas)):
    return q.solicitudes(estado=estado, documento=documento, limite=limite)


@router.get("/v1/solicitudes/{solicitud_id}", tags=["solicitudes"])
def obtener_solicitud(solicitud_id: str, q: Consultas = Depends(consultas)):
    if (r := q.solicitud(solicitud_id)) is None:
        raise _no_encontrada(solicitud_id)
    return r


@router.get("/v1/solicitudes/{solicitud_id}/eventos", tags=["event sourcing"])
def eventos_de_solicitud(solicitud_id: str, srv: ServicioSolicitudes = Depends(servicio)):
    return srv.historial(solicitud_id)


@router.get("/v1/solicitudes/{solicitud_id}/stream", tags=["solicitudes"],
            summary="Server-Sent Events (A3): `estado` por cada cambio de estado y `progreso` por cada evento de dominio")
async def stream_solicitud(solicitud_id: str, request: Request):
    q: Consultas = request.app.state.consultas
    store = request.app.state.store
    if await run_in_threadpool(q.solicitud, solicitud_id) is None:
        raise _no_encontrada(solicitud_id)

    async def eventos():
        ultimo_estado, ultima_version, inicio = None, None, time.monotonic()
        ultimo_latido = inicio
        while True:
            actual = await run_in_threadpool(q.solicitud, solicitud_id)
            if actual["version"] != ultima_version:
                ultima_version = actual["version"]
                tipos = [e["tipo"] for e in await run_in_threadpool(store.eventos_de, solicitud_id)]
                yield f"event: progreso\ndata: {json.dumps({'version': ultima_version, 'eventos': tipos})}\n\n"
            if actual["estado"] != ultimo_estado:
                ultimo_estado = actual["estado"]
                ultimo_latido = time.monotonic()
                yield f"id: {actual['version']}\nevent: estado\ndata: {json.dumps(actual, ensure_ascii=False)}\n\n"
            if ultimo_estado in ESTADOS_FIN_STREAM or time.monotonic() - inicio > DURACION_MAXIMA_STREAM_S:
                return
            if await request.is_disconnected():
                return
            if time.monotonic() - ultimo_latido > LATIDO_STREAM_S:
                ultimo_latido = time.monotonic()
                yield ": latido\n\n"
            await asyncio.sleep(INTERVALO_STREAM_S)

    return StreamingResponse(eventos(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/v1/solicitudes/{solicitud_id}/documento", tags=["solicitudes"], summary="Imagen del documento (evidencia)")
def documento_de_solicitud(solicitud_id: str, srv: ServicioSolicitudes = Depends(servicio)):
    estado = srv.store.cargar(solicitud_id)
    contenido = srv.documentos.leer(solicitud_id)
    if estado is None or contenido is None or not estado.documento_imagen:
        raise ErrorAPI(404, "DOCUMENTO_NO_ENCONTRADO", "La solicitud no tiene imagen de documento")
    return Response(content=contenido, media_type=estado.documento_imagen["tipo_mime"],
                    headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
                             "X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=300"})


# --------------------------------------------------------------------------------- revisiones
@router.get("/v1/revisiones", tags=["revisión manual"], summary="Cola del analista ordenada por prioridad")
def listar_revisiones(estado: str | None = None, q: Consultas = Depends(consultas)):
    return q.revisiones(estado=estado)


@router.get("/v1/revisiones/metricas", tags=["revisión manual"], summary="Pendientes, vencidas (SLA 4 h) y tiempo medio (A6)")
def metricas_revisiones(q: Consultas = Depends(consultas)):
    return q.metricas_revisiones()


@router.get("/v1/revisiones/{solicitud_id}", tags=["revisión manual"], summary="Paquete de evidencia completo (con SHAP)")
def obtener_revision(solicitud_id: str, q: Consultas = Depends(consultas)):
    if (r := q.revision(solicitud_id)) is None:
        raise ErrorAPI(404, "REVISION_NO_ENCONTRADA", f"No hay revisión para la solicitud {solicitud_id}")
    return r


@router.post("/v1/revisiones/{solicitud_id}/asignar", tags=["revisión manual"])
def asignar_revision(solicitud_id: str, peticion: PeticionAsignacion, srv: ServicioSolicitudes = Depends(servicio)):
    return srv.asignar_revision(solicitud_id, peticion.analista_id)


@router.post("/v1/revisiones/{solicitud_id}/decision", tags=["revisión manual"])
def decidir_revision(solicitud_id: str, peticion: PeticionDecision, srv: ServicioSolicitudes = Depends(servicio)):
    return srv.decidir_revision(solicitud_id, peticion.analista_id, peticion.decision == "APROBAR", peticion.comentario)


# ---------------------------------------------------------------------------------- comercios
@router.get("/v1/comercios", tags=["comercios"], summary="Catálogo de comercios afiliados (A5)")
def listar_comercios(request: Request):
    return list(request.app.state.config.comercios.values())


@router.post("/v1/comercios/{comercio_id}/solicitudes", tags=["comercios"],
             summary="Crédito en el punto de venta: decisión inmediata y desembolso al comercio (A5)")
def solicitar_en_comercio(comercio_id: str, peticion: PeticionComercio,
                          idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
                          srv: ServicioSolicitudes = Depends(servicio)):
    r = srv.solicitar_en_comercio(comercio_id, peticion.model_dump(), idempotency_key)
    return JSONResponse(status_code=r.codigo_http, content=r.cuerpo)


# ------------------------------------------------------------------------- admin y métricas
@router.post("/v1/admin/proyecciones/reconstruir", tags=["admin"], summary="Borra rm_* y las rehace desde los eventos")
def reconstruir_proyecciones(srv: ServicioSolicitudes = Depends(servicio)):
    return srv.reconstruir_proyecciones()


@router.post("/v1/admin/outbox/publicar", tags=["admin"], summary="Fuerza la publicación de lo pendiente del outbox")
def publicar_outbox(request: Request):
    publicador = request.app.state.publicador
    publicados = publicador.publicar_pendientes()
    estado = publicador.estado()
    return {"publicados": publicados, "pendientes": estado["pendientes"], "total": estado["total"]}


@router.post("/v1/admin/sagas/reanudar", tags=["admin"], summary="Retoma las sagas interrumpidas (A4)")
def reanudar_sagas(request: Request):
    reanudadas = request.app.state.saga.reanudar_interrumpidas()
    return {"reanudadas": len(reanudadas), "solicitudes": reanudadas}


@router.get("/v1/admin/sagas", tags=["admin"])
def listar_sagas(estado: str | None = None, q: Consultas = Depends(consultas)):
    return q.sagas(estado)


@router.get("/v1/eventos-store/verificar", tags=["event sourcing"], summary="Recalcula la cadena de hashes")
def verificar_event_store(srv: ServicioSolicitudes = Depends(servicio)):
    return srv.store.verificar()


@router.get("/v1/metricas", tags=["métricas"])
def metricas(q: Consultas = Depends(consultas)):
    return q.metricas()


# ------------------------------------------------------------------------- datos de prueba (demo)
@router.get("/v1/datos-prueba/personas", tags=["demo"], summary="Personas de prueba para la app (botón 'Usar documento de prueba')")
def personas_de_prueba():
    return [{"alias": p["alias"], "documento_numero": p["documento_numero"], "nombre_completo": p["nombre_completo"],
             "telefono": p["telefono"], "email": p["email"], "solicitud_demo": p["solicitud_demo"],
             "imagen_url": f"/datos-prueba/documentos/{p['alias']}-{p['documento_numero']}.svg"} for p in cargar_personas()]
