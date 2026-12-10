// The inline marks of a document's text (the editor's bold, italic, underline, code and links), read from and
// written back to the Markdown the document stores: « **gras** », « *italique* », « ++souligné++ », « `code` »,
// « [libellé](https://…) ». A footnote call « [^clé] » is its own run. Pure, no DOM: the same cases run here and
// in birds/canvas/marks.py (tests/fixtures/canvas_marks.json), so the page, the editor and the .docx agree.

const FN = /\[\^([\w-]{1,40})\]/y;
const CODE = /`([^`\n]+)`/y;
const LINK = /\[([^\]\n]+)\]\((https?:\/\/[^)\s]+|mailto:[^)\s]+)\)/y;
// a marker opens before a non-space and closes after one; never inside a word for « * » (« 2*3*4 » is text)
const PAIRS = [
  ["b", "**"],
  ["b", "__"],
  ["u", "++"],
  ["i", "*"],
  ["i", "_"],
];

function closeAt(s, i, mark) {
  // the closing marker for an opening one at i (its text non-empty, no space just inside)
  const start = i + mark.length;
  if (start >= s.length || /\s/.test(s[start])) return -1;
  let j = s.indexOf(mark, start + 1);
  while (j !== -1) {
    // « ***a*** »: the bold closes on the last two stars, the italic inside on the first
    while (mark.length === 2 && s[j + 2] === mark[0]) j++;
    const inside = s.slice(start, j);
    const ok =
      !/\s$/.test(inside) &&
      !inside.includes("\n") &&
      (mark.length !== 1 || (s[j + 1] !== mark && !/\w/.test(s[j + 1] || ""))) &&
      (mark !== "++" || s[j + 2] !== "+");
    if (ok) return j;
    j = s.indexOf(mark, j + 1);
  }
  return -1;
}

function opens(s, i, mark) {
  if (!s.startsWith(mark, i)) return false;
  const before = s[i - 1] || "";
  if (mark.length === 1 && (/\w/.test(before) || s[i + 1] === mark)) return false;
  if ((mark === "++" || mark === "__") && /\w/.test(before)) return false; // « C++ », « snake__case »
  return true;
}

/** [{text, marks: ["b","i","u","code"], href?, fn?}]: the runs of an inline text, in order, with their marks. */
export function markRuns(text, outer = [], href = null) {
  const s = String(text ?? "");
  const out = [];
  let buf = "";
  const flush = () => {
    if (buf) out.push(run(buf, outer, href));
    buf = "";
  };
  let i = 0;
  while (i < s.length) {
    let m;
    FN.lastIndex = i;
    if (s[i] === "[" && (m = FN.exec(s))) {
      flush();
      out.push({ text: "", marks: [...outer], fn: m[1], ...(href ? { href } : {}) });
      i += m[0].length;
      continue;
    }
    CODE.lastIndex = i;
    if (s[i] === "`" && (m = CODE.exec(s))) {
      flush();
      out.push(run(m[1], [...outer, "code"], href));
      i += m[0].length;
      continue;
    }
    LINK.lastIndex = i;
    if (s[i] === "[" && !href && (m = LINK.exec(s))) {
      flush();
      out.push(...markRuns(m[1], outer, m[2]));
      i += m[0].length;
      continue;
    }
    let done = false;
    for (const [k, mark] of PAIRS) {
      if (outer.includes(k) || !opens(s, i, mark)) continue;
      const j = closeAt(s, i, mark);
      if (j < 0) continue;
      flush();
      out.push(...markRuns(s.slice(i + mark.length, j), [...outer, k], href));
      i = j + mark.length;
      done = true;
      break;
    }
    if (done) continue;
    buf += s[i];
    i += 1;
  }
  flush();
  return merge(out);
}

function run(text, marks, href) {
  const r = { text, marks: sortMarks(marks) };
  if (href) r.href = href;
  return r;
}

const ORDER = ["b", "u", "i", "code"];
const sortMarks = (marks) => ORDER.filter((k) => marks.includes(k));
const sameMarks = (a, b) => a.marks.join() === b.marks.join() && (a.href || "") === (b.href || "");

function merge(runs) {
  const out = [];
  for (const r of runs) {
    const last = out.at(-1);
    if (last && !last.fn && !r.fn && sameMarks(last, r)) last.text += r.text;
    else out.push({ ...r, marks: sortMarks(r.marks) });
  }
  return out;
}

const OPEN = { b: "**", u: "++", i: "*" };

/** The Markdown of runs (markRuns' inverse): a link outermost, then bold, underline, italic; code inside. */
export function toMarkdown(runs) {
  let s = "";
  let i = 0;
  const list = merge(runs || []);
  while (i < list.length) {
    // a link spans every consecutive run with the same href
    const href = list[i].href;
    let j = i;
    while (j < list.length && (list[j].href || null) === (href || null)) j++;
    const inner = styled(list.slice(i, j));
    s += href ? `[${inner}](${href})` : inner;
    i = j;
  }
  return s;
}

function styled(runs) {
  let s = "";
  let open = [];
  for (const r of runs) {
    const want = r.marks.filter((k) => k !== "code");
    // close what this run does not carry (from the innermost), open what it adds
    let keep = 0;
    while (keep < open.length && keep < want.length && open[keep] === want[keep]) keep++;
    for (let k = open.length - 1; k >= keep; k--) s += OPEN[open[k]];
    open = open.slice(0, keep);
    for (const k of want.slice(keep)) {
      s += OPEN[k];
      open.push(k);
    }
    if (r.fn) s += `[^${r.fn}]`;
    else s += r.marks.includes("code") ? `\`${r.text}\`` : r.text;
  }
  for (let k = open.length - 1; k >= 0; k--) s += OPEN[open[k]];
  return s;
}

/** True when a text holds a mark the plain inline painter (bold, code) would not draw. */
export const hasRichMarks = (text) => markRuns(text).some((r) => r.href || r.marks.includes("i") || r.marks.includes("u"));
