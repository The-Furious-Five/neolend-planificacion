import math

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import servicio, sinteticas
from .adaptadores import IdentidadNoDisponible

router = APIRouter()
DOC = r"^[0-9]{6,12}$"


def error(status: int, codigo: str, mensaje: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"codigo": codigo, "mensaje": mensaje}})


class Verificacion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    solicitud_id: str = Field(pattern=r"^SOL-[0-9a-f]{12}$")
    documento_numero: str = Field(pattern=DOC)
    documento_imagen_base64: str | None = None
    telefono: str
    dispositivo_id: str | None = None


class IdentidadRobada(BaseModel):
    model_config = ConfigDict(extra="forbid")
    documento_numero: str = Field(pattern=DOC)
    fuente: str = Field(min_length=1, max_length=60)
    plantilla_biometrica: list[float] = Field(min_length=8, max_length=8)

    @field_validator("fuente")
    @classmethod
    def _no_reservada(cls, v):
        if v == sinteticas.FUENTE:
            raise ValueError("fuente reservada")
        return v

    @field_validator("plantilla_biometrica")
    @classmethod
    def _vector_util(cls, v):
        if not all(math.isfinite(x) and abs(x) <= 1e6 for x in v) or sum(x * x for x in v) < 1e-12:
            raise ValueError("vector nulo o fuera de rango")
        return v


@router.post("/v1/verificaciones")
def crear_verificacion(v: Verificacion, request: Request):
    try:
        return servicio.verificar(request.app.state, v.solicitud_id, v.documento_numero, v.telefono,
                                  v.dispositivo_id, v.documento_imagen_base64)
    except IdentidadNoDisponible:
        # Sin biometría no se puede afirmar que sea LIMPIO: se informa el fallo y quien llama decide
        return error(503, "REGISTRO_IDENTIDAD_NO_DISPONIBLE", "El registro de identidad no respondió; reintente")


def _no_existe(verificacion_id):
    return error(404, "VERIFICACION_NO_ENCONTRADA", f"No existe la verificación {verificacion_id}")


@router.get("/v1/verificaciones/{verificacion_id}")
def ver_verificacion(verificacion_id: str, request: Request):
    return servicio.obtener(request.app.state, verificacion_id) or _no_existe(verificacion_id)


@router.get("/v1/verificaciones/{verificacion_id}/explicacion")
def explicar_verificacion(verificacion_id: str, request: Request):
    return servicio.explicar(request.app.state, verificacion_id) or _no_existe(verificacion_id)


@router.get("/v1/identidades-robadas/resumen")
def resumen(request: Request):
    return servicio.resumen_identidades(request.app.state)


@router.post("/v1/identidades-robadas", status_code=201)
def registrar(i: IdentidadRobada, request: Request):
    return servicio.registrar_identidad(request.app.state, i.documento_numero, i.fuente, i.plantilla_biometrica)


@router.get("/v1/redes/{documento}")
def red(documento: str, request: Request):
    return servicio.red_de(request.app.state, documento) or error(
        404, "DOCUMENTO_SIN_VERIFICACIONES", f"No hay verificaciones del documento {documento}")


@router.get("/v1/estadisticas")
def estadisticas(request: Request):
    return servicio.estadisticas(request.app.state)
