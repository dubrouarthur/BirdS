// Free slide composition on a 12 x 6 grid: the browser's copy of birds/canvas/grid.py, line for line. The preview
// and the exported .pptx place every cell, choose its text size and decide whether the slide stays on its grid with
// the SAME rule: both implementations run tests/fixtures/canvas_grid.json (tests/js/canvas-grid.test.mjs and
// tests/test_canvas_free.py). Pure functions, no DOM. 1 in = 7.5 cqi on a slide (canvas.css), 1 pt = 7.5/72 cqi.

export const COLS = 12;
export const ROWS = 6;
export const X0 = 0.75;
export const Y0 = 2.0;
export const WIDTH = 11.8333;
export const HEIGHT = 4.6;
export const GAP = 0.2;
export const PAD = 0.22;
export const FILLS = ["soft", "accent", "dark"];
export const PARTS = ["text", "list", "heading", "callout", "quote", "kpi", "image", "chart", "table"];
export const TEXTUAL = ["text", "list", "heading", "callout", "quote"];
const MIN = { image: [3, 2], chart: [4, 3], table: [4, 2], kpi: [2, 2] };
const FLOOR = 12;
const AA = 4.5;

const r4 = (x) => Math.round(x * 1e4) / 1e4;
export const cellW = () => (WIDTH - GAP * (COLS - 1)) / COLS;
export const cellH = () => (HEIGHT - GAP * (ROWS - 1)) / ROWS;

/** [x, y, w, h] in inches of a box [column, row, width, height]. */
export function rect(box) {
  const [c, r, w, h] = box;
  return [
    r4(X0 + (c - 1) * (cellW() + GAP)),
    r4(Y0 + (r - 1) * (cellH() + GAP)),
    r4(w * cellW() + (w - 1) * GAP),
    r4(h * cellH() + (h - 1) * GAP),
  ];
}

/** The visible text of a line: links as their label, notes and emphasis marks out. */
export function plain(text) {
  return String(text ?? "")
    .replace(/\[\^[\w-]{1,8}\]/g, "")
    .replace(/\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replaceAll("**", "")
    .replaceAll("`", "");
}

/** Wrapped lines of `text` at `size` pt in `width` inches (office._lines). */
export function lines(text, size, width) {
  const per = Math.max(1, Math.floor((width * 72) / (size * 0.5)));
  let n = 0;
  for (const para of String(text).split("\n")) {
    n += 1;
    let cur = 0;
    for (const word of para.split(/\s+/).filter(Boolean)) {
      if (cur && cur + 1 + word.length > per) {
        n += 1;
        cur = word.length;
      } else cur += (cur ? 1 : 0) + word.length;
    }
  }
  return Math.max(1, n);
}

/** The text rows of a cell: [kind, text]. */
export function rowsOf(parts) {
  const out = [];
  for (const p of parts) {
    if (p.t === "list") {
      for (const it of p.items || [])
        if (String(it).trim()) out.push([String(it).startsWith("  ") ? "sub" : "item", plain(String(it).trim())]);
    } else if (p.t === "heading") out.push(["head", plain(p.text || "")]);
    else if (p.t === "callout") out.push(["callout", plain(p.text || "")]);
    else if (p.t === "quote") {
      out.push(["quote", plain(p.text || "")]);
      if (p.by) out.push(["by", plain(`— ${p.by}`)]);
    } else if (p.t === "text") out.push(["text", plain(p.text || "")]);
  }
  return out;
}

export function textHeight(rows, size, width) {
  let total = 0;
  for (const [kind, val] of rows) {
    const s = size * (kind === "sub" || kind === "by" ? 0.85 : kind === "head" ? 1.2 : 1);
    const w = width - (kind === "item" || kind === "sub" ? 0.35 : 0) - (kind === "callout" ? 0.3 : 0);
    total += (lines(val, s, w) * s * 1.2) / 72 + 0.12 + (kind === "callout" ? 0.2 : 0);
  }
  return total;
}

export function startSize(parts) {
  const kinds = new Set(parts.map((p) => p.t));
  if (kinds.size === 1 && kinds.has("heading")) return 32;
  if (kinds.has("quote")) return 26;
  return 22;
}

export function inner(box, fill) {
  const [, , w, h] = rect(box);
  const pad = fill ? PAD : 0;
  return [w - 2 * pad, h - 2 * pad];
}

/** [size in pt, fits] of a text cell. */
export function fit(parts, box, fill = null) {
  const rows = rowsOf(parts);
  const [w, h] = inner(box, fill);
  let size = startSize(parts);
  while (size > FLOOR && textHeight(rows, size, w) > h) size -= 1;
  return [size, textHeight(rows, size, w) <= h];
}

export function kpiSizes(part, box, fill = null) {
  let items = (part.items || []).filter((k) => k && typeof k === "object").slice(0, 4);
  if (!items.length) items = [{}];
  const [w, h] = inner(box, fill);
  const each = w / items.length;
  const longest = Math.max(...items.map((k) => String(k.value || "").length)) || 1;
  let value = Math.min(54, Math.floor(h * 72 * 0.42), Math.floor((each * 72) / (longest * 0.58)));
  value = Math.max(14, value);
  return [value, Math.max(FLOOR, Math.min(18, Math.round(value * 0.36)))];
}

export function tableSize(part, box) {
  const n = Math.max(1, (part.rows || []).length);
  const [, , , h] = rect(box);
  return Math.max(9, Math.min(16, Math.floor((h * 72) / (n * 1.9))));
}

const lum = (hex) => {
  const v = [0, 2, 4].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const l = v.map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * l[0] + 0.7152 * l[1] + 0.0722 * l[2];
};
/** WCAG 2.x contrast ratio of two hex colours (« 1E5BD8 », with or without #). */
export function contrast(a, b) {
  const la = lum(String(a).replace("#", ""));
  const lb = lum(String(b).replace("#", ""));
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

/** Black or white text on ``color``, whichever reads better (tokens.on). */
export function on(color) {
  return contrast("FFFFFF", color) >= contrast("111111", color) ? "FFFFFF" : "111111";
}

/** The text colour of a cell on its fill (palette hex, deck_pptx.PALETTES keys), or null when none reads at AA. */
export function inkOn(fill, pal) {
  if (!fill) return pal.ink;
  const bg = { soft: pal.soft, accent: pal.accent, dark: pal.dark }[fill];
  const choices =
    fill === "accent" ? ["FFFFFF", pal.bg, "111111"] : fill === "dark" ? [pal["on-dark"], "FFFFFF"] : [pal.ink, pal.head];
  for (const fg of choices) if (contrast(fg, bg) >= AA) return fg;
  return null;
}

/** The cells of a slide, in order (consecutive parts with the same box). */
export function cells(block) {
  const out = [];
  (block.parts || []).forEach((p, k) => {
    const bx = p.box;
    if (!bx) return;
    const last = out.at(-1);
    if (last && last.box.join() === bx.join() && last.index.at(-1) === k - 1) {
      last.parts.push(p);
      last.index.push(k);
      last.fill = last.fill || p.fill || null;
    } else out.push({ box: [...bx], fill: p.fill || null, parts: [p], index: [k] });
  });
  return out;
}

const overlap = (a, b) =>
  !(a[0] + a[2] <= b[0] || b[0] + b[2] <= a[0] || a[1] + a[3] <= b[1] || b[1] + b[3] <= a[1]);

/** Why this slide cannot be drawn on its grid ([] = it can). */
export function check(block, pal = null) {
  const parts = block.parts || [];
  if (!parts.some((p) => p.box)) return ["no box"];
  const why = [];
  for (const p of parts) {
    if (!p.box) why.push(`${p.t} without a box`);
    else if (!PARTS.includes(p.t)) why.push(`${p.t} cannot sit in a box`);
  }
  const cs = cells(block);
  cs.forEach((c, i) => {
    const b = c.box;
    if (b[0] + b[2] - 1 > COLS || b[1] + b[3] - 1 > ROWS) why.push(`cell ${i + 1} outside the grid`);
    for (const p of c.parts) {
      const [mw, mh] = MIN[p.t] || [2, 1];
      if (b[2] < mw || b[3] < mh) why.push(`cell ${i + 1}: ${p.t} smaller than ${mw}x${mh}`);
    }
    const visual = c.parts.filter((p) => !TEXTUAL.includes(p.t));
    if (visual.length && c.parts.length > 1) why.push(`cell ${i + 1}: a ${visual[0].t} shares its box`);
    if (!visual.length && !fit(c.parts, b, c.fill)[1]) why.push(`cell ${i + 1}: text overflows its box`);
    if (c.fill && pal && inkOn(c.fill, pal) === null) why.push(`cell ${i + 1}: no text colour reads on its fill`);
    for (let j = 0; j < i; j += 1) if (overlap(cs[j].box, b)) why.push(`cells ${j + 1} and ${i + 1} overlap`);
  });
  return why;
}

export const ok = (block, pal = null) => block.layout === "grid" && check(block, pal).length === 0;

/** What the preview and the .pptx draw for a grid slide (grid.plan). */
export function plan(block, pal) {
  return cells(block).map((c) => {
    const kinds = c.parts.map((p) => p.t);
    const cell = { box: c.box, rect: rect(c.box), fill: c.fill, ink: inkOn(c.fill, pal), kinds };
    if (kinds[0] === "kpi") cell.sizes = kpiSizes(c.parts[0], c.box, c.fill);
    else if (kinds[0] === "table") cell.size = tableSize(c.parts[0], c.box);
    else if (TEXTUAL.includes(kinds[0])) cell.size = fit(c.parts, c.box, c.fill)[0];
    return cell;
  });
}
