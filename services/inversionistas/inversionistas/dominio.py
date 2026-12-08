"""Métricas de cartera. Funciones puras: sin base de datos, sin red y con la fecha siempre como parámetro.

Un crédito es un dict: {credito_id, documento, segmento, canal, banda, pd, monto, estado, fondo_id, desembolsado_en,
cuotas: [{numero, vence_en, cuota, capital, interes, pagada, dias_mora}]}."""
from datetime import date, timedelta

from neolend_common.finanzas import cuota_francesa

ACTIVOS = ("VIGENTE", "EN_MORA", "REESTRUCTURADO", "EN_ACUERDO")
LGD = 0.60
# Límites por fondo, medidos sobre el CAPITAL COMPROMETIDO del fondo. Medirlos sobre la cartera ya invertida haría
# imposible empezar: el primer crédito sería siempre el 100 % de la cartera y del deudor.
LIMITE_BANDA_C = 0.25
LIMITE_DEUDOR = 0.05


# ---------- Crédito ----------
def cronograma_provisional(monto: float, tasa: float, plazo: int, desembolso: date) -> list[dict]:
    """Cronograma francés usado entre DesembolsoRealizado y CronogramaGenerado (que lo reemplaza)."""
    cuota, saldo, cuotas = cuota_francesa(monto, tasa, plazo), monto, []
    for n in range(1, plazo + 1):
        interes = round(saldo * tasa, 2)
        capital = round(saldo if n == plazo else cuota - interes, 2)
        saldo = round(saldo - capital, 2)
        cuotas.append({"numero": n, "vence_en": (desembolso + timedelta(days=30 * n)).isoformat(),
                       "capital": capital, "interes": interes, "cuota": round(capital + interes, 2)})
    return cuotas


def capital_pendiente(credito: dict) -> float:
    if credito["estado"] not in ACTIVOS:
        return 0.0
    return sum(q["capital"] for q in credito["cuotas"] if not q["pagada"])


def mora_maxima(credito: dict) -> int:
    return max((q["dias_mora"] for q in credito["cuotas"] if not q["pagada"]), default=0)


# ---------- TIR ----------
def tir_mensual(flujos: list[float]) -> float | None:
    """Bisección en [-0,99, 1,0]. None si los flujos no cambian de signo o no hay raíz en el intervalo."""
    if not any(f < 0 for f in flujos) or not any(f > 0 for f in flujos):
        return None

    def van(r: float) -> float:
        return sum(f / (1 + r) ** t for t, f in enumerate(flujos))

    bajo, alto = -0.99, 1.0
    van_bajo = van(bajo)
    if van_bajo * van(alto) > 0:
        return None
    while alto - bajo > 1e-7:
        medio = (bajo + alto) / 2
        van_medio = van(medio)
        if van_bajo * van_medio <= 0:
            alto = medio
        else:
            bajo, van_bajo = medio, van_medio
    return (bajo + alto) / 2


def tir_anual(flujos: list[float]) -> float | None:
    m = tir_mensual(flujos)
    return None if m is None else round((1 + m) ** 12 - 1, 6)


def flujos_cartera(creditos: list[dict], factor_pendiente=lambda credito: 1.0) -> list[float]:
    """Flujos mensuales agregados; el mes 0 es el desembolso de CADA crédito.
    factor_pendiente pondera las cuotas aún no cobradas (las pagadas ya son dinero recibido)."""
    flujos = [0.0]
    for c in creditos:
        if not c["desembolsado_en"]:
            continue
        inicio, factor = date.fromisoformat(c["desembolsado_en"][:10]), factor_pendiente(c)
        flujos[0] -= c["monto"]
        for q in c["cuotas"]:
            mes = max(1, round((date.fromisoformat(q["vence_en"]) - inicio).days / 30))
            flujos.extend([0.0] * (mes + 1 - len(flujos)))
            flujos[mes] += q["cuota"] * (1.0 if q["pagada"] else factor)
    return flujos


def _factor_mora90(credito: dict) -> float:
    return 0.0 if mora_maxima(credito) > 90 else 1.0


# ---------- Morosidad, flujo y exposición ----------
def par30(creditos: list[dict]) -> float:
    cartera = sum(capital_pendiente(c) for c in creditos)
    en_mora = sum(capital_pendiente(c) for c in creditos if mora_maxima(c) > 30)
    return round(en_mora / cartera, 6) if cartera else 0.0


def morosidad_por_segmento(creditos: list[dict]) -> dict:
    grupos: dict = {s: {} for s in ("banda", "zona", "genero", "rango_edad", "canal")}
    for c in creditos:
        if c["estado"] not in ACTIVOS:
            continue
        valores = {"banda": c["banda"], "canal": c["canal"], **c["segmento"]}
        for s in grupos:
            grupos[s].setdefault(valores[s], []).append(c)
    return {s: {v: {"cartera_usd": round(sum(map(capital_pendiente, cs)), 2), "par30": par30(cs), "creditos": len(cs)}
                for v, cs in sorted(por_valor.items())} for s, por_valor in grupos.items()}


def pd_escenario(credito: dict, multiplicador_pd: float) -> float:
    return min(1.0, credito["pd"] * multiplicador_pd)


def _meses_desde(hoy: date, cantidad: int) -> list[str]:
    base = hoy.year * 12 + hoy.month - 1
    return [f"{(base + i) // 12:04d}-{(base + i) % 12 + 1:02d}" for i in range(cantidad)]


def flujo_proyectado(creditos: list[dict], hoy: date, multiplicador_pd: float = 1.0) -> list[dict]:
    """12 meses desde el mes en curso: cuotas pendientes x (1 - pd)."""
    meses = dict.fromkeys(_meses_desde(hoy, 12), 0.0)
    for c in creditos:
        if c["estado"] not in ACTIVOS:
            continue
        for q in c["cuotas"]:
            if not q["pagada"] and q["vence_en"][:7] in meses:
                meses[q["vence_en"][:7]] += q["cuota"] * (1 - pd_escenario(c, multiplicador_pd))
    return [{"mes": m, "monto_usd": round(v, 2)} for m, v in meses.items()]


def perdida_esperada(creditos: list[dict], lgd: float = LGD, multiplicador_pd: float = 1.0) -> float:
    return round(sum(capital_pendiente(c) * pd_escenario(c, multiplicador_pd) * lgd for c in creditos), 2)


def exposicion(creditos: list[dict]) -> dict:
    bandas, deudores = dict.fromkeys("ABCD", 0.0), {}
    for c in creditos:
        capital = capital_pendiente(c)
        bandas[c["banda"]] += capital
        deudores[c["documento"]] = deudores.get(c["documento"], 0.0) + capital
    cartera = sum(deudores.values())
    top10 = sum(sorted(deudores.values(), reverse=True)[:10])
    return {"por_banda": {b: round(v, 2) for b, v in bandas.items()},
            "perdida_esperada_usd": perdida_esperada(creditos),
            "concentracion_top10": min(1.0, round(top10 / cartera, 6)) if cartera else 0.0}


def metricas(creditos: list[dict], hoy: date, actualizado_en: str) -> dict:
    return {
        "actualizado_en": actualizado_en,
        "cartera_vigente_usd": round(sum(map(capital_pendiente, creditos)), 2),
        "creditos_activos": sum(c["estado"] in ACTIVOS for c in creditos),
        "creditos_desembolsados": sum(bool(c["desembolsado_en"]) for c in creditos),
        "tir_proyectada_anual": tir_anual(flujos_cartera(creditos)),
        "tir_ajustada_mora_anual": tir_anual(flujos_cartera(creditos, _factor_mora90)),
        "morosidad": {"par30_global": par30(creditos), "por_segmento": morosidad_por_segmento(creditos)},
        "flujo_caja_proyectado": flujo_proyectado(creditos, hoy),
        "exposicion": exposicion(creditos),
    }


# ---------- Pruebas de estrés ----------
def escenario(creditos: list[dict], hoy: date, multiplicador_pd: float = 1.0, lgd: float = LGD) -> dict:
    """La TIR ajustada descuenta de cada cuota pendiente su pérdida esperada (pd x lgd); con mora > 90 días vale 0."""
    def factor(c: dict) -> float:
        return _factor_mora90(c) * (1 - pd_escenario(c, multiplicador_pd) * lgd)

    return {"perdida_esperada_usd": perdida_esperada(creditos, lgd, multiplicador_pd),
            "tir_ajustada_anual": tir_anual(flujos_cartera(creditos, factor)),
            "flujo_caja_proyectado": flujo_proyectado(creditos, hoy, multiplicador_pd)}


# ---------- Cosechas ----------
def _indice_mes(fecha: str) -> int:
    return int(fecha[:4]) * 12 + int(fecha[5:7]) - 1


def cosechas(creditos: list[dict], periodos: list[dict], hoy: date) -> list[dict]:
    """Por mes de desembolso: % del capital desembolsado que estaba en PAR30 al cierre de cada mes posterior.
    periodos: [{credito_id, desde, hasta | None, capital}]."""
    cohortes: dict[str, list[dict]] = {}
    for c in creditos:
        if c["desembolsado_en"]:
            cohortes.setdefault(c["desembolsado_en"][:7], []).append(c)
    salida = []
    for cohorte, cs in sorted(cohortes.items()):
        ids, total, inicio = {c["credito_id"] for c in cs}, sum(c["monto"] for c in cs), _indice_mes(cohorte)
        propios = [p for p in periodos if p["credito_id"] in ids]
        # La demo "viaja en el tiempo" con fecha_corte: se llega hasta el último mes observado
        fin = max([_indice_mes(hoy.isoformat())] + [_indice_mes(p["desde"]) for p in propios])
        curva = []
        for mes in range(inicio, fin + 1):
            capital = sum(p["capital"] for p in propios
                          if _indice_mes(p["desde"]) <= mes and (p["hasta"] is None or _indice_mes(p["hasta"]) > mes))
            curva.append({"mes": mes - inicio, "par30": round(capital / total, 6) if total else 0.0})
        salida.append({"cohorte": cohorte, "capital_desembolsado_usd": round(total, 2), "creditos": len(cs), "par30_por_mes": curva})
    return salida


# ---------- Fondos ----------
def compromiso(credito: dict) -> float:
    """Capital del fondo ocupado por el crédito: lo aprobado sin desembolsar también cuenta."""
    return credito["monto"] if credito["estado"] == "APROBADO" else capital_pendiente(credito)


def posicion_fondo(fondo: dict, creditos: list[dict]) -> dict:
    """Exposición y utilización de límites de un fondo (filtra los créditos del fondo)."""
    propios = [c for c in creditos if c["fondo_id"] == fondo["fondo_id"] and compromiso(c) > 0]
    deudores: dict[str, float] = {}
    for c in propios:
        deudores[c["documento"]] = deudores.get(c["documento"], 0.0) + compromiso(c)
    return {"exposicion": sum(deudores.values()), "banda_c": sum(compromiso(c) for c in propios if c["banda"] == "C"),
            "deudores": deudores, "creditos": len(propios)}


def asignar_fondo(fondos: list[dict], creditos: list[dict], banda: str, documento: str, monto: float) -> str | None:
    """Fondo con apetito por la banda y menor exposición (empate: menor fondo_id) que no rompa su capital ni sus límites.
    None si ninguno es elegible."""
    candidatos = []
    for f in fondos:
        if banda not in f["apetito"]:
            continue
        p, base = posicion_fondo(f, creditos), f["capital_comprometido_usd"]
        if p["exposicion"] + monto > base:
            continue
        if banda == "C" and p["banda_c"] + monto > LIMITE_BANDA_C * base:
            continue
        if p["deudores"].get(documento, 0.0) + monto > LIMITE_DEUDOR * base:
            continue
        candidatos.append((round(p["exposicion"], 2), f["fondo_id"]))
    return min(candidatos)[1] if candidatos else None
