// Unit tests of the world clock's meeting export (widgets.js slotEvent + ics.js): the slot's first hour as UTC
// instants, every city's local time in the description, nothing invented. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { state } from "../../birds/web/static/core.js";
import { buildIcs } from "../../birds/web/static/ics.js";
import { slotEvent, slotText } from "../../birds/web/static/widgets.js";

const W = {
  type: "clock",
  mode: "slot",
  user_tz: "Europe/Paris",
  cities: [
    { name: "Paris", zone: "Europe/Paris", user: true },
    { name: "New York", zone: "America/New_York" },
  ],
  timeline: { date: "2026-12-01", asked: true },
  common: [{ start: "2026-12-01T14:00Z", end: "2026-12-01T17:00Z", local: [["15:00", "18:00"], ["09:00", "12:00"]] }],
  wide: [],
}; // prettier-ignore

test("a common slot becomes a one-hour meeting at its start, with each city's local time", () => {
  state.prefs.lang = "fr";
  const ev = slotEvent(W, W.common[0]);
  assert.equal(ev.title, "Réunion (Paris, New York)");
  assert.deepEqual([ev.date, ev.start, ev.endDate, ev.end, ev.tz], ["2026-12-01", "14:00", "2026-12-01", "15:00", "UTC"]);
  assert.match(ev.description, /Créneau commun aux heures de bureau/);
  assert.match(ev.description, /Paris : 15:00–16:00 \(mar\.\)/);
  assert.match(ev.description, /New York : 09:00–10:00 \(mar\.\)/);
  const ics = buildIcs(ev, { uid: "x", now: new Date(Date.UTC(2026, 10, 30)) });
  assert.match(ics, /DTSTART:20261201T140000Z\r\nDTEND:20261201T150000Z\r\nSUMMARY:Réunion \(Paris\\, New York\)/);
  assert.match(ics, /METHOD:PUBLISH/);
  assert.doesNotMatch(ics, /ATTENDEE|ORGANIZER/);
  assert.match(slotText(W, W.common[0]), /^Créneau commun \(mardi 1 décembre\) : 15:00–18:00 Paris · 09:00–12:00 New York$/);
});

test("a slot shorter than an hour is kept whole; a slot over midnight UTC ends the next day; English", () => {
  state.prefs.lang = "en";
  const short = slotEvent(W, { start: "2026-12-01T16:30Z", end: "2026-12-01T17:00Z", local: [] }, true);
  assert.deepEqual([short.start, short.end], ["16:30", "17:00"]);
  assert.equal(short.title, "Meeting (Paris, New York)");
  assert.match(short.description, /^Compromise within extended hours/);
  const late = slotEvent(
    { ...W, cities: [{ name: "Paris", zone: "Europe/Paris" }, { name: "Tokyo", zone: "Asia/Tokyo" }] },
    { start: "2026-12-01T23:30Z", end: "2026-12-02T02:00Z", local: [] },
  ); // prettier-ignore
  assert.deepEqual([late.date, late.start, late.endDate, late.end], ["2026-12-01", "23:30", "2026-12-02", "00:30"]);
  assert.match(late.description, /Tokyo: 08:30–09:30 \(Wed\)/);
  assert.match(buildIcs(late, { uid: "x" }), /DTSTART:20261201T233000Z\r\nDTEND:20261202T003000Z/);
  state.prefs.lang = "fr";
});

test("nothing to export without a readable slot", () => {
  assert.equal(slotEvent(W, null), null);
  assert.equal(slotEvent(W, { start: "demain", end: "2026-12-01T17:00Z" }), null);
  assert.equal(slotEvent(W, { start: "2026-12-01T17:00Z", end: "2026-12-01T17:00Z" }), null);
  assert.equal(slotEvent({ cities: [] }, W.common[0]), null);
});
