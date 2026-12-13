// Bird Academy progress (static/academy/js/progress.js): kept on this device only, a corrupted value reads as empty,
// never trusted, bounded in size, exported and erased in one step; the next lesson and the certificate's eligibility.
import assert from "node:assert/strict";
import { test } from "node:test";

import * as P from "../../birds/web/static/academy/js/progress.js";

const TOKEN = `${"a".repeat(20)}.${"b".repeat(22)}`;
const tok = (payload) => `${Buffer.from(JSON.stringify(payload)).toString("base64url")}.${"c".repeat(22)}`;
const memory = () => {
  const m = new Map();
  return { m, get: (k) => (m.has(k) ? m.get(k) : null), set: (k, v) => (v === null ? m.delete(k) : m.set(k, v)) };
};

test("a corrupted or foreign value reads as an empty state", () => {
  for (const raw of [null, "", "{", "[]", "42", '{"v":2}', JSON.stringify({ v: 1, seen: "x", receipts: [] })])
    assert.deepEqual(P.parse(raw), P.empty(), String(raw));
  const dirty = P.parse({
    v: 1,
    seen: { "decouvrir.une-idee": 5, "BAD KEY": 3, "a.b": -1, "x.<y>": 9 },
    check: { "decouvrir.une-idee": [1, 0, "yes", null], "decouvrir.histoire": new Array(20).fill(1) },
    receipts: { decouvrir: TOKEN, "../x": TOKEN, langage: "not a token" },
    exam: "<img>",
    pledges: ["verifier", "verifier", "sobriete", "humain", "inclusion", 3, "<b>"],
    extra: { anything: true },
  });
  assert.deepEqual(dirty.seen, { "decouvrir.une-idee": 5 });
  assert.deepEqual(dirty.check, { "decouvrir.une-idee": [1, 0, 1, 0] });
  assert.deepEqual(dirty.receipts, { decouvrir: TOKEN });
  assert(!("exam" in dirty));
  assert.deepEqual(dirty.pledges, ["verifier", "sobriete", "humain"]);
  assert.ok(!("extra" in dirty));
});

test("save, read, export and erase", () => {
  const kv = memory();
  const st = P.read(kv);
  P.markSeen(st, "decouvrir", "une-idee", 1000);
  P.recordCheck(st, "decouvrir", "une-idee", [1, 1, 0, 1]);
  P.setReceipt(st, "decouvrir", TOKEN);
  P.setPledges(st, ["humain", "sobriete", "verifier", "sources"]);
  assert.ok(P.save(kv, st));
  const back = P.read(kv);
  assert.deepEqual(back, P.parse(st));
  assert.deepEqual(back.pledges, ["humain", "sobriete", "verifier"]);
  assert.deepEqual(JSON.parse(P.exportJSON(back)), back);
  P.clear(kv);
  assert.deepEqual(P.read(kv), P.empty());
  const full = { get: () => null, set: () => { throw new Error("QuotaExceededError"); } };
  assert.equal(P.save(full, st), false); // private browsing: progress stays for the visit
  assert.deepEqual(P.read({ get: () => { throw new Error("denied"); } }), P.empty());
});

test("bounded: the oldest « seen » marks go first", () => {
  const st = P.empty();
  for (let i = 0; i < 4000; i++) st.seen[`course-${i % 50}.lesson-${i}`] = 1000 + i;
  const text = P.serialize(st);
  assert.ok(text.length <= P.MAX_BYTES);
  const kept = JSON.parse(text).seen;
  assert.ok(!("course-0.lesson-0" in kept) && "course-49.lesson-3999" in kept);
});

test("course status, next lesson and eligibility", () => {
  const catalog = { courses: [
    { id: "decouvrir", lessons: [{ id: "une-idee" }, { id: "histoire" }] },
    { id: "langage", lessons: [{ id: "jetons" }] },
  ] };
  const st = P.empty();
  assert.deepEqual(P.nextLesson(st, catalog), { course: "decouvrir", lesson: "une-idee" });
  P.markSeen(st, "decouvrir", "une-idee");
  P.markSeen(st, "decouvrir", "histoire");
  assert.deepEqual(P.nextLesson(st, catalog), { course: "langage", lesson: "jetons" });
  P.recordCheck(st, "decouvrir", "histoire", [1, 1, 1]);
  P.setReceipt(st, "decouvrir", tok({ k: "course", c: "decouvrir", s: 8, n: 10 }));
  const s = P.courseStatus(st, "decouvrir", ["une-idee", "histoire"]);
  assert.deepEqual(s, { seen: 2, done: 1, total: 2, passed: true, score: [8, 10] });
  assert.equal(P.eligible(st, catalog), false);
  P.setReceipt(st, "langage", TOKEN);
  assert.equal(P.eligible(st, catalog), false); // two courses alone cannot earn the full certificate
  const courses = Array.from({ length: 8 }, (_, i) => ({ id: "course-" + i }));
  for (const c of courses.slice(0, 7)) P.setReceipt(st, c.id, TOKEN);
  assert.equal(P.eligible(st, { courses }), false);
  P.setReceipt(st, courses[7].id, TOKEN);
  assert.equal(P.eligible(st, { courses }), true);
  assert.equal(P.eligible(st, { courses: Array(8).fill(courses[0]) }), false);
  assert.equal(P.eligible(st, { courses: [] }), false);
  assert.equal(P.peek("%%%"), null);
});

test("resume reopens the most recent unfinished lesson, then stays on that course", () => {
  const catalog = { courses: [
    { id: "decouvrir", lessons: [{ id: "une-idee" }, { id: "histoire" }] },
    { id: "langage", lessons: [{ id: "jetons" }, { id: "taille" }] },
    { id: "travail" },
  ] };
  const st = P.empty();
  assert.deepEqual(P.resumeLesson(st, catalog), { course: "decouvrir", lesson: "une-idee" });
  P.markSeen(st, "langage", "jetons", 100);
  P.markSeen(st, "decouvrir", "une-idee", 110);
  assert.deepEqual(P.resumeLesson(st, catalog), { course: "decouvrir", lesson: "une-idee" });
  P.markSeen(st, "langage", "jetons", 120);
  assert.deepEqual(P.resumeLesson(P.parse(P.serialize(st)), catalog), { course: "langage", lesson: "jetons" });
  P.recordCheck(st, "langage", "jetons", [1, 1, 0]);
  assert.deepEqual(P.resumeLesson(st, catalog), { course: "langage", lesson: "taille" });
  P.markSeen(st, "langage", "taille", 130);
  P.recordCheck(st, "langage", "taille", [1, 1, 1]);
  assert.equal(P.resumeLesson(st, { courses: [catalog.courses[1]] }), null);
  assert.deepEqual(P.resumeLesson(st, catalog), { course: "decouvrir", lesson: "histoire" });
});

test("finishing the last lesson does not hide an earlier unfinished check", () => {
  const course = { id: "decouvrir", lessons: [{ id: "une-idee" }, { id: "histoire" }] };
  const catalog = { courses: [course, { id: "usage", lessons: [{ id: "sources" }] }] };
  const st = P.empty();
  P.markSeen(st, course.id, "une-idee", 10);
  P.markSeen(st, course.id, "histoire", 20);
  P.recordCheck(st, course.id, "histoire", [1, 0, 1]);
  const skipped = { course: course.id, lesson: "une-idee" };
  assert.deepEqual(P.resumeLesson(st, { courses: [course] }), skipped);
  assert.deepEqual(P.resumeLesson(st, catalog), skipped);
  P.markSeen(st, "usage", "sources", 30);
  st.done = ["usage.sources"];
  assert.deepEqual(P.resumeLesson(st, catalog), skipped);
  st.done.push("decouvrir.une-idee");
  assert.equal(P.resumeLesson(st, catalog), null);
});

test("personal certificate links are local and older named certificates remain accessible", () => {
  const local = P.parse({ v: 1, exam: TOKEN, cert: TOKEN, certificates: { usage: TOKEN, ignored: "bad" } });
  assert.equal(local.cert, TOKEN);
  assert.deepEqual(P.parse(P.serialize(local)).certificates, { usage: TOKEN });
  assert.deepEqual(P.shared(local), { v: 1, seen: {}, done: [], receipts: {} });
});
