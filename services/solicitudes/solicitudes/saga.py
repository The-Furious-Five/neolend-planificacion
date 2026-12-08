"""Orquestación (saga) del pipeline de crédito como máquina de estados explícita (SPEC §3 + A4):

    PASO_FRAUDE → PASO_SCORING → PASO_DECISION → COMPLETADA

- Cada paso deja su resultado como evento de dominio, así que la saga es reanudable e idempotente: al reanudar se
  saltan los pasos ya registrados (`POST /v1/admin/sagas/reanudar` y al arrancar el servicio).
- Presupuesto total de `saga_timeout_total_s` (85 s) desde la recepción: si scoring no responde a tiempo se decide
  sin evaluación → EN_REVISION con `SCORING_NO_DISPONIBLE` (cumple el SLA de 90 s).
- Error/timeout de fraude o scoring → None (dependencia no disponible). Un fallo inesperado (bug, caída) deja la saga
  INTERRUMPIDA con `intentos` y `ultimo_error`, lista para reanudar."""
from __future__ import annotations

import contextvars
import logging
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as TimeoutFuturo
from typing import Callable

from neolend_common.tiempo import ahora_iso

from . import dominio as d
from .adaptadores import Adaptadores
from .comandos import Comandos
from .config import Config
from .db import BaseDatos
from .event_store import EventStore
from .observabilidad import con_correlacion

log = logging.getLogger("neolend.solicitudes.saga")

PASO_FRAUDE = "PASO_FRAUDE"
PASO_SCORING = "PASO_SCORING"
PASO_DECISION = "PASO_DECISION"
EN_CURSO = "EN_CURSO"
COMPLETADA = "COMPLETADA"
INTERRUMPIDA = "INTERRUMPIDA"


def fraude_documento_ilegible() -> dict:
    """Verificación local cuando el OCR no pudo leer el documento (SPEC §3.2)."""
    return {"verificacion_id": None, "resultado": "SOSPECHOSO", "puntaje_riesgo": None, "similitud_maxima": None,
            "reglas_activadas": ["DOCUMENTO_ILEGIBLE"], "evaluado_en": ahora_iso(), "duracion_ms": 0}


class OrquestadorSaga:
    def __init__(self, config: Config, db: BaseDatos, store: EventStore, comandos: Comandos, adaptadores: Adaptadores,
                 leer_imagen: Callable[[str], str | None]):
        self.config = config
        self.db = db
        self.store = store
        self.comandos = comandos
        self.adaptadores = adaptadores
        self.leer_imagen = leer_imagen
        self._llamadas = ThreadPoolExecutor(max_workers=max(2 * config.hilos_saga, 4), thread_name_prefix="saga-llamada")
        self._fondo = ThreadPoolExecutor(max_workers=max(config.hilos_saga, 1), thread_name_prefix="saga")
        self._en_ejecucion: set[str] = set()
        self._lock = threading.Lock()

    # ---------------------------------------------------------------------------------- ciclo de vida
    def cerrar(self) -> None:
        self._fondo.shutdown(wait=False, cancel_futures=True)
        self._llamadas.shutdown(wait=False, cancel_futures=True)

    def ejecutar_en_segundo_plano(self, solicitud_id: str, reanudacion: bool = False) -> Future:
        return self._fondo.submit(self.ejecutar, solicitud_id, reanudacion)

    def reanudar_en_segundo_plano(self) -> Future:
        return self._fondo.submit(self.reanudar_interrumpidas)

    def reanudar_interrumpidas(self) -> list[str]:
        """Retoma las sagas no completadas que no se están ejecutando en este proceso."""
        filas = self.db.consultar("SELECT solicitud_id FROM sagas WHERE estado != ? ORDER BY iniciada_en", (COMPLETADA,))
        with self._lock:
            pendientes = [f["solicitud_id"] for f in filas if f["solicitud_id"] not in self._en_ejecucion]
        for solicitud_id in pendientes:
            self.ejecutar(solicitud_id, reanudacion=True)
        return pendientes

    # -------------------------------------------------------------------------------- ejecución
    def _tomar(self, solicitud_id: str) -> bool:
        with self._lock:
            if solicitud_id in self._en_ejecucion:
                return False
            self._en_ejecucion.add(solicitud_id)
            return True

    def _soltar(self, solicitud_id: str) -> None:
        with self._lock:
            self._en_ejecucion.discard(solicitud_id)

    def ejecutar(self, solicitud_id: str, reanudacion: bool = False) -> d.Solicitud | None:
        if not self._tomar(solicitud_id):
            return self.store.cargar(solicitud_id)  # ya la está ejecutando otro hilo
        try:
            with con_correlacion(solicitud_id):
                return self._ejecutar(solicitud_id, reanudacion)
        finally:
            self._soltar(solicitud_id)

    def _ejecutar(self, solicitud_id: str, reanudacion: bool) -> d.Solicitud | None:
        estado = self.store.cargar(solicitud_id)
        if estado is None:
            log.error("saga sin agregado: %s", solicitud_id)
            return None
        self._actualizar(solicitud_id, estado=EN_CURSO, nuevo_intento=True)
        presupuesto = self.config.saga_timeout_total_s
        if not reanudacion:  # el SLA corre desde la recepción
            presupuesto -= d.segundos_entre(estado.recibida_en, ahora_iso())
        limite = time.monotonic() + max(presupuesto, 0.0)
        try:
            if estado.estado == d.EN_EVALUACION:
                estado = self._paso_fraude(estado, limite)
                estado = self._paso_scoring(estado, limite)
                self._actualizar(solicitud_id, paso=PASO_DECISION)
                estado = self.comandos.decidir_automaticamente(solicitud_id)
            self._actualizar(solicitud_id, estado=COMPLETADA)
            log.info("saga completada: %s → %s", solicitud_id, estado.estado)
            return estado
        except Exception as e:  # noqa: BLE001 - la saga queda reanudable
            log.exception("saga interrumpida en %s", solicitud_id)
            self._actualizar(solicitud_id, estado=INTERRUMPIDA, error=f"{type(e).__name__}: {e}")
            return self.store.cargar(solicitud_id)

    def _paso_fraude(self, estado: d.Solicitud, limite: float) -> d.Solicitud:
        if estado.fraude_registrado:
            return estado
        self._actualizar(estado.solicitud_id, paso=PASO_FRAUDE)
        if not estado.documento_legible:
            return self.comandos.registrar_fraude(estado.solicitud_id, fraude_documento_ilegible())
        peticion = {"solicitud_id": estado.solicitud_id, "documento_numero": estado.documento_numero,
                    "documento_imagen_base64": self.leer_imagen(estado.solicitud_id),
                    "telefono": estado.solicitante.get("telefono") or "", "dispositivo_id": estado.dispositivo_id}
        fraude = self._llamar(self.adaptadores.fraude.verificar, peticion, estado.solicitud_id,
                              min(self.config.timeout_fraude_s, limite - time.monotonic()), "fraude")
        return self.comandos.registrar_fraude(estado.solicitud_id, fraude)

    def _paso_scoring(self, estado: d.Solicitud, limite: float) -> d.Solicitud:
        es_fraude = (estado.fraude or {}).get("resultado") == "FRAUDE"
        if estado.evaluacion_registrada or es_fraude or not estado.documento_legible:
            return estado  # con FRAUDE se decide sin llamar a scoring (SPEC §3.4.b)
        self._actualizar(estado.solicitud_id, paso=PASO_SCORING)
        peticion = {"solicitud_id": estado.solicitud_id, "documento_numero": estado.documento_numero,
                    "monto_usd": estado.monto_usd, "plazo_meses": estado.plazo_meses}
        evaluacion = self._llamar(self.adaptadores.scoring.evaluar, peticion, estado.solicitud_id,
                                  min(self.config.timeout_scoring_s, limite - time.monotonic()), "scoring")
        return self.comandos.registrar_evaluacion(estado.solicitud_id, evaluacion)

    def _llamar(self, funcion: Callable[[dict, str], dict | None], peticion: dict, correlacion_id: str,
                timeout_s: float, nombre: str) -> dict | None:
        """Llama a la dependencia con un timeout DURO (aunque el adaptador no lo respete). Timeout → None."""
        if timeout_s <= 0:
            log.warning("sin presupuesto de tiempo para %s (SLA de la saga agotado)", nombre)
            return None
        futuro = self._llamadas.submit(contextvars.copy_context().run, funcion, peticion, correlacion_id)
        try:
            return futuro.result(timeout=timeout_s)
        except TimeoutFuturo:
            log.warning("%s no respondió en %.1f s", nombre, timeout_s)
            return None

    # ------------------------------------------------------------------------------- persistencia
    def _actualizar(self, solicitud_id: str, paso: str | None = None, estado: str | None = None,
                    error: str | None = None, nuevo_intento: bool = False) -> None:
        ahora = ahora_iso()
        with self.db.transaccion() as con:
            con.execute("INSERT OR IGNORE INTO sagas (solicitud_id, paso, estado, intentos, ultimo_error, iniciada_en, actualizada_en)"
                        " VALUES (?, ?, ?, 0, NULL, ?, ?)", (solicitud_id, PASO_FRAUDE, EN_CURSO, ahora, ahora))
            con.execute("UPDATE sagas SET paso = COALESCE(?, paso), estado = COALESCE(?, estado),"
                        " ultimo_error = COALESCE(?, ultimo_error), intentos = intentos + ?, actualizada_en = ?"
                        " WHERE solicitud_id = ?", (paso, estado, error, 1 if nuevo_intento else 0, ahora, solicitud_id))
