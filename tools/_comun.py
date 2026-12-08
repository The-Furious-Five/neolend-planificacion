"""Utilidades compartidas por los scripts de tools/ (CONGELADO)."""
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
SERVICIOS = {  # nombre: (puerto, carpeta, paquete)
    "bus": (8000, "plataforma/bus", "bus"),
    "simulador": (8009, "plataforma/simulador", "simulador"),
    "solicitudes": (8001, "services/solicitudes", "solicitudes"),
    "scoring": (8002, "services/scoring", "scoring"),
    "fraude": (8003, "services/fraude", "fraude"),
    "desembolsos": (8004, "services/desembolsos", "desembolsos"),
    "cobranza": (8005, "services/cobranza", "cobranza"),
    "inversionistas": (8006, "services/inversionistas", "inversionistas"),
    "educacion": (8007, "services/educacion", "educacion"),
    "auditoria": (8008, "services/auditoria", "auditoria"),
}
VERDE, ROJO, AMARILLO, FIN = ("\033[92m", "\033[91m", "\033[93m", "\033[0m") if sys.stdout.isatty() and os.name != "nt" else ("", "", "", "")


def ok(msg):
    print(f"{VERDE}[OK]{FIN} {msg}")


def mal(msg):
    print(f"{ROJO}[XX]{FIN} {msg}")


def aviso(msg):
    print(f"{AMARILLO}[!!]{FIN} {msg}")
