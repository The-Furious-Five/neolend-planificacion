#!/usr/bin/env python3
"""PLAN C del entregable: versión web de la documentación (HTML imprimible, Ctrl+P → Guardar como PDF).
El entregable oficial es el informe LaTeX: python tools/generar_informe.py (ver docs/entregable/PLANTILLA_DOCUMENTO.md).

Uso:
    python tools/armar_documento.py              # genera docs/entregable/documento.html
    python tools/armar_documento.py --estricto   # además falla (código 1) si falta una captura
                                                 # obligatoria o quedan «COMPLETAR» en carátula/conclusiones

El HTML renderiza el markdown y los diagramas Mermaid en el navegador (marked + mermaid desde
jsDelivr, hace falta internet), arma el índice, inserta las capturas de docs/entregable/capturas/
y muestra un aviso (que no se imprime) con lo que falta.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
ENTREGABLE = RAIZ / "docs" / "entregable"
CAPTURAS = ENTREGABLE / "capturas"
SALIDA = ENTREGABLE / "documento.html"
REPO = "https://github.com/The-Furious-Five/neolend-planificacion"
SERVICIOS = ["solicitudes", "scoring", "fraude", "desembolsos", "cobranza",
             "inversionistas", "educacion", "auditoria"]
PLATAFORMA = ["bus", "simulador"]
EXTENSIONES = (".png", ".jpg", ".jpeg", ".PNG", ".JPG", ".JPEG", ".webp")

# Orden del documento (archivos relativos a la raíz o secciones generadas @...)
ORDEN = [
    "docs/plan/00_RESUMEN_KATA.md",
    "docs/arquitectura/01_C4.md",
    "docs/arquitectura/04_PIPELINE_SCORING.md",
    "docs/arquitectura/05_EVENT_SOURCING.md",
    "docs/arquitectura/06_CIRCUIT_BREAKER_BURO.md",
    "docs/arquitectura/07_DESPLIEGUE_ACTIVO_ACTIVO.md",
    "docs/arquitectura/08_SECUENCIAS.md",
    "@adr",
    "contracts/README.md",
    "docs/plan/04_ESTRATEGIA_PRUEBAS.md",
    "@evidencias",
    "@enlaces",
]

RE_FILA4 = re.compile(r"^\|\s*`(E-\d+\.\d+)\.png`\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*$")
RE_FILA3 = re.compile(r"^\|\s*`(E-\d+\.\d+)\.png`\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*$")
RE_ENLACE = re.compile(r"\]\((?!https?://|#|mailto:)([^)\s]+)\)")
RE_PENDIENTE = re.compile(r"«COMPLETAR[^»]*»")


def leer(rel: str) -> str:
    ruta = RAIZ / rel
    if not ruta.exists():
        return f"# {rel}\n\n> ⚠ No existe `{rel}`.\n"
    texto = ruta.read_text(encoding="utf-8")
    texto = re.sub(r"<!--.*?-->", "", texto, flags=re.S)  # comentarios internos fuera
    return enlaces_absolutos(texto, ruta.parent)


def enlaces_absolutos(texto: str, carpeta: Path) -> str:
    """Convierte enlaces relativos del repo en enlaces a GitHub (en el PDF no hay repo local)."""
    def cambiar(m: re.Match) -> str:
        destino = m.group(1)
        ancla = ""
        if "#" in destino:
            destino, ancla = destino.split("#", 1)
            ancla = "#" + ancla
        try:
            rel = (carpeta / destino).resolve().relative_to(RAIZ).as_posix()
        except ValueError:
            return m.group(0)
        tipo = "tree" if (RAIZ / rel).is_dir() else "blob"
        return f"]({REPO}/{tipo}/main/{rel}{ancla})"
    return RE_ENLACE.sub(cambiar, texto)


def bajar_titulos(texto: str) -> str:
    """# → ##, ## → ###, ... (para meter un archivo dentro de una sección)."""
    fuera = []
    en_codigo = False
    for linea in texto.splitlines():
        if linea.startswith("```"):
            en_codigo = not en_codigo
        if not en_codigo and re.match(r"^#{1,5} ", linea):
            linea = "#" + linea
        fuera.append(linea)
    return "\n".join(fuera)


def seccion_adr() -> str:
    carpeta = RAIZ / "docs" / "arquitectura" / "adr"
    partes = ["# Decisiones de arquitectura (ADR)\n"]
    indice = carpeta / "README.md"
    if indice.exists():
        cuerpo = indice.read_text(encoding="utf-8").split("\n", 1)[1]
        partes.append(enlaces_absolutos(cuerpo, carpeta))
    for adr in sorted(carpeta.glob("ADR-*.md")):
        partes.append(bajar_titulos(enlaces_absolutos(adr.read_text(encoding="utf-8"), carpeta)))
    return "\n\n".join(partes)


def buscar_captura(eid: str) -> Path | None:
    for ext in EXTENSIONES:
        ruta = CAPTURAS / f"{eid}{ext}"
        if ruta.exists():
            return ruta
    return None


def leer_evidencias() -> list[dict]:
    """Lee las tablas de EVIDENCIAS.md → [{id, responsable, como, que, grupo, opcional}]."""
    texto = (ENTREGABLE / "EVIDENCIAS.md").read_text(encoding="utf-8")
    grupo, filas = "", []
    for linea in texto.splitlines():
        if linea.startswith("## "):
            grupo = linea[3:].strip()
            continue
        m = RE_FILA4.match(linea)
        if m:
            filas.append({"id": m.group(1), "responsable": m.group(2), "como": m.group(3),
                          "que": m.group(4), "grupo": grupo, "opcional": False})
            continue
        m = RE_FILA3.match(linea)
        if m:
            filas.append({"id": m.group(1), "responsable": m.group(2), "como": "",
                          "que": m.group(3), "grupo": grupo, "opcional": True})
    return filas


def seccion_evidencias(filas: list[dict]) -> tuple[str, list[str]]:
    partes = ["# Evidencias de funcionamiento\n",
              "Capturas tomadas con el sistema completo levantado (`python tools/run_all.py`). "
              "Cada evidencia indica qué demuestra y quién la tomó.\n"]
    faltan, grupo = [], None
    for f in filas:
        captura = buscar_captura(f["id"])
        if f["opcional"] and not captura:
            continue
        if f["grupo"] != grupo:
            grupo = f["grupo"]
            partes.append(f"## {grupo}\n")
        partes.append(f"### {f['id']}: {f['que']}\n")
        partes.append(f"*Responsable: {f['responsable']}.*" + (f" Cómo se obtuvo: {f['como']}." if f["como"] else "") + "\n")
        if captura:
            partes.append(f"![{f['id']}]({captura.relative_to(ENTREGABLE).as_posix()})\n")
        else:
            faltan.append(f["id"])
            partes.append(f"<div class=\"falta\">FALTA LA CAPTURA {f['id']} "
                          f"(guardarla como docs/entregable/capturas/{f['id']}.png)</div>\n")
    return "\n".join(partes), faltan


def seccion_enlaces() -> str:
    filas = ["# Enlaces a los repositorios\n",
             f"Repositorio del grupo (monorepo, una carpeta desplegable por microservicio, ADR-002): <{REPO}>\n",
             "| Componente | Tipo | Código | Especificación |", "|---|---|---|---|"]
    for s in SERVICIOS:
        filas.append(f"| `{s}` | microservicio | [{REPO}/tree/main/services/{s}]({REPO}/tree/main/services/{s}) "
                     f"| [SPEC.md]({REPO}/blob/main/services/{s}/SPEC.md) |")
    for p in PLATAFORMA:
        filas.append(f"| `{p}` | plataforma | [{REPO}/tree/main/plataforma/{p}]({REPO}/tree/main/plataforma/{p}) | — |")
    filas += [f"| Contratos | JSON Schema | [{REPO}/tree/main/contracts]({REPO}/tree/main/contracts) | [README]({REPO}/blob/main/contracts/README.md) |",
              f"| Pruebas E2E | pytest | [{REPO}/tree/main/tests/e2e]({REPO}/tree/main/tests/e2e) | — |",
              f"| CI | GitHub Actions | [{REPO}/actions]({REPO}/actions) | — |"]
    return "\n".join(filas)


def datos_informe() -> dict[str, str]:
    """Lee los \\newcommand de docs/entregable/informe/datos.tex (la misma fuente que el informe LaTeX)."""
    ruta = ENTREGABLE / "informe" / "datos.tex"
    datos = {}
    if ruta.exists():
        for nombre, valor in re.findall(r"^\\newcommand\{\\(\w+)\}\{(.*)\}\s*(?:%.*)?$", ruta.read_text(encoding="utf-8"), flags=re.M):
            datos[nombre] = re.sub(r"\\completar\{([^}]*)\}", r"«COMPLETAR \1»", valor)
    return datos


def portada() -> str:
    d = datos_informe()
    asist = [d.get("nom" + n, n) for n in ("Franco", "Alvaro", "Jhon", "Nicole", "Juanjo") if d.get("asiste" + n, "1") == "1"]
    return ("# NeoLend: microcréditos con scoring alternativo y trazabilidad regulatoria\n\n"
            f"**{d.get('materia', '')}** · {d.get('evaluacion', '')}\n\nDocente: {d.get('docente', '')}\n\n"
            "**Equipo The Furious Five**\n\n" + "\n".join(f"- {a}" for a in asist) + f"\n\n{d.get('fechaentrega', '')}\n")


def pendientes() -> list[str]:
    n = len(RE_PENDIENTE.findall(portada()))
    return [f"datos.tex: {n} campo(s) «COMPLETAR» sin llenar"] if n else []


def construir() -> tuple[list[dict], list[str], list[str]]:
    secciones = [{"id": "caratula", "md": portada()},
                 {"id": "indice", "md": "# Índice\n\n<div id=\"lista-indice\"></div>"}]
    faltan: list[str] = []
    for item in ORDEN:
        if item == "@adr":
            md = seccion_adr()
        elif item == "@evidencias":
            md, faltan = seccion_evidencias(leer_evidencias())
        elif item == "@enlaces":
            md = seccion_enlaces()
        else:
            md = leer(item)
        secciones.append({"id": re.sub(r"\W+", "-", item).strip("-"), "md": md})
    return secciones, faltan, pendientes()


PLANTILLA = r"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8">
<title>NeoLend · Kata arquitectónico · The Furious Five</title>
<style>
  body { font-family: -apple-system, "Segoe UI", Roboto, Arial, sans-serif; font-size: 11pt; line-height: 1.45;
         color: #1b1b1b; max-width: 960px; margin: 0 auto; padding: 24px; }
  h1 { font-size: 20pt; border-bottom: 2px solid #1168bd; padding-bottom: 4px; margin-top: 0; }
  h2 { font-size: 15pt; margin-top: 22px; } h3 { font-size: 12.5pt; } h4 { font-size: 11.5pt; }
  section { page-break-before: always; padding-top: 8px; }
  section#caratula { page-break-before: avoid; text-align: center; padding-top: 80px; }
  section#caratula table { margin: 24px auto; text-align: left; }
  table { border-collapse: collapse; margin: 10px 0; font-size: 9.5pt; width: 100%; }
  th, td { border: 1px solid #c9c9c9; padding: 4px 6px; vertical-align: top; }
  th { background: #eef3fa; }
  code { background: #f3f3f3; padding: 0 3px; border-radius: 3px; font-size: 9.5pt; }
  pre { background: #f6f8fa; padding: 8px; overflow-x: auto; font-size: 9pt; white-space: pre-wrap; }
  pre code { background: none; }
  img { max-width: 100%; border: 1px solid #ccc; margin: 6px 0 14px; }
  .mermaid { text-align: center; margin: 10px 0; page-break-inside: avoid; }
  .mermaid svg { max-width: 100%; height: auto; }
  .error-diagrama { color: #b00020; border: 1px dashed #b00020; padding: 6px; font-size: 9pt; text-align: left; }
  .falta { color: #fff; background: #b00020; padding: 8px; font-weight: bold; margin: 6px 0 14px; }
  #aviso { position: sticky; top: 0; z-index: 9; background: #fff8e1; border: 1px solid #f0b400; padding: 8px 12px;
           margin-bottom: 16px; font-size: 10pt; }
  #aviso.ok { background: #e8f5e9; border-color: #2e7d32; }
  #lista-indice ol { padding-left: 18px; } #lista-indice a { color: #1b1b1b; text-decoration: none; }
  @media print { #aviso { display: none; } body { max-width: none; padding: 0; } a { color: #1b1b1b; } }
  @page { size: A4; margin: 18mm 16mm; }
</style></head>
<body>
<div id="aviso">Renderizando… (si este aviso no cambia, no hay internet para cargar marked/mermaid: ver Plan B en PLANTILLA_DOCUMENTO.md)</div>
<div id="contenido"></div>
<script>const SECCIONES = __SECCIONES__; const FALTAN = __FALTAN__; const PENDIENTES = __PENDIENTES__;</script>
<script src="https://cdn.jsdelivr.net/npm/marked@12.0.2/marked.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/mermaid@10.9.1/dist/mermaid.min.js"></script>
<script>
(async function () {
  const cont = document.getElementById('contenido');
  for (const s of SECCIONES) {
    const sec = document.createElement('section'); sec.id = s.id;
    sec.innerHTML = marked.parse(s.md, { gfm: true });
    cont.appendChild(sec);
  }
  mermaid.initialize({ startOnLoad: false, theme: 'default', securityLevel: 'loose',
                       flowchart: { htmlLabels: true, useMaxWidth: true } });
  let ok = 0, malos = [];
  const bloques = Array.from(document.querySelectorAll('pre > code.language-mermaid'));
  for (let i = 0; i < bloques.length; i++) {
    const codigo = bloques[i].textContent; const pre = bloques[i].parentElement;
    const div = document.createElement('div'); div.className = 'mermaid';
    pre.replaceWith(div);
    const titulo = (() => { let n = div; while (n && n.tagName !== 'SECTION') n = n.parentElement;
                            const h = n && n.querySelector('h1'); return h ? h.textContent : '?'; })();
    try { const r = await mermaid.render('diag' + i, codigo); div.innerHTML = r.svg; ok++; }
    catch (e) { malos.push(titulo); div.innerHTML = '<div class="error-diagrama">Diagrama con error de sintaxis (' +
                titulo + '): ' + String(e.message || e).slice(0, 300) + '</div>';
                const basura = document.getElementById('ddiag' + i); if (basura) basura.remove(); }
  }
  // Índice con h1 y h2 (sin carátula ni el propio índice)
  const ol = document.createElement('ol'); let actual = null, n = 0;
  document.querySelectorAll('section:not(#caratula):not(#indice) h1, section:not(#caratula):not(#indice) h2').forEach(h => {
    h.id = h.id || ('t' + (n++));
    const li = document.createElement('li'); li.innerHTML = '<a href="#' + h.id + '">' + h.textContent + '</a>';
    if (h.tagName === 'H1') { ol.appendChild(li); actual = document.createElement('ol'); li.appendChild(actual); }
    else if (actual) actual.appendChild(li);
  });
  document.getElementById('lista-indice').appendChild(ol);
  const aviso = document.getElementById('aviso'); const problemas = [];
  if (malos.length) problemas.push(malos.length + ' diagrama(s) con error: ' + malos.join(', '));
  if (FALTAN.length) problemas.push('faltan ' + FALTAN.length + ' captura(s): ' + FALTAN.join(', '));
  PENDIENTES.forEach(p => problemas.push(p));
  aviso.textContent = problemas.length
    ? '⚠ Antes de exportar: ' + problemas.join(' · ') + ' — (' + ok + ' diagramas OK). Este aviso no se imprime.'
    : '✔ Listo para exportar: ' + ok + ' diagramas OK, todas las capturas presentes. Ctrl+P → Guardar como PDF. Este aviso no se imprime.';
  if (!problemas.length) aviso.className = 'ok';
  document.body.dataset.estado = JSON.stringify({ diagramas_ok: ok, diagramas_mal: malos, faltan: FALTAN, pendientes: PENDIENTES });
})();
</script>
</body></html>
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--estricto", action="store_true", help="falla si falta una captura obligatoria o hay «COMPLETAR»")
    ap.add_argument("--salida", default=str(SALIDA))
    args = ap.parse_args()
    secciones, faltan, avisos = construir()

    def js(obj) -> str:
        return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")

    html = (PLANTILLA.replace("__SECCIONES__", js(secciones))
            .replace("__FALTAN__", js(faltan)).replace("__PENDIENTES__", js(avisos)))
    salida = Path(args.salida)
    salida.write_text(html, encoding="utf-8")
    print(f"Documento generado: {salida.relative_to(RAIZ) if salida.is_relative_to(RAIZ) else salida}")
    print(f"  Secciones: {len(secciones)}")
    print(f"  Capturas obligatorias que faltan: {len(faltan)}" + (f" → {', '.join(faltan)}" if faltan else ""))
    for a in avisos:
        print(f"  Pendiente: {a}")
    print("Ábrelo en el navegador (con internet), revisa el aviso amarillo y exporta con Ctrl+P → Guardar como PDF.")
    if args.estricto and (faltan or avisos):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
