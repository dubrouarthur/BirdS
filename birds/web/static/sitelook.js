// The « Inspiration » card: a public site Bird looked at to draw inspiration from it (birds/harness/tools/site.py,
// deploy/runner/look_site.cjs, docs/LOOK_AT_SITE.md). What Bird's own browser saw, offline and without the site's
// scripts: its screenshots at 1280 and 360 px, its palette, fonts, type scale, spacing, radius and layout, the source,
// and the rule « inspiration, not copy ». Every value comes from the tool's result (``widgets``, type « sitelook »),
// never from the model's text. The screenshots travel in the answer and are shown from blob: addresses: the browser
// asks no third party for anything (CSP). Built with h() only (text nodes), colours as SVG fills (no style attribute).
import { b64ToBytes, h, icon, t, toast } from "./core.js";
import { STRINGS } from "./i18n.js";

const FR = {
  "sl.title": "Inspiration : {host}",
  "sl.open": "Ouvrir {host} dans un nouvel onglet",
  "sl.shot.desktop": "Capture de {host} sur un écran de 1280 px, faite par Bird",
  "sl.shot.mobile": "Capture de {host} sur un téléphone de 360 px, faite par Bird",
  "sl.desktop": "Bureau",
  "sl.mobile": "Téléphone",
  "sl.palette": "Palette",
  "sl.role.background": "fond",
  "sl.role.text": "texte",
  "sl.role.accent": "accent",
  "sl.role.surface": "surface",
  "sl.role.muted": "texte secondaire",
  "sl.role.border": "bordure",
  "sl.copy": "Copier {hex}",
  "sl.copied": "{hex} copié",
  "sl.type": "Typographie",
  "sl.headings": "Titres",
  "sl.body": "Texte",
  "sl.others": "Autres",
  "sl.scale": "Échelle",
  "sl.rhythm": "Rythme",
  "sl.spacing": "Espacements",
  "sl.unit": "base {n} px",
  "sl.radius": "Arrondis",
  "sl.pill": "pilule",
  "sl.layout": "Structure",
  "sl.l.sticky": "en-tête fixe",
  "sl.l.header": "en-tête",
  "sl.l.nav": "menu de {n} liens",
  "sl.l.hero": "bandeau d'accroche",
  "sl.l.sections": "{n} sections",
  "sl.l.columns": "grilles jusqu'à {n} colonnes",
  "sl.l.footer": "pied de page",
  "sl.l.container": "largeur de contenu {n} px",
  "sl.l.fits": "tient sur 360 px",
  "sl.l.overflow": "déborde sur 360 px",
  "sl.c.buttons": "{n} boutons",
  "sl.c.cards": "{n} cartes",
  "sl.c.forms": "{n} formulaires",
  "sl.c.images": "{n} images",
  "sl.c.icons": "{n} icônes",
  "sl.c.tables": "{n} tableaux",
  "sl.rule": "Inspiration, pas copie : Bird reprend des principes (couleurs, rythme, structure), jamais les textes, logos ni images du site.",
  "sl.credit": "Contenus et marques de {host} : © leurs titulaires.",
  "sl.source": "Regardé par Bird dans son navigateur, hors ligne et sans les scripts du site · source : {host}",
  "sl.source.css": "Lu dans les feuilles de style du site (le navigateur de Bird n'était pas disponible) · source : {host}",
  "sl.noshot": "Pas de capture : le navigateur de Bird n'était pas disponible.",
};
const EN = {
  "sl.title": "Inspiration: {host}",
  "sl.open": "Open {host} in a new tab",
  "sl.shot.desktop": "Screenshot of {host} on a 1280 px screen, taken by Bird",
  "sl.shot.mobile": "Screenshot of {host} on a 360 px phone, taken by Bird",
  "sl.desktop": "Desktop",
  "sl.mobile": "Phone",
  "sl.palette": "Palette",
  "sl.role.background": "background",
  "sl.role.text": "text",
  "sl.role.accent": "accent",
  "sl.role.surface": "surface",
  "sl.role.muted": "secondary text",
  "sl.role.border": "border",
  "sl.copy": "Copy {hex}",
  "sl.copied": "{hex} copied",
  "sl.type": "Typography",
  "sl.headings": "Headings",
  "sl.body": "Body",
  "sl.others": "Others",
  "sl.scale": "Scale",
  "sl.rhythm": "Rhythm",
  "sl.spacing": "Spacing",
  "sl.unit": "{n} px base",
  "sl.radius": "Corners",
  "sl.pill": "pill",
  "sl.layout": "Structure",
  "sl.l.sticky": "sticky header",
  "sl.l.header": "header",
  "sl.l.nav": "menu of {n} links",
  "sl.l.hero": "hero banner",
  "sl.l.sections": "{n} sections",
  "sl.l.columns": "grids up to {n} columns",
  "sl.l.footer": "footer",
  "sl.l.container": "content width {n} px",
  "sl.l.fits": "fits 360 px",
  "sl.l.overflow": "overflows at 360 px",
  "sl.c.buttons": "{n} buttons",
  "sl.c.cards": "{n} cards",
  "sl.c.forms": "{n} forms",
  "sl.c.images": "{n} images",
  "sl.c.icons": "{n} icons",
  "sl.c.tables": "{n} tables",
  "sl.rule": "Inspiration, not copy: Bird takes principles (colours, rhythm, structure), never the site's text, logos or pictures.",
  "sl.credit": "Content and brands of {host}: © their owners.",
  "sl.source": "Looked at by Bird in its own browser, offline and without the site's scripts · source: {host}",
  "sl.source.css": "Read from the site's stylesheets (Bird's browser was not available) · source: {host}",
  "sl.noshot": "No screenshot: Bird's browser was not available.",
};
for (const [k, v] of Object.entries(FR)) STRINGS.fr[k] ??= v;
for (const [k, v] of Object.entries(EN)) STRINGS.en[k] ??= v;

const ROLES = new Set(["background", "text", "accent", "surface", "muted", "border"]);
const HEX = /^#[0-9a-f]{6}$/;
const B64 = /^[A-Za-z0-9+/=]{100,}$/;
const fmt = (s, vars) => String(s).replace(/\{(\w+)\}/g, (_, k) => (k in vars ? String(vars[k]) : ""));
const num = (v, lo = 0, hi = 1e6) => (Number.isFinite(Number(v)) && v >= lo && v <= hi ? Math.round(Number(v)) : null);
const word = (s, n = 40) => String(s ?? "").replace(/[\u0000-\u001f]/g, " ").trim().slice(0, n);

/** An https or http address to open, or "" (never another scheme). */
function safeUrl(u) {
  try {
    const x = new URL(String(u || ""));
    return x.protocol === "https:" || x.protocol === "http:" ? x.href : "";
  } catch {
    return "";
  }
}

/**
 * The card's content as data (pure, tested on its own): {host, url, title, rendered, shots: {desktop, mobile},
 * palette: [{hex, role, label, share}], type: [[label, value]], rhythm: [[label, value]], layout: [text],
 * components: [text], rule, credit, source}.
 */
export function siteLookView(w) {
  const host = word(w?.host, 80) || (safeUrl(w?.url) ? new URL(safeUrl(w.url)).hostname : "");
  const v = { host, url: safeUrl(w?.url), title: fmt(t("sl.title"), { host }), rendered: !!w?.rendered, shots: {},
    palette: [], type: [], rhythm: [], layout: [], components: [] };
  for (const k of ["desktop", "mobile"]) if (typeof w?.shots?.[k] === "string" && B64.test(w.shots[k])) v.shots[k] = w.shots[k];
  for (const p of (Array.isArray(w?.palette) ? w.palette : []).slice(0, 7)) {
    const hex = String(p?.hex || "").toLowerCase();
    if (!HEX.test(hex)) continue;
    const role = ROLES.has(p.role) ? p.role : "surface";
    const share = Number.isFinite(Number(p.share)) && p.share > 0 ? Math.round(Math.min(1, p.share) * 100) : null;
    v.palette.push({ hex, role, label: t(`sl.role.${role}`), share });
  }
  const f = w?.fonts || {};
  if (word(f.heading)) v.type.push([t("sl.headings"), word(f.heading)]);
  if (word(f.body)) v.type.push([t("sl.body"), word(f.body)]);
  const others = (Array.isArray(f.others) ? f.others : []).map((x) => word(x)).filter(Boolean).slice(0, 3);
  if (others.length) v.type.push([t("sl.others"), others.join(", ")]);
  const scale = (Array.isArray(w?.scale) ? w.scale : []).map((x) => num(x, 6, 400)).filter((x) => x != null).slice(0, 8);
  if (scale.length) v.type.push([t("sl.scale"), `${scale.join(" · ")} px`]);
  const space = (Array.isArray(w?.spacing) ? w.spacing : []).map((x) => num(x, 1, 400)).filter((x) => x != null).slice(0, 6);
  const unit = num(w?.unit, 1, 64);
  if (space.length) v.rhythm.push([t("sl.spacing"), `${space.join(" · ")} px${unit ? ` (${fmt(t("sl.unit"), { n: unit })})` : ""}`]);
  const radius = (Array.isArray(w?.radius) ? w.radius : [])
    .map((r) => (r === "pill" ? t("sl.pill") : num(r, 1, 400) != null ? `${num(r, 1, 400)} px` : ""))
    .filter(Boolean)
    .slice(0, 4);
  if (radius.length) v.rhythm.push([t("sl.radius"), radius.join(" · ")]);
  const l = w?.layout || {};
  if (l.header) v.layout.push(t(l.sticky ? "sl.l.sticky" : "sl.l.header"));
  if (l.nav && num(l.nav_links, 1, 500)) v.layout.push(fmt(t("sl.l.nav"), { n: num(l.nav_links) }));
  if (l.hero) v.layout.push(t("sl.l.hero"));
  if (num(l.sections, 1, 500)) v.layout.push(fmt(t("sl.l.sections"), { n: num(l.sections) }));
  if (num(l.columns, 2, 6) && num(l.grids, 1, 500)) v.layout.push(fmt(t("sl.l.columns"), { n: num(l.columns) }));
  if (l.footer) v.layout.push(t("sl.l.footer"));
  if (num(l.container, 300, 3000)) v.layout.push(fmt(t("sl.l.container"), { n: num(l.container) }));
  if (w?.fits_360 === true) v.layout.push(t("sl.l.fits"));
  else if (w?.fits_360 === false) v.layout.push(t("sl.l.overflow"));
  const c = w?.components || {};
  for (const k of ["buttons", "cards", "forms", "images", "icons", "tables"])
    if (num(c[k], 1, 5000)) v.components.push(fmt(t(`sl.c.${k}`), { n: num(c[k]) }));
  v.rule = t("sl.rule");
  v.credit = fmt(t("sl.credit"), { host });
  v.source = fmt(t(v.rendered ? "sl.source" : "sl.source.css"), { host });
  return v;
}

const urls = new Set(); // blob: addresses of the screenshots shown (one per picture, kept while the page lives)

function shot(b64, alt, cls) {
  const src = URL.createObjectURL(new Blob([b64ToBytes(b64)], { type: "image/jpeg" }));
  urls.add(src);
  return h("img", { class: cls, src, alt, loading: "lazy", decoding: "async" });
}

function swatch(p) {
  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 32 32");
  svg.setAttribute("class", "sl-chip");
  svg.setAttribute("aria-hidden", "true");
  const r = document.createElementNS(NS, "rect");
  for (const [k, val] of Object.entries({ x: "0.5", y: "0.5", width: "31", height: "31", rx: "8", fill: p.hex })) r.setAttribute(k, val);
  svg.append(r);
  const copy = () =>
    navigator.clipboard?.writeText(p.hex).then(
      () => toast(fmt(t("sl.copied"), { hex: p.hex })),
      () => {},
    );
  return h(
    "li",
    { class: "sl-swatch" },
    h(
      "button",
      { type: "button", class: "sl-swatch-btn", "aria-label": `${fmt(t("sl.copy"), { hex: p.hex })} (${p.label})`, onclick: copy },
      svg,
      h("span", { class: "sl-hex num", text: p.hex }),
      h("span", { class: "sl-role", text: p.share ? `${p.label} · ${p.share} %` : p.label }),
    ),
  );
}

const rows = (list) =>
  h(
    "dl",
    { class: "sl-dl" },
    list.map(([k, val]) => h("div", { class: "sl-dl-row" }, h("dt", { text: k }), h("dd", { text: val }))),
  );

/** The card (modules.js MODULES.sitelook). */
export function renderSiteLook(w) {
  const v = siteLookView(w);
  const title = h("h3", { class: "widget-title mod-title" }, icon("eye"), h("span", { text: v.title }));
  const open = v.url
    ? h(
        "a",
        { class: "btn btn-quiet btn-small sl-open", href: v.url, target: "_blank", rel: "noopener noreferrer nofollow",
          "aria-label": fmt(t("sl.open"), { host: v.host }) },
        icon("expand"),
        h("span", { class: "sl-open-host", text: v.host }),
      )
    : null;
  const shots = v.shots.desktop || v.shots.mobile
    ? h(
        "div",
        { class: `sl-shots${v.shots.mobile && v.shots.desktop ? " has-two" : ""}` },
        v.shots.desktop &&
          h("figure", { class: "sl-fig sl-fig-desktop" }, shot(v.shots.desktop, fmt(t("sl.shot.desktop"), { host: v.host }), "sl-img"),
            h("figcaption", { class: "sl-cap", text: t("sl.desktop") })),
        v.shots.mobile &&
          h("figure", { class: "sl-fig sl-fig-mobile" }, shot(v.shots.mobile, fmt(t("sl.shot.mobile"), { host: v.host }), "sl-img"),
            h("figcaption", { class: "sl-cap", text: t("sl.mobile") })),
      )
    : h("p", { class: "sl-noshot", text: t("sl.noshot") });
  const section = (label, body) => body && h("div", { class: "sl-part" }, h("h4", { class: "sl-h", text: label }), body);
  return h(
    "section",
    { class: "widget mod mod-sitelook", "aria-label": v.title },
    h("div", { class: "sl-head" }, title, open),
    shots,
    section(t("sl.palette"), v.palette.length ? h("ul", { class: "sl-palette" }, v.palette.map(swatch)) : null),
    h(
      "div",
      { class: "sl-cols" },
      section(t("sl.type"), v.type.length ? rows(v.type) : null),
      section(t("sl.rhythm"), v.rhythm.length ? rows(v.rhythm) : null),
    ),
    section(
      t("sl.layout"),
      v.layout.length || v.components.length
        ? h("ul", { class: "sl-tags" }, [...v.layout, ...v.components].map((x) => h("li", { class: "sl-tag", text: x })))
        : null,
    ),
    h("p", { class: "sl-rule" }, icon("shield"), h("span", { text: v.rule })),
    h("p", { class: "widget-source", text: `${v.source} · ${v.credit}` }),
  );
}

/** The card as plain text (copy, export). */
export function siteLookText(w) {
  const v = siteLookView(w);
  return [
    v.title,
    v.url,
    v.palette.length ? `${t("sl.palette")} : ${v.palette.map((p) => `${p.hex} (${p.label})`).join(", ")}` : "",
    ...v.type.map(([k, val]) => `${k} : ${val}`),
    ...v.rhythm.map(([k, val]) => `${k} : ${val}`),
    v.layout.length || v.components.length ? `${t("sl.layout")} : ${[...v.layout, ...v.components].join(", ")}` : "",
    v.rule,
    v.source,
  ]
    .filter(Boolean)
    .join("\n");
}
