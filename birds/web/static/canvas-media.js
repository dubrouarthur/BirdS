// The pictures of the canvas's deliverables, in this browser only. Each one belongs to ONE deliverable of ONE
// conversation (every deck numbers its pictures w1, w2…: the key is conversation / artifact / id), and it is kept
// where it fits: its bytes in IndexedDB (keep.js, bounded and pruned there), its credit, licence and source with the
// conversation, and a small picture inline as well so it shows before IndexedDB answers. Without IndexedDB (private
// window, storage full) a lighter copy is kept with the conversation instead: a picture never just disappears.

export const KEEP_INLINE_B64 = 90_000; // larger pictures never go to localStorage (it is small)
const KIND = "cvm";

let storage = null; // keep.js (or a stand-in in the tests)
let lighten = null; // async (entry) -> a copy under KEEP_INLINE_B64, or null
const mem = new Map(); // `${conv.id}/${aid}:${id}` -> { entry, url }
const restored = new Set(); // conversations whose kept pictures were read

export function reset(store = null, lighter = null) {
  for (const m of mem.values()) if (m.url) URL.revokeObjectURL(m.url);
  mem.clear();
  restored.clear();
  storage = store;
  lighten = lighter;
}

const key = (aid, id) => `${aid}:${id}`;
const memKey = (c, aid, id) => `${c.id}/${key(aid, id)}`;

function b64ToBytes(s) {
  const bin = atob(s);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

function remember(c, aid, entry) {
  const k = memKey(c, aid, entry.id);
  const old = mem.get(k);
  if (old?.url) URL.revokeObjectURL(old.url);
  mem.set(k, { entry, url: null });
}

/**
 * Keep the pictures `entries` ({id, data (base64), fmt, credit, licence, source…}) of the deliverable `aid`.
 * Shown at once (memory); resolves to true when the conversation itself changed after the first synchronous part
 * (a lighter copy was stored in it) and has to be saved again.
 */
export function keepMedia(c, aid, entries) {
  c.canvasMedia ||= {};
  const waits = [];
  for (const m of entries || []) {
    if (!m || typeof m.id !== "string") continue;
    remember(c, aid, m);
    const small = !!m.data && m.data.length <= KEEP_INLINE_B64;
    c.canvasMedia[key(aid, m.id)] = small ? m : { ...m, data: null };
    if (!m.data) continue;
    const { data, ...meta } = m;
    const put = storage
      ? Promise.resolve(
          storage.keep(c.id, KIND, key(aid, m.id), { content: data, meta }),
        ).catch(() => false)
      : Promise.resolve(false);
    waits.push(
      put.then(async (ok) => {
        if (ok || small || !lighten) return false;
        const lite = await Promise.resolve(lighten(m)).catch(() => null);
        if (!lite?.data || lite.data.length > KEEP_INLINE_B64) return false;
        if (c.canvasMedia[key(aid, m.id)]?.source !== m.source) return false; // replaced meanwhile
        c.canvasMedia[key(aid, m.id)] = { ...lite, id: m.id, lite: true };
        return true;
      }),
    );
  }
  return Promise.all(waits).then((r) => r.some(Boolean));
}

/** The pictures IndexedDB kept for this conversation, back in memory. Resolves to how many came back. */
export async function restore(c) {
  if (!c?.id || !storage || restored.has(c.id)) return 0;
  restored.add(c.id);
  let map;
  try {
    map = await storage.load(c.id);
  } catch {
    return 0;
  }
  let n = 0;
  for (const [k, v] of map || []) {
    if (!k.startsWith(`${KIND}/`) || !v?.content) continue;
    const name = k.slice(KIND.length + 1);
    const cut = name.indexOf(":");
    if (cut < 1) continue;
    const aid = name.slice(0, cut);
    const id = name.slice(cut + 1);
    if (mem.get(memKey(c, aid, id))?.entry?.data) continue; // made in this page: already the full picture
    remember(c, aid, {
      ...(c.canvasMedia?.[name] || {}),
      ...(v.meta || {}),
      id,
      data: v.content,
    });
    n++;
  }
  return n;
}

function find(c, aid, id, docMedia) {
  if (!c || !id) return null;
  const m = mem.get(memKey(c, aid, id));
  if (m?.entry?.data) return m;
  const saved = c.canvasMedia?.[key(aid, id)] || null;
  if (saved?.data) {
    remember(c, aid, saved);
    return mem.get(memKey(c, aid, id));
  }
  if (saved) return m || { entry: saved, url: null }; // known, its bytes not back yet (or gone)
  // a deliverable made from another one carries its pictures' ids: the one with the same source is the same picture
  const source = docMedia?.[id]?.source;
  if (source) {
    for (const [k, e] of Object.entries(c.canvasMedia || {})) {
      if (!k.endsWith(`:${id}`) || e?.source !== source) continue;
      const other = find(c, k.slice(0, -id.length - 1), id, null);
      if (other) return other;
    }
  }
  const legacy = c.canvasMedia?.[id]; // saved before pictures were kept per deliverable
  if (legacy?.data) {
    remember(c, aid, legacy);
    return mem.get(memKey(c, aid, id));
  }
  return legacy ? { entry: legacy, url: null } : null;
}

/** The picture's record (data when its bytes are here), or null. `docMedia`: the document's own media table. */
export const entryOf = (c, aid, id, docMedia = null) =>
  find(c, aid, id, docMedia)?.entry || null;

/** An object URL for the picture, or null when its bytes are not here. */
export function mediaUrl(c, aid, id, docMedia = null) {
  const m = find(c, aid, id, docMedia);
  if (!m?.entry?.data) return null;
  if (!m.url) {
    const type = m.entry.fmt === "png" ? "image/png" : "image/jpeg";
    m.url = URL.createObjectURL(new Blob([b64ToBytes(m.entry.data)], { type }));
  }
  return m.url;
}

/** The picture ids the deliverable `aid` already uses. */
export function idsOf(c, aid) {
  const out = new Set();
  const pre = `${aid}:`;
  for (const k of Object.keys(c?.canvasMedia || {})) {
    if (k.startsWith(pre)) out.add(k.slice(pre.length));
    else if (!k.includes(":")) out.add(k);
  }
  const mpre = `${c?.id}/${pre}`;
  for (const k of mem.keys())
    if (k.startsWith(mpre)) out.add(k.slice(mpre.length));
  return [...out];
}
