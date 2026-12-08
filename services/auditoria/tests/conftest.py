import pytest
from fastapi.testclient import TestClient

from neolend_common.bus import BusEnMemoria
from neolend_common.contratos import cargar_json
from neolend_common.cripto import CifradorAES, Firmador
from auditoria.config import Config
from auditoria.main import create_app


@pytest.fixture
def bus():
    return BusEnMemoria()


@pytest.fixture
def vector():
    return cargar_json("firma/vector_prueba.json")


@pytest.fixture
def firmador(vector):
    return Firmador.desde_semilla_hex(vector["semilla_privada_hex"], "auditoria-region-a-1")


@pytest.fixture
def cifrador():
    return CifradorAES.desde_b64("MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")


@pytest.fixture
def config(tmp_path, vector):
    return Config(db_path=str(tmp_path / "test.db"), dir_datos=str(tmp_path), modo_externos="fake",
                  bus_url="", procesamiento_sincrono=True,
                  claves_scoring={vector["clave_id"]: vector["clave_publica_b64"]})


@pytest.fixture
def app(config, bus, firmador, cifrador):
    return create_app(config, bus=bus, firmador=firmador, cifrador=cifrador)


@pytest.fixture
def cliente(app):
    with TestClient(app) as c:
        yield c
