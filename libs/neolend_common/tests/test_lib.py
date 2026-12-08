import base64
import json

import pytest

from neolend_common import cripto, eventos, finanzas, personas
from neolend_common.bus import BusEnMemoria, ClienteBus
from neolend_common.contratos import ContratoInvalido, cargar_json, validar
from neolend_common.ids import nuevo_id


def test_vector_firma_reproducible():
    v = cargar_json("firma/vector_prueba.json")
    f = cripto.Firmador.desde_semilla_hex(v["semilla_privada_hex"], v["clave_id"])
    assert f.clave_publica_b64 == v["clave_publica_b64"]
    assert cripto.json_canonico(v["objeto"]).decode() == v["json_canonico_utf8"]
    assert f.firmar(v["objeto"]) == v["firma"]
    assert cripto.verificar_firma(v["clave_publica_b64"], v["objeto"], v["firma"])
    assert not cripto.verificar_firma(v["clave_publica_b64"], {**v["objeto"], "b": 3}, v["firma"])


def test_ejemplo_score_calculado_firmado_con_clave_de_prueba():
    v = cargar_json("firma/vector_prueba.json")
    datos = eventos.ejemplo("ScoreCalculado")["datos"]
    assert cripto.verificar_firma(v["clave_publica_b64"], cripto.sin_firma(datos), datos["firma"])


def test_aes_256_gcm_ida_y_vuelta_y_aad(tmp_path):
    c = cripto.CifradorAES.desde_archivo(str(tmp_path / "k"))
    t = c.cifrar({"cuenta": "70000001"}, aad=b"AUD-1")
    assert t.startswith("v1:") and "70000001" not in t
    assert c.descifrar_json(t, aad=b"AUD-1") == {"cuenta": "70000001"}
    with pytest.raises(Exception):
        c.descifrar(t, aad=b"AUD-2")


@pytest.mark.parametrize("tipo", eventos.TIPOS_EVENTO)
def test_ejemplos_validos(tipo):
    eventos.validar_evento(eventos.ejemplo(tipo))


def test_nuevo_evento_valido_y_invalido():
    datos = eventos.ejemplo("CursoCompletado")["datos"]
    e = eventos.nuevo_evento("CursoCompletado", "educacion", datos, correlacion_id="10000006")
    eventos.validar_evento(e)
    e["datos"]["curso_id"] = "X"
    with pytest.raises(ContratoInvalido):
        eventos.validar_evento(e)


def test_bus_en_memoria_valida():
    b = BusEnMemoria()
    b.publicar(eventos.ejemplo("CreditoAprobado"))
    assert len(b.de_tipo("CreditoAprobado")) == 1
    with pytest.raises(ContratoInvalido):
        b.publicar({"tipo": "Nada"})


def test_cliente_bus_aislado_no_falla():
    assert ClienteBus("").publicar(eventos.ejemplo("CreditoAprobado")) is True


def test_cuota_francesa():
    assert finanzas.cuota_francesa(300, 0.02, 6) == 53.56
    assert finanzas.cuota_francesa(250, 0.02, 6) == 44.63
    assert finanzas.cuota_francesa(120, 0.0, 12) == 10.0


def test_personas_y_ocr():
    ps = personas.cargar_personas()
    assert [p["alias"] for p in ps] == ["ANA", "BRUNO", "CARLA", "DIEGO", "ELENA", "FABIO", "GABRIELA", "HUGO"]
    assert personas.extraer_documento_de_imagen(personas.imagen_documento_base64("ANA")) == "10000001"
    assert personas.extraer_documento_de_imagen(base64.b64encode(b"sin numero").decode()) is None
    a, b = personas.perfil_externo("55554444"), personas.perfil_externo("55554444")
    assert a == b and a["alias"] is None and len(a["externo"]["identidad"]["plantilla_biometrica"]) == 8


def test_resultados_esperados_consistentes():
    r = cargar_json("datos-prueba/resultados_esperados.json")["personas"]
    assert r["10000001"]["decision_v1"]["decision"] == "APROBADA"
    assert r["10000004"]["fraude"]["resultado"] == "FRAUDE"
    assert r["10000006"]["scoring_v2_1curso"]["banda"] == "B"


def test_ids():
    assert nuevo_id("sol").startswith("SOL-") and len(nuevo_id("SOL")) == 16


def test_validar_api_schema():
    validar("scoring.evaluacion.respuesta", eventos.ejemplo("ScoreCalculado")["datos"])


def test_ejemplo_devuelve_copia():
    e = eventos.ejemplo("CreditoAprobado"); e["datos"]["monto_usd"] = "x"
    assert eventos.ejemplo("CreditoAprobado")["datos"]["monto_usd"] == 300.0
