"""SSE con un uvicorn real en un puerto libre: TestClient no entrega una respuesta infinita hasta que termina."""
import json
import threading
import time

import httpx
import pytest
import uvicorn

from inversionistas.main import create_app
from neolend_common.eventos import ejemplo


def esperar(condicion, timeout=10):
    fin = time.time() + timeout
    while not condicion():
        assert time.time() < fin, "tiempo agotado"
        time.sleep(0.05)


@pytest.fixture
def servidor(config, bus):
    config.latido_sse_s = 0.3
    app = create_app(config, bus=bus)
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error", timeout_graceful_shutdown=1))
    hilo = threading.Thread(target=srv.run, daemon=True)
    hilo.start()
    esperar(lambda: srv.started)
    yield app, f"http://127.0.0.1:{srv.servers[0].sockets[0].getsockname()[1]}"
    srv.should_exit = True
    hilo.join(5)


def siguiente_metricas(lineas):
    for linea in lineas:
        if linea == "event: metricas":
            return json.loads(next(lineas).removeprefix("data: "))
    raise AssertionError("el stream terminó")


def test_stream_emite_al_conectar_en_cada_cambio_y_libera_al_salir(servidor):
    app, url = servidor
    with httpx.stream("GET", f"{url}/v1/stream", timeout=10) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        lineas = r.iter_lines()
        assert siguiente_metricas(lineas)["cartera_vigente_usd"] == 0
        assert next(x for x in lineas if x) == ": latido"
        for tipo in ("CreditoAprobado", "DesembolsoRealizado"):
            assert httpx.post(f"{url}/v1/eventos/entrantes", json=ejemplo(tipo), timeout=10).status_code == 200
        recibidas = [siguiente_metricas(lineas)]
        while recibidas[-1]["cartera_vigente_usd"] != 300:
            assert len(recibidas) < 3
            recibidas.append(siguiente_metricas(lineas))
        assert app.state.notificador.total == 1
    esperar(lambda: app.state.notificador.total == 0)
