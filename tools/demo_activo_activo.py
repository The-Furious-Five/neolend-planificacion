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


def esperar_traza(cliente: httpx.Client, base: int, sid: str, timeout: float, minimo: int = 1) -> dict | None:
    fin = time.time() + timeout
    while time.time() < fin:
        try:
            r = cliente.get(f"{url(base, 8008)}/v1/trazas/{sid}")
            if r.status_code == 200 and len(r.json().get("registros") or []) >= minimo:
                return r.json()
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Demo activo-activo entre dos regiones")
    ap.add_argument("--solicitud", default="", help="ID existente (si se omite se crea una con --alias)")
    ap.add_argument("--alias", default="ANA")
    ap.add_argument("--eventos-demo", action="store_true",
                    help="sin app de solicitudes: publica los 5 eventos de ejemplo en el bus de A")
    ap.add_argument("--correlacion", default="SOL-0a1b2c3d4e5f", help="correlación usada con --eventos-demo")
    ap.add_argument("--region-a-base", type=int, default=8000)
    ap.add_argument("--region-b-base", type=int, default=9000)
    ap.add_argument("--timeout", type=float, default=60.0)
    args = ap.parse_args()

    with httpx.Client(timeout=100) as cliente:
        sid = args.solicitud
        if not sid and args.eventos_demo:
            sid = args.correlacion
            from copy import deepcopy
            from neolend_common.eventos import ejemplo
            for tipo in ("SolicitudRecibida", "FraudeEvaluado", "ScoreCalculado",
                         "DecisionCreditoTomada", "CreditoAprobado"):
                evento = deepcopy(ejemplo(tipo))
                evento["evento_id"] = str(__import__("uuid").uuid4())
                evento["correlacion_id"] = sid
                evento["agregado_id"] = sid
                evento["datos"]["solicitud_id"] = sid
                r = cliente.post(f"{url(args.region_a_base, 8000)}/v1/eventos", json=evento)
                if r.status_code >= 300:
                    print(f"[XX] El bus de la región A rechazó {tipo}: HTTP {r.status_code} {r.text[:160]}")
                    return 1
            print(f"[OK] 5 eventos de ejemplo publicados en el bus de la región A ({sid})")
        elif not sid:
            p = persona_por_alias(args.alias)
            sd = p["solicitud_demo"]
            cuerpo = {"documento_imagen_base64": imagen_documento_base64(args.alias), "documento_numero": None,
                      "monto_usd": sd["monto_usd"], "plazo_meses": sd["plazo_meses"], "telefono": p["telefono"],
                      "email": p["email"], "canal_desembolso": sd["canal_desembolso"], "comercio_id": None,
                      "segmento": p["segmento"], "dispositivo_id": None}
            r = cliente.post(f"{url(args.region_a_base, 8001)}/v1/solicitudes", json=cuerpo)
            if r.status_code not in (200, 202):
                print(f"[XX] No se pudo crear la solicitud: HTTP {r.status_code} {r.text[:200]}")
                print("     Si el servicio de solicitudes aún no existe, usa --eventos-demo.")
                return 1
            sid = r.json()["solicitud_id"]
            print(f"[OK] Solicitud creada en región A: {sid}")

        minimo = 5 if args.eventos_demo else 1
        traza_a = esperar_traza(cliente, args.region_a_base, sid, args.timeout, minimo)
        traza_b = esperar_traza(cliente, args.region_b_base, sid, args.timeout, minimo)
        if not traza_a:
            print("[XX] La traza no apareció en la auditoría de la región A.")
            return 1
        if not traza_b:
            print("[XX] La traza no apareció en la auditoría de la región B.")
            print("     ¿Levantaste la región B con --bus-par apuntando al bus de la región A?")
            return 1
        # La huella del evento (evento_id + hash_evento) debe ser idéntica en las dos regiones.
        # Los hash_registro difieren si cada región tiene historias previas distintas (es correcto).
        huellas_a = sorted((r["evento_id"], r["hash_evento"]) for r in traza_a["registros"])
        huellas_b = sorted((r["evento_id"], r["hash_evento"]) for r in traza_b["registros"])
        print(f"[OK] Traza en región A: {len(huellas_a)} registros; cadena válida={traza_a['cadena_valida']}")
        print(f"[OK] Traza en región B: {len(huellas_b)} registros; cadena válida={traza_b['cadena_valida']}")
        if huellas_a == huellas_b and traza_a["cadena_valida"] and traza_b["cadena_valida"]:
            print("RESULTADO: OK: los mismos eventos (evento_id + hash_evento) existen en las dos regiones.")
            return 0
        print("RESULTADO: FALLA: las trazas no coinciden entre regiones.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
