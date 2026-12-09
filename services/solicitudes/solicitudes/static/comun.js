/* NeoLend · utilidades compartidas por las interfaces (formato, API, textos sin jerga, iconos y avisos). */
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
  const meses = (m) => `${m} ${Number(m) === 1 ? "mes" : "meses"}`;

  /** Política de precios (dominio.py): tasa mensual por banda y límite de aprobación automática. */
  const TASAS_BANDA = { A: 0.02, B: 0.03, C: 0.04, D: 0.05 };
  const TASA_MEJOR = TASAS_BANDA.A, TASA_PEOR = TASAS_BANDA.D;
  const LIMITE_AUTOMATICO_USD = 500;
  /** Cuota francesa redondeada a centavos (la misma fórmula que usa el servicio). */
  const cuota = (monto, tasa, plazo) => {
    const m = Number(monto), r = Number(tasa), n = Number(plazo);
    if (!(m > 0) || !(n >= 1)) return null;
    const c = r === 0 ? m / n : (m * r) / (1 - Math.pow(1 + r, -n));
    return Math.round(c * 100) / 100;
  };

  const FMT_FECHA_HORA = new Intl.DateTimeFormat("es-BO", { dateStyle: "medium", timeStyle: "short" });
  const FMT_HORA = new Intl.DateTimeFormat("es-BO", { hour: "2-digit", minute: "2-digit" });
  const fechaHora = (iso) => { const t = Date.parse(iso); return Number.isNaN(t) ? "—" : FMT_FECHA_HORA.format(t); };
  const hora = (iso) => { const t = Date.parse(iso); return Number.isNaN(t) ? "—" : FMT_HORA.format(t); };
  /** "hace 3 min", "hace 2 h" (para listas que se refrescan). */
  const hace = (iso) => {
    const s = Math.max((Date.now() - Date.parse(iso)) / 1000, 0);
    if (Number.isNaN(s)) return "—";
    if (s < 60) return "hace un momento";
    if (s < 3600) return `hace ${Math.floor(s / 60)} min`;
    return `hace ${Math.floor(s / 3600)} h`;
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

  /** Iconos propios: una sola familia (lienzo 24, trazo 2, extremos redondeados). Siempre acompañan a un texto visible. */
  const TRAZOS = {
    ok: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    reloj: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    rechazo: '<path d="M7 7l10 10M17 7L7 17"/>',
    alerta: '<path d="M12 4.5l8.5 15h-17z"/><path d="M12 10.5v3.5"/><path d="M12 17.2v.1"/>',
    camara: '<path d="M4 8.5A1.5 1.5 0 015.5 7h2l1.5-2h6l1.5 2h2A1.5 1.5 0 0120 8.5v9a1.5 1.5 0 01-1.5 1.5h-13A1.5 1.5 0 014 17.5z"/><circle cx="12" cy="13" r="3.5"/>',
    caja: '<rect x="4" y="4" width="16" height="16" rx="2.5"/><path d="M8 9h8M8 13h8M8 17h4"/>',
    billetera: '<path d="M19 8V6.5A1.5 1.5 0 0017.5 5h-11A2.5 2.5 0 004 7.5v9A2.5 2.5 0 006.5 19h12a1.5 1.5 0 001.5-1.5v-8A1.5 1.5 0 0018.5 8H6.5"/><path d="M16 13.5h.5"/>',
    banco: '<path d="M4 9.5L12 5l8 4.5"/><path d="M6 10.5v6M10 10.5v6M14 10.5v6M18 10.5v6"/><path d="M4 19h16"/>',
    agente: '<path d="M4.5 9.5L6 5h12l1.5 4.5"/><path d="M4.5 9.5a2.5 2.5 0 005 0 2.5 2.5 0 005 0 2.5 2.5 0 005 0"/><path d="M6 12v7h12v-7"/><path d="M10 19v-4h4v4"/>',
    documento: '<rect x="3.5" y="5.5" width="17" height="13" rx="2.5"/><circle cx="9" cy="11" r="2"/><path d="M6.5 15.6c.6-1.2 1.5-1.8 2.5-1.8s1.9.6 2.5 1.8M14 10h3.5M14 13.5h3.5"/>',
    atras: '<path d="M14.5 6l-6 6 6 6"/>',
    buscar: '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4 4"/>',
    enviar: '<path d="M4 12h13M12.5 6.5L18 12l-5.5 5.5"/>',
    persona: '<circle cx="12" cy="8.5" r="3.5"/><path d="M5 19.5c1.2-3.2 3.8-5 7-5s5.8 1.8 7 5"/>',
    marca: '<path d="M7 18V6l10 12V6"/>',
  };
  const icono = (nombre) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${TRAZOS[nombre] || ""}</svg>`;

  /** Avisos efímeros dentro de UNA región viva persistente: así los lectores de pantalla sí los anuncian. */
  let region = null;
  const toast = (texto, ms = 4000) => {
    if (!region) {
      region = document.createElement("div");
      region.className = "toasts";
      region.setAttribute("role", "status");
      region.setAttribute("aria-live", "polite");
      document.body.appendChild(region);
    }
    const el = document.createElement("div");
    el.className = "toast";
    el.textContent = texto;
    region.appendChild(el);
    setTimeout(() => el.remove(), ms);
  };

  const uuid = () => (crypto.randomUUID ? crypto.randomUUID()
    : "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => { const r = (Math.random() * 16) | 0; return (c === "x" ? r : (r & 0x3) | 0x8).toString(16); }));

  return { dinero, tasa, segundos, decimal, meses, escapar, api, ErrorAPI, motivo, icono, toast, uuid,
    TASAS_BANDA, TASA_MEJOR, TASA_PEOR, LIMITE_AUTOMATICO_USD, cuota, fechaHora, hora, hace };
})();
