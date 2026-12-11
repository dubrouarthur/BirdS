// Unit tests of the risks card (risks.js): strings in both languages, Géorisques' statuses in words, the summary
// line, next asks, the plain-text copy, and the card itself under the tiny DOM (address and commune modes, the
// official report linked, the « not the regulatory statement » note, source and licence linked, nothing from a
// hostile string interpreted). Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
globalThis.CustomEvent = class {};

const { state } = await import("../../birds/web/static/core.js");
const { RISKS_STRINGS, RISK_NAMES_EN, fmtDay, renderRisks, riskName, risksAsks, risksText, statusText, summaryLine } = await import(
  "../../birds/web/static/risks.js"
);

state.prefs.lang = "fr";

test("French first, English parity: the same keys, no empty string, the same placeholders", () => {
  const { fr, en } = RISKS_STRINGS;
  assert.deepEqual(Object.keys(fr).sort(), Object.keys(en).sort());
  for (const k of Object.keys(fr)) {
    assert.ok(fr[k] && en[k], k);
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(fr[k]), vars(en[k]), k);
  }
});

test("every risk of the Géorisques report has an English name", () => {
  const keys = [
    "inondation", "remonteeNappe", "risqueCotier", "seisme", "mouvementTerrain", "reculTraitCote", "retraitGonflementArgile",
    "avalanche", "feuForet", "eruptionVolcanique", "cyclone", "radon", "icpe", "nucleaire", "canalisationsMatieresDangereuses",
    "pollutionSols", "ruptureBarrage", "risqueMinier",
  ];
  for (const k of keys) assert.ok(RISK_NAMES_EN[k], k);
});

const P = (state_, level = "") => ({ state: state_, level, text: "" });
// an address card as the tool builds it from the real report of 2026-12-09 (20 avenue de Ségur, Paris), shortened
const W = {
  type: "risks",
  v: 1,
  mode: "address",
  place: { label: "20 Avenue de Ségur 75007 Paris", commune: "Paris", postcode: "75007", insee: "75056", lat: 48.8507, lon: 2.30863 },
  risks: [
    { key: "seisme", group: "natural", label: "Séisme", here: P("present", "low"), commune: P("present", "low"), detail: "" },
    { key: "radon", group: "natural", label: "Radon", here: P("present", "low"), commune: P("present", "low"), detail: "" },
    { key: "pollutionSols", group: "tech", label: "Pollution des sols", here: P("concerned"), commune: P("concerned"), detail: "" },
    { key: "inondation", group: "natural", label: "Inondation", here: P("not_known"), commune: P("present"), detail: "" },
    { key: "retraitGonflementArgile", group: "natural", label: "Retrait gonflement des argiles", here: P("not_known"), commune: P("present", "high"), detail: "" },
    { key: "icpe", group: "tech", label: "Installations industrielles classées (ICPE)", here: P("not_concerned"), commune: P("concerned"), detail: "" },
  ],
  absent: [
    { key: "avalanche", label: "Avalanche" },
    { key: "feuForet", label: "Feu de forêt" },
  ],
  counts: { here: 3, commune: 6 },
  report: "https://www.georisques.gouv.fr/mes-risques/connaitre-les-risques-pres-de-chez-moi/rapport2?typeForm=adresse&city=Paris",
  asof: "2026-12-09",
  source: { label: "Géorisques (ministère de la Transition écologique, BRGM)", url: "https://www.georisques.gouv.fr/" },
  license: { label: "Licence Ouverte 2.0", url: "https://www.etalab.gouv.fr/licence-ouverte-open-licence/" },
};
const COMMUNE = {
  ...W,
  mode: "commune",
  place: { label: "Roubaix", commune: "Roubaix", postcode: "59100", insee: "59512" },
  risks: W.risks.map((r) => ({ ...r, here: null })),
  counts: { here: null, commune: 6 },
};

test("Géorisques' statuses in words, with the level; an unknown wording stays as written", () => {
  assert.equal(statusText(P("present", "low")), "Existant · faible");
  assert.equal(statusText(P("present", "high")), "Existant · important");
  assert.equal(statusText(P("present")), "Existant");
  assert.equal(statusText(P("not_known")), "Non connu");
  assert.equal(statusText({ state: "other", level: "", text: "Existant - très fort" }), "Existant - très fort");
  assert.equal(statusText({ state: "<img>", level: "x" }), "");
  assert.equal(statusText(null), "");
  assert.equal(fmtDay("2026-12-09"), "9 décembre 2026");
  assert.equal(fmtDay("<x>"), "");
});

test("the summary counts what is at the address and in the commune, singular and plural", () => {
  assert.equal(summaryLine(W), "3 risques identifiés à cette adresse · 6 recensés dans la commune");
  assert.equal(summaryLine({ mode: "address", counts: { here: 1, commune: 1 } }), "1 risque identifié à cette adresse · 1 recensé dans la commune");
  assert.equal(summaryLine({ mode: "address", counts: { here: 0, commune: 4 } }), "Aucun risque identifié à cette adresse même · 4 recensés dans la commune");
  assert.equal(summaryLine(COMMUNE), "6 risques recensés dans la commune");
});

test("next asks start other cards about the same commune", () => {
  assert.deepEqual(risksAsks(W), ["Risques naturels à Paris", "Qualité de l'air à Paris"]);
  assert.deepEqual(risksAsks(COMMUNE), ["Qualité de l'air à Roubaix", "Code postal et population de Roubaix"]);
  assert.deepEqual(risksAsks({}), []);
});

test("the copy holds each risk with its status, the commune's, the absent ones, the report, the note and the source", () => {
  const t = risksText(W);
  assert.match(t, /^Risques naturels et technologiques — 20 Avenue de Ségur 75007 Paris\nCommune : Paris \(75007\)/);
  assert.match(t, /- Séisme : Existant · faible \(Commune : existant · faible\)/);
  assert.match(t, /- Inondation : Non connu \(Commune : existant\)/);
  assert.match(t, /Non signalés ici \(2\) : Avalanche, Feu de forêt/);
  assert.match(t, /Rapport complet sur Géorisques : https:\/\/www\.georisques\.gouv\.fr\/mes-risques/);
  assert.match(t, /ce n'est pas l'état des risques réglementaire/);
  assert.match(t, /Données : Géorisques \(ministère de la Transition écologique, BRGM\) · Licence Ouverte 2\.0 · Géorisques, consulté le 9 décembre 2026$/);
  assert.match(risksText(W, true), /\[Rapport complet sur Géorisques\]\(https:\/\/www\.georisques\.gouv\.fr/);
  assert.match(risksText(COMMUNE), /- Séisme : Existant · faible\n/);
  assert.equal(risksText({ type: "other" }), "");
});

test("the address card: status in words on every row, the commune's beside it, report, note, source and licence", () => {
  const el = renderRisks(W);
  assert.equal(el.getAttribute("data-widget"), "risks");
  assert.equal(el.getAttribute("data-mode"), "address");
  const text = el.textContent;
  assert.match(text, /20 Avenue de Ségur 75007 Paris/);
  assert.match(text, /Commune : Paris \(75007\)/);
  assert.match(text, /3 risques identifiés à cette adresse/);
  assert.match(text, /ce n'est pas l'état des risques réglementaire/);
  assert.match(text, /« Non connu » ou « inconnu » ne veut pas dire « sans risque »/);
  const rows = el.querySelectorAll(".rk-row");
  assert.equal(rows.length, 6);
  for (const r of rows) assert.ok(r.querySelectorAll(".rk-status-text")[0].textContent.trim().length > 1); // never a mark alone
  assert.match(rows[0].textContent, /Séisme.*Existant · faible/);
  assert.equal(rows[0].querySelectorAll(".rk-level-on").length, 1);
  const flood = rows.find((r) => r.getAttribute("data-key") === "inondation");
  assert.match(flood.textContent, /Non connu.*Commune : existant/);
  assert.match(el.querySelectorAll("details")[0].textContent, /Non signalés ici \(2\).*Avalanche · Feu de forêt/);
  const hrefs = el.querySelectorAll("a").map((a) => a.getAttribute("href"));
  for (const u of [W.report, W.source.url, W.license.url]) assert.ok(hrefs.includes(u), u);
  for (const a of el.querySelectorAll("a")) assert.equal(a.getAttribute("rel"), "noopener noreferrer");
});

test("the commune card: the commune's status only, never an address column", () => {
  const el = renderRisks(COMMUNE);
  assert.equal(el.getAttribute("data-mode"), "commune");
  assert.match(el.textContent, /6 risques recensés dans la commune/);
  assert.equal(el.querySelectorAll(".rk-label-col").length, 0);
  assert.equal(el.querySelectorAll(".rk-commune").length, 0);
  assert.match(el.querySelectorAll(".rk-row")[0].textContent, /Existant · faible/);
});

test("nothing without risks; hostile strings stay text; a report elsewhere is no link", () => {
  assert.equal(renderRisks({ type: "risks" }), null);
  assert.equal(renderRisks({ type: "risks", risks: "x", place: {} }), null);
  const el = renderRisks({
    ...W,
    place: { label: "<img src=x onerror=alert(1)>", commune: "<b>P</b>" },
    risks: [{ key: "x\" onload=1", group: "natural", label: "<script>alert(1)</script>", here: { state: "evil cls", level: "9" }, commune: null, detail: "<i>d</i>" }],
    report: "javascript:alert(1)",
  });
  assert.match(el.textContent, /<script>alert\(1\)<\/script>/);
  assert.equal(el.querySelectorAll("script").length + el.querySelectorAll("img").length, 0);
  assert.equal(el.querySelectorAll(".rk-s-other").length, 1); // an unknown state is never a class of its own
  assert.ok(!el.querySelectorAll("a").some((a) => String(a.getAttribute("href")).startsWith("javascript")));
});

test("English: Bird's names for the report's risks, Géorisques' label for one it does not know", () => {
  state.prefs.lang = "en";
  assert.equal(riskName({ key: "inondation", label: "Inondation" }), RISK_NAMES_EN.inondation);
  assert.equal(riskName({ key: "nouveau", label: "Risque nouveau" }), "Risque nouveau");
  assert.equal(statusText(P("present", "moderate")), "Present · moderate");
  const el = renderRisks(W);
  assert.match(el.textContent, /Natural and technological risks/);
  assert.match(el.textContent, /3 risks identified at this address/);
  assert.match(el.textContent, /it is not the regulatory risk statement/);
  assert.match(el.textContent, /Full report on Géorisques \(in French\)/);
  assert.deepEqual(risksAsks(W), ["Natural risks in Paris", "Air quality in Paris"]);
  state.prefs.lang = "fr";
});
