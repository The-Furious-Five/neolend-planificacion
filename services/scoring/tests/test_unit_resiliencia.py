"""T2: CircuitBreaker, RateLimiter, caché del buró (24 h / 30 días, single-flight) y el protector que los combina."""
import asyncio

import pytest

from scoring.adaptadores import AdaptadorBuroSOAP
from scoring.db import inicializar
from scoring.resiliencia import ABIERTO, CERRADO, SEMI_ABIERTO, CacheBuro, CircuitBreaker, ProtectorBuro, RateLimiter

HORA = 3600
DIA = 24 * HORA


class RelojFalso:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t

    def avanzar(self, s):
        self.t += s


# ------------------------------------------------------------------ CircuitBreaker
def test_cb_5_fallos_seguidos_abre():
    cb = CircuitBreaker(reloj=RelojFalso())
    for _ in range(4):
        cb.registrar_fallo()
    assert cb.estado == CERRADO
    cb.registrar_fallo()
    assert cb.estado == ABIERTO
    assert cb.permitir() is False


def test_cb_ciclo_completo_con_reloj_falso():
    reloj = RelojFalso()
    cb = CircuitBreaker(reloj=reloj, espera_s=30)
    for _ in range(5):
        cb.registrar_fallo()
    assert cb.estado == ABIERTO
    reloj.avanzar(29)
    assert cb.estado == ABIERTO
    reloj.avanzar(1.5)
    assert cb.estado == SEMI_ABIERTO
    for _ in range(3):
        assert cb.permitir() is True
    assert cb.permitir() is False       # solo 3 llamadas de prueba
    for _ in range(3):
        cb.registrar_exito(0.1)
    assert cb.estado == CERRADO
    assert cb.fallos_ventana == 0


def test_cb_un_fallo_en_semi_abierto_vuelve_a_abrir():
    reloj = RelojFalso()
    cb = CircuitBreaker(reloj=reloj)
    for _ in range(5):
        cb.registrar_fallo()
    reloj.avanzar(31)
    assert cb.estado == SEMI_ABIERTO
    assert cb.permitir()
    cb.registrar_exito(0.1)
    assert cb.permitir()
    cb.registrar_fallo()
    assert cb.estado == ABIERTO


def test_cb_50_por_ciento_de_fallos_en_la_ventana_abre():
    cb = CircuitBreaker(reloj=RelojFalso())
    # alternado éxito/fallo: nunca hay 5 fallos seguidos
    for i in range(5):             # e f e f e -> 2/5 = 40 %
        cb.registrar_fallo() if i % 2 else cb.registrar_exito(0.1)
    assert cb.estado == CERRADO
    cb.registrar_fallo()           # 3/6 = 50 % -> abre
    assert cb.estado == ABIERTO


def test_cb_menos_del_minimo_no_abre_por_porcentaje():
    cb = CircuitBreaker(reloj=RelojFalso())
    cb.registrar_exito(0.1)
    cb.registrar_fallo()
    cb.registrar_fallo()
    assert cb.estado == CERRADO   # 2/3 fallos pero solo 3 llamadas (< 5)


def test_cb_llamadas_lentas_abren():
    cb = CircuitBreaker(reloj=RelojFalso(), lenta_s=15)
    for _ in range(4):
        cb.registrar_exito(16)
    assert cb.estado == CERRADO
    cb.registrar_exito(16)        # 5/5 lentas (>= 80 % con mínimo 5)
    assert cb.estado == ABIERTO


# ------------------------------------------------------------------ RateLimiter
def test_rate_limiter_decima_llamada_inmediata_rechazada():
    reloj = RelojFalso()
    rl = RateLimiter(tasa_por_s=9, rafaga=9, reloj=reloj)
    assert all(rl.intentar() for _ in range(9))
    assert rl.intentar() is False
    reloj.avanzar(1 / 9 + 1e-6)
    assert rl.intentar() is True


def test_rate_limiter_adquirir_espera_y_rechaza():
    rl = RateLimiter(tasa_por_s=9, rafaga=9)
    async def escenario():
        for _ in range(9):
            assert await rl.adquirir(espera_max_s=0)
        sin_espera = await rl.adquirir(espera_max_s=0)
        con_espera = await rl.adquirir(espera_max_s=0.5)
        return sin_espera, con_espera
    assert asyncio.run(escenario()) == (False, True)


# ------------------------------------------------------------------ Caché + protector
@pytest.fixture
def entorno(tmp_path):
    reloj_pared = RelojFalso(1_800_000_000.0)
    con = inicializar(str(tmp_path / "c.db"))
    cache = CacheBuro(con, ahora=reloj_pared)
    adaptador = AdaptadorBuroSOAP(modo="fake")
    cb = CircuitBreaker(reloj=RelojFalso())
    p = ProtectorBuro(adaptador, cache, cb, RateLimiter(), timeout_s=1.0)
    return p, adaptador, cache, cb, reloj_pared


def test_cache_fresca_no_llama_al_buro(entorno):
    p, adaptador, cache, _, reloj = entorno
    cache.guardar("10000001", {"documento": "10000001", "encontrado": True, "puntaje": 720, "moras_12m": 0})
    reloj.avanzar(10 * HORA)   # fresca (< 24 h) y fuera de la ventana de refresh-ahead (20–24 h, ver A5)
    datos, estado = asyncio.run(p.consultar("10000001"))
    assert estado == "CACHE" and datos["puntaje"] == 720
    assert adaptador.llamadas == 0
    assert cache.aciertos == 1


def test_sin_cache_llama_y_guarda(entorno):
    p, adaptador, cache, _, _ = entorno
    datos, estado = asyncio.run(p.consultar("10000001"))
    assert estado == "OK" and datos["puntaje"] == 720 and adaptador.llamadas == 1
    datos2, estado2 = asyncio.run(p.consultar("10000001"))
    assert estado2 == "CACHE" and adaptador.llamadas == 1
    assert cache.entradas() == 1


def test_cache_vencida_con_cb_abierto(entorno):
    p, adaptador, cache, cb, reloj = entorno
    cache.guardar("10000001", {"documento": "10000001", "encontrado": True, "puntaje": 720, "moras_12m": 0})
    reloj.avanzar(2 * DIA)
    for _ in range(5):
        cb.registrar_fallo()
    assert cb.estado == ABIERTO
    datos, estado = asyncio.run(p.consultar("10000001"))
    assert estado == "CACHE_VENCIDA" and datos["puntaje"] == 720
    assert adaptador.llamadas == 0


def test_cache_mayor_a_30_dias_no_se_usa(entorno):
    p, adaptador, cache, cb, reloj = entorno
    cache.guardar("10000001", {"documento": "10000001", "encontrado": True, "puntaje": 720, "moras_12m": 0})
    reloj.avanzar(31 * DIA)
    for _ in range(5):
        cb.registrar_fallo()
    assert asyncio.run(p.consultar("10000001")) == (None, "NO_DISPONIBLE")


def test_buro_falla_sin_cache_no_disponible_y_cuenta_fallo(entorno):
    p, adaptador, _, cb, _ = entorno
    datos, estado = asyncio.run(p.consultar("10000007"))   # GABRIELA: comportamiento FALLA
    assert (datos, estado) == (None, "NO_DISPONIBLE")
    assert cb.fallos_ventana == 1


def test_buro_falla_con_cache_vencida(entorno):
    p, adaptador, cache, _, reloj = entorno
    cache.guardar("10000001", {"documento": "10000001", "encontrado": True, "puntaje": 720, "moras_12m": 0})
    reloj.avanzar(3 * DIA)
    adaptador.caido = True
    assert asyncio.run(p.consultar("10000001"))[1] == "CACHE_VENCIDA"
    assert adaptador.llamadas == 1


def test_timeout_cuenta_como_fallo(tmp_path):
    con = inicializar(str(tmp_path / "c.db"))
    adaptador = AdaptadorBuroSOAP(modo="fake")
    adaptador.latencia_s = 0.5
    cb = CircuitBreaker()
    p = ProtectorBuro(adaptador, CacheBuro(con), cb, RateLimiter(), timeout_s=0.05)
    assert asyncio.run(p.consultar("10000001")) == (None, "NO_DISPONIBLE")
    assert cb.fallos_ventana == 1


def test_single_flight_dos_consultas_simultaneas_una_llamada(entorno):
    p, adaptador, _, _, _ = entorno
    adaptador.latencia_s = 0.05

    async def dos():
        return await asyncio.gather(p.consultar("10000001"), p.consultar("10000001"))
    r1, r2 = asyncio.run(dos())
    assert adaptador.llamadas == 1
    assert r1[0]["puntaje"] == r2[0]["puntaje"] == 720


def test_cb_abierto_tras_5_fallos_responde_sin_llamar(entorno):
    p, adaptador, _, cb, _ = entorno
    adaptador.caido = True
    for i in range(6):
        asyncio.run(p.consultar(f"3000000{i}"))
    assert cb.estado == ABIERTO
    assert adaptador.llamadas == 5        # la sexta ya no llama


def test_estado_para_dependencias(entorno):
    p, *_ = entorno
    d = p.estado()
    assert set(d) >= {"estado_circuito", "fallos_ventana", "tokens_disponibles", "cache_entradas", "cache_aciertos", "cache_fallos"}
    assert d["estado_circuito"] == "CERRADO"
