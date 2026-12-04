// The sources of a deck in the preview (birds/canvas/citations.py → canvas.js): a chip per citation that names and
// links its source, the slide's one source in its footer, the « Sources » slide (one row per source, a short
// readable link, continued on « Sources (suite) »), the picture credit and its ⓘ, and the keyboard and phone
// rules (a chip opens, it never starts editing; a touch on a chip never opens the presenter).
// Under Node with the tiny DOM of tests/fixtures/fakedom.mjs. Run: node --test tests/js/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

const document = install();
globalThis.window.matchMedia ??= () => ({ matches: false, addEventListener() {} });

const { citeParts, shortLink, creditText } = await import("../../birds/web/static/canvas.js");
const { CANVAS_STRINGS } = await import("../../birds/web/static/canvas-i18n.js");

const all = (el) => [el, ...(el.childNodes || []).flatMap((c) => all(c))];
const byClass = (el, cls) => all(el).filter((e) => String(e.attributes?.class || e.className || "").split(/\s+/).includes(cls));
const attr = (e, k) => (e.getAttribute ? e.getAttribute(k) : e.attributes?.[k]);

const SOURCES = [
  { n: 1, title: "Le télétravail en 2023", site: "DARES", licence: "", url: "https://dares.travail-emploi.gouv.fr/publication/le-teletravail-en-2023" },
  { n: 2, title: "Boulogne (rivière)", site: "Wikipédia · Wikidata", licence: "CC BY-SA 4.0 · données CC0", url: "https://fr.wikipedia.org/wiki/Boulogne_(rivi%C3%A8re)" },
  { n: 3, title: "Sans lien", site: "Exemple", licence: "", url: "" },
]; // prettier-ignore

test("a chip names its source, links it, and a chip without a link still reads its name", () => {
  citeParts.setSources(SOURCES);
  const chip = citeParts.citeChip("1");
  const a = all(chip).find((e) => e.tagName === "A");
  assert.equal(attr(a, "href"), SOURCES[0].url);
  assert.equal(attr(a, "rel"), "noopener noreferrer");
  assert.match(attr(a, "aria-label"), /Le télétravail en 2023/);
  assert.match(attr(a, "data-tip"), /DARES/);
  const plain = citeParts.citeChip("3"); // no address: a span whose name is real text (an aria-label on a span is ignored)
  assert.ok(!all(plain).some((e) => e.tagName === "A"));
  assert.ok(byClass(plain, "sr-only").some((e) => /Sans lien/.test(e.textContent)));
});

test("a chip of another deck never keeps the names of the previous one", () => {
  citeParts.setSources([]);
  const chip = citeParts.citeChip("1");
  assert.ok(!all(chip).some((e) => e.tagName === "A"));
  assert.doesNotMatch(chip.textContent, /télétravail/);
});

test("the slide's one source: « Source : site · licence », linked, never a raw address", () => {
  const el = citeParts.slideSource({ sources: SOURCES }, { cite: [2] });
  assert.equal(el.tagName, "A");
  assert.equal(attr(el, "href"), SOURCES[1].url);
  assert.match(el.textContent, /Wikipédia · Wikidata · CC BY-SA 4.0 · données CC0/);
  assert.doesNotMatch(el.textContent, /https?:/);
  assert.equal(citeParts.slideSource({ sources: SOURCES }, {}), null);
});

test("a short link is decoded, without scheme, cut in the middle", () => {
  assert.equal(shortLink("https://fr.wikipedia.org/wiki/Boulogne_(rivi%C3%A8re)"), "fr.wikipedia.org/wiki/Boulogne_(rivière)");
  const s = shortLink(`https://www.example.org/${"a".repeat(80)}/fin.html`);
  assert.ok([...s].length <= 48 && s.includes("…") && s.startsWith("example.org/") && s.endsWith("fin.html"));
  assert.equal(shortLink("pas une adresse"), "");
});

test("the Sources slide: its own rows only, numbered for a screen reader, credits on the last one", () => {
  const many = Array.from({ length: 8 }, (_, i) => ({ n: i + 1, title: `Page ${i + 1}`, site: "Site", licence: "", url: `https://s${i}.org/p` }));
  const doc = { sources: many, blocks: [], media: {} };
  const foot = () => null;
  const first = citeParts.sourcesSlide(doc, { id: "b8", title: "Sources", role: "sources", range: [1, 6] }, foot);
  const second = citeParts.sourcesSlide(doc, { id: "b9", title: "Sources (suite)", role: "sources", range: [7, 8] }, foot);
  const rows = (el) => byClass(el, "cv-src-list")[0].children;
  assert.equal(rows(first).length, 6);
  assert.deepEqual(rows(second).map((li) => byClass(li, "cv-src-n")[0].textContent), ["7", "8"]);
  assert.equal(attr(byClass(second, "cv-src-list")[0], "start"), "7");
  // the numbers are read (the list's own markers are hidden by the design)
  assert.ok(!byClass(first, "cv-src-n").some((e) => attr(e, "aria-hidden") === "true"));
  assert.ok(byClass(all(first)[0], "cv-src-2col").length === 1); // past three rows: two columns, never clipped
  assert.ok(!all(first).some((e) => /^https?:\/\//.test(e.childNodes?.length === 1 ? e.textContent : "")));
});

test("a picture credit: the line, and the ⓘ that opens it on a narrow slide", () => {
  const box = citeParts.creditBox({ source: "https://commons.wikimedia.org/wiki/File:X.jpg" }, "Image : A. Auteur", "span", "cv-credit");
  assert.equal(byClass(box, "cv-credit-line").length, 1);
  const details = all(box).find((e) => e.tagName === "DETAILS");
  const summary = all(details).find((e) => e.tagName === "SUMMARY");
  assert.ok(attr(summary, "aria-label"));
  assert.ok(all(box).some((e) => e.tagName === "A" && attr(e, "href") === "https://commons.wikimedia.org/wiki/File:X.jpg"));
  // « Image », not « Photo »: a painting or a map is credited too
  assert.match(creditText("Pymouss, F. Lamiot — CC BY-SA 3.0 — Wikimedia Commons"), /^Image ?: Pymouss, F\. Lamiot · CC BY-SA 3\.0 · Wikimedia Commons$/);
});

test("a chip, a link or a credit is its own control: the editing and the presenter leave it alone", () => {
  for (const sel of ["a", "summary", "details", ".cv-cite", ".cv-slide-src"]) assert.ok(citeParts.OWN_CONTROLS.includes(sel));
  const src = readFileSync(new URL("../../birds/web/static/canvas.js", import.meta.url), "utf8");
  // the slide's « touch to present » and the field's click / Enter both skip OWN_CONTROLS
  assert.match(src, /isPhone\(\) \|\| e\.target\.closest\(`\.cv-block-tools, \.cv-pop, \$\{OWN_CONTROLS\}`\)/);
  // start(e): the caret where the person clicked (fix/doc-footnote-edit), start() from the keyboard
  assert.match(src, /e\.target\.closest\?\.\(OWN_CONTROLS\)\) return;\s*start\(e?\);/);
});

test("the chip's tooltip is a fixed dark tip in every theme (white on white on the night theme before)", () => {
  const css = readFileSync(new URL("../../birds/web/static/canvas.css", import.meta.url), "utf8");
  const at = css.indexOf(".cv-cite-tip {");
  const rule = css.slice(at, css.indexOf("}", at));
  assert.match(rule, /background: #161b26;/);
  assert.doesNotMatch(rule, /background: var\(--t-navy\)/);
});

test("a chip's tooltip is drawn over the page, inside the viewport, never clipped by the slide body", () => {
  const { citeTipPlace } = citeParts;
  // a chip at the right of the screen: the tip ends 8 px before the edge (it spanned 1051-1293 in a 1231 px body)
  assert.deepEqual(citeTipPlace({ left: 1160, right: 1172, top: 400, bottom: 412, width: 12 }, 242, 40, 1280, 900), { x: 1030, y: 354 });
  // a chip at the left: the tip starts 8 px in
  assert.deepEqual(citeTipPlace({ left: 4, right: 16, top: 400, bottom: 412, width: 12 }, 242, 40, 360, 800), { x: 8, y: 354 });
  // a chip on the first line of the screen: the tip goes below it
  assert.deepEqual(citeTipPlace({ left: 100, right: 112, top: 20, bottom: 32, width: 12 }, 100, 40, 360, 800), { x: 56, y: 38 });
  const css = readFileSync(new URL("../../birds/web/static/canvas.css", import.meta.url), "utf8");
  assert.doesNotMatch(css, /\[data-tip\]:hover::after/); // a pseudo-element inside the slide was clipped by it
  const tip = css.slice(css.indexOf(".cv-cite-tip {"), css.indexOf("}", css.indexOf(".cv-cite-tip {")));
  assert.match(tip, /position: fixed;/);
  assert.match(tip, /pointer-events: none;/);
});

test("the chip is a pill around its number, never a thin line under it (sup's line-height 0)", () => {
  const css = readFileSync(new URL("../../birds/web/static/canvas.css", import.meta.url), "utf8");
  const at = css.indexOf(".cv-cite > a,\n.cv-cite > span {");
  assert.ok(at > 0);
  assert.match(css.slice(at, css.indexOf("}", at)), /line-height: 1;/);
});

test("a card carries no initial in a circle, as in the .pptx: an accent edge (steps keep their numbers)", () => {
  const src = readFileSync(new URL("../../birds/web/static/canvas.js", import.meta.url), "utf8");
  const css = readFileSync(new URL("../../birds/web/static/canvas.css", import.meta.url), "utf8");
  assert.match(src, /layout === "steps" \? h\("span", \{ class: "cv-step-n"/);
  assert.doesNotMatch(src, /initialOf|is-dot/);
  assert.match(css, /\.cv-cards li \{\n  border-block-start: 0\.45cqi solid var\(--t-accent\);/);
});

test("FR/EN parity of the new strings", () => {
  for (const k of ["cv.photo", "cv.cite.foot", "cv.cite.label", "cv.cite.n", "cv.sources.list", "cv.sources.photos"])
    assert.ok(CANVAS_STRINGS.fr[k] && CANVAS_STRINGS.en[k], k);
});
