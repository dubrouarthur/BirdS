import assert from 'node:assert/strict';
import test from 'node:test';
import { prepareExcel } from '../../microsoft365/excel-actions.js';

const nativeExcel = globalThis.Excel;
const add = (name = 'Budget') => ({ op: 'add_sheet', name });
const table = (address = 'A1', rows = [['Poste', 'Euros'], ['A', 12], ['B', 8]], sheet = '') =>
  ({ op: 'write_table', sheet, address, rows });
const fmt = (address, style, sheet = '') => ({ op: 'format_range', sheet, address, style });
const sum = (address = 'B4', source = 'B2:B3', sheet = '') => ({ op: 'sum', sheet, address, source });

// A queued host. Excel.run contexts are disposable, the workbook outlives each context.
function host(t) {
  t.after(() => { if (nativeExcel) globalThis.Excel = nativeExcel; else delete globalThis.Excel; });
  let serial = 0;
  const sheet = name => ({ name, id: 'sheet-' + ++serial, cells: new Map(), widths: new Map(), protected: false });
  const active = sheet('Original');
  const state = { name: 'Budget.xlsx', created: 1, protected: false, readOnly: false,
    active, sheets: [active], writes: [], reads: 0 };
  const cell = (r, c, s = active) => {
    const key = r + ':' + c;
    if (!s.cells.has(key)) s.cells.set(key, { value: '', bold: false, color: '#000000', fill: '',
      number: 'General', hidden: false });
    return s.cells.get(key);
  };
  function run(fn) {
    const pending = [];
    const enqueue = (op, action) => pending.push(() => {
      state.writes.push(op);
      if (state.fail === op) throw new Error('confidential host error');
      if (state.ignore !== op) action();
    });
    function loadable(read, api = {}) {
      api.load = fields => {
        pending.push(() => {
          const values = read();
          for (const field of fields.split(',')) {
            assert.ok(Object.hasOwn(values, field), field);
            api[field] = values[field];
          }
        });
        return api;
      };
      return api;
    }
    function range(s, r, c, h, w) {
      const matrix = cb => Array.from({ length: h }, (_, i) =>
        Array.from({ length: w }, (_, j) => cb(cell(r + i, c + j, s), i, j)));
      const some = prop => matrix(x => x[prop]).flat().some(Boolean);
      const type = x => x.value === '' ? 'Empty' : typeof x.value === 'number' ? 'Double' : 'String';
      const result = cb => {
        const temp = {};
        pending.push(() => { temp.value = cb(); });
        return temp;
      };
      const style = field => value => enqueue(field, () => matrix(x => { x[field] = value; }));
      const api = {
        load(keys) {
          pending.push(() => {
            state.reads++;
            const props = {
              values: matrix(x => x.value), valueTypes: matrix(x => x.type ?? type(x)),
              valuesAsJson: matrix(x => x.json ?? { type: type(x), basicValue: x.value }),
              formulas: matrix(x => x.formula ?? x.value), numberFormat: matrix(x => x.number),
              hasSpill: some('spill'), savedAsArray: some('array'),
            };
            for (const key of keys.split(',')) Object.defineProperty(api, key, {
              get: () => props[key], set: Object.getOwnPropertyDescriptor(api, key)?.set, configurable: true,
            });
          });
        },
        getMergedAreasOrNullObject() {
          const areas = {};
          pending.push(() => { areas.isNullObject = !some('merged'); });
          return areas;
        },
        getCellProperties(opts) {
          assert.ok(opts.hyperlink && opts.hidden && opts.format.font.bold && opts.format.fill.color);
          return result(() => matrix(x => ({ hyperlink: x.link, hidden: x.hidden, format: {
            font: { color: x.color, bold: x.bold }, fill: { color: x.fill, pattern: x.fill ? 'Solid' : 'None' },
          } })));
        },
        getColumnProperties(opts) {
          assert.ok(opts.format.columnWidth);
          return result(() => Array.from({ length: w }, (_, j) => ({ format: { columnWidth: s.widths.get(c + j) ?? 60 } })));
        },
        set valuesAsJson(data) {
          enqueue('table', () => matrix((x, i, j) => {
            const entry = data[i][j];
            assert.equal(entry.type, typeof entry.basicValue === 'string' ? 'String' : 'Double');
            x.value = entry.basicValue;
          }));
        },
        set numberFormat(data) { enqueue('number', () => matrix((x, i, j) => { x.number = data[i][j]; })); },
        set formulas(data) { enqueue('formula', () => { cell(r, c, s).formula = data[0][0]; }); },
        calculate() {
          enqueue('calculate', () => {
            const target = cell(r, c, s);
            assert.equal(target.formula, '=SUM(B2:B3)');
            target.value = cell(1, 1, s).value + cell(2, 1, s).value;
          });
        },
        format: {
          font: { set bold(v) { style('bold')(v); }, set color(v) { style('color')(v); } },
          fill: { set color(v) { style('fill')(v); } },
          autofitColumns() { enqueue('fit', () => { for (let j = c; j < c + w; j++) s.widths.set(j, state.fitWidth ?? 82); }); },
        },
      };
      return api;
    }
    function proxy(s) {
      return loadable(() => s, {
        protection: loadable(() => s),
        getRangeByIndexes: (...args) => range(s, ...args),
        activate() { enqueue('activate', () => { state.active = s; }); },
      });
    }
    const workbook = loadable(() => state, {
      properties: loadable(() => ({ creationDate: new Date(state.created) })),
      protection: loadable(() => state),
      worksheets: {
        getActiveWorksheet: () => proxy(state.active),
        getItem: id => proxy(state.sheets.find(s => s.id === id)),
        getItemOrNullObject(name) {
          const obj = {};
          pending.push(() => { obj.isNullObject = !state.sheets.some(s => s.name.toUpperCase() === name.toUpperCase()); });
          return obj;
        },
        add(name) {
          const s = sheet(name);
          enqueue('add', () => state.sheets.push(s));
          return proxy(s);
        },
      },
    });
    return fn({ workbook, async sync() { for (const command of pending.splice(0)) command(); } });
  }
  globalThis.Excel = { run };
  return { state, cell, active, sheet };
}

test('one approved batch creates, types, styles, sums, fits, activates and checks the first new sheet', async t => {
  const { state, cell } = host(t);
  const actions = [add(), table('A1', undefined, 'Budget'), fmt('A1:B1', 'header', 'Budget'),
    sum('B4', 'B2:B3', 'Budget'), fmt('B2:B4', 'currency', 'Budget'), fmt('A1:B4', 'autofit', 'Budget'),
    add('Suivi'), table('AZ10000', [['01/02']], 'Suivi')];
  const apply = await prepareExcel(actions);
  assert.deepEqual(state.writes, []);
  actions[1].rows[1][1] = 900; // callers cannot mutate the approved proposal
  await apply();
  assert.equal(state.active.name, 'Budget');
  assert.equal(cell(1, 1, state.active).value, 12);
  assert.equal(cell(3, 1, state.active).value, 20);
  assert.equal(cell(3, 1, state.active).formula, '=SUM(B2:B3)');
  assert.equal(cell(3, 1, state.active).number, '#,##0.00 "€"');
  assert.equal(cell(0, 0, state.active).bold, true);
  assert.equal(cell(0, 1, state.active).color, '#FFFFFF');
  assert.equal(cell(0, 1, state.active).fill, '#153462');
  assert.equal(state.active.widths.get(1), 82);
  assert.equal(cell(9999, 51, state.sheets[2]).value, '01/02');
  assert.ok(state.reads >= 7);
  await assert.rejects(apply(), { message: 'changed' });
});

test('active sheet supports mixed existing and new data, numeric source and verified styles', async t => {
  const { cell, state } = host(t);
  cell(1, 1).value = 0.25;
  const apply = await prepareExcel([table('B3', [[0.50]]), sum(), fmt('B4', 'bold'), fmt('B2:B4', 'percent')]);
  assert.deepEqual(state.writes, []);
  await apply();
  assert.equal(cell(3, 1).value, 0.75);
  assert.equal(cell(3, 1).bold, true);
  assert.equal(cell(1, 1).number, '0.00%');
  assert.equal(state.active.name, 'Original');
});

test('accepts 50×12 at the last legal address, including UTF-16 limits and signed numbers', async t => {
  const { cell, state } = host(t);
  const rows = Array.from({ length: 50 }, (_, i) => Array.from({ length: 12 }, (_, j) => -i - j));
  rows[0][0] = '🚲'.repeat(80);
  const apply = await prepareExcel([table('AO9951', rows)]);
  assert.deepEqual(state.writes, []);
  await apply();
  assert.equal(cell(9950, 40).value, rows[0][0]);
  assert.equal(cell(9999, 51).value, -60);
  assert.equal(cell(9949, 40).value, '');
});

test('an unsupported Excel host fails before adding a sheet, including a new-sheet-only plan', async t => {
  const { state } = host(t);
  const previous = globalThis.Office;
  t.after(() => { if (previous) globalThis.Office = previous; else delete globalThis.Office; });
  globalThis.Office = { context: { requirements: { isSetSupported: () => false } } };
  await assert.rejects(prepareExcel([add()]), { message: 'unsupported' });
  assert.deepEqual(state.writes, []);
});

test('malformed, overlapping, circular or unsafe actions never reach the host', async t => {
  const { state } = host(t);
  const bad = [
    [], Array(9).fill(add()), [null], [{ op: 'execute' }], [{ ...add(), unexpected: true }],
    [add('History')], [add('A：B')], [add('a/b')], [add("a'")], [add('🚲'.repeat(16))],
    [add(), add('BUDGET')], [table('A1', [[1]], 'Original')], [table('A1', [[1]], 'Budget'), add()],
    [table('BA1')], [table('A10001')], [table('A01')], [table('AZ10000')], [table('A1:B2')],
    [table('B1', [[1], [1, 2]])], [table('A1', [])], [table('A1', [Array(13).fill(1)])],
    [fmt('B3:A1', 'bold')], [fmt('A1:A51', 'bold')], [fmt('A1', 'run')], [fmt('A1:M2', 'percent')],
    [table(), table('B2')], [table(), sum('B2')], [sum('B2')], [sum(), table('B2')],
    [add(), sum('B4', 'B2:B3', 'Budget')], [table(), sum('C1', 'A1:A2')],
  ];
  for (const value of ['=1', "'=2", '\u200b+2', '-1', '＠SUM', '\u0000', '\u200B', '🚲'.repeat(81), NaN, Infinity, true, null]) {
    bad.push([table('A1', [[value]])]);
  }
  for (const actions of bad) await assert.rejects(prepareExcel(actions), { message: 'invalid' });
  assert.equal(state.reads, 0);
  assert.deepEqual(state.writes, []);
});

test('all active sheet targets checked before even adding a new sheet', async t => {
  for (const issue of [
    { value: 0 }, { value: ' ' }, { merged: true }, { hidden: true }, { array: true }, { spill: true },
    { formula: '=IF(1,"","")' }, { link: { address: 'https://example.org' } }, { link: { documentReference: 'A1' } },
    { type: 'Error' }, { json: { type: 'Empty', properties: {} } },
  ]) {
    const { state, cell } = host(t);
    Object.assign(cell(2, 1), issue);
    await assert.rejects(prepareExcel([add(), table()]), { message: 'unsupported' });
    assert.deepEqual(state.writes, []);
  }
  const { state, active, cell } = host(t);
  await assert.rejects(prepareExcel([add('ORIGINAL')]), { message: 'unsupported' });
  await assert.rejects(prepareExcel([sum()]), { message: 'unsupported' });
  cell(1, 1).value = 4;
  cell(1, 1).formula = '=2+2';
  await assert.rejects(prepareExcel([fmt('B2', 'bold')]), { message: 'unsupported' });
  active.protected = true;
  await assert.rejects(prepareExcel([table('D1')]), { message: 'unsupported' });
  assert.deepEqual(state.writes, []);
});

test('rechecks workbook, sheet, source, style, collisions, protection and late edits before mutations', async t => {
  for (const change of [
    h => h.state.name = 'Copy', h => h.state.created++, h => h.state.readOnly = true,
    h => h.state.protected = true, h => h.active.protected = true, h => h.active.name = 'Renamed',
    h => h.state.active = h.sheet('Different'), h => h.active.id = 'recreated', h => h.cell(1, 1).value++,
    h => h.cell(3, 1).value = 0, h => h.cell(3, 1).merged = true, h => h.cell(3, 1).bold = true,
    h => h.cell(1, 1).formula = '=1+2', h => h.state.sheets.push(h.sheet('Budget')),
  ]) {
    const h = host(t);
    h.cell(1, 1).value = 3;
    h.cell(2, 1).value = 4;
    const apply = await prepareExcel([add(), sum(), fmt('B4', 'header')]);
    change(h);
    await assert.rejects(apply(), { message: 'changed' });
    assert.deepEqual(h.state.writes, []);
  }
});

test('uncertain, partial or incorrect changes are not retried or mistaken for success', async t => {
  for (const failure of ['table', 'bold', 'fill', 'color', 'number', 'calculate', 'activate', 'exception']) {
    const { state } = host(t);
    const apply = await prepareExcel([add(), table(), fmt('A1:B1', 'header'), sum(), fmt('B4', 'currency')]);
    if (failure === 'exception') state.fail = 'number';
    else state.ignore = failure;
    await assert.rejects(apply(), { message: 'verify' });
    const count = state.writes.length;
    await assert.rejects(apply(), { message: 'changed' });
    assert.equal(state.writes.length, count);
  }
  const { state } = host(t);
  state.fitWidth = 0;
  const apply = await prepareExcel([fmt('B1:C3', 'autofit')]);
  await assert.rejects(apply(), { message: 'verify' });
});
