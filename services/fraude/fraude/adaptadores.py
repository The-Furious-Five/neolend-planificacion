"""Registro nacional de identidad (dentro del país, ADR-009): modo fake (en proceso) y http (simulador)."""
import httpx

from neolend_common.personas import extraer_documento_de_imagen, perfil_externo


class IdentidadNoDisponible(Exception):
    """El registro de identidad no respondió. El mensaje nunca incluye biometría."""


class IdentidadFake:
    def biometria(self, documento: str) -> list[float]:
        return perfil_externo(documento)["externo"]["identidad"]["plantilla_biometrica"]

    def documento_en_imagen(self, imagen_base64: str) -> str | None:
        return extraer_documento_de_imagen(imagen_base64)

    def cerrar(self) -> None:
        pass


class IdentidadHttp:
    def __init__(self, url: str, timeout: float, transport=None):
        self._http = httpx.Client(base_url=url.rstrip("/"), timeout=timeout, transport=transport)

    def _post(self, ruta: str, cuerpo: dict) -> dict:
        try:
            r = self._http.post(ruta, json=cuerpo)
            r.raise_for_status()
            return r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise IdentidadNoDisponible(f"{ruta}: {type(e).__name__}") from None

    def biometria(self, documento: str) -> list[float]:
        r = self._post("/v1/identidad/biometria", {"documento_numero": documento})
        try:
            return [float(x) for x in r["plantilla_biometrica"]]
        except (KeyError, TypeError, ValueError):
            raise IdentidadNoDisponible("/v1/identidad/biometria: respuesta inválida") from None

    def documento_en_imagen(self, imagen_base64: str) -> str | None:
        r = self._post("/v1/identidad/ocr", {"imagen_base64": imagen_base64})
        return r.get("documento_numero") if r.get("legible") else None

    def cerrar(self) -> None:
        self._http.close()


def crear_identidad(config):
    if config.modo_externos == "http":
        return IdentidadHttp(config.simulador_url, config.timeout_externos_s)
    return IdentidadFake()
