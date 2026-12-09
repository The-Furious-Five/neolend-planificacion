"""Fachada de aplicación (casos de uso) que usan las rutas HTTP: coordina OCR, comandos, consultas y saga."""
from __future__ import annotations

import logging
from dataclasses import dataclass

from neolend_common.contratos import ContratoInvalido, validar
from neolend_common.cripto import sha256_hex
from neolend_common.eventos import validar_evento
from neolend_common.ids import nuevo_id
from neolend_common.personas import perfil_externo
from neolend_common.tiempo import ahora_iso

from . import dominio as d
from .adaptadores import Adaptadores, ResultadoOCR
from .comandos import AgregadoNoEncontrado, Comandos, EventoDuplicado, IdempotenciaRepetida, buscar_idempotencia
from .config import Config
from .consultas import Consultas
from .db import BaseDatos
from .documentos import AlmacenDocumentos, ImagenDemasiadoGrande, decodificar
from .errores import ErrorAPI
from .event_store import EventStore
from .observabilidad import con_correlacion
from .saga import OrquestadorSaga

log = logging.getLogger("neolend.solicitudes.servicio")

PROCESADO, DUPLICADO, IGNORADO = "PROCESADO", "DUPLICADO", "IGNORADO"


@dataclass(frozen=True)
class Respuesta:
    codigo_http: int
    cuerpo: dict


class ServicioSolicitudes:
    def __init__(self, config: Config, db: BaseDatos, store: EventStore, comandos: Comandos, consultas: Consultas,
                 saga: OrquestadorSaga, adaptadores: Adaptadores, documentos: AlmacenDocumentos):
        self.config = config
        self.db = db
        self.store = store
        self.comandos = comandos
        self.consultas = consultas
        self.saga = saga
        self.adaptadores = adaptadores
        self.documentos = documentos

    # ------------------------------------------------------------------------------- solicitar
    def solicitar(self, cuerpo: dict, idempotency_key: str | None = None, usuario: str = "app",
                  validar_contrato: bool = True, sincrono: bool | None = None) -> Respuesta:
        """POST /v1/solicitudes: valida → (idempotencia) → OCR → guarda → saga (síncrona o en segundo plano)."""
        recibida_en = ahora_iso()
        if validar_contrato:
            try:
                validar("solicitudes.creacion.solicitud", cuerpo)
            except ContratoInvalido as e:
                raise ErrorAPI(422, "SOLICITUD_INVALIDA", str(e)) from e
        idempotencia = (idempotency_key.strip(), sha256_hex(cuerpo)) if idempotency_key and idempotency_key.strip() else None
        if idempotencia:
            with self.db.lectura() as con:
                if previa := buscar_idempotencia(con, *idempotencia):
                    return Respuesta(previa.codigo_http, previa.respuesta)
        try:
            imagen = decodificar(cuerpo.get("documento_imagen_base64"))
        except ImagenDemasiadoGrande as e:
            raise ErrorAPI(413, "IMAGEN_DEMASIADO_GRANDE", str(e)) from e

        solicitud_id = nuevo_id("SOL")
        with con_correlacion(solicitud_id):
            ocr = self._identificar(cuerpo, solicitud_id)
            documento = ocr.documento_numero
            segmento = cuerpo.get("segmento") or (perfil_externo(documento)["segmento"] if documento else None)
            datos_recibida = {
                "solicitud_id": solicitud_id,
                "solicitante": {"documento_numero": documento, "nombre_completo": ocr.nombre_completo,
                                "telefono": cuerpo["telefono"], "email": cuerpo["email"], "segmento": segmento},
                "monto_usd": round(float(cuerpo["monto_usd"]), 2), "plazo_meses": cuerpo["plazo_meses"],
                "canal_desembolso": cuerpo["canal_desembolso"], "comercio_id": cuerpo.get("comercio_id"),
                "dispositivo_id": cuerpo.get("dispositivo_id"), "recibida_en": recibida_en,
                "documento_imagen": imagen.referencia(solicitud_id) if imagen else None,
            }
            datos_documento = {"documento_numero": documento, "nombre_completo": ocr.nombre_completo, "legible": ocr.legible}
            try:
                _, inicial = self.comandos.crear(solicitud_id, datos_recibida, datos_documento, usuario, idempotencia)
            except IdempotenciaRepetida as previa:  # otra petición con la misma clave ganó la carrera
                return Respuesta(previa.codigo_http, previa.respuesta)
            if imagen:
                self.documentos.guardar(solicitud_id, imagen)
            log.info("solicitud recibida (%s USD, %s meses, documento legible=%s)", cuerpo["monto_usd"], cuerpo["plazo_meses"], ocr.legible)

            sincrono = self.config.procesamiento_sincrono if sincrono is None else sincrono
            if not sincrono:
                self.saga.ejecutar_en_segundo_plano(solicitud_id)
                return Respuesta(202, inicial)
            self.saga.ejecutar(solicitud_id)
            final = self.consultas.solicitud(solicitud_id)
            if idempotencia:
                self.comandos.actualizar_idempotencia(idempotencia[0], 200, final)
            return Respuesta(200, final)

    def _identificar(self, cuerpo: dict, solicitud_id: str) -> ResultadoOCR:
        documento = cuerpo.get("documento_numero")
        if documento:
            return ResultadoOCR(True, documento, perfil_externo(documento)["nombre_completo"])
        imagen = cuerpo.get("documento_imagen_base64")
        if not imagen:
            return ResultadoOCR(False, None, None)
        try:
            return self.adaptadores.ocr.extraer(imagen, solicitud_id)
        except Exception:  # noqa: BLE001 - un OCR roto no debe tumbar la solicitud: va a revisión
            log.exception("fallo inesperado del OCR")
            return ResultadoOCR(False, None, None)

    def solicitar_en_comercio(self, comercio_id: str, datos: dict, idempotency_key: str | None) -> Respuesta:
        """A5: punto de venta. El desembolso va a la cuenta del comercio y la decisión es inmediata (síncrona)."""
        comercio = self.config.comercios.get(comercio_id)
        if comercio is None:
            raise ErrorAPI(404, "COMERCIO_NO_ENCONTRADO", f"No existe el comercio afiliado {comercio_id}")
        perfil = perfil_externo(datos["documento_numero"])
        cuerpo = {
            "documento_imagen_base64": datos.get("documento_imagen_base64"),
            "documento_numero": datos["documento_numero"],
            "monto_usd": datos["monto_usd"], "plazo_meses": datos["plazo_meses"],
            "telefono": datos.get("telefono") or perfil["telefono"], "email": datos.get("email") or perfil["email"],
            "canal_desembolso": {"tipo": "BANCO", "proveedor": f"COMERCIO-{comercio_id}", "cuenta": comercio["cuenta"]},
            "comercio_id": comercio_id,
        }
        return self.solicitar(cuerpo, idempotency_key, usuario=f"pos:{comercio_id}", validar_contrato=False, sincrono=True)

    # --------------------------------------------------------------------------- revisión manual
    def decidir_revision(self, solicitud_id: str, analista_id: str, aprobar: bool, comentario: str | None) -> dict:
        estado = self.store.cargar(solicitud_id)
        if estado is None:
            raise ErrorAPI(404, "SOLICITUD_NO_ENCONTRADA", f"No existe la solicitud {solicitud_id}")
        if (aprobar and estado.estado == d.EN_REVISION and estado.documento_numero
                and not d.evaluacion_disponible(estado.evaluacion)):
            self._reintentar_scoring(estado)  # p. ej. SCORING_NO_DISPONIBLE: se evalúa ahora, antes de aprobar
        self.comandos.decidir_revision(solicitud_id, analista_id, aprobar, comentario)
        return self.consultas.solicitud(solicitud_id)

    def _reintentar_scoring(self, estado: d.Solicitud) -> None:
        peticion = {"solicitud_id": estado.solicitud_id, "documento_numero": estado.documento_numero,
                    "monto_usd": estado.monto_usd, "plazo_meses": estado.plazo_meses}
        with con_correlacion(estado.solicitud_id):
            try:
                evaluacion = self.adaptadores.scoring.evaluar(peticion, estado.solicitud_id)
            except Exception:  # noqa: BLE001
                log.exception("fallo al reintentar scoring")
                evaluacion = None
        if evaluacion:
            self.comandos.registrar_evaluacion(estado.solicitud_id, evaluacion)

    def asignar_revision(self, solicitud_id: str, analista_id: str) -> dict:
        self.comandos.asignar_revision(solicitud_id, analista_id)
        return self.consultas.revision(solicitud_id)

    # --------------------------------------------------------------------------- eventos entrantes
    def consumir(self, evento: dict) -> str:
        """Consumidor idempotente del bus. Devuelve PROCESADO, DUPLICADO o IGNORADO."""
        validar_evento(evento)
        evento_id, tipo = evento["evento_id"], evento["tipo"]
        if self.comandos.evento_ya_procesado(evento_id):
            return DUPLICADO
        with con_correlacion(evento.get("correlacion_id")):
            try:
                if tipo == "CursoCompletado":
                    self.comandos.registrar_curso(evento)
                    return PROCESADO
                if tipo in ("DesembolsoRealizado", "DesembolsoFallido"):
                    self.comandos.registrar_desembolso(evento)
                    return PROCESADO
            except EventoDuplicado:
                return DUPLICADO
            except (AgregadoNoEncontrado, d.TransicionInvalida) as e:
                log.warning("evento %s %s ignorado: %s", tipo, evento_id, e)
            self.comandos.marcar_ignorado(evento_id)
            return IGNORADO

    # ------------------------------------------------------------------------------------ admin
    def reconstruir_proyecciones(self) -> dict:
        return {"eventos_reaplicados": self.comandos.reconstruir_proyecciones()}

    def historial(self, solicitud_id: str) -> list[dict]:
        eventos = self.store.eventos_de(solicitud_id)
        if not eventos:
            raise ErrorAPI(404, "SOLICITUD_NO_ENCONTRADA", f"No existe la solicitud {solicitud_id}")
        return [{k: e[k] for k in ("version", "tipo", "datos", "hash", "hash_anterior", "ocurrido_en")} for e in eventos]
