"""Lógica pura de cobranza (sin I/O). Las fechas de "hoy" siempre llegan como parámetro."""
import hashlib
from datetime import date, timedelta

from neolend_common.finanzas import cuota_francesa

DIAS_ENTRE_CUOTAS = 30
TASA_MINIMA = 0.015
BONIFICACION_POR_CURSO = 0.001
MAX_BONIFICACIONES = 3
TASA_MORATORIA_DIARIA = 0.001
TOPE_DIAS_MORATORIO = 30
DIAS_CASTIGO = 180

# (umbral en días respecto al vencimiento, canales, plantilla)
REGLAS_RECORDATORIO = [
    (-3, ["WHATSAPP"], "PREVENTIVO_3_DIAS"),
    (0, ["SMS"], "VENCE_HOY"),
    (1, ["WHATSAPP", "EMAIL"], "MORA_TEMPRANA"),
    (7, ["SMS"], "MORA_7_DIAS"),
    (15, ["EMAIL"], "AVISO_FORMAL"),
    (30, ["EMAIL"], "PRE_REPORTE_BURO"),
]
REGLA_EXTRA_RIESGO = (-5, ["WHATSAPP"], "PREVENTIVO_5_DIAS")  # A4: solo CHALLENGER con banda C/D


def a_fecha(texto: str) -> date:
    return date.fromisoformat(texto[:10])


def cronograma(monto: float, tasa: float, plazo: int, fecha_inicio: date, primer_numero: int = 1) -> list[dict]:
    """Sistema francés. La última cuota ajusta el residuo. Vencimientos cada 30 días desde fecha_inicio."""
    cuota = cuota_francesa(monto, tasa, plazo)
    saldo = round(monto, 2)
    cuotas = []
    for n in range(1, plazo + 1):
        interes = round(saldo * tasa, 2)
        capital = saldo if n == plazo else round(cuota - interes, 2)
        saldo = round(saldo - capital, 2)
        cuotas.append({
            "numero": primer_numero + n - 1,
            "vence_en": (fecha_inicio + timedelta(days=DIAS_ENTRE_CUOTAS * n)).isoformat(),
            "capital": capital, "interes": interes, "cuota": round(capital + interes, 2), "saldo_despues": saldo,
        })
    return cuotas


def tramo_mora(dias: int) -> str | None:
    if dias <= 0:
        return None
    if dias <= 30:
        return "1-30"
    if dias <= 60:
        return "31-60"
    if dias <= 90:
        return "61-90"
    return "90+"


def reglas_recordatorio(extra_riesgo: bool = False) -> list[tuple]:
    return ([REGLA_EXTRA_RIESGO] if extra_riesgo else []) + REGLAS_RECORDATORIO


def recordatorios_pendientes(dias: int, enviados: set[tuple[int, str]], extra_riesgo: bool = False) -> list[tuple[int, str, str]]:
    """Recordatorios a enviar hoy: regla con dias >= umbral y (umbral, canal) aún no enviado.
    Devuelve [(umbral, canal, plantilla)]. Un salto de fecha no pierde recordatorios."""
    return [(umbral, canal, plantilla)
            for umbral, canales, plantilla in reglas_recordatorio(extra_riesgo) if dias >= umbral
            for canal in canales if (umbral, canal) not in enviados]


def dividir_monto(total: float, n: int) -> list[float]:
    """Divide en n partes de 2 decimales; la última ajusta para que sume exactamente el total."""
    base = round(total / n, 2)
    return [base] * (n - 1) + [round(total - base * (n - 1), 2)]


def tasa_bonificada(tasa: float, bonificaciones_previas: int) -> float:
    """Resta 0,001 por curso, mínimo 0,015, máximo 3 bonificaciones. Si no aplica, devuelve la misma tasa."""
    if bonificaciones_previas >= MAX_BONIFICACIONES:
        return tasa
    return max(TASA_MINIMA, round(tasa - BONIFICACION_POR_CURSO, 4))


def estrategia_de(credito_id: str) -> str:
    """A4: asignación determinista 50/50 por hash."""
    return "CHAMPION" if hashlib.sha256(credito_id.encode()).digest()[0] % 2 == 0 else "CHALLENGER"


def tono_de(banda: str | None) -> str:
    return "FIRME" if banda in ("C", "D") else "AMABLE"


def moratorio(pendiente: float, dias: int) -> float:
    """A5: 0,1 % diario sobre lo vencido, con tope de 30 días."""
    if dias <= 0 or pendiente <= 0:
        return 0.0
    return round(pendiente * TASA_MORATORIA_DIARIA * min(dias, TOPE_DIAS_MORATORIO), 2)


def imputar(monto: float, mora: float, interes: float, capital: float) -> tuple[float, float, float, float]:
    """A5: imputa en orden moratorio -> interés -> capital. Devuelve (a_mora, a_interes, a_capital, sobrante)."""
    partes = []
    for deuda in (mora, interes, capital):
        pago = round(min(monto, max(deuda, 0.0)), 2)
        partes.append(pago)
        monto = round(monto - pago, 2)
    return partes[0], partes[1], partes[2], monto


def linea_buro(r: dict) -> str:
    """A7: registro de detalle de ancho fijo (55 caracteres)."""
    return (f"D{r['credito_id'][:16]:<16}{r['documento_numero'][:12]:0>12}{round(r['saldo'] * 100):012d}"
            f"{min(r['dias_mora_max'], 9999):04d}{r['estado'][:10]:<10}")


ANCHO_BURO = 55


def archivo_buro(periodo: str, registros: list[dict]) -> str:
    """A7: archivo posicional: cabecera H + detalle D + pie T, todas las líneas de 55 caracteres."""
    en_mora = sum(1 for r in registros if r["dias_mora_actual"] > 0)
    lineas = [f"H{periodo.replace('-', '')}{len(registros):06d}{en_mora:06d}".ljust(ANCHO_BURO)]
    lineas += [linea_buro(r) for r in registros]
    total_cent = sum(round(r["saldo"] * 100) for r in registros)
    lineas.append(f"T{len(registros):06d}{total_cent:015d}".ljust(ANCHO_BURO))
    return "\n".join(lineas) + "\n"


def mensaje(plantilla: str, tono: str | None, monto: float, vence_en: str, dias: int) -> str:
    fecha = date.fromisoformat(vence_en).strftime("%d/%m/%Y")
    m = f"USD {monto:.2f}".replace(".", ",")
    textos = {
        "PREVENTIVO_5_DIAS": f"Hola. Tu cuota de NeoLend de {m} vence el {fecha}. Te recomendamos pagarla a tiempo.",
        "PREVENTIVO_3_DIAS": f"Hola. Te recordamos que tu cuota de NeoLend de {m} vence el {fecha}.",
        "VENCE_HOY": f"NeoLend: hoy {fecha} vence tu cuota de {m}. Puedes pagar desde tu billetera.",
        "MORA_TEMPRANA": f"NeoLend: tu cuota de {m} venció el {fecha} y aún no registramos el pago. Ponte al día para evitar intereses moratorios.",
        "MORA_7_DIAS": f"NeoLend: tu cuota de {m} tiene {dias} días de atraso. Paga hoy o comunícate con nosotros para un acuerdo de pago.",
        "AVISO_FORMAL": f"Aviso formal de NeoLend: tu cuota de {m}, vencida el {fecha}, tiene {dias} días de atraso. Regulariza tu pago lo antes posible.",
        "PRE_REPORTE_BURO": f"NeoLend: tu cuota de {m} tiene {dias} días de atraso. Si no regularizas el pago, informaremos la mora al buró de crédito.",
        "PROMESA_INCUMPLIDA": f"NeoLend: no recibimos el pago de {m} que prometiste para el {fecha}. Por favor, realiza el pago hoy.",
    }
    texto = textos[plantilla]
    if tono == "AMABLE":
        texto += " ¡Gracias por tu confianza!" if plantilla in ("PREVENTIVO_5_DIAS", "PREVENTIVO_3_DIAS", "VENCE_HOY") else " Estamos para ayudarte."
    elif tono == "FIRME":
        texto += " Es importante que cumplas con tu compromiso."
    return texto
