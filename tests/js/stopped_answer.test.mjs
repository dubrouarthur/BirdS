// A stopped or cut answer is shown as the stream showed it (UX audit 03/12/2026): its raw words are kept for
// « Continuer », but no half-open « **gras » shows its asterisks and a [n] without sources stays a plain superscript.
// turns.js paintMarkdown: stabilize() and citesPending when errors.js isCut(answer). Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { isCut, keepPartial } from "../../birds/web/static/errors.js";
import { renderBlocks, stabilize } from "../../birds/web/static/markdown.js";

const PARTIAL = "Les petits modèles sont les plus fréquentes [1].\n\n- **Ce qui";

test("a stopped turn keeps its raw words and reads as cut", () => {
  const turn = keepPartial({ status: "stopped", text: PARTIAL });
  assert.equal(turn.answer.content, PARTIAL); // « Continuer » sends the exact partial
  assert.ok(isCut(turn.answer));
  assert.ok(isCut(keepPartial({ status: "error", text: "x" }).answer));
  assert.equal(isCut({ stop_reason: "end" }), false);
  assert.equal(isCut(null), false);
});

test("its render: no literal asterisks, no citation link to a source that never came", () => {
  const html = renderBlocks(stabilize(PARTIAL), { rich: true, lang: "fr", cites: [], citesPending: true, anchor: "src-t" }).join("");
  assert.ok(!html.includes("**"), html);
  assert.ok(!/href="#src-t/.test(html), html);
  assert.match(html, /Ce qui/);
  // the raw text, as the old final render showed it: the asterisks were there
  const raw = renderBlocks(PARTIAL, { rich: true, lang: "fr", cites: [], anchor: "src-t" }).join("");
  assert.ok(raw.includes("**") || /href="#src-t/.test(raw), "the raw render was the bug");
});
