"""Arranque: uvicorn auditoria.main:create_app --factory --port 8008  (desde services/auditoria)
o simplemente: python tools/run_all.py"""
from __future__ import annotations

import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from neolend_common.bus import ClienteBus
from neolend_common.cripto import CifradorAES, Firmador
from neolend_common.tiempo import ahora_iso

from . import db
from .adaptadores import ClienteClavesScoring
from .api import _generar_reporte, router as api_router
from .config import Config
from .consumidor import router as consumidor_router


def _ruta_clave_privada(config: Config, clave_id: str) -> Path:
    m = re.search(r"-(\d+)$", clave_id)
    numero = int(m.group(1)) if m else 1
    return config.claves_dir / ("auditoria_ed25519.key" if numero == 1 else f"auditoria_ed25519_{numero}.key")


def _cargar_firmador(config: Config, con) -> Firmador:
    activa = db.ultima_clave(con)
    clave_id = activa["clave_id"] if activa else f"auditoria-{config.region}-1"
    firmador = Firmador.desde_archivo(str(_ruta_clave_privada(config, clave_id)), clave_id)
    with con:
        db.guardar_clave_publica(con, clave_id, firmador.clave_publica_b64, ahora_iso(), activa=True)
        db.marcar_clave_activa(con, clave_id)
    return firmador


def _bucle_reporte_automatico(app) -> None:
    """Cada día 1 a las 00:05 envía al regulador el reporte del mes anterior."""
    enviado = None
    while True:
        ahora = datetime.now(timezone.utc)
        marca = ahora.strftime("%Y-%m")
        if ahora.day == 1 and (ahora.hour, ahora.minute) >= (0, 5) and enviado != marca:
            periodo = (ahora.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
            try:
                reporte = _generar_reporte(app.state, periodo)
                from .adaptadores import enviar_reporte_regulador
                enviar_reporte_regulador(app.state.config, reporte)
                enviado = marca
            except Exception:  # el regulador puede no estar disponible: se reintenta cada minuto
                pass
        time.sleep(60)


def create_app(config: Config | None = None, bus=None, firmador: Firmador | None = None,
               cifrador: CifradorAES | None = None) -> FastAPI:
    config = config or Config()
    app = FastAPI(title="NeoLend - auditoria", version="1.0.0")
    con = db.inicializar(config.db_path)

    app.state.config = config
    app.state.bus = bus if bus is not None else ClienteBus(config.bus_url)
    app.state.db = con
    app.state.lock = threading.Lock()
    app.state.cifrador = cifrador or CifradorAES.desde_archivo(str(config.claves_dir / "auditoria_aes.key"))
    app.state.firmador = firmador or _cargar_firmador(config, con)
    app.state.claves_scoring = ClienteClavesScoring(config)

    # Si la clave se inyectó (pruebas), también debe estar publicada.
    if firmador is not None:
        with con:
            db.guardar_clave_publica(con, firmador.clave_id, firmador.clave_publica_b64, ahora_iso(), activa=True)
            db.marcar_clave_activa(con, firmador.clave_id)

    app.include_router(api_router)
    app.include_router(consumidor_router)

    @app.get("/salud")
    def salud():
        return {"servicio": config.nombre, "estado": "ok", "region": config.region}

    @app.get("/")
    def raiz():
        return RedirectResponse(url="/consola-regulador")

    if config.reporte_automatico:
        threading.Thread(target=_bucle_reporte_automatico, args=(app,), daemon=True,
                         name="reporte-automatico").start()

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request, exc):
        if isinstance(exc.detail, dict) and "error" in exc.detail:
            return JSONResponse(status_code=exc.status_code, content=exc.detail)
        return JSONResponse(status_code=exc.status_code,
                            content={"error": {"codigo": "ERROR_HTTP", "mensaje": str(exc.detail)}})

    return app
