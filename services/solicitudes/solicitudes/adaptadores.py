"""Adaptadores de dependencias externas (puertos y adaptadores): OCR, fraude y scoring, en modo `fake` y `http`.

- Modo fake: datos deterministas de `contracts/datos-prueba` (los MISMOS que usan los demás servicios).
- Modo http: llamada síncrona con timeout y cabecera `X-Correlacion-Id` (A7).
- Contrato: "si hay error o timeout → None" (SPEC §3). Las respuestas se normalizan con un lector tolerante:
  se valida el contrato completo (y se registra si no se cumple), pero solo se exige lo esencial para decidir,
  de modo que una desviación menor de otro servicio no tumbe el pipeline ni genere eventos fuera de contrato."""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from typing import Callable, Protocol

import httpx

from neolend_common.contratos import ContratoInvalido, cargar_json, validar
from neolend_common.ids import nuevo_id
from neolend_common.personas import extraer_documento_de_imagen, perfil_externo
from neolend_common.tiempo import ahora_iso

from .config import Config

log = logging.getLogger("neolend.solicitudes.adaptadores")

CABECERA_CORRELACION = "X-Correlacion-Id"
_RE_VER = re.compile(r"^VER-[0-9a-f]{12}$")
_RE_EVA = re.compile(r"^EVA-[0-9a-f]{12}$")
_RE_DOC = re.compile(r"^\d{6,12}$")
RESULTADOS_FRAUDE = ("LIMPIO", "SOSPECHOSO", "FRAUDE")
VARIABLES_MODELO = ["buro_puntaje_norm", "sin_historial_buro", "buro_moras_12m", "servicios_puntualidad",
                    "servicios_antiguedad_anios", "billetera_ingreso_k", "billetera_recargas", "ecommerce_compras",
                    "ecommerce_devoluciones", "carga_cuota_ingreso", "cursos_educacion"]


def _esperados() -> dict:
    return cargar_json("datos-prueba/resultados_esperados.json")["personas"]


# =================================================================================================
# Normalización (lector tolerante) -> formato interno que guardan los eventos de dominio
# =================================================================================================
def normalizar_fraude(resp: object, validar_contrato: bool = True) -> dict | None:
    if not isinstance(resp, dict) or resp.get("resultado") not in RESULTADOS_FRAUDE:
        log.warning("respuesta de fraude inutilizable: %r", str(resp)[:300])
        return None
    if validar_contrato:
        try:
            validar("fraude.verificacion.respuesta", resp)
        except ContratoInvalido as e:
            log.warning("respuesta de fraude fuera de contrato (se usa lo esencial): %s", e)
    vid = resp.get("verificacion_id")
    return {
        "verificacion_id": vid if isinstance(vid, str) and _RE_VER.match(vid) else None,
        "resultado": resp["resultado"],
        "puntaje_riesgo": resp.get("puntaje_riesgo"),
        "similitud_maxima": resp.get("similitud_maxima"),
        "reglas_activadas": list(resp.get("reglas_activadas") or []),
        "evaluado_en": resp.get("evaluado_en"),
        "duracion_ms": resp.get("duracion_ms"),
    }


def normalizar_evaluacion(resp: object, validar_contrato: bool = True) -> dict | None:
    if not isinstance(resp, dict):
        return None
    puntaje, banda, pd = resp.get("puntaje"), resp.get("banda"), resp.get("probabilidad_incumplimiento")
    esencial_ok = (isinstance(puntaje, int) and not isinstance(puntaje, bool) and 300 <= puntaje <= 850
                   and banda in ("A", "B", "C", "D") and isinstance(pd, (int, float)) and 0 <= pd <= 1)
    if not esencial_ok:
        log.warning("respuesta de scoring inutilizable (puntaje/banda/PD): %r", str(resp)[:300])
        return None
    if validar_contrato:
        try:
            validar("scoring.evaluacion.respuesta", resp)
        except ContratoInvalido as e:
            log.warning("respuesta de scoring fuera de contrato (se usa lo esencial): %s", e)
    eid = resp.get("evaluacion_id")
    modelo = resp.get("modelo") if isinstance(resp.get("modelo"), dict) else {}
    return {
        "evaluacion_id": eid if isinstance(eid, str) and _RE_EVA.match(eid) else None,
        "puntaje": puntaje,
        "banda": banda,
        "probabilidad_incumplimiento": float(pd),
        "datos_degradados": bool(resp.get("datos_degradados", False)),
        "modelo_version": modelo.get("version") or resp.get("modelo_version"),
        "explicacion_shap": list(resp.get("explicacion_shap") or []),
        "shap_valor_base": resp.get("shap_valor_base"),
        "fuentes": list(resp.get("fuentes") or []),
        "calculado_en": resp.get("calculado_en"),
    }


# =================================================================================================
# Puertos
# =================================================================================================
@dataclass(frozen=True)
class ResultadoOCR:
    legible: bool
    documento_numero: str | None
    nombre_completo: str | None


class PuertoOCR(Protocol):
    def extraer(self, imagen_base64: str, correlacion_id: str) -> ResultadoOCR: ...


class PuertoFraude(Protocol):
    def verificar(self, peticion: dict, correlacion_id: str) -> dict | None: ...


class PuertoScoring(Protocol):
    def evaluar(self, peticion: dict, correlacion_id: str) -> dict | None: ...


@dataclass
class Adaptadores:
    ocr: PuertoOCR
    fraude: PuertoFraude
    scoring: PuertoScoring


# =================================================================================================
# Fakes (deterministas)
# =================================================================================================
class _Registrador:
    """Guarda las correlaciones recibidas (para pruebas de trazabilidad, A7) y simula latencia opcional."""

    def __init__(self, retardo_s: float = 0.0):
        self.retardo_s = retardo_s
        self.correlaciones: list[str] = []

    def _registrar(self, correlacion_id: str) -> None:
        self.correlaciones.append(correlacion_id)
        if self.retardo_s:
            time.sleep(self.retardo_s)


class OCRFake(_Registrador):
    def extraer(self, imagen_base64: str, correlacion_id: str) -> ResultadoOCR:
        self._registrar(correlacion_id)
        documento = extraer_documento_de_imagen(imagen_base64)
        if not documento:
            return ResultadoOCR(False, None, None)
        return ResultadoOCR(True, documento, perfil_externo(documento)["nombre_completo"])


class FraudeFake(_Registrador):
    """Lee `fraude` de resultados_esperados.json; documentos desconocidos → LIMPIO."""

    def verificar(self, peticion: dict, correlacion_id: str) -> dict | None:
        self._registrar(correlacion_id)
        esperado = _esperados().get(peticion["documento_numero"], {}).get(
            "fraude", {"resultado": "LIMPIO", "similitud_maxima": 0.0, "puntaje_riesgo": 0.0, "reglas_activadas": []})
        return normalizar_fraude({"verificacion_id": nuevo_id("VER"), "solicitud_id": peticion["solicitud_id"],
                                  "documento_numero": peticion["documento_numero"], **esperado,
                                  "evaluado_en": ahora_iso(), "duracion_ms": 0}, validar_contrato=False)


def _shap_sintetico() -> list[dict]:
    return [{"variable": v, "valor": 0.0, "contribucion": 0.0, "efecto": "REDUCE_RIESGO"} for v in VARIABLES_MODELO]


class ScoringFake(_Registrador):
    """Lee `scoring_v1` de resultados_esperados.json; documentos desconocidos → banda B sintética."""

    def evaluar(self, peticion: dict, correlacion_id: str) -> dict | None:
        self._registrar(correlacion_id)
        esperado = _esperados().get(peticion["documento_numero"], {}).get("scoring_v1")
        if esperado is None:
            esperado = {"probabilidad_incumplimiento": 0.25, "puntaje": 650, "banda": "B", "shap_valor_base": -0.28,
                        "explicacion_shap": _shap_sintetico(), "datos_degradados": False}
        degradado = esperado["datos_degradados"]
        fuentes = [{"fuente": f, "estado": "NO_DISPONIBLE" if (degradado and f == "BURO") else "OK", "latencia_ms": 0,
                    "hash_datos": None} for f in ("BURO", "SERVICIOS_PUBLICOS", "BILLETERAS", "ECOMMERCE")]
        return normalizar_evaluacion({**esperado, "evaluacion_id": nuevo_id("EVA"), "modelo_version": "v1",
                                      "fuentes": fuentes, "calculado_en": ahora_iso()}, validar_contrato=False)


# =================================================================================================
# HTTP
# =================================================================================================
class _ClienteHttp:
    def __init__(self, base_url: str, timeout_s: float, cliente: httpx.Client | None = None):
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s
        self.cliente = cliente or httpx.Client()

    def _post(self, ruta: str, cuerpo: dict, correlacion_id: str) -> object | None:
        try:
            r = self.cliente.post(f"{self.base_url}{ruta}", json=cuerpo, timeout=self.timeout_s,
                                  headers={CABECERA_CORRELACION: correlacion_id})
        except httpx.HTTPError as e:
            log.warning("POST %s%s falló: %s", self.base_url, ruta, e)
            return None
        if r.status_code >= 300:
            log.warning("POST %s%s respondió %s: %s", self.base_url, ruta, r.status_code, r.text[:300])
            return None
        try:
            return r.json()
        except ValueError:
            log.warning("POST %s%s devolvió un cuerpo que no es JSON", self.base_url, ruta)
            return None


class OCRHttp(_ClienteHttp):
    """`POST {SIMULADOR_URL}/v1/identidad/ocr`. Si el OCR no está disponible se trata como ilegible (→ revisión)."""

    def extraer(self, imagen_base64: str, correlacion_id: str) -> ResultadoOCR:
        resp = self._post("/v1/identidad/ocr", {"imagen_base64": imagen_base64}, correlacion_id)
        if not isinstance(resp, dict) or not resp.get("legible"):
            return ResultadoOCR(False, None, None)
        documento = resp.get("documento_numero")
        if not isinstance(documento, str) or not _RE_DOC.match(documento):
            return ResultadoOCR(False, None, None)
        nombre = resp.get("nombre_completo") or perfil_externo(documento)["nombre_completo"]
        return ResultadoOCR(True, documento, nombre)


class FraudeHttp(_ClienteHttp):
    def verificar(self, peticion: dict, correlacion_id: str) -> dict | None:
        resp = self._post("/v1/verificaciones", peticion, correlacion_id)
        return normalizar_fraude(resp) if resp is not None else None


class ScoringHttp(_ClienteHttp):
    def evaluar(self, peticion: dict, correlacion_id: str) -> dict | None:
        resp = self._post("/v1/evaluaciones", peticion, correlacion_id)
        return normalizar_evaluacion(resp) if resp is not None else None


def crear_adaptadores(config: Config, cliente_http: httpx.Client | None = None) -> Adaptadores:
    """Elige fake/http según `MODO_EXTERNOS` (OCR), `FRAUDE_MODO` y `SCORING_MODO`."""
    def elegir(modo: str, fake: Callable[[], object], http: Callable[[], object]):
        if modo not in ("fake", "http"):
            raise ValueError(f"modo de adaptador desconocido: {modo}")
        return http() if modo == "http" else fake()

    return Adaptadores(
        ocr=elegir(config.modo_externos, OCRFake, lambda: OCRHttp(config.simulador_url, config.timeout_ocr_s, cliente_http)),
        fraude=elegir(config.fraude_modo, FraudeFake, lambda: FraudeHttp(config.fraude_url, config.timeout_fraude_s, cliente_http)),
        scoring=elegir(config.scoring_modo, ScoringFake,
                       lambda: ScoringHttp(config.scoring_url, config.timeout_scoring_s, cliente_http)),
    )
