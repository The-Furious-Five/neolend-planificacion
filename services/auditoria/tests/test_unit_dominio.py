import json

import pytest

from auditoria.dominio import (HASH_CERO, calcular_hash_registro, calcular_retener_hasta, calcular_sesgo,
                               construir_merkle, prueba_inclusion, verificar_cadena, verificar_prueba_inclusion,
                               z_dos_proporciones)


def _registro(secuencia, hash_anterior, hash_evento, registrado_en="2026-12-08T10:00:00.000Z"):
    return {
        "secuencia": secuencia,
        "registro_id": f"AUD-{secuencia:012x}",
        "hash_evento": hash_evento,
        "hash_anterior": hash_anterior,
        "hash_registro": calcular_hash_registro(hash_anterior, hash_evento, secuencia, registrado_en),
        "registrado_en": registrado_en,
    }


def _cadena_de_tres():
    r1 = _registro(1, HASH_CERO, "a" * 64)
    r2 = _registro(2, r1["hash_registro"], "b" * 64)
    r3 = _registro(3, r2["hash_registro"], "c" * 64)
    return [r1, r2, r3]


def test_cadena_valida_y_alteracion_detectada_en_secuencia_2():
    cadena = _cadena_de_tres()
    assert verificar_cadena(cadena)["valida"] is True
    cadena[1]["hash_evento"] = "9" * 64  # se altera un registro intermedio
    resultado = verificar_cadena(cadena)
    assert resultado["valida"] is False
    assert resultado["primer_error"]["secuencia"] == 2
    assert resultado["primer_error"]["motivo"] == "hash_registro_no_coincide"


def test_cadena_detecta_ruptura_de_enlace():
    cadena = _cadena_de_tres()
    cadena[2]["hash_anterior"] = "f" * 64
    r = verificar_cadena(cadena)
    assert r["valida"] is False and r["primer_error"]["secuencia"] == 3
    assert r["primer_error"]["motivo"] == "hash_anterior_no_encadena"


def test_cadena_detecta_payload_alterado():
    cadena = _cadena_de_tres()

    def descifrar(registro):
        return {"secuencia": registro["secuencia"]}

    # El hash_evento almacenado no corresponde con el sobre descifrado.
    r = verificar_cadena(cadena, descifrar_payload=descifrar)
    assert r["valida"] is False and r["primer_error"]["secuencia"] == 1
    assert r["primer_error"]["motivo"] == "payload_no_coincide_con_hash"


def test_cifrado_aes_con_aad_y_aad_equivocada(cifrador):
    sobre = {"evento_id": "e-1", "tipo": "SolicitudRecibida", "datos": {"monto_usd": 300.0}}
    texto = cifrador.cifrar(sobre, aad=b"AUD-000000000001")
    assert cifrador.descifrar_json(texto, aad=b"AUD-000000000001") == sobre
    with pytest.raises(Exception):
        cifrador.descifrar_json(texto, aad=b"AUD-000000000002")


def test_sesgo_regla_de_los_cuatro_quintos():
    datos = ([{"genero": "F", "rango_edad": "26-35", "zona": "URBANA", "aprobada": i < 8} for i in range(10)] +
             [{"genero": "M", "rango_edad": "26-35", "zona": "URBANA", "aprobada": i < 5} for i in range(10)])
    r = calcular_sesgo(datos)
    assert r["genero"]["impacto_dispar"] == 0.625
    assert r["genero"]["alerta"] is True
    assert r["genero"]["z"] is not None and r["genero"]["p_valor"] is not None


def test_z_dos_proporciones_caso_a_mano():
    # p1 = 0.8, p2 = 0.5, n = 10 cada uno, p_pool = 0.65 -> z ~ 1.40642, p bilateral ~ 0.15964
    r = z_dos_proporciones(10, 8, 10, 5)
    assert r["z"] == pytest.approx(1.40642, abs=1e-4)
    assert r["p_valor"] == pytest.approx(0.1596, abs=1e-3)


def test_merkle_pruebas_de_inclusion():
    hojas = [calcular_hash_registro(HASH_CERO, c * 64, i + 1, "2026-12-08T10:00:00.000Z")
             for i, c in enumerate("abcde")]
    arbol = construir_merkle(hojas)
    assert arbol["raiz"] != HASH_CERO
    for i, hoja in enumerate(hojas):
        prueba = prueba_inclusion(hojas, i)
        assert prueba["raiz"] == arbol["raiz"]
        assert verificar_prueba_inclusion(hoja, prueba["camino"], arbol["raiz"]) is True
    # Alterar una hoja rompe su prueba de inclusión.
    prueba_2 = prueba_inclusion(hojas, 2)
    assert verificar_prueba_inclusion("0" * 64, prueba_2["camino"], arbol["raiz"]) is False


def test_retencion_diez_anios():
    assert calcular_retener_hasta("2026-12-08T10:00:00.000Z", 10) == "2036-12-08"


def test_verificacion_de_firma_de_registro_con_clave_publica(firmador):
    cadena = _cadena_de_tres()
    for r in cadena:
        r["firma_registro"] = json.dumps(firmador.firmar({"hash_registro": r["hash_registro"]}))
    claves = {firmador.clave_id: firmador.clave_publica_b64}
    assert verificar_cadena(cadena, claves_publicas=claves)["valida"] is True
    cadena[0]["firma_registro"] = json.dumps({"algoritmo": "Ed25519", "clave_id": firmador.clave_id,
                                              "hash_sha256": "0" * 64, "firma_b64": "AAAA"})
    assert verificar_cadena(cadena, claves_publicas=claves)["primer_error"]["motivo"] == "firma_registro_invalida"
