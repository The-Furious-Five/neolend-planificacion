"""Event store append-only del agregado `Solicitud` (SPEC §1, ADR de Event Sourcing).

- `agregar_eventos(con, agregado_id, version_esperada, eventos, ...)`: concurrencia optimista + cadena de hashes.
  Se llama DENTRO de `BaseDatos.transaccion()`, junto con el outbox y las proyecciones (unidad de trabajo).
- `cargar(agregado_id)`: estado = último snapshot (A1) + eventos posteriores.
- `verificar()`: recalcula la cadena de hashes de todos los agregados."""
from __future__ import annotations

import json
import logging
import sqlite3
import uuid
from itertools import groupby
from typing import Iterator, Sequence

from neolend_common.cripto import json_canonico
from neolend_common.tiempo import ahora_iso

from . import dominio as d
from .db import BaseDatos

log = logging.getLogger("neolend.solicitudes.event_store")

AGREGADO_TIPO = "Solicitud"


class ConflictoConcurrencia(Exception):
    """Otro proceso agregó eventos al agregado (la versión esperada ya no es la actual). El API responde 409."""


def _fila_a_dict(fila: sqlite3.Row) -> dict:
    return {"secuencia": fila["secuencia"], "agregado_id": fila["agregado_id"], "version": fila["version"],
            "evento_id": fila["evento_id"], "tipo": fila["tipo"], "datos": json.loads(fila["datos"]),
            "metadatos": json.loads(fila["metadatos"]), "hash_anterior": fila["hash_anterior"], "hash": fila["hash"],
            "ocurrido_en": fila["ocurrido_en"]}


def a_evento_dominio(fila: dict) -> d.EventoDominio:
    return d.EventoDominio(tipo=fila["tipo"], datos=fila["datos"], version=fila["version"], ocurrido_en=fila["ocurrido_en"])


class EventStore:
    def __init__(self, db: BaseDatos, cada_snapshot: int = 5):
        self.db = db
        self.cada_snapshot = cada_snapshot

    # ---------------------------------------------------------------------------------- escritura
    @staticmethod
    def _ultimo(con: sqlite3.Connection, agregado_id: str) -> tuple[int, str]:
        fila = con.execute("SELECT version, hash FROM eventos WHERE agregado_id = ? ORDER BY version DESC LIMIT 1",
                           (agregado_id,)).fetchone()
        return (fila["version"], fila["hash"]) if fila else (0, d.HASH_INICIAL)

    def agregar_eventos(self, con: sqlite3.Connection, agregado_id: str, version_esperada: int,
                        eventos: Sequence[d.EventoDominio], metadatos: dict,
                        estado_resultante: d.Solicitud | None = None) -> list[dict]:
        """Agrega los eventos con `version = version_esperada + 1, + 2, ...` encadenando hashes.
        Lanza `ConflictoConcurrencia` si la versión actual no es la esperada (o choca el UNIQUE)."""
        version_actual, hash_anterior = self._ultimo(con, agregado_id)
        if version_actual != version_esperada:
            raise ConflictoConcurrencia(f"{agregado_id}: versión esperada {version_esperada}, actual {version_actual}")
        filas = []
        for i, evento in enumerate(eventos, start=1):
            if evento.version != version_esperada + i:
                raise ValueError(f"versión no consecutiva: {evento.version} (se esperaba {version_esperada + i})")
            h = d.calcular_hash(hash_anterior, evento.tipo, evento.datos, evento.version)
            fila = {"agregado_id": agregado_id, "version": evento.version, "evento_id": str(uuid.uuid4()),
                    "tipo": evento.tipo, "datos": evento.datos, "metadatos": metadatos, "hash_anterior": hash_anterior,
                    "hash": h, "ocurrido_en": evento.ocurrido_en}
            try:
                con.execute(
                    "INSERT INTO eventos (agregado_id, agregado_tipo, version, evento_id, tipo, datos, metadatos, hash_anterior,"
                    " hash, ocurrido_en) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (agregado_id, AGREGADO_TIPO, evento.version, fila["evento_id"], evento.tipo,
                     json_canonico(evento.datos).decode("utf-8"), json_canonico(metadatos).decode("utf-8"),
                     hash_anterior, h, evento.ocurrido_en))
            except sqlite3.IntegrityError as e:
                raise ConflictoConcurrencia(f"{agregado_id} v{evento.version}: {e}") from e
            filas.append(fila)
            hash_anterior = h
        if estado_resultante is not None and eventos:
            self._quizas_snapshot(con, agregado_id, version_esperada, eventos[-1].version, estado_resultante)
        return filas

    def _quizas_snapshot(self, con: sqlite3.Connection, agregado_id: str, version_previa: int, version_nueva: int,
                         estado: d.Solicitud) -> None:
        """A1: un snapshot cada `cada_snapshot` eventos (cuando la versión cruza un múltiplo)."""
        if self.cada_snapshot <= 0 or version_nueva // self.cada_snapshot == version_previa // self.cada_snapshot:
            return
        con.execute("INSERT OR REPLACE INTO snapshots (agregado_id, version, esquema, estado, creado_en) VALUES (?, ?, ?, ?, ?)",
                    (agregado_id, estado.version, d.ESQUEMA_SNAPSHOT, json_canonico(estado.a_dict()).decode("utf-8"), ahora_iso()))

    # ------------------------------------------------------------------------------------ lectura
    def eventos_de(self, agregado_id: str, desde_version: int = 0) -> list[dict]:
        filas = self.db.consultar("SELECT * FROM eventos WHERE agregado_id = ? AND version > ? ORDER BY version",
                                  (agregado_id, desde_version))
        return [_fila_a_dict(f) for f in filas]

    def _ultimo_snapshot(self, agregado_id: str) -> d.Solicitud | None:
        fila = self.db.consultar_uno("SELECT estado FROM snapshots WHERE agregado_id = ? AND esquema = ? "
                                     "ORDER BY version DESC LIMIT 1", (agregado_id, d.ESQUEMA_SNAPSHOT))
        return d.Solicitud.desde_dict(json.loads(fila["estado"])) if fila else None

    def cargar(self, agregado_id: str, usar_snapshot: bool = True) -> d.Solicitud | None:
        """Estado actual del agregado (None si no existe). Con snapshot solo aplica los eventos posteriores."""
        with self.db.lectura():  # snapshot + eventos consistentes frente a escrituras concurrentes
            base = self._ultimo_snapshot(agregado_id) if usar_snapshot else None
            eventos = self.eventos_de(agregado_id, desde_version=base.version if base else 0)
        if base is None and not eventos:
            return None
        return d.reconstruir((a_evento_dominio(e) for e in eventos), desde=base)

    def todos_por_agregado(self) -> Iterator[tuple[str, list[dict]]]:
        """Todos los eventos agrupados por agregado y en orden de versión (para reconstruir y verificar)."""
        filas = [_fila_a_dict(f) for f in self.db.consultar("SELECT * FROM eventos ORDER BY agregado_id, version")]
        for agregado_id, grupo in groupby(filas, key=lambda f: f["agregado_id"]):
            yield agregado_id, list(grupo)

    def contar_eventos(self, con: sqlite3.Connection | None = None, tipo: str | None = None) -> int:
        sql, params = ("SELECT COUNT(*) FROM eventos WHERE tipo = ?", (tipo,)) if tipo else ("SELECT COUNT(*) FROM eventos", ())
        if con is not None:
            return con.execute(sql, params).fetchone()[0]
        return self.db.consultar_uno(sql, params)[0]

    def verificar(self) -> dict:
        """Recalcula la cadena de hashes de cada agregado: `{"valida", "eventos", "agregados", "errores"}`."""
        total, agregados, errores = 0, 0, []
        for agregado_id, eventos in self.todos_por_agregado():
            agregados += 1
            total += len(eventos)
            errores += [{"agregado_id": agregado_id, **e} for e in d.errores_cadena(eventos)]
        return {"valida": not errores, "eventos": total, "agregados": agregados, "errores": errores}
