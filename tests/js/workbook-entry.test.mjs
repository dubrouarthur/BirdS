import assert from "node:assert/strict";
import { test } from "node:test";
import { rangeEntry } from "../../birds/web/static/workbook-entry.js";

const box = Object.freeze({ r0: 7, c0: 4, r1: 2, c1: 2 });

test("one replayable formula starts at the top left even when selected backwards", () => {
  const name = "O'Brien 2";
  const formula = "=$A2*$A$8";
  const drafts = new Map([[name+"!D7", formula]]);
  assert.deepEqual(rangeEntry(name, box, " "+formula+" ", drafts, name+"!D7"), {
    op: { op:"set_formula", range:"'O''Brien 2'!B2:D7", formula, fill:"down" }
  });
  assert.equal(drafts.size, 1);
  const row = {...box, r0:2};
  assert.equal(rangeEntry(name, row, "=B1", drafts).op.fill, "right");
  assert.equal(rangeEntry(name, {...row, c0:2}, "=B1", drafts).op.fill, "none");
});

test("clearing and entering decimal text both use the normal workbook operations", () => {
  const row = {...box, r0:3};
  assert.deepEqual(rangeEntry("Ventes", row, "", new Map()), {op:{op:"clear", range:"Ventes!B2:D3"}});
  const {op} = rangeEntry("Ventes", row, "12,50", new Map());
  assert.deepEqual(op, {op:"set_values", range:"Ventes!B2:D3",
    values:[["12,50","12,50","12,50"],["12,50","12,50","12,50"]]});
  assert.notEqual(op.values[0], op.values[1]);
});

test("another draft within this sheet's rectangle must never be replaced", () => {
  const name = "A!B", active = "A!B!D7";
  const drafts = new Map([[active,"12"],["A!B!A2","3"],["A!C3","4"],["A!B!D8","5"]]);
  assert.ok(rangeEntry(name, box, "12", drafts, active).op);
  drafts.set("A!B!C3", "");
  assert.deepEqual(rangeEntry(name, box, "12", drafts, active), {error:"draft", cell:"C3"});
  assert.equal(drafts.get("A!B!C3"), "");
});

test("refuse an impossible payload before allocating a matrix", () => {
  const col = {r0:1, c0:2, r1:50000, c1:2};
  assert.ok(rangeEntry("Ventes", col, "=A1", new Map()).op);
  assert.deepEqual(rangeEntry("Ventes", {...col, r1:50001}, "1", new Map()), {error:"size"});
  assert.deepEqual(rangeEntry("Ventes", col, "é".repeat(50), new Map()), {error:"size"});
});
