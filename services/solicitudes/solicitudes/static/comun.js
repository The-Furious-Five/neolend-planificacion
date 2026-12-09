/* NeoLend · utilidades compartidas por las interfaces (formato, API, textos sin jerga). */
"use strict";
const NL = (() => {
  const fmt2 = new Intl.NumberFormat("es-BO", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const fmt1 = new Intl.NumberFormat("es-BO", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

  /** "USD 1.500,00" */
  const dinero = (n) => (n === null || n === undefined ? "—" : `USD ${fmt2.format(n)}`);
  /** 0.02 -> "2,0 % mensual" */
  const tasa = (t) => (t === null || t === undefined ? "—" : `${fmt1.format(t * 100)} % mensual`);
  const segundos = (s) => (s === null || s === undefined ? "—" : `${fmt1.format(s)} s`);
  const decimal = (n, d = 2) => {
    if (n === null || n === undefined) return "—";
    const r = Number(Number(n).toFixed(d));  // evita "-0" cuando el valor redondeado es cero
    return new Intl.NumberFormat("es-BO", { maximumFractionDigits: d }).format(r === 0 ? 0 : r);
  };

  const escapar = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  class ErrorAPI extends Error {
    constructor(status, codigo, mensaje) { super(mensaje); this.status = status; this.codigo = codigo; }
  }

  /** fetch JSON con el formato de error del contrato {"error": {"codigo", "mensaje"}}. */
  async function api(ruta, { metodo = "GET", cuerpo, cabeceras = {} } = {}) {
    let r;
    try {
      r = await fetch(ruta, {
        method: metodo,
        headers: { Accept: "application/json", ...(cuerpo ? { "Content-Type": "application/json" } : {}), ...cabeceras },
        body: cuerpo ? JSON.stringify(cuerpo) : undefined,
      });
    } catch (e) {
      throw new ErrorAPI(0, "SIN_CONEXION", "No pudimos conectarnos. Revisa tu conexión e intenta de nuevo.");
    }
    const datos = await r.json().catch(() => null);
    if (!r.ok) {
      const err = (datos && datos.error) || {};
      throw new ErrorAPI(r.status, err.codigo || "ERROR", err.mensaje || "Ocurrió un error inesperado.");
    }
    return { status: r.status, datos };
  }

  /** Motivos para el ANALISTA (internos, legibles). */
  const MOTIVOS = {
    APROBACION_AUTOMATICA: "Aprobación automática",
    FRAUDE_IDENTIDAD: "Fraude de identidad",
    FRAUDE_SOSPECHOSO: "Identidad sospechosa",
    FRAUDE_NO_DISPONIBLE: "Antifraude no disponible",
    SCORING_NO_DISPONIBLE: "Scoring no disponible",
    MONTO_SUPERA_LIMITE_AUTOMATICO: "Monto mayor a USD 500",
    PUNTAJE_INSUFICIENTE: "Puntaje insuficiente",
    ZONA_GRIS: "Zona gris (banda C)",
    DATOS_DEGRADADOS: "Datos degradados",
    DECISION_ANALISTA: "Decisión del analista",
  };
  const motivo = (m) => MOTIVOS[m] || m;

  const toast = (texto, ms = 3200) => {
    const el = document.createElement("div");
    el.className = "toast";
    el.setAttribute("role", "status");
    el.textContent = texto;
    document.body.appendChild(el);
    setTimeout(() => el.remove(), ms);
  };

  const uuid = () => (crypto.randomUUID ? crypto.randomUUID()
    : "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => { const r = (Math.random() * 16) | 0; return (c === "x" ? r : (r & 0x3) | 0x8).toString(16); }));

  return { dinero, tasa, segundos, decimal, escapar, api, ErrorAPI, motivo, toast, uuid };
})();
