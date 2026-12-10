// « Importer depuis ChatGPT ou Claude » (Réglages → Données): the official export of either service, read on this
// device, its conversations added to Bird's history in this browser. Nothing is sent to Bird's server: the file is
// read here, and what is kept goes where Bird keeps its own conversations (localStorage, « bird.conv.<id> »).
// Pure logic (node tests: tests/js/history-import.test.mjs); the dialog: history-import.js.
//
// The formats, as the two services write them (read with care: a field may be missing, an old export may differ):
// - ChatGPT (« Exporter les données », a .zip holding conversations.json): an array of conversations, each a tree of
//   messages (`mapping`: id → {message, parent, children}); the conversation as last shown is the path from
//   `current_node` up to the root. A message: author.role (user | assistant | system | tool), content.content_type
//   (text, multimodal_text, code, …) and content.parts; metadata.is_visually_hidden_from_conversation hides it.
// - Claude (« Exporter les données », a .zip holding conversations.json): an array of conversations, each with
//   uuid, name, created_at, updated_at and chat_messages [{sender: human | assistant, text, content: [{type, text}],
//   created_at}].
// Only the words of the person and of the assistant are taken: images, files, tool calls and code runs are left out
// (counted, and said in the preview). The words are data: shown as any answer is, never run.

export const MAX_FILE = 300 * 1024 * 1024; // a larger file: « extract conversations.json and choose it »
export const MAX_CONVS = 5000;
export const MAX_TURNS = 600; // per conversation (the oldest kept: the start of the exchange)
export const MAX_TEXT = 100_000; // per message

const ID = /^[\w-]{1,80}$/;

// ------------------------------------------------------------------ the .zip (stored or deflated, no zip64)

const u16 = (b, o) => b[o] | (b[o + 1] << 8);
const u32 = (b, o) => (b[o] | (b[o + 1] << 8) | (b[o + 2] << 16) | (b[o + 3] << 24)) >>> 0;

/** Whether these bytes start like a .zip. */
export const isZip = (bytes) => bytes.length > 4 && u32(bytes, 0) === 0x04034b50;

/** The text of `conversations.json` inside a .zip (the shortest path of that name), or throws Error(code):
 * "zip" (not readable), "missing" (no such file), "zip64" / "big" (too large to read here). */
export async function readZipEntry(bytes, wanted = "conversations.json") {
  let end = -1;
  for (let i = bytes.length - 22; i >= Math.max(0, bytes.length - 65557); i--)
    if (u32(bytes, i) === 0x06054b50) {
      end = i;
      break;
    }
  if (end < 0) throw new Error("zip");
  const count = u16(bytes, end + 10);
  let at = u32(bytes, end + 16);
  if (at === 0xffffffff || count === 0xffff) throw new Error("zip64");
  let best = null;
  const dec = new TextDecoder();
  for (let k = 0; k < count; k++) {
    if (at + 46 > bytes.length || u32(bytes, at) !== 0x02014b50) throw new Error("zip");
    const method = u16(bytes, at + 10);
    const size = u32(bytes, at + 20);
    const full = u32(bytes, at + 24);
    const nameLen = u16(bytes, at + 28);
    const extra = u16(bytes, at + 30);
    const note = u16(bytes, at + 32);
    const local = u32(bytes, at + 42);
    const name = dec.decode(bytes.subarray(at + 46, at + 46 + nameLen));
    if ((name === wanted || name.endsWith(`/${wanted}`)) && (!best || name.length < best.name.length))
      best = { name, method, size, full, local };
    at += 46 + nameLen + extra + note;
  }
  if (!best) throw new Error("missing");
  if (best.size === 0xffffffff || best.full === 0xffffffff || best.local === 0xffffffff) throw new Error("zip64");
  if (best.full > MAX_FILE) throw new Error("big");
  const l = best.local;
  if (u32(bytes, l) !== 0x04034b50) throw new Error("zip");
  const start = l + 30 + u16(bytes, l + 26) + u16(bytes, l + 28);
  const data = bytes.subarray(start, start + best.size);
  if (best.method === 0) return dec.decode(data);
  if (best.method !== 8 || typeof DecompressionStream === "undefined") throw new Error("zip");
  const stream = new Blob([data]).stream().pipeThrough(new DecompressionStream("deflate-raw"));
  return await new Response(stream).text();
}

// ------------------------------------------------------------------ the two formats

/** "chatgpt", "claude" or null, from the parsed conversations.json. */
export function detect(data) {
  const list = Array.isArray(data) ? data : null;
  const first = list?.find((c) => c && typeof c === "object");
  if (!first) return null;
  if (first.mapping && typeof first.mapping === "object") return "chatgpt";
  if (Array.isArray(first.chat_messages)) return "claude";
  return null;
}

const ms = (v) => {
  if (typeof v === "number" && Number.isFinite(v)) return v < 1e11 ? Math.round(v * 1000) : Math.round(v); // seconds
  const t = Date.parse(String(v ?? ""));
  return Number.isFinite(t) ? t : 0;
};

/** The service's citation marks, which mean nothing outside it: ChatGPT's private-use « cite » runs and 【…†…】. */
export function clean(text) {
  return String(text ?? "")
    .replace(/[ \t]*\uE200[^\uE201]*\uE201/g, "")
    .replace(/[\uE000-\uF8FF]/g, "")
    .replace(/[ \t]*【[^【】\n]{0,80}†[^【】\n]{0,80}】/g, "")
    .replace(/\r\n?/g, "\n")
    .trim()
    .slice(0, MAX_TEXT);
}

/** One ChatGPT conversation: { key, title, created, updated, messages, left } (left: parts not taken). */
function chatgptOne(c) {
  const map = c.mapping && typeof c.mapping === "object" ? c.mapping : {};
  // the conversation as last shown: current_node up to the root (else the newest leaf)
  let node = typeof c.current_node === "string" && map[c.current_node] ? c.current_node : null;
  if (!node) {
    const leaves = Object.keys(map).filter((k) => !(map[k]?.children || []).length);
    node = leaves.sort((a, b) => ms(map[b]?.message?.create_time) - ms(map[a]?.message?.create_time))[0] || null;
  }
  const path = [];
  const seen = new Set();
  while (node && map[node] && !seen.has(node) && path.length < 20000) {
    seen.add(node);
    path.push(map[node]);
    node = map[node].parent;
  }
  path.reverse();
  const messages = [];
  let left = 0;
  for (const n of path) {
    const m = n?.message;
    if (!m) continue;
    const role = m.author?.role;
    if (role !== "user" && role !== "assistant") {
      if (role === "tool") left++;
      continue;
    }
    if (m.metadata?.is_visually_hidden_from_conversation || m.metadata?.is_user_system_message) continue;
    const type = m.content?.content_type;
    if (type !== "text" && type !== "multimodal_text") {
      if (type !== "thoughts" && type !== "reasoning_recap" && type !== "model_editable_context") left++;
      continue;
    }
    const parts = Array.isArray(m.content?.parts) ? m.content.parts : [];
    const words = parts.filter((p) => typeof p === "string");
    left += parts.length - words.length; // images, files
    const text = clean(words.join("\n\n"));
    if (!text) continue;
    messages.push({ role, text, ts: ms(m.create_time) });
  }
  return {
    key: String(c.conversation_id || c.id || ""),
    title: String(c.title || "").trim(),
    created: ms(c.create_time),
    updated: ms(c.update_time) || ms(c.create_time),
    messages,
    left,
  };
}

/** One Claude conversation, same shape. */
function claudeOne(c) {
  const messages = [];
  let left = 0;
  for (const m of Array.isArray(c.chat_messages) ? c.chat_messages : []) {
    const role = m?.sender === "human" ? "user" : m?.sender === "assistant" ? "assistant" : null;
    if (!role) continue;
    let text = "";
    if (Array.isArray(m.content) && m.content.length) {
      const blocks = m.content.filter((b) => b && b.type === "text" && typeof b.text === "string");
      left += m.content.filter((b) => b && b.type && b.type !== "text" && b.type !== "thinking").length;
      text = blocks.map((b) => b.text).join("\n\n");
    }
    if (!text.trim()) text = typeof m.text === "string" ? m.text : "";
    left += (Array.isArray(m.attachments) ? m.attachments.length : 0) + (Array.isArray(m.files) ? m.files.length : 0);
    text = clean(text);
    if (!text) continue;
    messages.push({ role, text, ts: ms(m.created_at) });
  }
  return {
    key: String(c.uuid || ""),
    title: String(c.name || "").trim(),
    created: ms(c.created_at),
    updated: ms(c.updated_at) || ms(c.created_at),
    messages,
    left,
  };
}

/** The parsed file → { source, convs: [...] } (newest first, empty ones dropped), or throws Error("format"). */
export function parseExport(data) {
  const source = detect(data);
  if (!source) throw new Error("format");
  const one = source === "chatgpt" ? chatgptOne : claudeOne;
  const convs = [];
  for (const c of data) {
    if (!c || typeof c !== "object") continue;
    const got = one(c);
    if (!got.messages.some((m) => m.role === "user")) continue;
    convs.push(got);
  }
  convs.sort((a, b) => b.updated - a.updated);
  return { source, convs: convs.slice(0, MAX_CONVS) };
}

/** Text or bytes of the chosen file → { source, convs }. Throws Error(code): format, zip, missing, zip64, big. */
export async function readExport(bytes) {
  if (bytes.length > MAX_FILE) throw new Error("big");
  const text = isZip(bytes) ? await readZipEntry(bytes) : new TextDecoder().decode(bytes);
  let data;
  try {
    data = JSON.parse(text.charCodeAt(0) === 0xfeff ? text.slice(1) : text);
  } catch {
    throw new Error("format");
  }
  return parseExport(data);
}

/** The preview's figures: conversations, messages, first and last day, parts left out. */
export function summary(convs) {
  let messages = 0;
  let left = 0;
  let from = Infinity;
  let to = 0;
  for (const c of convs) {
    messages += c.messages.length;
    left += c.left;
    if (c.created) from = Math.min(from, c.created);
    to = Math.max(to, c.updated || c.created || 0);
  }
  return { convs: convs.length, messages, left, from: Number.isFinite(from) ? from : 0, to };
}

// ------------------------------------------------------------------ into Bird's history

const PREFIX = { chatgpt: "gpt", claude: "cld" };

/** Bird's id of an imported conversation: the same file imported twice gives the same ids (no double). */
export function birdId(source, key, i = 0) {
  const k = String(key || "").replace(/[^\w-]/g, "").slice(0, 64) || `n${i}`;
  const id = `${PREFIX[source] || "imp"}-${k}`;
  return ID.test(id) ? id : `${PREFIX[source] || "imp"}-n${i}`;
}

/** A parsed conversation as Bird stores it (app.js saveConv / loadTurns). */
export function toBird(source, c, i = 0, now = Date.now()) {
  const turns = [];
  let n = 0;
  for (const m of c.messages.slice(0, MAX_TURNS)) {
    const ts = m.ts || c.created || now;
    n += 1;
    if (m.role === "user") {
      // two questions in a row (an answer left out): they stay apart, each its own bubble
      turns.push({ role: "user", id: `u-${n}`, content: m.text, attachments: [], images: [], ts });
    } else {
      // two answers in a row (a « regenerate » kept by the service): joined, one answer
      const last = turns[turns.length - 1];
      if (last?.role === "assistant") {
        last.answer.content += `\n\n${m.text}`;
        last.text = last.answer.content;
        continue;
      }
      turns.push({
        role: "assistant",
        id: `a-${n}`,
        status: "done",
        steps: [],
        files: [],
        reasoning: "",
        text: m.text,
        answer: { content: m.text, sources: [], images: [], charts: [], web_images: [], code_checks: [], widgets: [],
          stop_reason: "answer", memo: "" }, // prettier-ignore
        usage: null,
        error: null,
        feedback: null,
        imported: source,
        ts,
      });
    }
  }
  const created = c.created || now;
  return {
    id: birdId(source, c.key, i),
    title: (c.title || c.messages.find((m) => m.role === "user")?.text || "").replace(/\s+/g, " ").trim().slice(0, 120),
    created,
    updated: c.updated || created,
    turns,
    attachments: [],
    imported: { from: source, at: now },
  };
}

/** Adds the chosen conversations to `store` (core.js's store). Returns { added, updated, kept, full }: kept, the
 * ones this browser has newer; full, true when storage ran out (the rest is not written). */
export function importConvs(store, source, convs, now = Date.now()) {
  const index = (store.json("bird.convs", []) || []).filter((c) => c && c.id);
  const byId = new Map(index.map((c) => [c.id, c]));
  let added = 0;
  let updated = 0;
  let kept = 0;
  let full = false;
  convs.forEach((c, i) => {
    if (full) return;
    const conv = toBird(source, c, i, now);
    if (!conv.turns.length) return;
    const have = byId.get(conv.id);
    if (have && (Number(have.updated) || 0) >= conv.updated) {
      kept += 1; // continued in Bird since, or the same: ours stays
      return;
    }
    if (!store.set(`bird.conv.${conv.id}`, JSON.stringify(conv))) {
      full = true;
      return;
    }
    byId.set(conv.id, {
      ...(have || {}),
      id: conv.id,
      title: conv.title,
      created: conv.created,
      updated: conv.updated,
      n: conv.turns.length,
      att: "",
    });
    if (have) updated += 1;
    else added += 1;
  });
  const merged = [...byId.values()].sort((a, b) => (Number(b.updated) || 0) - (Number(a.updated) || 0));
  store.set("bird.convs", JSON.stringify(merged));
  return { added, updated, kept, full };
}
