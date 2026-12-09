"""T3: firma Ed25519 de la evaluación (contracts/firma/ESPECIFICACION_FIRMA.md)."""
from neolend_common.contratos import cargar_json
from neolend_common.cripto import Firmador, sin_firma, verificar_firma

VECTOR = cargar_json("firma/vector_prueba.json")


def test_reproduce_vector_de_prueba():
    f = Firmador.desde_semilla_hex(VECTOR["semilla_privada_hex"], VECTOR["clave_id"])
    assert f.clave_publica_b64 == VECTOR["clave_publica_b64"]
    assert f.firmar(VECTOR["objeto"]) == VECTOR["firma"]


def test_evaluacion_firmada_se_verifica_y_detecta_alteraciones():
    f = Firmador.generar("scoring-region-a-1")
    evaluacion = {"evaluacion_id": "EVA-0123456789ab", "puntaje": 792, "banda": "A", "explicacion_shap": [{"variable": "x", "contribucion": -0.5}]}
    evaluacion["firma"] = f.firmar(evaluacion)
    assert verificar_firma(f.clave_publica_b64, sin_firma(evaluacion), evaluacion["firma"])
    alterada = {**evaluacion, "puntaje": 850}
    assert not verificar_firma(f.clave_publica_b64, sin_firma(alterada), alterada["firma"])


def test_ejemplo_score_calculado_del_contrato_verifica_con_la_clave_del_vector():
    datos = cargar_json("eventos/ejemplos/ScoreCalculado.json")["datos"]
    assert verificar_firma(VECTOR["clave_publica_b64"], sin_firma(datos), datos["firma"])
