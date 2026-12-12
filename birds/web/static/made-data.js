// Reuse earlier files. birds/web/made.py checks their names, types, sizes and count.

import { familyOf } from "./workbook-family.js";

export const MADE_MAX = 8; // files sent back with one message
export const MADE_SUFFIX = /\.(?:docx|pptx|xlsx|xlsm|pdf|png|jpe?g|webp|gif|csv|tsv|json|txt|md|zip)$/i;
const B64 = /^[A-Za-z0-9+/=]+$/;

// Keep a review bound to the exact card in this tab, then to that one user turn (retry).
// No bytes or file references in the composer, draft storage, conversation JSON or queue.
const reviews = new WeakMap();
const footer = /Conserve le reste et fournis une nouvelle version modifiable\.|Preserve the rest and return a new editable version\./;
const visible = (t) => t?.role === "assistant" && !t.hidden && !t.shared && Array.isArray(t.files);
const owner = (turns, file) => turns.findIndex((t) => visible(t) && t.files.includes(file));

// Match backends.sanitize_filename and officetools.family before comparing names. Bare
// names resolve to the *latest* version; give the original an explicit -v1 if ambiguous.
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

function room(health, docs, images) {
  return (health?.limits?.max_binary_chars || 3_400_000) - 200_000 -
    docs.reduce((n, a) => n + (a.encoding === "base64" ? a.content.length : 0), 0) -
    (images || []).reduce((n, i) => n + (i.url || "").length, 0);
}

export function reviewDocs(docs, target, project = false) {
  return docs.filter((a) => a.content && !a.lost && !(target?.family && (a.sent || project) && sameVersion(target, a)));
}

// Use the same attachments for the size check and the request. The generated
// footer says “version”, even when the user has not asked for the original.
export function turnDocs(conv, target, text = "") {
  const docs = reviewDocs(conv.attachments || [], target);
  if (target?.header) text = text.replace(target.header, "").replace(footer, "");
  if (!docs.length || /\b(?:compar\w*|versions?|original\w*|v1|fichier joint|attached file)\b/i.test(text)) return docs;
  const files = target ? [target.file] : conv.turns.filter(visible).flatMap(t => t.files);
  const replaced = new Set(files.filter(f => f?.nativeEdit && f.data && f.originalUpload).map(f => f.originalUpload));
  return docs.filter(a => !a.sent || !replaced.has(a.name));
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

// Keep the newest other versions for numbering, ahead of unrelated files. A later
// homonym, including a different spelling of the same version, can never replace the target.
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

/**
 * The files of earlier answers to send back: the newest first, one per name (its newest copy), within `budget`
 * base64 characters in all (a file that does not fit is left out, a smaller older one may still go). `stale(turn,
 * file)`: true for a file the canvas has moved on from (its deliverable was edited since): the canvas's current
 * version stands for it.
 */
export function madeFiles(turns, { budget = 0, stale = () => false, max = MADE_MAX, sent = () => [], target = null } = {}) {
  const list = Array.isArray(turns) ? turns : [];
  const out = target ? reviewFiles(list, target, budget, max) : [];
  if (target && !out.length) return [];
  const seen = new Set(out.map((f) => f.name));
  let left = Math.max(0, budget) - out.reduce((n, item) => n + item.content.length, 0);
  for (let i = list.length - 1; i >= 0 && out.length < max; i -= 1) {
    const turn = list[i];
    if (turn && turn.role === "user" && !turn.hidden && !turn.shared) {
      // the pictures the person sent with an earlier message, still held by this page (`sent`, in memory only):
      // « convertis l'image en PNG » one message later works on it, without a new upload (live 09/12/2026: Bird
      // answered it had no access to the file)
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
    for (const f of Array.isArray(turn.files) ? turn.files : []) {
      if (out.length >= max) break;
      if (!f || typeof f.name !== "string" || typeof f.data !== "string" || !f.data) continue;
      if (!MADE_SUFFIX.test(f.name) || seen.has(f.name)) continue;
      if (target && office(f.name).family === target.family) continue;
      seen.add(f.name); // an older file of the same name is never sent in place of the newer one
      if (f.data.length > left || !B64.test(f.data) || stale(turn, f)) continue;
      left -= f.data.length;
      out.push({ name: f.name.slice(0, 160), content: f.data, turn: Math.min(i, 9998) });
    }
  }
  return out;
}

// A direct follow-up uses the same isolated source as the explicit Edit button. Only
// consider the immediately preceding exchange. The server independently checks intent.
const generatedPhoto = /^bird-image-[0-9a-f]{8}-v\d{1,3}\.jpg$/;
const notPhotoEdit = /\b(?:comment|how|why|pourquoi|ne|pas|sans envoyer|don't|do not|never|sans retoucher|analyse\w*|analyz\w*|explique\w*|explain|decris|describe|ocr|texte?|reponse|answer|mail|message|prompt|legende|caption|conseils?|instructions?|code|pdf|pptx?|docx?|xlsx?|word|excel|powerpoint|diapo\w*|slides?|presentations?|documents?|tableaux?|charts?|table|site|website|classeur|spreadsheet|rapport|report|v(?:ersion)?\s*\d+|premiere|first)\b/;
const editPhoto = [
  /^(?:retouche|regenere|regenerate|transforme|transform|turn (?:me|it|this|my)|cartoonize|passe)\b.{0,50}\b(?:image|photo|portrait|picture|poster|affiche|moi|me|le|la|ca|it|cartoon|dessin anime|manga|anglais|english|noir et blanc)\b/,
  /^(?:(?:ameliore[ -]le[, ]+)?(?:mets?|place|ajoute|put|move|show)[ -](?:le|la|moi|les|me|it|him|her|them|the (?:pilot|person)|le pilote) (?:dans|sur|devant|en|au|a|avec|in|inside|at|on|into|with)|(?:garde|conserve|keep) (?:le meme|la meme|the same) (?:pilote|personne|sujet|personnage|visage|pilot|person|subject|character|face))\b/,
  /^(?:ameliore|recadre|change|modifie|edit|improve|enhance|crop|translate|traduis|rends?|make)\b.{0,45}\b(?:lumineu\w*|realiste|realistic|brighter|image|photo|picture|poster|affiche|portrait|fond|background|contraste|contrast|nettete|eclairage|lighting)\b/,
  /^(?:ameliore|recadre|eclaircis|enhance|improve|crop|brighten)[ -](?:le|la|ca|it|this)[.! ]*$/,
  /^(?:floute|change|remplace|supprime|enleve|remove|blur|replace|add|ajoute)\b.{0,36}\b(?:fond|arriere.plan|background|lunettes|glasses|chapeau|hat)\b/,
];

function editIntent(words) {
  const prompt = words.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/’/g, "'")
    .replace(/\s+/g, " ").trim().replace(/^(?:et |and )?(?:maintenant |now )?(?:stp |please )?/, "");
  return !notPhotoEdit.test(prompt) && !/^make (?:a|an|another|new) /.test(prompt) &&
    !/\b(?:nouvelle|nouveau|autre|new|another) (?:photo|image|portrait|picture)\b/.test(prompt) &&
    editPhoto.some(re => re.test(prompt));
}

export function photoFollowUp(conv, words, sent, lang) {
  if (conv.repo || conv.project || conv.studio || conv.canvas?.active || !editIntent(words)) return null;
  const [user, answer] = conv.turns.slice(-2);
  if (user?.role !== "user" || answer?.role !== "assistant" || user.hidden || answer.hidden ||
      user.shared || answer.shared || answer.answer?.canvas) return null;
  const files = Array.isArray(answer.files) ? answer.files : [];
  const generated = files.some(f => generatedPhoto.test(f?.name));
  if (files.length && !generated) return null;
  const owner = generated ? answer : user;
  const sources = generated ? files : user.images || [];
  if (!owner.id || !sources.length) return null;
  if (sources.length !== 1) return { error: lang === "en" ?
    "Choose Edit under the picture you want to change." : "Choisissez « Retoucher » sous l’image à modifier." };
  const name = sources[0]?.name;
  const uploaded = sent.get(owner)?.[0];
  const available = generated ? files[0].data : uploaded?.name === name && uploaded?.url;
  if (!name || !available) return { error: lang === "en" ?
    "Reattach the original picture to edit it." : "Joignez de nouveau l’image d’origine pour la retoucher." };
  return { scope: { kind: "photo", source: owner.id, name, index: 0 } };
}

export function madePayload(conv, turn, { target, docs, images, health, canvas, lastUser, resend, sent }) {
  // An open canvas could rebuild a different version under the same name on the server.
  const payload = target ? {} : canvas?.payload(conv) || {};
  // The actual upload already travels in images. For an explicit edit, avoid a second
  // base64 copy under made and never substitute an unrelated picture from the chat.
  if (images?.length && !target && !payload.canvas && !docs.length && !conv.repo && !conv.project && !conv.studio &&
      health?.tools?.includes("generate_image") && editIntent(lastUser?.content || "")) return payload;
  const aid = payload.canvas?.doc ? payload.canvas.aid : null;
  const budget = room(health, docs, images);
  // A second copy under made would reopen an unpatched workbook or a newer -vN.
  const books = new Set(docs.filter(a => a.workbookSource).map(a => familyOf(a.name)));
  // Keep the older cards available to the user. For an ordinary follow-up, avoid
  // sending a stale generator or using the old document if the new one cannot fit.
  const prior = conv.turns.slice(0, Math.max(0, conv.turns.indexOf(turn)));
  const edited = new Map();
  if (!target && !/\b(?:compar\w*|versions?|original\w*|v\d+)\b|\.(?:docx|pptx)\b/i.test(lastUser?.content || "")) {
    for (const t of prior) if (visible(t)) for (const f of t.files) if (f?.nativeEdit) {
      const {family,version} = office(f.name);
      if (family) edited.set(family,Math.max(edited.get(family)||0,version));
    }
  }
  const media = aid && namesFormat(lastUser?.content) ? canvas.mediaFor?.(conv, budget / 2) || {} : {};
  if (Object.keys(media).length) payload.canvas_media = media;
  const made = resend && !target ? [] : madeFiles(prior, {
    budget: budget - Object.values(media).reduce((n, d) => n + d.length, 0),
    stale: (tn, f) => (books.size && books.has(familyOf(f.name))) ||
      (edited.size && office(f.name).version < edited.get(office(f.name).family)) ||
      !!canvas?.fileStale?.(conv, tn, f.name, aid),
    sent,
    target,
  });
  if (target && !made.length) return null;
  return made.length ? { ...payload, made } : payload;
}

/**
 * The message names a file format (« exporte en PDF », « un zip », « en JPG »): the pictures of the deliverable open
 * in the canvas travel with it, so the file built from it on the server holds them. This decides what accompanies
 * the message, never what Bird does with it.
 */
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
