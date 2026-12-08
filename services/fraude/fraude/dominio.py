"""Lógica pura de fraude (sin I/O): similitud, reglas, puntaje de riesgo y grafo de relaciones."""
import math
from collections import deque

UMBRAL_FRAUDE = 0.92
UMBRAL_SOSPECHA = 0.85
VELOCIDAD_MAXIMA, VELOCIDAD_MINUTOS = 20, 10
RED_DOCUMENTOS, RED_HORAS = 3, 24

DOC_ROBADO = "DOCUMENTO_REPORTADO_ROBADO"
BIO_COINCIDE = "BIOMETRIA_COINCIDE_IDENTIDAD_ROBADA"
BIO_SIMILAR = "BIOMETRIA_SIMILAR_IDENTIDAD_ROBADA"
VELOCIDAD = "VELOCIDAD_SOLICITUDES"
RED = "RED_DE_FRAUDE"
ILEGIBLE = "DOCUMENTO_ILEGIBLE"

# Riesgo mínimo que aporta cada regla; 1.0 = FRAUDE, el resto = SOSPECHOSO
RIESGO_REGLA = {DOC_ROBADO: 1.0, BIO_COINCIDE: 1.0, BIO_SIMILAR: 0.7, RED: 0.65, VELOCIDAD: 0.6, ILEGIBLE: 0.5}


def normalizar(v) -> tuple[float, ...]:
    norma = math.sqrt(sum(x * x for x in v))
    if not math.isfinite(norma) or norma == 0:
        raise ValueError("vector nulo o no finito")
    return tuple(x / norma for x in v)


def similitud_coseno(a, b) -> float:
    if len(a) != len(b):
        raise ValueError("dimensiones distintas")
    na, nb = normalizar(a), normalizar(b)
    return max(-1.0, min(1.0, sum(x * y for x, y in zip(na, nb))))


def evaluar_reglas(similitud_maxima: float, documento_robado: bool = False, verificaciones_recientes: int = 1,
                   documentos_por_contacto: int = 1, ilegible: bool = False) -> dict:
    """Los conteos incluyen la verificación actual. Devuelve resultado, puntaje_riesgo, similitud_maxima y reglas_activadas."""
    sim = round(similitud_maxima, 4)
    reglas = []
    if documento_robado:
        reglas.append(DOC_ROBADO)
    if sim >= UMBRAL_FRAUDE:
        reglas.append(BIO_COINCIDE)
    elif sim >= UMBRAL_SOSPECHA:
        reglas.append(BIO_SIMILAR)
    if verificaciones_recientes >= VELOCIDAD_MAXIMA:
        reglas.append(VELOCIDAD)
    if documentos_por_contacto >= RED_DOCUMENTOS:
        reglas.append(RED)
    if ilegible:
        reglas.append(ILEGIBLE)
    riesgo = max([round(max(0.0, sim) * 0.5, 4)] + [RIESGO_REGLA[r] for r in reglas])
    resultado = "FRAUDE" if any(RIESGO_REGLA[r] == 1.0 for r in reglas) else "SOSPECHOSO" if reglas else "LIMPIO"
    return {"resultado": resultado, "puntaje_riesgo": riesgo, "similitud_maxima": sim, "reglas_activadas": reglas}


def componente_conexa(origen, vecinos) -> tuple[set, set]:
    """BFS sobre el grafo documento <-> teléfono <-> dispositivo. `vecinos(nodo)` devuelve nodos adyacentes.
    Devuelve (nodos, aristas); cada arista es una tupla ordenada."""
    nodos, aristas, cola = {origen}, set(), deque([origen])
    while cola:
        n = cola.popleft()
        for m in vecinos(n):
            aristas.add(tuple(sorted((n, m))))
            if m not in nodos:
                nodos.add(m)
                cola.append(m)
    return nodos, aristas


def enmascarar(texto: str, visibles: int = 3) -> str:
    return "*" * max(0, len(texto) - visibles) + texto[-visibles:]


def percentil(valores, p: float) -> float:
    """Percentil por rango más cercano."""
    if not valores:
        return 0
    orden = sorted(valores)
    return orden[max(0, math.ceil(p * len(orden)) - 1)]
