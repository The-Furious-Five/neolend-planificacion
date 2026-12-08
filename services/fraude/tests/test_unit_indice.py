import random
import time

import pytest

from neolend_common.contratos import cargar_json
from neolend_common.personas import cargar_personas
from fraude.dominio import percentil
from fraude.indice import IndiceIdentidades
from fraude.sinteticas import generar

PERSONAS = {p["documento_numero"]: p["externo"]["identidad"]["plantilla_biometrica"] for p in cargar_personas()}


def _aleatorios(n, semilla):
    r = random.Random(semilla)
    return [[r.gauss(0, 1) for _ in range(8)] for _ in range(n)]


@pytest.fixture(scope="module")
def con_sinteticas():
    i = IndiceIdentidades()
    for x in cargar_json("datos-prueba/identidades_robadas.json")["identidades"]:
        i.agregar(x["documento_numero"], x["plantilla_biometrica"])
    base = {d: i.buscar(v) for d, v in PERSONAS.items()}
    for d, v in generar(10000):
        i.agregar(d, v)
    return i, base


def test_indice_exacto_frente_a_lineal_con_vectores_uniformes():
    """No solo las 8 personas: ninguna consulta pierde a su identidad más cercana."""
    i = IndiceIdentidades()
    for n, v in enumerate(_aleatorios(3000, 1)):
        i.agregar(str(n), v)
    for q in _aleatorios(200, 2):
        s, d = i.buscar(q)
        sl, dl = i.buscar_lineal(q)
        assert d == dl and s == pytest.approx(sl, abs=1e-12)


def test_diez_mil_sinteticas_no_alteran_a_las_8_personas(con_sinteticas):
    i, base = con_sinteticas
    assert len(i) == 10003
    for doc, v in PERSONAS.items():
        s, d = i.buscar(v)
        assert d == base[doc][1] and s == pytest.approx(base[doc][0])
        assert s == pytest.approx(i.buscar_lineal(v)[0])


def test_p95_menor_a_50_ms(con_sinteticas):
    i, _ = con_sinteticas
    t = []
    for v in list(PERSONAS.values()) * 10 + _aleatorios(120, 3):
        t0 = time.perf_counter()
        i.buscar(v)
        t.append((time.perf_counter() - t0) * 1000)
    p95 = percentil(t, 0.95)
    print(f"p95 del índice con 10.003 identidades: {p95:.2f} ms")
    assert p95 < 50


def test_reemplazar_y_vacio():
    i = IndiceIdentidades()
    assert i.buscar([1] * 8) == (0.0, None)
    i.agregar("1", [1] * 8)
    i.agregar("1", [-1] * 8)
    assert len(i) == 1 and i.buscar([1] * 8)[0] == pytest.approx(-1)
