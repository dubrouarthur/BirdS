// Unit tests of the fuel-price card (fuel.js): strings in both languages, the title and the count in words, each
// station with its price, the day it was declared, its address and distance, an old price said in words (never by a
// colour alone), the stations left out, the demo sample's banner, next asks, the plain-text copy, and nothing from a
// hostile string interpreted.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
globalThis.CustomEvent = class {};

const { state } = await import("../../birds/web/static/core.js");
const { FUEL_STRINGS, fmtDay, fuelAsks, fuelName, fuelText, headLine, metaLine, priceText, renderFuel, staleLine } = await import(
  "../../birds/web/static/fuel.js"
);

state.prefs.lang = "fr";
const nb = (s) => s.replace(/[  ]/g, " ");

test("French first, English parity: the same keys, no empty string, the same placeholders", () => {
  const { fr, en } = FUEL_STRINGS;
  assert.deepEqual(Object.keys(fr).sort(), Object.keys(en).sort());
  for (const k of Object.keys(fr)) {
    assert.ok(fr[k] && en[k], k);
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(fr[k]), vars(en[k]), k);
  }
});

// the card as the tool builds it (fuel.py card()); the stations are made up, in the dataset's shape
const W = {
  type: "fuel",
  v: 1,
  fuel: { key: "gazole", label: "Gazole" },
  assumed: false,
  place: { kind: "commune", label: "Roubaix", postcode: "" },
  radius_km: 10,
  total: 7,
  ranked: 6,
  stale: 1,
  stations: [
    { id: "99000001", address: "1 avenue de l'Exemple", city: "Roubaix", postcode: "59100", price: 1.629, updated: "2026-12-09", age_days: 0, old: false, distance_km: 0.7, auto24: true },
    { id: "99000002", address: "2 avenue de l'Exemple", city: "Roubaix", postcode: "59100", price: 1.645, updated: "2026-12-08", age_days: 1, old: false, distance_km: 1.5, auto24: false },
    { id: "99000004", address: "4 avenue de l'Exemple", city: "Wattrelos", postcode: "59150", price: 1.659, updated: "2026-12-02", age_days: 7, old: true, distance_km: 3.7, auto24: false },
  ],
  old_days: 3,
  max_days: 30,
  asof: "2026-12-09",
  official: "https://www.prix-carburants.gouv.fr/",
  source: {
    label: "Prix des carburants en France, flux instantané (ministère de l'Économie)",
    url: "https://data.economie.gouv.fr/explore/dataset/prix-des-carburants-en-france-flux-instantane-v2/",
  },
  license: { label: "Licence Ouverte 2.0", url: "https://www.etalab.gouv.fr/licence-ouverte-open-licence/" },
  sample: false,
};
const CODE = { ...W, place: { kind: "postcode", label: "44000", postcode: "44000" }, radius_km: null, stale: 0 };

test("the title, the count, the price and the day in words", () => {
  assert.equal(headLine(W), "Gazole · Roubaix");
  assert.equal(headLine(CODE), "Gazole · code postal 44000");
  assert.equal(headLine({ ...W, place: { kind: "address", label: "12 Rue X 69002 Lyon" } }), "Gazole · près de l'adresse indiquée");
  assert.equal(metaLine(W), "7 stations vendent ce carburant dans un rayon de 10 km");
  assert.equal(metaLine({ ...W, total: 1 }), "1 station vend ce carburant dans un rayon de 10 km");
  assert.equal(metaLine(CODE), "7 stations vendent ce carburant dans ce code postal");
  assert.equal(metaLine({ ...W, total: 0 }), "");
  assert.equal(priceText(1.6), "1,600");
  assert.equal(fmtDay("2026-12-09"), "9 décembre 2026");
  assert.equal(fmtDay("<x>"), "");
  assert.equal(staleLine(W), "1 station écartée du classement : aucun prix déclaré depuis plus de 30 jours.");
  assert.equal(staleLine({ ...W, stale: 3 }), "3 stations écartées du classement : aucun prix déclaré depuis plus de 30 jours.");
  assert.equal(staleLine(CODE), "");
  assert.equal(fuelName(W), "Gazole");
  assert.equal(fuelName({ fuel: { key: "zzz", label: "Autre" } }), "Autre");
});

test("the card: each station with its price, its day, its address and distance; source, licence, official site", () => {
  const el = renderFuel(W);
  assert.equal(el.getAttribute("data-widget"), "fuel");
  assert.equal(el.getAttribute("data-fuel"), "gazole");
  const rows = el.querySelectorAll(".fuel-row");
  assert.deepEqual(rows.map((r) => r.getAttribute("data-station")), ["99000001", "99000002", "99000004"]);
  for (const r of rows) {
    assert.match(nb(r.textContent), /\d,\d{3} €\/L/);
    assert.match(nb(r.textContent), /Prix déclaré le \d+ décembre 2026/);
    assert.match(nb(r.textContent), /à \d,\d km/);
  }
  assert.match(nb(rows[0].textContent), /^1,629 €\/LLe moins cher1 avenue de l'Exemple59100 Roubaixà 0,7 kmAutomate 24 h\/24Prix déclaré le 9 décembre 2026$/);
  assert.equal(el.querySelectorAll(".fuel-best").length, 1); // only the first line is « the cheapest »
  const text = nb(el.textContent);
  assert.match(text, /Prix des carburants/);
  assert.match(text, /Gazole · Roubaix/);
  assert.match(text, /7 stations vendent ce carburant dans un rayon de 10 km/);
  assert.match(text, /1 station écartée du classement/);
  assert.match(text, /Prix déclarés par les stations : ils ont pu changer depuis\. Distances à vol d'oiseau\./);
  assert.match(text, /ni l'enseigne ni le nom des stations/);
  assert.match(text, /consulté le 9 décembre 2026/);
  assert.equal(el.querySelectorAll(".fuel-banner").length + el.querySelectorAll(".fuel-assumed").length, 0);
  const hrefs = el.querySelectorAll("a").map((a) => a.getAttribute("href"));
  for (const u of [W.source.url, W.license.url, W.official]) assert.ok(hrefs.includes(u), u);
  for (const a of el.querySelectorAll("a")) assert.equal(a.getAttribute("rel"), "noopener noreferrer");
});

test("an old price is said in words on its line, never by a colour alone", () => {
  const rows = renderFuel(W).querySelectorAll(".fuel-row");
  assert.deepEqual(rows.map((r) => r.getAttribute("data-old")), ["0", "0", "1"]);
  assert.match(nb(rows[2].textContent), /Prix ancien : déclaré 7 jours avant la consultation/);
  assert.equal(rows[0].querySelectorAll(".fuel-old").length, 0);
});

test("the demo's sample says it is one; a fuel the person did not name is said", () => {
  const el = renderFuel({ ...W, sample: true, assumed: true });
  assert.match(el.querySelectorAll(".fuel-banner")[0].textContent, /Exemple de démonstration : stations et prix fictifs, pas des prix réels\./);
  assert.equal(el.querySelectorAll(".fuel-banner")[0].getAttribute("role"), "note");
  assert.match(el.querySelectorAll(".fuel-assumed")[0].textContent, /Aucun carburant précisé : voici les prix pour Gazole\./);
  const t = fuelText({ ...W, sample: true, assumed: true });
  assert.match(t, /Exemple de démonstration/);
  assert.match(t, /Aucun carburant précisé/);
});

test("the copy holds every station with its price, day, distance and the old flag, the reserve and the source", () => {
  const t = nb(fuelText(W));
  assert.match(t, /^Prix des carburants — Gazole · Roubaix\n7 stations vendent ce carburant dans un rayon de 10 km\n1\. 1,629 €\/L, 1 avenue de l'Exemple, 59100 Roubaix, à 0,7 km, Prix déclaré le 9 décembre 2026, Automate 24 h\/24\n/);
  assert.match(t, /3\. 1,659 €\/L, 4 avenue de l'Exemple, 59150 Wattrelos, à 3,7 km, Prix déclaré le 2 décembre 2026, Prix ancien : déclaré 7 jours avant la consultation/);
  assert.match(t, /1 station écartée du classement/);
  assert.match(t, /Données : Prix des carburants en France, flux instantané \(ministère de l'Économie\) · Licence Ouverte 2\.0 · consulté le 9 décembre 2026$/);
  assert.match(fuelText(W, true), /\[Licence Ouverte 2\.0\]\(https:\/\/www\.etalab\.gouv\.fr/);
  assert.equal(fuelText({ type: "other" }), "");
});

test("next asks: two other fuels at the same place; none for an address", () => {
  assert.deepEqual(fuelAsks(W), ["Prix du SP95-E10 à Roubaix", "Prix du SP98 à Roubaix"]);
  assert.deepEqual(fuelAsks({ ...W, fuel: { key: "e10", label: "SP95-E10" } }), ["Prix du gazole à Roubaix", "Prix du SP98 à Roubaix"]);
  assert.deepEqual(fuelAsks(CODE), ["Prix du SP95-E10 dans le 44000", "Prix du SP98 dans le 44000"]);
  assert.deepEqual(fuelAsks({ ...W, place: { kind: "address", label: "12 Rue X" } }), []);
  assert.deepEqual(fuelAsks({}), []);
});

test("nothing without a station; hostile strings stay text; a link elsewhere is no link", () => {
  assert.equal(renderFuel({ type: "fuel" }), null);
  assert.equal(renderFuel({ type: "other", fuel: {}, place: {} }), null);
  assert.equal(renderFuel({ ...W, stations: [] }), null);
  assert.equal(renderFuel({ ...W, stations: [{ price: "1.6" }, { price: -1 }, null] }), null);
  const el = renderFuel({
    ...W,
    place: { kind: "commune", label: "<img src=x onerror=alert(1)>" },
    stations: [{ ...W.stations[0], address: "<script>alert(1)</script>", city: "<b>x</b>", id: '"><i>' }],
    official: "javascript:alert(1)",
    source: { label: "<script>alert(1)</script>", url: "javascript:alert(1)" },
  });
  assert.match(el.textContent, /<img src=x onerror=alert\(1\)>/);
  assert.match(el.textContent, /<script>alert\(1\)<\/script>/);
  assert.equal(el.querySelectorAll("script").length + el.querySelectorAll("img").length + el.querySelectorAll("b").length + el.querySelectorAll("i").length, 0);
  assert.ok(!el.querySelectorAll("a").some((a) => String(a.getAttribute("href")).startsWith("javascript")));
});

test("English: the same card in English words and number format", () => {
  state.prefs.lang = "en";
  const el = renderFuel(W);
  const text = nb(el.textContent);
  assert.match(text, /Fuel prices/);
  assert.match(text, /Diesel \(gazole\) · Roubaix/);
  assert.match(text, /7 stations sell this fuel within 10 km/);
  assert.match(text, /€1\.629\/LCheapest/);
  assert.match(text, /0\.7 km away/);
  assert.match(text, /Price declared on 9 December 2026/);
  assert.match(text, /Old price: declared 7 days before it was read/);
  assert.match(text, /read on 9 December 2026/);
  assert.equal(headLine(CODE), "Diesel (gazole) · postcode 44000");
  assert.deepEqual(fuelAsks(W), ["SP95-E10 price in Roubaix", "SP98 price in Roubaix"]);
  assert.deepEqual(fuelAsks({ ...W, fuel: { key: "sp98", label: "SP98" } }), ["diesel price in Roubaix", "SP95-E10 price in Roubaix"]);
  state.prefs.lang = "fr";
});
