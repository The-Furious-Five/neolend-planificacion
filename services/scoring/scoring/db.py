import sqlite3
from pathlib import Path

ESQUEMA = """
CREATE TABLE IF NOT EXISTS eventos_procesados (evento_id TEXT PRIMARY KEY, procesado_en TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS cache_buro (documento TEXT PRIMARY KEY, respuesta_json TEXT NOT NULL, obtenida_en TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS evaluaciones (id TEXT PRIMARY KEY, solicitud_id TEXT NOT NULL, json TEXT NOT NULL, creado_en TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_evaluaciones_solicitud ON evaluaciones (solicitud_id);
CREATE TABLE IF NOT EXISTS cursos (documento TEXT PRIMARY KEY, cursos_completados_total INTEGER NOT NULL, actualizado_en TEXT NOT NULL);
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
