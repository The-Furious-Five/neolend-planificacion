"""MVP 1 (60 %): solicitud desde la app, scoring con fuentes alternativas y explicable, aprobación automática ≤ 500 USD en < 90 s."""
import threading
import uuid

from conftest import U, clave_publica, eventos_de, solicitar
from neolend_common.contratos import validar
from neolend_common.cripto import sin_firma, verificar_firma
from neolend_common.eventos import validar_evento


def test_mvp1_ana_aprobada_automaticamente_en_menos_de_90s(http):
    s = solicitar(http, "ANA")
    assert s["estado"] in ("APROBADA", "DESEMBOLSADA"), s
    assert s["tipo_decision"] == "AUTOMATICA" and s["tasa_mensual"] == 0.02 and s["cuota_mensual"] == 53.56
    assert s["_segundos"] < 90 and (s.get("segundos_hasta_decision") or 0) < 90
    validar("solicitudes.estado.respuesta", {k: v for k, v in s.items() if not k.startswith("_")})
    tipos = [e["tipo"] for e in eventos_de(http, s["solicitud_id"])]
    for t in ("SolicitudRecibida", "ScoreCalculado", "DecisionCreditoTomada", "CreditoAprobado"):
        assert t in tipos, tipos
    for e in eventos_de(http, s["solicitud_id"]):
        validar_evento({k: v for k, v in e.items() if k not in ("secuencia", "origen")})


def test_mvp1_bruno_rechazado_por_puntaje(http):
    s = solicitar(http, "BRUNO")
    assert s["estado"] == "RECHAZADA" and "PUNTAJE_INSUFICIENTE" in s["motivos"]


def test_mvp1_elena_sin_buro_aprobada_inclusion(http):
    s = solicitar(http, "ELENA")
    assert s["estado"] in ("APROBADA", "DESEMBOLSADA") and s["cuota_mensual"] == 44.63


def test_mvp1_carla_escalada_con_evidencia_y_aprobada_por_analista(http):
    s = solicitar(http, "CARLA")
    assert s["estado"] == "EN_REVISION" and "MONTO_SUPERA_LIMITE_AUTOMATICO" in s["motivos"]
    ev = http.get(f"{U['solicitudes']}/v1/revisiones/{s['solicitud_id']}").json()
    texto = str(ev)
    assert "explicacion_shap" in texto and "carga_cuota_ingreso" in texto, "la evidencia debe traer el SHAP precargado"
    r = http.post(f"{U['solicitudes']}/v1/revisiones/{s['solicitud_id']}/decision",
                  json={"analista_id": "ana.risk", "decision": "APROBAR", "comentario": "Ingresos verificados"})
    assert r.status_code == 200, r.text
    d = http.get(f"{U['solicitudes']}/v1/solicitudes/{s['solicitud_id']}").json()
    assert d["estado"] in ("APROBADA", "DESEMBOLSADA") and d["tipo_decision"] == "MANUAL"


def test_mvp1_gabriela_buro_caido_datos_degradados(http):
    s = solicitar(http, "GABRIELA")
    assert s["estado"] == "EN_REVISION" and "DATOS_DEGRADADOS" in s["motivos"]


def test_mvp1_scoring_contrato_shap_y_firma(http):
    sid = f"SOL-{uuid.uuid4().hex[:12]}"
    r = http.post(f"{U['scoring']}/v1/evaluaciones", json={"solicitud_id": sid, "documento_numero": "10000001", "monto_usd": 300, "plazo_meses": 6})
    assert r.status_code == 200, r.text
    e = r.json()
    validar("scoring.evaluacion.respuesta", e)
    assert e["puntaje"] in range(791, 794) and e["banda"] == "A" and len(e["explicacion_shap"]) == 11
    assert verificar_firma(clave_publica(http, "scoring", e["firma"]["clave_id"]), sin_firma(e), e["firma"])


def test_mvp1_circuit_breaker_del_buro(http):
    http.post(f"{U['simulador']}/v1/control/buro", json={"modo": "caido"})
    try:
        for i in range(7):
            doc = f"3{uuid.uuid4().int % 10**7:07d}"
            r = http.post(f"{U['scoring']}/v1/evaluaciones", json={"solicitud_id": f"SOL-{uuid.uuid4().hex[:12]}", "documento_numero": doc, "monto_usd": 200, "plazo_meses": 6})
            assert r.status_code == 200, r.text
            buro = [f for f in r.json()["fuentes"] if f["fuente"] == "BURO"][0]
            assert buro["estado"] in ("NO_DISPONIBLE", "CACHE", "CACHE_VENCIDA")
        dep = http.get(f"{U['scoring']}/v1/dependencias").json()
        assert dep["buro"]["estado_circuito"] == "ABIERTO", dep
    finally:
        http.post(f"{U['simulador']}/v1/control/buro", json={"modo": "rapido"})


def test_mvp1_blue_green_sin_downtime(http):
    assert http.post(f"{U['scoring']}/v1/modelos/desplegar", json={"version": "v2"}).status_code == 200
    errores = []

    def carga():
        for _ in range(15):
            r = http.post(f"{U['scoring']}/v1/evaluaciones", json={"solicitud_id": f"SOL-{uuid.uuid4().hex[:12]}", "documento_numero": "10000001", "monto_usd": 300, "plazo_meses": 6})
            if r.status_code != 200:
                errores.append(r.status_code)
    hilos = [threading.Thread(target=carga) for _ in range(3)]
    [h.start() for h in hilos]
    a = http.post(f"{U['scoring']}/v1/modelos/activar", json={"color": "GREEN", "activado_por": "e2e", "motivo": "prueba blue/green"})
    [h.join() for h in hilos]
    try:
        assert a.status_code == 200 and errores == []
        assert http.get(f"{U['scoring']}/v1/modelos").json()["activo"] == "GREEN"
    finally:
        http.post(f"{U['scoring']}/v1/modelos/rollback")
    assert http.get(f"{U['scoring']}/v1/modelos").json()["activo"] == "BLUE"
