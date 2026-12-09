"""Routers HTTP del scoring (SPEC §1, §2, §5)."""
import re

from fastapi import APIRouter, Body, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from neolend_common.contratos import ContratoInvalido

from .registro_modelos import COLORES, ErrorSesgo, ErrorSmokeTest, RanuraVacia

RE_VERSION = re.compile(r"^v\d+$")

router = APIRouter()


def error(status: int, codigo: str, mensaje: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"codigo": codigo, "mensaje": mensaje}})


def _svc(request: Request):
    return request.app.state.servicio


@router.post("/v1/evaluaciones")
async def crear_evaluacion(request: Request, cuerpo: dict = Body(...)):
    try:
        return await _svc(request).evaluar(cuerpo)
    except ContratoInvalido as e:
        return error(422, "SOLICITUD_INVALIDA", str(e))


@router.get("/v1/evaluaciones/{evaluacion_id}")
def obtener_evaluacion(evaluacion_id: str, request: Request):
    e = _svc(request).obtener(evaluacion_id)
    if e is None:
        return error(404, "EVALUACION_NO_ENCONTRADA", f"no existe {evaluacion_id}")
    return e


@router.get("/v1/claves-publicas")
def claves_publicas(request: Request):
    f = _svc(request).firmador
    return {"claves": [{"clave_id": f.clave_id, "algoritmo": "Ed25519", "clave_publica_b64": f.clave_publica_b64}]}


@router.get("/v1/dependencias")
def dependencias(request: Request):
    return _svc(request).dependencias()


# ---------------------------------------------------------------- blue/green (SPEC §3)
@router.get("/v1/modelos")
def modelos(request: Request):
    return _svc(request).registro.resumen()


@router.post("/v1/modelos/desplegar")
def desplegar(request: Request, cuerpo: dict = Body(...)):
    version = str(cuerpo.get("version", ""))
    if not RE_VERSION.match(version):
        return error(422, "VERSION_INVALIDA", "version debe tener la forma v<n>")
    svc = _svc(request)
    try:
        smoke = svc.registro.desplegar(version)
    except FileNotFoundError:
        return error(404, "MODELO_NO_ENCONTRADO", f"no existe modelo_{version}.json")
    except ErrorSmokeTest as e:
        return error(422, "SMOKE_TEST_FALLIDO", str(e))
    except ErrorSesgo as e:
        return JSONResponse(status_code=422, content={"error": {"codigo": "SESGO_DETECTADO", "mensaje": str(e),
                                                                "detalle": e.auditoria}})
    auditoria = smoke.pop("auditoria_sesgo")
    return {**svc.registro.resumen(), "smoke_test": smoke, "auditoria_sesgo": auditoria}


@router.post("/v1/modelos/activar")
def activar(request: Request, cuerpo: dict = Body(...)):
    color = cuerpo.get("color")
    if color not in COLORES:
        return error(422, "COLOR_INVALIDO", "color debe ser BLUE o GREEN")
    try:
        return _svc(request).activar_modelo(color, str(cuerpo.get("activado_por") or "desconocido"),
                                            str(cuerpo.get("motivo") or "Despliegue blue/green"))
    except RanuraVacia:
        return error(409, "RANURA_VACIA", f"la ranura {color} no tiene modelo cargado")


@router.post("/v1/modelos/rollback")
def rollback(request: Request, cuerpo: dict | None = Body(None)):
    cuerpo = cuerpo or {}
    try:
        return _svc(request).rollback(str(cuerpo.get("activado_por") or "sistema"))
    except RanuraVacia:
        return error(409, "RANURA_VACIA", "no hay otra ranura cargada para hacer rollback")


# ---------------------------------------------------------------- canary (A1)
@router.post("/v1/modelos/canary")
def canary(request: Request, cuerpo: dict = Body(...)):
    p = cuerpo.get("porcentaje")
    if isinstance(p, bool) or not isinstance(p, (int, float)) or not 0 <= p <= 100:
        return error(422, "PORCENTAJE_INVALIDO", "porcentaje debe ser un número entre 0 y 100")
    try:
        return _svc(request).fijar_canary(int(p))
    except RanuraVacia:
        return error(409, "RANURA_VACIA", "despliega primero un modelo en la ranura inactiva")


@router.get("/v1/modelos/comparacion")
def comparacion(request: Request):
    return _svc(request).comparacion()


# ---------------------------------------------------------------- monitoreo de deriva (A4)
@router.get("/v1/monitoreo/psi")
def monitoreo_psi(request: Request, n: int = Query(100, ge=1, le=10000)):
    return _svc(request).monitoreo_psi(n)


# ---------------------------------------------------------------- métricas Prometheus (A6)
@router.get("/metrics")
def metrics(request: Request):
    return PlainTextResponse(_svc(request).texto_metricas(), media_type="text/plain; version=0.0.4")
