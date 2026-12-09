import os
from dataclasses import dataclass, field
from pathlib import Path

RAIZ_SERVICIO = Path(__file__).resolve().parents[1]

# A6: analistas de riesgo (asignación round-robin)
ANALISTAS = ["ana.risk", "beto.risk", "caro.risk"]

# A5: catálogo de comercios afiliados (punto de venta). El desembolso va a la cuenta del comercio.
COMERCIOS = {
    "COM-001": {"comercio_id": "COM-001", "nombre": "Electro Hogar Andino", "rubro": "Electrodomésticos", "cuenta": "CTA-200-0000001"},
    "COM-002": {"comercio_id": "COM-002", "nombre": "Farmacia Vida Sana", "rubro": "Salud", "cuenta": "CTA-200-0000002"},
    "COM-003": {"comercio_id": "COM-003", "nombre": "Ferretería El Constructor", "rubro": "Construcción", "cuenta": "CTA-200-0000003"},
}


def _env(nombre: str, defecto: str) -> str:
    return os.environ.get(nombre, defecto)


def _env_bool(nombre: str, defecto: bool) -> bool:
    return _env(nombre, "true" if defecto else "false").strip().lower() in {"1", "true", "si", "sí", "yes"}


@dataclass
class Config:
    """Configuración por variables de entorno (ver AGENTS.md §3). En pruebas se construye a mano."""
    nombre: str = "solicitudes"
    puerto: int = 8001
    db_path: str = field(default_factory=lambda: _env("DB_PATH", str(RAIZ_SERVICIO / "data" / "solicitudes.db")))
    dir_datos: str = field(default_factory=lambda: _env("DIR_DATOS", str(RAIZ_SERVICIO / "data")))
    bus_url: str = field(default_factory=lambda: _env("BUS_URL", "http://localhost:8000"))
    simulador_url: str = field(default_factory=lambda: _env("SIMULADOR_URL", "http://localhost:8009"))
    modo_externos: str = field(default_factory=lambda: _env("MODO_EXTERNOS", "fake"))  # fake | http (OCR del simulador)
    region: str = field(default_factory=lambda: _env("REGION", "region-a"))
    # URLs de otros servicios (solo si hay llamada síncrona)
    solicitudes_url: str = field(default_factory=lambda: _env("SOLICITUDES_URL", "http://localhost:8001"))
    scoring_url: str = field(default_factory=lambda: _env("SCORING_URL", "http://localhost:8002"))
    fraude_url: str = field(default_factory=lambda: _env("FRAUDE_URL", "http://localhost:8003"))
    # Adaptadores de fraude y scoring: "fake" | "http". Vacío = igual que modo_externos.
    fraude_modo: str = field(default_factory=lambda: _env("FRAUDE_MODO", ""))
    scoring_modo: str = field(default_factory=lambda: _env("SCORING_MODO", ""))
    # Opciones del servicio (SPEC), siempre con valor por defecto
    procesamiento_sincrono: bool = field(default_factory=lambda: _env("PROCESAMIENTO_SINCRONO", "false") == "true")
    publicar_inmediato: bool = True
    publicador_outbox_activo: bool = field(default_factory=lambda: _env_bool("OUTBOX_PUBLICADOR", True))
    intervalo_outbox_s: float = field(default_factory=lambda: float(_env("OUTBOX_INTERVALO_S", "0.5")))
    timeout_ocr_s: float = field(default_factory=lambda: float(_env("TIMEOUT_OCR_S", "10")))
    timeout_fraude_s: float = field(default_factory=lambda: float(_env("TIMEOUT_FRAUDE_S", "10")))
    timeout_scoring_s: float = field(default_factory=lambda: float(_env("TIMEOUT_SCORING_S", "60")))
    # A4: presupuesto total de la saga (cumple el SLA de 90 s de la decisión automática)
    saga_timeout_total_s: float = field(default_factory=lambda: float(_env("SAGA_TIMEOUT_TOTAL_S", "85")))
    hilos_saga: int = field(default_factory=lambda: int(_env("HILOS_SAGA", "16")))
    reanudar_sagas_al_iniciar: bool = field(default_factory=lambda: _env_bool("REANUDAR_SAGAS", True))
    # A2: anti-duplicado (mismo documento con una solicitud RECIBIDA/EN_EVALUACION). 0 = desactivado.
    ventana_antiduplicado_s: float = field(default_factory=lambda: float(_env("ANTIDUPLICADO_VENTANA_S", "600")))
    # A6: gestión de analistas
    sla_revision_horas: float = 4.0
    analistas: list = field(default_factory=lambda: list(ANALISTAS))
    comercios: dict = field(default_factory=lambda: dict(COMERCIOS))
    # A1: snapshot cada N eventos
    cada_snapshot: int = 5

    def __post_init__(self) -> None:
        self.fraude_modo = (self.fraude_modo or self.modo_externos).lower()
        self.scoring_modo = (self.scoring_modo or self.modo_externos).lower()
        self.modo_externos = self.modo_externos.lower()

    @property
    def dir_documentos(self) -> Path:
        return Path(self.dir_datos) / "documentos"
