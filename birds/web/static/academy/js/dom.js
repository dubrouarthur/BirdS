// Bird Academy: DOM helpers. Every text goes through textContent (never innerHTML): course data is never markup.

const SVG = "http://www.w3.org/2000/svg";

function build(el, attrs, kids) {
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") el.setAttribute("class", v);
    else if (k === "text") el.textContent = v;
    else if (k === "on") for (const [ev, fn] of Object.entries(v)) el.addEventListener(ev, fn);
    else if (k === "data") for (const [dk, dv] of Object.entries(v)) el.dataset[dk] = dv;
    else if (k === "style") for (const [sk, sv] of Object.entries(v)) el.style.setProperty(sk, sv);
    else if (k in el && typeof v !== "string" && k !== "role") el[k] = v;
    else el.setAttribute(k, v === true ? "" : String(v));
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}

/** h("p", {class: "x"}, "text", child…) */
export const h = (tag, attrs, ...kids) => build(document.createElement(tag), attrs, kids);
/** The same in the SVG namespace (attributes always set as attributes). */
export function s(tag, attrs, ...kids) {
  const el = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "text") el.textContent = v;
    else if (k === "on") for (const [ev, fn] of Object.entries(v)) el.addEventListener(ev, fn);
    else if (k === "style") for (const [sk, sv] of Object.entries(v)) el.style.setProperty(sk, String(sv)); // CSSOM: allowed by the CSP
    else el.setAttribute(k, String(v));
  }
  for (const kid of kids.flat(Infinity)) if (kid !== null && kid !== undefined && kid !== false) el.append(kid);
  return el;
}

/** A translated value { fr, en } in `lang` (a plain string is returned as it is). */
export const tr = (v, lang) => (typeof v === "string" ? v : (v && (v[lang] ?? v.fr)) || "");

/** A polite live region inside `host`; returns say(message). */
export function live(host) {
  const region = h("p", { class: "ac-sr", "aria-live": "polite", role: "status" });
  host.append(region);
  return (msg) => {
    region.textContent = "";
    window.setTimeout(() => (region.textContent = msg), 30);
  };
}

export const reduced = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;

export function num(v, lang, digits = 0) {
  return new Intl.NumberFormat(lang === "en" ? "en-GB" : "fr-FR", {
    maximumFractionDigits: digits,
    minimumFractionDigits: 0,
  }).format(v);
}

/** A small inline icon (stroke, currentColor), decorative. */
export function icon(name) {
  const paths = {
    check: "M4.5 10.5l3.5 3.5 7.5-8",
    cross: "M5.5 5.5l9 9M14.5 5.5l-9 9",
    arrow: "M4 10h12M11 5l5 5-5 5",
    back: "M16 10H4M9 5l-5 5 5 5",
    clock: "M10 5.5V10l3 2M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14z",
    book: "M4 4.5h5a2 2 0 0 1 2 2V16a2 2 0 0 0-2-2H4zM16 4.5h-5",
    sun: "M10 6.5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7zM10 2v2M10 16v2M2 10h2M16 10h2M4.3 4.3l1.4 1.4M14.3 14.3l1.4 1.4M4.3 15.7l1.4-1.4M14.3 5.7l1.4-1.4",
    moon: "M16.5 12.5A7 7 0 0 1 7.5 3.5a7 7 0 1 0 9 9z",
    link: "M8.5 11.5l3-3M7 9l-1.5 1.5a2.5 2.5 0 0 0 3.5 3.5L10.5 12.5M13 11l1.5-1.5A2.5 2.5 0 0 0 11 6L9.5 7.5",
    print: "M6 7V3.5h8V7M6 14H4.5V8h11v6H14M6 11.5h8V17H6z",
    download: "M10 3.5v9M6 9l4 4 4-4M4 16.5h12",
    spark: "M10 3l1.6 4.4L16 9l-4.4 1.6L10 15l-1.6-4.4L4 9l4.4-1.6z",
    external: "M8 5H4.5v10.5H15V12M11 4h5v5M16 4l-7 7",
    lock: "M6 9V7a4 4 0 0 1 8 0v2M5 9h10v8H5z",
  };
  return s("svg", { class: "ac-icon", viewBox: "0 0 20 20", "aria-hidden": "true", focusable: "false" },
    s("path", { d: paths[name] || paths.spark }));
}

/** el.replaceChildren without the empty parts (a missing optional child would be written « null »). */
export function fill(el, ...kids) {
  el.replaceChildren(...kids.flat(Infinity).filter((k) => k !== null && k !== undefined && k !== false));
  return el;
}

/** A button. */
export const button = (label, on, attrs = {}) =>
  h("button", { type: "button", class: "ac-btn", ...attrs, on: { click: on } }, label);

/** Clamp a number. */
export const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
