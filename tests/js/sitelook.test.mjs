// Unit tests of the « Inspiration » card (sitelook.js, look_at_site): strings in both languages, the facts as the tool
// gave them (palette with roles, fonts, scale, rhythm, structure), screenshots shown from blob: addresses only (strict
// CSP), colours as SVG fills (no style attribute), the site's own words shown as text only, the source and the
// « inspiration, not copy » rule always there, the fallback without a browser said plainly.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
globalThis.CustomEvent = class {};
if (!document.createElementNS) document.createElementNS = (_ns, tag) => document.createElement(tag);
const blobs = [];
URL.createObjectURL = (b) => {
  blobs.push(b);
  return `blob:bird/${blobs.length}`;
};

const { state } = await import("../../birds/web/static/core.js");
const { STRINGS } = await import("../../birds/web/static/i18n.js");
const sl = await import("../../birds/web/static/sitelook.js");
const sp = (x) => (typeof x === "string" ? x.replace(/[  ]/g, " ") : x);
const deep = (x) => JSON.parse(sp(JSON.stringify(x)));

const SHOT = "/9j/" + "A".repeat(400);
// the card as birds/harness/tools/site.py card() builds it
const CARD = {
  type: "sitelook", v: 1, lang: "fr", url: "https://stripe.com/fr", host: "stripe.com", title: "Stripe", rendered: true,
  palette: [
    { hex: "#ffffff", role: "background", share: 0.62 },
    { hex: "#0a2540", role: "text", share: 0.3 },
    { hex: "#635bff", role: "accent" },
    { hex: "url(javascript:x)", role: "accent" },
    { hex: "#F6F9FC", role: "made-up" },
  ],
  fonts: { heading: "Sohne", body: "Sohne", others: ["SourceCodePro", "<b>x</b>"] },
  scale: [14, 16, 18, 24, 32, 48, 94],
  spacing: [4, 8, 16, 24, 48], unit: 8, radius: [4, 8, "pill"],
  layout: { header: true, sticky: true, nav: true, nav_links: 7, hero: true, sections: 9, grids: 3, columns: 3,
    footer: true, container: 1080 },
  components: { buttons: 12, cards: 6, forms: 1, images: 14, icons: 20, tables: 0 },
  fits_360: true,
  shots: { desktop: SHOT, mobile: SHOT },
};

test("French first, English parity: the same keys, no empty string, the same placeholders", () => {
  const keys = (lang) => Object.keys(STRINGS[lang]).filter((k) => k.startsWith("sl."));
  assert.deepEqual(keys("fr").sort(), keys("en").sort());
  assert.ok(keys("fr").length >= 40);
  for (const k of keys("fr")) {
    assert.ok(STRINGS.fr[k] && STRINGS.en[k], k);
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(STRINGS.fr[k]), vars(STRINGS.en[k]), k);
  }
  for (const k of ["tool.look_at_site", "live.look_at_site"]) assert.ok(STRINGS.fr[k] && STRINGS.en[k], k);
});

test("the facts in words: palette with roles, type, rhythm, structure", () => {
  state.prefs.lang = "fr";
  const v = deep(sl.siteLookView(CARD));
  assert.equal(v.title, "Inspiration : stripe.com");
  assert.equal(v.url, "https://stripe.com/fr");
  assert.deepEqual(v.palette.map((p) => [p.hex, p.label]), [
    ["#ffffff", "fond"], ["#0a2540", "texte"], ["#635bff", "accent"], ["#f6f9fc", "surface"],
  ]); // a value that is not a colour is left out, an unknown role becomes « surface »
  assert.equal(v.palette[0].share, 62);
  assert.deepEqual(v.type[0], ["Titres", "Sohne"]);
  assert.deepEqual(v.type[2], ["Autres", "SourceCodePro, <b>x</b>"]);
  assert.equal(v.type[3][1], "14 · 16 · 18 · 24 · 32 · 48 · 94 px");
  assert.equal(v.rhythm[0][1], "4 · 8 · 16 · 24 · 48 px (base 8 px)");
  assert.equal(v.rhythm[1][1], "4 px · 8 px · pilule");
  assert.deepEqual(v.layout, [
    "en-tête fixe", "menu de 7 liens", "bandeau d'accroche", "9 sections", "grilles jusqu'à 3 colonnes", "pied de page",
    "largeur de contenu 1080 px", "tient sur 360 px",
  ]);
  assert.deepEqual(v.components, ["12 boutons", "6 cartes", "1 formulaires", "14 images", "20 icônes"]);
  assert.match(v.rule, /^Inspiration, pas copie/);
  assert.match(v.source, /hors ligne et sans les scripts du site · source : stripe\.com/);
});

test("the card: screenshots from blob: addresses, swatches as SVG fills, no style attribute, text only", () => {
  state.prefs.lang = "fr";
  blobs.length = 0;
  const el = sl.renderSiteLook(CARD);
  assert.ok(el.className.includes("mod-sitelook"));
  assert.equal(sp(el.getAttribute("aria-label")), "Inspiration : stripe.com");
  const imgs = el.querySelectorAll("img");
  assert.equal(imgs.length, 2);
  for (const img of imgs) assert.match(img.getAttribute("src"), /^blob:/); // never data: nor the site's own address
  assert.match(sp(imgs[0].getAttribute("alt")), /Capture de stripe\.com sur un écran de 1280 px/);
  assert.equal(blobs.length, 2);
  assert.equal(blobs[0].type, "image/jpeg");
  const rects = el.querySelectorAll("rect");
  assert.deepEqual(rects.map((r) => r.getAttribute("fill")), ["#ffffff", "#0a2540", "#635bff", "#f6f9fc"]);
  const btn = el.querySelectorAll(".sl-swatch-btn")[0];
  assert.match(sp(btn.getAttribute("aria-label")), /Copier #ffffff \(fond\)/);
  const a = el.querySelector("a");
  assert.equal(a.getAttribute("href"), "https://stripe.com/fr");
  assert.equal(a.getAttribute("rel"), "noopener noreferrer nofollow");
  assert.equal(el.querySelectorAll("b").length, 0); // a font name with markup stays text
  assert.match(sp(el.querySelector(".sl-rule").textContent), /jamais les textes, logos ni images du site/);
  assert.match(sp(el.querySelector(".widget-source").textContent), /© leurs titulaires/);
  for (const n of el._all()) assert.equal(n.getAttribute?.("style") ?? null, null); // strict CSP
});

test("without Bird's browser: no screenshot, the reason said, the style sheets named as the source", () => {
  state.prefs.lang = "fr";
  const el = sl.renderSiteLook({ ...CARD, rendered: false, shots: {}, fits_360: undefined });
  assert.equal(el.querySelectorAll("img").length, 0);
  assert.match(sp(el.querySelector(".sl-noshot").textContent), /navigateur de Bird n'était pas disponible/);
  assert.match(sp(el.querySelector(".widget-source").textContent), /^Lu dans les feuilles de style du site/);
});

test("hostile or broken values: a javascript: link is never offered, a picture that is not base64 is not shown", () => {
  state.prefs.lang = "fr";
  const el = sl.renderSiteLook({ type: "sitelook", url: "javascript:alert(1)", host: "x.com",
    shots: { desktop: "<svg onload=alert(1)>" }, palette: "nope", fonts: null, layout: 3 });
  assert.equal(el.querySelector("a"), null);
  assert.equal(el.querySelectorAll("img").length, 0);
  assert.equal(el.querySelectorAll(".sl-swatch").length, 0);
});

test("English and plain text", () => {
  state.prefs.lang = "en";
  const text = sp(sl.siteLookText(CARD));
  assert.match(text, /^Inspiration: stripe\.com\nhttps:\/\/stripe\.com\/fr\nPalette : #ffffff \(background\)/);
  assert.match(text, /Inspiration, not copy/);
  assert.match(text, /source: stripe\.com$/);
  state.prefs.lang = "fr";
});

test("the card is a harness module", async () => {
  const src = await import("node:fs").then((fs) => fs.readFileSync(new URL("../../birds/web/static/modules.js", import.meta.url), "utf8"));
  assert.match(src, /sitelook: renderSiteLook/);
  assert.match(src, /w\.type === "sitelook"\) return siteLookText/);
});
