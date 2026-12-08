#!/usr/bin/env python3
"""Genera el informe final en PDF (LaTeX, misma estructura que el informe anterior del equipo).

Uso (desde la raíz del repo):
    python tools/generar_informe.py                 # dailys, tareas, bugs y capturas desde el repo + PDF
    python tools/generar_informe.py --pruebas       # además corre tools/test_all.py y pone los resultados
    python tools/generar_informe.py --pruebas --e2e # además corre las 22 E2E (levanta todo; tarda ~2-4 min)
    python tools/generar_informe.py --overleaf      # además arma docs/entregable/informe_overleaf.zip (plan B)
    python tools/generar_informe.py --sin-pdf       # solo genera los .tex (si esta máquina no tiene LaTeX)

Lo único que se edita a mano es docs/entregable/informe/datos.tex (carátula, asistentes, estado por MVP).
Salida: docs/entregable/NeoLend_TheFuriousFive_Informe.pdf
Requiere pdflatex (TeX Live o MacTeX). Sin LaTeX: usar --overleaf y compilar informe.tex en overleaf.com.
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import shutil
import subprocess
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
ENT = RAIZ / "docs" / "entregable"
INF = ENT / "informe"
DIAG = INF / "diagramas"
CAPT = ENT / "capturas"
SALIDA = ENT / "NeoLend_TheFuriousFive_Informe.pdf"
TZ = dt.timezone(dt.timedelta(hours=-4))  # hora de Bolivia
PERSONAS = {"P1": "Jhon", "P2": "Nicole", "P3": "Alvaro", "P4": "Franco", "P5": "Juanjo"}
ARCHIVO = {"Jhon": "JHON", "Nicole": "NICOLE", "Alvaro": "ALVARO", "Franco": "FRANCO", "Juanjo": "JUANJO"}
SPRINTS = [("Preparación (hasta las 19:15)", None, (19, 15)), ("Sprint 1 (19:15--19:50)", (19, 15), (19, 50)),
           ("Sprint 2 (19:50--20:25)", (19, 50), (20, 25)), ("Sprint 3 (20:25--20:50)", (20, 25), (20, 50)),
           ("Cierre (desde las 20:50)", (20, 50), None)]
EXT_IMG = (".png", ".jpg", ".jpeg", ".PNG", ".JPG", ".JPEG")
CAPT_PDF = INF / "capturas_pdf"  # SVG convertidos a PDF (pdflatex no lee SVG)

# ----------------------------------------------------------------------------- utilidades LaTeX
_MAPA = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_", "{": r"\{",
         "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}", "<": r"\textless{}", ">": r"\textgreater{}",
         "→": r"$\rightarrow$", "←": r"$\leftarrow$", "↔": r"$\leftrightarrow$", "≥": r"$\geq$", "≤": r"$\leq$",
         "≠": r"$\neq$", "≈": r"$\approx$", "−": "-", "✔": "OK", "✓": "OK", "✅": "OK", "✖": "X", "❌": "X",
         "×": r"$\times$", "φ": r"$\varphi$", "Σ": r"$\Sigma$", "μ": r"$\mu$", "…": "...", "·": r"$\cdot$",
         "“": "``", "”": "''", "‘": "`", "’": "'", "–": "--", "—": "---", "\u00a0": " ", "\u2009": " "}


def tex(s: str) -> str:
    fuera = []
    for ch in str(s):
        if ch in _MAPA:
            fuera.append(_MAPA[ch])
        elif ord(ch) < 0x250 and ch.isprintable():
            fuera.append(ch)
        elif ch in "\n\t":
            fuera.append(" ")
        # cualquier otro carácter (emojis, símbolos raros) se descarta para no romper pdflatex
    return "".join(fuera)


def md_a_tex(s: str, maximo: int | None = None) -> str:
    """Markdown simple → LaTeX: `código` → \\texttt, sin ** ni enlaces."""
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s).replace("**", "").strip()
    if maximo and len(s) > maximo:
        s = s[:maximo].rsplit(" ", 1)[0] + "…"
        if s.count("`") % 2:
            s += "`"
    partes = s.split("`")
    return "".join(tex(p) if i % 2 == 0 else r"\texttt{" + tex(p).replace("--", "-{}-") + "}" for i, p in enumerate(partes))


def escribir(nombre: str, contenido: str) -> None:
    (INF / nombre).write_text(contenido, encoding="utf-8")


# ----------------------------------------------------------------------------- dailys desde git
def commits() -> list[dict]:
    r = subprocess.run(["git", "log", "--since=2026-12-08 00:00", "--pretty=format:%h%x09%an%x09%aI%x09%s"],
                       cwd=RAIZ, capture_output=True, text=True)
    datos = []
    for linea in r.stdout.splitlines():
        try:
            sha, autor, fecha, msg = linea.split("\t", 3)
        except ValueError:
            continue
        hora = dt.datetime.fromisoformat(fecha).astimezone(TZ)
        m = re.match(r"^\s*\[(P[1-5])\]\s*:?\s*(.*)$", msg)
        if m:
            quien, texto = PERSONAS[m.group(1)] + f" ({m.group(1)})", m.group(2)
        elif re.match(r"^v\d+(\.\d+)*\b", msg):
            quien, texto = "Planificación", msg
        else:
            quien = next((f"{n} ({p})" for p, n in PERSONAS.items() if n.lower() in autor.lower()), autor)
            texto = msg
        datos.append({"sha": sha, "quien": quien, "hora": hora, "msg": texto})
    datos.sort(key=lambda c: c["hora"])
    return datos


def tareas_en(msg: str) -> set[str]:
    encontradas = set()
    for a, b, c in re.findall(r"\b([TA])(\d+)(?:\s*-\s*[TA]?(\d+))?\b", msg):
        ini, fin = int(b), int(c or b)
        for n in range(ini, min(fin, ini + 12) + 1):
            encontradas.add(f"{a}{n}")
    return encontradas


def sprint_de(h: dt.datetime) -> str:
    hm = (h.hour, h.minute)
    for nombre, ini, fin in SPRINTS:
        if (ini is None or hm >= ini) and (fin is None or hm < fin):
            return nombre
    return SPRINTS[-1][0]


def generar_estado() -> int:
    cs = commits()
    ahora = dt.datetime.now(TZ)
    out = [f"% Generado por tools/generar_informe.py el {ahora:%Y-%m-%d %H:%M} (no editar a mano)",
           r"\newcommand{\fechaestado}{" + f"{ahora:%d/%m/%Y %H:%M}" + "}"]
    por_persona: dict[str, list[dict]] = defaultdict(list)
    for c in cs:
        por_persona[c["quien"]].append(c)
    out.append(r"\newcommand{\resumenavance}{\begin{center}\begin{tabular}{lrp{8.2cm}}\toprule "
               r"Integrante & Commits & Tareas mencionadas en los commits \\\midrule")
    orden = [f"{n} ({p})" for p, n in PERSONAS.items()] + ["Planificación"]
    for q in orden + sorted(set(por_persona) - set(orden)):
        lst = por_persona.get(q, [])
        ts = sorted(set().union(*[tareas_en(c["msg"]) for c in lst]) if lst else set(),
                    key=lambda t: (t[0] != "T", int(t[1:])))
        out.append(f"{tex(q)} & {len(lst)} & " + r"\raggedright " + (tex(", ".join(ts)) or "---") + r" \tabularnewline")
    out.append(r"\bottomrule\end{tabular}\end{center}}")
    out.append(r"\newcommand{\dailys}{")
    if not cs:
        out.append("Aún no hay commits registrados.")
    por_sprint: dict[str, list[dict]] = defaultdict(list)
    for c in cs:
        por_sprint[sprint_de(c["hora"])].append(c)
    for nombre, _, _ in SPRINTS:
        lst = por_sprint.get(nombre)
        if not lst:
            continue
        out.append(r"\paragraph{" + nombre + "}")
        out.append(r"\begin{longtable}{p{2.6cm}p{1.0cm}p{10.6cm}}\toprule Integrante & Hora & Avance registrado (commit) \\\midrule\endhead")
        for c in lst:
            out.append(f"{tex(c['quien'])} & {c['hora']:%H:%M} & {tex(c['msg'][:300])} "
                       + r"\newline\scriptsize\texttt{" + c["sha"] + r"} \\")
        out.append(r"\bottomrule\end{longtable}")
    out.append("}")
    escribir("estado.tex", "\n".join(out) + "\n")
    return len(cs)


# ----------------------------------------------------------------------------- tareas y su estado
def generar_tareas() -> None:
    out = ["% Generado por tools/generar_informe.py (no editar a mano)", r"\newcommand{\tablatareas}{"]
    for p, nombre in PERSONAS.items():
        plan = RAIZ / "docs" / "equipo" / f"{ARCHIVO[nombre]}.md"
        estado = RAIZ / "docs" / "estado" / f"{ARCHIVO[nombre]}.md"
        hechas = set()
        if estado.exists():
            for linea in estado.read_text(encoding="utf-8").splitlines():
                m = re.match(r"^\s*-\s*\[[xX]\]\s*([TA]\d+)\b", linea)
                if m:
                    hechas.add(m.group(1))
        filas = []
        if plan.exists():
            for linea in plan.read_text(encoding="utf-8").splitlines():
                m = re.match(r"^\|\s*([TA]\d+)\b[^|]*\|\s*(.+?)\s*\|", linea)
                if m:
                    filas.append((m.group(1), m.group(2), "(OBLIGATORIA" in linea.split("|")[1]))
        out.append(r"\paragraph{" + tex(nombre) + f" ({p})" + r"}")
        out.append(r"\begin{longtable}{p{0.9cm}p{11.2cm}p{2.0cm}}\toprule ID & Tarea & Estado \\\midrule\endhead")
        for tid, desc, oblig in filas:
            marca = r"\textbf{hecha}" if tid in hechas else r"\textcolor{red}{pendiente}"
            out.append(f"{tid}{'*' if oblig else ''} & {md_a_tex(desc, 210)} & {marca} " + r"\\")
        out.append(r"\bottomrule\end{longtable}")
        out.append(r"{\footnotesize * tarea obligatoria. T: base; A: nivel avanzado.}")
    out.append("}")
    escribir("tareas.tex", "\n".join(out) + "\n")


# ----------------------------------------------------------------------------- bugs de las pruebas manuales
def generar_bugs() -> int:
    carpeta = RAIZ / "docs" / "coordinacion" / "bugs"
    filas = []
    for f in sorted(carpeta.glob("*.md")) if carpeta.exists() else []:
        t = f.read_text(encoding="utf-8", errors="replace")
        titulo = next((l.lstrip("# ").strip() for l in t.splitlines() if l.startswith("#")), f.stem)
        sev = (re.search(r"\b(P[012])\b", titulo) or re.search(r"\b(P[012])\b", t))
        est = re.search(r"Estado:\s*([A-ZÁÉÍÓÚa-z]+)", t)
        serv = re.search(r"Servicio:\s*([\w-]+)", t)
        filas.append((f.stem.split("-")[0], sev.group(1) if sev else "?", serv.group(1) if serv else "?",
                      re.sub(r"^\[?P[012]\]?\s*", "", titulo), est.group(1).upper() if est else "?"))
    out = ["% Generado por tools/generar_informe.py (no editar a mano)", r"\newcommand{\tablabugs}{"]
    if not filas:
        out.append("No se registraron bugs en \\texttt{docs/coordinacion/bugs/}.")
    else:
        abiertos = sum(1 for x in filas if x[4] != "CORREGIDO")
        out.append(f"Total: {len(filas)} bugs ({len(filas) - abiertos} corregidos, {abiertos} abiertos).")
        out.append(r"\begin{longtable}{p{1.0cm}p{0.8cm}p{2.4cm}p{7.6cm}p{2.0cm}}\toprule Hora & Sev. & Servicio & Bug & Estado \\\midrule\endhead")
        for hora, sev, serv, tit, est in filas:
            out.append(f"{tex(hora)} & {tex(sev)} & {tex(serv)} & {md_a_tex(tit, 160)} & {tex(est)} " + r"\\")
        out.append(r"\bottomrule\end{longtable}")
    out.append("}")
    escribir("bugs.tex", "\n".join(out) + "\n")
    return len(filas)


# ----------------------------------------------------------------------------- pruebas automáticas
def generar_pruebas(correr: bool, e2e: bool) -> str:
    destino = INF / "pruebas.tex"
    if not correr:
        if destino.exists():
            return "se conservan los resultados de la corrida anterior (usa --pruebas para actualizarlos)"
        escribir("pruebas.tex", r"\newcommand{\resultadopruebas}{\textit{Pendiente: ejecutar \texttt{python tools/generar\_informe.py --pruebas --e2e}.}}" + "\n")
        return "pendiente (usa --pruebas)"
    out = ["% Generado por tools/generar_informe.py (no editar a mano)", r"\newcommand{\resultadopruebas}{"]
    ahora = dt.datetime.now(TZ)
    r = subprocess.run([sys.executable, str(RAIZ / "tools" / "test_all.py")], cwd=RAIZ, capture_output=True, text=True)
    filas = []
    for linea in r.stdout.splitlines():
        m = re.match(r"^(?:\[[^\]]*\]\s*)?\W*\s*([a-z_][\w-]*)\s+(.+?)\s+\((\d+(?:\.\d+)?)s\)\s*$", linea.strip())
        if m and any(k in m.group(2) for k in ("passed", "failed", "error", "no tests")):
            filas.append((m.group(1), m.group(2), m.group(3), "failed" not in m.group(2) and "error" not in m.group(2)))
    resumen = next((l for l in r.stdout.splitlines() if l.startswith("RESUMEN")), "RESUMEN: (sin salida)")
    out.append(f"Pruebas unitarias, de integración y de contrato por componente (\\texttt{{tools/test\\_all.py}}, {ahora:%d/%m/%Y %H:%M}): "
               + r"\textbf{" + tex(resumen.replace("RESUMEN:", "").strip()) + "}.")
    out.append(r"\begin{longtable}{p{3.0cm}p{9.0cm}p{1.2cm}p{1.0cm}}\toprule Componente & Resultado de pytest & Tiempo & ¿OK? \\\midrule\endhead")
    for comp, res, seg, ok in filas:
        marca = "sí" if ok else r"\textcolor{red}{no}"
        out.append(f"{tex(comp)} & {tex(res)} & {seg} s & {marca} " + r"\\")
    out.append(r"\bottomrule\end{longtable}")
    estado = f"componentes: {resumen}"
    if e2e:
        r2 = subprocess.run([sys.executable, str(RAIZ / "tools" / "test_all.py"), "--e2e"], cwd=RAIZ,
                            capture_output=True, text=True, timeout=900)
        res = re.findall(r"^(PASSED|FAILED|ERROR)\s+tests/e2e/(\S+)", r2.stdout, flags=re.M)
        ok = sum(1 for x in res if x[0] == "PASSED")
        out.append(f"Pruebas E2E de aceptación por MVP (\\texttt{{tests/e2e}}): \\textbf{{{ok} de {len(res)} en verde}}.")
        out.append(r"\begin{longtable}{p{12.4cm}p{1.8cm}}\toprule Prueba E2E & Resultado \\\midrule\endhead")
        for estado_t, nombre in sorted(res, key=lambda x: x[1]):
            color = estado_t if estado_t == "PASSED" else r"\textcolor{red}{" + estado_t + "}"
            out.append(r"\texttt{" + tex(nombre) + "} & " + color + r" \\")
        out.append(r"\bottomrule\end{longtable}")
        estado += f" · E2E: {ok}/{len(res)}"
    out.append("}")
    escribir("pruebas.tex", "\n".join(out) + "\n")
    return estado


# ----------------------------------------------------------------------------- capturas (evidencias)
RE_FILA4 = re.compile(r"^\|\s*`(E-\d+\.\d+)\.png`\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*$")
RE_FILA3 = re.compile(r"^\|\s*`(E-\d+\.\d+)\.png`\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*$")


def buscar_captura(eid: str) -> Path | None:
    """Acepta E-1.2.png o E-1.2_descripcion.png (png, jpg, pdf o svg). Un SVG se convierte a PDF con rsvg-convert."""
    if not CAPT.exists():
        return None
    patron = re.compile(r"^" + re.escape(eid) + r"(?:[._ -][^/]*)?\.(png|jpe?g|pdf|svg)$", re.I)
    candidatos = sorted((f for f in CAPT.iterdir() if patron.match(f.name)),
                        key=lambda f: (f.suffix.lower() == ".svg", f.name))
    if not candidatos:
        return None
    f = candidatos[0]
    if f.suffix.lower() != ".svg":
        return f
    destino = CAPT_PDF / f"{eid}.pdf"
    if destino.exists() and destino.stat().st_mtime >= f.stat().st_mtime:
        return destino
    if shutil.which("rsvg-convert"):
        CAPT_PDF.mkdir(exist_ok=True)
        r = subprocess.run(["rsvg-convert", "-f", "pdf", "-o", str(destino), str(f)], capture_output=True)
        if r.returncode == 0:
            return destino
    print(f"  ⚠ {f.name} es SVG y no hay rsvg-convert: guárdala como PNG (captura de pantalla) para que entre al informe")
    return None


def generar_capturas() -> list[str]:
    texto = (ENT / "EVIDENCIAS.md").read_text(encoding="utf-8")
    grupo, filas = "", []
    for linea in texto.splitlines():
        if linea.startswith("## "):
            grupo = linea[3:].strip()
        elif (m := RE_FILA4.match(linea)):
            filas.append((grupo, m.group(1), m.group(2), m.group(4), False))
        elif (m := RE_FILA3.match(linea)):
            filas.append((grupo, m.group(1), m.group(2), m.group(3), True))
    out = ["% Generado por tools/generar_informe.py (no editar a mano)", r"\newcommand{\capturas}{"]
    faltan, actual = [], None
    for grupo, eid, resp, que, opcional in filas:
        img = buscar_captura(eid)
        if opcional and not img:
            continue
        if grupo != actual:
            actual = grupo
            out.append(r"\subsubsection{" + md_a_tex(grupo) + "}")
        if img:
            base, ext = img.stem, img.suffix
            out.append(r"\begin{figure}[H]\centering\includegraphics[width=\linewidth,height=0.42\textheight,keepaspectratio]{{"
                       + base + "}" + ext + r"}\caption{" + f"{eid}: {md_a_tex(que)} (captura: {tex(resp)})" + r"}\end{figure}")
        else:
            faltan.append(eid)
            out.append(r"\par\noindent\fcolorbox{red}{red!8}{\parbox{0.96\linewidth}{\textcolor{red}{\textbf{FALTA LA CAPTURA "
                       + eid + r"}} (" + tex(resp) + r"): " + md_a_tex(que) + r". Guardarla como \texttt{docs/entregable/capturas/"
                       + eid + r".png}.}}\par\medskip")
    out.append("}")
    escribir("capturas.tex", "\n".join(out) + "\n")
    return faltan


# ----------------------------------------------------------------------------- compilación
def pdflatex(carpeta: Path, archivo: str) -> tuple[bool, str]:
    r = subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", archivo], cwd=carpeta,
                       capture_output=True, text=True, errors="replace")
    if r.returncode != 0:
        log = (carpeta / archivo.replace(".tex", ".log"))
        texto = log.read_text(errors="replace") if log.exists() else r.stdout
        lineas = texto.splitlines()
        idx = next((i for i, l in enumerate(lineas) if l.startswith("! ")), None)
        return False, "\n".join(lineas[idx:idx + 8]) if idx is not None else texto[-1500:]
    return True, r.stdout


def compilar() -> bool:
    if not shutil.which("pdflatex"):
        print("✖ Esta máquina no tiene pdflatex. Opciones: instalar MacTeX/TeX Live, compilar en otra máquina,")
        print("  o usar --overleaf y compilar informe.tex en overleaf.com (ver docs/entregable/PLANTILLA_DOCUMENTO.md).")
        return False
    for t in sorted(DIAG.glob("[0-9]*.tex")):
        pdf = t.with_suffix(".pdf")
        if not pdf.exists() or pdf.stat().st_mtime < max(t.stat().st_mtime, (DIAG / "estilo.tex").stat().st_mtime):
            ok, err = pdflatex(DIAG, t.name)
            print(("  diagrama OK  " if ok else "  ✖ diagrama con error ") + t.name)
            if not ok:
                print(err)
                return False
    for i in range(3):  # 3 pasadas: portada (remember picture), índice y longtables
        ok, err = pdflatex(INF, "informe.tex")
        if not ok:
            print("✖ Error de LaTeX en informe.tex:\n" + err)
            return False
    shutil.copyfile(INF / "informe.pdf", SALIDA)
    for basura in list(INF.glob("*.aux")) + list(INF.glob("*.log")) + list(INF.glob("*.out")) + list(INF.glob("*.toc")) \
            + list(DIAG.glob("*.aux")) + list(DIAG.glob("*.log")):
        basura.unlink(missing_ok=True)
    return True


def zip_overleaf() -> Path:
    destino = ENT / "informe_overleaf.zip"
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
        for f in INF.rglob("*"):
            if f.is_file() and f.suffix in (".tex", ".pdf", ".png", ".jpg", ".jpeg") and f.name != "informe.pdf":
                z.write(f, f.relative_to(INF).as_posix())
        for f in CAPT.glob("*"):
            if f.suffix in EXT_IMG or f.suffix.lower() == ".pdf":
                z.write(f, "capturas/" + f.name)
    return destino


def pendientes_datos() -> list[str]:
    texto = (INF / "datos.tex").read_text(encoding="utf-8")
    return re.findall(r"^[^%\n]*\\completar\{([^}]*)\}", texto, flags=re.M)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pruebas", action="store_true", help="corre tools/test_all.py e incluye los resultados")
    ap.add_argument("--e2e", action="store_true", help="con --pruebas: corre también las pruebas E2E")
    ap.add_argument("--overleaf", action="store_true", help="arma docs/entregable/informe_overleaf.zip")
    ap.add_argument("--sin-pdf", action="store_true", help="no compila (solo genera los .tex)")
    ap.add_argument("--estricto", action="store_true", help="código 1 si faltan capturas o datos de datos.tex")
    a = ap.parse_args()
    print("Generando el informe…")
    n = generar_estado()
    print(f"  dailys: {n} commits de hoy")
    generar_tareas()
    print("  tareas: tabla por integrante con su estado (docs/estado)")
    print(f"  bugs: {generar_bugs()} registrados")
    print(f"  pruebas: {generar_pruebas(a.pruebas, a.e2e)}")
    faltan = generar_capturas()
    print(f"  capturas obligatorias que faltan: {len(faltan)}" + (f" → {', '.join(faltan)}" if faltan else ""))
    pend = pendientes_datos()
    for p in pend:
        print(f"  ⚠ datos.tex sin completar: {p}")
    ok = True
    if not a.sin_pdf:
        ok = compilar()
        if ok:
            print(f"✔ PDF listo: {SALIDA.relative_to(RAIZ)}")
    if a.overleaf:
        print(f"✔ Paquete para Overleaf: {zip_overleaf().relative_to(RAIZ)}")
    if not ok:
        return 2
    if a.estricto and (faltan or pend):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
