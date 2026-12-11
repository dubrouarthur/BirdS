// « Réflexion · 4 s · 310 jetons » (EN « Thought · 4 s · 310 tokens »): each reasoning of the trace says its time and
// its tokens, and the trace's total is the Consumption panel's « dont réflexion » (docs/measures/
// thinking-kimi-trace-tokens-2026-12-10.md). turns.js needs a page to load: its small functions are read from its
// source and run with the real translator, as tests/js/speed.test.mjs does.
// Run: node --test tests/js/trace-tokens.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { makeT } from "../../birds/web/static/i18n.js";
import { addThought, thinkingTokens, thoughtTokens, thoughtsOf } from "../../birds/web/static/trace-data.js";
import { foldsOnAnswer } from "../../birds/web/static/activity-data.js";

const SRC = readFileSync(new URL("../../birds/web/static/turns.js", import.meta.url), "utf8");
const grab = (head) => {
  const body = SRC.slice(SRC.indexOf(head));
  return body.slice("export ".length, body.indexOf("\n}\n") + 2);
};
const plain = (s) => s.replace(/[  ]/g, " ");
const fmtSeconds = (s) => `${s} s`;
const fmtInt = (n) => String(n);
const make = (lang) =>
  new Function("t", "fmtInt", "fmtSeconds", `${grab("export function thinkMeta(")}; ${grab("export function reasoningTokens(")}; return { thinkMeta, reasoningTokens };`)(
    makeT(() => lang),
    fmtInt,
    fmtSeconds,
  );

test("a thought event keeps its tokens; an older server's event keeps seconds only", () => {
  const turn = { steps: [] };
  assert.ok(addThought(turn, { type: "thought", at: 0, content: "Je cherche.", seconds: 4, tokens: 310 }));
  assert.ok(addThought(turn, { type: "thought", at: 1, content: "Je lis.", seconds: 2 })); // no « tokens »
  for (const bad of [-3, 1.5, "12", null]) addThought(turn, { type: "thought", at: 2, content: "x", tokens: bad });
  assert.deepEqual(turn.thoughts[0], { at: 0, text: "Je cherche.", s: 4, n: 310 });
  assert.deepEqual(turn.thoughts[1], { at: 1, text: "Je lis.", s: 2 }, "nothing invented when the server says nothing");
  assert.deepEqual(turn.thoughts.slice(2).map(thoughtTokens), [0, 0, 0, 0], "an unreadable count is never shown");
  assert.equal(thinkingTokens(turn), 310);
  assert.equal(thinkingTokens({}), 0);
});

test("« Réflexion · 4 s · 310 jetons », FR and EN, each part only when said", () => {
  const fr = make("fr").thinkMeta;
  const en = make("en").thinkMeta;
  assert.equal(plain(fr(4, 310)), "4 s · 310 jetons");
  assert.equal(plain(en(4, 310)), "4 s · 310 tokens");
  assert.equal(plain(fr(4, 1)), "4 s · 1 jeton");
  assert.equal(plain(en(0, 1)), "1 token");
  assert.equal(fr(4, 0), "4 s");
  assert.equal(fr(0, 0), "");
  assert.equal(makeT(() => "fr")("trace.thought"), "Réflexion");
  assert.equal(makeT(() => "en")("trace.thought"), "Thought");
});

test("the trace's total is the Consumption panel's « dont réflexion »", () => {
  const { reasoningTokens } = make("fr");
  // the events of one turn as the server sends them: three reasonings, then the receipt (birds/web/backends.py)
  const turn = { steps: [] };
  for (const [at, tokens] of [[0, 310], [1, 122], [3, 57]])
    addThought(turn, { type: "thought", at, content: `r${at}`, seconds: 1, tokens });
  const usage = { completion_tokens: 900, reasoning_tokens: 489, tokens_kind: "counted" };
  assert.equal(thoughtsOf(turn).length, 3);
  assert.equal(reasoningTokens(usage), thinkingTokens(turn));
  // never more than all the tokens written; nothing when the server did not say
  assert.equal(reasoningTokens({ completion_tokens: 100, reasoning_tokens: 489 }), 100);
  assert.equal(reasoningTokens({ completion_tokens: 100 }), 0);
  assert.equal(reasoningTokens({ completion_tokens: 100, reasoning_tokens: null }), 0);
  assert.equal(reasoningTokens(null), 0);
  const fr = makeT(() => "fr");
  assert.equal(plain(fr("meter.tokens.split.think", { in: "1 200", out: "900", think: "489" })), "1 200 lus · 900 écrits, dont 489 de réflexion");
  assert.equal(fr("row.reasoning"), "dont réflexion");
});

test("the activity line opened on a reasoning folds when the answer streams, once", () => {
  assert.equal(foldsOnAnswer("thinking", "writing"), true);
  assert.equal(foldsOnAnswer("writing", "writing"), false, "reopened while the answer writes: it stays open");
  assert.equal(foldsOnAnswer("tool", "writing"), false, "a search being read is not a reasoning");
  assert.equal(foldsOnAnswer("thinking", "tool"), false);
  assert.equal(foldsOnAnswer(undefined, "writing"), false);
});

test("the live preview keeps two lines, the trace's live row too (CSS)", () => {
  const css = readFileSync(new URL("../../birds/web/static/answers.css", import.meta.url), "utf8");
  const live = css.slice(css.indexOf(".act-peek-live {"), css.indexOf("}", css.indexOf(".act-peek-live {")));
  assert.match(live, /block-size: 3em/);
  const app = readFileSync(new URL("../../birds/web/static/app.css", import.meta.url), "utf8");
  const tail = app.slice(app.indexOf(".thought-tail {"), app.indexOf("}", app.indexOf(".thought-tail {")));
  assert.match(tail, /-webkit-line-clamp: 2/);
});
