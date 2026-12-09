"""Arranque: uvicorn scoring.main:create_app --factory --port 8002  (desde services/scoring)
o simplemente: python tools/run_all.py"""
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from neolend_common.bus import ClienteBus

from . import api, consumidor
from .config import Config
from .db import inicializar
from .servicio import ServicioScoring


def create_app(config: Config | None = None, bus=None) -> FastAPI:
    config = config or Config()
    app = FastAPI(title="NeoLend - scoring", version="0.1.0")
    app.state.config = config
    app.state.bus = bus if bus is not None else ClienteBus(config.bus_url)
    app.state.db = inicializar(config.db_path)
    app.state.servicio = ServicioScoring(config, app.state.db, app.state.bus)

    @app.exception_handler(RequestValidationError)
    async def _validacion(_: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={"error": {"codigo": "SOLICITUD_INVALIDA", "mensaje": str(exc.errors())[:500]}})

    @app.get("/salud")
    def salud():
        return {"servicio": config.nombre, "estado": "ok", "region": config.region}

    app.include_router(api.router)
    app.include_router(consumidor.router)
    return app

