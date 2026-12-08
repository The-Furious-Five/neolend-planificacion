import pytest
from fastapi.testclient import TestClient

from neolend_common.bus import BusEnMemoria
from inversionistas.config import Config
from inversionistas.main import create_app


@pytest.fixture
def bus():
    return BusEnMemoria()


@pytest.fixture
def config(tmp_path):
    return Config(db_path=str(tmp_path / "test.db"), dir_datos=str(tmp_path), modo_externos="fake",
                  bus_url="", procesamiento_sincrono=True)


@pytest.fixture
def cliente(config, bus):
    app = create_app(config, bus=bus)
    with TestClient(app) as c:
        yield c
