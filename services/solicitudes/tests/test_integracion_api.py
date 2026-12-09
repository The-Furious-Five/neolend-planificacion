"""T3: POST/GET de solicitudes (modo síncrono + fakes + BusEnMemoria), saga completa y publicación de eventos."""
import time
from dataclasses import replace

import pytest

from fabricas import ALIAS, cuerpo_solicitud, esperado
from solicitudes.adaptadores import Adaptadores, FraudeFake, OCRFake, ScoringFake


def _tipos(bus):
    return [e["tipo"] for e in bus.eventos]


def test_ana_aprobada_automaticamente_con_cuota_53_56(cliente, bus):
    r = cliente.post("/v1/solicitudes", json=cuerpo_solicitud("ANA"))
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["estado"] == "APROBADA" and s["decision"] == "APROBADA" and s["tipo_decision"] == "AUTOMATICA"
    assert s["motivos"] == ["APROBACION_AUTOMATICA"]
    assert s["tasa_mensual"] == 0.02 and s["cuota_mensual"] == 53.56
    assert s["puntaje"] == 792 and s["banda"] == "A" and s["credito_id"].startswith("CRE-")
    assert s["documento_numero"] == "10000001" and s["nombre_completo"] == "Ana Quispe Mamani"
    assert 0 <= s["segundos_hasta_decision"] < 90
    assert _tipos(bus) == ["SolicitudRecibida", "DecisionCreditoTomada", "CreditoAprobado"]
    assert {e["correlacion_id"] for e in bus.eventos} == {s["solicitud_id"]}


@pytest.mark.parametrize("alias", ALIAS)
def test_las_8_personas_por_api_dan_la_decision_esperada(cliente, alias):
    s = cliente.post("/v1/solicitudes", json=cuerpo_solicitud(alias)).json()
    e = esperado(alias)["decision_v1"]
    assert (s["decision"], s["tipo_decision"], s["motivos"]) == (e["decision"], e["tipo"], e["motivos"])
    assert s["tasa_mensual"] == e["tasa_mensual"] and s["cuota_mensual"] == e["cuota_mensual"]


def test_bruno_rechazado_sin_credito(cliente, bus):
    s = cliente.post("/v1/solicitudes", json=cuerpo_solicitud("BRUNO")).json()
    assert s["estado"] == "RECHAZADA" and s["motivos"] == ["PUNTAJE_INSUFICIENTE"]
    assert _tipos(bus) == ["SolicitudRecibida", "DecisionCreditoTomada"]


def test_diego_fraude_rechazado_sin_llamar_a_scoring(cliente, bus, adaptadores):
    s = cliente.post("/v1/solicitudes", json=cuerpo_solicitud("DIEGO")).json()
    assert s["estado"] == "RECHAZADA" and s["motivos"] == ["FRAUDE_IDENTIDAD"]
    assert bus.de_tipo("CreditoAprobado") == []
    assert adaptadores.scoring.correlaciones == []  # con FRAUDE no se llama a scoring
    decision = bus.de_tipo("DecisionCreditoTomada")[0]["datos"]
    assert decision["verificacion_id"].startswith("VER-") and decision["evaluacion_id"] is None


def test_carla_en_revision_por_monto(cliente, bus):
    s = cliente.post("/v1/solicitudes", json=cuerpo_solicitud("CARLA")).json()
    assert s["estado"] == "EN_REVISION" and s["motivos"] == ["MONTO_SUPERA_LIMITE_AUTOMATICO"]
    assert _tipos(bus) == ["SolicitudRecibida", "DecisionCreditoTomada"]
    assert bus.de_tipo("DecisionCreditoTomada")[0]["datos"]["decision"] == "EN_REVISION"


def test_get_solicitud_y_404_con_formato_de_error(cliente):
    sid = cliente.post("/v1/solicitudes", json=cuerpo_solicitud("ANA")).json()["solicitud_id"]
    assert cliente.get(f"/v1/solicitudes/{sid}").json()["estado"] == "APROBADA"
    r = cliente.get("/v1/solicitudes/SOL-000000000000")
    assert r.status_code == 404 and r.json()["error"]["codigo"] == "SOLICITUD_NO_ENCONTRADA"


def test_listar_solicitudes_con_filtros(cliente):
    cliente.post("/v1/solicitudes", json=cuerpo_solicitud("ANA"))
    cliente.post("/v1/solicitudes", json=cuerpo_solicitud("BRUNO"))
    assert len(cliente.get("/v1/solicitudes").json()) == 2
    assert [s["documento_numero"] for s in cliente.get("/v1/solicitudes?estado=RECHAZADA").json()] == ["10000002"]
    assert [s["estado"] for s in cliente.get("/v1/solicitudes?documento=10000001").json()] == ["APROBADA"]


@pytest.mark.parametrize("cambio", [{"monto_usd": 49}, {"monto_usd": 5001}, {"plazo_meses": 0}, {"telefono": None},
                                    {"canal_desembolso": {"tipo": "CRIPTO", "proveedor": "X", "cuenta": "1"}}, {"extra": 1}])
def test_entrada_invalida_422(cliente, bus, cambio):
    r = cliente.post("/v1/solicitudes", json=cuerpo_solicitud("ANA", **cambio))
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "SOLICITUD_INVALIDA"
    assert bus.eventos == []


def test_cuerpo_que_no_es_objeto_422(cliente):
    r = cliente.post("/v1/solicitudes", content=b"no-es-json", headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "ENTRADA_INVALIDA"


def test_documento_ilegible_va_a_revision_sin_error(cliente, bus):
    import base64
    imagen = base64.b64encode(b"<svg xmlns='http://www.w3.org/2000/svg'><text>sin numero</text></svg>").decode()
    r = cliente.post("/v1/solicitudes", json=cuerpo_solicitud("ANA", documento_imagen_base64=imagen))
    assert r.status_code == 200
    s = r.json()
    assert s["estado"] == "EN_REVISION" and s["motivos"] == ["FRAUDE_SOSPECHOSO"] and s["documento_numero"] is None
    assert _tipos(bus) == ["DecisionCreditoTomada"]  # SolicitudRecibida exige documento (ver estado JHON.md)
    rev = cliente.get(f"/v1/revisiones/{s['solicitud_id']}").json()
    assert rev["evidencia"]["fraude"]["reglas_activadas"] == ["DOCUMENTO_ILEGIBLE"]


def test_imagen_que_no_es_base64_no_rompe(cliente):
    r = cliente.post("/v1/solicitudes", json=cuerpo_solicitud("ANA", documento_imagen_base64="%%%%esto-no-es-base64%%%%"))
    assert r.status_code == 200 and r.json()["estado"] == "EN_REVISION"


def test_documento_numero_explicito_omite_ocr(cliente, adaptadores):
    s = cliente.post("/v1/solicitudes", json=cuerpo_solicitud("ANA", documento_numero="10000001")).json()
    assert s["estado"] == "APROBADA" and adaptadores.ocr.correlaciones == []


def test_imagen_del_documento_se_sirve_como_evidencia(cliente):
    sid = cliente.post("/v1/solicitudes", json=cuerpo_solicitud("ANA")).json()["solicitud_id"]
    r = cliente.get(f"/v1/solicitudes/{sid}/documento")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
    assert b"10000001" in r.content and "sandbox" in r.headers["content-security-policy"]


class _Caido:
    def __init__(self):
        self.correlaciones = []

    def verificar(self, peticion, correlacion_id):
        return None

    evaluar = verificar


def test_scoring_no_disponible_va_a_revision(config, nuevo_cliente, bus):
    c = nuevo_cliente(config, Adaptadores(OCRFake(), FraudeFake(), _Caido()))
    s = c.post("/v1/solicitudes", json=cuerpo_solicitud("ANA")).json()
    assert s["estado"] == "EN_REVISION" and s["motivos"] == ["SCORING_NO_DISPONIBLE"]


def test_fraude_no_disponible_va_a_revision(config, nuevo_cliente):
    c = nuevo_cliente(config, Adaptadores(OCRFake(), _Caido(), ScoringFake()))
    s = c.post("/v1/solicitudes", json=cuerpo_solicitud("ANA")).json()
    assert s["estado"] == "EN_REVISION" and s["motivos"] == ["FRAUDE_NO_DISPONIBLE"]


def test_modo_asincrono_responde_202_y_luego_decide(config, nuevo_cliente, bus):
    c = nuevo_cliente(replace(config, procesamiento_sincrono=False))
    r = c.post("/v1/solicitudes", json=cuerpo_solicitud("ANA"))
    assert r.status_code == 202 and r.json()["estado"] == "EN_EVALUACION"
    sid = r.json()["solicitud_id"]
    limite = time.time() + 10
    while time.time() < limite and c.get(f"/v1/solicitudes/{sid}").json()["estado"] == "EN_EVALUACION":
        time.sleep(0.05)
    assert c.get(f"/v1/solicitudes/{sid}").json()["estado"] == "APROBADA"


def test_salud(cliente):
    assert cliente.get("/salud").json() == {"servicio": "solicitudes", "estado": "ok", "region": "region-a"}
