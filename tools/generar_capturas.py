#!/usr/bin/env python
"""Genera capturas SVG de evidencia del paquete P5 a partir del sistema REAL en ejecución.

Con `python tools/run_all.py` levantado:
  python tools/generar_capturas.py
  python tools/generar_capturas.py --solicitud SOL-0a1b2c3d4e5f --url http://localhost:8008

Salida: docs/entregable/capturas/E-4.*.svg (y E-5.1 si existe load_test.json).
No inventa datos: copia exactamente lo que responden los endpoints.
"""
import argparse
import json
import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "libs" / "neolend_common"))

import httpx  # noqa: E402


def svg(titulo: str, lineas: list[str], ancho: int = 1500) -> str:
    lineas = [l.rstrip() for l in lineas]
    alto = 110 + 24 * max(len(lineas), 1)
    cuerpo = []
    y = 82
    for linea in lineas:
        cuerpo.append(f'<text x="28" y="{y}" class="t">{escape(linea[:180])}</text>')
        y += 24
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{ancho}" height="{alto}" viewBox="0 0 {ancho} {alto}">
  <rect width="100%" height="100%" fill="#ffffff"/>
  <rect width="100%" height="58" fill="#0b3d91"/>
  <text x="28" y="37" class="h">{escape(titulo)}</text>
  <style>
    .h {{ fill:#ffffff; font:700 19px 'Segoe UI',Arial,sans-serif; }}
    .t {{ fill:#17233c; font:13px 'Cascadia Mono',Consolas,monospace; }}
  </style>
  {''.join(cuerpo)}
  <text x="{ancho-370}" y="{alto-18}" class="t">NeoLend · evidencia generada {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%SZ')}</text>
</svg>'''


def guardar(nombre: str, contenido: str, carpeta: Path) -> Path:
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / nombre
    ruta.write_text(contenido, encoding="utf-8")
    print(f"[OK] {ruta}")
    return ruta


def db_por_defecto() -> Path:
    if os.environ.get("DB_PATH"):
        return Path(os.environ["DB_PATH"])
    region = os.environ.get("REGION", "region-a")
    for p in (RAIZ / "services/auditoria/data" / region / "auditoria.db",
              RAIZ / "services/auditoria/data/auditoria.db"):
        if p.exists():
            return p
    return RAIZ / "services/auditoria/data/region-a/auditoria.db"


def ultima_solicitud(db: Path) -> str | None:
    if not db.exists():
        return None
    con = sqlite3.connect(db)
    try:
        fila = con.execute("SELECT correlacion_id FROM registros ORDER BY secuencia DESC LIMIT 1").fetchone()
        return fila[0] if fila else None
    finally:
        con.close()


def main() -> int:
    ap = argparse.ArgumentParser(description="Genera capturas SVG de evidencia P5")
    ap.add_argument("--url", default=os.environ.get("AUDITORIA_URL", "http://localhost:8008"))
    ap.add_argument("--db", default=str(db_por_defecto()))
    ap.add_argument("--solicitud", default="")
    ap.add_argument("--salida", default=str(RAIZ / "docs" / "entregable" / "capturas"))
    args = ap.parse_args()
    carpeta = Path(args.salida)
    base = args.url.rstrip("/")
    sid = args.solicitud or ultima_solicitud(Path(args.db))

    try:
        httpx.get(f"{base}/salud", timeout=3).raise_for_status()
    except httpx.HTTPError:
        print(f"[XX] El servicio de auditoría no responde en {base}. Levanta: python tools/run_all.py --solo bus,simulador,auditoria")
        return 2
    if not sid:
        print("[XX] No hay solicitudes en la base. Haz una solicitud o pasa --solicitud.")
        return 2

    # E-4.1 Traza completa
    t = httpx.get(f"{base}/v1/trazas/{sid}", timeout=15).json()
    d = t["dictamen"]
    lineas = [
        f"Solicitud: {sid}   cadena_valida={t['cadena_valida']}   registros={len(t['registros'])}",
        f"Dictamen: {d['decision_final']}   tipo={d['tipo_decision']}   analista={d['analista_id']}",
        f"Puntaje: {d['puntaje']} banda {d['banda']}   PD={d['probabilidad_incumplimiento']}   modelo={d['modelo_version']}",
        f"Firma scoring válida: {d['firma_scoring_valida']}   firma paquete clave={t['firma_paquete']['clave_id']}",
        "",
        "Línea de tiempo:",
    ]
    for r in t["registros"]:
        lineas.append(f"  #{r['secuencia']:02d} {r['tipo']:<28} firma={r['firma_valida']}  origen={r['verificacion_origen']}  hash={r['hash_registro'][:20]}...")
    lineas += ["", "Variables de entrada y pesos del modelo:"]
    for k in sorted(d["variables_entrada"]):
        lineas.append(f"  {k:<28} valor={d['variables_entrada'][k]:<12} peso={d['pesos_modelo'].get(k)}")
    lineas += ["", "Explicación SHAP (contribución al riesgo):"]
    for x in d["explicacion_shap"]:
        lineas.append(f"  {x['variable']:<28} {x['contribucion']:>8}  {x['efecto']}")
    guardar("E-4.1_traza_completa.svg", svg("E-4.1 · Traza completa de una solicitud (variables, pesos, SHAP, decisión y firmas)", lineas), carpeta)

    # E-4.2 Cadena válida
    v = httpx.get(f"{base}/v1/verificacion/cadena", timeout=15).json()
    lineas = [f"GET /v1/verificacion/cadena", f"valida = {v['valida']}", f"registros = {v['registros']}",
              f"primer_error = {v['primer_error']}", "",
              "✔ Todos los hashes de la cadena y todas las firmas Ed25519 fueron recalculados."]
    guardar("E-4.2_cadena_valida.svg", svg("E-4.2 · Verificación de la cadena completa de auditoría", lineas), carpeta)

    # E-4.3 Manipulación detectada (se ejecuta el demo real; restaura al finalizar)
    demo = subprocess.run([sys.executable, str(RAIZ / "tools" / "demo_manipulacion.py"),
                           "--url", base, "--db", args.db], capture_output=True, text=True)
    salida = (demo.stdout + demo.stderr).replace("á", "a").replace("é", "e").replace("í", "i").replace("ó", "o").replace("ú", "u")
    guardar("E-4.3_manipulacion_detectada.svg",
            svg("E-4.3 · Manipulación de un registro detectada en la secuencia exacta", salida.splitlines()), carpeta)

    # E-4.4 Reporte firmado + acuse del regulador
    periodo = datetime.now(timezone.utc).strftime("%Y-%m")
    rep = httpx.get(f"{base}/v1/reportes/superintendencia", params={"periodo": periodo}, timeout=15).json()
    acuse = httpx.post(f"{base}/v1/reportes/superintendencia/enviar", json={"periodo": periodo}, timeout=15).json()
    lineas = [f"Período: {rep['periodo']}   decisiones={rep['total_decisiones']}   registros={rep['total_registros']}",
              f"Totales por decisión: {rep['totales_por_decision']}",
              f"Modelos usados: {rep['modelos_usados']}",
              f"raiz_hash: {rep['raiz_hash']}",
              f"firma: clave_id={rep['firma']['clave_id']} hash={rep['firma']['hash_sha256']}",
              "",
              f"POST /v1/reportes/superintendencia/enviar -> acuse={acuse.get('acuse')}",
              f"recibido_en={acuse.get('recibido_en')}",
              "",
              "Primeras decisiones del reporte:"]
    for x in rep["decisiones"][:10]:
        lineas.append(f"  {x['solicitud_id']}  {x['decision']:<10} {x['tipo']:<10} puntaje={x['puntaje']} banda={x['banda']} modelo={x['modelo_version']}")
    guardar("E-4.4_reporte_superintendencia_firmado.svg",
            svg("E-4.4 · Reporte mensual a la Superintendencia firmado + acuse", lineas), carpeta)

    # E-4.5 Reporte de sesgo
    sesgo = httpx.get(f"{base}/v1/reportes/sesgo", params={"periodo": periodo}, timeout=15).json()
    lineas = [f"Período: {sesgo['periodo']}   n={sesgo['n']}   alerta_global={sesgo['alerta_global']}", ""]
    for atributo, v in sesgo["atributos"].items():
        lineas.append(f"{atributo}: impacto_dispar={v['impacto_dispar']}  z={v['z']}  p={v['p_valor']}  alerta={v['alerta']}")
        for grupo, t in v["tasas"].items():
            lineas.append(f"   {grupo:<16} n={t['n']:<4} aprobadas={t['aprobadas']:<4} tasa={t['tasa']}")
    guardar("E-4.5_reporte_sesgo.svg",
            svg("E-4.5 · Auditoría mensual de sesgo (regla 4/5 + prueba z)", lineas), carpeta)

    # E-5.1 Load test (si ya se ejecutó)
    ruta_load = RAIZ / "docs" / "entregable" / "load_test.json"
    if ruta_load.exists():
        lt = json.loads(ruta_load.read_text(encoding="utf-8"))
        lineas = [f"n={lt['n']} concurrencia={lt['concurrencia']} éxitos={lt['exitos']} fallos={lt['fallos']}",
                  f"p50={lt['p50_s']} s   p95={lt['p95_s']} s   media={lt['media_s']} s   máximo={lt['max_s']} s",
                  f"bajo 60 s: {lt['bajo_60_s']}/{lt['exitos']} = {lt['porcentaje_bajo_60_s']} %",
                  f"SLA 60 s: {'CUMPLE' if lt['sla_60_s'] else 'NO CUMPLE'}   fecha={lt['fecha']}"]
        guardar("E-5.1_load_test.svg", svg("E-5.1 · Load test p50/p95 y SLA de 60 segundos", lineas), carpeta)

    print("\nCapturas listas en", carpeta)
    return 0


if __name__ == "__main__":
    sys.exit(main())
