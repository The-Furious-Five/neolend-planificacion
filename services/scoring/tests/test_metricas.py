"""A6: GET /metrics en formato de texto de Prometheus (exposition format 0.0.4)."""
import re
import uuid

LINEA = re.compile(r'^[a-zA-Z_:][a-zA-Z0-9_:]*(\{[a-zA-Z_][a-zA-Z0-9_]*="[^"]*"(,[a-zA-Z_][a-zA-Z0-9_]*="[^"]*")*\})? -?[0-9.eE+-]+$|^.* \+Inf$')
COMENTARIO = re.compile(r"^# (HELP|TYPE) [a-zA-Z_:][a-zA-Z0-9_:]* .+$")


def _metricas(cliente) -> dict:
    r = cliente.get("/metrics")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/plain")
    valores = {}
    for linea in r.text.strip().splitlines():
        if linea.startswith("#"):
            assert COMENTARIO.match(linea), linea
            continue
        assert LINEA.match(linea), linea
        nombre, valor = linea.rsplit(" ", 1)
        valores[nombre] = float(valor)
    return valores, r.text


def _evaluar(cliente, doc="10000001"):
    assert cliente.post("/v1/evaluaciones", json={"solicitud_id": f"SOL-{uuid.uuid4().hex[:12]}", "documento_numero": doc,
                                                   "monto_usd": 300, "plazo_meses": 6}).status_code == 200


def test_formato_y_metricas_requeridas(cliente):
    _evaluar(cliente)
    _evaluar(cliente)
    v, texto = _metricas(cliente)
    for nombre, tipo in [("scoring_evaluaciones_total", "counter"), ("scoring_evaluacion_duracion_segundos", "histogram"),
                         ("scoring_circuito_estado", "gauge"), ("scoring_cache_aciertos_total", "counter")]:
        assert f"# TYPE {nombre} {tipo}" in texto and f"# HELP {nombre} " in texto
    assert v['scoring_evaluaciones_total{color="BLUE"}'] == 2
    assert v['scoring_evaluaciones_total{color="GREEN"}'] == 0
    assert v["scoring_circuito_estado"] == 0
    assert v["scoring_cache_aciertos_total"] == 1        # la segunda evaluación de ANA usó la caché


def test_histograma_acumulado_y_consistente(cliente):
    for _ in range(3):
        _evaluar(cliente)
    v, _ = _metricas(cliente)
    cubetas = [(k, x) for k, x in v.items() if k.startswith("scoring_evaluacion_duracion_segundos_bucket")]
    assert cubetas and cubetas[-1][0].endswith('le="+Inf"}')
    valores = [x for _, x in cubetas]
    assert valores == sorted(valores)                        # acumulado (no decreciente)
    assert valores[-1] == v["scoring_evaluacion_duracion_segundos_count"] == 3
    assert v["scoring_evaluacion_duracion_segundos_sum"] >= 0


def test_estado_del_circuito_abierto_es_2(cliente):
    cliente.app.state.servicio.buro.caido = True
    for i in range(6):
        _evaluar(cliente, f"3000000{i}")
    v, _ = _metricas(cliente)
    assert v["scoring_circuito_estado"] == 2


def test_evaluaciones_por_color_con_green(cliente):
    cliente.post("/v1/modelos/desplegar", json={"version": "v2"})
    cliente.post("/v1/modelos/activar", json={"color": "GREEN", "activado_por": "nicole", "motivo": "metricas"})
    _evaluar(cliente)
    v, _ = _metricas(cliente)
    assert v['scoring_evaluaciones_total{color="GREEN"}'] == 1
    assert v['scoring_modelo_activo{color="GREEN",version="v2"}'] == 1
