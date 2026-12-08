from desembolsos.adaptadores import RielesFake

from conftest import credito_aprobado, desembolso_de

CORRESPONSAL = dict(tipo="CORRESPONSAL", proveedor="CORRESPONSAL_RED_1")


def _elena(cliente):
    ev = credito_aprobado(cuenta="70000005", monto=250.0, **CORRESPONSAL)
    cliente.post("/v1/eventos/entrantes", json=ev)
    return desembolso_de(cliente, ev["datos"]["credito_id"])


def test_confirmar_retiro_correcto_y_repetido(cliente):
    d = _elena(cliente)
    assert d["estado"] == "COMPLETADO" and len(d["codigo_retiro"]) == 6
    cuerpo = {"codigo_retiro": d["codigo_retiro"], "corresponsal_id": "AG-001"}
    r = cliente.post("/v1/corresponsales/retiros/confirmar", json=cuerpo)
    assert r.status_code == 200
    assert r.json()["estado"] == "RETIRADO" and r.json()["corresponsal_id"] == "AG-001"
    r2 = cliente.post("/v1/corresponsales/retiros/confirmar", json=cuerpo)
    assert r2.status_code == 409 and r2.json()["error"]["codigo"] == "RETIRO_YA_REALIZADO"


def test_confirmar_codigo_equivocado_404(cliente):
    d = _elena(cliente)
    malo = "000000" if d["codigo_retiro"] != "000000" else "111111"
    r = cliente.post("/v1/corresponsales/retiros/confirmar", json={"codigo_retiro": malo, "corresponsal_id": "AG-001"})
    assert r.status_code == 404 and r.json()["error"]["codigo"] == "CODIGO_NO_ENCONTRADO"


def test_confirmar_codigo_vencido_409(cliente):
    d = _elena(cliente)
    with cliente.app.state.db:
        cliente.app.state.db.execute("UPDATE desembolsos SET retiro_vence_en='2020-01-01T00:00:00.000Z'")
    r = cliente.post("/v1/corresponsales/retiros/confirmar",
                     json={"codigo_retiro": d["codigo_retiro"], "corresponsal_id": "AG-001"})
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "CODIGO_VENCIDO"


class RielesSiempreOk(RielesFake):
    def transferir(self, canal, proveedor, cuenta, *a, **kw):
        return super().transferir(canal, proveedor, "OK", *a, **kw)


def test_reintentar_fallido_hasta_completar(cliente, bus):
    ev = credito_aprobado(cuenta="FALLA", **CORRESPONSAL)
    cliente.post("/v1/eventos/entrantes", json=ev)
    d = desembolso_de(cliente, ev["datos"]["credito_id"])
    assert d["estado"] == "FALLIDO"

    r = cliente.post(f"/v1/desembolsos/{d['desembolso_id']}/reintentar")  # sigue fallando
    assert r.status_code == 200 and r.json()["estado"] == "FALLIDO" and r.json()["intentos"] == 6

    cliente.app.state.rieles = RielesSiempreOk()  # el riel se recupera
    r = cliente.post(f"/v1/desembolsos/{d['desembolso_id']}/reintentar")
    assert r.status_code == 200 and r.json()["estado"] == "COMPLETADO"
    realizado = bus.de_tipo("DesembolsoRealizado")
    assert len(realizado) == 1 and realizado[0]["datos"]["intentos"] == 7
    assert len(bus.de_tipo("DesembolsoFallido")) == 2

    r = cliente.post(f"/v1/desembolsos/{d['desembolso_id']}/reintentar")
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "DESEMBOLSO_NO_REINTENTABLE"


def test_reintentar_inexistente_404(cliente):
    assert cliente.post("/v1/desembolsos/DES-000000000000/reintentar").status_code == 404


def test_canales_cuenta_intentos_exitos_y_fallos(cliente):
    cliente.post("/v1/eventos/entrantes", json=credito_aprobado())                  # 1 éxito billetera
    cliente.post("/v1/eventos/entrantes", json=credito_aprobado(cuenta="FALLA-1"))  # 3 fallos billetera + 1 éxito corresponsal
    c = cliente.get("/v1/canales").json()["canales"]
    assert c["BILLETERA"] == {"intentos": 4, "exitos": 1, "fallos": 3, "procesando": 0}
    assert c["CORRESPONSAL"] == {"intentos": 1, "exitos": 1, "fallos": 0, "procesando": 0}
    assert c["BANCO"]["intentos"] == 0
