"""POST /v1/eventos/entrantes: DesembolsoRealizado (T4) y CursoCompletado (T8). Idempotente por evento_id."""
from fastapi import APIRouter, Request

from neolend_common.contratos import ContratoInvalido
from neolend_common.eventos import validar_evento
from neolend_common.tiempo import ahora_iso

from . import dominio as d
from .adaptadores import ExternoNoDisponible, SolicitudNoEncontrada
from .api import ACTIVOS, cuotas_sin_pagos, datos_cronograma, encolar, error, prestamo, tras_commit

router = APIRouter()


@router.post("/v1/eventos/entrantes")
def recibir(evento: dict, request: Request):
    st = request.app.state
    try:
        validar_evento(evento)
    except ContratoInvalido as e:
        return error(400, "EVENTO_INVALIDO", str(e))  # 4xx -> DLQ
    if evento["tipo"] not in ("DesembolsoRealizado", "CursoCompletado"):
        return {"estado": "IGNORADO"}
    with st.lock:
        con = st.db
        if con.execute("SELECT 1 FROM eventos_procesados WHERE evento_id = ?", (evento["evento_id"],)).fetchone():
            return {"estado": "DUPLICADO"}
        try:
            if evento["tipo"] == "DesembolsoRealizado":
                resultado = desembolso_realizado(st, evento)
            else:
                resultado = curso_completado(st, evento)
        except ExternoNoDisponible as e:
            return error(503, "DEPENDENCIA_NO_DISPONIBLE", str(e))  # 5xx -> el bus reintenta
        except SolicitudNoEncontrada as e:
            return error(422, "SOLICITUD_NO_ENCONTRADA", str(e))  # 4xx -> DLQ, no bloquea la cola en orden
        tras_commit(st)
        return resultado


def marcar_procesado(con, evento: dict) -> None:
    con.execute("INSERT INTO eventos_procesados VALUES (?,?)", (evento["evento_id"], ahora_iso()))


def desembolso_realizado(st, evento: dict) -> dict:
    con, x = st.db, evento["datos"]
    if prestamo(con, x["credito_id"]):
        with con:
            marcar_procesado(con, evento)
        return {"estado": "IGNORADO", "motivo": "el préstamo ya tiene cronograma"}
    s = st.externos.datos_solicitud(x["solicitud_id"])
    fecha = d.a_fecha(x["realizado_en"])
    cuotas = d.cronograma(x["monto_usd"], s["tasa_mensual"], s["plazo_meses"], fecha)
    with con:
        marcar_procesado(con, evento)
        con.execute("""INSERT INTO prestamos (credito_id, solicitud_id, documento_numero, monto_usd, tasa_mensual, plazo_meses,
                       fecha_desembolso, estado, banda, estrategia, creado_en) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (x["credito_id"], x["solicitud_id"], s["documento_numero"], x["monto_usd"], s["tasa_mensual"], s["plazo_meses"],
                     fecha.isoformat(), "ACTIVO", s.get("banda"), d.estrategia_de(x["credito_id"]), ahora_iso()))
        con.executemany("INSERT INTO cuotas (credito_id, numero, vence_en, capital, interes, cuota, saldo_despues) VALUES (?,?,?,?,?,?,?)",
                        [(x["credito_id"], c["numero"], c["vence_en"], c["capital"], c["interes"], c["cuota"], c["saldo_despues"]) for c in cuotas])
        p = prestamo(con, x["credito_id"])
        encolar(con, st.config, "CronogramaGenerado",
                datos_cronograma(p, x["monto_usd"], s["tasa_mensual"], s["plazo_meses"], "DESEMBOLSO", cuotas),
                x["solicitud_id"], x["credito_id"])
    return {"estado": "PROCESADO", "credito_id": x["credito_id"], "cuotas": len(cuotas)}


def curso_completado(st, evento: dict) -> dict:
    con, x = st.db, evento["datos"]
    aplicadas = []
    with con:
        marcar_procesado(con, evento)
        for p in con.execute(f"SELECT * FROM prestamos WHERE documento_numero = ? AND estado IN {ACTIVOS}", (x["documento_numero"],)).fetchall():
            previas = con.execute("SELECT curso_id FROM bonificaciones WHERE credito_id = ?", (p["credito_id"],)).fetchall()
            if x["curso_id"] in {b["curso_id"] for b in previas}:
                continue
            tasa = d.tasa_bonificada(p["tasa_mensual"], len(previas))
            afectadas = cuotas_sin_pagos(con, p["credito_id"])
            if tasa >= p["tasa_mensual"] or not afectadas:
                continue
            saldo = round(sum(c["capital"] for c in afectadas), 2)
            nuevas = d.cronograma(saldo, tasa, len(afectadas), d.a_fecha(afectadas[0]["vence_en"]), afectadas[0]["numero"])
            for vieja, nueva in zip(afectadas, nuevas):
                nueva["vence_en"] = vieja["vence_en"]  # mismas fechas, solo cambia el monto
                con.execute("UPDATE cuotas SET capital = ?, interes = ?, cuota = ?, saldo_despues = ? WHERE credito_id = ? AND numero = ?",
                            (nueva["capital"], nueva["interes"], nueva["cuota"], nueva["saldo_despues"], p["credito_id"], nueva["numero"]))
            con.execute("UPDATE prestamos SET tasa_mensual = ? WHERE credito_id = ?", (tasa, p["credito_id"]))
            con.execute("INSERT INTO bonificaciones VALUES (?,?,?,?,?)", (p["credito_id"], x["curso_id"], p["tasa_mensual"], tasa, ahora_iso()))
            encolar(con, st.config, "BonificacionTasaAplicada",
                    {"credito_id": p["credito_id"], "documento_numero": p["documento_numero"], "tasa_anterior": p["tasa_mensual"],
                     "tasa_nueva": tasa, "curso_id": x["curso_id"], "aplicada_en": ahora_iso()}, p["solicitud_id"], p["credito_id"])
            encolar(con, st.config, "CronogramaGenerado",
                    datos_cronograma(p, saldo, tasa, len(nuevas), "BONIFICACION_TASA", nuevas), p["solicitud_id"], p["credito_id"])
            aplicadas.append({"credito_id": p["credito_id"], "tasa_anterior": p["tasa_mensual"], "tasa_nueva": tasa})
    return {"estado": "PROCESADO", "bonificaciones": aplicadas}
