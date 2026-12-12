import assert from "node:assert/strict";
import { test } from "node:test";
import { address } from "../../birds/web/static/workbook-address.js";

const current = { name: "Ventes", rows: 50001, cols: 40 };
const other = { name: "L'été ! 2026", rows: 12, cols: 8 };
const find = text => address(text, [current, other], current);

test("address box accepts absolute, reversed and disjoint ranges on one sheet", () => {
  assert.deepEqual(find("  $a$50000  "), { sheet: current, ranges: [{ r0: 50000, r1: 50000, c0: 1, c1: 1 }] });
  assert.deepEqual(find("ventes!D8 : C4, $B$2 ; 9:8"), { sheet: current, ranges: [
    { r0: 4, r1: 8, c0: 3, c1: 4 }, { r0: 2, r1: 2, c0: 2, c1: 2 }, { r0: 8, r1: 9, c0: 1, c1: 40 },
  ] });
  assert.deepEqual(find("Z:$AB").ranges, [{ r0: 1, r1: 50001, c0: 26, c1: 28 }]);
  assert.deepEqual(find("'L''été ! 2026'!$H$12"), { sheet: other, ranges: [{ r0: 12, r1: 12, c0: 8, c1: 8 }] });
});

test("reject the complete jump if one coordinate is wrong, with no silent clamping", () => {
  for (const text of ["", "A0", "B", "0:0", "D4:", "A1:2", "A1:B2:C3", "=B3", "A1; ", "B2,ZZZ1"])
    assert.equal(find(text).error, "syntax", text);
  for (const text of ["AO3", "B2; B50002", "1:50002", "D:AO", "'L''été ! 2026'!I1"])
    assert.equal(find(text).error, "bounds", text);
  assert.equal(find("absent!B4").error, "sheet");
  assert.equal(find("B1,".repeat(10) + "B2").error, "many");
  assert.equal(find("B1,".repeat(9) + "B2").ranges.length, 10);
});
