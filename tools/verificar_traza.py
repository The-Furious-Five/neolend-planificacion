#!/usr/bin/env python
"""Verificador OFFLINE de una traza de auditoría NeoLend (tarea A2).

Uso:
  python tools/verificar_traza.py <traza.json> <clave_publica_b64> \
         [--clave-auditoria OTRA_CLAVE] [--clave-scoring CLAVE] [--prueba-inclusion prueba.json]

Verifica sin acceso a la base de datos:
  1. La firma Ed25519 del paquete (`firma_paquete`).
  2. La continuidad y recálculo de la cadena de hashes.
  3. La firma de cada registro y la firma del `ScoreCalculado` (si se da la clave del scoring).
  4. Una prueba de inclusión de Merkle, si se suministra.

Sale con código 0 si todo es válido y 1 si algo falla. Imprime "OK" o "FALLA: motivo".
"""
import argparse
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "libs" / "neolend_common"))

from neolend_common.cripto import sha256_hex, sin_firma, verificar_firma  # noqa: E402


def _cargar_json(ruta: str):
    return json.loads(Path(ruta).read_text(encoding="utf-8"))


def _verificar_con_cualquiera(obj, bloque: dict, claves: list[str]) -> bool:
    return any(verificar_firma(clave, obj, bloque) for clave in claves)


def _hash_registro(hash_anterior: str, hash_evento: str, secuencia: int, registrado_en: str) -> str:
    return sha256_hex(f"{hash_anterior}{hash_evento}{secuencia}{registrado_en}")


def verificar(traza: dict, claves_auditoria: list[str], claves_scoring: list[str],
              prueba: dict | None = None) -> list[str]:
    errores: list[str] = []

    # 1. Firma del paquete (lo que realmente se firma es la traza sin `firma_paquete`).
    firma_paquete = traza.get("firma_paquete")
    if not isinstance(firma_paquete, dict):
        errores.append("falta firma_paquete")
    elif not _verificar_con_cualquiera(sin_firma(traza, "firma_paquete"), firma_paquete, claves_auditoria):
        errores.append("firma_paquete inválida (la traza fue alterada o la clave no corresponde)")

    # 2 y 3. Cadena de hashes + firmas de registro.
    registros = sorted(traza.get("registros") or [], key=lambda r: int(r.get("secuencia", 0)))
    if not registros:
        errores.append("la traza no trae registros")
    anterior = "0" * 64
    for r in registros:
        secuencia = int(r.get("secuencia", 0))
        if r.get("hash_anterior") != anterior:
            errores.append(f"registro #{secuencia}: hash_anterior no encadena")
        if "sobre" in r:
            if sha256_hex(r["sobre"]) != r.get("hash_evento"):
                errores.append(f"registro #{secuencia}: el payload no coincide con hash_evento")
        esperado = _hash_registro(r.get("hash_anterior", ""), r.get("hash_evento", ""), secuencia,
                                  r.get("registrado_en", ""))
        if esperado != r.get("hash_registro"):
            errores.append(f"registro #{secuencia}: hash_registro no coincide")
        firma = r.get("firma_registro")
        if isinstance(firma, dict):
            if not _verificar_con_cualquiera({"hash_registro": r.get("hash_registro")}, firma, claves_auditoria):
                errores.append(f"registro #{secuencia}: firma_registro inválida")
        else:
            errores.append(f"registro #{secuencia}: falta firma_registro")
        anterior = r.get("hash_registro", "")

    # 4. Firma del motor de scoring (si el verificador recibió su clave pública).
    if claves_scoring:
        for r in registros:
            if r.get("tipo") != "ScoreCalculado":
                continue
            datos = (r.get("sobre") or {}).get("datos") or r.get("datos") or {}
            firma = datos.get("firma")
            if not isinstance(firma, dict):
                errores.append(f"ScoreCalculado #{r.get('secuencia')}: falta firma del scoring")
            elif not _verificar_con_cualquiera(sin_firma(datos), firma, claves_scoring):
                errores.append(f"ScoreCalculado #{r.get('secuencia')}: firma del scoring inválida")

    # 5. Prueba de inclusión de Merkle (opcional).
    if prueba:
        hoja = prueba.get("hash_registro")
        camino = prueba.get("camino") or []
        raiz = prueba.get("raiz")
        actual = hoja
        for paso in camino:
            if paso.get("posicion") == "IZQUIERDA":
                actual = sha256_hex(f"{paso['hash']}{actual}")
            elif paso.get("posicion") == "DERECHA":
                actual = sha256_hex(f"{actual}{paso['hash']}")
            else:
                actual = None
                break
        if actual != raiz:
            errores.append("prueba de inclusión de Merkle inválida")
    return errores


def main() -> int:
    ap = argparse.ArgumentParser(description="Verificador offline de trazas NeoLend")
    ap.add_argument("traza", help="archivo JSON con la traza")
    ap.add_argument("clave_publica_b64", help="clave pública Ed25519 de auditoría (base64)")
    ap.add_argument("--clave-auditoria", action="append", default=[],
                    help="clave pública de auditoría adicional (rotaciones)")
    ap.add_argument("--clave-scoring", action="append", default=[],
                    help="clave pública del motor de scoring (base64)")
    ap.add_argument("--prueba-inclusion", help="archivo JSON con la prueba de Merkle")
    args = ap.parse_args()

    try:
        traza = _cargar_json(args.traza)
    except Exception as e:
        print(f"FALLA: no se pudo leer la traza: {e}")
        return 1
    claves_auditoria = [args.clave_publica_b64, *args.clave_auditoria]
    prueba = _cargar_json(args.prueba_inclusion) if args.prueba_inclusion else traza.get("prueba_inclusion")
    errores = verificar(traza, claves_auditoria, args.clave_scoring, prueba)
    if errores:
        print("FALLA:")
        for error in errores:
            print(f" - {error}")
        return 1
    print(f"OK: traza válida ({len(traza.get('registros') or [])} registros, firma de paquete y cadena correctas)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
