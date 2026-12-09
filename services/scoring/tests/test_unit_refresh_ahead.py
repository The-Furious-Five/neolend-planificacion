"""A5: refresh-ahead. Entrada con 20–24 h y CB CERRADO -> se responde con la caché y se refresca en segundo plano."""
import asyncio
import time

import pytest

from scoring.adaptadores import AdaptadorBuroSOAP
from scoring.db import inicializar
from scoring.resiliencia import ABIERTO, CacheBuro, CircuitBreaker, ProtectorBuro, RateLimiter

HORA = 3600
ANA_VIEJA = {"documento": "10000001", "encontrado": True, "puntaje": 600, "moras_12m": 2}   # dato desactualizado


class RelojFalso:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture
def entorno(tmp_path):
    reloj = RelojFalso(1_800_000_000.0)
    cache = CacheBuro(inicializar(str(tmp_path / "c.db")), ahora=reloj)
    adaptador = AdaptadorBuroSOAP(modo="fake")
    adaptador.latencia_s = 0.3
    cb = CircuitBreaker()
    return ProtectorBuro(adaptador, cache, cb, RateLimiter(), timeout_s=2), adaptador, cache, cb, reloj


def _con_edad(cache, reloj, horas):
    reloj.t -= horas * HORA
    cache.guardar("10000001", ANA_VIEJA)
    reloj.t += horas * HORA


def test_entre_20_y_24h_responde_sin_esperar_y_refresca(entorno):
    p, adaptador, cache, _, reloj = entorno
    _con_edad(cache, reloj, 21)

    async def escenario():
        t0 = time.monotonic()
        datos, estado = await p.consultar("10000001")
        espera = time.monotonic() - t0
        pendientes = list(p.tareas_fondo)
        await asyncio.gather(*pendientes)
        return datos, estado, espera, len(pendientes)

    datos, estado, espera, pendientes = asyncio.run(escenario())
    assert estado == "CACHE" and datos["puntaje"] == 600      # respondió con lo que tenía
    assert espera < 0.15                                      # no esperó al buró (latencia 0,3 s)
    assert pendientes == 1 and adaptador.llamadas == 1
    nuevo, edad = cache.obtener("10000001")
    assert nuevo["puntaje"] == 720 and edad == 0              # la caché quedó actualizada
    assert p.refrescos == 1


def test_menos_de_20h_no_refresca(entorno):
    p, adaptador, cache, _, reloj = entorno
    _con_edad(cache, reloj, 10)
    assert asyncio.run(p.consultar("10000001"))[1] == "CACHE"
    assert adaptador.llamadas == 0 and not p.tareas_fondo


def test_cb_abierto_no_refresca(entorno):
    p, adaptador, cache, cb, reloj = entorno
    _con_edad(cache, reloj, 22)
    for _ in range(5):
        cb.registrar_fallo()
    assert cb.estado == ABIERTO
    assert asyncio.run(p.consultar("10000001"))[1] == "CACHE"
    assert adaptador.llamadas == 0


def test_consultas_simultaneas_un_solo_refresco(entorno):
    p, adaptador, cache, _, reloj = entorno
    _con_edad(cache, reloj, 23)

    async def escenario():
        r = await asyncio.gather(*(p.consultar("10000001") for _ in range(5)))
        await asyncio.gather(*list(p.tareas_fondo))
        return r

    r = asyncio.run(escenario())
    assert all(estado == "CACHE" for _, estado in r)
    assert adaptador.llamadas == 1


def test_refresco_fallido_conserva_la_caché(entorno):
    p, adaptador, cache, _, reloj = entorno
    _con_edad(cache, reloj, 21)
    adaptador.caido = True

    async def escenario():
        r = await p.consultar("10000001")
        await asyncio.gather(*list(p.tareas_fondo))
        return r

    assert asyncio.run(escenario())[1] == "CACHE"
    datos, edad = cache.obtener("10000001")
    assert datos["puntaje"] == 600 and edad == 21 * HORA
