import assert from 'node:assert/strict';
import test from 'node:test';
import { budgetTable, sumExcel, budgetColumn } from '../../microsoft365/action-preview.js';
import { prepareExcel, prepareShares } from '../../microsoft365/excel-actions.js';
import { captureExcelTarget } from '../../microsoft365/excel-context.js';
import { host, budgetHost } from './ms365-excel-host.mjs';

const add = (name = 'Budget') => ({ op: 'add_sheet', name });
const table = (address = 'A1', rows = [['Poste', 'Euros'], ['A', 12], ['B', 8]], sheet = '') =>
  ({ op: 'write_table', sheet, address, rows });
const fmt = (address, style, sheet = '') => ({ op: 'format_range', sheet, address, style });
const sum = (address = 'B4', source = 'B2:B3', sheet = '') => ({ op: 'sum', sheet, address, source });

test('active worksheet edits are bound to the sheet and workbook at send time, even before preview', async t => {
  for (const change of [
    ({ state, sheet }) => { state.active = sheet('Original'); state.sheets.push(state.active); },
    ({ active }) => { active.name = 'Renamed'; },
    ({ state }) => { state.created++; },
    ({ state }) => { state.name = 'Other.xlsx'; },
    () => { host(t); },
  ]) {
    const h = host(t);
    const target = await captureExcelTarget();
    assert.equal(h.state.reads, 0);
    change(h);
    await assert.rejects(prepareExcel([table()], target), /^Error: changed$/);
    assert.deepEqual(h.state.writes, []);
  }
});

test('a new worksheet can follow a tab switch but never a workbook switch or failed capture', async t => {
  const { state, sheet } = host(t);
  const target = await captureExcelTarget();
  state.active = sheet('Other');
  state.sheets.push(state.active);
  await (await prepareExcel([add()], target))();
  assert.equal(state.active.name, 'Budget');
  state.created++;
  await assert.rejects(prepareExcel([add('More')], target), /^Error: changed$/);
  state.created = NaN;
  const unavailable = await captureExcelTarget();
  state.created = 1;
  await assert.rejects(prepareExcel([add('More')], unavailable), /^Error: unsupported$/);
  assert.equal(state.sheets.length, 3);
});

test('budget shares: only explicit, single-column requests take the local path', () => {
  for (const prompt of [
    'calcule le % du budget en colonne c', 'Peux-tu calculer le pourcentage du budget dans la colonne C ?',
    'Calcule les parts du budget en colonne C, stp.', 'Please calculate the budget percentage in column C.',
    'Show the % of the total budget in column C', 'Calculate the percentage of the budget in column C',
  ]) assert.equal(budgetColumn(prompt), 'C');
  for (const prompt of [
    'explique comment calculer le % du budget en colonne C', 'Ne calcule pas le % du budget en colonne C',
    'calcule le % du budget en colonne C et D', 'calcule le % du budget en colonne C et trie',
    'calcule le % du budget en colonne C2', 'do not calculate the budget % in column C',
    'calculate the budget % in column C using only rows 2 through 5', 'calculate a 5% increase in column C',
    'calculate the budget % in column B:C', 'calculate the budget %', 'format column C as a percent',
  ]) assert.equal(budgetColumn(prompt), undefined);
});

test('budget shares: B9 selected, 320 EUR total, approval writes only C2:C8 with live percent formulas', async t => {
  const { state, cell } = budgetHost(t);
  const result = await prepareShares('C');
  assert.deepEqual(state.writes, []);
  const { sheet, address, denominator, source } = result;
  assert.deepEqual({ sheet, address, denominator, source }, { sheet: 'Budget', address: 'C2:C8', denominator: 'B9', source: 'B2:B8' });
  assert.deepEqual(result.ratios, [0.0625, 0.09375, 0.3125, 0.125, 0.125, 0.25, 0.03125]);
  assert.equal(result.ratios.reduce((a, b) => a + b), 1);
  assert.equal(result.apply.revise, undefined);
  const values = result.ratios.slice();
  result.formulas[1] = '=0'; // A modified preview must not change the pinned write.
  result.ratios[1] = 0;
  await result.apply();
  assert.deepEqual(state.writes, ['formula', 'calculate', 'number']);
  values.forEach((value, i) => {
    assert.equal(cell(i + 1, 2).value, value);
    assert.equal(cell(i + 1, 2).formula, '=B' + (i + 2) + '/$B$9');
    assert.equal(cell(i + 1, 2).number, '0.00%');
  });
  assert.equal(cell(0, 2).value, '% du budget');
  assert.equal(cell(8, 2).value, '');
  assert.equal(cell(8, 1).formula, '=SUM(B2:B8)');
  await assert.rejects(result.apply(), { message: 'changed' });
  await assert.rejects(prepareShares('C'), { message: 'shareOccupied' });
  await assert.rejects(prepareExcel([{ op: 'shares', sheet: '', address: 'C2:C8', source }]), { message: 'invalid' });
});

test('budget shares: localized headers, absolute references and native formatted numbers remain usable', async t => {
  const { cell } = budgetHost(t);
  cell(0, 0).value = 'Catégorie';
  cell(0, 1).value = 'Montant (€)';
  cell(8, 1).formula = '=SUM($B$2:$B$8)';
  cell(1, 1).json = { basicType: 'Double', basicValue: 20, type: 'FormattedNumber', numberFormat: cell(1, 1).number };
  await (await prepareShares('C')).apply();
  assert.equal(cell(1, 2).value, 0.0625);
  assert.equal(cell(8, 1).formula, '=SUM($B$2:$B$8)');
});

test('budget shares: do not infer a table from a constant, incomplete, unbounded, unsafe or stale selection', async t => {
  for (const alter of [
    h => h.state.selection.rowCount = 1048576, h => h.state.selection.columnCount = 2,
    h => h.active.visibility = 'Hidden', h => h.state.readOnly = true, h => h.active.protected = true,
    h => delete h.cell(8, 1).formula, h => h.cell(8, 1).formula = '=SUM(B2:B7)',
    h => h.cell(8, 1).formula = '=SUM(B2:B8)+0', h => h.cell(8, 1).formula = '=SUM(A2:A8)',
    h => h.cell(8, 1).formula = '=SUM(Other!B2:B8)', h => h.cell(8, 1).value = 321,
    h => h.cell(0, 1).value = 'Date', h => h.cell(0, 2).value = 'Notes', h => h.cell(8, 0).value = 'Forecast',
    h => h.cell(4, 1).formula = '=40', h => h.cell(4, 1).value = '40', h => h.cell(3, 0).hidden = true,
    h => h.cell(2, 2).spill = true, h => h.cell(2, 2).merged = true, h => h.cell(1, 2).link = { address: 'private' },
  ]) {
    const h = budgetHost(t);
    alter(h);
    await assert.rejects(prepareShares('C'), /shareSelection|shareData/);
    assert.deepEqual(h.state.writes, []);
  }
  const { state, cell } = budgetHost(t);
  for (const col of ['A', 'B', 'D', 'C1', 'A:C']) await assert.rejects(prepareShares(col), { message: 'shareSelection' });
  for (let i = 1; i <= 8; ++i) cell(i, 1).value = 0;
  await assert.rejects(prepareShares('C'), { message: 'shareZero' });
  assert.deepEqual(state.writes, []);
});

test('budget shares: no overwrite, including zero, whitespace or an invisible formula', async t => {
  for (const change of [{ value: 0 }, { value: ' ' }, { formula: '=IF(1,"","")' }]) {
    const h = budgetHost(t);
    Object.assign(h.cell(4, 2), change);
    await assert.rejects(prepareShares('C'), { message: 'shareOccupied' });
    assert.deepEqual(h.state.writes, []);
  }
});

test('budget shares: a changed amount, total, header, label, selection or destination invalidates approval', async t => {
  for (const alter of [
    h => h.state.selection.rowIndex--, h => h.active.name = 'Copy', h => h.state.created++,
    h => h.cell(1, 1).value++, h => h.cell(8, 1).formula = '=SUM($B$2:$B$8)', h => h.cell(7, 2).value = 0,
    h => h.cell(0, 2).value = 'Notes', h => h.cell(7, 0).value = 'Edited', h => h.active.protected = true,
  ]) {
    const h = budgetHost(t);
    const { apply } = await prepareShares('C');
    alter(h);
    await assert.rejects(apply(), { message: 'changed' });
    await assert.rejects(apply(), { message: 'changed' });
    assert.deepEqual(h.state.writes, []);
  }
});

test('budget shares: a missing formula, display difference or partial write cannot report success or retry', async t => {
  for (const alter of [
    h => h.state.flatten = true, h => h.state.ignore = 'number', h => h.state.fail = 'number',
    h => h.state.afterWrite = () => { h.cell(2, 2).value = 0.09374999999999; },
  ]) {
    const h = budgetHost(t);
    const { apply } = await prepareShares('C');
    alter(h);
    await assert.rejects(apply(), { message: 'verify' });
    await assert.rejects(apply(), { message: 'changed' });
    assert.equal(h.state.writes.filter(op => op === 'formula').length, 1);
  }
});

// Standalone fixture, also exercised with the actual chat response from test_ms365_budget.py.
const groceries = 'Courses du mois';
const categories = ['Fruits et légumes', 'Épicerie', 'Produits laitiers', 'Pain'];
function monthlyBudget() {
  const expected = [
    add(groceries),
    table('A1', [['Catégorie', 'Montant (€)'], ...categories.map(name => [name, 0])], groceries),
    table('A6', [['Total']], groceries), sum('B6', 'B2:B5', groceries),
    fmt('A1:B1', 'header', groceries), fmt('B2:B6', 'currency', groceries),
    fmt('A6:B6', 'bold', groceries), fmt('A1:B6', 'autofit', groceries),
  ];
  if (!process.env.BIRD_TEST_BUDGET_ACTIONS) return expected;
  const actual = JSON.parse(process.env.BIRD_TEST_BUDGET_ACTIONS);
  assert.deepEqual(actual, expected);
  return actual;
}

test('monthly groceries: preview is inert, one approval writes eight steps and a live zero-valued total', async t => {
  const { active, cell, state } = host(t);
  cell(0, 0).value = 'Keep this cell';
  const actions = monthlyBudget();
  const apply = await prepareExcel(actions);
  assert.deepEqual(state.writes, []);
  assert.deepEqual(state.sheets, [active]);
  // Another response or a changed preview must not modify the approved amounts or sum range.
  actions[1].rows[1][1] = 900;
  actions[3].source = 'B1:B6';
  await apply();
  const s = state.active;
  assert.equal(s.name, groceries);
  assert.deepEqual(state.sheets, [active, s]);
  assert.equal(active.cells.size, 1);
  assert.equal(cell(0, 0).value, 'Keep this cell');
  assert.equal(s.cells.size, 12);
  for (const [i, label] of ['Catégorie', ...categories, 'Total'].entries()) {
    assert.equal(cell(i, 0, s).value, label);
    assert.equal(cell(i, 1, s).value, i ? 0 : 'Montant (€)');
    assert.equal(cell(i, 1, s).number, i ? '#,##0.00 "€"' : 'General');
    assert.equal(cell(i, 1, s).formula, i === 5 ? '=SUM(B2:B5)' : undefined);
    for (const j of [0, 1]) {
      assert.equal(cell(i, j, s).bold, i === 0 || i === 5);
      assert.equal(cell(i, j, s).fill, i === 0 ? '#153462' : '');
      assert.equal(s.widths.get(j), 82);
    }
  }
  assert.ok(state.reads >= 8, 'reread all native targets and the sum source');
  assert.equal(state.writes.filter(op => op === 'formula').length, 1);
  await assert.rejects(apply(), { message: 'changed' });
  // User changes the first and last amounts. Excel must sum both, excluding the label and the total.
  cell(1, 1, s).value = 18.75;
  cell(4, 1, s).value = 1.50;
  await Excel.run(async ctx => {
    ctx.workbook.worksheets.getActiveWorksheet().getRangeByIndexes(5, 1, 1, 1).calculate();
    await ctx.sync();
  });
  assert.equal(cell(5, 1, s).value, 20.25);
});

test('monthly groceries: changed workbook or newly occupied name cancels the whole proposal', async t => {
  for (const drift of [
    h => h.state.sheets.push(h.sheet(groceries.toUpperCase())),
    h => h.state.created++, h => h.state.active = h.sheet('Other'),
    h => h.state.protected = true, () => { globalThis.Excel = {}; },
  ]) {
    const h = host(t);
    const apply = await prepareExcel(monthlyBudget());
    drift(h);
    await assert.rejects(apply(), { message: 'changed' });
    assert.deepEqual(h.state.writes, []);
  }
});

test('monthly groceries: a static zero is not a verified formula and the write cannot be retried', async t => {
  const { state, cell } = host(t);
  state.flatten = true;
  const apply = await prepareExcel(monthlyBudget());
  await assert.rejects(apply(), { message: 'verify' });
  assert.equal(cell(5, 1, state.active).value, 0);
  assert.equal(cell(5, 1, state.active).formula, undefined);
  const writes = [...state.writes];
  await assert.rejects(apply(), { message: 'changed' });
  assert.deepEqual(state.writes, writes);
});

test('the preview preserves fractional cents and refunds without rounding each line', () => {
  assert.equal(sumExcel([0.01, 0.075]), 0.085);
  assert.equal(sumExcel([0.01, -0.015]), -0.005);
  assert.equal(sumExcel([0.1, 0.2, -0.3]), 0);
  assert.equal(sumExcel([1e12, 0.000001, -1e12]), 0.000001);
  assert.equal(sumExcel([0.1234567]), 0.1234567);
  assert.equal(sumExcel([1e-7, 1e-7]), 2e-7);
  assert.equal(sumExcel([0.01, 0.075, 1e-7, -1e-7]), 0.085);
  assert.equal(sumExcel([1e21, 0.01, -1e21]), 0.01);
});

test('only new budget lines with fractional cents get extra decimals, never the live sum', async t => {
  const { state, cell } = host(t);
  const actions = monthlyBudget();
  const values = [0.075, -0.015, 0.000001, 10.25];
  values.forEach((amount, i) => { actions[1].rows[i + 1][1] = amount; });
  const apply = await prepareExcel(actions);
  actions[1].rows[1][1] = 0;
  assert.deepEqual(state.writes, []);
  await apply();
  for (const [i, amount] of values.entries()) {
    const item = cell(i + 1, 1, state.active);
    assert.equal(item.value, amount);
    assert.equal(item.number, i === 3 ? '#,##0.00 "€"' : '#,##0.00#### "€"');
  }
  assert.equal(cell(5, 1, state.active).number, '#,##0.00 "€"');
  assert.equal(cell(5, 1, state.active).formula, '=SUM(B2:B5)');
});

test('a revised budget shows small rates without rounding them to zero and one two-decimal total', async t => {
  const { state, cell } = host(t);
  const actions = monthlyBudget();
  const apply = await prepareExcel(actions);
  const values = [4e-7, 0.123456789, 3.1e-22, -1.25];
  values.forEach((amount, i) => { actions[1].rows[i + 1][1] = amount; });
  apply.revise(actions);
  assert.deepEqual(state.writes, []);
  await apply();
  assert.deepEqual(values.map((_, i) => cell(i + 1, 1, state.active).value), values);
  assert.deepEqual(values.map((_, i) => cell(i + 1, 1, state.active).number), [
    '#,##0.00##### "€"', '#,##0.00####### "€"', '0.00############E+00 "€"', '#,##0.00 "€"',
  ]);
  assert.equal(cell(5, 1, state.active).number, '#,##0.00 "€"');
  assert.equal(cell(5, 1, state.active).formula, '=SUM(B2:B5)');
});

test('a correct sum cannot hide a changed sixth decimal or a missing rate format', async t => {
  for (const corrupt of [
    item => { item.value = 10_000_000.123457; },
    item => { item.number = '#,##0.00 "€"'; },
  ]) {
    const { state, cell } = host(t);
    const actions = monthlyBudget();
    actions[1].rows[1][1] = 10_000_000.123456;
    state.afterWrite = sheet => corrupt(cell(1, 1, sheet));
    const apply = await prepareExcel(actions);
    await assert.rejects(apply(), { message: 'verify' });
    assert.equal(cell(5, 1, state.active).value, 10_000_000.123456);
    await assert.rejects(apply(), { message: 'changed' });
    assert.equal(state.writes.filter(op => op === 'add').length, 1);
  }
});

test('ordinary currency formatting stays at two decimals even on similar tables or active sheets', async t => {
  for (const [i, j] of [[0, 1], [1, 0]]) {
    const numeric = monthlyBudget();
    numeric[1].rows[i][j] = 0;
    assert.equal(budgetTable(numeric), null);
  }
  const { cell, state } = host(t);
  const different = monthlyBudget();
  different[1].rows[1][1] = 0.075;
  different[2].rows[0][0] = 'Balance';
  await (await prepareExcel(different))();
  assert.equal(cell(1, 1, state.active).number, '#,##0.00 "€"');
  cell(8, 1, state.active).value = 0.075;
  await (await prepareExcel([fmt('B9', 'currency')]))();
  assert.equal(cell(8, 1, state.active).number, '#,##0.00 "€"');
});

test('an older host without BigInt can still sum the original numbers', () => {
  const saved = globalThis.BigInt;
  try {
    globalThis.BigInt = undefined;
    assert.equal(sumExcel([12.5, -3.125]), 9.375);
  } finally {
    globalThis.BigInt = saved;
  }
});

test('a live sum is not verified when Excel reports a different euro amount, even at large scales', async t => {
  for (const [amount, reported] of [
    [12_500_000_000, 12_500_000_000.01],
    [-12_500_000_000, -12_500_000_000.01],
    [2_000_000_000_002.50, 2_000_000_000_003.50],
    [10_000_000_000.004, 10_000_000_000.006], // under half a cent, but a visibly different total
  ]) {
    const { state, cell } = host(t);
    const actions = monthlyBudget();
    actions[1].rows[1][1] = amount;
    const apply = await prepareExcel(actions);
    state.sumValue = reported;
    await assert.rejects(apply(), { message: 'verify' });
    assert.equal(cell(5, 1, state.active).formula, '=SUM(B2:B5)');
    assert.equal(cell(5, 1, state.active).value, reported);
    const writes = [...state.writes];
    await assert.rejects(apply(), { message: 'changed' });
    assert.deepEqual(state.writes, writes);
  }
});

test('currency verification tolerates floating-point noise without relaxing numeric checks', async t => {
  for (const [a, b, reported] of [
    [0.1, 0.2, 0.1 + 0.2], [0.3, -0.30000000000000004, 0],
    [0.01, 0.075, 0.085], [0.01, -0.015, -0.005],
  ]) {
    const { state, cell } = host(t);
    cell(1, 1).value = a;
    cell(2, 1).value = b;
    state.sumValue = reported;
    const apply = await prepareExcel([sum(), fmt('B4', 'currency')]);
    await apply();
    assert.equal(cell(1, 1).value, a);
    assert.equal(cell(2, 1).value, b);
    assert.equal(cell(3, 1).value, reported);
    assert.equal(cell(3, 1).formula, '=SUM(B2:B3)');
  }
  const { state } = host(t);
  state.sumValue = 20.001; // same displayed cents but not a rounding error
  const apply = await prepareExcel([table(), sum(), fmt('B4', 'currency')]);
  await assert.rejects(apply(), { message: 'verify' });
});

test('monthly groceries: reject injected cells, circular totals, model shorthand and other Office hosts', async t => {
  const { state } = host(t);
  for (const corrupt of [
    a => a[1].rows[2][0] = "' ＝A1", a => a[1].rows[3][1] = '=1+2',
    a => a[2].rows[0].push(0), a => a[3].source = 'B2:B6', a => a[3].source = 'Other!B2:B5',
    a => a[7] = { op: 'append_text', text: 'X', style: 'body' },
    a => a[7] = { op: 'add_slide', title: 'X', body: 'Y', style: 'cover' },
    a => a.splice(0, a.length, { op: 'create_budget', name: groceries, headers: a[1].rows[0], rows: a[1].rows.slice(1) }),
  ]) {
    const actions = monthlyBudget();
    corrupt(actions);
    await assert.rejects(prepareExcel(actions), { message: 'invalid' });
  }
  assert.deepEqual(state.writes, []);
  assert.equal(state.reads, 0);
});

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

test('a changed source format must not be reported as a verified sum even when its stored value is unchanged', async t => {
  const { state, cell } = host(t);
  cell(1, 1).value = 0.32;
  cell(1, 1).number = '0.00%';
  cell(2, 1).value = 0.40;
  const apply = await prepareExcel([sum(), fmt('B4', 'percent')]);
  state.afterWrite = () => { cell(1, 1).number = '#,##0.00 "€"'; };
  await assert.rejects(apply(), { message: 'verify' });
  assert.equal(cell(1, 1).number, '#,##0.00 "€"');
  assert.equal(cell(3, 1).formula, '=SUM(B2:B3)');
  await assert.rejects(apply(), { message: 'changed' });
  assert.equal(state.writes.filter(op => op === 'formula').length, 1);
});

test('late changes to the first sheet, user data or formula never trigger automatic rollback or retry', async t => {
  for (const change of [
    h => h.cell(1, 1).value = 25,
    h => h.cell(2, 1).formula = '=2+2',
    h => h.cell(3, 1).formula = '=3+4',
    h => h.cell(1, 1).color = '#FA3C58',
    h => h.cell(2, 1).fill = '#D5B126',
    h => h.cell(1, 1).bold = true,
    h => h.state.sheets.splice(0, 1),
  ]) {
    const h = host(t);
    h.cell(1, 1).value = 3;
    h.cell(2, 1).value = 4;
    const apply = await prepareExcel([sum(), add('Suivi')]);
    h.state.afterWrite = () => change(h);
    await assert.rejects(apply(), { message: 'verify' });
    const written = h.state.writes.slice();
    await assert.rejects(apply(), { message: 'changed' });
    assert.deepEqual(h.state.writes, written);
  }
});

test('the approved formats may replace prior formats and fit an entire column', async t => {
  const { state, cell, active } = host(t);
  Object.assign(cell(1, 1), { value: 3, number: '0.00%' });
  Object.assign(cell(2, 1), { value: 4, number: '0.00%' });
  cell(0, 1).value = 'Prix';
  const apply = await prepareExcel([fmt('B1', 'header'), fmt('B2:B3', 'currency'), sum(),
    fmt('B4', 'bold'), fmt('B4', 'autofit')]);
  // A new sum in an empty cell can inherit its source format in Excel.
  state.afterWrite = () => { cell(3, 1).number = '#,##0.00 "€"'; };
  await apply();
  assert.equal(cell(1, 1).number, '#,##0.00 "€"');
  assert.equal(cell(0, 1).bold, true);
  assert.equal(active.widths.get(1), 82);
  assert.equal(state.writes.filter(op => op === 'formula').length, 1);
});

test('a removed target or an equal-value replacement formula before confirmation cancels the plan before writing', async t => {
  for (const change of [
    h => { h.state.active = h.sheet(h.active.name); h.state.sheets = [h.state.active]; },
    h => h.cell(1, 1).formula = '=6/2',
    h => h.cell(2, 1).number = '0.00%',
    h => h.cell(3, 1).formula = '=IF(0,0,"")',
  ]) {
    const h = host(t);
    h.cell(1, 1).value = 3;
    h.cell(2, 1).value = 4;
    const apply = await prepareExcel([sum(), fmt('B4', 'currency')]);
    change(h);
    await assert.rejects(apply(), { message: 'changed' });
    await assert.rejects(apply(), { message: 'changed' });
    assert.deepEqual(h.state.writes, []);
  }
});

test('budget edits recalculate totals, reject unsafe cells and keep the original addresses and workbook', async t => {
  const { state, cell } = host(t);
  const actions = monthlyBudget();
  const apply = await prepareExcel(actions);
  actions[1].rows[1][1] = 38.25;
  actions[1].rows[2][1] = 0.075;
  apply.revise(actions);
  for (const change of [
    p => {p[1].address = 'D1';}, p => {p[3].source = 'B2:B4';},
    p => {p[1].rows[1][0] = '=A3';}, p => {p[1].rows[1][1] = '10';},
  ]) {
    const next = structuredClone(actions);
    change(next);
    assert.throws(() => apply.revise(next));
  }
  assert.deepEqual(state.writes, []);
  await apply();
  assert.equal(cell(1, 1, state.active).value, 38.25);
  assert.equal(cell(2, 1, state.active).number, '#,##0.00#### "€"');
  assert.equal(cell(5, 1, state.active).formula, '=SUM(B2:B5)');
  assert.equal(cell(5, 1, state.active).value, 38.325);
  assert.throws(() => apply.revise(actions));
  const other = host(t);
  const pending = await prepareExcel(monthlyBudget());
  other.state.name = 'Other.xlsx';
  pending.revise(actions);
  await assert.rejects(pending(), {message:'changed'});
  assert.deepEqual(other.state.writes, []);
});
