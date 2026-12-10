// « Bases de connaissances » (docs/KNOWLEDGE.md): the pure part, testable without a page (tests/js/knowledge.test.mjs).
// - the limits, the same as birds/harness/knowledge.py and birds/web/knowledge_api.py (a test reads both);
// - the search, the SAME words and BM25 as the server (fold, stem, words, terms, Index: a parity test compares them on
//   the fixed set), used to preselect the passages a message carries;
// - the bases' list as this device keeps it (localStorage « bird.kb »: names, documents' names and sizes, the projects
//   a base is attached to; the passages themselves live in IndexedDB, knowledge.js);
// - what a turn sends (``turnPayload``), and the « # » of the composer (``hashQuery``, ``matchBases``).

export const KEY = "bird.kb";
export const LIMITS = {
  bases: 20, // bases on this device
  docs: 30, // documents per base
  baseChars: 3_000_000, // text of one base
  docChars: 600_000, // text kept from one document
  fileB64: 3_400_000, // one file sent to be read, base64 (≈ 2.5 MB)
  turnBases: 8, // bases attached to one message
  turnPassages: 80, // passages a message carries
  turnChars: 72_000, // their text together
  passage: 2_000, // one passage, at most (the server's model refuses longer)
};
export const EXTENSIONS = { pdf: "pdf", docx: "docx", xlsx: "xlsx", xlsm: "xlsx", csv: "csv", tsv: "csv", md: "md", markdown: "md", txt: "txt" };
export const ACCEPT = ".pdf,.docx,.xlsx,.xlsm,.csv,.tsv,.md,.markdown,.txt";
const ID = /^[A-Za-z0-9_-]{1,40}$/;

export function kindOf(name) {
  const m = /\.([A-Za-z0-9]{2,8})$/.exec(String(name || ""));
  return (m && EXTENSIONS[m[1].toLowerCase()]) || "";
}

export function newId(bytes = (n) => globalThis.crypto.getRandomValues(new Uint8Array(n))) {
  const abc = "abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789";
  return "k" + Array.from(bytes(11), (b) => abc[b % abc.length]).join("");
}

// ------------------------------------------------------------------ words and BM25 (= birds/harness/knowledge.py)

const STOP = new Set(
  `le la les l un une des de du d et ou en au aux a à ce cet cette ces ma mon mes ta ton tes sa son ses notre nos votre
vos leur leurs je tu il elle on nous vous ils elles me te se y que qui quoi dont où ne pas plus pour par sur avec dans
est sont été être avoir ai as avait ont fait faire faut comme mais donc car si tout tous toute toutes très bien aussi
quel quelle quels quelles combien comment pourquoi quand selon dit dire doit peut peuvent entre sans sous chez lors
the an and or of to in on at for with by from is are was were be been it its this that these those my your our their
i you he she we they me him her us them what which who whom how when where why do does did not no yes can could
should would will shall may might must there here about into than then also any each per according`.split(/\s+/),
);
const SUFFIXES = ["ements", "ement", "ations", "ation", "ments", "ment", "ings", "ing", "euses", "euse", "eurs", "eur",
  "ives", "ive", "ifs", "if", "ees", "ee", "es", "er", "ez", "s", "x", "e"]; // prettier-ignore

export function fold(text) {
  return String(text ?? "")
    .replace(/’/g, "'")
    .normalize("NFKD")
    .replace(/[^\x00-\x7f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ");
}

export function stem(w) {
  if (/^\d+$/.test(w)) return w;
  for (const s of SUFFIXES) if (w.endsWith(s) && w.length - s.length >= 4) return w.slice(0, -s.length);
  return w;
}

export function words(text) {
  const out = [];
  for (const w of fold(text).split(" ")) {
    if (!w || (w.length < 2 && !/^\d+$/.test(w)) || STOP.has(w)) continue;
    out.push(stem(w));
  }
  return out;
}

const K1 = 1.2;
const B = 0.75;
export function termsOf(p) {
  const label = String(p.label || "");
  const head = words(p.head || (label.startsWith("p.") || label.startsWith("§") ? "" : label));
  const name = words(String(p.doc_name || "").replace(/\.[A-Za-z0-9]{2,5}$/, "").replace(/[-_]/g, " "));
  return [...words(p.text || ""), ...head, ...head, ...name];
}

export class Index {
  constructor(items) {
    this.items = items;
    this.terms = items.map(termsOf);
    this.tf = [];
    this.df = new Map();
    for (const ts of this.terms) {
      const counts = new Map();
      for (const x of ts) counts.set(x, (counts.get(x) || 0) + 1);
      this.tf.push(counts);
      for (const x of counts.keys()) this.df.set(x, (this.df.get(x) || 0) + 1);
    }
    this.n = items.length;
    this.avg = this.n ? this.terms.reduce((s, x) => s + x.length, 0) / this.n : 1;
  }

  scores(query) {
    const q = [...new Set(words(query))];
    if (!q.length || !this.n) return [];
    const out = [];
    this.tf.forEach((counts, i) => {
      let s = 0;
      let hit = 0;
      const length = this.terms[i].length || 1;
      for (const x of q) {
        const f = counts.get(x) || 0;
        if (!f) continue;
        hit += 1;
        const df = this.df.get(x);
        const idf = Math.log(1 + (this.n - df + 0.5) / (df + 0.5));
        s += (idf * f * (K1 + 1)) / (f + K1 * (1 - B + (B * length) / this.avg));
      }
      if (s > 0) out.push([s * (1 + 0.15 * (hit === q.length && q.length > 1 ? 1 : 0)), i]);
    });
    out.sort((a, b) => b[0] - a[0] || a[1] - b[1]);
    return out;
  }

  search(query, k = 5, perPart = 2) {
    const got = [];
    const seen = new Map();
    for (const [score, i] of this.scores(query)) {
      const p = this.items[i];
      const key = `${p.base}|${p.doc}|${p.part}`;
      if ((seen.get(key) || 0) >= perPart) continue;
      seen.set(key, (seen.get(key) || 0) + 1);
      got.push({ ...p, score });
      if (got.length >= k) break;
    }
    return got;
  }
}

// ------------------------------------------------------------------ the list kept on this device

/** A base as kept: {id, name, docs: [{id, name, kind, size, chars, parts, passages, scanned, truncated, added}],
 * projects: [project id], created, updated}. Anything malformed is dropped. */
export function cleanBase(b) {
  if (!b || typeof b !== "object" || !ID.test(String(b.id || ""))) return null;
  const name = String(b.name || "").replace(/\s+/g, " ").trim().slice(0, 60);
  if (!name) return null;
  const docs = (Array.isArray(b.docs) ? b.docs : [])
    .filter((d) => d && ID.test(String(d.id || "")) && String(d.name || "").trim() && kindOf(d.name))
    .slice(0, LIMITS.docs)
    .map((d) => ({
      id: d.id,
      name: String(d.name).slice(0, 160),
      kind: kindOf(d.name),
      size: Math.max(0, Number(d.size) || 0),
      chars: Math.max(0, Number(d.chars) || 0),
      parts: Math.max(0, Number(d.parts) || 0),
      passages: Math.max(0, Number(d.passages) || 0),
      scanned: Math.max(0, Number(d.scanned) || 0),
      truncated: !!d.truncated,
      added: Number(d.added) || 0,
    }));
  const projects = (Array.isArray(b.projects) ? b.projects : []).map(String).filter((x) => x && x.length <= 40).slice(0, 20);
  return { id: b.id, name, docs, projects, created: Number(b.created) || 0, updated: Number(b.updated) || 0 };
}

export function readBases(raw) {
  try {
    const list = JSON.parse(raw || "[]");
    return (Array.isArray(list) ? list : []).map(cleanBase).filter(Boolean).slice(0, LIMITS.bases);
  } catch {
    return [];
  }
}

export const baseChars = (b) => (b?.docs || []).reduce((n, d) => n + (d.chars || 0), 0);
export const basePassages = (b) => (b?.docs || []).reduce((n, d) => n + (d.passages || 0), 0);

/** Why a file cannot join a base, or "" (the reasons are i18n keys « kb.why.<reason> »). */
export function refuse(base, file, b64Length = 0) {
  if (!kindOf(file?.name)) return "type";
  if ((base?.docs || []).length >= LIMITS.docs) return "docs";
  if ((base?.docs || []).some((d) => d.name === file.name)) return "same";
  if (b64Length > LIMITS.fileB64 || (file?.size || 0) > (LIMITS.fileB64 * 3) / 4) return "size";
  if (baseChars(base) >= LIMITS.baseChars) return "full";
  return "";
}

/** A name for a new base: the words typed, else « Base n ». */
export function uniqueName(list, name) {
  const base = String(name || "").replace(/\s+/g, " ").trim().slice(0, 60);
  const taken = new Set(list.map((b) => fold(b.name).trim()));
  if (!taken.has(fold(base).trim())) return base;
  for (let i = 2; i < 100; i++) {
    const n = `${base.slice(0, 55)} (${i})`;
    if (!taken.has(fold(n).trim())) return n;
  }
  return base;
}

// ------------------------------------------------------------------ the « # » of the composer

/** The « #mot » being typed at the caret: {start, end, q}, or null. A « # » inside a word (« C# ») is not one. */
export function hashQuery(text, caret) {
  const before = String(text || "").slice(0, caret);
  const m = /(^|\s)#([^\s#]{0,40})$/u.exec(before);
  if (!m) return null;
  const start = before.length - m[2].length - 1;
  return { start, end: caret, q: m[2] };
}

export function matchBases(list, q) {
  const f = fold(q).trim();
  const out = list.filter((b) => !f || fold(b.name).includes(f));
  return out.sort((a, b) => Number(fold(b.name).startsWith(f)) - Number(fold(a.name).startsWith(f))).slice(0, 8);
}

// ------------------------------------------------------------------ what a turn sends

/** The bases of a turn: the ones attached to the conversation with « # » (explicit for this message when just
 * picked), and those attached to its project. */
export function turnBases(list, conv) {
  const ids = new Set(Array.isArray(conv?.kb) ? conv.kb : []);
  const proj = conv?.project ? list.filter((b) => b.projects.includes(conv.project)).map((b) => b.id) : [];
  for (const id of proj) ids.add(id);
  return list.filter((b) => ids.has(b.id)).slice(0, LIMITS.turnBases);
}

/** The passages the message carries: the best for the person's words (and the previous question, for a follow-up),
 * within the turn's caps. ``passages``: every passage of the bases, each with {base, doc, id, part, label, head,
 * at, text, doc_name}. */
export function preselect(passages, words_, previous = "") {
  const idx = new Index(passages);
  const take = [];
  const seen = new Set();
  let chars = 0;
  const add = (p) => {
    const key = `${p.base}/${p.doc}/${p.id}`;
    if (seen.has(key) || take.length >= LIMITS.turnPassages) return;
    const text = String(p.text || "").slice(0, LIMITS.passage);
    if (chars + text.length > LIMITS.turnChars) return;
    seen.add(key);
    chars += text.length;
    take.push({ base: p.base, doc: p.doc, id: p.id, part: p.part || 0, label: String(p.label || "").slice(0, 120), head: String(p.head || "").slice(0, 240), at: p.at || 0, text });
  };
  for (const p of idx.search(words_, 60, 4)) add(p);
  if (previous) for (const p of idx.search(previous, 20, 2)) add(p);
  return take;
}

export function turnPayload(bases, passages, words_, { explicit = false, previous = "" } = {}) {
  if (!bases.length) return {};
  return {
    knowledge: {
      bases: bases.map((b) => ({ id: b.id, name: b.name, docs: b.docs.map((d) => ({ id: d.id, name: d.name, kind: d.kind, parts: d.parts })) })),
      passages: preselect(passages, words_, previous),
      explicit: !!explicit,
      totals: { docs: bases.reduce((n, b) => n + b.docs.length, 0), passages: bases.reduce((n, b) => n + basePassages(b), 0) },
    },
  };
}

/** « bird-kb://<base>/<doc>/<passage> » → its parts, or null. */
export function parseUrl(url) {
  const m = /^bird-kb:\/\/([A-Za-z0-9_-]{1,40})\/([A-Za-z0-9_-]{1,40})\/(\d{1,5}\.\d{1,4})$/.exec(String(url || ""));
  return m ? { base: m[1], doc: m[2], passage: m[3] } : null;
}

// ------------------------------------------------------------------ « Bird sur mesure »

export const READY = { try: 100, good: 500, solid: 2000 }; // = birds/harness/knowledge_dataset.py

export function readiness(n) {
  const level = n >= READY.solid ? "solid" : n >= READY.good ? "good" : n >= READY.try ? "try" : "few";
  const next = n < READY.try ? READY.try : n < READY.good ? READY.good : n < READY.solid ? READY.solid : null;
  return { ready: n, level, next };
}

export const sourceKey = (p) => `${p.base}/${p.doc}/${p.id}`;
