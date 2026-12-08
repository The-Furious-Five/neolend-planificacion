"""Reglas puras de desembolsos (sin I/O). Ver ../SPEC.md"""
from datetime import datetime

from neolend_common.tiempo import desde_iso

from .adaptadores import ErrorRiel

CANALES = ("BILLETERA", "BANCO", "CORRESPONSAL")
RESPALDOS = {"BILLETERA": ["CORRESPONSAL"], "BANCO": ["BILLETERA", "CORRESPONSAL"], "CORRESPONSAL": []}
PROVEEDOR_RESPALDO = {"BILLETERA": "BILLETERA_A", "CORRESPONSAL": "CORRESPONSAL_RED_1"}


def plan_canales(canal: str, proveedor: str, cuenta: str, documento: str) -> list[tuple[str, str, str, bool]]:
    """Lista ordenada de (canal, proveedor, cuenta, es_respaldo).
    El retiro en efectivo de respaldo se emite a nombre del documento (no depende de la cuenta que falló)."""
    if canal not in CANALES:
        raise ValueError(f"canal desconocido: {canal}")
    plan = [(canal, proveedor, cuenta, False)]
    for r in RESPALDOS[canal]:
        plan.append((r, PROVEEDOR_RESPALDO[r], documento if r == "CORRESPONSAL" else cuenta, True))
    return plan


def con_reintentos(llamada, esperas, dormir):
    """Hasta len(esperas) intentos; tras cada fallo espera esperas[i].
    Devuelve (resultado | None, intentos, ultimo_error)."""
    error = None
    for i, espera in enumerate(esperas, start=1):
        try:
            return llamada(), i, error
        except ErrorRiel as e:
            error = str(e)
            dormir(espera)
    return None, len(esperas), error


def enmascarar(cuenta: str) -> str:
    return "****" + cuenta[-4:]


def error_retiro(estado: str, vence_en: str | None, ahora: datetime) -> str | None:
    """Código de error 409 si el retiro no se puede confirmar; None si se puede."""
    if estado == "RETIRADO":
        return "RETIRO_YA_REALIZADO"
    if estado != "COMPLETADO":
        return "DESEMBOLSO_NO_COMPLETADO"
    if vence_en and desde_iso(vence_en) < ahora:
        return "CODIGO_VENCIDO"
    return None


def supera_limite(consumo_hoy: float, monto: float, limite: float | None) -> bool:
    return limite is not None and round(consumo_hoy + monto, 2) > limite


def necesita_conciliacion(actualizado_en: str, ahora: datetime, umbral_s: float) -> bool:
    return (ahora - desde_iso(actualizado_en)).total_seconds() >= umbral_s
