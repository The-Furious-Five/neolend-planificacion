import os
from dataclasses import dataclass, field
from pathlib import Path

RAIZ_SERVICIO = Path(__file__).resolve().parents[1]


def _env(nombre: str, defecto: str) -> str:
    return os.environ.get(nombre, defecto)


@dataclass
class Config:
    """Configuración por variables de entorno (ver AGENTS.md §3). En pruebas se construye a mano."""
    nombre: str = "auditoria"
    puerto: int = 8008
    db_path: str = field(default_factory=lambda: _env("DB_PATH", str(RAIZ_SERVICIO / "data" / "auditoria.db")))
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
    anios_retencion: int = field(default_factory=lambda: int(_env("ANIOS_RETENCION", "10")))
    scoring_cache_segundos: int = field(default_factory=lambda: int(_env("SCORING_CACHE_SEGUNDOS", "60")))
    reporte_automatico: bool = field(default_factory=lambda: _env("REPORTE_AUTOMATICO", "0") == "1")
    # Claves de scoring inyectables en pruebas: {clave_id: clave_publica_b64}
    claves_scoring: dict = field(default_factory=dict)

    @property
    def claves_dir(self) -> Path:
        return Path(self.dir_datos) / "claves"

    @property
    def claves_tmp_dir(self) -> Path:
        return Path(self.dir_datos) / "tmp"

    @property
    def worm_dir(self) -> Path:
        return Path(self.dir_datos) / "worm"
