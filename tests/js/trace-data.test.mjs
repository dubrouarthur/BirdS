// The trace « Réflexion » (birds/web/static/trace-data.js): the reasonings of a turn placed among its steps.
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  MAX_THOUGHTS,
  THOUGHT_KEEP,
  addThought,
  thinkingSeconds,
  thoughtHead,
  thoughtsOf,
  traceSegments,
  traced,
} from "../../birds/web/static/trace-data.js";

const step = (index, tool = "web_search") => ({ index, tool, status: "done", arguments: {} });

test("a thought event is kept on the turn, cleaned", () => {
  const turn = { steps: [] };
  assert.ok(addThought(turn, { type: "thought", at: 0, content: "  Je cherche des sources. ", seconds: 3.456 }));
  assert.deepEqual(turn.thoughts, [{ at: 0, text: "Je cherche des sources.", s: 3.5 }]);
  // an older or broken event says nothing usable: nothing kept
  for (const ev of [null, { type: "reasoning", content: "x" }, { type: "thought", at: 0, content: "" },
    { type: "thought", at: -1, content: "x" }, { type: "thought", at: 1.5, content: "x" }, { type: "thought", content: "x" }])
    assert.equal(addThought(turn, ev), false);
  assert.equal(turn.thoughts.length, 1);
  addThought(turn, { type: "thought", at: 2, content: "y".repeat(THOUGHT_KEEP + 50), seconds: "n/a" });
  assert.equal(turn.thoughts[1].text.length, THOUGHT_KEEP);
  assert.equal(turn.thoughts[1].s, 0, "an unreadable duration is never shown");
  for (let i = 0; i < MAX_THOUGHTS + 5; i++) addThought(turn, { type: "thought", at: 3, content: `t${i}` });
  assert.equal(turn.thoughts.length, MAX_THOUGHTS, "a long run keeps its last reasonings");
  assert.equal(turn.thoughts.at(-1).text, `t${MAX_THOUGHTS + 4}`);
});

test("the thoughts go in their places between the steps, in order", () => {
  const steps = [step(0), step(1), step(2, "read_page"), step(3, "run_python")];
  const thoughts = [
    { at: 0, text: "avant tout", s: 2 },
    { at: 2, text: "avant la lecture", s: 1 },
    { at: 4, text: "la réponse", s: 3 },
  ];
  const shape = traceSegments(steps, thoughts).map((s) => (s.thought ? `T:${s.thought.text}` : s.steps.map((x) => x.index).join(",")));
  assert.deepEqual(shape, ["T:avant tout", "0,1", "T:avant la lecture", "2,3", "T:la réponse"]);
  // out of order on arrival: placed by « at », never by arrival
  const shuffled = traceSegments(steps, [thoughts[2], thoughts[0]]).map((s) => (s.thought ? "T" : s.steps.length));
  assert.deepEqual(shuffled, ["T", 4, "T"]);
  // two reasonings before the same step stay in their own order
  const two = traceSegments([step(0)], [{ at: 0, text: "a" }, { at: 0, text: "b" }]).map((s) => s.thought?.text || "S");
  assert.deepEqual(two, ["a", "b", "S"]);
  assert.deepEqual(traceSegments([], []), []);
  assert.deepEqual(traceSegments(null, null), []);
});

test("a trace needs a reasoning and a step of the turn's own", () => {
  assert.equal(traced({ steps: [step(0)], thoughts: [] }), false);
  assert.equal(traced({ steps: [], thoughts: [{ at: 0, text: "x" }] }), false, "a pure reasoning keeps its one block");
  assert.equal(traced({ steps: [{ ...step(0), agent: "a1" }], thoughts: [{ at: 0, text: "x" }] }), false, "a team's lanes");
  assert.equal(traced({ steps: [step(0)], thoughts: [{ at: 0, text: "x" }] }), true);
  assert.deepEqual(thoughtsOf({ thoughts: [{ at: 0, text: " " }, { at: "1", text: "x" }, null, { at: 1, text: "ok" }] }), [{ at: 1, text: "ok" }]);
});

test("a reasoning's row title is its first sentence, cut at a word", () => {
  assert.equal(thoughtHead("Il faut des sources. Je cherche ensuite."), "Il faut des sources.");
  assert.equal(thoughtHead("- **Étape 1** : chercher\n- lire"), "Étape 1 : chercher lire");
  assert.equal(thoughtHead("La page confirme : moins de calcul. Je réponds."), "La page confirme : moins de calcul.");
  const long = thoughtHead("Je compare la consommation des petits modèles de langage avec celle des très grands modèles pour répondre");
  assert.ok(long.endsWith("…") && long.length <= 91 && !/\s…$/.test(long));
  assert.equal(thoughtHead("```py\nprint(1)\n``` puis je réponds"), "puis je réponds");
  assert.equal(thinkingSeconds({ thoughts: [{ at: 0, text: "a", s: 1.25 }, { at: 1, text: "b", s: 2 }] }), 3.3);
});
