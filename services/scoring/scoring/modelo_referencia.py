"""Implementación de REFERENCIA (escrita por el planificador) de: variables -> modelo logístico -> puntaje -> SHAP.
P2 puede reorganizarla, pero los números deben coincidir con contracts/datos-prueba/resultados_esperados.json
(las pruebas tests/test_unit_modelo_referencia.py lo verifican). Ver docs/arquitectura/04_PIPELINE_SCORING.md."""
import json
import math
from pathlib import Path

from neolend_common.cripto import sha256_hex
from neolend_common.finanzas import cuota_francesa_exacta

DIR_MODELOS = Path(__file__).resolve().parent / "modelos"
TASA_REFERENCIA_VARIABLE = 0.03   # tasa usada SOLO para estimar la carga de la cuota en la variable
INGRESO_REFERENCIA_SIN_DATOS = 600.0

VARIABLES = [
    "buro_puntaje_norm", "sin_historial_buro", "buro_moras_12m",
    "servicios_puntualidad", "servicios_antiguedad_anios",
    "billetera_ingreso_k", "billetera_recargas",
    "ecommerce_compras", "ecommerce_devoluciones",
    "carga_cuota_ingreso", "cursos_educacion",
]


def _clamp(x, lo, hi):
    return max(lo, min(hi, x))


def cargar_modelo(version: str, dir_modelos=None) -> dict:
    with open(Path(dir_modelos or DIR_MODELOS) / f"modelo_{version}.json", encoding="utf-8") as f:
        m = json.load(f)
    m["hash_sha256"] = sha256_hex({k: v for k, v in m.items() if k != "hash_sha256"})
    return m


def calcular_variables(buro, servicios, billetera, ecommerce, cursos_completados: int,
                       monto_usd: float, plazo_meses: int, medias: dict) -> tuple[dict, bool]:
    """Cada fuente es el dict crudo del adaptador o None si NO estuvo disponible.
    buro = {"encontrado": bool, "puntaje": int, "moras_12m": int, ...}
    Devuelve (variables, datos_degradados)."""
    degradado = False
    v = {}
    if buro is None:
        degradado = True
        v["buro_puntaje_norm"] = medias["buro_puntaje_norm"]
        v["sin_historial_buro"] = 0.0
        v["buro_moras_12m"] = medias["buro_moras_12m"]
    elif not buro.get("encontrado"):
        v["buro_puntaje_norm"] = medias["buro_puntaje_norm"]
        v["sin_historial_buro"] = 1.0
        v["buro_moras_12m"] = 0.0
    else:
        v["buro_puntaje_norm"] = _clamp((buro["puntaje"] - 300) / 550, 0.0, 1.0)
        v["sin_historial_buro"] = 0.0
        v["buro_moras_12m"] = float(min(buro.get("moras_12m", 0), 6))

    if servicios is None:
        degradado = True
        v["servicios_puntualidad"] = medias["servicios_puntualidad"]
        v["servicios_antiguedad_anios"] = medias["servicios_antiguedad_anios"]
    else:
        pagos = servicios.get("pagos_12m", 0)
        v["servicios_puntualidad"] = servicios["pagos_puntuales_12m"] / pagos if pagos > 0 else 0.5
        v["servicios_antiguedad_anios"] = min(servicios.get("meses_historial", 0), 60) / 12

    if billetera is None:
        degradado = True
        v["billetera_ingreso_k"] = medias["billetera_ingreso_k"]
        v["billetera_recargas"] = medias["billetera_recargas"]
        ingreso = INGRESO_REFERENCIA_SIN_DATOS
    else:
        ingreso = float(billetera["ingreso_mensual_promedio_usd"])
        v["billetera_ingreso_k"] = min(ingreso, 3000) / 1000
        v["billetera_recargas"] = min(billetera.get("recargas_moviles_mes", 0), 20) / 10

    if ecommerce is None:
        degradado = True
        v["ecommerce_compras"] = medias["ecommerce_compras"]
        v["ecommerce_devoluciones"] = medias["ecommerce_devoluciones"]
    else:
        v["ecommerce_compras"] = min(ecommerce.get("compras_12m", 0), 40) / 10
        v["ecommerce_devoluciones"] = _clamp(float(ecommerce.get("devoluciones_ratio", 0)), 0.0, 1.0)

    cuota = cuota_francesa_exacta(monto_usd, TASA_REFERENCIA_VARIABLE, plazo_meses)
    v["carga_cuota_ingreso"] = min(cuota / max(ingreso, 50.0), 2.0)
    v["cursos_educacion"] = float(min(max(cursos_completados, 0), 3))
    return v, degradado


def banda_de(puntaje: int, umbrales: dict) -> str:
    if puntaje >= umbrales["A"]:
        return "A"
    if puntaje >= umbrales["B"]:
        return "B"
    if puntaje >= umbrales["C"]:
        return "C"
    return "D"


def puntuar(modelo: dict, variables: dict) -> dict:
    """Regresión logística + SHAP exacto para modelo lineal en espacio log-odds:
    phi_i = w_i * (x_i - mu_i);  base = b0 + sum(w_i * mu_i);  base + sum(phi) = logit(x)."""
    w, mu, b0 = modelo["pesos"], modelo["medias_referencia"], modelo["intercepto"]
    logit = b0 + sum(w[k] * variables[k] for k in VARIABLES)
    pd = 1.0 / (1.0 + math.exp(-logit))
    puntaje = int(math.floor(850 - 550 * pd + 0.5))
    base = b0 + sum(w[k] * mu[k] for k in VARIABLES)
    shap = []
    for k in VARIABLES:
        phi = w[k] * (variables[k] - mu[k])
        shap.append({"variable": k, "valor": round(variables[k], 4), "contribucion": round(phi, 4),
                     "efecto": "AUMENTA_RIESGO" if phi > 0 else "REDUCE_RIESGO"})
    shap.sort(key=lambda s: (-abs(s["contribucion"]), s["variable"]))
    return {
        "probabilidad_incumplimiento": round(pd, 4),
        "puntaje": puntaje,
        "banda": banda_de(puntaje, modelo["umbrales_banda"]),
        "shap_valor_base": round(base, 4),
        "explicacion_shap": shap,
    }
