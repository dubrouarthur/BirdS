// Tokens per second under an answer (docs/CANVAS.md § 20): discreet, only from what the model server counted.
// turns.js needs a page to load: the function is read from its source and run with the real translator.
// Run: node --test tests/js/speed.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { makeT } from "../../birds/web/static/i18n.js";

const SRC = readFileSync(new URL("../../birds/web/static/turns.js", import.meta.url), "utf8");
const body = SRC.slice(SRC.indexOf("export function speed(u)"));
const fn = body.slice("export ".length, body.indexOf("\n}\n") + 2);
const plain = (s) => s.replace(/[  ]/g, " ");
const make = (lang) =>
  new Function("t", "fmtInt", `${fn}; return speed;`)(makeT(() => lang), (n) => String(n));

test("a counted generation says its speed, FR and EN", () => {
  const u = { completion_tokens: 5522, generation_seconds: 32.674, tokens_kind: "exact" };
  assert.equal(plain(make("fr")(u)), " · 169 jetons/s");
  assert.equal(plain(make("en")(u)), " · 169 tokens/s");
});

test("nothing when the figure would not be real", () => {
  const speed = make("fr");
  assert.equal(speed({ completion_tokens: 400, generation_seconds: 0.2 }), ""); // too short to mean anything
  assert.equal(speed({ completion_tokens: 400, generation_seconds: 4, tokens_kind: "estimated" }), "");
  assert.equal(speed({ completion_tokens: 400, generation_seconds: 4, tokens_kind: "scripted" }), ""); // the demo
  assert.equal(speed({ completion_tokens: 0, generation_seconds: 4 }), "");
  assert.equal(speed({}), "");
  assert.equal(speed(null), "");
});
