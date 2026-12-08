"""Clientes externos. Modo "fake" (en proceso) y modo "http" (simulador / otros servicios)."""
import logging

import httpx

from neolend_common.ids import nuevo_id
from neolend_common.personas import perfil_externo

log = logging.getLogger("cobranza.adaptadores")


class ExternoNoDisponible(Exception):
    pass


class Externos:
    def __init__(self, config):
        self.config = config
        self.fake = config.modo_externos != "http"
        self.notificaciones: list[dict] = []  # lo enviado en modo fake (para pruebas)
        self.reportes_buro: list[dict] = []
        # Datos del crédito en modo fake: SPEC §1 (tasa 0,02 y plazo 6). Las pruebas pueden cambiarlos.
        self.solicitud_fake = {"tasa_mensual": 0.02, "plazo_meses": 6, "documento_numero": "10000001", "banda": "A"}

    def datos_solicitud(self, solicitud_id: str) -> dict:
        """{tasa_mensual, plazo_meses, documento_numero, banda}. Lanza ExternoNoDisponible si no se puede obtener."""
        if self.fake:
            return dict(self.solicitud_fake)
        try:
            r = httpx.get(f"{self.config.solicitudes_url}/v1/solicitudes/{solicitud_id}", timeout=5)
            r.raise_for_status()
            s = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise ExternoNoDisponible(f"solicitudes: {e}") from e
        if s.get("tasa_mensual") is None or not s.get("documento_numero"):
            raise ExternoNoDisponible(f"solicitud {solicitud_id} sin tasa o documento")
        return {"tasa_mensual": s["tasa_mensual"], "plazo_meses": s["plazo_meses"],
                "documento_numero": s["documento_numero"], "banda": s.get("banda")}

    def notificar(self, canal: str, documento_numero: str, plantilla: str, mensaje: str) -> str:
        """Devuelve 'ENVIADO' o 'FALLIDO'."""
        p = perfil_externo(documento_numero)
        destino = p["email"] if canal == "EMAIL" else p["telefono"]
        cuerpo = {"destino": destino, "plantilla": plantilla, "mensaje": mensaje}
        if self.fake:
            self.notificaciones.append({"canal": canal, **cuerpo, "notificacion_id": nuevo_id("NOT")})
            return "ENVIADO"
        try:
            r = httpx.post(f"{self.config.simulador_url}/v1/notificaciones/{canal.lower()}", json=cuerpo, timeout=5)
            r.raise_for_status()
            return r.json().get("estado", "ENVIADO")
        except (httpx.HTTPError, ValueError) as e:
            log.error("notificación %s falló: %s", canal, e)
            return "FALLIDO"

    def enviar_reporte_buro(self, periodo: str, registros: list[dict]) -> str | None:
        """Devuelve el acuse del buró o None si no respondió."""
        if self.fake:
            self.reportes_buro.append({"periodo": periodo, "registros": registros})
            return f"BURO-ACK-{len(self.reportes_buro):06d}"
        try:
            r = httpx.post(f"{self.config.simulador_url}/v1/buro/reportes", json={"periodo": periodo, "registros": registros}, timeout=10)
            r.raise_for_status()
            return r.json().get("acuse")
        except (httpx.HTTPError, ValueError) as e:
            log.error("buró no recibió el reporte: %s", e)
            return None
