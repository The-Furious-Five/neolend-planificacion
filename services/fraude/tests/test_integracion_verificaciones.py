import json

import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import verificar
from neolend_common.contratos import cargar_json
from neolend_common.ids import nuevo_id
from neolend_common.personas import imagen_documento_base64, perfil_externo
from fraude.adaptadores import IdentidadHttp
from fraude.main import create_app

ESPERADOS = cargar_json("datos-prueba/resultados_esperados.json")["personas"]  # {documento: {...}}


@pytest.mark.parametrize("doc", list(ESPERADOS))
def test_las_8_personas(cliente, doc):
    e = ESPERADOS[doc]["fraude"]
    r = verificar(cliente, doc, documento_imagen_base64=imagen_documento_base64(doc))
    assert r["resultado"] == e["resultado"] and r["reglas_activadas"] == e["reglas_activadas"]
    assert r["similitud_maxima"] == pytest.approx(e["similitud_maxima"], abs=0.001)
    assert r["puntaje_riesgo"] == pytest.approx(e["puntaje_riesgo"], abs=0.001)
    assert cliente.get(f"/v1/verificaciones/{r['verificacion_id']}").json() == r


def test_repetir_el_mismo_documento_5_veces_no_activa_nada(cliente):
    assert [verificar(cliente, "10000001")["resultado"] for _ in range(5)] == ["LIMPIO"] * 5


def test_velocidad_a_la_vigesima(cliente):
    rs = [verificar(cliente, "10000001") for _ in range(20)]
    assert rs[18]["reglas_activadas"] == [] and rs[19]["reglas_activadas"] == ["VELOCIDAD_SOLICITUDES"]


def test_velocidad_y_red_solo_miran_su_ventana(cliente):
    for _ in range(19):
        verificar(cliente, "10000001", "+1")
    verificar(cliente, "10000002", "+1")
    db = cliente.app.state.db
    db.execute("UPDATE verificaciones SET evaluado_en='2020-01-01T00:00:00.000Z'")
    db.commit()
    assert verificar(cliente, "10000001", "+1")["reglas_activadas"] == []
    assert verificar(cliente, "10000005", "+1")["reglas_activadas"] == []


def test_documento_ilegible(cliente):
    r = verificar(cliente, "10000001", documento_imagen_base64="bm8gaGF5IG51bWVybw==")
    assert r["reglas_activadas"] == ["DOCUMENTO_ILEGIBLE"] and r["puntaje_riesgo"] == 0.5


@pytest.mark.parametrize("extra", [{"telefono": "+591 70000099"}, {"dispositivo_id": "equipo-70000099"}])
def test_red_de_fraude_y_componente_conexa(cliente, extra):
    docs = ["10000001", "10000002", "10000005"]
    rs = [verificar(cliente, d, **extra) for d in docs]
    assert [r["resultado"] for r in rs] == ["LIMPIO", "LIMPIO", "SOSPECHOSO"]
    assert rs[2]["reglas_activadas"] == ["RED_DE_FRAUDE"] and rs[2]["puntaje_riesgo"] == 0.65
    verificar(cliente, "10000003")  # ajeno a la red
    red = cliente.get("/v1/redes/10000001").json()
    assert {n["etiqueta"] for n in red["nodos"] if n["tipo"] == "DOCUMENTO"} == set(docs)
    assert red["es_red_de_fraude"] and red["total_documentos"] == 3
    ids = {n["id"] for n in red["nodos"]}
    assert len(ids) == len(red["nodos"]) and all(a["origen"] in ids and a["destino"] in ids for a in red["aristas"])
    assert "70000099" not in json.dumps(red)
    assert not cliente.get("/v1/redes/10000003").json()["es_red_de_fraude"]
    assert cliente.get("/v1/redes/99999999").status_code == 404


def test_contactos_vacios_no_conectan(cliente):
    for d in ("10000001", "10000002", "10000005"):
        r = cliente.post("/v1/verificaciones", json={"solicitud_id": nuevo_id("SOL"), "documento_numero": d,
                                                     "telefono": "", "dispositivo_id": ""}).json()
        assert r["resultado"] == "LIMPIO"


def test_explicacion_sin_biometria(cliente):
    r = cliente.get(f"/v1/verificaciones/{verificar(cliente, '10000008')['verificacion_id']}/explicacion")
    e = r.json()
    assert e["similitud_maxima"] == pytest.approx(0.88, abs=0.001) and e["reglas"][0]["umbral"] == 0.85
    assert e["identidad_mas_cercana"]["documento_enmascarado"].startswith("***") and e["identidad_mas_cercana"]["fuente"]
    assert "plantilla" not in r.text.lower()
    assert cliente.get("/v1/verificaciones/VER-000000000000/explicacion").status_code == 404


def test_estadisticas(cliente):
    for d in ("10000001", "10000004", "10000008"):
        verificar(cliente, d)
    e = cliente.get("/v1/estadisticas").json()
    assert e["total"] == 3 and e["por_resultado"] == {"LIMPIO": 1, "SOSPECHOSO": 1, "FRAUDE": 1}
    assert e["por_regla"]["DOCUMENTO_REPORTADO_ROBADO"] == 1 and e["latencia_p95_ms"] < 1000


def test_errores_con_formato_comun(cliente):
    r = cliente.get("/v1/verificaciones/VER-000000000000")
    assert r.status_code == 404 and r.json()["error"]["codigo"] == "VERIFICACION_NO_ENCONTRADA"
    r = cliente.post("/v1/verificaciones", json={"documento_numero": "abc", "telefono": "1"})
    assert r.status_code == 422 and "documento_numero" in r.json()["error"]["mensaje"]


# ---------- outbox ----------
def test_bus_caido_no_tumba_la_verificacion_ni_pierde_el_evento(cliente, bus, monkeypatch):
    original = bus.publicar
    monkeypatch.setattr(bus, "publicar", lambda e: False)
    r = verificar(cliente, "10000004")
    assert r["resultado"] == "FRAUDE" and bus.eventos == []
    assert cliente.get("/v1/estadisticas").json()["eventos_pendientes"] == 1
    monkeypatch.setattr(bus, "publicar", original)
    verificar(cliente, "10000001")
    assert [e["datos"]["documento_numero"] for e in bus.eventos] == ["10000004", "10000001"]
    assert cliente.get("/v1/estadisticas").json()["eventos_pendientes"] == 0


# ---------- modo http ----------
def test_modo_http(cliente):
    def simulador(req):
        if req.url.path == "/v1/identidad/ocr":
            return httpx.Response(200, json={"legible": False, "documento_numero": None})
        return httpx.Response(200, json=perfil_externo(json.loads(req.content)["documento_numero"])["externo"]["identidad"])
    cliente.app.state.identidad = IdentidadHttp("http://sim", 1, httpx.MockTransport(simulador))
    assert verificar(cliente, "10000008", documento_imagen_base64="eA==")["reglas_activadas"] == [
        "BIOMETRIA_SIMILAR_IDENTIDAD_ROBADA", "DOCUMENTO_ILEGIBLE"]


def test_registro_caido_responde_503_y_no_dice_limpio(cliente, bus):
    cliente.app.state.identidad = IdentidadHttp("http://sim", 1, httpx.MockTransport(lambda r: httpx.Response(500)))
    r = cliente.post("/v1/verificaciones", json={"solicitud_id": nuevo_id("SOL"), "documento_numero": "10000001", "telefono": "1"})
    assert r.status_code == 503 and r.json()["error"]["codigo"] == "REGISTRO_IDENTIDAD_NO_DISPONIBLE"
    assert bus.eventos == []


def test_sinteticas_en_el_servicio(config, bus):
    config.sinteticas = 500
    with TestClient(create_app(config, bus=bus)) as c:
        assert c.get("/v1/identidades-robadas/resumen").json()["por_fuente"]["SINTETICA"] == 500
        for doc, p in ESPERADOS.items():
            r = verificar(c, doc)
            assert r["resultado"] == p["fraude"]["resultado"]
            assert r["similitud_maxima"] == pytest.approx(p["fraude"]["similitud_maxima"], abs=0.001)
    config.sinteticas = 0  # apagarlas las retira de la base
    with TestClient(create_app(config, bus=bus)) as c:
        assert c.get("/v1/identidades-robadas/resumen").json()["total"] == 3
