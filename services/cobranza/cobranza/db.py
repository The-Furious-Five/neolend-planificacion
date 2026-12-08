import sqlite3
from pathlib import Path

ESQUEMA = """
CREATE TABLE IF NOT EXISTS eventos_procesados (evento_id TEXT PRIMARY KEY, procesado_en TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS prestamos (credito_id TEXT PRIMARY KEY, solicitud_id TEXT NOT NULL, documento_numero TEXT NOT NULL,
  monto_usd REAL NOT NULL, tasa_mensual REAL NOT NULL, plazo_meses INTEGER NOT NULL, fecha_desembolso TEXT NOT NULL,
  estado TEXT NOT NULL, banda TEXT, estrategia TEXT NOT NULL, reestructuraciones INTEGER NOT NULL DEFAULT 0,
  castigado_en TEXT, creado_en TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS cuotas (credito_id TEXT NOT NULL, numero INTEGER NOT NULL, vence_en TEXT NOT NULL,
  capital REAL NOT NULL, interes REAL NOT NULL, cuota REAL NOT NULL, saldo_despues REAL NOT NULL,
  pagado_capital REAL NOT NULL DEFAULT 0, pagado_interes REAL NOT NULL DEFAULT 0, pagado_mora REAL NOT NULL DEFAULT 0,
  estado TEXT NOT NULL DEFAULT 'PENDIENTE', pagada_en TEXT, PRIMARY KEY (credito_id, numero));
CREATE TABLE IF NOT EXISTS pagos (seq INTEGER PRIMARY KEY AUTOINCREMENT, pago_id TEXT UNIQUE NOT NULL, credito_id TEXT NOT NULL,
  monto_usd REAL NOT NULL, canal_pago TEXT NOT NULL, fecha TEXT NOT NULL, a_mora REAL NOT NULL, a_interes REAL NOT NULL,
  a_capital REAL NOT NULL, cuotas_cubiertas TEXT NOT NULL, registrado_en TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS recordatorios (recordatorio_id TEXT PRIMARY KEY, credito_id TEXT NOT NULL, cuota_numero INTEGER NOT NULL,
  regla INTEGER NOT NULL, canal TEXT NOT NULL, plantilla TEXT NOT NULL, dias_relativos INTEGER NOT NULL, estado_envio TEXT NOT NULL,
  estrategia TEXT NOT NULL, fecha_corte TEXT NOT NULL, mensaje TEXT NOT NULL, enviado_en TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS mora_notificada (credito_id TEXT NOT NULL, cuota_numero INTEGER NOT NULL, tramo TEXT NOT NULL,
  PRIMARY KEY (credito_id, cuota_numero, tramo));
CREATE TABLE IF NOT EXISTS acuerdos (acuerdo_id TEXT PRIMARY KEY, credito_id TEXT NOT NULL, monto_total_usd REAL NOT NULL,
  numero_cuotas INTEGER NOT NULL, primera_fecha TEXT NOT NULL, pagos TEXT NOT NULL, creado_en TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS promesas (promesa_id TEXT PRIMARY KEY, credito_id TEXT NOT NULL, fecha TEXT NOT NULL, monto_usd REAL NOT NULL,
  pago_seq_inicial INTEGER NOT NULL, estado TEXT NOT NULL, creada_en TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reportes_buro (reporte_id TEXT PRIMARY KEY, periodo TEXT NOT NULL, registros TEXT NOT NULL,
  hash_sha256 TEXT NOT NULL, archivo_posicional TEXT NOT NULL, hash_posicional TEXT NOT NULL, acuse_buro TEXT, generado_en TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS bonificaciones (credito_id TEXT NOT NULL, curso_id TEXT NOT NULL, tasa_anterior REAL NOT NULL,
  tasa_nueva REAL NOT NULL, aplicada_en TEXT NOT NULL, PRIMARY KEY (credito_id, curso_id));
CREATE TABLE IF NOT EXISTS outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, evento_id TEXT UNIQUE NOT NULL, tipo TEXT NOT NULL,
  sobre TEXT NOT NULL, publicado INTEGER NOT NULL DEFAULT 0, intentos INTEGER NOT NULL DEFAULT 0, creado_en TEXT NOT NULL);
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
