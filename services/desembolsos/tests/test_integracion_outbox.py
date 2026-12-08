import time

import pytest
from fastapi.testclient import TestClient

from neolend_common.bus import BusEnMemoria
from neolend_common.contratos import ContratoInvalido
from desembolsos import servicio
from desembolsos.main import create_app

from conftest import credito_aprobado, desembolso_de


class BusCaido(BusEnMemoria):
    caido = True

    def publicar(self, evento):
        return False if self.caido else super().publicar(evento)


@pytest.fixture
def bus():
    return BusCaido()


def test_bus_caido_evento_queda_pendiente_y_se_publica_despues(cliente, bus):
    ev = credito_aprobado()
    cliente.post("/v1/eventos/entrantes", json=ev)
    assert desembolso_de(cliente, ev["datos"]["credito_id"])["estado"] == "COMPLETADO"
    assert bus.eventos == []
    assert cliente.post("/v1/admin/outbox/publicar").json() == {"publicados": 0, "pendientes": 1}

    bus.caido = False
    assert cliente.post("/v1/admin/outbox/publicar").json() == {"publicados": 1, "pendientes": 0}
    assert [e["tipo"] for e in bus.eventos] == ["DesembolsoRealizado"]
    assert cliente.post("/v1/admin/outbox/publicar").json() == {"publicados": 0, "pendientes": 0}  # sin duplicados


def test_outbox_respeta_el_orden(cliente, bus):
    a, b = credito_aprobado(), credito_aprobado(tipo="CORRESPONSAL", cuenta="FALLA")
    cliente.post("/v1/eventos/entrantes", json=a)
    cliente.post("/v1/eventos/entrantes", json=b)
    bus.caido = False
    cliente.post("/v1/admin/outbox/publicar")
    assert [e["datos"]["credito_id"] for e in bus.eventos] == [a["datos"]["credito_id"], b["datos"]["credito_id"]]


def test_estado_y_evento_en_la_misma_transaccion(cliente, monkeypatch):
    def invalido(_):
        raise ContratoInvalido("forzado")

    monkeypatch.setattr(servicio, "validar_evento", invalido)
    ev = credito_aprobado()
    with pytest.raises(ContratoInvalido):
        cliente.post("/v1/eventos/entrantes", json=ev)
    # el COMPLETADO se revirtió junto con el evento: nada a medias
    assert desembolso_de(cliente, ev["datos"]["credito_id"])["estado"] == "PENDIENTE"
    assert servicio.pendientes_outbox(cliente.app.state) == 0


def test_hilo_de_fondo_publica_cuando_vuelve_el_bus(config, bus):
    config.intervalo_fondo_s = 0.05
    with TestClient(create_app(config, bus=bus)) as c:
        c.post("/v1/eventos/entrantes", json=credito_aprobado())
        bus.caido = False
        for _ in range(100):
            if bus.eventos:
                break
            time.sleep(0.05)
        assert [e["tipo"] for e in bus.eventos] == ["DesembolsoRealizado"]
