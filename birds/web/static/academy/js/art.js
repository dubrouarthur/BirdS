// Bird Academy: the needle-felted wool illustrations (static/academy/img/manifest.json, docs/ACADEMY.md § 8). An
// illustration still to generate is drawn with its stand-in until its file lands in the manifest.

import { h } from "./dom.js";

let manifest = { images: [], pending_generation: [], credit: {} };
const byName = new Map();
const IMG = new URL("../img/", import.meta.url);

export async function loadArt() {
  try {
    const r = await fetch(new URL("manifest.json", IMG));
    if (r.ok) manifest = await r.json();
  } catch {
    /* offline without cache: pages draw without illustrations */
  }
  for (const i of manifest.images || []) byName.set(i.name, i);
  for (const p of manifest.pending_generation || [])
    if (!byName.has(p.name) && byName.has(p.stand_in)) byName.set(p.name, byName.get(p.stand_in));
}

export const credit = (lang) => (manifest.credit && manifest.credit[lang]) || "";
export const has = (name) => byName.has(name);
export const entry = (name) => byName.get(name) || null;

/** The image for `name`: both sizes in srcset when there are two; `alt` "" when decorative. */
export function art(name, { lang = "fr", decorative = true, eager = false, cls = "", sizes } = {}) {
  const e = byName.get(name);
  if (!e) return null;
  const files = [...e.files].sort((a, b) => a.width - b.width);
  const small = files[0];
  const img = h("img", {
    class: `ac-art ${cls} ${e.background === "scene" ? "is-scene" : ""}`.trim(),
    src: new URL(small.file, IMG).href,
    width: small.width,
    height: small.height,
    alt: decorative ? "" : (e.alt && e.alt[lang]) || "",
    loading: eager ? "eager" : "lazy",
    decoding: "async",
  });
  if (files.length > 1) {
    img.srcset = files.map((f) => `${new URL(f.file, IMG).href} ${f.width}w`).join(", ");
    img.sizes = sizes || "(max-width: 700px) 92vw, 560px";
  }
  return img;
}

/** The largest file of an illustration (the certificate's PNG draws it). */
export function largest(name) {
  const e = byName.get(name);
  if (!e) return null;
  const f = [...e.files].sort((a, b) => b.width - a.width)[0];
  return { url: new URL(f.file, IMG).href, width: f.width, height: f.height };
}
