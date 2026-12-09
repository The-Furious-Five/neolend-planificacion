"""Registro blue/green de modelos (ADR-007). Dos ranuras: BLUE y GREEN; un puntero `activo` que se cambia
de forma atómica bajo un lock. Cada evaluación toma (color, modelo) al empezar y termina con ese modelo."""
import hashlib
import math
import threading

from neolend_common.personas import cargar_personas
from neolend_common.tiempo import ahora_iso

from .modelo_referencia import VARIABLES, calcular_variables, cargar_modelo, puntuar
from .sesgo import auditar_sesgo

COLORES = ("BLUE", "GREEN")


class ErrorSmokeTest(Exception):
    """El modelo no pasó el smoke test; no se despliega."""


class ErrorSesgo(Exception):
    """El modelo no pasó el control de sesgo (impacto dispar < 0,8)."""

    def __init__(self, auditoria: dict):
        super().__init__(f"impacto dispar por debajo del umbral: {auditoria['impacto_dispar']}")
        self.auditoria = auditoria


class RanuraVacia(Exception):
    """Se intentó activar una ranura sin modelo cargado."""


def cubeta_canary(solicitud_id: str) -> int:
    """Cubeta 0..99 determinista por solicitud (A1)."""
    return int(hashlib.sha256(solicitud_id.encode("utf-8")).hexdigest(), 16) % 100


def otro_color(color: str) -> str:
    return "GREEN" if color == "BLUE" else "BLUE"


def _fuentes_fake(externo: dict):
    buro = None if externo["buro"].get("comportamiento") == "FALLA" else externo["buro"]
    return buro, externo["servicios_publicos"], externo["billetera"], externo["ecommerce"]


def smoke_test(modelo: dict) -> dict:
    """Puntúa las 8 personas de prueba: puntaje en [300, 850], 11 contribuciones SHAP y
    base + Σφ = logit (tolerancia 1e-6, calculado sin redondeo). Lanza ErrorSmokeTest."""
    try:
        w, mu, b0 = modelo["pesos"], modelo["medias_referencia"], float(modelo["intercepto"])
        for k in VARIABLES:
            if not (math.isfinite(float(w[k])) and math.isfinite(float(mu[k]))):
                raise ErrorSmokeTest(f"peso o media no finitos en {k}")
        puntajes = []
        for p in cargar_personas():
            sol = p["solicitud_demo"]
            x, _ = calcular_variables(*_fuentes_fake(p["externo"]), 0, sol["monto_usd"], sol["plazo_meses"], mu)
            r = puntuar(modelo, x)
            if not 300 <= r["puntaje"] <= 850:
                raise ErrorSmokeTest(f"{p['alias']}: puntaje fuera de rango {r['puntaje']}")
            if len(r["explicacion_shap"]) != 11:
                raise ErrorSmokeTest(f"{p['alias']}: {len(r['explicacion_shap'])} contribuciones SHAP")
            logit = b0 + sum(w[k] * x[k] for k in VARIABLES)
            base = b0 + sum(w[k] * mu[k] for k in VARIABLES)
            phi = sum(w[k] * (x[k] - mu[k]) for k in VARIABLES)
            if not math.isfinite(logit) or abs(base + phi - logit) > 1e-6:
                raise ErrorSmokeTest(f"{p['alias']}: propiedad SHAP no se cumple")
            puntajes.append(r["puntaje"])
    except ErrorSmokeTest:
        raise
    except Exception as e:  # claves faltantes, tipos inválidos, etc.
        raise ErrorSmokeTest(f"modelo inválido: {e!r}") from e
    return {"personas": len(puntajes), "puntaje_min": min(puntajes), "puntaje_max": max(puntajes)}


class RegistroModelos:
    def __init__(self, version_inicial: str = "v1", dir_modelos=None):
        self.dir_modelos = dir_modelos
        self._lock = threading.Lock()
        self.ranuras: dict[str, dict | None] = {"BLUE": None, "GREEN": None}
        self.cargado_en: dict[str, str | None] = {"BLUE": None, "GREEN": None}
        self.activo = "BLUE"
        self.canary_pct = 0
        self.ultimo_rollback_automatico: dict | None = None
        self.cargar("BLUE", cargar_modelo(version_inicial, dir_modelos))

    def cargar(self, color: str, modelo: dict) -> None:
        with self._lock:
            self.ranuras[color] = modelo
            self.cargado_en[color] = ahora_iso()

    def desplegar(self, version: str) -> dict:
        """Carga `version` en la ranura inactiva tras pasar el smoke test y el control de sesgo.
        Lanza FileNotFoundError, ErrorSmokeTest o ErrorSesgo (la ranura queda como estaba)."""
        modelo = cargar_modelo(version, self.dir_modelos)
        resultado = smoke_test(modelo)
        auditoria = auditar_sesgo(modelo)
        if not auditoria["aprobado"]:
            raise ErrorSesgo(auditoria)
        self.cargar(self.inactivo, modelo)
        return {**resultado, "auditoria_sesgo": auditoria}

    def tomar(self, solicitud_id: str | None = None) -> tuple[str, dict]:
        """(color, modelo) para esta evaluación (referencia estable hasta que termine).
        Con canary activo, el `canary_pct` % de las solicitudes (por cubeta de sha256) va a la ranura inactiva."""
        with self._lock:
            inactivo = otro_color(self.activo)
            if (self.canary_pct > 0 and solicitud_id and self.ranuras[inactivo] is not None
                    and cubeta_canary(solicitud_id) < self.canary_pct):
                return inactivo, self.ranuras[inactivo]
            return self.activo, self.ranuras[self.activo]

    def fijar_canary(self, porcentaje: int) -> None:
        with self._lock:
            if porcentaje > 0 and self.ranuras[otro_color(self.activo)] is None:
                raise RanuraVacia(otro_color(self.activo))
            self.canary_pct = int(porcentaje)

    def activar(self, color: str) -> str | None:
        """Cambio atómico del puntero. Devuelve la versión que estaba activa antes."""
        with self._lock:
            if self.ranuras.get(color) is None:
                raise RanuraVacia(color)
            anterior = self.ranuras[self.activo]["version"]
            self.activo = color
            self.canary_pct = 0
            return anterior

    def rollback(self) -> str:
        """Activa la otra ranura. Devuelve el color que queda activo."""
        destino = otro_color(self.activo)
        self.activar(destino)
        return destino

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
            return {"activo": self.activo, "canary_porcentaje": self.canary_pct, "ranuras": ranuras,
                    "ultimo_rollback_automatico": self.ultimo_rollback_automatico}
