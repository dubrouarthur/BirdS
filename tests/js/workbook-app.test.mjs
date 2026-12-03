// The workbook's patch log reaches the server every turn (app.js runTurn): without it a second turn works on the
// original file, and version 3 silently becomes version 2 (lost once in a merge, 03/12/2026, caught by the e2e).
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const APP = readFileSync(new URL("../../birds/web/static/app.js", import.meta.url), "utf8");

test("runTurn sends each workbook attachment's patch log", () => {
  assert.match(APP, /attachments: docs\.map\(\(\{ name, content, encoding, ocr, wb \}\)/);
  assert.match(APP, /\.\.\.\(wb\?\.patches\?\.length \? \{ patches: wb\.patches \} : \{\}\)/);
});

test("a changed patch log is saved with the conversation, « Tableur » opens the file picker", () => {
  assert.match(APP, /addEventListener\("bird:saveconv", \(\) => saveConv\(\)\)/);
  // …unless the file is already attached: the request is about it (no second picker)
  assert.match(APP, /if \(qa\.byKey\(key\)\?\.pick && !withDoc\(\)\) \$\("file-input"\)\?\.click\(\);/);
});
