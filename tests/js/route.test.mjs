// Unit tests of the route card's pure parts (route.js): strings in both languages, durations and distances written
// like the tool's own text, the plain-text copy with the main roads, source and licence. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { state } from "../../birds/web/static/core.js";
import {
  ROUTE_STRINGS,
  fmtDistance,
  fmtDuration,
  routeText,
} from "../../birds/web/static/route.js";

state.prefs.lang = "fr";
const nbsp = (s) => s.replace(/[  ]/g, " ");

test("French first, English parity: the same keys, no empty string, the same placeholders", () => {
  const { fr, en } = ROUTE_STRINGS;
  assert.deepEqual(Object.keys(fr).sort(), Object.keys(en).sort());
  for (const k of Object.keys(fr)) {
    assert.ok(fr[k] && en[k], k);
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(fr[k]), vars(en[k]), k);
  }
});

test("durations: minutes, whole hours, « 4 h 05 » in French and « 4 h 5 min » in English", () => {
  assert.equal(fmtDuration(20), "< 1 min");
  assert.equal(fmtDuration(24 * 60), "24 min");
  assert.equal(fmtDuration(3600), "1 h");
  assert.equal(fmtDuration(4 * 3600 + 5 * 60), "4 h 05");
  state.prefs.lang = "en";
  assert.equal(fmtDuration(4 * 3600 + 5 * 60), "4 h 5 min");
  state.prefs.lang = "fr";
});

test("distances: metres under a kilometre, one decimal under 100 km, none above", () => {
  assert.equal(nbsp(fmtDistance(820)), "820 m");
  assert.equal(nbsp(fmtDistance(61372)), "61,4 km");
  assert.equal(nbsp(fmtDistance(465050)), "465 km");
  state.prefs.lang = "en";
  assert.equal(fmtDistance(3700), "3.7 km");
  state.prefs.lang = "fr";
});

const W = {
  type: "route",
  mode: "bike",
  estimated: true,
  speed_kmh: 15,
  from: { name: "Nantes", asked: "Nantes" },
  to: { name: "Saint-Nazaire", asked: "Saint-Nazaire" },
  distance_m: 61372,
  duration_s: 14729,
  legs: [
    { road: "Rue de la Commune", distance_m: 900 },
    { road: "D17", distance_m: 21000 },
    { road: "", distance_m: 5 },
    { road: "<img>", distance_m: 0 },
  ],
  source: { label: "IGN Géoplateforme", url: "https://geoservices.ign.fr/x" },
  license: { label: "Licence Ouverte 2.0", url: "https://www.etalab.gouv.fr/" },
};

test("the copy says the trip, the estimate in words, the main roads, the source and its licence", () => {
  const text = nbsp(routeText(W));
  assert.match(text, /^Nantes → Saint-Nazaire \(à vélo\)/);
  assert.match(text, /Durée : 4 h 05 \(Estimation/);
  assert.match(text, /Distance : 61,4 km/);
  assert.match(text, /Principaux axes : Rue de la Commune \(900 m\), D17 \(21 km\)\n/);
  assert.match(text, /Données : IGN Géoplateforme \(Licence Ouverte 2\.0\)$/);
  assert.match(routeText(W, true), /\[Données : IGN Géoplateforme \(Licence Ouverte 2\.0\)\]\(https:\/\/geoservices\.ign\.fr\/x\)/);
  assert.equal(routeText({ type: "quote" }), "");
  state.prefs.lang = "en";
  assert.match(routeText(W), /Main roads: Rue de la Commune/);
  state.prefs.lang = "fr";
});
