import json
import os
import subprocess
import sys
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

from neolend_common.cripto import sha256_hex, sin_firma, verificar_firma

from auditoria.dominio import verificar_prueba_inclusion
from test_integracion_libro import claves, enviar_ejemplos

RAIZ = Path(__file__).resolve().parents[3]
TOOL = RAIZ / "tools" / "verificar_traza.py"


def _periodo_actual():
    return datetime.now(timezone.utc).strftime("%Y-%m")


def test_consola_regulador_html(cliente):
    r = cliente.get("/consola-regulador")
    assert r.status_code == 200
    assert "Consola del Regulador" in r.text
    assert "/v1/trazas/" in r.text


def test_a1_anclaje_merkle_firmado_y_pruebas_de_inclusion(cliente):
    enviar_ejemplos(cliente)
    periodo = _periodo_actual()
    anclaje = cliente.get("/v1/anclajes", params={"periodo": periodo}).json()
    assert anclaje["registros"] == 5
    assert len(anclaje["raiz"]) == 64
    sin = {k: v for k, v in anclaje.items() if k != "firma"}
    assert verificar_firma(claves(cliente)[anclaje["firma"]["clave_id"]], sin, anclaje["firma"]) is True
    for r in cliente.get("/v1/trazas/SOL-0a1b2c3d4e5f").json()["registros"]:
        p = cliente.get(f"/v1/pruebas-inclusion/{r['registro_id']}", params={"periodo": periodo}).json()
        assert p["raiz"] == anclaje["raiz"]
        assert verificar_prueba_inclusion(p["hash_registro"], p["camino"], anclaje["raiz"]) is True


def test_a3_rotacion_de_claves_conserva_firmas_antiguas(cliente):
    enviar_ejemplos(cliente)
    previas = claves(cliente)
    traza_vieja = cliente.get("/v1/trazas/SOL-0a1b2c3d4e5f").json()
    firma_vieja = traza_vieja["firma_paquete"]
    assert firma_vieja["clave_id"] in previas

    r = cliente.post("/v1/admin/claves/rotar")
    assert r.status_code == 200, r.text
    nueva = r.json()["clave_id"]
    assert nueva != firma_vieja["clave_id"]

    despues = claves(cliente)
    assert len(despues) >= 2 and nueva in despues
    # La firma antigua sigue verificándose con su clave_id.
    assert verificar_firma(previas[firma_vieja["clave_id"]],
                           {k: v for k, v in traza_vieja.items() if k != "firma_paquete"},
                           firma_vieja) is True
    # La cadena completa sigue siendo válida con las claves antiguas y la nueva.
    assert cliente.get("/v1/verificacion/cadena").json()["valida"] is True
    traza_nueva = cliente.get("/v1/trazas/SOL-0a1b2c3d4e5f").json()
    assert traza_nueva["firma_paquete"]["clave_id"] == nueva
    assert verificar_firma(despues[nueva],
                           {k: v for k, v in traza_nueva.items() if k != "firma_paquete"},
                           traza_nueva["firma_paquete"]) is True


def test_a4_exportacion_worm_solo_lectura_y_manifiesto_firmado(cliente):
    enviar_ejemplos(cliente)
    periodo = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    r = cliente.post("/v1/admin/exportar-worm", json={"periodo": periodo})
    assert r.status_code == 200, r.text
    datos = r.json()
    ruta = Path(datos["archivo"])
    assert ruta.exists()
    contenido = ruta.read_bytes()
    assert sha256_hex(contenido) == datos["hash_archivo"]
    assert datos["registros"] == 5
    assert datos["solo_lectura"] is True
    assert not bool(os.stat(ruta).st_mode & 0o222)
    manifiesto = datos["manifiesto_firmado"]
    sin = {k: v for k, v in manifiesto.items() if k != "firma"}
    assert verificar_firma(claves(cliente)[manifiesto["firma"]["clave_id"]], sin, manifiesto["firma"]) is True
    assert Path(datos["manifiesto"]).exists()


def test_a2_verificador_offline_ok_y_detecta_un_byte_alterado(cliente, tmp_path, vector):
    enviar_ejemplos(cliente)
    traza = cliente.get("/v1/trazas/SOL-0a1b2c3d4e5f").json()
    pub_auditoria = claves(cliente)[traza["firma_paquete"]["clave_id"]]
    ruta = tmp_path / "traza.json"
    ruta.write_text(json.dumps(traza, ensure_ascii=False), encoding="utf-8")

    cmd = [sys.executable, str(TOOL), str(ruta), pub_auditoria, "--clave-scoring", vector["clave_publica_b64"]]
    ok = subprocess.run(cmd, capture_output=True, text=True)
    assert ok.returncode == 0, ok.stdout + ok.stderr
    assert "OK" in ok.stdout

    alterada = deepcopy(traza)
    alterada["registros"][0]["sobre"]["datos"]["monto_usd"] = 999999.0
    ruta2 = tmp_path / "traza_alterada.json"
    ruta2.write_text(json.dumps(alterada, ensure_ascii=False), encoding="utf-8")
    malo = subprocess.run([sys.executable, str(TOOL), str(ruta2), pub_auditoria,
                           "--clave-scoring", vector["clave_publica_b64"]], capture_output=True, text=True)
    assert malo.returncode == 1
    assert "FALLA" in malo.stdout


def test_a2_verificador_detecta_firma_paquete_alterada(cliente, tmp_path):
    enviar_ejemplos(cliente)
    traza = cliente.get("/v1/trazas/SOL-0a1b2c3d4e5f").json()
    pub = claves(cliente)[traza["firma_paquete"]["clave_id"]]
    alterada = deepcopy(traza)
    alterada["dictamen"]["decision_final"] = "APROBADA_PERFECTA"
    ruta = tmp_path / "traza_firma.json"
    ruta.write_text(json.dumps(alterada), encoding="utf-8")
    r = subprocess.run([sys.executable, str(TOOL), str(ruta), pub], capture_output=True, text=True)
    assert r.returncode == 1 and "FALLA" in r.stdout
