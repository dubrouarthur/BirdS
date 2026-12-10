// Find and replace across a canvas deliverable (a document, a deck), and a document's size in words. Pure, no DOM:
// tests/js/canvas-find.test.mjs. The texts are those a person can edit in place (canvas.js setPath): titles, notes,
// paragraphs, list items, table cells, callouts, quotes, cards, timelines. Never a program (a code part), an
// address, an image's query, a chart's numbers nor a footnote key: replacing a word must not break what is drawn.

const SKIP = new Set([
  "id", "type", "kind", "layout", "theme", "tone", "lang", "src", "url", "href", "query", "credit", "license",
  "licence", "key", "n", "ref", "align", "style", "chart", "series", "values", "data", "w", "h", "image", "media",
  "fill", "box",
]); // prettier-ignore

/** Calls ``visit(holder, key)`` for every editable string of ``doc`` (holder[key] is the string). */
export function eachText(doc, visit) {
  if (!doc || typeof doc !== "object") return;
  for (const k of ["title", "subtitle"]) if (typeof doc[k] === "string") visit(doc, k);
  const walk = (node) => {
    if (Array.isArray(node)) {
      node.forEach((x, i) => {
        if (typeof x === "string") visit(node, i);
        else walk(x);
      });
    } else if (node && typeof node === "object") {
      if (node.type === "code" || node.type === "chart" || node.type === "image") {
        // a figure keeps its drawing; only the words under it are text
        if (typeof node.caption === "string") visit(node, "caption");
        return;
      }
      for (const [k, x] of Object.entries(node)) {
        if (SKIP.has(k)) continue;
        if (typeof x === "string") visit(node, k);
        else walk(x);
      }
    }
  };
  for (const b of doc.blocks || []) {
    for (const k of ["title", "notes"]) if (typeof b[k] === "string") visit(b, k);
    walk(b.parts || []);
  }
}

const escapeRx = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** The expression that finds ``needle`` as text (never as a pattern), or null for an empty one. ``word``: whole
 * words only (« art » does not match « article », accents included). */
export function matcher(needle, { caseSensitive = false, word = false } = {}) {
  const s = String(needle ?? "");
  if (!s.trim()) return null;
  const body = escapeRx(s);
  const src = word ? `(?<![\\p{L}\\p{N}_])${body}(?![\\p{L}\\p{N}_])` : body;
  return new RegExp(src, `gu${caseSensitive ? "" : "i"}`);
}

/** How many times ``needle`` is written in the editable texts of ``doc``. */
export function countMatches(doc, needle, opts) {
  const rx = matcher(needle, opts);
  if (!rx) return 0;
  let n = 0;
  eachText(doc, (o, k) => {
    n += (String(o[k]).match(rx) || []).length;
  });
  return n;
}

/** Replaces every ``needle`` by ``by`` in ``doc`` (changed in place); the number of replacements. The replacement
 * is text: « $1 » or « $& » are written as they are. */
export function replaceAll(doc, needle, by, opts) {
  const rx = matcher(needle, opts);
  if (!rx) return 0;
  const out = String(by ?? "");
  let n = 0;
  eachText(doc, (o, k) => {
    const before = String(o[k]);
    const after = before.replace(rx, () => {
      n += 1;
      return out;
    });
    if (after !== before) o[k] = after;
  });
  return n;
}

const WORD = /[\p{L}\p{N}]+(?:[’'-][\p{L}\p{N}]+)*/gu;
const MARKS = /\*\*|__|`|\[(?=[^\]]+\]\()/g; // dropped where they stand (« L'**arbre** » is one word)
const CALLS = /\[\^[^\]]+\]|\]\([^)\s]+\)/g; // a note call, a link's address: not words

/** {words, minutes}: the words a reader reads (markers and note calls left out) and the reading time at 230 words a
 * minute, at least one minute for any text. */
export function docStats(doc) {
  let words = 0;
  eachText(doc, (o, k) => {
    words += (String(o[k]).replace(CALLS, " ").replace(MARKS, "").match(WORD) || []).length;
  });
  return { words, minutes: words ? Math.max(1, Math.round(words / 230)) : 0 };
}

/** Wraps the selection [start, end) of ``text`` in ``mark`` (« ** », « ` »), or unwraps it when it already is:
 * {text, start, end} with the selection on the same words. An empty selection gets the pair, caret inside. */
export function toggleMark(text, start, end, mark) {
  const s = String(text ?? "");
  const a = Math.min(s.length, Math.max(0, Math.min(start, end)));
  const b = Math.min(s.length, Math.max(start, end));
  const m = mark.length;
  if (s.slice(a - m, a) === mark && s.slice(b, b + m) === mark)
    return { text: s.slice(0, a - m) + s.slice(a, b) + s.slice(b + m), start: a - m, end: b - m };
  const inner = s.slice(a, b);
  if (inner.length >= 2 * m && inner.startsWith(mark) && inner.endsWith(mark))
    return { text: s.slice(0, a) + inner.slice(m, -m) + s.slice(b), start: a, end: b - 2 * m };
  // the spaces around a selection stay outside the marks (« ** mot** » is not bold)
  const lead = inner.length - inner.trimStart().length;
  const tail = inner.length - inner.trimEnd().length;
  const core = inner.slice(lead, inner.length - tail);
  if (!core && inner) return { text: s, start: a, end: b };
  return {
    text: s.slice(0, a + lead) + mark + core + mark + s.slice(b - tail),
    start: a + lead + m,
    end: a + lead + m + core.length,
  };
}
