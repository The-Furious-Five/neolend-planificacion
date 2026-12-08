"""Bus de eventos (puerto 8000). Log durable en SQLite + entrega push ordenada por suscriptor + DLQ
+ replicación opcional a la región par (activo-activo, ADR-010).
Arranque: uvicorn bus.main:create_app --factory --port 8000   (desde plataforma/bus)"""
import json
import logging
import os
import sqlite3
import threading
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path

import httpx
from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse

from neolend_common.contratos import ContratoInvalido, cargar_json
from neolend_common.eventos import validar_evento
from neolend_common.tiempo import ahora_iso

log = logging.getLogger("neolend.bus")
RAIZ = Path(__file__).resolve().parents[1]


@dataclass
class Config:
    db_path: str = field(default_factory=lambda: os.environ.get("DB_PATH", str(RAIZ / "data" / "bus.db")))
    region: str = field(default_factory=lambda: os.environ.get("REGION", "region-a"))
    validar_contratos: bool = field(default_factory=lambda: os.environ.get("VALIDAR_CONTRATOS", "1") == "1")
    bus_par_url: str = field(default_factory=lambda: os.environ.get("BUS_PAR_URL", ""))
    entregar: bool = True
    espera_max_s: float = 10.0
    sondeo_s: float = 0.2


ESQUEMA = """
CREATE TABLE IF NOT EXISTS eventos (secuencia INTEGER PRIMARY KEY AUTOINCREMENT, evento_id TEXT UNIQUE NOT NULL,
  tipo TEXT NOT NULL, fuente TEXT NOT NULL, correlacion_id TEXT NOT NULL, region TEXT NOT NULL, sobre TEXT NOT NULL,
  origen TEXT NOT NULL, recibido_en TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_eventos_corr ON eventos(correlacion_id);
CREATE TABLE IF NOT EXISTS entregas (secuencia INTEGER NOT NULL, suscriptor TEXT NOT NULL, estado TEXT NOT NULL,
  intentos INTEGER NOT NULL DEFAULT 0, ultimo_error TEXT, actualizado_en TEXT NOT NULL, PRIMARY KEY (secuencia, suscriptor));
CREATE INDEX IF NOT EXISTS ix_entregas_pend ON entregas(suscriptor, estado, secuencia);
CREATE TABLE IF NOT EXISTS replicacion (secuencia INTEGER PRIMARY KEY, estado TEXT NOT NULL, intentos INTEGER NOT NULL DEFAULT 0);
"""


def cargar_suscripciones() -> dict:
    s = cargar_json("eventos/suscripciones.json")
    ruta = s.get("ruta_entrega", "/v1/eventos/entrantes")
    res = {}
    for nombre, d in s["suscriptores"].items():
        base = os.environ.get(f"{nombre.upper()}_URL", d["url"]).rstrip("/")
        res[nombre] = {"url": base + ruta, "tipos": d["tipos"]}
    return res


class Almacen:
    def __init__(self, db_path: str):
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(db_path, check_same_thread=False, timeout=10)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.executescript(ESQUEMA)
        self.lock = threading.Lock()

    def agregar(self, evento: dict, suscriptores: dict, origen: str, replicar: bool) -> tuple[int, bool]:
        with self.lock, self.con:
            fila = self.con.execute("SELECT secuencia FROM eventos WHERE evento_id=?", (evento["evento_id"],)).fetchone()
            if fila:
                return fila["secuencia"], False
            cur = self.con.execute(
                "INSERT INTO eventos (evento_id, tipo, fuente, correlacion_id, region, sobre, origen, recibido_en) VALUES (?,?,?,?,?,?,?,?)",
                (evento["evento_id"], evento["tipo"], evento["fuente"], evento["correlacion_id"], evento.get("region", "region-a"),
                 json.dumps(evento, ensure_ascii=False), origen, ahora_iso()))
            sec = cur.lastrowid
            for nombre, s in suscriptores.items():
                if "*" in s["tipos"] or evento["tipo"] in s["tipos"]:
                    self.con.execute("INSERT INTO entregas (secuencia, suscriptor, estado, actualizado_en) VALUES (?,?, 'PENDIENTE', ?)",
                                     (sec, nombre, ahora_iso()))
            if replicar:
                self.con.execute("INSERT INTO replicacion (secuencia, estado) VALUES (?, 'PENDIENTE')", (sec,))
            return sec, True

    def siguiente_entrega(self, suscriptor: str):
        with self.lock:
            return self.con.execute(
                "SELECT e.secuencia, e.sobre FROM entregas d JOIN eventos e ON e.secuencia=d.secuencia "
                "WHERE d.suscriptor=? AND d.estado='PENDIENTE' ORDER BY d.secuencia LIMIT 1", (suscriptor,)).fetchone()

    def marcar(self, secuencia: int, suscriptor: str, estado: str, error: str | None):
        with self.lock, self.con:
            self.con.execute("UPDATE entregas SET estado=?, intentos=intentos+1, ultimo_error=?, actualizado_en=? WHERE secuencia=? AND suscriptor=?",
                             (estado, error, ahora_iso(), secuencia, suscriptor))

    def contar_intento(self, secuencia: int, suscriptor: str, error: str):
        with self.lock, self.con:
            self.con.execute("UPDATE entregas SET intentos=intentos+1, ultimo_error=?, actualizado_en=? WHERE secuencia=? AND suscriptor=?",
                             (error[:500], ahora_iso(), secuencia, suscriptor))

    def siguiente_replica(self):
        with self.lock:
            return self.con.execute("SELECT e.secuencia, e.sobre FROM replicacion r JOIN eventos e ON e.secuencia=r.secuencia "
                                    "WHERE r.estado='PENDIENTE' ORDER BY r.secuencia LIMIT 1").fetchone()

    def marcar_replica(self, secuencia: int, estado: str):
        with self.lock, self.con:
            self.con.execute("UPDATE replicacion SET estado=?, intentos=intentos+1 WHERE secuencia=?", (estado, secuencia))

    def consultar(self, sql: str, params=()):
        with self.lock:
            return [dict(r) for r in self.con.execute(sql, params).fetchall()]


class Repartidor:
    """Un hilo por suscriptor: entrega en orden; 2xx ok; 4xx -> DLQ; 5xx/red -> reintenta con espera creciente."""

    def __init__(self, almacen: Almacen, suscriptores: dict, config: Config, cliente: httpx.Client):
        self.a, self.s, self.c, self.http = almacen, suscriptores, config, cliente
        self.parar = threading.Event()
        self.hilos: list[threading.Thread] = []

    def iniciar(self):
        for nombre in self.s:
            h = threading.Thread(target=self._bucle, args=(nombre,), daemon=True, name=f"entrega-{nombre}")
            h.start(); self.hilos.append(h)
        if self.c.bus_par_url:
            h = threading.Thread(target=self._bucle_replica, daemon=True, name="replicacion")
            h.start(); self.hilos.append(h)

    def entregar_una(self, nombre: str) -> bool:
        """Intenta la siguiente entrega pendiente. Devuelve True si hubo algo que hacer y salió bien o fue a DLQ."""
        fila = self.a.siguiente_entrega(nombre)
        if not fila:
            return False
        try:
            r = self.http.post(self.s[nombre]["url"], content=fila["sobre"], headers={"Content-Type": "application/json"}, timeout=10)
            if 200 <= r.status_code < 300:
                self.a.marcar(fila["secuencia"], nombre, "ENTREGADA", None); return True
            if r.status_code in (404, 405, 501):
                # El consumidor todavía no existe (servicio en desarrollo): se reintenta, no va a DLQ.
                raise httpx.HTTPError(f"HTTP {r.status_code}: consumidor no implementado aún")
            if 400 <= r.status_code < 500:
                self.a.marcar(fila["secuencia"], nombre, "FALLIDA", f"HTTP {r.status_code}: {r.text[:300]}"); return True
            raise httpx.HTTPError(f"HTTP {r.status_code}")
        except httpx.HTTPError as e:
            self.a.contar_intento(fila["secuencia"], nombre, str(e))
            raise

    def _bucle(self, nombre: str):
        espera = 0.5
        while not self.parar.is_set():
            try:
                hubo = self.entregar_una(nombre)
                espera = 0.5
                if not hubo:
                    self.parar.wait(self.c.sondeo_s)
            except httpx.HTTPError:
                self.parar.wait(espera)
                espera = min(espera * 2, self.c.espera_max_s)
            except Exception:  # noqa: BLE001
                log.exception("error inesperado entregando a %s", nombre)
                self.parar.wait(1)

    def _bucle_replica(self):
        espera = 0.5
        while not self.parar.is_set():
            fila = self.a.siguiente_replica()
            if not fila:
                self.parar.wait(self.c.sondeo_s); continue
            try:
                r = self.http.post(f"{self.c.bus_par_url.rstrip('/')}/v1/eventos", content=fila["sobre"],
                                   headers={"Content-Type": "application/json", "X-Replicado": "1"}, timeout=10)
                if r.status_code < 300 or 400 <= r.status_code < 500:
                    self.a.marcar_replica(fila["secuencia"], "REPLICADA" if r.status_code < 300 else "FALLIDA"); espera = 0.5
                else:
                    raise httpx.HTTPError(str(r.status_code))
            except httpx.HTTPError:
                self.parar.wait(espera); espera = min(espera * 2, self.c.espera_max_s)


def create_app(config: Config | None = None, transporte: httpx.BaseTransport | None = None) -> FastAPI:
    config = config or Config()
    almacen = Almacen(config.db_path)
    suscriptores = cargar_suscripciones()
    cliente = httpx.Client(transport=transporte) if transporte else httpx.Client()
    repartidor = Repartidor(almacen, suscriptores, config, cliente)

    @asynccontextmanager
    async def ciclo(app):
        if config.entregar:
            repartidor.iniciar()
        yield
        repartidor.parar.set()

    app = FastAPI(title="NeoLend - bus de eventos", version="1.0.0", lifespan=ciclo)
    app.state.almacen, app.state.repartidor, app.state.config = almacen, repartidor, config

    @app.get("/salud")
    def salud():
        return {"servicio": "bus", "estado": "ok", "region": config.region}

    @app.post("/v1/eventos")
    async def publicar(request: Request, x_replicado: str | None = Header(default=None)):
        try:
            evento = await request.json()
        except Exception:  # noqa: BLE001
            return JSONResponse(status_code=400, content={"error": {"codigo": "JSON_INVALIDO", "mensaje": "cuerpo no es JSON"}})
        try:
            if config.validar_contratos:
                validar_evento(evento)
            elif "evento_id" not in evento or "tipo" not in evento:
                raise ContratoInvalido("faltan evento_id/tipo")
        except ContratoInvalido as e:
            return JSONResponse(status_code=400, content={"error": {"codigo": "CONTRATO_INVALIDO", "mensaje": str(e)}})
        replicado = x_replicado == "1"
        replicar = bool(config.bus_par_url) and not replicado and evento.get("region", config.region) == config.region
        sec, nuevo = almacen.agregar(evento, suscriptores, "replica" if replicado else "local", replicar)
        return JSONResponse(status_code=201 if nuevo else 200, content={"secuencia": sec, "duplicado": not nuevo})

    @app.get("/v1/eventos")
    def listar(desde: int = 0, tipo: str | None = None, correlacion_id: str | None = None, limite: int = 100):
        sql, p = "SELECT secuencia, sobre, origen FROM eventos WHERE secuencia > ?", [desde]
        if tipo:
            sql += " AND tipo = ?"; p.append(tipo)
        if correlacion_id:
            sql += " AND correlacion_id = ?"; p.append(correlacion_id)
        sql += " ORDER BY secuencia LIMIT ?"; p.append(min(limite, 1000))
        return [{"secuencia": r["secuencia"], "origen": r["origen"], **json.loads(r["sobre"])} for r in almacen.consultar(sql, p)]

    @app.get("/v1/eventos/{evento_id}")
    def obtener(evento_id: str):
        r = almacen.consultar("SELECT secuencia, sobre FROM eventos WHERE evento_id=?", (evento_id,))
        if not r:
            return JSONResponse(status_code=404, content={"error": {"codigo": "NO_ENCONTRADO", "mensaje": evento_id}})
        return {"secuencia": r[0]["secuencia"], **json.loads(r[0]["sobre"])}

    @app.get("/v1/suscripciones")
    def suscripciones_():
        return suscriptores

    @app.get("/v1/entregas")
    def entregas(estado: str | None = None, suscriptor: str | None = None, limite: int = 200):
        sql, p = "SELECT d.*, e.tipo, e.evento_id FROM entregas d JOIN eventos e ON e.secuencia=d.secuencia WHERE 1=1", []
        if estado:
            sql += " AND d.estado=?"; p.append(estado)
        if suscriptor:
            sql += " AND d.suscriptor=?"; p.append(suscriptor)
        sql += " ORDER BY d.secuencia DESC LIMIT ?"; p.append(limite)
        return almacen.consultar(sql, p)

    @app.post("/v1/entregas/reintentar")
    def reintentar(suscriptor: str | None = None):
        with almacen.lock, almacen.con:
            sql, p = "UPDATE entregas SET estado='PENDIENTE' WHERE estado='FALLIDA'", []
            if suscriptor:
                sql += " AND suscriptor=?"; p.append(suscriptor)
            n = almacen.con.execute(sql, p).rowcount
        return {"reencoladas": n}

    @app.get("/v1/estadisticas")
    def estadisticas():
        return {"region": config.region,
                "eventos_por_tipo": {r["tipo"]: r["n"] for r in almacen.consultar("SELECT tipo, COUNT(*) n FROM eventos GROUP BY tipo")},
                "entregas": almacen.consultar("SELECT suscriptor, estado, COUNT(*) n FROM entregas GROUP BY suscriptor, estado"),
                "replicacion": almacen.consultar("SELECT estado, COUNT(*) n FROM replicacion GROUP BY estado"),
                "bus_par_url": config.bus_par_url or None}

    return app
