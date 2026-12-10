// What a document version changed from the one before, section by section (pure: no DOM, tested in
// tests/js/canvas-docdiff.test.mjs). The same reading as the server's birds/canvas/docops.diff: words counted as
// multisets, a section « changed » when its bytes differ, « added » / « removed » by id. A model edit arrives with
// the server's own list (ev.changes); a change made by hand is diffed here.

const WORD = /[0-9A-Za-zÀ-ÖØ-öø-ÿŒœ]+(?:['’][0-9A-Za-zÀ-ÖØ-öø-ÿŒœ]+)*/g;

function partText(p) {
  if (!p) return "";
  if (p.t === "list" || p.t === "timeline") return (p.items || []).map((x) => (typeof x === "string" ? x : `${x.title || ""} ${x.text || ""}`)).join(" ");
  if (p.t === "table" || p.t === "chart") return [p.title || "", ...(p.columns || []), ...(p.rows || []).flat()].join(" ");
  if (p.t === "kpi") return (p.items || []).map((k) => `${k.value || ""} ${k.label || ""}`).join(" ");
  if (p.t === "image") return `${p.caption || ""} ${p.alt || ""}`;
  return `${p.text || ""} ${p.by || ""}`;
}

/** The body of a block as a reader sees it, one line per paragraph, list item or table row (the comparison view of
 * canvas-compare.js shows it word by word); a slide's speaker notes last. */
export function blockText(b) {
  const lines = [];
  for (const p of b?.parts || []) {
    if (p.t === "list" || p.t === "timeline")
      for (const x of p.items || [])
        lines.push(typeof x === "string" ? x.trim() : [x.when || x.title || "", x.what || x.text || ""].join(" ").trim());
    else if (p.t === "table" || p.t === "chart") {
      if (p.title) lines.push(p.title);
      if (p.columns) lines.push(p.columns.join(" · "));
      for (const r of p.rows || []) lines.push(r.join(" · "));
    } else if (p.t === "kpi") for (const k of p.items || []) lines.push(`${k.value || ""} ${k.label || ""}`.trim());
    else if (p.t === "image") lines.push(String(p.caption || p.alt || "").trim()); // its words once, not twice
    else lines.push(partText(p).trim());
  }
  if (b?.notes) lines.push(b.notes);
  return lines.filter(Boolean).join("\n");
}

/** The words a reader sees in a block (title and parts), lower-cased. */
export function blockWords(b) {
  const text = [b?.title || "", ...(b?.parts || []).map(partText)].join(" ");
  return (text.match(WORD) || []).map((w) => w.toLowerCase());
}

function counts(words) {
  const m = new Map();
  for (const w of words) m.set(w, (m.get(w) || 0) + 1);
  return m;
}

function overlap(a, b) {
  const x = counts(a);
  let n = 0;
  for (const [w, k] of counts(b)) n += Math.min(k, x.get(w) || 0);
  return n;
}

// the same content whatever the order of the keys (the server may write a chart's keys in another order: live
// 10/12/2026, « Consommation » shown changed by a picture inserted elsewhere), like docops.fingerprint's sort_keys
function canon(x) {
  if (Array.isArray(x)) return `[${x.map(canon).join(",")}]`;
  if (x && typeof x === "object")
    return `{${Object.keys(x)
      .sort()
      .map((k) => `${JSON.stringify(k)}:${canon(x[k])}`)
      .join(",")}}`;
  return JSON.stringify(x) ?? "null";
}
const same = (a, b) => canon(a) === canon(b);

/** [{name, status, plus, minus, id}] for the version strip: one entry per section added, removed or changed. */
export function diffBlocks(oldDoc, newDoc) {
  const old = new Map((oldDoc?.blocks || []).map((b) => [b.id, b]));
  const cur = new Map((newDoc?.blocks || []).map((b) => [b.id, b]));
  const out = [];
  for (const b of newDoc?.blocks || []) {
    const was = old.get(b.id);
    if (!was) {
      out.push({ id: b.id, name: b.title || b.id, status: "added", plus: blockWords(b).length, minus: 0 });
    } else if (!same(was, b)) {
      const a = blockWords(was);
      const z = blockWords(b);
      const kept = overlap(a, z);
      out.push({ id: b.id, name: b.title || b.id, status: "changed", plus: z.length - kept, minus: a.length - kept });
    }
  }
  for (const [id, b] of old)
    if (!cur.has(id)) out.push({ id, name: b.title || id, status: "removed", plus: 0, minus: blockWords(b).length });
  return out;
}
