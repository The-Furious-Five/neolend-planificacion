"""T6: la app móvil, la consola del analista y la caja del comercio se sirven y usan la API del contrato."""
import pytest


@pytest.mark.parametrize("ruta,textos", [
    ("/app", ["Solicitar", "Usar documento de prueba", "EventSource", "Idempotency-Key", "localStorage", "Número de celular"]),
    ("/analista", ["Consola del analista", "SHAP", "Aumenta el riesgo", "Reduce el riesgo", "/v1/revisiones"]),
    ("/pos", ["Caja del comercio", "/v1/comercios/"]),
])
def test_paginas_html(cliente, ruta, textos):
    r = cliente.get(ruta)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    for texto in textos:
        assert texto in r.text


def test_recursos_estaticos_y_documentos_de_prueba(cliente):
    assert cliente.get("/static/estilos.css").status_code == 200
    assert "NL" in cliente.get("/static/comun.js").text
    favicon = cliente.get("/static/favicon.svg")
    assert favicon.status_code == 200 and favicon.headers["content-type"].startswith("image/svg+xml")
    for pagina in ("/app", "/analista", "/pos"):
        assert 'rel="icon" href="/static/favicon.svg"' in cliente.get(pagina).text
    svg = cliente.get("/datos-prueba/documentos/ANA-10000001.svg")
    assert svg.status_code == 200 and b"10000001" in svg.content
    personas = cliente.get("/v1/datos-prueba/personas").json()
    assert len(personas) == 8 and personas[0]["imagen_url"].startswith("/datos-prueba/documentos/")
    for p in personas:
        assert cliente.get(p["imagen_url"]).status_code == 200


def test_raiz_redirige_a_la_app(cliente):
    r = cliente.get("/", follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"] == "/app"


def test_la_app_no_muestra_jerga_interna_al_usuario(cliente):
    html = cliente.get("/app").text
    # Los códigos solo se usan para elegir el texto; lo visible son frases en español
    assert "No podemos continuar con tu solicitud" in html and "identidad robada" not in html.lower()
