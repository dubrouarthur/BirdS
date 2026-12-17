// Code in the canvas, without the DOM: the files of a code document, the page the preview frame runs (local
// stylesheets and scripts inlined), where a console error comes from, the change between two versions, and the
// .zip of the files. Pure functions: tests/js/canvas-code.test.mjs runs them under Node.
//
// Same rules as birds/canvas/code.py (names, languages, the entry file, the per-file change).

import { classicThree, GLOBAL_SPEC, vendoredScript, vendorize } from "./canvas-vendor.js";

export const DEFAULT_NAME = {
  html: "index.html",
  css: "style.css",
  js: "script.js",
  svg: "image.svg",
  python: "main.py",
  json: "data.json",
  markdown: "README.md",
  mermaid: "schema.mmd",
  text: "notes.txt",
  ts: "main.ts",
  sql: "query.sql",
  bash: "script.sh",
  yaml: "config.yaml",
};
const EXT_LANG = {
  html: "html",
  htm: "html",
  css: "css",
  js: "js",
  mjs: "js",
  svg: "svg",
  py: "python",
  json: "json",
  md: "markdown",
  mmd: "mermaid",
  txt: "text",
  ts: "ts",
  sql: "sql",
  sh: "bash",
  yml: "yaml",
  yaml: "yaml",
};
/** The highlighter's language (richcode.js) for a canvas language. */
export const HL = {
  html: "html",
  svg: "html",
  css: "css",
  js: "javascript",
  ts: "typescript",
  python: "python",
  json: "json",
  sql: "sql",
  bash: "bash",
  yaml: "yaml",
};
export const MIME = {
  html: "text/html",
  svg: "image/svg+xml",
  css: "text/css",
  js: "text/javascript",
  json: "application/json",
};
export const WEB = new Set(["html", "css", "js", "svg"]);

export const nameLang = (name) =>
  EXT_LANG[
    String(name || "")
      .split(".")
      .pop()
      .toLowerCase()
  ] || "text";

/** The files of a code document, whichever shape it has (one ``text`` from an older version, or ``files``). */
export function filesOf(doc) {
  const c = doc?.code || {};
  if (Array.isArray(c.files) && c.files.length)
    return c.files.map((f) => ({
      name: String(f.name),
      lang: f.lang || nameLang(f.name),
      text: String(f.text ?? ""),
    }));
  const lang = c.lang || "text";
  return [
    {
      name: DEFAULT_NAME[lang] || "notes.txt",
      lang,
      text: String(c.text ?? ""),
    },
  ];
}

export function entryIndex(files) {
  const tests = [
    (f) => f.name.toLowerCase() === "index.html",
    (f) => f.lang === "html",
    (f) => f.lang === "svg",
  ];
  for (const test of tests) {
    const i = files.findIndex(test);
    if (i >= 0) return i;
  }
  return 0;
}

/** Replace (or add) one file of the document, the entry's mirror kept (code.lang / code.text). */
export function setFile(doc, name, text) {
  const files = filesOf(doc);
  const f = files.find((x) => x.name === name);
  if (f) f.text = text;
  else files.push({ name, lang: nameLang(name), text });
  const e = files[entryIndex(files)];
  doc.code = { lang: e.lang, text: e.text, entry: e.name, files };
  return doc;
}

// ------------------------------------------------------------------ the page the preview runs

const base = (href) =>
  String(href || "")
    .trim()
    .replace(/^\.\//, "")
    .split(/[?#]/)[0]
    .toLowerCase();
// Resolve a resource within the project's file list only. A page in pages/ may reference ../css/site.css.
function relativeTo(name, href) {
  const ref = base(href);
  if (!ref || /^(?:[a-z][\w+.-]*:|\/\/)/i.test(ref)) return "";
  const parts = ref.startsWith("/") ? [] : name.toLowerCase().split("/").slice(0, -1);
  for (const part of ref.split("/")) {
    if (part === "..") {
      if (!parts.length) return "";
      parts.pop();
    } else if (part && part !== ".") parts.push(part);
  }
  return parts.join("/");
}
const attr = (tag, name) => {
  const m = tag.match(
    new RegExp(`\\b${name}\\s*=\\s*(?:"([^"]*)"|'([^']*)'|([^\\s>]+))`, "i"),
  );
  return m ? (m[1] ?? m[2] ?? m[3]) : null;
};
// Keep implicit project-wide files (a sketch may omit the links). A stylesheet or script explicitly
// linked from a sibling page, though, belongs only on pages that reference it.
function linkedElsewhere(files, entry) {
  const linked = new Set();
  for (const page of files) {
    if (page.lang !== "html" || page === entry) continue;
    for (const [tag, kind] of page.text.matchAll(/<(script|link)\b[^>]*>/gi)) {
      const style = kind.toLowerCase() === "link";
      if (style && !/stylesheet/i.test(attr(tag, "rel") || "stylesheet")) continue;
      const ref = attr(tag, style ? "href" : "src");
      if (!entry && !style && vendoredScript(ref) && !/^module$/i.test(attr(tag, "type"))) continue;
      if (ref) linked.add(relativeTo(page.name, ref));
    }
  }
  return linked;
}

/** Project commits can arrive one file at a time. Wait for the local dependencies before replacing a saved preview. */
export function missingWebFiles(files) {
  const names = new Set(files.map((f) => f.name.toLowerCase()));
  return [...linkedElsewhere(files, null)].filter((path) => /\.(?:css|m?js)$/.test(path) && !names.has(path));
}

const lineAt = (text, i) => text.slice(0, i).split("\n").length;
const scriptBody = (js, url) =>
  js.replace(/<\/script/gi, "<\\/script") + `\n//# sourceURL=${url}\n`;
const styleBody = (css) => css.replace(/<\/style/gi, "<\\/style");

// comments, strings and templates of a script emptied (cheaply: a regular expression holding a quote can fool it, the
// script then stays classic as written)
const bare = (js) =>
  String(js || "").replace(
    /\/\*[\s\S]*?\*\/|\/\/[^\n]*|`(?:\\[\s\S]|[^`\\])*`|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'/g,
    (m) => (m[0] === "/" ? "" : '""'),
  );
const STATIC_MODULE =
  /(?:^|[\n;}])[ \t]*(?:import\s*(?:""|[\w$]+\s*(?:,|from\b)|\*\s*as\b|\{)|export\s*(?:default\b|const\b|let\b|var\b|function\b|class\b|async\b|\{|\*))/;
/** True when a script has a static ``import`` or an ``export``: as a classic script it is a SyntaxError for sure
 * (« Cannot use import statement outside a module »), so the page loads it as a module. A dynamic ``import()`` or
 * ``import.meta`` alone does not count. */
export const usesModules = (js) => STATIC_MODULE.test(bare(js));
const typed = (attrs) => /\btype\s*=/i.test(attrs);
const asModule = (attrs) => `${attrs.replace(/\s+$/, "")} type="module"`;

// the first lines of a text that is a script or a stylesheet, not a page (same rule as birds/canvas/coderepair.py)
const TAG = /<(?:!doctype\b|!--|\/?[a-z][a-z0-9-]*(?=[\s/>]))/i;
const SURE = /^(?:#!|import\s*[\w$*{"']|export\s+(?:default|const|let|var|function|class|\{|\*)|["']use strict["'])/;
const CODE =
  /^(?:\/\/|\/\*|\*|(?:const|let|var)\s+[\w$[{]|(?:async\s+)?function\b|class\s+[\w$]+|[(!]\s*(?:async\s*)?(?:function\b|\([^)]*\)\s*=>)|@(?:import|media|charset|font-face|keyframes)\b)|^(?![{][{%#]).*(?:[;{]|(?:^|[^%}])\})\s*$/;
const ENTITY_END = /&#?\w+;\s*$/; // « Bonjour&nbsp; »: text, not a statement
/** "" for a page; "js" when the text of an .html file is a script or a stylesheet instead: no tag before lines of
 * code. A short text without a tag, or text before the markup, stays a fragment. */
export function notPage(text) {
  const src = String(text || "").replace(/^\ufeff/, "").replace(/^(?:\s*<!--[\s\S]*?-->)*\s*/, "");
  const m = TAG.exec(src);
  if (m && m.index === 0) return "";
  const lines = (m ? src.slice(0, m.index) : src).split("\n").map((l) => l.trim()).filter(Boolean).slice(0, 60);
  if (!lines.length) return "";
  if (SURE.test(lines[0])) return "js";
  const code = lines.filter((l) => SURE.test(l) || (CODE.test(l) && !ENTITY_END.test(l))).length;
  return code * 2 >= lines.length && code >= (m ? 3 : 1) ? "js" : "";
}

// a library a page loads from a CDN, by the words of its address (the name the preview note and the console give)
const LIBS = [
  [/tailwind/i, "Tailwind CSS"],
  [/bootstrap/i, "Bootstrap"],
  [/bulma/i, "Bulma"],
  [/font-?awesome|fontawesome/i, "Font Awesome"],
  [/fonts\.(?:googleapis|gstatic)\.com/i, "Google Fonts"],
  [/chart(?:\.umd)?(?:\.min)?\.js|\/chart\.js|npm\/chart/i, "Chart.js"],
  [/jquery/i, "jQuery"],
  [/alpine/i, "Alpine.js"],
  [/\bvue\b|vue(?:\.global|\.min)/i, "Vue"],
  [/react-dom|\breact\b/i, "React"],
  [/\bd3\b|d3(?:\.v\d|\.min)/i, "D3"],
  [/leaflet/i, "Leaflet"],
  [/three(?:\.module)?(?:\.min)?\.js|npm\/three/i, "three.js"],
  [/gsap/i, "GSAP"],
  [/animate(?:\.min)?\.css/i, "Animate.css"],
  [/lucide|feather|heroicons|ionicons|material-icons|material-symbols/i, "icônes en ligne"],
];
const host = (u) => {
  const m = String(u).match(/^(?:[a-z][\w+.-]*:)?\/\/([^/?#]+)/i);
  return m ? m[1].toLowerCase() : "";
};
/** {name, host} of an online address a page loads (a CDN library, a web font), or null for a local file. */
export function libraryOf(url) {
  const u = String(url || "").trim();
  if (!/^(?:https?:)?\/\//i.test(u)) return null;
  const hit = LIBS.find(([re]) => re.test(u));
  return { name: hit ? hit[1] : host(u), host: host(u) };
}

// an inline handler runs with the element, its form and the document in its scope: « onclick="clear()" » calls
// document.clear(), not the page's own clear() (live, 28/11/2026: the calculator's « C » did nothing, no error)
const SHADOWED = {
  clear: "document",
  open: "document",
  close: "document",
  write: "document",
  writeln: "document",
  reset: "form",
  submit: "form",
  remove: "element",
  append: "element",
  prepend: "element",
  before: "element",
  after: "element",
  click: "element",
  focus: "element",
  blur: "element",
  toggle: "element",
  animate: "element",
};

/** [{handler, name, owner}]: inline handlers that call a function of the page the browser shadows. */
export function shadowedHandlers(html, scripts) {
  const out = [];
  const seen = new Set();
  const js = String(scripts || "");
  const re = /\s(on[a-z]+)\s*=\s*(["'])\s*([A-Za-z_$][\w$]*)\s*\(/gi;
  for (const m of String(html || "").matchAll(re)) {
    const name = m[3];
    if (!Object.hasOwn(SHADOWED, name) || seen.has(name)) continue;
    const declared = new RegExp(
      `\\bfunction\\s+${name}\\s*\\(|\\b(?:const|let|var)\\s+${name}\\s*=|\\bwindow\\.${name}\\s*=`,
    ).test(js);
    if (!declared) continue;
    seen.add(name);
    out.push({ handler: m[1].toLowerCase(), name, owner: SHADOWED[name] });
  }
  return out;
}

const FR_NOTES = {
  external: (lib, kind) =>
    `${lib} n'est pas chargé dans l'aperçu, qui n'a pas de réseau : ${kind === "script" ? "ce qui s'en sert ne marche pas ici" : "la page s'affiche sans ce style"}. Une fois publiée, la page le chargera ; pour un aperçu complet, utilisez le kit de Bird ou du code sans bibliothèque en ligne.`,
  shadow: (handler, name, owner) =>
    `${handler}="${name}()" appelle ${owner === "document" ? "document" : owner === "form" ? "le formulaire" : "l'élément"}.${name}() du navigateur, pas la fonction ${name}() de la page : renommez-la (par exemple ${name}Action) dans le HTML et le script.`,
  notHtml: (name) =>
    `${name} ne contient pas de HTML : c'est du code (JavaScript ou CSS). Écrivez la page dans ${name} et ce code dans script.js. / ${name} holds no HTML: it is code (JavaScript or CSS). Write the page in ${name} and this code in script.js.`,
};

/**
 * The single HTML document the sandboxed frame runs: the entry page with the local stylesheets and scripts it
 * links put inline (a script keeps its place, a ``defer`` one goes to the end of body: the same order a browser
 * runs them). Only CSS and JS linked from no page at all are included implicitly. On a multi-page site, styles
 * or scripts dedicated to another page must not override this one or run here. Each script ends
 * with ``//# sourceURL=<file>`` so an error names its file and line. External URLs are left as written: the frame's
 * CSP blocks them, and the console says so. A local file the page links but nobody wrote is left out: while the
 * files stream (``partial``) silently, it may still come; otherwise with a console warning (``missing(name)``).
 * ``skip``: names not to use (a file still being written). ``page``: another HTML page of the site to show instead
 * of the entry (a link followed in the preview: a project's site of several pages). Returns {html, used: [names],
 * previewable}.
 */
export function bundle(
  doc,
  {
    skip = null,
    partial = false,
    missing = (n) => `fichier absent : ${n}`,
    notes = FR_NOTES,
    assets = null,
    page = null,
  } = {},
) {
  const files = filesOf(doc).filter((f) => !skip || !skip.has(f.name));
  const isLocal = (u) => !!u && !/^(?:[a-z][\w+.-]*:|\/\/|#)/i.test(u.trim());
  const absent = (u) =>
    partial ? "" : `<script>console.warn(${JSON.stringify(missing(base(u)))})</script>`;
  // an online library or font: never requested (the frame has no network), named instead — as an error for a
  // script (what uses it breaks: « Corriger avec Bird » is offered), as a warning for a stylesheet
  const external = [];
  const online = (u, kind) => {
    const lib = libraryOf(u);
    if (!external.some((x) => x.name === lib.name)) external.push({ ...lib, kind });
    if (partial) return "";
    const level = kind === "script" ? "error" : "warn";
    const label = lib.name === lib.host ? lib.host : `${lib.name} (${lib.host})`;
    return `<script>console.${level}(${JSON.stringify(notes.external(label, kind))})</script>`;
  };
  if (!files.length) return { html: "", used: [], previewable: false };
  const byName = new Map(files.map((f) => [f.name.toLowerCase(), f]));
  const other = page ? byName.get(String(page).toLowerCase()) : null;
  const entry = other && other.lang === "html" ? other : files[entryIndex(files)];
  const css = files.filter((f) => f.lang === "css");
  const js = files.filter((f) => f.lang === "js");
  const used = new Set();
  if (entry.lang !== "html") {
    if (entry.lang === "svg")
      return {
        html: `<!doctype html><meta charset="utf-8"><style>html,body{margin:0;height:100%;display:grid;place-items:center;background:#fff}svg{max-width:100%;max-height:100vh}</style>${entry.text}`,
        used: [entry.name],
        previewable: true,
      };
    if (entry.lang === "css")
      return {
        html: `<!doctype html><meta charset="utf-8"><style>${styleBody(entry.text)}</style><body><h1>Titre</h1><p>Paragraphe <a href="#">lien</a></p><button>Bouton</button></body>`,
        used: [entry.name],
        previewable: true,
      };
    if (entry.lang === "js")
      return {
        html: `<!doctype html><meta charset="utf-8"><body><script${usesModules(entry.text) ? ' type="module"' : ""}>${scriptBody(entry.text, entry.name)}</script></body>`,
        used: [entry.name],
        previewable: true,
      };
    return { html: "", used: [], previewable: false };
  }
  used.add(entry.name);
  let html = entry.text;
  // a script saved under a page's name: shown as written (never run), and said — the console names the file
  const wrongKind = notPage(html) ? entry.name : "";
  if (wrongKind)
    html = `<!doctype html><meta charset="utf-8"><body><pre data-bird-not-html style="white-space:pre-wrap;font:13px/1.5 ui-monospace,monospace;margin:16px">${html.replace(/&/g, "&amp;").replace(/</g, "&lt;")}</pre>${partial ? "" : `<script>console.error(${JSON.stringify((notes.notHtml || FR_NOTES.notHtml)(entry.name)).replace(/</g, "\\u003c")})</script>`}</body>`;
  else if (!/<html|<!doctype|<body/i.test(html))
    html = `<!doctype html><meta charset="utf-8"><body>${html}</body>`;
  const deferred = [];
  // inline scripts the page itself holds: their errors are located in the entry file
  html = html.replace(
    /(<script\b(?![^>]*\bsrc\s*=)[^>]*>)([\s\S]*?)(<\/script\s*>)/gi,
    (all, open, body, close, at) => {
      if (/\btype\s*=\s*["']?(?!module|text\/javascript|javascript)[\w/+-]+/i.test(open))
        return all; // a JSON or template block: not a script
      // static import / export in a classic block: a SyntaxError for sure, so it is a module
      if (!typed(open) && usesModules(body)) open = `${asModule(open.slice(0, -1))}>`;
      return `${open}${body}\n//# sourceURL=${entry.name}@${lineAt(entry.text, entry.text.indexOf(all) >= 0 ? entry.text.indexOf(all) : at)}\n${close}`;
    },
  );
  html = html.replace(/<link\b[^>]*>/gi, (tag) => {
    const href = attr(tag, "href");
    const f = href && byName.get(relativeTo(entry.name, href));
    const rel = (attr(tag, "rel") || "").toLowerCase();
    if (rel && !rel.includes("stylesheet")) {
      // a preconnect / preload to a CDN: nothing to show, nothing to request
      return libraryOf(href) && /preconnect|preload|dns-prefetch|modulepreload/.test(rel) ? "" : tag;
    }
    if (!f && libraryOf(href)) return online(href, "style");
    if (!f && isLocal(href) && /\.css$/i.test(base(href))) return absent(href);
    if (!f || f.lang !== "css") return tag;
    used.add(f.name);
    return `<style data-file="${f.name}">${styleBody(f.text)}</style>`;
  });
  html = html.replace(
    /<script\b([^>]*?)\bsrc\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))([^>]*)>\s*<\/script\s*>/gi,
    (tag, a1, s1, s2, s3, a2) => {
      const src = s1 ?? s2 ?? s3;
      const f = byName.get(relativeTo(entry.name, src));
      if (!f && vendoredScript(src) && !/\btype\s*=\s*["']?module/i.test(a1 + a2)) return tag;
      if (!f && libraryOf(src)) return online(src, "script");
      if (!f && isLocal(src) && /\.m?js$/i.test(base(src))) return absent(src);
      if (!f || f.lang !== "js") return tag;
      used.add(f.name);
      let attrs = `${a1} ${a2}`
        .replace(/\b(?:defer|async)\b(?:\s*=\s*["']?[^"'\s>]*["']?)?/gi, "")
        .replace(/\s+/g, " ")
        .trimEnd();
      // <script src="script.js"> whose file starts with « import * as THREE from "three" »: a module
      const promoted = !typed(attrs) && usesModules(f.text);
      if (promoted) attrs = asModule(attrs);
      const out = `<script${attrs}>${scriptBody(f.text, f.name)}</script>`;
      if (!promoted && /\bdefer\b/i.test(a1 + a2) && !/\btype\s*=\s*["']?module/i.test(a1 + a2)) {
        deferred.push(out);
        return "";
      }
      return out;
    },
  );
  const elsewhere = linkedElsewhere(files, entry);
  // (a page that is a script runs nothing: its other scripts would only add errors about elements that are not there)
  const implicit = (f) =>
    !used.has(f.name) && !elsewhere.has(f.name.toLowerCase()) && !(wrongKind && f.lang === "js");
  const extraCss = css
    .filter(implicit)
    .map((f) => {
      used.add(f.name);
      return `<style data-file="${f.name}">${styleBody(f.text)}</style>`;
    })
    .join("");
  if (extraCss)
    html = /<\/head\s*>/i.test(html)
      ? html.replace(/<\/head\s*>/i, (m) => extraCss + m)
      : extraCss + html;
  const tail =
    deferred.join("") +
    js
      .filter(implicit)
      .map((f) => {
        used.add(f.name);
        return `<script${usesModules(f.text) ? ' type="module"' : ""}>${scriptBody(f.text, f.name)}</script>`;
      })
      .join("");
  if (tail) {
    const i = html.search(/<\/body\s*>(?![\s\S]*<\/body\s*>)/i);
    html = i >= 0 ? html.slice(0, i) + tail + html.slice(i) : html + tail;
  }
  // @import of an online stylesheet (a web font, a framework) inside a style: named, never requested
  html = html.replace(
    /@import\s+(?:url\(\s*)?["']?((?:https?:)?\/\/[^"')\s;]+)["']?\s*\)?[^;]*;/gi,
    (all, u) => {
      const lib = libraryOf(u);
      if (!external.some((x) => x.name === lib.name)) external.push({ ...lib, kind: "style" });
      return `/* ${lib.name} : ${lib.host} */`;
    },
  );
  const shadowed = partial
    ? []
    : shadowedHandlers(entry.text, js.filter((f) => used.has(f.name)).map((f) => f.text).join("\n") + entry.text);
  const lead = shadowed
    .map((x) => `<script>console.error(${JSON.stringify(notes.shadow(x.handler, x.name, x.owner))})</script>`)
    .join("");
  if (lead) {
    const m = html.match(/<head\b[^>]*>/i) || html.match(/<html\b[^>]*>/i);
    html = m ? html.slice(0, m.index + m[0].length) + lead + html.slice(m.index + m[0].length) : lead + html;
  }
  if (assets?.size) html = withAssets(html, assets);
  // three.js and its addons: Bird's own copies (canvas-vendor.js); an addon Bird does not carry, or another library an
  // import map points online, is named like any online library
  const v = vendorize(html);
  html = v.html;
  const absentLibs = [...v.missing, ...(v.offline || [])];
  for (const name of absentLibs) {
    const lib = { name, host: name.startsWith("three/") ? "three.js" : "import map" };
    if (!external.some((x) => x.name === name)) external.push({ ...lib, kind: "script" });
  }
  if (absentLibs.length && !partial) {
    const lead2 = absentLibs
      .map((n) => `<script>console.error(${JSON.stringify(notes.external(n, "script"))})</script>`)
      .join("");
    // after Bird's import map (an import map must come first), before the page's own scripts
    const i = html.indexOf('data-bird-vendor="map"');
    const m = i < 0 && (html.match(/<head\b[^>]*>/i) || html.match(/<html\b[^>]*>/i));
    const at = i >= 0 ? html.indexOf("</script>", i) + 9 : m ? m.index + m[0].length : 0;
    html = html.slice(0, at) + lead2 + html.slice(at);
  }
  return {
    html,
    used: [...used],
    previewable: true,
    external,
    shadowed,
    vendor: v.specs,
    vendorGlobal: v.global,
    notHtml: wrongKind,
  };
}

/**
 * The files as downloaded (.zip): an HTML page that loads a local script written with ``import`` / ``export`` through
 * a classic ``<script src>`` (or holds such a block inline) gets ``type="module"`` on that tag, so the downloaded
 * site opens like the preview. Nothing else changes; the same array when no page needs it.
 */
export function moduleZipFiles(files) {
  const byName = new Map(files.map((f) => [f.name.toLowerCase(), f]));
  let changed = false;
  const out = files.map((f) => {
    if ((f.lang || nameLang(f.name)) !== "html" || typeof f.text !== "string") return f;
    const text = f.text.replace(
      /<!--[\s\S]*?-->|<script\b([^>]*)>([\s\S]*?)<\/script\s*>/gi,
      (tag, attrs, body) => {
        if (attrs === undefined || typed(attrs)) return tag;
        const src = attr(`<script${attrs}>`, "src");
        const js = src ? byName.get(relativeTo(f.name, src)) : null;
        const code = src ? (js && typeof js.text === "string" && /\.m?js$/i.test(js.name) ? js.text : "") : body;
        if (!usesModules(code)) return tag;
        return `<script${asModule(attrs)}>${body}</script>`;
      },
    );
    if (text === f.text) return f;
    changed = true;
    return { ...f, text };
  });
  return changed ? out : files;
}

/** The HTML page of ``doc`` a link of the preview points to (« about.html », « ./pages/team.html#top »), or null:
 * only a file the document holds, never an address. */
export function linkedPage(doc, href, from) {
  const files = filesOf(doc);
  const source = files.find((x) => x.name === from && x.lang === "html") || files[entryIndex(files)];
  const name = relativeTo(source.name, href);
  if (!name) return null;
  const f = files.find((x) => x.name.toLowerCase() === name && x.lang === "html");
  return f ? f.name : null;
}

/**
 * The page's pictures (birds/canvas/codemedia.py: free-licence pictures Bird found, ``doc.media[id].file`` =
 * ``images/chambord.jpg``): {file name -> media id}. Only names of that exact shape: a picture is never an address.
 */
export function assetNames(doc) {
  const out = new Map();
  for (const [id, m] of Object.entries(doc?.media || {}))
    if (m && /^images\/[a-z0-9][a-z0-9-]{0,47}\.(?:jpg|png)$/.test(String(m.file || "")))
      out.set(m.file, id);
  return out;
}

/** The preview has no network: each picture file the page names (``images/x.jpg``, ``./images/x.jpg``, in an
 * attribute, a CSS ``url()`` or a script string) is given its bytes as a ``data:`` address (``assets``: file name
 * -> data URI; the frame's CSP allows ``data:`` images only). */
export function withAssets(html, assets) {
  for (const [name, uri] of assets) {
    if (!uri) continue;
    const esc = name.replace(/[.*+?^${}()|[\]\\/]/g, "\\$&");
    html = html.replace(new RegExp(`(["'(\`=\\s])(?:\\./)?${esc}(?=["')\`\\s>])`, "g"), (_m, lead) => lead + uri);
  }
  return html;
}

/** CREDITS.md of the .zip: author, licence and source of each picture (the page's footer says the same). */
/** The Creative Commons page of a licence named (« CC BY-SA 4.0 », « CC0 », « Domaine public »), or "" (codemedia.deed). */
export function licenceDeed(licence, en = false) {
  const t = String(licence || "");
  const suffix = en ? "deed.en" : "deed.fr";
  if (/\bCC0\b|\bCC\s*zero\b/i.test(t)) return `https://creativecommons.org/publicdomain/zero/1.0/${suffix}`;
  if (/domaine\s+public|public\s+domain|\bPDM\b/i.test(t)) return `https://creativecommons.org/publicdomain/mark/1.0/${suffix}`;
  const m = /\bCC[\s-]*BY((?:[\s-]*(?:NC|SA|ND))*)(?:[\s-]*(\d\.\d))?/i.exec(t);
  if (!m) return "";
  const kind = "by" + ((m[1] || "").match(/NC|SA|ND/gi) || []).map((x) => "-" + x.toLowerCase()).join("");
  return `https://creativecommons.org/licenses/${kind}/${m[2] || "4.0"}/${suffix}`;
}

export function creditsFile(doc, en = false) {
  const rows = [];
  for (const [name, id] of assetNames(doc)) {
    const m = doc.media[id] || {};
    if (m.kind === "user") continue; // Imported files have no implied rights. Keep any credits in the site's own files.
    const lic = m.licence && !String(m.credit || "").includes(m.licence) ? ` (${m.licence})` : "";
    const url = licenceDeed(m.licence || m.credit, en);
    rows.push(`- \`${name}\` — ${m.alt || ""} — ${m.credit || ""}${lic}${m.source ? ` — ${m.source}` : ""}${url ? ` — ${url}` : ""}`);
  }
  if (!rows.length) return null;
  const head = en ? "# Picture credits" : "# Crédits des images";
  const note = en
    ? "Free-licence pictures found by Bird; keep these credits when you publish the page."
    : "Images sous licence libre trouvées par Bird ; gardez ces crédits en publiant la page.";
  return { name: "CREDITS.md", lang: "markdown", text: `${head}\n\n${note}\n\n${rows.join("\n")}\n` };
}

export function b64Bytes(s) {
  const bin = atob(String(s || ""));
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

/**
 * Where a console message of the frame comes from: the frame sends « message (fichier, l. N) » with the script's
 * sourceURL; an inline script of the page (« index.html@12 ») is turned into its line in that file.
 * Returns {text, file, line}.
 */
export function whereIs(text) {
  const s = String(text || "");
  const m = s.match(/\s*\(([\w.@-]*), l\. (\d+)\)\s*$/);
  if (!m) return { text: s, file: null, line: null };
  let [file, line] = [m[1], Number(m[2])];
  const at = file.match(/^(.+)@(\d+)$/);
  if (at) {
    file = at[1];
    line = Number(at[2]) + line - 1;
  }
  return { text: s.slice(0, m.index), file: file || null, line };
}

// ------------------------------------------------------------------ the change between two versions

function counts(text) {
  const m = new Map();
  for (const l of String(text || "").split(/\r?\n/))
    m.set(l, (m.get(l) || 0) + 1);
  if (text === "" || text == null) m.clear();
  return m;
}

/** Per file {name, status: added|changed|removed, plus, minus}; lines counted as multisets (as code.py). */
export function diffFiles(oldDoc, newDoc) {
  const a = new Map(filesOf(oldDoc).map((f) => [f.name, f.text]));
  const b = new Map(filesOf(newDoc).map((f) => [f.name, f.text]));
  const out = [];
  for (const name of [...b.keys(), ...[...a.keys()].filter((n) => !b.has(n))]) {
    const x = counts(a.get(name) ?? "");
    const y = counts(b.get(name) ?? "");
    let plus = 0;
    let minus = 0;
    for (const [l, n] of y) plus += Math.max(0, n - (x.get(l) || 0));
    for (const [l, n] of x) minus += Math.max(0, n - (y.get(l) || 0));
    const status = !a.has(name) ? "added" : !b.has(name) ? "removed" : "changed";
    if (status !== "changed" || plus || minus)
      out.push({ name, status, plus, minus });
  }
  return out;
}

/**
 * Where a new version first added lines: {file, line (1-based), anchor} or null. The page itself first (the entry
 * HTML), then the other files, in order; lines counted as multisets, as diffFiles. ``anchor`` is what the preview
 * scrolls to: the id of the first element the added lines open (« <section id="tarifs"> »), else their first heading.
 */
export function firstAdded(oldDoc, newDoc) {
  const old = new Map(filesOf(oldDoc).map((f) => [f.name, f.text]));
  const files = filesOf(newDoc);
  const entry = files[entryIndex(files)];
  const order = entry ? [entry, ...files.filter((f) => f !== entry)] : files;
  for (const f of order) {
    if (!old.has(f.name)) continue; // a new file: nothing in the page to point at yet
    const left = counts(old.get(f.name));
    const lines = String(f.text || "").split(/\r?\n/);
    let first = -1;
    let last = -1;
    lines.forEach((l, i) => {
      const n = left.get(l) || 0;
      if (n > 0) left.set(l, n - 1);
      if (n === 0 && l.trim() && first < 0) first = last = i;
      else if (first >= 0 && last === i - 1 && (n === 0 || !l.trim())) last = i; // the added run, blank lines included
    });
    if (first < 0) continue;
    const added = lines.slice(first, last + 1).join("\n");
    let anchor = null;
    if (/html?$/i.test(f.name)) {
      const id = added.match(/<(?:section|article|div|header|footer|aside|main)\b[^>]*\bid="([^"]{1,80})"/i);
      const head = added.match(/<h[1-4]\b[^>]*>([\s\S]{1,200}?)<\/h[1-4]>/i);
      const text = head
        ? head[1].replace(/<[^>]*>/g, "").replace(/\s+/g, " ").trim()
        : "";
      if (id || text) anchor = { id: id ? id[1] : "", text };
    }
    return { file: f.name, line: first + 1, anchor };
  }
  return null;
}

// ------------------------------------------------------------------ .zip (stored, no compression: small files)

const CRC = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();
export function crc32(bytes) {
  let c = 0xffffffff;
  for (let i = 0; i < bytes.length; i++)
    c = CRC[(c ^ bytes[i]) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

/** Keep original pages alongside offline copies. Never replace a project file or ship unlicensed code. */
export async function classicZipFiles(files, load) {
  const names = new Set(files.map((f) => f.name.toLowerCase()));
  let dir = "bird-three";
  for (let i = 2; [...names].some((n) => n === dir || n.startsWith(dir + "/")); i++) dir = "bird-three-" + i;
  const originals = [];
  const out = files.map((f) => {
    if (f.lang !== "html" || !/three/i.test(f.text)) return f;
    const path = "../".repeat(f.name.split("/").length - 1) + dir + "/three.min.js";
    const result = classicThree(f.text, `<script src="${path}"></script>`, (src) => names.has(relativeTo(f.name, src)));
    if (!result.global) return f;
    originals.push({ name: dir + "/source/" + f.name, text: f.text });
    return { ...f, text: result.text };
  });
  if (!originals.length) return files;
  const libs = await load(["LICENSE"], true);
  if (!libs[GLOBAL_SPEC]?.includes("window.THREE=") || !libs.LICENSE?.includes("The MIT License")) return null;
  return [...out, ...originals, { name: dir + "/three.min.js", text: libs[GLOBAL_SPEC] },
    { name: dir + "/LICENSE", text: libs.LICENSE }];
}

/** A .zip of the files ({name, text} or {name, bytes}: a picture), names in UTF-8, stored. Returns a Uint8Array. */
export function zip(files, when = new Date()) {
  const enc = new TextEncoder();
  const time =
    (when.getHours() << 11) | (when.getMinutes() << 5) | (when.getSeconds() >> 1);
  const date =
    ((Math.max(1980, when.getFullYear()) - 1980) << 9) |
    ((when.getMonth() + 1) << 5) |
    when.getDate();
  const parts = [];
  const central = [];
  let offset = 0;
  for (const f of files) {
    const name = enc.encode(f.name);
    const data = f.bytes instanceof Uint8Array ? f.bytes : enc.encode(f.text);
    const crc = crc32(data);
    const head = new DataView(new ArrayBuffer(30));
    head.setUint32(0, 0x04034b50, true);
    head.setUint16(4, 20, true);
    head.setUint16(6, 0x0800, true); // UTF-8 names
    head.setUint16(8, 0, true); // stored
    head.setUint16(10, time, true);
    head.setUint16(12, date, true);
    head.setUint32(14, crc, true);
    head.setUint32(18, data.length, true);
    head.setUint32(22, data.length, true);
    head.setUint16(26, name.length, true);
    head.setUint16(28, 0, true);
    parts.push(new Uint8Array(head.buffer), name, data);
    const cd = new DataView(new ArrayBuffer(46));
    cd.setUint32(0, 0x02014b50, true);
    cd.setUint16(4, 20, true);
    cd.setUint16(6, 20, true);
    cd.setUint16(8, 0x0800, true);
    cd.setUint16(10, 0, true);
    cd.setUint16(12, time, true);
    cd.setUint16(14, date, true);
    cd.setUint32(16, crc, true);
    cd.setUint32(20, data.length, true);
    cd.setUint32(24, data.length, true);
    cd.setUint16(28, name.length, true);
    cd.setUint32(42, offset, true);
    central.push(new Uint8Array(cd.buffer), name);
    offset += 30 + name.length + data.length;
  }
  const cdSize = central.reduce((n, p) => n + p.length, 0);
  const end = new DataView(new ArrayBuffer(22));
  end.setUint32(0, 0x06054b50, true);
  end.setUint16(8, files.length, true);
  end.setUint16(10, files.length, true);
  end.setUint32(12, cdSize, true);
  end.setUint32(16, offset, true);
  const all = [...parts, ...central, new Uint8Array(end.buffer)];
  const out = new Uint8Array(all.reduce((n, p) => n + p.length, 0));
  let i = 0;
  for (const p of all) {
    out.set(p, i);
    i += p.length;
  }
  return out;
}
