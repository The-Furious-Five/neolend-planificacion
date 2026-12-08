"""Levanta TODO el sistema en local (un proceso uvicorn por componente). Ctrl+C detiene todo.
Uso:
  python tools/run_all.py                                  # región A, puertos 8000-8009, buró rápido
  python tools/run_all.py --modo-buro realista             # buró con 8-15 s de latencia (demo del circuit breaker)
  python tools/run_all.py --solo bus,simulador,scoring      # solo algunos
  python tools/run_all.py --region region-b --puerto-base 9000 --bus-par http://localhost:8000   # 2.ª región (activo-activo)
Logs: logs/<region>/<componente>.log   Datos: services/<svc>/data/<region>/"""
import argparse
import os
import signal
import subprocess
import sys
import time

import httpx

sys.stdout.reconfigure(line_buffering=True)
sys.path.insert(0, os.path.dirname(__file__))
from _comun import RAIZ, SERVICIOS, aviso, mal, ok  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--solo", default="")
ap.add_argument("--puerto-base", type=int, default=8000)
ap.add_argument("--region", default="region-a", choices=["region-a", "region-b"])
ap.add_argument("--bus-par", default="", help="URL del bus de la otra región para replicar eventos")
ap.add_argument("--modo-buro", default="rapido", choices=["rapido", "realista", "caido"])
ap.add_argument("--silencioso", action="store_true")
a = ap.parse_args()

desplaz = a.puerto_base - 8000
url = {n: f"http://localhost:{p + desplaz}" for n, (p, _, _) in SERVICIOS.items()}
elegidos = [s.strip() for s in a.solo.split(",") if s.strip()] or list(SERVICIOS)
dir_logs = RAIZ / "logs" / a.region
dir_logs.mkdir(parents=True, exist_ok=True)

env_comun = {**os.environ, "REGION": a.region, "MODO_EXTERNOS": "http", "FRAUDE_MODO": "http", "SCORING_MODO": "http",
             "BUS_URL": url["bus"], "SIMULADOR_URL": url["simulador"], "SIM_BURO_MODO": a.modo_buro,
             "PROCESAMIENTO_SINCRONO": "false", "PYTHONUNBUFFERED": "1"}
for n in SERVICIOS:
    env_comun[f"{n.upper()}_URL"] = url[n]
if a.bus_par:
    env_comun["BUS_PAR_URL"] = a.bus_par

procesos = {}
for nombre in elegidos:
    puerto, carpeta, paquete = SERVICIOS[nombre]
    cwd = RAIZ / carpeta
    if not (cwd / paquete / "main.py").exists():
        aviso(f"{nombre}: no existe {carpeta}/{paquete}/main.py (se omite)")
        continue
    env = {**env_comun, "DB_PATH": str(cwd / "data" / a.region / f"{nombre}.db"), "DIR_DATOS": str(cwd / "data" / a.region),
           "PYTHONPATH": str(cwd) + os.pathsep + os.environ.get("PYTHONPATH", "")}
    log = open(dir_logs / f"{nombre}.log", "w")
    procesos[nombre] = (subprocess.Popen([sys.executable, "-m", "uvicorn", f"{paquete}.main:create_app", "--factory",
                                          "--host", "0.0.0.0", "--port", str(puerto + desplaz), "--log-level", "warning"],
                                         cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT), log)


def detener(*_):
    for p, log in procesos.values():
        p.terminate()
    for p, log in procesos.values():
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            p.kill()
        log.close()
    sys.exit(0)


signal.signal(signal.SIGINT, detener)
signal.signal(signal.SIGTERM, detener)

limite = time.time() + 40
pendientes = set(procesos)
while pendientes and time.time() < limite:
    for n in list(pendientes):
        p, _ = procesos[n]
        if p.poll() is not None:
            mal(f"{n} terminó con código {p.returncode}. Últimas líneas de logs/{a.region}/{n}.log:")
            print("".join(open(dir_logs / f"{n}.log").readlines()[-15:]))
            pendientes.discard(n)
            continue
        try:
            if httpx.get(f"{url[n]}/salud", timeout=0.5).status_code == 200:
                ok(f"{n:15s} {url[n]}   docs: {url[n]}/docs")
                pendientes.discard(n)
        except httpx.HTTPError:
            pass
    time.sleep(0.3)
for n in pendientes:
    mal(f"{n} no respondió /salud en 40 s (ver logs/{a.region}/{n}.log)")

if not a.silencioso:
    print(f"""
Región {a.region}. Pantallas:
  App móvil ............ {url['solicitudes']}/app
  Consola analista ..... {url['solicitudes']}/analista
  Portal inversionistas  {url['inversionistas']}/portal
  Academia ............. {url['educacion']}/academia
  Consola regulador .... {url['auditoria']}/consola-regulador
  Simulador (control) .. {url['simulador']}/docs   Bus: {url['bus']}/v1/eventos
Ctrl+C para detener todo.""")
while True:
    time.sleep(1)
    for n, (p, _) in list(procesos.items()):
        if p.poll() is not None:
            mal(f"{n} se detuvo (código {p.returncode}); revisa logs/{a.region}/{n}.log")
            procesos.pop(n)
