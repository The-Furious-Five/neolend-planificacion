"""Avisos a los clientes SSE. Los eventos se procesan en hilos; las conexiones viven en el bucle asyncio."""
import asyncio
import threading


class Notificador:
    def __init__(self):
        self._lock = threading.Lock()
        self._clientes: dict[asyncio.Event, asyncio.AbstractEventLoop] = {}

    @property
    def total(self) -> int:
        return len(self._clientes)

    def suscribir(self) -> asyncio.Event:
        """Un asyncio.Event por cliente: varios cambios seguidos se funden en un solo envío con lo último."""
        aviso = asyncio.Event()
        with self._lock:
            self._clientes[aviso] = asyncio.get_running_loop()
        return aviso

    def desuscribir(self, aviso: asyncio.Event) -> None:
        with self._lock:
            self._clientes.pop(aviso, None)

    def notificar(self) -> None:
        with self._lock:
            clientes = list(self._clientes.items())
        for aviso, bucle in clientes:
            try:
                bucle.call_soon_threadsafe(aviso.set)
            except RuntimeError:  # bucle cerrado
                self.desuscribir(aviso)
