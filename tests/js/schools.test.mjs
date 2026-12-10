// Unit tests of the schools card (schools.js): strings in both languages, the place, the counts by type with their
// public and private parts in words, what was asked, each establishment with its nature, address and contact, the
// first six then « show the others », the empty state, the demo sample's banner, next asks, the plain-text copy, and
// nothing from a hostile string interpreted.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
globalThis.CustomEvent = class {};

const { state } = await import("../../birds/web/static/core.js");
const { SCHOOLS_STRINGS, askedLine, fmtDay, moreLine, placeTitle, renderSchools, schoolsAsks, schoolsText, splitLine } = await import(
  "../../birds/web/static/schools.js"
);

state.prefs.lang = "fr";
const nb = (s) => s.replace(/[  ]/g, " ");

test("French first, English parity: the same keys, no empty string, the same placeholders", () => {
  const { fr, en } = SCHOOLS_STRINGS;
  assert.deepEqual(Object.keys(fr).sort(), Object.keys(en).sort());
  for (const k of Object.keys(fr)) {
    assert.ok(fr[k] && en[k], k);
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(fr[k]), vars(en[k]), k);
  }
});

const school = (i, over = {}) => ({
  uai: `DEMO00${i}A`,
  name: `Collège Exemple ${i}`,
  bucket: "college",
  nature: "Collège",
  sector: i > 3 ? "prive" : "public",
  contract: i > 3 ? "Contrat d'association toutes classes" : "",
  address: `${i} rue de l'Exemple`,
  postcode: "59100",
  city: "Roubaix",
  phone: `03 53 01 00 0${i}`,
  web: i === 1 ? "https://college-exemple.example/" : "",
  onisep: "",
  pupils: i === 5 ? null : 400 + i,
  state: "",
  ...over,
});

// the card as the tool builds it (schools.py card()); the establishments are made up, in the directory's shape
const W = {
  type: "schools",
  v: 1,
  place: { kind: "commune", label: "Roubaix", postcode: "59100", insee: "59512" },
  filter: { kind: "college", sector: "" },
  counts: [
    { key: "ecole", n: 12, public: 9, private: 3 },
    { key: "college", n: 5, public: 3, private: 2 },
    { key: "lycee", n: 4, public: 2, private: 2 },
    { key: "other", n: 1, public: 1, private: 0 },
  ],
  all: 22,
  total: 5,
  schools: [1, 2, 3, 4, 5].map((i) => school(i)),
  asof: "2026-12-09",
  source: {
    label: "Annuaire de l'éducation (ministère de l'Éducation nationale)",
    url: "https://data.education.gouv.fr/explore/dataset/fr-en-annuaire-education/",
  },
  license: { label: "Licence Ouverte 2.0", url: "https://www.etalab.gouv.fr/licence-ouverte-open-licence/" },
  sample: false,
};
const CODE = { ...W, place: { kind: "postcode", label: "59100", postcode: "59100", insee: "" } };
const MANY = { ...W, filter: { kind: "", sector: "public" }, total: 31, schools: Array.from({ length: 9 }, (_, i) => school(i + 1)) };

test("the place, the split and what was asked, in words", () => {
  assert.equal(placeTitle(W), "Roubaix");
  assert.equal(placeTitle(CODE), "Code postal 59100");
  assert.equal(splitLine(W.counts[0]), "9 publiques · 3 privées");
  assert.equal(splitLine(W.counts[1]), "3 publics · 2 privés");
  assert.equal(splitLine(W.counts[3]), "");
  assert.equal(splitLine({ key: "lycee", n: 2, public: 0, private: 0 }), "");
  assert.equal(askedLine(W), "Collèges");
  assert.equal(askedLine(MANY), "Tous les établissements, secteur public");
  assert.equal(askedLine({ filter: { kind: "maternelle", sector: "prive" } }), "Écoles maternelles, secteur privé");
  assert.equal(askedLine({ filter: { kind: "<x>", sector: "y" } }), "Tous les établissements");
  assert.equal(moreLine(W), "");
  assert.equal(moreLine(MANY), "22 autres établissements figurent dans l'annuaire.");
  assert.equal(moreLine({ total: 2, schools: [school(1)] }), "1 autre établissement figure dans l'annuaire.");
  assert.equal(fmtDay("2026-12-09"), "9 décembre 2026");
  assert.equal(fmtDay("<x>"), "");
});

test("the card: counts by type in text, each establishment with its nature, address and contact; source and licence", () => {
  const el = renderSchools(W);
  assert.equal(el.getAttribute("data-widget"), "schools");
  assert.equal(el.getAttribute("data-kind"), "college");
  const tiles = el.querySelectorAll(".sch-tile");
  assert.deepEqual(tiles.map((t) => t.getAttribute("data-bucket")), ["ecole", "college", "lycee", "other"]);
  assert.deepEqual(tiles.map((t) => nb(t.textContent)), ["Écoles129 publiques · 3 privées", "Collèges53 publics · 2 privés", "Lycées42 publics · 2 privés", "Autres1"]);
  const rows = el.querySelectorAll(".sch-row");
  assert.deepEqual(rows.map((r) => r.getAttribute("data-uai")), ["DEMO001A", "DEMO002A", "DEMO003A", "DEMO004A", "DEMO005A"]);
  assert.match(nb(rows[0].textContent), /^Collège Exemple 1Collège · Public1 rue de l'Exemple, 59100 RoubaixTél\. 03 53 01 00 01Site web401 élèves$/);
  assert.match(nb(rows[3].textContent), /Collège · Privé, Contrat d'association toutes classes/);
  assert.doesNotMatch(rows[4].textContent, /élèves/); // no figure published: no line, never a zero
  assert.equal(el.querySelectorAll("details").length, 0); // five rows: nothing folded
  const text = nb(el.textContent);
  assert.match(text, /Annuaire de l'éducation/);
  assert.match(text, /22 établissements dans l'annuaire/);
  assert.match(text, /Collèges · 5 résultats, par ordre alphabétique/);
  assert.match(text, /Un annuaire officiel, pas un classement ni un avis\. Il n'indique pas de quel établissement dépend une adresse \(carte scolaire\)\./);
  assert.match(text, /consulté le 9 décembre 2026/);
  assert.equal(el.querySelectorAll(".sch-banner").length, 0);
  const hrefs = el.querySelectorAll("a").map((a) => a.getAttribute("href"));
  for (const u of [W.source.url, W.license.url, "https://college-exemple.example/"]) assert.ok(hrefs.includes(u), u);
  for (const a of el.querySelectorAll("a")) assert.equal(a.getAttribute("rel"), "noopener noreferrer");
});

test("six establishments first, the others one click away, and how many more the directory holds", () => {
  const el = renderSchools(MANY);
  const lists = el.querySelectorAll(".sch-list");
  assert.equal(lists[0].querySelectorAll(".sch-row").length, 6);
  const more = el.querySelectorAll("details")[0];
  assert.equal(more.querySelectorAll(".sch-row").length, 3);
  assert.equal(more.querySelectorAll("summary")[0].textContent, "Voir les 3 autres");
  assert.match(nb(el.textContent), /22 autres établissements figurent dans l'annuaire\./);
  assert.match(nb(el.textContent), /Tous les établissements, secteur public · 31 résultats/);
});

test("nothing of that kind there: the counts stay, the list says so; the demo's sample says it is one", () => {
  const el = renderSchools({ ...W, filter: { kind: "lycee", sector: "prive" }, total: 0, schools: [], sample: true });
  assert.equal(el.querySelectorAll(".sch-row").length, 0);
  assert.equal(el.querySelectorAll(".sch-tile").length, 4);
  assert.equal(el.querySelectorAll(".sch-none")[0].getAttribute("role"), "status");
  assert.match(el.textContent, /Aucun résultat dans l'annuaire pour cette demande\./);
  assert.match(el.querySelectorAll(".sch-banner")[0].textContent, /Exemple de démonstration : établissements fictifs, pas l'annuaire réel\./);
  assert.match(schoolsText({ ...W, schools: [], total: 0, sample: true }), /Exemple de démonstration[\s\S]*Collèges : Aucun résultat/);
});

test("the copy holds the counts, every establishment, the reserve and the source", () => {
  const t = nb(schoolsText(W));
  assert.match(t, /^Annuaire de l'éducation — Roubaix\nÉcoles : 12 \(9 publiques · 3 privées\) ; Collèges : 5 \(3 publics · 2 privés\) ; Lycées : 4 \(2 publics · 2 privés\) ; Autres : 1\nCollèges : 5 résultats, par ordre alphabétique\n- Collège Exemple 1 — Collège · Public — 1 rue de l'Exemple, 59100 Roubaix — Tél\. 03 53 01 00 01 — https:\/\/college-exemple\.example\/\n/);
  assert.match(t, /pas un classement ni un avis/);
  assert.match(t, /Données : Annuaire de l'éducation \(ministère de l'Éducation nationale\) · Licence Ouverte 2\.0 · consulté le 9 décembre 2026$/);
  assert.match(schoolsText(W, true), /\[Site web\]\(https:\/\/college-exemple\.example\/\)/);
  assert.equal(schoolsText({ type: "other" }), "");
});

test("next asks: the other kinds the commune has, never the one shown", () => {
  assert.deepEqual(schoolsAsks(W), ["Lycées à Roubaix", "Écoles maternelles à Roubaix"]);
  assert.deepEqual(schoolsAsks({ ...W, filter: { kind: "", sector: "" } }), ["Collèges à Roubaix", "Lycées à Roubaix"]);
  assert.deepEqual(schoolsAsks(CODE), ["Lycées dans le 59100", "Écoles maternelles dans le 59100"]);
  assert.deepEqual(schoolsAsks({ ...W, counts: [W.counts[1]] }), []);
  assert.deepEqual(schoolsAsks({}), []);
});

test("nothing without a place; hostile strings stay text; an unsafe link is no link", () => {
  assert.equal(renderSchools({ type: "schools" }), null);
  assert.equal(renderSchools({ type: "other", place: {} }), null);
  const el = renderSchools({
    ...W,
    place: { kind: "commune", label: "<img src=x onerror=alert(1)>" },
    counts: [...W.counts, { key: "<b>", n: 3 }, { key: "lycee", n: "x" }],
    schools: [school(1, { name: "<script>alert(1)</script>", nature: "<b>x</b>", web: "javascript:alert(1)", onisep: "javascript:alert(2)", uai: '"><i>' }), null, {}],
    source: { label: "<script>alert(1)</script>", url: "javascript:alert(1)" },
  });
  assert.match(el.textContent, /<img src=x onerror=alert\(1\)>/);
  assert.match(el.textContent, /<script>alert\(1\)<\/script>/);
  assert.equal(el.querySelectorAll("script").length + el.querySelectorAll("img").length + el.querySelectorAll("b").length + el.querySelectorAll("i").length, 0);
  assert.equal(el.querySelectorAll(".sch-row").length, 1);
  assert.equal(el.querySelectorAll(".sch-tile").length, 4);
  assert.ok(!el.querySelectorAll("a").some((a) => String(a.getAttribute("href")).startsWith("javascript")));
});

test("English: the same card in English words", () => {
  state.prefs.lang = "en";
  const el = renderSchools(W);
  const text = nb(el.textContent);
  assert.match(text, /French education directory/);
  assert.match(text, /22 establishments in the directory/);
  assert.match(text, /Primary schools129 public · 3 private/);
  assert.match(text, /Collèges \(middle schools\) · 5 results, in name order/);
  assert.match(text, /Collège · Private, Contrat d'association toutes classes/); // the directory's own words stay French
  assert.match(text, /Tel\. 03 53 01 00 01Website401 pupils/);
  assert.match(text, /An official directory, not a ranking or an opinion\./);
  assert.equal(placeTitle(CODE), "Postcode 59100");
  assert.deepEqual(schoolsAsks(W), ["High schools in Roubaix", "Nursery schools in Roubaix"]);
  state.prefs.lang = "fr";
});
