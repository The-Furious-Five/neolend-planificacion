"""T4: registro blue/green y smoke test (lógica pura)."""
import pytest

from scoring.modelo_referencia import cargar_modelo
from scoring.registro_modelos import ErrorSmokeTest, RegistroModelos, smoke_test


def test_smoke_test_v1_y_v2_pasan():
    for v in ("v1", "v2"):
        r = smoke_test(cargar_modelo(v))
        assert r["personas"] == 8 and 300 <= r["puntaje_min"] <= r["puntaje_max"] <= 850


def test_smoke_test_falla_con_modelo_incompleto():
    m = cargar_modelo("v2")
    del m["medias_referencia"]["billetera_recargas"]
    with pytest.raises(ErrorSmokeTest):
        smoke_test(m)


def test_smoke_test_falla_con_peso_no_numerico():
    m = cargar_modelo("v2")
    m["pesos"]["billetera_recargas"] = float("nan")
    with pytest.raises(ErrorSmokeTest):
        smoke_test(m)


def test_cambio_atomico_y_rollback():
    reg = RegistroModelos("v1")
    reg.cargar("GREEN", cargar_modelo("v2"))
    color, modelo = reg.tomar()
    anterior = reg.activar("GREEN")
    assert anterior == "v1" and reg.activo == "GREEN"
    assert (color, modelo["version"]) == ("BLUE", "v1")     # la referencia tomada no cambia
    assert reg.tomar()[1]["version"] == "v2"
    assert reg.rollback() == "BLUE"
