"""API del servicio de auditoría (trazabilidad firmada, reportes y consola del regulador)."""
from __future__ import annotations

import csv
import io
import json
import os
import re
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

from neolend_common.cripto import sha256_hex, sin_firma, verificar_firma
from neolend_common.ids import nuevo_id
from neolend_common.tiempo import ahora_iso

from . import db
from .adaptadores import enviar_reporte_regulador
from .dominio import (HASH_CERO, calcular_sesgo, construir_merkle, hay_alerta_global, periodo_de,
                      prueba_inclusion, verificar_cadena)

router = APIRouter()
RE_PERIODO = re.compile(r"^\d{4}-\d{2}(-\d{2})?$")
ESTATICO = Path(__file__).resolve().parent / "static"


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

def _error(status: int, codigo: str, mensaje: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"codigo": codigo, "mensaje": mensaje}})


def _periodo_actual() -> str:
    return ahora_iso()[:7]


def _descifrar(estado, registro: dict) -> dict:
    return estado.cifrador.descifrar_json(registro["payload_cifrado"], aad=registro["registro_id"].encode("utf-8"))


def _firma_dict(registro: dict) -> dict:
    firma = registro.get("firma_registro")
    if isinstance(firma, str):
        try:
            return json.loads(firma)
        except ValueError:
            return {}
    return firma or {}


def _claves_auditoria(estado) -> dict[str, str]:
    return db.claves_publicas(estado.db)


def _verificar_todo(estado) -> dict:
    registros = db.listar_todos(estado.db)
    return verificar_cadena(
        registros,
        descifrar_payload=lambda r: _descifrar(estado, r),
        claves_publicas=_claves_auditoria(estado),
    )


def _registro_publico(estado, registro: dict) -> dict:
    firma = _firma_dict(registro)
    claves = _claves_auditoria(estado)
    try:
        sobre = _descifrar(estado, registro)
        descifrado_ok = True
    except Exception:
        sobre = None
        descifrado_ok = False
    return {
        "secuencia": registro["secuencia"],
        "registro_id": registro["registro_id"],
        "evento_id": registro["evento_id"],
        "tipo": registro["tipo"],
        "correlacion_id": registro["correlacion_id"],
        "fuente": registro["fuente"],
        "hash_evento": registro["hash_evento"],
        "hash_anterior": registro["hash_anterior"],
        "hash_registro": registro["hash_registro"],
        "firma_registro": firma,
        "firma_valida": bool(firma) and verificar_firma(
            claves.get(firma.get("clave_id"), ""), {"hash_registro": registro["hash_registro"]}, firma),
        "verificacion_origen": registro["verificacion_origen"],
        "registrado_en": registro["registrado_en"],
        "retener_hasta": registro["retener_hasta"],
        "descifrado_ok": descifrado_ok,
        "datos": (sobre or {}).get("datos"),
        "sobre": sobre,
    }


def _dictamen(registros: list[dict]) -> dict:
    """Construye el dictamen regulatorio a partir de los registros ya descifrados."""
    scores = [r for r in registros if r["tipo"] == "ScoreCalculado"]
    decisiones = [r for r in registros if r["tipo"] == "DecisionCreditoTomada"]
    score = scores[-1] if scores else None
    decision = decisiones[-1] if decisiones else None
    sd = (score or {}).get("datos") or {}
    dd = (decision or {}).get("datos") or {}
    modelo = sd.get("modelo") or {}
    return {
        "variables_entrada": sd.get("variables_entrada") or {},
        "pesos_modelo": modelo.get("pesos") or {},
        "intercepto": modelo.get("intercepto"),
        "modelo_version": modelo.get("version") or "N/D",
        "modelo_color": modelo.get("color"),
        "modelo_hash": modelo.get("hash_sha256"),
        "puntaje": dd.get("puntaje") if dd.get("puntaje") is not None else sd.get("puntaje"),
        "banda": dd.get("banda") if dd.get("banda") is not None else sd.get("banda"),
        "explicacion_shap": sd.get("explicacion_shap") or [],
        "shap_valor_base": sd.get("shap_valor_base"),
        "probabilidad_incumplimiento": sd.get("probabilidad_incumplimiento"),
        "datos_degradados": sd.get("datos_degradados"),
        "fuentes": sd.get("fuentes") or [],
        "decision_final": dd.get("decision") or "SIN_DECISION",
        "motivos": dd.get("motivos") or [],
        "tipo_decision": dd.get("tipo"),
        "analista_id": dd.get("analista_id"),
        "politica_version": dd.get("politica_version"),
        "segundos_desde_recepcion": dd.get("segundos_desde_recepcion"),
        "evaluacion_id": sd.get("evaluacion_id"),
        "verificacion_id": dd.get("verificacion_id"),
        "firma_scoring_valida": bool(score) and score["verificacion_origen"] == "FIRMA_SCORING_VALIDA",
    }


def _generar_reporte(estado, periodo: str) -> dict:
    filas = db.listar_por_periodo(estado.db, periodo)
    filas_dec = [r for r in filas if r["tipo"] == "DecisionCreditoTomada"]
    scores_por_solicitud: dict[str, dict] = {}
    for r in filas:
        if r["tipo"] != "ScoreCalculado":
            continue
        try:
            datos = _descifrar(estado, r).get("datos") or {}
        except Exception:
            datos = {}
        scores_por_solicitud[r["correlacion_id"]] = datos

    decisiones = []
    totales_decision: dict[str, int] = {}
    totales_tipo: dict[str, int] = {}
    modelos: set[str] = set()
    for r in filas_dec:
        try:
            datos = _descifrar(estado, r).get("datos") or {}
        except Exception:
            datos = {}
        score = scores_por_solicitud.get(r["correlacion_id"], {})
        version = (score.get("modelo") or {}).get("version") or "N/D"
        modelos.add(version)
        decision = datos.get("decision") or "SIN_DECISION"
        tipo = datos.get("tipo") or "N/D"
        totales_decision[decision] = totales_decision.get(decision, 0) + 1
        totales_tipo[tipo] = totales_tipo.get(tipo, 0) + 1
        decisiones.append({
            "solicitud_id": datos.get("solicitud_id") or r["correlacion_id"],
            "decision": decision,
            "tipo": tipo,
            "puntaje": datos.get("puntaje"),
            "banda": datos.get("banda"),
            "modelo_version": version,
            "politica_version": datos.get("politica_version"),
            "hash_registro": r["hash_registro"],
            "registrado_en": r["registrado_en"],
        })
    reporte = {
        "periodo": periodo,
        "generado_en": ahora_iso(),
        "total_registros": len(filas),
        "total_decisiones": len(decisiones),
        "decisiones": decisiones,
        "totales_por_decision": totales_decision,
        "totales_por_tipo": totales_tipo,
        "modelos_usados": sorted(modelos),
        "raiz_hash": filas[-1]["hash_registro"] if filas else HASH_CERO,
    }
    reporte["firma"] = estado.firmador.firmar(reporte)
    return reporte


def _reporte_csv(reporte: dict) -> str:
    salida = io.StringIO()
    w = csv.writer(salida, lineterminator="\n")
    w.writerow(["solicitud_id", "decision", "tipo", "puntaje", "banda", "modelo_version", "hash_registro"])
    for d in reporte["decisiones"]:
        w.writerow([d["solicitud_id"], d["decision"], d["tipo"], d["puntaje"], d["banda"],
                    d["modelo_version"], d["hash_registro"]])
    return "\ufeff" + salida.getvalue()


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/v1/trazas/{solicitud_id}")
def traza(solicitud_id: str, request: Request):
    estado = request.app.state
    filas = db.listar_por_correlacion(estado.db, solicitud_id)
    if not filas:
        return _error(404, "TRAZA_NO_ENCONTRADA", f"no hay registros para {solicitud_id}")
    registros = [_registro_publico(estado, r) for r in filas]
    paquete = {
        "solicitud_id": solicitud_id,
        "registros": registros,
        "dictamen": _dictamen(registros),
        "cadena_valida": _verificar_todo(estado)["valida"],
    }
    paquete["firma_paquete"] = estado.firmador.firmar(paquete)
    return paquete


@router.get("/v1/verificacion/cadena")
def verificacion_cadena(request: Request):
    return _verificar_todo(request.app.state)


@router.get("/v1/claves-publicas")
def claves_publicas(request: Request):
    claves = []
    for clave_id, clave in _claves_auditoria(request.app.state).items():
        claves.append({"clave_id": clave_id, "algoritmo": "Ed25519", "clave_publica_b64": clave})
    return {"claves": claves}


@router.get("/v1/reportes/superintendencia")
def reporte_superintendencia(request: Request, periodo: str | None = None, formato: str = "json"):
    periodo = periodo or _periodo_actual()
    if not RE_PERIODO.match(periodo):
        return _error(400, "PERIODO_INVALIDO", "el período debe tener formato AAAA-MM o AAAA-MM-DD")
    if formato not in ("json", "csv"):
        return _error(400, "FORMATO_INVALIDO", "formato debe ser json o csv")
    reporte = _generar_reporte(request.app.state, periodo)
    if formato == "csv":
        return Response(content=_reporte_csv(reporte), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f"attachment; filename=superintendencia-{periodo}.csv"})
    return reporte


@router.post("/v1/reportes/superintendencia/enviar")
def enviar_superintendencia(request: Request, cuerpo: dict | None = None):
    periodo = (cuerpo or {}).get("periodo") or _periodo_actual()
    if not RE_PERIODO.match(periodo):
        return _error(400, "PERIODO_INVALIDO", "el período debe tener formato AAAA-MM o AAAA-MM-DD")
    reporte = _generar_reporte(request.app.state, periodo)
    try:
        acuse = enviar_reporte_regulador(request.app.state.config, reporte)
    except Exception as e:
        return _error(502, "REGULADOR_NO_DISPONIBLE", str(e))
    return {"periodo": periodo, "acuse": acuse.get("acuse"), "recibido_en": acuse.get("recibido_en"),
            "firma_reporte": reporte["firma"], "reporte": reporte}


@router.get("/v1/reportes/sesgo")
def reporte_sesgo(request: Request, periodo: str | None = None):
    periodo = periodo or _periodo_actual()
    if not RE_PERIODO.match(periodo):
        return _error(400, "PERIODO_INVALIDO", "el período debe tener formato AAAA-MM o AAAA-MM-DD")
    estado = request.app.state
    filas = db.listar_todos(estado.db)
    solicitudes: dict[str, dict] = {}
    decisiones: dict[str, tuple[int, dict, str]] = {}
    for r in filas:
        if r["tipo"] == "SolicitudRecibida":
            try:
                solicitudes[r["correlacion_id"]] = _descifrar(estado, r)["datos"]
            except Exception:
                pass
        elif r["tipo"] == "DecisionCreditoTomada":
            try:
                datos = _descifrar(estado, r)["datos"]
            except Exception:
                continue
            actual = decisiones.get(r["correlacion_id"])
            if actual is None or r["secuencia"] > actual[0]:
                decisiones[r["correlacion_id"]] = (r["secuencia"], datos, r["registrado_en"])

    datos_sesgo = []
    for cid, (_, decision, registrado_en) in decisiones.items():
        if not registrado_en.startswith(periodo):
            continue
        sol = solicitudes.get(cid)
        if not sol:
            continue
        segmento = (sol.get("solicitante") or {}).get("segmento") or {}
        datos_sesgo.append({
            "genero": segmento.get("genero"),
            "rango_edad": segmento.get("rango_edad"),
            "zona": segmento.get("zona"),
            "aprobada": decision.get("decision") == "APROBADA",
        })
    atributos = calcular_sesgo(datos_sesgo)
    reporte = {
        "periodo": periodo,
        "generado_en": ahora_iso(),
        "n": len(datos_sesgo),
        "atributos": atributos,
        "alerta_global": hay_alerta_global(atributos),
        "metodo": "regla 4/5 (impacto_dispar < 0,8) + prueba z de dos proporciones (p < 0,05)",
    }
    # También en la raíz para facilitar el consumo desde la consola / regulador.
    reporte.update(atributos)
    reporte["firma"] = estado.firmador.firmar(reporte)
    return reporte


@router.get("/v1/anclajes")
def anclaje(request: Request, periodo: str | None = None):
    periodo = periodo or _periodo_actual()
    if not RE_PERIODO.match(periodo):
        return _error(400, "PERIODO_INVALIDO", "el período debe tener formato AAAA-MM o AAAA-MM-DD")
    estado = request.app.state
    filas = db.listar_por_periodo(estado.db, periodo)
    hashes = [r["hash_registro"] for r in filas]
    raiz = construir_merkle(hashes)["raiz"]
    payload = {"periodo": periodo, "raiz": raiz, "registros": len(hashes),
               "algoritmo": "sha256(hex_izquierda+hex_derecha)", "generado_en": ahora_iso()}
    payload["firma"] = estado.firmador.firmar(payload)
    with estado.lock:
        db.guardar_anclaje(estado.db, periodo, raiz, len(hashes), payload["generado_en"], payload["firma"])
        estado.db.commit()
    return payload


@router.get("/v1/pruebas-inclusion/{registro_id}")
def inclusion(registro_id: str, request: Request, periodo: str | None = None):
    estado = request.app.state
    fila = db.listar_por_registro_id(estado.db, registro_id)
    if not fila:
        return _error(404, "REGISTRO_NO_ENCONTRADO", f"no existe {registro_id}")
    periodo = periodo or periodo_de(fila["registrado_en"], "mes")
    if not RE_PERIODO.match(periodo):
        return _error(400, "PERIODO_INVALIDO", "el período debe tener formato AAAA-MM o AAAA-MM-DD")
    registros = db.listar_por_periodo(estado.db, periodo)
    hashes = [r["hash_registro"] for r in registros]
    try:
        indice = [r["registro_id"] for r in registros].index(registro_id)
    except ValueError:
        return _error(404, "REGISTRO_FUERA_DE_PERIODO", "el registro no pertenece al período indicado")
    prueba = prueba_inclusion(hashes, indice)
    return {"registro_id": registro_id, "periodo": periodo, "indice": indice,
            "hash_registro": fila["hash_registro"], "raiz": prueba["raiz"], "camino": prueba["camino"],
            "algoritmo": "sha256(hex_izquierda+hex_derecha)"}


@router.post("/v1/admin/claves/rotar")
def rotar_clave(request: Request):
    """A3: crea una nueva clave de firma; las firmas antiguas siguen verificándose por clave_id."""
    from neolend_common.cripto import Firmador
    estado = request.app.state
    with estado.lock:
        actual = db.ultima_clave(estado.db) or {"clave_id": estado.firmador.clave_id}
        anteriores = list(_claves_auditoria(estado).keys())
        numero = 1
        for cid in anteriores:
            m = re.search(r"-(\d+)$", cid)
            if m:
                numero = max(numero, int(m.group(1)) + 1)
        if not anteriores:
            numero = 1
        clave_id = re.sub(r"-\d+$", "", estado.firmador.clave_id) + f"-{numero}"
        if clave_id in anteriores:  # por si el sufijo no era numérico
            clave_id = f"auditoria-{estado.config.region}-{numero}"
        ruta = estado.config.claves_dir / ("auditoria_ed25519.key" if numero == 1 else f"auditoria_ed25519_{numero}.key")
        nuevo = Firmador.desde_archivo(str(ruta), clave_id)
        db.guardar_clave_publica(estado.db, clave_id, nuevo.clave_publica_b64, ahora_iso(), activa=True)
        db.marcar_clave_activa(estado.db, clave_id)
        estado.db.commit()
        estado.firmador = nuevo
    return {"clave_id": clave_id, "clave_publica_b64": nuevo.clave_publica_b64,
            "clave_anterior": actual["clave_id"], "claves": list(_claves_auditoria(estado).keys())}


@router.post("/v1/admin/exportar-worm")
def exportar_worm(request: Request, cuerpo: dict | None = None):
    """A4: export diario cifrado, permisos 0444 y manifiesto firmado."""
    estado = request.app.state
    periodo = (cuerpo or {}).get("periodo") or ahora_iso()[:10]
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", periodo):
        return _error(400, "PERIODO_INVALIDO", "el período debe tener formato AAAA-MM-DD")
    filas = db.listar_por_periodo(estado.db, periodo)
    estado.config.worm_dir.mkdir(parents=True, exist_ok=True)
    ruta = estado.config.worm_dir / f"{periodo}.jsonl"
    lineas = []
    for r in filas:
        lineas.append(json.dumps({
            "registro_id": r["registro_id"],
            "secuencia": r["secuencia"],
            "hash_registro": r["hash_registro"],
            "retener_hasta": r["retener_hasta"],
            "payload_cifrado": r["payload_cifrado"],
            "firma_registro": _firma_dict(r),
        }, ensure_ascii=False, sort_keys=True))
    contenido = ("\n".join(lineas) + ("\n" if lineas else "")).encode("utf-8")
    if ruta.exists():
        try:  # un export previo está en 0444: hay que quitar el solo-lectura para reemplazarlo
            os.chmod(ruta, 0o644)
        except OSError:
            pass
    ruta.write_bytes(contenido)
    try:
        os.chmod(ruta, 0o444)
    except OSError:
        pass
    hash_archivo = sha256_hex(contenido)
    manifiesto = {
        "archivo": ruta.name,
        "periodo": periodo,
        "registros": len(filas),
        "bytes": len(contenido),
        "hash_archivo": hash_archivo,
        "retencion_minima": min((r["retener_hasta"] for r in filas), default=None),
        "generado_en": ahora_iso(),
    }
    manifiesto["firma"] = estado.firmador.firmar(manifiesto)
    ruta_manifiesto = estado.config.worm_dir / f"{periodo}.manifiesto.json"
    ruta_manifiesto.write_text(json.dumps(manifiesto, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    return {
        "archivo": str(ruta),
        "manifiesto": str(ruta_manifiesto),
        "periodo": periodo,
        "registros": len(filas),
        "hash_archivo": hash_archivo,
        "solo_lectura": not bool(os.stat(ruta).st_mode & 0o222),
        "manifiesto_firmado": manifiesto,
    }


@router.get("/consola-regulador", response_class=HTMLResponse)
def consola_regulador():
    ruta = ESTATICO / "consola-regulador.html"
    if ruta.exists():
        return FileResponse(ruta, media_type="text/html; charset=utf-8")
    return HTMLResponse("<h1>Consola del regulador</h1><p>Falta el archivo estático.</p>", status_code=500)
