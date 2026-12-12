// Shared pieces of the Academy widgets: a heading line, a result line, a source line, a strings picker.

import { h, icon, live, tr } from "../js/dom.js";

export { h, icon, live, tr };
export { button, clamp, fill, num, reduced, s } from "../js/dom.js";

/** strings(STR, lang)(key, ...args): a module's own FR/EN strings; a function value receives the arguments. */
export const strings = (STR, lang) => (key, ...args) => {
  const v = (STR[lang] && STR[lang][key]) ?? STR.fr[key] ?? key;
  return typeof v === "function" ? v(...args) : v;
};

/** el.append without the empty parts (append would write « null » for a missing prompt or illustration). */
export const add = (el, ...kids) => el.append(...kids.flat().filter((k) => k !== null && k !== undefined && k !== false));

/** The instruction above a widget. */
export const prompt = (text) => (text ? h("p", { class: "aw-prompt", text }) : null);

/** A line under a figure: « Source : publisher, year » linking to the source (opens outside the Academy). */
export function sourceLine(ctx, id, extra = "") {
  const src = ctx && ctx.sources && ctx.sources[id];
  if (!src) return null;
  const label = ctx.lang === "en" ? "Source:" : "Source :";
  return h("p", { class: "aw-source" }, `${label} `,
    h("a", { href: src.url, rel: "noopener noreferrer", text: `${src.publisher}, ${src.year}` }), extra ? ` · ${extra}` : "");
}

/** A line for a figure whose source is a URL of footprint-data.js. */
export function urlLine(lang, label, url) {
  return h("p", { class: "aw-source" }, `${lang === "en" ? "Source:" : "Source :"} `,
    h("a", { href: url, rel: "noopener noreferrer", text: label }));
}

/** A tag saying the figures are illustrative (never presented as measured). */
export const illustrative = (lang) =>
  h("p", { class: "aw-tag", text: lang === "en" ? "Illustrative figures" : "Chiffres illustratifs" });

/** Deterministic shuffle (so a page draws the same order every time, never the solved order). */
export function shuffled(list, seed = 7) {
  const out = [...list];
  let x = seed;
  for (let i = out.length - 1; i > 0; i--) {
    x = (x * 1103515245 + 12345) % 2147483648;
    const j = x % (i + 1);
    [out[i], out[j]] = [out[j], out[i]];
  }
  if (out.length > 1 && out.every((v, i) => v === list[i])) out.push(out.shift());
  return out;
}
