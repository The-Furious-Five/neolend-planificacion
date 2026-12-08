"""Rutas HTTP de desembolsos. Ver ../SPEC.md"""
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from neolend_common.tiempo import ahora_dt

from . import dominio, servicio

router = APIRouter()

CAMPOS = ("desembolso_id", "credito_id", "solicitud_id", "estado", "canal_solicitado", "canal", "proveedor",
          "monto_usd", "referencia_externa", "codigo_retiro", "retiro_vence_en", "intentos", "motivo",
          "corresponsal_id", "retirado_en", "creado_en", "actualizado_en")


def error(status: int, codigo: str, mensaje: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"codigo": codigo, "mensaje": mensaje}})


def vista(st, d) -> dict:
    return {**{k: d[k] for k in CAMPOS}, "cuenta": dominio.enmascarar(servicio.cuenta_de(st, d)),
            "uso_canal_respaldo": bool(d["uso_canal_respaldo"])}


def _no_encontrado(des_id):
    return error(404, "DESEMBOLSO_NO_ENCONTRADO", f"No existe el desembolso {des_id}")


@router.get("/v1/desembolsos/{des_id}")
def detalle(des_id: str, request: Request):
    d = servicio.fila(request.app.state, des_id)
    return vista(request.app.state, d) if d else _no_encontrado(des_id)


@router.get("/v1/desembolsos")
def listar(request: Request, credito_id: str | None = None, estado: str | None = None):
    st = request.app.state
    with st.lock:
        filas = st.db.execute("""SELECT * FROM desembolsos WHERE (:c IS NULL OR credito_id=:c)
                                 AND (:e IS NULL OR estado=:e) ORDER BY creado_en DESC""",
                              {"c": credito_id, "e": estado}).fetchall()
    return [vista(st, d) for d in filas]


@router.post("/v1/desembolsos/{des_id}/reintentar")
def reintentar(des_id: str, request: Request):
    st = request.app.state
    d = servicio.fila(st, des_id)
    if not d:
        return _no_encontrado(des_id)
    if not servicio.reintentar(st, des_id):
        return error(409, "DESEMBOLSO_NO_REINTENTABLE", f"Solo se reintenta un FALLIDO (estado actual: {d['estado']})")
    return vista(st, servicio.fila(st, des_id))


class ConfirmacionRetiro(BaseModel):
    codigo_retiro: str
    corresponsal_id: str


@router.post("/v1/corresponsales/retiros/confirmar")
def confirmar_retiro(cuerpo: ConfirmacionRetiro, request: Request):
    st = request.app.state
    with st.lock:
        d = st.db.execute("""SELECT * FROM desembolsos WHERE codigo_retiro=? AND canal='CORRESPONSAL'
                             ORDER BY creado_en DESC LIMIT 1""", (cuerpo.codigo_retiro,)).fetchone()
    if not d:
        return error(404, "CODIGO_NO_ENCONTRADO", "El código de retiro no existe. Verifíquelo con el cliente.")
    codigo = dominio.error_retiro(d["estado"], d["retiro_vence_en"], ahora_dt())
    if codigo is None and not servicio.retirar(st, d["desembolso_id"], cuerpo.corresponsal_id):
        codigo = "RETIRO_YA_REALIZADO"  # otra confirmación ganó la carrera
    if codigo:
        return error(409, codigo, MENSAJES_RETIRO.get(codigo, codigo))
    return vista(st, servicio.fila(st, d["desembolso_id"]))


MENSAJES_RETIRO = {
    "RETIRO_YA_REALIZADO": "Este código ya fue cobrado; no se puede entregar el dinero otra vez.",
    "CODIGO_VENCIDO": "El código de retiro venció (72 h). El cliente debe pedir un nuevo desembolso.",
    "DESEMBOLSO_NO_COMPLETADO": "El desembolso de este código no está listo para retiro.",
}


@router.get("/v1/canales")
def canales(request: Request):
    return servicio.estado_canales(request.app.state)


class CallbackRiel(BaseModel):
    referencia: str
    estado: str  # COMPLETADA | FALLIDA (el simulador puede mandar más campos; se ignoran)


@router.post("/v1/rieles/callbacks")
def callback_riel(cuerpo: CallbackRiel, request: Request):
    """Confirmación asíncrona del riel bancario (A1). Idempotente: un callback repetido no cambia nada."""
    st = request.app.state
    with st.lock:
        d = st.db.execute("SELECT * FROM desembolsos WHERE referencia_externa=?", (cuerpo.referencia,)).fetchone()
    if not d:
        return error(404, "REFERENCIA_NO_ENCONTRADA", f"No hay desembolso con referencia {cuerpo.referencia}")
    servicio.resolver_banco(st, d, cuerpo.estado.upper())
    return vista(st, servicio.fila(st, d["desembolso_id"]))


@router.post("/v1/procesos/conciliar")
def conciliar(request: Request):
    return servicio.conciliar(request.app.state)


@router.post("/v1/admin/outbox/publicar")
def publicar_outbox(request: Request):
    """Fuerza la publicación del outbox (A3). El hilo de fondo lo hace solo cada intervalo_fondo_s."""
    st = request.app.state
    return {"publicados": servicio.publicar_pendientes(st), "pendientes": servicio.pendientes_outbox(st)}
