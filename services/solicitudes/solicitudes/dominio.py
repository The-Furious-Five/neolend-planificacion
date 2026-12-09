"""Lógica de dominio PURA del agregado `Solicitud` (sin I/O): Event Sourcing, política POL-2026-12 y precios.

- `aplicar(estado, evento) -> estado` y `reconstruir(eventos) -> estado` (SPEC §1).
- `decidir(monto, fraude, evaluacion)` con la política `POL-2026-12` (SPEC §2).
- `tasa_para(banda, cursos_completados)` y la cuota francesa (SPEC §2).
- Cadena de hashes del event store (SPEC §1) y reglas de la cola de revisión (A6).
"""
from __future__ import annotations

import copy
import hashlib
import math
from dataclasses import asdict, dataclass, field, fields, replace
from datetime import timedelta
from typing import Any, Iterable, Mapping, Sequence

from neolend_common.cripto import json_canonico
from neolend_common.finanzas import cuota_francesa
from neolend_common.tiempo import a_iso, desde_iso

POLITICA_VERSION = "POL-2026-12"
HASH_INICIAL = "0" * 64
ESQUEMA_SNAPSHOT = 1  # súbelo si cambia `Solicitud`: los snapshots viejos se ignoran

# --- Estados del agregado ------------------------------------------------------------------------
RECIBIDA = "RECIBIDA"
EN_EVALUACION = "EN_EVALUACION"
APROBADA = "APROBADA"
RECHAZADA = "RECHAZADA"
EN_REVISION = "EN_REVISION"
DESEMBOLSADA = "DESEMBOLSADA"
DESEMBOLSO_FALLIDO = "DESEMBOLSO_FALLIDO"
ESTADOS_FINALES = frozenset({APROBADA, RECHAZADA, DESEMBOLSADA, DESEMBOLSO_FALLIDO})
ESTADOS_EN_PROCESO = frozenset({RECIBIDA, EN_EVALUACION})  # "en curso" para el anti-duplicado (A2)

# --- Tipos de decisión y motivos (enum del contrato) ----------------------------------------------
AUTOMATICA = "AUTOMATICA"
MANUAL = "MANUAL"
APROBACION_AUTOMATICA = "APROBACION_AUTOMATICA"
FRAUDE_IDENTIDAD = "FRAUDE_IDENTIDAD"
FRAUDE_SOSPECHOSO = "FRAUDE_SOSPECHOSO"
FRAUDE_NO_DISPONIBLE = "FRAUDE_NO_DISPONIBLE"
SCORING_NO_DISPONIBLE = "SCORING_NO_DISPONIBLE"
MONTO_SUPERA_LIMITE_AUTOMATICO = "MONTO_SUPERA_LIMITE_AUTOMATICO"
PUNTAJE_INSUFICIENTE = "PUNTAJE_INSUFICIENTE"
ZONA_GRIS = "ZONA_GRIS"
DATOS_DEGRADADOS = "DATOS_DEGRADADOS"
DECISION_ANALISTA = "DECISION_ANALISTA"

# --- Parámetros de la política POL-2026-12 --------------------------------------------------------
LIMITE_AUTOMATICO_USD = 500.0
PUNTAJE_MINIMO_DATOS_DEGRADADOS = 680
TASAS_POR_BANDA = {"A": 0.020, "B": 0.030, "C": 0.040, "D": 0.050}
BONIFICACION_POR_CURSO = 0.001
CURSOS_BONIFICABLES_MAX = 3
TASA_MINIMA = 0.015
PUNTAJE_MAXIMO = 850

# --- Tipos de eventos de dominio (internos, tabla `eventos`) --------------------------------------
SOLICITUD_RECIBIDA = "SolicitudRecibida"
DOCUMENTO_PROCESADO = "DocumentoProcesado"
VERIFICACION_FRAUDE_REGISTRADA = "VerificacionFraudeRegistrada"
EVALUACION_REGISTRADA = "EvaluacionRegistrada"
SOLICITUD_APROBADA = "SolicitudAprobada"
SOLICITUD_RECHAZADA = "SolicitudRechazada"
SOLICITUD_ESCALADA_A_REVISION = "SolicitudEscaladaARevision"
REVISION_ASIGNADA = "RevisionAsignada"
DESEMBOLSO_CONFIRMADO = "DesembolsoConfirmado"
DESEMBOLSO_NO_REALIZADO = "DesembolsoNoRealizado"

REVISION_PENDIENTE = "PENDIENTE"
REVISION_RESUELTA = "RESUELTA"


class TransicionInvalida(Exception):
    """El evento no se puede aplicar en el estado actual del agregado (el API responde 409)."""


# =================================================================================================
# Estado y eventos
# =================================================================================================
@dataclass(frozen=True)
class EventoDominio:
    tipo: str
    datos: dict
    version: int
    ocurrido_en: str


@dataclass(frozen=True)
class Solicitud:
    """Estado del agregado. Solo cambia aplicando eventos (nunca se muta: `aplicar` devuelve uno nuevo)."""
    solicitud_id: str | None = None
    estado: str | None = None
    version: int = 0
    solicitante: dict = field(default_factory=dict)
    monto_usd: float | None = None
    plazo_meses: int | None = None
    canal_desembolso: dict | None = None
    comercio_id: str | None = None
    dispositivo_id: str | None = None
    documento_imagen: dict | None = None
    recibida_en: str | None = None
    documento_legible: bool | None = None
    fraude_registrado: bool = False
    fraude: dict | None = None
    evaluacion_registrada: bool = False
    evaluacion: dict | None = None
    decision: str | None = None
    tipo_decision: str | None = None
    motivos: list = field(default_factory=list)
    tasa_mensual: float | None = None
    cuota_mensual: float | None = None
    credito_id: str | None = None
    analista_id: str | None = None
    comentario: str | None = None
    decidida_en: str | None = None
    segundos_hasta_decision: float | None = None
    revision: dict | None = None
    desembolso: dict | None = None

    @property
    def documento_numero(self) -> str | None:
        return self.solicitante.get("documento_numero")

    @property
    def nombre_completo(self) -> str | None:
        return self.solicitante.get("nombre_completo")

    def a_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def desde_dict(cls, datos: Mapping[str, Any]) -> "Solicitud":
        nombres = {f.name for f in fields(cls)}
        return cls(**{k: copy.deepcopy(v) for k, v in datos.items() if k in nombres})


@dataclass(frozen=True)
class Decision:
    decision: str
    motivos: list
    tipo: str = AUTOMATICA


# =================================================================================================
# Aplicar / reconstruir
# =================================================================================================
def _exigir_estado(estado: Solicitud, permitidos: Iterable[str | None], tipo_evento: str) -> None:
    if estado.estado not in set(permitidos):
        raise TransicionInvalida(f"{tipo_evento} no se puede aplicar en estado {estado.estado}")


def _aplicar_decision(estado: Solicitud, datos: dict, tipo_evento: str, nuevo_estado: str, ocurrido_en: str) -> Solicitud:
    tipo = datos.get("tipo")
    if tipo == AUTOMATICA:
        _exigir_estado(estado, {EN_EVALUACION}, f"{tipo_evento} AUTOMATICA")
    elif tipo == MANUAL:
        _exigir_estado(estado, {EN_REVISION}, f"{tipo_evento} MANUAL")
    else:
        raise TransicionInvalida(f"tipo de decisión desconocido: {tipo}")
    cambios: dict[str, Any] = {
        "estado": nuevo_estado,
        "decision": nuevo_estado,
        "tipo_decision": tipo,
        "motivos": list(datos.get("motivos", [])),
        "analista_id": datos.get("analista_id"),
        "comentario": datos.get("comentario"),
        "decidida_en": ocurrido_en,
    }
    if nuevo_estado == APROBADA:
        cambios.update(tasa_mensual=datos.get("tasa_mensual"), cuota_mensual=datos.get("cuota_mensual"),
                       credito_id=datos.get("credito_id"))
    if tipo == AUTOMATICA:
        cambios["segundos_hasta_decision"] = datos.get("segundos_desde_recepcion")
    if tipo == MANUAL and estado.revision is not None:
        cambios["revision"] = {**estado.revision, "estado": REVISION_RESUELTA, "resuelta_en": ocurrido_en,
                               "analista_id": datos.get("analista_id") or estado.revision.get("analista_id")}
    return replace(estado, **cambios)


def aplicar(estado: Solicitud | None, evento: EventoDominio) -> Solicitud:
    """Aplica un evento al estado y devuelve el estado NUEVO. Lanza `TransicionInvalida`."""
    estado = estado or Solicitud()
    datos = copy.deepcopy(evento.datos)
    tipo = evento.tipo

    if tipo == SOLICITUD_RECIBIDA:
        _exigir_estado(estado, {None}, tipo)
        nuevo = replace(
            estado, solicitud_id=datos["solicitud_id"], estado=RECIBIDA, solicitante=datos.get("solicitante") or {},
            monto_usd=datos["monto_usd"], plazo_meses=datos["plazo_meses"], canal_desembolso=datos.get("canal_desembolso"),
            comercio_id=datos.get("comercio_id"), dispositivo_id=datos.get("dispositivo_id"),
            documento_imagen=datos.get("documento_imagen"), recibida_en=datos.get("recibida_en") or evento.ocurrido_en)
    elif tipo == DOCUMENTO_PROCESADO:
        _exigir_estado(estado, {RECIBIDA}, tipo)
        solicitante = {**estado.solicitante, "documento_numero": datos.get("documento_numero"),
                       "nombre_completo": datos.get("nombre_completo")}
        nuevo = replace(estado, estado=EN_EVALUACION, solicitante=solicitante, documento_legible=bool(datos.get("legible")))
    elif tipo == VERIFICACION_FRAUDE_REGISTRADA:
        _exigir_estado(estado, {EN_EVALUACION}, tipo)
        if estado.fraude_registrado:
            raise TransicionInvalida("la verificación de fraude ya está registrada")
        nuevo = replace(estado, fraude_registrado=True, fraude=datos if datos.get("resultado") is not None else None)
    elif tipo == EVALUACION_REGISTRADA:
        _exigir_estado(estado, {EN_EVALUACION, EN_REVISION}, tipo)
        if evaluacion_disponible(estado.evaluacion):
            raise TransicionInvalida("la evaluación ya está registrada")
        nuevo = replace(estado, evaluacion_registrada=True, evaluacion=datos if evaluacion_disponible(datos) else None)
    elif tipo == SOLICITUD_APROBADA:
        nuevo = _aplicar_decision(estado, datos, tipo, APROBADA, evento.ocurrido_en)
    elif tipo == SOLICITUD_RECHAZADA:
        nuevo = _aplicar_decision(estado, datos, tipo, RECHAZADA, evento.ocurrido_en)
    elif tipo == SOLICITUD_ESCALADA_A_REVISION:
        _exigir_estado(estado, {EN_EVALUACION}, tipo)
        revision = {"estado": REVISION_PENDIENTE, "prioridad": datos.get("prioridad"), "motivos": list(datos.get("motivos", [])),
                    "analista_id": None, "creada_en": evento.ocurrido_en, "resuelta_en": None,
                    "vence_sla_en": datos.get("vence_sla_en")}
        nuevo = replace(estado, estado=EN_REVISION, decision=EN_REVISION, tipo_decision=AUTOMATICA,
                        motivos=list(datos.get("motivos", [])), decidida_en=evento.ocurrido_en,
                        segundos_hasta_decision=datos.get("segundos_desde_recepcion"), revision=revision)
    elif tipo == REVISION_ASIGNADA:
        _exigir_estado(estado, {EN_REVISION}, tipo)
        nuevo = replace(estado, revision={**(estado.revision or {}), "analista_id": datos["analista_id"]})
    elif tipo == DESEMBOLSO_CONFIRMADO:
        _exigir_estado(estado, {APROBADA, DESEMBOLSO_FALLIDO}, tipo)
        nuevo = replace(estado, estado=DESEMBOLSADA, desembolso={**datos, "estado": "REALIZADO"})
    elif tipo == DESEMBOLSO_NO_REALIZADO:
        _exigir_estado(estado, {APROBADA}, tipo)
        nuevo = replace(estado, estado=DESEMBOLSO_FALLIDO, desembolso={**datos, "estado": "FALLIDO"})
    else:
        raise TransicionInvalida(f"evento de dominio desconocido: {tipo}")
    return replace(nuevo, version=evento.version)


def reconstruir(eventos: Iterable[EventoDominio], desde: Solicitud | None = None) -> Solicitud:
    """Estado = fold de `aplicar` sobre los eventos en orden de `version` (opcionalmente desde un snapshot)."""
    estado = desde or Solicitud()
    for evento in sorted(eventos, key=lambda e: e.version):
        estado = aplicar(estado, evento)
    return estado


def preparar_eventos(estado: Solicitud, nuevos: Sequence[tuple[str, dict]], ocurrido_en: str) -> tuple[list[EventoDominio], Solicitud]:
    """Numera los eventos nuevos (version_actual + 1, + 2, ...) y los aplica para validar las transiciones
    ANTES de guardarlos. Devuelve (eventos, estado_resultante)."""
    eventos: list[EventoDominio] = []
    for i, (tipo, datos) in enumerate(nuevos, start=1):
        evento = EventoDominio(tipo=tipo, datos=copy.deepcopy(datos), version=estado.version + i, ocurrido_en=ocurrido_en)
        eventos.append(evento)
    return eventos, reconstruir(eventos, desde=estado)


# =================================================================================================
# Política de decisión POL-2026-12 y precio
# =================================================================================================
def fraude_disponible(fraude: Mapping | None) -> bool:
    return fraude is not None and fraude.get("resultado") is not None


def evaluacion_disponible(evaluacion: Mapping | None) -> bool:
    return evaluacion is not None and evaluacion.get("banda") is not None and evaluacion.get("puntaje") is not None


def decidir(monto: float, fraude: Mapping | None, evaluacion: Mapping | None) -> Decision:
    """Política POL-2026-12 en el orden EXACTO de la SPEC §2."""
    if fraude_disponible(fraude) and fraude["resultado"] == "FRAUDE":
        return Decision(RECHAZADA, [FRAUDE_IDENTIDAD])

    motivos: list[str] = []
    if monto > LIMITE_AUTOMATICO_USD:
        motivos.append(MONTO_SUPERA_LIMITE_AUTOMATICO)
    if not fraude_disponible(fraude):
        motivos.append(FRAUDE_NO_DISPONIBLE)
    elif fraude["resultado"] == "SOSPECHOSO":
        motivos.append(FRAUDE_SOSPECHOSO)
    if not evaluacion_disponible(evaluacion):
        motivos.append(SCORING_NO_DISPONIBLE)
    else:
        if evaluacion["banda"] == "D":
            if not motivos:
                return Decision(RECHAZADA, [PUNTAJE_INSUFICIENTE])
            motivos.append(PUNTAJE_INSUFICIENTE)
        if evaluacion["banda"] == "C":
            motivos.append(ZONA_GRIS)
        if evaluacion.get("datos_degradados") and evaluacion["puntaje"] < PUNTAJE_MINIMO_DATOS_DEGRADADOS:
            motivos.append(DATOS_DEGRADADOS)

    if motivos:
        return Decision(EN_REVISION, motivos)
    return Decision(APROBADA, [APROBACION_AUTOMATICA])


def decidir_documento_ilegible(monto: float) -> Decision:
    """SPEC §3.2: documento ilegible → revisión con motivo FRAUDE_SOSPECHOSO (más el límite de monto si aplica)."""
    motivos = [MONTO_SUPERA_LIMITE_AUTOMATICO] if monto > LIMITE_AUTOMATICO_USD else []
    return Decision(EN_REVISION, motivos + [FRAUDE_SOSPECHOSO])


def tasa_para(banda: str, cursos_completados: int = 0) -> float:
    """Tasa mensual por banda menos 0,001 por curso (máximo 3 cursos), nunca menor que 0,015."""
    if banda not in TASAS_POR_BANDA:
        raise ValueError(f"banda desconocida: {banda}")
    cursos = max(0, min(int(cursos_completados or 0), CURSOS_BONIFICABLES_MAX))
    return round(max(TASAS_POR_BANDA[banda] - BONIFICACION_POR_CURSO * cursos, TASA_MINIMA), 4)


def cuota_para(monto: float, tasa_mensual: float, plazo_meses: int) -> float:
    return cuota_francesa(monto, tasa_mensual, plazo_meses)


# =================================================================================================
# Cadena de hashes del event store
# =================================================================================================
def calcular_hash(hash_anterior: str, tipo: str, datos: Mapping, version: int) -> str:
    """sha256(hash_anterior + tipo + json_canonico(datos) + str(version)) (SPEC §1)."""
    material = hash_anterior + tipo + json_canonico(datos).decode("utf-8") + str(version)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def errores_cadena(eventos: Sequence[Mapping]) -> list[dict]:
    """Recalcula la cadena de UN agregado (eventos ordenados por versión, con `tipo, datos, version, hash,
    hash_anterior`). Devuelve la lista de errores (vacía si la cadena es válida)."""
    errores: list[dict] = []
    anterior = HASH_INICIAL
    for esperado_version, ev in enumerate(eventos, start=1):
        if ev["version"] != esperado_version:
            errores.append({"version": ev["version"], "motivo": f"versión fuera de secuencia (esperada {esperado_version})"})
        if ev["hash_anterior"] != anterior:
            errores.append({"version": ev["version"], "motivo": "hash_anterior no enlaza con el evento previo"})
        if calcular_hash(ev["hash_anterior"], ev["tipo"], ev["datos"], ev["version"]) != ev["hash"]:
            errores.append({"version": ev["version"], "motivo": "hash no coincide: el evento fue alterado"})
        anterior = ev["hash"]
    return errores


# =================================================================================================
# Revisión manual (A6), métricas y evidencia
# =================================================================================================
def prioridad_revision(monto: float, puntaje: int | None) -> float:
    """A6: prioridad = monto × (1 − puntaje/850). Sin puntaje se usa el monto completo (máxima incertidumbre)."""
    return round(monto * (1 - (puntaje or 0) / PUNTAJE_MAXIMO), 2)


def analista_round_robin(analistas: Sequence[str], indice: int) -> str:
    if not analistas:
        raise ValueError("no hay analistas configurados")
    return analistas[indice % len(analistas)]


def vence_sla(creada_en_iso: str, horas: float) -> str:
    return a_iso(desde_iso(creada_en_iso) + timedelta(hours=horas))


def segundos_entre(desde_iso_txt: str, hasta_iso_txt: str) -> float:
    return round(max((desde_iso(hasta_iso_txt) - desde_iso(desde_iso_txt)).total_seconds(), 0.0), 3)


def percentil(valores: Iterable[float], p: float) -> float | None:
    """Percentil por rango más cercano (nearest-rank). None si no hay valores."""
    ordenados = sorted(v for v in valores if v is not None)
    if not ordenados:
        return None
    k = max(math.ceil(p / 100 * len(ordenados)) - 1, 0)
    return round(ordenados[k], 3)


def paquete_evidencia(estado: Solicitud) -> dict:
    """SPEC §3.e: todo lo que el analista necesita, precargado (sin biometría: solo una referencia a la imagen)."""
    return {
        "politica_version": POLITICA_VERSION,
        "solicitud": {
            "solicitud_id": estado.solicitud_id,
            "documento_numero": estado.documento_numero,
            "nombre_completo": estado.nombre_completo,
            "telefono": estado.solicitante.get("telefono"),
            "email": estado.solicitante.get("email"),
            "segmento": estado.solicitante.get("segmento"),
            "monto_usd": estado.monto_usd,
            "plazo_meses": estado.plazo_meses,
            "canal_desembolso": estado.canal_desembolso,
            "comercio_id": estado.comercio_id,
            "recibida_en": estado.recibida_en,
            "documento_legible": estado.documento_legible,
        },
        "fraude": copy.deepcopy(estado.fraude),
        "evaluacion": copy.deepcopy(estado.evaluacion),
        "motivos": list((estado.revision or {}).get("motivos") or estado.motivos),
        "documento_imagen": copy.deepcopy(estado.documento_imagen),
    }
