"""Arranque: uvicorn solicitudes.main:create_app --factory --port 8001  (desde services/solicitudes)
o simplemente: python tools/run_all.py"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from neolend_common.bus import ClienteBus
from neolend_common.contratos import dir_contratos

from . import api, consumidor
from .adaptadores import Adaptadores, crear_adaptadores
from .comandos import Comandos
from .config import Config
from .consultas import Consultas
from .db import inicializar
from .documentos import AlmacenDocumentos
from .errores import registrar_manejadores
from .event_store import EventStore
from .observabilidad import CABECERA_CORRELACION, configurar_logs, correlacion_actual
from .outbox import PublicadorOutbox
from .saga import OrquestadorSaga
from .servicio import ServicioSolicitudes

log = logging.getLogger("neolend.solicitudes")
DIR_STATIC = Path(__file__).resolve().parent / "static"
PAGINAS = {"/app": "app.html", "/analista": "analista.html", "/pos": "pos.html"}


class MiddlewareCorrelacion:
    """ASGI puro (compatible con SSE): toma `X-Correlacion-Id` de la petición y lo devuelve en la respuesta (A7)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        cabecera = CABECERA_CORRELACION.lower().encode()
        valor = next((v.decode("latin-1") for k, v in scope.get("headers", []) if k == cabecera), None)
        token = correlacion_actual.set(valor)

        async def enviar(mensaje):
            if valor and mensaje["type"] == "http.response.start":
                mensaje.setdefault("headers", []).append((cabecera, valor.encode("latin-1")))
            await send(mensaje)
        try:
            await self.app(scope, receive, enviar)
        finally:
            correlacion_actual.reset(token)


def create_app(config: Config | None = None, bus=None, adaptadores: Adaptadores | None = None) -> FastAPI:
    config = config or Config()
    configurar_logs(config.nombre)
    db = inicializar(config.db_path)
    bus = bus if bus is not None else ClienteBus(config.bus_url)
    adaptadores = adaptadores or crear_adaptadores(config)
    documentos = AlmacenDocumentos(config.dir_documentos)
    store = EventStore(db, config.cada_snapshot)
    publicador = PublicadorOutbox(db, bus, config.intervalo_outbox_s)
    comandos = Comandos(config, db, store, publicador)
    consultas = Consultas(db)
    saga = OrquestadorSaga(config, db, store, comandos, adaptadores, leer_imagen=documentos.leer_base64)
    servicio = ServicioSolicitudes(config, db, store, comandos, consultas, saga, adaptadores, documentos)
    if (atrasados := comandos.ponerse_al_dia()):
        log.warning("modelo de lectura puesto al día para %s agregado(s)", atrasados)

    @asynccontextmanager
    async def ciclo_de_vida(_: FastAPI):
        if config.publicador_outbox_activo:
            publicador.iniciar()
        if config.reanudar_sagas_al_iniciar:
            saga.reanudar_en_segundo_plano()
        log.info("solicitudes listo en %s (fraude=%s, scoring=%s, ocr=%s)", config.region, config.fraude_modo,
                 config.scoring_modo, config.modo_externos)
        yield
        publicador.detener()
        saga.cerrar()

    app = FastAPI(title="NeoLend - solicitudes", version="1.0.0", lifespan=ciclo_de_vida,
                  description="Solicitudes de crédito con CQRS + Event Sourcing y orquestación (saga) del pipeline "
                              "OCR → fraude → scoring → decisión (POL-2026-12). Paquete P1.")
    app.state.config = config
    app.state.bus = bus
    app.state.db = db
    app.state.store = store
    app.state.publicador = publicador
    app.state.saga = saga
    app.state.consultas = consultas
    app.state.servicio = servicio
    app.state.adaptadores = adaptadores
    registrar_manejadores(app)
    app.add_middleware(MiddlewareCorrelacion)

    @app.get("/salud", tags=["salud"])
    def salud():
        return {"servicio": config.nombre, "estado": "ok", "region": config.region}

    app.include_router(api.router)
    app.include_router(consumidor.router)

    for ruta, archivo in PAGINAS.items():
        app.add_api_route(ruta, lambda archivo=archivo: FileResponse(DIR_STATIC / archivo, media_type="text/html"),
                          methods=["GET"], include_in_schema=False)
    app.add_api_route("/", lambda: RedirectResponse("/app"), methods=["GET"], include_in_schema=False)
    app.mount("/static", StaticFiles(directory=DIR_STATIC), name="static")
    app.mount("/datos-prueba/documentos", StaticFiles(directory=dir_contratos() / "datos-prueba" / "documentos"),
              name="documentos-prueba")
    return app
