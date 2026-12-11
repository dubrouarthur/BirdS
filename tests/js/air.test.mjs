// Unit tests of the air-quality card (air.js): strings in both languages, the band in words, the hours' and days'
// lines, next asks, the plain-text copy, and the card itself under the tiny DOM (band named, scale with the current
// step, pollens said when there are none, source, provider and licence linked, nothing from a hostile string
// interpreted). Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
globalThis.CustomEvent = class {};

const { state } = await import("../../birds/web/static/core.js");
const { AIR_BANDS, AIR_STRINGS, airAsks, airText, bandName, dayLine, dayName, fmtNum, hoursLine, renderAir } = await import(
  "../../birds/web/static/air.js"
);

state.prefs.lang = "fr";

test("French first, English parity: the same keys, no empty string, the same placeholders", () => {
  const { fr, en } = AIR_STRINGS;
  assert.deepEqual(Object.keys(fr).sort(), Object.keys(en).sort());
  for (const k of Object.keys(fr)) {
    assert.ok(fr[k] && en[k], k);
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(fr[k]), vars(en[k]), k);
  }
  for (const b of AIR_BANDS) assert.ok(fr[`band.${b}`] && en[`band.${b}`], b);
});

// the card of Lille as the tool built it from the real answer of 2026-12-09 (tests/fixtures/openmeteo_air_lille.json)
const W = {
  type: "air",
  v: 1,
  place: { name: "Lille", region: "Hauts-de-France, France", country_code: "FR", lat: 50.63, lon: 3.06 },
  tz: "Europe/Paris",
  at: "2026-12-09T17:00",
  now: {
    aqi: 30,
    band: "fair",
    lead: "nitrogen_dioxide",
    pollutants: [
      { key: "pm2_5", value: 6.1, index: 22, band: "fair" },
      { key: "pm10", value: 9, index: 12, band: "good" },
      { key: "nitrogen_dioxide", value: 17.5, index: 30, band: "fair" },
      { key: "ozone", value: 50, index: 17, band: "good" },
    ],
  },
  hours: [
    { t: "2026-12-09T17:00", aqi: 30, band: "fair" },
    { t: "2026-12-09T18:00", aqi: 36, band: "fair" },
    { t: "2026-12-09T19:00", aqi: 40, band: "moderate" },
    { t: "2026-12-09T20:00", aqi: 22, band: "fair" },
  ],
  days: [
    { d: "2026-12-09", min: 20, max: 40, band: "moderate", pollen: null },
    { d: "2026-12-10", min: 18, max: 24, band: "fair", pollen: { key: "grass", value: 3.2 } },
  ],
  pollen: { covered: true, items: [] },
  unit: "µg/m³",
  pollen_unit: "grains/m³",
  source: { label: "Open-Meteo.com", url: "https://open-meteo.com/" },
  provider: { label: "CAMS (Copernicus Atmosphere Monitoring Service)", url: "https://atmosphere.copernicus.eu/" },
  license: { label: "CC BY 4.0", url: "https://creativecommons.org/licenses/by/4.0/" },
};

test("bands in words, an unknown band as a dash; numbers in the reader's locale", () => {
  assert.equal(bandName("fair"), "Moyen");
  assert.equal(bandName("very_poor"), "Très mauvais");
  assert.equal(bandName("<img>"), "—");
  assert.equal(fmtNum(6.1), "6,1");
  assert.equal(fmtNum(null), "—");
  state.prefs.lang = "en";
  assert.equal(bandName("fair"), "Fair");
  assert.equal(fmtNum(6.1), "6.1");
  state.prefs.lang = "fr";
});

test("the hours in words (range, peak hour and its band) and a line per day", () => {
  assert.equal(hoursLine(W.hours), "Indice entre 22 et 40, au plus haut vers 19:00 (Dégradé)");
  assert.equal(hoursLine([]), "");
  assert.equal(dayName("2026-12-09", "2026-12-09"), "Aujourd'hui");
  assert.equal(dayName("2026-12-10", "2026-12-09"), "Jeudi 10 décembre");
  assert.equal(dayName("<x>"), "");
  assert.equal(dayLine(W.days[1], "2026-12-09"), "Jeudi 10 décembre · Moyen · indice 18 à 24 · pollen : graminées");
});

test("next asks start other cards about the same place; the risks card only in France", () => {
  assert.deepEqual(airAsks(W), ["Météo à Lille demain", "Risques naturels à Lille"]);
  assert.deepEqual(airAsks({ place: { name: "Berlin", country_code: "DE" } }), ["Météo à Berlin demain", "Où se trouve Berlin ?"]);
  assert.deepEqual(airAsks({}), []);
});

test("the copy holds the band, the index, each pollutant, the outlook, the pollens, the note and the attribution", () => {
  const t = airText(W);
  assert.match(t, /^Qualité de l'air — Lille : Moyen \(indice 30, à 17:00, heure locale\)/);
  assert.match(t, /Polluant dominant : Dioxyde d'azote \(NO₂\)/);
  assert.match(t, /- Particules fines PM2,5 : 6,1 µg\/m³ \(Moyen\)/);
  assert.match(t, /24 prochaines heures : Indice entre 22 et 40/);
  assert.match(t, /Aucun pollen modélisé sur ces quatre jours\./);
  assert.match(t, /Repère, pas un avis médical/);
  assert.match(t, /Données : Open-Meteo\.com · CAMS \(Copernicus Atmosphere Monitoring Service\) · CC BY 4\.0$/);
  assert.match(airText(W, true), /\[CC BY 4\.0\]\(https:\/\/creativecommons\.org\/licenses\/by\/4\.0\/\)/);
  assert.match(airText({ ...W, pollen: { covered: false, items: [] } }), /disponibles en Europe seulement/);
  assert.match(
    airText({ ...W, pollen: { covered: true, items: [{ key: "grass", value: 12.4, peak: 33.9 }] } }),
    /- Graminées : 12,4 grains\/m³ \(pic à venir 33,9\)/,
  );
  assert.equal(airText({ type: "other" }), "");
});

test("the card: the band in words, the scale's current step, rows, pollens said, the three attribution links", () => {
  const el = renderAir(W);
  assert.equal(el.getAttribute("data-widget"), "air");
  assert.equal(el.getAttribute("data-band"), "fair");
  const text = el.textContent;
  assert.match(text, /Lille/);
  assert.match(text, /Moyen/);
  assert.match(text, /Indice européen \(EAQI\) : 30/);
  assert.match(text, /Polluant dominant : Dioxyde d'azote/);
  assert.match(text, /Aucun pollen modélisé/);
  assert.match(text, /Repère, pas un avis médical/);
  const steps = el.querySelectorAll(".aq-step");
  assert.equal(steps.length, 6);
  const on = steps.filter((s) => s.getAttribute("aria-current") === "true");
  assert.equal(on.length, 1);
  assert.match(on[0].textContent, /Moyen/); // the current band is named on the scale, not only coloured
  assert.equal(el.querySelectorAll(".aq-row").length, 4 + 2); // four pollutants, two days
  assert.equal(el.querySelectorAll(".aq-bar").length, 4);
  for (const bar of el.querySelectorAll(".aq-bar")) assert.equal(bar.getAttribute("style"), null); // CSSOM only (strict CSP)
  const hrefs = el.querySelectorAll("a").map((a) => a.getAttribute("href"));
  for (const u of [W.source.url, W.provider.url, W.license.url]) assert.ok(hrefs.includes(u), u);
  for (const a of el.querySelectorAll("a")) assert.equal(a.getAttribute("rel"), "noopener noreferrer");
});

test("pollens in season are rows of concentrations; outside Europe the card says so", () => {
  const el = renderAir({ ...W, pollen: { covered: true, items: [{ key: "grass", value: 12.4, peak: 33.9 }] } });
  assert.match(el.textContent, /Graminées/);
  assert.match(el.textContent, /12,4 grains\/m³/);
  assert.match(el.textContent, /pic à venir 33,9/);
  assert.match(renderAir({ ...W, pollen: { covered: false, items: [] } }).textContent, /Pollens : disponibles en Europe seulement\./);
});

test("nothing without an index; hostile strings stay text and never become a class, a link or markup", () => {
  assert.equal(renderAir({ type: "air" }), null);
  assert.equal(renderAir({ ...W, now: { ...W.now, aqi: "30" } }), null);
  const el = renderAir({
    ...W,
    place: { name: "<img src=x onerror=alert(1)>", region: "<b>x</b>" },
    now: { ...W.now, band: "x onmouseover=1", lead: "<script>" },
    source: { label: "<i>src</i>", url: "javascript:alert(1)" },
  });
  assert.equal(el.getAttribute("data-band"), "");
  assert.match(el.textContent, /<img src=x onerror=alert\(1\)>/);
  assert.ok(!el.querySelectorAll("a").some((a) => String(a.getAttribute("href")).startsWith("javascript")));
  assert.equal(el.querySelectorAll("img").length, 0);
});

test("English: the same card in English", () => {
  state.prefs.lang = "en";
  const el = renderAir(W);
  assert.match(el.textContent, /Air quality/);
  assert.match(el.textContent, /Fair/);
  assert.match(el.textContent, /European index \(EAQI\): 30/);
  assert.match(el.textContent, /A landmark, not medical advice/);
  assert.match(airText(W), /^Air quality — Lille: Fair \(index 30, at 17:00, local time\)/);
  assert.deepEqual(airAsks(W), ["Weather in Lille tomorrow", "Natural risks in Lille"]);
  state.prefs.lang = "fr";
});
