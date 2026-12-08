"""Valida que los esquemas sean JSON Schema válidos y que todos los ejemplos los cumplan.
Uso: python tools/check_contracts.py"""
import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

from neolend_common.eventos import TIPOS_EVENTO, validar_evento

RAIZ = Path(__file__).resolve().parents[1] / "contracts"
silencioso = "--silencioso" in sys.argv
errores = []
for p in sorted(RAIZ.rglob("*.schema.json")) + sorted((RAIZ / "apis" / "schemas").glob("*.json")):
    try:
        Draft202012Validator.check_schema(json.loads(p.read_text(encoding="utf-8")))
    except Exception as e:  # noqa: BLE001
        errores.append(f"{p.relative_to(RAIZ)}: {e}")
for t in TIPOS_EVENTO:
    try:
        validar_evento(json.loads((RAIZ / "eventos" / "ejemplos" / f"{t}.json").read_text(encoding="utf-8")))
    except Exception as e:  # noqa: BLE001
        errores.append(f"ejemplo {t}: {e}")
for p in RAIZ.rglob("*.json"):
    try:
        json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        errores.append(f"{p.relative_to(RAIZ)}: JSON inválido {e}")
if errores:
    print("\n".join(errores)); sys.exit(1)
if not silencioso:
    print(f"OK: {len(TIPOS_EVENTO)} eventos con ejemplo válido; todos los esquemas compilan.")
