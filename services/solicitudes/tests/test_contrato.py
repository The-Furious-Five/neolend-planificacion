"""Contrato: todo evento publicado pasa `validar_evento` y las respuestas síncronas cumplen sus esquemas."""
import pytest

from fabricas import ALIAS, cuerpo_solicitud
from neolend_common.contratos import validar
from neolend_common.eventos import validar_evento
from neolend_common.personas import persona_por_alias


@pytest.mark.parametrize("alias", ALIAS)
def test_eventos_y_respuestas_cumplen_el_contrato(cliente, bus, alias):
    r = cliente.post("/v1/solicitudes", json=cuerpo_solicitud(alias))
    validar("solicitudes.estado.respuesta", r.json())
    validar("solicitudes.estado.respuesta", cliente.get(f"/v1/solicitudes/{r.json()['solicitud_id']}").json())
    assert bus.eventos
    for evento in bus.eventos:
        validar_evento(evento)
        assert evento["fuente"] == "solicitudes" and evento["region"] == "region-a"


def test_solicitud_recibida_trae_solicitante_y_segmento(cliente, bus):
    cliente.post("/v1/solicitudes", json=cuerpo_solicitud("ELENA"))
    datos = bus.de_tipo("SolicitudRecibida")[0]["datos"]
    persona = persona_por_alias("ELENA")
    assert datos["solicitante"]["segmento"] == persona["segmento"]
    assert datos["solicitante"]["nombre_completo"] == persona["nombre_completo"]
    assert datos["canal_desembolso"]["tipo"] == "CORRESPONSAL" and datos["comercio_id"] is None


def test_credito_aprobado_completo(cliente, bus):
    cliente.post("/v1/solicitudes", json=cuerpo_solicitud("ANA"))
    datos = bus.de_tipo("CreditoAprobado")[0]["datos"]
    assert datos["tipo_aprobacion"] == "AUTOMATICA" and datos["probabilidad_incumplimiento"] == 0.1056
    assert datos["cuota_mensual"] == 53.56 and datos["canal_desembolso"]["proveedor"] == "BILLETERA_A"
    decision = bus.de_tipo("DecisionCreditoTomada")[0]["datos"]
    assert decision["politica_version"] == "POL-2026-12" and decision["tasa_mensual"] == 0.02
    assert decision["evaluacion_id"].startswith("EVA-") and decision["analista_id"] is None


def test_ningun_evento_lleva_imagen_ni_biometria(cliente, bus):
    for alias in ALIAS:
        cliente.post("/v1/solicitudes", json=cuerpo_solicitud(alias))
    texto = str(bus.eventos)
    assert "plantilla_biometrica" not in texto and "imagen_base64" not in texto and "PHN2Zy" not in texto
