import sqlite3
from pathlib import Path

ESQUEMA = """
CREATE TABLE IF NOT EXISTS identidades_robadas (documento_numero TEXT PRIMARY KEY, fuente TEXT NOT NULL,
  reportado_en TEXT NOT NULL,
  plantilla_cifrada TEXT NOT NULL);             -- AES-256-GCM, autenticada con el documento (ADR-009)
-- Verificaciones: NUNCA guarda biometría del solicitante
CREATE TABLE IF NOT EXISTS verificaciones (
  verificacion_id TEXT PRIMARY KEY, solicitud_id TEXT NOT NULL, documento_numero TEXT NOT NULL,
  telefono TEXT, dispositivo_id TEXT,
  resultado TEXT NOT NULL, puntaje_riesgo REAL NOT NULL, similitud_maxima REAL NOT NULL,
  reglas_activadas TEXT NOT NULL, evaluado_en TEXT NOT NULL, duracion_ms INTEGER NOT NULL,
  evidencia TEXT NOT NULL);                     -- JSON para la explicación al analista
CREATE INDEX IF NOT EXISTS ix_ver_documento ON verificaciones (documento_numero, evaluado_en);
CREATE INDEX IF NOT EXISTS ix_ver_telefono ON verificaciones (telefono, evaluado_en);
CREATE INDEX IF NOT EXISTS ix_ver_dispositivo ON verificaciones (dispositivo_id, evaluado_en);
-- Outbox transaccional (ADR-006)
CREATE TABLE IF NOT EXISTS outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, evento_id TEXT UNIQUE, sobre TEXT NOT NULL,
  publicado INTEGER NOT NULL DEFAULT 0, intentos INTEGER NOT NULL DEFAULT 0, creado_en TEXT NOT NULL);
"""


def conectar(db_path: str) -> sqlite3.Connection:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path, check_same_thread=False, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    return con


def inicializar(db_path: str) -> sqlite3.Connection:
    con = conectar(db_path)
    con.executescript(ESQUEMA)
    con.commit()
    return con
