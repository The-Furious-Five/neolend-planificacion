"""Adaptadores externos del servicio de auditoría.

- Claves públicas del motor de scoring (con caché; en modo `fake` usa el vector de prueba).
- Envío del reporte mensual al simulador del regulador.
"""
from __future__ import annotations

import time

import httpx

from neolend_common.contratos import cargar_json
from neolend_common.tiempo import ahora_iso

from .config import Config


class ClienteClavesScoring:
    """Obtiene {clave_id: clave_publica_b64} del scoring y las cachea."""

    def __init__(self, config: Config, http_get=None, segundos_cache: int | None = None):
        self.config = config
        self._http_get = http_get or httpx.get
        self._segundos_cache = segundos_cache if segundos_cache is not None else config.scoring_cache_segundos
        self._cache: dict[str, str] = {}
        self._obtenido_en = 0.0
        self.ultimo_error: str | None = None

    def _desde_vector(self) -> dict[str, str]:
        vector = cargar_json("firma/vector_prueba.json")
        return {vector["clave_id"]: vector["clave_publica_b64"]}

    def obtener(self, forzar: bool = False) -> dict[str, str]:
        if self.config.claves_scoring:
            return dict(self.config.claves_scoring)
        if self.config.modo_externos == "fake":
            self._cache = self._desde_vector()
            return dict(self._cache)
        ahora = time.time()
        if not forzar and self._cache and (ahora - self._obtenido_en) < self._segundos_cache:
            return dict(self._cache)
        try:
            r = self._http_get(f"{self.config.scoring_url.rstrip('/')}/v1/claves-publicas", timeout=3.0)
            if r.status_code != 200:
                raise RuntimeError(f"scoring respondió {r.status_code}")
            claves = r.json().get("claves", [])
            self._cache = {c["clave_id"]: c["clave_publica_b64"] for c in claves}
            self._obtenido_en = ahora
            self.ultimo_error = None
        except Exception as e:  # sin scoring, la firma queda CLAVE_NO_DISPONIBLE
            self.ultimo_error = str(e)
            if not self._cache:
                try:
                    self._cache = self._desde_vector()
                except Exception:
                    self._cache = {}
        return dict(self._cache)


def enviar_reporte_regulador(config: Config, reporte: dict, http_post=None, timeout: float = 5.0) -> dict:
    """Envía el reporte firmado al simulador (POST /v1/regulador/reportes) y devuelve el acuse."""
    payload = {
        "periodo": reporte["periodo"],
        "tipo": "SUPERINTENDENCIA",
        "contenido": reporte,
        "firma": reporte["firma"],
    }
    if config.modo_externos == "fake":
        return {"acuse": f"SUP-ACK-FAKE-{reporte['periodo']}", "recibido_en": ahora_iso(),
                "firma": reporte["firma"]}
    post = http_post or httpx.post
    r = post(f"{config.simulador_url.rstrip('/')}/v1/regulador/reportes", json=payload, timeout=timeout)
    if r.status_code >= 300:
        raise RuntimeError(f"el regulador rechazó el reporte: HTTP {r.status_code} {r.text[:200]}")
    return r.json()
