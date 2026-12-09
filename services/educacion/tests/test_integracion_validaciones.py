"""Revisión de T6/A7: errores de entrada con el formato de AGENTS.md §3 y sin efectos secundarios."""
import pytest

FABIO = "10000006"


def lecciones(cliente, doc=FABIO, curso="CUR-001", fecha=None):
    for n in (1, 2, 3):
        body = {"documento_numero": doc, **({"fecha": fecha} if fecha else {})}
        assert cliente.post(f"/v1/cursos/{curso}/lecciones/{n}/completar", json=body).status_code == 200


@pytest.mark.parametrize("fecha", ["2026-13-45", "2026-12-08basura"])
def test_leccion_con_fecha_invalida_422_y_no_guarda_nada(cliente, fecha):
    r = cliente.post("/v1/cursos/CUR-001/lecciones/1/completar", json={"documento_numero": FABIO, "fecha": fecha})
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "DATOS_INVALIDOS"
    p = cliente.get(f"/v1/estudiantes/{FABIO}/progreso").json()
    assert p["puntos_totales"] == 0 and p["dias_activos"] == 0 and p["lecciones_completadas"] == {}


def test_evaluacion_con_fecha_invalida_no_cuenta_para_la_racha(cliente, bus):
    lecciones(cliente, fecha="2026-12-01")
    r = cliente.post("/v1/cursos/CUR-001/evaluacion", json={"documento_numero": FABIO, "respuestas": [2, 1, 0], "fecha": "2026-02-30"})
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "DATOS_INVALIDOS"
    assert cliente.get(f"/v1/estudiantes/{FABIO}/progreso").json()["dias_activos"] == 1
    assert bus.de_tipo("CursoCompletado") == []


def test_evaluacion_con_opcion_inexistente_422_sin_intento(cliente, bus):
    lecciones(cliente)
    r = cliente.post("/v1/cursos/CUR-001/evaluacion", json={"documento_numero": FABIO, "respuestas": [7, 1, -3]})
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "RESPUESTAS_INVALIDAS"
    assert cliente.app.state.db.execute("SELECT COUNT(*) FROM intentos").fetchone()[0] == 0
    assert bus.de_tipo("CursoCompletado") == []


def test_evaluacion_con_cantidad_incorrecta_422(cliente):
    lecciones(cliente)
    r = cliente.post("/v1/cursos/CUR-001/evaluacion", json={"documento_numero": FABIO, "respuestas": [2, 1]})
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "RESPUESTAS_INVALIDAS"


def test_mensaje_de_no_aprobado_dice_cuantas_faltan(cliente):
    lecciones(cliente)
    j = cliente.post("/v1/cursos/CUR-001/evaluacion", json={"documento_numero": FABIO, "respuestas": [2, 1, 2]}).json()
    assert j["aprobado"] is False and j["detalle"] == [True, True, False]
    assert "2 de 3" in j["mensaje"] and "3 de 3" in j["mensaje"]


@pytest.mark.parametrize("ruta", ["/v1/estudiantes/abc/progreso", "/v1/estudiantes/123/recomendaciones"])
def test_documento_invalido_en_la_ruta_422(cliente, ruta):
    r = cliente.get(ruta)
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "DATOS_INVALIDOS"


def test_ruta_inexistente_usa_el_formato_de_error(cliente):
    r = cliente.get("/v1/no-existe")
    assert r.status_code == 404 and r.json()["error"]["codigo"] == "NO_ENCONTRADO"
    r = cliente.delete("/v1/cursos")
    assert r.status_code == 405 and r.json()["error"]["codigo"] == "METODO_NO_PERMITIDO"


def test_ranking_zona_invalida_y_limite_invalido_422(cliente):
    assert cliente.get("/v1/ranking", params={"zona": "LUNAR"}).json()["error"]["codigo"] == "DATOS_INVALIDOS"
    assert cliente.get("/v1/ranking", params={"limite": 0}).status_code == 422


def test_progreso_muestra_el_reto_de_la_semana(cliente):
    cliente.post("/v1/cursos/CUR-001/lecciones/1/completar", json={"documento_numero": FABIO, "fecha": "2026-12-08"})
    p = cliente.get(f"/v1/estudiantes/{FABIO}/progreso", params={"fecha": "2026-12-10"}).json()
    assert p["reto_semanal"] == {"semana": "2026-W50", "lecciones": 1, "meta": 2, "cumplido": False, "puntos": 0}
    p = cliente.get(f"/v1/estudiantes/{FABIO}/progreso", params={"fecha": "2026-12-15"}).json()
    assert p["reto_semanal"]["semana"] == "2026-W51" and p["reto_semanal"]["lecciones"] == 0
    assert cliente.get(f"/v1/estudiantes/{FABIO}/progreso", params={"fecha": "nunca"}).status_code == 422


def test_outbox_reintenta_si_el_bus_esta_caido(config):
    """ADR-006: si el bus no acepta el evento, queda en el outbox y se publica después."""
    from fastapi.testclient import TestClient
    from neolend_common.bus import BusEnMemoria
    from educacion import api
    from educacion.main import create_app

    class BusCaido(BusEnMemoria):
        caido = True

        def publicar(self, evento):
            if self.caido:
                return False
            return super().publicar(evento)

    bus = BusCaido()
    with TestClient(create_app(config, bus=bus)) as c:
        lecciones(c)
        r = c.post("/v1/cursos/CUR-001/evaluacion", json={"documento_numero": FABIO, "respuestas": [2, 1, 0]})
        assert r.status_code == 200 and r.json()["aprobado"] is True
        assert bus.de_tipo("CursoCompletado") == []
        assert c.app.state.db.execute("SELECT COUNT(*) FROM outbox WHERE publicado=0").fetchone()[0] == 1
        bus.caido = False
        assert api.publicar_pendientes(c.app.state) == 1
        assert len(bus.de_tipo("CursoCompletado")) == 1
        assert api.publicar_pendientes(c.app.state) == 0  # no se publica dos veces
