import json

import pytest

from conftest import verificar
from neolend_common.contratos import validar
from neolend_common.eventos import validar_evento


@pytest.mark.parametrize("doc", ["10000001", "10000004", "10000008"])
def test_respuesta_y_evento_cumplen_contrato_sin_biometria(cliente, bus, doc):
    r = verificar(cliente, doc)
    validar("fraude.verificacion.respuesta", r)
    ev, = bus.de_tipo("FraudeEvaluado")
    validar_evento(ev)
    assert ev["datos"] == r and ev["correlacion_id"] == r["solicitud_id"] and ev["fuente"] == "fraude"
    assert "plantilla" not in json.dumps([r, ev]).lower()
