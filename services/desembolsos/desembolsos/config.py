import json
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
    nombre: str = "desembolsos"
    puerto: int = 8004
    db_path: str = field(default_factory=lambda: _env("DB_PATH", str(RAIZ_SERVICIO / "data" / "desembolsos.db")))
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
    desembolsos_url: str = field(default_factory=lambda: _env("DESEMBOLSOS_URL", "http://localhost:8004"))
    esperas_reintento: tuple = (0.5, 1.0, 2.0)  # 3 intentos por canal; (0, 0, 0) en pruebas
    banco_asincrono: bool = field(default_factory=lambda: _env("BANCO_ASINCRONO", "true") == "true")
    conciliar_tras_s: float = field(default_factory=lambda: float(_env("CONCILIAR_TRAS_S", "60")))
    # Límite diario (USD) por proveedor; los que no aparecen no tienen límite
    limites_diarios: dict = field(default_factory=lambda: json.loads(
        _env("LIMITES_DIARIOS", '{"BILLETERA_A": 10000, "BILLETERA_B": 10000}')))
    intervalo_fondo_s: float = 2.0  # hilo que publica el outbox y concilia; 0 = apagado (pruebas)
