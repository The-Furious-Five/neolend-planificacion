"""Verifica el entorno local. Uso: python tools/doctor.py"""
import importlib
import socket
import subprocess
import sys

sys.path.insert(0, __import__("os").path.dirname(__file__))
from _comun import RAIZ, SERVICIOS, aviso, mal, ok  # noqa: E402

errores = 0
if sys.version_info >= (3, 10):
    ok(f"Python {sys.version.split()[0]}")
else:
    mal(f"Python {sys.version.split()[0]}: se necesita 3.10 o superior"); errores += 1
if sys.prefix == sys.base_prefix:
    aviso("No estás dentro de un entorno virtual (.venv). Recomendado: python3 -m venv .venv && source .venv/bin/activate")
for mod in ["fastapi", "uvicorn", "httpx", "pydantic", "cryptography", "jsonschema", "pytest", "neolend_common"]:
    try:
        importlib.import_module(mod); ok(f"import {mod}")
    except Exception as e:  # noqa: BLE001
        mal(f"import {mod}: {e}  ->  pip install -r requirements.txt"); errores += 1
try:
    r = subprocess.run([sys.executable, str(RAIZ / "tools" / "check_contracts.py"), "--silencioso"], capture_output=True, text=True)
    (ok if r.returncode == 0 else mal)("contratos válidos" if r.returncode == 0 else f"contratos inválidos:\n{r.stdout}{r.stderr}")
    errores += r.returncode != 0
except Exception as e:  # noqa: BLE001
    mal(f"check_contracts: {e}"); errores += 1
for nombre, (puerto, _, _) in SERVICIOS.items():
    with socket.socket() as s:
        s.settimeout(0.2)
        if s.connect_ex(("127.0.0.1", puerto)) == 0:
            aviso(f"puerto {puerto} ({nombre}) ocupado: ¿ya corre run_all? Si no, usa --puerto-base")
r = subprocess.run(["git", "config", "user.name"], capture_output=True, text=True, cwd=RAIZ)
(ok if r.stdout.strip() else aviso)(f"git user.name = {r.stdout.strip() or '(vacío: git config --global user.name \"Tu Nombre\")'}")
print()
print("TODO EN VERDE" if errores == 0 else f"{errores} problema(s): corrígelos antes de empezar")
sys.exit(1 if errores else 0)
