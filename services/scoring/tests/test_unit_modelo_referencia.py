"""T1: el modelo de referencia reproduce contracts/datos-prueba/resultados_esperados.json
(8 personas x v1/v2 x 0/1 curso) y cumple la propiedad SHAP (base + sum(phi) = logit(PD))."""
import math

import pytest

from neolend_common.contratos import cargar_json
from neolend_common.personas import perfil_externo
from scoring.modelo_referencia import VARIABLES, calcular_variables, cargar_modelo, puntuar

ESPERADOS = cargar_json("datos-prueba/resultados_esperados.json")["personas"]
CASOS = [(doc, version, cursos) for doc in ESPERADOS for version in ("v1", "v2") for cursos in (0, 1)]


def _fuentes(doc):
    ext = perfil_externo(doc)["externo"]
    buro = None if ext["buro"].get("comportamiento") == "FALLA" else ext["buro"]
    return buro, ext["servicios_publicos"], ext["billetera"], ext["ecommerce"]


def _evaluar(doc, version, cursos):
    modelo = cargar_modelo(version)
    sol = ESPERADOS[doc]["solicitud_demo"]
    variables, degradado = calcular_variables(*_fuentes(doc), cursos, sol["monto_usd"], sol["plazo_meses"],
                                              modelo["medias_referencia"])
    return variables, degradado, puntuar(modelo, variables)


def _clave(version, cursos):
    return f"scoring_{version}" + ("_1curso" if cursos else "")


@pytest.mark.parametrize("doc,version,cursos", CASOS)
def test_modelo_coincide_con_resultados_esperados(doc, version, cursos):
    esperado = ESPERADOS[doc][_clave(version, cursos)]
    variables, degradado, r = _evaluar(doc, version, cursos)
    assert r["probabilidad_incumplimiento"] == pytest.approx(esperado["probabilidad_incumplimiento"], abs=1e-3)
    assert abs(r["puntaje"] - esperado["puntaje"]) <= 1
    assert r["banda"] == esperado["banda"]
    assert degradado == esperado["datos_degradados"]
    assert [s["variable"] for s in r["explicacion_shap"]] == [s["variable"] for s in esperado["explicacion_shap"]]
    for k, v in esperado["variables_entrada"].items():
        assert variables[k] == pytest.approx(v, abs=1e-3), k


@pytest.mark.parametrize("doc,version,cursos", CASOS)
def test_propiedad_shap_suma_al_logit(doc, version, cursos):
    variables, _, r = _evaluar(doc, version, cursos)
    m = cargar_modelo(version)
    # logit exacto del modelo (la PD de la respuesta está redondeada a 4 decimales; con PD pequeña
    # log(pd/(1-pd)) de la PD redondeada se aleja ~1e-3 del logit real).
    logit = m["intercepto"] + sum(m["pesos"][k] * variables[k] for k in VARIABLES)
    assert 1 / (1 + math.exp(-logit)) == pytest.approx(r["probabilidad_incumplimiento"], abs=5e-5)
    suma = r["shap_valor_base"] + sum(s["contribucion"] for s in r["explicacion_shap"])
    assert suma == pytest.approx(logit, abs=1e-3)
    assert len(r["explicacion_shap"]) == len(VARIABLES) == 11


def test_casos_clave_del_contrato():
    assert _evaluar("10000001", "v1", 0)[2]["puntaje"] == 792            # ANA 792 A
    assert _evaluar("10000007", "v1", 0)[1] is True                       # GABRIELA degradada
    assert _evaluar("10000006", "v2", 1)[2]["banda"] == "B"               # FABIO v2 + 1 curso -> B


def test_hash_del_modelo_es_estable():
    assert cargar_modelo("v1")["hash_sha256"] == cargar_modelo("v1")["hash_sha256"]
    assert cargar_modelo("v1")["hash_sha256"] != cargar_modelo("v2")["hash_sha256"]
