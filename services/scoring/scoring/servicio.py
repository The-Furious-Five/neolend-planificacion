"""Caso de uso principal: evaluar una solicitud (SPEC §1). Junta adaptadores, resiliencia, modelo, firma, DB y bus."""
import asyncio
import json
import logging
import threading
import time

from neolend_common.contratos import validar
from neolend_common.cripto import Firmador, sha256_hex
from neolend_common.eventos import nuevo_evento, validar_evento
from neolend_common.ids import nuevo_id
from neolend_common.tiempo import ahora_iso

from .adaptadores import AdaptadorBuroSOAP, AdaptadorFuentes
from .modelo_referencia import VARIABLES, calcular_variables, puntuar
from .monitoreo import Metricas, N_CUBETAS, PUNTAJE_MIN, ANCHO_CUBETA, UMBRAL_PSI, EstadisticasModelos, distribucion, psi
from .sesgo import puntajes_muestra
from .registro_modelos import RegistroModelos
from .resiliencia import CODIGO_ESTADO, CacheBuro, CircuitBreaker, ProtectorBuro, RateLimiter

log = logging.getLogger("scoring.servicio")


class ServicioScoring:
    def __init__(self, config, db, bus):
        self.config = config
        self.db = db
        self.bus = bus
        self.db_lock = threading.Lock()
        self.firmador = Firmador.desde_archivo(config.ruta_clave, config.clave_id)
        self.buro = AdaptadorBuroSOAP(config.modo_externos, config.simulador_url, config.timeout_buro_s)
        self.fuentes = AdaptadorFuentes(config.modo_externos, config.simulador_url, config.timeout_fuentes_s)
        self.cb = CircuitBreaker(espera_s=config.cb_espera_s)
        self.cache = CacheBuro(db, lock=self.db_lock)
        self.rate_limiter = RateLimiter(tasa_por_s=config.buro_tokens_por_s, rafaga=int(config.buro_tokens_por_s))
        self.protector = ProtectorBuro(self.buro, self.cache, self.cb, self.rate_limiter, timeout_s=config.timeout_buro_s)
        self.registro = RegistroModelos(config.modelo_inicial, config.dir_modelos)
        self.estadisticas = EstadisticasModelos(ventana=50)
        self._canary_lock = threading.Lock()
        self.metricas = Metricas()

    # ------------------------------------------------------------ fuentes
    async def _fuente_rest(self, nombre: str, coro):
        t0 = time.monotonic()
        try:
            datos = await asyncio.wait_for(coro, self.config.timeout_fuentes_s)
            estado = "OK"
        except Exception as e:
            log.warning("fuente %s no disponible: %r", nombre, e)
            datos, estado = None, "NO_DISPONIBLE"
        return nombre, datos, estado, int((time.monotonic() - t0) * 1000)

    async def _fuente_buro(self, documento: str):
        t0 = time.monotonic()
        datos, estado = await self.protector.consultar(documento)
        return "BURO", datos, estado, int((time.monotonic() - t0) * 1000)

    def cursos_de(self, documento: str) -> int:
        with self.db_lock:
            fila = self.db.execute("SELECT cursos_completados_total FROM cursos WHERE documento = ?", (documento,)).fetchone()
        return int(fila[0]) if fila else 0

    # ------------------------------------------------------------ evaluación
    async def evaluar(self, solicitud: dict) -> dict:
        validar("scoring.evaluacion.solicitud", solicitud)
        t0 = time.monotonic()
        color, modelo = self.registro.tomar(solicitud["solicitud_id"])   # referencia fija durante toda la evaluación
        doc = solicitud["documento_numero"]
        resultados = await asyncio.gather(
            self._fuente_buro(doc),
            self._fuente_rest("SERVICIOS_PUBLICOS", self.fuentes.servicios_publicos(doc)),
            self._fuente_rest("BILLETERAS", self.fuentes.billetera(doc)),
            self._fuente_rest("ECOMMERCE", self.fuentes.ecommerce(doc)),
        )
        crudos = {nombre: datos for nombre, datos, _, _ in resultados}
        cursos = self.cursos_de(doc)

        def calcular(m):
            v, deg = calcular_variables(
                crudos["BURO"], crudos["SERVICIOS_PUBLICOS"], crudos["BILLETERAS"], crudos["ECOMMERCE"],
                cursos, float(solicitud["monto_usd"]), int(solicitud["plazo_meses"]), m["medias_referencia"])
            return v, deg, puntuar(m, v)

        try:
            variables, degradado, r = calcular(modelo)
        except Exception:
            if color == self.registro.activo:
                raise
            # el modelo canary falló: se registra el error y la evaluación sigue con el modelo activo
            log.exception("modelo canary %s (%s) falló; se usa el activo", modelo.get("version"), color)
            self.estadisticas.registrar_error(color, modelo.get("version"))
            color, modelo = self.registro.tomar()
            variables, degradado, r = calcular(modelo)
        self.estadisticas.registrar(color, modelo["version"], r["probabilidad_incumplimiento"], r["puntaje"], r["banda"])
        self._vigilar_canary()
        evaluacion = {
            "evaluacion_id": nuevo_id("EVA"),
            "solicitud_id": solicitud["solicitud_id"],
            "documento_numero": doc,
            "modelo": {"version": modelo["version"], "color": color, "hash_sha256": modelo["hash_sha256"],
                       "intercepto": modelo["intercepto"], "pesos": dict(modelo["pesos"]),
                       "medias_referencia": dict(modelo["medias_referencia"])},
            "variables_entrada": {k: round(variables[k], 4) for k in VARIABLES},
            "fuentes": [{"fuente": n, "estado": e, "latencia_ms": lat, "hash_datos": sha256_hex(d) if d is not None else None}
                        for n, d, e, lat in resultados],
            "probabilidad_incumplimiento": r["probabilidad_incumplimiento"],
            "puntaje": r["puntaje"],
            "banda": r["banda"],
            "shap_valor_base": r["shap_valor_base"],
            "explicacion_shap": r["explicacion_shap"],
            "datos_degradados": degradado,
            "duracion_ms": int((time.monotonic() - t0) * 1000),
            "calculado_en": ahora_iso(),
        }
        evaluacion["firma"] = self.firmador.firmar(evaluacion)
        self._guardar(evaluacion)
        await asyncio.to_thread(self._publicar_score, evaluacion)
        self.metricas.observar(color, time.monotonic() - t0)
        return evaluacion

    def texto_metricas(self) -> str:
        activo, modelo = self.registro.tomar()
        return self.metricas.texto(CODIGO_ESTADO[self.cb.estado], self.cache.aciertos, self.cache.fallos,
                                   activo, modelo["version"])

    def _guardar(self, e: dict) -> None:
        with self.db_lock:
            self.db.execute("INSERT INTO evaluaciones (id, solicitud_id, json, creado_en) VALUES (?, ?, ?, ?)",
                            (e["evaluacion_id"], e["solicitud_id"], json.dumps(e, ensure_ascii=False), e["calculado_en"]))
            self.db.commit()

    def obtener(self, evaluacion_id: str) -> dict | None:
        with self.db_lock:
            fila = self.db.execute("SELECT json FROM evaluaciones WHERE id = ?", (evaluacion_id,)).fetchone()
        return json.loads(fila[0]) if fila else None

    def publicar(self, tipo: str, datos: dict, correlacion_id: str) -> bool:
        """Nunca tumba la petición de negocio (ver neolend_common.bus); el error queda en el log."""
        try:
            evento = nuevo_evento(tipo, "scoring", datos, correlacion_id, region=self.config.region)
            validar_evento(evento)
            return bool(self.bus.publicar(evento))
        except Exception:
            log.exception("no se pudo publicar %s (%s)", tipo, correlacion_id)
            return False

    def _publicar_score(self, e: dict) -> None:
        self.publicar("ScoreCalculado", e, e["solicitud_id"])

    # ------------------------------------------------------------ blue/green y canary
    def fijar_canary(self, porcentaje: int) -> dict:
        self.registro.fijar_canary(porcentaje)
        if porcentaje > 0:
            self.estadisticas.reiniciar()     # cada canary es un experimento nuevo
        return self.registro.resumen()

    def comparacion(self) -> dict:
        return {"activo": self.registro.activo, "canary_porcentaje": self.registro.canary_pct,
                "colores": self.estadisticas.comparacion()}

    MIN_MUESTRAS_CANARY = 10
    MAX_TASA_ERROR = 0.05
    MAX_DESVIO_PD = 0.15

    def _vigilar_canary(self) -> None:
        """A2: durante el canary compara las últimas 50 evaluaciones de cada color; si la ranura nueva
        tiene > 5 % de errores o su PD media se desvía > 0,15 de la activa -> rollback automático."""
        with self._canary_lock:
            if self.registro.canary_pct <= 0:
                return
            activo = self.registro.activo
            nuevo = self.registro.inactivo
            n, a = self.estadisticas.ultimas(nuevo), self.estadisticas.ultimas(activo)
            if n["n"] < self.MIN_MUESTRAS_CANARY:
                return
            detalle = None
            if n["tasa_error"] > self.MAX_TASA_ERROR:
                detalle = f"errores {n['tasa_error']:.1%} > {self.MAX_TASA_ERROR:.0%}"
            elif n["pd_media"] is not None and a["pd_media"] is not None and abs(n["pd_media"] - a["pd_media"]) > self.MAX_DESVIO_PD:
                detalle = f"PD media {n['pd_media']:.4f} vs {a['pd_media']:.4f} (desvío > {self.MAX_DESVIO_PD})"
            if detalle is None:
                return
            version_nueva = (self.registro.ranuras[nuevo] or {}).get("version")
            self.registro.fijar_canary(0)
            self.registro.ultimo_rollback_automatico = {"color_revertido": nuevo, "version_revertida": version_nueva,
                                                        "motivo_detalle": detalle, "en": ahora_iso()}
            log.warning("ROLLBACK AUTOMÁTICO del canary %s (%s): %s", version_nueva, nuevo, detalle)
            self._publicar_activacion(activo, version_nueva, "sistema", "ROLLBACK_AUTOMATICO")

    def activar_modelo(self, color: str, activado_por: str, motivo: str) -> dict:
        anterior = self.registro.activar(color)
        self._publicar_activacion(color, anterior, activado_por, motivo)
        return self.registro.resumen()

    def rollback(self, activado_por: str = "sistema", motivo: str = "ROLLBACK") -> dict:
        anterior = self.registro.tomar()[1]["version"]
        color = self.registro.rollback()
        self._publicar_activacion(color, anterior, activado_por, motivo)
        return self.registro.resumen()

    def _publicar_activacion(self, color: str, anterior: str | None, activado_por: str, motivo: str) -> None:
        modelo = self.registro.ranuras[color]
        log.warning("modelo activado: %s (%s) por %s, motivo %s", modelo["version"], color, activado_por, motivo)
        self.publicar("ModeloActivado", {
            "modelo_version": modelo["version"], "color": color, "version_anterior": anterior, "motivo": motivo,
            "activado_por": activado_por, "hash_modelo_sha256": modelo["hash_sha256"], "activado_en": ahora_iso(),
        }, f"MODELO-{modelo['version']}")

    # ------------------------------------------------------------ A4: deriva
    def monitoreo_psi(self, n: int = 100) -> dict:
        _, modelo = self.registro.tomar()
        referencia = [p for _, p, _ in puntajes_muestra(modelo)]
        with self.db_lock:
            filas = self.db.execute("SELECT json FROM evaluaciones ORDER BY creado_en DESC, rowid DESC LIMIT ?", (n,)).fetchall()
        actual = [json.loads(f[0])["puntaje"] for f in filas]
        valor = psi(referencia, actual) if actual else None
        dr, da = distribucion(referencia), distribucion(actual)
        cubetas = [{"desde": round(PUNTAJE_MIN + i * ANCHO_CUBETA), "hasta": round(PUNTAJE_MIN + (i + 1) * ANCHO_CUBETA),
                    "referencia_pct": round(100 * dr[i], 2), "actual_pct": round(100 * da[i], 2)} for i in range(N_CUBETAS)]
        return {"psi": valor, "umbral": UMBRAL_PSI, "alerta": bool(valor is not None and valor > UMBRAL_PSI),
                "modelo_referencia": modelo["version"], "referencia": len(referencia), "muestras": len(actual),
                "cubetas": cubetas}

    def dependencias(self) -> dict:
        return {
            "buro": self.protector.estado(),
            "fuentes_rest": {"modo": self.config.modo_externos, "timeout_s": self.config.timeout_fuentes_s,
                             "fuentes": ["SERVICIOS_PUBLICOS", "BILLETERAS", "ECOMMERCE"]},
            "modelo": self.registro.resumen(),
        }
