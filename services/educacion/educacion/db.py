import json
import sqlite3
from pathlib import Path

ESQUEMA = """
CREATE TABLE IF NOT EXISTS eventos_procesados (evento_id TEXT PRIMARY KEY, procesado_en TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS cursos (curso_id TEXT PRIMARY KEY, titulo TEXT NOT NULL, definicion TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS lecciones_completadas (
    documento_numero TEXT NOT NULL, curso_id TEXT NOT NULL, numero INTEGER NOT NULL, completada_en TEXT NOT NULL,
    PRIMARY KEY (documento_numero, curso_id, numero));
CREATE TABLE IF NOT EXISTS intentos (
    id INTEGER PRIMARY KEY AUTOINCREMENT, documento_numero TEXT NOT NULL, curso_id TEXT NOT NULL,
    nota REAL NOT NULL, aprobado INTEGER NOT NULL, rendido_en TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS cursos_aprobados (
    documento_numero TEXT NOT NULL, curso_id TEXT NOT NULL, nota REAL NOT NULL, aprobado_en TEXT NOT NULL,
    PRIMARY KEY (documento_numero, curso_id));
CREATE TABLE IF NOT EXISTS actividad (documento_numero TEXT NOT NULL, dia TEXT NOT NULL, PRIMARY KEY (documento_numero, dia));
CREATE TABLE IF NOT EXISTS outbox (
    evento_id TEXT PRIMARY KEY, tipo TEXT NOT NULL, evento TEXT NOT NULL, publicado INTEGER NOT NULL DEFAULT 0, creado_en TEXT NOT NULL);
"""


def conectar(db_path: str) -> sqlite3.Connection:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path, check_same_thread=False, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    return con


def sembrar_cursos(con: sqlite3.Connection, catalogo: dict) -> None:
    """Seed idempotente del catálogo (contracts/datos-prueba/cursos.json)."""
    with con:
        for c in catalogo["cursos"]:
            con.execute("INSERT OR REPLACE INTO cursos (curso_id, titulo, definicion) VALUES (?,?,?)",
                        (c["curso_id"], c["titulo"], json.dumps(c, ensure_ascii=False)))


def inicializar(db_path: str, catalogo: dict | None = None) -> sqlite3.Connection:
    con = conectar(db_path)
    con.executescript(ESQUEMA)
    con.commit()
    if catalogo:
        sembrar_cursos(con, catalogo)
    return con
