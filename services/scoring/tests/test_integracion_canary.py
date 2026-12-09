"""A1: canary determinista (int(sha256(solicitud_id),16) % 100 < porcentaje -> ranura inactiva) y comparación por color."""
from scoring.registro_modelos import RegistroModelos, cubeta_canary
from scoring.modelo_referencia import cargar_modelo


def _evaluar(cliente, sid, doc="10000001"):
    r = cliente.post("/v1/evaluaciones", json={"solicitud_id": sid, "documento_numero": doc, "monto_usd": 300, "plazo_meses": 6})
    assert r.status_code == 200, r.text
    return r.json()


def test_canary_sin_ranura_inactiva_409(cliente):
    r = cliente.post("/v1/modelos/canary", json={"porcentaje": 10})
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "RANURA_VACIA"


def test_canary_porcentaje_invalido_422(cliente):
    cliente.post("/v1/modelos/desplegar", json={"version": "v2"})
    for malo in (-1, 101, "diez", None):
        assert cliente.post("/v1/modelos/canary", json={"porcentaje": malo}).status_code == 422


def test_canary_10_por_ciento_de_200_ids_va_a_green(cliente):
    cliente.post("/v1/modelos/desplegar", json={"version": "v2"})
    r = cliente.post("/v1/modelos/canary", json={"porcentaje": 10})
    assert r.status_code == 200 and r.json()["canary_porcentaje"] == 10
    colores = [_evaluar(cliente, f"SOL-{i:012x}")["modelo"] for i in range(200)]
    verdes = [m for m in colores if m["color"] == "GREEN"]
    assert 12 <= len(verdes) <= 28                    # 10 % ± 4 %
    assert all(m["version"] == "v2" for m in verdes)
    assert all(m["version"] == "v1" for m in colores if m["color"] == "BLUE")
    assert cliente.get("/v1/modelos").json()["activo"] == "BLUE"     # el canary no cambia el activo

    comp = cliente.get("/v1/modelos/comparacion").json()
    assert comp["canary_porcentaje"] == 10 and comp["activo"] == "BLUE"
    assert comp["colores"]["GREEN"]["conteo"] == len(verdes)
    assert comp["colores"]["BLUE"]["conteo"] + comp["colores"]["GREEN"]["conteo"] == 200
    for c in ("BLUE", "GREEN"):
        d = comp["colores"][c]
        assert set(d) >= {"version", "conteo", "errores", "puntaje_medio", "pd_media", "pct_banda_AB"}
        assert d["puntaje_medio"] == 792 and d["pct_banda_AB"] == 100.0   # ANA es A en v1 y v2


def test_canary_es_determinista_por_solicitud(cliente):
    cliente.post("/v1/modelos/desplegar", json={"version": "v2"})
    cliente.post("/v1/modelos/canary", json={"porcentaje": 50})
    sid = "SOL-00000000002a"
    colores = {_evaluar(cliente, sid)["modelo"]["color"] for _ in range(5)}
    assert len(colores) == 1


def test_canary_0_y_activar_desactivan_el_canary(cliente):
    cliente.post("/v1/modelos/desplegar", json={"version": "v2"})
    cliente.post("/v1/modelos/canary", json={"porcentaje": 100})
    assert _evaluar(cliente, "SOL-000000000001")["modelo"]["color"] == "GREEN"
    cliente.post("/v1/modelos/canary", json={"porcentaje": 0})
    assert _evaluar(cliente, "SOL-000000000001")["modelo"]["color"] == "BLUE"
    cliente.post("/v1/modelos/canary", json={"porcentaje": 30})
    cliente.post("/v1/modelos/activar", json={"color": "GREEN", "activado_por": "nicole", "motivo": "canary ok"})
    assert cliente.get("/v1/modelos").json()["canary_porcentaje"] == 0


def test_unit_cubeta_y_registro():
    assert cubeta_canary("SOL-000000000000") == cubeta_canary("SOL-000000000000")
    assert 0 <= cubeta_canary("SOL-abcdefabcdef") < 100
    reg = RegistroModelos("v1")
    reg.cargar("GREEN", cargar_modelo("v2"))
    reg.fijar_canary(100)
    assert reg.tomar("SOL-000000000000")[0] == "GREEN"
    assert reg.tomar()[0] == "BLUE"           # sin solicitud_id no hay canary
