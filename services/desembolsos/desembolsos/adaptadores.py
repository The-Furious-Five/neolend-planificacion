"""Rieles de pago: modo fake (en proceso) y http (simulador, contracts/apis/simulador.md)."""
import secrets
import uuid
from datetime import timedelta

import httpx

from neolend_common.tiempo import a_iso, ahora_dt

RUTAS = {
    "BILLETERA": "/v1/rieles/billetera/transferencias",
    "BANCO": "/v1/rieles/banco/transferencias",
    "CORRESPONSAL": "/v1/rieles/corresponsal/ordenes-retiro",
}
PREFIJO_REF = {"BILLETERA": "BIL", "BANCO": "ACH", "CORRESPONSAL": "COR"}


class ErrorRiel(Exception):
    """El riel no pudo ejecutar la operación (cuenta FALLA, 5xx, red...)."""


class RielesFake:
    """Mismo comportamiento que el simulador: cuenta con 'FALLA' -> error; misma idempotency_key -> misma respuesta.
    BANCO con callback_url responde PROCESANDO; el estado final se obtiene con consultar_banco (no hay callback real)."""

    def __init__(self):
        self.respuestas: dict = {}
        self.banco: dict = {}

    def transferir(self, canal, proveedor, cuenta, monto_usd, idempotency_key, callback_url=None) -> dict:
        if "FALLA" in cuenta:
            raise ErrorRiel("RIEL_NO_DISPONIBLE")
        clave = (canal, idempotency_key)
        if clave not in self.respuestas:
            ref = f"{PREFIJO_REF[canal]}-{uuid.uuid4().hex[:8]}"
            r = {"referencia": ref, "estado": "COMPLETADA"}
            if canal == "CORRESPONSAL":
                r = {"referencia": ref, "codigo_retiro": f"{secrets.randbelow(10 ** 6):06d}",
                     "vence_en": a_iso(ahora_dt() + timedelta(hours=72))}
            elif canal == "BANCO" and callback_url:
                r["estado"] = "PROCESANDO"
                self.banco[ref] = {"referencia": ref, "estado": "COMPLETADA"}
            self.respuestas[clave] = r
        return dict(self.respuestas[clave])

    def consultar_banco(self, referencia: str) -> dict:
        if referencia not in self.banco:
            raise ErrorRiel("REFERENCIA_DESCONOCIDA")
        return dict(self.banco[referencia])


class RielesHttp:
    def __init__(self, simulador_url: str, timeout: float = 5.0):
        self.url = simulador_url.rstrip("/")
        self.timeout = timeout

    def _pedir(self, metodo, ruta, **kw) -> dict:
        try:
            r = httpx.request(metodo, self.url + ruta, timeout=self.timeout, **kw)
        except httpx.HTTPError as e:
            raise ErrorRiel(f"RED: {e}") from e
        if r.status_code >= 300:
            try:
                codigo = r.json()["error"]["codigo"]
            except Exception:
                codigo = f"HTTP_{r.status_code}"
            raise ErrorRiel(codigo)
        return r.json()

    def transferir(self, canal, proveedor, cuenta, monto_usd, idempotency_key, callback_url=None) -> dict:
        cuerpo = {"idempotency_key": idempotency_key, "proveedor": proveedor, "cuenta": cuenta, "monto_usd": monto_usd}
        if callback_url:
            cuerpo["callback_url"] = callback_url
        return self._pedir("POST", RUTAS[canal], json=cuerpo)

    def consultar_banco(self, referencia: str) -> dict:
        return self._pedir("GET", f"/v1/rieles/banco/transferencias/{referencia}")


def crear_rieles(config):
    return RielesHttp(config.simulador_url) if config.modo_externos == "http" else RielesFake()
