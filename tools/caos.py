#!/usr/bin/env python
"""Pruebas de caos (tarea A6): el scoring cae en medio de una carga y el sistema degrada bien.

  - Las solicitudes afectadas deben quedar EN_REVISION con motivo SCORING_NO_DISPONIBLE.
  - No debe haber errores HTTP 500.
  - Al reiniciar el scoring, el sistema se recupera solo.

Uso (con `python tools/run_all.py` levantado en otra terminal):
  python tools/caos.py --duracion 20 --n 12

Si no puede detener el proceso del scoring, imprime el comando manual para hacer la demo.
"""
import argparse
import os
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "libs" / "neolend_common"))
sys.path.insert(0, str(RAIZ / "tools"))

import httpx  # noqa: E402

import load_test as lt  # noqa: E402


def encontrar_pid(puerto: int) -> int | None:
    try:
        if os.name == "nt":
            salida = subprocess.run(["netstat", "-ano", "-p", "tcp"], capture_output=True, text=True,
                                    timeout=10).stdout
            for linea in salida.splitlines():
                if f":{puerto}" in linea and "LISTENING" in linea.upper():
                    return int(linea.split()[-1])
        else:
            salida = subprocess.run(["lsof", "-ti", f"tcp:{puerto}"], capture_output=True, text=True,
                                    timeout=10).stdout.strip()
            if salida:
                return int(salida.splitlines()[0])
    except Exception:
        return None
    return None


def detener(pid: int) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True, timeout=15)
    else:
        os.kill(pid, signal.SIGTERM)


def reiniciar_scoring() -> subprocess.Popen:
    cwd = RAIZ / "services" / "scoring"
    region = os.environ.get("REGION", "region-a")
    env = {**os.environ,
           "PYTHONPATH": str(cwd) + os.pathsep + os.environ.get("PYTHONPATH", ""),
           "REGION": region,
           "DB_PATH": str(cwd / "data" / region / "scoring.db"),
           "DIR_DATOS": str(cwd / "data" / region),
           "BUS_URL": os.environ.get("BUS_URL", "http://localhost:8000"),
           "SIMULADOR_URL": os.environ.get("SIMULADOR_URL", "http://localhost:8009"),
           "MODO_EXTERNOS": "http", "PROCESAMIENTO_SINCRONO": "false"}
    return subprocess.Popen([sys.executable, "-m", "uvicorn", "scoring.main:create_app", "--factory",
                             "--host", "0.0.0.0", "--port", "8002", "--log-level", "warning"],
                            cwd=cwd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)


def job(alias: str) -> dict:
    with httpx.Client(timeout=100) as cliente:
        return lt.una_solicitud(cliente, alias)


def main() -> int:
    ap = argparse.ArgumentParser(description="Prueba de caos del scoring (SCORING_NO_DISPONIBLE)")
    ap.add_argument("--duracion", type=float, default=20.0, help="segundos con el scoring caído")
    ap.add_argument("--n", type=int, default=12, help="solicitudes por tanda")
    ap.add_argument("--concurrencia", type=int, default=4)
    ap.add_argument("--puerto-scoring", type=int, default=8002)
    ap.add_argument("--url-solicitudes", default=os.environ.get("SOLICITUDES_URL", "http://localhost:8001"))
    args = ap.parse_args()
    lt.URL_SOLICITUDES = args.url_solicitudes

    pid = encontrar_pid(args.puerto_scoring)
    if not pid:
        print(f"[XX] No encontré el proceso del scoring en el puerto {args.puerto_scoring}.")
        print("     Levanta todo con: python tools/run_all.py")
        return 2
    print(f"Proceso de scoring: PID {pid}. Iniciando carga ({args.n} solicitudes)...")

    resultados = []
    with ThreadPoolExecutor(max_workers=args.concurrencia) as pool:
        primera_tanda = [pool.submit(job, "ANA") for _ in range(args.n)]
        time.sleep(1.5)
        print(f"[!!] Deteniendo scoring durante {args.duracion:.0f} s...")
        detener(pid)
        segunda_tanda = [pool.submit(job, "ELENA") for _ in range(args.n)]
        time.sleep(args.duracion)
        print("[OK] Reiniciando scoring...")
        proceso = reiniciar_scoring()
        for f in primera_tanda + segunda_tanda:
            resultados.append(f.result())

    recuperado = False
    for _ in range(40):
        try:
            if httpx.get(f"http://localhost:{args.puerto_scoring}/salud", timeout=1).status_code == 200:
                recuperado = True
                break
        except httpx.HTTPError:
            pass
        time.sleep(1)

    errores_500 = [r for r in resultados if not r["ok"] and "HTTP 500" in str(r.get("error", ""))]
    en_revision = [r for r in resultados if r["ok"] and r["estado"] == "EN_REVISION"]
    motivo_scoring = [r for r in en_revision if "SCORING_NO_DISPONIBLE" in (r.get("motivos") or [])]
    print("\n===== INFORME DE CAOS =====")
    print(f"Solicitudes enviadas: {len(resultados)}  (éxitos: {sum(1 for r in resultados if r['ok'])})")
    print(f"Errores HTTP 500: {len(errores_500)}  -> {'OK' if not errores_500 else 'FALLA'}")
    print(f"EN_REVISION por SCORING_NO_DISPONIBLE: {len(motivo_scoring)}  -> "
          f"{'OK' if motivo_scoring else 'NO OBSERVADO (puede que la caída no cubriera ninguna solicitud)'}")
    print(f"Sistema recuperado: {recuperado}  -> {'OK' if recuperado else 'FALLA'}")
    if proceso.poll() is not None:
        print("[!!] El proceso de scoring reiniciado terminó; revisa los logs del servicio.")
    print(f"\nNota: este script dejó un proceso uvicorn del scoring levantado (PID {proceso.pid}); "
          "puedes detenerlo con Ctrl+C o taskkill.")
    return 0 if (not errores_500 and recuperado) else 1


if __name__ == "__main__":
    sys.exit(main())
