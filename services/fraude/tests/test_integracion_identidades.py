import pytest
from cryptography.exceptions import InvalidTag
from fastapi.testclient import TestClient

from conftest import verificar
from neolend_common.contratos import cargar_json
from neolend_common.personas import perfil_externo
from fraude.main import create_app

ROBADAS = cargar_json("datos-prueba/identidades_robadas.json")["identidades"]


def test_biometria_cifrada_en_reposo(cliente):
    st = cliente.app.state
    for i in ROBADAS:
        doc = i["documento_numero"]
        texto = st.db.execute("SELECT plantilla_cifrada FROM identidades_robadas WHERE documento_numero=?", (doc,)).fetchone()[0]
        assert texto.startswith("v1:") and not any(str(x) in texto for x in i["plantilla_biometrica"])
        assert st.cifrador.descifrar_json(texto, aad=doc.encode()) == i["plantilla_biometrica"]
        with pytest.raises(InvalidTag):  # no se puede mover a otro documento
            st.cifrador.descifrar_json(texto, aad=b"otro")


def test_carga_idempotente_al_reiniciar(config, bus):
    for _ in range(2):
        with TestClient(create_app(config, bus=bus)) as c:
            r = c.get("/v1/identidades-robadas/resumen").json()
            assert r["total"] == len(ROBADAS) and sum(r["por_fuente"].values()) == r["total"]


def test_registrar_identidad_surte_efecto_y_sobrevive_al_reinicio(config, bus):
    vector = perfil_externo("10000001")["externo"]["identidad"]["plantilla_biometrica"]
    with TestClient(create_app(config, bus=bus)) as c:
        assert verificar(c, "10000001")["resultado"] == "LIMPIO"
        r = c.post("/v1/identidades-robadas", json={"documento_numero": "99000009", "fuente": "BANCO_ALIADO",
                                                    "plantilla_biometrica": vector})
        assert r.status_code == 201 and "plantilla" not in r.text
        assert verificar(c, "10000001")["reglas_activadas"] == ["BIOMETRIA_COINCIDE_IDENTIDAD_ROBADA"]
    with TestClient(create_app(config, bus=bus)) as c:
        assert verificar(c, "10000001")["resultado"] == "FRAUDE"


@pytest.mark.parametrize("vector", [[0.0] * 8, [0.123456] * 7, ["x"] * 8])
def test_identidad_invalida_no_devuelve_lo_recibido(cliente, vector):
    r = cliente.post("/v1/identidades-robadas", json={"documento_numero": "99000009", "fuente": "X", "plantilla_biometrica": vector})
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "PETICION_INVALIDA"
    assert "plantilla" not in r.text and "0.123456" not in r.text
