"""Arranque: uvicorn cobranza.main:create_app --factory --port 8005  (desde services/cobranza)
o simplemente: python tools/run_all.py"""
import logging
import threading
import time

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from neolend_common.bus import ClienteBus

from . import api, consumidor
from .adaptadores import Externos
from .config import Config
from .db import inicializar

log = logging.getLogger("cobranza")


def _publicador(state, intervalo: float) -> None:
    while True:
        time.sleep(intervalo)
        try:
            api.publicar_pendientes(state)
        except Exception:  # el hilo no debe morir
            log.exception("publicador de outbox")


def create_app(config: Config | None = None, bus=None) -> FastAPI:
    config = config or Config()
    app = FastAPI(title="NeoLend - cobranza", version="0.1.0")
    app.state.config = config
    app.state.bus = bus if bus is not None else ClienteBus(config.bus_url)
    app.state.db = inicializar(config.db_path)
    app.state.lock = threading.RLock()  # ponytail: un lock global para la única conexión SQLite; basta para el volumen de la demo
    app.state.externos = Externos(config)

    @app.exception_handler(RequestValidationError)
    def datos_invalidos(request: Request, exc: RequestValidationError):
        detalle = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
        return JSONResponse(status_code=422, content={"error": {"codigo": "DATOS_INVALIDOS", "mensaje": detalle}})

    @app.get("/salud")
    def salud():
        return {"servicio": config.nombre, "estado": "ok", "region": config.region}

    app.include_router(api.router)
    app.include_router(consumidor.router)
    if config.publicador_outbox:
        threading.Thread(target=_publicador, args=(app.state, config.intervalo_outbox_s), daemon=True).start()
    return app
