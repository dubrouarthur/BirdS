// The chip row while Bird's next steps are still coming (followups.renderChips, chipsWaiting): nothing drawn while
// fewer than two next steps are known (no grey placeholder pills, UI/UX batch A C5); a document's own next steps
// (canvas.next, sent with the answer) show at once. The row fades in once, for an answer written in this page only.
// Under Node with the tiny DOM of tests/fixtures/fakedom.mjs. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
const { state } = await import("../../birds/web/static/core.js");
const { chipsLive, chipsWaiting, renderChips } = await import("../../birds/web/static/followups.js");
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

test("nothing known yet: no row at all (no placeholder), the chips come when they land", () => {
  const turn = turnWith({});
  chipsWaiting.add(turn);
  assert.equal(renderChips(turn, () => {}), null);
  chipsWaiting.delete(turn);
  assert.equal(renderChips(turn, () => {}), null); // no next steps after all: no row
});

test("the row fades in once, for an answer written in this page; a reopened answer's row stays still", () => {
  const next = [
    { label: "Corriger l'orthographe", prompt: "Corrige l'orthographe et la grammaire du document" },
    { label: "Plus concis", prompt: "Rends le document plus court" },
  ];
  const stored = turnWith({ canvas: { aid: "a0123456789ab", version: 2, next } });
  assert.ok(!String(renderChips(stored, () => {}).className).includes("chips-in"));
  const live = turnWith({ canvas: { aid: "a0123456789ac", version: 2, next } });
  chipsLive.add(live);
  assert.ok(String(renderChips(live, () => {}).className).includes("chips-in"));
  assert.ok(!String(renderChips(live, () => {}).className).includes("chips-in")); // a redraw: no second fade
});
