// A document made or changed this turn leads the chip row with its own next steps (followups.chipItems): a card's
// asks never push them out. Owner's report 11/12/2026 (« crée un document sur Saint-Cloud »): the row read
// « Évolution de la population de Saint-Cloud » (already in the document), « Météo à Saint-Cloud demain », and the
// document's own step came last. Under Node with the tiny DOM of tests/fixtures/fakedom.mjs. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
const { state } = await import("../../birds/web/static/core.js");
const { mods } = await import("../../birds/web/static/lazy.js");
const widgets = await import("../../birds/web/static/widgets.js");
const { cardItems, chipItems } = await import("../../birds/web/static/followups.js");
mods.widgets = widgets;
state.prefs.lang = "fr";

const cal = { type: "calendar", mode: "month", year: 2027, month: 5, zone: { code: "metropole", label: "Métropole" },
  holidays: [{ d: "2027-05-01", name: "1er mai" }] };
const next = [
  { label: "Ajoute une section sur l'économie", prompt: "Ajoute une section sur l'économie de Saint-Cloud" },
  { label: "Compare avec Boulogne", prompt: "Compare Saint-Cloud avec Boulogne-Billancourt" },
];

test("a document made this turn: its next steps lead, the card's asks fill what is left", () => {
  assert.ok(cardItems({ widgets: [cal] }).length >= 2); // the card would fill the row on its own
  const row = chipItems({ widgets: [cal], canvas: { aid: "a1", version: 1, doc: true, next, files: [] } });
  assert.equal(row.length, 3);
  assert.deepEqual(row.slice(0, 2).map((c) => c.prompt), next.map((c) => c.prompt));
  assert.equal(row[0].kind, "canvas");
  assert.equal(row[2].kind, "card");
});

test("a step already played or asked before is not offered again; a code page keeps its own order", () => {
  const row = chipItems({ widgets: [cal], canvas: { aid: "a1", version: 2, doc: true, next, files: [] } }, next[0].prompt);
  assert.ok(!row.some((c) => c.prompt === next[0].prompt));
  assert.equal(row[0].prompt, next[1].prompt);
  const code = chipItems({ widgets: [cal], canvas: { aid: "a1", kind: "code", next, hints: { web: true } } });
  assert.equal(code[0].kind, "card"); // unchanged for a web page (its hints decide, canvas-code-media.test.mjs)
});

test("no document: the card's asks lead as before", () => {
  const row = chipItems({ widgets: [cal] });
  assert.ok(row.length >= 2 && row.every((c) => c.kind === "card"));
});
