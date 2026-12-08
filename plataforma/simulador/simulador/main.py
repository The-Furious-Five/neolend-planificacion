"""Simulador de APIs externas (puerto 8009). Contrato: contracts/apis/simulador.md
Arranque: uvicorn simulador.main:create_app --factory --port 8009   (desde plataforma/simulador)"""
import asyncio
import hashlib
import os
import random
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import timedelta

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from neolend_common.personas import extraer_documento_de_imagen, perfil_externo
from neolend_common.tiempo import a_iso, ahora_dt, ahora_iso

NS = 'xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:bur="http://buro.example/consulta"'
MODOS_LATENCIA = {"rapido": (0.05, 0.15), "realista": (8.0, 15.0), "lento": (8.0, 15.0), "normal": (0.05, 0.15)}


@dataclass
class Config:
    buro_modo: str = field(default_factory=lambda: os.environ.get("SIM_BURO_MODO", "rapido"))
    latencia_otros: tuple = (0.02, 0.08)
    limite_buro_por_s: int = 10
    callback_espera_s: float = field(default_factory=lambda: float(os.environ.get("SIM_CALLBACK_ESPERA_S", "2")))


class Cubeta:
    def __init__(self, tasa: int):
        self.tasa, self.tokens, self.t = tasa, float(tasa), time.monotonic()
        self.lock = threading.Lock()

    def tomar(self) -> bool:
        with self.lock:
            ahora = time.monotonic()
            self.tokens = min(self.tasa, self.tokens + (ahora - self.t) * self.tasa)
            self.t = ahora
            if self.tokens >= 1:
                self.tokens -= 1
                return True
            return False


def _fault(texto: str) -> Response:
    xml = (f'<?xml version="1.0" encoding="UTF-8"?><soapenv:Envelope {NS}><soapenv:Body><soapenv:Fault>'
           f"<faultcode>soapenv:Server</faultcode><faultstring>{texto}</faultstring></soapenv:Fault></soapenv:Body></soapenv:Envelope>")
    return Response(content=xml, status_code=500, media_type="text/xml")


class Transferencia(BaseModel):
    idempotency_key: str
    proveedor: str
    cuenta: str
    monto_usd: float
    callback_url: str | None = None


class Notificacion(BaseModel):
    destino: str
    plantilla: str
    mensaje: str


class Imagen(BaseModel):
    imagen_base64: str


class Biometria(BaseModel):
    documento_numero: str
    imagen_base64: str | None = None


class ControlBuro(BaseModel):
    modo: str
    latencia_min_s: float | None = None
    latencia_max_s: float | None = None


def create_app(config: Config | None = None) -> FastAPI:
    config = config or Config()
    app = FastAPI(title="NeoLend - simulador de servicios externos", version="1.0.0")
    est = {"buro_modo": config.buro_modo, "latencia": MODOS_LATENCIA.get(config.buro_modo, (0.05, 0.15)),
           "consultas_buro": 0, "faults_buro": 0, "rechazos_limite": 0}
    cubeta = Cubeta(config.limite_buro_por_s)
    transferencias: dict[str, dict] = {}
    por_referencia: dict[str, dict] = {}
    notificaciones: list[dict] = []
    reportes_buro: list[dict] = []
    reportes_regulador: list[dict] = []
    app.state.estado = est

    async def demora(rango):
        await asyncio.sleep(random.uniform(*rango))

    @app.get("/salud")
    def salud():
        return {"servicio": "simulador", "estado": "ok"}

    # ---------------- Buró (SOAP, mainframe) ----------------
    @app.post("/v1/buro/consulta")
    async def buro(request: Request):
        cuerpo = (await request.body()).decode("utf-8", errors="ignore")
        m = re.search(r"<(?:\w+:)?documento>\s*(\d{6,12})\s*</(?:\w+:)?documento>", cuerpo)
        if not m:
            return _fault("SOLICITUD_MAL_FORMADA")
        if not cubeta.tomar():
            est["rechazos_limite"] += 1
            return _fault("LIMITE_CONSULTAS_EXCEDIDO")
        est["consultas_buro"] += 1
        doc = m.group(1)
        if est["buro_modo"] == "caido":
            await asyncio.sleep(0.2)
            est["faults_buro"] += 1
            return _fault("SERVICIO_NO_DISPONIBLE")
        await demora(est["latencia"])
        b = perfil_externo(doc)["externo"]["buro"]
        if b.get("comportamiento") == "FALLA":
            est["faults_buro"] += 1
            return _fault("SERVICIO_NO_DISPONIBLE")
        if b.get("comportamiento") == "LENTO":
            await asyncio.sleep(12)
        if b["encontrado"]:
            det = (f"<bur:encontrado>true</bur:encontrado><bur:puntaje>{b['puntaje']}</bur:puntaje>"
                   f"<bur:morasUltimos12Meses>{b['moras_12m']}</bur:morasUltimos12Meses>"
                   f"<bur:deudaTotalUsd>{b['deuda_total_usd']:.2f}</bur:deudaTotalUsd>")
        else:
            det = "<bur:encontrado>false</bur:encontrado>"
        xml = (f'<?xml version="1.0" encoding="UTF-8"?><soapenv:Envelope {NS}><soapenv:Body><bur:ConsultarHistorialResponse>'
               f"<bur:documento>{doc}</bur:documento>{det}</bur:ConsultarHistorialResponse></soapenv:Body></soapenv:Envelope>")
        return Response(content=xml, media_type="text/xml")

    @app.post("/v1/control/buro")
    def control_buro(c: ControlBuro):
        if c.modo not in ("normal", "rapido", "lento", "realista", "caido"):
            return JSONResponse(status_code=422, content={"error": {"codigo": "MODO_INVALIDO", "mensaje": c.modo}})
        est["buro_modo"] = c.modo
        lat = MODOS_LATENCIA.get(c.modo, (0.05, 0.15))
        est["latencia"] = (c.latencia_min_s or lat[0], c.latencia_max_s or lat[1])
        return control_estado()

    @app.get("/v1/control/estado")
    def control_estado():
        return {"buro_modo": est["buro_modo"], "latencia_s": list(est["latencia"]), "consultas_buro": est["consultas_buro"],
                "faults_buro": est["faults_buro"], "rechazos_limite": est["rechazos_limite"],
                "notificaciones": len(notificaciones), "transferencias": len(transferencias)}

    # ---------------- Fuentes alternativas ----------------
    @app.get("/v1/servicios-publicos/{doc}")
    async def servicios(doc: str):
        await demora(config.latencia_otros)
        return {"documento_numero": doc, **perfil_externo(doc)["externo"]["servicios_publicos"]}

    @app.get("/v1/billeteras/{doc}/resumen")
    async def billeteras(doc: str):
        await demora(config.latencia_otros)
        return {"documento_numero": doc, **perfil_externo(doc)["externo"]["billetera"]}

    @app.get("/v1/ecommerce/{doc}/resumen")
    async def ecommerce(doc: str):
        await demora(config.latencia_otros)
        return {"documento_numero": doc, **perfil_externo(doc)["externo"]["ecommerce"]}

    # ---------------- Identidad (registro nacional, dentro del país) ----------------
    @app.post("/v1/identidad/ocr")
    async def ocr(img: Imagen):
        await demora(config.latencia_otros)
        doc = extraer_documento_de_imagen(img.imagen_base64)
        if not doc:
            return {"legible": False, "documento_numero": None, "nombre_completo": None, "fecha_nacimiento": None}
        p = perfil_externo(doc)
        return {"legible": True, "documento_numero": doc, "nombre_completo": p["nombre_completo"], "fecha_nacimiento": p["fecha_nacimiento"]}

    @app.post("/v1/identidad/biometria")
    async def biometria(b: Biometria):
        await demora(config.latencia_otros)
        return {"documento_numero": b.documento_numero, "calidad": 0.97,
                "plantilla_biometrica": perfil_externo(b.documento_numero)["externo"]["identidad"]["plantilla_biometrica"]}

    # ---------------- Rieles de pago ----------------
    def _transferir(riel: str, t: Transferencia, prefijo: str, background: bool):
        clave = f"{riel}:{t.idempotency_key}"
        if clave in transferencias:
            return transferencias[clave]
        if "FALLA" in t.cuenta.upper():
            return JSONResponse(status_code=502, content={"error": {"codigo": "RIEL_NO_DISPONIBLE", "mensaje": f"{riel} rechazó la cuenta"}})
        ref = f"{prefijo}-{uuid.uuid4().hex[:8].upper()}"
        r = {"referencia": ref, "estado": "COMPLETADA", "riel": riel, "monto_usd": t.monto_usd, "procesada_en": ahora_iso()}
        if riel == "corresponsal":
            r["codigo_retiro"] = f"{int(hashlib.sha256(t.idempotency_key.encode()).hexdigest(), 16) % 1000000:06d}"
            r["vence_en"] = a_iso(ahora_dt() + timedelta(hours=72))
        if background and t.callback_url:
            r["estado"] = "PROCESANDO"
        transferencias[clave] = r
        por_referencia[ref] = r
        return r

    async def _callback(url: str, r: dict, key: str):
        await asyncio.sleep(config.callback_espera_s)
        r["estado"] = "COMPLETADA"
        try:
            async with httpx.AsyncClient() as c:
                await c.post(url, json={"referencia": r["referencia"], "estado": "COMPLETADA", "idempotency_key": key}, timeout=5)
        except httpx.HTTPError:
            pass  # la conciliación lo resolverá

    @app.post("/v1/rieles/billetera/transferencias")
    async def riel_billetera(t: Transferencia):
        await demora(config.latencia_otros)
        return _transferir("billetera", t, "BIL", False)

    @app.post("/v1/rieles/banco/transferencias")
    async def riel_banco(t: Transferencia):
        await demora(config.latencia_otros)
        r = _transferir("banco", t, "ACH", True)
        if isinstance(r, dict) and r["estado"] == "PROCESANDO" and t.callback_url:
            asyncio.create_task(_callback(t.callback_url, r, t.idempotency_key))
        return r

    @app.post("/v1/rieles/corresponsal/ordenes-retiro")
    async def riel_corresponsal(t: Transferencia):
        await demora(config.latencia_otros)
        return _transferir("corresponsal", t, "COR", False)

    @app.get("/v1/rieles/{riel}/transferencias/{referencia}")
    def estado_transferencia(riel: str, referencia: str):
        r = por_referencia.get(referencia)
        if not r or r["riel"] != riel:
            return JSONResponse(status_code=404, content={"error": {"codigo": "NO_ENCONTRADA", "mensaje": referencia}})
        return r

    # ---------------- Mensajería ----------------
    @app.post("/v1/notificaciones/{canal}")
    async def notificar(canal: str, n: Notificacion):
        canal = canal.upper()
        if canal not in ("WHATSAPP", "SMS", "EMAIL"):
            return JSONResponse(status_code=422, content={"error": {"codigo": "CANAL_INVALIDO", "mensaje": canal}})
        await demora(config.latencia_otros)
        r = {"notificacion_id": f"NOT-{uuid.uuid4().hex[:8]}", "canal": canal, "estado": "ENVIADO", "enviado_en": ahora_iso(), **n.model_dump()}
        notificaciones.append(r)
        return {"notificacion_id": r["notificacion_id"], "estado": "ENVIADO"}

    @app.get("/v1/notificaciones")
    def listar_notificaciones(destino: str | None = None, limite: int = 200):
        xs = [n for n in notificaciones if not destino or n["destino"] == destino]
        return xs[-limite:]

    # ---------------- Reportes ----------------
    @app.post("/v1/buro/reportes")
    async def reporte_buro(request: Request):
        cuerpo = await request.json()
        acuse = f"BURO-ACK-{uuid.uuid4().hex[:8].upper()}"
        reportes_buro.append({"acuse": acuse, "periodo": cuerpo.get("periodo"), "recibidos": len(cuerpo.get("registros", [])), "recibido_en": ahora_iso()})
        return {"acuse": acuse, "recibidos": len(cuerpo.get("registros", []))}

    @app.get("/v1/buro/reportes")
    def listar_reportes_buro():
        return reportes_buro

    @app.post("/v1/regulador/reportes")
    async def reporte_regulador(request: Request):
        cuerpo = await request.json()
        acuse = f"SUP-ACK-{uuid.uuid4().hex[:8].upper()}"
        reportes_regulador.append({"acuse": acuse, "periodo": cuerpo.get("periodo"), "tipo": cuerpo.get("tipo"),
                                   "con_firma": bool(cuerpo.get("firma")), "recibido_en": ahora_iso()})
        return {"acuse": acuse, "recibido_en": ahora_iso()}

    @app.get("/v1/regulador/reportes")
    def listar_reportes_regulador():
        return reportes_regulador

    return app
