// Bird AI Studio « Cas d'usage », page side (studio-cases/cases-data.js): the readiness score mirrors
// birds/web/studio/cadrage.score on the shared fixtures (banker's rounding included), the verdict and the figures
// mirror evals.verdict / metrics, the go/no-go, the note's sections, the « Bird a rempli » diff, the browser's
// storage, the SSE reader, FR/EN parity of the strings.
// Run: node --test tests/js/studio-cadrage.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import * as C from "../../birds/web/static/studio-cases/cases-data.js";
import { CASES_STRINGS } from "../../birds/web/static/studio-cases/cases-i18n.js";
import { STUDIO_STRINGS } from "../../birds/web/static/studio-i18n.js";

const read = (p) => JSON.parse(readFileSync(new URL(p, import.meta.url), "utf8"));
const SCORES = read("../data/studio_cases/score_cases.json").cases;
const EVALS = read("../data/studio_cases/eval_cases.json");
const EXAMPLES = read("../../birds/web/studio/cadrage_examples.json").examples;

test("pyRound is Python's round (half to even)", () => {
  for (const [x, want] of [[0.5, 0], [1.5, 2], [2.5, 2], [17.5, 18], [52.5, 52], [52.4, 52], [52.6, 53], [-1.5, -2], [3, 3]]) assert.equal(C.pyRound(x), want, String(x));
});

test("score: the page gives exactly what cadrage.score gives on the shared fixtures", () => {
  assert.ok(SCORES.length >= 10);
  for (const f of SCORES) assert.deepEqual(C.score(f.cadrage), f.score, f.name);
});

test("score: a partial or older copy never throws", () => {
  const s = C.score({ besoin: { probleme: "Trier les appels d'offres" } });
  assert.equal(s.gauges.besoin, 40);
  assert.equal(s.verdict.code, "todo");
  assert.equal(C.score(null).total, C.score({}).total);
});

test("verdict: the rubric and the thumbs as evals.verdict", () => {
  for (const v of EVALS.verdicts) assert.deepEqual(C.verdict(v.case, v.grades, v.rubric, v.thumbs), v.want, v.name);
});

test("metrics: the dashboard's figures as evals.metrics", () => {
  for (const m of EVALS.metrics) assert.deepEqual(C.metrics(m.results), m.want, m.name);
});

test("compare: points gained, latency and Wh deltas", () => {
  assert.deepEqual(C.compare({ pass_rate: 50, latency_p95: 9.5, wh: { mean: 0.3 } }, { pass_rate: 75, latency_p95: 8, wh: { mean: 0.25 } }), { pass_rate: 25, latency_p95: -1.5, wh: -0.05 });
  assert.equal(C.compare({ pass_rate: null }, { pass_rate: 80 }), null);
});

test("go/no-go: decided by the run's figures only", () => {
  const m = { cases: 4, pass_rate: 75, latency_p95: 12, wh: { mean: 0.4 } };
  assert.equal(C.criterionStatus({ mesure: "pass_rate", op: "gte", seuil: 80 }, m), "unmet");
  assert.equal(C.criterionStatus({ mesure: "latence_p95", op: "lte", seuil: 20 }, m), "met");
  assert.equal(C.criterionStatus({ mesure: "wh_par_execution", op: "lte", seuil: 0.5 }, m), "met");
  assert.equal(C.criterionStatus({ mesure: "autre", op: "gte", seuil: 1 }, m), null);
  assert.equal(C.criterionStatus({ mesure: "pass_rate", op: "gte", seuil: 80 }, null), null);
  assert.equal(C.criterionStatus({ mesure: "validation_humaine", op: "eq", seuil: null }, m, { steps: [{ check: { kind: "human" } }] }), "met");
});

test("sections: complete, to refine, missing; Bird's questions keep a section open", () => {
  const ex = EXAMPLES[0].fr.cadrage;
  assert.equal(C.sectionState({}, "besoin"), "missing");
  assert.equal(C.sectionState(ex, "besoin"), "complete");
  assert.equal(C.sectionState(ex, "contraintes"), "partial"); // budget asked by Bird
  assert.equal(C.sectionState(ex, "risques"), "partial"); // AI Act level not confirmed by the person
  const confirmed = structuredClone(ex);
  confirmed.risques.ai_act.confirme_par_vous = true;
  assert.equal(C.sectionState(confirmed, "risques"), "complete");
});

test("diff: the fields Bird changed; the person's edit marks the field as theirs", () => {
  const before = C.complete({});
  const after = C.complete({ besoin: { probleme: "Trier" }, utilisateurs: [{ profil: "Juristes", nombre: 3, frequence: "quotidienne" }] });
  assert.deepEqual(C.changed(before, after), ["besoin.probleme", "utilisateurs"]);
  const c = C.own(C.complete({}), "valeur.kpis.0.cible");
  assert.equal(c.meta.rempli_par["valeur.kpis"], "vous");
  assert.equal(C.own(C.complete({}), "nom").meta.rempli_par.nom, undefined);
});

test("storage: 30 cases at most, a damaged copy starts again, a full browser is said", () => {
  const mem = new Map();
  const storage = { getItem: (k) => mem.get(k) ?? null, setItem: (k, v) => mem.set(k, v) };
  let data = C.readStore(storage);
  assert.deepEqual(data, { cases: [] });
  for (let i = 0; i < C.MAX_CASES; i++) data = C.putCase(data, C.emptyCase(`uc-${String(i).padStart(8, "0")}`)).data;
  assert.equal(C.putCase(data, C.emptyCase("uc-zzzzzzzzzz")).error, "limit_cases");
  assert.equal(C.putCase(data, { ...data.cases[3], name: "again" }).error, null); // an update never counts
  assert.equal(C.writeStore(storage, data), null);
  assert.equal(C.readStore(storage).cases.length, C.MAX_CASES);
  mem.set(C.KEY, "{broken");
  assert.deepEqual(C.readStore(storage), { cases: [] });
  assert.equal(C.writeStore({ setItem: () => { throw new Error("QuotaExceededError"); } }, data), "quota");
  assert.match(C.newId(), C.CASE_ID);
});

test("stage: framed, prototyped, evaluated", () => {
  assert.equal(C.stage(C.emptyCase("uc-aaaaaaaa")), "cadrer");
  assert.equal(C.stage({ agent_id: "agent-1234", runs: [] }), "prototyper");
  assert.equal(C.stage({ agent_id: "agent-1234", runs: [{ metrics: {} }] }), "evaluer");
});

test("evaluation set: new ids never reuse one, runnable as the server says", () => {
  const set = { cases: [{ id: "c1" }, { id: "c3" }] };
  assert.equal(C.newEvalCase(set).id, "c2");
  const c = C.newEvalCase({ cases: [] });
  assert.equal(C.runnable(c), false); // no input yet
  c.input.text = "Analyse ce dossier";
  assert.equal(C.runnable(c), true);
  assert.equal(C.newCriterion(c).id, "k2");
});

test("SSE: complete frames only, the rest kept for the next chunk", () => {
  const got = C.readSSE('data: {"type":"eval_start","n":2}\n\ndata: {"type":"eval_case","id":"c1"}\n\ndata: {"ty');
  assert.deepEqual(got.events.map((e) => e.type), ["eval_start", "eval_case"]);
  assert.equal(got.rest, 'data: {"ty');
});

test("strings: French and English have the same keys, none empty, no emoji", () => {
  const fr = Object.keys(CASES_STRINGS.fr).sort(), en = Object.keys(CASES_STRINGS.en).sort();
  assert.deepEqual(fr, en);
  for (const l of ["fr", "en"]) for (const [k, v] of Object.entries(CASES_STRINGS[l])) {
    assert.ok(v.trim(), `${l} ${k}`);
    assert.doesNotMatch(v, /\p{Extended_Pictographic}/u, `${l} ${k}`);
  }
  for (const k of [...C.SECTIONS.map((s) => `case.sec.${s.key}`), ...C.GAUGES.map((g) => `case.g.${g}`), ...C.PRINCIPES.map((p) => `case.p.${p}`)]) assert.ok(CASES_STRINGS.fr[k], k);
  for (const e of [...C.FREQUENCES, ...C.DATA_TYPES, ...C.SENSIBILITES, ...C.DISPONIBLE, ...C.MODES, ...C.NIVEAUX, ...C.BASES_LEGALES, ...C.MESURES]) assert.ok(CASES_STRINGS.fr[`case.enum.${e}`], e);
  assert.equal(STUDIO_STRINGS.fr["studio.tab.cases"], "Cas d'usage");
  assert.equal(STUDIO_STRINGS.en["studio.tab.cases"], "Use cases");
});

test("strings: every point and alert code of the score has its sentence", () => {
  const codes = new Set();
  for (const f of SCORES) for (const p of [...f.score.points, ...f.score.alerts]) codes.add(p.code);
  for (const code of codes) assert.ok(CASES_STRINGS.fr[`case.pt.${code}`] || CASES_STRINGS.fr[`case.al.${code}`], code);
});
