"""Orquestación: identidades cifradas, verificación, grafo y outbox. `st` es app.state
(config, db, lock, lock_pub, bus, identidad, cifrador, indice)."""
import json
import logging
import threading
import time
from collections import Counter
from datetime import timedelta

from neolend_common.contratos import cargar_json
from neolend_common.eventos import nuevo_evento, validar_evento
from neolend_common.ids import nuevo_id
from neolend_common.tiempo import a_iso, ahora_dt, ahora_iso

from . import dominio, sinteticas

log = logging.getLogger("fraude")

CAMPOS = ("verificacion_id", "solicitud_id", "documento_numero", "resultado", "puntaje_riesgo", "similitud_maxima",
          "reglas_activadas", "evaluado_en", "duracion_ms")


# ---------- base local de identidades robadas ----------
def _cifrar(st, documento, vector) -> str:
    # El documento va como dato autenticado: una plantilla cifrada no se puede mover a otro registro
    return st.cifrador.cifrar(list(vector), aad=documento.encode())


def cargar_identidades(st) -> None:
    """Idempotente: siembra la base desde contracts/, ajusta las sintéticas y construye el índice en memoria."""
    with st.lock, st.db:
        for i in cargar_json("datos-prueba/identidades_robadas.json")["identidades"]:
            st.db.execute("INSERT OR IGNORE INTO identidades_robadas VALUES (?,?,?,?)",
                          (i["documento_numero"], i["fuente"], i["reportado_en"],
                           _cifrar(st, i["documento_numero"], i["plantilla_biometrica"])))
        n = st.db.execute("SELECT COUNT(*) FROM identidades_robadas WHERE fuente=?", (sinteticas.FUENTE,)).fetchone()[0]
        if n != st.config.sinteticas:
            st.db.execute("DELETE FROM identidades_robadas WHERE fuente=?", (sinteticas.FUENTE,))
            st.db.executemany("INSERT INTO identidades_robadas VALUES (?,?,?,?)",
                              ((d, sinteticas.FUENTE, "2026-12-01", _cifrar(st, d, v))
                               for d, v in sinteticas.generar(st.config.sinteticas)))
        for f in st.db.execute("SELECT documento_numero, plantilla_cifrada FROM identidades_robadas"):
            doc = f["documento_numero"]
            st.indice.agregar(doc, st.cifrador.descifrar_json(f["plantilla_cifrada"], aad=doc.encode()))


def registrar_identidad(st, documento: str, fuente: str, vector) -> dict:
    ahora = ahora_iso()
    with st.lock:
        with st.db:
            st.db.execute("INSERT OR REPLACE INTO identidades_robadas VALUES (?,?,?,?)",
                          (documento, fuente, ahora[:10], _cifrar(st, documento, vector)))
        st.indice.agregar(documento, vector)
    return {"documento_numero": documento, "fuente": fuente, "reportado_en": ahora[:10]}


def resumen_identidades(st) -> dict:
    with st.lock:
        filas = st.db.execute("SELECT fuente, COUNT(*) n FROM identidades_robadas GROUP BY fuente ORDER BY fuente").fetchall()
    return {"total": sum(f["n"] for f in filas), "por_fuente": {f["fuente"]: f["n"] for f in filas}}


# ---------- verificación ----------
def _documentos_del_contacto(st, columna: str, valor: str | None, documento: str, desde: str) -> int:
    """Documentos distintos (incluye el actual) vistos con ese teléfono o dispositivo. Un contacto vacío no conecta a nadie."""
    if not valor:
        return 1
    n = st.db.execute(f"SELECT COUNT(DISTINCT documento_numero) FROM verificaciones "
                      f"WHERE {columna}=? AND evaluado_en>=? AND documento_numero<>?", (valor, desde, documento)).fetchone()[0]
    return n + 1


def verificar(st, solicitud_id, documento, telefono, dispositivo_id=None, imagen=None) -> dict:
    t0 = time.perf_counter()
    telefono = "".join((telefono or "").split()) or None
    dispositivo_id = (dispositivo_id or "").strip() or None
    similitud, cercano = st.indice.buscar(st.identidad.biometria(documento))
    ilegible = bool(imagen) and st.identidad.documento_en_imagen(imagen) is None

    with st.lock, st.db:  # conteo, verificación y outbox en una sola transacción
        ahora = ahora_dt()
        recientes = 1 + st.db.execute(
            "SELECT COUNT(*) FROM verificaciones WHERE documento_numero=? AND evaluado_en>=?",
            (documento, a_iso(ahora - timedelta(minutes=dominio.VELOCIDAD_MINUTOS)))).fetchone()[0]
        desde_red = a_iso(ahora - timedelta(hours=dominio.RED_HORAS))
        docs_tel = _documentos_del_contacto(st, "telefono", telefono, documento, desde_red)
        docs_disp = _documentos_del_contacto(st, "dispositivo_id", dispositivo_id, documento, desde_red)
        fila = st.db.execute("SELECT fuente FROM identidades_robadas WHERE documento_numero=?", (cercano,)).fetchone()
        v = {"verificacion_id": nuevo_id("VER"), "solicitud_id": solicitud_id, "documento_numero": documento,
             **dominio.evaluar_reglas(similitud, documento in st.indice, recientes, max(docs_tel, docs_disp), ilegible),
             "evaluado_en": a_iso(ahora)}
        evidencia = {"verificaciones_recientes": recientes, "documentos_mismo_telefono": docs_tel,
                     "documentos_mismo_dispositivo": docs_disp,
                     "identidad_mas_cercana": {"documento_enmascarado": dominio.enmascarar(cercano),
                                               "fuente": fila["fuente"]} if fila else None}
        v["duracion_ms"] = int((time.perf_counter() - t0) * 1000)
        st.db.execute("INSERT INTO verificaciones (verificacion_id, solicitud_id, documento_numero, telefono, dispositivo_id, "
                      "resultado, puntaje_riesgo, similitud_maxima, reglas_activadas, evaluado_en, duracion_ms, evidencia) "
                      "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                      (v["verificacion_id"], solicitud_id, documento, telefono, dispositivo_id, v["resultado"],
                       v["puntaje_riesgo"], v["similitud_maxima"], json.dumps(v["reglas_activadas"]), v["evaluado_en"],
                       v["duracion_ms"], json.dumps(evidencia)))
        ev = nuevo_evento("FraudeEvaluado", "fraude", v, solicitud_id, region=st.config.region)
        validar_evento(ev)
        st.db.execute("INSERT INTO outbox (evento_id, sobre, creado_en) VALUES (?,?,?)",
                      (ev["evento_id"], json.dumps(ev), v["evaluado_en"]))
    if st.config.publicar_inmediato:
        publicar_pendientes(st, maximo=10)
    return v


def _fila(st, verificacion_id):
    with st.lock:
        return st.db.execute("SELECT * FROM verificaciones WHERE verificacion_id=?", (verificacion_id,)).fetchone()


def obtener(st, verificacion_id) -> dict | None:
    f = _fila(st, verificacion_id)
    return {**{c: f[c] for c in CAMPOS}, "reglas_activadas": json.loads(f["reglas_activadas"])} if f else None


# ---------- explicación para el analista (A3) ----------
def explicar(st, verificacion_id) -> dict | None:
    f = _fila(st, verificacion_id)
    if not f:
        return None
    ev, sim = json.loads(f["evidencia"]), f["similitud_maxima"]
    red = max(ev["documentos_mismo_telefono"], ev["documentos_mismo_dispositivo"])
    detalle = {
        dominio.DOC_ROBADO: ("El documento figura en la base local de identidades robadas", True, True),
        dominio.BIO_COINCIDE: ("El rostro del documento coincide con una identidad robada", sim, dominio.UMBRAL_FRAUDE),
        dominio.BIO_SIMILAR: ("El rostro del documento se parece a una identidad robada", sim, dominio.UMBRAL_SOSPECHA),
        dominio.VELOCIDAD: (f"Demasiadas verificaciones del mismo documento en {dominio.VELOCIDAD_MINUTOS} minutos",
                            ev["verificaciones_recientes"], dominio.VELOCIDAD_MAXIMA),
        dominio.RED: (f"Un mismo teléfono o dispositivo usado con varios documentos en {dominio.RED_HORAS} horas",
                      red, dominio.RED_DOCUMENTOS),
        dominio.ILEGIBLE: ("No se pudo leer el número en la imagen del documento", True, True),
    }
    reglas = [{"regla": r, "descripcion": detalle[r][0], "valor_observado": detalle[r][1], "umbral": detalle[r][2],
               "riesgo_minimo": dominio.RIESGO_REGLA[r]} for r in json.loads(f["reglas_activadas"])]
    return {"verificacion_id": verificacion_id, "solicitud_id": f["solicitud_id"], "resultado": f["resultado"],
            "puntaje_riesgo": f["puntaje_riesgo"], "similitud_maxima": sim,
            "umbrales_similitud": {"sospechoso": dominio.UMBRAL_SOSPECHA, "fraude": dominio.UMBRAL_FRAUDE},
            "reglas": reglas, "identidad_mas_cercana": ev["identidad_mas_cercana"],
            "contexto": {k: n for k, n in ev.items() if k != "identidad_mas_cercana"}}


# ---------- red de fraude (A1) ----------
def red_de(st, documento: str) -> dict | None:
    """Componente conexa del documento (todo el historial; la regla RED_DE_FRAUDE usa solo 24 h)."""
    columna = {"DOCUMENTO": "documento_numero", "TELEFONO": "telefono", "DISPOSITIVO": "dispositivo_id"}

    def vecinos(nodo):
        tipo, valor = nodo
        otros = ["TELEFONO", "DISPOSITIVO"] if tipo == "DOCUMENTO" else ["DOCUMENTO"]
        for o in otros:
            for f in st.db.execute(f"SELECT DISTINCT {columna[o]} v FROM verificaciones "
                                   f"WHERE {columna[tipo]}=? AND {columna[o]} IS NOT NULL", (valor,)).fetchall():
                yield (o, f["v"])

    with st.lock:
        if not st.db.execute("SELECT 1 FROM verificaciones WHERE documento_numero=? LIMIT 1", (documento,)).fetchone():
            return None
        nodos, aristas = dominio.componente_conexa(("DOCUMENTO", documento), vecinos)
    grado = Counter(n for a in aristas for n in a)
    orden = sorted(nodos)
    ids = {n: f"{n[0][:3]}-{i}" for i, n in enumerate(orden, 1)}  # id opaco: el teléfono completo no sale
    return {"documento_numero": documento, "total_documentos": sum(n[0] == "DOCUMENTO" for n in orden),
            "es_red_de_fraude": any(n[0] != "DOCUMENTO" and grado[n] >= dominio.RED_DOCUMENTOS for n in orden),
            "nodos": [{"id": ids[n], "tipo": n[0], "etiqueta": n[1] if n[0] == "DOCUMENTO" else dominio.enmascarar(n[1]),
                       "conexiones": grado[n]} for n in orden],
            "aristas": [{"origen": ids[a], "destino": ids[b]} for a, b in sorted(aristas)]}


def estadisticas(st) -> dict:
    with st.lock:
        filas = st.db.execute("SELECT resultado, reglas_activadas FROM verificaciones").fetchall()
        duraciones = [f[0] for f in st.db.execute("SELECT duracion_ms FROM verificaciones ORDER BY rowid DESC LIMIT 1000")]
        pendientes = st.db.execute("SELECT COUNT(*) FROM outbox WHERE publicado=0").fetchone()[0]
    res = Counter(f["resultado"] for f in filas)
    reg = Counter(r for f in filas for r in json.loads(f["reglas_activadas"]))
    return {"total": len(filas), "por_resultado": {r: res[r] for r in ("LIMPIO", "SOSPECHOSO", "FRAUDE")},
            "por_regla": {r: reg[r] for r in dominio.RIESGO_REGLA},
            "latencia_p95_ms": dominio.percentil(duraciones, 0.95), "identidades_indexadas": len(st.indice),
            "eventos_pendientes": pendientes}


# ---------- outbox ----------
def publicar_pendientes(st, maximo: int = 500) -> int:
    """Publica en orden y se detiene en el primer fallo; lo pendiente lo reintenta el bucle de fondo."""
    if not st.lock_pub.acquire(timeout=1):
        return 0
    try:
        with st.lock:
            filas = st.db.execute("SELECT id, sobre FROM outbox WHERE publicado=0 ORDER BY id LIMIT ?", (maximo,)).fetchall()
        n = 0
        for f in filas:
            try:
                ok = st.bus.publicar(json.loads(f["sobre"]))
            except Exception:
                log.exception("publicando outbox %s", f["id"])
                ok = False
            with st.lock, st.db:
                st.db.execute("UPDATE outbox SET publicado=?, intentos=intentos+1 WHERE id=?", (int(ok), f["id"]))
            if not ok:
                break
            n += 1
        return n
    finally:
        st.lock_pub.release()


def bucle_fondo(st, parar: threading.Event) -> None:
    while not parar.wait(st.config.intervalo_fondo_s):
        try:
            publicar_pendientes(st)
        except Exception:
            log.exception("bucle de fondo")
