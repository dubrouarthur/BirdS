// Bird Academy progress (docs/ACADEMY.md § 7): pure, no DOM. Kept in localStorage under « bird.academy.v1 » on this
// device only; a corrupted value reads as an empty state; bounded to 64 KiB; exported as JSON or erased in one tap.

export const KEY = "bird.academy.v1";
export const MAX_BYTES = 64 * 1024;
const LESSON = /^[a-z0-9-]{2,24}\.[a-z0-9-]{2,24}$/;
const COURSE = /^[a-z0-9-]{2,24}$/;
const TOKEN = /^[A-Za-z0-9_-]{8,4000}\.[A-Za-z0-9_-]{8,64}$/;
const PLEDGE = /^[a-z-]{2,24}$/;

export const empty = () => ({ v: 1, seen: {}, check: {}, receipts: {}, exam: "", cert: "", pledges: [] });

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
  for (const [k, r] of Object.entries(data.check || {}))
    if (LESSON.test(k) && Array.isArray(r) && r.length <= 8) out.check[k] = r.map((x) => (x ? 1 : 0));
  for (const [k, t] of Object.entries(data.receipts || {}))
    if (COURSE.test(k) && typeof t === "string" && TOKEN.test(t)) out.receipts[k] = t;
  if (typeof data.exam === "string" && TOKEN.test(data.exam)) out.exam = data.exam;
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
  const done = lessonIds.filter((l) => (state.check[lessonKey(course, l)] || []).length > 0).length;
  const receipt = state.receipts[course];
  const p = receipt ? peek(receipt) : null;
  return { seen, done, total: lessonIds.length, passed: !!p, score: p ? [p.s, p.n] : null };
}

/** The first lesson not yet opened, in catalogue order (null when every written lesson was opened). */
export function nextLesson(state, catalog) {
  for (const c of catalog.courses || [])
    for (const l of c.lessons || []) if (!state.seen[lessonKey(c.id, l.id)]) return { course: c.id, lesson: l.id };
  return null;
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
    if (!state.check[key]?.length) return { course: course.id, lesson: lesson.id };
    const next = nextLesson(state, { courses: [course] });
    if (next) return next;
  }
  return nextLesson(state, catalog);
}

/** Every course quiz of the plan passed and the exam passed: the certificate can be asked for. */
export function eligible(state, catalog) {
  const ids = (catalog.courses || []).map((c) => c.id);
  return ids.length > 0 && ids.every((id) => state.receipts[id]) && !!state.exam;
}

export const exportJSON = (state) => JSON.stringify(parse(state), null, 2);
export const clear = (kv) => {
  try {
    kv.set(KEY, null);
  } catch {
    /* nothing stored */
  }
};
