// A section of a document as a ProseMirror document, and back. The schema is the document's own block tree
// (birds/canvas/dsl.py): paragraphs of a text, sub-headings, lists, callouts, tables, and every other part (a
// picture, a chart, key figures…) as one atom that the editor moves or deletes but never rewrites. Inline marks are
// the Markdown the document stores (canvas-marks.js): bold, italic, underline, code, links, footnote calls.
//
// Untouched stays byte-identical: each node keeps where it came from (its part, its paragraph) and the text it was
// read from; a node whose text did not change gives back that text, a part whose nodes all came back unchanged gives
// back the very part object. Pure: no DOM, no view (tests/js/canvas-pmdoc.test.mjs runs it in node).
import { Schema, tableNodes } from "./vendor/prosemirror/prosemirror.min.js";
import { markRuns, toMarkdown } from "./canvas-marks.js";

// a chunk of a text written in block Markdown (a table, a list, a heading, a quote, a fenced code): kept as its source,
// edited as plain text (never half-read into nodes and written back different)
const BLOCK_MD = /^\s{0,3}(\||[-*+]\s|\d{1,3}[.)]\s|#{1,6}\s|>|```|~~~)/m;
const MAX_MERGES = 32;

const tn = tableNodes({ tableGroup: "block", cellContent: "inline*", cellAttributes: {} });
const fromPart = { pid: { default: null } };

export const schema = new Schema({
  nodes: {
    doc: { content: "block+" },
    paragraph: {
      group: "block",
      content: "inline*",
      // pid: the part it came from; ci: its index among that text's paragraphs; src/norm: the text it was read from
      attrs: { pid: { default: null }, ci: { default: null }, src: { default: null }, norm: { default: null } },
      parseDOM: [{ tag: "p" }],
      toDOM: () => ["p", { class: "cv-para" }, 0],
    },
    heading: {
      group: "block",
      content: "inline*",
      defining: true,
      attrs: { level: { default: 2 }, pid: { default: null }, src: { default: null }, norm: { default: null } },
      parseDOM: [1, 2, 3, 4, 5, 6].map((n) => ({ tag: `h${n}`, getAttrs: () => ({ level: n <= 2 ? 2 : 3 }) })),
      toDOM: (n) => [n.attrs.level === 2 ? "h4" : "h5", { class: n.attrs.level === 2 ? "cv-h2" : "cv-h3" }, 0],
    },
    callout: {
      group: "block",
      content: "inline*",
      defining: true,
      attrs: { tone: { default: "info" }, pid: { default: null }, src: { default: null }, norm: { default: null } },
      parseDOM: [{ tag: "aside", getAttrs: (d) => ({ tone: d.getAttribute("data-tone") || "info" }) }],
      toDOM: (n) => ["aside", { class: `cv-callout cv-tone-${n.attrs.tone === "ok" ? "key" : n.attrs.tone}`, "data-tone": n.attrs.tone }, ["p", 0]],
    },
    md: {
      // a block of Markdown kept as its source text (a table or a list written inside a paragraph)
      group: "block",
      content: "text*",
      marks: "",
      code: true,
      defining: true,
      attrs: { pid: { default: null }, ci: { default: null }, src: { default: null } },
      parseDOM: [{ tag: "pre[data-md]", preserveWhitespace: "full" }],
      toDOM: () => ["pre", { class: "cv-pm-md", "data-md": "1" }, 0],
    },
    bullet_list: {
      group: "block",
      content: "list_item+",
      attrs: fromPart,
      parseDOM: [{ tag: "ul" }],
      toDOM: () => ["ul", { class: "cv-list" }, 0],
    },
    ordered_list: {
      group: "block",
      content: "list_item+",
      attrs: fromPart,
      parseDOM: [{ tag: "ol" }],
      toDOM: () => ["ol", { class: "cv-list" }, 0],
    },
    list_item: {
      content: "paragraph",
      defining: true,
      attrs: { sub: { default: false } },
      parseDOM: [{ tag: "li" }],
      toDOM: (n) => ["li", n.attrs.sub ? { class: "cv-sub" } : {}, 0],
    },
    table: { ...tn.table, attrs: { pid: { default: null } } },
    table_row: tn.table_row,
    table_cell: tn.table_cell,
    table_header: tn.table_header,
    part: {
      // any other part (a picture, a chart, key figures, a quote…): one atom, its part kept as it is
      group: "block",
      atom: true,
      selectable: true,
      draggable: true,
      attrs: { pid: { default: null }, kind: { default: "" }, label: { default: "" } },
      toDOM: (n) => ["div", { class: "cv-pm-part", "data-kind": n.attrs.kind }, n.attrs.label],
    },
    fn: {
      // a footnote call « [^key] »: one atom (Backspace removes it whole)
      group: "inline",
      inline: true,
      atom: true,
      attrs: { key: {} },
      parseDOM: [{ tag: "sup[data-fn]", getAttrs: (d) => ({ key: d.getAttribute("data-fn") }) }],
      toDOM: (n) => ["sup", { class: "cv-fn", "data-fn": n.attrs.key }, `[${n.attrs.key}]`],
    },
    hard_break: {
      group: "inline",
      inline: true,
      selectable: false,
      parseDOM: [{ tag: "br" }],
      toDOM: () => ["br"],
    },
    text: { group: "inline" },
  },
  marks: {
    link: {
      attrs: { href: {} },
      inclusive: false,
      parseDOM: [
        {
          tag: "a[href]",
          getAttrs: (d) => (/^(https?:|mailto:)/i.test(d.getAttribute("href") || "") ? { href: d.getAttribute("href") } : false),
        },
      ],
      toDOM: (m) => ["a", { href: m.attrs.href, rel: "noopener noreferrer", target: "_blank" }, 0],
    },
    strong: {
      parseDOM: [
        { tag: "strong" },
        { tag: "b", getAttrs: (d) => !/font-weight:\s*(normal|[1-4]00)/i.test(d.getAttribute("data-style") || "") && null },
        { tag: "[data-style]", getAttrs: (d) => /font-weight:\s*(bold|[6-9]00)/i.test(d.getAttribute("data-style")) && null },
      ],
      toDOM: () => ["strong", 0],
    },
    underline: {
      parseDOM: [{ tag: "u" }, { tag: "[data-style]", getAttrs: (d) => /text-decoration[^;]*underline/i.test(d.getAttribute("data-style")) && null }],
      toDOM: () => ["u", 0],
    },
    em: {
      parseDOM: [{ tag: "i" }, { tag: "em" }, { tag: "[data-style]", getAttrs: (d) => /font-style:\s*italic/i.test(d.getAttribute("data-style")) && null }],
      toDOM: () => ["em", 0],
    },
    code: { parseDOM: [{ tag: "code" }], toDOM: () => ["code", 0] },
  },
});

const MARK = { b: "strong", i: "em", u: "underline", code: "code" };
const KEY = { strong: "b", em: "i", underline: "u", code: "code" };

/** The inline nodes of a Markdown text (a « \n » is a line break). */
export function inline(text) {
  const out = [];
  String(text ?? "")
    .split("\n")
    .forEach((line, li) => {
      if (li) out.push(schema.nodes.hard_break.create());
      for (const r of markRuns(line)) {
        const marks = r.marks.map((k) => schema.marks[MARK[k]].create());
        if (r.href) marks.unshift(schema.marks.link.create({ href: r.href }));
        if (r.fn) out.push(schema.nodes.fn.create({ key: r.fn }, null, marks));
        else if (r.text) out.push(schema.text(r.text, marks));
      }
    });
  return out;
}

/** The Markdown of a node's inline content (inline()'s inverse). */
export function inlineText(node) {
  const lines = [[]];
  node.forEach((c) => {
    if (c.type.name === "hard_break") return lines.push([]);
    const href = c.marks.find((m) => m.type.name === "link")?.attrs.href;
    const marks = c.marks.map((m) => KEY[m.type.name]).filter(Boolean);
    const run = { text: c.isText ? c.text : "", marks, ...(href ? { href } : {}) };
    if (c.type.name === "fn") run.fn = c.attrs.key;
    lines.at(-1).push(run);
  });
  return lines.map((l) => toMarkdown(l)).join("\n");
}

const norm = (text) => {
  // the text as the editor writes it back: what an untouched node is compared with
  const n = schema.nodes.paragraph.create(null, inline(text));
  return inlineText(n);
};

/** Is this text cell or line read back as it was? Then its exact source is kept. */
const back = (node) => {
  const now = node.type.name === "md" ? node.textContent : inlineText(node);
  return node.attrs.src !== null && now === node.attrs.norm ? node.attrs.src : now;
};

function textNodes(p, pid) {
  const chunks = String(p.text ?? "").split(/\n{2,}/);
  return chunks.map((c, ci) =>
    BLOCK_MD.test(c)
      ? schema.nodes.md.create({ pid, ci, src: c }, c ? schema.text(c) : null)
      : schema.nodes.paragraph.create({ pid, ci, src: c, norm: norm(c) }, inline(c)),
  );
}

function tableNode(p, pid) {
  const rows = (p.rows || []).filter(Array.isArray);
  const width = Math.max(1, ...rows.map((r) => r.length));
  const spans = new Map();
  const covered = new Set();
  for (const m of Array.isArray(p.merge) ? p.merge.slice(0, MAX_MERGES) : []) {
    const [r, c, rs, cs] = m;
    spans.set(`${r}:${c}`, [rs, cs]);
    for (let i = r; i < r + rs; i++) for (let j = c; j < c + cs; j++) if (i !== r || j !== c) covered.add(`${i}:${j}`);
  }
  const trs = rows.map((r, i) => {
    const cells = [];
    for (let j = 0; j < width; j++) {
      if (covered.has(`${i}:${j}`)) continue;
      const [rowspan, colspan] = spans.get(`${i}:${j}`) || [1, 1];
      const type = i === 0 ? schema.nodes.table_header : schema.nodes.table_cell;
      cells.push(type.create({ rowspan, colspan }, inline(String(r[j] ?? ""))));
    }
    return schema.nodes.table_row.create(null, cells);
  });
  return schema.nodes.table.create({ pid }, trs);
}

/** A section's parts as a ProseMirror document. ``label(part)``: the text an atom shows (a figure's caption). */
export function partsToDoc(parts, label = (p) => p.caption || p.title || p.t) {
  const blocks = [];
  (parts || []).forEach((p, pid) => {
    if (p.t === "text") blocks.push(...textNodes(p, pid));
    else if (p.t === "heading") {
      const level = (p.level || 2) <= 2 ? 2 : 3;
      blocks.push(schema.nodes.heading.create({ level, pid, src: p.text, norm: norm(p.text) }, inline(p.text)));
    } else if (p.t === "callout")
      blocks.push(schema.nodes.callout.create({ tone: p.tone || "info", pid, src: p.text, norm: norm(p.text) }, inline(p.text)));
    else if (p.t === "list" && (p.items || []).length) {
      const items = p.items.map((it) =>
        schema.nodes.list_item.create(
          { sub: /^\s{2}/.test(it) },
          schema.nodes.paragraph.create({ src: it.trim(), norm: norm(it.trim()) }, inline(it.trim())),
        ),
      );
      blocks.push((p.ordered ? schema.nodes.ordered_list : schema.nodes.bullet_list).create({ pid }, items));
    } else if (p.t === "table" && (p.rows || []).length) blocks.push(tableNode(p, pid));
    else blocks.push(schema.nodes.part.create({ pid, kind: p.t, label: String(label(p) || "") }));
  });
  if (!blocks.length) blocks.push(schema.nodes.paragraph.create());
  return schema.nodes.doc.create(null, blocks);
}

/** The table's rows (a full grid, a merged area's other cells empty) and its merges [[r, c, rowspan, colspan]]. */
export function tableRows(node) {
  const grid = [];
  const merge = [];
  node.forEach((row, _o, i) => {
    grid[i] ||= [];
    let j = 0;
    row.forEach((cell) => {
      while (grid[i][j] !== undefined) j++;
      const { rowspan, colspan } = cell.attrs;
      for (let a = 0; a < rowspan; a++)
        for (let b = 0; b < colspan; b++) {
          grid[i + a] ||= [];
          grid[i + a][j + b] = a || b ? "" : inlineText(cell);
        }
      if (rowspan > 1 || colspan > 1) merge.push([i, j, rowspan, colspan]);
      j += colspan;
    });
  });
  const width = Math.max(0, ...grid.map((r) => r.length));
  return { rows: grid.map((r) => Array.from({ length: width }, (_, j) => r[j] ?? "")), merge: merge.slice(0, MAX_MERGES) };
}

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

/** The parts of an edited section. ``orig``: the parts it was opened on: a part whose nodes all came back unchanged
 * is that very object (byte-identical), every other part is written from the nodes. */
export function docToParts(doc, orig) {
  const out = [];
  let run = null; // consecutive paragraphs and Markdown blocks: one text part
  const endRun = () => {
    if (!run) return;
    const o = run.pid !== null ? orig[run.pid] : null;
    const whole =
      o?.t === "text" &&
      run.nodes.every((n, i) => n.attrs.pid === run.pid && n.attrs.ci === i && back(n) === n.attrs.src) &&
      run.nodes.length === String(o.text ?? "").split(/\n{2,}/).length;
    if (whole) out.push(o);
    else {
      const text = run.nodes.map(back).join("\n\n").replace(/\n{3,}/g, "\n\n").trim();
      if (text) out.push({ t: "text", text });
    }
    run = null;
  };
  doc.forEach((n) => {
    const name = n.type.name;
    if (name === "paragraph" || name === "md") {
      const pid = n.attrs.pid;
      if (run && pid !== null && run.pid !== null && pid !== run.pid) endRun();
      if (run && pid !== null && run.pid === pid && n.attrs.ci !== null && n.attrs.ci <= run.nodes.at(-1).attrs.ci) endRun();
      run ||= { pid, nodes: [] };
      if (run.pid === null) run.pid = pid;
      run.nodes.push(n);
      return;
    }
    endRun();
    const o = n.attrs.pid !== null && n.attrs.pid !== undefined ? orig[n.attrs.pid] : null;
    if (name === "heading") {
      const text = back(n);
      if (!text.trim()) return;
      const kept = o?.t === "heading" && o.text === text && ((o.level || 2) <= 2 ? 2 : 3) === n.attrs.level;
      out.push(kept ? o : { t: "heading", text, level: n.attrs.level });
    } else if (name === "callout") {
      const text = back(n);
      if (!text.trim()) return;
      out.push(o?.t === "callout" && o.text === text && (o.tone || "info") === n.attrs.tone ? o : { t: "callout", tone: n.attrs.tone, text });
    } else if (name === "bullet_list" || name === "ordered_list") {
      const items = [];
      n.forEach((li) => {
        const text = back(li.firstChild);
        if (text.trim()) items.push(li.attrs.sub ? `  ${text}` : text);
      });
      if (!items.length) return;
      const ordered = name === "ordered_list";
      const kept = o?.t === "list" && !!o.ordered === ordered && same(o.items.map((x) => (/^\s{2}/.test(x) ? `  ${x.trim()}` : x.trim())), items);
      out.push(kept ? o : { t: "list", items, ordered });
    } else if (name === "table") {
      const { rows, merge } = tableRows(n);
      const kept = o?.t === "table" && same(o.rows, rows) && same(o.merge || [], merge);
      out.push(kept ? o : merge.length ? { t: "table", rows, merge } : { t: "table", rows });
    } else if (name === "part" && o) out.push(o);
  });
  endRun();
  return out;
}
