// A connector's logo as a tile (docs/MCP.md « Logos de la bibliothèque »), for the Studio's library and the chat's
// « Connecteur » card. The logos are files Bird serves itself (static/connectors/icons, sanitized at build time by
// scripts/connector_icons.py): the browser never contacts a third party (CSP). A glyph (one colour) is a mask painted in
// the brand's colour, its contrast checked for the light and the dark theme; a full-colour logo sits on a white plate;
// a publisher without a logo gets its monogram on a tint of its own. Decorative: the name is always written beside it.
// The colour logic is pure (tests/js/connector-tile.test.mjs); nothing here touches the page before tile() is called.

export const ICON_FILE = /^(si|logos|lobe|tsvg|site)-[a-z0-9][a-z0-9-]{0,56}\.(svg|png|webp)$/;
const HEX = /^[0-9A-Fa-f]{6}$/;
// the monograms' tints: calm, distinct hues that keep a 3:1 contrast on both themes once adjusted
export const PALETTE = ["2563EB", "7C3AED", "0D9488", "16A34A", "D97706", "DB2777", "0284C7", "4F46E5", "EA580C", "0891B2", "65A30D", "C026D3"];
const LIGHT_SURFACE = [255, 255, 255];
const DARK_SURFACE = [20, 20, 24]; // --surface of the dark theme (#141418)
export const MIN_CONTRAST = 3; // WCAG 1.4.11, a graphical object against what is next to it

/** The icon of a catalogue entry as the page may draw it, or null (a file name of Bird's own directory only). */
export function cleanIcon(icon) {
  if (!icon || typeof icon !== "object" || !ICON_FILE.test(String(icon.file || ""))) return null;
  const kind = icon.kind === "glyph" && /\.svg$/.test(icon.file) ? "glyph" : icon.kind === "image" ? "image" : "";
  if (!kind) return null;
  return { file: icon.file, kind, color: kind === "glyph" && HEX.test(String(icon.color || "")) ? icon.color.toUpperCase() : "" };
}

const rgbOf = (hex) => [0, 2, 4].map((i) => parseInt(hex.slice(i, i + 2), 16));
const hexOf = (rgb) => rgb.map((v) => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, "0")).join("").toUpperCase();
const mix = (a, b, t) => a.map((v, i) => v + (b[i] - v) * t); // t of b into a

/** WCAG relative luminance of an [r, g, b]. */
export function luminance(rgb) {
  const [r, g, b] = rgb.map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** WCAG contrast ratio of two colours, as hex strings or [r, g, b]. */
export function contrast(a, b) {
  const [la, lb] = [a, b].map((c) => luminance(typeof c === "string" ? rgbOf(c.replace("#", "")) : c));
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

const saturation = (rgb) => {
  const max = Math.max(...rgb) / 255;
  const min = Math.min(...rgb) / 255;
  const l = (max + min) / 2;
  return max === min ? 0 : (max - min) / (1 - Math.abs(2 * l - 1));
};

/** The tile's colours for a brand colour: {light: {fg, bg}, dark: {fg, bg}} as #hex, the glyph moved towards black
 *  (light theme) or white (dark theme) until it stands out of its tinted tile at 3:1 at least; null for a grey, black
 *  or white brand, drawn in the theme's own ink on a neutral tile. */
export function tileColors(hex) {
  if (!HEX.test(String(hex || ""))) return null;
  const brand = rgbOf(hex);
  if (saturation(brand) < 0.2 || luminance(brand) < 0.02 || luminance(brand) > 0.9) return null;
  const side = (surface, towards, tint) => {
    const bg = mix(surface, brand, tint);
    let fg = brand;
    for (let i = 0; i < 20 && contrast(fg, bg) < MIN_CONTRAST + 0.2; i++) fg = mix(fg, towards, 0.12);
    return { fg: `#${hexOf(fg)}`, bg: `#${hexOf(bg)}` };
  };
  return { light: side(LIGHT_SURFACE, [0, 0, 0], 0.12), dark: side(DARK_SURFACE, [255, 255, 255], 0.16) };
}

/** A monogram's tint, the same for a publisher every time (a hash of its name into the palette). */
export function monogramColor(name) {
  let h = 2166136261;
  for (const ch of String(name || "")) h = Math.imul(h ^ ch.codePointAt(0), 16777619) >>> 0;
  return PALETTE[h % PALETTE.length];
}

/** The letters of a monogram: the catalogue's, else the name's first letters. */
export const lettersOf = (c) => (String(c?.monogram || "").match(/^[A-Za-z0-9]{1,3}$/) ? c.monogram : String(c?.name || "M").replace(/[^\p{L}\p{N}]/gu, "").slice(0, 2) || "M");

/** The address of an icon file, beside this module (so it is versioned with it, static/v/<version>/…). */
export const iconUrl = (file, base = import.meta.url) => new URL(`./connectors/icons/${file}`, base).href;

let sheet = null;
/** The tiles' style sheet, loaded once, with the first module that draws one. */
export function styled() {
  if (sheet) return sheet;
  sheet = new Promise((done) => {
    const href = new URL("./connector-tile.css", import.meta.url).href;
    if (document.querySelector(`link[href="${href}"]`)) return done();
    const link = Object.assign(document.createElement("link"), { rel: "stylesheet", href });
    link.onload = link.onerror = () => done();
    document.head.append(link);
  });
  return sheet;
}

const paint = (el, colors) => {
  if (!colors) return;
  el.classList.add("is-tinted");
  el.style.setProperty("--ct-fg-l", colors.light.fg); // CSSOM: no inline style attribute is parsed (CSP)
  el.style.setProperty("--ct-bg-l", colors.light.bg);
  el.style.setProperty("--ct-fg-d", colors.dark.fg);
  el.style.setProperty("--ct-bg-d", colors.dark.bg);
};

function monogram(el, c) {
  el.className = el.className.replace(/\bis-(glyph|image|tinted)\b/g, "").trim();
  el.classList.add("is-mono");
  el.replaceChildren(document.createTextNode(lettersOf(c)));
  paint(el, tileColors(monogramColor(c?.publisher || c?.name)));
}

/** The tile of a connector ({icon?, monogram?, name, publisher?}), ``size`` s (32 px), m (40 px) or l (56 px).
 *  The picture loads lazily; if it cannot be read, the monogram takes its place. */
export function tile(c, { size = "m" } = {}) {
  styled();
  const el = document.createElement("span");
  el.className = `ctile ctile-${size}`;
  el.setAttribute("aria-hidden", "true");
  const icon = cleanIcon(c?.icon);
  if (!icon) {
    monogram(el, c);
    return el;
  }
  const src = iconUrl(icon.file);
  if (icon.kind === "image") {
    el.classList.add("is-image");
    const img = Object.assign(document.createElement("img"), { src, alt: "", loading: "lazy", decoding: "async", draggable: false });
    img.addEventListener("error", () => monogram(el, c), { once: true });
    el.append(img);
    return el;
  }
  el.classList.add("is-glyph");
  const glyph = document.createElement("span");
  glyph.className = "ctile-glyph";
  glyph.style.setProperty("--ct-src", `url("${src}")`);
  el.append(glyph);
  paint(el, tileColors(icon.color));
  // a mask that cannot load draws nothing: the same file read as a picture says so, and the monogram comes back
  const probe = new Image();
  probe.addEventListener("error", () => monogram(el, c), { once: true });
  probe.src = src;
  return el;
}
