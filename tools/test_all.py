"""Corre las pruebas de cada componente en un proceso pytest separado (evita choques de nombres).
Uso:
  python tools/test_all.py                      # lib + plataforma + servicios
  python tools/test_all.py --solo scoring       # uno o varios (separados por coma): lib,bus,simulador,<servicio>
  python tools/test_all.py --e2e                # levanta todo (run_all) y corre tests/e2e
  python tools/test_all.py --e2e --mvp 1        # solo E2E del MVP 1
"""
import argparse
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
from _comun import RAIZ, SERVICIOS, mal, ok  # noqa: E402

COMPONENTES = {"lib": "libs/neolend_common", **{n: c for n, (_, c, _) in SERVICIOS.items()}}

ap = argparse.ArgumentParser()
ap.add_argument("--solo", default="")
ap.add_argument("--e2e", action="store_true")
ap.add_argument("--mvp", default="")
a = ap.parse_args()


def correr(nombre, carpeta):
    ruta = RAIZ / carpeta
    if not (ruta / "tests").exists():
        print(f"   {nombre}: (sin carpeta tests todavía)")
        return None
    t0 = time.time()
    r = subprocess.run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-p", "no:warnings", "tests"], cwd=ruta, capture_output=True, text=True)
    lineas = [x for x in r.stdout.strip().splitlines() if any(k in x for k in ("passed", "failed", "error", "no tests"))]
    ultima = (lineas or r.stdout.strip().splitlines() or ["(sin salida)"])[-1]
    (ok if r.returncode == 0 else mal)(f"{nombre:15s} {ultima}  ({time.time()-t0:.1f}s)")
    if r.returncode != 0:
        print("\n".join(r.stdout.strip().splitlines()[-25:]))
        print(r.stderr[-1500:])
    return r.returncode == 0


if a.e2e:
    import httpx
    proc = subprocess.Popen([sys.executable, str(RAIZ / "tools" / "run_all.py"), "--silencioso"], cwd=RAIZ)
    try:
        for _ in range(60):
            try:
                if httpx.get("http://localhost:8000/salud", timeout=1).status_code == 200 and httpx.get("http://localhost:8009/salud", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(1)
        time.sleep(3)
        filtro = ["-k", f"mvp{a.mvp}"] if a.mvp else []
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/e2e", "-rA", *filtro], cwd=RAIZ)
        sys.exit(r.returncode)
    finally:
        proc.terminate()
        proc.wait(timeout=20)

elegidos = [s.strip() for s in a.solo.split(",") if s.strip()] or list(COMPONENTES)
resultados = [correr(n, COMPONENTES[n]) for n in elegidos if n in COMPONENTES]
fallos = sum(1 for r in resultados if r is False)
print("\nRESUMEN:", "TODO EN VERDE" if fallos == 0 else f"{fallos} componente(s) en rojo")
sys.exit(1 if fallos else 0)
