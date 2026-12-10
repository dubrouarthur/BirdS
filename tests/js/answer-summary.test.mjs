// One answer summary for every kind of answer (UI/UX batch A, C3): `action · n sources · durée`, the same grammar for
// a reasoning, a search, a card, a document read and a mail; a duration under half a second is never shown (no
// « 0,0 s »). And the plain-language status of Mode Réflexion (C2): « Réflexion… », « A réfléchi 6 s », the bird's
// name only as the quiet second part. Under Node with tests/fixtures/fakedom.mjs. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
const { state } = await import("../../birds/web/static/core.js");
const { activityText, answerSummary, sumDuration } = await import("../../birds/web/static/activity.js");
const { flyingSub, flyingText, thoughtLine } = await import("../../birds/web/static/reflexion.js");

const step = (tool, seconds, extra = {}) => ({ tool, status: "done", seconds, arguments: {}, ...extra });

test("durations: blank under half a second, one decimal under 10 s, whole seconds after", () => {
  state.prefs.lang = "fr";
  assert.equal(sumDuration(0), "");
  assert.equal(sumDuration(0.04), "");
  assert.equal(sumDuration(0.49), "");
  assert.equal(sumDuration(undefined), "");
  assert.equal(sumDuration(0.5), "0,5 s");
  assert.equal(sumDuration(1.34), "1,3 s");
  assert.equal(sumDuration(12.4), "12 s");
  assert.equal(sumDuration(65), "1 min 05");
  state.prefs.lang = "en";
  assert.equal(sumDuration(1.34), "1.3 s");
});

test("one grammar: action · n sources · duration, for every kind", () => {
  state.prefs.lang = "fr";
  // a search and a card, with its source and its time
  const search = { status: "done", steps: [step("lookup_entity", 0.54), step("web_search", 0.77)], answer: { sources: [{}] } };
  assert.equal(answerSummary(search, { seconds: 1.31 }), "1 recherche · Fiche encyclopédique · 1 source · 1,3 s");
  // a document read in a hundredth of a second: no « 0,0 s »
  const doc = { status: "done", steps: [step("read_file", 0.01)], answer: {} };
  assert.ok(!/0,0/.test(answerSummary(doc, { seconds: 0.01 })), answerSummary(doc, { seconds: 0.01 }));
  assert.ok(!answerSummary(doc, { seconds: 0.01 }).endsWith(" · "));
  // a mail drafted: its action only
  const mail = { status: "done", steps: [step("draft_email", 0)], answer: {} };
  assert.equal(answerSummary(mail, { seconds: 0 }).split(" · ").length, 1);
  // the time thought before the answer already says a time: never a second one
  const thought = { status: "done", thought_s: 6, reasoning: "…", steps: [], answer: {} };
  assert.equal(answerSummary(thought, { seconds: 9 }), "A réfléchi 6 s");
  // nothing counted: the caller's words (« Réflexion »), then the time
  assert.equal(answerSummary({ status: "done", steps: [], answer: {} }, { fallback: "Réflexion", seconds: 2 }), "Réflexion · 2,0 s");
  assert.equal(answerSummary({ status: "done", steps: [], answer: {} }, { fallback: "Réflexion" }), "Réflexion");
});

test("Mode Réflexion in plain words: the bird is the quiet second part, never the line", () => {
  state.prefs.lang = "fr";
  const turn = { status: "running", steps: [], flight: { level: "faucon" } };
  assert.equal(flyingText(turn), "Réflexion…");
  assert.equal(flyingSub(turn), "Précis · Faucon");
  const view = activityText(turn);
  assert.equal(view.text, "Réflexion…");
  assert.ok(view.ctx.includes("Faucon"), view.ctx);
  assert.equal(thoughtLine({ thought_s: 6.2 }), "A réfléchi 6 s");
  assert.equal(thoughtLine({ thought_s: 0.3 }), "Réflexion");
  assert.equal(thoughtLine({}), "Réflexion");
  state.prefs.lang = "en";
  assert.equal(flyingText(turn), "Thinking…");
  assert.equal(flyingSub(turn), "Precise · Falcon");
  assert.equal(thoughtLine({ thought_s: 75 }), "Thought for 1 min 15");
});
