"""Traducción del estado del agregado a los eventos de INTEGRACIÓN del contrato (contracts/eventos).
Funciones puras: el outbox valida cada sobre con `validar_evento` antes de guardarlo."""
from __future__ import annotations

from neolend_common.eventos import nuevo_evento

from . import dominio as d

FUENTE = "solicitudes"
CAMPOS_SOLICITANTE = ("documento_numero", "nombre_completo", "telefono", "email", "segmento")


def sobre(tipo: str, datos: dict, estado: d.Solicitud, region: str) -> dict:
    return nuevo_evento(tipo, FUENTE, datos, correlacion_id=estado.solicitud_id, agregado_id=estado.solicitud_id, region=region)


def solicitante_completo(estado: d.Solicitud) -> bool:
    return all(estado.solicitante.get(c) for c in CAMPOS_SOLICITANTE)


def _solicitante(estado: d.Solicitud) -> dict:
    return {c: estado.solicitante[c] for c in CAMPOS_SOLICITANTE}


def solicitud_recibida(estado: d.Solicitud, region: str) -> list[dict]:
    """El contrato exige un documento identificado: con documento ilegible no se publica (ver docs/estado/JHON.md)."""
    if not solicitante_completo(estado):
        return []
    datos = {"solicitud_id": estado.solicitud_id, "solicitante": _solicitante(estado), "monto_usd": round(estado.monto_usd, 2),
             "plazo_meses": estado.plazo_meses, "canal_desembolso": estado.canal_desembolso,
             "comercio_id": estado.comercio_id, "recibida_en": estado.recibida_en}
    return [sobre("SolicitudRecibida", datos, estado, region)]


def decision_tomada(estado: d.Solicitud, region: str) -> dict:
    fraude, evaluacion = estado.fraude or {}, estado.evaluacion or {}
    datos = {
        "solicitud_id": estado.solicitud_id,
        "decision": estado.decision,
        "tipo": estado.tipo_decision,
        "motivos": list(estado.motivos),
        "evaluacion_id": evaluacion.get("evaluacion_id"),
        "verificacion_id": fraude.get("verificacion_id"),
        "puntaje": evaluacion.get("puntaje"),
        "banda": evaluacion.get("banda"),
        "monto_usd": round(estado.monto_usd, 2),
        "plazo_meses": estado.plazo_meses,
        "tasa_mensual": estado.tasa_mensual if estado.decision == d.APROBADA else None,
        "analista_id": estado.analista_id if estado.tipo_decision == d.MANUAL else None,
        "politica_version": d.POLITICA_VERSION,
        "decidida_en": estado.decidida_en,
        "segundos_desde_recepcion": d.segundos_entre(estado.recibida_en, estado.decidida_en),
    }
    return sobre("DecisionCreditoTomada", datos, estado, region)


def credito_aprobado(estado: d.Solicitud, region: str) -> dict:
    evaluacion = estado.evaluacion or {}
    datos = {
        "credito_id": estado.credito_id,
        "solicitud_id": estado.solicitud_id,
        "solicitante": _solicitante(estado),
        "monto_usd": round(estado.monto_usd, 2),
        "plazo_meses": estado.plazo_meses,
        "tasa_mensual": estado.tasa_mensual,
        "cuota_mensual": estado.cuota_mensual,
        "banda": evaluacion.get("banda"),
        "puntaje": evaluacion.get("puntaje"),
        "probabilidad_incumplimiento": evaluacion.get("probabilidad_incumplimiento"),
        "canal_desembolso": estado.canal_desembolso,
        "tipo_aprobacion": estado.tipo_decision,
        "aprobado_en": estado.decidida_en,
    }
    return sobre("CreditoAprobado", datos, estado, region)


def por_decision(estado: d.Solicitud, region: str) -> list[dict]:
    """DecisionCreditoTomada en cada decisión (incluida EN_REVISION) + CreditoAprobado al aprobar (SPEC §1)."""
    sobres = [decision_tomada(estado, region)]
    if estado.decision == d.APROBADA:
        sobres.append(credito_aprobado(estado, region))
    return sobres
