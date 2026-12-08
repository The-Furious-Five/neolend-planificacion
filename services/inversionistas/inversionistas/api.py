import asyncio
import json
from pathlib import Path

from fastapi import APIRouter, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from neolend_common.tiempo import ahora_dt, ahora_iso

from . import dominio, proyeccion

router = APIRouter()
PORTAL = Path(__file__).resolve().parent / "static" / "portal.html"


def error(status: int, codigo: str, mensaje: str) -> JSONResponse:
    return JSONResponse({"error": {"codigo": codigo, "mensaje": mensaje}}, status_code=status)


def _cartera(st, fondo_id: str | None = None) -> list[dict]:
    with st.lock:
        return proyeccion.cargar_cartera(st.db, fondo_id)


def _metricas(st, fondo_id: str | None = None) -> dict:
    return dominio.metricas(_cartera(st, fondo_id), ahora_dt().date(), ahora_iso())


def _fondo(fondo_id: str) -> dict | None:
    return next((f for f in proyeccion.fondos() if f["fondo_id"] == fondo_id), None)


def _resumen_fondo(fondo: dict, posicion: dict) -> dict:
    return {**fondo, "exposicion_usd": round(posicion["exposicion"], 2),
            "capital_disponible_usd": round(fondo["capital_comprometido_usd"] - posicion["exposicion"], 2),
            "creditos": posicion["creditos"]}


@router.get("/v1/metricas")
def metricas(request: Request):
    return _metricas(request.app.state)


@router.get("/v1/fondos")
def listar_fondos(request: Request):
    cartera = _cartera(request.app.state)
    return [_resumen_fondo(f, dominio.posicion_fondo(f, cartera)) for f in proyeccion.fondos()]


@router.get("/v1/fondos/{fondo_id}")
def detalle_fondo(fondo_id: str, request: Request):
    fondo = _fondo(fondo_id)
    if not fondo:
        return error(404, "FONDO_NO_ENCONTRADO", f"No existe el fondo {fondo_id}")
    p, base = dominio.posicion_fondo(fondo, _cartera(request.app.state, fondo_id)), fondo["capital_comprometido_usd"]
    return {**_resumen_fondo(fondo, p), "limites": {  # utilización = fracción del capital comprometido, comparable con el máximo
        "banda_c": {"maximo": dominio.LIMITE_BANDA_C, "utilizacion": round(p["banda_c"] / base, 6)},
        "deudor": {"maximo": dominio.LIMITE_DEUDOR, "utilizacion": round(max(p["deudores"].values(), default=0.0) / base, 6)}}}


@router.get("/v1/fondos/{fondo_id}/metricas")
def metricas_fondo(fondo_id: str, request: Request):
    if not _fondo(fondo_id):
        return error(404, "FONDO_NO_ENCONTRADO", f"No existe el fondo {fondo_id}")
    return _metricas(request.app.state, fondo_id)


@router.get("/v1/historia")
def historia(request: Request, limite: int = Query(200, ge=1, le=5000)):
    st = request.app.state
    with st.lock:
        filas = st.db.execute("SELECT en, cartera_vigente_usd, par30 FROM historia_metricas ORDER BY id DESC LIMIT ?", (limite,)).fetchall()
    return [dict(f) for f in reversed(filas)]


@router.get("/v1/cosechas")
def cosechas(request: Request):
    st = request.app.state
    with st.lock:
        cartera = proyeccion.cargar_cartera(st.db)
        periodos = [dict(f) for f in st.db.execute("SELECT credito_id, desde, hasta, capital FROM periodos_par30")]
    return dominio.cosechas(cartera, periodos, ahora_dt().date())


class Escenario(BaseModel):
    multiplicador_pd: float = Field(1.0, ge=0, le=20)
    lgd: float = Field(dominio.LGD, ge=0, le=1)


@router.post("/v1/escenarios")
def escenarios(cuerpo: Escenario, request: Request):
    cartera, hoy = _cartera(request.app.state), ahora_dt().date()
    return {"base": dominio.escenario(cartera, hoy),
            "escenario": dominio.escenario(cartera, hoy, cuerpo.multiplicador_pd, cuerpo.lgd)}


@router.get("/v1/stream")
async def stream(request: Request):
    st = request.app.state

    async def emitir():
        aviso = st.notificador.suscribir()
        try:
            while True:
                aviso.clear()  # antes de leer: un cambio durante la lectura provoca otro envío
                datos = await run_in_threadpool(_metricas, st)
                yield f"event: metricas\ndata: {json.dumps(datos, ensure_ascii=False)}\n\n"
                while True:
                    try:
                        await asyncio.wait_for(aviso.wait(), st.config.latido_sse_s)
                        break
                    except asyncio.TimeoutError:
                        yield ": latido\n\n"
        finally:
            st.notificador.desuscribir(aviso)

    return StreamingResponse(emitir(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/portal", response_class=HTMLResponse)
def portal():
    if not PORTAL.exists():
        return error(404, "PORTAL_NO_DISPONIBLE", "Falta static/portal.html")
    return HTMLResponse(PORTAL.read_text(encoding="utf-8"))
