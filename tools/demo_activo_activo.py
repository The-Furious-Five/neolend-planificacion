#!/usr/bin/env python
"""Demo activo-activo (tarea A7): una solicitud creada en la región A aparece en la auditoría
de la región B porque los buses replican los eventos entre regiones.

Uso:
  1) Región A:  python tools/run_all.py --bus-par http://localhost:9000
  2) Región B:  python tools/run_all.py --region region-b --puerto-base 9000 --bus-par http://localhost:8000
  3) python tools/demo_activo_activo.py

Si ya existe una solicitud, pásala con --solicitud SOL-xxxxxxxxxxxx.
"""
import argparse
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "libs" / "neolend_common"))

import httpx  # noqa: E402

from neolend_common.personas import imagen_documento_base64, persona_por_alias  # noqa: E402


def url(base: int, puerto: int) -> str:
    return f"http://localhost:{puerto + base - 8000}"


def esperar_traza(cliente: httpx.Client, base: int, sid: str, timeout: float) -> dict | None:
    fin = time.time() + timeout
    while time.time() < fin:
        try:
            r = cliente.get(f"{url(base, 8008)}/v1/trazas/{sid}")
            if r.status_code == 200:
                return r.json()
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Demo activo-activo entre dos regiones")
    ap.add_argument("--solicitud", default="", help="ID existente (si se omite se crea una con --alias)")
    ap.add_argument("--alias", default="ANA")
    ap.add_argument("--region-a-base", type=int, default=8000)
    ap.add_argument("--region-b-base", type=int, default=9000)
    ap.add_argument("--timeout", type=float, default=60.0)
    args = ap.parse_args()

    with httpx.Client(timeout=100) as cliente:
        sid = args.solicitud
        if not sid:
            p = persona_por_alias(args.alias)
            sd = p["solicitud_demo"]
            cuerpo = {"documento_imagen_base64": imagen_documento_base64(args.alias), "documento_numero": None,
                      "monto_usd": sd["monto_usd"], "plazo_meses": sd["plazo_meses"], "telefono": p["telefono"],
                      "email": p["email"], "canal_desembolso": sd["canal_desembolso"], "comercio_id": None,
                      "segmento": p["segmento"], "dispositivo_id": None}
            r = cliente.post(f"{url(args.region_a_base, 8001)}/v1/solicitudes", json=cuerpo)
            if r.status_code not in (200, 202):
                print(f"[XX] No se pudo crear la solicitud: HTTP {r.status_code} {r.text[:200]}")
                return 1
            sid = r.json()["solicitud_id"]
            print(f"[OK] Solicitud creada en región A: {sid}")

        traza_a = esperar_traza(cliente, args.region_a_base, sid, args.timeout)
        traza_b = esperar_traza(cliente, args.region_b_base, sid, args.timeout)
        if not traza_a:
            print("[XX] La traza no apareció en la auditoría de la región A.")
            return 1
        if not traza_b:
            print("[XX] La traza no apareció en la auditoría de la región B.")
            print("     ¿Levantaste la región B con --bus-par apuntando al bus de la región A?")
            return 1
        hashes_a = [r["hash_registro"] for r in traza_a["registros"]]
        hashes_b = [r["hash_registro"] for r in traza_b["registros"]]
        print(f"[OK] Traza en región A: {len(hashes_a)} registros; cadena válida={traza_a['cadena_valida']}")
        print(f"[OK] Traza en región B: {len(hashes_b)} registros; cadena válida={traza_b['cadena_valida']}")
        if hashes_a == hashes_b:
            print("RESULTADO: OK: la misma traza (mismos hashes) existe en las dos regiones.")
            return 0
        print("RESULTADO: FALLA: las trazas no coinciden entre regiones.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
