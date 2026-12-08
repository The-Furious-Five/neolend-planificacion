from neolend_common.eventos import ejemplo

from conftest import credito_aprobado, desembolso_de


def test_credito_aprobado_ejemplo_desembolsa_por_billetera(cliente, bus):
    ev = ejemplo("CreditoAprobado")
    r = cliente.post("/v1/eventos/entrantes", json=ev)
    assert r.status_code == 200
    realizados = bus.de_tipo("DesembolsoRealizado")
    assert len(realizados) == 1
    d = realizados[0]["datos"]
    assert d["canal"] == "BILLETERA" and d["proveedor"] == "BILLETERA_A" and d["intentos"] == 1
    assert d["uso_canal_respaldo"] is False and d["codigo_retiro"] is None
    assert d["credito_id"] == "CRE-0a1b2c3d4e5f" and d["monto_usd"] == 300.0
    assert realizados[0]["correlacion_id"] == ev["correlacion_id"]

    det = cliente.get(f"/v1/desembolsos/{d['desembolso_id']}").json()
    assert det["estado"] == "COMPLETADO" and det["cuenta"] == "****0001"


def test_mismo_evento_dos_veces_no_desembolsa_dos_veces(cliente, bus):
    ev = ejemplo("CreditoAprobado")
    assert cliente.post("/v1/eventos/entrantes", json=ev).status_code == 200
    assert cliente.post("/v1/eventos/entrantes", json=ev).status_code == 200
    assert len(bus.de_tipo("DesembolsoRealizado")) == 1
    assert len(cliente.get("/v1/desembolsos", params={"credito_id": "CRE-0a1b2c3d4e5f"}).json()) == 1


def test_mismo_credito_con_otro_evento_id_no_desembolsa_dos_veces(cliente, bus):
    ev = credito_aprobado()
    cliente.post("/v1/eventos/entrantes", json=ev)
    ev2 = credito_aprobado()
    ev2["datos"]["credito_id"] = ev["datos"]["credito_id"]
    assert cliente.post("/v1/eventos/entrantes", json=ev2).status_code == 200
    assert len(bus.de_tipo("DesembolsoRealizado")) == 1


def test_cuenta_falla_en_billetera_usa_respaldo_corresponsal(cliente, bus):
    ev = credito_aprobado(cuenta="FALLA-1")
    cliente.post("/v1/eventos/entrantes", json=ev)
    d = bus.de_tipo("DesembolsoRealizado")[0]["datos"]
    assert d["canal"] == "CORRESPONSAL" and d["uso_canal_respaldo"] is True
    assert len(d["codigo_retiro"]) == 6 and d["intentos"] == 4  # 3 billetera + 1 corresponsal
    det = desembolso_de(cliente, ev["datos"]["credito_id"])
    assert det["estado"] == "COMPLETADO" and det["canal_solicitado"] == "BILLETERA"


def test_corresponsal_con_cuenta_falla_publica_desembolso_fallido(cliente, bus):
    ev = credito_aprobado(tipo="CORRESPONSAL", proveedor="CORRESPONSAL_RED_1", cuenta="FALLA-9")
    cliente.post("/v1/eventos/entrantes", json=ev)
    assert bus.de_tipo("DesembolsoRealizado") == []
    f = bus.de_tipo("DesembolsoFallido")[0]["datos"]
    assert f["canal"] == "CORRESPONSAL" and f["intentos"] == 3 and f["motivo"]
    assert desembolso_de(cliente, ev["datos"]["credito_id"])["estado"] == "FALLIDO"


def test_banco_falla_respaldo_billetera_luego_corresponsal(cliente, bus):
    ev = credito_aprobado(tipo="BANCO", proveedor="BANCO_UNION", cuenta="CTA-FALLA")
    cliente.post("/v1/eventos/entrantes", json=ev)
    d = bus.de_tipo("DesembolsoRealizado")[0]["datos"]
    assert d["canal"] == "CORRESPONSAL" and d["intentos"] == 7


def test_cuenta_se_guarda_cifrada(cliente, config):
    ev = credito_aprobado(cuenta="70009999")
    cliente.post("/v1/eventos/entrantes", json=ev)
    fila = cliente.app.state.db.execute("SELECT cuenta_cifrada FROM desembolsos").fetchone()
    assert fila[0].startswith("v1:") and "70009999" not in fila[0]
    with open(config.db_path, "rb") as f:
        assert b"70009999" not in f.read()


def test_evento_de_otro_tipo_se_ignora(cliente, bus):
    r = cliente.post("/v1/eventos/entrantes", json=ejemplo("CursoCompletado"))
    assert r.status_code == 200 and bus.eventos == []


def test_evento_invalido_responde_400(cliente):
    ev = ejemplo("CreditoAprobado")
    del ev["datos"]["canal_desembolso"]
    r = cliente.post("/v1/eventos/entrantes", json=ev)
    assert r.status_code == 400 and r.json()["error"]["codigo"] == "EVENTO_INVALIDO"


def test_get_inexistente_404(cliente):
    r = cliente.get("/v1/desembolsos/DES-000000000000")
    assert r.status_code == 404 and r.json()["error"]["codigo"] == "DESEMBOLSO_NO_ENCONTRADO"


def test_listar_por_estado(cliente):
    cliente.post("/v1/eventos/entrantes", json=credito_aprobado())
    cliente.post("/v1/eventos/entrantes", json=credito_aprobado(tipo="CORRESPONSAL", cuenta="FALLA"))
    assert len(cliente.get("/v1/desembolsos", params={"estado": "FALLIDO"}).json()) == 1
    assert len(cliente.get("/v1/desembolsos", params={"estado": "COMPLETADO"}).json()) == 1
