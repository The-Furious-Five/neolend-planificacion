"""MVP 4 (100 %): trazabilidad auditada de decisiones de scoring con firma digital para la Superintendencia."""
from conftest import PERIODO, U, clave_publica, esperar, solicitar
from neolend_common.contratos import validar
from neolend_common.cripto import verificar_firma


def _traza_completa(http, sid):
    def f():
        r = http.get(f"{U['auditoria']}/v1/trazas/{sid}")
        if r.status_code != 200:
            return None
        t = r.json()
        tipos = {x.get("tipo") for x in t["registros"]}
        return t if {"SolicitudRecibida", "ScoreCalculado", "DecisionCreditoTomada"} <= tipos else None
    return esperar(f, timeout=40, mensaje="traza en auditoría")


def test_mvp4_traza_completa_con_variables_pesos_decision_y_firmas(http):
    s = solicitar(http, "ANA")
    t = _traza_completa(http, s["solicitud_id"])
    validar("auditoria.traza.respuesta", t)
    d = t["dictamen"]
    assert len(d["pesos_modelo"]) == 11 and len(d["variables_entrada"]) == 11
    assert d["decision_final"] in ("APROBADA", "DESEMBOLSADA") and d["firma_scoring_valida"] is True
    assert t["cadena_valida"] is True
    paquete = {k: v for k, v in t.items() if k != "firma_paquete"}
    assert verificar_firma(clave_publica(http, "auditoria", t["firma_paquete"]["clave_id"]), paquete, t["firma_paquete"])


def test_mvp4_decision_manual_trazada(http):
    s = solicitar(http, "CARLA")
    http.post(f"{U['solicitudes']}/v1/revisiones/{s['solicitud_id']}/decision", json={"analista_id": "beto.risk", "decision": "RECHAZAR", "comentario": "Sobreendeudamiento"})
    def f():
        t = http.get(f"{U['auditoria']}/v1/trazas/{s['solicitud_id']}").json()
        return t if t["dictamen"].get("tipo_decision") == "MANUAL" else None
    t = esperar(f, timeout=30, mensaje="decisión manual en la traza")
    assert t["dictamen"]["analista_id"] == "beto.risk"


def test_mvp4_cadena_inmutable_valida(http):
    r = http.get(f"{U['auditoria']}/v1/verificacion/cadena").json()
    assert r["valida"] is True and r["registros"] > 0 and r["primer_error"] is None


def test_mvp4_reporte_superintendencia_firmado_y_enviado(http):
    s = solicitar(http, "BRUNO")
    _traza_completa(http, s["solicitud_id"])
    rep = http.get(f"{U['auditoria']}/v1/reportes/superintendencia", params={"periodo": PERIODO}).json()
    assert s["solicitud_id"] in str(rep)
    sin = {k: v for k, v in rep.items() if k != "firma"}
    assert verificar_firma(clave_publica(http, "auditoria", rep["firma"]["clave_id"]), sin, rep["firma"])
    csv = http.get(f"{U['auditoria']}/v1/reportes/superintendencia", params={"periodo": PERIODO, "formato": "csv"}).text
    assert "solicitud_id" in csv.splitlines()[0]
    acuse = http.post(f"{U['auditoria']}/v1/reportes/superintendencia/enviar", json={"periodo": PERIODO}).json()
    assert "SUP-ACK" in str(acuse)
    assert http.get(f"{U['simulador']}/v1/regulador/reportes").json()


def test_mvp4_reporte_de_sesgo(http):
    r = http.get(f"{U['auditoria']}/v1/reportes/sesgo", params={"periodo": PERIODO})
    assert r.status_code == 200
    texto = str(r.json())
    for k in ("genero", "zona", "impacto_dispar"):
        assert k in texto
