// The libraries Bird serves to the code canvas's preview (docs/CANVAS.md § 20): three.js and its addons (MIT,
// vendor/three/, scripts/vendor_three.mjs). The preview frame has no network; a page written the usual way —
// `import * as THREE from "three"`, an import map to unpkg / jsDelivr / esm.sh, or `<script src=".../three.min.js">`
// — gets Bird's own copies instead: the addresses are rewritten to bare specifiers, one import map is put first
// (its addresses « bird-vendor:<spec> », turned into blob: URLs inside the frame), and a classic three.min.js becomes
// Bird's global build. Nothing is ever requested from a CDN; what Bird does not have is named in the console.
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
  return GLOBAL_SRC.test(u) || (!!old && GLOBAL_ADDONS.has(old[1]));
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

/**
 * The page with three.js resolved to Bird's copies: {html, specs (module files to send), global (Bird's classic
 * three.min.js wanted), missing: [specs a page imports that Bird does not carry]}. ``html`` is unchanged when the page
 * does not use three.
 */
export function vendorize(html) {
  let s = String(html || "");
  if (!/three|lil-gui/i.test(s)) return { html: s, specs: [], global: false, missing: [] };
  let global = false;
  const dropped = [];
  // classic scripts: three.min.js → Bird's global build (window.THREE with the usual addons); an old addon it holds
  // goes, one it does not hold stays (the preview names it offline)
  s = s.replace(
    /<script\b([^>]*?)\bsrc\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))([^>]*)>\s*<\/script\s*>/gi,
    (tag, a1, s1, s2, s3, a2) => {
      const src = (s1 ?? s2 ?? s3 ?? "").trim();
      if (/\btype\s*=\s*["']?module/i.test(a1 + a2)) return tag;
      if (GLOBAL_SRC.test(src)) {
        if (global) return "";
        global = true;
        return `<script data-bird-vendor="${GLOBAL_SPEC}"></script>`;
      }
      const old = OLD_ADDON.exec(src);
      if (old && GLOBAL_ADDONS.has(old[1])) {
        dropped.push(old[1]);
        return "";
      }
      return tag;
    },
  );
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
