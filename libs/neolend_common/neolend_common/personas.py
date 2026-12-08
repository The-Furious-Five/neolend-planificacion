"""Datos de prueba deterministas (los MISMOS que sirve el simulador).
- Personas conocidas: contracts/datos-prueba/personas.json
- Cualquier otro documento: perfil pseudoaleatorio derivado de sha256(documento) (determinista)."""
import base64
import hashlib
import re

from .contratos import cargar_json

_RE_DOC = re.compile(r"(?<!\d)(\d{8})(?!\d)")
RANGOS_EDAD = ["18-25", "26-35", "36-50", "51+"]
ZONAS = ["URBANA", "PERIURBANA", "RURAL"]


def cargar_personas() -> list[dict]:
    return cargar_json("datos-prueba/personas.json")["personas"]


def persona(documento_numero: str) -> dict | None:
    for p in cargar_personas():
        if p["documento_numero"] == documento_numero:
            return p
    return None


def persona_por_alias(alias: str) -> dict:
    for p in cargar_personas():
        if p["alias"].upper() == alias.upper():
            return p
    raise KeyError(alias)


def _perfil_sintetico(doc: str) -> dict:
    b = hashlib.sha256(doc.encode()).digest()
    pagos = 24 + b[5] % 13
    plantilla_cruda = [(x / 255) * 2 - 1 for x in b[16:24]]
    norma = sum(v * v for v in plantilla_cruda) ** 0.5 or 1.0
    return {
        "alias": None,
        "documento_numero": doc,
        "nombre_completo": f"Persona {doc}",
        "fecha_nacimiento": f"19{70 + b[26] % 30}-0{1 + b[27] % 9}-1{b[28] % 9}",
        "telefono": f"+5917{doc[-7:]}",
        "email": f"p{doc}@example.com",
        "segmento": {"genero": "F" if b[15] % 2 == 0 else "M", "rango_edad": RANGOS_EDAD[b[24] % 4], "zona": ZONAS[b[25] % 3]},
        "solicitud_demo": {"monto_usd": float(100 + (b[29] % 9) * 50), "plazo_meses": 3 + b[30] % 10,
                           "canal_desembolso": {"tipo": "BILLETERA", "proveedor": "BILLETERA_A", "cuenta": f"7{doc[-7:]}"}},
        "externo": {
            "buro": {"encontrado": b[0] % 10 < 7, "puntaje": 450 + (b[1] * 350 // 255), "moras_12m": b[2] % 4,
                     "deuda_total_usd": float(b[3] * 4), "comportamiento": "NORMAL"},
            "servicios_publicos": {"meses_historial": 6 + b[4] % 48, "pagos_12m": pagos,
                                   "pagos_puntuales_12m": pagos - (b[6] % 6), "servicios": ["LUZ", "AGUA", "TELEFONIA_MOVIL"]},
            "billetera": {"ingreso_mensual_promedio_usd": float(200 + b[7] * 4), "recargas_moviles_mes": 1 + b[8] % 10,
                          "transacciones_mes": 5 + b[9] % 60, "antiguedad_meses": 3 + b[10] % 48},
            "ecommerce": {"compras_12m": b[11] % 30, "monto_promedio_usd": float(10 + b[12] % 60),
                          "devoluciones_ratio": (b[13] % 30) / 100, "antiguedad_cuenta_meses": 1 + b[14] % 48},
            "identidad": {"plantilla_biometrica": [round(v / norma, 6) for v in plantilla_cruda], "legible": True},
        },
    }


def perfil_externo(documento_numero: str) -> dict:
    """Persona completa (conocida o sintética). Usar en adaptadores 'fake'."""
    return persona(documento_numero) or _perfil_sintetico(documento_numero)


def extraer_documento_de_imagen(imagen_base64: str) -> str | None:
    """OCR simulado: busca un número de 8 dígitos dentro del archivo (las imágenes de prueba son SVG)."""
    try:
        contenido = base64.b64decode(imagen_base64.split(",")[-1]).decode("utf-8", errors="ignore")
    except Exception:
        return None
    m = _RE_DOC.search(contenido)
    return m.group(1) if m else None


def imagen_documento_base64(alias_o_documento: str) -> str:
    """Base64 del SVG de prueba de una persona (para pruebas y para la app)."""
    from .contratos import dir_contratos
    p = persona(alias_o_documento) or persona_por_alias(alias_o_documento)
    ruta = dir_contratos() / "datos-prueba" / "documentos" / f"{p['alias']}-{p['documento_numero']}.svg"
    return base64.b64encode(ruta.read_bytes()).decode("ascii")
