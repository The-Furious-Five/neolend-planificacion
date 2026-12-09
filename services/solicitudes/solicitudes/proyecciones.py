"""Modelos de lectura (CQRS): `rm_solicitudes` y `rm_revisiones` se derivan SOLO del estado del agregado,
por lo que se pueden borrar y reconstruir desde la tabla `eventos` en cualquier momento.

La proyección es MONÓTONA: una versión vieja del agregado nunca sobrescribe una más nueva (las escrituras pueden
llegar desordenadas porque se proyecta después de publicar el outbox)."""
from __future__ import annotations

import json
import sqlite3

from neolend_common.cripto import json_canonico

from . import dominio as d
from .db import TABLAS_PROYECCION


def _json(obj) -> str:
    return json_canonico(obj).decode("utf-8")


def _redondear(valor: float | None) -> float | None:
    return round(valor, 2) if valor is not None else None


def vista_solicitud(estado: d.Solicitud) -> dict:
    """Estado del agregado → esquema `solicitudes.estado.respuesta` (con campos extra permitidos). Pura."""
    evaluacion = estado.evaluacion or {}
    return {
        "solicitud_id": estado.solicitud_id,
        "estado": estado.estado,
        "documento_numero": estado.documento_numero,
        "nombre_completo": estado.nombre_completo,
        "monto_usd": _redondear(estado.monto_usd),
        "plazo_meses": estado.plazo_meses,
        "decision": estado.decision,
        "tipo_decision": estado.tipo_decision,
        "motivos": list(estado.motivos),
        "puntaje": evaluacion.get("puntaje"),
        "banda": evaluacion.get("banda"),
        "tasa_mensual": estado.tasa_mensual,
        "cuota_mensual": _redondear(estado.cuota_mensual),
        "credito_id": estado.credito_id,
        "comercio_id": estado.comercio_id,
        "recibida_en": estado.recibida_en,
        "decidida_en": estado.decidida_en,
        "segundos_hasta_decision": estado.segundos_hasta_decision,
        "version": estado.version,
    }


_COLUMNAS_SOLICITUD = ["solicitud_id", "documento_numero", "nombre_completo", "monto_usd", "plazo_meses", "estado", "decision",
                       "tipo_decision", "motivos", "puntaje", "banda", "tasa_mensual", "cuota_mensual", "credito_id", "recibida_en",
                       "decidida_en", "segundos_hasta_decision", "version", "comercio_id"]
_COLUMNAS_REVISION = ["solicitud_id", "estado", "prioridad", "motivos", "evidencia", "analista_id", "creada_en", "resuelta_en",
                      "vence_sla_en", "version"]


def _upsert_monotono(tabla: str, columnas: list[str]) -> str:
    asignaciones = ", ".join(f"{c} = excluded.{c}" for c in columnas if c != "solicitud_id")
    return (f"INSERT INTO {tabla} ({', '.join(columnas)}) VALUES ({', '.join('?' * len(columnas))}) "
            f"ON CONFLICT(solicitud_id) DO UPDATE SET {asignaciones} WHERE excluded.version >= COALESCE({tabla}.version, 0)")


_SQL_SOLICITUD = _upsert_monotono("rm_solicitudes", _COLUMNAS_SOLICITUD)
_SQL_REVISION = _upsert_monotono("rm_revisiones", _COLUMNAS_REVISION)


def proyectar(con: sqlite3.Connection, estado: d.Solicitud) -> None:
    vista = vista_solicitud(estado)
    fila = {**vista, "motivos": _json(vista["motivos"])}
    con.execute(_SQL_SOLICITUD, [fila[c] for c in _COLUMNAS_SOLICITUD])
    if estado.revision is not None:
        r = estado.revision
        con.execute(_SQL_REVISION, (estado.solicitud_id, r.get("estado"), r.get("prioridad"), _json(r.get("motivos") or []),
                                    _json(d.paquete_evidencia(estado)), r.get("analista_id"), r.get("creada_en"),
                                    r.get("resuelta_en"), r.get("vence_sla_en"), estado.version))


def limpiar(con: sqlite3.Connection) -> None:
    for tabla in TABLAS_PROYECCION:
        con.execute(f"DELETE FROM {tabla}")  # noqa: S608 - nombres fijos


def respuesta_solicitud(fila: sqlite3.Row) -> dict:
    """Fila de rm_solicitudes → el mismo diccionario que `vista_solicitud`."""
    return {
        "solicitud_id": fila["solicitud_id"],
        "estado": fila["estado"],
        "documento_numero": fila["documento_numero"],
        "nombre_completo": fila["nombre_completo"],
        "monto_usd": _redondear(fila["monto_usd"]),
        "plazo_meses": fila["plazo_meses"],
        "decision": fila["decision"],
        "tipo_decision": fila["tipo_decision"],
        "motivos": json.loads(fila["motivos"] or "[]"),
        "puntaje": fila["puntaje"],
        "banda": fila["banda"],
        "tasa_mensual": fila["tasa_mensual"],
        "cuota_mensual": _redondear(fila["cuota_mensual"]),
        "credito_id": fila["credito_id"],
        "comercio_id": fila["comercio_id"],
        "recibida_en": fila["recibida_en"],
        "decidida_en": fila["decidida_en"],
        "segundos_hasta_decision": fila["segundos_hasta_decision"],
        "version": fila["version"],
    }
