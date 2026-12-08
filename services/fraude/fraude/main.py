"""Arranque: uvicorn fraude.main:create_app --factory --port 8003  (desde services/fraude)
o simplemente: python tools/run_all.py"""
import os
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError

from neolend_common.bus import ClienteBus
from neolend_common.cripto import CifradorAES

from . import api, servicio
from .adaptadores import crear_identidad
from .config import Config
from .db import inicializar
from .indice import IndiceIdentidades


def create_app(config: Config | None = None, bus=None) -> FastAPI:
    config = config or Config()

    @asynccontextmanager
    async def ciclo_de_vida(app: FastAPI):
        parar = threading.Event()
        if config.intervalo_fondo_s > 0:
            threading.Thread(target=servicio.bucle_fondo, args=(app.state, parar), daemon=True).start()
        yield
        parar.set()
        app.state.identidad.cerrar()

    app = FastAPI(title="NeoLend - fraude", version="1.0.0", lifespan=ciclo_de_vida)
    st = app.state
    st.config = config
    # Timeout corto: la verificación es síncrona; si el bus no responde, el evento queda en el outbox
    st.bus = bus if bus is not None else ClienteBus(config.bus_url, timeout=0.7)
    st.db = inicializar(config.db_path)
    st.lock = threading.RLock()
    st.lock_pub = threading.Lock()
    st.identidad = crear_identidad(config)
    st.cifrador = CifradorAES.desde_archivo(os.path.join(config.dir_datos, "clave_aes_fraude.key"))
    st.indice = IndiceIdentidades()
    servicio.cargar_identidades(st)

    @app.exception_handler(RequestValidationError)
    async def peticion_invalida(request: Request, e: RequestValidationError):
        # Solo el nombre del campo: el error estándar de FastAPI devolvería los valores recibidos (biometría)
        campos = {str(x["loc"][1]) if len(x["loc"]) > 1 else "cuerpo" for x in e.errors()}
        campos = sorted("biometría (8 números no nulos)" if c == "plantilla_biometrica" else c for c in campos)
        return api.error(422, "PETICION_INVALIDA", "Campos inválidos: " + ", ".join(campos))

    @app.get("/salud")
    def salud():
        return {"servicio": config.nombre, "estado": "ok", "region": config.region}

    app.include_router(api.router)
    return app
