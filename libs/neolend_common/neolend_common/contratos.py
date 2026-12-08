"""Acceso y validación de los contratos de /contracts (JSON Schema 2020-12)."""
import copy
import json
import os
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator


class ContratoInvalido(ValueError):
    """Los datos no cumplen el contrato."""


def dir_contratos() -> Path:
    env = os.environ.get("NEOLEND_CONTRATOS_DIR")
    if env:
        return Path(env)
    # libs/neolend_common/neolend_common/contratos.py -> raíz del repo = parents[3]
    return Path(__file__).resolve().parents[3] / "contracts"


@lru_cache(maxsize=256)
def _cargar_json_cache(ruta_relativa: str) -> dict:
    with open(dir_contratos() / ruta_relativa, encoding="utf-8") as f:
        return json.load(f)


def cargar_json(ruta_relativa: str) -> dict:
    """Devuelve una COPIA (se puede modificar sin afectar a otras pruebas)."""
    return copy.deepcopy(_cargar_json_cache(ruta_relativa))


@lru_cache(maxsize=256)
def _validador(ruta_relativa: str) -> Draft202012Validator:
    schema = _cargar_json_cache(ruta_relativa)
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def validar_ruta(ruta_relativa: str, datos) -> None:
    errores = sorted(_validador(ruta_relativa).iter_errors(datos), key=lambda e: list(e.path))
    if errores:
        detalle = "; ".join(f"{'/'.join(map(str, e.path)) or '(raíz)'}: {e.message}" for e in errores[:5])
        raise ContratoInvalido(f"{ruta_relativa}: {detalle}")


def validar(nombre_schema: str, datos) -> None:
    """Valida contra contracts/apis/schemas/<nombre_schema>.json
    Ej.: validar("scoring.evaluacion.respuesta", resp.json())"""
    validar_ruta(f"apis/schemas/{nombre_schema}.json", datos)
