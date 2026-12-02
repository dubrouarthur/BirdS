// The official opening, page side (launch-data.js, launch-i18n.js): shown only when the hosted model is down before
// the instant, the countdown, the Paris wording, the calendar file, FR/EN parity. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import * as L from "../../birds/web/static/launch-data.js";
import { LAUNCH_STRINGS } from "../../birds/web/static/launch-i18n.js";

const AT = Date.UTC(2026, 11, 15, 18, 0, 0); // 19:00 in Paris
const health = { launch: { at: AT / 1000, tz: "Europe/Paris" } };
const BEFORE = Date.UTC(2026, 11, 2, 8, 0, 0);

test("no launch announced, malformed or past: nothing", () => {
  for (const h of [null, {}, { launch: null }, { launch: { at: "x" } }, { launch: { at: -1 } }])
    assert.equal(L.launchAt(h, BEFORE), 0);
  assert.equal(L.launchAt(health, AT), 0);
  assert.equal(L.launchAt(health, AT + 1), 0);
  assert.equal(L.launchAt(health, BEFORE), AT);
});

test("the card only when the hosted model is down: never when it runs or wakes, never off the hosted mode", () => {
  const base = { health, now: BEFORE };
  assert.equal(L.launchShown({ ...base, mode: "server", modelState: "down" }), true);
  for (const modelState of ["ready", "waking", "setup"])
    assert.equal(L.launchShown({ ...base, mode: "server", modelState }), false);
  for (const mode of ["demo", "local", "user"]) assert.equal(L.launchShown({ ...base, mode, modelState: "down" }), false);
  assert.equal(L.launchShown({ health, now: AT, mode: "server", modelState: "down" }), false);
});

test("withdrawn from « until » (14 December), even with the model down", () => {
  const until = Date.UTC(2026, 11, 13, 23, 0, 0); // 14/12 midnight in Paris
  const h = { launch: { at: AT / 1000, until: until / 1000 } };
  assert.equal(L.launchAt(h, until - 1), AT);
  assert.equal(L.launchAt(h, until), 0);
  assert.equal(L.launchShown({ health: h, now: until + 60_000, mode: "server", modelState: "down" }), false);
  assert.equal(L.launchEnd(h), until);
  assert.equal(L.launchEnd(health), AT);
});

test("countdown", () => {
  assert.deepEqual(L.countdown(AT, AT - (2 * 86400 + 3 * 3600 + 4 * 60 + 5) * 1000), {
    days: 2, hours: 3, minutes: 4, seconds: 5,
  });
  assert.deepEqual(L.countdown(AT, AT + 5000), { days: 0, hours: 0, minutes: 0, seconds: 0 });
});

test("the official hour in Paris, whatever the visitor's zone", () => {
  assert.equal(L.launchWhen(AT, "fr"), "mardi 15 décembre à 19\u00a0h");
  assert.ok(!/\d h/.test(L.launchWhen(AT, "fr")), "the hour and « h » never split over two lines");
  assert.match(L.launchWhen(AT, "en"), /7\u00a0pm$/);
  assert.equal(L.launchWhen(AT, "en"), "Tuesday 15 December, 7\u00a0pm");
});

test("calendar file: one VEVENT at the instant, CRLF, escaped text", () => {
  const ics = L.launchIcs(AT, { title: "Ouverture, Bird", description: "a;b", url: "https://x.test/", stamp: BEFORE });
  assert.match(ics, /^BEGIN:VCALENDAR\r\n/);
  assert.match(ics, /DTSTART:20261215T180000Z\r\n/);
  assert.match(ics, /DTEND:20261215T190000Z\r\n/);
  assert.match(ics, /SUMMARY:Ouverture\\, Bird\r\n/);
  assert.match(ics, /DESCRIPTION:a\\\;b\r\n/);
  assert.equal((ics.match(/BEGIN:VEVENT/g) || []).length, 1);
});

test("French first, English parity, no apology", () => {
  const fr = Object.keys(LAUNCH_STRINGS.fr).sort();
  assert.deepEqual(Object.keys(LAUNCH_STRINGS.en).sort(), fr);
  for (const k of fr) assert.ok(k.startsWith("launch."));
  for (const v of Object.values(LAUNCH_STRINGS.fr)) assert.doesNotMatch(v, /désolé|malheureusement|excus/i);
  for (const v of Object.values(LAUNCH_STRINGS.en)) assert.doesNotMatch(v, /sorry|unfortunately|apolog/i);
});
