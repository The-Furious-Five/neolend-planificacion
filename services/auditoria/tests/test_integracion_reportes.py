import uuid
from copy import deepcopy
from datetime import datetime, timezone

from neolend_common.cripto import verificar_firma
from neolend_common.eventos import ejemplo

from test_integracion_libro import claves, enviar_ejemplos


def _periodo_actual():
    return datetime.now(timezone.utc).strftime("%Y-%m")


def _enviar_solicitud_y_decision(cliente, genero, aprobada, zona="URBANA", rango="26-35"):
    correlacion = f"SOL-{uuid.uuid4().hex[:12]}"
    sol = deepcopy(ejemplo("SolicitudRecibida"))
    sol["evento_id"] = str(uuid.uuid4())
    sol["correlacion_id"] = correlacion
    sol["agregado_id"] = correlacion
    sol["datos"]["solicitud_id"] = correlacion
    sol["datos"]["solicitante"]["segmento"] = {"genero": genero, "rango_edad": rango, "zona": zona}
    dec = deepcopy(ejemplo("DecisionCreditoTomada"))
    dec["evento_id"] = str(uuid.uuid4())
    dec["correlacion_id"] = correlacion
    dec["agregado_id"] = correlacion
    dec["datos"]["solicitud_id"] = correlacion
    dec["datos"]["decision"] = "APROBADA" if aprobada else "RECHAZADA"
    dec["datos"]["motivos"] = ["APROBACION_AUTOMATICA"] if aprobada else ["PUNTAJE_INSUFICIENTE"]
    cliente.post("/v1/eventos/entrantes", json=sol)
    cliente.post("/v1/eventos/entrantes", json=dec)
    return correlacion


def test_reporte_superintendencia_json_firmado(cliente):
    enviar_ejemplos(cliente)
    r = cliente.get("/v1/reportes/superintendencia", params={"periodo": _periodo_actual()})
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["periodo"] == _periodo_actual()
    assert any(d["solicitud_id"] == "SOL-0a1b2c3d4e5f" for d in rep["decisiones"])
    assert rep["totales_por_decision"]["APROBADA"] == 1
    assert rep["modelos_usados"] == ["v1"]
    assert len(rep["raiz_hash"]) == 64
    sin = {k: v for k, v in rep.items() if k != "firma"}
    assert verificar_firma(claves(cliente)[rep["firma"]["clave_id"]], sin, rep["firma"]) is True


def test_reporte_superintendencia_csv_con_bom_y_encabezado(cliente):
    enviar_ejemplos(cliente)
    r = cliente.get("/v1/reportes/superintendencia",
                    params={"periodo": _periodo_actual(), "formato": "csv"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    lineas = r.text.splitlines()
    assert lineas[0].lstrip("\ufeff") == "solicitud_id,decision,tipo,puntaje,banda,modelo_version,hash_registro"
    assert "SOL-0a1b2c3d4e5f" in r.text


def test_envio_al_regulador_devuelve_acuse(cliente):
    enviar_ejemplos(cliente)
    r = cliente.post("/v1/reportes/superintendencia/enviar", json={"periodo": _periodo_actual()})
    assert r.status_code == 200, r.text
    assert "SUP-ACK" in r.json()["acuse"]
    assert r.json()["firma_reporte"]["algoritmo"] == "Ed25519"


def test_reporte_de_sesgo_regla_4_5_y_z(cliente):
    for i in range(10):
        _enviar_solicitud_y_decision(cliente, "F", aprobada=i < 8)
    for i in range(10):
        _enviar_solicitud_y_decision(cliente, "M", aprobada=i < 5)
    r = cliente.get("/v1/reportes/sesgo", params={"periodo": _periodo_actual()})
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["n"] == 20
    genero = rep["atributos"]["genero"]
    assert genero["tasas"]["F"]["tasa"] == 0.8
    assert genero["tasas"]["M"]["tasa"] == 0.5
    assert genero["impacto_dispar"] == 0.625
    assert genero["alerta"] is True
    assert genero["p_valor"] is not None
    for atributo in ("genero", "rango_edad", "zona"):
        assert atributo in rep
    sin = {k: v for k, v in rep.items() if k != "firma"}
    assert verificar_firma(claves(cliente)[rep["firma"]["clave_id"]], sin, rep["firma"]) is True


def test_reporte_periodo_invalido(cliente):
    r = cliente.get("/v1/reportes/superintendencia", params={"periodo": "diciembre"})
    assert r.status_code == 400
    assert r.json()["error"]["codigo"] == "PERIODO_INVALIDO"
