"""Trazabilidad técnica (A7): correlación por petición/saga y logs en JSON por línea
`{"ts", "nivel", "servicio", "correlacion_id", "msg"}`."""
from __future__ import annotations

import json
import logging
import sys
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterator

from neolend_common.tiempo import ahora_iso

CABECERA_CORRELACION = "X-Correlacion-Id"
correlacion_actual: ContextVar[str | None] = ContextVar("correlacion_actual", default=None)


class FormateadorJSON(logging.Formatter):
    def __init__(self, servicio: str):
        super().__init__()
        self.servicio = servicio

    def format(self, record: logging.LogRecord) -> str:
        linea = {"ts": ahora_iso(), "nivel": record.levelname, "servicio": self.servicio,
                 "correlacion_id": getattr(record, "correlacion_id", None) or correlacion_actual.get(),
                 "msg": record.getMessage()}
        if record.exc_info:
            linea["error"] = self.formatException(record.exc_info)
        return json.dumps(linea, ensure_ascii=False)


class _ManejadorStderr(logging.StreamHandler):
    """Escribe en el `sys.stderr` vigente al momento de emitir (no en el que existía al configurar)."""

    @property
    def stream(self):
        return sys.stderr

    @stream.setter
    def stream(self, _valor) -> None:
        pass


def configurar_logs(servicio: str, nivel: int = logging.INFO) -> None:
    """Agrega (una sola vez) un handler JSON al logger `neolend` (cubre también el bus de neolend_common)."""
    logger = logging.getLogger("neolend")
    logger.setLevel(nivel)
    if not any(getattr(h, "_neolend_json", False) for h in logger.handlers):
        handler = _ManejadorStderr()
        handler.setFormatter(FormateadorJSON(servicio))
        handler._neolend_json = True  # type: ignore[attr-defined]
        logger.addHandler(handler)


@contextmanager
def con_correlacion(correlacion_id: str | None) -> Iterator[None]:
    token = correlacion_actual.set(correlacion_id)
    try:
        yield
    finally:
        correlacion_actual.reset(token)
