import os
from dataclasses import dataclass, field
from pathlib import Path

RAIZ_SERVICIO = Path(__file__).resolve().parents[1]


def _env(nombre: str, defecto: str) -> str:
    return os.environ.get(nombre, defecto)


@dataclass
class Config:
    """Configuración por variables de entorno (ver AGENTS.md §3). En pruebas se construye a mano."""
    nombre: str = "fraude"
    puerto: int = 8003
    db_path: str = field(default_factory=lambda: _env("DB_PATH", str(RAIZ_SERVICIO / "data" / "fraude.db")))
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
    intervalo_fondo_s: float = field(default_factory=lambda: float(_env("FRAUDE_INTERVALO_FONDO_S", "2")))  # reintento del outbox; 0 = apagado
    timeout_externos_s: float = field(default_factory=lambda: float(_env("FRAUDE_TIMEOUT_EXTERNOS_S", "2")))
    sinteticas: int = field(default_factory=lambda: int(_env("FRAUDE_SINTETICAS", "0")))  # A2: identidades sintéticas para prueba de carga

    def __post_init__(self):
        # En Windows, "localhost" prueba primero IPv6 y suma hasta 2 s por conexión: rompería el objetivo de < 1 s
        self.bus_url = self.bus_url.replace("//localhost", "//127.0.0.1")
        self.simulador_url = self.simulador_url.replace("//localhost", "//127.0.0.1")
