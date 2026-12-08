import pytest

from ayudas import desembolsar, enviar, evento
from inversionistas import api


def test_metricas_por_fondo_suman_el_total(cliente):
    for i in range(7):
        desembolsar(cliente, documento=f"1000000{i}", monto_usd=300.0 + i, banda="ABC"[i % 3])
    total = cliente.get("/v1/metricas").json()
    ids = [f["fondo_id"] for f in cliente.get("/v1/fondos").json()]
    partes = [cliente.get(f"/v1/fondos/{i}/metricas").json() for i in ids]
    assert len(ids) == 5
    assert sum(p["cartera_vigente_usd"] for p in partes) == pytest.approx(total["cartera_vigente_usd"])
    assert sum(p["creditos_activos"] for p in partes) == 7
    r = cliente.get("/v1/fondos/FON-99/metricas")
    assert r.status_code == 404 and r.json()["error"]["codigo"] == "FONDO_NO_ENCONTRADO"


def test_fondo_muestra_utilizacion_de_limites(cliente):
    desembolsar(cliente, banda="C", monto_usd=3000.0)
    f = cliente.get("/v1/fondos/FON-03").json()
    assert f["exposicion_usd"] == 3000 and f["capital_disponible_usd"] == 297000 and f["creditos"] == 1
    assert f["limites"] == {"banda_c": {"maximo": 0.25, "utilizacion": 0.01}, "deudor": {"maximo": 0.05, "utilizacion": 0.01}}
    assert cliente.get("/v1/fondos/FON-99").status_code == 404


def test_historia_crece_con_los_eventos(cliente):
    cid = desembolsar(cliente)
    enviar(cliente, evento("CronogramaGenerado", cid))
    h = cliente.get("/v1/historia").json()
    assert [x["cartera_vigente_usd"] for x in h] == [0, 300, 300]
    assert set(h[0]) == {"en", "cartera_vigente_usd", "par30"}
    enviar(cliente, evento("PagoRegistrado", cid))
    assert len(cliente.get("/v1/historia").json()) == 4
    assert [x["cartera_vigente_usd"] for x in cliente.get("/v1/historia?limite=2").json()] == [300, 252.44]


def test_escenarios_no_modifican_el_estado(cliente):
    desembolsar(cliente)
    antes = cliente.get("/v1/metricas").json()
    r = cliente.post("/v1/escenarios", json={"multiplicador_pd": 1, "lgd": 0.6}).json()
    assert r["base"] == r["escenario"]
    assert r["base"]["perdida_esperada_usd"] == antes["exposicion"]["perdida_esperada_usd"]
    peor = cliente.post("/v1/escenarios", json={"multiplicador_pd": 1.5, "lgd": 0.7}).json()
    assert peor["escenario"]["perdida_esperada_usd"] > peor["base"]["perdida_esperada_usd"]
    assert {**cliente.get("/v1/metricas").json(), "actualizado_en": 0} == {**antes, "actualizado_en": 0}
    r = cliente.post("/v1/escenarios", json={"lgd": 2})
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "PETICION_INVALIDA"


def test_portal_sirve_el_html(cliente, tmp_path, monkeypatch):
    (tmp_path / "p.html").write_text("<title>Morosidad y exposición</title>", encoding="utf-8")
    monkeypatch.setattr(api, "PORTAL", tmp_path / "p.html")
    r = cliente.get("/portal")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"] and "exposición" in r.text
