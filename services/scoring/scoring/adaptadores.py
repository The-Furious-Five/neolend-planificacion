"""Adaptadores de las fuentes externas del scoring (modo "fake" en proceso y modo "http" contra el simulador).
- AdaptadorBuroSOAP: buró nacional (SOAP/XML, ver contracts/apis/simulador.md).
- AdaptadorFuentes: servicios públicos, billeteras y e-commerce (REST JSON).
Todos son async para poder consultarse en paralelo con asyncio.gather."""
import asyncio
import xml.etree.ElementTree as ET

import httpx

from neolend_common.personas import perfil_externo

NS_SOAP = "http://schemas.xmlsoap.org/soap/envelope/"
NS_BUR = "http://buro.example/consulta"


class ErrorFuente(Exception):
    """Una fuente externa no respondió correctamente."""


class ErrorBuro(ErrorFuente):
    """El buró devolvió un SOAP Fault, un HTTP de error o un XML inválido."""


# ---------------------------------------------------------------- SOAP del buró
def construir_peticion_soap(documento: str) -> str:
    return (f'<soapenv:Envelope xmlns:soapenv="{NS_SOAP}" xmlns:bur="{NS_BUR}">'
            f"<soapenv:Body><bur:ConsultarHistorial><bur:documento>{documento}</bur:documento>"
            "</bur:ConsultarHistorial></soapenv:Body></soapenv:Envelope>")


def parsear_respuesta_soap(xml: str) -> dict:
    """XML del buró -> {"documento", "encontrado", "puntaje", "moras_12m", "deuda_total_usd"}.
    Lanza ErrorBuro si es un Fault o si el XML no tiene la respuesta esperada."""
    try:
        raiz = ET.fromstring(xml)
    except ET.ParseError as e:
        raise ErrorBuro(f"XML inválido: {e}") from e
    fault = raiz.find(f".//{{{NS_SOAP}}}Fault")
    if fault is None:
        fault = raiz.find(".//Fault")
    if fault is not None:
        texto = fault.findtext("faultstring") or fault.findtext(f"{{{NS_SOAP}}}faultstring") or "FAULT"
        raise ErrorBuro(texto.strip())
    resp = raiz.find(f".//{{{NS_BUR}}}ConsultarHistorialResponse")
    if resp is None:
        raise ErrorBuro("respuesta SOAP sin ConsultarHistorialResponse")

    def campo(nombre):
        t = resp.findtext(f"{{{NS_BUR}}}{nombre}")
        return t.strip() if t is not None else None

    encontrado = (campo("encontrado") or "false").lower() == "true"
    r = {"documento": campo("documento"), "encontrado": encontrado}
    if encontrado:
        r["puntaje"] = int(campo("puntaje"))
        r["moras_12m"] = int(campo("morasUltimos12Meses") or 0)
    deuda = campo("deudaTotalUsd")
    r["deuda_total_usd"] = float(deuda) if deuda is not None else 0.0
    return r


class AdaptadorBuroSOAP:
    """Cliente del buró. `llamadas` cuenta las consultas reales (sirve para probar la caché)."""

    def __init__(self, modo: str = "fake", simulador_url: str = "http://localhost:8009", timeout_s: float = 20.0):
        self.modo = modo
        self.url = simulador_url.rstrip("/")
        self.timeout_s = timeout_s
        self.llamadas = 0
        self.caido = False           # solo modo fake: simula el buró caído
        self.latencia_s = 0.0        # solo modo fake: simula latencia

    async def consultar(self, documento: str) -> dict:
        self.llamadas += 1
        if self.modo == "http":
            return await self._consultar_http(documento)
        if self.latencia_s:
            await asyncio.sleep(self.latencia_s)
        buro = perfil_externo(documento)["externo"]["buro"]
        if self.caido or buro.get("comportamiento") == "FALLA":
            raise ErrorBuro("SERVICIO_NO_DISPONIBLE")
        r = {"documento": documento, "encontrado": bool(buro["encontrado"]),
             "deuda_total_usd": float(buro.get("deuda_total_usd") or 0.0)}
        if r["encontrado"]:
            r["puntaje"] = int(buro["puntaje"])
            r["moras_12m"] = int(buro.get("moras_12m") or 0)
        return r

    async def _consultar_http(self, documento: str) -> dict:
        try:
            async with httpx.AsyncClient(timeout=self.timeout_s) as c:
                resp = await c.post(f"{self.url}/v1/buro/consulta", content=construir_peticion_soap(documento),
                                    headers={"Content-Type": "text/xml; charset=utf-8"})
        except httpx.HTTPError as e:
            raise ErrorBuro(f"buró no disponible: {e!r}") from e
        return parsear_respuesta_soap(resp.text)


# ---------------------------------------------------------------- fuentes REST
class AdaptadorFuentes:
    """Servicios públicos, billeteras y e-commerce. `fallar` (modo fake) fuerza errores por fuente."""

    def __init__(self, modo: str = "fake", simulador_url: str = "http://localhost:8009", timeout_s: float = 5.0):
        self.modo = modo
        self.url = simulador_url.rstrip("/")
        self.timeout_s = timeout_s
        self.fallar: set[str] = set()

    async def _get(self, fuente: str, ruta: str, documento: str, clave_fake: str) -> dict:
        if self.modo == "http":
            try:
                async with httpx.AsyncClient(timeout=self.timeout_s) as c:
                    r = await c.get(f"{self.url}{ruta}")
                if r.status_code != 200:
                    raise ErrorFuente(f"{fuente}: HTTP {r.status_code}")
                return r.json()
            except httpx.HTTPError as e:
                raise ErrorFuente(f"{fuente}: {e!r}") from e
        if fuente in self.fallar:
            raise ErrorFuente(f"{fuente}: falla simulada")
        return {"documento_numero": documento, **perfil_externo(documento)["externo"][clave_fake]}

    async def servicios_publicos(self, documento: str) -> dict:
        return await self._get("SERVICIOS_PUBLICOS", f"/v1/servicios-publicos/{documento}", documento, "servicios_publicos")

    async def billetera(self, documento: str) -> dict:
        return await self._get("BILLETERAS", f"/v1/billeteras/{documento}/resumen", documento, "billetera")

    async def ecommerce(self, documento: str) -> dict:
        return await self._get("ECOMMERCE", f"/v1/ecommerce/{documento}/resumen", documento, "ecommerce")
