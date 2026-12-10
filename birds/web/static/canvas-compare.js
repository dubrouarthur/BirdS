// « Afficher les modifications »: what a version changed from the one before, word by word for a document or a deck
// (insertions and deletions in their sentence, as a word processor's comparison shows them) and line by line for
// code (a unified diff with a few lines of context). Pure, no DOM: tests/js/canvas-compare.test.mjs.
//
// The comparison is a longest common subsequence over tokens (words, spaces and punctuation kept, so the text reads
// as written). It is quadratic: past CAP cells it falls back to « all removed, all added » for that section only
// (a whole rewrite, shown honestly), never a frozen page.

import { blockText, diffBlocks } from "./canvas-docdiff.js";

const CAP = 400_000; // tokens(a) × tokens(b) beyond which a section is shown as replaced whole

/** Words, runs of spaces and single punctuation marks, in order (joined back they give the text unchanged). */
export function tokens(s) {
  return String(s ?? "").match(/[0-9A-Za-zÀ-ÖØ-öø-ÿŒœ]+(?:['’][0-9A-Za-zÀ-ÖØ-öø-ÿŒœ]+)*|\s+|[^\s0-9A-Za-zÀ-ÖØ-öø-ÿŒœ]/g) || [];
}

/** [[op, item]] for two sequences, op "=" (kept), "-" (removed) or "+" (added), one entry per item. */
export function diffSeq(a, b) {
  const out = [];
  const push = (op, x) => out.push([op, x]);
  // common head and tail first: an edit in one sentence of a long section stays cheap
  let s = 0;
  while (s < a.length && s < b.length && a[s] === b[s]) s++;
  let e = 0;
  while (e < a.length - s && e < b.length - s && a[a.length - 1 - e] === b[b.length - 1 - e]) e++;
  const A = a.slice(s, a.length - e);
  const B = b.slice(s, b.length - e);
  for (const x of a.slice(0, s)) push("=", x);
  if (A.length * B.length > CAP) {
    for (const x of A) push("-", x);
    for (const x of B) push("+", x);
  } else {
    const n = A.length;
    const m = B.length;
    // lengths of the longest common subsequence of A[i:] and B[j:], one typed row per i
    const L = Array.from({ length: n + 1 }, () => new Uint32Array(m + 1));
    for (let i = n - 1; i >= 0; i--)
      for (let j = m - 1; j >= 0; j--) L[i][j] = A[i] === B[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
    let i = 0;
    let j = 0;
    while (i < n && j < m) {
      if (A[i] === B[j]) {
        push("=", A[i]);
        i++;
        j++;
      } else if (L[i + 1][j] >= L[i][j + 1]) push("-", A[i++]);
      else push("+", B[j++]);
    }
    while (i < n) push("-", A[i++]);
    while (j < m) push("+", B[j++]);
  }
  for (const x of a.slice(a.length - e)) push("=", x);
  return out;
}

/** A word-level comparison of two texts; a lone space between two changes joins them (« -le chat- +un chien+ »
 * reads better than four pieces). */
export function wordDiff(before, after) {
  const raw = diffSeq(tokens(before), tokens(after));
  const out = [];
  let minus = "";
  let plus = "";
  const flush = () => {
    if (minus) out.push(["-", minus]);
    if (plus) out.push(["+", plus]);
    minus = plus = "";
  };
  raw.forEach(([op, x], k) => {
    if (op === "-") minus += x;
    else if (op === "+") plus += x;
    else if ((minus || plus) && /^\s+$/.test(x) && raw[k + 1] && raw[k + 1][0] !== "=") {
      // a lone space between two changes belongs to both sides of one change (each side still reads as its text)
      minus += x;
      plus += x;
    } else {
      flush();
      if (out.at(-1)?.[0] === "=") out.at(-1)[1] += x;
      else out.push(["=", x]);
    }
  });
  flush();
  return out;
}

/** The changed sections or slides of ``newDoc`` against ``oldDoc``: [{id, name, status, title, parts}] where
 * ``title`` and ``parts`` are word diffs (title: the heading; parts: the body as a reader sees it). The document's
 * own title and subtitle come first (id « title ») when they changed. */
export function compareDocs(oldDoc, newDoc) {
  const out = [];
  const head = (d) => [d?.title || "", d?.subtitle || ""].filter(Boolean).join(" — ");
  if (head(oldDoc) !== head(newDoc))
    out.push({ id: "title", name: newDoc?.title || "", status: "changed", title: wordDiff(head(oldDoc), head(newDoc)), body: [] });
  const old = new Map((oldDoc?.blocks || []).map((b) => [b.id, b]));
  for (const c of diffBlocks(oldDoc, newDoc)) {
    const was = old.get(c.id);
    const now = (newDoc?.blocks || []).find((b) => b.id === c.id);
    out.push({
      ...c,
      title: wordDiff(was?.title || "", now?.title || ""),
      body: wordDiff(was ? blockText(was) : "", now ? blockText(now) : ""),
    });
  }
  return out;
}

/** Counts of a word diff: {plus, minus} words (spaces and punctuation are not words). */
export function diffCounts(d) {
  const words = (s) => tokens(s).filter((x) => /[0-9A-Za-zÀ-ÖØ-öø-ÿŒœ]/.test(x)).length;
  let plus = 0;
  let minus = 0;
  for (const [op, x] of d) {
    if (op === "+") plus += words(x);
    else if (op === "-") minus += words(x);
  }
  return { plus, minus };
}

/** A unified line diff: [{op, text, a, b}] (a / b: the line numbers before and after, null on the other side),
 * kept lines farther than ``context`` from a change folded into one {op: "…", n} entry. */
export function lineDiff(before, after, context = 3) {
  const a = String(before ?? "").split("\n");
  const b = String(after ?? "").split("\n");
  const rows = [];
  let i = 1;
  let j = 1;
  for (const [op, line] of diffSeq(a, b)) {
    if (op === "=") rows.push({ op, text: line, a: i++, b: j++ });
    else if (op === "-") rows.push({ op, text: line, a: i++, b: null });
    else rows.push({ op, text: line, a: null, b: j++ });
  }
  const near = rows.map(() => false);
  rows.forEach((r, k) => {
    if (r.op === "=") return;
    for (let d = Math.max(0, k - context); d <= Math.min(rows.length - 1, k + context); d++) near[d] = true;
  });
  const out = [];
  for (let k = 0; k < rows.length; k++) {
    if (near[k]) {
      out.push(rows[k]);
      continue;
    }
    const last = out.at(-1);
    if (last?.op === "…") last.n += 1;
    else out.push({ op: "…", n: 1 });
  }
  return out;
}

/** The changed files of a code page: [{name, status, lines}] (lines: lineDiff). */
export function compareFiles(oldFiles, newFiles) {
  const a = new Map((oldFiles || []).map((f) => [f.name, f.text]));
  const b = new Map((newFiles || []).map((f) => [f.name, f.text]));
  const out = [];
  for (const name of [...b.keys(), ...[...a.keys()].filter((n) => !b.has(n))]) {
    const was = a.get(name);
    const now = b.get(name);
    if (was === now) continue;
    const status = was === undefined ? "added" : now === undefined ? "removed" : "changed";
    out.push({ name, status, lines: lineDiff(was ?? "", now ?? "") });
  }
  return out;
}
