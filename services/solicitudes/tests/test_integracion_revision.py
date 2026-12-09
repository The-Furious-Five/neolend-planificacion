"""T4 (+A6): revisión manual con paquete de evidencia (SHAP), decisión del analista, asignación y métricas."""
import base64

import pytest

from fabricas import cuerpo_solicitud
from solicitudes.adaptadores import Adaptadores, FraudeFake, OCRFake, ScoringFake


def _crear(cliente, alias, **cambios):
    return cliente.post("/v1/solicitudes", json=cuerpo_solicitud(alias, **cambios)).json()["solicitud_id"]


def test_carla_revision_con_evidencia_y_aprobacion_manual(cliente, bus):
    sid = _crear(cliente, "CARLA")
    cola = cliente.get("/v1/revisiones?estado=PENDIENTE").json()
    assert [r["solicitud_id"] for r in cola] == [sid]
    assert cola[0]["motivos"] == ["MONTO_SUPERA_LIMITE_AUTOMATICO"] and cola[0]["nombre_completo"]

    rev = cliente.get(f"/v1/revisiones/{sid}").json()
    evidencia = rev["evidencia"]
    assert len(evidencia["evaluacion"]["explicacion_shap"]) == 11 and len(rev["explicacion_shap"]) == 11
    assert evidencia["evaluacion"]["puntaje"] == 816 and evidencia["evaluacion"]["modelo_version"] == "v1"
    assert evidencia["evaluacion"]["probabilidad_incumplimiento"] == 0.0616
    assert {f["fuente"] for f in evidencia["evaluacion"]["fuentes"]} >= {"BURO", "SERVICIOS_PUBLICOS", "BILLETERAS", "ECOMMERCE"}
    assert evidencia["fraude"]["resultado"] == "LIMPIO"
    assert evidencia["solicitud"]["monto_usd"] == 1500.0 and evidencia["motivos"] == ["MONTO_SUPERA_LIMITE_AUTOMATICO"]
    assert evidencia["documento_imagen"]["url"] == f"/v1/solicitudes/{sid}/documento"
    assert "base64" not in str(evidencia["documento_imagen"])
    assert rev["analista_id"] == "ana.risk" and rev["vence_sla_en"] > rev["creada_en"]

    bus.limpiar()
    r = cliente.post(f"/v1/revisiones/{sid}/decision", json={"analista_id": "ana.risk", "decision": "APROBAR", "comentario": "ok"})
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["estado"] == "APROBADA" and s["tipo_decision"] == "MANUAL" and s["motivos"] == ["DECISION_ANALISTA"]
    assert s["tasa_mensual"] == 0.02 and s["cuota_mensual"] == 141.84
    assert [e["tipo"] for e in bus.eventos] == ["DecisionCreditoTomada", "CreditoAprobado"]
    decision = bus.de_tipo("DecisionCreditoTomada")[0]["datos"]
    assert decision["tipo"] == "MANUAL" and decision["analista_id"] == "ana.risk" and decision["decision"] == "APROBADA"
    assert bus.de_tipo("CreditoAprobado")[0]["datos"]["tipo_aprobacion"] == "MANUAL"
    assert cliente.get(f"/v1/revisiones/{sid}").json()["estado"] == "RESUELTA"
    assert cliente.get("/v1/revisiones?estado=PENDIENTE").json() == []


def test_rechazo_manual_sin_credito(cliente, bus):
    sid = _crear(cliente, "FABIO")
    bus.limpiar()
    s = cliente.post(f"/v1/revisiones/{sid}/decision", json={"analista_id": "beto.risk", "decision": "RECHAZAR"}).json()
    assert s["estado"] == "RECHAZADA" and s["tipo_decision"] == "MANUAL" and s["motivos"] == ["DECISION_ANALISTA"]
    assert [e["tipo"] for e in bus.eventos] == ["DecisionCreditoTomada"]


def test_resolver_dos_veces_o_algo_que_no_esta_en_revision_es_409(cliente):
    sid = _crear(cliente, "CARLA")
    cuerpo = {"analista_id": "ana.risk", "decision": "APROBAR"}
    assert cliente.post(f"/v1/revisiones/{sid}/decision", json=cuerpo).status_code == 200
    r = cliente.post(f"/v1/revisiones/{sid}/decision", json=cuerpo)
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "TRANSICION_INVALIDA"
    ana = _crear(cliente, "ANA")
    assert cliente.post(f"/v1/revisiones/{ana}/decision", json=cuerpo).status_code == 409


def test_errores_de_decision(cliente):
    assert cliente.post("/v1/revisiones/SOL-000000000000/decision",
                        json={"analista_id": "x", "decision": "APROBAR"}).status_code == 404
    sid = _crear(cliente, "CARLA")
    r = cliente.post(f"/v1/revisiones/{sid}/decision", json={"analista_id": "x", "decision": "QUIZAS"})
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "ENTRADA_INVALIDA"
    assert cliente.get("/v1/revisiones/SOL-000000000000").status_code == 404


def test_asignar_revision(cliente):
    sid = _crear(cliente, "CARLA")
    r = cliente.post(f"/v1/revisiones/{sid}/asignar", json={"analista_id": "caro.risk"})
    assert r.status_code == 200 and r.json()["analista_id"] == "caro.risk"
    ana = _crear(cliente, "ANA")
    assert cliente.post(f"/v1/revisiones/{ana}/asignar", json={"analista_id": "caro.risk"}).status_code == 409


def test_documento_ilegible_no_se_puede_aprobar_pero_si_rechazar(cliente):
    imagen = base64.b64encode(b"<svg xmlns='http://www.w3.org/2000/svg'></svg>").decode()
    sid = _crear(cliente, "ANA", documento_imagen_base64=imagen)
    r = cliente.post(f"/v1/revisiones/{sid}/decision", json={"analista_id": "ana.risk", "decision": "APROBAR"})
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "DOCUMENTO_NO_IDENTIFICADO"
    r = cliente.post(f"/v1/revisiones/{sid}/decision", json={"analista_id": "ana.risk", "decision": "RECHAZAR"})
    assert r.status_code == 200 and r.json()["estado"] == "RECHAZADA"


class _ScoringQueVuelve(ScoringFake):
    """No disponible en la primera llamada; disponible después."""

    def evaluar(self, peticion, correlacion_id):
        if not self.correlaciones:
            self.correlaciones.append(correlacion_id)
            return None
        return super().evaluar(peticion, correlacion_id)


def test_aprobar_con_scoring_no_disponible_reevalua_antes(config, nuevo_cliente, bus):
    c = nuevo_cliente(config, Adaptadores(OCRFake(), FraudeFake(), _ScoringQueVuelve()))
    sid = _crear(c, "ANA")
    assert c.get(f"/v1/solicitudes/{sid}").json()["motivos"] == ["SCORING_NO_DISPONIBLE"]
    s = c.post(f"/v1/revisiones/{sid}/decision", json={"analista_id": "ana.risk", "decision": "APROBAR"}).json()
    assert s["estado"] == "APROBADA" and s["puntaje"] == 792 and s["cuota_mensual"] == 53.56


def test_aprobar_sin_evaluacion_posible_es_409(config, nuevo_cliente):
    class _Nunca(ScoringFake):
        def evaluar(self, peticion, correlacion_id):
            return None

    c = nuevo_cliente(config, Adaptadores(OCRFake(), FraudeFake(), _Nunca()))
    sid = _crear(c, "ANA")
    r = c.post(f"/v1/revisiones/{sid}/decision", json={"analista_id": "ana.risk", "decision": "APROBAR"})
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "EVALUACION_NO_DISPONIBLE"


# --- A6: gestión de analistas ---------------------------------------------------------------------
def test_round_robin_prioridad_y_metricas(cliente):
    ids = {alias: _crear(cliente, alias) for alias in ("CARLA", "FABIO", "GABRIELA", "HUGO")}
    cola = cliente.get("/v1/revisiones?estado=PENDIENTE").json()
    assert [r["solicitud_id"] for r in cola] == [ids["FABIO"], ids["CARLA"], ids["GABRIELA"], ids["HUGO"]]
    assert [r["prioridad"] for r in cola] == [139.76, 60.0, 48.71, 21.18]
    asignados = {r["solicitud_id"]: r["analista_id"] for r in cola}
    assert [asignados[ids[a]] for a in ("CARLA", "FABIO", "GABRIELA", "HUGO")] == ["ana.risk", "beto.risk", "caro.risk", "ana.risk"]

    m = cliente.get("/v1/revisiones/metricas").json()
    assert m["pendientes"] == 4 and m["vencidas"] == 0 and m["resueltas"] == 0 and m["tiempo_medio_segundos"] is None
    assert m["pendientes_por_analista"] == {"ana.risk": 2, "beto.risk": 1, "caro.risk": 1}
    cliente.post(f"/v1/revisiones/{ids['CARLA']}/decision", json={"analista_id": "ana.risk", "decision": "APROBAR"})
    m = cliente.get("/v1/revisiones/metricas").json()
    assert m["pendientes"] == 3 and m["resueltas"] == 1 and m["tiempo_medio_segundos"] >= 0


def test_sla_vencido_cuenta_como_vencida(cliente):
    sid = _crear(cliente, "CARLA")
    cliente.app.state.db.con.execute("UPDATE rm_revisiones SET vence_sla_en = '2000-01-01T00:00:00.000Z' WHERE solicitud_id = ?", (sid,))
    assert cliente.get("/v1/revisiones/metricas").json()["vencidas"] == 1
    assert cliente.get(f"/v1/revisiones/{sid}").json()["sla_vencido"] is True
