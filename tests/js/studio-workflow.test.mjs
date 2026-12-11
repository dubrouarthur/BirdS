// Bird AI Studio « Déroulé », page side (studio-workflow-data.js): the mirror of the server's clean_workflow on the
// shared fixtures, the seven templates clean on both sides, keyboard reorder and its announcements, references a
// move or a removal breaks (flagged, never rewired), cleanAgent keeping the field, FR/EN strings.
// Run: node --test tests/js/studio-workflow.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import * as D from "../../birds/web/static/studio-data.js";
import { STUDIO_STRINGS } from "../../birds/web/static/studio-i18n.js";
import * as W from "../../birds/web/static/studio-workflow-data.js";

const read = (p) => JSON.parse(readFileSync(new URL(p, import.meta.url), "utf8"));
const CASES = read("../data/studio_workflows/cases.json");
const TEMPLATES = read("../../birds/web/studio/workflow_templates.json").templates;

test("shared fixtures: the page flags exactly what the server flags (same codes)", () => {
  for (const c of CASES.cases) {
    const codes = W.checkWorkflow(c.workflow, CASES.tools).problems.map((p) => p.code);
    assert.equal(codes.length === 0, c.ok, `${c.name}: ${codes}`);
    for (const code of c.codes || []) assert.ok(codes.includes(code), `${c.name}: ${code} not in ${codes}`);
  }
});

test("the seven complex templates are clean in French and English, with their output tools forced", () => {
  assert.equal(TEMPLATES.length, 7);
  for (const tpl of TEMPLATES)
    for (const lang of ["fr", "en"]) {
      const got = W.checkWorkflow(tpl[lang].workflow, tpl.tools);
      assert.deepEqual(got.problems, [], `${tpl.key} ${lang}`);
      const s = W.summary(tpl[lang].workflow);
      assert.ok(s.steps >= 2 && s.steps <= W.MAX_STEPS && s.deliverable.length >= 1, tpl.key);
    }
});

test("a step that writes outside Bird (an MCP tool) gets a human check it cannot drop", () => {
  const flow = { steps: [{ id: "s1", title: "Envoyer", instruction: "x", tools: ["mcp:srv_abcdef:send"], output: { kind: "text" } }] };
  const got = W.checkWorkflow(flow, [], ["mcp:srv_abcdef:send"]);
  assert.deepEqual(got.problems, []);
  assert.deepEqual(got.forced_checks, ["s1"]);
});

test("output kinds bring their tool; three human checks warn, never refuse", () => {
  const steps = ["s1", "s2", "s3"].map((id) => ({ id, title: id, instruction: "x", output: { kind: "document" }, check: { kind: "human", ask: "?" } }));
  const got = W.checkWorkflow({ steps }, []);
  assert.deepEqual(got.problems, []);
  assert.deepEqual(got.forced_tools, ["make_document"]);
  assert.deepEqual(got.warnings, [{ path: "steps", code: "many_checks", n: 3 }]);
});

const flow3 = () => ({
  inputs: [{ id: "doc", kind: "file", label: "Doc" }],
  steps: [
    { id: "s1", title: "Lire", instruction: "a", uses: ["input:doc"], output: { kind: "table", columns: [{ key: "a", label: "A" }, { key: "b", label: "B" }] } },
    { id: "s2", title: "Vérifier", instruction: "b", uses: ["step:s1"], output: { kind: "text" } },
    { id: "s3", title: "Rédiger", instruction: "c", uses: ["step:s2"], output: { kind: "document" } },
  ],
  deliverable: ["s3"],
});

test("moving a step keeps the ids: a reference that now points forward is flagged, then fixed by moving back", () => {
  const f = flow3();
  const moved = W.moveStep(f, 0, 2);
  assert.deepEqual(moved.steps.map((s) => s.id), ["s2", "s3", "s1"]);
  const probs = W.checkWorkflow(moved, ["read_file"]).problems;
  assert.ok(probs.some((p) => p.code === "ref_forward" && p.path === "steps[0].uses[0]"));
  assert.deepEqual(W.checkWorkflow(W.moveStep(moved, 2, 0), ["read_file"]).problems, []);
  assert.equal(W.moveStep(f, 1, 1), f); // nothing to do: the same object
});

test("removing a step drops it from the deliverable; its readers are flagged (bad_ref), never rewired", () => {
  const f = flow3();
  assert.deepEqual(W.referrers(f, "s1"), ["s2"]);
  const g = W.removeStep(f, 2);
  assert.deepEqual(g.deliverable, []);
  const h = W.removeStep(f, 0);
  assert.ok(W.checkWorkflow(h, []).problems.some((p) => p.code === "bad_ref" && p.path === "steps[0].uses[0]"));
  const dup = W.duplicateStep(f, 1);
  assert.deepEqual(dup.steps.map((s) => s.id), ["s1", "s2", "s4", "s3"]); // the first free id
  assert.equal(W.addStep(f).steps.at(-1).uses[0], "step:s3"); // a new step reads the one before
});

test("keyboard reorder: Space grabs, arrows move, Space drops, Escape puts it back", () => {
  let st = { grabbed: null, origin: null };
  let r = W.reorderKey(st, "ArrowDown", 1, 4);
  assert.equal(r.op, null); // arrows do nothing until grabbed
  r = W.reorderKey(st, " ", 1, 4);
  assert.equal(r.op, "grab");
  st = r.st;
  r = W.reorderKey(st, "ArrowDown", 1, 4);
  assert.deepEqual([r.op, r.from, r.to], ["move", 1, 2]);
  st = r.st;
  r = W.reorderKey(st, "ArrowDown", 2, 4);
  st = r.st;
  r = W.reorderKey(st, "ArrowDown", 3, 4);
  assert.equal(r.op, null); // at the end: stays
  r = W.reorderKey(st, "Escape", 3, 4);
  assert.deepEqual([r.op, r.from, r.to], ["cancel", 3, 1]);
  assert.equal(r.st.grabbed, null);
  st = W.reorderKey({ grabbed: null, origin: null }, " ", 0, 3).st;
  st = W.reorderKey(st, "ArrowDown", 0, 3).st;
  r = W.reorderKey(st, " ", 1, 3);
  assert.deepEqual([r.op, r.from, r.to], ["drop", 0, 1]);
});

test("announcements and errors: every code the checks give has a sentence, FR and EN", () => {
  for (const lang of ["fr", "en"]) {
    const s = STUDIO_STRINGS[lang];
    for (const k of ["studio.wf.move.grab", "studio.wf.move.to", "studio.wf.move.drop", "studio.wf.move.cancel"]) assert.ok(s[k]?.includes("{"), `${lang} ${k}`);
    for (const code of ["required", "too_long", "template", "too_many", "too_few", "ref_forward", "bad_ref", "tool_not_in_agent", "bad_tool", "goto_backward", "chart_source", "bad_each", "bad_key", "bad_enum", "duplicate", "unknown_field", "bad_any"])
      assert.ok(s[`studio.wf.err.${code}`], `${lang} ${code}`);
    for (const k of W.OUTPUT_KINDS) assert.ok(s[`studio.wf.kind.${k}`], `${lang} kind ${k}`);
    for (const st of ["pending", "running", "done", "skipped", "waiting", "failed", "not_run"]) assert.ok(s[`studio.wf.st.${st}`], `${lang} ${st}`);
  }
});

test("conditions in words, as the server says them", () => {
  assert.equal(W.whenWords({ ref: "step:s2.go", op: "eq", value: true }, "fr"), "go = oui");
  assert.equal(W.whenWords({ ref: "step:s2.go", op: "eq", value: true }, "en"), "go = yes");
  assert.equal(W.whenWords({ ref: "step:s1.rows", op: "empty" }, "fr"), "rows est vide");
  assert.equal(W.whenWords({ ref: "step:s1.rows", op: "any", value: { field: "risque", op: "eq", value: "élevé" } }, "fr"), "au moins un risque = élevé");
});

test("cleanAgent keeps the workflow and says v 2; an agent without one stays without (null)", () => {
  const f = flow3();
  const a = D.cleanAgent({ id: "agent_abcdef12", name: "A", tools: ["read_file"], workflow: f });
  assert.equal(a.v, 2);
  assert.deepEqual(a.workflow, f);
  assert.notEqual(a.workflow, f); // a copy
  assert.equal(D.cleanAgent({ id: "agent_abcdef12", name: "A" }).workflow, null);
  assert.ok(D.changedFields({ ...a, workflow: W.moveStep(f, 0, 1) }, a).includes("workflow"));
  assert.deepEqual(D.changedFields(a, D.cleanAgent(a)), []);
  // the chat payload carries it (the server cleans it again, strictly)
  assert.deepEqual(D.chatPayload(D.emptyLibrary(), a).agent.workflow, f);
});
