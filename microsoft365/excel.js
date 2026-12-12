// ExcelApi 1.16. Keep only the address, identifiers and original text between runs.
class Refusal extends Error {}

function requireLabel(text) {
  if (typeof text !== 'string' || text.length > 2000 ||
      /[\p{Cc}\p{Cs}\u2028\u2029\ufffc\ufffe\uffff]/u.test(text)) {
    throw new Refusal('unsupported');
  }
  const start = text.normalize('NFKC').replace(/^[\s\p{Cf}\p{Default_Ignorable_Code_Point}']+/u, '');
  if (!start || /^[=+\-@]/.test(start)) throw new Refusal('unsupported');
}

async function run(api, action, callback) {
  try {
    return await api.run(callback);
  } catch (error) {
    // Office errors can contain workbook data. Expose only the pilot's error codes.
    if (error instanceof Refusal) throw new Error(error.message);
    if (error?.code === 'InvalidSelection') {
      throw new Error(action === 'read' ? 'selection' : 'changed');
    }
    if (action === 'apply' && error?.code === 'ItemNotFound') throw new Error('changed');
    throw new Error('unsupported');
  }
}

function loadSelection(book) {
  const selected = book.getSelectedRange();
  selected.load('address,rowCount,columnCount');
  selected.worksheet.load('id,name');
  book.load('name,readOnly');
  book.protection.load('protected');
  return selected;
}

async function locate(ctx) {
  // Never load cell contents for an entire row, sheet or multiple selections.
  const book = ctx.workbook;
  const selected = loadSelection(book);
  await ctx.sync();
  const { address, rowCount, columnCount, worksheet } = selected;
  if (rowCount !== 1 || columnCount !== 1) throw new Refusal('selection');
  if (![book.name, worksheet.id, worksheet.name, address].every(v => typeof v === 'string' && v) ||
      !/^.+!\$?[A-Z]{1,3}\$?[1-9]\d{0,6}$/i.test(address)) {
    throw new Refusal('unsupported');
  }
  return { book: book.name, id: worksheet.id, sheet: worksheet.name, address };
}

async function inspect(ctx, target) {
  const book = ctx.workbook;
  const selected = loadSelection(book);
  // Always address a fixed cell by sheet ID, even if the user moves the cursor.
  const sheet = book.worksheets.getItem(target.id);
  sheet.load('id,name');
  sheet.protection.load('protected');
  const cell = sheet.getRange(target.address.slice(target.address.lastIndexOf('!') + 1));
  cell.load('address,values,text,formulas,valueTypes,valuesAsJson,hasSpill,savedAsArray,hyperlink');
  const merged = cell.getMergedAreasOrNullObject();
  await ctx.sync();
  if (book.name !== target.book || sheet.id !== target.id || sheet.name !== target.sheet ||
      selected.worksheet.id !== target.id || selected.worksheet.name !== target.sheet ||
      selected.rowCount !== 1 || selected.columnCount !== 1 ||
      selected.address !== target.address || cell.address !== target.address) {
    throw new Refusal('changed');
  }
  if (book.readOnly !== false || book.protection.protected !== false ||
      sheet.protection.protected !== false || merged.isNullObject !== true ||
      cell.hasSpill !== false || cell.savedAsArray !== false ||
      cell.hyperlink?.address || cell.hyperlink?.documentReference) {
    throw new Refusal('unsupported');
  }
  const text = cell.values[0][0];
  const value = cell.valuesAsJson[0][0];
  if (cell.valueTypes[0][0] === 'Empty') throw new Refusal('selection');
  if (cell.valueTypes[0][0] !== 'String' || cell.formulas[0][0] !== text ||
      cell.text[0][0] !== text || value.type !== 'String' || value.basicValue !== text ||
      (value.basicType !== undefined && value.basicType !== 'String') ||
      Object.keys(value).some(key => !['type', 'basicValue', 'basicType'].includes(key))) {
    throw new Refusal('unsupported');
  }
  requireLabel(text);
  return { cell, text };
}

export async function readExcel(api = globalThis.Excel) {
  const { target, text } = await run(api, 'read', async ctx => {
    const target = await locate(ctx);
    const { text } = await inspect(ctx, target);
    return { target, text };
  });
  return {
    text,
    target: target.address,
    async apply(proposedText) {
      requireLabel(proposedText);
      return run(api, 'apply', async ctx => {
        const current = await inspect(ctx, target);
        if (current.text !== text) throw new Refusal('changed');
        if (text === proposedText) return text;
        try {
          // A typed string prevents automatic interpretation as a date or number.
          current.cell.valuesAsJson = [[{ type: 'String', basicValue: proposedText }]];
          await ctx.sync();
          const after = await inspect(ctx, target);
          if (after.text !== proposedText) throw new Refusal('verify');
          return after.text;
        } catch {
          // An uncertain write is never silently retried or rolled back over another edit.
          throw new Refusal('verify');
        }
      });
    },
  };
}
