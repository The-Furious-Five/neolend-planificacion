"""Formato de error común (AGENTS.md §3): HTTP 4xx/5xx con `{"error": {"codigo": "...", "mensaje": "..."}}`."""
from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .dominio import TransicionInvalida
from .event_store import ConflictoConcurrencia

log = logging.getLogger("neolend.solicitudes.api")

CODIGOS_HTTP = {400: "PETICION_INVALIDA", 401: "NO_AUTENTICADO", 403: "PROHIBIDO", 404: "NO_ENCONTRADO",
                405: "METODO_NO_PERMITIDO", 409: "CONFLICTO", 413: "CONTENIDO_DEMASIADO_GRANDE",
                422: "ENTRADA_INVALIDA", 500: "ERROR_INTERNO", 503: "NO_DISPONIBLE"}


class ErrorAPI(Exception):
    def __init__(self, status: int, codigo: str, mensaje: str):
        super().__init__(mensaje)
        self.status = status
        self.codigo = codigo
        self.mensaje = mensaje


def respuesta_error(status: int, codigo: str, mensaje: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"codigo": codigo, "mensaje": mensaje}})


def _mensaje_validacion(exc: RequestValidationError) -> str:
    partes = []
    for e in exc.errors()[:5]:
        ruta = "/".join(str(p) for p in e.get("loc", ()) if p != "body")
        partes.append(f"{ruta or '(cuerpo)'}: {e.get('msg')}")
    return "; ".join(partes) or "entrada inválida"


def registrar_manejadores(app: FastAPI) -> None:
    @app.exception_handler(ErrorAPI)
    async def _error_api(_: Request, exc: ErrorAPI):
        return respuesta_error(exc.status, exc.codigo, exc.mensaje)

    @app.exception_handler(TransicionInvalida)
    async def _transicion(_: Request, exc: TransicionInvalida):
        return respuesta_error(409, "TRANSICION_INVALIDA", str(exc))

    @app.exception_handler(ConflictoConcurrencia)
    async def _conflicto(_: Request, exc: ConflictoConcurrencia):
        return respuesta_error(409, "CONFLICTO_CONCURRENCIA", str(exc))

    @app.exception_handler(RequestValidationError)
    async def _validacion(_: Request, exc: RequestValidationError):
        return respuesta_error(422, "ENTRADA_INVALIDA", _mensaje_validacion(exc))

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        return respuesta_error(exc.status_code, CODIGOS_HTTP.get(exc.status_code, "ERROR_HTTP"), str(exc.detail))

    @app.exception_handler(Exception)
    async def _inesperado(_: Request, exc: Exception):
        log.exception("error inesperado: %s", exc)
        return respuesta_error(500, "ERROR_INTERNO", "Ocurrió un error inesperado. Intenta de nuevo en unos segundos.")
