// Drawing card under an answer (draw_scene): a scene of Bird's vetted shapes, laid out and rendered by the harness
// (birds/harness/draw.py) as a tree of SVG nodes. The browser checks every tag and attribute against the same
// whitelist as the server and builds them with createElementNS (no innerHTML, no style attribute: CSP), so a
// drawing can never carry a script, a link or an outside picture. Light and dark through CSS classes (draw.css);
// the downloaded SVG and PNG carry the light colours the server wrote (w.css), inside the file only.
import { button, copyText, download, h, state } from "./core.js";

const NS = "http://www.w3.org/2000/svg";
const lang = () => (state.prefs.lang === "en" ? "en" : "fr");

export const DRAW_STRINGS = {
  fr: {
    title: "Dessin",
    role: "dessin",
    version: "Version {n}",
    versions: "Versions précédentes",
    "versions.hide": "Masquer les versions",
    restore: "Revenir à la version {n}",
    "restore.ask": "Reviens à la version {n} du dessin",
    svg: "Télécharger SVG",
    png: "PNG",
    copy: "Copier la description",
    copied: "Description copiée",
    items: "Ce que montre le dessin",
    dropped: "Pas de forme pour : {list}",
    source: "{label} — {license}",
    shapes: "Formes : {shapes}",
    "png.error": "Le PNG n'a pas pu être créé.",
  },
  en: {
    title: "Drawing",
    role: "drawing",
    version: "Version {n}",
    versions: "Earlier versions",
    "versions.hide": "Hide the versions",
    restore: "Go back to version {n}",
    "restore.ask": "Go back to version {n} of the drawing",
    svg: "Download SVG",
    png: "PNG",
    copy: "Copy the description",
    copied: "Description copied",
    items: "What the drawing shows",
    dropped: "No shape for: {list}",
    source: "{label} — {license}",
    shapes: "Shapes: {shapes}",
    "png.error": "The PNG could not be made.",
  },
};

export function dt(key, vars) {
  let s = DRAW_STRINGS[lang()][key] ?? DRAW_STRINGS.fr[key] ?? key;
  for (const [k, v] of Object.entries(vars || {})) s = s.replaceAll(`{${k}}`, String(v));
  return s;
}

// ------------------------------------------------------------------ the whitelist (birds/harness/draw.py TAGS, ATTRS)

export const TAGS = new Set(["svg", "g", "path", "circle", "ellipse", "rect", "line", "polygon", "text", "title", "desc",
  // the styles' paper and pencil: static filters of fixed values (no href, no image), applied from the stylesheet
  "defs", "filter", "feTurbulence", "feDisplacementMap", "feColorMatrix", "feComposite", "feGaussianBlur"]);
export const ATTRS = new Set([
  "class", "d", "cx", "cy", "r", "rx", "ry", "x", "y", "width", "height", "x1", "y1", "x2", "y2", "points",
  "transform", "stroke-width", "font-size", "text-anchor", "viewBox", "role", "focusable", "xmlns",
  "id", "type", "baseFrequency", "numOctaves", "seed", "in", "in2", "result", "scale", "xChannelSelector",
  "yChannelSelector", "values", "operator", "stdDeviation",
]);
const BAD_VALUE = /url\s*\(|javascript:|[<>"]/i;
const FX_ID = /^dr-fx-[a-z]+$/;
// the only reference a drawing's stylesheet may hold: one of its own filters (« url(#dr-fx-crayon) »), inside the file
const LOCAL_FX = /url\(#dr-fx-[a-z]+\)/g;

/** Every node a [tag, {attrs}, ...children] of the whitelist (strings are text); false on anything else. */
export function checkNodes(node, depth = 0) {
  if (typeof node === "string") return node.length <= 400;
  if (depth > 12 || !Array.isArray(node) || node.length < 2 || !TAGS.has(node[0])) return false;
  const attrs = node[1];
  if (!attrs || typeof attrs !== "object" || Array.isArray(attrs)) return false;
  for (const [k, v] of Object.entries(attrs)) {
    if (!ATTRS.has(k) || typeof v !== "string" || BAD_VALUE.test(v) || (k === "xmlns" && v !== NS)) return false;
    if (k === "id" && !FX_ID.test(v)) return false;
  }
  return node.slice(2).every((c) => checkNodes(c, depth + 1));
}

/** The node tree with each silhouette's ink underlay (« dr-u »: the shapes again, under the fill), as the server's
 * own file writer does (birds/harness/draw.py to_svg); the card is sent without them, half the weight. */
export function expand(node) {
  if (typeof node === "string" || !Array.isArray(node)) return node;
  const kids = node.slice(2).flatMap((c) => {
    const k = expand(c);
    if (Array.isArray(k) && k[0] === "g" && String(k[1].class || "").split(" ").includes("dr-u"))
      return [["g", { class: "dr-ou" }, ...k.slice(2)], ["g", { ...k[1], class: k[1].class.replace(" dr-u", "") }, ...k.slice(2)]];
    return [k];
  });
  return [node[0], node[1], ...kids];
}

/** The DOM element of a checked node tree (createElementNS; text through text nodes, never parsed). */
export function buildSvg(node, doc = typeof document !== "undefined" ? document : null) {
  if (!doc || !checkNodes(node)) return null;
  node = expand(node);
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
  const nodes = expand(w.nodes);
  // CSS of the server's own rules (draw.py standalone_css): never markup, and never a reference out of the file (a
  // card kept in a conversation is the app's data, not re-checked by the server: no url(), @import or escapes)
  let css = String(w.css || "").replace(/[<&]/g, "");
  if (/url\s*\(|@import|\\|expression\s*\(|image-set|src\s*\(/i.test(css.replace(LOCAL_FX, ""))) css = "";
  const one = (n) => {
    if (typeof n === "string") return esc(n);
    let a = Object.entries(n[1]).filter(([k]) => k !== "xmlns").map(([k, v]) => ` ${k}="${esc(v)}"`).join("");
    let inner = n.slice(2).map(one).join("");
    if (n[0] === "svg") {
      a = ` xmlns="${NS}" width="800" height="600"` + a;
      inner = `<style>${css}</style>` + inner;
    }
    return inner ? `<${n[0]}${a}>${inner}</${n[0]}>` : `<${n[0]}${a}/>`;
  };
  return '<?xml version="1.0" encoding="UTF-8"?>\n' + one(nodes);
}

export function fileName(w) {
  const base = String(w.title || dt("title"))
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/[^\w-]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 60);
  return `${base || "dessin"}${w.version > 1 ? `-v${w.version}` : ""}`;
}

/** PNG at 1600 × 1200 from the same standalone SVG (a same-origin blob drawn on a canvas, as chart.js does). */
export function exportPng(w, onError = () => {}) {
  const text = standaloneSvg(w);
  if (!text) return onError();
  const url = URL.createObjectURL(new Blob([text], { type: "image/svg+xml" }));
  const img = new Image();
  img.onload = () => {
    const canvas = document.createElement("canvas");
    canvas.width = 1600;
    canvas.height = 1200;
    const g = canvas.getContext("2d");
    g.fillStyle = "#ffffff";
    g.fillRect(0, 0, 1600, 1200);
    g.drawImage(img, 0, 0, 1600, 1200);
    URL.revokeObjectURL(url);
    canvas.toBlob((blob) => (blob ? download(`${fileName(w)}.png`, "image/png", blob) : onError()), "image/png");
  };
  img.onerror = () => {
    URL.revokeObjectURL(url);
    onError();
  };
  img.src = url;
}

/** The card as plain text (copy, conversation export): its title, the description, source and licence. */
export function drawText(w) {
  const src = w.source || {};
  return [
    `${dt("title")} — ${w.title || ""}${w.version > 1 ? ` (${dt("version", { n: w.version })})` : ""}`,
    w.alt || "",
    dt("source", { label: src.label || "", license: src.license || "" }),
  ]
    .filter(Boolean)
    .join("\n");
}

let seq = 0;
const ask = (q) => document.dispatchEvent(new CustomEvent("bird:ask", { detail: q }));

export function renderDraw(w) {
  if (!w || !Array.isArray(w.nodes)) return null;
  const svg = buildSvg(w.nodes);
  if (!svg) return null;
  const uid = `draw-${++seq}`;
  svg.setAttribute("aria-labelledby", `${uid}-name`);
  svg.setAttribute("aria-describedby", `${uid}-alt`);
  svg.classList.add("draw-svg");
  const n = Number(w.version) || 1;
  const hist = Array.isArray(w.history) ? w.history : [];
  // the card keeps the last versions only (birds/harness/draw.py widget): the first one kept is not always version 1
  const first = Math.max(1, n - hist.length);
  const versionsList = h(
    "ol",
    { class: "draw-versions", id: `${uid}-versions`, hidden: true },
    hist.map((s, i) =>
      h(
        "li",
        { class: "draw-version" },
        h("span", { class: "draw-version-name", text: `v${first + i} · ${String(s?.title || "").slice(0, 60)}` }),
        button("btn-ghost btn-small", "retry", dt("restore", { n: first + i }), () => ask(dt("restore.ask", { n: first + i })), {
          "data-act": "draw-restore",
        }),
      ),
    ),
  );
  const toggle =
    hist.length > 0 &&
    button(
      "btn-ghost btn-small draw-versions-toggle",
      "down",
      dt("versions"),
      (e) => {
        const open = versionsList.hidden;
        versionsList.hidden = !open;
        const b = e.currentTarget;
        b.setAttribute("aria-expanded", String(open));
        const label = b.querySelector(".btn-label");
        if (label) label.textContent = open ? dt("versions.hide") : dt("versions");
      },
      { "aria-expanded": "false", "aria-controls": `${uid}-versions`, "data-act": "draw-versions" },
    );
  const src = w.source || {};
  const dropped = (w.dropped || []).filter(Boolean);
  return h(
    "section",
    { class: "widget widget-draw od-card", "aria-labelledby": `${uid}-name`, "data-widget": "draw" },
    h(
      "div",
      { class: "draw-head" },
      h("h3", { class: "eyebrow widget-title", text: dt("title") }),
      h("p", { class: "draw-name", id: `${uid}-name`, text: w.title || dt("title") }),
      n > 1 && h("span", { class: "draw-badge", text: dt("version", { n }) }),
    ),
    h("figure", { class: "draw-figure" }, svg),
    h("p", { id: `${uid}-alt`, class: "sr-only", text: w.alt || "" }),
    Array.isArray(w.items) &&
      w.items.length > 0 &&
      h(
        "div",
        { class: "sr-only" },
        h("p", { text: dt("items") }),
        h("ul", {}, w.items.map((t) => h("li", { text: String(t) }))),
      ),
    dropped.length > 0 && h("p", { class: "draw-dropped muted", text: dt("dropped", { list: dropped.join(", ") }) }),
    h(
      "div",
      { class: "draw-actions" },
      button("btn-outline btn-small", "download", dt("svg"), () => download(`${fileName(w)}.svg`, "image/svg+xml",
        standaloneSvg(w)), { "data-act": "draw-svg" }),
      button("btn-outline btn-small", "download", dt("png"), () => exportPng(w, () => {}), { "data-act": "draw-png" }),
      button("btn-ghost btn-small", "copy", dt("copy"), () => copyText(w.alt || drawText(w), dt("copied")), {
        "data-act": "draw-copy",
      }),
      toggle,
    ),
    versionsList,
    h(
      "footer",
      { class: "widget-source od-source draw-source" },
      dt("source", { label: src.label || "", license: src.license || "" }),
    ),
  );
}

export const DRAW_RENDER = { draw: renderDraw };
