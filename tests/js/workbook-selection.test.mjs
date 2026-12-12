import assert from "node:assert/strict";
import test from "node:test";
import { selectionSummary, showSelection } from "../../birds/web/static/workbook-selection.js";

const range = (r0, r1) => ({ r0, r1, c0: 1, c1: 1 });
const rowsOf = (...cells) => new Map(cells.map((cell, i) => [i + 1, new Map(cell ? [[1, [1, ...cell]]] : [])]));
function summary(rows, ranges = [range(1, rows.size)], lang = "fr") {
  const task = selectionSummary(rows, ranges, lang);
  let step;
  do step = task.next(); while (!step.done);
  return step.value;
}

test("one selection counts distinct filled cells, averaging numbers including zero, excluding labels", () => {
  const rows = rowsOf(["Produits", "b"], ["12,50 €", "n"], ["0", "n"], ["2,50 €", "fn", "=A2/5"], null);
  assert.equal(summary(rows, [range(1, 1)]), "");
  assert.equal(summary(rowsOf(null, null)), "");
  assert.deepEqual(summary(rows, [range(1, 4), range(2, 5)]), [["Somme", "15"], ["Moyenne", "5"], ["Nb", "4"]]);
  assert.deepEqual(summary(rowsOf(["0", "n"], null)), [["Somme", "0"], ["Moyenne", "0"], ["Nb", "1"]]);
});

test("percentages, formatted values, rounding and cancellation do not silently distort the sum", () => {
  const pct = ["25 %", "n", "0,25"];
  assert.deepEqual(summary(rowsOf(pct, ["75 %", "fn", "=3/4"])),
    [["Somme", "100 %"], ["Moyenne", "50 %"], ["Nb", "2"]]);
  assert.deepEqual(summary(rowsOf(pct, ["2", "n"]))[0], ["Somme", "2,25"]);
  assert.deepEqual(summary(rowsOf(["$1,001", "n", "1000.75"], ["10%", "fn", "=1/10"]), undefined, "en"),
    [["Sum", "1,000.85"], ["Average", "500.425"], ["Count", "2"]]);
  assert.equal(summary(rowsOf(["10000000000000000", "n"], ["1", "n"], ["-10000000000000000", "n"]))[0][1], "1");
  assert.notEqual(summary(rowsOf(["0,00000001", "n"], ["0", "n"]))[0][1], "0");
});

test("a missing row or unreliable numeric cell never contributes to a partial sum", () => {
  for (const cell of [["#DIV/0!", "ef"], ["24", "fun"], ["n/a", "n"]]) {
    assert.match(summary(rowsOf(["10", "n"], cell, ["20", "n"])), /Erreur en A2|vérifier/);
  }
  const rows = rowsOf(["10", "n"], ["5", "n"]);
  rows.set(2, null);
  assert.match(summary(rows), /pas chargées/);
  assert.match(summary(rows, [range(1, 50000)], "en"), /not loaded/);
});

test("50,000 rows yield in batches and larger selections do not walk the grid", () => {
  let reads = 0;
  const one = new Map([[1, [1, "1", "n"]]]);
  const rows = { size: 50000, get() { reads++; return one; } };
  assert.match(summary(rows, [range(1, 50001)]), /trop grande/);
  const task = selectionSummary(rows, [range(1, 50000)], "en");
  assert.equal(task.next().done, false);
  assert.equal(reads, 0);
  let step;
  do {
    const started = reads;
    step = task.next();
    assert.ok(reads - started <= 1501);
  } while (!step.done);
  assert.equal(reads, 50000);
  assert.deepEqual(step.value, [["Sum", "50,000"], ["Average", "1"], ["Count", "50,000"]]);
});

test("a new selection immediately cancels stale work", async () => {
  const status = {};
  let calls = 0;
  const rows = { size: 50000, get() { calls++; } };
  showSelection(status, rows, [range(1, 50000)], "fr");
  assert.equal(status.textContent, "Calcul…");
  showSelection(status, rows, [range(1, 1)], "fr");
  await new Promise(resolve => setTimeout(resolve, 10));
  assert.equal(calls, 0);
  assert.equal(status.textContent, "");
});
