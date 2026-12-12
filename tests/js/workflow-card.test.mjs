// The « Déroulé » card (workflow-card.js): step states from the events only, outputs from the validated event
// values, the resume body (token, decision, the big outputs sent back), exports, honest chart axes, edits.
// Run: node --test tests/js/workflow-card.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import * as C from "../../birds/web/static/workflow-card.js";

const start = { type: "workflow", run: "wf-1", steps: [
  { id: "s1", title: "Matrice", kind: "table", check: "human", status: "pending" },
  { id: "s2", title: "Décision", kind: "json", check: "none", status: "pending" },
  { id: "s3", title: "Mémoire", kind: "document", check: "none", status: "pending" },
], deliverable: ["s3"] };

test("step states follow the events; unknown events and other runs change nothing", () => {
  let c = C.reduce(null, start);
  assert.deepEqual(c.steps.map((s) => s.status), ["pending", "pending", "pending"]);
  c = C.reduce(c, { type: "workflow_step", run: "wf-1", id: "s1", status: "running", item: { i: 1, n: 2 } });
  assert.deepEqual(c.steps[0].item, { i: 1, n: 2 });
  c = C.reduce(c, { type: "workflow_step", run: "wf-1", id: "s1", status: "waiting", ms: 1200, wh: 0.03, output: { kind: "table", value: { rows: [{ a: 1, b: "x" }] } } });
  assert.equal(c.steps[0].status, "waiting");
  assert.equal(c.steps[0].item, null);
  assert.deepEqual(c.outputs.s1, { rows: [{ a: 1, b: "x" }] });
  assert.equal(C.reduce(c, { type: "delta", content: "x" }), c);
  const other = C.reduce(c, { type: "workflow_step", run: "wf-9", id: "s1", status: "failed" });
  assert.equal(other.steps[0].status, "waiting");
  c = C.reduce(c, { type: "workflow_step", run: "wf-1", id: "s2", status: "skipped", reason: "go = non" });
  assert.deepEqual(C.progress(c), { done: 1, n: 3 });
  assert.equal(c.steps[1].reason, "go = non");
});

test("the pause, then the resume body: token, decision, corrected value, only the big outputs sent back", () => {
  let c = C.reduce(null, start);
  const big = { rows: Array.from({ length: 60 }, (_, i) => ({ a: i, b: "x".repeat(80) })) };
  c = C.reduce(c, { type: "workflow_step", run: "wf-1", id: "s1", status: "waiting", output: { kind: "table", value: big } });
  c = C.reduce(c, { type: "workflow_pause", run: "wf-1", id: "s1", ask: "Vérifiez", token: "tok", expires: 1700000000, output: { kind: "table", value: big } });
  assert.equal(c.pause.token, "tok");
  const ok = C.resumeBody(c, "ok");
  assert.deepEqual(Object.keys(ok).sort(), ["decision", "outputs", "resume"]);
  assert.deepEqual(ok.outputs.s1, big);
  const small = C.reduce(C.reduce(C.reduce(null, start), { type: "workflow_step", run: "wf-1", id: "s1", status: "waiting", output: { kind: "table", value: { rows: [{ a: 1, b: "x" }] } } }),
    { type: "workflow_pause", run: "wf-1", id: "s1", ask: "?", token: "t2", expires: 1 });
  assert.deepEqual(C.resumeBody(small, "stop"), { resume: "t2", decision: "stop" });
  const edited = C.editedOf("table", { rows: [{ a: 1, b: "x" }] }, { edits: { "0:a": { row: 0, key: "a", text: "2,5" }, "0:b": { row: 0, key: "b", text: "y" } } });
  assert.deepEqual(edited, { rows: [{ a: 2.5, b: "y" }] }); // a number stays a number
  assert.deepEqual(C.resumeBody(small, "edit", edited).edited, edited);
  c = C.reduce(c, { type: "workflow_done", run: "wf-1", end: "stopped", deliverable: [], ms: 10, wh: 0 });
  assert.equal(c.pause, null);
  assert.equal(c.done.end, "stopped");
});

test("a resumed run keeps the outputs it had; a new run starts clean", () => {
  let c = C.reduce(null, start);
  c = C.reduce(c, { type: "workflow_step", run: "wf-1", id: "s1", status: "done", output: { kind: "table", value: { rows: [{ a: 1 }] } } });
  const resumed = C.reduce(c, { ...start, steps: start.steps.map((s, i) => ({ ...s, status: i === 0 ? "done" : "pending" })) });
  assert.deepEqual(resumed.outputs.s1, { rows: [{ a: 1 }] });
  const fresh = C.reduce(c, { ...start, run: "wf-2" });
  assert.deepEqual(fresh.outputs, {});
});

test("exports: a document as Word, a deck as PowerPoint, a table or a sheet as Excel; nothing else", () => {
  const doc = { title: "M", doc: { v: 1, kind: "doc", title: "M", blocks: [{ id: "b1", title: "A", parts: [] }] } };
  assert.equal(C.exportDoc("document", doc, "docx").format, "docx");
  assert.deepEqual(C.exportsFor("deck").map((x) => x[0]), ["pptx", "docx"]);
  const t = C.exportDoc("table", { rows: [{ a: 1, b: null }] }, "xlsx");
  assert.deepEqual(t.doc.sheet, { columns: ["a", "b"], rows: [["1", ""]] });
  assert.equal(C.exportDoc("sheet", { title: "S", columns: ["x"], rows: [["1"]] }, "xlsx").doc.kind, "sheet");
  assert.equal(C.exportDoc("table", { rows: [{ a: 1 }] }, "xlsx", "en", "Compliance matrix").doc.title, "Compliance matrix"); // the step's name
  assert.equal(C.exportDoc("table", { rows: [{ a: 1 }] }, "xlsx", "en").doc.title, "Table");
  assert.equal(C.exportDoc("text", "hello", "docx"), null);
  assert.equal(C.exportDoc("document", { md: "not built" }, "docx"), null); // only a document Bird built
});

test("chart bars: the axis starts at zero (no exaggerated differences), negatives go below it", () => {
  const g = C.chartBars({ labels: ["a", "b"], series: [{ values: [100, 110] }] }, 200, 100);
  assert.equal(g.zero, 100);
  assert.ok(Math.abs(g.bars[0].h - 100 / 110 * 100) < 1e-6); // 100 against 110: nearly as tall, as it should
  const n = C.chartBars({ labels: ["a", "b"], series: [{ values: [-5, 5] }] }, 200, 100);
  assert.equal(n.zero, 50);
  assert.equal(n.bars[0].y, 50);
});

test("the card draws from the event values only (a fake DOM): statuses, output, pause buttons", () => {
  const made = [];
  const h = (tag, attrs, ...kids) => {
    const el = { tag, attrs: attrs || {}, kids: kids.flat().filter((x) => x !== null && x !== undefined && x !== false && x !== "") };
    made.push(el);
    return el;
  };
  const ui = { h, icon: (n) => ({ tag: "icon", n }), t: (k, p) => (p ? `${k}${JSON.stringify(p)}` : k), locale: "fr-FR" };
  let c = C.reduce(null, start);
  c = C.reduce(c, { type: "workflow_step", run: "wf-1", id: "s1", status: "waiting", output: { kind: "table", value: { rows: [{ exigence: "ISO 27001", statut: "conforme" }] } } });
  c = C.reduce(c, { type: "workflow_pause", run: "wf-1", id: "s1", ask: "Vérifiez la matrice", token: "tok", expires: 0 });
  const calls = [];
  C.renderCard(c, ui, { decide: (d) => calls.push(d), edit: () => calls.push("edit") }, {});
  const texts = made.map((e) => e.attrs.text).filter(Boolean);
  assert.ok(texts.includes("studio.wf.st.waiting"));
  assert.ok(made.some((e) => e.tag === "td" && e.kids.includes("ISO 27001")));
  const btns = made.filter((e) => e.tag === "button" && e.attrs.onclick);
  for (const b of btns) b.attrs.onclick();
  assert.deepEqual(calls, ["ok", "edit", "stop"]);
  assert.ok(texts.includes("Vérifiez la matrice"));
});

test("the turn's budget reached (no step waits): the card offers « Continuer » and « Arrêter », with the token", () => {
  const made = [];
  const h = (tag, attrs, ...kids) => {
    const el = { tag, attrs: attrs || {}, kids: kids.flat().filter((x) => x !== null && x !== undefined && x !== false && x !== "") };
    made.push(el);
    return el;
  };
  const ui = { h, icon: (n) => ({ tag: "icon", n }), t: (k) => k, locale: "fr-FR" };
  let c = C.reduce(null, start);
  c = C.reduce(c, { type: "workflow_step", run: "wf-1", id: "s1", status: "done", output: { kind: "table", value: { rows: [{ a: 1 }] } } });
  c = C.reduce(c, { type: "workflow_step", run: "wf-1", id: "s2", status: "not_run" });
  c = C.reduce(c, { type: "workflow_done", run: "wf-1", end: "budget", deliverable: [], ms: 30000, wh: 0.4 });
  c = C.reduce(c, { type: "workflow_pause", run: "wf-1", id: null, ask: "Budget atteint", token: "tok-b", expires: 0, reason: "budget" });
  const calls = [];
  C.renderCard(c, ui, { decide: (d) => calls.push(d) }, {});
  const btns = made.filter((e) => e.tag === "button" && e.attrs.onclick);
  assert.deepEqual(btns.map((b) => b.attrs.text), ["studio.wf.pause.continue", "studio.wf.pause.stop"]);
  for (const b of btns) b.attrs.onclick();
  assert.deepEqual(calls, ["ok", "stop"]);
  assert.deepEqual(C.resumeBody(c, "ok"), { resume: "tok-b", decision: "ok" });
});
