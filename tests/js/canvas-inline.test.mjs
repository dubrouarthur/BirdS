// The preview draws a field's inline Markdown with the rule of the exported files (office.inline_runs): the shared
// cases of tests/fixtures/canvas_inline.json, also run by tests/test_canvas_inline.py.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { hasInline, inlineRuns, inlineSpans, plainText } from "../../birds/web/static/canvas-inline.js";

const cases = JSON.parse(
  readFileSync(new URL("../fixtures/canvas_inline.json", import.meta.url), "utf8"),
);

test("the preview reads the same runs as the exported file", () => {
  for (const c of cases) assert.deepEqual(inlineRuns(c.text), c.runs, c.text);
});

test("the preview finds the citations the exported file finds (in bold, glued to a word)", () => {
  for (const c of cases) assert.deepEqual(inlineSpans(c.text), c.spans ?? c.runs, c.text);
});

test("a bullet of a live answer shows its words in bold, never its stars", () => {
  const live = "**Habitants** : jardiniers, animateurs, bénévoles";
  assert.ok(hasInline(live));
  assert.equal(plainText(live), "Habitants : jardiniers, animateurs, bénévoles");
  assert.ok(!hasInline("Un texte sans marque"));
});
