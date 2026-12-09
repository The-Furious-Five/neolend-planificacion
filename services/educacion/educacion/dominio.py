"""Reglas puras de la academia (sin I/O). Ver ../SPEC.md."""
import math
from datetime import date, datetime, timezone

from neolend_common.contratos import cargar_json

PUNTOS_POR_LECCION = 10
PUNTOS_POR_APROBAR = 50
NIVELES = (("ORO", 300), ("PLATA", 150), ("BRONCE", 0))
BONIFICACION_POR_CURSO = 0.1
MAX_CURSOS_CON_BENEFICIO = 3

# Texto breve de cada lección (el contrato solo trae los títulos).
CONTENIDO_LECCIONES = {
    "CUR-001": [
        "Anota todo lo que entra y todo lo que sale durante un mes. Así sabrás en qué se va tu dinero y dónde puedes recortar.",
        "Una guía sencilla: 50 % del ingreso para necesidades, 30 % para gustos y 20 % para ahorro o pago de deudas.",
        "Guarda poco a poco hasta cubrir de 3 a 6 meses de gastos básicos. Te protege ante imprevistos sin endeudarte.",
    ],
    "CUR-002": [
        "La tasa de interés es el precio del dinero prestado. Compara siempre la tasa y el costo total antes de firmar.",
        "Un plazo más largo baja la cuota, pero aumenta el interés total que pagas. Elige la cuota que puedas sostener.",
        "Pagar a tiempo construye tu historial crediticio. Un buen historial te da acceso a mejores tasas en el futuro.",
    ],
    "CUR-003": [
        "Las billeteras digitales permiten pagar y ahorrar desde el celular. Revisa los movimientos con frecuencia.",
        "Nadie de una entidad seria te pedirá tu PIN o código por mensaje. Desconfía de los mensajes urgentes.",
        "Usa contraseñas largas y distintas para cada servicio, y activa la verificación en dos pasos.",
    ],
}


class ErrorDominio(Exception):
    def __init__(self, http: int, codigo: str, mensaje: str):
        super().__init__(mensaje)
        self.http, self.codigo, self.mensaje = http, codigo, mensaje


def cargar_catalogo() -> dict:
    return cargar_json("datos-prueba/cursos.json")


def buscar_curso(catalogo: dict, curso_id: str) -> dict:
    for c in catalogo["cursos"]:
        if c["curso_id"] == curso_id:
            return c
    raise ErrorDominio(404, "CURSO_NO_ENCONTRADO", f"no existe el curso {curso_id}")


def verificar_leccion(curso: dict, n: int) -> None:
    if not 1 <= n <= len(curso["lecciones"]):
        raise ErrorDominio(404, "LECCION_NO_ENCONTRADA", f"el curso {curso['curso_id']} tiene lecciones de 1 a {len(curso['lecciones'])}")


def curso_publico(curso: dict) -> dict:
    """Curso sin las respuestas correctas (lo que ve el estudiante)."""
    contenidos = CONTENIDO_LECCIONES.get(curso["curso_id"], [])
    return {
        "curso_id": curso["curso_id"],
        "titulo": curso["titulo"],
        "puntos_por_leccion": curso.get("puntos_por_leccion", PUNTOS_POR_LECCION),
        "puntos_por_aprobar": curso.get("puntos_por_aprobar", PUNTOS_POR_APROBAR),
        "lecciones": [{"numero": i + 1, "titulo": t, "contenido": contenidos[i] if i < len(contenidos) else ""}
                      for i, t in enumerate(curso["lecciones"])],
        "preguntas": [{"numero": i + 1, "texto": p["texto"], "opciones": list(p["opciones"])}
                      for i, p in enumerate(curso["preguntas"])],
    }


def resumen_curso(curso: dict) -> dict:
    return {"curso_id": curso["curso_id"], "titulo": curso["titulo"],
            "lecciones": len(curso["lecciones"]), "preguntas": len(curso["preguntas"])}


def puntos(lecciones_completadas: int, cursos_aprobados: int, extra: int = 0) -> int:
    return lecciones_completadas * PUNTOS_POR_LECCION + cursos_aprobados * PUNTOS_POR_APROBAR + extra


def nivel(puntos_totales: int) -> str:
    for nombre, minimo in NIVELES:
        if puntos_totales >= minimo:
            return nombre
    return "BRONCE"


def calificar(curso: dict, respuestas: list[int], nota_minima: float) -> dict:
    preguntas = curso["preguntas"]
    if len(respuestas) != len(preguntas):
        raise ErrorDominio(422, "RESPUESTAS_INVALIDAS", f"se esperaban {len(preguntas)} respuestas y llegaron {len(respuestas)}")
    for i, (r, p) in enumerate(zip(respuestas, preguntas), start=1):
        if not 0 <= r < len(p["opciones"]):
            raise ErrorDominio(422, "RESPUESTAS_INVALIDAS", f"la pregunta {i} tiene opciones de 0 a {len(p['opciones']) - 1}")
    detalle = [r == p["correcta"] for r, p in zip(respuestas, preguntas)]
    correctas = sum(detalle)
    nota = correctas / len(preguntas)
    return {"correctas": correctas, "nota": round(nota, 2), "aprobado": nota >= nota_minima, "detalle": detalle}


def minimo_correctas(preguntas: int, nota_minima: float) -> int:
    """Aciertos necesarios para aprobar (3 preguntas con 0,70 -> 3)."""
    return math.ceil(preguntas * nota_minima - 1e-9)


def verificar_puede_rendir(lecciones_hechas: set[int], total_lecciones: int) -> None:
    faltan = sorted(set(range(1, total_lecciones + 1)) - set(lecciones_hechas))
    if faltan:
        raise ErrorDominio(409, "LECCIONES_PENDIENTES", f"completa primero las lecciones {faltan}")


def insignias(cursos_completados: int, dias_activos: int) -> list[str]:
    r = []
    if cursos_completados >= 1:
        r.append("PRIMER_CURSO")
    if cursos_completados >= 2:
        r.append("CONSTANTE")
    if cursos_completados >= 3:
        r.append("EXPERTO_FINANCIERO")
    if dias_activos >= 3:
        r.append("RACHA_3_DIAS")
    return r


def bonificacion_tasa_pp(cursos_completados: int) -> float:
    return round(min(cursos_completados, MAX_CURSOS_CON_BENEFICIO) * BONIFICACION_POR_CURSO, 2)


def dia_de(fecha: str) -> str:
    """Día UTC 'YYYY-MM-DD' de una fecha ('2026-12-08') o fecha y hora ISO 8601 ('2026-12-08T23:30:00Z').
    Rechaza fechas imposibles (2026-02-30) o con texto extra (ErrorDominio 422)."""
    texto = (fecha or "").strip()
    try:
        if len(texto) == 10:
            return date.fromisoformat(texto).isoformat()
        dt = datetime.fromisoformat(texto.replace("Z", "+00:00"))
        if "T" not in texto:
            raise ValueError(texto)
        return (dt.astimezone(timezone.utc) if dt.tzinfo else dt).date().isoformat()
    except ValueError:
        raise ErrorDominio(422, "DATOS_INVALIDOS", f"fecha inválida '{fecha}': usa YYYY-MM-DD o fecha y hora ISO 8601") from None


def enmascarar(documento: str) -> str:
    return "*" * max(len(documento) - 4, 0) + documento[-4:]


# ---------- A7: recomendaciones, retos semanales y ranking por zona ----------
# Variable de riesgo (SHAP de ScoreCalculado) -> curso que ayuda a mejorarla.
CURSO_POR_VARIABLE = {
    "buro_moras_12m": "CUR-002",
    "buro_puntaje_norm": "CUR-002",
    "sin_historial_buro": "CUR-002",
    "carga_cuota_ingreso": "CUR-002",
    "servicios_puntualidad": "CUR-001",
    "servicios_antiguedad_anios": "CUR-001",
    "billetera_ingreso_k": "CUR-001",
    "ecommerce_devoluciones": "CUR-003",
    "ecommerce_compras": "CUR-003",
    "billetera_recargas": "CUR-003",
}
TOP_FACTORES = 3
LECCIONES_RETO_SEMANAL = 2
PUNTOS_RETO_SEMANAL = 30
ZONAS = ("URBANA", "PERIURBANA", "RURAL")


def factores_de_riesgo(explicacion_shap: list[dict], n: int = TOP_FACTORES) -> list[dict]:
    """Las n variables que más AUMENTAN el riesgo (contribución SHAP positiva), de mayor a menor."""
    riesgo = [x for x in explicacion_shap if x["contribucion"] > 0]
    riesgo.sort(key=lambda x: -x["contribucion"])
    return [{"variable": x["variable"], "contribucion": round(x["contribucion"], 4)} for x in riesgo[:n]]


def cursos_recomendados(factores: list[dict]) -> list[tuple[str, list[str]]]:
    """[(curso_id, [variables que lo motivan])] en el orden del factor más riesgoso."""
    r: dict[str, list[str]] = {}
    for f in factores:
        curso = CURSO_POR_VARIABLE.get(f["variable"])
        if curso:
            r.setdefault(curso, []).append(f["variable"])
    return list(r.items())


def semana_de(dia: str) -> str:
    """Semana ISO ('2026-W50') del día: el reto semanal va de lunes a domingo."""
    anio, semana, _ = date.fromisoformat(dia_de(dia)).isocalendar()
    return f"{anio}-W{semana:02d}"


def reto_cumplido(lecciones_en_semana: int) -> bool:
    return lecciones_en_semana >= LECCIONES_RETO_SEMANAL
