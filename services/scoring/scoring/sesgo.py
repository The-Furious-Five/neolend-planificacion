"""A3: control de sesgo (IA no discriminatoria) antes de desplegar un modelo.
Puntúa 500 perfiles sintéticos deterministas (documentos 20000000..20000499) y calcula la tasa de banda A/B
por `genero` y por `zona`. Impacto dispar = mín/máx de esas tasas; si alguno es < 0,8 (regla de los 4/5) se rechaza.

`pesos_segmento` (opcional en el JSON del modelo, p. ej. {"zona": {"RURAL": 3.0}}) simula un modelo que usa
un atributo protegido, directamente o a través de un proxy. Las 11 variables del contrato no incluyen segmento,
así que este campo solo existe para poder probar que el control rechaza un modelo discriminatorio."""
import math
from functools import lru_cache

from neolend_common.personas import perfil_externo

from .modelo_referencia import calcular_variables, puntuar

UMBRAL_IMPACTO_DISPAR = 0.8
DOCS_SINTETICOS = [str(20000000 + i) for i in range(500)]
DIMENSIONES = ("genero", "zona")


@lru_cache(maxsize=1)
def muestra_sintetica() -> tuple:
    out = []
    for doc in DOCS_SINTETICOS:
        p = perfil_externo(doc)
        e = p["externo"]
        buro = None if e["buro"].get("comportamiento") == "FALLA" else e["buro"]
        out.append((dict(p["segmento"]), (buro, e["servicios_publicos"], e["billetera"], e["ecommerce"]),
                    p["solicitud_demo"]["monto_usd"], p["solicitud_demo"]["plazo_meses"]))
    return tuple(out)


def puntajes_muestra(modelo: dict) -> list[tuple[dict, int, str]]:
    """[(segmento, puntaje, banda)] de la muestra sintética con este modelo."""
    seg_pesos = modelo.get("pesos_segmento") or {}
    r = []
    for segmento, fuentes, monto, plazo in muestra_sintetica():
        x, _ = calcular_variables(*fuentes, 0, monto, plazo, modelo["medias_referencia"])
        s = puntuar(modelo, x)
        extra = sum(seg_pesos.get(dim, {}).get(segmento.get(dim), 0.0) for dim in DIMENSIONES)
        if extra:
            pd = s["probabilidad_incumplimiento"]
            logit = math.log(max(pd, 1e-9) / max(1 - pd, 1e-9)) + extra
            pd = 1 / (1 + math.exp(-logit))
            puntaje = int(math.floor(850 - 550 * pd + 0.5))
            u = modelo["umbrales_banda"]
            banda = "A" if puntaje >= u["A"] else "B" if puntaje >= u["B"] else "C" if puntaje >= u["C"] else "D"
            r.append((segmento, puntaje, banda))
        else:
            r.append((segmento, s["puntaje"], s["banda"]))
    return r


def impacto_dispar(tasas: dict) -> float:
    valores = list(tasas.values())
    mx = max(valores) if valores else 0.0
    return 1.0 if mx == 0 else round(min(valores) / mx, 4)


def auditar_sesgo(modelo: dict) -> dict:
    conteo = {dim: {} for dim in DIMENSIONES}
    filas = puntajes_muestra(modelo)
    for segmento, _, banda in filas:
        for dim in DIMENSIONES:
            ab, n = conteo[dim].get(segmento[dim], (0, 0))
            conteo[dim][segmento[dim]] = (ab + (banda in ("A", "B")), n + 1)
    tasas = {dim: {g: round(ab / n, 4) for g, (ab, n) in grupos.items()} for dim, grupos in conteo.items()}
    impacto = {dim: impacto_dispar(t) for dim, t in tasas.items()}
    return {"muestras": len(filas), "umbral": UMBRAL_IMPACTO_DISPAR, "tasas_AB": tasas, "impacto_dispar": impacto,
            "aprobado": all(v >= UMBRAL_IMPACTO_DISPAR for v in impacto.values())}
