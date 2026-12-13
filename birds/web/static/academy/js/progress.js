// Anonymous progress lives at KEY. The authenticated store uses its own key per account (sync.js).
export const KEY = "bird.academy.v1";
export const MAX_BYTES = 64 * 1024;
const LESSON = /^[a-z0-9-]{2,24}\.[a-z0-9-]{2,24}$/;
const COURSE = /^[a-z0-9-]{2,24}$/;
export const TOKEN = /^[A-Za-z0-9_-]{8,4000}\.[A-Za-z0-9_-]{8,64}$/;
const PLEDGE = /^[a-z-]{2,24}$/;

export const empty = () => ({ v: 1, seen: {}, done: [], check: {}, receipts: {}, cert: "", certificates: {}, pledges: [] });

/** A stored value (string or object) as a clean state: anything unexpected is dropped, never trusted. */
export function parse(raw) {
  let data = raw;
  if (typeof raw === "string") {
    try {
      data = JSON.parse(raw);
    } catch {
      return empty();
    }
  }
  const out = empty();
  if (!data || typeof data !== "object" || data.v !== 1) return out;
  for (const [k, t] of Object.entries(data.seen || {}))
    if (LESSON.test(k) && Number.isFinite(t) && t > 0) out.seen[k] = Math.round(t);
  if (Array.isArray(data.done)) out.done = [...new Set(data.done.filter((k) => typeof k === "string" && LESSON.test(k)))];
  for (const [k, r] of Object.entries(data.check || {}))
    if (LESSON.test(k) && Array.isArray(r) && r.length <= 8) out.check[k] = r.map((x) => (x ? 1 : 0));
  for (const [k, t] of Object.entries(data.receipts || {}))
    if (COURSE.test(k) && typeof t === "string" && TOKEN.test(t)) out.receipts[k] = t;
  // Named links stay on this device. Old final certificates are still readable via the original cert key.
  for (const [k, token] of Object.entries(data.certificates || {}).slice(0, 8))
    if (COURSE.test(k) && typeof token === "string" && TOKEN.test(token)) out.certificates[k] = token;
  if (typeof data.award === "string" && TOKEN.test(data.award)) out.award = data.award;
  if (typeof data.cert === "string" && TOKEN.test(data.cert)) out.cert = data.cert;
  if (Array.isArray(data.pledges))
    out.pledges = [...new Set(data.pledges.filter((p) => typeof p === "string" && PLEDGE.test(p)))].slice(0, 3);
  return out;
}

export function read(kv) {
  try {
    return parse(kv.get(KEY));
  } catch {
    return empty();
  }
}

/** The state as stored: the oldest « seen » marks go first if it ever outgrows MAX_BYTES. */
export function serialize(state) {
  const st = parse(state);
  let text = JSON.stringify(st);
  const order = Object.entries(st.seen).sort((a, b) => a[1] - b[1]);
  while (text.length > MAX_BYTES && order.length) {
    delete st.seen[order.shift()[0]];
    text = JSON.stringify(st);
  }
  return text;
}

export function save(kv, state) {
  try {
    kv.set(KEY, serialize(state));
    return true;
  } catch {
    return false; // private browsing, full storage: progress stays for this visit only
  }
}

// A check completed elsewhere doesn't reveal the answers, or even imply a perfect score.
export const completed = (state, key) => !!state.check[key]?.length || state.done.includes(key);

/** The only information allowed to leave the device for progress sync. */
export function shared(state) {
  const { seen, done, check, receipts } = parse(state);
  return { v: 1, seen, done: [...new Set([...done, ...Object.keys(check).filter((key) => check[key].length)])].sort(), receipts };
}

/** Keep private data local. Only replay unsent work on top of a fresh server snapshot of the SAME epoch. */
export function reconcile(local, remote, pending, account = "") {
  const server = shared(remote);
  if (pending) {
    for (const [key, time] of Object.entries(local.seen)) server.seen[key] = Math.max(server.seen[key] || 0, time);
    server.done = [...new Set([...server.done, ...shared(local).done])];
    // Prefer a newer pass receipt over a stale one when two devices took the same quiz.
    // Signatures and eligibility are only ever checked by the server.
    const newer = (a, b) => {
      const first = peek(a), second = peek(b);
      // An anonymous pass must not overwrite an authenticated one during guest import.
      if (account && (first?.u === account) !== (second?.u === account)) return first?.u === account ? a : b;
      return !b || first?.iat > second?.iat ? a : b;
    };
    for (const [id, token] of Object.entries(local.receipts)) server.receipts[id] = newer(token, server.receipts[id]);

  }
  return parse({ ...local, ...server });
}

export const lessonKey = (course, lesson) => `${course}.${lesson}`;

export function markSeen(state, course, lesson, now = Date.now()) {
  const k = lessonKey(course, lesson);
  if (LESSON.test(k)) state.seen[k] = now;
  return state;
}

/** One lesson check's results (1 right, 0 to review), one per question. */
export function recordCheck(state, course, lesson, results) {
  const k = lessonKey(course, lesson);
  if (LESSON.test(k) && Array.isArray(results)) state.check[k] = results.slice(0, 8).map((x) => (x ? 1 : 0));
  return state;
}

export function setReceipt(state, course, token) {
  if (COURSE.test(course) && TOKEN.test(token || "")) state.receipts[course] = token;
  return state;
}

export function setPledges(state, list) {
  state.pledges = parse({ v: 1, pledges: list }).pledges;
  return state;
}

/** A token's payload, read without checking it (the server checks; this is only for display). */
export function peek(token) {
  try {
    const head = String(token).split(".")[0].replaceAll("-", "+").replaceAll("_", "/");
    const bin = atob(head + "=".repeat((4 - (head.length % 4)) % 4));
    const bytes = Uint8Array.from(bin, (c) => c.charCodeAt(0));
    return JSON.parse(new TextDecoder().decode(bytes));
  } catch {
    return null;
  }
}

/** Where a course stands: lessons opened, lessons whose check was answered, quiz passed. */
export function courseStatus(state, course, lessonIds) {
  const seen = lessonIds.filter((l) => state.seen[lessonKey(course, l)]).length;
  const done = lessonIds.filter((l) => completed(state, lessonKey(course, l))).length;
  const receipt = state.receipts[course];
  const p = receipt ? peek(receipt) : null;
  return { seen, done, total: lessonIds.length, passed: !!p, score: p ? [p.s, p.n] : null };
}

// Prefer new lessons. On resume, revisit skipped checks before the quiz.
export function nextLesson(state, catalog, resume = false) {
  let skipped = null;
  for (const c of catalog.courses || []) {
    for (const l of c.lessons || []) {
      const key = lessonKey(c.id, l.id);
      if (resume && completed(state, key)) continue;
      const next = { course: c.id, lesson: l.id };
      if (!state.seen[key]) return next;
      if (resume) skipped ??= next;
    }
  }
  return skipped;
}

/** Continue the last course visited. Opening a lesson does not complete its check. */
export function resumeLesson(state, catalog) {
  let latest = 0;
  let current = null;
  for (const course of catalog.courses || []) {
    for (const lesson of course.lessons || []) {
      const key = lessonKey(course.id, lesson.id);
      if (state.seen[key] > latest) {
        latest = state.seen[key];
        current = { course, lesson, key };
      }
    }
  }
  if (current) {
    const { course, lesson, key } = current;
    if (!completed(state, key)) return { course: course.id, lesson: lesson.id };
    const next = nextLesson(state, { courses: [course] }, true);
    if (next) return next;
  }
  return nextLesson(state, catalog, true);
}

/** Eight distinct course passes unlock the final certificate. Only the server can issue it. */
export function eligible(state, catalog) {
  const ids = (catalog.courses || []).map((c) => c.id);
  return ids.length === 8 && new Set(ids).size === 8 && ids.every((id) => state.receipts[id]);
}

export const exportJSON = (state) => JSON.stringify(parse(state), null, 2);
export const clear = (kv) => {
  try {
    kv.set(KEY, null);
    return true;
  } catch {
    return false;
  }
};
