"""Lado de LECTURA (CQRS): consultas sobre los modelos de lectura `rm_*`. Nunca lee la tabla `eventos`,
salvo el historial de un agregado (`/v1/solicitudes/{id}/eventos`), que es la vista del event store."""
from __future__ import annotations

import json
import sqlite3

from neolend_common.tiempo import ahora_iso

from . import dominio as d
from .db import BaseDatos
from .proyecciones import respuesta_solicitud

_SQL_REVISIONES = (
    "SELECT r.*, s.documento_numero, s.nombre_completo, s.monto_usd, s.plazo_meses, s.puntaje, s.banda, s.estado AS estado_solicitud "
    "FROM rm_revisiones r JOIN rm_solicitudes s ON s.solicitud_id = r.solicitud_id")


def _revision(fila: sqlite3.Row, ahora: str) -> dict:
    vence = fila["vence_sla_en"]
    return {
        "solicitud_id": fila["solicitud_id"],
        "estado": fila["estado"],
        "prioridad": fila["prioridad"],
        "motivos": json.loads(fila["motivos"] or "[]"),
        "analista_id": fila["analista_id"],
        "creada_en": fila["creada_en"],
        "resuelta_en": fila["resuelta_en"],
        "vence_sla_en": vence,
        "sla_vencido": bool(fila["estado"] == d.REVISION_PENDIENTE and vence and vence < ahora),
        "documento_numero": fila["documento_numero"],
        "nombre_completo": fila["nombre_completo"],
        "monto_usd": fila["monto_usd"],
        "plazo_meses": fila["plazo_meses"],
        "puntaje": fila["puntaje"],
        "banda": fila["banda"],
        "estado_solicitud": fila["estado_solicitud"],
    }


class Consultas:
    def __init__(self, db: BaseDatos):
        self.db = db

    # ------------------------------------------------------------------------------- solicitudes
    def solicitud(self, solicitud_id: str) -> dict | None:
        fila = self.db.consultar_uno("SELECT * FROM rm_solicitudes WHERE solicitud_id = ?", (solicitud_id,))
        return respuesta_solicitud(fila) if fila else None

    def solicitudes(self, estado: str | None = None, documento: str | None = None, limite: int = 100) -> list[dict]:
        condiciones, params = [], []
        if estado:
            condiciones.append("estado = ?")
            params.append(estado)
        if documento:
            condiciones.append("documento_numero = ?")
            params.append(documento)
        where = f" WHERE {' AND '.join(condiciones)}" if condiciones else ""
        filas = self.db.consultar(f"SELECT * FROM rm_solicitudes{where} ORDER BY recibida_en DESC LIMIT ?", (*params, limite))
        return [respuesta_solicitud(f) for f in filas]

    # -------------------------------------------------------------------------------- revisiones
    def revisiones(self, estado: str | None = None) -> list[dict]:
        ahora = ahora_iso()
        if estado:
            filas = self.db.consultar(f"{_SQL_REVISIONES} WHERE r.estado = ? ORDER BY r.prioridad DESC, r.creada_en", (estado,))
        else:
            filas = self.db.consultar(f"{_SQL_REVISIONES} ORDER BY r.prioridad DESC, r.creada_en")
        return [_revision(f, ahora) for f in filas]

    def revision(self, solicitud_id: str) -> dict | None:
        fila = self.db.consultar_uno(f"{_SQL_REVISIONES} WHERE r.solicitud_id = ?", (solicitud_id,))
        if fila is None:
            return None
        evidencia = json.loads(fila["evidencia"] or "{}")
        return {**_revision(fila, ahora_iso()), "evidencia": evidencia,
                "explicacion_shap": ((evidencia.get("evaluacion") or {}).get("explicacion_shap") or [])}

    def metricas_revisiones(self) -> dict:
        """A6: pendientes, vencidas (SLA de 4 h) y tiempo medio de resolución."""
        ahora = ahora_iso()
        filas = self.db.consultar("SELECT estado, analista_id, creada_en, resuelta_en, vence_sla_en FROM rm_revisiones")
        pendientes = [f for f in filas if f["estado"] == d.REVISION_PENDIENTE]
        resueltas = [f for f in filas if f["estado"] == d.REVISION_RESUELTA and f["resuelta_en"]]
        tiempos = [d.segundos_entre(f["creada_en"], f["resuelta_en"]) for f in resueltas]
        por_analista: dict[str, int] = {}
        for f in pendientes:
            por_analista[f["analista_id"] or "SIN_ASIGNAR"] = por_analista.get(f["analista_id"] or "SIN_ASIGNAR", 0) + 1
        return {
            "pendientes": len(pendientes),
            "vencidas": sum(1 for f in pendientes if f["vence_sla_en"] and f["vence_sla_en"] < ahora),
            "resueltas": len(resueltas),
            "tiempo_medio_segundos": round(sum(tiempos) / len(tiempos), 3) if tiempos else None,
            "pendientes_por_analista": por_analista,
        }

    # ---------------------------------------------------------------------------------- métricas
    def metricas(self) -> dict:
        por_estado = {f["estado"]: f["n"] for f in self.db.consultar("SELECT estado, COUNT(*) AS n FROM rm_solicitudes GROUP BY estado")}
        tiempos = [f[0] for f in self.db.consultar(
            "SELECT segundos_hasta_decision FROM rm_solicitudes WHERE segundos_hasta_decision IS NOT NULL")]
        automaticas = self.db.consultar_uno(
            "SELECT COUNT(*) FROM rm_solicitudes WHERE decision = 'APROBADA' AND tipo_decision = 'AUTOMATICA'")[0]
        return {
            "total": sum(por_estado.values()),
            "por_estado": por_estado,
            "p95_segundos_decision": d.percentil(tiempos, 95),
            "p50_segundos_decision": d.percentil(tiempos, 50),
            "porcentaje_decisiones_bajo_90s": round(100 * sum(1 for t in tiempos if t < 90) / len(tiempos), 2) if tiempos else None,
            "aprobadas_automaticas": automaticas,
        }

    # ------------------------------------------------------------------------------------- sagas
    def sagas(self, estado: str | None = None) -> list[dict]:
        if estado:
            filas = self.db.consultar("SELECT * FROM sagas WHERE estado = ? ORDER BY iniciada_en DESC", (estado,))
        else:
            filas = self.db.consultar("SELECT * FROM sagas ORDER BY iniciada_en DESC")
        return [dict(f) for f in filas]
