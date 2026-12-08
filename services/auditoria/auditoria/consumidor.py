"""Consumidor de eventos: libro mayor append-only e idempotente."""
from __future__ import annotations

import json

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from neolend_common.contratos import ContratoInvalido
from neolend_common.cripto import sha256_hex, sin_firma, verificar_firma
from neolend_common.eventos import TIPOS_EVENTO, validar_evento
from neolend_common.ids import nuevo_id
from neolend_common.tiempo import ahora_iso

from . import db
from .dominio import HASH_CERO, calcular_hash_registro, calcular_retener_hasta

router = APIRouter()


def _error(status: int, codigo: str, mensaje: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"codigo": codigo, "mensaje": mensaje}})


def verificar_origen(estado, evento: dict) -> str:
    """Verifica la firma Ed25519 de `ScoreCalculado` con la clave pública del scoring."""
    if evento.get("tipo") != "ScoreCalculado":
        return "NO_APLICA"
    datos = evento.get("datos") or {}
    firma = datos.get("firma")
    if not isinstance(firma, dict):
        return "FIRMA_SCORING_INVALIDA"
    claves = estado.claves_scoring.obtener()
    clave = claves.get(firma.get("clave_id"))
    if not clave:
        return "CLAVE_NO_DISPONIBLE"
    return "FIRMA_SCORING_VALIDA" if verificar_firma(clave, sin_firma(datos), firma) else "FIRMA_SCORING_INVALIDA"


def registrar_evento(estado, evento: dict) -> dict:
    """Inserta el sobre en la cadena. Idempotente por `evento_id`."""
    evento_id = evento.get("evento_id")
    if not evento_id:
        raise ContratoInvalido("el sobre no trae evento_id")

    with estado.lock:
        con = estado.db
        if db.existe_evento(con, evento_id):
            return {"estado": "DUPLICADO", "evento_id": evento_id}
        ultimo = db.ultimo_registro(con)
        secuencia = (int(ultimo["secuencia"]) + 1) if ultimo else 1
        hash_anterior = ultimo["hash_registro"] if ultimo else HASH_CERO
        registrado_en = ahora_iso()
        registro_id = nuevo_id("AUD")
        hash_evento = sha256_hex(evento)
        hash_registro = calcular_hash_registro(hash_anterior, hash_evento, secuencia, registrado_en)
        firma_registro = estado.firmador.firmar({"hash_registro": hash_registro})
        payload_cifrado = estado.cifrador.cifrar(evento, aad=registro_id.encode("utf-8"))
        registro = {
            "secuencia": secuencia,
            "registro_id": registro_id,
            "evento_id": evento_id,
            "tipo": evento.get("tipo", "DESCONOCIDO"),
            "correlacion_id": evento.get("correlacion_id") or evento.get("agregado_id") or "",
            "fuente": evento.get("fuente", "desconocida"),
            "hash_evento": hash_evento,
            "hash_anterior": hash_anterior,
            "hash_registro": hash_registro,
            "firma_registro": json.dumps(firma_registro, ensure_ascii=False, sort_keys=True),
            "payload_cifrado": payload_cifrado,
            "verificacion_origen": verificar_origen(estado, evento),
            "registrado_en": registrado_en,
            "retener_hasta": calcular_retener_hasta(registrado_en, estado.config.anios_retencion),
        }
        con.execute("BEGIN IMMEDIATE")
        try:
            db.insertar_registro(con, registro)
            con.commit()
        except Exception:
            con.rollback()
            # Otra escritura ganó la carrera del mismo evento: es idempotente.
            if db.existe_evento(con, evento_id):
                return {"estado": "DUPLICADO", "evento_id": evento_id}
            raise
        return {"estado": "REGISTRADO", "evento_id": evento_id, "registro_id": registro_id,
                "secuencia": secuencia, "hash_registro": hash_registro}


@router.post("/v1/eventos/entrantes")
def eventos_entrantes(evento: dict, request: Request):
    if not isinstance(evento, dict) or "evento_id" not in evento or "tipo" not in evento:
        return _error(400, "EVENTO_INVALIDO", "falta evento_id o tipo en el sobre")
    if evento["tipo"] not in TIPOS_EVENTO:
        return {"estado": "IGNORADO", "motivo": "tipo no auditado", "tipo": evento["tipo"]}
    try:
        validar_evento(evento)
    except ContratoInvalido as e:
        return _error(400, "CONTRATO_INVALIDO", str(e))
    resultado = registrar_evento(request.app.state, evento)
    return resultado
