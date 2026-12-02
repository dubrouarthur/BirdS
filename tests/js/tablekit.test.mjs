// A table taken out of an answer (tablekit.js): tab-separated text and HTML for the clipboard, CSV for a file.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { cellText, fileBase, toCsv, toHtml, toTsv } from "../../birds/web/static/tablekit.js";

const rows = [
  ["Langage", "Typage", "Vitesse"],
  ["Python", "dynamique", "1 200"],
  ["Rust", "statique,\tfort", "9 800"],
];

test("TSV: one line per row, a tab between cells; a tab or a line break inside a cell becomes a space", () => {
  assert.equal(toTsv(rows), "Langage\tTypage\tVitesse\nPython\tdynamique\t1 200\nRust\tstatique, fort\t9 800");
  assert.equal(toTsv([["a\nb", "  c  "]]), "a b\tc");
  assert.equal(cellText(" x y  "), "x y");
});

test("CSV: RFC 4180 quoting, CRLF, the separator chosen (« ; » for a French Excel)", () => {
  assert.equal(toCsv([["a", 'il dit "oui"', "x,y"]]), 'a,"il dit ""oui""","x,y"\r\n');
  assert.equal(toCsv([["a", "x,y", "1;2"]], ";"), 'a;"x,y";"1;2"\r\n');
});

test("CSV: a cell a spreadsheet would run as a formula is quoted, a signed number is not", () => {
  const out = toCsv([["=SUM(A1:A9)", "@cmd", "+33 1 23", "-12,5", "+7", "- point"]], ";");
  assert.equal(out, "'=SUM(A1:A9);'@cmd;+33 1 23;\"-12,5\";+7;'- point\r\n");
});

test("HTML: a header row in <th>, every text escaped", () => {
  assert.equal(
    toHtml([["<b>", "x"], ["a & b", '"q"']]),
    "<table><thead><tr><th>&lt;b&gt;</th><th>x</th></tr></thead><tbody><tr><td>a &amp; b</td><td>&quot;q&quot;</td></tr></tbody></table>",
  );
  assert.equal(toHtml([]), "<table></table>");
});

test("file names: letters, digits and dashes, a fallback when nothing is left", () => {
  assert.equal(fileBase("Comparaison : Python, Rust & Go"), "Comparaison-Python-Rust-Go");
  assert.equal(fileBase("«»", "table"), "table");
});
