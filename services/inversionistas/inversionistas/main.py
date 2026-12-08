"""Arranque: uvicorn inversionistas.main:create_app --factory --port 8006  (desde services/inversionistas)
o simplemente: python tools/run_all.py"""
import threading

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError

from neolend_common.bus import ClienteBus

from . import api, consumidor
from .config import Config
from .db import inicializar
from .notificador import Notificador


def create_app(config: Config | None = None, bus=None) -> FastAPI:
    config = config or Config()
    app = FastAPI(title="NeoLend - inversionistas", version="0.1.0")
    app.state.config = config
    app.state.bus = bus if bus is not None else ClienteBus(config.bus_url)
    app.state.db = inicializar(config.db_path)
    app.state.lock = threading.RLock()  # una sola conexión SQLite compartida entre hilos
    app.state.notificador = Notificador()

    @app.exception_handler(RequestValidationError)
    async def peticion_invalida(_, e: RequestValidationError):
        detalle = "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())
        return api.error(422, "PETICION_INVALIDA", detalle)

    @app.get("/salud")
    def salud():
        return {"servicio": config.nombre, "estado": "ok", "region": config.region}

    app.include_router(api.router)
    app.include_router(consumidor.router)
    return app
