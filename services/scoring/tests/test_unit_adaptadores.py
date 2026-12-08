"""T1: adaptadores fake de las 4 fuentes (buró, servicios públicos, billeteras, e-commerce)."""
import asyncio

import pytest

from scoring.adaptadores import AdaptadorBuroSOAP, AdaptadorFuentes, ErrorBuro, ErrorFuente


def _run(coro):
    return asyncio.run(coro)


def test_buro_fake_ana():
    b = AdaptadorBuroSOAP(modo="fake")
    r = _run(b.consultar("10000001"))
    assert r["encontrado"] is True and r["puntaje"] == 720 and r["moras_12m"] == 0
    assert b.llamadas == 1


def test_buro_fake_elena_sin_historial():
    r = _run(AdaptadorBuroSOAP(modo="fake").consultar("10000005"))
    assert r["encontrado"] is False


def test_buro_fake_gabriela_falla():
    with pytest.raises(ErrorBuro):
        _run(AdaptadorBuroSOAP(modo="fake").consultar("10000007"))


def test_buro_fake_caido_por_control():
    b = AdaptadorBuroSOAP(modo="fake")
    b.caido = True
    with pytest.raises(ErrorBuro):
        _run(b.consultar("10000001"))


def test_fuentes_fake_ana():
    f = AdaptadorFuentes(modo="fake")
    s = _run(f.servicios_publicos("10000001"))
    bi = _run(f.billetera("10000001"))
    e = _run(f.ecommerce("10000001"))
    assert s["documento_numero"] == "10000001" and s["pagos_12m"] >= s["pagos_puntuales_12m"]
    assert bi["ingreso_mensual_promedio_usd"] == pytest.approx(900.0)
    assert "devoluciones_ratio" in e and "compras_12m" in e


def test_fuentes_fake_documento_sintetico_determinista():
    f = AdaptadorFuentes(modo="fake")
    assert _run(f.billetera("20000123")) == _run(f.billetera("20000123"))


def test_fuente_fake_que_falla():
    f = AdaptadorFuentes(modo="fake")
    f.fallar.add("ECOMMERCE")
    with pytest.raises(ErrorFuente):
        _run(f.ecommerce("10000001"))
