import pytest
from fastapi.testclient import TestClient

from neolend_common.bus import BusEnMemoria
from neolend_common.ids import nuevo_id
from fraude.config import Config
from fraude.main import create_app


@pytest.fixture
def bus():
    return BusEnMemoria()


@pytest.fixture
def config(tmp_path):
    return Config(db_path=str(tmp_path / "test.db"), dir_datos=str(tmp_path), modo_externos="fake",
                  bus_url="", procesamiento_sincrono=True,
                  intervalo_fondo_s=0, sinteticas=0)


@pytest.fixture
def cliente(config, bus):
    app = create_app(config, bus=bus)
    with TestClient(app) as c:
        yield c


def verificar(cliente, documento, telefono=None, **extra):
    r = cliente.post("/v1/verificaciones", json={"solicitud_id": nuevo_id("SOL"), "documento_numero": documento,
                                                 "telefono": telefono or f"+591{documento}", **extra})
    assert r.status_code == 200, r.text
    return r.json()
