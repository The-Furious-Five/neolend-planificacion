"""Arranque: uvicorn desembolsos.main:create_app --factory --port 8004  (desde services/desembolsos)
o simplemente: python tools/run_all.py"""
import os
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI

from neolend_common.bus import ClienteBus
from neolend_common.cripto import CifradorAES

from . import api, consumidor, servicio
from .adaptadores import crear_rieles
from .config import Config
from .db import inicializar


def create_app(config: Config | None = None, bus=None) -> FastAPI:
    config = config or Config()

    @asynccontextmanager
    async def ciclo_de_vida(app: FastAPI):
        parar = threading.Event()
        if config.intervalo_fondo_s > 0:
            threading.Thread(target=servicio.bucle_fondo, args=(app.state, parar), daemon=True).start()
        yield
        parar.set()

    app = FastAPI(title="NeoLend - desembolsos", version="0.1.0", lifespan=ciclo_de_vida)
    app.state.config = config
    app.state.bus = bus if bus is not None else ClienteBus(config.bus_url)
    app.state.db = inicializar(config.db_path)
    app.state.lock = threading.RLock()
    app.state.lock_pub = threading.Lock()
    app.state.rieles = crear_rieles(config)
    app.state.cifrador = CifradorAES.desde_archivo(os.path.join(config.dir_datos, "clave_aes_desembolsos.key"))
    app.state.dormir = time.sleep

    @app.get("/salud")
    def salud():
        return {"servicio": config.nombre, "estado": "ok", "region": config.region}

    app.include_router(api.router)
    app.include_router(consumidor.router)
    return app
