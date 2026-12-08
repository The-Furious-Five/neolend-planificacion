"""Fábricas de datos de prueba compartidas (eventos de dominio y cuerpos de petición)."""
from neolend_common.contratos import cargar_json
from neolend_common.personas import imagen_documento_base64, persona_por_alias

from solicitudes import dominio as d

ESPERADOS = cargar_json("datos-prueba/resultados_esperados.json")["personas"]
ALIAS = ["ANA", "BRUNO", "CARLA", "DIEGO", "ELENA", "FABIO", "GABRIELA", "HUGO"]
T0 = "2026-12-08T23:30:00.000Z"
SOL_ID = "SOL-0a1b2c3d4e5f"


def esperado(alias: str) -> dict:
    return ESPERADOS[persona_por_alias(alias)["documento_numero"]]


def cuerpo_solicitud(alias: str, **cambios) -> dict:
    """Cuerpo válido de POST /v1/solicitudes con la solicitud demo de la persona."""
    p = persona_por_alias(alias)
    demo = p["solicitud_demo"]
    cuerpo = {"documento_imagen_base64": imagen_documento_base64(alias), "monto_usd": demo["monto_usd"],
              "plazo_meses": demo["plazo_meses"], "telefono": p["telefono"], "email": p["email"],
              "canal_desembolso": demo["canal_desembolso"]}
    cuerpo.update(cambios)
    return cuerpo


def datos_recibida(alias: str = "ANA", solicitud_id: str = SOL_ID) -> dict:
    p = persona_por_alias(alias)
    return {"solicitud_id": solicitud_id,
            "solicitante": {k: p[k] for k in ("documento_numero", "nombre_completo", "telefono", "email", "segmento")},
            "monto_usd": p["solicitud_demo"]["monto_usd"], "plazo_meses": p["solicitud_demo"]["plazo_meses"],
            "canal_desembolso": p["solicitud_demo"]["canal_desembolso"], "comercio_id": None, "recibida_en": T0}


def datos_evaluacion(alias: str = "ANA") -> dict:
    s = esperado(alias)["scoring_v1"]
    return {"evaluacion_id": "EVA-0a1b2c3d4e5f", "puntaje": s["puntaje"], "banda": s["banda"],
            "probabilidad_incumplimiento": s["probabilidad_incumplimiento"], "datos_degradados": s["datos_degradados"],
            "modelo_version": "v1", "explicacion_shap": s["explicacion_shap"], "fuentes": [], "shap_valor_base": s["shap_valor_base"]}


def eventos_hasta_evaluacion(alias: str = "ANA") -> list[tuple[str, dict]]:
    p = persona_por_alias(alias)
    return [
        (d.SOLICITUD_RECIBIDA, datos_recibida(alias)),
        (d.DOCUMENTO_PROCESADO, {"documento_numero": p["documento_numero"], "nombre_completo": p["nombre_completo"], "legible": True}),
        (d.VERIFICACION_FRAUDE_REGISTRADA, {**esperado(alias)["fraude"], "verificacion_id": "VER-0a1b2c3d4e5f"}),
        (d.EVALUACION_REGISTRADA, datos_evaluacion(alias)),
    ]


def numerar(pares: list[tuple[str, dict]]) -> list[d.EventoDominio]:
    return [d.EventoDominio(tipo=t, datos=datos, version=i, ocurrido_en=T0) for i, (t, datos) in enumerate(pares, start=1)]


def aprobada_automatica() -> tuple[str, dict]:
    return (d.SOLICITUD_APROBADA, {"tipo": d.AUTOMATICA, "tasa_mensual": 0.02, "cuota_mensual": 53.56,
                                   "credito_id": "CRE-0a1b2c3d4e5f", "motivos": [d.APROBACION_AUTOMATICA],
                                   "analista_id": None, "segundos_desde_recepcion": 1.5})


def doce_eventos() -> list[d.EventoDominio]:
    """12 eventos válidos de un mismo agregado (para snapshots, A1)."""
    pares = eventos_hasta_evaluacion("CARLA") + [
        (d.SOLICITUD_ESCALADA_A_REVISION, {"motivos": [d.MONTO_SUPERA_LIMITE_AUTOMATICO], "prioridad": 60.0,
                                            "vence_sla_en": "2026-12-09T03:30:00.000Z", "segundos_desde_recepcion": 2.0}),
        (d.REVISION_ASIGNADA, {"analista_id": "ana.risk"}),
        (d.REVISION_ASIGNADA, {"analista_id": "beto.risk"}),
        (d.REVISION_ASIGNADA, {"analista_id": "caro.risk"}),
        (d.REVISION_ASIGNADA, {"analista_id": "ana.risk"}),
        (d.SOLICITUD_APROBADA, {"tipo": d.MANUAL, "tasa_mensual": 0.02, "cuota_mensual": 141.84, "credito_id": "CRE-0a1b2c3d4e5f",
                                "motivos": [d.DECISION_ANALISTA], "analista_id": "ana.risk", "segundos_desde_recepcion": 60.0}),
        (d.DESEMBOLSO_NO_REALIZADO, {"desembolso_id": "DES-0a1b2c3d4e5f", "motivo": "RIEL_NO_DISPONIBLE", "canal": "BANCO"}),
        (d.DESEMBOLSO_CONFIRMADO, {"desembolso_id": "DES-0a1b2c3d4e5f", "canal": "BANCO", "proveedor": "BANCO_UNION"}),
    ]
    return numerar(pares)
