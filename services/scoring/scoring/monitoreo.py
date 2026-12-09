"""Estadísticas de evaluaciones por color de modelo (A1 comparación, A2 rollback automático)."""
import threading
from collections import deque

COLORES = ("BLUE", "GREEN")


class EstadisticasModelos:
    def __init__(self, ventana: int = 50):
        self.ventana = ventana
        self._lock = threading.Lock()
        self.reiniciar()

    def reiniciar(self) -> None:
        with self._lock:
            self._datos = {c: {"version": None, "conteo": 0, "errores": 0, "suma_puntaje": 0, "suma_pd": 0.0,
                               "banda_ab": 0, "ultimas": deque(maxlen=self.ventana)} for c in COLORES}

    def registrar(self, color: str, version: str, pd: float, puntaje: int, banda: str) -> None:
        with self._lock:
            d = self._datos[color]
            d["version"] = version
            d["conteo"] += 1
            d["suma_puntaje"] += puntaje
            d["suma_pd"] += pd
            d["banda_ab"] += banda in ("A", "B")
            d["ultimas"].append((False, pd))

    def registrar_error(self, color: str, version: str) -> None:
        with self._lock:
            d = self._datos[color]
            d["version"] = version
            d["errores"] += 1
            d["ultimas"].append((True, None))

    def ultimas(self, color: str) -> dict:
        """Resumen de las últimas `ventana` evaluaciones de un color: n, tasa de error y PD media."""
        with self._lock:
            u = list(self._datos[color]["ultimas"])
        pds = [pd for err, pd in u if not err]
        return {"n": len(u), "tasa_error": (sum(1 for err, _ in u if err) / len(u)) if u else 0.0,
                "pd_media": (sum(pds) / len(pds)) if pds else None}

    def comparacion(self) -> dict:
        with self._lock:
            r = {}
            for c, d in self._datos.items():
                n = d["conteo"]
                r[c] = {"version": d["version"], "conteo": n, "errores": d["errores"],
                        "puntaje_medio": round(d["suma_puntaje"] / n, 2) if n else None,
                        "pd_media": round(d["suma_pd"] / n, 4) if n else None,
                        "pct_banda_AB": round(100 * d["banda_ab"] / n, 2) if n else None}
            return r
