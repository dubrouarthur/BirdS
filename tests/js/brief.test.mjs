// Unit tests of the morning brief's pure parts (brief.js, brief-place.js): strings in both languages, the next asks
// from the card's fields, the headline times, the plain-text copy, and the place kept privacy first (a position
// rounded to 2 decimals and sent once; « Ma ville » only when saved). Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

const mem = new Map();
globalThis.localStorage = {
  getItem: (k) => (mem.has(k) ? mem.get(k) : null),
  setItem: (k, v) => mem.set(k, String(v)),
  removeItem: (k) => mem.delete(k),
  clear: () => mem.clear(),
};

const { state } = await import("../../birds/web/static/core.js");
const { BRIEF_STRINGS } = await import("../../birds/web/static/brief-i18n.js");
const { briefAsks, briefText, dayName, daySummary, deg, newsTime } = await import("../../birds/web/static/brief.js");
const place = await import("../../birds/web/static/brief-place.js");

state.prefs.lang = "fr";

const W = {
  type: "brief",
  v: 1,
  date: "2026-11-23",
  day: "today",
  tz: "Europe/Paris",
  at: "08:30",
  place: { name: "Lyon", region: "Auvergne-Rhône-Alpes", cc: "FR", via: "words" },
  weather: { ok: true, now: 5.7, min: 5, max: 9, icon: "partly_day", label: "Partiellement nuageux", rain_mm: 1.2,
    wind_kmh: 6, hours: [{ t: "2026-11-23T09:00", temp: 7, icon: "cloud", rain: 0 }],
    source: { label: "MET Norway", url: "https://api.met.no/" }, license: { label: "CC BY 4.0", url: "https://creativecommons.org/licenses/by/4.0/" } },
  sun: { ok: true, rise: "07:52", set: "17:04", length_min: 552, source: { label: "Calcul Bird", url: "https://gml.noaa.gov/" } },
  calendar: { ok: true, workday: true, holiday: null, next_holiday: { d: "2026-12-25", name: "Jour de Noël", in_days: 32 },
    school: { ok: true, zone: "Zone A", status: "future", name: "Vacances de Noël", start: "2026-12-19", last: "2027-01-03", in_days: 26 },
    source: { label: "calendrier.api.gouv.fr", url: "https://calendrier.api.gouv.fr/" }, license: { label: "Licence Ouverte 2.0" } },
  news: { ok: true, via: "SearXNG", license: { label: "Titres © leurs éditeurs" }, items: [
    { title: "Un titre national", url: "https://www.lemonde.fr/a", outlet: "Le Monde", at: "2026-11-23T07:42", ago: 48, scope: "national" },
    { title: "Un titre d'hier", url: "https://www.leprogres.fr/b", outlet: "Le Progrès", at: "2026-11-22T20:05", ago: 745, scope: "local" },
  ] },
  markets: { ok: true, items: [{ name: "EUR/USD", last: 1.099, change_pct: -0.02, asof: "2026-11-20", kind: "reference" }],
    sources: [{ label: "BCE", url: "https://data.ecb.europa.eu/", license: "Réutilisation libre" }] },
}; // prettier-ignore

test("French first, English parity: the same keys, no empty string, the same placeholders", () => {
  const { fr, en } = BRIEF_STRINGS;
  assert.deepEqual(Object.keys(fr).sort(), Object.keys(en).sort());
  for (const k of Object.keys(fr)) {
    assert.ok(fr[k] && en[k], k);
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(fr[k]), vars(en[k]), k);
  }
});

test("dates, degrees and headline times are said as people say them", () => {
  assert.equal(dayName("2026-11-23"), "lundi 23 novembre");
  assert.equal(deg(-2.4), "−2°");
  assert.equal(deg(null), "–");
  assert.equal(newsTime(W.news.items[0], W.date), "il y a 48 min");
  assert.equal(newsTime(W.news.items[1], W.date), "hier 20:05");
  assert.equal(newsTime({ at: "2026-11-23T06:31", ago: 119 }, W.date), "06:31");
});

test("2 or 3 next asks, built from the card's fields only", () => {
  assert.deepEqual(briefAsks(W), [
    "Météo heure par heure à Lyon aujourd'hui",
    "Mon brief pour demain à Lyon",
    "Vacances scolaires Zone A",
  ]);
  const none = { ...W, place: { name: "", via: "" }, weather: { ok: false, why: "no_place" }, calendar: { ...W.calendar, school: undefined } };
  assert.deepEqual(briefAsks(none), ["Jours fériés 2026"]);
});

test("the plain-text copy holds each section with its source, links only in Markdown", () => {
  const text = briefText(W);
  for (const s of ["Brief du matin · lundi 23 novembre · Lyon", "Partiellement nuageux", "MET Norway, CC BY 4.0",
    "Lever 07:52", "Un titre national (Le Monde, il y a 48 min) https://www.lemonde.fr/a", "Jour ouvré",
    "Jour de Noël", "Vacances de Noël (Zone A)", "EUR/USD 1,0990"]) assert.ok(text.includes(s), s); // prettier-ignore
  assert.ok(briefText(W, true).includes("[Un titre national](https://www.lemonde.fr/a)"));
  state.prefs.lang = "en";
  assert.ok(briefText(W).startsWith("Morning brief · Monday 23 November · Lyon"));
  state.prefs.lang = "fr";
  assert.equal(briefText({ type: "weather" }), "");
});

test("a position leaves rounded to ≈ 1 km and with one message only; « Ma ville » only when saved", () => {
  mem.clear();
  assert.deepEqual(place.placePayload(), {});
  assert.deepEqual(place.usePositionOnce(45.764043, 4.835659), { lat: 45.76, lon: 4.84 });
  assert.deepEqual(place.placePayload(), { home: { lat: 45.76, lon: 4.84 } });
  assert.deepEqual(place.placePayload(), {}); // sent once
  assert.equal(place.usePositionOnce(NaN, 2), null);
  assert.ok(place.saveCity("  Saint-Étienne <b> "));
  assert.equal(place.savedCity(), "Saint-Étienne b");
  assert.deepEqual(place.placePayload(), { home: { name: "Saint-Étienne b" } });
  place.saveCity("");
  assert.deepEqual(place.placePayload(), {});
});

test("the hero's one-line summary is built from the card's own fields, nothing else", () => {
  assert.equal(daySummary(W), "Partiellement nuageux, 5° à 9° · jour ouvré · Jour de Noël dans 32 j");
  // a holiday says so; a failed weather leaves only the day
  const holiday = { ...W, weather: { ok: false, why: "unavailable" }, calendar: { ...W.calendar, holiday: "Jour de Noël", workday: false, next_holiday: null } };
  assert.equal(daySummary(holiday), "Jour férié : Jour de Noël");
  // nothing answered: no line at all (never a made-up sentence)
  assert.equal(daySummary({ type: "brief", weather: { ok: false }, calendar: { ok: false } }), "");
  assert.equal(daySummary({ type: "weather" }), "");
  state.prefs.lang = "en";
  assert.equal(daySummary(W), "Partiellement nuageux, 5° to 9° · working day · Jour de Noël in 32 days");
  state.prefs.lang = "fr";
});
