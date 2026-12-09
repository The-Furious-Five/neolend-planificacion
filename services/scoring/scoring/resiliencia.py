"""Protección del buró (docs/arquitectura/06_CIRCUIT_BREAKER_BURO.md):
caché 24 h / 30 días con single-flight -> circuit breaker -> rate limiter (token bucket) -> bulkhead -> timeout.
Relojes inyectables para poder probar sin esperar."""
import asyncio
import json
import logging
import threading
import time
from collections import deque
from datetime import datetime, timezone

from neolend_common.tiempo import a_iso, desde_iso

log = logging.getLogger("scoring.resiliencia")

CERRADO, ABIERTO, SEMI_ABIERTO = "CERRADO", "ABIERTO", "SEMI_ABIERTO"
CODIGO_ESTADO = {CERRADO: 0, SEMI_ABIERTO: 1, ABIERTO: 2}


class CircuitBreaker:
    def __init__(self, ventana: int = 10, umbral_fallos: float = 0.5, minimo_llamadas: int = 5,
                 fallos_consecutivos: int = 5, umbral_lentas: float = 0.8, lenta_s: float = 15.0,
                 espera_s: float = 30.0, pruebas_semi: int = 3, reloj=time.monotonic):
        self.ventana_max = ventana
        self.umbral_fallos = umbral_fallos
        self.minimo = minimo_llamadas
        self.max_consecutivos = fallos_consecutivos
        self.umbral_lentas = umbral_lentas
        self.lenta_s = lenta_s
        self.espera_s = espera_s
        self.pruebas_semi = pruebas_semi
        self.reloj = reloj
        self._lock = threading.RLock()
        self._estado = CERRADO
        self._ventana: deque = deque(maxlen=ventana)   # (fallo: bool, lenta: bool)
        self._consecutivos = 0
        self._abierto_en = 0.0
        self._semi_permitidas = 0
        self._semi_exitos = 0
        self.transiciones = 0

    # -- estado
    def _cambiar(self, nuevo: str, motivo: str) -> None:
        if nuevo != self._estado:
            log.warning("circuit breaker del buró: %s -> %s (%s)", self._estado, nuevo, motivo)
            self._estado = nuevo
            self.transiciones += 1
        if nuevo == ABIERTO:
            self._abierto_en = self.reloj()
        elif nuevo == SEMI_ABIERTO:
            self._semi_permitidas = 0
            self._semi_exitos = 0
        elif nuevo == CERRADO:
            self._ventana.clear()
            self._consecutivos = 0

    @property
    def estado(self) -> str:
        with self._lock:
            if self._estado == ABIERTO and self.reloj() - self._abierto_en >= self.espera_s:
                self._cambiar(SEMI_ABIERTO, f"pasaron {self.espera_s:g} s")
            return self._estado

    @property
    def fallos_ventana(self) -> int:
        with self._lock:
            return sum(1 for fallo, _ in self._ventana if fallo)

    # -- uso
    def permitir(self) -> bool:
        with self._lock:
            e = self.estado
            if e == CERRADO:
                return True
            if e == SEMI_ABIERTO and self._semi_permitidas < self.pruebas_semi:
                self._semi_permitidas += 1
                return True
            return False

    def cancelar(self) -> None:
        """Devuelve un permiso que no llegó a usarse (p. ej., sin token del rate limiter)."""
        with self._lock:
            if self._estado == SEMI_ABIERTO and self._semi_permitidas > 0:
                self._semi_permitidas -= 1

    def registrar_exito(self, duracion_s: float = 0.0) -> None:
        with self._lock:
            e = self.estado
            if e == SEMI_ABIERTO:
                self._semi_exitos += 1
                if self._semi_exitos >= self.pruebas_semi:
                    self._cambiar(CERRADO, f"{self.pruebas_semi} llamadas de prueba exitosas")
                return
            if e == ABIERTO:
                return
            self._consecutivos = 0
            self._ventana.append((False, duracion_s > self.lenta_s))
            self._evaluar()

    def registrar_fallo(self) -> None:
        with self._lock:
            e = self.estado
            if e == SEMI_ABIERTO:
                self._cambiar(ABIERTO, "fallo en llamada de prueba")
                return
            if e == ABIERTO:
                return
            self._consecutivos += 1
            self._ventana.append((True, False))
            self._evaluar()

    def _evaluar(self) -> None:
        n = len(self._ventana)
        fallos = sum(1 for f, _ in self._ventana if f)
        lentas = sum(1 for _, l in self._ventana if l)
        if self._consecutivos >= self.max_consecutivos:
            self._cambiar(ABIERTO, f"{self._consecutivos} fallos consecutivos")
        elif n >= self.minimo and fallos / n >= self.umbral_fallos:
            self._cambiar(ABIERTO, f"{fallos}/{n} fallos en la ventana")
        elif n >= self.minimo and lentas / n >= self.umbral_lentas:
            self._cambiar(ABIERTO, f"{lentas}/{n} llamadas lentas")


class RateLimiter:
    """Token bucket: `tasa_por_s` tokens por segundo, capacidad `rafaga`."""

    def __init__(self, tasa_por_s: float = 9.0, rafaga: int = 9, reloj=time.monotonic):
        self.tasa = tasa_por_s
        self.rafaga = rafaga
        self.reloj = reloj
        self._tokens = float(rafaga)
        self._ultimo = reloj()
        self._lock = threading.Lock()

    def _recargar(self) -> None:
        ahora = self.reloj()
        self._tokens = min(self.rafaga, self._tokens + (ahora - self._ultimo) * self.tasa)
        self._ultimo = ahora

    @property
    def tokens_disponibles(self) -> float:
        with self._lock:
            self._recargar()
            return round(self._tokens, 2)

    def intentar(self) -> bool:
        with self._lock:
            self._recargar()
            if self._tokens >= 1:
                self._tokens -= 1
                return True
            return False

    async def adquirir(self, espera_max_s: float = 2.0) -> bool:
        limite = time.monotonic() + espera_max_s
        while True:
            if self.intentar():
                return True
            restante = limite - time.monotonic()
            if restante <= 0:
                return False
            await asyncio.sleep(min(restante, 1.0 / self.tasa))


class CacheBuro:
    """Tabla cache_buro(documento, respuesta_json, obtenida_en). `ahora` = reloj de pared (epoch s) inyectable."""

    def __init__(self, con, ahora=time.time, fresca_s: float = 24 * 3600, maxima_s: float = 30 * 24 * 3600,
                 lock=None):
        self.con = con
        self.ahora = ahora
        self.fresca_s = fresca_s
        self.maxima_s = maxima_s
        self.aciertos = 0
        self.fallos = 0
        self._lock = lock or threading.Lock()   # usar el MISMO lock que el resto de la conexión SQLite

    def obtener(self, documento: str) -> tuple[dict, float] | None:
        """(datos, edad_s) o None."""
        with self._lock:
            fila = self.con.execute("SELECT respuesta_json, obtenida_en FROM cache_buro WHERE documento = ?",
                                    (documento,)).fetchone()
        if not fila:
            return None
        edad = self.ahora() - desde_iso(fila["obtenida_en"]).timestamp()
        return json.loads(fila["respuesta_json"]), edad

    def guardar(self, documento: str, datos: dict) -> None:
        ts = a_iso(datetime.fromtimestamp(self.ahora(), tz=timezone.utc))
        with self._lock:
            self.con.execute("INSERT OR REPLACE INTO cache_buro (documento, respuesta_json, obtenida_en) VALUES (?, ?, ?)",
                             (documento, json.dumps(datos, ensure_ascii=False), ts))
            self.con.commit()

    def entradas(self) -> int:
        with self._lock:
            return self.con.execute("SELECT COUNT(*) FROM cache_buro").fetchone()[0]


class ProtectorBuro:
    """Orquesta caché + CB + rate limiter + bulkhead + timeout. consultar(doc) -> (datos | None, estado_fuente)."""

    def __init__(self, adaptador, cache: CacheBuro, cb: CircuitBreaker, rl: RateLimiter,
                 timeout_s: float = 20.0, max_concurrentes: int = 10, espera_token_s: float = 2.0,
                 refresco_s: float = 20 * 3600):
        self.adaptador = adaptador
        self.cache = cache
        self.cb = cb
        self.rl = rl
        self.timeout_s = timeout_s
        self.max_concurrentes = max_concurrentes
        self.espera_token_s = espera_token_s
        self._semaforos: dict = {}   # por event loop (TestClient y uvicorn usan loops distintos)
        self._en_vuelo: dict = {}    # (loop, documento) -> Future  (single-flight)
        self.refresco_s = refresco_s  # A5: refresh-ahead a partir de esta edad (y hasta fresca_s)
        self.tareas_fondo: set = set()
        self.refrescos = 0

    def _semaforo(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        if loop not in self._semaforos:
            self._semaforos[loop] = asyncio.Semaphore(self.max_concurrentes)
        return self._semaforos[loop]

    async def consultar(self, documento: str) -> tuple[dict | None, str]:
        guardado = self.cache.obtener(documento)
        if guardado and guardado[1] <= self.cache.fresca_s:
            self.cache.aciertos += 1
            if guardado[1] >= self.refresco_s and self.cb.estado == CERRADO:
                self._refrescar_en_fondo(documento, guardado)
            return guardado[0], "CACHE"
        self.cache.fallos += 1
        clave = (asyncio.get_running_loop(), documento)
        if clave in self._en_vuelo:
            return await asyncio.shield(self._en_vuelo[clave])
        fut = asyncio.ensure_future(self._consultar_protegido(documento, guardado))
        self._en_vuelo[clave] = fut
        try:
            return await asyncio.shield(fut)
        finally:
            self._en_vuelo.pop(clave, None)

    def _refrescar_en_fondo(self, documento: str, guardado) -> None:
        """A5: refresh-ahead. Lanza la consulta al buró sin esperarla (una sola por documento)."""
        clave = (asyncio.get_running_loop(), documento)
        if clave in self._en_vuelo:
            return
        self.refrescos += 1
        fut = asyncio.ensure_future(self._consultar_protegido(documento, guardado))
        self._en_vuelo[clave] = fut
        self.tareas_fondo.add(fut)

        def _fin(f):
            self.tareas_fondo.discard(f)
            if self._en_vuelo.get(clave) is f:
                self._en_vuelo.pop(clave, None)
        fut.add_done_callback(_fin)

    def _respaldo(self, guardado) -> tuple[dict | None, str]:
        if guardado and guardado[1] <= self.cache.maxima_s:
            return guardado[0], "CACHE_VENCIDA"
        return None, "NO_DISPONIBLE"

    async def _consultar_protegido(self, documento: str, guardado) -> tuple[dict | None, str]:
        if not self.cb.permitir():
            return self._respaldo(guardado)
        if not await self.rl.adquirir(self.espera_token_s):
            self.cb.cancelar()
            return self._respaldo(guardado)
        async with self._semaforo():
            t0 = time.monotonic()
            try:
                datos = await asyncio.wait_for(self.adaptador.consultar(documento), self.timeout_s)
            except Exception as e:  # Fault, HTTP, XML o timeout
                log.info("buró falló para %s: %r", documento, e)
                self.cb.registrar_fallo()
                return self._respaldo(guardado)
            self.cb.registrar_exito(time.monotonic() - t0)
        self.cache.guardar(documento, datos)
        return datos, "OK"

    def estado(self) -> dict:
        return {
            "estado_circuito": self.cb.estado,
            "fallos_ventana": self.cb.fallos_ventana,
            "tokens_disponibles": self.rl.tokens_disponibles,
            "cache_entradas": self.cache.entradas(),
            "cache_aciertos": self.cache.aciertos,
            "cache_fallos": self.cache.fallos,
            "cache_refrescos_en_fondo": self.refrescos,
        }
