#!/usr/bin/env python
"""Demostración de inmutabilidad del libro mayor de auditoría (evidencia E-4.3).

Abre la SQLite del servicio, desactiva temporalmente el trigger append-only, altera un byte
de un registro, lo vuelve a activar y consulta `GET /v1/verificacion/cadena`: debe responder
`valida: false` indicando la secuencia exacta. Después restaura el registro y la cadena vuelve
a ser válida (salvo que se use --dejar-alterado).

Uso:
  python tools/run_all.py --solo bus,auditoria          # en otra terminal
  python tools/demo_manipulacion.py                     # detecta y restaura
  python tools/demo_manipulacion.py --secuencia 2 --dejar-alterado
"""
import argparse
import os
import sqlite3
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "libs" / "neolend_common"))

import httpx  # noqa: E402


def ruta_db_por_defecto() -> Path:
    if os.environ.get("DB_PATH"):
        return Path(os.environ["DB_PATH"])
    region = os.environ.get("REGION", "region-a")
    candidatos = [
        RAIZ / "services" / "auditoria" / "data" / region / "auditoria.db",
        RAIZ / "services" / "auditoria" / "data" / "auditoria.db",
    ]
    for c in candidatos:
        if c.exists():
            return c
    return candidatos[0]


def consultar_verificacion(url: str) -> dict:
    r = httpx.get(f"{url.rstrip('/')}/v1/verificacion/cadena", timeout=10)
    r.raise_for_status()
    return r.json()


def main() -> int:
    ap = argparse.ArgumentParser(description="Demo de manipulación detectada por la cadena de hashes")
    ap.add_argument("--db", default=str(ruta_db_por_defecto()), help="ruta de la SQLite de auditoría")
    ap.add_argument("--url", default=os.environ.get("AUDITORIA_URL", "http://localhost:8008"))
    ap.add_argument("--secuencia", type=int, default=0, help="secuencia a alterar (0 = una del medio)")
    ap.add_argument("--dejar-alterado", action="store_true", help="no restaurar el registro al terminar")
    args = ap.parse_args()

    db = Path(args.db)
    if not db.exists():
        print(f"[XX] No existe la base de datos {db}. Levanta el sistema con: python tools/run_all.py")
        return 2
    con = sqlite3.connect(db, timeout=30)
    con.row_factory = sqlite3.Row
    filas = con.execute("SELECT secuencia, registro_id, payload_cifrado FROM registros ORDER BY secuencia").fetchall()
    if not filas:
        print("[XX] El libro está vacío. Haz primero una solicitud (app móvil o tests/e2e).")
        return 2
    objetivo = next((f for f in filas if f["secuencia"] == args.secuencia), None) if args.secuencia else \
        filas[len(filas) // 2]
    secuencia = objetivo["secuencia"]
    original = objetivo["payload_cifrado"]
    alterado = original[:-1] + ("A" if original[-1] != "A" else "B")

    print(f"Base de datos: {db}")
    print(f"Registro objetivo: {objetivo['registro_id']} (secuencia {secuencia})")
    antes = consultar_verificacion(args.url)
    print(f"Antes: valida={antes['valida']} registros={antes['registros']}")

    try:
        con.execute("DROP TRIGGER IF EXISTS registros_sin_update")
        con.execute("UPDATE registros SET payload_cifrado = ? WHERE secuencia = ?", (alterado, secuencia))
        con.commit()
        print(f"[!!] Se alteró un byte del payload_cifrado del registro #{secuencia}.")
        despues = consultar_verificacion(args.url)
        print(f"Después: valida={despues['valida']} primer_error={despues['primer_error']}")
        esperado = secuencia
        detectado = (not despues["valida"] and despues["primer_error"] and
                     despues["primer_error"]["secuencia"] == esperado)
        print("RESULTADO:", "OK: la manipulación fue detectada en la secuencia exacta" if detectado
              else "FALLA: la manipulación no fue detectada en la secuencia esperada")
    finally:
        if not args.dejar_alterado:
            con.execute("UPDATE registros SET payload_cifrado = ? WHERE secuencia = ?", (original, secuencia))
            con.execute(
                "CREATE TRIGGER IF NOT EXISTS registros_sin_update BEFORE UPDATE ON registros "
                "BEGIN SELECT RAISE(ABORT, 'registros es append-only: UPDATE prohibido'); END;")
            con.execute(
                "CREATE TRIGGER IF NOT EXISTS registros_sin_delete BEFORE DELETE ON registros "
                "BEGIN SELECT RAISE(ABORT, 'registros es append-only: DELETE prohibido'); END;")
            con.commit()
            restaurado = consultar_verificacion(args.url)
            print(f"Restaurado: valida={restaurado['valida']} (el trigger append-only quedó activo)")
        con.close()
    return 0 if detectado else 1


if __name__ == "__main__":
    sys.exit(main())
