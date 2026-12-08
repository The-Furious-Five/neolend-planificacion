import json

import httpx
import pytest
from fastapi.testclient import TestClient

from bus.main import Config, create_app
from neolend_common.eventos import ejemplo, nuevo_evento


class Destino:
    def __init__(self, codigo=200):
        self.codigo, self.recibidos = codigo, []

    def __call__(self, request: httpx.Request):
        self.recibidos.append((str(request.url), json.loads(request.content)))
        return httpx.Response(self.codigo, json={})


@pytest.fixture
def armar(tmp_path):
    def _armar(codigo=200, **kw):
        destino = Destino(codigo)
        app = create_app(Config(db_path=str(tmp_path / "bus.db"), entregar=False, **kw), transporte=httpx.MockTransport(destino))
        return TestClient(app), app, destino
    return _armar


def test_publicar_valido_e_idempotente(armar):
    c, app, _ = armar()
    e = ejemplo("CreditoAprobado")
    r1 = c.post("/v1/eventos", json=e); r2 = c.post("/v1/eventos", json=e)
    assert r1.status_code == 201 and r2.status_code == 200 and r2.json()["duplicado"]
    assert len(c.get("/v1/eventos").json()) == 1


def test_publicar_invalido_400(armar):
    c, _, _ = armar()
    e = ejemplo("CreditoAprobado"); e["datos"]["monto_usd"] = "mucho"
    assert c.post("/v1/eventos", json=e).status_code == 400


def test_entrega_a_suscriptores_en_orden(armar):
    c, app, destino = armar()
    c.post("/v1/eventos", json=ejemplo("CreditoAprobado"))
    c.post("/v1/eventos", json=ejemplo("DesembolsoRealizado"))
    rep = app.state.repartidor
    while rep.entregar_una("inversionistas"):
        pass
    tipos = [b["tipo"] for u, b in destino.recibidos if ":8006" in u]
    assert tipos == ["CreditoAprobado", "DesembolsoRealizado"]
    assert rep.entregar_una("auditoria") and any(":8008/v1/eventos/entrantes" in u for u, _ in destino.recibidos)


def test_4xx_va_a_dlq_y_se_puede_reintentar(armar):
    c, app, _ = armar(codigo=422)
    c.post("/v1/eventos", json=ejemplo("CreditoAprobado"))
    app.state.repartidor.entregar_una("desembolsos")
    assert c.get("/v1/entregas", params={"estado": "FALLIDA", "suscriptor": "desembolsos"}).json()
    assert c.post("/v1/entregas/reintentar", params={"suscriptor": "desembolsos"}).json()["reencoladas"] == 1


def test_5xx_reintenta_sin_perder(armar):
    c, app, _ = armar(codigo=503)
    c.post("/v1/eventos", json=ejemplo("CreditoAprobado"))
    with pytest.raises(httpx.HTTPError):
        app.state.repartidor.entregar_una("desembolsos")
    pend = c.get("/v1/entregas", params={"estado": "PENDIENTE", "suscriptor": "desembolsos"}).json()
    assert pend and pend[0]["intentos"] == 1


def test_filtro_por_correlacion(armar):
    c, _, _ = armar()
    e = nuevo_evento("CursoCompletado", "educacion", ejemplo("CursoCompletado")["datos"], correlacion_id="10000006")
    c.post("/v1/eventos", json=e); c.post("/v1/eventos", json=ejemplo("CreditoAprobado"))
    assert [x["tipo"] for x in c.get("/v1/eventos", params={"correlacion_id": "10000006"}).json()] == ["CursoCompletado"]


def test_replicacion_marca_pendiente_solo_eventos_locales(armar):
    c, app, _ = armar(bus_par_url="http://localhost:9000")
    c.post("/v1/eventos", json=ejemplo("CreditoAprobado"))
    c.post("/v1/eventos", json={**ejemplo("DesembolsoRealizado")}, headers={"X-Replicado": "1"})
    est = c.get("/v1/estadisticas").json()
    assert est["replicacion"] == [{"estado": "PENDIENTE", "n": 1}]


def test_404_consumidor_no_implementado_se_reintenta(armar):
    c, app, _ = armar(codigo=404)
    c.post("/v1/eventos", json=ejemplo("CreditoAprobado"))
    with pytest.raises(httpx.HTTPError):
        app.state.repartidor.entregar_una("desembolsos")
    assert c.get("/v1/entregas", params={"estado": "PENDIENTE", "suscriptor": "desembolsos"}).json()
