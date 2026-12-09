"""Routers HTTP del scoring (SPEC §1, §2, §5)."""
import re

from fastapi import APIRouter, Body, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from neolend_common.contratos import ContratoInvalido, cargar_json

from .registro_modelos import COLORES, ErrorSesgo, ErrorSmokeTest, RanuraVacia

RE_VERSION = re.compile(r"^v\d+$")

router = APIRouter()


def _ejemplos_evaluacion() -> dict:
    """Ejemplos para Swagger (Try it out), uno por persona de contracts/datos-prueba (ANA primero).
    solicitud_id = 'SOL-' + documento con ceros a la izquierda: 12 dígitos, que también son hexadecimales válidos."""
    ejemplos = {}
    for doc, p in cargar_json("datos-prueba/resultados_esperados.json")["personas"].items():
        demo, v1 = p["solicitud_demo"], p["scoring_v1"]
        ejemplos[p["alias"]] = {
            "summary": f"{p['alias']} ({doc}): v1 {v1['puntaje']} {v1['banda']}" + (", datos degradados" if v1["datos_degradados"] else ""),
            "value": {"solicitud_id": f"SOL-{int(doc):012d}", "documento_numero": doc,
                      "monto_usd": demo["monto_usd"], "plazo_meses": demo["plazo_meses"]},
        }
    return ejemplos


# Esquema que muestra Swagger: el del contrato (sin $schema/$id). La validación real sigue en servicio.evaluar.
_ESQUEMA_SOLICITUD = {k: v for k, v in cargar_json("apis/schemas/scoring.evaluacion.solicitud.json").items() if not k.startswith("$")}


def error(status: int, codigo: str, mensaje: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"codigo": codigo, "mensaje": mensaje}})


def _svc(request: Request):
    return request.app.state.servicio


@router.post("/v1/evaluaciones", summary="Evaluar una solicitud (score explicable y firmado)",
             openapi_extra={"requestBody": {"content": {"application/json": {"schema": _ESQUEMA_SOLICITUD}}}})
async def crear_evaluacion(request: Request, cuerpo: dict = Body(..., openapi_examples=_ejemplos_evaluacion())):
    """Cuerpo (contracts/apis/schemas/scoring.evaluacion.solicitud.json), los 4 campos obligatorios y sin campos extra:

    - `solicitud_id`: `SOL-` + 12 caracteres hexadecimales en minúscula (p. ej. `SOL-000010000001`)
    - `documento_numero`: texto de 6 a 12 dígitos
    - `monto_usd`: número de 50 a 5000
    - `plazo_meses`: entero de 1 a 24

    En **Examples** elige una persona de prueba. Si el cuerpo no cumple el contrato: 422 `SOLICITUD_INVALIDA`."""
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
