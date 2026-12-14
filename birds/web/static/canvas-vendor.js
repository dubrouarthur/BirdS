// Offline Three.js (MIT, scripts/vendor_three.mjs). The frame resolves bird-vendor: module URLs to blobs.
import { THREE_FILES } from "./vendor/three/manifest.js";

export const VENDOR_BASE = "/static/vendor/three/";
export const GLOBAL_SPEC = "three:global";
const HOSTS =
  "(?:https?:)?//(?:unpkg\\.com|cdn\\.jsdelivr\\.net/npm|esm\\.sh|cdn\\.skypack\\.dev|ga\\.jspm\\.io/npm:|jspm\\.dev|" +
  "cdn\\.esm\\.sh|esm\\.run|cdnjs\\.cloudflare\\.com/ajax/libs)/";
const VER = "(?:@[\\w.^~+-]*)?";
// a module address of three or one of its addons → its bare specifier
const CORE_URL = new RegExp(
  `${HOSTS}three${VER}(?:/build/three\\.module(?:\\.min)?\\.js|/\\+esm)?(?:\\?[^"'\\s]*)?(?=["'])|` +
    `(?:https?:)?//cdn\\.jsdelivr\\.net/gh/mrdoob/three\\.js${VER}/build/three\\.module(?:\\.min)?\\.js(?=["'])`,
  "g",
);
const ADDON_URL = new RegExp(
  `(?:${HOSTS}three${VER}|(?:https?:)?//cdn\\.jsdelivr\\.net/gh/mrdoob/three\\.js${VER})/(?:examples/jsm|addons)/` +
    `([\\w./-]+?)(?:\\.js)?(?:\\?[^"'\\s]*)?(?=["'])`,
  "g",
);
const BARE_EXAMPLES = /(["'])three\/examples\/jsm\/([\w./-]+?)(?:\.js)?\1/g;
const LIL_URL = new RegExp(`${HOSTS}lil-gui${VER}(?:/[^"'\\s]*)?(?=["'])`, "g");
// the classic scripts: three.min.js (window.THREE) and the old examples/js addons it carries
const GLOBAL_SRC = /^(?:https?:)?\/\/[^"'\s]*\/three(?:\.js)?(?:@[\w.^~+-]*)?\/(?:r\d+\/|build\/)?three(?:\.min)?\.js(?:\?.*)?$/i;
const LOCAL = /^\/?(?:[\w.-]+\/)*three\.min\.js(?:[?#].*)?$/i;
const OLD_ADDON =
  /^(?:https?:)?\/\/[^"'\s]*\/three(?:\.js)?(?:@[\w.^~+-]*)?\/examples\/js\/(?:controls|postprocessing|shaders|math|geometries|objects|misc|utils)\/(\w+)\.js(?:\?.*)?$/i;
export const GLOBAL_ADDONS = new Set([
  "OrbitControls", "MapControls", "PointerLockControls", "TrackballControls", "FirstPersonControls", "FlyControls",
  "DragControls", "EffectComposer", "RenderPass", "ShaderPass", "UnrealBloomPass", "OutputPass", "CopyShader",
  "LuminosityHighPassShader", "ImprovedNoise", "SimplexNoise", "RoundedBoxGeometry", "Sky", "GPUComputationRenderer",
  "BufferGeometryUtils",
]); // prettier-ignore

/** A classic `<script src>` Bird replaces with its own copy (three.min.js, an old addon its global build holds). */
export function vendoredScript(src) {
  const u = String(src || "").trim();
  const old = OLD_ADDON.exec(u);
  return LOCAL.test(u) || GLOBAL_SRC.test(u) || (!!old && GLOBAL_ADDONS.has(old[1]));
}

const ALIAS = { "lil-gui": "three/addons/libs/lil-gui.module.min.js" };
const known = (spec) => Object.hasOwn(THREE_FILES, spec);
const addonSpec = (path) => {
  const p = `three/addons/${path}`;
  return known(p) || known(`${p}.js`) ? (known(p) ? p : `${p}.js`) : `${p.endsWith(".js") ? p : `${p}.js`}`;
};

/** Module addresses in a text (inside quotes) → bare specifiers. */
function rewrite(text) {
  return text
    .replace(CORE_URL, "three")
    .replace(ADDON_URL, (all, p) => addonSpec(p))
    .replace(BARE_EXAMPLES, (all, q, p) => `${q}${addonSpec(p)}${q}`)
    .replace(LIL_URL, ALIAS["lil-gui"]);
}

/** The address (a CDN URL, a bare name) a page imports, as Bird's specifier, or null if it is not three. */
export function specOf(address) {
  const a = String(address || "").trim();
  if (Object.hasOwn(ALIAS, a)) return ALIAS[a];
  if (a === "three" || known(a)) return a;
  const m = /^three\/(?:examples\/jsm|addons)\/([\w./-]+?)(?:\.js)?$/.exec(a);
  if (m) return addonSpec(m[1]);
  const r = rewrite(`"${a}"`).slice(1, -1);
  return r === "three" || r.startsWith("three/addons/") ? r : null;
}

/** Every spec ``specs`` need, their own imports followed. */
export function closure(specs) {
  const out = new Set();
  const todo = [...specs];
  while (todo.length) {
    const s = todo.pop();
    if (out.has(s) || !known(s)) continue;
    out.add(s);
    todo.push(...THREE_FILES[s][1]);
  }
  return [...out].sort();
}

const IMPORT_MAP = /<script\b[^>]*\btype\s*=\s*["']?importmap["']?[^>]*>([\s\S]*?)<\/script\s*>/gi;
const QUOTED_SPEC = /(["'])(three(?:\/addons\/[\w./-]+)?|lil-gui)\1/g;

// The same classic build for preview and ZIP. Keep inline code, comments and module scripts intact.
export function classicThree(html, replacement, supplied) {
  let global = false;
  const dropped = [];
  const text = html.replace(
    /<!--[\s\S]*?-->|<script\b([^>]*)>([\s\S]*?)<\/script\s*>/gi,
    (tag, attrs, body) => {
      if (!attrs || body.trim() || /\stype\s*=\s*["']?module/i.test(attrs)) return tag;
      const m = attrs.match(/\ssrc\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))/i);
      if (!m) return tag;
      const src = (m[1] ?? m[2] ?? m[3]).trim();
      if (GLOBAL_SRC.test(src) || (LOCAL.test(src) && !supplied?.(src))) {
        if (global) return "";
        global = true;
        return replacement;
      }
      const old = OLD_ADDON.exec(src);
      if (old && GLOBAL_ADDONS.has(old[1])) {
        dropped.push(old[1]);
        return "";
      }
      return tag;
    },
  );
  return { text, global, dropped };
}

export function vendorize(html) {
  const raw = String(html || "");
  if (!/three|lil-gui/i.test(raw)) return { html: raw, specs: [], global: false, missing: [] };
  const { text, global, dropped } = classicThree(raw, `<script data-bird-vendor="${GLOBAL_SPEC}"></script>`);
  let s = text;
  // the page's own import maps (read before the addresses are rewritten): their three entries become Bird's, the
  // others are kept as written (an online library: the preview names it, it loads once the page is published)
  const extra = {};
  const offline = [];
  s = s.replace(IMPORT_MAP, (tag, body) => {
    let map;
    try {
      map = JSON.parse(body);
    } catch {
      return tag;
    }
    for (const [k, v] of Object.entries(map?.imports || {})) {
      const spec = specOf(v);
      if (k.endsWith("/")) {
        if (!spec && !/three|lil-gui/.test(String(v))) extra[k] = v; // « three/addons/ »: every file is Bird's
        continue;
      }
      if (spec) {
        if (k !== spec) extra[k] = spec; // « OrbitControls » → its file
      } else if (k !== "three") {
        extra[k] = v;
        if (/^(?:https?:)?\/\//i.test(String(v))) offline.push(k);
      }
    }
    return "";
  });
  s = rewrite(s);
  const wanted = new Set();
  for (const m of s.matchAll(QUOTED_SPEC)) wanted.add(ALIAS[m[2]] || m[2]);
  for (const v of Object.values(extra)) if (v === "three" || String(v).startsWith("three/")) wanted.add(v);
  const missing = [...wanted].filter((x) => !known(x));
  const specs = closure([...wanted].filter(known));
  const imports = {};
  for (const sp of specs) imports[sp] = `bird-vendor:${sp}`;
  if (specs.includes(ALIAS["lil-gui"])) imports["lil-gui"] = `bird-vendor:${ALIAS["lil-gui"]}`;
  for (const [k, v] of Object.entries(extra)) imports[k] = known(v) ? `bird-vendor:${v}` : v;
  if (Object.keys(imports).length) {
    // first in the document (an import map must come before any module), after the doctype (never quirks mode)
    const map = `<script type="importmap" data-bird-vendor="map">${JSON.stringify({ imports })}</script>`;
    const at = s.match(/<head\b[^>]*>/i) || s.match(/<html\b[^>]*>/i) || s.match(/^\s*<!doctype[^>]*>/i);
    s = at ? s.slice(0, at.index + at[0].length) + map + s.slice(at.index + at[0].length) : map + s;
  }
  return { html: s, specs, global, missing, dropped, offline };
}
