from datetime import datetime, timedelta, timezone

import pytest

from desembolsos import dominio
from desembolsos.adaptadores import ErrorRiel, RielesFake


# --- selección de canal y respaldo ---
def test_billetera_respaldo_corresponsal_por_documento():
    plan = dominio.plan_canales("BILLETERA", "BILLETERA_B", "70000001", "10000001")
    assert plan == [("BILLETERA", "BILLETERA_B", "70000001", False),
                    ("CORRESPONSAL", "CORRESPONSAL_RED_1", "10000001", True)]


def test_banco_respaldo_billetera_misma_cuenta_y_luego_corresponsal():
    plan = dominio.plan_canales("BANCO", "BANCO_UNION", "CTA-1", "10000003")
    assert [p[0] for p in plan] == ["BANCO", "BILLETERA", "CORRESPONSAL"]
    assert plan[1][2] == "CTA-1"  # BILLETERA con la misma cuenta
    assert [p[3] for p in plan] == [False, True, True]


def test_corresponsal_sin_respaldo():
    assert dominio.plan_canales("CORRESPONSAL", "CORRESPONSAL_RED_1", "70000005", "10000005") == [
        ("CORRESPONSAL", "CORRESPONSAL_RED_1", "70000005", False)]


def test_canal_desconocido():
    with pytest.raises(ValueError):
        dominio.plan_canales("CHEQUE", "X", "1", "1")


# --- reintentos ---
def test_reintentos_tres_por_canal_con_esperas():
    esperas = []

    def falla():
        raise ErrorRiel("RIEL_NO_DISPONIBLE")

    res, n, err = dominio.con_reintentos(falla, (0.5, 1, 2), dormir=esperas.append)
    assert (res, n, err) == (None, 3, "RIEL_NO_DISPONIBLE")
    assert esperas == [0.5, 1, 2]


def test_reintentos_exito_en_el_segundo():
    llamadas = []

    def llamada():
        llamadas.append(1)
        if len(llamadas) < 2:
            raise ErrorRiel("TIMEOUT")
        return {"referencia": "X"}

    res, n, err = dominio.con_reintentos(llamada, (0, 0, 0), dormir=lambda s: None)
    assert res == {"referencia": "X"} and n == 2 and err == "TIMEOUT"


def test_reintentos_exito_al_primero_no_espera():
    esperas = []
    res, n, _ = dominio.con_reintentos(lambda: {"ok": 1}, (0.5, 1, 2), dormir=esperas.append)
    assert n == 1 and esperas == []


# --- enmascarado ---
@pytest.mark.parametrize("cuenta,esperado", [("70000001", "****0001"), ("CTA-100-10000003", "****0003"), ("12", "****12")])
def test_enmascarar(cuenta, esperado):
    assert dominio.enmascarar(cuenta) == esperado


# --- retiro, límites y conciliación ---
AHORA = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


def test_error_retiro():
    vence = "2026-12-11T12:00:00.000Z"
    assert dominio.error_retiro("COMPLETADO", vence, AHORA) is None
    assert dominio.error_retiro("RETIRADO", vence, AHORA) == "RETIRO_YA_REALIZADO"
    assert dominio.error_retiro("COMPLETADO", "2026-12-08T11:59:59.000Z", AHORA) == "CODIGO_VENCIDO"


def test_supera_limite():
    assert not dominio.supera_limite(9000, 1000, 10000)
    assert dominio.supera_limite(9000.01, 1000, 10000)
    assert not dominio.supera_limite(10 ** 9, 1, None)  # sin límite configurado


def test_necesita_conciliacion():
    hace_61 = (AHORA - timedelta(seconds=61)).isoformat().replace("+00:00", "Z")
    hace_10 = (AHORA - timedelta(seconds=10)).isoformat().replace("+00:00", "Z")
    assert dominio.necesita_conciliacion(hace_61, AHORA, 60)
    assert not dominio.necesita_conciliacion(hace_10, AHORA, 60)


# --- adaptador fake ---
def test_fake_falla_si_cuenta_contiene_falla():
    with pytest.raises(ErrorRiel):
        RielesFake().transferir("BILLETERA", "BILLETERA_A", "FALLA-1", 100, "CRE-1")


def test_fake_idempotente_y_codigo_retiro():
    r = RielesFake()
    a = r.transferir("CORRESPONSAL", "CORRESPONSAL_RED_1", "70000005", 250, "CRE-1")
    assert a == r.transferir("CORRESPONSAL", "CORRESPONSAL_RED_1", "70000005", 250, "CRE-1")
    assert len(a["codigo_retiro"]) == 6 and a["codigo_retiro"].isdigit() and a["referencia"].startswith("COR-")


def test_fake_banco_asincrono_y_consulta():
    r = RielesFake()
    a = r.transferir("BANCO", "BANCO_UNION", "CTA-1", 100, "CRE-2", callback_url="http://x/v1/rieles/callbacks")
    assert a["estado"] == "PROCESANDO"
    assert r.consultar_banco(a["referencia"])["estado"] == "COMPLETADA"
