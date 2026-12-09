"""A3: control de sesgo al desplegar (impacto dispar mín/máx de la tasa A/B por genero y zona; umbral 0,8)."""
import json
import shutil

import pytest
from fastapi.testclient import TestClient

from scoring.main import create_app
from scoring.modelo_referencia import DIR_MODELOS, cargar_modelo
from scoring.sesgo import UMBRAL_IMPACTO_DISPAR, auditar_sesgo, impacto_dispar


def test_impacto_dispar_basico():
    assert impacto_dispar({"F": 0.8, "M": 0.8}) == 1.0
    assert impacto_dispar({"F": 0.4, "M": 0.8}) == 0.5
    assert impacto_dispar({"F": 0.0, "M": 0.0}) == 1.0


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_v1_y_v2_pasan(version):
    r = auditar_sesgo(cargar_modelo(version))
    assert r["aprobado"] is True and r["muestras"] == 500
    assert set(r["tasas_AB"]["genero"]) == {"F", "M"}
    assert set(r["tasas_AB"]["zona"]) == {"URBANA", "PERIURBANA", "RURAL"}
    assert all(v >= UMBRAL_IMPACTO_DISPAR for v in r["impacto_dispar"].values())


def _modelo_con_zona():
    m = cargar_modelo("v2")
    m["version"] = "v5"
    m["pesos_segmento"] = {"zona": {"RURAL": 3.0}}    # peso artificial: penaliza a la zona rural
    return m


def test_modelo_con_peso_de_zona_se_rechaza():
    r = auditar_sesgo(_modelo_con_zona())
    assert r["aprobado"] is False
    assert r["impacto_dispar"]["zona"] < 0.8 and r["impacto_dispar"]["genero"] >= 0.8
    assert r["tasas_AB"]["zona"]["RURAL"] < r["tasas_AB"]["zona"]["URBANA"]


def test_desplegar_modelo_sesgado_422(tmp_path, config, bus):
    d = tmp_path / "modelos"
    shutil.copytree(DIR_MODELOS, d)
    m = {k: v for k, v in _modelo_con_zona().items() if k != "hash_sha256"}
    (d / "modelo_v5.json").write_text(json.dumps(m))
    config.dir_modelos = str(d)
    with TestClient(create_app(config, bus=bus)) as c:
        ok = c.post("/v1/modelos/desplegar", json={"version": "v2"})
        assert ok.status_code == 200 and ok.json()["auditoria_sesgo"]["aprobado"] is True
        r = c.post("/v1/modelos/desplegar", json={"version": "v5"})
        assert r.status_code == 422
        err = r.json()["error"]
        assert err["codigo"] == "SESGO_DETECTADO" and err["detalle"]["impacto_dispar"]["zona"] < 0.8
        assert c.get("/v1/modelos").json()["ranuras"]["GREEN"]["version"] == "v2"   # ranura intacta
