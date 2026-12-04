// Unit tests of the open-data cards' pure parts (opendata.js): strings in both languages, the month grid, the
// tender countdown, the next asks and the plain-text copy. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { state } from "../../birds/web/static/core.js";
import {
  OPENDATA_STRINGS,
  calendarAsks,
  chartSourceText,
  daysLeft,
  entityAsks,
  monthWeeks,
  opendataText,
  rangeMonths,
  rangeSplit,
  tt,
} from "../../birds/web/static/opendata.js";

state.prefs.lang = "fr";

test("French first, English parity: the same keys, no empty string, the same placeholders", () => {
  const fr = OPENDATA_STRINGS.fr;
  const en = OPENDATA_STRINGS.en;
  assert.deepEqual(Object.keys(fr).sort(), Object.keys(en).sort());
  for (const k of Object.keys(fr)) {
    assert.ok(fr[k] && en[k], k);
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(fr[k]), vars(en[k]), k);
  }
});

test("the month grid starts on Monday and pads full weeks (May 2027 starts on a Saturday)", () => {
  const weeks = monthWeeks(2027, 5);
  assert.equal(weeks.length, 6);
  assert.ok(weeks.every((w) => w.length === 7));
  assert.equal(weeks[0].findIndex(Boolean), 5);
  assert.equal(weeks[0][5].d, "2027-05-01");
  assert.equal(weeks.flat().filter(Boolean).length, 31);
});

test("tender countdown in calendar days, negative once closed", () => {
  const today = new Date(2026, 10, 28);
  assert.equal(daysLeft("2026-12-15", today), 17);
  assert.equal(daysLeft("2026-11-28T12:00:00", today), 0);
  assert.equal(daysLeft("2026-11-20", today), -8);
  assert.equal(daysLeft("", today), null);
});

test("next asks of a calendar card: the following year or month, and the zone when it is not mainland France", () => {
  state.prefs.lang = "fr";
  const year = calendarAsks({ mode: "year", year: 2027, zone: { code: "metropole" }, holidays: [{ d: "2027-01-01" }] });
  assert.deepEqual(year, ["Jours fériés 2028", "Combien de jours ouvrés en janvier 2027 ?"]);
  const dec = calendarAsks({ mode: "month", year: 2027, month: 12, zone: { code: "DE", label: "Allemagne" } });
  assert.deepEqual(dec, ["Jours fériés 2027 Allemagne", "Combien de jours ouvrés en janvier 2028 ?"]);
  state.prefs.lang = "en";
  assert.deepEqual(calendarAsks({ mode: "year", year: 2027, zone: { code: "DE", label: "Germany" }, holidays: [] }), [
    "Public holidays 2028 in Germany",
    "How many working days in May 2027?",
  ]);
  state.prefs.lang = "fr";
});

test("plain-text copy carries the data and the source with its licence", () => {
  const src = { source: { label: "BOAMP / DILA", url: "https://boamp.fr" }, license: { label: "Licence Ouverte 2.0" } };
  const tenders = opendataText({ type: "tenders", items: [{ title: "Nettoyage", url: "https://x.fr/a", buyer: "Ville" }], ...src });
  assert.equal(tenders, "1. Nettoyage — Ville\nDonnées : BOAMP / DILA (Licence Ouverte 2.0)");
  const md = opendataText({ type: "tenders", items: [{ title: "Nettoyage", url: "https://x.fr/a" }], ...src }, true);
  assert.match(md, /^1\. \[Nettoyage\]\(https:\/\/x\.fr\/a\)/);
  const unsafe = opendataText({ type: "papers", items: [{ title: "T", url: "javascript:alert(1)" }], ...src }, true);
  assert.doesNotMatch(unsafe, /javascript:/);
  assert.equal(opendataText({ type: "weather" }), "");
  assert.equal(chartSourceText({ label: "Eurostat", dataset: "une_rt_a", license: "CC BY 4.0" }), "Données : Eurostat (une_rt_a) · CC BY 4.0");
  assert.equal(tt("ten.left", { n: 3 }), "J-3");
});

test("next asks of an entity card use the asked name and follow its kind", () => {
  state.prefs.lang = "fr";
  const long = "Organisation des Nations unies pour l'éducation, la science et la culture";
  // audit 4: the chip names the subject without an article (« Photos : Unesco », never « photos de Unesco »); the
  // request it sends is elided before a vowel (« des photos d'Unesco »)
  assert.deepEqual(entityAsks({ name: "Unesco", title: long, kind: "other" }), [
    { label: "Photos : Unesco", prompt: "Montre-moi des photos d'Unesco" },
    { label: "Actualités : Unesco", prompt: "Actualités récentes sur Unesco" },
  ]);
  assert.equal(entityAsks({ name: "Rennes", kind: "city" })[1].prompt, "Montre-moi des photos de Rennes");
  assert.equal(entityAsks({ name: "Orange", kind: "other" })[0].prompt, "Montre-moi des photos d'Orange");
  assert.equal(entityAsks({ name: "Lyon", kind: "city" })[1].prompt, "Montre-moi des photos de Lyon");
  assert.deepEqual(entityAsks({ name: "Airbus", kind: "company" }), [
    "Fiche entreprise Airbus",
    { label: "Actualités : Airbus", prompt: "Actualités récentes sur Airbus" },
  ]);
  state.prefs.lang = "en";
  assert.deepEqual(entityAsks({ name: "Amsterdam", kind: "city" }).slice(1), [
    { label: "Pictures: Amsterdam", prompt: "Show me pictures of Amsterdam" },
    { label: "News: Amsterdam", prompt: "Recent news about Amsterdam" },
  ]);
  assert.deepEqual(entityAsks({ name: "Unesco", kind: "other" })[0], { label: "Pictures: Unesco",
    prompt: "Show me pictures of Unesco" });
  state.prefs.lang = "fr";
  assert.equal(entityAsks({ name: "Rennes", kind: "city" })[0], "Où se trouve Rennes ?");
  assert.equal(entityAsks({ name: "Portugal", kind: "country" })[0], "PIB : Portugal, depuis 2010");
  assert.deepEqual(entityAsks({ title: long }), []); // no short name: no ask built from a 70-character title
});

test("Bird's own card (about_bird) proposes what Bird does, where it runs, then the news", () => {
  state.prefs.lang = "fr";
  const own = { first_party: true, name: "Arthur Dubrou", kind: "company" };
  assert.deepEqual(entityAsks(own), [
    "Que sait faire Bird ?",
    "Où peut-on installer Bird ?",
    "Actualités récentes sur Bird Models",
  ]);
  state.prefs.lang = "en";
  assert.equal(entityAsks(own)[0], "What can Bird do?");
  state.prefs.lang = "fr";
});

// ---- the calendar cards as an .ics file (ics.js buildIcsCalendar, opendata.js calendarEvents)
import { buildIcsCalendar } from "../../birds/web/static/ics.js";
import { calendarEvents } from "../../birds/web/static/opendata.js";

const SRC = { source: { label: "data.education.gouv.fr" }, license: { label: "Licence Ouverte 2.0" } };

test("school periods become all-day events from the first to the last day without class, with zones and source", () => {
  const w = {
    type: "calendar",
    ...SRC,
    school: {
      label: "Zone B · Zone C",
      zones: [{ code: "B", label: "Zone B" }, { code: "C", label: "Zone C" }],
      periods: [
        { zone: "B", zones: ["B"], name: "Vacances d'Hiver", start: "2027-02-20", last: "2027-03-07", resume: "2027-03-08" },
        { zone: "C", zones: ["C"], name: "Début des Vacances d'Été", start: "2027-07-03", last: "", open: true },
        { name: "sans date" },
      ],
    },
  };
  const ev = calendarEvents(w);
  assert.equal(ev.length, 2);
  assert.deepEqual([ev[0].title, ev[0].start, ev[0].last], ["Vacances d'Hiver (Zone B)", "2027-02-20", "2027-03-07"]);
  assert.match(ev[0].description, /^Reprise des cours le lundi 8 mars 2027\. Source : data\.education\.gouv\.fr \(Licence Ouverte 2\.0\)$/);
  assert.deepEqual([ev[1].start, ev[1].last], ["2027-07-03", "2027-07-03"]);
  const ics = buildIcsCalendar(ev, { name: "Vacances scolaires", now: new Date(Date.UTC(2026, 10, 30, 9)) });
  assert.match(ics, /^BEGIN:VCALENDAR\r\nVERSION:2\.0\r\n/);
  assert.match(ics, /X-WR-CALNAME:Vacances scolaires\r\n/);
  // DTEND is exclusive: the day after the last day without class (the day classes resume)
  assert.match(ics, /DTSTART;VALUE=DATE:20270220\r\nDTEND;VALUE=DATE:20270308\r\nSUMMARY:Vacances d'Hiver \(Zone B\)\r\n/);
  assert.match(ics, /DTSTART;VALUE=DATE:20270703\r\nDTEND;VALUE=DATE:20270704\r\n/);
  assert.equal((ics.match(/BEGIN:VEVENT/g) || []).length, 2);
  assert.equal((ics.match(/DTSTAMP:20261130T090000Z/g) || []).length, 2);
  assert.ok(ics.endsWith("END:VCALENDAR\r\n") && !/ATTENDEE|ORGANIZER/.test(ics));
  assert.ok(ics.split("\r\n").every((l) => new TextEncoder().encode(l).length <= 75));
});

test("public holidays become one-day events; a card without days gives none; bad days are left out", () => {
  const w = {
    type: "calendar",
    source: { label: "calendrier.api.gouv.fr" },
    license: { label: "Licence Ouverte 2.0" },
    zone: { code: "metropole", label: "France métropolitaine", fr: true },
    holidays: [{ d: "2027-05-01", name: "1er mai" }, { d: "2027-05-06", name: "Ascension" }],
  };
  const ev = calendarEvents(w);
  assert.deepEqual(ev.map((e) => [e.title, e.start, e.last]), [["1er mai", "2027-05-01", "2027-05-01"], ["Ascension", "2027-05-06", "2027-05-06"]]);
  const ics = buildIcsCalendar(ev);
  assert.match(ics, /DTSTART;VALUE=DATE:20270501\r\nDTEND;VALUE=DATE:20270502\r\nSUMMARY:1er mai\r\n/);
  const a = /UID:(.+)\r\n/.exec(ics)[1];
  assert.equal(a, /UID:(.+)\r\n/.exec(buildIcsCalendar(ev))[1]); // stable: a second import updates, never doubles
  assert.deepEqual(calendarEvents({ type: "calendar", holidays: [] }), []);
  const none = buildIcsCalendar([{ title: "x", start: "demain" }, { title: "", start: "2027-01-01" }, { title: "y", start: "2027-01-02", last: "2027-01-01" }]);
  assert.ok(!none.includes("BEGIN:VEVENT"));
  state.prefs.lang = "en";
  assert.match(calendarEvents({ ...w, zone: { code: "DE", label: "Germany" } })[0].description, /^Germany\. Source: /);
  state.prefs.lang = "fr";
});

test("a range of dates: the months drawn, the days outside it, the split of its days, its copy and next asks", () => {
  state.prefs.lang = "fr";
  const two = rangeMonths("2027-03-03", "2027-04-17");
  assert.deepEqual(two.months, [[2027, 3], [2027, 4]]);
  assert.equal(two.marks["2027-03-02"], "is-out");
  assert.equal(two.marks["2027-03-03"], "is-target");
  assert.equal(two.marks["2027-03-15"], undefined);
  assert.equal(two.marks["2027-04-17"], "is-target");
  assert.equal(two.marks["2027-04-18"], "is-out");
  // across the new year; one month; three months or a wrong span: no grid, the figures and the list stay
  assert.deepEqual(rangeMonths("2026-12-20", "2027-01-05").months, [[2026, 12], [2027, 1]]);
  assert.deepEqual(rangeMonths("2027-05-08", "2027-05-08").months, [[2027, 5]]);
  assert.deepEqual(rangeMonths("2027-06-14", "2027-09-30").months, []);
  assert.deepEqual(rangeMonths("2027-04-17", "2027-03-03").months, []);
  assert.deepEqual(rangeMonths("demain", "").months, []);
  const counts = { days: 46, workdays: 32, workable: 39, weekend: 13, holidays_weekday: 1 };
  assert.equal(rangeSplit(counts), "46 jours calendaires · 13 de week-end · 1 férié en semaine");
  assert.equal(rangeSplit({ ...counts, holidays_weekday: 0 }), "46 jours calendaires · 13 de week-end · 0 fériés en semaine");
  assert.equal(rangeSplit(null), "");
  const w = {
    type: "calendar", mode: "range", year: 2027, month: 3, zone: { code: "metropole", label: "France métropolitaine" },
    range: { start: "2027-03-03", end: "2027-04-17" }, counts,
    holidays: [{ d: "2027-03-29", name: "Lundi de Pâques", wd: 0, regional: false }],
    source: { label: "calendrier.api.gouv.fr", url: "https://calendrier.api.gouv.fr/jours-feries/" },
    license: { label: "Licence Ouverte 2.0", url: "https://www.etalab.gouv.fr/licence-ouverte-open-licence/" },
  }; // prettier-ignore
  const text = opendataText(w);
  assert.match(text, /^Du 3 mars 2027 au 17 avril 2027 inclus \(France métropolitaine\)\n32 jours ouvrés · 39 jours ouvrables\n/);
  assert.match(text, /2027-03-29 Lundi de Pâques/);
  assert.match(text, /calendrier\.api\.gouv\.fr/);
  assert.deepEqual(calendarAsks(w), [
    "J+30 ouvrés à partir du 3 mars 2027",
    "Combien de jours ouvrés en mars 2027 ?",
    "Jours fériés 2027",
  ]);
  state.prefs.lang = "en";
  assert.equal(rangeSplit(counts), "46 calendar days · 13 weekend days · 1 weekday holiday");
  assert.match(opendataText(w), /both included \(France métropolitaine\)\n32 working days/);
  assert.match(calendarAsks(w)[0], /^30 working days from /);
  state.prefs.lang = "fr";
});

test("a corrected spelling is said on the card in both languages (« george brassen » → Georges Brassens)", () => {
  state.prefs.lang = "fr";
  assert.equal(tt("ent.fixed", { asked: "george brassen" }), "Orthographe corrigée (demandé : « george brassen »)");
  state.prefs.lang = "en";
  assert.equal(tt("ent.fixed", { asked: "george brassen" }), "Spelling corrected (asked: “george brassen”)");
  state.prefs.lang = "fr";
});
