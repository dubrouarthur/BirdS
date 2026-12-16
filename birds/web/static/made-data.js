import { familyOf } from "./workbook-family.js";
import { inlineRoom as room, binaryBytes, uploadLimit, INLINE_BYTES } from "./sync-data.js";
import { editIntent } from "./photo-intent.js";
export { photoFollowUp, photoSource, attachOriginal, editIntent } from "./photo-intent.js";

export const MADE_MAX = 8; // files sent back with one message
export const MADE_SUFFIX = /\.(?:docx|pptx|xlsx|xlsm|pdf|png|jpe?g|webp|gif|csv|tsv|json|txt|md|zip)$/i;
const B64 = /^[A-Za-z0-9+/=]+$/;

// Keep exact review bindings in memory only, including retries.
const reviews = new WeakMap();
const footer = /Conserve le reste et fournis une nouvelle version modifiable\.|Preserve the rest and return a new editable version\./;
const visible = (t) => t?.role === "assistant" && !t.hidden && !t.shared && Array.isArray(t.files);
const owner = (turns, file) => turns.findIndex((t) => visible(t) && t.files.includes(file));

// Match backends.sanitize_filename and officetools.family.
export function office(name) {
  const safe = String(name || "").split(/[\\/]/).pop().normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "").replace(/[^A-Za-z0-9._-]+/g, "-")
    .replace(/^[-.]+|[-.]+$/g, "").replace(/\.{2,}/g, ".");
  const match = /^(.+)(\.(?:docx|pptx))$/i.exec(safe);
  if (!match) return {};
  const [, raw, ext] = match;
  const suffix = raw.match(/.(-v[1-9]\d?)$/)?.[1];
  const base = suffix ? raw.slice(0, -suffix.length) : raw;
  const stem = (/^_/.test(base) ? "doc-" + base : base).slice(0, 110);
  return { family: (stem + ext).toLowerCase(), version: suffix ? Number(suffix.slice(2)) : 1, stem, suffix, ext };
}

export function nextOfficeName(conv, file) {
  const { family, stem, ext } = office(file.name);
  if (!family) return null;
  let version = 1;
  for (const f of [...(conv.attachments || []), ...conv.turns.filter(visible).flatMap(t => t.files)]) {
    const other = office(f?.name);
    if (other.family === family) version = Math.max(version, other.version);
  }
  return version >= 99 ? null : stem + "-v" + (version + 1) + ext;
}

export function reviewName(conv, file) {
  const { family, stem, suffix, ext } = office(file.name);
  if (!family) return file.name;
  const related = (f) => f && f !== file && office(f.name).family === family;
  const alias = suffix || (conv?.project || conv?.attachments?.some(related) ||
    conv?.turns?.some((t) => visible(t) && t.files.some(related)) ? "-v1" : "");
  return stem + alias + ext;
}

export function selectForReview(conv, file, request) {
  if (!conv?.turns || owner(conv.turns, file) < 0 || !request) return;
  const name = reviewName(conv, file);
  reviews.set(conv, { file, data: file.data, name, header: request.split("\n", 1)[0], ...office(name) });
}

export function reviewFor(key, text) {
  const target = reviews.get(key);
  const message = String(text || "");
  const headers = message.match(/^(?:Modifie|Edit) « .+\.(?:docx|pptx) »\.$/gim);
  if (headers?.length > 1) return { multiple: true };
  if (target?.header && message.includes(target.header)) return target;
  // A restored draft or pasted request has lost its binding. Never substitute by name.
  if ((headers && target) || ((headers || target) && footer.test(message))) return {};
  return null;
}

export function bindReview(key, target) {
  if (target) reviews.set(key, target);
  else reviews.delete(key);
}

const sameVersion = (target, item) => {
  const { family, version } = office(item?.name);
  return family === target.family && version === target.version;
};

export function reviewDocs(docs, target, project = false) {
  return docs.filter((a) => a.content && !a.lost && !(target?.family && (a.sent || project) && sameVersion(target, a)));
}

// “An English version” still refers to the latest copy.
const historyAsked = /\b(?:compar\w*|versions|(?<!mise en page )original\w*(?! (?:layout|formatting|design)\b)|fichier joint|attached file|(?:previous|earlier|prior|old|first|premi[eè]re|ancienne) version|version (?:initiale|pr[eé]c[eé]dente|d['’]origine))\b/i;
const requested = text => new Set(Array.from(String(text).matchAll(/\bv(?:ersion\s*)?([1-9]\d?)\b/gi), m => +m[1]));

// `edited`: the person's own revision replaces the upload. `generated`: Bird made a later version from it.
function superseded(conv, target, text, docs) {
  const edited = new Set(), generated = new Set();
  const uploads = docs.map(a => ({name:a.name,...office(a.name)}));
  for (const t of target ? [{role:"assistant", files:[target.file]}] : conv.turns) {
    if (visible(t)) {
      for (const f of t.files) {
        if (f?.nativeEdit && f.originalUpload) edited.add(f.originalUpload);
        const {family,version} = office(f?.name);
        if (version > 1) for (const a of uploads)
          if (a.family === family && a.version < version) generated.add(a.name);
      }
    } else if (t?.role === "user" && !t.hidden && !t.shared) {
      // A new upload already has sent=true when prepareTurn runs.
      for (const a of t.attachments || []) { edited.delete(a?.name); generated.delete(a?.name); }
    }
  }
  return { edited, generated };
}

export function turnDocs(conv, target, text = "") {
  const docs = reviewDocs(conv.attachments || [], target);
  if (target?.header) text = text.replace(target.header, "").replace(footer, "");
  if (!docs.length || historyAsked.test(text)) return docs;
  const named = requested(text);
  const { edited, generated } = superseded(conv, target, text, docs);
  return docs.filter(a => !a.sent || !(edited.has(a.name) || generated.has(a.name)) || named.has(office(a.name).version));
}

const madeChars = (payload) => (payload?.made || []).reduce((n, f) => n + f.content.length, 0) +
  Object.values(payload?.canvas_media || {}).reduce((n, d) => n + d.length, 0);

/** The turn's documents plus the person's own files that a version made by Bird had replaced (« rapport.docx »
 * beside « rapport-v2.docx », audit MT-2). Newer versions keep the priority: an original travels in the room
 * `payload` (madePayload) leaves, or by reference when large. The server reads it as « name-v1 ». */
export function withOriginals(conv, docs, { target = null, health, images, payload, others = [] } = {}) {
  if (target || !payload) return docs;
  const all = reviewDocs(conv.attachments || [], null);
  const sent = new Set(docs.map(a => a.name));
  const { edited, generated } = superseded(conv, null, "", all);
  const back = all.filter(a => a.sent && !sent.has(a.name) && generated.has(a.name) && !edited.has(a.name));
  if (!back.length) return docs;
  const staged = uploadLimit(health?.limits);
  let left = room(health, docs.concat(others), images) - madeChars(payload);
  const keep = new Set();
  for (const a of back) {
    const inline = !(a.encoding === "base64" && staged && binaryBytes(a.content) > INLINE_BYTES);
    if (inline && a.content.length > left) continue;
    if (inline) left -= a.content.length;
    keep.add(a.name);
  }
  if (!keep.size) return docs;
  // The conversation's order: the server names the files as they were attached.
  const byName = new Map(docs.map(a => [a.name, a]));
  const out = all.filter(a => byName.has(a.name) || keep.has(a.name)).map(a => byName.get(a.name) || a);
  return out.concat(docs.filter(a => !out.includes(a)));
}

export function reviewError(target, conv, state, images, blocked = false, text) {
  if (!target) return "";
  const en = state.prefs.lang === "en";
  if (blocked) return en ? "Finish the current turn before sending this review." : "Terminez le tour en cours avant d’envoyer cette révision.";
  if (target.multiple) return en ? "Send one document review at a time." : "Envoyez les demandes de révision un document à la fois.";
  const { file, data, family, name } = target;
  const docs = turnDocs(conv, target, text);
  if (family && docs.some((a) => sameVersion(target, a))) return en ?
    "Remove the attachment with the same name before sending this review." :
    "Retirez la pièce jointe du même nom avant d’envoyer cette révision.";
  if (data?.length > room(state.health, docs, images)) return en ?
    "This file and the attachments are too large. Remove attachments or use a smaller file." :
    "Le fichier et les pièces jointes sont trop volumineux. Retirez des pièces jointes ou utilisez un fichier plus léger.";
  if (!family || owner(conv.turns, file) < 0 || !data || file.data !== data || reviewName(conv, file) !== name ||
      typeof data !== "string" || data.length % 4 || !/^[A-Za-z0-9+/]+={0,2}$/.test(data))
    return en ? "Reopen the exact file and prepare the review again. Nothing was sent." :
      "Rouvrez le fichier voulu et préparez à nouveau la demande. Rien n’a été envoyé.";
  return "";
}

// Keep later versions for numbering. A homonym must never replace the target.
function reviewFiles(turns, target, budget, max) {
  const at = owner(turns, target.file);
  if (at < 0 || target.data.length > budget || max < 1) return [];
  const out = [{ name: target.name, content: target.data, turn: Math.min(at, 9998) }];
  const others = new Map();
  for (let i = turns.length - 1; i >= 0; i--) {
    if (!visible(turns[i])) continue;
    for (const f of turns[i].files) {
      const { family, version } = office(f?.name);
      if (target.file.nativeEdit && version < target.version) continue;
      if (family === target.family && version !== target.version && !others.has(version))
        others.set(version, { name: f.name, content: f.data, turn: Math.min(i, 9998) });
    }
  }
  let left = budget - target.data.length;
  for (const v of [...others.keys()].sort((a, b) => b - a)) {
    const item = others.get(v);
    if (out.length === max) break;
    if (item.name.length > 120 || !item.content || item.content.length > left || !B64.test(item.content)) continue;
    out.push(item);
    left -= item.content.length;
  }
  return out;
}

export function madeFiles(turns, { budget = 0, stale = () => false, max = MADE_MAX, sent = () => [], target = null } = {}) {
  const list = Array.isArray(turns) ? turns : [];
  const out = target ? reviewFiles(list, target, budget, max) : [];
  if (target && !out.length) return [];
  const seen = new Set(out.map((f) => f.name));
  let left = Math.max(0, budget) - out.reduce((n, item) => n + item.content.length, 0);
  for (let i = list.length - 1; i >= 0 && out.length < max; i -= 1) {
    const turn = list[i];
    if (turn && turn.role === "user" && !turn.hidden && !turn.shared) {
      // Prior uploads are available only in memory.
      for (const img of sent(turn) || []) {
        if (out.length >= max) break;
        const m = /^data:image\/(?:png|jpeg|webp|gif);base64,([A-Za-z0-9+/=]+)$/.exec(String(img?.url || ""));
        const name = String(img?.name || "");
        if (!m || !MADE_SUFFIX.test(name) || seen.has(name) || (target && office(name).family === target.family)) continue;
        seen.add(name);
        if (m[1].length > left || stale(turn, img)) continue;
        left -= m[1].length;
        out.push({ name: name.slice(0, 160), content: m[1], turn: Math.min(i, 9998) });
      }
      continue;
    }
    if (!visible(turn)) continue;
    for (const f of turn.files) {
      if (out.length >= max) break;
      if (typeof f?.name !== "string") continue;
      if (!MADE_SUFFIX.test(f.name) || seen.has(f.name)) continue;
      if (target && office(f.name).family === target.family) continue;
      seen.add(f.name); // Missing bytes also shadow older copies.
      if (typeof f.data !== "string" || !f.data || f.data.length > left || !B64.test(f.data) || stale(turn, f)) continue;
      left -= f.data.length;
      out.push({ name: f.name.slice(0, 160), content: f.data, turn: Math.min(i, 9998) });
    }
  }
  return out;
}

export function madePayload(conv, turn, { target, docs, images, health, canvas, lastUser, sent }) {
  // An open canvas could rebuild a different version under the same name on the server.
  const payload = target ? {} : canvas?.payload(conv) || {};
  if (images?.length && !target && !payload.canvas && !docs.length && !conv.repo && !conv.project && !conv.studio &&
      health?.tools?.includes("generate_image") && editIntent(lastUser?.content || "",false,images.length===1)) return payload;
  const aid = payload.canvas?.doc ? payload.canvas.aid : null;
  const budget = room(health, docs, images);
  // A second copy under made would reopen an unpatched workbook or a newer -vN.
  const books = new Set(docs.filter(a => a.workbookSource).map(a => familyOf(a.name)));
  // Missing newer revisions also shadow older ones.
  const prior = conv.turns.slice(0, Math.max(0, conv.turns.indexOf(turn)));
  const text = lastUser?.content || "";
  const latest = new Map(), named = requested(text);
  if (!target && !historyAsked.test(text)) {
    for (const t of prior) if (visible(t)) for (const f of t.files) if (f?.name) {
      const {family,version} = office(f.name);
      if (version > (latest.get(family) || 1)) latest.set(family,version);
    }
  }
  const media = aid && namesFormat(lastUser?.content) ? canvas.mediaFor?.(conv, budget / 2) || {} : {};
  if (Object.keys(media).length) payload.canvas_media = media;
  // A regenerated answer gets the same files as the first one (audit MT-3): the earlier deliveries too.
  const made = madeFiles(prior, {
    budget: budget - Object.values(media).reduce((n, d) => n + d.length, 0),
    stale: (tn, f) => {
      const {family,version} = latest.size ? office(f.name) : {};
      return (books.size && books.has(familyOf(f.name))) ||
        (version < latest.get(family) && !named.has(version)) || canvas?.fileStale?.(conv, tn, f.name, aid);
    },
    sent,
    target,
  });
  if (target && !made.length) return null;
  return made.length ? { ...payload, made } : payload;
}

export const namesFormat = (text) => /\b(?:pdf|zip|jpe?g|png)\b/i.test(String(text || ""));

/** {media id: base64} of the pictures a document uses, within `budget` characters (the smallest first). */
export function mediaWithin(entries, budget) {
  const out = {};
  let left = Math.max(0, budget);
  const list = (Array.isArray(entries) ? entries : [])
    .filter((e) => e && /^[a-z]{1,2}\d{1,4}$/.test(e.id || "") && typeof e.data === "string" && B64.test(e.data))
    .sort((a, b) => a.data.length - b.data.length);
  for (const e of list.slice(0, 10)) {
    if (e.data.length > left || e.data.length > 700_000) continue;
    left -= e.data.length;
    out[e.id] = e.data;
  }
  return out;
}
