"""Modelos de lectura (CQRS): `rm_solicitudes` y `rm_revisiones` se derivan SOLO del estado del agregado,
por lo que se pueden borrar y reconstruir desde la tabla `eventos` en cualquier momento."""
from __future__ import annotations

import json
import sqlite3

from neolend_common.cripto import json_canonico

from . import dominio as d
from .db import TABLAS_PROYECCION


def _json(obj) -> str:
    return json_canonico(obj).decode("utf-8")


def proyectar(con: sqlite3.Connection, estado: d.Solicitud) -> None:
    evaluacion = estado.evaluacion or {}
    con.execute(
        "INSERT OR REPLACE INTO rm_solicitudes (solicitud_id, documento_numero, nombre_completo, monto_usd, plazo_meses, estado,"
        " decision, tipo_decision, motivos, puntaje, banda, tasa_mensual, cuota_mensual, credito_id, recibida_en, decidida_en,"
        " segundos_hasta_decision, version, comercio_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (estado.solicitud_id, estado.documento_numero, estado.nombre_completo, estado.monto_usd, estado.plazo_meses,
         estado.estado, estado.decision, estado.tipo_decision, _json(list(estado.motivos)), evaluacion.get("puntaje"),
         evaluacion.get("banda"), estado.tasa_mensual, estado.cuota_mensual, estado.credito_id, estado.recibida_en,
         estado.decidida_en, estado.segundos_hasta_decision, estado.version, estado.comercio_id))
    if estado.revision is not None:
        r = estado.revision
        con.execute(
            "INSERT OR REPLACE INTO rm_revisiones (solicitud_id, estado, prioridad, motivos, evidencia, analista_id, creada_en,"
            " resuelta_en, vence_sla_en) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (estado.solicitud_id, r.get("estado"), r.get("prioridad"), _json(r.get("motivos") or []),
             _json(d.paquete_evidencia(estado)), r.get("analista_id"), r.get("creada_en"), r.get("resuelta_en"),
             r.get("vence_sla_en")))


def limpiar(con: sqlite3.Connection) -> None:
    for tabla in TABLAS_PROYECCION:
        con.execute(f"DELETE FROM {tabla}")  # noqa: S608 - nombres fijos


def respuesta_solicitud(fila: sqlite3.Row) -> dict:
    """Fila de rm_solicitudes → esquema `solicitudes.estado.respuesta` (con campos extra permitidos)."""
    return {
        "solicitud_id": fila["solicitud_id"],
        "estado": fila["estado"],
        "documento_numero": fila["documento_numero"],
        "nombre_completo": fila["nombre_completo"],
        "monto_usd": round(fila["monto_usd"], 2),
        "plazo_meses": fila["plazo_meses"],
        "decision": fila["decision"],
        "tipo_decision": fila["tipo_decision"],
        "motivos": json.loads(fila["motivos"] or "[]"),
        "puntaje": fila["puntaje"],
        "banda": fila["banda"],
        "tasa_mensual": fila["tasa_mensual"],
        "cuota_mensual": round(fila["cuota_mensual"], 2) if fila["cuota_mensual"] is not None else None,
        "credito_id": fila["credito_id"],
        "comercio_id": fila["comercio_id"],
        "recibida_en": fila["recibida_en"],
        "decidida_en": fila["decidida_en"],
        "segundos_hasta_decision": fila["segundos_hasta_decision"],
        "version": fila["version"],
    }
