// The public page of a shared trial version (/p/<id>, poc-page.js): its pure parts, tested by node
// (tests/js/poc-page.test.mjs) and mirrored on the server's own limits (birds/web/studio/poc_share.py VisitorBody):
// the request body, the history the page keeps, the visitor's text files, the workflow's inputs, the error words.

export const MAX_MESSAGES = 12; // pairs kept by the page (poc_share.MAX_MESSAGES): the oldest go first
export const MAX_MESSAGE = 4000; // characters of the visitor's message (poc_share.MAX_MESSAGE)
export const MAX_ANSWER = 16000; // characters of an answer sent back as history (the server allows 4 × MAX_MESSAGE)
export const MAX_FILES = 2; // per turn (poc_share.MAX_FILES)
export const MAX_FILE_CHARS = 200_000; // characters of one text file (poc_share.MAX_FILE_CHARS)
export const MAX_FILE_BYTES = 5_000_000; // the file as picked: read only below this
export const TEXT_FILE = /\.(txt|md|markdown|csv|tsv|json)$/i;
export const MAX_COMMENT = 300;
const UUID4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

/** A conversation id the server accepts (a version-4 uuid, lower case), from ``crypto.randomUUID`` or by hand. */
export function newConversation(rand = globalThis.crypto) {
  const got = rand?.randomUUID?.();
  if (got && UUID4.test(got)) return got;
  const b = new Uint8Array(16);
  if (rand?.getRandomValues) rand.getRandomValues(b);
  else for (let i = 0; i < 16; i++) b[i] = Math.floor(Math.random() * 256);
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const x = [...b].map((v) => v.toString(16).padStart(2, "0")).join("");
  return `${x.slice(0, 8)}-${x.slice(8, 12)}-${x.slice(12, 16)}-${x.slice(16, 20)}-${x.slice(20)}`;
}

/** The history sent with a turn: the last pairs, each message within the server's bounds, the last one the visitor's. */
export function history(messages) {
  const out = messages
    .filter((m) => (m.role === "user" || m.role === "assistant") && typeof m.content === "string" && m.content.trim())
    .map((m) => ({ role: m.role, content: m.content.slice(0, m.role === "user" ? MAX_MESSAGE : MAX_ANSWER) }));
  return out.slice(-MAX_MESSAGES * 2);
}

/** The body of ``POST /api/p/<id>/chat``: only the fields the server accepts (it refuses any other). */
export function chatBody({ messages, conversation, lang, workflow = null, files = [] }) {
  const body = { messages: history(messages), conversation, lang: lang === "en" ? "en" : "fr" };
  if (workflow) body.workflow = workflow;
  const f = (files || []).slice(0, MAX_FILES).map((x) => ({ name: String(x.name).slice(0, 160), content: String(x.content).slice(0, MAX_FILE_CHARS) }));
  if (f.length) body.files = f;
  return body;
}

/** Whether a picked file can be read as text here: ``ok`` or the reason (« type », « size »). */
export function fileCheck(name, size) {
  if (!TEXT_FILE.test(String(name || ""))) return "type";
  if (!(size >= 0) || size > MAX_FILE_BYTES) return "size";
  return "ok";
}

/** The workflow's start: {inputs} with a text input's words and a file input's names ({files: [...]}, read from the
 *  turn's files), or the ids of the required inputs left empty. */
export function workflowStart(inputs, values, files) {
  const out = {};
  const missing = [];
  for (const i of inputs || []) {
    if (i.kind === "file") {
      const names = (files[i.id] || []).map((f) => f.name);
      if (names.length) out[i.id] = { files: names };
      else if (i.required) missing.push(i.id);
    } else {
      const v = String(values[i.id] || "").trim();
      if (v) out[i.id] = v.slice(0, 20000);
      else if (i.required) missing.push(i.id);
    }
  }
  return { start: { inputs: out }, missing };
}

/** The words of a refusal (status and code of the server, or an error event's code): a string key. */
export function errorKey(status, code) {
  const c = String(code || "");
  if (c.startsWith("limit_") || (status === 429 && c !== "rate_limited" && c !== "concurrency_limit")) return "poc.try.limit";
  if (status === 410 || c === "gone" || c === "expired" || c === "poc_share_off" || c === "not_found") return "poc.try.gone";
  if (status === 429 || c === "rate_limited" || c === "concurrency_limit") return "poc.try.busy";
  return "poc.try.error";
}

/** Whether the page should stop offering the trial after this refusal (the link gone or off). */
export const isFinal = (key) => key === "poc.try.gone";

/** Server-sent events: complete frames only, the rest kept for the next chunk (a ``: comment`` line ignored). */
export function readFrames(buf) {
  const events = [];
  const parts = buf.split("\n\n");
  const rest = parts.pop();
  for (const frame of parts) {
    const data = frame.split("\n").filter((l) => l.startsWith("data:")).map((l) => l.slice(5).trim()).join("\n");
    if (!data) continue;
    try {
      events.push(JSON.parse(data));
    } catch {
      /* a broken frame: skipped */
    }
  }
  return { events, rest };
}

/** The next steps the page may show after an answer: the harness's own (2-3), never words the answer wrote. */
export function nextSteps(ev, hasWorkflow) {
  if (!ev || ev.type !== "suggestions" || !(ev.source === "harness" || hasWorkflow)) return [];
  return (Array.isArray(ev.items) ? ev.items : []).filter((x) => x && typeof x.label === "string" && typeof x.prompt === "string" && x.label.trim() && x.prompt.trim()).slice(0, 3);
}
