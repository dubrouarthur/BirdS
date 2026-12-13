// ExcelApi 1.16. Plans contain data and fixed operations only, never executable model output.
import { budgetTable, rateDecimals, revisionScope, sumExcel } from './action-preview.js';

const formats = { currency: '#,##0.00 "€"', percent: '0.00%' };
const navy = '#153462';
const white = '#FFFFFF';
const badChars = /[\p{Cc}\p{Cs}\u2028\u2029\ufffc\ufffe\uffff]/u;

function check(ok) {
  if (!ok) throw new Error('invalid');
}

function literal(value) {
  if (typeof value === 'number') return Number.isFinite(value);
  if (typeof value !== 'string' || value.length > 160 || badChars.test(value)) return false;
  const first = value.normalize('NFKC').replace(/^[\s\p{Cf}\p{Default_Ignorable_Code_Point}']+/u, '');
  return first.length > 0 && !/^[=+\-@]/.test(first);
}

function point(address) {
  const m = /^(A?[A-Z])([1-9]\d{0,4})$/.exec(address);
  check(m && Number(m[2]) <= 10000);
  return [Number(m[2]) - 1, (m[1].length - 1) * 26 + m[1].charCodeAt(m[1].length - 1) - 65];
}

function area(sheet, address, op) {
  check(typeof address === 'string');
  const parts = address.split(':');
  check(parts.length === 1 || (parts.length === 2 && op === 'range'));
  const [r, c] = point(parts[0]);
  const [endR, endC] = point(parts.at(-1));
  const height = Array.isArray(op) ? op.length : endR - r + 1;
  const width = Array.isArray(op) ? op[0].length : endC - c + 1;
  check(height > 0 && height <= 50 && width > 0 && width <= 12 && r + height <= 10000 && c + width <= 52);
  return { sheet, r, c, height, width };
}

function each(box, fn) {
  for (let i = 0; i < box.height; i++) {
    for (let j = 0; j < box.width; j++) fn(box.sheet + '\0' + (box.r + i) + ':' + (box.c + j), i, j);
  }
}

function compile(actions) {
  check(Array.isArray(actions) && actions.length >= 1 && actions.length <= 8);
  const names = [], steps = [], boxes = [], written = new Map();
  for (const action of actions) {
    const { op, name, sheet, address, source, style, rows } = action;
    if (op === 'add_sheet') {
      check(Object.keys(action).length === 2 && typeof name === 'string' && name.trim() && name.length <= 31 &&
        !badChars.test(name));
      const key = name.normalize('NFKC').toUpperCase();
      check(!/^[\s']|[\s']$|[\\/?*\[\]:]/u.test(key) && key !== 'HISTORY' &&
        !names.some(n => n.normalize('NFKC').toUpperCase() === key));
      names.push(name);
      continue;
    }
    check(Object.keys(action).length === 4 && (sheet === '' || names.includes(sheet)));
    let box, input, data;
    if (op === 'write_table') {
      check(Array.isArray(rows) && rows.length && rows.length <= 50);
      data = Array.from(rows, row => {
        check(Array.isArray(row) && row.length === rows[0].length && row.length && row.length <= 12);
        const values = Array.from(row);
        check(values.every(literal));
        return values;
      });
      box = area(sheet, address, data);
    } else if (op === 'sum') {
      box = area(sheet, address);
      input = area(sheet, source, 'range');
      each(input, key => {
        check(written.has(key) ? written.get(key) : !sheet);
        written.set(key, true);
      });
      boxes.push(input);
    } else {
      check(op === 'format_range' && ['bold', 'header', 'currency', 'percent', 'autofit'].includes(style));
      box = area(sheet, address, 'range');
    }
    if (op !== 'format_range') each(box, (key, i, j) => {
      check(!written.has(key));
      written.set(key, op === 'sum' || typeof data[i][j] === 'number');
    });
    boxes.push(box);
    steps.push({ op, box, input, source, style, data });
  }
  // Keep the approved display formats together with the copied values. Only
  // input rows of a new budget can need more decimals than its total.
  const budget = budgetTable(actions);
  for (const step of steps) {
    const format = formats[step.style];
    if (!format) continue;
    step.numbers = Array.from({ length: step.box.height }, (_, i) => {
      const digits = rateDecimals(budget?.rows[i + 1]?.[1]);
      const display = digits === null ? '0.00############E+00 "€"' :
        digits > 2 ? '#,##0.00' + '#'.repeat(Math.max(6, digits) - 2) + ' "€"' : format;
      return Array(step.box.width).fill(display);
    });
  }
  return { names, steps, boxes };
}

function range(sheets, box) {
  return sheets.get(box.sheet).getRangeByIndexes(box.r, box.c, box.height, box.width);
}

function scan(cells, box, r) {
  r.load('values,valueTypes,valuesAsJson,formulas,numberFormat,hasSpill,savedAsArray');
  const merges = r.getMergedAreasOrNullObject();
  // A range-level hyperlink check misses a single link among plain cells.
  const properties = r.getCellProperties({ hyperlink: true, hidden: true,
    format: { font: { bold: true, color: true }, fill: { color: true, pattern: true } } });
  const columns = r.getColumnProperties({ format: { columnWidth: true } });
  return () => {
    check(merges.isNullObject === true && r.hasSpill === false && r.savedAsArray === false);
    each(box, (key, i, j) => {
      const value = r.values[i][j], data = r.valuesAsJson[i][j], type = r.valueTypes[i][j];
      const { hyperlink, hidden, format } = properties.value[i][j];
      const width = columns.value[j].format.columnWidth;
      check(hidden === false && !hyperlink?.address && !hyperlink?.documentReference && Number.isFinite(width) && width > 0);
      check(typeof format.font.bold === 'boolean' && typeof r.numberFormat[i][j] === 'string');
      check(Object.keys(data).every(k => ['type', 'basicValue', 'basicType', 'numberFormat'].includes(k)));
      const empty = type === 'Empty' && data.type === 'Empty' && value === '' &&
        (data.basicValue === undefined || data.basicValue === '');
      check(empty || (data.basicValue === value &&
        ((data.type === 'String' && type === 'String' && typeof value === 'string') ||
         ((data.type === 'Double' || (data.type === 'FormattedNumber' && data.numberFormat === r.numberFormat[i][j])) &&
          ['Double', 'Integer'].includes(type) && Number.isFinite(value)))));
      cells.set(key, { value, type, formula: r.formulas[i][j], number: r.numberFormat[i][j],
        bold: format.font.bold, color: format.font.color?.toUpperCase(), fill: format.fill.color?.toUpperCase(),
        pattern: format.fill.pattern, width });
    });
  };
}

// Read the selection's shape before touching any formula. A whole column or
// a disjoint selection must never cause an unbounded workbook read.
function selectedCell(book) {
  const selected = book.getSelectedRange();
  selected.load('rowIndex,columnIndex,rowCount,columnCount');
  selected.worksheet.load('id,visibility');
  return () => {
    const { rowIndex: r, columnIndex: c, rowCount, columnCount, worksheet } = selected;
    check(rowCount === 1 && columnCount === 1 && worksheet.visibility === 'Visible' && worksheet.id);
    check(Number.isInteger(r) && r >= 2 && r < 10000 && Number.isInteger(c) && c > 0 && c < 51);
    return { r, c, id: worksheet.id };
  };
}

class TargetChanged extends Error {}

async function inspect(ctx, plan, {previous, added, requested} = {}) {
  const book = ctx.workbook, sheets = book.worksheets;
  const selected = plan.anchor && selectedCell(book);
  const current = sheets.getActiveWorksheet();
  // Only edits on the active worksheet depend on it. A new worksheet can be
  // created after switching tabs, but never in a different workbook.
  const original = requested && plan.boxes.some(box => !box.sheet) ? requested : null;
  const pin = previous || original;
  const active = pin ? sheets.getItem(pin.id) : current;
  const targets = new Map([['', active], ...(added || [])]);
  book.load('name,readOnly');
  book.properties.load('creationDate');
  book.protection.load('protected');
  current.load('id,name');
  for (const sheet of targets.values()) {
    sheet.load('id,name');
    sheet.protection.load('protected');
  }
  const conflicts = added ? [] : plan.names.map(name => sheets.getItemOrNullObject(name));
  const cells = new Map();
  const scans = plan.boxes.filter(box => targets.has(box.sheet)).map(box => scan(cells, box, range(targets, box)));
  await ctx.sync();
  const created = book.properties.creationDate.getTime();
  if ((requested && (book.name !== requested.book || created !== requested.created)) ||
      (original && (current.id !== original.id || current.name !== original.sheet))) throw new TargetChanged();
  check(book.name && Number.isFinite(created) && book.readOnly === false && book.protection.protected === false);
  check(conflicts.every(s => s.isNullObject === true));
  for (const [name, sheet] of targets) {
    check(sheet.id && sheet.name && (!name || name === sheet.name) && sheet.protection.protected === false);
  }
  const visible = targets.get(added && plan.names.length ? plan.names[0] : '');
  check(current.id === visible.id && current.name === visible.name);
  if (selected) {
    const { r, c, id } = selected();
    check(r === plan.anchor.r && c === plan.anchor.c && id === plan.anchor.id && id === current.id);
  }
  for (const read of scans) read();
  const identity = JSON.stringify([book.name, created, active.id, active.name]);
  if (previous) check(previous.identity === identity);
  return { id: active.id, identity, cells, targets };
}

// Simulate the plan before approval, including references to earlier writes on new sheets.
function project(plan, cells) {
  const expected = new Map();
  for (const [key, cell] of cells) {
    check(cell.formula === cell.value && (cell.type !== 'String' || literal(cell.value)));
    expected.set(key, { value: cell.value, type: cell.type });
  }
  for (const { op, box, input, source, data, style, numbers } of plan.steps) {
    const values = [];
    if (input) each(input, key => {
      const n = expected.get(key)?.value;
      check(Number.isFinite(n));
      values.push(n);
    });
    const total = input ? sumExcel(values) : 0;
    check(Number.isFinite(total));
    each(box, (key, i, j) => {
      const cell = expected.get(key) || { value: '', type: 'Empty' };
      if (op === 'format_range') {
        if (style === 'header') Object.assign(cell, { bold: true, color: white, fill: navy });
        if (style === 'bold') cell.bold = true;
        if (numbers) {
          check(!cell.number || cell.number === numbers[i][j]);
          cell.number = numbers[i][j];
        }
      } else {
        check(cell.type === 'Empty');
        cell.value = input ? total : data[i][j];
        cell.type = typeof cell.value === 'number' ? 'Double' : 'String';
        if (input) cell.formula = '=SUM(' + source + ')';
      }
      expected.set(key, cell);
    });
  }
  // A changed number format can turn 32% into €0.32 without changing the raw
  // value. Preserve existing cells' styles unless this plan changes them.
  // Newly populated cells can inherit formatting, and autofit affects entire columns.
  for (const [key, original] of cells) {
    if (original.type === 'Empty') continue;
    const cell = expected.get(key);
    cell.number ??= original.number;
    cell.bold ??= original.bold;
    if (cell.fill === undefined) {
      cell.color = original.color;
      cell.fill = original.fill;
      cell.pattern = original.pattern;
    }
  }
  return expected;
}

function write(ctx, plan, targets) {
  const added = new Map();
  for (const name of plan.names) {
    const sheet = ctx.workbook.worksheets.add(name);
    added.set(name, sheet);
    targets.set(name, sheet);
  }
  for (const { op, box, source, style, data, numbers, formulas } of plan.steps) {
    const r = range(targets, box);
    if (op === 'write_table') {
      r.valuesAsJson = data.map(row => row.map(basicValue => ({
        type: typeof basicValue === 'number' ? 'Double' : 'String', basicValue,
      })));
    } else if (op === 'sum' || op === 'shares') {
      r.formulas = op === 'sum' ? [['=SUM(' + source + ')']] : formulas;
      r.calculate();
    } else if (style === 'autofit') r.format.autofitColumns();
    else if (numbers) r.numberFormat = numbers;
    else {
      r.format.font.bold = true;
      if (style === 'header') {
        r.format.fill.color = navy;
        r.format.font.color = white;
      }
    }
  }
  if (plan.names.length) added.get(plan.names[0]).activate();
  return added;
}

function verify(expected, cells) {
  for (const [key, { value, type, formula, ...style }] of expected) {
    const actual = cells.get(key);
    check(actual.type === type || (type === 'Double' && actual.type === 'Integer'));
    if (formula) {
      check(actual.formula === formula && Math.abs(actual.value - value) <= 1e-12 * Math.max(1, Math.abs(value)));
      // The relative tolerance alone can hide whole euros in a large budget.
      // Check the cents shown in the pane too, ignoring the sign of rounded zero.
      if (actual.number === formats.currency && actual.value !== value) {
        const euros = new Intl.NumberFormat('en', { style: 'currency', currency: 'EUR', signDisplay: 'exceptZero' });
        check(euros.format(actual.value) === euros.format(value));
      }
      if (actual.number === formats.percent && actual.value !== value) {
        const percent = new Intl.NumberFormat('en', { style: 'percent', minimumFractionDigits: 2, maximumFractionDigits: 2 });
        check(percent.format(actual.value) === percent.format(value));
      }
    } else check(actual.value === value && actual.formula === value);
    for (const [prop, wanted] of Object.entries(style)) check(actual[prop] === wanted);
  }
}

// Local, single-purpose operation. The agent's plan compiler accepts neither
// "shares" nor arbitrary formulas. Only a pinned, adjacent SUM supplies references.
export async function prepareShares(column) {
  const api = globalThis.Excel;
  const requirements = globalThis.Office?.context?.requirements;
  if (requirements && !requirements.isSetSupported('ExcelApi', '1.16')) throw new Error('version');
  let issue = 'shareSelection';
  try {
    return await api.run(async ctx => {
      const book = ctx.workbook;
      const selection = selectedCell(book);
      await ctx.sync();
      const anchor = selection();
      const { r, c } = anchor;
      check(typeof column === 'string' && /^A?[A-Z]$/.test(column) && point(column + '1')[1] === c + 1);
      const total = book.worksheets.getItem(anchor.id).getRangeByIndexes(r, c, 1, 1);
      total.load('formulas');
      await ctx.sync();
      const formula = total.formulas[0][0];
      const match = /^=(?:SUM|SOMME)\(\s*\$?(A?[A-Z])\$?([1-9]\d{0,4})\s*:\s*\$?\1\$?([1-9]\d{0,4})\s*\)$/i.exec(formula);
      check(match);
      const col = match[1].toUpperCase(), first = Number(match[2]);
      const source = col + first + ':' + col + r, address = column + first + ':' + column + r;
      const denominator = col + (r + 1);
      check(first >= 2 && Number(match[3]) === r && point(col + first)[1] === c);
      const target = area('', address, 'range');
      const plan = { anchor, names: [], boxes: [
        { sheet: '', r: first - 2, c: c - 1, height: 1, width: 3 },
        { sheet: '', r: first - 1, c: c - 1, height: target.height, width: 3 },
        { sheet: '', r, c: c - 1, height: 1, width: 2 },
      ] };
      issue = 'shareData';
      const { id, identity, cells, targets } = await inspect(ctx, plan);
      const key = (i, j) => '\0' + i + ':' + j;
      const read = (i, j) => cells.get(key(i, j));
      const label = (i, j) => String(read(i, j).value).normalize('NFKC').trim();
      const header = first - 2;
      check(/^(?:categor(?:y|ies)|(?:cat[ée]gorie|poste|item|expense|d[ée]pense)s?)$/i.test(label(header, c - 1)));
      check(/^(?:amount|montant|budget|cost|coût|euros?)(?:\s*\(?(?:€|eur|\$|usd|gbp|£)\)?)?$/i.test(label(header, c)));
      check(/^total(?: général| budget)?$/i.test(label(r, c - 1)));
      check(/^(?:%|% (?:du )?(?:budget|total)|% of (?:the )?(?:budget|total)|budget %|pourcentage(?: du budget)?|percentage)?$/i.test(label(header, c + 1)));
      const sum = read(r, c);
      check(sum.formula === formula && Number.isFinite(sum.value));
      const amounts = [], formulas = [];
      for (let i = first - 1; i < r; ++i) {
        const dest = read(i, c + 1);
        if (dest.type !== 'Empty' || dest.formula !== '') throw new Error('shareOccupied');
        const amount = read(i, c).value;
        check(typeof read(i, c - 1).value === 'string' && label(i, c - 1) && Number.isFinite(amount));
        amounts.push(amount);
        formulas.push('=' + col + (i + 1) + '/$' + col + '$' + (r + 1));
      }
      const value = sumExcel(amounts);
      check(Number.isFinite(value) && Math.abs(sum.value - value) <= 1e-12 * Math.abs(value));
      if (!value || !sum.value) throw new Error('shareZero');
      const ratios = amounts.map(amount => amount / sum.value);
      check(ratios.every(Number.isFinite));
      const inputs = new Map(cells);
      inputs.delete(key(r, c));
      const expected = project({ steps: [] }, inputs);
      expected.set(key(r, c), sum);
      ratios.forEach((value, i) => expected.set(key(i + first - 1, c + 1),
        { value, type: 'Double', formula: formulas[i], number: formats.percent }));
      plan.steps = [
        { op: 'shares', box: target, formulas: formulas.map(f => [f]) },
        { op: 'format_range', box: target, numbers: formulas.map(() => [formats.percent]) },
      ];
      const before = { id, identity, snapshot: JSON.stringify([...cells]), expected };
      const apply = oneShot(api, before, plan);
      return { apply, sheet: targets.get('').name, address, source, denominator, formulas, ratios };
    });
  } catch (e) {
    throw new Error(['shareZero', 'shareOccupied'].includes(e?.message) ? e.message : issue);
  }
}

export async function prepareExcel(actions, requested) {
  let plan, before;
  try { plan = compile(actions); } catch { throw new Error('invalid'); }
  const sameScope = revisionScope(actions);
  const api = globalThis.Excel;
  if (requested === null) throw new Error('unsupported');
  if (requested && requested.api !== api) throw new Error('changed');
  try {
    const requirements = globalThis.Office?.context?.requirements;
    if (requirements) check(requirements.isSetSupported('ExcelApi', '1.16'));
    before = await api.run(async ctx => {
      const { id, identity, cells } = await inspect(ctx, plan, { requested });
      return { id, identity, snapshot: JSON.stringify([...cells]), expected: project(plan, cells) };
    });
  } catch (e) { throw new Error(e instanceof TargetChanged ? 'changed' : 'unsupported'); }
  return oneShot(api, before, plan, sameScope);
}

function oneShot(api, before, plan, sameScope) {
  let used = false;
  const apply = async () => {
    if (used || globalThis.Excel !== api) throw new Error('changed');
    used = true;
    let writing = false;
    try {
      await api.run(async ctx => {
        const state = await inspect(ctx, plan, { previous: before });
        check(before.snapshot === JSON.stringify([...state.cells]));
        // Office.js does not offer a conditional transaction. Never retry a possibly partial batch.
        writing = true;
        const added = write(ctx, plan, state.targets);
        await ctx.sync();
        const after = await inspect(ctx, plan, { previous: before, added });
        verify(before.expected, after.cells);
      });
    } catch { throw new Error(writing ? 'verify' : 'changed'); }
  };
  if (sameScope) apply.revise = next => {
    if (used) throw new Error('changed');
    const updated = compile(next);
    sameScope(next);
    before.expected = project(updated, new Map(JSON.parse(before.snapshot)));
    plan = updated;
  };
  return apply;
}
