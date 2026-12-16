import { deliveryGroups } from "./keep.js";

// Conversation state without DOM. Each turn.alts.list stores alternate tails,
// except list[at] (null), the branch currently shown in turns.

export const MAX_VERSIONS = 12;

// An encyclopedia lookup is a source. The chat only needs its card on request
// or as a last resort when the lookup itself is the entire answer.
export function resultCards(turns, turn, cards) {
  if (!cards.some(w => w?.type === "entity")) return cards;
  let i = turns.indexOf(turn);
  while (--i >= 0 && turns[i].role !== "user") { /* previous question */ }
  const q = String(turns[i]?.content || "").normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
  const noun = /\b(?:fiches?(?:\s+(?:wiki(?:pedia)?|encyclopediques?|d.identite))?|(?:(?:wikipedia|encyclopedia|entity|info|fact|profile) )+cards?|fact sheets?)\b/.exec(q);
  const negative = /\b(?:sans|pas de|aucune?|n.affiche pas|without|no|do not|don.t|hide|masque)\b[^.!?]{0,40}\b(?:fiches?|cards?|sheets?)\b/.test(q);
  const requested = noun && !/\bfiche[s]? (?:produit|technique|de (?:synthese|lecture|paie|revision)|pdf|word)\b/.test(q);
  const only = turn.status === "done" && !turn.answer?.content?.trim() && !turn.files?.length &&
    !turn.answer?.canvas && !turn.charts?.length && cards.every(w => w?.type === "entity");
  if (!negative && requested && /\b(?:fiches|cards|sheets)\b/.test(noun[0])) return cards;
  const keep = !negative && (requested || only) ? cards.findLast(w => w?.type === "entity") : null;
  return cards.filter(w => w?.type !== "entity" || w === keep);
}

/** {n, at} for the group headed by turns[i] (1-based `at`), or null when the turn has a single version. */
export function versionInfo(turns, i) {
  const g = turns?.[i]?.alts;
  if (!g || !Array.isArray(g.list) || g.list.length < 2) return null;
  return { n: g.list.length, at: g.at + 1 };
}

/** Replace the tail from `i` with `head` (new turns), keeping the old tail as a version. Returns the group. */
export function fork(turns, i, head) {
  const old = turns.splice(i);
  const g = old[0]?.alts && Array.isArray(old[0].alts.list) ? old[0].alts : { list: [null], at: 0 };
  if (old[0]) delete old[0].alts;
  g.list[g.at] = old;
  g.list.push(null);
  g.at = g.list.length - 1;
  while (g.list.length > MAX_VERSIONS) {
    // over the cap, a version that holds no answer (failed, stopped before a word) goes first: an answer is never
    // lost while one of those is there; else the oldest after the first (kept, as for the canvas)
    const empty = g.list.findIndex((tail, k) => k > 0 && k !== g.at && Array.isArray(tail) && !holdsAnswer(tail));
    g.list.splice(empty > 0 ? empty : 1, 1);
    g.at = g.list.length - 1;
  }
  head[0].alts = g;
  turns.push(...head);
  return g;
}

/** Whether a stored tail (one version of a group) holds an answer with words, in it or in its own versions. */
export function holdsAnswer(tail) {
  return (tail || []).some(
    (turn) =>
      (turn?.role === "assistant" && !!String(turn.answer?.content || turn.text || "").trim()) ||
      (Array.isArray(turn?.alts?.list) && turn.alts.list.some((t) => Array.isArray(t) && holdsAnswer(t))),
  );
}

/** Show version `j` (0-based) of the group headed by turns[i]. Returns false when there is nothing to switch. */
export function switchVersion(turns, i, j) {
  const g = turns?.[i]?.alts;
  if (!g || !Array.isArray(g.list) || j === g.at || j < 0 || j >= g.list.length || !Array.isArray(g.list[j]))
    return false;
  const live = turns.splice(i);
  delete live[0].alts;
  g.list[g.at] = live;
  const next = g.list[j];
  g.list[j] = null;
  g.at = j;
  next[0].alts = g;
  turns.push(...next);
  return true;
}

/** Apply `fn` to every turn of the conversation, the hidden versions included (to slim or load them). */
export function mapTree(turns, fn) {
  return (turns || []).map((turn) => {
    const out = fn(turn);
    const g = turn?.alts;
    if (out && g && Array.isArray(g.list))
      out.alts = {
        at: Math.min(Math.max(0, g.at | 0), g.list.length - 1),
        list: g.list.map((tail) => (Array.isArray(tail) ? mapTree(tail, fn) : null)),
      };
    return out;
  });
}

/** Whether a group stored in the browser is usable (one live slot, tails headed by a turn of the same role). */
export function validGroup(g, role) {
  if (!g || !Array.isArray(g.list) || g.list.length < 2) return false;
  if (!Number.isInteger(g.at) || g.at < 0 || g.at >= g.list.length || g.list[g.at] !== null) return false;
  return g.list.every((tail, k) => k === g.at || (Array.isArray(tail) && tail.length && tail[0]?.role === role));
}

// ------------------------------------------------------------------ search in the messages

const fold = (ch) => ch.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

/** Lowercase, without accents, with a map back to the original positions. */
function folded(text) {
  let out = "";
  const at = [];
  let i = 0;
  for (const ch of String(text || "")) {
    const f = fold(ch);
    for (let k = 0; k < f.length; k++) at.push(i);
    out += f;
    i += ch.length;
  }
  at.push(i);
  return { out, at };
}

/** The text a conversation is searched in: its questions and answers (the version on screen). */
export function convText(conv) {
  const parts = [];
  for (const turn of conv?.turns || []) {
    if (turn.hidden) continue;
    if (turn.role === "user") parts.push(String(turn.content || ""));
    else if (turn.answer?.content) parts.push(String(turn.answer.content));
    const mail = turn.answer?.draft_email; // a mail drafted in the chat is found by its subject and its words
    if (mail) parts.push(String(mail.subject || ""), String(mail.body || ""));
  }
  return parts.join("\n");
}

/** Where `query` appears in `text` (accents and case ignored): {start, end, before, match, after} or null. */
export function findIn(text, query, room = 28) {
  const q = folded(String(query || "").trim()).out;
  if (!q) return null;
  const src = String(text || "");
  const f = folded(src);
  const k = f.out.indexOf(q);
  if (k < 0) return null;
  const start = f.at[k];
  const end = f.at[k + q.length];
  const flat = (s) => s.replace(/\s+/g, " ");
  let from = Math.max(0, start - room);
  let to = Math.min(src.length, end + room * 2);
  const sp = src.slice(from, start).search(/\s/); // start on a whole word
  if (from > 0 && sp >= 0 && from + sp + 1 < start) from += sp + 1;
  const sp2 = src.indexOf(" ", end + room);
  if (to < src.length && sp2 > 0 && sp2 < to) to = sp2;
  return {
    start,
    end,
    before: (from > 0 ? "…" : "") + flat(src.slice(from, start)).trimStart(),
    match: flat(src.slice(start, end)),
    after: flat(src.slice(end, to)).trimEnd() + (to < src.length ? "…" : ""),
  };
}

// ------------------------------------------------------------------ the title Bird proposes

/** A title the model proposed, cleaned and checked; `fallback` (the start of the question) when it is not usable. */
export function cleanTitle(raw, fallback = "") {
  let s = String(raw ?? "").split(/\r?\n/).find((l) => l.trim()) || "";
  s = s
    .replace(/^\s*(?:titre|title)\s*:\s*/i, "")
    .replace(/[*_`#>]+/g, "")
    .replace(/^[\s"'«“‘(\[]+|[\s"'»”’)\].,;:!]+$/g, "")
    .replace(/\s+/g, " ")
    .trim();
  const words = s.split(" ").filter(Boolean).length;
  if (s.length < 3 || s.length > 60 || words > 9 || /https?:|<|>|\{|\}/.test(s)) return fallback;
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/** The start of a question as a provisional title (52 characters at most, cut on a word). */
export function autoTitle(text) {
  const clean = String(text ?? "").replace(/\s+/g, " ").trim();
  if (clean.length <= 52) return clean;
  const cut = clean.slice(0, 52);
  return `${cut.slice(0, Math.max(cut.lastIndexOf(" "), 24))}…`;
}

/** Keep manual titles. Compare legacy titles to Bird’s suggestion or the first question before editing. */
export function userTitled(conv, first) {
  if (!conv || conv.userTitled) return !!conv;
  if (!conv.titled || !conv.title) return false;
  if (conv.proposed) return conv.title !== conv.proposed;
  return conv.title !== autoTitle(first?.content || "");
}

/** Lost files must be attached again after reload. */
export function contextDocs(attachments) {
  const list = Array.isArray(attachments) ? attachments : [];
  return {
    pending: list.filter((a) => !a.sent && !a.lost),
    context: list.filter((a) => a.sent && !a.lost),
    lost: list.filter((a) => a.lost),
  };
}

/** A newer copy of the open conversation arrived (another tab, another device): this tab keeps the files it
 * still holds. The copy names them without their bytes (sync-data.js slimForSync); a file waiting in this
 * tab's composer is not in it at all. Returns true when something was linked. */
export function relinkDocs(next, before) {
  if (!Array.isArray(next?.attachments) || !Array.isArray(before?.attachments) || next === before) return false;
  let linked = false;
  const held = before.attachments.filter((a) => a && !a.lost && typeof a.content === "string" && a.content);
  for (const doc of next.attachments) {
    if (!doc?.lost) continue;
    const mine = held.find((a) => a.name === doc.name && (a.encoding || "text") === "base64");
    if (!mine) continue;
    Object.assign(doc, { content: mine.content, encoding: "base64", size: mine.size || doc.size, lost: false },
      mine.ocr ? { ocr: mine.ocr } : {});
    linked = true;
  }
  for (const mine of held) {
    if (mine.sent || next.attachments.some((a) => a?.name === mine.name)) continue;
    next.attachments.push(mine);
    linked = true;
  }
  return linked;
}

// Preserve the server's language across UI switches. A legacy pin without a source must be redetected.
export function convLangToSend(conv) {
  if (!conv) return {};
  if (conv.lang && conv.langFrom !== "text" && conv.langFrom !== "ui") delete conv.lang; // pinned by an older app
  if (conv.lang !== "fr" && conv.lang !== "en") return {};
  return { conv_lang: conv.lang, conv_lang_src: conv.langFrom };
}

// Older servers omitted the source for text-based decisions.
export function keepConvLang(conv, lang, src) {
  if (!conv || (lang !== "fr" && lang !== "en")) return false;
  conv.lang = lang;
  conv.langFrom = src === "ui" ? "ui" : "text";
  return true;
}

/** Use the document title as /api/title subject, avoiding a model call. */
export function deliverableTitle(conv, turn) {
  const ref = turn?.answer?.canvas;
  if (!ref?.aid) return "";
  const a = conv?.canvas?.list?.[ref.aid] || null;
  const doc = ref.doc || (a ? a.draft || a.versions?.[a.cur]?.doc : null);
  const kind = doc?.kind || a?.kind;
  return doc && (kind === "deck" || kind === "doc") ? String(doc.title || "").trim() : "";
}

// Old answers could deliver the same Excel file as both a workbook and a sheet.
export function excelTwin(turn, a) {
  if (a?.kind !== "sheet" || a.draft || a.versions?.length !== 1) return false;
  const ref = turn?.answer?.canvas, v = a.versions[0];
  if (!ref?.aid || ref.aid !== a.aid || v?.you || v?.prev || v?.doc?.kind !== "sheet" ||
      (ref.version && ref.version !== v.n) || (ref.kind && ref.kind !== "sheet") ||
      turn.hidden || turn.shared || turn.role !== "assistant" || !Array.isArray(ref.files) || ref.files.length !== 1) return false;
  const [name] = ref.files;
  if (typeof name !== "string" || !/\.xls[xm]?$/i.test(name) || !Array.isArray(turn.files)) return false;
  const files = turn.files.filter(f => f?.name === name);
  return files.length === 1 && !files[0].lost && typeof files[0].data === "string" && !!files[0].data &&
    [...(turn.answer.widgets || []), ...(turn.widgets || []).flatMap(w => w?.widgets || [w])]
      .find(w => w?.type === "workbook" && w.made?.file === name);
}

export function turnCards(turn, c) {
  const answer = turn.answer;
  const cards = answer?.widgets?.length ? answer.widgets.filter(w =>
    !(w?.type === "workbook" && w.text_note === "refused" && w.error && !w.made && !w.patch &&
      !w.sheets && !w.next?.length && answer.content?.includes(w.error) && answer.content.includes(w.name))
  ) : turn.widgets || [];
  const twin = excelTwin(turn, c?.canvas?.list?.[turn.answer?.canvas?.aid]);
  return twin && !cards.includes(twin) ? [...cards, twin] : cards;
}

export function autoCanvas(c, choice) {
  const s = c?.canvas, a = s?.list?.[s.active];
  return a?.kind === "sheet" && choice !== a.aid && c.turns?.some(t => excelTwin(t, a)) ? null : a;
}

// Only the failure immediately before this new question can supply a missing project.
export function interruptedCode(c) {
  const s = c.canvas, turns = c.turns || [];
  const i = turns.findLastIndex(t => t.role === "user");
  const turn = turns[i - 1];
  if (turn?.role !== "assistant" || turn.hidden || turn.shared || !["error", "stopped"].includes(turn.status) ||
      turns[i - 2]?.role !== "user" || turns[i - 2].shared || turns[i - 2].hidden) return;
  const m = turn.canvasMade, saved = s?.interrupted;
  const a = m ? s?.list?.[m.aid] : turn.id && saved?.turn === turn.id && saved;
  const v = a?.versions?.[a.cur];
  if (a?.kind !== "code" || v?.doc?.kind !== "code" || (m && (a.aid !== m.aid || m.n !== v.n)) ||
      (s.active && s.active !== a.aid) || (c.repo && c.repo.id !== a.project?.id)) return;
  return { turn, a };
}

// Only group script downloads tied to a successful edit in this turn.
export function deliveryView(turn, question, excluded = []) {
  const files = turn.files || [], scripts = [];
  if (files.some(f => f?.name?.endsWith?.(".script.txt")) &&
      !/\b(?:scripts?|code source|source code)\b|\.txt\b/i.test(
        String(question?.content || "").replace(/\b(?:sans|pas de|without|no) (?:les? |de |the )?scripts?\b/gi, ""))) {
    const associated = new Set();
    const link = edit => {
      if (edit?.how !== "script" || typeof edit.file !== "string" ||
          !/-v[1-9]\d?\.(?:pptx|docx|xlsx)$/i.test(edit.file)) return;
      const name = edit.file.slice(0, -5) + ".script.txt";
      if (edit.script && edit.script !== name) return;
      if (files.some(f => f?.name === edit.file && f.data)) associated.add(name);
    };
    for (const step of turn.steps || [])
      if (step?.tool === "run_office_script" && step.status === "done") link(step.info?.office);
    for (const w of turn.answer?.widgets || []) if (w?.type === "officeedit") link(w);
    for (const name of associated) {
      const copies = files.filter(f => f?.name === name);
      if (copies.length === 1 && copies[0].data) scripts.push(copies[0]);
    }
  }
  return { groups: deliveryGroups(turn, [...excluded, ...scripts.map(f => f.name)]), scripts };
}

// Keep file bytes and mail recipients out of the shared inventory.
const OUTPUT_KIND = new Map([
  ["doc", "document"], ["document", "document"], ["slides", "deck"], ["deck", "deck"],
  ["sheet", "sheet"], ["code", "code"], ["page", "page"],
]);
export function outputsOf(conv, countOnly = false) {
  const out = [];
  let count = 0;
  const list = conv?.canvas?.list || {}, turns = conv?.turns || [];
  const twins = new Set(turns.filter(t => excelTwin(t, list[t?.answer?.canvas?.aid])).map(t => t.answer.canvas.aid));
  for (const a of Object.values(list)) {
    const last = a?.versions?.at?.(-1);
    if (!last || twins.has(a.aid)) continue;
    count++;
    if (countOnly) continue;
    const doc = a.versions[a.cur]?.doc || last.doc;
    out.push({
      id: `c:${a.aid}`, type: "canvas", aid: String(a.aid), kind: OUTPUT_KIND.get(a.kind) || "file",
      name: String(doc?.title || "").trim(), version: a.versions.length, at: Number(last.at) || 0,
    });
  }
  for (let i = turns.length - 1; i >= 0; i--) {
    const turn = turns[i];
    if (turn?.role !== "assistant") continue;
    const at = Number(turn.ts) || i;
    const mail = turn.answer?.draft_email;
    if (mail?.subject) {
      count++;
      if (!countOnly) out.push({ id: `m:${turn.id}`, type: "mail", kind: "mail", name: String(mail.subject), turn: turn.id, at });
    }
    if (!turn.files?.length) continue;
    const ref = turn.answer?.canvas;
    const inCanvas = twins.has(ref?.aid) ? [] : ref?.files || [];
    for (const {index, indexes} of deliveryView(turn, turns[i - 1], inCanvas).groups) {
      count++;
      if (countOnly) continue;
      const f = turn.files[index];
      const kind = /\.(xlsx|xlsm|xls|csv|tsv)$/i.test(f.name) ? "sheet" : /\.pptx$/i.test(f.name) ? "deck"
        : /\.docx$/i.test(f.name) ? "document" : OUTPUT_KIND.get(f.preview?.kind) || "file";
      out.push({
        id: `f:${turn.id}:${index}`, type: "file", kind, name: String(f.preview?.title || f.name),
        ...(indexes.length > 1 && { version: indexes.length, selected: indexes.indexOf(index) + 1 }),
        turn: turn.id, index, at, size: Number(f.size) || null, team: !!turn.crew,
      });
    }
  }
  return countOnly ? count : out.sort((a, b) => b.at - a.at);
}
