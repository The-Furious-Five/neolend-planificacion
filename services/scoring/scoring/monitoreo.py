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


# ---------------------------------------------------------------- A4: deriva (PSI)
PUNTAJE_MIN, PUNTAJE_MAX, N_CUBETAS = 300, 850, 10
ANCHO_CUBETA = (PUNTAJE_MAX - PUNTAJE_MIN) / N_CUBETAS   # 55 puntos
UMBRAL_PSI = 0.25
_EPS = 1e-4


def cubeta_puntaje(puntaje: float) -> int:
    return min(N_CUBETAS - 1, max(0, int((puntaje - PUNTAJE_MIN) // ANCHO_CUBETA)))


def distribucion(puntajes) -> list[float]:
    cuenta = [0] * N_CUBETAS
    for p in puntajes:
        cuenta[cubeta_puntaje(p)] += 1
    n = sum(cuenta)
    return [c / n for c in cuenta] if n else [0.0] * N_CUBETAS


def psi(referencia, actual) -> float:
    """Population Stability Index = Σ (a - r) · ln(a / r); cubetas vacías con ε = 1e-4."""
    import math
    r, a = distribucion(referencia), distribucion(actual)
    total = sum((max(ai, _EPS) - max(ri, _EPS)) * math.log(max(ai, _EPS) / max(ri, _EPS)) for ri, ai in zip(r, a))
    return round(total, 6)


# ---------------------------------------------------------------- A6: métricas Prometheus
LIMITES_LATENCIA_S = (0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 20.0, 30.0, 60.0)


class Metricas:
    """Contadores de proceso (no se reinician con el canary)."""

    def __init__(self):
        self._lock = threading.Lock()
        self.evaluaciones = {c: 0 for c in COLORES}
        self.cubetas = [0] * len(LIMITES_LATENCIA_S)   # no acumuladas; se acumulan al exponer
        self.suma_s = 0.0
        self.cuenta = 0

    def observar(self, color: str, duracion_s: float) -> None:
        with self._lock:
            self.evaluaciones[color] += 1
            self.suma_s += duracion_s
            self.cuenta += 1
            for i, limite in enumerate(LIMITES_LATENCIA_S):
                if duracion_s <= limite:
                    self.cubetas[i] += 1
                    break

    def texto(self, estado_circuito: int, cache_aciertos: int, cache_fallos: int, activo: str, version_activa: str) -> str:
        with self._lock:
            l = ["# HELP scoring_evaluaciones_total Evaluaciones de scoring completadas por color de modelo.",
                 "# TYPE scoring_evaluaciones_total counter"]
            l += [f'scoring_evaluaciones_total{{color="{c}"}} {n}' for c, n in self.evaluaciones.items()]
            l += ["# HELP scoring_evaluacion_duracion_segundos Latencia de POST /v1/evaluaciones.",
                  "# TYPE scoring_evaluacion_duracion_segundos histogram"]
            acumulado = 0
            for limite, n in zip(LIMITES_LATENCIA_S, self.cubetas):
                acumulado += n
                l.append(f'scoring_evaluacion_duracion_segundos_bucket{{le="{limite:g}"}} {acumulado}')
            l.append(f'scoring_evaluacion_duracion_segundos_bucket{{le="+Inf"}} {self.cuenta}')
            l.append(f"scoring_evaluacion_duracion_segundos_sum {self.suma_s:.6f}")
            l.append(f"scoring_evaluacion_duracion_segundos_count {self.cuenta}")
        l += ["# HELP scoring_circuito_estado Estado del circuit breaker del buró (0 CERRADO, 1 SEMI_ABIERTO, 2 ABIERTO).",
              "# TYPE scoring_circuito_estado gauge", f"scoring_circuito_estado {estado_circuito}",
              "# HELP scoring_cache_aciertos_total Consultas al buró resueltas con la caché fresca.",
              "# TYPE scoring_cache_aciertos_total counter", f"scoring_cache_aciertos_total {cache_aciertos}",
              "# HELP scoring_cache_fallos_total Consultas al buró sin caché fresca.",
              "# TYPE scoring_cache_fallos_total counter", f"scoring_cache_fallos_total {cache_fallos}",
              "# HELP scoring_modelo_activo Modelo activo (blue/green).",
              "# TYPE scoring_modelo_activo gauge", f'scoring_modelo_activo{{color="{activo}",version="{version_activa}"}} 1']
        return "\n".join(l) + "\n"
