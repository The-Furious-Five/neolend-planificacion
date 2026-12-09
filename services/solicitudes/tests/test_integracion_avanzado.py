"""T7 y nivel avanzado: métricas, outbox, idempotencia (A2), SSE (A3), saga explícita (A4), comercios (A5)
y trazabilidad técnica (A7)."""
import io
import json
import logging
import time
from dataclasses import replace

import httpx
import pytest

from fabricas import cuerpo_solicitud, esperado
from neolend_common.bus import BusEnMemoria
from neolend_common.finanzas import cuota_francesa
from solicitudes.adaptadores import Adaptadores, FraudeFake, OCRFake, ScoringFake, crear_adaptadores
from solicitudes.config import COMERCIOS, Config
from solicitudes.observabilidad import FormateadorJSON, con_correlacion


def _esperar_estado(c, sid, no_esperado="EN_EVALUACION", limite_s=10):
    fin = time.time() + limite_s
    while time.time() < fin:
        s = c.get(f"/v1/solicitudes/{sid}").json()
        if s["estado"] != no_esperado:
            return s
        time.sleep(0.05)
    return c.get(f"/v1/solicitudes/{sid}").json()


# --- T7: métricas y outbox ------------------------------------------------------------------------
def test_metricas(cliente):
    for alias in ("ANA", "BRUNO", "CARLA"):
        cliente.post("/v1/solicitudes", json=cuerpo_solicitud(alias))
    m = cliente.get("/v1/metricas").json()
    assert m["total"] == 3 and m["aprobadas_automaticas"] == 1
    assert m["por_estado"] == {"APROBADA": 1, "RECHAZADA": 1, "EN_REVISION": 1}
    assert 0 <= m["p95_segundos_decision"] < 90 and m["porcentaje_decisiones_bajo_90s"] == 100.0


def test_outbox_publicado_bajo_demanda(config, nuevo_cliente):
    bus = BusEnMemoria()
    c = nuevo_cliente(replace(config, publicar_inmediato=False), bus_=bus)
    c.post("/v1/solicitudes", json=cuerpo_solicitud("ANA"))
    assert bus.eventos == []
    r = c.post("/v1/admin/outbox/publicar").json()
    assert r == {"publicados": 3, "pendientes": 0, "total": 3}
    assert c.post("/v1/admin/outbox/publicar").json() == {"publicados": 0, "pendientes": 0, "total": 3}
    assert [e["tipo"] for e in bus.eventos] == ["SolicitudRecibida", "DecisionCreditoTomada", "CreditoAprobado"]


def test_hilo_publicador_del_outbox(config, nuevo_cliente):
    bus = BusEnMemoria()
    c = nuevo_cliente(replace(config, publicar_inmediato=False, publicador_outbox_activo=True, intervalo_outbox_s=0.05), bus_=bus)
    c.post("/v1/solicitudes", json=cuerpo_solicitud("ANA"))
    fin = time.time() + 5
    while time.time() < fin and len(bus.eventos) < 3:
        time.sleep(0.05)
    assert [e["tipo"] for e in bus.eventos] == ["SolicitudRecibida", "DecisionCreditoTomada", "CreditoAprobado"]


# --- A2: idempotencia y anti-duplicado -------------------------------------------------------------
def test_misma_idempotency_key_misma_respuesta_un_solo_agregado(cliente, bus):
    cabeceras = {"Idempotency-Key": "clave-123"}
    r1 = cliente.post("/v1/solicitudes", json=cuerpo_solicitud("ANA"), headers=cabeceras)
    r2 = cliente.post("/v1/solicitudes", json=cuerpo_solicitud("ANA"), headers=cabeceras)
    assert r1.status_code == r2.status_code == 200 and r1.json() == r2.json()
    assert len(cliente.get("/v1/solicitudes").json()) == 1
    assert len(bus.de_tipo("SolicitudRecibida")) == 1


def test_misma_clave_con_otro_cuerpo_es_422(cliente):
    cliente.post("/v1/solicitudes", json=cuerpo_solicitud("ANA"), headers={"Idempotency-Key": "k"})
    r = cliente.post("/v1/solicitudes", json=cuerpo_solicitud("ANA", monto_usd=310), headers={"Idempotency-Key": "k"})
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "CLAVE_IDEMPOTENCIA_REUTILIZADA"


def test_antiduplicado_solicitud_en_curso(config, nuevo_cliente):
    lenta = Adaptadores(OCRFake(), FraudeFake(), ScoringFake(retardo_s=1.0))
    c = nuevo_cliente(replace(config, procesamiento_sincrono=False), lenta)
    r1 = c.post("/v1/solicitudes", json=cuerpo_solicitud("ANA"))
    assert r1.status_code == 202
    r2 = c.post("/v1/solicitudes", json=cuerpo_solicitud("ANA"))
    assert r2.status_code == 409 and r2.json()["error"]["codigo"] == "SOLICITUD_EN_CURSO"
    assert c.post("/v1/solicitudes", json=cuerpo_solicitud("BRUNO")).status_code == 202  # distinto documento → OK
    assert _esperar_estado(c, r1.json()["solicitud_id"])["estado"] == "APROBADA"
    assert c.post("/v1/solicitudes", json=cuerpo_solicitud("ANA")).status_code == 202  # ya no está en curso


def test_doble_post_en_paralelo_con_la_misma_clave(config, nuevo_cliente):
    from concurrent.futures import ThreadPoolExecutor
    c = nuevo_cliente(replace(config, procesamiento_sincrono=False))
    with ThreadPoolExecutor(4) as ex:
        rs = list(ex.map(lambda _: c.post("/v1/solicitudes", json=cuerpo_solicitud("ANA"), headers={"Idempotency-Key": "doble"}), range(4)))
    assert {r.status_code for r in rs} == {202}
    assert len({r.json()["solicitud_id"] for r in rs}) == 1


def test_en_revision_no_bloquea_una_nueva_solicitud(cliente):
    assert cliente.post("/v1/solicitudes", json=cuerpo_solicitud("CARLA")).json()["estado"] == "EN_REVISION"
    assert cliente.post("/v1/solicitudes", json=cuerpo_solicitud("CARLA")).status_code == 200


def test_antiduplicado_desactivable(config, nuevo_cliente):
    c = nuevo_cliente(replace(config, procesamiento_sincrono=False, ventana_antiduplicado_s=0),
                      Adaptadores(OCRFake(), FraudeFake(), ScoringFake(retardo_s=0.5)))
    assert c.post("/v1/solicitudes", json=cuerpo_solicitud("ANA")).status_code == 202
    assert c.post("/v1/solicitudes", json=cuerpo_solicitud("ANA")).status_code == 202


# --- A3: SSE ---------------------------------------------------------------------------------------
def _leer_sse(c, sid):
    eventos, tipo = [], None
    with c.stream("GET", f"/v1/solicitudes/{sid}/stream") as r:
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
        for linea in r.iter_lines():
            if linea.startswith("event: "):
                tipo = linea[7:]
            elif linea.startswith("data: "):
                eventos.append((tipo, json.loads(linea[6:])))
    return eventos


def test_sse_emite_en_evaluacion_y_luego_aprobada(config, nuevo_cliente):
    c = nuevo_cliente(replace(config, procesamiento_sincrono=False), Adaptadores(OCRFake(), FraudeFake(), ScoringFake(retardo_s=0.8)))
    sid = c.post("/v1/solicitudes", json=cuerpo_solicitud("ANA")).json()["solicitud_id"]
    eventos = _leer_sse(c, sid)
    assert [d["estado"] for t, d in eventos if t == "estado"] == ["EN_EVALUACION", "APROBADA"]
    progreso = [d["eventos"] for t, d in eventos if t == "progreso"]
    assert progreso[-1][-1] == "SolicitudAprobada"


def test_sse_de_una_solicitud_terminada_y_404(cliente):
    sid = cliente.post("/v1/solicitudes", json=cuerpo_solicitud("BRUNO")).json()["solicitud_id"]
    assert [d["estado"] for t, d in _leer_sse(cliente, sid) if t == "estado"] == ["RECHAZADA"]
    assert cliente.get("/v1/solicitudes/SOL-000000000000/stream").status_code == 404


# --- A4: saga explícita, reanudación y presupuesto de 85 s ------------------------------------------
class ScoringQueSeCae(ScoringFake):
    """Simula que el proceso se cae en medio del paso de scoring (una sola vez)."""

    def __init__(self):
        super().__init__()
        self.caido = True

    def evaluar(self, peticion, correlacion_id):
        if self.caido:
            self.caido = False
            raise RuntimeError("caída simulada del proceso")
        return super().evaluar(peticion, correlacion_id)


def test_saga_interrumpida_tras_fraude_se_reanuda(config, nuevo_cliente):
    fraude = FraudeFake()
    c = nuevo_cliente(config, Adaptadores(OCRFake(), fraude, ScoringQueSeCae()))
    s = c.post("/v1/solicitudes", json=cuerpo_solicitud("ANA")).json()
    assert s["estado"] == "EN_EVALUACION"
    saga = c.get("/v1/admin/sagas").json()[0]
    assert (saga["estado"], saga["paso"], saga["intentos"]) == ("INTERRUMPIDA", "PASO_SCORING", 1)
    assert "caída simulada" in saga["ultimo_error"]

    r = c.post("/v1/admin/sagas/reanudar").json()
    assert r == {"reanudadas": 1, "solicitudes": [s["solicitud_id"]]}
    final = c.get(f"/v1/solicitudes/{s['solicitud_id']}").json()
    assert final["estado"] == "APROBADA" and final["cuota_mensual"] == 53.56
    saga = c.get("/v1/admin/sagas").json()[0]
    assert (saga["estado"], saga["intentos"]) == ("COMPLETADA", 2)
    assert len(fraude.correlaciones) == 1  # el paso de fraude no se repite al reanudar
    assert c.post("/v1/admin/sagas/reanudar").json()["reanudadas"] == 0


def test_saga_se_reanuda_al_reiniciar_el_servicio(config, nuevo_cliente):
    c1 = nuevo_cliente(config, Adaptadores(OCRFake(), FraudeFake(), ScoringQueSeCae()))
    sid = c1.post("/v1/solicitudes", json=cuerpo_solicitud("ANA")).json()["solicitud_id"]
    c2 = nuevo_cliente(replace(config, reanudar_sagas_al_iniciar=True))  # "nuevo proceso" sobre la misma base
    assert _esperar_estado(c2, sid)["estado"] == "APROBADA"


def test_scoring_lento_va_a_revision_antes_del_sla(config, nuevo_cliente):
    c = nuevo_cliente(replace(config, saga_timeout_total_s=1.0), Adaptadores(OCRFake(), FraudeFake(), ScoringFake(retardo_s=3)))
    inicio = time.monotonic()
    s = c.post("/v1/solicitudes", json=cuerpo_solicitud("ANA")).json()
    assert time.monotonic() - inicio < 2.5
    assert s["estado"] == "EN_REVISION" and s["motivos"] == ["SCORING_NO_DISPONIBLE"]
    assert s["segundos_hasta_decision"] < 2.5


def test_presupuesto_por_defecto_cumple_el_sla_de_90s():
    assert Config().saga_timeout_total_s == 85 < 90


# --- A5: comercios afiliados ------------------------------------------------------------------------
def test_ana_compra_250_en_com_001(cliente, bus):
    r = cliente.post("/v1/comercios/COM-001/solicitudes", json={"documento_numero": "10000001", "monto_usd": 250})
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["estado"] == "APROBADA" and s["comercio_id"] == "COM-001"
    assert s["cuota_mensual"] == cuota_francesa(250, 0.02, 6)
    credito = bus.de_tipo("CreditoAprobado")[0]["datos"]
    assert credito["canal_desembolso"] == {"tipo": "BANCO", "proveedor": "COMERCIO-COM-001", "cuenta": COMERCIOS["COM-001"]["cuenta"]}
    assert credito["solicitud_id"] == s["solicitud_id"]
    assert bus.de_tipo("SolicitudRecibida")[0]["datos"]["comercio_id"] == "COM-001"


def test_comercios_catalogo_y_errores(cliente):
    assert [c["comercio_id"] for c in cliente.get("/v1/comercios").json()] == ["COM-001", "COM-002", "COM-003"]
    r = cliente.post("/v1/comercios/COM-999/solicitudes", json={"documento_numero": "10000001", "monto_usd": 250})
    assert r.status_code == 404 and r.json()["error"]["codigo"] == "COMERCIO_NO_ENCONTRADO"
    assert cliente.post("/v1/comercios/COM-001/solicitudes", json={"documento_numero": "10000001", "monto_usd": 10}).status_code == 422


# --- A7: trazabilidad técnica ------------------------------------------------------------------------
def _respuestas_http(capturas, fraude_status=200):
    def manejador(request: httpx.Request) -> httpx.Response:
        cuerpo = json.loads(request.content)
        capturas.append((request.url.path, request.headers.get("X-Correlacion-Id"), cuerpo))
        if request.url.path == "/v1/verificaciones":
            if fraude_status != 200:
                return httpx.Response(fraude_status, json={"error": {"codigo": "X", "mensaje": "x"}})
            return httpx.Response(200, json={"verificacion_id": "VER-0a1b2c3d4e5f", "solicitud_id": cuerpo["solicitud_id"],
                                             "documento_numero": cuerpo["documento_numero"], **esperado("ANA")["fraude"],
                                             "evaluado_en": "2026-12-08T23:30:00.000Z", "duracion_ms": 5})
        s = esperado("ANA")["scoring_v1"]
        return httpx.Response(200, json={"evaluacion_id": "EVA-0a1b2c3d4e5f", "solicitud_id": cuerpo["solicitud_id"],
                                         "documento_numero": cuerpo["documento_numero"], "modelo": {"version": "v1"},
                                         "probabilidad_incumplimiento": s["probabilidad_incumplimiento"], "puntaje": s["puntaje"],
                                         "banda": s["banda"], "shap_valor_base": s["shap_valor_base"],
                                         "explicacion_shap": s["explicacion_shap"], "datos_degradados": False, "fuentes": []})
    return httpx.Client(transport=httpx.MockTransport(manejador))


def test_correlacion_llega_a_fraude_y_scoring_por_http(config, nuevo_cliente):
    capturas = []
    config_http = replace(config, fraude_modo="http", scoring_modo="http")
    c = nuevo_cliente(config_http, crear_adaptadores(config_http, _respuestas_http(capturas)))
    s = c.post("/v1/solicitudes", json=cuerpo_solicitud("ANA")).json()
    assert s["estado"] == "APROBADA" and s["puntaje"] == 792
    assert [(ruta, cid) for ruta, cid, _ in capturas] == [("/v1/verificaciones", s["solicitud_id"]), ("/v1/evaluaciones", s["solicitud_id"])]
    assert set(capturas[0][2]) <= {"solicitud_id", "documento_numero", "documento_imagen_base64", "telefono", "dispositivo_id"}
    assert capturas[1][2] == {"solicitud_id": s["solicitud_id"], "documento_numero": "10000001", "monto_usd": 300.0, "plazo_meses": 6}


def test_fraude_http_con_error_es_no_disponible(config, nuevo_cliente):
    config_http = replace(config, fraude_modo="http", scoring_modo="http")
    c = nuevo_cliente(config_http, crear_adaptadores(config_http, _respuestas_http([], fraude_status=500)))
    s = c.post("/v1/solicitudes", json=cuerpo_solicitud("ANA")).json()
    assert s["estado"] == "EN_REVISION" and s["motivos"] == ["FRAUDE_NO_DISPONIBLE"]


def test_ocr_http_del_simulador(config, nuevo_cliente):
    def manejador(request):
        return httpx.Response(200, json={"legible": True, "documento_numero": "10000001", "nombre_completo": "Ana Quispe Mamani",
                                         "fecha_nacimiento": "1994-03-12"})
    config_http = replace(config, modo_externos="http")
    adaptadores = crear_adaptadores(config_http, httpx.Client(transport=httpx.MockTransport(manejador)))
    adaptadores.fraude, adaptadores.scoring = FraudeFake(), ScoringFake()
    s = nuevo_cliente(config_http, adaptadores).post("/v1/solicitudes", json=cuerpo_solicitud("ANA")).json()
    assert s["estado"] == "APROBADA" and s["documento_numero"] == "10000001"


def test_logs_json_por_linea_con_correlacion():
    salida = io.StringIO()
    handler = logging.StreamHandler(salida)
    handler.setFormatter(FormateadorJSON("solicitudes"))
    log = logging.getLogger("neolend.solicitudes.prueba_json")
    log.addHandler(handler)
    try:
        with con_correlacion("SOL-0a1b2c3d4e5f"):
            log.warning("hola %s", "mundo")
    finally:
        log.removeHandler(handler)
    linea = json.loads(salida.getvalue().strip())
    assert set(linea) == {"ts", "nivel", "servicio", "correlacion_id", "msg"}
    assert (linea["nivel"], linea["servicio"], linea["correlacion_id"], linea["msg"]) == ("WARNING", "solicitudes", "SOL-0a1b2c3d4e5f", "hola mundo")


def test_cabecera_de_correlacion_se_devuelve(cliente):
    r = cliente.get("/salud", headers={"X-Correlacion-Id": "SOL-0a1b2c3d4e5f"})
    assert r.headers["x-correlacion-id"] == "SOL-0a1b2c3d4e5f"
