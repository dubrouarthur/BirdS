// Unit tests of the tap-water card (water.js): strings in both languages, result and year lines, facts, next asks,
// the plain-text copy, and the card itself under the tiny DOM (verdict in words, conclusion quoted, source and
// licence linked, nothing from a hostile string interpreted). Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
globalThis.CustomEvent = class {};

const { state } = await import("../../birds/web/static/core.js");
const { WATER_STRINGS, factRows, paramName, renderWater, resultText, waterAsks, waterText, yearLine } = await import(
  "../../birds/web/static/water.js"
);

state.prefs.lang = "fr";

test("French first, English parity: the same keys, no empty string, the same placeholders", () => {
  const { fr, en } = WATER_STRINGS;
  assert.deepEqual(Object.keys(fr).sort(), Object.keys(en).sort());
  for (const k of Object.keys(fr)) {
    assert.ok(fr[k] && en[k], k);
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(fr[k]), vars(en[k]), k);
  }
});

const W = {
  type: "water",
  v: 1,
  commune: { name: "Roubaix", code: "59512", dept: { code: "59", name: "Nord" } },
  sample: {
    date: "2026-11-18",
    network: { code: "059000488", name: "RESEAU EXEMPLE CENTRE" },
    verdict: "ok",
    conclusion: "Eau d'alimentation conforme <b>aux</b> exigences.",
    operator: "EXEMPLE DISTRIBUTION",
    owner: "SYNDICAT EXEMPLE",
    measured: 42,
    params: [
      { key: "nitrates", label: "Nitrates (en NO3)", value: "21", number: 21, unit: "mg/L", limit: "≤ 50 mg/L", reference: "", ratio: 0.42 },
      { key: "ph", label: "pH", value: "", number: 7.6, unit: "", limit: "", reference: "≥ 6,5 et ≤ 9", ratio: null },
      { key: "zzz", label: "Paramètre inconnu", value: "<0,5", number: null, unit: "µg/l", limit: "", reference: "", ratio: null },
    ],
  },
  year: { since: "2025-12-20", samples: 5, ok: 3, refs: 1, bad: 1, unknown: 0, timeline: [
    { date: "2025-12-20", verdict: "ok" }, { date: "2026-03-10", verdict: "bad" }, { date: "2026-11-18", verdict: "ok" },
  ] },
  networks: { count: 2, others: [{ code: "059000123", name: "RESEAU EXEMPLE NORD", date: "2026-08-14", verdict: "ok" }] },
  source: { label: "Hub'Eau · contrôle sanitaire (ministère de la Santé, ARS)", url: "https://hubeau.eaufrance.fr/page/api-qualite-eau-potable" },
  license: { label: "Licence Ouverte 2.0", url: "https://www.etalab.gouv.fr/licence-ouverte-open-licence/" },
};

test("results as the lab wrote them, else the number in the reader's locale; friendly names, the lab's otherwise", () => {
  assert.equal(resultText(W.sample.params[0]), "21 mg/L");
  assert.equal(resultText(W.sample.params[1]), "7,6");
  assert.equal(resultText(W.sample.params[2]), "<0,5 µg/l");
  assert.equal(paramName(W.sample.params[0]), "Nitrates");
  assert.equal(paramName(W.sample.params[2]), "Paramètre inconnu");
  state.prefs.lang = "en";
  assert.equal(resultText(W.sample.params[1]), "7.6");
  state.prefs.lang = "fr";
});

test("the year's line counts samples within the limits (references aside) and the others, singular and plural", () => {
  assert.equal(yearLine(W.year), "5 prélèvements · 4 conformes aux limites · 1 non conforme");
  assert.equal(yearLine({ samples: 1, ok: 1, refs: 0, bad: 0 }), "1 prélèvement · 1 conforme aux limites");
  assert.equal(yearLine({ samples: 0 }), "");
});

test("facts: network with its code, operator, owner, the other networks with their date and verdict", () => {
  const rows = factRows(W);
  assert.deepEqual(rows[0], ["Réseau", "RESEAU EXEMPLE CENTRE (059000488)"]);
  assert.deepEqual(rows[1], ["Exploitant", "EXEMPLE DISTRIBUTION"]);
  assert.deepEqual(rows[2], ["Responsable", "SYNDICAT EXEMPLE"]);
  assert.deepEqual(rows[3], ["Autres réseaux", "RESEAU EXEMPLE NORD · 14 août 2026 · conforme"]);
});

test("next asks start other cards about the same commune", () => {
  assert.deepEqual(waterAsks(W), ["Code postal et population de Roubaix", "Météo à Roubaix demain"]);
  assert.deepEqual(waterAsks({}), []);
});

test("the copy holds the verdict, the conclusion, each result with its limit, the year, and the source", () => {
  const t = waterText(W);
  assert.match(t, /^Eau du robinet — Roubaix : Conforme \(Prélèvement du 18 novembre 2026\)/);
  assert.match(t, /Conclusion de l'ARS : « Eau d'alimentation conforme <b>aux<\/b> exigences. »/);
  assert.match(t, /- Nitrates : 21 mg\/L \(limite ≤ 50 mg\/L\)/);
  assert.match(t, /- pH : 7,6 \(référence ≥ 6,5 et ≤ 9\)/);
  assert.match(t, /Données : Hub'Eau .* · Licence Ouverte 2.0$/);
  assert.match(waterText(W, true), /\[Licence Ouverte 2.0\]\(https:\/\/www.etalab.gouv.fr/);
  assert.equal(waterText({ type: "other" }), "");
});

test("the card: verdict in words, data attributes, conclusion as text, gauge width by CSSOM, source and licence links", () => {
  const el = renderWater(W);
  assert.equal(el.getAttribute("data-widget"), "water");
  assert.equal(el.getAttribute("data-verdict"), "ok");
  const text = el.textContent;
  assert.match(text, /Conforme/);
  assert.match(text, /Eau d'alimentation conforme <b>aux<\/b> exigences\./); // a string, never markup
  assert.match(text, /42 paramètres analysés au total/);
  assert.match(text, /Autres réseaux/);
  const many = renderWater({ ...W, sample: { ...W.sample, params: Array.from({ length: 7 }, (_, i) => ({ ...W.sample.params[0], key: `k${i}` })) } });
  assert.equal(many.querySelectorAll(".wq-param").length, 7); // all in the card, 2 behind the disclosure
  assert.match(many.textContent, /2 autres résultats/);
  const links = el.querySelectorAll("a");
  assert.ok(links.some((a) => a.getAttribute("href") === W.source.url));
  assert.ok(links.some((a) => a.getAttribute("href") === W.license.url));
  const fill = el.querySelectorAll(".wq-gauge-fill");
  assert.equal(fill.length, 1);
  assert.equal(fill[0].getAttribute("style"), null); // no style attribute: the strict CSP would drop it
  assert.equal(renderWater({ type: "water" }), null);
  assert.equal(renderWater({ ...W, sample: { ...W.sample, verdict: "<img>" } }).getAttribute("data-verdict"), "unknown");
});
