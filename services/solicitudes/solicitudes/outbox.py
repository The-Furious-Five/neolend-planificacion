"""Outbox transaccional (ADR-006): los sobres de integración se guardan en la MISMA transacción que los eventos de
dominio y un publicador los envía al bus en orden, reintentando lo pendiente cada `intervalo` segundos."""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
from typing import Iterable

from neolend_common.cripto import json_canonico
from neolend_common.eventos import validar_evento
from neolend_common.tiempo import ahora_iso

from .db import BaseDatos

log = logging.getLogger("neolend.solicitudes.outbox")


def encolar(con: sqlite3.Connection, sobres: Iterable[dict]) -> None:
    """Valida cada sobre contra el contrato (falla rápido: un sobre inválido es un bug) y lo guarda pendiente."""
    for sobre in sobres:
        validar_evento(sobre)
        con.execute("INSERT INTO outbox (evento_id, sobre, creado_en) VALUES (?, ?, ?)",
                    (sobre["evento_id"], json_canonico(sobre).decode("utf-8"), ahora_iso()))


class PublicadorOutbox:
    """Publica lo pendiente del outbox con `ClienteBus` y lo marca `publicado=1`.
    Preserva el orden: si un sobre falla, se detiene el lote y se reintenta en la siguiente vuelta."""

    def __init__(self, db: BaseDatos, bus, intervalo_s: float = 0.5, lote: int = 200):
        self.db = db
        self.bus = bus
        self.intervalo_s = intervalo_s
        self.lote = lote
        self._lock = threading.Lock()  # un solo publicador a la vez (evita duplicados y desorden)
        self._detener = threading.Event()
        self._hilo: threading.Thread | None = None

    def publicar_pendientes(self) -> int:
        """Publica en orden lo pendiente. Devuelve cuántos sobres se publicaron."""
        with self._lock:
            pendientes = self.db.consultar("SELECT id, sobre FROM outbox WHERE publicado = 0 ORDER BY id LIMIT ?", (self.lote,))
            publicados = 0
            for fila in pendientes:
                sobre = json.loads(fila["sobre"])
                try:
                    ok = self.bus.publicar(sobre)
                except Exception:  # noqa: BLE001 - la publicación nunca debe tumbar el servicio
                    log.exception("error publicando %s %s", sobre.get("tipo"), sobre.get("evento_id"))
                    ok = False
                with self.db.transaccion() as con:
                    if ok:
                        con.execute("UPDATE outbox SET publicado = 1, intentos = intentos + 1 WHERE id = ?", (fila["id"],))
                    else:
                        con.execute("UPDATE outbox SET intentos = intentos + 1 WHERE id = ?", (fila["id"],))
                if not ok:
                    break
                publicados += 1
            return publicados

    def estado(self) -> dict:
        fila = self.db.consultar_uno("SELECT COUNT(*) AS total, COALESCE(SUM(publicado), 0) AS publicados FROM outbox")
        return {"total": fila["total"], "publicados": fila["publicados"], "pendientes": fila["total"] - fila["publicados"]}

    # ------------------------------------------------------------------------------- hilo de fondo
    def _bucle(self) -> None:
        while not self._detener.wait(self.intervalo_s):
            try:
                self.publicar_pendientes()
            except Exception:  # noqa: BLE001
                log.exception("fallo en el publicador del outbox")

    def iniciar(self) -> None:
        if self._hilo and self._hilo.is_alive():
            return
        self._detener.clear()
        self._hilo = threading.Thread(target=self._bucle, name="publicador_outbox", daemon=True)
        self._hilo.start()

    def detener(self) -> None:
        self._detener.set()
        if self._hilo:
            self._hilo.join(timeout=5)
