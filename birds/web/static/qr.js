// QR code card under an answer (make_qr): the modules computed by the harness with segno (birds/harness/qrmake.py),
// drawn here as ONE SVG path checked against a strict pattern (only « M x y h n v1 h-n z » runs), dark on white in
// both themes so any phone reads it. What the code holds is shown beside it; a Wi-Fi password or an IBAN stays masked
// until the person reveals it. SVG and PNG are made in the page from the same path; nothing is sent anywhere.
import { button, copyText, download, h, state } from "./core.js";

const NS = "http://www.w3.org/2000/svg";
const lang = () => (state.prefs.lang === "en" ? "en" : "fr");

export const QR_STRINGS = {
  fr: {
    title: "QR code",
    kind: { url: "Lien", text: "Texte", wifi: "Wi-Fi", vcard: "Carte de contact", epc: "Paiement SEPA" },
    svg: "SVG",
    png: "PNG",
    print: "PNG pour impression",
    copy: "Copier le lien",
    "copy.text": "Copier le texte",
    copied: "Copié",
    show: "Afficher",
    hide: "Masquer",
    f: {
      url: "Adresse", text: "Texte", ssid: "Réseau", security: "Sécurité", password: "Mot de passe", hidden: "Réseau caché",
      name: "Nom", org: "Organisation", title: "Fonction", phone: "Téléphone", email: "E-mail",
      beneficiary: "Bénéficiaire", iban: "IBAN", bic: "BIC", amount: "Montant", reference: "Référence",
    },
    open: "ouvert, sans mot de passe",
    free: "laissé libre",
    yes: "oui",
    meta: "Version {v} · correction {e} · {n} caractères",
    test: "Testez le code avec votre téléphone avant de l'imprimer.",
    epc: "Lisible par les applications bancaires qui acceptent les QR codes de virement SEPA (EPC).",
    source: "{label} — {license}",
  },
  en: {
    title: "QR code",
    kind: { url: "Link", text: "Text", wifi: "Wi-Fi", vcard: "Contact card", epc: "SEPA payment" },
    svg: "SVG",
    png: "PNG",
    print: "PNG for print",
    copy: "Copy the link",
    "copy.text": "Copy the text",
    copied: "Copied",
    show: "Show",
    hide: "Hide",
    f: {
      url: "Address", text: "Text", ssid: "Network", security: "Security", password: "Password", hidden: "Hidden network",
      name: "Name", org: "Organisation", title: "Job title", phone: "Phone", email: "Email",
      beneficiary: "Beneficiary", iban: "IBAN", bic: "BIC", amount: "Amount", reference: "Reference",
    },
    open: "open, no password",
    free: "left open",
    yes: "yes",
    meta: "Version {v} · error correction {e} · {n} characters",
    test: "Test the code with your phone before printing it.",
    epc: "Read by the banking apps that accept SEPA credit transfer QR codes (EPC).",
    source: "{label} — {license}",
  },
};

function qt(key, vars) {
  const pick = (o) => key.split(".").reduce((x, k) => (x == null ? x : x[k]), o);
  let s = pick(QR_STRINGS[lang()]) ?? pick(QR_STRINGS.fr) ?? key;
  for (const [k, v] of Object.entries(vars || {})) s = String(s).replaceAll(`{${k}}`, String(v));
  return s;
}

// only runs of modules: « M4 4h7v1h-7z » repeated, nothing else can reach the page
const PATH = /^(?:M\d{1,3} \d{1,3}h\d{1,3}v1h-\d{1,3}z){1,40000}$/;

export function checkQr(w) {
  return !!w && typeof w.path === "string" && PATH.test(w.path) && Number.isInteger(w.size) && w.size >= 21 && w.size <= 185;
}

export function qrSvgText(w, scale = 8) {
  if (!checkQr(w)) return "";
  const px = w.size * scale;
  return `<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="${NS}" viewBox="0 0 ${w.size} ${w.size}" width="${px}" height="${px}" shape-rendering="crispEdges"><rect width="${w.size}" height="${w.size}" fill="#ffffff"/><path fill="#000000" d="${w.path}"/></svg>`;
}

function qrSvg(w) {
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", `0 0 ${w.size} ${w.size}`);
  svg.setAttribute("class", "qr-svg");
  svg.setAttribute("role", "img");
  svg.setAttribute("shape-rendering", "crispEdges");
  const bg = document.createElementNS(NS, "rect");
  bg.setAttribute("width", String(w.size));
  bg.setAttribute("height", String(w.size));
  bg.setAttribute("class", "qr-paper");
  const p = document.createElementNS(NS, "path");
  p.setAttribute("d", w.path);
  p.setAttribute("class", "qr-ink");
  svg.append(bg, p);
  return svg;
}

export function fileName(w) {
  const base = String(w.title || "qr-code")
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/[^\w-]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 50);
  return `qr-${base || "code"}`;
}

/** PNG drawn module by module on a canvas (no SVG decoding): ``px`` modules wide each, white quiet zone kept. */
export function exportPng(w, px = 12) {
  if (!checkQr(w)) return;
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = w.size * px;
  const g = canvas.getContext("2d");
  g.fillStyle = "#ffffff";
  g.fillRect(0, 0, canvas.width, canvas.height);
  g.fillStyle = "#000000";
  for (const m of w.path.matchAll(/M(\d+) (\d+)h(\d+)/g)) g.fillRect(+m[1] * px, +m[2] * px, +m[3] * px, px);
  canvas.toBlob((blob) => blob && download(`${fileName(w)}.png`, "image/png", blob), "image/png");
}

const SECRET = new Set(["password", "iban"]);
const ORDER = ["url", "text", "ssid", "security", "password", "hidden", "name", "org", "title", "phone", "email",
  "beneficiary", "iban", "bic", "amount", "reference"];

function shown(w, k, v) {
  if (k === "security" && v === "nopass") return qt("open");
  if (k === "hidden") return v ? qt("yes") : "";
  if (k === "amount") {
    if (!v) return qt("free");
    const n = Number(v);
    return Number.isFinite(n) ? n.toLocaleString(lang() === "en" ? "en-GB" : "fr-FR", { style: "currency", currency: "EUR" }) : v;
  }
  if (k === "iban") return String(v).replace(/(.{4})/g, "$1 ").trim();
  return String(v);
}

function masked(k, v) {
  if (k === "iban") {
    const s = String(v).replace(/\s+/g, "");
    return `${s.slice(0, 4)} •••• ${s.slice(-3)}`;
  }
  return "•".repeat(Math.min(12, Math.max(6, String(v).length)));
}

/** The card as plain text (copy, export): never the password or the full IBAN. */
export function qrText(w) {
  const s = w.show || {};
  const rows = ORDER.filter((k) => s[k] !== undefined && s[k] !== "" && s[k] !== false && !(k === "amount" && !s[k]))
    .map((k) => `${qt(`f.${k}`)} : ${SECRET.has(k) ? masked(k, s[k]) : shown(w, k, s[k])}`);
  const src = w.source || {};
  return [`${qt("title")} — ${w.title || ""}`, ...rows, qt("source", { label: src.label || "", license: src.license || "" })].join("\n");
}

let seq = 0;

export function renderQr(w) {
  if (!checkQr(w)) return null;
  const uid = `qr-${++seq}`;
  const svg = qrSvg(w);
  svg.setAttribute("aria-labelledby", `${uid}-name`);
  svg.setAttribute("aria-describedby", `${uid}-alt`);
  const s = w.show || {};
  // an EPC amount left empty is shown (« laissé libre »: the payer types it); other empty fields are not
  const rows = ORDER.filter((k) => k in s && s[k] !== false && (s[k] !== "" || (k === "amount" && w.kind === "epc")))
    .filter((k) => !(k === "password" && s.security === "nopass"))
    .map((k) => {
      const value = shown(w, k, s[k]);
      if (!SECRET.has(k)) return h("div", { class: "qr-row" }, h("dt", { text: qt(`f.${k}`) }), h("dd", { text: value }));
      const out = h("span", { class: "qr-secret", text: masked(k, s[k]) });
      let open = false;
      const b = button("btn-ghost btn-small qr-reveal", "eye", qt("show"), (e) => {
        open = !open;
        out.textContent = open ? value : masked(k, s[k]);
        const label = e.currentTarget.querySelector(".btn-label");
        if (label) label.textContent = open ? qt("hide") : qt("show");
        e.currentTarget.setAttribute("aria-pressed", String(open));
      }, { "aria-pressed": "false", "data-act": `qr-reveal-${k}` });
      return h("div", { class: "qr-row" }, h("dt", { text: qt(`f.${k}`) }), h("dd", {}, out, b));
    });
  const src = w.source || {};
  const copyable = w.kind === "url" ? s.url : w.kind === "text" ? s.text : "";
  return h(
    "section",
    { class: "widget widget-qr od-card", "aria-labelledby": `${uid}-name`, "data-widget": "qr", "data-kind": w.kind },
    h(
      "div",
      { class: "qr-head" },
      h("h3", { class: "eyebrow widget-title", text: `${qt("title")} · ${qt(`kind.${w.kind}`)}` }),
      h("p", { class: "qr-name", id: `${uid}-name`, text: w.title || qt("title") }),
    ),
    h(
      "div",
      { class: "qr-body" },
      h("figure", { class: "qr-figure" }, svg),
      h(
        "div",
        { class: "qr-info" },
        h("dl", { class: "qr-fields" }, rows),
        h("p", { class: "qr-meta muted", text: qt("meta", { v: w.version, e: w.error, n: w.chars }) }),
        h("p", { class: "qr-tip muted", text: w.kind === "epc" ? `${qt("epc")} ${qt("test")}` : qt("test") }),
      ),
    ),
    h("p", { id: `${uid}-alt`, class: "sr-only", text: w.alt || "" }),
    h(
      "div",
      { class: "qr-actions" },
      button("btn-outline btn-small", "download", qt("svg"), () => download(`${fileName(w)}.svg`, "image/svg+xml", qrSvgText(w)),
        { "data-act": "qr-svg" }),
      button("btn-outline btn-small", "download", qt("png"), () => exportPng(w, 12), { "data-act": "qr-png" }),
      button("btn-ghost btn-small", "download", qt("print"), () => exportPng(w, 40), { "data-act": "qr-print" }),
      copyable &&
        button("btn-ghost btn-small", "copy", w.kind === "url" ? qt("copy") : qt("copy.text"), () => copyText(copyable, qt("copied")),
          { "data-act": "qr-copy" }),
    ),
    h(
      "footer",
      { class: "widget-source od-source qr-source" },
      qt("source", { label: src.label || "", license: src.license || "" }),
      src.format ? h("span", { text: ` · ${src.format}` }) : null,
    ),
  );
}

export const QR_RENDER = { qr: renderQr };
