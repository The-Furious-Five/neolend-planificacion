#!/usr/bin/env python
"""Prueba de carga de extremo a extremo (evidencia E-5.1).

Hace N solicitudes reales (imagen de cédula incluida) con concurrencia limitada, espera la
decisión final y calcula p50/p95 y el porcentaje que cumple el SLA de 60 s.

Uso:
  python tools/run_all.py                    # en otra terminal
  python tools/load_test.py --n 50
  python tools/load_test.py --n 50 --concurrencia 10 --alias ANA,ELENA
  python tools/load_test.py --n 20 --salida docs/entregable/load_test.json
"""
import argparse
import json
import os
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "libs" / "neolend_common"))

import httpx  # noqa: E402

from neolend_common.personas import imagen_documento_base64, persona_por_alias  # noqa: E402

PUERTOS = {"solicitudes": 8001}
FINALES = {"APROBADA", "RECHAZADA", "EN_REVISION", "DESEMBOLSADA", "DESEMBOLSO_FALLIDO"}
BASE = int(os.environ.get("E2E_PUERTO_BASE", "8000"))
URL_SOLICITUDES = f"http://localhost:{PUERTOS['solicitudes'] + BASE - 8000}"


def percentil(valores: list[float], p: float) -> float:
    if not valores:
        return 0.0
    orden = sorted(valores)
    if len(orden) == 1:
        return orden[0]
    k = (len(orden) - 1) * p
    f = int(k)
    c = min(f + 1, len(orden) - 1)
    return round(orden[f] + (orden[c] - orden[f]) * (k - f), 3)


def cuerpo_solicitud(alias: str) -> dict:
    p = persona_por_alias(alias)
    sd = p["solicitud_demo"]
    return {
        "documento_imagen_base64": imagen_documento_base64(alias),
        "documento_numero": None,
        "monto_usd": sd["monto_usd"],
        "plazo_meses": sd["plazo_meses"],
        "telefono": p["telefono"],
        "email": p["email"],
        "canal_desembolso": sd["canal_desembolso"],
        "comercio_id": None,
        "segmento": p["segmento"],
        "dispositivo_id": None,
    }


def una_solicitud(cliente: httpx.Client, alias: str, timeout_s: float = 95.0) -> dict:
    inicio = time.time()
    try:
        r = cliente.post(f"{URL_SOLICITUDES}/v1/solicitudes", json=cuerpo_solicitud(alias))
        if r.status_code not in (200, 202):
            return {"alias": alias, "ok": False, "error": f"HTTP {r.status_code}: {r.text[:160]}",
                    "segundos": time.time() - inicio}
        sid = r.json()["solicitud_id"]
        while time.time() - inicio < timeout_s:
            e = cliente.get(f"{URL_SOLICITUDES}/v1/solicitudes/{sid}")
            if e.status_code == 200 and e.json().get("estado") in FINALES:
                j = e.json()
                return {"alias": alias, "ok": True, "solicitud_id": sid, "estado": j.get("estado"),
                        "motivos": j.get("motivos"), "segundos": round(time.time() - inicio, 3)}
            time.sleep(0.3)
        return {"alias": alias, "ok": False, "error": "timeout esperando decisión",
                "solicitud_id": sid, "segundos": time.time() - inicio}
    except Exception as e:  # noqa: BLE001 - el informe debe mostrar cualquier fallo
        return {"alias": alias, "ok": False, "error": f"{type(e).__name__}: {e}",
                "segundos": time.time() - inicio}


def main() -> int:
    ap = argparse.ArgumentParser(description="Load test E2E de NeoLend")
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--concurrencia", type=int, default=10)
    ap.add_argument("--alias", default="ANA,ELENA,CARLA,BRUNO,FABIO,GABRIELA,HUGO,DIEGO")
    ap.add_argument("--salida", default=str(RAIZ / "docs" / "entregable" / "load_test.json"))
    args = ap.parse_args()
    alias = [a.strip().upper() for a in args.alias.split(",") if a.strip()]
    print(f"Load test: n={args.n}, concurrencia={args.concurrencia}, url={URL_SOLICITUDES}")
    resultados = []
    with httpx.Client(timeout=100) as cliente, ThreadPoolExecutor(max_workers=args.concurrencia) as pool:
        futuros = [pool.submit(una_solicitud, cliente, alias[i % len(alias)]) for i in range(args.n)]
        for i, f in enumerate(as_completed(futuros), 1):
            r = f.result()
            resultados.append(r)
            print(f"  [{i:3d}/{args.n}] {r['alias']:8s} {'OK' if r['ok'] else 'ERROR':5s} "
                  f"{r['segundos']:.2f}s {r.get('estado') or r.get('error', '')[:60]}")

    tiempos = [r["segundos"] for r in resultados if r["ok"]]
    exitos = len(tiempos)
    fallos = len(resultados) - exitos
    p50 = percentil(tiempos, 0.50)
    p95 = percentil(tiempos, 0.95)
    bajo_60 = sum(1 for t in tiempos if t < 60)
    resumen = {
        "fecha": datetime.now(timezone.utc).isoformat(),
        "url": URL_SOLICITUDES,
        "n": args.n,
        "concurrencia": args.concurrencia,
        "exitos": exitos,
        "fallos": fallos,
        "p50_s": p50,
        "p95_s": p95,
        "media_s": round(statistics.mean(tiempos), 3) if tiempos else None,
        "max_s": round(max(tiempos), 3) if tiempos else None,
        "bajo_60_s": bajo_60,
        "porcentaje_bajo_60_s": round(100 * bajo_60 / exitos, 2) if exitos else 0.0,
        "sla_60_s": bool(tiempos) and p95 < 60 and fallos == 0,
        "resultados": resultados,
    }
    salida = Path(args.salida)
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(json.dumps(resumen, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n===== RESUMEN LOAD TEST =====")
    print(f"Éxitos: {exitos}/{args.n}   fallos: {fallos}")
    print(f"p50: {p50:.2f}s   p95: {p95:.2f}s   máx: {resumen['max_s']}s")
    print(f"SLA 60 s: {resumen['porcentaje_bajo_60_s']:.1f} % de las solicitudes   -> "
          f"{'CUMPLE' if resumen['sla_60_s'] else 'NO CUMPLE'}")
    print(f"Informe: {salida}")
    return 0 if resumen["sla_60_s"] else 1


if __name__ == "__main__":
    sys.exit(main())
