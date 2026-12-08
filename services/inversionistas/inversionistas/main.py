"""Arranque: uvicorn inversionistas.main:create_app --factory --port 8006  (desde services/inversionistas)
o simplemente: python tools/run_all.py"""
from fastapi import FastAPI

from neolend_common.bus import ClienteBus

from .config import Config
from .db import inicializar


def create_app(config: Config | None = None, bus=None) -> FastAPI:
    config = config or Config()
    app = FastAPI(title="NeoLend - inversionistas", version="0.1.0")
    app.state.config = config
    app.state.bus = bus if bus is not None else ClienteBus(config.bus_url)
    app.state.db = inicializar(config.db_path)

    @app.get("/salud")
    def salud():
        return {"servicio": config.nombre, "estado": "ok", "region": config.region}

    # TODO(P4): app.include_router(api.router) y el consumidor de eventos según ../SPEC.md
    return app
