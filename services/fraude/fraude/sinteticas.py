"""Identidades robadas SINTÉTICAS para la prueba de carga del índice (FRAUDE_SINTETICAS=10000).

En 8 dimensiones, 10.000 vectores al azar quedarían cerca de cualquier persona y volverían sospechosa a toda la demo.
Por eso se generan en el cono opuesto a las personas de prueba: se eligen las similitudes deseadas t (negativas) y se
resuelve P·v = t. Así no cambian ni el resultado ni la similitud máxima de las 8 personas. Otros documentos (perfiles
pseudoaleatorios) sí pueden parecerse a una sintética: usar esta opción solo para medir, no en la demo."""
import random

from neolend_common.personas import cargar_personas

from .dominio import normalizar

FUENTE = "SINTETICA"


def _inversa(m):
    n = len(m)
    a = [list(f) + [float(i == j) for j in range(n)] for i, f in enumerate(m)]
    for c in range(n):
        piv = max(range(c, n), key=lambda f: abs(a[f][c]))
        if abs(a[piv][c]) < 1e-9:
            raise ValueError("las personas de prueba no son linealmente independientes")
        a[c], a[piv] = a[piv], a[c]
        pivote = a[c][c]
        a[c] = [x / pivote for x in a[c]]
        for f in range(n):
            if f != c:
                k = a[f][c]
                a[f] = [x - k * y for x, y in zip(a[f], a[c])]
    return [f[n:] for f in a]


def generar(cantidad: int, semilla: int = 20261208):
    """Genera (documento, vector) de forma determinista. Documentos de 12 dígitos: no chocan con los reales de 8."""
    if cantidad <= 0:
        return
    inv = _inversa([p["externo"]["identidad"]["plantilla_biometrica"] for p in cargar_personas()])
    rnd = random.Random(semilla)
    for i in range(cantidad):
        t = [-abs(rnd.gauss(0, 1)) for _ in inv]
        yield f"88{i:010d}", [round(x, 6) for x in normalizar([sum(a * b for a, b in zip(f, t)) for f in inv])]
