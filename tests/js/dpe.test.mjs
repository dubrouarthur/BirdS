// Unit tests of the energy-label card (dpe.js): strings in both languages, the place and its communes, the bars
// (each with its letter, its share and its count in text, colour as a support), the tiles, the reserve, the small
// state that shows no figure, next asks, the plain-text copy, and nothing from a hostile string interpreted.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
globalThis.CustomEvent = class {};

const { state } = await import("../../birds/web/static/core.js");
const { DPE_STRINGS, communesLine, dpeAsks, dpeText, fmtDay, periodLine, placeTitle, renderDpe } = await import(
  "../../birds/web/static/dpe.js"
);

state.prefs.lang = "fr";
const nb = (s) => s.replace(/[  ]/g, " ");

test("French first, English parity: the same keys, no empty string, the same placeholders", () => {
  const { fr, en } = DPE_STRINGS;
  assert.deepEqual(Object.keys(fr).sort(), Object.keys(en).sort());
  for (const k of Object.keys(fr)) {
    assert.ok(fr[k] && en[k], k);
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(fr[k]), vars(en[k]), k);
  }
});

// the card as the tool builds it from ADEME's real aggregates of 2026-12-09 (Roubaix, INSEE 59512)
const W = {
  type: "dpe",
  v: 1,
  place: { kind: "commune", label: "Roubaix", postcode: "59100", insee: "59512", communes: [], more: 0 },
  total: 27985,
  min_total: 30,
  asof: "2026-12-09",
  source: { label: "ADEME, DPE Logements existants (depuis juillet 2021)", url: "https://data.ademe.fr/datasets/dpe03existant" },
  license: { label: "Licence Ouverte 2.0", url: "https://www.etalab.gouv.fr/licence-ouverte-open-licence/" },
  small: false,
  labels: [
    { k: "A", n: 61, pct: 0.2 },
    { k: "B", n: 1484, pct: 5.3 },
    { k: "C", n: 11809, pct: 42.2 },
    { k: "D", n: 8119, pct: 29.0 },
    { k: "E", n: 4627, pct: 16.5 },
    { k: "F", n: 1296, pct: 4.6 },
    { k: "G", n: 589, pct: 2.1 },
  ],
  top: "C",
  sieves: { n: 1885, pct: 6.7 },
  median: { conso: 179, ges: 17 },
  period: { from: "2021-07-01", to: "2026-12-01" },
};
const CODE = { ...W, place: { kind: "postcode", label: "48000", postcode: "48000", insee: "", communes: ["Mende", "Badaroux", "Barjac"], more: 9 } };
const SMALL = { type: "dpe", v: 1, place: W.place, total: null, min_total: 30, asof: "2026-12-09", source: W.source, license: W.license, small: true };

test("the place, its communes and the period in words", () => {
  assert.equal(placeTitle(W), "Roubaix");
  assert.equal(placeTitle(CODE), "Code postal 48000");
  assert.equal(communesLine(W), "");
  assert.equal(communesLine(CODE), "Mende, Badaroux, Barjac et 9 autres");
  assert.equal(communesLine({ place: { kind: "postcode", communes: ["Paris"], more: 0 } }), "Paris");
  assert.equal(communesLine({ place: { kind: "postcode", communes: ["A"], more: 1 } }), "A et 1 autre");
  assert.equal(periodLine(W), "du 1 juillet 2021 au 1 décembre 2026");
  assert.equal(periodLine({ period: { from: "x", to: "" } }), "");
  assert.equal(fmtDay("<x>"), "");
});

test("the card: seven bars, each with its letter, share and count in text; tiles, reserve, source and licence", () => {
  const el = renderDpe(W);
  assert.equal(el.getAttribute("data-widget"), "dpe");
  assert.equal(el.getAttribute("data-small"), "0");
  const rows = el.querySelectorAll(".dpe-row");
  assert.deepEqual(rows.map((r) => r.getAttribute("data-label")), ["A", "B", "C", "D", "E", "F", "G"]);
  for (const r of rows) {
    // never a colour alone: the letter, the share and the count are text, and the row has its sentence for a screen reader
    assert.match(nb(r.textContent), /^[A-G]\d+,\d %[\d ]+$/);
    assert.match(nb(r.getAttribute("aria-label")), /^Étiquette [A-G] : \d+,\d %, [\d ]+ diagnostics$/);
    assert.equal(r.querySelectorAll(".dpe-letter").length, 1);
  }
  assert.equal(nb(rows[2].getAttribute("aria-label")), "Étiquette C : 42,2 %, 11 809 diagnostics");
  const widths = el.querySelectorAll(".dpe-fill").map((f) => Number(f.getAttribute("data-width")));
  assert.equal(widths[2], 100); // the largest share fills the track, the others in proportion
  assert.ok(Math.abs(widths[3] - (100 * 29.0) / 42.2) < 0.1 && widths[0] >= 1.5);
  assert.equal(el.querySelectorAll(".dpe-fill")[2].style.inlineSize, "100.0%"); // CSSOM, no style attribute (strict CSP)
  const text = nb(el.textContent);
  assert.match(text, /Roubaix/);
  assert.match(text, /27 985 diagnostics · du 1 juillet 2021 au 1 décembre 2026/);
  assert.match(text, /Étiquette la plus fréquenteC/);
  assert.match(text, /Passoires énergétiques \(F et G\)6,7 %1 885 diagnostics/);
  assert.match(text, /Consommation médiane179 kWh\/m²\/anénergie primaire/);
  assert.match(text, /Émissions médianes17 kg CO₂\/m²\/an/);
  assert.match(text, /Seuls les logements diagnostiqués depuis juillet 2021 sont comptés : ce n'est pas tout le parc/);
  assert.match(text, /Bird n'affiche jamais le DPE d'une adresse/);
  assert.match(text, /A : très performant · G : très peu performant/);
  assert.match(text, /consulté le 9 décembre 2026/);
  const hrefs = el.querySelectorAll("a").map((a) => a.getAttribute("href"));
  for (const u of [W.source.url, W.license.url]) assert.ok(hrefs.includes(u), u);
  for (const a of el.querySelectorAll("a")) assert.equal(a.getAttribute("rel"), "noopener noreferrer");
});

test("a postcode names its communes; a missing median shows no tile rather than a zero", () => {
  const el = renderDpe({ ...CODE, median: { conso: null, ges: null } });
  assert.match(el.textContent, /Code postal 48000/);
  assert.match(el.textContent, /Mende, Badaroux, Barjac et 9 autres/);
  assert.equal(el.querySelectorAll(".dpe-tile").length, 2);
});

test("under the minimum count: no bar, no figure, the reason in words", () => {
  const el = renderDpe(SMALL);
  assert.equal(el.getAttribute("data-small"), "1");
  assert.equal(el.querySelectorAll(".dpe-row").length + el.querySelectorAll(".dpe-tile").length, 0);
  assert.match(el.textContent, /Moins de 30 diagnostics ici : la répartition n'est pas affichée/);
  assert.doesNotMatch(el.textContent.replace("30", ""), /\d+ diagnostics/);
  assert.match(dpeText(SMALL), /Moins de 30 diagnostics ici/);
  // a card that says « not small » but holds no label is shown as small, never as empty bars
  assert.equal(renderDpe({ ...W, labels: [] }).getAttribute("data-small"), "1");
});

test("the copy holds every label with its share and count, the medians, the reserve and the source", () => {
  const t = nb(dpeText(W));
  assert.match(t, /^Étiquettes énergie des logements — Roubaix\n27 985 diagnostics, du 1 juillet 2021 au 1 décembre 2026\n- Étiquette A : 0,2 %, 61 diagnostics/);
  assert.match(t, /- Étiquette G : 2,1 %, 589 diagnostics/);
  assert.match(t, /Étiquette la plus fréquente : C/);
  assert.match(t, /Passoires énergétiques \(F et G\) : 6,7 % \(1 885 diagnostics\)/);
  assert.match(t, /Consommation médiane : 179 kWh\/m²\/an \(énergie primaire\)/);
  assert.match(t, /ce n'est pas tout le parc/);
  assert.match(t, /Données : ADEME, DPE Logements existants \(depuis juillet 2021\) · Licence Ouverte 2\.0 · consulté le 9 décembre 2026$/);
  assert.match(dpeText(W, true), /\[Licence Ouverte 2\.0\]\(https:\/\/www\.etalab\.gouv\.fr/);
  assert.equal(dpeText({ type: "other" }), "");
});

test("next asks start other cards about the same commune; a postcode of several communes offers none", () => {
  assert.deepEqual(dpeAsks(W), ["Risques naturels à Roubaix", "Qualité de l'air à Roubaix"]);
  assert.deepEqual(dpeAsks(CODE), []);
  assert.deepEqual(dpeAsks({ place: { kind: "postcode", communes: ["Paris"], more: 0 } }), ["Étiquettes énergie à Paris", "Risques naturels à Paris"]);
  assert.deepEqual(dpeAsks({}), []);
});

test("nothing without a place; hostile strings stay text; an unknown label is dropped; a source elsewhere is no link", () => {
  assert.equal(renderDpe({ type: "dpe" }), null);
  assert.equal(renderDpe({ type: "other", place: {} }), null);
  const el = renderDpe({
    ...W,
    place: { kind: "commune", label: "<img src=x onerror=alert(1)>" },
    labels: [...W.labels, { k: "Z\" onload=1", n: 5, pct: 1 }, { k: "A", n: "x", pct: 1 }],
    top: "<b>C</b>",
    source: { label: "<script>alert(1)</script>", url: "javascript:alert(1)" },
  });
  assert.match(el.textContent, /<img src=x onerror=alert\(1\)>/);
  assert.equal(el.querySelectorAll("script").length + el.querySelectorAll("img").length + el.querySelectorAll("b").length, 0);
  assert.equal(el.querySelectorAll(".dpe-row").length, 7);
  assert.ok(!el.querySelectorAll("a").some((a) => String(a.getAttribute("href")).startsWith("javascript")));
});

test("English: the same card in English words and number format", () => {
  state.prefs.lang = "en";
  const el = renderDpe(W);
  const text = nb(el.textContent);
  assert.match(text, /Home energy labels/);
  assert.match(text, /27,985 diagnostics · from 1 July 2021 to 1 December 2026/);
  assert.match(text, /Energy sieves \(F and G\)6\.7%1,885 diagnostics/);
  assert.match(text, /Only dwellings diagnosed since July 2021 are counted: this is not the whole housing stock/);
  assert.equal(el.querySelectorAll(".dpe-row")[2].getAttribute("aria-label"), "Label C: 42.2%, 11,809 diagnostics");
  assert.equal(placeTitle(CODE), "Postcode 48000");
  assert.equal(communesLine(CODE), "Mende, Badaroux, Barjac and 9 more");
  assert.deepEqual(dpeAsks(W), ["Natural risks in Roubaix", "Air quality in Roubaix"]);
  state.prefs.lang = "fr";
});
