// Bird Academy widgets (static/academy/widgets/*.js): the pure logic behind each exercise — sorting cards, ordering
// steps, spotting claims, the timeline keys, pledges, the toy machine learning, energy and work calculators. Every
// figure comes from footprint-data.js (sourced), never invented here.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { EQUIVALENTS, FLOPS, GRIDS } from "../../birds/web/static/footprint-data.js";
import * as choice from "../../birds/web/static/academy/widgets/choice.js";
import * as dilemma from "../../birds/web/static/academy/widgets/dilemma.js";
import * as energy from "../../birds/web/static/academy/widgets/energy.js";
import { shuffled, strings } from "../../birds/web/static/academy/widgets/kit.js";
import * as ml from "../../birds/web/static/academy/widgets/ml.js";
import * as order from "../../birds/web/static/academy/widgets/order.js";
import * as practice from "../../birds/web/static/academy/widgets/practice.js";
import * as reveal from "../../birds/web/static/academy/widgets/reveal.js";
import * as spot from "../../birds/web/static/academy/widgets/spot.js";
import * as work from "../../birds/web/static/academy/widgets/work.js";

test("choice: score and columns", () => {
  const items = [{ id: "a", answer: "ai" }, { id: "b", answer: "no" }, { id: "c", answer: "ai" }];
  assert.deepEqual(choice.score({ a: "ai", b: "ai" }, items), { right: 1, total: 3, done: false });
  assert.deepEqual(choice.score({ a: "ai", b: "no", c: "ai" }, items), { right: 3, total: 3, done: true });
  assert.deepEqual(choice.columnsFor("flip-true-false", {}, "en").map((c) => c.label), ["True", "False"]);
  assert.deepEqual(choice.columnsFor("risk-sorter", {}, "fr").map((c) => c.id), ["banned", "high", "transparency", "minimal"]);
  const own = choice.columnsFor("sort-cards", { columns: [{ id: "ai", label: { fr: "IA", en: "AI" } }] }, "en");
  assert.deepEqual(own, [{ id: "ai", label: "AI" }]);
});

test("order: check, broken rule and moves within bounds", () => {
  const steps = [{ id: "draft" }, { id: "check" }, { id: "send" }];
  assert.deepEqual(order.check(["draft", "check", "send"], steps), { ok: true, positions: [true, true, true], right: 3 });
  assert.equal(order.check(["check", "draft", "send"], steps).right, 1);
  assert.equal(order.breaks(["draft", "send", "check"], { before: "check", after: "send" }), true);
  assert.equal(order.breaks(["draft", "check", "send"], { before: "check", after: "send" }), false);
  assert.deepEqual(order.move(["a", "b", "c"], 0, -1), ["a", "b", "c"]);
  assert.deepEqual(order.move(["a", "b", "c"], 0, 1), ["b", "a", "c"]);
  assert.deepEqual(order.move(["a", "b", "c"], 2, 1), ["a", "b", "c"]);
  const sh = shuffled(["a", "b", "c", "d", "e"], 11);
  assert.deepEqual([...sh].sort(), ["a", "b", "c", "d", "e"]);
  assert.deepEqual(shuffled(["a", "b", "c", "d", "e"], 11), sh); // deterministic for a seed
});

test("spot: found, missed and marked by mistake", () => {
  const segs = [{ flag: true }, {}, { flag: true }, {}];
  assert.deepEqual(spot.score(new Set([0, 2]), segs), { found: 2, total: 2, wrong: 0, missed: 0, perfect: true });
  assert.deepEqual(spot.score(new Set([0, 1]), segs), { found: 1, total: 2, wrong: 1, missed: 1, perfect: false });
});

test("reveal: the timeline's keys stay within bounds", () => {
  assert.equal(reveal.stepIndex(0, "ArrowLeft", 5), 0);
  assert.equal(reveal.stepIndex(0, "ArrowRight", 5), 1);
  assert.equal(reveal.stepIndex(4, "ArrowDown", 5), 4);
  assert.equal(reveal.stepIndex(2, "Home", 5), 0);
  assert.equal(reveal.stepIndex(2, "End", 5), 4);
  assert.equal(reveal.stepIndex(2, "a", 5), 2);
});

test("dilemma and pledges", () => {
  assert.deepEqual(dilemma.score(["humain", "sobriete"], ["humain", "transparence"]), { found: 1, total: 2, extra: 1 });
  assert.equal(dilemma.valid(["verifier", "sources", "humain"]), true);
  assert.equal(dilemma.valid(["verifier", "verifier", "humain"]), false);
  assert.equal(dilemma.valid(["verifier", "humain"]), false);
  assert.equal(dilemma.valid(["verifier", "humain", "inconnu"]), false);
  for (const p of dilemma.PLEDGES) {
    assert.notEqual(dilemma.pledgeLabel(p, "fr"), `p_${p.replaceAll("-", "_")}`, p);
    assert.notEqual(dilemma.pledgeLabel(p, "en"), dilemma.pledgeLabel(p, "fr"), p);
  }
});

test("ml: nearest centre, a tiny network, softmax and sampling", () => {
  const pts = [[1, 1, "a"], [3, 3, "a"], [8, 8, "b"], [10, 10, "b"]];
  assert.deepEqual(ml.centroids(pts), { a: [2, 2], b: [9, 9] });
  assert.equal(ml.classify([4, 4], ml.centroids(pts)), "a");
  assert.equal(ml.classify([7, 6], ml.centroids(pts)), "b");
  assert.equal(ml.classify([9, 20], { a: [0, 0], b: [10, 100] }, 10, 100), "b"); // axes scaled before measuring
  assert.equal(ml.classify([9, 20], { a: [0, 0], b: [10, 100] }), "a"); // unscaled, the long axis would win // axes scaled before measuring
  assert.equal(ml.sigmoid(0), 0.5);
  const zero = ml.forward([0.8, 0.3], { w1: [[0, 0], [0, 0]], b1: [0, 0], w2: [0, 0], b2: 0 });
  assert.equal(zero.out, 0.5);
  const learned = ml.forward([0.9, 0.9], { w1: [[4, 1], [1, 5]], b1: [-2, -2], w2: [3, 5], b2: -3 });
  assert.ok(learned.out > 0.8 && learned.hidden.length === 2);
  const p = ml.softmax([2, 1, 0], 1);
  assert.ok(Math.abs(p.reduce((a, b) => a + b, 0) - 1) < 1e-12 && p[0] > p[1] && p[1] > p[2]);
  assert.ok(ml.softmax([2, 1, 0], 0.05)[0] > 0.999); // cold: the top word
  assert.ok(ml.softmax([2, 1, 0], 10)[0] < 0.4); // hot: flatter
  assert.equal(ml.sample([0.2, 0.5, 0.3], 0.1), 0);
  assert.equal(ml.sample([0.2, 0.5, 0.3], 0.69), 1);
  assert.equal(ml.sample([0.2, 0.5, 0.3], 0.999999), 2);
});

test("ml: tokens, context window, size, bias and calibration", () => {
  const toks = ml.tokenize("Les ordinateurs apprennent rapidement.", "fr");
  assert.equal(toks.join(""), "Les ordinateurs apprennent rapidement.");
  assert.ok(toks.length > 4);
  assert.deepEqual(ml.tokenize("", "fr"), []);
  assert.ok(ml.tokenize("x".repeat(50000)).join("").length <= 10000); // bounded
  const msgs = [{ id: 1, size: 40 }, { id: 2, size: 30 }, { id: 3, size: 50 }];
  const f = ml.fit(msgs, 90);
  assert.deepEqual(f.kept.map((m) => m.id), [2, 3]);
  assert.deepEqual(f.dropped.map((m) => m.id), [1]);
  assert.equal(ml.flopsPerToken(4e9), FLOPS.per_param * 4e9);
  const model = ml.train([{ group: "a", hired: true }, { group: "a", hired: true }, { group: "b", hired: false }, { group: "b", hired: true }]);
  assert.deepEqual(model, { a: 1, b: 0.5 });
  assert.equal(ml.predict(model, "c"), 0.5);
  assert.equal(ml.brier([{ confidence: 1, correct: true }, { confidence: 0, correct: false }]), 0);
  assert.equal(ml.brier([{ confidence: 1, correct: false }]), 1);
  assert.equal(ml.brier([]), 0);
});

test("energy: sourced figures only, readable units", () => {
  assert.equal(energy.scale(5, 10), 0.5);
  assert.equal(energy.scale(50, 10), 1);
  assert.equal(energy.scale(5, 0), 0);
  assert.equal(energy.total(0.3, 10, 2, 3), 18);
  assert.equal(energy.total(-1, 10), 0);
  const y = energy.yearly(0.3, 10, "fr");
  assert.equal(y.wh, 0.3 * 10 * 365);
  assert.ok(Math.abs(y.g - (y.wh / 1000) * GRIDS.fr.g_per_kwh) < 1e-9);
  assert.ok(energy.co2For(1000, "world") > energy.co2For(1000, "fr"));
  assert.equal(energy.ratio(400e9, 4e9), 100);
  assert.equal(energy.ratio(1, 0), Infinity);
  const plain = (x) => x.replace(/\s/g, " "); // a non-breaking space keeps the unit with its number
  assert.equal(plain(energy.fmtEnergy(1500, "en")), "1.5 kWh");
  assert.equal(plain(energy.fmtEnergy(2_500_000, "fr")), "2,5 MWh");
  assert.equal(plain(energy.fmtEnergy(0.24, "fr")), "0,24 Wh");
  assert.ok(Object.values(GRIDS).every((g) => g.source && /^https:/.test(g.url)));
  assert.ok(EQUIVALENTS.length >= 3);
});

test("work: quote subtotal is independent of the changing quantities, booking correction covers equality", () => {
  assert.deepEqual(Object.keys(practice.STR.fr).sort(), Object.keys(practice.STR.en).sort());
  const initial = practice.recalculate(4, false);
  assert.deepEqual(initial.rows.map(row => row.cost), [36, 40, 24]);
  assert.equal(initial.total, 100);
  assert.equal(practice.recalculate(4, true).total, 200);
  const updated = practice.recalculate(5, false);
  assert.deepEqual(updated.rows.map(row => row.cost), [36, 40, 30]);
  assert.equal(updated.total, 106);
  assert.equal(practice.recalculate(5, true).total, 206);
  assert.deepEqual(practice.bookingResults(9), { before: "confirm", after: "confirm" });
  assert.deepEqual(practice.bookingResults(10), { before: "confirm", after: "wait" });
  assert.deepEqual(practice.bookingResults(11), { before: "wait", after: "wait" });
});

test("work: each prompt variant keeps a request and the example follows the selected details", () => {
  for (const lang of ["fr", "en"]) {
    const t = strings(work.STR, lang);
    const unique = new Set();
    for (let mask = 0; mask < 32; mask++) {
      const active = Object.fromEntries(work.PARTS.map((part, i) => [part, Boolean(mask & (1 << i))]));
      const request = work.build(active, t);
      const { subject, body } = work.mail(active, t);
      unique.add(body + subject);
      assert.ok(request.includes(t(active.task ? "p_task" : "vague")));
      for (const part of work.PARTS) assert.equal(request.includes(t("p_" + part)), active[part]);
      assert.equal(body.includes(t("named")), active.context);
      assert.equal(body.includes(t("sorry")), active.task);
      assert.equal(body.includes(t("offer")), active.example);
      assert.equal(body.includes(t("warm")), active.constraint);
      assert.equal(Boolean(subject), active.format);
      assert.equal(body.split("\n\n").length, active.format ? 3 : 1);
    }
    assert.equal(unique.size, 32);
  }
});

test("work: all eight invitation paths preserve previous drafts and contain only chosen details", () => {
  const usage = JSON.parse(readFileSync(new URL("../../birds/web/static/academy/courses/usage.json", import.meta.url)));
  const { doc } = usage.lessons.find((l) => l.id === "iterer").sections
    .flatMap((s) => s.blocks).find((b) => b.key === "versions").props;
  for (const a of [0, 1]) for (const b of [0, 1]) for (const c of [0, 1]) {
    const initial = { versions: [doc.start], shown: 0 };
    const v2 = work.step(initial, a, doc);
    const v3 = work.step(v2, b, doc);
    const v4 = work.step(v3, c, doc);
    assert.equal(v4.shown, 3);
    assert.deepEqual(v4.versions.slice(0, 3), v3.versions);
    assert.deepEqual(v3.versions.slice(0, 2), v2.versions);
    assert.deepEqual(v2.versions.slice(0, 1), initial.versions);
    assert.equal(work.step(v4, 0, doc), v4);
    for (const lang of ["fr", "en"]) {
      const full = v3.versions[2][lang];
      assert.ok(full.startsWith(v2.versions[1][lang]));
      assert.ok(full.endsWith(doc.steps[1][b].append[lang]));
      assert.ok(!full.includes("…"));
      const compact = v4.versions[3][lang];
      assert.equal(compact.includes("•"), c === 1);
      for (const [turn, selected] of [a, b].entries()) {
        assert.ok(compact.includes(doc.steps[turn][selected].brief[lang]));
        assert.ok(!compact.includes(doc.steps[turn][1 - selected].brief[lang]));
      }
    }
  }
});

test("work: prompt builder, versions, framing and time saved", () => {
  const t = strings(work.STR, "fr");
  assert.equal(work.build({}, t), t("vague"));
  assert.ok(work.build({ context: true, task: true }, t).includes(t("p_task")));
  assert.equal(work.variantKey({ context: true, constraint: true }), "c1t0f0e0k1");
  const doc = { start: "v1", steps: [[{ text: "v2a" }, { text: "v2b" }], [{ text: "v3" }]] };
  let st = { versions: ["v1"], shown: 0 };
  st = work.step(st, 1, doc);
  assert.deepEqual(st, { versions: ["v1", "v2b"], shown: 1 });
  st = work.step(st, 0, doc);
  assert.deepEqual(st.versions, ["v1", "v2b", "v3"]);
  assert.equal(work.step(st, 0, doc), st); // no step left: unchanged, never lost
  assert.deepEqual(work.advise({ value: 5, data: 5, risk: 1, energy: 1, measure: 5 }), ["r_go"]);
  assert.deepEqual(work.advise({ value: 1, data: 5, risk: 5, energy: 1, measure: 5 }), ["r_value", "r_risk"]);
  const g = work.gain({ before: 30, after: 10, perWeek: 3, answers: 4, wh: 0.3 });
  assert.equal(g.minutesWeek, 60);
  assert.equal(g.hoursYear, 52);
  assert.ok(Math.abs(g.whYear - 4 * 0.3 * 3 * 52) < 1e-9);
  assert.equal(work.gain({ before: 5, after: 20, perWeek: 2 }).minutesWeek, -30); // AI can cost time: shown honestly
});

test("work: a blank or invalid duration cannot silently become zero", () => {
  for (const after of [null, undefined, NaN, -2, Infinity, ""]) {
    assert.equal(work.gain({ before: 30, after, perWeek: 3 }), null);
  }
  assert.equal(work.gain({ before: 30, after: 0, perWeek: 3 }).minutesWeek, 90);
});
