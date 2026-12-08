"""Orquestación del desembolso: SQLite + rieles + outbox. `st` es app.state
(config, db, lock, lock_pub, bus, rieles, cifrador, dormir)."""
import json
import logging
import threading

from neolend_common.eventos import nuevo_evento, validar_evento
from neolend_common.ids import nuevo_id
from neolend_common.tiempo import ahora_dt, ahora_iso

from . import dominio
from .adaptadores import ErrorRiel

log = logging.getLogger("desembolsos")


def fila(st, desembolso_id: str):
    with st.lock:
        return st.db.execute("SELECT * FROM desembolsos WHERE desembolso_id=?", (desembolso_id,)).fetchone()


def cuenta_de(st, d) -> str:
    return st.cifrador.descifrar(d["cuenta_cifrada"], aad=d["desembolso_id"].encode()).decode()


# ---------- consumo de CreditoAprobado ----------
def registrar_credito(st, evento: dict) -> str | None:
    """Crea el desembolso PENDIENTE. None si el evento o el crédito ya se procesaron (idempotencia doble)."""
    d, ahora = evento["datos"], ahora_iso()
    canal = d["canal_desembolso"]
    with st.lock, st.db:
        if st.db.execute("SELECT 1 FROM eventos_procesados WHERE evento_id=?", (evento["evento_id"],)).fetchone():
            return None
        st.db.execute("INSERT INTO eventos_procesados VALUES (?, ?)", (evento["evento_id"], ahora))
        if st.db.execute("SELECT 1 FROM desembolsos WHERE credito_id=?", (d["credito_id"],)).fetchone():
            return None
        des_id = nuevo_id("DES")
        st.db.execute(
            """INSERT INTO desembolsos (desembolso_id, credito_id, solicitud_id, correlacion_id, documento_numero,
               monto_usd, canal_solicitado, proveedor_solicitado, cuenta_cifrada, estado, creado_en, actualizado_en)
               VALUES (?,?,?,?,?,?,?,?,?,'PENDIENTE',?,?)""",
            (des_id, d["credito_id"], d["solicitud_id"], evento["correlacion_id"], d["solicitante"]["documento_numero"],
             round(d["monto_usd"], 2), canal["tipo"], canal["proveedor"],
             st.cifrador.cifrar(canal["cuenta"], aad=des_id.encode()), ahora, ahora))
    return des_id


# ---------- ejecución en los rieles ----------
def ejecutar(st, des_id: str, desde: int = 0) -> None:
    """Recorre el plan de canales (principal y respaldos) desde la posición `desde`."""
    d = fila(st, des_id)
    plan = dominio.plan_canales(d["canal_solicitado"], d["proveedor_solicitado"], cuenta_de(st, d),
                                d["documento_numero"])[desde:]
    intentos, error, monto = d["intentos"], d["motivo"], d["monto_usd"]
    for canal, proveedor, cuenta, respaldo in plan:
        # ponytail: el límite se lee y se usa sin reservar; dos desembolsos simultáneos pueden pasarlo por poco
        if dominio.supera_limite(consumo_hoy(st, proveedor), monto, st.config.limites_diarios.get(proveedor)):
            error = f"LIMITE_DIARIO_EXCEDIDO {proveedor}"
            continue
        callback = (f"{st.config.desembolsos_url}/v1/rieles/callbacks"
                    if canal == "BANCO" and st.config.banco_asincrono else None)
        res, n, err = dominio.con_reintentos(
            lambda: st.rieles.transferir(canal, proveedor, cuenta, monto, d["credito_id"], callback),  # noqa: B023
            st.config.esperas_reintento, st.dormir)
        intentos += n
        error = err or error
        final = None if res is None else ("PROCESANDO" if res.get("estado") == "PROCESANDO" else "EXITO")
        _registrar_intentos(st, des_id, canal, proveedor, monto, n - (res is not None), final)
        if res is None:
            continue
        cambios = dict(canal=canal, proveedor=proveedor, referencia_externa=res["referencia"],
                       codigo_retiro=res.get("codigo_retiro"), retiro_vence_en=res.get("vence_en"),
                       intentos=intentos, uso_canal_respaldo=int(respaldo))
        if final == "PROCESANDO":
            _guardar(st, des_id, estado="PROCESANDO", **cambios)
        else:
            _guardar(st, des_id, evento=_realizado, estado="COMPLETADO", **cambios)
        return
    _guardar(st, des_id, evento=_fallido, estado="FALLIDO", intentos=intentos, motivo=error or "SIN_CANAL")


def reintentar(st, des_id: str) -> bool:
    """Reintento manual de un FALLIDO. False si ya no está FALLIDO."""
    if not _guardar(st, des_id, si_estado="FALLIDO", estado="PENDIENTE"):
        return False
    ejecutar(st, des_id)
    return True


def retirar(st, des_id: str, corresponsal_id: str) -> bool:
    return _guardar(st, des_id, si_estado="COMPLETADO", estado="RETIRADO", corresponsal_id=corresponsal_id,
                    retirado_en=ahora_iso())


def estado_canales(st) -> dict:
    """Evidencia por canal (intentos, éxitos, fallos) y consumo del día por proveedor frente a su límite."""
    hoy = ahora_iso()[:10]
    canales = {c: {"intentos": 0, "exitos": 0, "fallos": 0, "procesando": 0} for c in dominio.CANALES}
    clave = {"EXITO": "exitos", "FALLO": "fallos", "PROCESANDO": "procesando"}
    with st.lock:
        por_canal = st.db.execute("SELECT canal, resultado, COUNT(*) FROM intentos GROUP BY canal, resultado").fetchall()
        usados = st.db.execute("SELECT DISTINCT proveedor FROM intentos WHERE substr(en, 1, 10)=?", (hoy,)).fetchall()
    for canal, resultado, n in por_canal:
        canales[canal][clave[resultado]] += n
        canales[canal]["intentos"] += n
    proveedores = []
    for p in sorted({r[0] for r in usados} | set(st.config.limites_diarios)):
        consumo, limite = consumo_hoy(st, p), st.config.limites_diarios.get(p)
        proveedores.append({"proveedor": p, "consumo_hoy_usd": consumo, "limite_diario_usd": limite,
                            "disponible_usd": None if limite is None else round(max(limite - consumo, 0), 2)})
    return {"fecha": hoy, "canales": canales, "proveedores": proveedores}


# ---------- riel bancario asíncrono (A1) ----------
def resolver_banco(st, d, estado_riel: str | None) -> bool:
    """Aplica el estado final del banco a un desembolso PROCESANDO. True si cambió algo."""
    if estado_riel in ("COMPLETADA", "COMPLETADO"):
        if _guardar(st, d["desembolso_id"], evento=_realizado, si_estado="PROCESANDO", estado="COMPLETADO"):
            _cerrar_intento(st, d["desembolso_id"], "EXITO")
            return True
    elif estado_riel in ("FALLIDA", "FALLIDO", "RECHAZADA"):
        if _guardar(st, d["desembolso_id"], si_estado="PROCESANDO", estado="PENDIENTE", motivo=f"BANCO_{estado_riel}"):
            _cerrar_intento(st, d["desembolso_id"], "FALLO")
            ejecutar(st, d["desembolso_id"], desde=1)  # sigue con los respaldos del banco
            return True
    return False


def conciliar(st, ahora=None) -> dict:
    """Consulta al banco los PROCESANDO que llevan más de conciliar_tras_s sin callback."""
    ahora = ahora or ahora_dt()
    with st.lock:
        filas = st.db.execute("SELECT * FROM desembolsos WHERE estado='PROCESANDO'").fetchall()
    revisados = resueltos = 0
    for d in filas:
        if not dominio.necesita_conciliacion(d["actualizado_en"], ahora, st.config.conciliar_tras_s):
            continue
        revisados += 1
        try:
            estado = st.rieles.consultar_banco(d["referencia_externa"]).get("estado")
        except ErrorRiel as e:
            log.warning("conciliación de %s: %s", d["desembolso_id"], e)
            continue
        resueltos += resolver_banco(st, d, estado)
    return {"revisados": revisados, "resueltos": resueltos}


# ---------- límites y estadística por canal (A2) ----------
def consumo_hoy(st, proveedor: str) -> float:
    with st.lock:
        r = st.db.execute("""SELECT COALESCE(SUM(monto_usd), 0) FROM intentos WHERE proveedor=?
                             AND resultado IN ('EXITO', 'PROCESANDO') AND substr(en, 1, 10)=?""",
                          (proveedor, ahora_iso()[:10])).fetchone()
    return round(float(r[0]), 2)


def _registrar_intentos(st, des_id, canal, proveedor, monto, fallos: int, final: str | None):
    ahora = ahora_iso()
    filas = [(des_id, canal, proveedor, monto, "FALLO", ahora)] * fallos
    if final:
        filas.append((des_id, canal, proveedor, monto, final, ahora))
    with st.lock, st.db:
        st.db.executemany("INSERT INTO intentos (desembolso_id, canal, proveedor, monto_usd, resultado, en) "
                          "VALUES (?,?,?,?,?,?)", filas)


def _cerrar_intento(st, des_id, resultado):
    with st.lock, st.db:
        st.db.execute("UPDATE intentos SET resultado=? WHERE desembolso_id=? AND resultado='PROCESANDO'",
                      (resultado, des_id))


# ---------- cambio de estado + outbox en la misma transacción (A3) ----------
def _guardar(st, des_id, evento=None, si_estado=None, **cambios) -> bool:
    """UPDATE del desembolso y, en la MISMA transacción, el evento en el outbox.
    Con si_estado solo actualiza si el estado actual coincide (evita carreras). Devuelve si actualizó."""
    cambios["actualizado_en"] = ahora_iso()
    sql = f"UPDATE desembolsos SET {', '.join(f'{k}=?' for k in cambios)} WHERE desembolso_id=?"
    params = [*cambios.values(), des_id]
    if si_estado:
        sql, params = sql + " AND estado=?", params + [si_estado]
    with st.lock, st.db:
        if st.db.execute(sql, params).rowcount == 0:
            return False
        if evento:
            d = st.db.execute("SELECT * FROM desembolsos WHERE desembolso_id=?", (des_id,)).fetchone()
            ev = nuevo_evento(_TIPO[evento], "desembolsos", evento(d), d["correlacion_id"],
                              agregado_id=d["solicitud_id"], region=st.config.region)
            validar_evento(ev)
            st.db.execute("INSERT INTO outbox (evento_id, sobre, creado_en) VALUES (?,?,?)",
                          (ev["evento_id"], json.dumps(ev), cambios["actualizado_en"]))
    if evento and st.config.publicar_inmediato:
        publicar_pendientes(st)
    return True


def _realizado(d) -> dict:
    return {"desembolso_id": d["desembolso_id"], "credito_id": d["credito_id"], "solicitud_id": d["solicitud_id"],
            "canal": d["canal"], "proveedor": d["proveedor"], "monto_usd": round(d["monto_usd"], 2),
            "referencia_externa": d["referencia_externa"], "codigo_retiro": d["codigo_retiro"],
            "intentos": d["intentos"], "uso_canal_respaldo": bool(d["uso_canal_respaldo"]),
            "realizado_en": d["actualizado_en"]}


def _fallido(d) -> dict:
    return {"desembolso_id": d["desembolso_id"], "credito_id": d["credito_id"], "solicitud_id": d["solicitud_id"],
            "canal": d["canal_solicitado"], "monto_usd": round(d["monto_usd"], 2), "motivo": d["motivo"],
            "intentos": max(1, d["intentos"]),  # contrato: mínimo 1 (0 solo si todos los canales superaban su límite)
            "fallido_en": d["actualizado_en"]}


_TIPO = {_realizado: "DesembolsoRealizado", _fallido: "DesembolsoFallido"}


def publicar_pendientes(st) -> int:
    """Publica el outbox en orden; se detiene en el primer fallo (el resto queda pendiente)."""
    with st.lock_pub:
        with st.lock:
            filas = st.db.execute("SELECT id, sobre FROM outbox WHERE publicado=0 ORDER BY id").fetchall()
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


def pendientes_outbox(st) -> int:
    with st.lock:
        return st.db.execute("SELECT COUNT(*) FROM outbox WHERE publicado=0").fetchone()[0]


def bucle_fondo(st, parar: threading.Event) -> None:
    """Publica el outbox y concilia el banco cada intervalo_fondo_s."""
    while not parar.wait(st.config.intervalo_fondo_s):
        try:
            publicar_pendientes(st)
            conciliar(st)
        except Exception:
            log.exception("bucle de fondo")
