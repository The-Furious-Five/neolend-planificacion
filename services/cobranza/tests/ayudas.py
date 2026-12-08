import uuid

from neolend_common.eventos import ejemplo
from neolend_common.ids import nuevo_id

# El ejemplo de DesembolsoRealizado es del 2026-12-08: la cuota 1 vence el 2027-01-07.
VENCE_1 = "2027-01-07"


def desembolso(credito_id: str | None = None, monto: float = 300.0) -> dict:
    ev = ejemplo("DesembolsoRealizado")
    ev["evento_id"] = str(uuid.uuid4())
    ev["datos"]["credito_id"] = credito_id or nuevo_id("CRE")
    ev["datos"]["monto_usd"] = monto
    return ev


def crear_prestamo(cliente, credito_id: str | None = None, monto: float = 300.0) -> str:
    ev = desembolso(credito_id, monto)
    r = cliente.post("/v1/eventos/entrantes", json=ev)
    assert r.status_code == 200, r.text
    return ev["datos"]["credito_id"]


def evaluar(cliente, fecha: str) -> dict:
    r = cliente.post("/v1/procesos/evaluar-cartera", json={"fecha_corte": fecha})
    assert r.status_code == 200, r.text
    return r.json()


def pagar(cliente, credito_id: str, monto: float, fecha: str = "2027-01-05"):
    return cliente.post("/v1/pagos", json={"credito_id": credito_id, "monto_usd": monto, "canal_pago": "BILLETERA", "fecha": fecha})


def credito_con_estrategia(estrategia: str) -> str:
    from cobranza.dominio import estrategia_de
    while True:
        c = nuevo_id("CRE")
        if estrategia_de(c) == estrategia:
            return c
