import assert from "node:assert/strict";
import test from "node:test";
import { captureExcelTarget, captureRange, verifyRange } from "../../microsoft365/excel-context.js";

// Match Office.js's deferred reads. Only the pinned, visible view exposes text.
const original = globalThis.Excel;
function host(t, overrides = {}) {
  t.after(() => { if (original) globalThis.Excel = original; else delete globalThis.Excel; });
  const state = {
    name: "Confidential.xlsx", created: 1, sheet: "Ventes ! 2026", id: "{opaque}",
    visibility: "Visible", hidden: false, rowHidden: false, columnHidden: false,
    address: "'Ventes ! 2026'!B3:C4", rowIndex: 2, columnIndex: 1, rowCount: 2, columnCount: 2,
    text: [["Libellé", "Montant"], ["Café", "12,50 €"]],
    pins: [], loads: [], syncs: 0, ...overrides,
  };
  globalThis.Excel = {
    async run(fn) {
      const queue = [];
      function proxy(kind, data, methods = {}) {
        return Object.assign(methods, {
          load(keys) {
            const fields = keys.split(",");
            state.loads.push({ kind, fields });
            queue.push(() => {
              const info = data();
              for (const field of fields) {
                if (!Object.hasOwn(info, field)) throw new Error("Unexpected property " + kind + "." + field);
                this[field] = info[field];
              }
            });
            return this;
          },
        });
      }
      const sheet = () => proxy("sheet", () => ({ id: state.id, name: state.sheet, visibility: state.visibility }));
      const workbook = proxy("book", () => ({ name: state.name }), {
        properties: proxy("properties", () => ({ creationDate: new Date(state.created) })),
        getSelectedRange() {
          if (state.multiple) throw Object.assign(new Error("private data"), { code: "InvalidSelection" });
          return proxy("selection", () => state, { worksheet: sheet() });
        },
        worksheets: {
          getItem(id) {
            return {
              getRangeByIndexes(r, c, rows, cols) {
                state.pins.push([id, r, c, rows, cols]);
                return proxy("pinned", () => state, {
                  worksheet: sheet(),
                  getVisibleView() {
                    return proxy("view", () => ({
                      rowCount: state.visibleRows ?? rows, columnCount: state.visibleCols ?? cols,
                      text: state.text,
                    }));
                  },
                });
              },
            };
          },
        },
      });
      return fn({ workbook, async sync() {
        state.syncs++;
        state.beforeSync?.(state);
        for (const read of queue.splice(0)) read();
      } });
    },
  };
  return state;
}

test("the public snapshot holds only formatted text and its address, never workbook metadata or formulas", async t => {
  const state = host(t);
  const snapshot = await captureRange();
  assert.deepEqual(JSON.parse(JSON.stringify(snapshot)), { address: state.address, values: state.text });
  assert.deepEqual(state.pins, [["{opaque}", 2, 1, 2, 2]]);
  assert.throws(() => { snapshot.values[0][0] = "Other"; }, TypeError);
  assert.equal(await verifyRange(snapshot), undefined);
  assert.equal(await verifyRange(snapshot), undefined);
  const syncs = state.syncs;
  const target = await captureExcelTarget(snapshot);
  assert.equal(target.book, state.name);
  assert.equal(target.id, state.id);
  assert.equal(await captureExcelTarget({ ...snapshot }), null);
  assert.equal(state.syncs, syncs);
  for (const { kind, fields } of state.loads) {
    assert.ok(fields.every(f => !/formula|value|addressLocal/i.test(f)));
    if (fields.includes("text")) assert.equal(kind, "view");
  }
});

test("supports a single cell, quoted sheet names, multiline labels and Excel's last column", async t => {
  const state = host(t, { sheet: "L'été", address: "'L''été'!$XFD$1048576", rowCount: 1, columnCount: 1,
    rowIndex: 1048575, columnIndex: 16383, text: [["Libellé\n2026\tTotal"]] });
  const snapshot = await captureRange();
  assert.deepEqual(snapshot.values, state.text);
  assert.equal(snapshot.address, state.address);
  await verifyRange(snapshot);
});

test("rejects oversized or hidden selections before requesting any contents", async t => {
  for (const [reason, issues] of [
    ["large", [{ rowCount: 1048576 }, { columnCount: 16384 }, { columnCount: 51 }, { address: "x".repeat(161) }]],
    ["hidden", [{ visibility: "Hidden" }, { visibility: "VeryHidden" }, { hidden: null },
      { columnHidden: true }, { columnHidden: null }, { rowHidden: null }, { rowHidden: true }]],
    ["unsupported", [{ rowCount: 0 }, { rowCount: NaN }, { columnIndex: -1 }, { multiple: true },
      { address: "Sheet!B2,Sheet!D4" }, { address: "'Ventes ! 2026'!B3:E3" }, { id: "" }]],
  ]) {
    for (const issue of issues) {
      const state = host(t, issue);
      await assert.rejects(captureRange(), { message: reason });
      assert.equal(state.pins.length, 0);
      assert.ok(state.loads.every(load => !load.fields.includes("text")));
    }
  }
});

test("accepts exactly 100 visible cells and 6000 UTF-16 units, refusing rather than truncating excess", async t => {
  const text = Array.from({ length: 10 }, () => Array(10).fill("🦜".repeat(30)));
  const state = host(t, { text, address: "'Ventes ! 2026'!B3:K12", rowCount: 10, columnCount: 10 });
  assert.deepEqual((await captureRange()).values, text);
  text[9][9] += "!";
  await assert.rejects(captureRange(), { message: "large" });
  assert.equal(state.pins.length, 2);
});

test("rejects unexpected dimensions, formula-like display text, hidden filters and malformed host data", async t => {
  const state = host(t);
  state.text = [["", "-12,30 €"], ["0", "FAUX"]];
  assert.deepEqual((await captureRange()).values, state.text);
  for (const value of ["=SUM(A1:A5)", " {=TABLE(A1)}", "\u200b＝1", "\uD800", "\u0001", "\u202e", 12, null]) {
    state.text[0][0] = value;
    await assert.rejects(captureRange(), { message: "unsupported" });
  }
  state.text = [["Short"]];
  await assert.rejects(captureRange(), { message: "unsupported" });
  state.visibleRows = 1;
  await assert.rejects(captureRange(), { message: "hidden" });
  state.visibleRows = 2;
  state.visibleCols = 1;
  await assert.rejects(captureRange(), { message: "hidden" });
});

test("a move between syncs cannot widen the read, and a filter applied during a read is rejected", async t => {
  for (const [reason, change] of [["large", { rowCount: 10000 }], ["hidden", { rowHidden: null }],
    ["unsupported", { address: "'Ventes ! 2026'!D4:E5", rowIndex: 3, columnIndex: 3 }]]) {
    const state = host(t, { beforeSync(s) { if (s.syncs === 2) Object.assign(s, change); } });
    await assert.rejects(captureRange(), { message: reason });
    assert.deepEqual(state.pins, [["{opaque}", 2, 1, 2, 2]]);
  }
});

test("identity and selection are checked again before reading any replacement cell", async t => {
  for (const change of [{ id: "{replacement}" }, { sheet: "Another" }, { created: 2 }, { name: "Copy.xlsx" },
    { address: "'Ventes ! 2026'!B4:C5", rowIndex: 3 }, { multiple: true }, { hidden: true }]) {
    const state = host(t);
    const snapshot = await captureRange();
    Object.assign(state, change);
    await assert.rejects(verifyRange(snapshot), { message: "changed" });
    assert.equal(state.pins.length, 1);
  }
});

test("verifying edited data, a cloned snapshot or another Excel instance fails closed", async t => {
  const state = host(t);
  const snapshot = await captureRange();
  await assert.rejects(verifyRange(structuredClone(snapshot)), { message: "changed" });
  state.text[1][1] = "12,51 €";
  assert.equal(snapshot.values[1][1], "12,50 €");
  await assert.rejects(verifyRange(snapshot), { message: "changed" });
  globalThis.Excel = undefined;
  await assert.rejects(verifyRange(snapshot), { message: "changed" });
  await assert.rejects(captureRange(), { message: "unsupported" });
});
