"""Routers HTTP del scoring (SPEC §1, §2, §5)."""
from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse

from neolend_common.contratos import ContratoInvalido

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
