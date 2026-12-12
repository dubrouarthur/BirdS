import { officeFamily, familyOf } from "./workbook-family.js";
export { officeFamily };

// The workbook module's pure code (« Classeur », birds/harness/workbook): A1 references up to XFD1048576, the
// virtual window of the grid, the patch log kept with the file, the diff model, TSV copy, the selection's status
// line and the FR / EN strings. No DOM here: tests/js/workbook-core.test.mjs.

export const MAX_ROW = 1048576;
export const MAX_COL = 16384;

/** 1 → « A », 16384 → « XFD ». */
export function colLetter(n) {
  let s = "";
  let x = Math.floor(n);
  if (!(x >= 1 && x <= MAX_COL)) return "";
  while (x > 0) {
    const r = (x - 1) % 26;
    s = String.fromCharCode(65 + r) + s;
    x = Math.floor((x - 1) / 26);
  }
  return s;
}

/** « A » → 1, « XFD » → 16384, anything else → 0. */
export function colIndex(letters) {
  const s = String(letters || "").toUpperCase().replace(/\$/g, "");
  if (!/^[A-Z]{1,3}$/.test(s)) return 0;
  let n = 0;
  for (const ch of s) n = n * 26 + ch.charCodeAt(0) - 64;
  return n <= MAX_COL ? n : 0;
}

/** « $B$12 » → {r: 12, c: 2}, or null. */
export function parseRef(ref) {
  const m = /^\$?([A-Za-z]{1,3})\$?(\d{1,7})$/.exec(String(ref || "").trim());
  if (!m) return null;
  const c = colIndex(m[1]);
  const r = Number(m[2]);
  return c && r >= 1 && r <= MAX_ROW ? { r, c } : null;
}

export const refName = (r, c) => `${colLetter(c)}${r}`;

/** « Ventes!E4:E15 » or « E4 » for a selection {r0, c0, r1, c1} of a sheet (quoted when needed). */
export function rangeName(sheet, sel) {
  const a = refName(Math.min(sel.r0, sel.r1), Math.min(sel.c0, sel.c1));
  const b = refName(Math.max(sel.r0, sel.r1), Math.max(sel.c0, sel.c1));
  const ref = a === b ? a : `${a}:${b}`;
  if (!sheet) return ref;
  const plain = /^[A-Za-zÀ-ÿ_][\wÀ-ÿ.]*$/.test(sheet) && !/^[A-Za-z]{1,3}\d+$/.test(sheet);
  return `${plain ? sheet : `'${sheet.replace(/'/g, "''")}'`}!${ref}`;
}

/** What the person selected in the sheet open beside the chat, for a message typed in the main message box (app.js
 * asks with `bird:selection-request`): the active range and, after Ctrl + click, every range. Nothing for the cell
 * the sheet opened on, a preview, or the full-screen viewer (the chat is not visible there: its own panel sends). */
export function openSelection(v, { any = false } = {}) {
  if (!v || (!any && v.mode !== "split") || !v.sheet || v.previewing || !v.sel) return null;
  const many = v.ranges();
  const one = many.length === 1 && many[0].r0 === many[0].r1 && many[0].c0 === many[0].c1;
  if (one && (v.picks || 0) <= 1) return null;
  const ranges = many.map((x) => rangeName("", x));
  return { kind: "workbook", name: v.att.name, sheet: v.sheet.name, range: ranges[ranges.length - 1],
    ...(ranges.length > 1 ? { ranges } : {}) }; // prettier-ignore
}

// -- the selection: several ranges, as in Excel

/** A range with its corners in order: {r0, c0, r1, c1}, r0 ≤ r1 and c0 ≤ c1. */
export function normRange(sel) {
  return { r0: Math.min(sel.r0, sel.r1), c0: Math.min(sel.c0, sel.c1), r1: Math.max(sel.r0, sel.r1), c1: Math.max(sel.c0, sel.c1) }; // prettier-ignore
}

/** The most disjoint ranges a selection holds (Ctrl + click): a patch has 20 operations at most, and « effacer la
 * mise en forme » takes two per range. */
export const MAX_RANGES = 10;

/** Is the cell in one of the ranges? */
export function inRanges(ranges, r, c) {
  for (const x of ranges) if (r >= x.r0 && r <= x.r1 && c >= x.c0 && c <= x.c1) return true;
  return false;
}

/** The sides of the cell that are an edge of a range holding it: "tblr" letters (the selection's outline), or null
 * when the cell is in no range. */
export function rangeEdges(ranges, r, c) {
  let inside = false;
  let out = "";
  for (const x of ranges) {
    if (!(r >= x.r0 && r <= x.r1 && c >= x.c0 && c <= x.c1)) continue;
    inside = true;
    if (r === x.r0 && !out.includes("t")) out += "t";
    if (r === x.r1 && !out.includes("b")) out += "b";
    if (c === x.c0 && !out.includes("l")) out += "l";
    if (c === x.c1 && !out.includes("r")) out += "r";
  }
  return inside ? out : null;
}

/** Each cell of the ranges once (a cell in two overlapping ranges counts once), `cap` cells at most. */
export function eachCell(ranges, visit, cap = 50000) {
  const many = ranges.length > 1;
  const seen = many ? new Set() : null;
  let n = 0;
  for (const x of ranges)
    for (let r = x.r0; r <= x.r1; r++)
      for (let c = x.c0; c <= x.c1; c++) {
        if (n >= cap) return n;
        if (many) {
          const k = r * (MAX_COL + 1) + c;
          if (seen.has(k)) continue;
          seen.add(k);
        }
        n += 1;
        visit(r, c);
      }
  return n;
}

/** The name of a selection for the reader: « B2:D14 », « B:D » (whole columns), « 3:5 » (whole rows). */
export function selLabel(sel, rows, cols) {
  const x = normRange(sel);
  const allRows = x.r0 === 1 && x.r1 >= rows && rows > 1;
  const allCols = x.c0 === 1 && x.c1 >= cols && cols > 1;
  if (allRows && !allCols) return `${colLetter(x.c0)}:${colLetter(x.c1)}`;
  if (allCols && !allRows) return `${x.r0}:${x.r1}`;
  return rangeName(null, x);
}

/** The column at a horizontal position (px from the first column's left edge), given lefts(widths). */
export function colAt(left, x) {
  const n = left.length - 2;
  if (n < 1) return 1;
  let lo = 1;
  let hi = n;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (left[mid] <= x) lo = mid;
    else hi = mid - 1;
  }
  return lo;
}

// A chart can live beyond the last data column. Snap its top-left corner to
// the closest grid boundary using the same extra column widths as colLeft.
export function chartAnchor(left, rowH, x, y, frozenCols = 0, frozenRows = 0) {
  const end = left.length - 1;
  const c = colAt(left, x);
  const closest = x >= left[end] ? end + Math.round((x - left[end]) / 96) :
    c + Number(x >= (left[c] + left[c + 1]) / 2);
  return {
    c: Math.min(MAX_COL, Math.max(frozenCols + 1, closest)),
    r: Math.min(MAX_ROW, Math.max(frozenRows + 1, 1 + Math.round(y / rowH))),
  };
}

// -- « Mise en forme »: the look of the cells

/** The number formats the grid offers (Excel's own codes, the ones of birds/harness/workbook/numfmt.py PRESETS):
 * [key, code, the preset's name for the patch op `number_format` (null: sent as a custom code)]. */
export const NUMBER_FORMATS = [
  ["general", "General", null],
  ["number", "#,##0.00", "number_2"],
  ["thousands", "#,##0", "thousands"],
  ["euro", '#,##0.00 "€"', "currency_eur"],
  ["percent", "0%", "percent"],
  ["date", "dd/mm/yyyy", "date_fr"],
];

/** The key of NUMBER_FORMATS a cell's format is, or "custom". */
export function formatKey(code) {
  const c = code || "General";
  return (NUMBER_FORMATS.find((f) => f[1] === c) || ["custom"])[0];
}

const NUM_RUN = /[#0?][#0?,]*(?:\.([0#?]+))?/;

/** One decimal more (delta 1) or fewer (−1) on a number format: « #,##0.00 "€" » → « #,##0.000 "€" », each section
 * (positive;negative) alike. « Standard » starts from the decimals the cell shows (`shown`). null when the format
 * has no number to round (text, a date) or cannot change (0 decimals already, 10 at most). */
export function shiftDecimals(code, delta, shown = 0) {
  const c = code || "General";
  if (c === "General") {
    const d = Math.max(0, Math.min(10, shown + delta));
    return d === shown ? null : d ? `0.${"0".repeat(d)}` : "0";
  }
  if (c === "@") return null;
  let changed = false;
  let quoted = false;
  // sections split on « ; » outside quotes
  const parts = [];
  let cur = "";
  for (const ch of c) {
    if (ch === '"') quoted = !quoted;
    if (ch === ";" && !quoted) {
      parts.push(cur);
      cur = "";
    } else cur += ch;
  }
  parts.push(cur);
  const out = parts.map((sec) => {
    // the literal parts ("€", [$€-40C], \x) are kept aside: only the digits' pattern changes
    const lits = [];
    const bare = sec.replace(/"[^"]*"|\[[^\]]*\]|\\./g, (m) => String.fromCharCode(0xe000 + lits.push(m) - 1));
    if (/[dyhs]|(?<![#0])m/i.test(bare)) return sec; // a date or a time
    const m = NUM_RUN.exec(bare);
    if (!m) return sec;
    const dec = (m[1] || "").length;
    const want = dec + (delta > 0 ? 1 : -1);
    if (want < 0 || want > 10) return sec;
    const whole = dec ? m[0].slice(0, -dec - 1) : m[0];
    changed = true;
    return (bare.slice(0, m.index) + whole + (want ? `.${"0".repeat(want)}` : "") + bare.slice(m.index + m[0].length))
      .replace(/[\ue000-\uf8ff]/g, (ch) => lits[ch.charCodeAt(0) - 0xe000]);
  });
  const res = out.join(";");
  return changed && res.length <= 60 ? res : null;
}

/** How many decimals a displayed number shows (« 1 204,50 € » → 2 in French, « 1,204.50 » → 2 in English). */
export function shownDecimals(text, lang = "fr") {
  const m = (lang === "en" ? /\.(\d+)\D*$/ : /,(\d+)\D*$/).exec(String(text ?? ""));
  return m ? m[1].length : 0;
}

const STYLE_CELLS = 20000; // one `style` op: 20 000 cells at most (birds/harness/workbook/ops.py)
const MAX_OPS = 20;

/** The ops of a formatting change on the selection's ranges, through the same patch as every other change:
 * `change` is {style: {bold, italic, underline, color, fill, align, wrap}}, {format: key of NUMBER_FORMATS},
 * {custom: an Excel format code} or {clear: true} (the default look and « Standard » again). A range of more than
 * 20 000 cells is cut in bands of rows; {error: "tooMany"} when the patch would need more than 20 ops. */
export function formatOps(sheet, ranges, change) {
  const ops = [];
  const bands = (x) => {
    const cols = x.c1 - x.c0 + 1;
    const step = Math.max(1, Math.floor(STYLE_CELLS / cols));
    const out = [];
    for (let r = x.r0; r <= x.r1; r += step) out.push({ r0: r, c0: x.c0, r1: Math.min(x.r1, r + step - 1), c1: x.c1 });
    return out;
  };
  for (const raw of ranges) {
    const x = normRange(raw);
    if (change.style || change.clear) {
      const style = change.clear ? { clear: true } : change.style;
      if (x.c1 - x.c0 + 1 > STYLE_CELLS) return { error: "tooMany" };
      for (const b of bands(x)) ops.push({ op: "style", range: rangeName(sheet, b), ...style });
    } else {
      const f = change.format ? NUMBER_FORMATS.find((k) => k[0] === change.format) : null;
      const range = rangeName(sheet, x);
      if (f && f[2]) ops.push({ op: "number_format", range, format: f[2] });
      else ops.push({ op: "number_format", range, format: "custom", custom: f ? f[1] : String(change.custom || "General") });
    }
    if (ops.length > MAX_OPS) return { error: "tooMany" };
  }
  return ops.length ? { ops } : { error: "empty" };
}

const hexRgb = (hex) => {
  const m = /^#?([0-9a-f]{6})$/i.exec(String(hex || ""));
  return m ? [0, 2, 4].map((i) => parseInt(m[1].slice(i, i + 2), 16)) : null;
};
const lum = (rgb) => {
  const [r, g, b] = rgb.map((v) => {
    const x = v / 255;
    return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
/** WCAG contrast ratio of two « #RRGGBB » colours (1 to 21), 0 when one is not a colour. */
export function contrast(a, b) {
  const x = hexRgb(a);
  const y = hexRgb(b);
  if (!x || !y) return 0;
  const [hi, lo] = [lum(x), lum(y)].sort((p, q) => q - p);
  return (hi + 0.05) / (lo + 0.05);
}
const toHex = (rgb) => `#${rgb.map((v) => Math.round(v).toString(16).padStart(2, "0")).join("").toUpperCase()}`;

const DARK_SURFACE = "#141418"; // app.css --surface of the dark theme

/** The colours a cell is drawn with, from the file's own ({fg, bg} « #RRGGBB »): {bg, fg, fgDark}. On a fill with no
 * text colour, the text is Excel's automatic black (white on a dark fill) in both themes; a text colour with no fill
 * is kept as written on the light theme and lightened on the dark one until it reads (4.5:1) — the file keeps the
 * exact colour either way. */
export function cellColors(style) {
  const bg = hexRgb(style?.bg) ? toHex(hexRgb(style.bg)) : null;
  const fg = hexRgb(style?.fg) ? toHex(hexRgb(style.fg)) : null;
  if (bg) return { bg, fg: fg || (lum(hexRgb(bg)) > 0.4 ? "#16161A" : "#FFFFFF"), fgDark: null };
  if (!fg) return { bg: null, fg: null, fgDark: null };
  let rgb = hexRgb(fg);
  for (let i = 0; i < 12 && contrast(toHex(rgb), DARK_SURFACE) < 4.5; i++) rgb = rgb.map((v) => v + (255 - v) * 0.2);
  const fgDark = toHex(rgb);
  return { bg: null, fg, fgDark: fgDark === fg ? null : fgDark };
}

/** The palettes of the « Mise en forme » block: [« #RRGGBB », name key of WORDS.fmt.colors]. */
export const TEXT_COLORS = [["#C00000", "red"], ["#C55A11", "orange"], ["#7F6000", "ochre"], ["#2E7D32", "green"],
  ["#1F4E79", "blue"], ["#5B2C83", "purple"], ["#595959", "grey"], ["#FFFFFF", "white"]]; // prettier-ignore
export const FILL_COLORS = [["#FFF2CC", "yellow"], ["#FCE4D6", "orange"], ["#FFC7CE", "red"], ["#C6EFCE", "green"],
  ["#DCE6F2", "blue"], ["#E4DFEC", "purple"], ["#EDEDED", "grey"], ["#1F4E79", "navy"]]; // prettier-ignore

// -- the grid's geometry

/** Excel column width (characters) → pixels. */
export const widthPx = (w) => (w > 0 ? Math.round(Math.min(80, w) * 7.6 + 18) : 96);

/** Pixels (a header dragged by its edge) → Excel column width, within what the grid shows (4 to 80 characters). */
export const widthChars = (px) => Math.round(Math.max(4, Math.min(80, (px - 18) / 7.6)) * 10) / 10;

/** Rows to render for a scroll position: [first, last] (1-based) with overscan, and the offset of the first. */
export function virtualRows(scrollTop, viewport, rowH, total, overscan = 10) {
  const visible = Math.ceil(viewport / rowH) + 1;
  const top = Math.min(Math.max(0, Math.floor(scrollTop / rowH)), Math.max(0, total - visible));
  const first = Math.max(1, top + 1 - overscan);
  const last = Math.min(total, top + visible + overscan);
  return { first, last: Math.max(first, last), offset: (first - 1) * rowH };
}

/** Columns to render for a horizontal scroll: [first, last] (1-based) given each column's width. */
export function virtualCols(scrollLeft, viewport, widths, overscan = 2) {
  let x = 0;
  let first = 1;
  for (let i = 0; i < widths.length; i++) {
    if (x + widths[i] > scrollLeft) {
      first = i + 1;
      break;
    }
    x += widths[i];
    first = i + 2;
  }
  let last = first;
  let w = 0;
  for (let i = first - 1; i < widths.length && w < viewport; i++) {
    w += widths[i];
    last = i + 1;
  }
  return {
    first: Math.max(1, first - overscan),
    last: Math.min(widths.length, last + overscan),
  };
}

/** Left edge (px) of each column, 1-based: lefts[c]. */
export function lefts(widths) {
  const out = [0, 0];
  for (let i = 0; i < widths.length; i++) out.push(out[out.length - 1] + widths[i]);
  return out;
}

/** The window of rows to fetch around [first, last] that is not loaded yet (chunks of `chunk` rows), or null. */
export function missingWindow(loaded, first, last, total, chunk = 200) {
  for (let r = first; r <= last; r++) {
    if (!loaded(r)) {
      const r0 = Math.max(1, Math.floor((r - 1) / chunk) * chunk + 1);
      return { r0, r1: Math.min(total, r0 + chunk * 2 - 1) };
    }
  }
  return null;
}

/** Move the active cell: the key's new {r, c}, kept inside the sheet. `edge(r, c, dr, dc)`: Ctrl+arrow's target. */
export function moveCell(at, key, { rows, cols, page = 20, ctrl = false, edge = null } = {}) {
  let { r, c } = at;
  const clamp = () => ({ r: Math.min(Math.max(1, r), rows), c: Math.min(Math.max(1, c), cols) });
  const step = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] }[key];
  if (step) {
    if (ctrl && edge) return edge(r, c, step[0], step[1]);
    r += step[0];
    c += step[1];
    return clamp();
  }
  if (key === "PageDown") r += page;
  else if (key === "PageUp") r -= page;
  else if (key === "Home") {
    c = 1;
    if (ctrl) r = 1;
  } else if (key === "End") {
    c = cols;
    if (ctrl) r = rows;
  } else if (key === "Tab") c += 1;
  else if (key === "ShiftTab") c -= 1;
  return clamp();
}

/** Ctrl+arrow (Excel): from a filled cell, the last filled one before a gap; from a gap, the next filled one. */
export function dataEdge(filled, at, dr, dc, rows, cols) {
  let { r, c } = at;
  const inside = (rr, cc) => rr >= 1 && cc >= 1 && rr <= rows && cc <= cols;
  if (!inside(r + dr, c + dc)) return { r, c };
  if (filled(r, c) && filled(r + dr, c + dc)) {
    while (inside(r + dr, c + dc) && filled(r + dr, c + dc)) {
      r += dr;
      c += dc;
    }
    return { r, c };
  }
  r += dr;
  c += dc;
  while (inside(r, c) && !filled(r, c) && inside(r + dr, c + dc)) {
    r += dr;
    c += dc;
  }
  return { r, c };
}

// -- the patch log (kept with the file)

/** The log of an attachment: [{id, title, ops, origin}], never shared across files. */
export const logOf = (att) => (Array.isArray(att?.wb?.patches) ? att.wb.patches : []);

/** The ids of the patches the person undid (« Annuler », a version restored): kept with the file, so drawing a card
 * of the conversation again never puts its version back (only « Rétablir » does). */
export const undoneOf = (att) => (Array.isArray(att?.wb?.undone) ? att.wb.undone : []);
const MAX_UNDONE = 200;

/** Append a patch once (by id); the log only grows from its end (version N+1 follows version N). A patch the person
 * undid stays out unless `redo` (the « Rétablir » button). */
export function appendPatch(att, patch, version, { redo = false } = {}) {
  if (!att || !patch) return false;
  const log = logOf(att);
  if (log.some((p) => p.id && p.id === patch.id)) return false;
  const undone = undoneOf(att);
  if (patch.id && undone.includes(patch.id) && !redo) return false;
  if (version && version !== log.length + 2) return false; // an older card, or a regenerated turn: not the next one
  att.wb = { ...(att.wb || {}), patches: [...log, patch], undone: undone.filter((x) => x !== patch.id) };
  return true;
}

const dropped = (att, gone) => {
  const ids = gone.map((p) => p?.id).filter(Boolean);
  return [...undoneOf(att).filter((x) => !ids.includes(x)), ...ids].slice(-MAX_UNDONE);
};

/** Undo: the last patch goes (it must be this one when an id is given). */
export function undoPatch(att, id = null) {
  const log = logOf(att);
  if (!log.length) return null;
  const last = log[log.length - 1];
  if (id && last.id !== id) return null;
  att.wb = { ...(att.wb || {}), patches: log.slice(0, -1), undone: dropped(att, [last]) };
  return last;
}

/** Restore version n (1 = the original file): the log cut to its first n − 1 patches. */
export function restoreVersion(att, n) {
  const log = logOf(att);
  const k = Math.max(0, Math.min(log.length, n - 1));
  att.wb = { ...(att.wb || {}), patches: log.slice(0, k), undone: dropped(att, log.slice(k)) };
  return k;
}

/** What a card's patch is now in the file's log: "last" (« Annuler » possible), "in" (an older version), "undone"
 * (« Rétablir » possible when it would be the next version again), or "out" (another branch, a file attached again). */
export function patchState(att, id, version) {
  const log = logOf(att);
  const i = log.findIndex((p) => p.id === id);
  if (i >= 0) return i === log.length - 1 ? "last" : "in";
  return undoneOf(att).includes(id) && version === log.length + 2 ? "undone" : "out";
}

// -- diff, copy, status

/** The diff rows a card shows: the first `max`, and how many more. */
export function diffView(diff, max = 12) {
  const cells = Array.isArray(diff?.cells) ? diff.cells : [];
  const total = Number(diff?.total) || cells.length;
  return { rows: cells.slice(0, max), more: Math.max(0, total - Math.min(max, cells.length)) };
}

/** Rows of cell texts → TSV (Ctrl+C): tabs and new lines inside a cell are quoted like Excel does. */
export function toTsv(rows) {
  return rows
    .map((row) =>
      row
        .map((v) => {
          const s = v == null ? "" : String(v);
          return /[\t\n]|^"/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; // a leading quote too: pasted back as is
        })
        .join("\t"),
    )
    .join("\n");
}

/** A number written for the reader (status line): « 4 812,30 » / « 4,812.30 ». */
export function fmtNumber(x, lang = "fr", max = 2) {
  if (typeof x !== "number" || !Number.isFinite(x)) return "";
  const neg = x < 0;
  // Only trailing zeros of the decimals go: with max = 0, « 10 » stays « 10 » (never « 1 »).
  const fixed = Math.abs(x).toFixed(max).replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, "");
  const [ip, dp] = fixed.split(".");
  const sep = lang === "en" ? "," : " ";
  const grouped = ip.replace(/\B(?=(\d{3})+(?!\d))/g, sep);
  return (neg ? "-" : "") + grouped + (dp ? (lang === "en" ? "." : ",") + dp : "");
}

/** Sum, mean and count of the numbers of a selection (the user's own cells: allowed in the browser). */
export function selectionStats(values) {
  const nums = values.filter((v) => typeof v === "number" && Number.isFinite(v));
  const filled = values.filter((v) => v !== null && v !== undefined && v !== "").length;
  if (!nums.length) return { count: filled, sum: null, mean: null };
  const sum = nums.reduce((a, b) => a + b, 0);
  return { count: filled, sum, mean: sum / nums.length };
}

/** The number a displayed cell holds (« 1 204,50 € » → 1204.5), or null. */
export function cellNumber(text, lang = "fr") {
  let s = String(text ?? "").trim();
  if (!s || s.startsWith("#")) return null;
  s = s.replace(/[\s  €$£%]/g, "");
  if (lang === "en") s = s.replace(/,/g, "");
  else s = s.replace(/\./g, "").replace(",", ".");
  if (!/^[-+]?\d+(\.\d+)?$/.test(s)) return null;
  const x = Number(s);
  return Number.isFinite(x) ? x : null;
}

/** What the user typed in a cell → the op of a patch: a formula, a value (never a formula injection). */
export function editOp(sheet, r, c, typed) {
  const text = String(typed ?? "");
  const range = rangeName(sheet, { r0: r, c0: c, r1: r, c1: c });
  if (/^\s*=/.test(text) && text.trim().length > 1) return { op: "set_formula", range, formula: text.trim(), fill: "none" };
  if (text === "") return { op: "clear", range };
  return { op: "set_values", range, values: [[text]] };
}

// -- paste, fill, rows and columns (10/12/2026)
export const PASTE_ROWS = 200;
export const PASTE_COLS = 50;

/** A range copied from Excel, LibreOffice or Google Sheets (tab-separated, a cell with a tab or a line break in
 * quotes) → rows of texts. The last empty line is dropped; at most PASTE_ROWS × PASTE_COLS (`cut` says so). */
export function parseTsv(text) {
  const src = String(text ?? "").replace(/\r\n?/g, "\n");
  const rows = [[]];
  let cell = "", quoted = false, i = 0; // prettier-ignore
  const start = () => cell === "" && src[i] === '"';
  while (i < src.length) {
    const ch = src[i];
    if (quoted) {
      if (ch === '"' && src[i + 1] === '"') { cell += '"'; i += 2; continue; } // prettier-ignore
      if (ch === '"') { quoted = false; i++; continue; } // prettier-ignore
      cell += ch;
      i++;
      continue;
    }
    if (start()) { quoted = true; i++; continue; } // prettier-ignore
    if (ch === "\t") { rows[rows.length - 1].push(cell); cell = ""; i++; continue; } // prettier-ignore
    if (ch === "\n") { rows[rows.length - 1].push(cell); cell = ""; rows.push([]); i++; continue; } // prettier-ignore
    cell += ch;
    i++;
  }
  rows[rows.length - 1].push(cell);
  if (rows.length > 1 && rows[rows.length - 1].every((x) => x === "")) rows.pop();
  const cut = rows.length > PASTE_ROWS || rows.some((r) => r.length > PASTE_COLS);
  const out = rows.slice(0, PASTE_ROWS).map((r) => r.slice(0, PASTE_COLS));
  const width = Math.max(0, ...out.map((r) => r.length));
  for (const r of out) while (r.length < width) r.push("");
  return { rows: out, cut };
}

/** Pasted rows → the ops of ONE patch, from the cell `at` {r, c}: values in blocks of 50 rows, each formula
 * (« =… ») as its own checked formula. {ops} or {error: "empty" | "tooMany"}; nothing is written past the 20 ops a
 * patch holds (a paste full of formulas is pasted in parts). */
export function pasteOps(sheet, at, rows) {
  if (!rows?.length || !rows[0]?.length || rows.every((r) => r.every((x) => x === ""))) return { error: "empty" };
  const isF = (x) => /^\s*=/.test(x) && x.trim().length > 1;
  const ops = [];
  for (let k = 0; k < rows.length; k += 50) {
    const part = rows.slice(k, k + 50);
    ops.push({ op: "set_values", range: rangeName(sheet, { r0: at.r + k, c0: at.c, r1: at.r + k + part.length - 1, c1: at.c + part[0].length - 1 }),
      values: part.map((r) => r.map((x) => (isF(x) ? "" : x))) }); // prettier-ignore
  }
  rows.forEach((row, i) => row.forEach((x, j) => {
    if (isF(x)) ops.push({ op: "set_formula", range: rangeName(sheet, { r0: at.r + i, c0: at.c + j, r1: at.r + i, c1: at.c + j }), formula: x.trim(), fill: "none" });
  })); // prettier-ignore
  return ops.length > MAX_OPS ? { error: "tooMany" } : { ops };
}

/** Ctrl+D / Ctrl+R: the first row (or column) of the range recopied over the rest. A formula is filled with
 * relative references (the server translates it cell by cell), a value is repeated. `edit(r, c)`: what the cell
 * holds as typed (its formula, else its text). {ops} or {error: "one" | "tooMany"}. */
export function fillOps(sheet, sel, dir, edit) {
  const x = normRange(sel);
  const down = dir !== "right";
  if (down ? x.r1 === x.r0 : x.c1 === x.c0) return { error: "one" };
  const ops = [];
  const n = down ? x.c1 - x.c0 + 1 : x.r1 - x.r0 + 1;
  for (let k = 0; k < n; k++) {
    const line = down ? { r0: x.r0, c0: x.c0 + k, r1: x.r1, c1: x.c0 + k } : { r0: x.r0 + k, c0: x.c0, r1: x.r0 + k, c1: x.c1 };
    const src = String(edit(line.r0, line.c0) ?? "");
    if (/^\s*=/.test(src) && src.trim().length > 1) {
      ops.push({ op: "set_formula", range: rangeName(sheet, line), formula: src.trim(), fill: down ? "down" : "right" });
      continue;
    }
    const rest = down ? { ...line, r0: line.r0 + 1 } : { ...line, c0: line.c0 + 1 };
    if (src === "") { ops.push({ op: "clear", range: rangeName(sheet, rest) }); continue; } // prettier-ignore
    const count = down ? rest.r1 - rest.r0 + 1 : rest.c1 - rest.c0 + 1;
    if (down)
      for (let r = 0; r < count; r += 50)
        ops.push({ op: "set_values", range: rangeName(sheet, { ...rest, r0: rest.r0 + r, r1: Math.min(rest.r1, rest.r0 + r + 49) }),
          values: Array.from({ length: Math.min(50, count - r) }, () => [src]) }); // prettier-ignore
    else ops.push({ op: "set_values", range: rangeName(sheet, rest), values: [Array.from({ length: Math.min(count, 20) }, () => src)] });
  }
  return ops.length > MAX_OPS ? { error: "tooMany" } : { ops };
}

/** The fill handle dragged from the range `base` to the cell `at`: the range it would fill (down or right, the
 * axis dragged the furthest), or null when the pointer is still inside. */
export function fillTarget(base, at) {
  const x = normRange(base);
  const dr = at.r - x.r1, dc = at.c - x.c1; // prettier-ignore
  if (dr <= 0 && dc <= 0) return null;
  return dr >= dc ? { dir: "down", sel: { ...x, r1: at.r } } : { dir: "right", sel: { ...x, c1: at.c } };
}

/** Insert or delete whole rows / columns at the selection: `what` "rows" | "cols", `how` "before" | "after" |
 * "delete". As many as the selection spans (as in Excel). */
export function lineOp(sheetName, sel, what, how) {
  const x = normRange(sel);
  const rows = what === "rows";
  const first = rows ? x.r0 : x.c0;
  const count = rows ? x.r1 - x.r0 + 1 : x.c1 - x.c0 + 1;
  const at = how === "after" ? first + count : first;
  const op = `${how === "delete" ? "delete" : "insert"}_${rows ? "rows" : "cols"}`;
  return { op, sheet: sheetName, at: rows ? at : colLetter(at), count };
}

// -- the Bird panel (sheet-assist.js)

/** The selection's context chip: « B2:D14 · Ventes » and the A1 range sent with the turn (never the cells). */
export function selectionChip(sheet, sel) {
  if (!sheet || !sel) return null;
  const range = rangeName(null, sel);
  return { label: `${range} · ${sheet}`, range, sheet, full: rangeName(sheet, sel) };
}

const SUGG_ORDER = ["explain", "errors", "chart", "analyse", "clean", "addColumn"];

/** The panel's suggestions for a selection: keys of WORDS.sugg, from the sheet's metadata and loaded cells only.
 * Hints for the person, never a decision: the planner (the model) reads the request and the selection.
 * `headers`: {letter: [name, type]} of the main region; `cell(r, c)`: [c, text, flags] or null; `findings`: the
 * audit's points [{id, range}]. */
export function selectionHints({ sheet, sel, headers = {}, cell = () => null, findings = [] } = {}) {
  if (!sel) return [];
  const r0 = Math.min(sel.r0, sel.r1), r1 = Math.max(sel.r0, sel.r1);
  const c0 = Math.min(sel.c0, sel.c1), c1 = Math.max(sel.c0, sel.c1);
  const out = new Set();
  const n = (r1 - r0 + 1) * (c1 - c0 + 1);
  let formulas = 0;
  let messy = false;
  for (let r = r0; r <= Math.min(r1, r0 + 400); r++)
    for (let c = c0; c <= c1; c++) {
      const x = cell(r, c);
      if (!x) continue;
      const flags = String(x[2] || "");
      if (flags.includes("f")) formulas += 1;
      const text = String(x[1] ?? "");
      const type = headers[colLetter(c)]?.[1];
      if (/^\s|\s$|\s{2,}/.test(text) || (type === "number" && text && !flags.includes("n") && !flags.includes("e")))
        messy = true;
    }
  if (formulas && n <= 6) out.add("explain");
  const inside = (ref) => {
    const m = /^(?:(?:'((?:[^']|'')+)'|([^!]+))!)?\$?([A-Za-z]{1,3})\$?(\d+)/.exec(String(ref || ""));
    if (!m) return false;
    const sh = (m[1] || m[2] || "").replace(/''/g, "'");
    const at = parseRef(`${m[3]}${m[4]}`);
    return at && (!sh || sh === sheet) && at.r >= r0 && at.r <= r1 && at.c >= c0 && at.c <= c1;
  };
  if ((findings || []).some((f) => String(f.range || "").split(",").some(inside))) out.add("errors");
  const types = [];
  for (let c = c0; c <= c1; c++) types.push(headers[colLetter(c)]?.[1] || "");
  let k = types.length;
  while (k > 0 && types[k - 1] === "number") k -= 1;
  if (k > 0 && k < types.length && types[k - 1] && types[k - 1] !== "number" && r1 - r0 >= 1) out.add("chart");
  if (types.includes("number") && r1 - r0 >= 1) out.add("analyse");
  if (messy) out.add("clean");
  if (types.some(Boolean)) out.add("addColumn");
  return SUGG_ORDER.filter((x) => out.has(x)).slice(0, 4);
}

/** The sheet a patch works on (its first op's range, region or sheet), so a preview shows the cells it changes. */
export function opSheet(patch, fallback = null) {
  for (const op of patch?.ops || []) {
    const ref = op.range || op.region || op.data || op.to || "";
    const m = /^(?:'((?:[^']|'')+)'|([^!]+))!/.exec(String(ref));
    if (m) return (m[1] || m[2]).replace(/''/g, "'");
    if (typeof op.sheet === "string") return op.sheet;
  }
  return fallback;
}

/** The box around the cells a version changed on one sheet ([[sheet, r, c]] of the diff), or null: after a change
 * from the Bird panel it becomes the selection, so the chip names what was just changed and the next request
 * applies to it. */
export function changedBox(changed, sheet) {
  let box = null;
  for (const x of Array.isArray(changed) ? changed : []) {
    if (!Array.isArray(x) || x[0] !== sheet) continue;
    const r = Number(x[1]);
    const c = Number(x[2]);
    if (!(r >= 1 && c >= 1)) continue;
    box = box ? { r0: Math.min(box.r0, r), c0: Math.min(box.c0, c), r1: Math.max(box.r1, r), c1: Math.max(box.c1, c) }
      : { r0: r, c0: c, r1: r, c1: c }; // prettier-ignore
  }
  return box;
}

/** How many cells a version changed (the diff the server computed). */
export function diffCount(diff) {
  const total = Number(diff?.total);
  if (Number.isFinite(total) && total > 0) return total;
  return Math.max((diff?.changed || []).length, (diff?.cells || []).length);
}

/** The panel's exchanges: [user, answer] pairs of the conversation asked from this workbook's panel. */
export function panelTurns(turns, name) {
  const out = [];
  const list = Array.isArray(turns) ? turns : [];
  for (let i = 0; i < list.length; i++) {
    const u = list[i];
    if (u?.role === "user" && u.scope?.kind === "workbook" && u.scope.name === name)
      out.push([u, list[i + 1]?.role === "assistant" ? list[i + 1] : null]);
  }
  return out;
}

/** The workbook card an answer holds (the harness's result: the source of every change the panel shows). */
export function cardOf(turn) {
  const all = [...(turn?.answer?.widgets || []), ...(turn?.widgets || []).flatMap((w) => w?.widgets || [w])];
  return all.find((w) => w && w.type === "workbook") || null;
}

/** The card of a workbook Bird MADE in this answer (make_excel, make_sheet: workbook/made.py), the newest one, or
 * null. One spreadsheet: it opens in the Classeur and takes the place of the file's download card. */
export function madeCard(turn) {
  const all = [...(turn?.answer?.widgets || []), ...(turn?.widgets || []).flatMap((w) => w?.widgets || [w])];
  return all.filter((w) => w && w.type === "workbook" && typeof w.made?.file === "string" && w.made.file).pop() || null;
}

/** The names of the files an answer's made-workbook cards stand for (their download cards are not drawn twice). */
export function madeFiles(turn) {
  const all = [...(turn?.answer?.widgets || []), ...(turn?.widgets || []).flatMap((w) => w?.widgets || [w])];
  return all.filter((w) => w && w.type === "workbook" && typeof w.made?.file === "string").map((w) => w.made.file);
}

// -- the versions Bird delivered (edit_office_file)

const visibleDelivery = t => t?.role === "assistant" && !t.hidden && !t.shared && Array.isArray(t.files);
const excel = f => /\.xls[xm]?$/i.test(f?.name) && typeof f.data === "string" && f.data;
const openWorkbooks = new WeakMap();
const sources = new WeakMap();

/** Search by identity when the card supplied its own file. Never substitute a later homonym. */
export function deliveredFile(conv, name, source = null, data = null) {
  for (let i = (conv?.turns?.length || 0) - 1; i >= 0; i--) {
    const turn = conv.turns[i];
    if (!visibleDelivery(turn)) continue;
    const file = turn.files.find(f => f?.name === name && excel(f) &&
      (!source || f === source) && (!data || f.data === data));
    if (file) return file;
  }
  return null;
}

/** Keep a single patch log on the answer's actual file. Its original bytes never change. */
export function workbookRecord(file, version = officeFamily(file.name).n, family = familyOf(file.name)) {
  const att = {
    name: file.name, content: file.data, encoding: "base64", sent: true, workbookSource: true,
    delivered: { version, family },
    get wb() { return file.wb; },
    set wb(value) { file.wb = value; },
  };
  sources.set(att, file);
  return att;
}

export const workbookFileOf = att => sources.get(att);
export function setOpenWorkbook(conv, att) {
  if (!conv) return;
  if (att) openWorkbooks.set(conv, att);
  else openWorkbooks.delete(conv);
}

/** A selected delivery, or the most recent edited workbook after the panel closed.
 * A fresh upload or newer delivered version takes priority over an older log. */
export function workbookDocs(conv, docs, lastUser) {
  const scope = lastUser?.scope || lastUser?.sel;
  if (scope && scope.kind !== "workbook") return docs;
  const active = openWorkbooks.get(conv);
  if (active && !active.workbookSource && (!scope?.name || scope.name === active.name)) return docs;
  // A prior upload is already included in a newer delivery. Do not replay old patches on it.
  const stale = a => a?.sent && logOf(a).length && a.name !== scope?.name &&
    !lastUser?.attachments?.some(x => x.name === a.name) &&
    newestDelivered(conv?.turns, a.name)?.version > officeFamily(a.name).n;
  if (docs.some(stale)) docs = docs.filter(a => !stale(a));
  const source = workbookFileOf(active);
  let file = null;
  if (source && (!scope?.name || source.name === scope.name)) {
    file = deliveredFile(conv, source.name, source);
    if (!file) return docs;
  } else if (scope?.name) {
    file = deliveredFile(conv, scope.name);
  } else {
    const seen = new Set();
    for (let i = (conv?.turns?.length || 0) - 1; i >= 0 && !file; i--) {
      const turn = conv.turns[i];
      if (!visibleDelivery(turn)) continue;
      for (const f of turn.files) {
        if (!/\.xls[xm]?$/i.test(f?.name) || seen.has(familyOf(f.name))) continue;
        seen.add(familyOf(f.name));
        if (excel(f) && logOf(f).length) { file = f; break; }
      }
    }
  }
  if (!file) return docs;
  const related = a => familyOf(a?.name) === familyOf(file.name);
  if (lastUser?.attachments?.some(related) || docs.some(a => related(a) && !a.sent)) return docs;
  return [workbookRecord(file), ...docs.filter(a => !related(a))];
}

/** The newest version of the family of `name` that Bird delivered in `turns` (the answers' files, with their data):
 * {name, data, version}, or null when there is none newer than version 1. The grid beside the chat shows it: live
 * 11/12/2026, the agent delivered « ventes-2025-v4.xlsx » and the grid still showed the file as attached. */
export function newestDelivered(turns, name) {
  const want = officeFamily(name);
  let best = null;
  for (const turn of Array.isArray(turns) ? turns : []) {
    if (!visibleDelivery(turn)) continue;
    for (const f of Array.isArray(turn.files) ? turn.files : []) {
      if (!f || typeof f.name !== "string" || typeof f.data !== "string" || !f.data) continue;
      const fam = officeFamily(f.name);
      if (fam.stem !== want.stem || fam.ext !== want.ext || fam.n < 2) continue;
      if (!best || fam.n >= best.version) best = { name: f.name, data: f.data, version: fam.n };
    }
  }
  return best;
}

// -- words (FR first, EN parity)

export const WORDS = {
  fr: {
    delivered: "Version {n} livrée par Bird, en lecture seule : pour la modifier, demandez-le à Bird.",
    deliveredShown: "Version {n} livrée par Bird affichée.", deliveredOnly: "Cette version livrée par Bird se lit seulement : demandez la modification à Bird.",
    sheets: "{n} feuilles", sheet1: "1 feuille", tables: "{n} tableaux Excel", table1: "1 tableau Excel",
    formulas: "{n} formules", formula1: "1 formule", open: "Ouvrir", download: "Télécharger", xlsx: "Classeur Excel",
    openIn: "Ouvrir dans le Classeur", sample: "Valeurs d'exemple, à remplacer par les vôtres", missing: "À compléter, vu par la vérification de Bird :",
    csv: "Feuille active en CSV", version: "v{n}", versionLong: "Version {n}", undo: "Annuler", undone: "Version {n} annulée : le classeur revient à la version {m}.",
    redo: "Rétablir", showIn: "Voir dans le classeur", apply: "Appliquer", cancel: "Annuler", fixAll: "Tout corriger",
    fixAllAsk: "Tout corriger", more: "+ {n} autres", moreRows: "Voir les {n} lignes", auditTitle: "Points à revoir",
    cite: "Calculé par Bird sur {range} ({n} lignes) · source : {name}", addToWb: "Ajouter au classeur",
    added: "Ajouté au classeur : version {n}", unchecked: "Formule non vérifiable par Bird : Excel la calculera à l'ouverture",
    privacy: "Votre fichier reste sur votre appareil ; Bird le lit le temps de la réponse et n'en garde aucune copie.",
    keeps: "Bird conserve les feuilles, formules, formats, tableaux, noms, mises en forme conditionnelles, validations et graphiques.",
    notKept: "Non conservé à l'enregistrement : {list}. Le fichier d'origine reste intact sur votre appareil.",
    macros: "Les macros (VBA) sont conservées telles quelles ; Bird ne les exécute ni ne les modifie.",
    signed: "Leur signature numérique sera retirée.", pivots: "Les tableaux croisés sont conservés et seront actualisés à l'ouverture dans Excel.",
    links: "Les liaisons externes sont conservées, sans être recalculées.",
    lost: { shapes: "{n} forme(s)", slicers: "{n} segment(s)", timelines: "{n} chronologie(s)", sparklines: "{n} graphique(s) sparkline",
      form_controls: "{n} contrôle(s) de formulaire", x14_rules: "{n} règle(s) avancée(s)", threaded_comments: "{n} fil(s) de commentaires",
      chart_styles: "{n} style(s) de graphique", custom_xml: "{n} partie(s) XML personnalisée(s)" },
    confirmQ: "Appliquer ?", refused: "Modification refusée : {why}", unchanged: "Rien à changer : {where} est déjà comme demandé.", nofix: "Aucun point corrigeable dans {where} : rien n'a été modifié.", rowsHead: "Numéros de ligne", fileGone: "Joignez à nouveau le fichier pour l'ouvrir ou le télécharger.",
    calcCite: "Calculé par Bird sur {numbers} nombres ({cells} cellules) de « {name} ».",
    calcCount: "{numbers} nombres sur {cells} cellules, calculé par Bird.",
    before: "avant", after: "après", changed: "Changements", explain: "Formule de {ref}", value: "Valeur", precedents: "Antécédents",
    draft: "Brouillon. Entrée pour valider, Échap pour annuler.",
    unsaved: "{cell} non enregistrée. Saisie conservée ici. Réessayez avec Entrée après reconnexion.",
    busyEdit: "Le classeur a changé. Vérifiez la nouvelle version et réessayez.",
    rateWait: "Le tableur a reçu trop de demandes. Réessayez dans {n} s.",
    refreshFirst: "Cliquez sur « Réessayer » pour afficher la version à jour avant de la modifier.",
    englishNames: "Noms anglais", nameBox: "Cellule", formulaBar: "Formule ou valeur", close: "Fermer", sheetsTabs: "Feuilles",
    sum: "Somme", mean: "Moyenne", count: "Nb", askBird: "Demander à Bird", askPrefix: "Sur {range} : ", loading: "Ouverture du classeur…",
    saved: "Version {n} : {title}", rejected: "Formule refusée", sortAsc: "Trier de A à Z", sortDesc: "Trier de Z à A",
    resize: "Largeur de la colonne {col} : faire glisser, double-clic pour l'ajuster",
    fillHandle: "Recopier : faire glisser vers le bas ou vers la droite",
    pasteEmpty: "Rien à coller.", pasteMany: "Trop de formules à coller d'un coup : collez-les en plusieurs fois.",
    pasteCut: "Collage limité à 200 lignes et 50 colonnes.", fillOne: "Sélectionnez la cellule à recopier et celles à remplir.",
    insertBefore: "Insérer une colonne à gauche", insertAfter: "Insérer une colonne à droite", deleteCol: "Supprimer la colonne",
    rowAbove: "Insérer une ligne au-dessus", rowBelow: "Insérer une ligne en dessous", deleteRow: "Supprimer la ligne",
    fillDown: "Recopier vers le bas (Ctrl+D)", redone: "Version {n} rétablie.", rowMenu: "Actions de la ligne {n}",
    autoWidth: "Largeur automatique", format: "Format", fmtMoney: "Monétaire (€)", fmtPercent: "Pourcentage", fmtDate: "Date",
    fmtInt: "Entier", colMenu: "Options de la colonne {col}", versions: "Versions", restore: "Revenir à cette version",
    original: "Fichier d'origine", grid: "Feuille {sheet}", textToNum: "texte → nombre", kind: { s: "texte", n: "nombre", d: "date", b: "booléen", e: "erreur" },
    error: "Erreur", edited: "modifiée", download_ok: "{name} téléchargé", next: "Pour continuer", report: "Rapport de conservation",
    cells: "cellules", noChange: "Aucun changement de cellule", openWb: "Ouvrir dans le tableur",
    fullscreen: "Plein écran", dock: "Afficher à côté du chat", tools: "Autres outils du classeur",
    dockNoRoom: "La fenêtre est trop étroite pour afficher le classeur à côté du chat", synced: "Classeur à jour : version {n}",
    chartsOn: "Graphiques de la feuille", chartCite: "Valeurs lues par Bird dans {range}",
    moveChart: "Déplacer", moveChartView: "Déplacer dans la vue",
    moveChartHint: "Déplacer le graphique par glissement ou avec les flèches du clavier",
    askSel: "Demander à Bird sur {range}", askAll: "Demander à Bird sur tout le classeur", copyMulti: "La copie ne fonctionne pas sur une sélection multiple : copiez une plage à la fois.",
    selAll: "Tout sélectionner", selCol: "Sélectionner la colonne {col}", selRow: "Sélectionner la ligne {row}", selMore: "{range} et {n} autre(s) plage(s)",
    selMax: "Dix plages au plus dans une sélection : la vôtre est conservée.", selGrip: "Étendre la sélection", openSheet: "Ouvrir dans le tableur",
    fmt: {
      bar: "Mise en forme", bold: "Gras", italic: "Italique", underline: "Souligné", boldKey: "G", italicKey: "I", underlineKey: "S",
      color: "Couleur du texte", fill: "Couleur de remplissage", auto: "Automatique", noFill: "Aucun remplissage",
      left: "Aligner à gauche", center: "Centrer", right: "Aligner à droite", wrap: "Renvoyer à la ligne",
      number: "Format de nombre", general: "Standard", num: "Nombre", thousands: "Milliers", euro: "Euro (€)", percent: "Pourcentage",
      date: "Date", custom: "Personnalisé", more: "Ajouter une décimale", fewer: "Réduire les décimales", clear: "Effacer la mise en forme",
      noDecimals: "Ce format n'a pas de décimales à changer.", tooMany: "Sélection trop grande pour une mise en forme en une fois : réduisez-la.",
      colors: { red: "Rouge", orange: "Orange", ochre: "Ocre", green: "Vert", blue: "Bleu", purple: "Violet", grey: "Gris", white: "Blanc",
        yellow: "Jaune", navy: "Bleu nuit" },
    },
    assist: {
      panel: "Bird dans le classeur", title: "Bird", sub: "agit dans votre classeur", close: "Fermer le panneau Bird",
      placeholder: "Demandez à Bird d'agir sur la sélection…", placeholderAll: "Demandez à Bird d'agir sur le classeur…",
      send: "Envoyer", stop: "Arrêter", chip: "Sélection {range}", chipRemove: "Retirer la sélection {range} du contexte",
      chipOnly: "et {n} autres plages sélectionnées", chipOnlyOne: "et 1 autre plage sélectionnée",
      chipAll: "Tout le classeur", chipBack: "Utiliser la sélection", suggestions: "Suggestions pour la sélection",
      empty: "Demandez sur tout le classeur, ou sélectionnez des cellules et pressez le bouton Bird à leur coin. Bird agit directement dans la feuille : chaque changement est une nouvelle version, annulable.",
      working: "Bird travaille sur le classeur…", nCells: "{n} cellules modifiées", nCell1: "1 cellule modifiée",
      noCells: "Aucune cellule modifiée", applied: "Version {n} appliquée : {what}", preview: "Aperçu", previewing: "Aperçu — non appliqué",
      previewExit: "Quitter l'aperçu", apply: "Appliquer", undo: "Annuler", undone: "Version {n} annulée : le classeur revient à la version {m}.",
      show: "Voir", restore: "Revenir à la v{n}", confirm: "Cette modification demande votre accord avant d'être appliquée.",
      busy: "Bird répond déjà : un instant, puis réessayez.", offline: "Hors ligne : réessayez quand la connexion revient.",
      confirmWait: "Une confirmation attend dans la conversation.", refused: "Message non envoyé.",
      editing: "Un message est en cours de modification dans la conversation : terminez-le d'abord.",
      lost: "Un fichier de la conversation est à joindre à nouveau : faites-le dans le chat, puis réessayez.",
      quota: "Limite de messages atteinte : la conversation indique comment continuer.",
      error: "Bird n'a pas pu répondre.", retry: "Réessayer", stopped: "Réponse arrêtée.", chart: "Graphique ajouté sur la feuille {sheet}",
      inChat: "Cet échange est aussi dans la conversation.", resize: "Largeur du panneau Bird", grab: "Agrandir ou réduire le panneau",
      energy: "Énergie de cette réponse", sources: "Calculé par Bird sur {range}", more: "Voir tout dans la conversation",
      findings: "{n} point(s) à revoir dans la sélection", noFindings: "Aucun point à revoir dans la sélection",
      skip: "Ignorer", skipped: "Modification ignorée.", next: "Pour continuer",
    },
    sugg: { explain: "Expliquer cette formule", errors: "Trouver les erreurs", chart: "Créer un graphique", analyse: "Analyser",
      clean: "Nettoyer", addColumn: "Ajouter une colonne calculée" },
    suggAsk: { explain: "Explique cette formule", errors: "Trouve les erreurs dans cette sélection",
      chart: "Crée un graphique de cette sélection", analyse: "Analyse cette sélection", clean: "Nettoie cette sélection",
      addColumn: "Ajoute une colonne " },
  },
  en: {
    delivered: "Version {n} delivered by Bird, read only: to change it, ask Bird.",
    deliveredShown: "Version {n} delivered by Bird shown.", deliveredOnly: "This version delivered by Bird is read only: ask Bird for the change.",
    sheets: "{n} sheets", sheet1: "1 sheet", tables: "{n} Excel tables", table1: "1 Excel table", formulas: "{n} formulas",
    formula1: "1 formula", open: "Open", download: "Download", xlsx: "Excel workbook", csv: "Active sheet as CSV",
    openIn: "Open in the Classeur", sample: "Sample values, replace them with yours", missing: "Still to fix, found by Bird's check:",
    version: "v{n}", versionLong: "Version {n}", undo: "Undo", undone: "Version {n} undone: the workbook is back to version {m}.",
    redo: "Redo", showIn: "Show in workbook", apply: "Apply", cancel: "Cancel", fixAll: "Fix all", fixAllAsk: "Fix all",
    more: "+ {n} more", moreRows: "Show all {n} rows", auditTitle: "Things to check",
    cite: "Computed by Bird on {range} ({n} rows) · source: {name}", addToWb: "Add to workbook",
    added: "Added to the workbook: version {n}", unchecked: "Formula Bird cannot check: Excel will compute it on opening",
    privacy: "Your file stays on your device; Bird reads it for the answer and keeps no copy.",
    keeps: "Bird keeps sheets, formulas, formats, tables, names, conditional formats, validations and charts.",
    notKept: "Not kept when saving: {list}. Your original file stays untouched on your device.",
    macros: "Macros (VBA) are kept as they are; Bird never runs or edits them.", signed: "Their digital signature will be removed.",
    pivots: "Pivot tables are kept and will refresh when opened in Excel.", links: "External links are kept, not recalculated.",
    lost: { shapes: "{n} shape(s)", slicers: "{n} slicer(s)", timelines: "{n} timeline(s)", sparklines: "{n} sparkline group(s)",
      form_controls: "{n} form control(s)", x14_rules: "{n} advanced rule(s)", threaded_comments: "{n} comment thread(s)",
      chart_styles: "{n} chart style(s)", custom_xml: "{n} custom XML part(s)" },
    confirmQ: "Apply?", refused: "Change refused: {why}", unchanged: "Nothing to change: {where} is already as asked.", nofix: "Nothing to fix in {where}: nothing was changed.", rowsHead: "Row numbers", fileGone: "Attach the file again to open or download it.",
    calcCite: "Computed by Bird on {numbers} numbers ({cells} cells) of “{name}”.",
    calcCount: "{numbers} numbers out of {cells} cells, computed by Bird.",
    before: "before", after: "after", changed: "Changes", explain: "Formula of {ref}", value: "Value", precedents: "Precedents",
    draft: "Draft. Enter to save, Escape to cancel.",
    unsaved: "{cell} not saved. Your entry is still here. Press Enter to retry when online.",
    busyEdit: "This workbook changed. Check the latest version and try again.",
    rateWait: "The spreadsheet received too many requests. Try again in {n} s.",
    refreshFirst: "Click “Try again” to load the latest version before editing.",
    englishNames: "English names", nameBox: "Cell", formulaBar: "Formula or value", close: "Close", sheetsTabs: "Sheets",
    sum: "Sum", mean: "Average", count: "Count", askBird: "Ask Bird", askPrefix: "On {range}: ", loading: "Opening the workbook…",
    saved: "Version {n}: {title}", rejected: "Formula rejected", sortAsc: "Sort A to Z", sortDesc: "Sort Z to A",
    resize: "Width of column {col}: drag, double-click to fit",
    fillHandle: "Fill: drag down or to the right",
    pasteEmpty: "Nothing to paste.", pasteMany: "Too many formulas to paste at once: paste them in parts.",
    pasteCut: "Paste limited to 200 rows and 50 columns.", fillOne: "Select the cell to copy and the cells to fill.",
    insertBefore: "Insert a column to the left", insertAfter: "Insert a column to the right", deleteCol: "Delete the column",
    rowAbove: "Insert a row above", rowBelow: "Insert a row below", deleteRow: "Delete the row",
    fillDown: "Fill down (Ctrl+D)", redone: "Version {n} restored.", rowMenu: "Actions for row {n}",
    autoWidth: "Auto width", format: "Format", fmtMoney: "Currency (€)", fmtPercent: "Percent", fmtDate: "Date",
    fmtInt: "Integer", colMenu: "Column {col} options", versions: "Versions", restore: "Restore this version",
    original: "Original file", grid: "Sheet {sheet}", textToNum: "text → number", kind: { s: "text", n: "number", d: "date", b: "boolean", e: "error" },
    error: "Error", edited: "edited", download_ok: "{name} downloaded", next: "Next steps", report: "Preservation report",
    cells: "cells", noChange: "No cell changed", openWb: "Open in the spreadsheet",
    fullscreen: "Full screen", dock: "Show beside the chat", tools: "More workbook tools",
    dockNoRoom: "The window is too narrow to show the workbook beside the chat", synced: "Workbook up to date: version {n}",
    chartsOn: "Charts of the sheet", chartCite: "Values read by Bird in {range}",
    moveChart: "Move", moveChartView: "Move in this view",
    moveChartHint: "Drag the chart or move it with the arrow keys",
    askSel: "Ask Bird about {range}", askAll: "Ask Bird about the whole workbook", copyMulti: "Copy does not work on a multiple selection: copy one range at a time.",
    selAll: "Select all", selCol: "Select column {col}", selRow: "Select row {row}", selMore: "{range} and {n} more range(s)",
    selMax: "Ten ranges at most in a selection: yours is kept.", selGrip: "Extend the selection", openSheet: "Open in the spreadsheet",
    fmt: {
      bar: "Formatting", bold: "Bold", italic: "Italic", underline: "Underline", boldKey: "B", italicKey: "I", underlineKey: "U",
      color: "Text colour", fill: "Fill colour", auto: "Automatic", noFill: "No fill",
      left: "Align left", center: "Centre", right: "Align right", wrap: "Wrap text",
      number: "Number format", general: "General", num: "Number", thousands: "Thousands", euro: "Euro (€)", percent: "Percent",
      date: "Date", custom: "Custom", more: "Add a decimal", fewer: "Remove a decimal", clear: "Clear formatting",
      noDecimals: "This format has no decimals to change.", tooMany: "The selection is too large to format in one go: make it smaller.",
      colors: { red: "Red", orange: "Orange", ochre: "Ochre", green: "Green", blue: "Blue", purple: "Purple", grey: "Grey", white: "White",
        yellow: "Yellow", navy: "Navy" },
    },
    assist: {
      panel: "Bird in the workbook", title: "Bird", sub: "works in your workbook", close: "Close the Bird panel",
      placeholder: "Ask Bird to act on the selection…", placeholderAll: "Ask Bird to act on the workbook…",
      send: "Send", stop: "Stop", chip: "Selection {range}", chipRemove: "Remove the selection {range} from the context",
      chipOnly: "and {n} other selected ranges", chipOnlyOne: "and 1 other selected range",
      chipAll: "Whole workbook", chipBack: "Use the selection", suggestions: "Suggestions for the selection",
      empty: "Ask about the whole workbook, or select cells and press the Bird button at their corner. Bird acts right in the sheet: every change is a new version you can undo.",
      working: "Bird is working on the workbook…", nCells: "{n} cells changed", nCell1: "1 cell changed",
      noCells: "No cell changed", applied: "Version {n} applied: {what}", preview: "Preview", previewing: "Preview — not applied",
      previewExit: "Leave the preview", apply: "Apply", undo: "Undo", undone: "Version {n} undone: the workbook is back to version {m}.",
      show: "Show", restore: "Back to v{n}", confirm: "This change needs your approval before it is applied.",
      busy: "Bird is already answering: wait a moment, then try again.", offline: "Offline: try again when the connection is back.",
      confirmWait: "A confirmation is waiting in the conversation.", refused: "Message not sent.",
      editing: "A message is being edited in the conversation: finish it first.",
      lost: "A file of the conversation must be attached again: do it in the chat, then try again.",
      quota: "Message limit reached: the conversation says how to continue.",
      error: "Bird could not answer.", retry: "Try again", stopped: "Answer stopped.", chart: "Chart added on the sheet {sheet}",
      inChat: "This exchange is also in the conversation.", resize: "Width of the Bird panel", grab: "Expand or collapse the panel",
      energy: "Energy of this answer", sources: "Computed by Bird on {range}", more: "See it all in the conversation",
      findings: "{n} point(s) to check in the selection", noFindings: "Nothing to check in the selection",
      skip: "Skip", skipped: "Change skipped.", next: "Next steps",
    },
    sugg: { explain: "Explain this formula", errors: "Find errors", chart: "Create a chart", analyse: "Analyze",
      clean: "Clean up", addColumn: "Add a calculated column" },
    suggAsk: { explain: "Explain this formula", errors: "Find the errors in this selection",
      chart: "Create a chart of this selection", analyse: "Analyze this selection", clean: "Clean up this selection",
      addColumn: "Add a column " },
  },
}; // prettier-ignore

export const L = (lang) => WORDS[lang === "en" ? "en" : "fr"];

export const fill = (s, vars = {}) =>
  String(s).replace(/\{(\w+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m));

/** « 2 feuilles · 1 tableau Excel · 36 formules ». */
export function statsLine(stats, lang = "fr") {
  const w = L(lang);
  const n = (k1, kn, v) => (v === 1 ? w[k1] : fill(w[kn], { n: fmtNumber(v, lang, 0) }));
  const parts = [n("sheet1", "sheets", stats?.sheets || 1)];
  if (stats?.tables) parts.push(n("table1", "tables", stats.tables));
  if (stats?.formulas) parts.push(n("formula1", "formulas", stats.formulas));
  return parts.join(" · ");
}

/** The preservation notice, or [] when everything is kept (never hidden when something is not). */
export function preservationLines(p, lang = "fr") {
  const w = L(lang);
  const out = [];
  const lost = Object.entries(p?.lost || {}).filter(([, n]) => n > 0);
  if (lost.length)
    out.push(`${w.keeps} ${fill(w.notKept, { list: lost.map(([k, n]) => fill(w.lost[k] || k, { n })).join(", ") })}`);
  if (p?.macros) out.push(w.macros + (p.signed ? ` ${w.signed}` : ""));
  if (p?.pivots) out.push(w.pivots);
  if (p?.links) out.push(w.links);
  return out;
}
