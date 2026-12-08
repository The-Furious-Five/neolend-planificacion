"""Lógica pura del libro mayor de auditoría.

Aquí no hay red ni base de datos: cadenas de hashes, árbol de Merkle, retención y el
cálculo estadístico de sesgo (regla de los 4/5 + prueba z de dos proporciones, tarea A5).
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta

from neolend_common.cripto import sha256_hex, verificar_firma

HASH_CERO = "0" * 64
ATRIBUTOS_SESGO = ("genero", "rango_edad", "zona")


# ---------------------------------------------------------------------------
# Cadena de hashes (inmutabilidad)
# ---------------------------------------------------------------------------

def calcular_hash_registro(hash_anterior: str, hash_evento: str, secuencia: int, registrado_en: str) -> str:
    return sha256_hex(f"{hash_anterior}{hash_evento}{secuencia}{registrado_en}")


def verificar_cadena(registros: list[dict], descifrar_payload=None,
                     claves_publicas: dict | None = None) -> dict:
    """Recalcula la cadena completa.

    `descifrar_payload(registro) -> dict` (opcional) permite comprobar que el payload
    cifrado no fue alterado. `claves_publicas` (opcional) permite verificar las firmas.
    Devuelve {"valida", "registros", "primer_error"}.
    """
    anterior = HASH_CERO
    for i, r in enumerate(registros):
        secuencia = int(r["secuencia"])
        if r["hash_anterior"] != anterior:
            return {"valida": False, "registros": len(registros),
                    "primer_error": {"secuencia": secuencia, "motivo": "hash_anterior_no_encadena"}}
        esperado = calcular_hash_registro(anterior, r["hash_evento"], secuencia, r["registrado_en"])
        if esperado != r["hash_registro"]:
            return {"valida": False, "registros": len(registros),
                    "primer_error": {"secuencia": secuencia, "motivo": "hash_registro_no_coincide"}}
        if descifrar_payload is not None:
            try:
                sobre = descifrar_payload(r)
            except Exception as e:  # cifrado alterado o AAD equivocada
                return {"valida": False, "registros": len(registros),
                        "primer_error": {"secuencia": secuencia,
                                         "motivo": f"payload_no_descifrable: {type(e).__name__}"}}
            if sha256_hex(sobre) != r["hash_evento"]:
                return {"valida": False, "registros": len(registros),
                        "primer_error": {"secuencia": secuencia, "motivo": "payload_no_coincide_con_hash"}}
        if claves_publicas is not None:
            firma = r.get("firma_registro")
            if isinstance(firma, str):
                import json
                try:
                    firma = json.loads(firma)
                except ValueError:
                    return {"valida": False, "registros": len(registros),
                            "primer_error": {"secuencia": secuencia, "motivo": "firma_registro_ilegible"}}
            clave = claves_publicas.get((firma or {}).get("clave_id"))
            if not clave or not verificar_firma(clave, {"hash_registro": r["hash_registro"]}, firma):
                return {"valida": False, "registros": len(registros),
                        "primer_error": {"secuencia": secuencia, "motivo": "firma_registro_invalida"}}
        anterior = r["hash_registro"]
    return {"valida": True, "registros": len(registros), "primer_error": None}


# ---------------------------------------------------------------------------
# Árbol de Merkle por período (A1)
# ---------------------------------------------------------------------------

def _hash_par(izq: str, der: str) -> str:
    return sha256_hex(f"{izq}{der}")


def construir_merkle(hashes: list[str]) -> dict:
    """Devuelve {"raiz", "niveles"}. Si no hay hojas, la raíz es HASH_CERO."""
    if not hashes:
        return {"raiz": HASH_CERO, "niveles": [[]]}
    niveles = [list(hashes)]
    actual = list(hashes)
    while len(actual) > 1:
        if len(actual) % 2 == 1:
            actual = actual + [actual[-1]]
        actual = [_hash_par(actual[i], actual[i + 1]) for i in range(0, len(actual), 2)]
        niveles.append(list(actual))
    return {"raiz": actual[0], "niveles": niveles}


def prueba_inclusion(hashes: list[str], indice: int) -> dict:
    """Camino de Merkle para la hoja `indice` (0..n-1)."""
    if not hashes:
        raise ValueError("no hay hojas para construir la prueba")
    if not 0 <= indice < len(hashes):
        raise IndexError("índice de hoja fuera de rango")
    niveles = construir_merkle(hashes)["niveles"]
    camino = []
    idx = indice
    for nivel in range(len(niveles) - 1):
        actual = niveles[nivel]
        if len(actual) % 2 == 1:
            actual = actual + [actual[-1]]
        hermano = idx + 1 if idx % 2 == 0 else idx - 1
        camino.append({"hash": actual[hermano], "posicion": "DERECHA" if idx % 2 == 0 else "IZQUIERDA"})
        idx //= 2
    return {"indice": indice, "raiz": niveles[-1][0], "camino": camino}


def verificar_prueba_inclusion(hash_hoja: str, camino: list[dict], raiz: str) -> bool:
    actual = hash_hoja
    for paso in camino:
        if paso.get("posicion") == "IZQUIERDA":
            actual = _hash_par(paso["hash"], actual)
        elif paso.get("posicion") == "DERECHA":
            actual = _hash_par(actual, paso["hash"])
        else:
            return False
    return actual == raiz


# ---------------------------------------------------------------------------
# Retención WORM (A4)
# ---------------------------------------------------------------------------

def calcular_retener_hasta(registrado_en: str, anios: int = 10) -> str:
    fecha = datetime.fromisoformat(registrado_en.replace("Z", "+00:00")).date()
    try:
        return fecha.replace(year=fecha.year + anios).isoformat()
    except ValueError:  # 29 de febrero
        return (fecha + timedelta(days=365 * anios + 1)).isoformat()


def periodo_de(registrado_en: str, granularidad: str = "mes") -> str:
    return registrado_en[:7] if granularidad == "mes" else registrado_en[:10]


# ---------------------------------------------------------------------------
# Auditoría de sesgo: regla 4/5 y prueba z de dos proporciones (A5)
# ---------------------------------------------------------------------------

def _normal_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def z_dos_proporciones(n1: int, x1: int, n2: int, x2: int) -> dict:
    """Prueba z bilateral de igualdad de dos proporciones (H0: p1 = p2)."""
    if n1 <= 0 or n2 <= 0:
        return {"z": None, "p_valor": None}
    p1, p2 = x1 / n1, x2 / n2
    p_pool = (x1 + x2) / (n1 + n2)
    var = p_pool * (1.0 - p_pool) * (1.0 / n1 + 1.0 / n2)
    if var <= 0:
        return {"z": 0.0 if p1 == p2 else None, "p_valor": 1.0 if p1 == p2 else None}
    z = (p1 - p2) / math.sqrt(var)
    p_valor = 2.0 * (1.0 - _normal_cdf(abs(z)))
    return {"z": round(z, 6), "p_valor": round(p_valor, 6)}


def calcular_sesgo(datos: list[dict], atributos: tuple[str, ...] = ATRIBUTOS_SESGO) -> dict:
    """`datos`: [{"genero", "rango_edad", "zona", "aprobada": bool}, ...].

    Devuelve por atributo tasas, impacto dispar (min/max) y prueba z entre el grupo de
    menor y mayor tasa. Alerta si impacto_dispar < 0,8 (regla de los 4/5) o p_valor < 0,05.
    """
    resultado = {}
    for atributo in atributos:
        grupos: dict[str, dict] = {}
        for d in datos:
            valor = d.get(atributo)
            if valor in (None, ""):
                valor = "NO_DISPONIBLE"
            g = grupos.setdefault(str(valor), {"n": 0, "aprobadas": 0})
            g["n"] += 1
            if d.get("aprobada"):
                g["aprobadas"] += 1
        tasas = {k: {"n": v["n"], "aprobadas": v["aprobadas"],
                     "tasa": round(v["aprobadas"] / v["n"], 6) if v["n"] else 0.0}
                 for k, v in grupos.items()}
        if len(tasas) >= 2:
            ordenados = sorted(tasas.items(), key=lambda kv: (kv[1]["tasa"], kv[0]))
            nombre_min, g_min = ordenados[0]
            nombre_max, g_max = ordenados[-1]
            impacto = round(g_min["tasa"] / g_max["tasa"], 6) if g_max["tasa"] > 0 else 1.0
            z = z_dos_proporciones(g_min["n"], g_min["aprobadas"], g_max["n"], g_max["aprobadas"])
            comparacion = {"min": nombre_min, "max": nombre_max}
        else:
            impacto = 1.0
            z = {"z": None, "p_valor": None}
            comparacion = None
        alerta_4_5 = impacto < 0.8
        alerta_z = z["p_valor"] is not None and z["p_valor"] < 0.05
        resultado[atributo] = {
            "tasas": tasas,
            "comparacion": comparacion,
            "impacto_dispar": impacto,
            "alerta": alerta_4_5 or alerta_z,
            "alerta_regla_4_5": alerta_4_5,
            "z": z["z"],
            "p_valor": z["p_valor"],
            "alerta_estadistica": alerta_z,
        }
    return resultado


def hay_alerta_global(sesgo: dict) -> bool:
    return any(v.get("alerta") for v in sesgo.values())
