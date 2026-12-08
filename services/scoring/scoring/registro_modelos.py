"""Registro blue/green de modelos (ADR-007). Dos ranuras: BLUE y GREEN; un puntero `activo` que se cambia
de forma atómica bajo un lock. Cada evaluación toma (color, modelo) al empezar y termina con ese modelo."""
import threading

from neolend_common.tiempo import ahora_iso

from .modelo_referencia import cargar_modelo

COLORES = ("BLUE", "GREEN")


def otro_color(color: str) -> str:
    return "GREEN" if color == "BLUE" else "BLUE"


class RegistroModelos:
    def __init__(self, version_inicial: str = "v1"):
        self._lock = threading.Lock()
        self.ranuras: dict[str, dict | None] = {"BLUE": None, "GREEN": None}
        self.cargado_en: dict[str, str | None] = {"BLUE": None, "GREEN": None}
        self.activo = "BLUE"
        self.cargar("BLUE", cargar_modelo(version_inicial))

    def cargar(self, color: str, modelo: dict) -> None:
        with self._lock:
            self.ranuras[color] = modelo
            self.cargado_en[color] = ahora_iso()

    def tomar(self) -> tuple[str, dict]:
        """(color, modelo) activos en este instante (referencia estable para toda la evaluación)."""
        with self._lock:
            return self.activo, self.ranuras[self.activo]

    @property
    def inactivo(self) -> str:
        return otro_color(self.activo)

    def resumen(self) -> dict:
        with self._lock:
            ranuras = {}
            for c in COLORES:
                m = self.ranuras[c]
                ranuras[c] = None if m is None else {"version": m["version"], "hash_sha256": m["hash_sha256"],
                                                     "cargado_en": self.cargado_en[c]}
            return {"activo": self.activo, "ranuras": ranuras}
