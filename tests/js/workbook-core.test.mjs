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

// ------------------------------------------------------------------ several ranges, « Mise en forme »

test("a selection of several ranges: membership, outline edges, each cell once", () => {
  const rs = [K.normRange({ r0: 8, c0: 4, r1: 4, c1: 2 }), { r0: 6, c0: 3, r1: 10, c1: 6 }]; // B4:D8 (drawn upwards), C6:F10
  assert.deepEqual(rs[0], { r0: 4, c0: 2, r1: 8, c1: 4 });
  assert.ok(K.inRanges(rs, 4, 2) && K.inRanges(rs, 10, 6) && !K.inRanges(rs, 9, 2) && !K.inRanges(rs, 3, 3));
  assert.equal(K.rangeEdges(rs, 3, 3), null);
  assert.equal(K.rangeEdges(rs, 4, 2), "tl");
  assert.equal(K.rangeEdges(rs, 5, 3), "");
  assert.equal(K.rangeEdges(rs, 8, 4), "br"); // the first range's corner, inside the second one
  assert.equal(K.rangeEdges([{ r0: 2, c0: 2, r1: 2, c1: 2 }], 2, 2), "tblr");
  const seen = [];
  const n = K.eachCell(rs, (r, c) => seen.push(`${r}:${c}`));
  assert.equal(n, 15 + 20 - 6); // the 6 cells of the overlap count once: the status line never adds a cell twice
  assert.equal(new Set(seen).size, seen.length);
  assert.equal(K.eachCell([{ r0: 1, c0: 1, r1: 1000, c1: 100 }], () => {}, 500), 500); // capped
});

test("the name of a selection: a range, whole columns, whole rows", () => {
  assert.equal(K.selLabel({ r0: 2, c0: 2, r1: 14, c1: 4 }, 500, 8), "B2:D14");
  assert.equal(K.selLabel({ r0: 1, c0: 2, r1: 500, c1: 2 }, 500, 8), "B:B");
  assert.equal(K.selLabel({ r0: 1, c0: 4, r1: 500, c1: 2 }, 500, 8), "B:D");
  assert.equal(K.selLabel({ r0: 3, c0: 1, r1: 5, c1: 8 }, 500, 8), "3:5");
  assert.equal(K.selLabel({ r0: 1, c0: 1, r1: 500, c1: 8 }, 500, 8), "A1:H500");
  const left = K.lefts([50, 60, 70]);
  assert.deepEqual([0, 49, 50, 109, 110, 179, 5000].map((x) => K.colAt(left, x)), [1, 1, 2, 2, 3, 3, 3]);
});

test("a formatting change is the ops of one patch: style per range, number formats by name, large ranges in bands", () => {
  const two = [{ r0: 4, c0: 2, r1: 8, c1: 4 }, { r0: 10, c0: 6, r1: 12, c1: 7 }];
  assert.deepEqual(K.formatOps("Ventes", two, { style: { bold: true } }).ops, [
    { op: "style", range: "Ventes!B4:D8", bold: true },
    { op: "style", range: "Ventes!F10:G12", bold: true },
  ]);
  assert.deepEqual(K.formatOps("Ventes", two.slice(0, 1), { style: { fill: "#FFF2CC" } }).ops, [{ op: "style", range: "Ventes!B4:D8", fill: "#FFF2CC" }]);
  assert.deepEqual(K.formatOps("Ventes", two.slice(0, 1), { format: "euro" }).ops, [{ op: "number_format", range: "Ventes!B4:D8", format: "currency_eur" }]);
  assert.deepEqual(K.formatOps("Ventes", two.slice(0, 1), { format: "general" }).ops, [{ op: "number_format", range: "Ventes!B4:D8", format: "custom", custom: "General" }]);
  assert.deepEqual(K.formatOps("Ventes", two.slice(0, 1), { custom: "0.000" }).ops, [{ op: "number_format", range: "Ventes!B4:D8", format: "custom", custom: "0.000" }]);
  assert.deepEqual(K.formatOps("Mes ventes", two.slice(0, 1), { clear: true }).ops, [{ op: "style", range: "'Mes ventes'!B4:D8", clear: true }]);
  // a whole column of 50 000 rows: bands of 20 000 cells (the server's limit for one style op)
  const col = K.formatOps("Ventes", [{ r0: 1, c0: 2, r1: 50000, c1: 2 }], { style: { italic: true } }).ops;
  assert.deepEqual(col.map((o) => o.range), ["Ventes!B1:B20000", "Ventes!B20001:B40000", "Ventes!B40001:B50000"]);
  // more than 20 ops: refused here, never a patch the server would reject
  assert.equal(K.formatOps("Ventes", [{ r0: 1, c0: 1, r1: 1048576, c1: 2 }], { style: { bold: true } }).error, "tooMany");
  assert.equal(K.formatOps("Ventes", [], { style: { bold: true } }).error, "empty");
  // every preset of the bar is a format the server knows (birds/harness/workbook/numfmt.py PRESETS)
  assert.deepEqual(K.NUMBER_FORMATS.map((f) => f[0]), ["general", "number", "thousands", "euro", "percent", "date"]);
  assert.equal(K.formatKey('#,##0.00 "€"'), "euro");
  assert.equal(K.formatKey(undefined), "general");
  assert.equal(K.formatKey("0.000"), "custom");
});

test("one decimal more or fewer on Excel's format codes", () => {
  assert.equal(K.shiftDecimals("#,##0.00", 1), "#,##0.000");
  assert.equal(K.shiftDecimals("#,##0.00", -1), "#,##0.0");
  assert.equal(K.shiftDecimals('#,##0.00 "€"', -1), '#,##0.0 "€"');
  assert.equal(K.shiftDecimals('#,##0.00 "€";-#,##0.00 "€"', 1), '#,##0.000 "€";-#,##0.000 "€"');
  assert.equal(K.shiftDecimals("[$€-40C] #,##0.0", -1), "[$€-40C] #,##0"); // the « 0 » of the currency tag is not a digit
  assert.equal(K.shiftDecimals("0%", 1), "0.0%");
  assert.equal(K.shiftDecimals("0.0%", -1), "0%");
  assert.equal(K.shiftDecimals("#,##0.##", 1), "#,##0.000");
  assert.equal(K.shiftDecimals("0", -1), null);
  assert.equal(K.shiftDecimals("dd/mm/yyyy", 1), null);
  assert.equal(K.shiftDecimals("@", 1), null);
  // « Standard »: from the decimals the cell shows
  assert.equal(K.shiftDecimals("General", 1, 0), "0.0");
  assert.equal(K.shiftDecimals(undefined, -1, 2), "0.0");
  assert.equal(K.shiftDecimals("General", -1, 0), null);
  assert.equal(K.shownDecimals("1 204,50 €"), 2);
  assert.equal(K.shownDecimals("1,204.5", "en"), 1);
  assert.equal(K.shownDecimals("1 204"), 0);
  assert.equal(K.shownDecimals("12 %"), 0);
});

test("the colours a cell is drawn with read on both themes", () => {
  assert.deepEqual(K.cellColors({ bg: "#fff2cc" }), { bg: "#FFF2CC", fg: "#16161A", fgDark: null }); // Excel's automatic text
  assert.deepEqual(K.cellColors({ bg: "#1F4E79" }), { bg: "#1F4E79", fg: "#FFFFFF", fgDark: null });
  assert.deepEqual(K.cellColors({ bg: "#1F4E79", fg: "#FFF2CC" }), { bg: "#1F4E79", fg: "#FFF2CC", fgDark: null });
  const blue = K.cellColors({ fg: "#1F4E79" });
  assert.equal(blue.fg, "#1F4E79"); // the light theme: as written in the file
  assert.ok(K.contrast(blue.fgDark, "#141418") >= 4.5 && K.contrast("#1F4E79", "#141418") < 3);
  assert.deepEqual(K.cellColors({ fg: "#FFFFFF" }), { bg: null, fg: "#FFFFFF", fgDark: null });
  assert.deepEqual(K.cellColors({ fg: "url(x)", bg: "red" }), { bg: null, fg: null, fgDark: null }); // only « #RRGGBB »
  assert.deepEqual(K.cellColors(null), { bg: null, fg: null, fgDark: null });
  for (const [hex] of [...K.TEXT_COLORS, ...K.FILL_COLORS]) assert.match(hex, /^#[0-9A-F]{6}$/);
  for (const lang of ["fr", "en"])
    for (const [, name] of [...K.TEXT_COLORS, ...K.FILL_COLORS]) assert.ok(K.L(lang).fmt.colors[name], `${lang} ${name}`);
});

test("the words of the format bar and of the selection exist in both languages", () => {
  const keys = (o) => Object.keys(o).sort();
  assert.deepEqual(keys(K.L("fr").fmt), keys(K.L("en").fmt));
  for (const k of ["askSel", "askAll", "copyMulti", "selAll", "selMax", "selGrip", "openSheet"]) assert.ok(K.L("fr")[k] && K.L("en")[k], k);
  assert.equal(K.L("fr").openWb, "Ouvrir dans le tableur");
  assert.equal(K.L("en").openWb, "Open in the spreadsheet");
  assert.equal(K.fill(K.L("fr").askSel, { range: "B2:D14" }), "Demander à Bird sur B2:D14");
});

// ---- 10/12/2026: paste a range, fill down / right, insert and delete rows and columns
test("a range copied from a spreadsheet is read cell by cell (tabs, quotes, line breaks, CRLF)", () => {
  assert.deepEqual(K.parseTsv("a\tb\r\n1\t2\r\n").rows, [["a", "b"], ["1", "2"]]);
  assert.deepEqual(K.parseTsv('x\t"deux\nlignes"\t"il dit ""oui"""\n3').rows, [["x", "deux\nlignes", 'il dit "oui"'], ["3", "", ""]]);
  assert.deepEqual(K.parseTsv("seul").rows, [["seul"]]);
  assert.deepEqual(K.parseTsv('5" écran\tb').rows, [['5" écran', "b"]]); // a quote inside a cell is a quote
  assert.deepEqual(K.parseTsv(K.toTsv([["a", "b\tc"], ["1", 'x"y']])).rows, [["a", "b\tc"], ["1", 'x"y']]); // what Bird copies, Bird pastes
  const big = K.parseTsv(Array.from({ length: 300 }, (_, i) => `${i}\tv`).join("\n"));
  assert.equal(big.rows.length, K.PASTE_ROWS);
  assert.equal(big.cut, true);
  assert.equal(K.parseTsv("a\tb").cut, false);
});

test("a paste is one patch: values by blocks, each formula checked as a formula", () => {
  const { ops } = K.pasteOps("Ventes", { r: 2, c: 3 }, [["Nord", "12"], ["Sud", "=D2*2"]]);
  assert.deepEqual(ops, [
    { op: "set_values", range: "Ventes!C2:D3", values: [["Nord", "12"], ["Sud", ""]] },
    { op: "set_formula", range: "Ventes!D3", formula: "=D2*2", fill: "none" },
  ]);
  const long = K.pasteOps("Ventes", { r: 1, c: 1 }, Array.from({ length: 120 }, (_, i) => [String(i)])).ops;
  assert.deepEqual(long.map((o) => o.range), ["Ventes!A1:A50", "Ventes!A51:A100", "Ventes!A101:A120"]);
  assert.equal(K.pasteOps("Ventes", { r: 1, c: 1 }, [[""]]).error, "empty");
  assert.equal(K.pasteOps("Ventes", { r: 1, c: 1 }, []).error, "empty");
  assert.equal(K.pasteOps("Ventes", { r: 1, c: 1 }, Array.from({ length: 30 }, () => ["=A1"])).error, "tooMany");
  assert.equal(K.pasteOps("Ventes", { r: 1, c: 1 }, [["="]]).ops[0].values[0][0], "="); // a lone « = » is text
});

test("Ctrl+D / Ctrl+R: a formula is filled with relative references, a value is repeated", () => {
  const cells = { "2,4": "=B2*C2", "2,5": "12", "2,6": "" };
  const edit = (r, c) => cells[`${r},${c}`] ?? "";
  assert.deepEqual(K.fillOps("Ventes", { r0: 2, c0: 4, r1: 5, c1: 6 }, "down", edit).ops, [
    { op: "set_formula", range: "Ventes!D2:D5", formula: "=B2*C2", fill: "down" },
    { op: "set_values", range: "Ventes!E3:E5", values: [["12"], ["12"], ["12"]] },
    { op: "clear", range: "Ventes!F3:F5" },
  ]);
  assert.deepEqual(K.fillOps("Ventes", { r0: 2, c0: 4, r1: 2, c1: 6 }, "right", edit).ops, [
    { op: "set_formula", range: "Ventes!D2:F2", formula: "=B2*C2", fill: "right" },
  ]);
  assert.deepEqual(K.fillOps("Ventes", { r0: 2, c0: 5, r1: 2, c1: 7 }, "right", edit).ops, [
    { op: "set_values", range: "Ventes!F2:G2", values: [["12", "12"]] },
  ]);
  assert.equal(K.fillOps("Ventes", { r0: 2, c0: 4, r1: 2, c1: 4 }, "down", edit).error, "one");
  assert.equal(K.fillOps("Ventes", { r0: 2, c0: 4, r1: 2, c1: 6 }, "down", edit).error, "one");
});

test("rows and columns are inserted or deleted where the selection is, as many as it spans", () => {
  const sel = { r0: 4, c0: 2, r1: 6, c1: 3 };
  assert.deepEqual(K.lineOp("Ventes", sel, "rows", "before"), { op: "insert_rows", sheet: "Ventes", at: 4, count: 3 });
  assert.deepEqual(K.lineOp("Ventes", sel, "rows", "after"), { op: "insert_rows", sheet: "Ventes", at: 7, count: 3 });
  assert.deepEqual(K.lineOp("Ventes", sel, "rows", "delete"), { op: "delete_rows", sheet: "Ventes", at: 4, count: 3 });
  assert.deepEqual(K.lineOp("Ventes", sel, "cols", "before"), { op: "insert_cols", sheet: "Ventes", at: "B", count: 2 });
  assert.deepEqual(K.lineOp("Ventes", sel, "cols", "after"), { op: "insert_cols", sheet: "Ventes", at: "D", count: 2 });
  assert.deepEqual(K.lineOp("Ventes", sel, "cols", "delete"), { op: "delete_cols", sheet: "Ventes", at: "B", count: 2 });
});

test("redo: the patch just undone comes back as the next version", () => {
  const att = { wb: { patches: [{ id: "p1" }] } };
  const gone = K.undoPatch(att);
  assert.deepEqual(K.logOf(att), []);
  assert.equal(K.appendPatch(att, gone, K.logOf(att).length + 2, { redo: true }), true);
  assert.deepEqual(K.logOf(att).map((p) => p.id), ["p1"]);
  assert.deepEqual(K.undoneOf(att), []);
});

test("the fill handle grows the range down or right, a dragged column edge gives an Excel width", () => {
  const base = { r0: 2, c0: 4, r1: 3, c1: 4 };
  assert.equal(K.fillTarget(base, { r: 3, c: 4 }), null);
  assert.equal(K.fillTarget(base, { r: 1, c: 2 }), null);
  assert.deepEqual(K.fillTarget(base, { r: 8, c: 5 }), { dir: "down", sel: { r0: 2, c0: 4, r1: 8, c1: 4 } });
  assert.deepEqual(K.fillTarget(base, { r: 4, c: 7 }), { dir: "right", sel: { r0: 2, c0: 4, r1: 3, c1: 7 } });
  assert.equal(K.widthChars(K.widthPx(12)), 12);
  assert.equal(K.widthChars(5), 4);
  assert.equal(K.widthChars(5000), 80);
});

test("a copied cell that starts with a quote is pasted back as it was", () => {
  const rows = [['"Bonjour" dit-il', "b"], ['"', "x"]];
  assert.deepEqual(K.parseTsv(K.toTsv(rows)).rows, rows);
});

// docs/measures/multiturn-docs-2026-12-11.md: the grid beside the chat shows the version Bird delivered by editing
// the person's file (« ventes-v3.xlsx »), never the file as first attached
test("the family of a delivered version and the newest one of a conversation", () => {
  assert.deepEqual(K.officeFamily("Ventes_2026-v3.xlsx"), { stem: "ventes_2026", ext: ".xlsx", n: 3 });
  assert.deepEqual(K.officeFamily("ventes_2026.xlsx"), { stem: "ventes_2026", ext: ".xlsx", n: 1 });
  assert.deepEqual(K.officeFamily("plan-v.xlsx"), { stem: "plan-v", ext: ".xlsx", n: 1 });
  const turns = [
    { role: "user", files: [{ name: "ventes-v9.xlsx", data: "QQ==" }] }, // never the person's own message
    { role: "assistant", files: [{ name: "ventes-v2.xlsx", data: "AA==" }, { name: "autre-v5.xlsx", data: "AA==" }] },
    { role: "assistant", files: [{ name: "ventes-v3.xlsx", data: "BB==" }, { name: "ventes-v4.docx", data: "AA==" }] },
    { role: "assistant", files: [{ name: "ventes-v4.xlsx", data: "" }] }, // no data kept: not openable
  ];
  assert.deepEqual(K.newestDelivered(turns, "ventes.xlsx"), { name: "ventes-v3.xlsx", data: "BB==", version: 3 });
  assert.deepEqual(K.newestDelivered(turns, "Ventes-v2.xlsx"), { name: "ventes-v3.xlsx", data: "BB==", version: 3 });
  assert.equal(K.newestDelivered(turns, "rapport.xlsx"), null);
  assert.equal(K.newestDelivered(null, "ventes.xlsx"), null);
});

test("chart anchors snap to variable widths, respect frozen panes and allow placement beyond data", () => {
  const edges = K.lefts([120, 80, 48]);
  assert.deepEqual(K.chartAnchor(edges, 28, 59, 13), { r: 1, c: 1 });
  assert.deepEqual(K.chartAnchor(edges, 28, 63, 15), { r: 2, c: 2 });
  assert.deepEqual(K.chartAnchor(edges, 28, 167, 224), { r: 9, c: 3 });
  assert.deepEqual(K.chartAnchor(edges, 28, 248 + 96, 56), { r: 3, c: 5 });
  assert.deepEqual(K.chartAnchor(edges, 28, -40, -100, 2, 1), { r: 2, c: 3 });
  assert.deepEqual(K.chartAnchor(edges, 28, 1e9, 1e9), { r: K.MAX_ROW, c: K.MAX_COL });
});

test("the card, grid, conversation and next prompt share a restorable delivery log", () => {
  const file = { name: "Ventes-v2.xlsx", data: "base" };
  const conv = { turns: [{ role: "assistant", files: [file] }] };
  const grid = K.workbookRecord(file);
  const card = K.workbookRecord(file);
  const docs = [{ name: "notes.txt" }, { name: "ventes.xlsx", sent: true }];
  const change = { id: "p1", ops: [K.editOp("Ventes", 3, 4, "=B3*C3")] };
  assert.equal(K.workbookDocs(conv, docs, {}), docs);
  K.setOpenWorkbook(conv, grid);
  assert.equal(K.workbookDocs(conv, docs, {})[0].content, "base");
  assert.ok(K.appendPatch(grid, change, 2));
  assert.equal(K.logOf(card)[0], change);
  K.setOpenWorkbook(conv, null);
  const saved = JSON.parse(JSON.stringify(conv));
  const [book, other, ...rest] = K.workbookDocs(saved, docs, {});
  assert.equal(book.name, "Ventes-v2.xlsx");
  assert.equal(book.content, "base");
  assert.equal(book.encoding, "base64");
  assert.ok(book.sent && book.workbookSource);
  assert.deepEqual(book.wb.patches, [change]);
  assert.equal(other, docs[0]);
  assert.deepEqual(rest, []);
  assert.ok(K.undoPatch(book));
  assert.equal(K.appendPatch(book, change, 2), false);
  assert.ok(K.appendPatch(book, change, 2, { redo: true }));
  K.restoreVersion(book, 1);
  assert.deepEqual(saved.turns[0].files[0].wb.patches, []);
  assert.equal(saved.turns[0].files[0].data, "base");
});

test("open delivery wins among homonyms, hidden branches, fresh uploads and other conversations stay isolated", () => {
  const file = { name: "Ventes.xlsx", data: "older", wb: { patches: [{ id: "p" }] } };
  const current = { name: file.name, data: "today" };
  const conv = { turns: [file, current].map(f => ({ role: "assistant", files: [f] })) };
  assert.deepEqual(K.workbookDocs(conv, [], {}), []);
  const scope = { kind: "workbook", name: file.name };
  assert.equal(K.workbookDocs(conv, [], { scope })[0].content, "today");
  K.setOpenWorkbook(conv, K.workbookRecord(file));
  assert.equal(K.workbookDocs(conv, [], { sel: scope })[0].content, "older");
  assert.deepEqual(K.workbookDocs(conv, [], { scope: { kind: "photo" } }), []);
  assert.deepEqual(K.workbookDocs({ turns: [] }, [], { scope }), []);
  const docs = [{ name: "ventes-v3.xlsx", content: "mine", sent: true }];
  assert.equal(K.workbookDocs(conv, docs, { attachments: docs }), docs);
  for (const prop of ["shared", "hidden"]) {
    conv.turns[0][prop] = true;
    assert.equal(K.deliveredFile(conv, file.name, file), null);
    assert.deepEqual(K.workbookDocs(conv, [], { scope }), []);
    conv.turns[0][prop] = false;
  }
  K.setOpenWorkbook(conv, null);
  current.name = "Ventes-v2.xlsx";
  assert.deepEqual(K.workbookDocs(conv, [], {}), []);
  const original = { name: file.name, sent: true, wb: file.wb };
  assert.deepEqual(K.workbookDocs(conv, [original], {}), []);
  assert.equal(K.workbookDocs(conv, [], { scope })[0].content, "older");
});
