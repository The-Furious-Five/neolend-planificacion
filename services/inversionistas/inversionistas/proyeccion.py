"""Modelo de lectura (CQRS): aplica los eventos a SQLite y lo lee como cartera para dominio.py."""
import json
from datetime import date

from neolend_common.contratos import cargar_json
from neolend_common.tiempo import ahora_iso

from . import dominio


def fondos() -> list[dict]:
    return cargar_json("datos-prueba/fondos.json")["fondos"]


def cargar_cartera(con, fondo_id: str | None = None) -> list[dict]:
    filtro, args = ("WHERE fondo_id = ?", (fondo_id,)) if fondo_id else ("", ())
    creditos = {}
    for f in con.execute(f"SELECT * FROM creditos {filtro} ORDER BY rowid", args):
        creditos[f["credito_id"]] = {**dict(f), "segmento": json.loads(f["segmento"]), "cuotas": []}
    for q in con.execute("SELECT * FROM cuotas ORDER BY vence_en, id"):
        if q["credito_id"] in creditos:
            creditos[q["credito_id"]]["cuotas"].append(dict(q))
    return list(creditos.values())


def procesar(con, evento: dict) -> str:
    """PROCESADO | DUPLICADO | EN_ESPERA. Marca, proyección e historia van en UNA transacción (quien llama tiene el lock)."""
    with con:
        nuevo = con.execute("INSERT OR IGNORE INTO eventos_procesados VALUES (?, ?)", (evento["evento_id"], ahora_iso())).rowcount
        if not nuevo:
            return "DUPLICADO"
        credito_id = evento["datos"]["credito_id"]
        if evento["tipo"] == "CreditoAprobado":
            _credito_aprobado(con, evento["datos"])
            for f in con.execute("SELECT sobre FROM eventos_en_espera WHERE credito_id = ? ORDER BY id", (credito_id,)).fetchall():
                _aplicar(con, json.loads(f["sobre"]))
            con.execute("DELETE FROM eventos_en_espera WHERE credito_id = ?", (credito_id,))
        elif not con.execute("SELECT 1 FROM creditos WHERE credito_id = ?", (credito_id,)).fetchone():
            # Un 5xx bloquearía la cola ordenada del bus, incluido el CreditoAprobado que falta
            con.execute("INSERT INTO eventos_en_espera (credito_id, sobre) VALUES (?, ?)", (credito_id, json.dumps(evento)))
            return "EN_ESPERA"
        else:
            _aplicar(con, evento)
        cartera = cargar_cartera(con)
        con.execute("INSERT INTO historia_metricas (en, cartera_vigente_usd, par30) VALUES (?, ?, ?)",
                    (ahora_iso(), round(sum(map(dominio.capital_pendiente, cartera)), 2), dominio.par30(cartera)))
    return "PROCESADO"


def _credito_aprobado(con, d: dict) -> None:
    if con.execute("SELECT 1 FROM creditos WHERE credito_id = ?", (d["credito_id"],)).fetchone():
        return
    doc = d["solicitante"]["documento_numero"]
    fondo_id = dominio.asignar_fondo(fondos(), cargar_cartera(con), d["banda"], doc, d["monto_usd"])
    con.execute("INSERT INTO creditos VALUES (?,?,?,?,?,?,?,?,?,?,'APROBADO',?,NULL)",
                (d["credito_id"], doc, json.dumps(d["solicitante"]["segmento"]), d["canal_desembolso"]["tipo"], d["banda"],
                 d["puntaje"], d["probabilidad_incumplimiento"], d["monto_usd"], d["tasa_mensual"], d["plazo_meses"], fondo_id))


def _aplicar(con, evento: dict) -> None:
    d = evento["datos"]
    _MANEJADORES[evento["tipo"]](con, d["credito_id"], d)


def _estado(con, credito_id: str, nuevo: str, *desde: str) -> bool:
    marcas = ",".join("?" * len(desde))
    return con.execute(f"UPDATE creditos SET estado = ? WHERE credito_id = ? AND estado IN ({marcas})",
                       (nuevo, credito_id, *desde)).rowcount > 0


def _insertar_cuota(con, credito_id: str, q: dict, dias_mora: int = 0) -> None:
    con.execute("INSERT INTO cuotas (credito_id, numero, vence_en, cuota, capital, interes, dias_mora) VALUES (?,?,?,?,?,?,?)",
                (credito_id, q["numero"], q["vence_en"], q["cuota"], q["capital"], q["interes"], dias_mora))


def _desembolso_realizado(con, cid, d) -> None:
    if not _estado(con, cid, "VIGENTE", "APROBADO", "NO_DESEMBOLSADO"):
        return
    # El canal real puede ser el de respaldo
    con.execute("UPDATE creditos SET desembolsado_en = ?, canal = ? WHERE credito_id = ?", (d["realizado_en"], d["canal"], cid))
    if not con.execute("SELECT 1 FROM cuotas WHERE credito_id = ?", (cid,)).fetchone():
        c = con.execute("SELECT monto, tasa, plazo FROM creditos WHERE credito_id = ?", (cid,)).fetchone()
        for q in dominio.cronograma_provisional(c["monto"], c["tasa"], c["plazo"], date.fromisoformat(d["realizado_en"][:10])):
            _insertar_cuota(con, cid, q)


def _desembolso_fallido(con, cid, d) -> None:
    _estado(con, cid, "NO_DESEMBOLSADO", "APROBADO")


def _cronograma(con, cid, d) -> None:
    previas = con.execute("SELECT numero, vence_en, pagada, dias_mora FROM cuotas WHERE credito_id = ?", (cid,)).fetchall()
    pagadas = {(q["numero"], q["vence_en"]) for q in previas if q["pagada"]}
    # CuotaVencida llega una sola vez por tramo: un cambio de tasa no debe borrar la mora; una reestructuración sí
    mora = {} if d["motivo"] == "REESTRUCTURACION" else {
        (q["numero"], q["vence_en"]): q["dias_mora"] for q in previas if not q["pagada"]}
    con.execute("DELETE FROM cuotas WHERE credito_id = ? AND pagada = 0", (cid,))
    for q in d["cuotas"]:
        clave = (q["numero"], q["vence_en"])
        if clave not in pagadas:
            _insertar_cuota(con, cid, q, mora.get(clave, 0))
    con.execute("UPDATE creditos SET tasa = ? WHERE credito_id = ?", (d["tasa_mensual"], cid))
    _sincronizar_par30(con, cid, d["generado_en"][:10])


def _pago(con, cid, d) -> None:
    con.execute("INSERT OR IGNORE INTO pagos VALUES (?, ?, ?, ?)", (d["pago_id"], cid, d["monto_usd"], d["registrado_en"]))
    if d["credito_cancelado"]:
        con.execute("UPDATE cuotas SET pagada = 1 WHERE credito_id = ?", (cid,))
        con.execute("UPDATE creditos SET estado = 'CANCELADO' WHERE credito_id = ?", (cid,))
    else:
        con.executemany("UPDATE cuotas SET pagada = 1 WHERE credito_id = ? AND numero = ? AND pagada = 0",
                        [(cid, n) for n in d["cuotas_cubiertas"]])
        if not con.execute("SELECT 1 FROM cuotas WHERE credito_id = ? AND pagada = 0 AND dias_mora > 0", (cid,)).fetchone():
            _estado(con, cid, "VIGENTE", "EN_MORA", "EN_ACUERDO")
    _sincronizar_par30(con, cid, d["registrado_en"][:10])


def _cuota_vencida(con, cid, d) -> None:
    n = con.execute("UPDATE cuotas SET dias_mora = MAX(dias_mora, ?) WHERE credito_id = ? AND numero = ? AND pagada = 0",
                    (d["dias_mora"], cid, d["cuota_numero"])).rowcount
    if n:
        _estado(con, cid, "EN_MORA", *dominio.ACTIVOS)
        _sincronizar_par30(con, cid, d["fecha_corte"])


def _reestructurado(con, cid, d) -> None:
    _estado(con, cid, "REESTRUCTURADO", *dominio.ACTIVOS)  # las cuotas cambian con el CronogramaGenerado asociado


def _acuerdo(con, cid, d) -> None:
    _estado(con, cid, "EN_ACUERDO", *dominio.ACTIVOS)


_MANEJADORES = {"DesembolsoRealizado": _desembolso_realizado, "DesembolsoFallido": _desembolso_fallido,
                "CronogramaGenerado": _cronograma, "PagoRegistrado": _pago, "CuotaVencida": _cuota_vencida,
                "CreditoReestructurado": _reestructurado, "AcuerdoPagoCreado": _acuerdo}
TIPOS = {"CreditoAprobado", *_MANEJADORES}


def _sincronizar_par30(con, cid: str, fecha: str) -> None:
    """Abre o cierra el periodo PAR30 del crédito según sus cuotas pendientes."""
    f = con.execute("SELECT MAX(dias_mora) mora, SUM(capital) capital FROM cuotas WHERE credito_id = ? AND pagada = 0", (cid,)).fetchone()
    abierto = con.execute("SELECT id, desde FROM periodos_par30 WHERE credito_id = ? AND hasta IS NULL", (cid,)).fetchone()
    en_par30 = (f["mora"] or 0) > 30
    if en_par30 and not abierto:
        con.execute("INSERT INTO periodos_par30 (credito_id, desde, capital) VALUES (?, ?, ?)", (cid, fecha, f["capital"]))
    elif abierto and not en_par30:
        # En la demo la mora se detecta con una fecha futura y el pago lleva la hora real
        con.execute("UPDATE periodos_par30 SET hasta = ? WHERE id = ?", (max(fecha, abierto["desde"]), abierto["id"]))
