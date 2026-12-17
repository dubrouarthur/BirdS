// Synced workspace (docs/SYNC.md). workspace.js handles requests and display.

export const SETTINGS_KEYS = ["lang", "theme", "thinking", "reflexion", "custom", "agent", "brief_city", "footprint", "voice", "defaults", "requests"];
export const LOCAL_MODES = ["local", "user"]; // Bird local's and one's own endpoint's turns never leave the device
export const KEEP_FILE_B64 = 400_000; // standalone history limit, hosted deliverables share the conversation budget
export const MAX_CONV_BYTES = 3_000_000; // the server's cap on one conversation (JSON)
export const MAX_EXCERPT = { messages: 30, chars: 6000 };
export const MEMORY_MIN_NEW = 5; // new messages of the person before a memory run is worth it
export const ASK_AGAIN_DAYS = 14;

// The chat request can include larger sources than account history keeps.
export const INLINE_BYTES = 2_000_000;
export const MAX_UPLOAD_BYTES = 20_000_000;
export function uploadLimit(limits) {
  const max = limits?.max_upload_bytes;
  return Number.isSafeInteger(max) && max > 0 ? Math.min(max, MAX_UPLOAD_BYTES) : 0;
}

export function binaryBytes(content) {
  return content.length / 4 * 3 - (content.endsWith("==") ? 2 : content.endsWith("=") ? 1 : 0);
}

export function inlineRoom(health, docs, images) {
  const available = (health?.limits?.max_binary_chars || 3_400_000) - 200_000 -
    (images || []).reduce((n, i) => n + (i.url || "").length, 0);
  // Large sources travel by reference and must not hide an earlier deliverable.
  const staged = uploadLimit(health?.limits);
  return available - docs.reduce((n, a) =>
    a.encoding === "base64" && !(staged && binaryBytes(a.content) > INLINE_BYTES) ? n + a.content.length : n, 0);
}

/** The owner tag of a signed-in person: 16 hex characters of SHA-256 of their address (never the address itself). */
export async function ownerOf(email, subtle = globalThis.crypto?.subtle) {
  const text = String(email || "").trim().toLowerCase();
  if (!text || !subtle) return "";
  const buf = await subtle.digest("SHA-256", new TextEncoder().encode(`bird-owner|${text}`));
  return [...new Uint8Array(buf)]
    .slice(0, 8)
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

/** A conversation that stays on this device whatever happens: a turn answered by Bird local or by one's own server. */
export function deviceOnly(conv) {
  const walk = (list) =>
    (list || []).some(
      (t) =>
        LOCAL_MODES.includes(t?.mode) ||
        (t?.alts?.list || []).some((tail) => Array.isArray(tail) && walk(tail)),
    );
  return !!conv?.device || walk(conv?.turns);
}

/** May this conversation be sent to the person's account? ctx: {on, owner, localOrigin}. */
export function eligible(conv, entry, ctx) {
  if (!ctx?.on || !ctx.owner || ctx.localOrigin) return false;
  if (!conv || conv.temp || !(conv.turns || []).length) return false;
  if (entry?.device || deviceOnly(conv)) return false;
  if (entry?.own && entry.own !== ctx.owner) return false;
  return true;
}

// Match made-data.js's deliverable formats. Never recover an original by name or local key.
export function accountFile(turn, file) {
  return turn?.role === "assistant" && !turn.shared && !turn.hidden && !LOCAL_MODES.includes(turn.mode) &&
    typeof file?.name === "string" && /^[^/\\\x00-\x1f]+\.(docx|pptx|xlsx|xlsm|pdf|png|jpe?g|webp|gif|csv|tsv|json|txt|md|zip)$/i.test(file.name) &&
    typeof file.data === "string" && file.data.length <= MAX_CONV_BYTES;
}

// Only for reporting omissions in this tab. The same name can occur more than once.
export const deliveryKey = (turn, index) => JSON.stringify([turn.id, turn.files[index]?.localRevision || index]);

/** Pack small files first, collecting other originals only for hosted saves. */
export function slimForSync(slimmed, extras) {
  const conv = { ...slimmed };
  delete conv.device;
  delete conv.temp;
  delete conv.queue;
  delete conv.queuePaused;
  conv.attachments = (conv.attachments || []).flatMap((a) => {
    if (!a) return [];
    if (!a.lost && a.content !== null && a.encoding !== "base64") return [a];
    // A file's bytes never travel with the history. Its name does, once sent with a message: the tab that still
    // holds the file links it again, every other tab or device says « à joindre de nouveau » instead of
    // answering without it. A file still waiting in a composer belongs to that tab only.
    if (!a.sent || a.queued || typeof a.name !== "string" || !a.name) return [];
    const size = Number.isSafeInteger(a.size) && a.size > 0 ? { size: a.size } : {};
    return [{ name: a.name.slice(0, 200), ...size, encoding: "base64", sent: true, content: null, lost: true }];
  });
  const walk = list => (list || []).map(t => {
    if (!t || typeof t !== "object") return t;
    const out = { ...t };
    if (Array.isArray(t.files)) {
      const files = [];
      for (const [index, f] of t.files.entries()) {
        if (f?.data === null) continue;
        const clean = { ...f };
        delete clean.localPreview;
        delete clean.localRevision;
        if (typeof f?.data !== "string" || f.data.length <= KEEP_FILE_B64) files.push(clean);
        else if (!extras) files.push({ ...clean, data: null });
        else if (accountFile(t, f))
          extras.push({ files, at: files.length, file: clean, key: deliveryKey(t, index) });
      }
      out.files = files;
    }
    if (Array.isArray(out.images)) out.images = out.images.map(({ thumb, ...img }) => img);
    if (out.alts?.list) out.alts = { ...out.alts, list: out.alts.list.map(tail => Array.isArray(tail) ? walk(tail) : tail) };
    return out;
  });
  conv.turns = walk(conv.turns);
  return conv;
}

/** Spend only the remaining UTF-8 bytes on complete deliverables. Reserve
 * messages, checkpoints and smaller files first. Prefer the latest work.
 * Native Office previews are reproducible from the exact original bytes. */
export function accountCopy(slimmed) {
  const extra = [];
  const conv = slimForSync(slimmed, extra);
  if (!extra.length || slimmed.temp || deviceOnly(slimmed)) return { conv };
  const enc = new TextEncoder();
  const bytes = x => enc.encode(JSON.stringify(x)).byteLength;
  let left = MAX_CONV_BYTES - bytes(conv);
  const previews = [];
  let kept = 0;
  // Turns are chronological, saveRevision prepends edits. Reinsert in source order.
  const groups = new Map();
  for (const item of extra) {
    if (!groups.has(item.files)) groups.set(item.files, []);
    groups.get(item.files).push(item);
  }
  const order = Array.from(groups.values()).reverse().flatMap(list => [
    ...list.filter(i => i.file.nativeEdit), ...list.filter(i => !i.file.nativeEdit).reverse()
  ]);
  const used = new Set();
  for (const item of order) {
    const { files, file } = item;
    if (file.data.length > left || file.data.length % 4 || !/^[A-Za-z0-9+/]+={0,2}$/.test(file.data)) continue;
    const p = file.preview;
    const compact = p?.media && p.rendered && /\.(pptx|docx)$/i.test(file.name)
      ? { ...file, preview: { title: p.title, total: p.total } } : file;
    const cost = bytes(compact) + (files.length || used.has(files) ? 1 : 0);
    if (cost > left) continue;
    used.add(files);
    item.kept = compact;
    kept++;
    left -= cost;
    if (compact !== file) previews.push([compact, p]);
  }
  for (const { files, at, kept } of extra.reverse()) if (kept) files.splice(at, 0, kept);
  for (const [file, preview] of previews) {
    const cost = bytes(preview) - bytes(file.preview);
    if (cost > left) continue;
    file.preview = preview;
    left -= cost;
  }
  return {
    conv, partial: kept < extra.length,
    omitted: extra.filter(i => !i.kept).map(i => i.key),
    smaller: kept ? () => slimForSync(slimmed, []) : null,
  };
}

/** The index meta that travels (in clear: dates, counts, flags; sealed by the server: the title). */
export function metaOf(entry, conv) {
  return {
    title: String(entry?.title || conv?.title || "").slice(0, 200),
    created: entry?.created ?? conv?.created ?? null,
    n: entry?.n ?? (conv?.turns || []).length,
    att: ["", "doc", "image"].includes(entry?.att) ? entry.att : "",
    pin: entry?.pin || null,
    arch: entry?.arch || null,
    project: PROJECT_ID.test(entry?.project || "") ? entry.project : "", // « Projets »: sealed with the title
  };
}
const PROJECT_ID = /^p[A-Za-z0-9_-]{4,40}$/;

const textOf = (t) =>
  String(t?.role === "user" ? (t.content ?? "") : (t?.answer?.content ?? t?.content ?? ""));

/** The shape of a conversation's turns: role, id and length of each (cheap to compare, no text kept). */
export function fingerprint(turns) {
  return (turns || []).map((t) => `${t?.role}|${t?.id ?? ""}|${textOf(t).length}`);
}

/** How the device's copy and the server's relate: "same", "push" (the server's is a prefix of the device's),
 * "take" (the other way round) or "fork" (both moved: keep both). */
export function resolve(localTurns, serverTurns) {
  const a = fingerprint(localTurns);
  const b = fingerprint(serverTurns);
  // A 409 may concern only the file. The same chat text and version number
  // can carry two different manual edits. Compare the syncable revisions only.
  const edits = t => (t?.files || []).filter(f => f?.data && (f.nativeEdit || f.wb));
  // An account completion can rewrite the draft. Only older saves rely on text prefixes.
  // Never fall through to "same" on a lost file or a different stream with identical text.
  function completed(partial, final, direction) {
    if (partial?.role !== "assistant" || final?.role !== "assistant" || !partial.id || partial.id !== final.id ||
        partial.status !== "error" || partial.error?.code !== "dropped" || !partial.resume?.id ||
        final.status !== "done" || final.resume) return null;
    const match = final.completedFrom === undefined ? textOf(final).startsWith(textOf(partial)) :
      final.completedFrom === partial.resume.id && (textOf(final) || final.answer?.canvas?.aid || final.files?.some(f => f?.data));
    return match && (partial.files || []).every(f =>
      (final.files || []).some(g => f?.name === g?.name && (!f?.data || f.data === g?.data))) ? direction : "fork";
  }
  for (let i = 0; i < Math.min(a.length, b.length); i++) {
    const here = edits(localTurns[i]), there = edits(serverTurns[i]);
    if (here.length !== there.length || here.some((f,j) => f.name !== there[j].name ||
        f.data !== there[j].data || JSON.stringify(f.wb) !== JSON.stringify(there[j].wb))) return "fork";
    const result = completed(localTurns[i], serverTurns[i], i === a.length - 1 ? "take" : "fork") ||
      completed(serverTurns[i], localTurns[i], i === b.length - 1 ? "push" : "fork");
    if (result) return result;
    if (a[i] !== b[i] || textOf(localTurns[i]) !== textOf(serverTurns[i])) return "fork";
  }
  return a.length === b.length ? "same" : a.length > b.length ? "push" : "take";
}

/** The device's index after the server's changes. Returns {index, drop: [ids whose stored body goes], forks:
 * [ids edited here after a deletion elsewhere: kept under a new id], open: [ids whose body changed]}.
 * pending: {[id]: "put"|"del"|"flags"}. Entries of another owner and device-only ones are never touched. */
export function mergeIndex(local, changes, owner, pending = {}) {
  const index = (local || []).map((e) => ({ ...e }));
  const at = new Map(index.map((e, i) => [e.id, i]));
  const drop = [];
  const forks = [];
  const changed = [];
  for (const item of changes || []) {
    const i = at.get(item.id);
    const cur = i === undefined ? null : index[i];
    if (cur && ((cur.own && cur.own !== owner) || cur.device)) continue;
    if (cur && item.rev < cur.rev) continue; // a slow pull predating a successful save
    if (item.deleted) {
      if (!cur) continue;
      if (pending[item.id] === "put") {
        forks.push(item.id); // device clocks can disagree: preserve the edit under a new ID
        continue;
      }
      index[i] = null;
      drop.push(item.id);
      continue;
    }
    const meta = item.meta || {};
    const next = {
      ...(cur || {}),
      id: item.id,
      title: meta.title ?? cur?.title ?? "",
      created: meta.created ?? cur?.created ?? item.updated,
      updated: item.updated ?? cur?.updated,
      n: meta.n ?? cur?.n ?? 0,
      att: meta.att ?? cur?.att ?? "",
      own: owner,
      rev: item.rev,
    };
    for (const f of ["pin", "arch"]) {
      if (meta[f]) next[f] = meta[f];
      else delete next[f];
    }
    if (PROJECT_ID.test(meta.project || "")) next.project = meta.project; // « Projets » (projects.js)
    else if ("project" in meta) delete next.project;
    if (pending[item.id] === "put" && cur) {
      // our own edit is waiting: keep our words; the push will meet the server's revision (conflict → resolve)
      index[i] = { ...cur, own: owner };
      continue;
    }
    if (!cur) {
      next.remote = true;
      at.set(item.id, index.length);
      index.push(next);
    } else {
      if (cur.rev !== item.rev && !cur.remote) {
        changed.push(item.id);
        next.remote = true; // the body is fetched again when it is opened
      }
      index[i] = next;
    }
  }
  const out = index.filter(Boolean).sort((x, y) => (y.updated || 0) - (x.updated || 0));
  return { index: out, drop, forks, changed };
}

/** Which stored bodies may go when the browser's storage is full: synced, unchanged since, not open, oldest first. */
export function evictable(index, pending = {}, openId = null, owner = "") {
  return (index || [])
    .filter((e) => owner && e.own === owner && e.rev && !e.remote && !pending[e.id] && e.id !== openId)
    .sort((a, b) => (a.updated || 0) - (b.updated || 0))
    .map((e) => e.id);
}

/** The settings that follow the person (an allowlist): from the browser's prefs and keys to the server's shape. */
/** A whole non-negative number (a time in ms, a use count): decimals and negatives from an old copy or a file fixed. */
const count = (v) => Math.max(0, Math.trunc(Number(v) || 0));

export function settingsOut(prefs, extra = {}) {
  const out = {};
  if (prefs?.lang === "fr" || prefs?.lang === "en") out.lang = prefs.lang;
  if (["system", "light", "dark"].includes(prefs?.theme)) out.theme = prefs.theme;
  if (typeof prefs?.thinking === "boolean") out.thinking = prefs.thinking;
  const c = prefs?.custom;
  if (c && typeof c === "object")
    out.custom = { on: c.on !== false, about: String(c.about || "").slice(0, 1500), style: String(c.style || "").slice(0, 1500) };
  if (extra.reflexion) out.reflexion = extra.reflexion;
  if (["auto", "on", "off"].includes(extra.agent)) out.agent = extra.agent;
  if (typeof extra.brief_city === "string" && extra.brief_city) out.brief_city = extra.brief_city.slice(0, 200);
  if (extra.footprint && typeof extra.footprint === "object") out.footprint = extra.footprint;
  // « Mes demandes » (answer-menu-data.js): the person's own words, typed fields only, sealed like the instructions
  // always sent once there is a list, even empty: deleting the last request must reach the other devices too. Times
  // are milliseconds (~1.8e12): never `| 0`, which wraps them to a negative 32-bit number the server refuses (ge=0)
  if (Array.isArray(extra.requests))
    out.requests = extra.requests.slice(0, 30).map(({ id, name, cmd, text, at, used }) => ({ id, name, cmd, text, at: count(at), used: count(used) }));
  // « Votre ton » and the accepted defaults (docs/PERSONALIZATION.md): typed fields only, the server checks them again
  if (prefs?.voice && typeof prefs.voice === "object") out.voice = { ...prefs.voice };
  if (prefs?.defaults && typeof prefs.defaults === "object") out.defaults = { ...prefs.defaults };
  return out;
}

/** The first sign-in on a device: what the server's settings change here, and the device's own text of the custom
 * instructions when both sides have a different one (shown once under the field: « Texte de cet appareil »). */
export function mergeSettings(local, server) {
  if (!server) return { apply: null, keepLocal: null, push: true };
  const lc = local?.custom || {};
  const sc = server.custom || {};
  const differs = (lc.about || lc.style) && (sc.about || sc.style) && (lc.about !== sc.about || lc.style !== sc.style);
  // « Mes demandes » kept here while the account has none yet (settings saved before they existed): sent after applying
  const pushAfter = Array.isArray(local?.requests) && local.requests.length > 0 && !Array.isArray(server.requests);
  return { apply: server, keepLocal: differs ? { about: lc.about || "", style: lc.style || "" } : null, push: false, pushAfter };
}

/** The person's own words from the conversations that may feed the memory, newest first: 30 messages and 6 000
 * characters at most, only from conversations changed since the last run. Never Bird's answers, pages or files. */
/** The person's own words in a message, for the memory: a pasted document is not how they work (and may carry an
 * instruction written by someone else), so fenced blocks (``` … ```), blocks between two « --- » lines and quoted lines
 * (« > ») go; a message still over 600 characters keeps its first 300 (the request, not the pasted text). */
export function ownWords(text) {
  let s = String(text || "").replace(/\r\n?/g, "\n");
  s = s.replace(/```[\s\S]*?(?:```|$)/g, " ");
  s = s.replace(/^\s*-{3,}\s*$[\s\S]*?(?:^\s*-{3,}\s*$|(?![\s\S]))/gm, " ");
  s = s
    .split("\n")
    .filter((line) => !/^\s*>/.test(line))
    .map((line) => line.replace(/[ \t]+/g, " ").trim())
    .filter(Boolean)
    .join("\n");
  return s.length > 600 ? `${s.slice(0, 300).trimEnd()}…` : s;
}

export function excerptFrom(convs, sinceMs = 0, ctx = {}) {
  const msgs = [];
  for (const conv of convs || []) {
    if (!conv || conv.temp || deviceOnly(conv) || (conv.updated || 0) <= sinceMs) continue;
    if (ctx.owner && conv.own && conv.own !== ctx.owner) continue;
    (conv.turns || []).forEach((t, i, turns) => {
      if (turns[i + 1]?.answer?.policy) return; // a request declined under the usage policy never feeds the memory
      if (t?.role === "user" && !t.hidden && ownWords(t.content))
        msgs.push({ t: ownWords(t.content), ts: conv.updated || 0, ...(conv.id ? { c: String(conv.id).slice(0, 80) } : {}) });
    });
  }
  msgs.sort((a, b) => b.ts - a.ts);
  const out = [];
  let chars = 0;
  for (const m of msgs) {
    if (out.length >= MAX_EXCERPT.messages || chars >= MAX_EXCERPT.chars) break;
    const t = m.t.slice(0, MAX_EXCERPT.chars - chars);
    chars += t.length;
    out.push({ t, ts: m.ts, ...(m.c ? { c: m.c } : {}) }); // c: where it was said (« appris dans … »)
  }
  return out;
}

/** A memory run is due: on, not paused, a day since the last one, and at least five new messages of the person. */
export function memoryDue(mem, newMessages, now = Date.now()) {
  if (!mem?.on || mem.paused) return false;
  const last = mem.last_run ? Date.parse(mem.last_run) : 0;
  return now - last >= 86_400_000 && newMessages >= MEMORY_MIN_NEW;
}

/** Should the consent sheet show now? Only when the server says so, never during an answer, once per page. */
export function consentDue(ws, { busy = false, shown = false } = {}) {
  return !!ws?.ask && !busy && !shown && !!(ws.sync?.available || ws.memory?.available);
}

/** The retry delay after the n-th failure: 2 s, doubling, at most 5 minutes. */
export const backoff = (n) => Math.min(300_000, 2000 * 2 ** Math.max(0, n));

/** « 12 Mo sur 50 Mo » (« 48 ko » under a megabyte) and the meter's ratio. */
export function quotaLine(q, lang = "fr") {
  const nf = (v, d) => new Intl.NumberFormat(lang === "en" ? "en-GB" : "fr-FR", { maximumFractionDigits: d }).format(v);
  const unit = lang === "en" ? { k: "kB", m: "MB" } : { k: "ko", m: "Mo" };
  const mb = (b) => {
    const v = (b || 0) / 1_000_000;
    if (v < 1) return `${nf(Math.ceil((b || 0) / 1000), 0)} ${unit.k}`;
    return `${nf(v, v < 10 ? 1 : 0)} ${unit.m}`;
  };
  const ratio = q?.max_bytes ? Math.min(1, (q.bytes || 0) / q.max_bytes) : 0;
  return { used: mb(q?.bytes), max: mb(q?.max_bytes), ratio, full: ratio >= 0.999 || (q?.max_convs && q.convs >= q.max_convs) };
}

// ------------------------------------------------------------------ memory, as the Settings show it

export const MEMORY_KINDS = ["role", "work", "tone", "format", "language", "avoid"];
export const MEMORY_MAX = { items: 20, text: 160, active: 1500 };

/** The notes grouped by kind, in the order of the Settings (« Qui vous êtes », « Vos sujets »…). */
export function memoryGroups(items) {
  return MEMORY_KINDS.map((kind) => ({ kind, items: (items || []).filter((i) => i.kind === kind) })).filter(
    (g) => g.items.length,
  );
}

/** « 7 repères » and how many characters the active notes take. */
export function memoryCounts(items) {
  const on = (items || []).filter((i) => i.status !== "paused");
  return { n: (items || []).length, active: on.length, chars: on.reduce((s, i) => s + String(i.text || "").length, 0) };
}

/** A new note's id (the server's pattern: m + 5-24 characters). */
export function newNoteId(rand = Math.random) {
  const abc = "abcdefghijklmnopqrstuvwxyz0123456789";
  let s = "m";
  for (let i = 0; i < 12; i++) s += abc[Math.floor(rand() * abc.length)];
  return s;
}

/** « il y a 2 jours » style age, in days (rounded down), or null. */
export function ageDays(iso, now = Date.now()) {
  const t = iso ? Date.parse(iso) : NaN;
  return Number.isFinite(t) ? Math.max(0, Math.floor((now - t) / 86_400_000)) : null;
}

/** What Réglages › Données › Synchronisation shows (audit 4): nothing on a deployment without accounts or sync (no
 *  « Connectez-vous… » where nobody can sign in), a calm line on Bird local, a sign-in button when signed out, the
 *  switch once the account has it. */
export function syncSection(health, { local = false, account = false, available = false } = {}) {
  if (local || health?.bird_local) return "local";
  if (!health?.accounts || !health?.workspace?.sync) return "none";
  if (!account) return "signin";
  return available ? "panel" : "unavailable";
}
