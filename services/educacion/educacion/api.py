"""Routers HTTP de la academia (ver ../SPEC.md, sección API)."""
import json
import logging
from pathlib import Path

from fastapi import APIRouter, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from neolend_common.eventos import nuevo_evento, validar_evento
from neolend_common.tiempo import ahora_iso

from . import dominio as d

log = logging.getLogger("educacion")
router = APIRouter()
STATIC = Path(__file__).resolve().parent / "static"
DOC = r"^\d{6,12}$"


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
    """Puntos que no vienen de lecciones ni de aprobar (retos semanales, A7). 0 si no hay tabla."""
    try:
        r = con.execute("SELECT COALESCE(SUM(puntos),0) FROM puntos_extra WHERE documento_numero=?", (doc,)).fetchone()
        return int(r[0])
    except Exception:
        return 0


def progreso(con, doc: str) -> dict:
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
    }


def registrar_actividad(con, doc: str, fecha: str | None) -> None:
    dia = d.dia_de(fecha) if fecha else ahora_iso()[:10]
    con.execute("INSERT OR IGNORE INTO actividad (documento_numero, dia) VALUES (?,?)", (doc, dia))


# ---------- outbox / publicación ----------
def encolar(con, evento: dict) -> None:
    validar_evento(evento)
    con.execute("INSERT INTO outbox (evento_id, tipo, evento, publicado, creado_en) VALUES (?,?,?,0,?)",
                (evento["evento_id"], evento["tipo"], json.dumps(evento, ensure_ascii=False), ahora_iso()))


def publicar_pendientes(st) -> int:
    """Publica lo pendiente del outbox (ADR-006). Devuelve cuántos se publicaron."""
    with st.lock:
        filas = st.db.execute("SELECT evento_id, evento FROM outbox WHERE publicado=0 ORDER BY creado_en").fetchall()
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
            con.execute("INSERT OR IGNORE INTO lecciones_completadas VALUES (?,?,?,?)", (body.documento_numero, curso_id, n, ahora_iso()))
            registrar_actividad(con, body.documento_numero, body.fecha)
            p = progreso(con, body.documento_numero)
            hechas = lecciones_de(con, body.documento_numero, curso_id)
    except d.ErrorDominio as e:
        return _err(e)
    return {"puntos_totales": p["puntos_totales"], "nivel": p["nivel"], "lecciones_completadas": hechas}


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
        "evento_publicado": nuevo,
        "mensaje": ("¡Aprobaste el curso!" if nuevo else "Ya habías aprobado este curso; no se suman puntos de nuevo.")
                   if r["aprobado"] else f"Acertaste {r['correctas']} de {len(curso['preguntas'])}. Necesitas todas correctas para aprobar; repasa las lecciones e inténtalo otra vez.",
    }


@router.get("/v1/estudiantes/{doc}/progreso")
def ver_progreso(doc: str, request: Request):
    st = request.app.state
    with st.lock:
        return progreso(st.db, doc)


@router.get("/v1/ranking")
def ranking(request: Request, limite: int = Query(10, ge=1, le=100)):
    st = request.app.state
    with st.lock:
        docs = [r[0] for r in st.db.execute(
            "SELECT documento_numero FROM lecciones_completadas UNION SELECT documento_numero FROM cursos_aprobados")]
        filas = [progreso(st.db, doc) for doc in docs]
    filas.sort(key=lambda p: (-p["puntos_totales"], -p["cursos_completados_total"], p["documento_numero"]))
    return {"ranking": [{"posicion": i + 1, "documento": d.enmascarar(p["documento_numero"]), "puntos_totales": p["puntos_totales"],
                         "nivel": p["nivel"], "cursos_completados_total": p["cursos_completados_total"], "insignias": p["insignias"]}
                        for i, p in enumerate(filas[:limite])]}


@router.get("/academia", include_in_schema=False)
def academia():
    return FileResponse(STATIC / "academia.html", media_type="text/html; charset=utf-8")
