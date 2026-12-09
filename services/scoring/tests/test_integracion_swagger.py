"""Swagger (/docs): POST /v1/evaluaciones trae el esquema del contrato y un ejemplo listo por persona (ANA primero)."""
from neolend_common.contratos import cargar_json, validar


def _cuerpo(cliente) -> dict:
    op = cliente.get("/openapi.json").json()["paths"]["/v1/evaluaciones"]["post"]
    return op["requestBody"]["content"]["application/json"]


def test_swagger_trae_un_ejemplo_valido_por_persona_con_ana_primero(cliente):
    ejemplos = _cuerpo(cliente)["examples"]
    personas = cargar_json("datos-prueba/resultados_esperados.json")["personas"]
    assert list(ejemplos)[0] == "ANA"
    assert set(ejemplos) == {p["alias"] for p in personas.values()}
    for nombre, e in ejemplos.items():
        validar("scoring.evaluacion.solicitud", e["value"])  # cada ejemplo cumple el contrato
        assert e["summary"].startswith(nombre)


def test_swagger_muestra_el_esquema_del_contrato(cliente):
    esquema = _cuerpo(cliente)["schema"]
    assert set(esquema["required"]) == {"solicitud_id", "documento_numero", "monto_usd", "plazo_meses"}
    assert esquema["additionalProperties"] is False
    assert esquema["properties"]["solicitud_id"]["pattern"] == "^SOL-[0-9a-f]{12}$"


def test_el_ejemplo_de_ana_da_792_a(cliente):
    ana = _cuerpo(cliente)["examples"]["ANA"]["value"]
    assert ana == {"solicitud_id": "SOL-000010000001", "documento_numero": "10000001", "monto_usd": 300.0, "plazo_meses": 6}
    r = cliente.post("/v1/evaluaciones", json=ana)
    assert r.status_code == 200, r.text
    assert r.json()["puntaje"] == 792 and r.json()["banda"] == "A"


def test_la_validacion_no_cambia(cliente):
    r = cliente.post("/v1/evaluaciones", json={"solicitud_id": "SOL-ANA001", "documento_numero": "10000001", "monto_usd": 300, "plazo_meses": 6})
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "SOLICITUD_INVALIDA"
