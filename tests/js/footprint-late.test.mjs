// The top bar's footprint follows the receipt that arrives after the answer (app.js readLate): the late « usage »
// event changes the total the chip shows, and readLate redraws the chip for the conversation on screen.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
const { convUsages, totals } = await import("../../birds/web/static/views.js");
const APP = readFileSync(new URL("../../birds/web/static/app.js", import.meta.url), "utf8");

const usage = (wh, tokens) => ({
  prompt_tokens: tokens - 100,
  completion_tokens: 100,
  energy_wh: wh,
  energy_kind: "estimated",
});

test("a late usage event changes the chip's value: the total follows the turn's last receipt", () => {
  const conv = {
    turns: [
      { role: "user", content: "Bonjour, qui es-tu ?" },
      { role: "assistant", usage: usage(0.03, 3000) },
      { role: "user", content: "Écris un haïku sur l'hiver." },
      { role: "assistant", usage: usage(0.033, 4087) },
    ],
  };
  const before = totals(convUsages(conv));
  assert.ok(Math.abs(before.energy - 0.063) < 1e-9);
  conv.turns[3].usage = usage(0.052, 6203); // the receipt that counts Bird's next steps, after « final »
  const after = totals(convUsages(conv));
  assert.ok(Math.abs(after.energy - 0.082) < 1e-9, `${after.energy}`);
  assert.equal(after.prompt + after.completion, 3000 + 6203);
});

test("readLate redraws the top bar's footprint after a late usage event and when the stream ends", () => {
  const body = APP.slice(APP.indexOf("async function readLate("), APP.indexOf("function countUsage("));
  assert.match(body, /event\.type === "usage"\) syncConvFootprint\(conv\)/);
  assert.match(body, /finally \{[\s\S]*syncConvFootprint\(conv\);/);
  const sync = APP.slice(APP.indexOf("function syncConvFootprint("));
  // through the lazy views.js wrapper: a bare totals() was a ReferenceError on every turn (02/12/2026)
  assert.match(sync, /^function syncConvFootprint\(conv\) \{\n(?: {2}\/\/[^\n]*\n)* {2}if \(state\.conv === conv && V\) syncFootprintChip\(V\.totals\(V\.convUsages\(conv\)\)\);/);
});
