"""Contrato: todo evento que publica cobranza pasa validar_evento y cubre el catálogo de contracts/README.md."""
import uuid

from neolend_common.eventos import ejemplo, validar_evento

from ayudas import crear_prestamo, evaluar, pagar

PUBLICA = {"CronogramaGenerado", "PagoRegistrado", "CuotaVencida", "RecordatorioEnviado", "AcuerdoPagoCreado",
           "CreditoReestructurado", "ReporteBuroGenerado", "BonificacionTasaAplicada"}


def test_todos_los_eventos_publicados_son_validos(cliente, bus):
    a = crear_prestamo(cliente)
    b = crear_prestamo(cliente)
    pagar(cliente, a, 53.56)
    evaluar(cliente, "2027-01-17")
    cliente.post("/v1/acuerdos-pago", json={"credito_id": b, "numero_cuotas": 2, "primera_fecha": "2027-01-20", "fecha_corte": "2027-01-17"})
    cliente.post("/v1/reestructuraciones", json={"credito_id": a, "plazo_nuevo": 8, "motivo": "PERDIDA_DE_INGRESOS"})
    curso = ejemplo("CursoCompletado")
    curso["evento_id"] = str(uuid.uuid4())
    curso["datos"]["documento_numero"] = "10000001"
    cliente.post("/v1/eventos/entrantes", json=curso)
    cliente.post("/v1/reportes/buro", json={"periodo": "2026-12"})
    tipos = set()
    for ev in bus.eventos:
        validar_evento(ev)
        assert ev["fuente"] == "cobranza" and ev["region"] == "region-a"
        assert ev["correlacion_id"].startswith(("SOL-", "REP-"))
        tipos.add(ev["tipo"])
    assert tipos == PUBLICA


def test_outbox_guarda_sobres_validos(cliente):
    import json
    crear_prestamo(cliente)
    filas = cliente.app.state.db.execute("SELECT sobre, publicado FROM outbox").fetchall()
    assert len(filas) == 1 and filas[0]["publicado"] == 1
    validar_evento(json.loads(filas[0]["sobre"]))


def test_salud_contrato(cliente):
    assert cliente.get("/salud").json() == {"servicio": "cobranza", "estado": "ok", "region": "region-a"}
