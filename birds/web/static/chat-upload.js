import { INLINE_BYTES, binaryBytes, uploadLimit } from "./sync-data.js";
// Only the dispatch copy carries server references. The composer, account history and
// retries always start from the original documents, with no transfer credentials.
const PART_CHARS = 2_400_000; // 1,800,000 bytes, an exact number of base64 groups.
const MAX_BODY = 4_200_000; // Below the 4.5 MB edge limit, including conversation metadata.

export class UploadError extends Error {
  constructor(code = "attachment_upload") {
    super(code);
    this.code = code;
  }
}

// Include images, previous deliverables and canvas media in the inline budget.
// Measure the rest of the JSON without serializing any potentially large files.
function transferPlan(body, limits) {
  const attachments = body.attachments || [];
  const docs = attachments.filter(a => a.encoding === "base64" && a.content);
  if (!docs.length) return [];
  const limit = uploadLimit(limits);
  if (!limit) {
    if (docs.some(a => binaryBytes(a.content) > INLINE_BYTES)) throw new UploadError();
    return [];
  }
  if (docs.reduce((n, a) => n + binaryBytes(a.content), 0) > limit)
    throw new UploadError("attachment_total");
  const metadata = { ...body, attachments: attachments.map(a =>
    a.encoding === "base64" ? { ...a, content: "" } : a) };
  const bytes = new TextEncoder().encode(JSON.stringify(metadata)).length;
  const inline = (body.images || []).reduce((n, img) => n + (img.url?.length || 0), 0) +
    (body.made || []).reduce((n, f) => n + (f.content?.length || 0), 0) +
    Object.values(body.canvas_media || {}).reduce((n, data) => n + data.length, 0);
  let room = Math.min(MAX_BODY - bytes - docs.length * 64, (limits.max_binary_chars || 3_400_000) - inline);
  if (room < 0) throw new UploadError("request_too_large");
  // Keep the smallest documents inline first. Preserve the original order at dispatch.
  const large = new Set();
  for (const a of docs.slice().sort((a, b) => a.content.length - b.content.length)) {
    if (binaryBytes(a.content) > INLINE_BYTES || a.content.length > room) large.add(a);
    else room -= a.content.length;
  }
  return docs.filter(a => large.has(a));
}

async function digest(content) {
  // Avoid allocating a binary string the size of the file on older mobile browsers.
  const bytes = new Uint8Array(binaryBytes(content));
  for (let i = 0; i < content.length; i += PART_CHARS) {
    const s = atob(content.slice(i, i + PART_CHARS));
    const offset = (i / 4) * 3;
    for (let j = 0; j < s.length; j++) bytes[offset + j] = s.charCodeAt(j);
  }
  const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  return Array.from(hash, b => b.toString(16).padStart(2, "0")).join("");
}

const SERVER_ERRORS = new Set(["access_code", "unauthorized", "attachment_type", "attachment_invalid",
  "plan_restricted", "rate_limited", "pair_required", "pair_invalid", "pair_locked"]);

async function sendPart(payload, { signal, headers, check }) {
  // A repeated fragment is idempotent. Never retry chat itself or a policy refusal.
  for (let retry = 0; retry < 2; retry++) {
    check();
    try {
      const response = await fetch("/api/chat/upload", {
        method: "POST", headers, credentials: "same-origin", redirect: "error", cache: "no-store",
        signal: AbortSignal.any([signal, AbortSignal.timeout(90_000)]), body: JSON.stringify(payload),
      });
      const result = await response.json().catch(() => null);
      if (response.ok) {
        const id = result?.upload_id;
        if (typeof id !== "string" || !/^[a-z2-7]{26}$/.test(id) || (payload.upload_id && payload.upload_id !== id))
          throw new UploadError();
        return id;
      }
      const code = result?.detail?.code;
      if (SERVER_ERRORS.has(code)) throw new UploadError(code);
      if (response.status === 413) throw new UploadError("attachment_total");
      if (![502, 503, 504].includes(response.status)) throw new UploadError();
    } catch (error) {
      signal.throwIfAborted();
      if (error instanceof UploadError) throw error;
    }
  }
  throw new UploadError();
}

export async function uploadAttachments(body, {
  limits, headers, signal, allowed, progress, cache,
}) {
  const docs = transferPlan(body, limits);
  if (!docs.length) return body;
  const check = () => {
    signal.throwIfAborted();
    if (!allowed()) throw new UploadError("stopped");
  };
  check();
  // Never send the user's provider credentials to the upload endpoint.
  const access = { "Content-Type": "application/json" };
  for (const k of ["X-Bird-Access", "X-Bird-Lang", "X-Bird-Mode"]) if (headers[k]) access[k] = headers[k];
  const refs = new Map();
  const total = docs.reduce((n, a) => n + a.content.length, 0);
  let sent = 0;
  // Sequential requests establish the guest's same-origin cookie before the next file.
  for (const doc of docs) {
    const { name, content } = doc;
    const saved = cache.get(doc);
    if (saved && saved.until > Date.now() && saved.name === name && saved.content === content) {
      refs.set(doc, saved.id);
      sent += content.length;
      continue;
    }
    progress(Math.floor(sent * 100 / total));
    const sha256 = await digest(content);
    const size = binaryBytes(content);
    let id;
    for (let i = 0, part = 0; i < content.length; i += PART_CHARS, part++) {
      const chunk = content.slice(i, i + PART_CHARS);
      id = await sendPart({ name, size, sha256, part, content: chunk, upload_id: id }, { signal, headers: access, check });
      check();
      sent += chunk.length;
      progress(Math.floor(sent * 100 / total));
    }
    refs.set(doc, id);
    cache.set(doc, { name, content, id, until: Date.now() + 9 * 60_000 });
  }
  check();
  return { ...body, attachments: body.attachments.map(a => refs.has(a)
    ? { ...a, content: "", upload_id: refs.get(a) } : a) };
}
