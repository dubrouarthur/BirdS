// The workbook module's pure code (birds/web/static/workbook-core.js): references up to XFD, the virtual window,
// Ctrl+arrow edges, the patch log (append once, undo, restore), the diff view, TSV, the status line, FR/EN parity.
import assert from "node:assert/strict";
import { test } from "node:test";

import * as K from "../../birds/web/static/workbook-core.js";

test("columns and references up to XFD1048576", () => {
  assert.equal(K.colLetter(1), "A");
  assert.equal(K.colLetter(26), "Z");
  assert.equal(K.colLetter(27), "AA");
  assert.equal(K.colLetter(16384), "XFD");
  assert.equal(K.colLetter(16385), "");
  assert.equal(K.colIndex("XFD"), 16384);
  assert.equal(K.colIndex("$AB"), 28);
  assert.equal(K.colIndex("XFE"), 0);
  assert.deepEqual(K.parseRef("$B$12"), { r: 12, c: 2 });
  assert.deepEqual(K.parseRef("XFD1048576"), { r: 1048576, c: 16384 });
  assert.equal(K.parseRef("A1048577"), null);
  assert.equal(K.rangeName("Ventes", { r0: 15, c0: 5, r1: 4, c1: 5 }), "Ventes!E4:E15");
  assert.equal(K.rangeName("Mes ventes", { r0: 1, c0: 1, r1: 1, c1: 1 }), "'Mes ventes'!A1");
  assert.equal(K.rangeName("A1", { r0: 2, c0: 2, r1: 2, c1: 2 }), "'A1'!B2");
});

test("the virtual window renders a few dozen rows of 50 000", () => {
  const v = K.virtualRows(28 * 40000, 840, 28, 50000, 10);
  assert.equal(v.first, 39991);
  assert.ok(v.last - v.first < 60 && v.last <= 50000);
  assert.equal(v.offset, (v.first - 1) * 28);
  const end = K.virtualRows(28 * 60000, 840, 28, 50000);
  assert.equal(end.last, 50000);
  const widths = [96, 96, 200, 96, 96, 96, 96, 96];
  const c = K.virtualCols(300, 300, widths, 1);
  assert.ok(c.first <= 3 && c.last >= 4 && c.last <= 6);
  assert.deepEqual(K.lefts([10, 20, 30]), [0, 0, 10, 30, 60]);
  const loaded = new Set([1, 2, 3]);
  assert.deepEqual(K.missingWindow((r) => loaded.has(r), 1, 30, 50000, 200), { r0: 1, r1: 400 });
  assert.equal(K.missingWindow(() => true, 1, 30, 50000), null);
  assert.equal(K.widthPx(10), 94);
  assert.equal(K.widthPx(undefined), 96);
});

test("keyboard moves: arrows, Home/End, Ctrl+Home, pages, Tab; Ctrl+arrow stops at the data's edge", () => {
  const dims = { rows: 100, cols: 8, page: 20 };
  assert.deepEqual(K.moveCell({ r: 1, c: 1 }, "ArrowUp", dims), { r: 1, c: 1 });
  assert.deepEqual(K.moveCell({ r: 5, c: 2 }, "PageDown", dims), { r: 25, c: 2 });
  assert.deepEqual(K.moveCell({ r: 5, c: 2 }, "End", dims), { r: 5, c: 8 });
  assert.deepEqual(K.moveCell({ r: 50, c: 5 }, "Home", { ...dims, ctrl: true }), { r: 1, c: 1 });
  assert.deepEqual(K.moveCell({ r: 3, c: 8 }, "Tab", dims), { r: 3, c: 8 });
  assert.deepEqual(K.moveCell({ r: 3, c: 3 }, "ShiftTab", dims), { r: 3, c: 2 });
  const filled = (r, c) => c === 1 && r >= 3 && r <= 15;
  assert.deepEqual(K.dataEdge(filled, { r: 3, c: 1 }, 1, 0, 100, 8), { r: 15, c: 1 });
  assert.deepEqual(K.dataEdge(filled, { r: 1, c: 1 }, 1, 0, 100, 8), { r: 3, c: 1 });
  assert.deepEqual(K.dataEdge(filled, { r: 15, c: 1 }, 1, 0, 100, 8), { r: 100, c: 1 });
});

test("the patch log: appended once and in order, undone from its end, cut to restore a version", () => {
  const att = { name: "classeur.xlsx" };
  assert.ok(K.appendPatch(att, { id: "p1", ops: [] }, 2));
  assert.equal(K.appendPatch(att, { id: "p1", ops: [] }, 2), false); // the same card drawn again
  assert.equal(K.appendPatch(att, { id: "old", ops: [] }, 2), false); // an older card
  assert.ok(K.appendPatch(att, { id: "p2", ops: [] }, 3));
  assert.ok(K.appendPatch(att, { id: "p3", ops: [] }));
  assert.equal(K.logOf(att).length, 3);
  assert.equal(K.undoPatch(att, "p1"), null); // not the last one
  assert.equal(K.undoPatch(att).id, "p3");
  assert.equal(K.restoreVersion(att, 2), 1);
  assert.deepEqual(K.logOf(att).map((p) => p.id), ["p1"]);
  assert.equal(K.restoreVersion(att, 1), 0);
  assert.deepEqual(K.logOf(att), []);
});

test("an undone version stays undone when its card is drawn again (a reload, the conversation redrawn)", () => {
  const att = { name: "classeur.xlsx" };
  assert.ok(K.appendPatch(att, { id: "p1", ops: [] }, 2));
  assert.equal(K.patchState(att, "p1", 2), "last");
  assert.equal(K.undoPatch(att, "p1").id, "p1");
  // renderWorkbookCard / the panel draw the v2 card again: the log does not take it back
  assert.equal(K.appendPatch(att, { id: "p1", ops: [] }, 2), false);
  assert.deepEqual(K.logOf(att), []);
  assert.equal(K.patchState(att, "p1", 2), "undone");
  // « Rétablir » only
  assert.ok(K.appendPatch(att, { id: "p1", ops: [] }, 2, { redo: true }));
  assert.deepEqual(K.undoneOf(att), []);
  assert.ok(K.appendPatch(att, { id: "p2", ops: [] }, 3));
  assert.equal(K.patchState(att, "p1", 2), "in"); // an older version: no « Annuler » on its card
  // a version restored: the versions after it never come back by themselves either
  assert.equal(K.restoreVersion(att, 1), 0);
  assert.equal(K.appendPatch(att, { id: "p1", ops: [] }, 2), false);
  assert.equal(K.appendPatch(att, { id: "p2", ops: [] }, 3), false);
  assert.deepEqual(K.undoneOf(att).sort(), ["p1", "p2"]);
  assert.equal(K.patchState(att, "p2", 3), "out"); // not the next version: nothing to redo from its card
  // a new change after the undo: an ordinary patch, appended
  assert.ok(K.appendPatch(att, { id: "p9", ops: [] }, 2));
});

test("cell edits become patch ops, never a formula injection in a value", () => {
  assert.deepEqual(K.editOp("Ventes", 9, 6, "=D9*E9"), { op: "set_formula", range: "Ventes!F9", formula: "=D9*E9", fill: "none" });
  assert.deepEqual(K.editOp("Ventes", 9, 6, ""), { op: "clear", range: "Ventes!F9" });
  assert.deepEqual(K.editOp("Ventes", 9, 6, "12,5"), { op: "set_values", range: "Ventes!F9", values: [["12,5"]] });
  assert.equal(K.editOp("Ventes", 1, 1, "=").op, "set_values"); // a lone « = » is text (the server refuses it)
});

test("diff view, TSV copy, numbers read back, status line", () => {
  const diff = { cells: Array.from({ length: 20 }, (_, i) => ({ ref: `F${i + 4}` })), total: 52 };
  const v = K.diffView(diff, 12);
  assert.equal(v.rows.length, 12);
  assert.equal(v.more, 40);
  assert.equal(K.toTsv([["a", "b\tc"], ["1", 'x"y']]), 'a\t"b\tc"\n1\tx"y');
  assert.equal(K.toTsv([["say \"hi\"\n"]]), '"say ""hi""\n"');
  assert.equal(K.cellNumber("1 204,50 €", "fr"), 1204.5);
  assert.equal(K.cellNumber("1,204.50 €", "en"), 1204.5);
  assert.equal(K.cellNumber("#DIV/0!", "fr"), null);
  assert.equal(K.cellNumber("25,6%", "fr"), 25.6);
  assert.equal(K.fmtNumber(4812.3, "fr"), "4 812,3");
  assert.equal(K.fmtNumber(4812.3, "en"), "4,812.3");
  assert.equal(K.fmtNumber(-1234567.891, "en"), "-1,234,567.89");
  // Counts (max = 0) keep their own zeros: 10 cells are never « 1 », 50 000 rows never « 5 ».
  assert.equal(K.fmtNumber(10, "fr", 0), "10");
  assert.equal(K.fmtNumber(100, "fr", 0), "100");
  assert.equal(K.fmtNumber(50000, "fr", 0), "50 000");
  assert.equal(K.fmtNumber(50000, "en", 0), "50,000");
  assert.equal(K.fmtNumber(0, "fr", 0), "0");
  assert.equal(K.fmtNumber(1000, "fr"), "1 000");
  assert.equal(K.fmtNumber(2.5, "fr"), "2,5");
  assert.equal(K.fmtNumber(3.0, "en"), "3");
  assert.equal(K.fmtNumber(1.10, "fr"), "1,1");
  assert.deepEqual(K.selectionStats([1, 2, "x", null, 3]), { count: 4, sum: 6, mean: 2 });
  assert.deepEqual(K.selectionStats(["a", ""]), { count: 1, sum: null, mean: null });
});

test("stats line and preservation notice, FR and EN", () => {
  assert.equal(K.statsLine({ sheets: 2, tables: 1, formulas: 36 }, "fr"), "2 feuilles · 1 tableau Excel · 36 formules");
  assert.equal(K.statsLine({ sheets: 1, tables: 0, formulas: 1 }, "en"), "1 sheet · 1 formula");
  assert.deepEqual(K.preservationLines({ lost: {} }, "fr"), []);
  const fr = K.preservationLines({ lost: { shapes: 2, slicers: 1 }, macros: true, signed: true }, "fr");
  assert.match(fr[0], /Non conservé à l'enregistrement : 2 forme\(s\), 1 segment\(s\)/);
  assert.match(fr[1], /macros \(VBA\) sont conservées.*signature numérique sera retirée/);
  const en = K.preservationLines({ lost: { sparklines: 1 }, pivots: 1 }, "en");
  assert.match(en[0], /Not kept when saving: 1 sparkline group\(s\)/);
  assert.match(en[1], /Pivot tables are kept/);
});

test("every French string has its English twin", () => {
  const keys = (o, p = "") =>
    Object.entries(o).flatMap(([k, v]) => (v && typeof v === "object" ? keys(v, `${p}${k}.`) : [`${p}${k}`]));
  assert.deepEqual(keys(K.WORDS.fr).sort(), keys(K.WORDS.en).sort());
  for (const k of keys(K.WORDS.fr)) {
    const get = (o) => k.split(".").reduce((a, b) => a[b], o);
    const vars = (s) => (String(s).match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(get(K.WORDS.fr)), vars(get(K.WORDS.en)), k);
  }
});

// ---------------------------------------------------------------- the Bird panel of the workbook (sheet-assist.js)
test("the selection's chip names the range and the sheet", () => {
  assert.deepEqual(K.selectionChip("Ventes", { r0: 14, c0: 4, r1: 2, c1: 2 }), {
    label: "B2:D14 · Ventes",
    range: "B2:D14",
    sheet: "Ventes",
    full: "Ventes!B2:D14",
  });
  assert.equal(K.selectionChip("Ventes", { r0: 5, c0: 7, r1: 5, c1: 7 }).range, "G5");
  assert.equal(K.selectionChip("", { r0: 1, c0: 1, r1: 1, c1: 1 }), null);
  assert.equal(K.selectionChip("Ventes", null), null);
});

test("the panel's suggestions follow the selection (hints only, at most 4)", () => {
  const headers = { A: ["Date", "date"], B: ["Région", "text"], C: ["Produit", "text"], D: ["Qté", "number"], G: ["Tarif", "number"] };
  const cells = { "5:7": [7, "#REF!", "fe"], "6:4": [4, "8", "s"], "4:4": [4, "12", "n"] };
  const cell = (r, c) => cells[`${r}:${c}`] || null;
  const findings = [{ id: "F1", range: "Ventes!G5" }];
  // one formula cell: explain it, and its error is there
  assert.deepEqual(K.selectionHints({ sheet: "Ventes", sel: { r0: 5, c0: 7, r1: 5, c1: 7 }, headers, cell, findings }),
    ["explain", "errors", "addColumn"]); // prettier-ignore
  // labels then numbers on several rows: a chart, an analysis; a number stored as text: clean
  assert.deepEqual(K.selectionHints({ sheet: "Ventes", sel: { r0: 3, c0: 2, r1: 15, c1: 4 }, headers, cell, findings }),
    ["chart", "analyse", "clean", "addColumn"]); // prettier-ignore
  // an error of another sheet is not this selection's
  assert.ok(!K.selectionHints({ sheet: "Prix", sel: { r0: 5, c0: 7, r1: 5, c1: 7 }, headers, cell, findings }).includes("errors"));
  assert.deepEqual(K.selectionHints({ sheet: "Ventes", sel: null }), []);
  for (const key of ["explain", "errors", "chart", "analyse", "clean", "addColumn"]) {
    assert.ok(K.WORDS.fr.sugg[key] && K.WORDS.en.sugg[key], key);
    assert.ok(K.WORDS.fr.suggAsk[key] && K.WORDS.en.suggAsk[key], key);
  }
});

test("a patch's sheet, a diff's count, the changed box", () => {
  assert.equal(K.opSheet({ ops: [{ op: "dedupe", region: "'Mes ventes'!A3:H16" }] }), "Mes ventes");
  assert.equal(K.opSheet({ ops: [{ op: "add_chart", data: "Ventes!C3:D15" }] }), "Ventes");
  assert.equal(K.opSheet({ ops: [{ op: "freeze", at: "B2" }] }, "Ventes"), "Ventes");
  assert.equal(K.diffCount({ total: 12, cells: [] }), 12);
  assert.equal(K.diffCount({ cells: [{}, {}], changed: [[1, 1, 1]] }), 2);
  assert.equal(K.diffCount(null), 0);
  assert.deepEqual(K.changedBox([["Ventes", 8, 1], ["Ventes", 6, 4], ["Prix", 1, 1]], "Ventes"), { r0: 6, c0: 1, r1: 8, c1: 4 });
  assert.equal(K.changedBox([["Prix", 1, 1]], "Ventes"), null);
  assert.equal(K.changedBox(null, "Ventes"), null);
});

test("the panel shows the turns asked from it, with their card", () => {
  const card = { type: "workbook", name: "a.xlsx", version: 2 };
  const turns = [
    { role: "user", content: "bonjour" },
    { role: "assistant", id: "t1" },
    { role: "user", content: "nettoie ça", scope: { kind: "workbook", name: "a.xlsx", sheet: "Ventes", range: "A4:D15" } },
    { role: "assistant", id: "t2", answer: { widgets: [card] } },
    { role: "user", content: "trie", scope: { kind: "workbook", name: "b.xlsx", sheet: "S" } },
    { role: "assistant", id: "t3" },
    { role: "user", content: "en euros", scope: { kind: "workbook", name: "a.xlsx", sheet: "Ventes" } },
  ];
  const pairs = K.panelTurns(turns, "a.xlsx");
  assert.equal(pairs.length, 2);
  assert.equal(pairs[0][1].id, "t2");
  assert.equal(pairs[1][1], null); // asked, not answered yet
  assert.equal(K.cardOf(turns[3]), card);
  assert.equal(K.cardOf({ widgets: [{ type: "chart" }] }), null);
  assert.deepEqual(K.panelTurns(null, "a.xlsx"), []);
});
