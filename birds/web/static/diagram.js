// Diagram card under an answer (make_diagram): a flowchart, org chart, sequence diagram, Gantt chart or mind map that
// the harness read from Mermaid code and laid out itself (birds/harness/diagram.py) as a tree of SVG nodes. The page
// never runs Mermaid: every tag and attribute is checked against the server's whitelist and built with
// createElementNS (no innerHTML, no style attribute: CSP). Light and dark through CSS classes (diagram.css); the
// downloaded SVG and PNG carry the light colours the server wrote (w.css), inside the file only.
import { button, copyText, download, h, state } from "./core.js";

const NS = "http://www.w3.org/2000/svg";
const lang = () => (state.prefs.lang === "en" ? "en" : "fr");

export const DIAGRAM_STRINGS = {
  fr: {
    title: "Schéma",
    version: "Version {n}",
    versions: "Versions précédentes",
    "versions.hide": "Masquer les versions",
    restore: "Revenir à la version {n}",
    "restore.ask": "Reviens à la version {n} du schéma",
    svg: "SVG",
    png: "PNG",
    copy: "Copier le code Mermaid",
    copied: "Code Mermaid copié",
    mmd: ".mmd",
    outline: "Contenu du schéma",
    "outline.show": "Lire le contenu",
    "outline.hide": "Masquer le contenu",
    source: "{label} — {license}",
    notes: "Retiré du code : {list}",
    "note.links": "liens",
    "note.styles": "styles",
    "note.groups": "groupes imbriqués",
    "png.error": "Le PNG n'a pas pu être créé.",
    edited: "Bird a mis le schéma à jour",
  },
  en: {
    title: "Diagram",
    version: "Version {n}",
    versions: "Earlier versions",
    "versions.hide": "Hide the versions",
    restore: "Go back to version {n}",
    "restore.ask": "Go back to version {n} of the diagram",
    svg: "SVG",
    png: "PNG",
    copy: "Copy the Mermaid code",
    copied: "Mermaid code copied",
    mmd: ".mmd",
    outline: "What the diagram shows",
    "outline.show": "Read the content",
    "outline.hide": "Hide the content",
    source: "{label} — {license}",
    notes: "Left out of the code: {list}",
    "note.links": "links",
    "note.styles": "styles",
    "note.groups": "nested groups",
    "png.error": "The PNG could not be made.",
    edited: "Bird updated the diagram",
  },
};

export function gt(key, vars) {
  let s = DIAGRAM_STRINGS[lang()][key] ?? DIAGRAM_STRINGS.fr[key] ?? key;
  for (const [k, v] of Object.entries(vars || {})) s = s.replaceAll(`{${k}}`, String(v));
  return s;
}

// ------------------------------------------------------------------ the whitelist (birds/harness/diagram.py TAGS, ATTRS)

export const TAGS = new Set(["svg", "g", "path", "circle", "rect", "line", "polygon", "text", "title", "desc"]);
export const ATTRS = new Set(["class", "d", "cx", "cy", "r", "x", "y", "width", "height", "x1", "y1", "x2", "y2",
  "points", "transform", "text-anchor", "viewBox", "role", "xmlns", "rx"]);
const BAD_VALUE = /url\s*\(|javascript:|[<>"]/i;

/** Every node a [tag, {attrs}, ...children] of the whitelist (strings are text); false on anything else. */
export function checkNodes(node, depth = 0) {
  if (typeof node === "string") return node.length <= 400;
  if (depth > 8 || !Array.isArray(node) || node.length < 2 || !TAGS.has(node[0])) return false;
  const attrs = node[1];
  if (!attrs || typeof attrs !== "object" || Array.isArray(attrs)) return false;
  for (const [k, v] of Object.entries(attrs)) {
    if (!ATTRS.has(k) || typeof v !== "string" || BAD_VALUE.test(v) || (k === "xmlns" && v !== NS)) return false;
  }
  return node.slice(2).every((c) => checkNodes(c, depth + 1));
}

export function buildSvg(node, doc = typeof document !== "undefined" ? document : null) {
  if (!doc || !checkNodes(node)) return null;
  const one = (n) => {
    if (typeof n === "string") return doc.createTextNode(n);
    const el = doc.createElementNS(NS, n[0]);
    for (const [k, v] of Object.entries(n[1])) if (k !== "xmlns") el.setAttribute(k, v);
    for (const c of n.slice(2)) el.append(one(c));
    return el;
  };
  return one(node);
}

const esc = (s) =>
  String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

/** The standalone SVG file: the same nodes, the light colours in a <style> of the file itself, a white page. */
export function standaloneSvg(w) {
  if (!checkNodes(w.nodes)) return "";
  // the server's own rules (diagram.py STANDALONE_CSS): never markup, never a reference out of the file
  let css = String(w.css || "").replace(/[<&]/g, "");
  if (/url\s*\(|@import|\\|expression\s*\(|image-set|src\s*\(/i.test(css)) css = "";
  const one = (n) => {
    if (typeof n === "string") return esc(n);
    const a = Object.entries(n[1]).filter(([k]) => k !== "xmlns").map(([k, v]) => ` ${k}="${esc(v)}"`).join("");
    let inner = n.slice(2).map(one).join("");
    if (n[0] === "svg") {
      inner = `<style>${css}</style><rect width="100%" height="100%" fill="#ffffff"/>` + inner;
      return `<svg xmlns="${NS}"${a}>${inner}</svg>`;
    }
    return inner ? `<${n[0]}${a}>${inner}</${n[0]}>` : `<${n[0]}${a}/>`;
  };
  return '<?xml version="1.0" encoding="UTF-8"?>\n' + one(w.nodes);
}

/** The natural size of the drawing (its viewBox), for the PNG and for the phone's scroll. */
export function viewSize(w) {
  const vb = String(w?.nodes?.[1]?.viewBox || "").split(/\s+/).map(Number);
  return vb.length === 4 && vb.every(Number.isFinite) ? { w: vb[2], h: vb[3] } : { w: 800, h: 600 };
}

export function fileName(w) {
  const base = String(w.title || gt("title"))
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/[^\w-]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 60);
  return `${base || "schema"}${w.version > 1 ? `-v${w.version}` : ""}`;
}

/** PNG at twice the natural size (at most 4000 px wide) from the same standalone SVG, drawn on a canvas. */
export function exportPng(w, onError = () => {}) {
  const text = standaloneSvg(w);
  if (!text) return onError();
  const { w: vw, h: vh } = viewSize(w);
  const scale = Math.min(2, 4000 / Math.max(1, vw));
  const url = URL.createObjectURL(new Blob([text], { type: "image/svg+xml" }));
  const img = new Image();
  img.onload = () => {
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(vw * scale);
    canvas.height = Math.round(vh * scale);
    const g = canvas.getContext("2d");
    g.fillStyle = "#ffffff";
    g.fillRect(0, 0, canvas.width, canvas.height);
    g.drawImage(img, 0, 0, canvas.width, canvas.height);
    URL.revokeObjectURL(url);
    canvas.toBlob((blob) => (blob ? download(`${fileName(w)}.png`, "image/png", blob) : onError()), "image/png");
  };
  img.onerror = () => {
    URL.revokeObjectURL(url);
    onError();
  };
  img.src = url;
}

/** The card as plain text (copy, conversation export): title, the outline, source and licence. */
export function diagramText(w, markdown = false) {
  const src = w.source || {};
  const head = `${gt("title")} — ${w.title || ""}${w.version > 1 ? ` (${gt("version", { n: w.version })})` : ""}`;
  const body = markdown && w.code ? "```mermaid\n" + w.code + "\n```" : (w.outline || []).join("\n");
  return [head, body, gt("source", { label: src.label || "", license: src.license || "" })].filter(Boolean).join("\n");
}

let seq = 0;
const ask = (q) => document.dispatchEvent(new CustomEvent("bird:ask", { detail: q }));

export function renderDiagram(w) {
  if (!w || !Array.isArray(w.nodes)) return null;
  const svg = buildSvg(w.nodes);
  if (!svg) return null;
  const uid = `dg-${++seq}`;
  svg.setAttribute("aria-labelledby", `${uid}-name`);
  svg.setAttribute("aria-describedby", `${uid}-alt`);
  svg.removeAttribute("width");
  svg.removeAttribute("height");
  svg.classList.add("dg-svg");
  const { w: vw } = viewSize(w);
  // a wide diagram keeps a readable size (text at 11 px at least): the figure scrolls sideways inside the card,
  // never the page; a long left-to-right chain is read by scrolling, not shrunk to a line
  if (vw > 560) svg.style.setProperty("min-width", `${Math.round(Math.min(vw * 0.85, 1800))}px`); // CSSOM: CSP-safe
  svg.style.setProperty("max-width", `${Math.round(Math.max(vw, 240) * 1.15)}px`);
  const n = Number(w.version) || 1;
  const hist = Array.isArray(w.history) ? w.history : [];
  const first = Math.max(1, n - hist.length);
  const versionsList = h(
    "ol",
    { class: "dg-versions", id: `${uid}-versions`, hidden: true },
    hist.map((s, i) =>
      h(
        "li",
        { class: "dg-version" },
        h("span", { class: "dg-version-name", text: `v${first + i} · ${String(s?.title || "").slice(0, 60)}` }),
        button("btn-ghost btn-small", "retry", gt("restore", { n: first + i }), () => ask(gt("restore.ask", { n: first + i })), {
          "data-act": "dg-restore",
        }),
      ),
    ),
  );
  const toggle = (list, show, hide, act) =>
    button(
      "btn-ghost btn-small",
      "down",
      show,
      (e) => {
        const open = list.hidden;
        list.hidden = !open;
        const b = e.currentTarget;
        b.setAttribute("aria-expanded", String(open));
        const label = b.querySelector(".btn-label");
        if (label) label.textContent = open ? hide : show;
      },
      { "aria-expanded": "false", "aria-controls": list.id, "data-act": act },
    );
  const outline = h(
    "ul",
    { class: "dg-outline", id: `${uid}-outline`, hidden: true },
    (w.outline || []).map((t) => h("li", { text: String(t) })),
  );
  const src = w.source || {};
  const notes = (w.notes || []).map((k) => gt(`note.${k}`)).filter((x) => !x.startsWith("note."));
  const kindName = String(w.kind || "");
  return h(
    "section",
    { class: "widget widget-diagram od-card", "aria-labelledby": `${uid}-name`, "data-widget": "diagram", "data-kind": kindName },
    h(
      "div",
      { class: "dg-head" },
      // the kind above the title, or « Schéma » when the title is the kind's own name (no « Logigramme » twice)
      h("h3", { class: "eyebrow widget-title", text: kindLabel(kindName) === w.title ? gt("title") : kindLabel(kindName) }),
      h("p", { class: "dg-name", id: `${uid}-name`, text: w.title || gt("title") }),
      n > 1 && h("span", { class: "dg-badge", text: gt("version", { n }) }),
    ),
    h("figure", { class: "dg-figure", tabindex: "0", "aria-label": w.title || gt("title") }, svg),
    h("p", { id: `${uid}-alt`, class: "sr-only", text: w.alt || "" }),
    notes.length > 0 && h("p", { class: "dg-notes muted", text: gt("notes", { list: notes.join(", ") }) }),
    h(
      "div",
      { class: "dg-actions" },
      button("btn-outline btn-small", "download", gt("svg"), () => download(`${fileName(w)}.svg`, "image/svg+xml",
        standaloneSvg(w)), { "data-act": "dg-svg" }),
      button("btn-outline btn-small", "download", gt("png"), () => exportPng(w, () => {}), { "data-act": "dg-png" }),
      button("btn-ghost btn-small", "copy", gt("copy"), () => copyText(w.code || "", gt("copied")), { "data-act": "dg-copy" }),
      button("btn-ghost btn-small", "download", gt("mmd"), () => download(`${fileName(w)}.mmd`, "text/plain", w.code || ""),
        { "data-act": "dg-mmd" }),
      toggle(outline, gt("outline.show"), gt("outline.hide"), "dg-outline"),
      hist.length > 0 && toggle(versionsList, gt("versions"), gt("versions.hide"), "dg-versions"),
    ),
    outline,
    versionsList,
    h(
      "footer",
      { class: "widget-source od-source dg-source" },
      gt("source", { label: src.label || "", license: src.license || "" }),
      src.syntax ? h("span", { class: "dg-syntax", text: ` · ${src.syntax}` }) : null,
    ),
  );
}

const KIND_LABELS = {
  fr: { flowchart: "Logigramme", orgchart: "Organigramme", sequence: "Diagramme de séquence", gantt: "Diagramme de Gantt", mindmap: "Carte mentale" },
  en: { flowchart: "Flowchart", orgchart: "Org chart", sequence: "Sequence diagram", gantt: "Gantt chart", mindmap: "Mind map" },
};
export function kindLabel(kind) {
  return KIND_LABELS[lang()][kind] || gt("title");
}

export const DIAGRAM_RENDER = { diagram: renderDiagram };
