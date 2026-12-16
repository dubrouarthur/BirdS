import { INLINE_BYTES, binaryBytes, uploadLimit } from "./sync-data.js";
// Only the dispatch copy carries server references. The composer, account history and
// retries always start from the original documents, with no transfer credentials.
const PART_CHARS = 2_400_000; // 1,800,000 bytes, an exact number of base64 groups.
const MAX_BODY = 4_200_000; // Below the 4.5 MB edge limit, including conversation metadata.

// The server keeps an upload for 30 minutes from its first part and says how long is left (expires_in).
// A reference is reused five minutes less long.
const KEEP_MS = 25 * 60_000;
const BACKOFF = [1000, 2000, 4000, 8000]; // A short mobile drop must not lose the parts already sent.
const OFFLINE_MS = 120_000;
const MAX_PAUSES = 3;

export class UploadError extends Error {
  constructor(code = "attachment_upload", status = 0, detail, headers) {
    super(code);
    this.code = code;
    this.status = status;
    this.detail = detail; // The day's quota refused before the transfer: what the quota card shows.
    this.headers = headers;
  }
}

function sleep(ms, signal) {
  return new Promise((resolve, reject) => {
    if (signal.aborted) return reject(signal.reason);
    const stop = () => { clearTimeout(timer); reject(signal.reason); };
    const timer = setTimeout(() => { signal.removeEventListener("abort", stop); resolve(); }, ms);
    signal.addEventListener("abort", stop, { once: true });
  });
}

// Wait for the connection instead of burning the retries of a part while the device is offline.
function online(signal) {
  if (globalThis.navigator?.onLine !== false || !globalThis.addEventListener) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const end = fn => () => {
      clearTimeout(timer);
      globalThis.removeEventListener("online", back);
      signal.removeEventListener("abort", stop);
      fn();
    };
    const back = end(resolve), stop = end(() => reject(signal.reason));
    const timer = setTimeout(end(resolve), OFFLINE_MS);
    globalThis.addEventListener("online", back);
    signal.addEventListener("abort", stop, { once: true });
    if (signal.aborted) stop();
  });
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

async function sendPart(payload, { signal, headers, check, wait, paused }) {
  // A repeated fragment is idempotent. Never retry chat itself or a policy refusal.
  for (let failures = 0, pauses = 0; ;) {
    check();
    await online(signal);
    check();
    let hold = 0;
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
        return result;
      }
      const code = result?.detail?.code;
      if (response.status === 429 && code === "quota_reached")
        throw new UploadError(code, 429, result.detail, response.headers);
      if (response.status === 429 && code === "rate_limited") {
        // The limit is a sliding minute: wait as asked and continue the same upload.
        const asked = Number(response.headers.get("Retry-After")) || Number(result.detail.retry_after) || 60;
        hold = Math.min(120, Math.max(1, Math.ceil(asked)));
      } else {
        if (SERVER_ERRORS.has(code)) throw new UploadError(code, response.status);
        if (response.status === 413) throw new UploadError("attachment_total", 413);
        if (![502, 503, 504].includes(response.status)) throw new UploadError();
      }
    } catch (error) {
      signal.throwIfAborted();
      if (error instanceof UploadError) throw error;
    }
    if (hold) {
      if (++pauses > MAX_PAUSES) throw new UploadError("rate_limited", 429);
      for (let left = hold; left > 0; left--) {
        paused(left);
        await wait(1000, signal);
        check();
      }
      paused(0);
      continue;
    }
    if (failures >= BACKOFF.length) throw new UploadError();
    await wait(BACKOFF[failures++], signal);
  }
}

// A transfer that stopped on the network or on a stop keeps its parts for the next attempt.
const RESUMABLE = new Set(["attachment_upload", "stopped", "rate_limited"]);

export async function uploadAttachments(body, {
  limits, headers, signal, allowed, progress, cache, paused = () => {}, wait = sleep,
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
  // The next part of a turn already counted is not a new message for the day's quota.
  if (body.agent_slice || body.approved?.length || body.denied?.length) access["X-Bird-Continuation"] = "1";
  const refs = new Map();
  const total = docs.reduce((n, a) => n + a.content.length, 0);
  const now = Date.now();
  for (const [key, entry] of cache) if (entry.until <= now) cache.delete(key);
  let sent = 0;
  // Sequential requests establish the guest's same-origin cookie before the next file.
  for (const doc of docs) {
    const { name, content } = doc;
    const key = name + "\n" + content.length;
    let saved = cache.get(key);
    if (saved && saved.content !== content) saved = null;
    if (saved?.done) {
      refs.set(doc, saved.id);
      sent += content.length;
      continue;
    }
    const size = binaryBytes(content);
    const at = part => Math.floor((sent + Math.min(content.length, part * PART_CHARS)) * 100 / total);
    // A transfer the server no longer has (expired, or a guest's second tab replaced the upload cookie)
    // starts again from its first part, once.
    for (let again = false; ; again = true) {
      progress(at(saved?.next || 0));
      saved ||= { content, sha256: await digest(content), id: undefined, next: 0, done: false, until: Date.now() + KEEP_MS };
      cache.set(key, saved);
      try {
        for (let part = saved.next, i = part * PART_CHARS; i < content.length; i += PART_CHARS, part++) {
          const got = await sendPart({ name, size, sha256: saved.sha256, part, content: content.slice(i, i + PART_CHARS),
            upload_id: saved.id }, { signal, headers: access, check, wait, paused });
          saved.id = got.upload_id;
          if (got.expires_in > 0) saved.until = Math.min(saved.until, Date.now() + got.expires_in * 1000 - 300_000);
          saved.next = part + 1;
          check();
          progress(at(saved.next));
          if (got.complete) break; // The server already holds this owner's copy of the file.
        }
        break;
      } catch (error) {
        const refused = error instanceof UploadError && !RESUMABLE.has(error.code);
        if (refused) cache.delete(key);
        if (again || !refused || error.status !== 410) throw error;
        saved = null;
      }
    }
    saved.done = true;
    refs.set(doc, saved.id);
    sent += content.length;
  }
  check();
  return { ...body, attachments: body.attachments.map(a => refs.has(a)
    ? { ...a, content: "", upload_id: refs.get(a) } : a) };
}
