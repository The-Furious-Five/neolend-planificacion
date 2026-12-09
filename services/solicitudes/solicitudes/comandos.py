"""Lado de ESCRITURA (CQRS): cada comando carga el agregado, decide los eventos (dominio puro) y guarda en UNA
transacción eventos + outbox + proyecciones (+ tablas auxiliares). Aquí no hay llamadas de red."""
from __future__ import annotations

import json
import logging
import sqlite3
from datetime import timedelta
from typing import Callable

from neolend_common.cripto import json_canonico
from neolend_common.ids import nuevo_id
from neolend_common.tiempo import a_iso, ahora_iso, desde_iso

from . import dominio as d
from . import integracion, proyecciones
from .config import Config
from .db import BaseDatos
from .errores import ErrorAPI
from .event_store import EventStore, a_evento_dominio
from .outbox import PublicadorOutbox, encolar

log = logging.getLogger("neolend.solicitudes.comandos")

Decisor = Callable[[d.Solicitud, sqlite3.Connection, str], list[tuple[str, dict]]]
Sobres = Callable[[d.Solicitud], list[dict]]
Extra = Callable[[sqlite3.Connection, d.Solicitud], None]

EVALUACION_NULA = {k: None for k in ("evaluacion_id", "puntaje", "banda", "probabilidad_incumplimiento", "datos_degradados",
                                     "modelo_version", "explicacion_shap", "shap_valor_base", "fuentes", "calculado_en")}

SAGA_PASO_INICIAL = "PASO_FRAUDE"
SAGA_EN_CURSO = "EN_CURSO"


class IdempotenciaRepetida(Exception):
    """La `Idempotency-Key` ya se usó: se devuelve la respuesta guardada."""

    def __init__(self, codigo_http: int, respuesta: dict):
        super().__init__("Idempotency-Key repetida")
        self.codigo_http = codigo_http
        self.respuesta = respuesta


class EventoDuplicado(Exception):
    """El evento entrante ya se procesó (consumidor idempotente)."""


class AgregadoNoEncontrado(Exception):
    pass


def buscar_idempotencia(con: sqlite3.Connection, clave: str, huella: str) -> IdempotenciaRepetida | None:
    fila = con.execute("SELECT huella, codigo_http, respuesta FROM idempotencia WHERE clave = ?", (clave,)).fetchone()
    if fila is None:
        return None
    if fila["huella"] != huella:
        raise ErrorAPI(422, "CLAVE_IDEMPOTENCIA_REUTILIZADA",
                       "La Idempotency-Key ya se usó con un cuerpo distinto. Genera una clave nueva para otra solicitud.")
    return IdempotenciaRepetida(fila["codigo_http"], json.loads(fila["respuesta"]))


class Comandos:
    def __init__(self, config: Config, db: BaseDatos, store: EventStore, publicador: PublicadorOutbox):
        self.config = config
        self.db = db
        self.store = store
        self.publicador = publicador

    # ------------------------------------------------------------------------- unidad de trabajo
    def ejecutar(self, solicitud_id: str, decisor: Decisor, usuario: str, causacion_id: str | None = None,
                 sobres: Sobres | None = None, extra: Extra | None = None) -> d.Solicitud:
        """Eventos + outbox (+ `extra`) en UNA transacción. Con `publicar_inmediato`, el outbox se publica y DESPUÉS
        se actualiza el modelo de lectura: quien ve el nuevo estado por la API ya encuentra sus eventos en el bus.
        Sin `publicar_inmediato`, la proyección va en la misma transacción."""
        ahora = ahora_iso()
        proyectar_despues = self.config.publicar_inmediato
        with self.db.transaccion() as con:
            estado = self.store.cargar(solicitud_id) or d.Solicitud()
            nuevos = decisor(estado, con, ahora)
            if not nuevos:
                return estado
            eventos, nuevo = d.preparar_eventos(estado, nuevos, ahora)
            metadatos = {"correlacion_id": solicitud_id, "causacion_id": causacion_id, "usuario": usuario,
                         "region": self.config.region}
            self.store.agregar_eventos(con, solicitud_id, estado.version, eventos, metadatos, estado_resultante=nuevo)
            encolar(con, sobres(nuevo) if sobres else [])
            if extra:
                extra(con, nuevo)
            if not proyectar_despues:
                proyecciones.proyectar(con, nuevo)
        if proyectar_despues:
            self.publicador.publicar_pendientes()
            with self.db.transaccion() as con:
                proyecciones.proyectar(con, nuevo)
        return nuevo

    def ponerse_al_dia(self) -> int:
        """Proyecta los agregados cuyo modelo de lectura quedó atrás (p. ej. si el proceso cayó entre el commit y
        la proyección). Devuelve cuántos agregados se actualizaron."""
        atrasados = self.db.consultar(
            "SELECT e.agregado_id FROM (SELECT agregado_id, MAX(version) AS v FROM eventos GROUP BY agregado_id) e "
            "LEFT JOIN rm_solicitudes s ON s.solicitud_id = e.agregado_id WHERE s.version IS NULL OR s.version < e.v")
        for fila in atrasados:
            estado = self.store.cargar(fila["agregado_id"])
            with self.db.transaccion() as con:
                proyecciones.proyectar(con, estado)
        return len(atrasados)

    # ---------------------------------------------------------------------------------- creación
    def crear(self, solicitud_id: str, datos_recibida: dict, documento: dict, usuario: str,
              idempotencia: tuple[str, str] | None = None) -> tuple[d.Solicitud, dict]:
        """SolicitudRecibida + DocumentoProcesado, outbox `SolicitudRecibida`, registro de la saga e idempotencia.
        Devuelve (estado, respuesta_inicial)."""
        respuesta: dict = {}

        def decisor(estado: d.Solicitud, con: sqlite3.Connection, ahora: str):
            if idempotencia and (previa := buscar_idempotencia(con, *idempotencia)):
                raise previa
            self._verificar_antiduplicado(con, documento.get("documento_numero"), ahora)
            return [(d.SOLICITUD_RECIBIDA, datos_recibida), (d.DOCUMENTO_PROCESADO, documento)]

        def extra(con: sqlite3.Connection, nuevo: d.Solicitud):
            ahora = ahora_iso()
            con.execute("INSERT INTO sagas (solicitud_id, paso, estado, intentos, ultimo_error, iniciada_en, actualizada_en)"
                        " VALUES (?, ?, ?, 0, NULL, ?, ?)", (solicitud_id, SAGA_PASO_INICIAL, SAGA_EN_CURSO, ahora, ahora))
            respuesta.update(proyecciones.vista_solicitud(nuevo))
            if idempotencia:
                con.execute("INSERT INTO idempotencia (clave, huella, solicitud_id, codigo_http, respuesta, creada_en)"
                            " VALUES (?, ?, ?, 202, ?, ?)", (*idempotencia, solicitud_id, json_canonico(respuesta).decode(), ahora))

        estado = self.ejecutar(solicitud_id, decisor, usuario, extra=extra,
                               sobres=lambda nuevo: integracion.solicitud_recibida(nuevo, self.config.region))
        return estado, respuesta

    def _verificar_antiduplicado(self, con: sqlite3.Connection, documento: str | None, ahora: str) -> None:
        """A2: mismo documento con una solicitud RECIBIDA/EN_EVALUACION en los últimos N segundos → 409."""
        if not documento or self.config.ventana_antiduplicado_s <= 0:
            return
        desde = a_iso(desde_iso(ahora) - timedelta(seconds=self.config.ventana_antiduplicado_s))
        marcadores = ",".join("?" * len(d.ESTADOS_EN_PROCESO))
        fila = con.execute(f"SELECT solicitud_id FROM rm_solicitudes WHERE documento_numero = ? AND recibida_en >= ? "
                           f"AND estado IN ({marcadores}) LIMIT 1", (documento, desde, *sorted(d.ESTADOS_EN_PROCESO))).fetchone()
        if fila:
            raise ErrorAPI(409, "SOLICITUD_EN_CURSO",
                           f"Ya hay una solicitud en curso para este documento ({fila['solicitud_id']}). Espera su resultado.")

    def actualizar_idempotencia(self, clave: str, codigo_http: int, respuesta: dict) -> None:
        with self.db.transaccion() as con:
            con.execute("UPDATE idempotencia SET codigo_http = ?, respuesta = ? WHERE clave = ?",
                        (codigo_http, json_canonico(respuesta).decode(), clave))

    # ------------------------------------------------------------------------------ pasos de la saga
    def registrar_fraude(self, solicitud_id: str, fraude: dict | None) -> d.Solicitud:
        def decisor(estado: d.Solicitud, _con, _ahora):
            if estado.estado != d.EN_EVALUACION or estado.fraude_registrado:
                return []  # idempotente (reanudación de la saga)
            return [(d.VERIFICACION_FRAUDE_REGISTRADA, fraude if fraude else {"resultado": None})]
        return self.ejecutar(solicitud_id, decisor, usuario="saga")

    def registrar_evaluacion(self, solicitud_id: str, evaluacion: dict | None) -> d.Solicitud:
        def decisor(estado: d.Solicitud, _con, _ahora):
            if estado.estado not in (d.EN_EVALUACION, d.EN_REVISION) or d.evaluacion_disponible(estado.evaluacion):
                return []
            if estado.estado == d.EN_REVISION and evaluacion is None:
                return []
            return [(d.EVALUACION_REGISTRADA, evaluacion if evaluacion else dict(EVALUACION_NULA))]
        return self.ejecutar(solicitud_id, decisor, usuario="saga")

    def decidir_automaticamente(self, solicitud_id: str) -> d.Solicitud:
        """Aplica POL-2026-12 y publica DecisionCreditoTomada (+ CreditoAprobado). Escala con evidencia y analista."""
        def decisor(estado: d.Solicitud, con: sqlite3.Connection, ahora: str):
            if estado.estado != d.EN_EVALUACION:
                return []
            if not estado.documento_legible:
                decision = d.decidir_documento_ilegible(estado.monto_usd)
            else:
                decision = d.decidir(estado.monto_usd, estado.fraude, estado.evaluacion)
            segundos = d.segundos_entre(estado.recibida_en, ahora)
            if decision.decision == d.APROBADA:
                return [self._aprobacion(estado, con, d.AUTOMATICA, decision.motivos, segundos)]
            if decision.decision == d.RECHAZADA:
                return [(d.SOLICITUD_RECHAZADA, {"tipo": d.AUTOMATICA, "motivos": decision.motivos, "analista_id": None,
                                                 "segundos_desde_recepcion": segundos})]
            puntaje = (estado.evaluacion or {}).get("puntaje")
            indice = self.store.contar_eventos(con, tipo=d.SOLICITUD_ESCALADA_A_REVISION)
            return [
                (d.SOLICITUD_ESCALADA_A_REVISION, {
                    "motivos": decision.motivos, "prioridad": d.prioridad_revision(estado.monto_usd, puntaje),
                    "vence_sla_en": d.vence_sla(ahora, self.config.sla_revision_horas), "segundos_desde_recepcion": segundos}),
                (d.REVISION_ASIGNADA, {"analista_id": d.analista_round_robin(self.config.analistas, indice), "automatica": True}),
            ]
        return self.ejecutar(solicitud_id, decisor, usuario="saga",
                             sobres=lambda nuevo: integracion.por_decision(nuevo, self.config.region))

    def _aprobacion(self, estado: d.Solicitud, con: sqlite3.Connection, tipo: str, motivos: list, segundos: float,
                    analista_id: str | None = None, comentario: str | None = None) -> tuple[str, dict]:
        tasa = d.tasa_para(estado.evaluacion["banda"], self._cursos_completados(con, estado.documento_numero))
        datos = {"tipo": tipo, "tasa_mensual": tasa, "cuota_mensual": d.cuota_para(estado.monto_usd, tasa, estado.plazo_meses),
                 "credito_id": nuevo_id("CRE"), "motivos": motivos, "analista_id": analista_id,
                 "segundos_desde_recepcion": segundos}
        if comentario is not None:
            datos["comentario"] = comentario
        return d.SOLICITUD_APROBADA, datos

    @staticmethod
    def _cursos_completados(con: sqlite3.Connection, documento: str | None) -> int:
        if not documento:
            return 0
        fila = con.execute("SELECT cursos_completados FROM beneficios_educacion WHERE documento_numero = ?", (documento,)).fetchone()
        return int(fila["cursos_completados"]) if fila else 0

    # --------------------------------------------------------------------------- revisión manual
    def asignar_revision(self, solicitud_id: str, analista_id: str) -> d.Solicitud:
        def decisor(estado: d.Solicitud, _con, _ahora):
            self._exigir_existente(estado, solicitud_id)
            return [(d.REVISION_ASIGNADA, {"analista_id": analista_id, "automatica": False})]
        return self.ejecutar(solicitud_id, decisor, usuario=analista_id)

    def decidir_revision(self, solicitud_id: str, analista_id: str, aprobar: bool, comentario: str | None) -> d.Solicitud:
        def decisor(estado: d.Solicitud, con: sqlite3.Connection, ahora: str):
            self._exigir_existente(estado, solicitud_id)
            if estado.estado != d.EN_REVISION:
                raise d.TransicionInvalida(f"la solicitud está {estado.estado}; solo se resuelve una solicitud EN_REVISION")
            segundos = d.segundos_entre(estado.recibida_en, ahora)
            if not aprobar:
                return [(d.SOLICITUD_RECHAZADA, {"tipo": d.MANUAL, "motivos": [d.DECISION_ANALISTA], "analista_id": analista_id,
                                                 "comentario": comentario, "segundos_desde_recepcion": segundos})]
            if not integracion.solicitante_completo(estado):
                raise ErrorAPI(409, "DOCUMENTO_NO_IDENTIFICADO",
                               "No se puede aprobar: el documento no se pudo identificar. Recházala o pide una nueva solicitud.")
            if not d.evaluacion_disponible(estado.evaluacion):
                raise ErrorAPI(409, "EVALUACION_NO_DISPONIBLE",
                               "No se puede aprobar sin una evaluación de riesgo (scoring no disponible). Intenta más tarde.")
            return [self._aprobacion(estado, con, d.MANUAL, [d.DECISION_ANALISTA], segundos, analista_id, comentario)]
        return self.ejecutar(solicitud_id, decisor, usuario=analista_id,
                             sobres=lambda nuevo: integracion.por_decision(nuevo, self.config.region))

    @staticmethod
    def _exigir_existente(estado: d.Solicitud, solicitud_id: str) -> None:
        if estado.estado is None:
            raise ErrorAPI(404, "SOLICITUD_NO_ENCONTRADA", f"No existe la solicitud {solicitud_id}")

    # --------------------------------------------------------------------------- eventos entrantes
    @staticmethod
    def _procesado(con: sqlite3.Connection, evento_id: str) -> bool:
        return con.execute("SELECT 1 FROM eventos_procesados WHERE evento_id = ?", (evento_id,)).fetchone() is not None

    @staticmethod
    def _marcar_procesado(con: sqlite3.Connection, evento_id: str) -> None:
        con.execute("INSERT OR IGNORE INTO eventos_procesados (evento_id, procesado_en) VALUES (?, ?)", (evento_id, ahora_iso()))

    def evento_ya_procesado(self, evento_id: str) -> bool:
        with self.db.lectura() as con:
            return self._procesado(con, evento_id)

    def marcar_ignorado(self, evento_id: str) -> None:
        with self.db.transaccion() as con:
            self._marcar_procesado(con, evento_id)

    def registrar_curso(self, evento: dict) -> None:
        """CursoCompletado → `beneficios_educacion` (el total es acumulado: se guarda el máximo visto)."""
        datos = evento["datos"]
        with self.db.transaccion() as con:
            if self._procesado(con, evento["evento_id"]):
                raise EventoDuplicado(evento["evento_id"])
            con.execute(
                "INSERT INTO beneficios_educacion (documento_numero, cursos_completados, actualizado_en) VALUES (?, ?, ?) "
                "ON CONFLICT(documento_numero) DO UPDATE SET cursos_completados = MAX(cursos_completados, excluded.cursos_completados),"
                " actualizado_en = excluded.actualizado_en",
                (datos["documento_numero"], datos["cursos_completados_total"], ahora_iso()))
            self._marcar_procesado(con, evento["evento_id"])

    def registrar_desembolso(self, evento: dict) -> d.Solicitud:
        """DesembolsoRealizado/DesembolsoFallido → DesembolsoConfirmado/DesembolsoNoRealizado."""
        datos = evento["datos"]
        if evento["tipo"] == "DesembolsoRealizado":
            nuevo_evento = (d.DESEMBOLSO_CONFIRMADO, {
                "desembolso_id": datos["desembolso_id"], "credito_id": datos["credito_id"], "canal": datos["canal"],
                "proveedor": datos["proveedor"], "referencia_externa": datos["referencia_externa"],
                "uso_canal_respaldo": datos["uso_canal_respaldo"], "realizado_en": datos["realizado_en"]})
        else:
            nuevo_evento = (d.DESEMBOLSO_NO_REALIZADO, {
                "desembolso_id": datos["desembolso_id"], "credito_id": datos["credito_id"], "canal": datos["canal"],
                "motivo": datos["motivo"], "intentos": datos["intentos"], "fallido_en": datos["fallido_en"]})

        def decisor(estado: d.Solicitud, con: sqlite3.Connection, _ahora):
            if self._procesado(con, evento["evento_id"]):
                raise EventoDuplicado(evento["evento_id"])
            if estado.estado is None:
                raise AgregadoNoEncontrado(datos["solicitud_id"])
            return [nuevo_evento]
        return self.ejecutar(datos["solicitud_id"], decisor, usuario="bus", causacion_id=evento["evento_id"],
                             extra=lambda con, _nuevo: self._marcar_procesado(con, evento["evento_id"]))

    # ----------------------------------------------------------------------------- proyecciones
    def reconstruir_proyecciones(self) -> int:
        """Borra `rm_*` y las rehace reaplicando TODOS los eventos (sin snapshots): demuestra ES/CQRS."""
        reaplicados = 0
        with self.db.transaccion() as con:
            proyecciones.limpiar(con)
            for _agregado_id, filas in self.store.todos_por_agregado():
                proyecciones.proyectar(con, d.reconstruir(a_evento_dominio(f) for f in filas))
                reaplicados += len(filas)
        return reaplicados
