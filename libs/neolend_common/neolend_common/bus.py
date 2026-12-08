"""Clientes del bus de eventos.
- ClienteBus: publica por HTTP en el bus (plataforma/bus). Si bus_url es "" -> no publica (modo aislado).
- BusEnMemoria: para pruebas; guarda los eventos publicados.
La publicación NUNCA debe tumbar una petición de negocio: ClienteBus.publicar devuelve False si falla.
(Para garantía de entrega usa una tabla outbox y reintenta; ver ADR-006.)"""
import logging

import httpx

from .eventos import validar_evento

log = logging.getLogger("neolend.bus")


class ClienteBus:
    def __init__(self, bus_url: str, timeout: float = 3.0, validar: bool = True):
        self.bus_url = (bus_url or "").rstrip("/")
        self.timeout = timeout
        self.validar = validar
        self.publicados: list[dict] = []

    def publicar(self, evento: dict) -> bool:
        if self.validar:
            validar_evento(evento)
        self.publicados.append(evento)
        if not self.bus_url:
            log.info("bus aislado: %s %s", evento["tipo"], evento["evento_id"])
            return True
        try:
            r = httpx.post(f"{self.bus_url}/v1/eventos", json=evento, timeout=self.timeout)
            if r.status_code >= 300:
                log.error("bus rechazó %s: %s %s", evento["tipo"], r.status_code, r.text[:300])
                return False
            return True
        except httpx.HTTPError as e:
            log.error("bus no disponible (%s): %s", evento["tipo"], e)
            return False


class BusEnMemoria(ClienteBus):
    """Bus falso para pruebas: valida y guarda."""

    def __init__(self, validar: bool = True):
        super().__init__("", validar=validar)

    @property
    def eventos(self) -> list[dict]:
        return self.publicados

    def de_tipo(self, tipo: str) -> list[dict]:
        return [e for e in self.publicados if e["tipo"] == tipo]

    def limpiar(self) -> None:
        self.publicados.clear()
