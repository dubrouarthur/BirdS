// Personalization P0, page side (docs/PERSONALIZATION.md): « Votre ton » payload and preview, the accepted defaults,
// the click counters (never a word), the proposal candidate and its calm rules, discoveries. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import * as D from "../../birds/web/static/personal-data.js";
const HB = D; // the habits live in personal-data.js (no extra module on the first screen)
import { PERSONAL_STRINGS } from "../../birds/web/static/personal-i18n.js";

const DAY = 86_400_000;
const NOW = Date.UTC(2026, 11, 2, 12);

test("tone: only non-neutral fields travel, in a temporary chat too; hints never there", () => {
  assert.deepEqual(D.customPayload({}), {});
  const prefs = { voice: { address: "tu", length: "short", emoji: "auto", name: "Camille<b>" }, defaults: { theme_deck: "forest" } };
  const p = D.customPayload(prefs, { candidate: "voice.layout=bullets" });
  assert.deepEqual(p.personal.voice, { address: "tu", length: "short", name: "Camilleb" });
  assert.deepEqual(p.personal.hints, { theme_deck: "forest", candidate: "voice.layout=bullets" });
  const temp = D.customPayload(prefs, { temp: true, candidate: "voice.layout=bullets" });
  assert.ok(temp.personal.voice && !("hints" in temp.personal));
  assert.equal(D.readVoice({ voice: { length: "huge" } }).length, "balanced");
});

test("tone: provenance per field, the preview follows the same choices", () => {
  const p = D.setVoice({}, "length", "short", "confirmed", NOW, "conv-1");
  assert.deepEqual(p.voice.prov.length, { src: "confirmed", at: NOW, origin: "conv-1" });
  const short = D.previewText({ length: "short", address: "tu", name: "Léa" }, "fr");
  assert.match(short, /^Salut Léa\./);
  assert.equal((short.match(/•/g) || []).length, 2);
  assert.ok(!D.previewText({ layout: "prose" }, "en").includes("•"));
  assert.equal(D.setVoice({}, "length", "huge").voice, undefined);
});

test("counters: clicks only, 60 days, never in a temporary chat, a deleted conversation's go", () => {
  let h = HB.readHabits(null, NOW);
  h = HB.record(h, "transform.shorter", "c1", { now: NOW });
  h = HB.record(h, "typed: mon salaire", "c1", { now: NOW });
  h = HB.record(h, "transform.shorter", "c2", { now: NOW, temp: true });
  assert.equal(h.ev.length, 1);
  assert.equal(HB.readHabits({ ev: [{ k: "transform.shorter", c: "c1", t: NOW - 61 * DAY }] }, NOW).ev.length, 0);
  assert.equal(HB.forgetConv(h, "c1", NOW).ev.length, 0);
});

const shorter = (convs) => {
  let h = null;
  for (const c of convs) h = HB.record(h, "transform.shorter", c, { now: NOW - 1000 });
  return h;
};
const CTX = { perso: true, conv: "c9", userMessages: 4, lang: "fr" };

test("proposal: three « Plus court » in two conversations, not in one long thread", () => {
  assert.equal(HB.candidate(shorter(["c1", "c1", "c1"]), null, CTX, NOW), "");
  assert.equal(HB.candidate(shorter(["c1", "c1", "c2"]), null, CTX, NOW), "voice.length=short");
});

test("proposal: calm rules (first messages, temporary, one per conversation, no = 30 days, twice = never, set by hand)", () => {
  const h = shorter(["c1", "c2", "c3"]);
  assert.equal(HB.candidate(h, null, { ...CTX, userMessages: 2 }, NOW), "");
  assert.equal(HB.candidate(h, null, { ...CTX, temp: true }, NOW), "");
  assert.equal(HB.candidate(h, null, { ...CTX, perso: false }, NOW), "");
  let log = HB.shown(null, "voice.length=short", "c9", NOW);
  assert.equal(HB.candidate(h, log, CTX, NOW), "");
  log = HB.answered(null, "voice.length=short", "no", NOW);
  assert.equal(HB.candidate(h, log, { ...CTX, conv: "c10" }, NOW + 10 * DAY), "");
  assert.equal(HB.candidate(h, log, { ...CTX, conv: "c10" }, NOW + 31 * DAY), "voice.length=short");
  log = HB.answered(log, "voice.length=short", "no", NOW + 31 * DAY);
  assert.equal(HB.candidate(h, log, { ...CTX, conv: "c11" }, NOW + 400 * DAY), "");
  const mine = { length: "short", prov: { length: { src: "you" } } };
  assert.equal(HB.candidate(h, null, { ...CTX, voice: mine }, NOW), "");
  let week = null;
  for (const c of ["a", "b", "c"]) week = HB.shown(week, "x", c, NOW - DAY);
  assert.equal(HB.candidate(h, week, CTX, NOW), "");
});

test("proposal: the same deck theme twice, the same reasoning level three times", () => {
  let h = HB.record(null, "theme.deck.forest", "c1", { now: NOW - 10 });
  h = HB.record(h, "theme.deck.forest", "c2", { now: NOW - 5 });
  assert.equal(HB.candidate(h, null, CTX, NOW), "defaults.theme_deck=forest");
  assert.deepEqual(HB.effect("defaults.theme_deck=forest"), { layer: "defaults", field: "theme_deck", value: "forest" });
  assert.equal(HB.effect("discover.recall"), null);
});

test("discoveries: once per feature, at most one a week, refused = never", () => {
  const ctx = { ...CTX, recall: true, convCount: 6 };
  assert.equal(HB.candidate(null, null, ctx, NOW), "discover.recall");
  const log = HB.answered(HB.shown(null, "discover.recall", "c9", NOW), "discover.recall", "no", NOW);
  assert.equal(HB.discovery(log, { ...ctx, conv: "c10" }, NOW + 30 * DAY), "");
  assert.equal(HB.discovery(HB.shown(null, "discover.voice", "c1", NOW), { ...ctx, conv: "c2", voiceNeutral: true }, NOW + DAY), "");
});

test("strings: every proposal and discovery key has its words, FR/EN", () => {
  for (const k of ["voice.length.short", "voice.layout.bullets", "voice.emoji.none", "discover.recall", "discover.voice", "discover.memory"])
    for (const lang of ["fr", "en"]) assert.ok(PERSONAL_STRINGS[lang][`pz.pref.${k}`], `${lang} ${k}`);
});
