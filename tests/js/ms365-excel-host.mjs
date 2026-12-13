// A queued host. Excel.run contexts are disposable, the workbook outlives each context.
const nativeExcel = globalThis.Excel;
export function host(t) {
  const assert = {
    ok(condition, key) { if (!condition) throw new Error(key || 'invalid request'); },
    equal(a, b) { if (a !== b) throw new Error('unexpected value'); },
  };
  t?.after(() => { if (nativeExcel) globalThis.Excel = nativeExcel; else delete globalThis.Excel; });
  let serial = 0;
  const sheet = name => ({ name, id: 'sheet-' + ++serial, cells: new Map(), widths: new Map(), protected: false, visibility: 'Visible' });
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
        set formulas(data) { enqueue('formula', () => matrix((x, i, j) => { x.formula = data[i][j]; })); },
        calculate() {
          enqueue('calculate', () => {
            const target = cell(r, c, s);
            // Only our two fixed native operations. Never evaluate arbitrary formula text.
            if (c === 2) {
              matrix((x, i) => {
                const ref = /^=B(\d+)\/\$B\$(\d+)$/.exec(x.formula);
                assert.ok(ref && +ref[1] === r + i + 1);
                x.value = cell(r + i, 1, s).value / cell(+ref[2] - 1, 1, s).value;
                if (state.flatten) delete x.formula;
              });
              return;
            }
            const source = /^=SUM\(B(\d+):B(\d+)\)$/.exec(target.formula);
            assert.ok(source && +source[1] >= 1 && +source[1] <= +source[2] && +source[2] <= r);
            target.value = 0;
            for (let i = +source[1] - 1; i < +source[2]; i++) {
              const value = cell(i, 1, s).value;
              if (typeof value === 'number') target.value += value;
            }
            if (state.sumValue !== undefined) target.value = state.sumValue;
            if (state.flatten) delete target.formula;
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
      getSelectedRange: () => loadable(() => state.selection, { worksheet: proxy(state.active) }),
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
    return fn({ workbook, async sync() {
      const count = state.writes.length;
      for (const command of pending.splice(0)) command();
      if (state.writes.length !== count) state.afterWrite?.(state.active);
    } });
  }
  globalThis.Excel = { run };
  return { state, cell, active, sheet };
}

export function budgetHost(t) {
  const excel = host(t);
  const { active, cell, state } = excel;
  active.name = 'Budget';
  state.selection = { rowIndex: 8, columnIndex: 1, rowCount: 1, columnCount: 1 };
  ['Category', 'Amount (€)', '% du budget'].forEach((value, i) => { cell(0, i).value = value; });
  [20, 30, 100, 40, 40, 80, 10].forEach((value, i) => {
    cell(i + 1, 0).value = 'Item ' + (i + 1);
    cell(i + 1, 1).value = value;
    cell(i + 1, 1).number = '#,##0.00 "€"';
  });
  cell(8, 0).value = 'Total';
  Object.assign(cell(8, 1), { value: 320, formula: '=SUM(B2:B8)', number: '#,##0.00 "€"' });
  return excel;
}
