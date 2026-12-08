"""Pruebas E2E de aceptación (definición de "MVP logrado"). Requieren el sistema levantado:
    python tools/run_all.py      (en otra terminal)   y luego   pytest tests/e2e -v
o todo junto:  python tools/test_all.py --e2e [--mvp 1]
Variable E2E_PUERTO_BASE para otra región (por ejemplo, 9000)."""
import os
import time
from datetime import datetime, timezone

import httpx
import pytest

from neolend_common.personas import imagen_documento_base64, persona_por_alias

BASE = int(os.environ.get("E2E_PUERTO_BASE", "8000"))
PUERTOS = {"bus": 8000, "solicitudes": 8001, "scoring": 8002, "fraude": 8003, "desembolsos": 8004, "cobranza": 8005,
           "inversionistas": 8006, "educacion": 8007, "auditoria": 8008, "simulador": 8009}
U = {n: f"http://localhost:{p + BASE - 8000}" for n, p in PUERTOS.items()}
FINALES = {"APROBADA", "RECHAZADA", "EN_REVISION", "DESEMBOLSADA", "DESEMBOLSO_FALLIDO"}
PERIODO = datetime.now(timezone.utc).strftime("%Y-%m")


@pytest.fixture(scope="session")
def http():
    with httpx.Client(timeout=95) as c:
        yield c


def esperar(fn, timeout=30.0, intervalo=0.5, mensaje="condición"):
    fin = time.time() + timeout
    ultimo = None
    while time.time() < fin:
        try:
            ultimo = fn()
            if ultimo:
                return ultimo
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
            pass
        time.sleep(intervalo)
    raise AssertionError(f"timeout esperando {mensaje} (último valor: {ultimo!r})")


def solicitar(http, alias, **cambios):
    """Hace la solicitud como la app (imagen del documento) y espera la decisión (máx. 90 s, el SLA)."""
    p = persona_por_alias(alias)
    sd = p["solicitud_demo"]
    cuerpo = {"documento_imagen_base64": imagen_documento_base64(alias), "documento_numero": None,
              "monto_usd": sd["monto_usd"], "plazo_meses": sd["plazo_meses"], "telefono": p["telefono"], "email": p["email"],
              "canal_desembolso": sd["canal_desembolso"], "comercio_id": None, "segmento": p["segmento"], "dispositivo_id": None}
    cuerpo.update(cambios)
    t0 = time.time()
    r = http.post(f"{U['solicitudes']}/v1/solicitudes", json=cuerpo)
    assert r.status_code in (200, 202), r.text
    sid = r.json()["solicitud_id"]
    est = esperar(lambda: (lambda j: j if j["estado"] in FINALES else None)(http.get(f"{U['solicitudes']}/v1/solicitudes/{sid}").json()),
                  timeout=90, intervalo=0.5, mensaje=f"decisión de {alias}")
    est["_segundos"] = time.time() - t0
    return est


def eventos_de(http, correlacion_id):
    return http.get(f"{U['bus']}/v1/eventos", params={"correlacion_id": correlacion_id, "limite": 500}).json()


def clave_publica(http, servicio, clave_id=None):
    claves = http.get(f"{U[servicio]}/v1/claves-publicas").json()["claves"]
    for c in claves:
        if clave_id is None or c["clave_id"] == clave_id:
            return c["clave_publica_b64"]
    raise AssertionError(f"no hay clave {clave_id} en {servicio}")
