import sqlite3
from pathlib import Path

ESQUEMA = """
CREATE TABLE IF NOT EXISTS eventos_procesados (evento_id TEXT PRIMARY KEY, procesado_en TEXT NOT NULL);
-- Eventos que llegaron antes que su CreditoAprobado: se aplican en cuanto el crédito existe
CREATE TABLE IF NOT EXISTS eventos_en_espera (id INTEGER PRIMARY KEY AUTOINCREMENT, credito_id TEXT NOT NULL, sobre TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS creditos (
  credito_id TEXT PRIMARY KEY, documento TEXT NOT NULL,
  segmento TEXT NOT NULL,                       -- JSON: genero, rango_edad, zona
  canal TEXT NOT NULL, banda TEXT NOT NULL, puntaje INTEGER NOT NULL, pd REAL NOT NULL,
  monto REAL NOT NULL, tasa REAL NOT NULL, plazo INTEGER NOT NULL,
  estado TEXT NOT NULL,                         -- APROBADO | NO_DESEMBOLSADO | VIGENTE | EN_MORA | EN_ACUERDO | REESTRUCTURADO | CANCELADO
  fondo_id TEXT,                                -- NULL: ningún fondo elegible (lo conserva NeoLend)
  desembolsado_en TEXT);
CREATE INDEX IF NOT EXISTS ix_creditos_fondo ON creditos (fondo_id);
-- id propio: una reestructuración puede volver a numerar desde 1 sin pisar las cuotas ya pagadas
CREATE TABLE IF NOT EXISTS cuotas (
  id INTEGER PRIMARY KEY AUTOINCREMENT, credito_id TEXT NOT NULL, numero INTEGER NOT NULL, vence_en TEXT NOT NULL,
  cuota REAL NOT NULL, capital REAL NOT NULL, interes REAL NOT NULL,
  pagada INTEGER NOT NULL DEFAULT 0, dias_mora INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_cuotas_credito ON cuotas (credito_id, pagada);
CREATE TABLE IF NOT EXISTS pagos (pago_id TEXT PRIMARY KEY, credito_id TEXT NOT NULL, monto_usd REAL NOT NULL, registrado_en TEXT NOT NULL);
-- Periodos en que un crédito estuvo en PAR30 (para las cosechas). hasta NULL = sigue en mora
CREATE TABLE IF NOT EXISTS periodos_par30 (id INTEGER PRIMARY KEY AUTOINCREMENT, credito_id TEXT NOT NULL,
  desde TEXT NOT NULL, hasta TEXT, capital REAL NOT NULL);
CREATE TABLE IF NOT EXISTS historia_metricas (id INTEGER PRIMARY KEY AUTOINCREMENT, en TEXT NOT NULL,
  cartera_vigente_usd REAL NOT NULL, par30 REAL NOT NULL);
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
