"""T3: POST /v1/evaluaciones (fuentes en paralelo, firma, persistencia, ScoreCalculado), claves públicas y dependencias."""
import uuid

from neolend_common.cripto import sin_firma, verificar_firma


def _sid():
    return f"SOL-{uuid.uuid4().hex[:12]}"


def evaluar(cliente, doc, monto=300, plazo=6, sid=None):
    return cliente.post("/v1/evaluaciones", json={"solicitud_id": sid or _sid(), "documento_numero": doc,
                                                   "monto_usd": monto, "plazo_meses": plazo})


def _clave(cliente, clave_id):
    claves = cliente.get("/v1/claves-publicas").json()["claves"]
    return next(c["clave_publica_b64"] for c in claves if c["clave_id"] == clave_id)


def test_ana_792_A_firmada_y_publicada(cliente, bus):
    sid = _sid()
    r = evaluar(cliente, "10000001", sid=sid)
    assert r.status_code == 200, r.text
    e = r.json()
    assert e["puntaje"] == 792 and e["banda"] == "A"
    assert e["probabilidad_incumplimiento"] == 0.1056
    assert e["datos_degradados"] is False
    assert e["modelo"]["version"] == "v1" and e["modelo"]["color"] == "BLUE"
    assert {f["fuente"]: f["estado"] for f in e["fuentes"]} == {
        "BURO": "OK", "SERVICIOS_PUBLICOS": "OK", "BILLETERAS": "OK", "ECOMMERCE": "OK"}
    assert all(f["hash_datos"] and len(f["hash_datos"]) == 64 for f in e["fuentes"])
    assert len(e["explicacion_shap"]) == 11
    assert e["explicacion_shap"][0]["variable"] == "buro_puntaje_norm"
    assert e["explicacion_shap"][0]["efecto"] == "REDUCE_RIESGO"     # buen buró reduce el riesgo
    # firma verificable con la clave pública publicada
    assert verificar_firma(_clave(cliente, e["firma"]["clave_id"]), sin_firma(e), e["firma"])
    # evento ScoreCalculado = evaluación firmada
    eventos = bus.de_tipo("ScoreCalculado")
    assert len(eventos) == 1
    assert eventos[0]["datos"] == e and eventos[0]["correlacion_id"] == sid and eventos[0]["fuente"] == "scoring"


def test_evaluacion_persistida_y_consultable(cliente):
    e = evaluar(cliente, "10000003", 1500, 12).json()
    r = cliente.get(f"/v1/evaluaciones/{e['evaluacion_id']}")
    assert r.status_code == 200 and r.json() == e
    assert e["puntaje"] == 816 and e["banda"] == "A"


def test_evaluacion_inexistente_404(cliente):
    r = cliente.get("/v1/evaluaciones/EVA-000000000000")
    assert r.status_code == 404 and r.json()["error"]["codigo"] == "EVALUACION_NO_ENCONTRADA"


def test_gabriela_degradada_643(cliente):
    e = evaluar(cliente, "10000007", 200, 3).json()
    buro = next(f for f in e["fuentes"] if f["fuente"] == "BURO")
    assert buro["estado"] == "NO_DISPONIBLE" and buro["hash_datos"] is None
    assert e["datos_degradados"] is True
    assert e["puntaje"] == 643 and e["banda"] == "B"


def test_elena_sin_historial_743(cliente):
    e = evaluar(cliente, "10000005", 250, 6).json()
    assert e["puntaje"] == 743 and e["datos_degradados"] is False


def test_segunda_evaluacion_usa_cache_del_buro(cliente):
    evaluar(cliente, "10000001")
    e = evaluar(cliente, "10000001").json()
    assert next(f for f in e["fuentes"] if f["fuente"] == "BURO")["estado"] == "CACHE"
    dep = cliente.get("/v1/dependencias").json()
    assert dep["buro"]["cache_aciertos"] == 1 and dep["buro"]["cache_entradas"] == 1


def test_fuente_rest_caida_marca_degradado(cliente):
    cliente.app.state.servicio.fuentes.fallar.add("ECOMMERCE")
    e = evaluar(cliente, "10000001").json()
    eco = next(f for f in e["fuentes"] if f["fuente"] == "ECOMMERCE")
    assert eco["estado"] == "NO_DISPONIBLE" and e["datos_degradados"] is True


def test_buro_caido_abre_el_circuito_y_sigue_respondiendo(cliente):
    cliente.app.state.servicio.buro.caido = True
    for i in range(7):
        r = evaluar(cliente, f"3000000{i}", 200, 6)
        assert r.status_code == 200
        assert next(f for f in r.json()["fuentes"] if f["fuente"] == "BURO")["estado"] == "NO_DISPONIBLE"
    dep = cliente.get("/v1/dependencias").json()
    assert dep["buro"]["estado_circuito"] == "ABIERTO"
    assert cliente.app.state.servicio.buro.llamadas == 5


def test_entrada_invalida_422(cliente):
    r = cliente.post("/v1/evaluaciones", json={"solicitud_id": "malo", "documento_numero": "10000001",
                                               "monto_usd": 300, "plazo_meses": 6})
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "SOLICITUD_INVALIDA"
    r = cliente.post("/v1/evaluaciones", json={"solicitud_id": _sid(), "documento_numero": "10000001",
                                               "monto_usd": 10, "plazo_meses": 6})
    assert r.status_code == 422


def test_claves_publicas(cliente):
    claves = cliente.get("/v1/claves-publicas").json()["claves"]
    assert claves[0]["algoritmo"] == "Ed25519" and claves[0]["clave_id"] == "scoring-region-a-1"


def test_dependencias_formato(cliente):
    dep = cliente.get("/v1/dependencias").json()
    assert set(dep["buro"]) >= {"estado_circuito", "fallos_ventana", "tokens_disponibles",
                                "cache_entradas", "cache_aciertos", "cache_fallos"}
    assert dep["buro"]["estado_circuito"] == "CERRADO"


def test_falla_del_bus_no_tumba_la_evaluacion(cliente):
    def explota(evento):
        raise RuntimeError("bus caído")
    cliente.app.state.servicio.bus.publicar = explota
    r = evaluar(cliente, "10000001")
    assert r.status_code == 200 and r.json()["puntaje"] == 792
    assert cliente.get(f"/v1/evaluaciones/{r.json()['evaluacion_id']}").status_code == 200
