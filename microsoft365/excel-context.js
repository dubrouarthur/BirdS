// Only the explicitly selected rectangle can leave the task pane. Its identity
// is local to this instance and lives no longer than the immutable snapshot.
const identities = new WeakMap();
class Refusal extends Error {}

// Remember where the user sent the message, before waiting for a model.
// No cell or selection is read here. Keep this identity out of the request.
export async function captureExcelTarget(snapshot) {
  // An attached selection was just verified. Do not query another active
  // worksheet between that check and sending the approved snapshot.
  if (snapshot) return identities.get(snapshot)?.scope ?? null;
  const api = globalThis.Excel;
  try {
    return await api.run(async ctx => {
      const book = ctx.workbook, sheet = book.worksheets.getActiveWorksheet();
      book.load("name");
      book.properties.load("creationDate");
      sheet.load("id,name");
      await ctx.sync();
      const created = book.properties.creationDate.getTime();
      if (!book.name || !sheet.id || !sheet.name || !Number.isFinite(created)) return null;
      return Object.freeze({ api, book: book.name, created, id: sheet.id, sheet: sheet.name });
    });
  } catch {
    // A conversational reply can still be displayed. A write needs a known target.
    return null;
  }
}

function a1(row, column) {
  let letters = "";
  for (let i = column + 1; i; i = Math.floor((i - 1) / 26)) {
    letters = String.fromCharCode(65 + (i - 1) % 26) + letters;
  }
  return letters + (row + 1);
}

function visible(range) {
  // Mixed visible/hidden rows and columns return null, not true.
  if (range.worksheet.visibility !== "Visible" || range.hidden !== false ||
      range.rowHidden !== false || range.columnHidden !== false) throw new Refusal("hidden");
}

function selection(book) {
  // getSelectedRange rejects a selection made of several disjoint areas.
  const range = book.getSelectedRange();
  range.load("address,rowCount,columnCount,rowIndex,columnIndex,hidden,rowHidden,columnHidden");
  range.worksheet.load("id,name,visibility");
  book.load("name");
  book.properties.load("creationDate");
  return () => {
    const { address, rowCount: rows, columnCount: cols, rowIndex: r, columnIndex: c, worksheet } = range;
    const created = book.properties.creationDate.getTime();
    if (![rows, cols, r, c].every(Number.isSafeInteger) || rows < 1 || cols < 1 || r < 0 || c < 0 ||
        ![address, worksheet.id, worksheet.name, book.name].every(v => typeof v === "string" && v) ||
        !Number.isFinite(created)) throw new Refusal("unsupported");
    if (rows * cols > 100 || address.length > 160) throw new Refusal("large");
    const bang = address.lastIndexOf("!");
    const sheet = address.slice(0, bang);
    const ref = address.slice(bang + 1).replaceAll("$", "");
    const first = a1(r, c), last = a1(r + rows - 1, c + cols - 1);
    if (r + rows > 1048576 || c + cols > 16384 || bang < 1 || /[\p{C}\u2028\u2029\ufffc]/u.test(address) ||
        (sheet !== worksheet.name && sheet !== "'" + worksheet.name.replaceAll("'", "''") + "'") ||
        (ref !== first + ":" + last && !(first === last && ref === first))) {
      throw new Refusal("unsupported");
    }
    visible(range);
    const id = worksheet.id;
    const key = JSON.stringify([book.name, created, id, worksheet.name, address, r, c, rows, cols]);
    return { key, id, address, r, c, rows, cols, book: book.name, created, sheet: worksheet.name };
  };
}

function displayed(view, target) {
  if (view.rowCount !== target.rows || view.columnCount !== target.cols) throw new Refusal("hidden");
  if (!Array.isArray(view.text) || view.text.length !== target.rows) throw new Refusal("unsupported");
  let length = 0;
  const values = Array.from(view.text, row => {
    if (!Array.isArray(row) || row.length !== target.cols) throw new Refusal("unsupported");
    return Object.freeze(Array.from(row, value => {
      if (typeof value !== "string") throw new Refusal("unsupported");
      length += value.length;
      if (length > 6000) throw new Refusal("large");
      // Reject formula-like display text too, including array formulas and
      // workbooks opened in Show Formulas mode. Never request the formula field.
      if (/^[\s\p{Cf}\p{Default_Ignorable_Code_Point}']*(?:\{\s*)?=/u.test(value.normalize("NFKC")) ||
          /\p{C}/u.test(value.replace(/[\r\n\t]/g, ""))) throw new Refusal("unsupported");
      return value;
    }));
  });
  return Object.freeze(values);
}

async function read(api, expected) {
  return api.run(async ctx => {
    const book = ctx.workbook;
    const first = selection(book);
    await ctx.sync();
    const target = first();
    if (expected && expected !== target.key) throw new Refusal("unsupported");

    // Pin a bounded range to its sheet. Moving to a whole column during sync
    // cannot widen the read, and a filter applied meanwhile excludes hidden rows.
    const pinned = book.worksheets.getItem(target.id)
      .getRangeByIndexes(target.r, target.c, target.rows, target.cols);
    pinned.load("address,hidden,rowHidden,columnHidden");
    pinned.worksheet.load("id,visibility");
    const view = pinned.getVisibleView();
    view.load("rowCount,columnCount,text");
    const latest = selection(book);
    await ctx.sync();
    if (latest().key !== target.key || pinned.worksheet.id !== target.id || pinned.address !== target.address) {
      throw new Refusal("unsupported");
    }
    visible(pinned);
    return { target, values: displayed(view, target) };
  });
}

export async function captureRange() {
  try {
    const api = globalThis.Excel;
    const { target, values } = await read(api);
    const snapshot = Object.freeze({ address: target.address, values });
    const { book, created, id, sheet } = target;
    identities.set(snapshot, { api, key: target.key, scope: Object.freeze({ api, book, created, id, sheet }) });
    return snapshot;
  } catch (error) {
    throw new Error(error instanceof Refusal ? error.message : "unsupported");
  }
}

export async function verifyRange(snapshot) {
  const saved = identities.get(snapshot);
  if (!saved || saved.api !== globalThis.Excel) throw new Error("changed");
  try {
    const { values } = await read(saved.api, saved.key);
    if (values.every((row, i) => row.every((v, j) => v === snapshot.values[i][j]))) return;
  } catch { /* Any host uncertainty invalidates approval. */ }
  throw new Error("changed");
}
