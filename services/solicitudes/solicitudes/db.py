"""SQLite del servicio (una base por servicio, ADR-004): esquema idempotente + acceso seguro entre hilos.

Un solo `sqlite3.Connection` compartido por la API, la saga (hilos) y el publicador del outbox, protegido por un
`RLock`. Las escrituras van siempre en `transaccion()` (BEGIN IMMEDIATE ... COMMIT/ROLLBACK): es la unidad de trabajo
que guarda eventos + outbox + proyecciones de forma atómica (ADR-006)."""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Sequence

ESQUEMA = """
CREATE TABLE IF NOT EXISTS eventos (
  secuencia     INTEGER PRIMARY KEY AUTOINCREMENT,
  agregado_id   TEXT NOT NULL,
  agregado_tipo TEXT NOT NULL DEFAULT 'Solicitud',
  version       INTEGER NOT NULL,
  evento_id     TEXT NOT NULL UNIQUE,
  tipo          TEXT NOT NULL,
  datos         TEXT NOT NULL,
  metadatos     TEXT NOT NULL,
  hash_anterior TEXT NOT NULL,
  hash          TEXT NOT NULL,
  ocurrido_en   TEXT NOT NULL,
  UNIQUE (agregado_id, version)
);
CREATE TRIGGER IF NOT EXISTS eventos_sin_update BEFORE UPDATE ON eventos BEGIN SELECT RAISE(ABORT, 'append-only'); END;
CREATE TRIGGER IF NOT EXISTS eventos_sin_delete BEFORE DELETE ON eventos BEGIN SELECT RAISE(ABORT, 'append-only'); END;
CREATE INDEX IF NOT EXISTS ix_eventos_tipo ON eventos (tipo);

CREATE TABLE IF NOT EXISTS outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, evento_id TEXT UNIQUE, sobre TEXT NOT NULL,
  publicado INTEGER NOT NULL DEFAULT 0, intentos INTEGER NOT NULL DEFAULT 0, creado_en TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_outbox_pendientes ON outbox (publicado, id);

CREATE TABLE IF NOT EXISTS eventos_procesados (evento_id TEXT PRIMARY KEY, procesado_en TEXT NOT NULL);

-- Modelos de lectura (CQRS): se pueden borrar y reconstruir desde 'eventos'
CREATE TABLE IF NOT EXISTS rm_solicitudes (solicitud_id TEXT PRIMARY KEY, documento_numero TEXT, nombre_completo TEXT,
  monto_usd REAL, plazo_meses INTEGER, estado TEXT, decision TEXT, tipo_decision TEXT, motivos TEXT, puntaje INTEGER,
  banda TEXT, tasa_mensual REAL, cuota_mensual REAL, credito_id TEXT, recibida_en TEXT, decidida_en TEXT,
  segundos_hasta_decision REAL, version INTEGER, comercio_id TEXT);
CREATE INDEX IF NOT EXISTS ix_rm_solicitudes_doc ON rm_solicitudes (documento_numero, recibida_en);
CREATE INDEX IF NOT EXISTS ix_rm_solicitudes_estado ON rm_solicitudes (estado);
CREATE TABLE IF NOT EXISTS rm_revisiones (solicitud_id TEXT PRIMARY KEY, estado TEXT, prioridad REAL, motivos TEXT,
  evidencia TEXT, analista_id TEXT, creada_en TEXT, resuelta_en TEXT, vence_sla_en TEXT, version INTEGER);
CREATE TABLE IF NOT EXISTS beneficios_educacion (documento_numero TEXT PRIMARY KEY, cursos_completados INTEGER, actualizado_en TEXT);

-- A1: snapshots del agregado
CREATE TABLE IF NOT EXISTS snapshots (agregado_id TEXT NOT NULL, version INTEGER NOT NULL, esquema INTEGER NOT NULL,
  estado TEXT NOT NULL, creado_en TEXT NOT NULL, PRIMARY KEY (agregado_id, version));
-- A2: idempotencia de la API (Idempotency-Key)
CREATE TABLE IF NOT EXISTS idempotencia (clave TEXT PRIMARY KEY, huella TEXT NOT NULL, solicitud_id TEXT NOT NULL,
  codigo_http INTEGER NOT NULL, respuesta TEXT NOT NULL, creada_en TEXT NOT NULL);
-- A4: saga explícita (máquina de estados persistida)
CREATE TABLE IF NOT EXISTS sagas (solicitud_id TEXT PRIMARY KEY, paso TEXT NOT NULL, estado TEXT NOT NULL,
  intentos INTEGER NOT NULL DEFAULT 0, ultimo_error TEXT, iniciada_en TEXT NOT NULL, actualizada_en TEXT NOT NULL);
"""

TABLAS_PROYECCION = ("rm_solicitudes", "rm_revisiones")
# Columnas agregadas a la SPEC (A5/A6 y proyección monótona): se crean también en bases de datos anteriores
COLUMNAS_EXTRA = {"rm_solicitudes": {"comercio_id": "TEXT"}, "rm_revisiones": {"vence_sla_en": "TEXT", "version": "INTEGER"}}


def _migrar(con: sqlite3.Connection) -> None:
    for tabla, columnas in COLUMNAS_EXTRA.items():
        existentes = {fila[1] for fila in con.execute(f"PRAGMA table_info({tabla})")}
        for nombre, tipo in columnas.items():
            if nombre not in existentes:
                con.execute(f"ALTER TABLE {tabla} ADD COLUMN {nombre} {tipo}")


def conectar(db_path: str) -> sqlite3.Connection:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path, check_same_thread=False, timeout=10, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA busy_timeout=10000")
    return con


class BaseDatos:
    """Acceso a SQLite seguro entre hilos (un RLock serializa el uso de la conexión)."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self.con = conectar(db_path)
        self._lock = threading.RLock()
        with self._lock:
            self.con.executescript(ESQUEMA)
            _migrar(self.con)

    @contextmanager
    def transaccion(self) -> Iterator[sqlite3.Connection]:
        """Unidad de trabajo atómica. Reentrante: si ya hay una transacción en este hilo, se une a ella."""
        with self._lock:
            if self.con.in_transaction:
                yield self.con
                return
            self.con.execute("BEGIN IMMEDIATE")
            try:
                yield self.con
            except BaseException:
                self.con.execute("ROLLBACK")
                raise
            else:
                self.con.execute("COMMIT")

    @contextmanager
    def lectura(self) -> Iterator[sqlite3.Connection]:
        """Varias lecturas consistentes entre sí (ninguna escritura de este proceso se intercala)."""
        with self._lock:
            yield self.con

    def consultar(self, sql: str, params: Sequence[Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self.con.execute(sql, params).fetchall()

    def consultar_uno(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Row | None:
        with self._lock:
            return self.con.execute(sql, params).fetchone()

    def cerrar(self) -> None:
        with self._lock:
            self.con.close()


def inicializar(db_path: str) -> BaseDatos:
    """Crea (si no existen) todas las tablas. Idempotente."""
    return BaseDatos(db_path)
