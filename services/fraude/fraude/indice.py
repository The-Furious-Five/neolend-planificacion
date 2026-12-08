"""Índice vectorial en memoria (A2): LSH con 8 hiperplanos aleatorios de semilla fija.

Un LSH corriente que solo mira la cubeta y las vecinas a 1 bit PIERDE coincidencias (con 8 planos, alrededor de
4 de cada 10 pares con similitud 0,85), y en antifraude eso es un falso negativo. Aquí los hiperplanos son
ortonormales, lo que da una cota exacta: si la consulta q (unitaria) y una cubeta difieren en los planos F,
ninguna identidad de esa cubeta supera sqrt(1 - sum(q_i^2 para i en F)). Se visitan las cubetas de mayor a menor
cota y se para cuando la cota ya no mejora el máximo hallado: mismo resultado que la búsqueda lineal, sin pérdidas.
La cota exige que haya tantas dimensiones como planos (8), que es el tamaño fijado por el contrato."""
import math
import random
import threading

from .dominio import normalizar

DIM = 8


def _hiperplanos(semilla: int) -> list[tuple[float, ...]]:
    """8 direcciones gaussianas ortonormalizadas (Gram-Schmidt)."""
    rnd, base = random.Random(semilla), []
    while len(base) < DIM:
        v = [rnd.gauss(0, 1) for _ in range(DIM)]
        for b in base:
            p = sum(x * y for x, y in zip(v, b))
            v = [x - p * y for x, y in zip(v, b)]
        if sum(x * x for x in v) > 1e-6:
            base.append(normalizar(v))
    return base


class IndiceIdentidades:
    def __init__(self, semilla: int = 20261208):
        self._planos = _hiperplanos(semilla)
        self._cubetas: dict[int, dict[str, tuple]] = {}
        self._ubicacion: dict[str, int] = {}
        self._lock = threading.Lock()

    def __len__(self):
        return len(self._ubicacion)

    def __contains__(self, documento):
        return documento in self._ubicacion

    def _proyectar(self, v):
        proy = [sum(x * y for x, y in zip(v, h)) for h in self._planos]
        return proy, sum(1 << i for i, p in enumerate(proy) if p >= 0)

    def agregar(self, documento: str, vector) -> None:
        v = normalizar(vector)
        if len(v) != DIM:
            raise ValueError("dimensión inválida")
        _, clave = self._proyectar(v)
        with self._lock:
            anterior = self._ubicacion.get(documento)
            if anterior is not None:
                del self._cubetas[anterior][documento]
            self._cubetas.setdefault(clave, {})[documento] = v
            self._ubicacion[documento] = clave

    def buscar(self, vector) -> tuple[float, str | None]:
        """(similitud máxima, documento de la identidad más cercana). (0.0, None) si el índice está vacío."""
        q = normalizar(vector)
        proy, clave = self._proyectar(q)
        perdida = [0.0]  # perdida[mascara] = suma de q_i^2 en los planos que difieren
        for p in proy:
            perdida += [x + p * p for x in perdida]
        mejor, doc = -2.0, None
        with self._lock:
            candidatas = sorted((perdida[clave ^ c], c) for c, ids in self._cubetas.items() if ids)
            for resta, c in candidatas:
                if math.sqrt(max(0.0, 1.0 - resta)) + 1e-9 < mejor:
                    break
                for d, v in self._cubetas[c].items():
                    s = (q[0] * v[0] + q[1] * v[1] + q[2] * v[2] + q[3] * v[3]
                         + q[4] * v[4] + q[5] * v[5] + q[6] * v[6] + q[7] * v[7])
                    if s > mejor:
                        mejor, doc = s, d
        return (0.0, None) if doc is None else (max(-1.0, min(1.0, mejor)), doc)

    def buscar_lineal(self, vector) -> tuple[float, str | None]:
        """Referencia para las pruebas: compara contra todas."""
        q = normalizar(vector)
        with self._lock:
            pares = [(sum(x * y for x, y in zip(q, v)), d) for ids in self._cubetas.values() for d, v in ids.items()]
        if not pares:
            return 0.0, None
        s, d = max(pares)
        return max(-1.0, min(1.0, s)), d
