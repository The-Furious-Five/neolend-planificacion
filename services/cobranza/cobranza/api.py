"""Routers HTTP de cobranza + operaciones que cambian estado (siempre con outbox en la misma transacción)."""
import calendar
import hashlib
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from neolend_common.cripto import sha256_hex
from neolend_common.eventos import nuevo_evento, validar_evento
from neolend_common.ids import nuevo_id
from neolend_common.tiempo import ahora_dt, ahora_iso

from . import dominio as d

router = APIRouter()
ACTIVOS = ("ACTIVO", "EN_MORA", "EN_ACUERDO")
PATRON_CREDITO = r"^CRE-[0-9a-f]{12}$"


def error(status: int, codigo: str, mensaje: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"codigo": codigo, "mensaje": mensaje}})


def hoy() -> date:
    return ahora_dt().date()


# ---------- outbox (A3) ----------
def encolar(con, config, tipo: str, datos: dict, correlacion_id: str, agregado_id: str | None = None) -> dict:
    """Valida el evento y lo guarda en outbox. Debe llamarse DENTRO de la transacción del cambio de estado."""
    ev = nuevo_evento(tipo, "cobranza", datos, correlacion_id, agregado_id=agregado_id, region=config.region)
    validar_evento(ev)
    con.execute("INSERT INTO outbox (evento_id, tipo, sobre, creado_en) VALUES (?,?,?,?)",
                (ev["evento_id"], tipo, json.dumps(ev, ensure_ascii=False), ahora_iso()))
    return ev


def publicar_pendientes(state) -> dict:
    """Publica en orden lo pendiente; se detiene en el primer fallo (bus caído) para no desordenar."""
    with state.lock:
        con = state.db
        publicados = 0
        for fila in con.execute("SELECT id, sobre FROM outbox WHERE publicado = 0 ORDER BY id").fetchall():
            if state.bus.publicar(json.loads(fila["sobre"])):
                con.execute("UPDATE outbox SET publicado = 1, intentos = intentos + 1 WHERE id = ?", (fila["id"],))
                publicados += 1
            else:
                con.execute("UPDATE outbox SET intentos = intentos + 1 WHERE id = ?", (fila["id"],))
                break
        con.commit()
        pendientes = con.execute("SELECT COUNT(*) FROM outbox WHERE publicado = 0").fetchone()[0]
        return {"publicados": publicados, "pendientes": pendientes}


def tras_commit(state) -> None:
    if state.config.publicar_inmediato:
        publicar_pendientes(state)


# ---------- lectura ----------
def prestamo(con, credito_id: str):
    return con.execute("SELECT * FROM prestamos WHERE credito_id = ?", (credito_id,)).fetchone()


def pendientes(con, credito_id: str) -> list:
    return con.execute("SELECT * FROM cuotas WHERE credito_id = ? AND estado = 'PENDIENTE' ORDER BY numero", (credito_id,)).fetchall()


def pendiente(c) -> float:
    return round(c["cuota"] - c["pagado_capital"] - c["pagado_interes"], 2)


def dias(c, fecha: date) -> int:
    return (fecha - d.a_fecha(c["vence_en"])).days


def mora_pendiente(c, fecha: date) -> float:
    return max(0.0, round(d.moratorio(pendiente(c), dias(c, fecha)) - c["pagado_mora"], 2))


def saldo_capital(con, credito_id: str) -> float:
    return round(sum(c["capital"] - c["pagado_capital"] for c in pendientes(con, credito_id)), 2)


def cuota_evento(c) -> dict:
    return {k: c[k] for k in ("numero", "vence_en", "capital", "interes", "cuota", "saldo_despues")}


def datos_cronograma(p, monto: float, tasa: float, plazo: int, motivo: str, cuotas: list) -> dict:
    return {"credito_id": p["credito_id"], "solicitud_id": p["solicitud_id"], "documento_numero": p["documento_numero"],
            "monto_usd": round(monto, 2), "tasa_mensual": tasa, "plazo_meses": plazo, "motivo": motivo,
            "cuotas": [cuota_evento(c) for c in cuotas], "generado_en": ahora_iso()}


def vista_prestamo(con, p, fecha: date) -> dict:
    cuotas = []
    for c in con.execute("SELECT * FROM cuotas WHERE credito_id = ? AND estado != 'REEMPLAZADA' ORDER BY numero", (p["credito_id"],)):
        x = {**cuota_evento(c), "estado": c["estado"], "pagado_usd": round(c["pagado_capital"] + c["pagado_interes"], 2),
             "pendiente_usd": pendiente(c) if c["estado"] == "PENDIENTE" else 0.0,
             "moratorio_usd": mora_pendiente(c, fecha) if c["estado"] == "PENDIENTE" else 0.0, "pagada_en": c["pagada_en"],
             "pagada": c["estado"] == "PAGADA",
             "dias_mora": max(0, (fecha - date.fromisoformat(c["vence_en"])).days) if c["estado"] == "PENDIENTE" else 0}
        cuotas.append(x)
    pend = [c for c in cuotas if c["estado"] == "PENDIENTE"]
    acuerdos = [{**dict(a), "pagos": json.loads(a["pagos"])} for a in con.execute("SELECT * FROM acuerdos WHERE credito_id = ?", (p["credito_id"],))]
    promesas = [dict(x) for x in con.execute("SELECT promesa_id, fecha, monto_usd, estado FROM promesas WHERE credito_id = ?", (p["credito_id"],))]
    return {
        **{k: p[k] for k in ("credito_id", "solicitud_id", "documento_numero", "monto_usd", "tasa_mensual", "plazo_meses",
                             "fecha_desembolso", "estado", "banda", "estrategia", "reestructuraciones", "castigado_en")},
        "fecha_consulta": fecha.isoformat(),
        "saldo_capital_usd": saldo_capital(con, p["credito_id"]),
        "saldo_pendiente_usd": round(sum(c["pendiente_usd"] for c in pend), 2),
        "monto_vencido_usd": round(sum(c["pendiente_usd"] for c in pend if c["vence_en"] < fecha.isoformat()), 2),
        "moratorio_usd": round(sum(c["moratorio_usd"] for c in pend), 2),
        "cuotas": cuotas, "acuerdos": acuerdos, "promesas": promesas,
    }


@router.get("/v1/prestamos/{credito_id}")
def get_prestamo(credito_id: str, request: Request, fecha: date | None = None):
    st = request.app.state
    with st.lock:
        p = prestamo(st.db, credito_id)
        if not p:
            return error(404, "PRESTAMO_NO_ENCONTRADO", f"No existe el préstamo {credito_id}")
        return vista_prestamo(st.db, p, fecha or hoy())


@router.get("/v1/prestamos")
def listar_prestamos(request: Request, estado: str | None = None, documento_numero: str | None = None):
    st = request.app.state
    sql, args = "SELECT * FROM prestamos WHERE 1=1", []
    if estado:
        sql, args = sql + " AND estado = ?", args + [estado]
    if documento_numero:
        sql, args = sql + " AND documento_numero = ?", args + [documento_numero]
    with st.lock:
        return [{**dict(p), "saldo_capital_usd": saldo_capital(st.db, p["credito_id"])} for p in st.db.execute(sql + " ORDER BY creado_en", args)]


@router.get("/v1/recordatorios")
def listar_recordatorios(request: Request, credito_id: str | None = None):
    st = request.app.state
    sql, args = "SELECT * FROM recordatorios", []
    if credito_id:
        sql, args = sql + " WHERE credito_id = ?", [credito_id]
    with st.lock:
        return [dict(r) for r in st.db.execute(sql + " ORDER BY enviado_en, rowid", args)]


# ---------- T5 + A5: pagos ----------
class PagoIn(BaseModel):
    credito_id: str = Field(pattern=PATRON_CREDITO)
    monto_usd: float = Field(gt=0)
    canal_pago: Literal["BILLETERA", "BANCO", "CORRESPONSAL", "COMERCIO"]
    fecha: date | None = None


def promesa_cumplida(con, pr) -> bool:
    pagado = con.execute("SELECT COALESCE(SUM(monto_usd), 0) FROM pagos WHERE credito_id = ? AND seq > ? AND fecha <= ?",
                         (pr["credito_id"], pr["pago_seq_inicial"], pr["fecha"])).fetchone()[0]
    return pagado >= pr["monto_usd"] - 0.005


@router.post("/v1/pagos")
def registrar_pago(body: PagoIn, request: Request):
    st = request.app.state
    con = st.db
    fecha = body.fecha or hoy()
    with st.lock:
        p = prestamo(con, body.credito_id)
        if not p:
            return error(404, "PRESTAMO_NO_ENCONTRADO", f"No existe el préstamo {body.credito_id}")
        pend = pendientes(con, body.credito_id)
        if not pend:
            return error(409, "PRESTAMO_SIN_DEUDA", "El préstamo no tiene cuotas pendientes")
        deuda = round(sum(pendiente(c) + mora_pendiente(c, fecha) for c in pend), 2)
        if body.monto_usd > deuda + 0.005:
            return error(422, "MONTO_EXCEDE_DEUDA", f"El pago supera la deuda total ({deuda:.2f} USD)")
        dias_mora = max(0, max(dias(c, fecha) for c in pend))
        restante, cubiertas, tot = round(body.monto_usd, 2), [], [0.0, 0.0, 0.0]
        pago_id = nuevo_id("PAG")
        with con:
            for c in pend:
                if restante <= 0:
                    break
                mora, interes, capital = mora_pendiente(c, fecha), round(c["interes"] - c["pagado_interes"], 2), round(c["capital"] - c["pagado_capital"], 2)
                a_m, a_i, a_c, restante = d.imputar(restante, mora, interes, capital)
                tot = [tot[0] + a_m, tot[1] + a_i, tot[2] + a_c]
                cubierta = a_i >= interes and a_c >= capital
                con.execute("""UPDATE cuotas SET pagado_mora = pagado_mora + ?, pagado_interes = pagado_interes + ?,
                               pagado_capital = pagado_capital + ?, estado = ?, pagada_en = ? WHERE credito_id = ? AND numero = ?""",
                            (a_m, a_i, a_c, "PAGADA" if cubierta else "PENDIENTE", fecha.isoformat() if cubierta else None,
                             c["credito_id"], c["numero"]))
                if cubierta:
                    cubiertas.append(c["numero"])
            resto = pendientes(con, body.credito_id)
            cancelado = not resto
            estado = p["estado"]
            if cancelado:
                estado = "CANCELADO"
            elif estado == "EN_MORA" and all(dias(c, fecha) <= 0 for c in resto):
                estado = "ACTIVO"
            con.execute("UPDATE prestamos SET estado = ? WHERE credito_id = ?", (estado, body.credito_id))
            con.execute("""INSERT INTO pagos (pago_id, credito_id, monto_usd, canal_pago, fecha, a_mora, a_interes, a_capital,
                           cuotas_cubiertas, registrado_en) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                        (pago_id, body.credito_id, round(body.monto_usd, 2), body.canal_pago, fecha.isoformat(),
                         round(tot[0], 2), round(tot[1], 2), round(tot[2], 2), json.dumps(cubiertas), ahora_iso()))
            for pr in con.execute("SELECT * FROM promesas WHERE credito_id = ? AND estado = 'PENDIENTE'", (body.credito_id,)).fetchall():
                if promesa_cumplida(con, pr):
                    con.execute("UPDATE promesas SET estado = 'CUMPLIDA' WHERE promesa_id = ?", (pr["promesa_id"],))
            datos = {"pago_id": pago_id, "credito_id": body.credito_id, "monto_usd": round(body.monto_usd, 2),
                     "cuotas_cubiertas": cubiertas, "saldo_pendiente_usd": saldo_capital(con, body.credito_id),
                     "dias_mora_al_pagar": dias_mora, "canal_pago": body.canal_pago, "credito_cancelado": cancelado,
                     "registrado_en": ahora_iso()}
            encolar(con, st.config, "PagoRegistrado", datos, p["solicitud_id"], body.credito_id)
        tras_commit(st)
        return {**datos, "imputacion": {"moratorio_usd": round(tot[0], 2), "interes_usd": round(tot[1], 2), "capital_usd": round(tot[2], 2)},
                "estado_prestamo": estado}


# ---------- T6 + A4 + A6 + A7: motor de cobranza ----------
class EvaluarIn(BaseModel):
    fecha_corte: date


def enviar_recordatorio(st, p, cuota_numero: int, regla: int, canal: str, plantilla: str, dias_rel: int, msg: str, fecha_corte: date) -> str:
    estado_envio = st.externos.notificar(canal, p["documento_numero"], plantilla, msg)
    rec_id = nuevo_id("REC")
    with st.db as con:
        con.execute("""INSERT INTO recordatorios (recordatorio_id, credito_id, cuota_numero, regla, canal, plantilla, dias_relativos,
                       estado_envio, estrategia, fecha_corte, mensaje, enviado_en) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (rec_id, p["credito_id"], cuota_numero, regla, canal, plantilla, dias_rel, estado_envio, p["estrategia"],
                     fecha_corte.isoformat(), msg, ahora_iso()))
        encolar(con, st.config, "RecordatorioEnviado",
                {"recordatorio_id": rec_id, "credito_id": p["credito_id"], "canal": canal, "plantilla": plantilla,
                 "dias_relativos_vencimiento": dias_rel, "estado_envio": estado_envio, "enviado_en": ahora_iso()},
                p["solicitud_id"], p["credito_id"])
    return estado_envio


@router.post("/v1/procesos/evaluar-cartera")
def evaluar_cartera(body: EvaluarIn, request: Request):
    st = request.app.state
    con = st.db
    fecha = body.fecha_corte
    r = {"fecha_corte": fecha.isoformat(), "cuotas_vencidas": 0, "recordatorios_enviados": 0, "prestamos_en_mora": 0,
         "eventos_cuota_vencida": 0, "promesas_incumplidas": 0, "castigados": 0}
    with st.lock:
        for p in con.execute(f"SELECT * FROM prestamos WHERE estado IN {ACTIVOS} ORDER BY creado_en").fetchall():
            pend = pendientes(con, p["credito_id"])
            if not pend:
                continue
            if max(dias(c, fecha) for c in pend) >= d.DIAS_CASTIGO:  # A7
                with con:
                    con.execute("UPDATE prestamos SET estado = 'CASTIGADO', castigado_en = ? WHERE credito_id = ?",
                                (fecha.isoformat(), p["credito_id"]))
                r["castigados"] += 1
                continue
            challenger = p["estrategia"] == "CHALLENGER"  # A4
            tono = d.tono_de(p["banda"]) if challenger else None
            extra = challenger and p["banda"] in ("C", "D")
            vencidas = 0
            for c in pend:
                dc = dias(c, fecha)
                enviados = {(x["regla"], x["canal"]) for x in con.execute(
                    "SELECT regla, canal FROM recordatorios WHERE credito_id = ? AND cuota_numero = ? AND estado_envio = 'ENVIADO'",
                    (p["credito_id"], c["numero"]))}
                for regla, canal, plantilla in d.recordatorios_pendientes(dc, enviados, extra):
                    nombre = f"{plantilla}_{tono}" if tono else plantilla
                    msg = d.mensaje(plantilla, tono, pendiente(c), c["vence_en"], dc)
                    if enviar_recordatorio(st, p, c["numero"], regla, canal, nombre, dc, msg, fecha) == "ENVIADO":
                        r["recordatorios_enviados"] += 1
                tramo = d.tramo_mora(dc)
                if tramo:
                    vencidas += 1
                    with con:
                        nuevo = con.execute("INSERT OR IGNORE INTO mora_notificada VALUES (?,?,?)", (p["credito_id"], c["numero"], tramo)).rowcount
                        if nuevo:
                            encolar(con, st.config, "CuotaVencida",
                                    {"credito_id": p["credito_id"], "documento_numero": p["documento_numero"], "cuota_numero": c["numero"],
                                     "monto_vencido_usd": pendiente(c), "dias_mora": dc, "tramo_mora": tramo,
                                     "fecha_corte": fecha.isoformat(), "detectada_en": ahora_iso()},
                                    p["solicitud_id"], p["credito_id"])
                            r["eventos_cuota_vencida"] += 1
            if vencidas:
                r["cuotas_vencidas"] += vencidas
                r["prestamos_en_mora"] += 1
                if p["estado"] == "ACTIVO":
                    with con:
                        con.execute("UPDATE prestamos SET estado = 'EN_MORA' WHERE credito_id = ?", (p["credito_id"],))
        # A6: promesas vencidas
        for pr in con.execute("SELECT * FROM promesas WHERE estado = 'PENDIENTE' AND fecha < ?", (fecha.isoformat(),)).fetchall():
            if promesa_cumplida(con, pr):
                with con:
                    con.execute("UPDATE promesas SET estado = 'CUMPLIDA' WHERE promesa_id = ?", (pr["promesa_id"],))
                continue
            with con:
                con.execute("UPDATE promesas SET estado = 'INCUMPLIDA' WHERE promesa_id = ?", (pr["promesa_id"],))
            p = prestamo(con, pr["credito_id"])
            dias_rel = (fecha - d.a_fecha(pr["fecha"])).days
            msg = d.mensaje("PROMESA_INCUMPLIDA", None, pr["monto_usd"], pr["fecha"], dias_rel)
            enviar_recordatorio(st, p, 0, 0, "WHATSAPP", "PROMESA_INCUMPLIDA", dias_rel, msg, fecha)
            r["promesas_incumplidas"] += 1
            r["recordatorios_enviados"] += 1
        tras_commit(st)
    return r


# ---------- A6: promesas de pago ----------
class PromesaIn(BaseModel):
    credito_id: str = Field(pattern=PATRON_CREDITO)
    fecha: date
    monto: float = Field(gt=0)


@router.post("/v1/promesas-pago")
def crear_promesa(body: PromesaIn, request: Request):
    st = request.app.state
    con = st.db
    with st.lock:
        p = prestamo(con, body.credito_id)
        if not p:
            return error(404, "PRESTAMO_NO_ENCONTRADO", f"No existe el préstamo {body.credito_id}")
        if p["estado"] not in ACTIVOS:
            return error(409, "PRESTAMO_NO_ACTIVO", f"El préstamo está {p['estado']}")
        seq = con.execute("SELECT COALESCE(MAX(seq), 0) FROM pagos").fetchone()[0]
        promesa = {"promesa_id": nuevo_id("PRO"), "credito_id": body.credito_id, "fecha": body.fecha.isoformat(),
                   "monto_usd": round(body.monto, 2), "estado": "PENDIENTE", "creada_en": ahora_iso()}
        with con:
            con.execute("INSERT INTO promesas (promesa_id, credito_id, fecha, monto_usd, pago_seq_inicial, estado, creada_en) VALUES (?,?,?,?,?,?,?)",
                        (promesa["promesa_id"], body.credito_id, promesa["fecha"], promesa["monto_usd"], seq, "PENDIENTE", promesa["creada_en"]))
        return promesa


@router.get("/v1/promesas-pago")
def listar_promesas(request: Request, credito_id: str | None = None):
    st = request.app.state
    sql, args = "SELECT promesa_id, credito_id, fecha, monto_usd, estado, creada_en FROM promesas", []
    if credito_id:
        sql, args = sql + " WHERE credito_id = ?", [credito_id]
    with st.lock:
        return [dict(x) for x in st.db.execute(sql, args)]


# ---------- A4: resultados por estrategia ----------
@router.get("/v1/estrategias/resultados")
def resultados_estrategias(request: Request):
    """Tasa de pago = recordatorios (de cuota) cuya cuota se pagó dentro de los 5 días posteriores al envío."""
    st = request.app.state
    res = {e: {"recordatorios": 0, "pagados_5_dias": 0, "tasa_pago": 0.0} for e in ("CHAMPION", "CHALLENGER")}
    with st.lock:
        filas = st.db.execute("""SELECT r.estrategia, r.fecha_corte, c.pagada_en FROM recordatorios r
                                 JOIN cuotas c ON c.credito_id = r.credito_id AND c.numero = r.cuota_numero
                                 WHERE r.estado_envio = 'ENVIADO'""").fetchall()
    for f in filas:
        e = res[f["estrategia"]]
        e["recordatorios"] += 1
        if f["pagada_en"] and 0 <= (d.a_fecha(f["pagada_en"]) - d.a_fecha(f["fecha_corte"])).days <= 5:
            e["pagados_5_dias"] += 1
    for e in res.values():
        e["tasa_pago"] = round(e["pagados_5_dias"] / e["recordatorios"], 4) if e["recordatorios"] else 0.0
    return res


# ---------- T7: acuerdos y reestructuración ----------
class AcuerdoIn(BaseModel):
    credito_id: str = Field(pattern=PATRON_CREDITO)
    numero_cuotas: int = Field(ge=1, le=12)
    primera_fecha: date
    fecha_corte: date | None = None  # para "viajar en el tiempo"; por defecto hoy


@router.post("/v1/acuerdos-pago")
def crear_acuerdo(body: AcuerdoIn, request: Request):
    st = request.app.state
    con = st.db
    fecha = body.fecha_corte or hoy()
    with st.lock:
        p = prestamo(con, body.credito_id)
        if not p:
            return error(404, "PRESTAMO_NO_ENCONTRADO", f"No existe el préstamo {body.credito_id}")
        vencido = round(sum(pendiente(c) for c in pendientes(con, body.credito_id) if dias(c, fecha) > 0), 2)
        if p["estado"] not in ACTIVOS or vencido <= 0:
            return error(409, "SIN_MONTO_VENCIDO", f"El préstamo no tiene monto vencido al {fecha.isoformat()}")
        pagos = [{"numero": i + 1, "fecha": (body.primera_fecha + timedelta(days=30 * i)).isoformat(), "monto_usd": m}
                 for i, m in enumerate(d.dividir_monto(vencido, body.numero_cuotas))]
        datos = {"acuerdo_id": nuevo_id("ACU"), "credito_id": body.credito_id, "monto_total_usd": vencido,
                 "numero_cuotas": body.numero_cuotas, "primera_fecha": body.primera_fecha.isoformat(), "creado_en": ahora_iso()}
        with con:
            con.execute("INSERT INTO acuerdos VALUES (?,?,?,?,?,?,?)", (datos["acuerdo_id"], body.credito_id, vencido, body.numero_cuotas,
                                                                     datos["primera_fecha"], json.dumps(pagos), datos["creado_en"]))
            con.execute("UPDATE prestamos SET estado = 'EN_ACUERDO' WHERE credito_id = ?", (body.credito_id,))
            encolar(con, st.config, "AcuerdoPagoCreado", datos, p["solicitud_id"], body.credito_id)
        tras_commit(st)
        return {**datos, "pagos": pagos}


class ReestructuracionIn(BaseModel):
    credito_id: str = Field(pattern=PATRON_CREDITO)
    plazo_nuevo: int = Field(ge=1, le=60)
    tasa_nueva: float | None = Field(default=None, ge=0, le=0.1)
    motivo: str = Field(min_length=1)
    fecha: date | None = None  # base de los nuevos vencimientos (+30 días); por defecto hoy


def cuotas_sin_pagos(con, credito_id: str) -> list:
    return [c for c in pendientes(con, credito_id) if c["pagado_capital"] == 0 and c["pagado_interes"] == 0 and c["pagado_mora"] == 0]


@router.post("/v1/reestructuraciones")
def reestructurar(body: ReestructuracionIn, request: Request):
    st = request.app.state
    con = st.db
    with st.lock:
        p = prestamo(con, body.credito_id)
        if not p:
            return error(404, "PRESTAMO_NO_ENCONTRADO", f"No existe el préstamo {body.credito_id}")
        if p["reestructuraciones"] >= 1:
            return error(409, "YA_REESTRUCTURADO", "El crédito ya fue reestructurado una vez")
        afectadas = cuotas_sin_pagos(con, body.credito_id)
        if p["estado"] not in ACTIVOS or not afectadas:
            return error(409, "PRESTAMO_NO_REESTRUCTURABLE", f"El préstamo está {p['estado']} o no tiene cuotas por reestructurar")
        # ponytail: se reestructura el capital de las cuotas sin pagos parciales; una cuota a medio pagar sigue igual
        saldo = round(sum(c["capital"] for c in afectadas), 2)
        tasa = body.tasa_nueva if body.tasa_nueva is not None else p["tasa_mensual"]
        siguiente = con.execute("SELECT MAX(numero) FROM cuotas WHERE credito_id = ?", (body.credito_id,)).fetchone()[0] + 1
        nuevas = d.cronograma(saldo, tasa, body.plazo_nuevo, body.fecha or hoy(), primer_numero=siguiente)
        with con:
            con.executemany("UPDATE cuotas SET estado = 'REEMPLAZADA' WHERE credito_id = ? AND numero = ?",
                            [(body.credito_id, c["numero"]) for c in afectadas])
            con.executemany("INSERT INTO cuotas (credito_id, numero, vence_en, capital, interes, cuota, saldo_despues) VALUES (?,?,?,?,?,?,?)",
                            [(body.credito_id, c["numero"], c["vence_en"], c["capital"], c["interes"], c["cuota"], c["saldo_despues"]) for c in nuevas])
            con.execute("UPDATE prestamos SET tasa_mensual = ?, plazo_meses = ?, reestructuraciones = reestructuraciones + 1, estado = 'ACTIVO' WHERE credito_id = ?",
                        (tasa, body.plazo_nuevo, body.credito_id))
            encolar(con, st.config, "CreditoReestructurado",
                    {"credito_id": body.credito_id, "plazo_anterior": p["plazo_meses"], "plazo_nuevo": body.plazo_nuevo,
                     "tasa_anterior": p["tasa_mensual"], "tasa_nueva": tasa, "saldo_reestructurado_usd": saldo,
                     "motivo": body.motivo, "reestructurado_en": ahora_iso()}, p["solicitud_id"], body.credito_id)
            encolar(con, st.config, "CronogramaGenerado", datos_cronograma(p, saldo, tasa, body.plazo_nuevo, "REESTRUCTURACION", nuevas),
                    p["solicitud_id"], body.credito_id)
        tras_commit(st)
        return vista_prestamo(con, prestamo(con, body.credito_id), body.fecha or hoy())


# ---------- T8 + A7: reporte a buró ----------
class ReporteIn(BaseModel):
    periodo: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")


def registros_buro(con, periodo: str) -> list[dict]:
    anio, mes = map(int, periodo.split("-"))
    fin = date(anio, mes, calendar.monthrange(anio, mes)[1])
    regs = []
    for p in con.execute("SELECT * FROM prestamos WHERE fecha_desembolso <= ? ORDER BY credito_id", (fin.isoformat(),)).fetchall():
        actual, maximo = 0, 0
        for c in con.execute("SELECT * FROM cuotas WHERE credito_id = ? AND estado != 'REEMPLAZADA'", (p["credito_id"],)):
            impaga_al_cierre = c["estado"] == "PENDIENTE" or (c["pagada_en"] and c["pagada_en"] > fin.isoformat())
            atraso = dias(c, fin) if impaga_al_cierre else (d.a_fecha(c["pagada_en"]) - d.a_fecha(c["vence_en"])).days
            actual = max(actual, dias(c, fin)) if impaga_al_cierre else actual
            maximo = max(maximo, atraso)
        # ponytail: el saldo es el actual, no el histórico al cierre del período
        regs.append({"credito_id": p["credito_id"], "documento_numero": p["documento_numero"], "saldo": saldo_capital(con, p["credito_id"]),
                     "dias_mora_max": max(0, maximo), "estado": p["estado"], "dias_mora_actual": max(0, actual)})
    return regs


@router.post("/v1/reportes/buro")
def reporte_buro(body: ReporteIn, request: Request):
    st = request.app.state
    con = st.db
    with st.lock:
        internos = registros_buro(con, body.periodo)
        registros = [{k: r[k] for k in ("credito_id", "documento_numero", "saldo", "dias_mora_max", "estado")} for r in internos]
        archivo = d.archivo_buro(body.periodo, internos)
        hash_pos = hashlib.sha256(archivo.encode("ascii")).hexdigest()
        acuse = st.externos.enviar_reporte_buro(body.periodo, registros)
        datos = {"reporte_id": nuevo_id("REP"), "periodo": body.periodo, "total_creditos": len(registros),
                 "en_mora": sum(1 for r in internos if r["dias_mora_actual"] > 0), "hash_sha256": sha256_hex(registros),
                 "acuse_buro": acuse, "generado_en": ahora_iso()}
        ruta = Path(st.config.dir_datos) / "buro" / f"{datos['reporte_id']}.txt"
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_bytes(archivo.encode("ascii"))
        with con:
            con.execute("INSERT INTO reportes_buro VALUES (?,?,?,?,?,?,?,?)",
                        (datos["reporte_id"], body.periodo, json.dumps(registros), datos["hash_sha256"], archivo, hash_pos, acuse, datos["generado_en"]))
            encolar(con, st.config, "ReporteBuroGenerado", datos, datos["reporte_id"])
        tras_commit(st)
        return {**datos, "registros": registros, "hash_posicional_sha256": hash_pos}


@router.get("/v1/reportes/buro/{reporte_id}")
def get_reporte(reporte_id: str, request: Request):
    st = request.app.state
    with st.lock:
        r = st.db.execute("SELECT * FROM reportes_buro WHERE reporte_id = ?", (reporte_id,)).fetchone()
    if not r:
        return error(404, "REPORTE_NO_ENCONTRADO", f"No existe el reporte {reporte_id}")
    return {"reporte_id": r["reporte_id"], "periodo": r["periodo"], "registros": json.loads(r["registros"]),
            "hash_sha256": r["hash_sha256"], "hash_posicional_sha256": r["hash_posicional"], "acuse_buro": r["acuse_buro"],
            "generado_en": r["generado_en"]}


@router.get("/v1/reportes/buro/{reporte_id}/posicional", response_class=PlainTextResponse)
def get_reporte_posicional(reporte_id: str, request: Request):
    st = request.app.state
    with st.lock:
        r = st.db.execute("SELECT archivo_posicional, hash_posicional FROM reportes_buro WHERE reporte_id = ?", (reporte_id,)).fetchone()
    if not r:
        return error(404, "REPORTE_NO_ENCONTRADO", f"No existe el reporte {reporte_id}")
    return PlainTextResponse(r["archivo_posicional"], headers={"X-SHA256": r["hash_posicional"]})


# ---------- A3: outbox ----------
@router.post("/v1/admin/outbox/publicar")
def forzar_publicacion(request: Request):
    return publicar_pendientes(request.app.state)
