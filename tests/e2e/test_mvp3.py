"""MVP 3 (80 %): fraude biométrico en tiempo real, portal de inversionistas en tiempo real y educación gamificada."""
import json
import uuid

from conftest import U, esperar, eventos_de, solicitar
from neolend_common.contratos import validar


def test_mvp3_diego_bloqueado_por_fraude_sin_filtrar_biometria(http):
    s = solicitar(http, "DIEGO")
    assert s["estado"] == "RECHAZADA" and "FRAUDE_IDENTIDAD" in s["motivos"]
    fe = [e for e in eventos_de(http, s["solicitud_id"]) if e["tipo"] == "FraudeEvaluado"]
    assert fe and fe[0]["datos"]["resultado"] == "FRAUDE"
    assert "plantilla" not in json.dumps(fe[0]).lower()


def test_mvp3_hugo_sospechoso_va_a_revision(http):
    s = solicitar(http, "HUGO")
    assert s["estado"] == "EN_REVISION" and "FRAUDE_SOSPECHOSO" in s["motivos"]


def test_mvp3_fraude_contrato_directo(http):
    r = http.post(f"{U['fraude']}/v1/verificaciones", json={"solicitud_id": f"SOL-{uuid.uuid4().hex[:12]}", "documento_numero": "10000004",
                                                           "documento_imagen_base64": None, "telefono": "+59170000004", "dispositivo_id": None})
    assert r.status_code == 200, r.text
    validar("fraude.verificacion.respuesta", r.json())
    assert "plantilla" not in r.text.lower()


def test_mvp3_portal_inversionistas_refleja_la_cartera(http):
    s = solicitar(http, "ANA")
    assert s["estado"] in ("APROBADA", "DESEMBOLSADA")
    m = esperar(lambda: (lambda j: j if j["creditos_desembolsados"] >= 1 and j["cartera_vigente_usd"] > 0 else None)(http.get(f"{U['inversionistas']}/v1/metricas").json()),
                timeout=40, mensaje="métricas con cartera")
    validar("inversionistas.metricas.respuesta", m)
    assert m["tir_proyectada_anual"] is not None and m["flujo_caja_proyectado"]


def test_mvp3_curso_completado_mejora_score_con_modelo_v2(http):
    # Documento sintético propio: cualquier otro documento tiene perfil determinista, así que la
    # prueba no contamina a FABIO (10000006) ni la demo E-3.6 (590 C → 624 B).
    doc, curso = f"9{uuid.uuid4().int % 10**7:07d}", "CUR-001"
    http.post(f"{U['scoring']}/v1/modelos/desplegar", json={"version": "v2"})
    http.post(f"{U['scoring']}/v1/modelos/activar", json={"color": "GREEN", "activado_por": "e2e", "motivo": "educación"})
    try:
        def evaluar():
            return http.post(f"{U['scoring']}/v1/evaluaciones", json={
                "solicitud_id": f"SOL-{uuid.uuid4().hex[:12]}", "documento_numero": doc,
                "monto_usd": 450, "plazo_meses": 9}).json()
        base = esperar(lambda: (lambda x: x if x["variables_entrada"]["cursos_educacion"] == 0 else None)(evaluar()),
                       timeout=20, mensaje="línea base sin cursos")
        for n in (1, 2, 3):
            assert http.post(f"{U['educacion']}/v1/cursos/{curso}/lecciones/{n}/completar", json={"documento_numero": doc}).status_code == 200
        r = http.post(f"{U['educacion']}/v1/cursos/{curso}/evaluacion", json={"documento_numero": doc, "respuestas": [2, 1, 0]})
        assert r.status_code == 200 and r.json()["aprobado"] is True
        esperar(lambda: [e for e in http.get(f"{U['bus']}/v1/eventos", params={"tipo": "CursoCompletado", "limite": 1000}).json() if e["datos"]["documento_numero"] == doc],
                timeout=10, mensaje="CursoCompletado del documento sintético")
        e = esperar(lambda: (lambda x: x if x["variables_entrada"]["cursos_educacion"] >= 1 else None)(evaluar()),
                    timeout=20, mensaje="scoring con el curso aplicado")
        assert e["puntaje"] > base["puntaje"], (base["puntaje"], e["puntaje"])
    finally:
        http.post(f"{U['scoring']}/v1/modelos/rollback")
