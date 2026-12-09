"""Arranque: uvicorn educacion.main:create_app --factory --port 8007  (desde services/educacion)
o simplemente: python tools/run_all.py"""
import logging
import threading
import time

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from neolend_common.bus import ClienteBus

from . import api, consumidor
from .config import Config
from .db import inicializar
from .dominio import cargar_catalogo

log = logging.getLogger("educacion")


def _publicador(state, intervalo: float) -> None:
    while True:
        time.sleep(intervalo)
        try:
            api.publicar_pendientes(state)
        except Exception:  # el hilo no debe morir
            log.exception("publicador de outbox")


def create_app(config: Config | None = None, bus=None) -> FastAPI:
    config = config or Config()
    app = FastAPI(title="NeoLend - educacion", version="0.1.0")
    app.state.config = config
    app.state.bus = bus if bus is not None else ClienteBus(config.bus_url)
    app.state.catalogo = cargar_catalogo()
    app.state.db = inicializar(config.db_path, app.state.catalogo)
    app.state.lock = threading.RLock()

    @app.exception_handler(RequestValidationError)
    def datos_invalidos(request: Request, exc: RequestValidationError):
        detalle = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
        return JSONResponse(status_code=422, content={"error": {"codigo": "DATOS_INVALIDOS", "mensaje": detalle}})

    @app.exception_handler(StarletteHTTPException)
    def error_http(request: Request, exc: StarletteHTTPException):
        codigo = {404: "NO_ENCONTRADO", 405: "METODO_NO_PERMITIDO"}.get(exc.status_code, "ERROR_HTTP")
        return JSONResponse(status_code=exc.status_code, content={"error": {"codigo": codigo, "mensaje": str(exc.detail)}},
                            headers=getattr(exc, "headers", None))

    @app.get("/salud")
    def salud():
        return {"servicio": config.nombre, "estado": "ok", "region": config.region}

    app.include_router(api.router)
    app.include_router(consumidor.router)
    if not config.procesamiento_sincrono:  # reintenta el outbox si el bus estuvo caído
        threading.Thread(target=_publicador, args=(app.state, 5.0), daemon=True).start()
    return app
