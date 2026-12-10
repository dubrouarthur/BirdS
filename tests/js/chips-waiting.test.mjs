// The chip row while Bird's next steps are still coming (followups.renderChips, chipsWaiting): a ghost row only
// when fewer than two next steps are known; a document's own next steps (canvas.next, sent with the answer) show at
// once, so a turn that changed a document never ends on two empty grey pills (continuity rule, CLAUDE.md).
// Under Node with the tiny DOM of tests/fixtures/fakedom.mjs. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
const { state } = await import("../../birds/web/static/core.js");
const { chipsWaiting, renderChips } = await import("../../birds/web/static/followups.js");
state.prefs.lang = "fr";

const turnWith = (answer) => ({ status: "done", answer: { content: "Fait.", ...answer } });

test("a document's next steps show at once, even while Bird's own are on their way", () => {
  const turn = turnWith({
    canvas: {
      aid: "a0123456789ab",
      version: 2,
      next: [
        { label: "Corriger l'orthographe", prompt: "Corrige l'orthographe et la grammaire du document" },
        { label: "Plus concis", prompt: "Rends le document plus court" },
      ],
    },
  });
  chipsWaiting.add(turn);
  const row = renderChips(turn, () => {});
  assert.ok(row);
  assert.ok(!String(row.className).includes("chips-ghost"));
  assert.equal(row.querySelectorAll(".mchip").length, 2);
});

test("nothing known yet: the ghost row holds the place of the next steps", () => {
  const turn = turnWith({});
  chipsWaiting.add(turn);
  const row = renderChips(turn, () => {});
  assert.ok(String(row.className).includes("chips-ghost"));
  chipsWaiting.delete(turn);
  assert.equal(renderChips(turn, () => {}), null); // no next steps after all: no row
});
