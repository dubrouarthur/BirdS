// The inline marks of a document (canvas-marks.js): the same runs as birds/canvas/marks.py (one fixture for both,
// tests/fixtures/canvas_marks.json), and written back, the same text.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { hasRichMarks, markRuns, toMarkdown } from "../../birds/web/static/canvas-marks.js";

const CASES = JSON.parse(readFileSync(new URL("../fixtures/canvas_marks.json", import.meta.url), "utf8"));

test("the fixture's runs and Markdown", () => {
  for (const c of CASES) {
    assert.deepEqual(markRuns(c.text), c.runs, c.text);
    assert.equal(toMarkdown(c.runs), c.md, c.text);
    assert.deepEqual(markRuns(c.md), c.runs, `again: ${c.md}`);
  }
});

test("C++ and products stay text; italic, underline and links are rich", () => {
  assert.equal(hasRichMarks("C++ et 2*3*4"), false);
  assert.equal(hasRichMarks("un *mot*"), true);
  assert.equal(hasRichMarks("++souligné++"), true);
  assert.equal(hasRichMarks("[site](https://a.fr)"), true);
  assert.equal(hasRichMarks("**gras**"), false);
});

test("a link to javascript: is never a link", () => {
  assert.ok(markRuns("[x](javascript:alert(1))").every((r) => !r.href));
});
