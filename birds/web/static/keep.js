import { accountHistory, sessionFiles } from "./chat-memory.js";
import { MAX_UPLOAD_BYTES } from "./sync-data.js";
// Hosted chats use RAM. Standalone history and project files use IndexedDB.
import { familyOf, officeFamily } from "./workbook-family.js";

export const KEEP_BYTES = 40_000_000;
export const KEEP_DAYS = 30;
export const KEEP_FILE_B64 = 400_000;
const GENERATED_IMAGE = /^bird-image-[0-9a-f]{8}-v\d{1,3}\.jpg$/;
const OFFICE = /\.(?:docx|pptx|xls[xm]?)$/i;
const revisionFile = f => OFFICE.test(f.name) || (f.mime === "application/pdf" && /\.pdf$/i.test(f.name));
const DB = "bird-files";
const STORE = "files";

let opening = null;
function db() {
  if (opening) return opening;
  opening = new Promise((resolve) => {
    const failed = () => { opening = null; resolve(null); };
    try {
      const req = indexedDB.open(DB, 1);
      req.onupgradeneeded = () => {
        const s = req.result.createObjectStore(STORE, { keyPath: "key" });
        s.createIndex("conv", "conv");
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = failed;
      req.onblocked = () => {
        // The upgrade is still pending. Don't queue more opens behind it.
        req.onsuccess = () => { req.result.close(); failed(); };
        resolve(null);
      };
    } catch {
      queueMicrotask(failed); // reset after assigning opening
    }
  });
  return opening;
}

function run(mode, fn) {
  return db().then(
    (d) =>
      d &&
      new Promise((resolve) => {
        try {
          const tx = d.transaction(STORE, mode);
          const out = fn(tx.objectStore(STORE));
          tx.oncomplete = () => resolve(out?.result ?? out ?? true);
          tx.onerror = tx.onabort = () => resolve(null);
        } catch {
          resolve(null);
        }
      }),
  );
}

export const blobs = new Map();

const sizeOf = (v) => (typeof v === "string" ? v.length : v?.size || 0);

export async function keep(conv, kind, name, value) {
  const rec = { key: `${conv}/${kind}/${name}`, conv, kind, name, value, bytes: sizeOf(value.content ?? value.blob), at: Date.now() };
  const inMemory = accountHistory && !isProjectRow(rec);
  const largeDoc = inMemory && kind === "doc" && value.encoding === "base64";
  if (rec.bytes > (largeDoc ? 4 * Math.ceil(MAX_UPLOAD_BYTES / 3) : KEEP_BYTES / 4)) return false;
  if (inMemory) {
    sessionFiles.set(rec.key, rec);
    for (const key of planPrune([...sessionFiles.values()])) sessionFiles.delete(key);
    return sessionFiles.has(rec.key);
  }
  const ok = await run("readwrite", (s) => s.put(rec));
  if (ok) prune();
  return !!ok;
}

// Stable identity across revisions with identical names.
export function generatedKey(turn, file) {
  if (!turn?.id || turn.shared || !file?.name) return "";
  const name = `${turn.id}:${file.name}`;
  if (GENERATED_IMAGE.test(file.name)) return name; // previous versions used this key
  return revisionFile(file) && /^[a-f0-9]{32}$/.test(file.localRevision || "")
    ? `${name}:${file.localRevision}` : "";
}

// A replay covers only the last request. Keep prior deliveries and local work.
export function replayFiles(files, base = 0) {
  return files.filter(f => f.nativeEdit || base-- > 0 || f.wb || f.recoveredByRetry);
}

// Mirror deckcode._slug. A year can be part of the title itself.
export function deckSlug(title) {
  return String(title || "presentation").normalize("NFKD").replace(/[^\x00-\x7f]/g, "")
    .toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 40) || "presentation";
}

// Compare possible reissues lazily. Never persist comparison keys.
const indexed = new WeakMap();
function deckInfo(f) {
  const hit = indexed.get(f);
  return hit && hit.data === f.data && hit.name === f.name ? hit : null;
}
const deckKey = f => deckInfo(f)?.key;

export function indexDecks(files) {
  if (!Array.isArray(files) || files.length < 2) return null;
  const decks = files.filter(f => !f?.nativeEdit && !f?.wb && typeof f?.data === "string" &&
    f.data.startsWith("UEsD") && typeof f.name === "string" && /^[a-z0-9-]{1,46}\.pptx$/.test(f.name) &&
    !/-v\d+(?:-\d+)?\.pptx$/.test(f.name));
  // Only numeric collision suffixes are assigned by the writer. A title can itself end in a number.
  const stem = f => f.name.slice(0, -5);
  const base = f => stem(f).replace(/-\d+$/, "");
  const candidates = decks.filter(f => decks.some(g => g !== f &&
    (g.name !== f.name || g.data !== f.data) &&
    (stem(g) === base(f) || stem(f) === base(g) || base(g) === base(f))));
  // Bound the optional work on old histories. Never drop files we cannot compare.
  if (!candidates.length || candidates.reduce((n, f) => n + f.data.length, 0) > 12_000_000) return null;
  return import("./deck-reissue.js").then(async mod => {
    const groups = () => JSON.stringify(deliveryGroups({files}));
    const before = groups();
    for (const f of candidates) {
      if (deckKey(f)) continue;
      const { name, data } = f;
      const info = await mod.inspectDeck({ name, data });
      if (info && name === f.name && data === f.data) indexed.set(f, { name, data, ...info });
    }
    return groups() !== before;
  }).catch(() => {}); // offline or unable to compare: keep both
}

// Preserve each revision and its index. A number may be part of a title.
function slideStem(file, files) {
  const {stem} = officeFamily(file.name);
  const base = stem.replace(/-(?:[2-9]|[1-9]\d{1,2})$/, "");
  if (base === stem) return stem;
  const info = deckInfo(file);
  if (info?.group) {
    const roots = files.filter(f => f?.name === base + ".pptx");
    if (roots.length) return info.slug === base && roots.every(f => deckInfo(f)?.group === info.group) ? base : stem;
  }
  return file.preview?.title && deckSlug(file.preview.title) === base ? base : stem;
}

export function deliveryGroups(turn, excluded = []) {
  const groups = [], decks = new Map();
  (turn.files || []).forEach((file, index) => {
    if (typeof file?.name !== "string" || !file.name || excluded.includes(file.name)) return;
    let key;
    if (/\.pptx$/i.test(file.name)) {
      key = "slides:" + slideStem(file, turn.files).normalize("NFKD").replace(/[\u0300-\u036f]/g, "");
    } else if (/\.(docx|xlsx)$/i.test(file.name)) {
      key = familyOf(file.name);
    }
    let group = decks.get(key);
    if (!group) {
      group = { index, indexes: [] };
      groups.push(group);
      if (key) decks.set(key, group);
    }
    group.indexes.push(index);
  });
  for (const group of groups) {
    const ids = group.indexes;
    if (ids.length < 2) continue;
    // Local edits are prepended, while streamed creations are appended.
    const version = i => officeFamily(turn.files[i].name).n;
    ids.sort((a, b) => version(a) - version(b));
    const picked = turn.ui?.deckPicks?.get(turn.files[ids.at(-1)]);
    group.index = ids.find(i => turn.files[i] === picked) ??
      ids.findLast(i => turn.files[i].data) ?? ids.at(-1);
  }
  return groups;
}

// Only exact bytes in the same turn can reuse an edited workbook on replay.
export function acceptFile(files, file, replay = false) {
  if (!file || typeof file.name !== "string") return false;
  if (typeof file.data === "string" && file.data && !file.nativeEdit && !file.wb) {
    const key = deckKey(file);
    const same = files.find(f => f && !f.nativeEdit && (
      (f.name === file.name && (replay || !f.wb) && f.data === file.data) ||
      (key && !f.wb && deckKey(f) === key)
    ));
    if (same) {
      if (file.preview && (!same.preview || (!same.preview.rendered && file.preview.rendered)))
        same.preview = file.preview;
      return false;
    }
  }
  files.push(file);
  return true;
}

// Keep the confirmation prefix stable until done. Only then prefer newer deliveries.
export function finishReplay(files) {
  for (const [i,f] of files.entries()) if (f.wb) {
    const j = files.findIndex((g,k) => k > i && !g.wb && g.data && familyOf(f.name) === familyOf(g.name) &&
      officeFamily(f.name).n <= officeFamily(g.name).n);
    if (j > i) [files[i], files[j]] = [files[j], f];
  }
}

export function uniqueFiles(files) {
  const result = [];
  if (Array.isArray(files)) for (const f of files) acceptFile(result, f);
  return result;
}

// Compact a copy only, never the open file.
const previews = new WeakMap();
export function compactPreviews(body) {
  let changed = false;
  function walk(turns) {
    for (const turn of turns || []) {
      if (turn.role === "assistant" && !turn.shared && Array.isArray(turn.files)) {
        turn.files = turn.files.map(f => {
          const p = f?.preview;
          if (!p?.rendered || !p.media || !/\.(docx|pptx)$/i.test(f.name) ||
              !(f.data || generatedKey(turn, f))) return f;
          const cached = previews.get(p);
          let key = cached?.id === body.id ? cached.key : null;
          if (!key && globalThis.crypto?.randomUUID) {
            key = crypto.randomUUID();
            previews.set(p, {id:body.id, key});
            keep(body.id, "preview", key, { content: JSON.stringify(p) })
              .catch(() => false).then(ok => { if (!ok) previews.delete(p); });
          }
          changed = true;
          return { ...f, localPreview: key, preview: { title: p.title, total: p.total } };
        });
      }
      for (const tail of turn.alts?.list || []) if (Array.isArray(tail)) walk(tail);
    }
  }
  if (!body.temp) walk(body.turns);
  return changed;
}

export function restorePreview(file, map, id) {
  if (file.preview?.media || !file.localPreview) return false;
  try {
    const p = JSON.parse(map.get("preview/" + file.localPreview)?.content || "null");
    if (!p?.rendered || !p.media || p.title !== file.preview?.title) return false;
    if (id) previews.set(p, {id, key:file.localPreview});
    file.preview = p;
    return true;
  } catch { return false; }
}

export async function keepGenerated(conv, turn, file) {
  if (!conv?.id || conv.temp || !turn?.id || turn.shared || !file?.data || typeof file.data !== "string") return false;
  if (file.data.length <= KEEP_FILE_B64) return true; // saveConv keeps smaller files inline
  if (revisionFile(file)) {
    if (!globalThis.crypto?.getRandomValues) return false;
    file.localRevision = Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, "0")).join("");
  }
  const key = generatedKey(turn, file);
  return !!key && keep(conv.id, "generated", key, { content: file.data });
}

// Manual Word and PowerPoint edits are immutable additions. Only join files from
// the same assistant turn. Never transfer chat messages, hidden turns or shares.
export function revisions(conv, stored) {
  const found = new Map();
  if (!conv?.id || conv.temp || stored?.id !== conv.id || stored.temp || !Array.isArray(stored.turns)) return found;
  const visible = t => t?.id && t.role === "assistant" && !t.shared && !t.hidden;
  const byId = new Map(conv.turns.filter(visible).map(t => [t.id,t]));
  for (const prior of stored.turns) {
    const turn = visible(prior) && byId.get(prior.id);
    if (!turn || !Array.isArray(prior.files)) continue;
    const known = new Set((turn.files || []).map(f => f.name));
    const added = prior.files.filter(f => f?.nativeEdit === true && /\.(docx|pptx)$/i.test(f.name) &&
      !known.has(f.name) && (f.data || generatedKey(turn,f)));
    if (added.length) found.set(turn,added);
  }
  return found;
}

export function includeRevisions(found) {
  for (const [t,files] of found) t.files = [...files,...(t.files || [])];
}

export async function load(conv) {
  if (accountHistory && !isProjectRow({conv})) {
    const out = new Map();
    for (const r of sessionFiles.values()) if (r.conv === conv) {
      r.at = Date.now();
      out.set(`${r.kind}/${r.name}`, r.value);
    }
    return out;
  }
  // Refresh within the same transaction so a concurrent delete cannot be undone.
  const rows = await run("readwrite", (s) => {
    const req = s.index("conv").getAll(conv);
    req.onsuccess = () => {
      const now = Date.now();
      for (const r of req.result) s.put({ ...r, at: now });
    };
    return req;
  });
  if (!Array.isArray(rows)) return new Map();
  return new Map(rows.map((r) => [`${r.kind}/${r.name}`, r.value]));
}

export function drop(conv) {
  if (accountHistory && !isProjectRow({conv})) {
    for (const r of sessionFiles.values()) if (r.conv === conv) sessionFiles.delete(r.key);
    return Promise.resolve(true);
  }
  return run("readwrite", (s) => {
    const req = s.index("conv").getAllKeys(conv);
    req.onsuccess = () => req.result.forEach((k) => s.delete(k));
  });
}

export function remove(conv, kind, name) {
  if (accountHistory && !isProjectRow({conv})) return Promise.resolve(sessionFiles.delete(`${conv}/${kind}/${name}`));
  return run("readwrite", (s) => s.delete(`${conv}/${kind}/${name}`));
}

// Project files have their own lifetime.
export const isProjectRow = (r) => String(r?.conv || "").startsWith("project:");

export async function dropAll() {
  if (accountHistory) { sessionFiles.clear(); return; }
  const rows = await run("readonly", (s) => s.getAll());
  if (!Array.isArray(rows)) return run("readwrite", (s) => s.clear());
  const gone = rows.filter((r) => !isProjectRow(r)).map((r) => r.key);
  return run("readwrite", (s) => gone.forEach((k) => s.delete(k)));
}

export async function prune(now = Date.now()) {
  if (accountHistory) return;
  const rows = await run("readonly", (s) => s.getAll());
  if (!Array.isArray(rows)) return;
  const gone = planPrune(rows, now);
  if (gone.length) await run("readwrite", (s) => gone.forEach((k) => s.delete(k)));
}

export function planPrune(rows, now = Date.now(), limit = KEEP_BYTES, days = KEEP_DAYS) {
  rows = rows.filter((r) => !isProjectRow(r));
  const old = now - days * 86_400_000;
  const gone = rows.filter((r) => r.at < old).map((r) => r.key);
  // Derived previews are always cheaper to lose than an original file.
  const left = rows.filter((r) => r.at >= old).sort((a, b) =>
    Number(b.kind === "preview") - Number(a.kind === "preview") || a.at - b.at);
  let total = left.reduce((n, r) => n + (r.bytes || 0), 0);
  for (const r of left) {
    if (total <= limit) break;
    gone.push(r.key);
    total -= r.bytes || 0;
  }
  return gone;
}
