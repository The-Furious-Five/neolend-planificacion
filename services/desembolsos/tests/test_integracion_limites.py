import pytest

from desembolsos.config import Config

from conftest import credito_aprobado


@pytest.fixture
def config(config):
    config.limites_diarios = {"BILLETERA_A": 500}
    return config


def test_superar_limite_diario_usa_canal_de_respaldo(cliente, bus):
    cliente.post("/v1/eventos/entrantes", json=credito_aprobado(monto=300.0))
    cliente.post("/v1/eventos/entrantes", json=credito_aprobado(monto=300.0))  # 600 > 500
    a, b = [e["datos"] for e in bus.de_tipo("DesembolsoRealizado")]
    assert a["canal"] == "BILLETERA" and a["uso_canal_respaldo"] is False
    assert b["canal"] == "CORRESPONSAL" and b["uso_canal_respaldo"] is True and b["intentos"] == 1
    assert b["codigo_retiro"]


def test_canales_muestra_consumo_del_dia(cliente):
    cliente.post("/v1/eventos/entrantes", json=credito_aprobado(monto=300.0))
    cliente.post("/v1/eventos/entrantes", json=credito_aprobado(monto=300.0))
    prov = {p["proveedor"]: p for p in cliente.get("/v1/canales").json()["proveedores"]}
    assert prov["BILLETERA_A"] == {"proveedor": "BILLETERA_A", "consumo_hoy_usd": 300.0,
                                   "limite_diario_usd": 500, "disponible_usd": 200.0}
    assert prov["CORRESPONSAL_RED_1"]["consumo_hoy_usd"] == 300.0
    assert prov["CORRESPONSAL_RED_1"]["limite_diario_usd"] is None


def test_limite_configurable_por_variable_de_entorno(monkeypatch):
    monkeypatch.setenv("LIMITES_DIARIOS", '{"BILLETERA_B": 2500.5}')
    assert Config().limites_diarios == {"BILLETERA_B": 2500.5}
    monkeypatch.delenv("LIMITES_DIARIOS")
    assert Config().limites_diarios["BILLETERA_A"] == 10000
