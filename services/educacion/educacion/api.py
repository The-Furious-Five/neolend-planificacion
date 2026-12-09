"""Routers HTTP de la academia (ver ../SPEC.md, sección API)."""
import json
import logging
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Query, Request
from fastapi import Path as ParametroRuta
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from neolend_common.eventos import nuevo_evento, validar_evento
from neolend_common.personas import perfil_externo
from neolend_common.tiempo import ahora_iso

from . import dominio as d

log = logging.getLogger("educacion")
router = APIRouter()
STATIC = Path(__file__).resolve().parent / "static"
DOC = r"^\d{6,12}$"
DocumentoRuta = ParametroRuta(pattern=DOC, description="número de documento (6 a 12 dígitos)")


class Leccion(BaseModel):
    documento_numero: str = Field(pattern=DOC)
    fecha: str | None = None


class Evaluacion(BaseModel):
    documento_numero: str = Field(pattern=DOC)
    respuestas: list[int]
    fecha: str | None = None


def error(http: int, codigo: str, mensaje: str) -> JSONResponse:
    return JSONResponse(status_code=http, content={"error": {"codigo": codigo, "mensaje": mensaje}})


def _err(e: d.ErrorDominio) -> JSONResponse:
    return error(e.http, e.codigo, e.mensaje)


# ---------- consultas de progreso (SQL) ----------
def lecciones_de(con, doc: str, curso_id: str) -> list[int]:
    return [r[0] for r in con.execute("SELECT numero FROM lecciones_completadas WHERE documento_numero=? AND curso_id=? ORDER BY numero",
                                      (doc, curso_id))]


def cursos_aprobados(con, doc: str) -> list[str]:
    return [r[0] for r in con.execute("SELECT curso_id FROM cursos_aprobados WHERE documento_numero=? ORDER BY aprobado_en, curso_id", (doc,))]


def puntos_extra(con, doc: str) -> int:
    """Puntos que no vienen de lecciones ni de aprobar (retos semanales, A7)."""
    return int(con.execute("SELECT COALESCE(SUM(puntos),0) FROM puntos_extra WHERE documento_numero=?", (doc,)).fetchone()[0])


def zona_de(doc: str) -> str:
    """Zona del segmento demográfico. Mismos datos deterministas que sirve el simulador (neolend_common.personas)."""
    return perfil_externo(doc)["segmento"]["zona"]


def estado_reto(con, doc: str, dia: str) -> dict:
    """A7: lecciones completadas en la semana ISO de `dia` y si ya se cumplió el reto (sin modificar nada)."""
    semana = d.semana_de(dia)
    dias = [r[0] for r in con.execute("SELECT dia FROM lecciones_completadas WHERE documento_numero=? AND dia IS NOT NULL", (doc,))]
    n = sum(1 for x in dias if d.semana_de(x) == semana)
    cumplido = d.reto_cumplido(n)
    return {"semana": semana, "lecciones": n, "meta": d.LECCIONES_RETO_SEMANAL, "cumplido": cumplido,
            "puntos": d.PUNTOS_RETO_SEMANAL if cumplido else 0}


def reto_semanal(con, doc: str, dia: str, leccion_nueva: bool) -> dict:
    """A7: completar 2 lecciones en la misma semana ISO = +30 puntos, una sola vez por semana."""
    reto = estado_reto(con, doc, dia)
    if reto["cumplido"] and leccion_nueva:
        con.execute("INSERT OR IGNORE INTO puntos_extra VALUES (?,?,?,?)",
                    (doc, f"RETO_SEMANAL_{reto['semana']}", d.PUNTOS_RETO_SEMANAL, ahora_iso()))
    return reto


def hoy() -> str:
    return ahora_iso()[:10]


def progreso(con, doc: str, dia: str | None = None) -> dict:
    n_lecciones = con.execute("SELECT COUNT(*) FROM lecciones_completadas WHERE documento_numero=?", (doc,)).fetchone()[0]
    aprobados = cursos_aprobados(con, doc)
    dias = con.execute("SELECT COUNT(*) FROM actividad WHERE documento_numero=?", (doc,)).fetchone()[0]
    pts = d.puntos(n_lecciones, len(aprobados), puntos_extra(con, doc))
    por_curso = {}
    for r in con.execute("SELECT curso_id, numero FROM lecciones_completadas WHERE documento_numero=? ORDER BY curso_id, numero", (doc,)):
        por_curso.setdefault(r[0], []).append(r[1])
    return {
        "documento_numero": doc,
        "puntos_totales": pts,
        "nivel": d.nivel(pts),
        "insignias": d.insignias(len(aprobados), dias),
        "cursos_completados": aprobados,
        "cursos_completados_total": len(aprobados),
        "bonificacion_tasa_pp": d.bonificacion_tasa_pp(len(aprobados)),
        "lecciones_completadas": por_curso,
        "dias_activos": dias,
        "retos_semanales": [r[0].removeprefix("RETO_SEMANAL_") for r in con.execute(
            "SELECT concepto FROM puntos_extra WHERE documento_numero=? AND concepto LIKE 'RETO_SEMANAL_%' ORDER BY concepto", (doc,))],
        "reto_semanal": estado_reto(con, doc, dia or hoy()),
    }


def registrar_actividad(con, doc: str, fecha: str | None) -> str:
    dia = d.dia_de(fecha) if fecha else hoy()
    con.execute("INSERT OR IGNORE INTO actividad (documento_numero, dia) VALUES (?,?)", (doc, dia))
    return dia


# ---------- outbox / publicación ----------
def encolar(con, evento: dict) -> None:
    validar_evento(evento)
    con.execute("INSERT INTO outbox (evento_id, tipo, evento, publicado, creado_en) VALUES (?,?,?,0,?)",
                (evento["evento_id"], evento["tipo"], json.dumps(evento, ensure_ascii=False), ahora_iso()))


def publicar_pendientes(st) -> int:
    """Publica lo pendiente del outbox (ADR-006). Devuelve cuántos se publicaron."""
    with st.lock:
        filas = st.db.execute("SELECT evento_id, evento FROM outbox WHERE publicado=0 ORDER BY rowid").fetchall()
    n = 0
    for f in filas:
        if not st.bus.publicar(json.loads(f["evento"])):
            break  # el bus no está; se reintenta luego
        with st.lock, st.db:
            st.db.execute("UPDATE outbox SET publicado=1 WHERE evento_id=?", (f["evento_id"],))
        n += 1
    return n


# ---------- endpoints ----------
@router.get("/v1/cursos")
def listar_cursos(request: Request):
    return {"cursos": [d.resumen_curso(c) for c in request.app.state.catalogo["cursos"]]}


@router.get("/v1/cursos/{curso_id}")
def detalle_curso(curso_id: str, request: Request):
    try:
        return d.curso_publico(d.buscar_curso(request.app.state.catalogo, curso_id))
    except d.ErrorDominio as e:
        return _err(e)


@router.post("/v1/cursos/{curso_id}/lecciones/{n}/completar")
def completar_leccion(curso_id: str, n: int, body: Leccion, request: Request):
    st = request.app.state
    try:
        curso = d.buscar_curso(st.catalogo, curso_id)
        d.verificar_leccion(curso, n)
        with st.lock, st.db as con:
            dia = registrar_actividad(con, body.documento_numero, body.fecha)
            nueva = con.execute("INSERT OR IGNORE INTO lecciones_completadas (documento_numero, curso_id, numero, completada_en, dia) "
                                "VALUES (?,?,?,?,?)", (body.documento_numero, curso_id, n, ahora_iso(), dia)).rowcount == 1
            reto = reto_semanal(con, body.documento_numero, dia, nueva)
            p = progreso(con, body.documento_numero)
            hechas = lecciones_de(con, body.documento_numero, curso_id)
    except d.ErrorDominio as e:
        return _err(e)
    return {"puntos_totales": p["puntos_totales"], "nivel": p["nivel"], "lecciones_completadas": hechas, "reto_semanal": reto}


@router.post("/v1/cursos/{curso_id}/evaluacion")
def rendir_evaluacion(curso_id: str, body: Evaluacion, request: Request):
    st, doc = request.app.state, body.documento_numero
    nuevo = False
    try:
        curso = d.buscar_curso(st.catalogo, curso_id)
        with st.lock, st.db as con:
            d.verificar_puede_rendir(set(lecciones_de(con, doc, curso_id)), len(curso["lecciones"]))
            r = d.calificar(curso, body.respuestas, st.catalogo["nota_minima_aprobacion"])
            ahora = ahora_iso()
            registrar_actividad(con, doc, body.fecha)
            con.execute("INSERT INTO intentos (documento_numero, curso_id, nota, aprobado, rendido_en) VALUES (?,?,?,?,?)",
                        (doc, curso_id, r["nota"], int(r["aprobado"]), ahora))
            if r["aprobado"]:
                nuevo = con.execute("INSERT OR IGNORE INTO cursos_aprobados VALUES (?,?,?,?)", (doc, curso_id, r["nota"], ahora)).rowcount == 1
            p = progreso(con, doc)
            if nuevo:  # solo la primera aprobación publica CursoCompletado
                datos = {
                    "documento_numero": doc,
                    "curso_id": curso_id,
                    "titulo": curso["titulo"],
                    "puntos_obtenidos": len(curso["lecciones"]) * d.PUNTOS_POR_LECCION + d.PUNTOS_POR_APROBAR,
                    "nivel_alcanzado": p["nivel"],
                    "cursos_completados_total": p["cursos_completados_total"],
                    "bonificacion_tasa_pp": d.BONIFICACION_POR_CURSO if p["cursos_completados_total"] <= d.MAX_CURSOS_CON_BENEFICIO else 0.0,
                    "completado_en": ahora,
                }
                encolar(con, nuevo_evento("CursoCompletado", "educacion", datos, correlacion_id=doc, region=st.config.region))
    except d.ErrorDominio as e:
        return _err(e)
    if nuevo and st.config.publicar_inmediato:
        publicar_pendientes(st)
    return {
        "aprobado": r["aprobado"],
        "nota": r["nota"],
        "correctas": r["correctas"],
        "detalle": r["detalle"],  # acierto por pregunta, sin revelar la opción correcta
        "puntos_totales": p["puntos_totales"],
        "nivel": p["nivel"],
        "insignias": p["insignias"],
        "evento_publicado": nuevo,  # True = se generó CursoCompletado (outbox: se entrega aunque el bus esté caído un rato)
        "mensaje": _mensaje(r, nuevo, len(curso["preguntas"]), st.catalogo["nota_minima_aprobacion"]),
    }


def _mensaje(r: dict, nuevo: bool, preguntas: int, nota_minima: float) -> str:
    if r["aprobado"]:
        return "¡Aprobaste el curso!" if nuevo else "Ya habías aprobado este curso; no se suman puntos de nuevo."
    return (f"Acertaste {r['correctas']} de {preguntas}. Para aprobar necesitas {d.minimo_correctas(preguntas, nota_minima)} de {preguntas}; "
            "repasa las lecciones e inténtalo otra vez.")


@router.get("/v1/estudiantes/{doc}/progreso")
def ver_progreso(request: Request, doc: str = DocumentoRuta, fecha: str | None = Query(None, description="día del reto semanal (por defecto hoy)")):
    st = request.app.state
    try:
        dia = d.dia_de(fecha) if fecha else None
    except d.ErrorDominio as e:
        return _err(e)
    with st.lock:
        return progreso(st.db, doc, dia)


def _todos_los_progresos(st) -> list[dict]:
    with st.lock:
        docs = [r[0] for r in st.db.execute(
            "SELECT documento_numero FROM lecciones_completadas UNION SELECT documento_numero FROM cursos_aprobados")]
        filas = [progreso(st.db, doc) for doc in docs]
    for p in filas:
        p["zona"] = zona_de(p["documento_numero"])
    filas.sort(key=lambda p: (-p["puntos_totales"], -p["cursos_completados_total"], p["documento_numero"]))
    return filas


@router.get("/v1/ranking")
def ranking(request: Request, limite: int = Query(10, ge=1, le=100), zona: Literal["URBANA", "PERIURBANA", "RURAL"] | None = None):
    filas = [p for p in _todos_los_progresos(request.app.state) if zona is None or p["zona"] == zona]
    return {"zona": zona, "ranking": [
        {"posicion": i + 1, "documento": d.enmascarar(p["documento_numero"]), "zona": p["zona"], "puntos_totales": p["puntos_totales"],
         "nivel": p["nivel"], "cursos_completados_total": p["cursos_completados_total"], "insignias": p["insignias"]}
        for i, p in enumerate(filas[:limite])]}


@router.get("/v1/ranking/zonas")
def ranking_por_zona(request: Request):
    """A7: competencia entre zonas (suma de puntos de sus estudiantes)."""
    agg = {z: {"zona": z, "estudiantes": 0, "puntos_totales": 0, "cursos_completados": 0} for z in d.ZONAS}
    for p in _todos_los_progresos(request.app.state):
        a = agg.setdefault(p["zona"], {"zona": p["zona"], "estudiantes": 0, "puntos_totales": 0, "cursos_completados": 0})
        a["estudiantes"] += 1
        a["puntos_totales"] += p["puntos_totales"]
        a["cursos_completados"] += p["cursos_completados_total"]
    zonas = sorted(agg.values(), key=lambda a: (-a["puntos_totales"], a["zona"]))
    for a in zonas:
        a["puntos_promedio"] = round(a["puntos_totales"] / a["estudiantes"], 2) if a["estudiantes"] else 0.0
    return {"zonas": zonas}


@router.get("/v1/estudiantes/{doc}/recomendaciones")
def recomendaciones(request: Request, doc: str = DocumentoRuta):
    """A7: cursos sugeridos según los 3 factores de mayor riesgo del último ScoreCalculado."""
    st = request.app.state
    with st.lock:
        fila = st.db.execute("SELECT evaluacion_id, factores, calculado_en FROM factores_riesgo WHERE documento_numero=?", (doc,)).fetchone()
        aprobados = set(cursos_aprobados(st.db, doc))
    titulos = {c["curso_id"]: c["titulo"] for c in st.catalogo["cursos"]}
    if fila:
        factores = json.loads(fila["factores"])
        sugeridos = d.cursos_recomendados(factores)
    else:  # aún no hay evaluación: todo el catálogo
        factores, sugeridos = [], [(c, []) for c in titulos]
    return {
        "documento_numero": doc,
        "evaluacion_id": fila["evaluacion_id"] if fila else None,
        "calculado_en": fila["calculado_en"] if fila else None,
        "factores_riesgo": factores,
        "recomendaciones": [{"curso_id": c, "titulo": titulos[c], "motivos": motivos} for c, motivos in sugeridos if c not in aprobados],
    }


@router.get("/academia", include_in_schema=False)
def academia():
    return FileResponse(STATIC / "academia.html", media_type="text/html; charset=utf-8")
