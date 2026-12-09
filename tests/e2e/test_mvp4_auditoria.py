"""MVP 4 — E2E independiente de auditoría (no necesita los demás servicios).

Publica en el bus los 5 eventos de ejemplo de una solicitud y comprueba que la auditoría
los registra, los firma, permite consultar la traza y genera el reporte regulatorio.

Se puede correr con el sistema levantado (`python tools/run_all.py --solo bus,simulador,auditoria`)
y luego:  pytest tests/e2e/test_mvp4_auditoria.py -v
o todo junto:  python tools/test_all.py --e2e --mvp 4
"""
import uuid
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

from conftest import U, clave_publica, esperar, http  # noqa: F401  (http es fixture de pytest)
from neolend_common.contratos import cargar_json, validar
from neolend_common.cripto import Firmador, sin_firma, verificar_firma
from neolend_common.eventos import ejemplo

TIPOS = ["SolicitudRecibida", "FraudeEvaluado", "ScoreCalculado", "DecisionCreditoTomada", "CreditoAprobado"]
RAIZ = Path(__file__).resolve().parents[2]
PERIODO = datetime.now(timezone.utc).strftime("%Y-%m")


def _nueva_correlacion() -> str:
    return f"SOL-{uuid.uuid4().hex[:12]}"


def _refirmar_scoring(datos: dict) -> None:
    """Vuelve a firmar el ScoreCalculado con la semilla pública de prueba (contracts/firma)."""
    vector = cargar_json("firma/vector_prueba.json")
    firmador = Firmador.desde_semilla_hex(vector["semilla_privada_hex"], vector["clave_id"])
    datos["firma"] = firmador.firmar(sin_firma(datos))


def _evaluacion_real(http, correlacion: str) -> dict | None:
    """Pide al scoring real una evaluación firmada; None si no está levantado.

    Con el scoring levantado, la auditoría valida contra la clave pública real del servicio, así que
    el `ScoreCalculado` sintético firmado con `contracts/firma` solo sirve cuando scoring no responde.
    """
    try:
        r = http.post(f"{U['scoring']}/v1/evaluaciones", json={
            "solicitud_id": correlacion, "documento_numero": "10000001",
            "monto_usd": 300, "plazo_meses": 6}, timeout=45)
        return r.json() if r.status_code == 200 else None
    except Exception:  # conexión rechazada: scoring no está levantado
        return None


def _preparar_eventos(correlacion: str, omitir_score: bool = False) -> list[dict]:
    eventos = []
    for tipo in TIPOS:
        if tipo == "ScoreCalculado" and omitir_score:
            continue  # lo publica el scoring real, ya firmado con su clave
        evento = deepcopy(ejemplo(tipo))
        evento["evento_id"] = str(uuid.uuid4())
        evento["correlacion_id"] = correlacion
        evento["agregado_id"] = correlacion
        evento["datos"]["solicitud_id"] = correlacion
        if tipo == "ScoreCalculado":
            evento["datos"]["evaluacion_id"] = f"EVA-{uuid.uuid4().hex[:12]}"
            _refirmar_scoring(evento["datos"])
        if tipo == "DecisionCreditoTomada":
            evento["datos"]["evaluacion_id"] = f"EVA-{uuid.uuid4().hex[:12]}"
        eventos.append(evento)
    return eventos


def _publicar(http, eventos: list[dict]) -> None:
    for evento in eventos:
        r = http.post(f"{U['bus']}/v1/eventos", json=evento)
        assert r.status_code in (200, 201), r.text


def _esperar_traza(http, correlacion: str) -> dict:
    def traer():
        r = http.get(f"{U['auditoria']}/v1/trazas/{correlacion}")
        if r.status_code != 200:
            return None
        t = r.json()
        tipos = {x["tipo"] for x in t["registros"]}
        return t if set(TIPOS) <= tipos else None
    return esperar(traer, timeout=30, mensaje=f"traza E2E de {correlacion}")


def test_mvp4_auditoria_independiente_de_punta_a_punta(http):
    correlacion = _nueva_correlacion()
    evaluacion = _evaluacion_real(http, correlacion)
    _publicar(http, _preparar_eventos(correlacion, omitir_score=evaluacion is not None))
    traza = _esperar_traza(http, correlacion)

    # Contrato y contenido de la traza.
    validar("auditoria.traza.respuesta", traza)
    assert traza["dictamen"]["firma_scoring_valida"] is True
    assert traza["dictamen"]["decision_final"] == "APROBADA"
    assert len(traza["dictamen"]["pesos_modelo"]) == 11
    assert len(traza["dictamen"]["variables_entrada"]) == 11
    assert traza["cadena_valida"] is True

    # Firma del paquete verificable por un tercero con la clave pública de auditoría.
    clave = clave_publica(http, "auditoria", traza["firma_paquete"]["clave_id"])
    assert verificar_firma(clave, {k: v for k, v in traza.items() if k != "firma_paquete"},
                           traza["firma_paquete"]) is True

    # La cadena completa (con registros de corridas anteriores) sigue siendo válida.
    verificacion = http.get(f"{U['auditoria']}/v1/verificacion/cadena").json()
    assert verificacion["valida"] is True and verificacion["primer_error"] is None

    # Reporte a la Superintendencia: JSON firmado, CSV con BOM y acuse del regulador.
    rep = http.get(f"{U['auditoria']}/v1/reportes/superintendencia",
                   params={"periodo": PERIODO}).json()
    assert correlacion in str(rep)
    assert verificar_firma(clave_publica(http, "auditoria", rep["firma"]["clave_id"]),
                           {k: v for k, v in rep.items() if k != "firma"}, rep["firma"]) is True
    csv = http.get(f"{U['auditoria']}/v1/reportes/superintendencia",
                   params={"periodo": PERIODO, "formato": "csv"}).text
    assert csv.lstrip("\ufeff").splitlines()[0].startswith("solicitud_id,decision,tipo")

    # Anclaje Merkle + prueba de inclusión de un registro de esta solicitud.
    anclaje = http.get(f"{U['auditoria']}/v1/anclajes", params={"periodo": PERIODO}).json()
    registro = traza["registros"][0]
    prueba = http.get(f"{U['auditoria']}/v1/pruebas-inclusion/{registro['registro_id']}",
                      params={"periodo": PERIODO}).json()
    assert prueba["raiz"] == anclaje["raiz"] and prueba["camino"]

    # Reporte de sesgo disponible y firmado.
    sesgo = http.get(f"{U['auditoria']}/v1/reportes/sesgo", params={"periodo": PERIODO}).json()
    for atributo in ("genero", "rango_edad", "zona"):
        assert atributo in sesgo["atributos"]
    assert "firma" in sesgo


def test_mvp4_consola_regulador_disponible(http):
    r = http.get(f"{U['auditoria']}/consola-regulador")
    assert r.status_code == 200
    assert "Consola del Regulador" in r.text
