"""T5: reconstrucción de proyecciones (ES/CQRS), verificación de la cadena, historial del agregado y consumidor."""
import copy
import sqlite3
import uuid

import pytest

from fabricas import ALIAS, cuerpo_solicitud
from neolend_common.eventos import ejemplo


def _evento(tipo, **datos):
    e = ejemplo(tipo)
    e["evento_id"] = str(uuid.uuid4())
    e["datos"].update(datos)
    return e


def test_reconstruir_proyecciones_deja_el_mismo_estado(cliente):
    ids = [cliente.post("/v1/solicitudes", json=cuerpo_solicitud(a)).json()["solicitud_id"] for a in ALIAS]
    cliente.post(f"/v1/revisiones/{ids[2]}/decision", json={"analista_id": "ana.risk", "decision": "APROBAR"})
    antes = {sid: cliente.get(f"/v1/solicitudes/{sid}").json() for sid in ids}
    revisiones_antes = {r["solicitud_id"]: cliente.get(f"/v1/revisiones/{r['solicitud_id']}").json()
                        for r in cliente.get("/v1/revisiones").json()}

    total = cliente.app.state.store.contar_eventos()
    cliente.app.state.db.con.execute("DELETE FROM rm_solicitudes")  # las proyecciones son desechables
    assert cliente.get(f"/v1/solicitudes/{ids[0]}").status_code == 404
    r = cliente.post("/v1/admin/proyecciones/reconstruir")
    assert r.status_code == 200 and r.json() == {"eventos_reaplicados": total}

    assert {sid: cliente.get(f"/v1/solicitudes/{sid}").json() for sid in ids} == antes
    revisiones_despues = {r["solicitud_id"]: cliente.get(f"/v1/revisiones/{r['solicitud_id']}").json()
                          for r in cliente.get("/v1/revisiones").json()}
    for rev in list(revisiones_antes.values()) + list(revisiones_despues.values()):
        rev.pop("sla_vencido")
    assert revisiones_despues == revisiones_antes


def test_verificar_event_store(cliente):
    for a in ("ANA", "CARLA"):
        cliente.post("/v1/solicitudes", json=cuerpo_solicitud(a))
    r = cliente.get("/v1/eventos-store/verificar").json()
    assert r["valida"] is True and r["eventos"] == cliente.app.state.store.contar_eventos() and r["agregados"] == 2


def test_verificar_detecta_manipulacion(cliente):
    sid = cliente.post("/v1/solicitudes", json=cuerpo_solicitud("ANA")).json()["solicitud_id"]
    con = cliente.app.state.db.con
    with pytest.raises(sqlite3.DatabaseError):
        con.execute("UPDATE eventos SET datos = '{}' WHERE agregado_id = ?", (sid,))
    con.execute("DROP TRIGGER eventos_sin_update")
    con.execute("UPDATE eventos SET datos = replace(datos, '300.0', '3000.0') WHERE agregado_id = ? AND version = 1", (sid,))
    r = cliente.get("/v1/eventos-store/verificar").json()
    assert r["valida"] is False and r["errores"][0]["agregado_id"] == sid


def test_historial_de_eventos_del_agregado(cliente):
    sid = cliente.post("/v1/solicitudes", json=cuerpo_solicitud("ANA")).json()["solicitud_id"]
    eventos = cliente.get(f"/v1/solicitudes/{sid}/eventos").json()
    assert [e["tipo"] for e in eventos] == ["SolicitudRecibida", "DocumentoProcesado", "VerificacionFraudeRegistrada",
                                           "EvaluacionRegistrada", "SolicitudAprobada"]
    assert [e["version"] for e in eventos] == [1, 2, 3, 4, 5]
    assert set(eventos[0]) == {"version", "tipo", "datos", "hash", "hash_anterior", "ocurrido_en"}
    assert eventos[0]["hash_anterior"] == "0" * 64
    assert all(eventos[i]["hash_anterior"] == eventos[i - 1]["hash"] for i in range(1, 5))
    assert cliente.get("/v1/solicitudes/SOL-000000000000/eventos").status_code == 404


# --- Consumidor --------------------------------------------------------------------------------
def test_curso_completado_es_idempotente_y_bonifica_la_tasa(cliente):
    evento = _evento("CursoCompletado", documento_numero="10000001", cursos_completados_total=1)
    r1 = cliente.post("/v1/eventos/entrantes", json=evento)
    r2 = cliente.post("/v1/eventos/entrantes", json=copy.deepcopy(evento))
    assert (r1.status_code, r1.json()["resultado"]) == (200, "PROCESADO")
    assert (r2.status_code, r2.json()["resultado"]) == (200, "DUPLICADO")
    fila = cliente.app.state.db.consultar_uno("SELECT cursos_completados FROM beneficios_educacion WHERE documento_numero = '10000001'")
    assert fila[0] == 1
    s = cliente.post("/v1/solicitudes", json=cuerpo_solicitud("ANA")).json()
    assert s["tasa_mensual"] == 0.019


def test_curso_bonificacion_maxima_y_total_acumulado(cliente):
    cliente.post("/v1/eventos/entrantes", json=_evento("CursoCompletado", documento_numero="10000001", cursos_completados_total=4))
    cliente.post("/v1/eventos/entrantes", json=_evento("CursoCompletado", documento_numero="10000001", cursos_completados_total=2))
    assert cliente.post("/v1/solicitudes", json=cuerpo_solicitud("ANA")).json()["tasa_mensual"] == 0.017


def test_desembolso_realizado_y_fallido(cliente):
    sid = cliente.post("/v1/solicitudes", json=cuerpo_solicitud("ANA")).json()["solicitud_id"]
    fallido = _evento("DesembolsoFallido", solicitud_id=sid)
    assert cliente.post("/v1/eventos/entrantes", json=fallido).json()["resultado"] == "PROCESADO"
    assert cliente.get(f"/v1/solicitudes/{sid}").json()["estado"] == "DESEMBOLSO_FALLIDO"
    realizado = _evento("DesembolsoRealizado", solicitud_id=sid)
    assert cliente.post("/v1/eventos/entrantes", json=realizado).json()["resultado"] == "PROCESADO"
    assert cliente.post("/v1/eventos/entrantes", json=realizado).json()["resultado"] == "DUPLICADO"
    assert cliente.get(f"/v1/solicitudes/{sid}").json()["estado"] == "DESEMBOLSADA"
    cliente.post("/v1/admin/proyecciones/reconstruir")
    assert cliente.get(f"/v1/solicitudes/{sid}").json()["estado"] == "DESEMBOLSADA"


def test_eventos_que_no_aplican_se_ignoran_con_200(cliente):
    desconocida = _evento("DesembolsoRealizado", solicitud_id="SOL-0a1b2c3d4e5f")
    assert cliente.post("/v1/eventos/entrantes", json=desconocida).json()["resultado"] == "IGNORADO"
    sid = cliente.post("/v1/solicitudes", json=cuerpo_solicitud("BRUNO")).json()["solicitud_id"]
    rechazada = _evento("DesembolsoRealizado", solicitud_id=sid)  # transición inválida: no se desembolsa un rechazo
    assert cliente.post("/v1/eventos/entrantes", json=rechazada).json()["resultado"] == "IGNORADO"
    otro = _evento("CreditoAprobado")
    assert cliente.post("/v1/eventos/entrantes", json=otro).json()["resultado"] == "IGNORADO"
    assert cliente.post("/v1/eventos/entrantes", json=otro).json()["resultado"] == "DUPLICADO"


def test_evento_invalido_va_a_la_dlq_con_400(cliente):
    malo = _evento("CursoCompletado")
    del malo["datos"]["documento_numero"]
    r = cliente.post("/v1/eventos/entrantes", json=malo)
    assert r.status_code == 400 and r.json()["error"]["codigo"] == "EVENTO_INVALIDO"
