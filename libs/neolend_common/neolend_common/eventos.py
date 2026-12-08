"""Sobre de eventos + validación contra contracts/eventos/*.schema.json"""
import os
import uuid

from .contratos import ContratoInvalido, cargar_json, validar_ruta
from .tiempo import ahora_iso

TIPOS_EVENTO = [
    "SolicitudRecibida", "FraudeEvaluado", "ScoreCalculado", "DecisionCreditoTomada", "CreditoAprobado",
    "DesembolsoRealizado", "DesembolsoFallido", "CronogramaGenerado", "PagoRegistrado", "CuotaVencida",
    "RecordatorioEnviado", "AcuerdoPagoCreado", "CreditoReestructurado", "ReporteBuroGenerado",
    "CursoCompletado", "BonificacionTasaAplicada", "ModeloActivado",
]

FUENTES = ["solicitudes", "scoring", "fraude", "desembolsos", "cobranza", "inversionistas", "educacion", "auditoria", "simulador", "pruebas"]


def nuevo_evento(tipo: str, fuente: str, datos: dict, correlacion_id: str,
                 agregado_id: str | None = None, version: int = 1, region: str | None = None) -> dict:
    """Crea el sobre estándar. NO valida (llama a validar_evento antes de publicar)."""
    return {
        "evento_id": str(uuid.uuid4()),
        "tipo": tipo,
        "version": version,
        "fuente": fuente,
        "ocurrido_en": ahora_iso(),
        "correlacion_id": correlacion_id,
        "agregado_id": agregado_id or correlacion_id,
        "region": region or os.environ.get("REGION", "region-a"),
        "datos": datos,
    }


def validar_evento(evento: dict) -> None:
    """Valida el sobre y el bloque 'datos' según su tipo. Lanza ContratoInvalido."""
    validar_ruta("eventos/sobre.schema.json", evento)
    tipo = evento["tipo"]
    if tipo not in TIPOS_EVENTO:
        raise ContratoInvalido(f"tipo de evento desconocido: {tipo}")
    validar_ruta(f"eventos/{tipo}.schema.json", evento["datos"])


def ejemplo(tipo: str) -> dict:
    """Evento de ejemplo válido (contracts/eventos/ejemplos/<tipo>.json). Útil en pruebas de consumidores."""
    return cargar_json(f"eventos/ejemplos/{tipo}.json")
