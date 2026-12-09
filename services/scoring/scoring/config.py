import os
from dataclasses import dataclass, field
from pathlib import Path

RAIZ_SERVICIO = Path(__file__).resolve().parents[1]


def _env(nombre: str, defecto: str) -> str:
    return os.environ.get(nombre, defecto)


@dataclass
class Config:
    """Configuración por variables de entorno (ver AGENTS.md §3). En pruebas se construye a mano."""
    nombre: str = "scoring"
    puerto: int = 8002
    db_path: str = field(default_factory=lambda: _env("DB_PATH", str(RAIZ_SERVICIO / "data" / "scoring.db")))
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
    # scoring: resiliencia del buró y firma
    cb_espera_s: float = field(default_factory=lambda: float(_env("CB_ESPERA_S", "30")))
    timeout_buro_s: float = field(default_factory=lambda: float(_env("TIMEOUT_BURO_S", "20")))
    timeout_fuentes_s: float = field(default_factory=lambda: float(_env("TIMEOUT_FUENTES_S", "5")))
    buro_tokens_por_s: float = field(default_factory=lambda: float(_env("BURO_TOKENS_POR_S", "9")))
    modelo_inicial: str = field(default_factory=lambda: _env("MODELO_INICIAL", "v1"))
    dir_modelos: str = field(default_factory=lambda: _env("DIR_MODELOS", str(RAIZ_SERVICIO / "scoring" / "modelos")))

    @property
    def clave_id(self) -> str:
        return f"scoring-{self.region}-1"

    @property
    def ruta_clave(self) -> str:
        return str(Path(self.dir_datos) / "claves" / "scoring_ed25519.key")
