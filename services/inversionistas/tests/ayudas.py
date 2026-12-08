import uuid
from datetime import date

from inversionistas.dominio import cronograma_provisional
from neolend_common.eventos import ejemplo
from neolend_common.ids import nuevo_id


def evento(tipo, credito_id=None, **datos):
    """Evento de ejemplo con evento_id nuevo y los datos indicados."""
    ev = ejemplo(tipo)
    ev["evento_id"] = str(uuid.uuid4())
    if credito_id:
        ev["datos"]["credito_id"] = credito_id
    ev["datos"].update(datos)
    return ev


def enviar(cliente, ev, estado="PROCESADO"):
    r = cliente.post("/v1/eventos/entrantes", json=ev)
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == estado


def aprobar(cliente, documento="10000001", **datos):
    cid = nuevo_id("CRE")
    ev = evento("CreditoAprobado", cid, **datos)
    ev["datos"]["solicitante"]["documento_numero"] = documento
    enviar(cliente, ev)
    return cid


def desembolsar(cliente, **datos):
    cid = aprobar(cliente, **datos)
    enviar(cliente, evento("DesembolsoRealizado", cid, monto_usd=datos.get("monto_usd", 300.0)))
    return cid


def credito(cid="CRE-1", banda="A", monto=300.0, mora=0, documento="1", pd=0.1, estado="VIGENTE", fondo_id="FON-01",
            desembolsado_en="2026-12-08T00:00:00.000Z"):
    """Crédito sintético para dominio.py con el cronograma francés a 2 % y 6 cuotas."""
    inicio = date.fromisoformat(desembolsado_en[:10])
    cuotas = [{**q, "pagada": 0, "dias_mora": 0} for q in cronograma_provisional(monto, 0.02, 6, inicio)]
    cuotas[0]["dias_mora"] = mora
    return {"credito_id": cid, "documento": documento, "segmento": {"genero": "F", "rango_edad": "26-35", "zona": "URBANA"},
            "canal": "BILLETERA", "banda": banda, "pd": pd, "monto": monto, "estado": estado, "fondo_id": fondo_id,
            "desembolsado_en": desembolsado_en, "cuotas": cuotas}
