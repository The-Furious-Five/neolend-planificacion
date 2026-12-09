import pytest
from fastapi.testclient import TestClient

from neolend_common.bus import BusEnMemoria
from solicitudes.adaptadores import Adaptadores, FraudeFake, OCRFake, ScoringFake
from solicitudes.config import Config
from solicitudes.main import create_app


@pytest.fixture
def bus():
    return BusEnMemoria()


@pytest.fixture
def config(tmp_path):
    # Todo explícito: una variable de entorno del shell (p. ej. FRAUDE_MODO=http) no debe cambiar las pruebas.
    return Config(db_path=str(tmp_path / "test.db"), dir_datos=str(tmp_path), modo_externos="fake", fraude_modo="fake",
                  scoring_modo="fake", bus_url="", procesamiento_sincrono=True, publicador_outbox_activo=False,
                  reanudar_sagas_al_iniciar=False, region="region-a")


@pytest.fixture
def adaptadores():
    return Adaptadores(ocr=OCRFake(), fraude=FraudeFake(), scoring=ScoringFake())


@pytest.fixture
def cliente(config, bus, adaptadores):
    app = create_app(config, bus=bus, adaptadores=adaptadores)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def nuevo_cliente(bus):
    """Fábrica para pruebas que necesitan otra configuración o adaptadores especiales."""
    abiertos = []

    def _crear(config, adaptadores=None, bus_=None):
        c = TestClient(create_app(config, bus=bus_ if bus_ is not None else bus, adaptadores=adaptadores))
        c.__enter__()
        abiertos.append(c)
        return c

    yield _crear
    for c in abiertos:
        c.__exit__(None, None, None)
