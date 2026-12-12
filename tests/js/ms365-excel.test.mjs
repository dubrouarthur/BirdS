import test from 'node:test';
import assert from 'node:assert/strict';
import { readExcel } from '../../microsoft365/excel.js';

// Model Office.js batching. A load is not readable and a write has no effect until sync.
function excel(overrides = {}) {
  const state = {
    book: 'Budget.xlsx', sheet: 'Ventes ! 2026', id: '{sheet-id}', selection: 'B2',
    rows: 1, columns: 1, value: 'Chiffre annuel', merged: false, readOnly: false,
    protected: false, bookProtected: false, spill: false, array: false,
    reads: [], writes: [], syncs: 0, ...overrides,
  };
  const api = {
    async run(fn) {
      const batch = [];
      function proxy(props, methods = {}) {
        return Object.assign(methods, {
          load(keys) {
            batch.push(() => {
              const data = props();
              for (const key of keys.split(',')) {
                assert.ok(Object.hasOwn(data, key), 'unexpected loaded property ' + key);
                this[key] = data[key];
              }
            });
            return this;
          },
        });
      }
      const address = a1 => "'" + state.sheet + "'!" + a1;
      function range(a1) {
        state.reads.push(a1);
        const cell = proxy(() => {
          const text = state.value;
          return {
            address: address(a1), text: [[state.display ?? text]], values: [[text]],
            formulas: [[state.formula ?? text]], valueTypes: [[state.type ?? 'String']],
            valuesAsJson: [[state.json ?? { type: 'String', basicValue: text, basicType: 'String' }]],
            hasSpill: state.spill, savedAsArray: state.array, hyperlink: state.link,
          };
        }, {
          getMergedAreasOrNullObject() {
            const result = {};
            batch.push(() => { result.isNullObject = state.merged === false; });
            return result;
          },
        });
        if (state.noMergeApi) delete cell.getMergedAreasOrNullObject;
        // The API publishes loaded data during sync. Subsequent assignments enqueue a write.
        let json;
        Object.defineProperty(cell, 'valuesAsJson', {
          get() { return json; },
          set(value) {
            if (!json) {
              json = value;
              return;
            }
            batch.push(() => {
              state.writes.push({ a1, value });
              if (state.onWrite) state.onWrite(state, value);
              else state.value = value[0][0].basicValue;
            });
          },
        });
        return cell;
      }
      const sheet = proxy(() => ({ id: state.id, name: state.sheet }), {
        protection: proxy(() => ({ protected: state.protected })),
        getRange: range,
      });
      const workbook = proxy(() => ({ name: state.book, readOnly: state.readOnly }), {
        protection: proxy(() => ({ protected: state.bookProtected })),
        getSelectedRange() {
          if (state.badSelection) throw { code: 'InvalidSelection' };
          return proxy(() => ({
            address: address(state.selection), rowCount: state.rows, columnCount: state.columns,
          }), { worksheet: sheet });
        },
        worksheets: {
          getItem(id) {
            if (id !== state.id) throw { code: 'ItemNotFound' };
            return sheet;
          },
        },
      });
      return fn({
        workbook,
        async sync() {
          state.syncs++;
          state.beforeSync?.(state);
          for (const command of batch.splice(0)) command();
        },
      });
    },
  };
  return { api, state };
}

test('reads a single label, applies an explicit typed string and verifies the actual result', async () => {
  const { api, state } = excel();
  const label = await readExcel(api);
  assert.equal(label.target, "'Ventes ! 2026'!B2");
  assert.equal(label.text, state.value);
  assert.deepEqual(state.writes, []);
  assert.equal(await label.apply('01/02'), '01/02');
  assert.deepEqual(state.writes, [{ a1: 'B2', value: [[{ type: 'String', basicValue: '01/02' }]] }]);
  assert.deepEqual(state.reads, ['B2', 'B2', 'B2']);
  await assert.rejects(label.apply('Une autre proposition'), { message: 'changed' });
  assert.equal(state.writes.length, 1);
});

test('rejects rows, sheets and disjoint selections without requesting their contents', async () => {
  for (const scenario of [{ rows: 1048576 }, { columns: 16384 }, { badSelection: true }]) {
    const { api, state } = excel(scenario);
    await assert.rejects(readExcel(api), { message: 'selection' });
    assert.deepEqual(state.reads, []);
  }
  await assert.rejects(readExcel(null), { message: 'unsupported' });
  await assert.rejects(readExcel(excel({ type: 'Empty', value: '' }).api), { message: 'selection' });
});

test('never overwrites formulas, non-text values, links, special cells or protected sheets', async () => {
  for (const scenario of [
    { formula: '=A1' }, { type: 'Double', value: 42 }, { type: 'Boolean', value: true },
    { spill: true }, { array: true }, { display: 'Different label' }, { merged: true },
    { readOnly: true }, { protected: true }, { bookProtected: true }, { protected: undefined },
    { noMergeApi: true }, { link: { documentReference: 'A1' } }, { link: { address: 'https://example.org' } },
    { json: { type: 'String', basicValue: 'Chiffre annuel', properties: {} } },
    { json: { type: 'String', basicValue: 'Chiffre annuel', basicType: 'Error' } },
  ]) {
    await assert.rejects(readExcel(excel(scenario).api), { message: 'unsupported' });
    const { state, api } = excel();
    const label = await readExcel(api);
    Object.assign(state, scenario);
    await assert.rejects(label.apply('Reformulé'), { message: 'unsupported' });
    assert.deepEqual(state.writes, []);
  }
});

test('rejects dangerous input, hidden prefixes, deletion and truncation in both directions', async () => {
  const { api, state } = excel();
  const label = await readExcel(api);
  for (const value of [
    '', '   ', '\u200B', '=A1', ' \uFEFF+1', '\u200B@A1', ' -SUM()', "'=1", '＝1',
    '\uFE0F', '\u2028', '\uD800', 'Nom\n=A1', 'a'.repeat(2001), false, 1, null, undefined,
  ]) {
    await assert.rejects(label.apply(value), { message: 'unsupported' });
    await assert.rejects(readExcel(excel({ value }).api), { message: 'unsupported' });
  }
  assert.equal(await label.apply(label.text), label.text);
  assert.deepEqual(state.writes, []);
});

test('refuses stale selection, worksheet, workbook or text without touching another cell', async () => {
  for (const change of [
    { selection: 'B3' }, { rows: 2 }, { badSelection: true }, { id: '{recreated}' },
    { sheet: 'Renamed' }, { book: 'Other.xlsx' }, { value: 'Manually edited' },
  ]) {
    const { api, state } = excel();
    const label = await readExcel(api);
    Object.assign(state, change);
    await assert.rejects(label.apply('Reformulé'), { message: 'changed' });
    assert.deepEqual(state.writes, []);
  }
  const { api, state } = excel({ beforeSync(s) { if (s.syncs === 2) s.selection = 'B3'; } });
  await assert.rejects(readExcel(api), { message: 'changed' });
  assert.deepEqual(state.reads, ['B2']);
});

test('reports uncertain writes without retrying, disclosing host errors or rolling back', async () => {
  for (const onWrite of [
    () => {}, () => { throw new Error('confidential host details'); },
    s => { s.value = 'Changed by collaborator'; },
    s => { s.value = 'Reformulé'; s.formula = '=A1'; },
    s => { s.value = 'Reformulé'; s.selection = 'C4'; },
  ]) {
    const { api, state } = excel({ onWrite });
    const label = await readExcel(api);
    await assert.rejects(label.apply('Reformulé'), { message: 'verify' });
    assert.equal(state.writes.length, 1);
  }
});
