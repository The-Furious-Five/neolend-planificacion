import os
from dataclasses import dataclass, field
from pathlib import Path

RAIZ_SERVICIO = Path(__file__).resolve().parents[1]


def _env(nombre: str, defecto: str) -> str:
    # Windows resuelve localhost primero a ::1 y uvicorn solo escucha IPv4: ~2 s por llamada.
    return os.environ.get(nombre, defecto).replace("//localhost:", "//127.0.0.1:")


@dataclass
class Config:
    """Configuración por variables de entorno (ver AGENTS.md §3). En pruebas se construye a mano."""
    nombre: str = "cobranza"
    puerto: int = 8005
    db_path: str = field(default_factory=lambda: _env("DB_PATH", str(RAIZ_SERVICIO / "data" / "cobranza.db")))
    dir_datos: str = field(default_factory=lambda: _env("DIR_DATOS", str(RAIZ_SERVICIO / "data")))
    bus_url: str = field(default_factory=lambda: _env("BUS_URL", "http://localhost:8000"))
    simulador_url: str = field(default_factory=lambda: _env("SIMULADOR_URL", "http://localhost:8009"))
    modo_externos: str = field(default_factory=lambda: _env("MODO_EXTERNOS", "fake"))  # fake | http
    region: str = field(default_factory=lambda: _env("REGION", "region-a"))
    # URLs de otros servicios (solo si hay llamada síncrona)
    solicitudes_url: str = field(default_factory=lambda: _env("SOLICITUDES_URL", "http://localhost:8001"))
    scoring_url: str = field(default_factory=lambda: _env("SCORING_URL", "http://localhost:8002"))
    fraude_url: str = field(default_factory=lambda: _env("FRAUDE_URL", "http://localhost:8003"))
    # Opciones del servicio (agregar aquí las de tu SPEC, siempre con valor por defecto)
    procesamiento_sincrono: bool = field(default_factory=lambda: _env("PROCESAMIENTO_SINCRONO", "false") == "true")
    publicar_inmediato: bool = True
    # A3: hilo que reintenta publicar el outbox (si el bus estuvo caído). En pruebas se apaga.
    publicador_outbox: bool = field(default_factory=lambda: _env("PUBLICADOR_OUTBOX", "true") == "true")
    intervalo_outbox_s: float = field(default_factory=lambda: float(_env("INTERVALO_OUTBOX_S", "2")))
