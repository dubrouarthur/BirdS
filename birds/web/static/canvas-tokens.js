// The design tokens of a deck or a document (birds/canvas/tokens.py) on the canvas's paper: the brand's colours and
// fonts a design edit set (« violet #6D28D9 et police Poppins »). The server sends them resolved (doc.look.vars: the
// same values the .pptx and .docx get); this file only sets them, with CSSOM (el.style.setProperty: the app's CSP
// forbids inline style attributes, not CSSOM), on the elements that carry the theme class (.cv-body, .cv-dthumb,
// .cv-print, the presentation stage). Loaded on first need, with canvas-fonts.css only when a font is named.

const VAR = /^--[a-z][\w-]{0,30}$/;
// a colour, a font stack or a number: nothing that could close the declaration or load anything
const VALUE = /^(?:#[0-9a-f]{6}|[\d.]{1,6}(?:px)?|(?:"[A-Za-z0-9 ]{1,40}"|[A-Za-z0-9 -]{1,40})(?:,\s*(?:"[A-Za-z0-9 ]{1,40}"|[A-Za-z0-9 -]{1,40})){0,5})$/i;

/** The look that applies to this document: its tokens resolved for the theme it shows, else null. */
export function lookOf(doc) {
  const look = doc?.look;
  if (!look || typeof look !== "object" || !look.vars) return null;
  // a theme picked by hand afterwards: the tokens were made for another one (canvas.js drops them then)
  if ((look.theme || "corporate") !== (doc.theme || "corporate")) return null;
  return look;
}

/** Set the document's variables on `el` (the element with the cvt-* class). Returns whether anything was set. */
export function apply(el, doc) {
  const look = lookOf(doc);
  if (!el || !look) return false;
  let n = 0;
  for (const [k, v] of Object.entries(look.vars)) {
    if (!VAR.test(k) || typeof v !== "string" || !VALUE.test(v)) continue;
    el.style.setProperty(k, v);
    n += 1;
  }
  if (!n) return false;
  el.classList.add("has-tokens");
  if (look.vars["--deck-sans"]) el.classList.add("has-font");
  if (look.vars["--t-space"]) el.classList.add(`cv-${Number(look.vars["--t-space"]) > 1 ? "airy" : "compact"}`);
  if (Array.isArray(look.fonts) && look.fonts.length) fonts();
  return true;
}

/** The variables `from` carries, set on `to` (the presentation stage copies the panel's slides). */
export function copy(from, to) {
  if (!from || !to) return;
  for (let i = 0; i < from.style.length; i += 1) {
    const k = from.style[i];
    if (VAR.test(k)) to.style.setProperty(k, from.style.getPropertyValue(k));
  }
  for (const c of ["has-tokens", "has-font", "cv-airy", "cv-compact"]) if (from.classList.contains(c)) to.classList.add(c);
}

let linked = false;
/** canvas-fonts.css (the bundled OFL fonts), once, same origin. */
export function fonts() {
  if (linked || typeof document === "undefined") return;
  linked = true;
  const href = new URL("./canvas-fonts.css", import.meta.url).href;
  if (document.querySelector(`link[href="${href}"]`)) return;
  document.head.append(Object.assign(document.createElement("link"), { rel: "stylesheet", href }));
}
