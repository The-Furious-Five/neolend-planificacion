"""Acceso a la base de datos del libro mayor de auditoría (una SQLite por servicio, ADR-004).

El libro es *append-only*: los triggers impiden UPDATE y DELETE sobre `registros`.
La cadena de hashes y las firmas se calculan en `consumidor.py` (con las funciones puras de
`dominio.py`), no en la base.
"""
import sqlite3
from pathlib import Path

ESQUEMA = """
CREATE TABLE IF NOT EXISTS eventos_procesados (
  evento_id TEXT PRIMARY KEY,
  procesado_en TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS registros (
  secuencia      INTEGER PRIMARY KEY AUTOINCREMENT,
  registro_id    TEXT UNIQUE NOT NULL,
  evento_id      TEXT UNIQUE NOT NULL,
  tipo           TEXT NOT NULL,
  correlacion_id TEXT NOT NULL,
  fuente         TEXT NOT NULL,
  hash_evento    TEXT NOT NULL,
  hash_anterior  TEXT NOT NULL,
  hash_registro  TEXT NOT NULL,
  firma_registro TEXT NOT NULL,
  payload_cifrado TEXT NOT NULL,
  verificacion_origen TEXT NOT NULL,
  registrado_en  TEXT NOT NULL,
  retener_hasta  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_registros_correlacion ON registros(correlacion_id, secuencia);
CREATE INDEX IF NOT EXISTS idx_registros_tipo ON registros(tipo, secuencia);
CREATE INDEX IF NOT EXISTS idx_registros_fecha ON registros(registrado_en);

CREATE TABLE IF NOT EXISTS claves (
  clave_id        TEXT PRIMARY KEY,
  clave_publica_b64 TEXT NOT NULL,
  creada_en       TEXT NOT NULL,
  activa          INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS anclajes (
  periodo      TEXT PRIMARY KEY,
  raiz         TEXT NOT NULL,
  registros    INTEGER NOT NULL,
  generado_en  TEXT NOT NULL,
  firma        TEXT NOT NULL
);

CREATE TRIGGER IF NOT EXISTS registros_sin_update
BEFORE UPDATE ON registros
BEGIN
  SELECT RAISE(ABORT, 'registros es append-only: UPDATE prohibido');
END;

CREATE TRIGGER IF NOT EXISTS registros_sin_delete
BEFORE DELETE ON registros
BEGIN
  SELECT RAISE(ABORT, 'registros es append-only: DELETE prohibido');
END;
"""


def conectar(db_path: str) -> sqlite3.Connection:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path, check_same_thread=False, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    return con


def inicializar(db_path: str) -> sqlite3.Connection:
    con = conectar(db_path)
    con.executescript(ESQUEMA)
    con.commit()
    return con


# ---------------------------------------------------------------------------
# Consultas (devuelven dicts para que el dominio sea puro)
# ---------------------------------------------------------------------------

def fila_a_dict(fila: sqlite3.Row) -> dict:
    return {k: fila[k] for k in fila.keys()}


def ultimo_registro(con: sqlite3.Connection) -> dict | None:
    fila = con.execute("SELECT * FROM registros ORDER BY secuencia DESC LIMIT 1").fetchone()
    return fila_a_dict(fila) if fila else None


def siguiente_secuencia(con: sqlite3.Connection) -> int:
    fila = con.execute("SELECT COALESCE(MAX(secuencia), 0) + 1 AS s FROM registros").fetchone()
    return int(fila["s"])


def existe_evento(con: sqlite3.Connection, evento_id: str) -> bool:
    return con.execute("SELECT 1 FROM registros WHERE evento_id = ?", (evento_id,)).fetchone() is not None


def insertar_registro(con: sqlite3.Connection, registro: dict) -> None:
    columnas = ["secuencia", "registro_id", "evento_id", "tipo", "correlacion_id", "fuente",
                "hash_evento", "hash_anterior", "hash_registro", "firma_registro", "payload_cifrado",
                "verificacion_origen", "registrado_en", "retener_hasta"]
    con.execute(
        f"INSERT INTO registros ({','.join(columnas)}) VALUES ({','.join('?' for _ in columnas)})",
        tuple(registro[c] for c in columnas),
    )
    con.execute("INSERT OR IGNORE INTO eventos_procesados (evento_id, procesado_en) VALUES (?, ?)",
                (registro["evento_id"], registro["registrado_en"]))


def listar_por_correlacion(con: sqlite3.Connection, correlacion_id: str) -> list[dict]:
    filas = con.execute("SELECT * FROM registros WHERE correlacion_id = ? ORDER BY secuencia",
                        (correlacion_id,)).fetchall()
    return [fila_a_dict(f) for f in filas]


def listar_por_registro_id(con: sqlite3.Connection, registro_id: str) -> dict | None:
    fila = con.execute("SELECT * FROM registros WHERE registro_id = ?", (registro_id,)).fetchone()
    return fila_a_dict(fila) if fila else None


def listar_todos(con: sqlite3.Connection) -> list[dict]:
    filas = con.execute("SELECT * FROM registros ORDER BY secuencia").fetchall()
    return [fila_a_dict(f) for f in filas]


def listar_por_periodo(con: sqlite3.Connection, periodo: str) -> list[dict]:
    """periodo = 'AAAA-MM' (mes) o 'AAAA-MM-DD' (día). Filtra por registrado_en (UTC)."""
    filas = con.execute("SELECT * FROM registros WHERE registrado_en LIKE ? ORDER BY secuencia",
                        (f"{periodo}%",)).fetchall()
    return [fila_a_dict(f) for f in filas]


def guardar_clave_publica(con: sqlite3.Connection, clave_id: str, clave_publica_b64: str, creada_en: str,
                          activa: bool) -> None:
    con.execute("INSERT INTO claves (clave_id, clave_publica_b64, creada_en, activa) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(clave_id) DO UPDATE SET clave_publica_b64=excluded.clave_publica_b64, activa=excluded.activa",
                (clave_id, clave_publica_b64, creada_en, 1 if activa else 0))


def marcar_clave_activa(con: sqlite3.Connection, clave_id: str) -> None:
    con.execute("UPDATE claves SET activa = 0")
    con.execute("UPDATE claves SET activa = 1 WHERE clave_id = ?", (clave_id,))


def claves_publicas(con: sqlite3.Connection) -> dict[str, str]:
    return {f["clave_id"]: f["clave_publica_b64"] for f in con.execute("SELECT * FROM claves ORDER BY creada_en")}


def ultima_clave(con: sqlite3.Connection) -> dict | None:
    fila = con.execute("SELECT * FROM claves WHERE activa = 1 ORDER BY creada_en DESC LIMIT 1").fetchone()
    return fila_a_dict(fila) if fila else None


def guardar_anclaje(con: sqlite3.Connection, periodo: str, raiz: str, registros: int, generado_en: str,
                    firma: dict) -> None:
    import json
    con.execute("INSERT OR REPLACE INTO anclajes (periodo, raiz, registros, generado_en, firma) VALUES (?, ?, ?, ?, ?)",
                (periodo, raiz, registros, generado_en, json.dumps(firma, ensure_ascii=False, sort_keys=True)))


def obtener_anclaje(con: sqlite3.Connection, periodo: str) -> dict | None:
    import json
    fila = con.execute("SELECT * FROM anclajes WHERE periodo = ?", (periodo,)).fetchone()
    if not fila:
        return None
    d = fila_a_dict(fila)
    d["firma"] = json.loads(d["firma"])
    return d
