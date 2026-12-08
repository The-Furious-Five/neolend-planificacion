import sqlite3
from pathlib import Path

ESQUEMA = """
CREATE TABLE IF NOT EXISTS eventos_procesados (evento_id TEXT PRIMARY KEY, procesado_en TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS desembolsos (
  desembolso_id TEXT PRIMARY KEY,
  credito_id TEXT NOT NULL UNIQUE,              -- nunca dos desembolsos del mismo crédito
  solicitud_id TEXT NOT NULL, correlacion_id TEXT NOT NULL, documento_numero TEXT NOT NULL,
  monto_usd REAL NOT NULL,
  canal_solicitado TEXT NOT NULL, proveedor_solicitado TEXT NOT NULL,
  cuenta_cifrada TEXT NOT NULL,                 -- AES-256-GCM
  estado TEXT NOT NULL,                         -- PENDIENTE | PROCESANDO | COMPLETADO | FALLIDO | RETIRADO
  canal TEXT, proveedor TEXT, referencia_externa TEXT, codigo_retiro TEXT, retiro_vence_en TEXT,
  intentos INTEGER NOT NULL DEFAULT 0, uso_canal_respaldo INTEGER NOT NULL DEFAULT 0, motivo TEXT,
  corresponsal_id TEXT, retirado_en TEXT, creado_en TEXT NOT NULL, actualizado_en TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_des_referencia ON desembolsos (referencia_externa);
CREATE INDEX IF NOT EXISTS ix_des_codigo ON desembolsos (codigo_retiro);
-- Cada llamada a un riel (evidencia por canal y consumo diario por proveedor)
CREATE TABLE IF NOT EXISTS intentos (id INTEGER PRIMARY KEY AUTOINCREMENT, desembolso_id TEXT NOT NULL,
  canal TEXT NOT NULL, proveedor TEXT NOT NULL, monto_usd REAL NOT NULL,
  resultado TEXT NOT NULL,                      -- EXITO | FALLO | PROCESANDO
  en TEXT NOT NULL);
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
