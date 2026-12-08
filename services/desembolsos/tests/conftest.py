import uuid

import pytest
from fastapi.testclient import TestClient

from neolend_common.bus import BusEnMemoria
from neolend_common.eventos import ejemplo
from neolend_common.ids import nuevo_id
from desembolsos.config import Config
from desembolsos.main import create_app


@pytest.fixture
def bus():
    return BusEnMemoria()


@pytest.fixture
def config(tmp_path):
    return Config(db_path=str(tmp_path / "test.db"), dir_datos=str(tmp_path), modo_externos="fake",
                  bus_url="", procesamiento_sincrono=True, esperas_reintento=(0, 0, 0),
                  banco_asincrono=False, intervalo_fondo_s=0)


@pytest.fixture
def cliente(config, bus):
    app = create_app(config, bus=bus)
    with TestClient(app) as c:
        yield c


def credito_aprobado(tipo="BILLETERA", proveedor="BILLETERA_A", cuenta="70000001", monto=300.0):
    """CreditoAprobado de ejemplo con un credito_id y evento_id nuevos."""
    ev = ejemplo("CreditoAprobado")
    ev["evento_id"] = str(uuid.uuid4())
    ev["datos"]["credito_id"] = nuevo_id("CRE")
    ev["datos"]["canal_desembolso"] = {"tipo": tipo, "proveedor": proveedor, "cuenta": cuenta}
    ev["datos"]["monto_usd"] = monto
    return ev


def desembolso_de(cliente, credito_id):
    lista = cliente.get("/v1/desembolsos", params={"credito_id": credito_id}).json()
    assert len(lista) == 1
    return lista[0]
