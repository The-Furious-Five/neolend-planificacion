"""Contrato: la respuesta de /v1/evaluaciones cumple scoring.evaluacion.respuesta y los eventos pasan validar_evento."""
import uuid

import pytest

from neolend_common.contratos import validar
from neolend_common.eventos import validar_evento

DOCS = ["10000001", "10000002", "10000003", "10000004", "10000005", "10000006", "10000007", "10000008", "20000123"]


@pytest.mark.parametrize("doc", DOCS)
def test_respuesta_y_evento_cumplen_contrato(cliente, bus, doc):
    r = cliente.post("/v1/evaluaciones", json={"solicitud_id": f"SOL-{uuid.uuid4().hex[:12]}", "documento_numero": doc,
                                               "monto_usd": 300, "plazo_meses": 6})
    assert r.status_code == 200, r.text
    validar("scoring.evaluacion.respuesta", r.json())
    for e in bus.eventos:
        validar_evento(e)
    assert bus.de_tipo("ScoreCalculado")
