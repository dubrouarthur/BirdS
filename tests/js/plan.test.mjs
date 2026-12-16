// Unit tests of the task plan checklist state (plan.js): what is kept from a server event, and what a screen
// reader hears when an item gets ticked. Run: node --test tests/js/*.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import { cleanPlan, planNews, planFiles, planHead } from "../../birds/web/static/plan.js";
import { state } from "../../birds/web/static/core.js";

state.prefs.lang = "fr";

const event = (statuses, extra = {}) => ({
  type: "plan",
  items: [
    { kind: "table", label: "tableau", status: statuses[0] },
    { kind: "totals", label: "totaux", status: statuses[1] },
    { kind: "mail", label: "mail", status: statuses[2] },
  ],
  done: statuses.filter((s) => s === "done").length,
  total: 3,
  ...extra,
});

test("a plan of one item, or a malformed one, is not shown", () => {
  assert.equal(cleanPlan(null), null);
  assert.equal(cleanPlan({ items: "x" }), null);
  assert.equal(cleanPlan({ items: [{ label: "mail", status: "todo" }] }), null);
});

test("live project changes are distinct from the model's confirmed steps", () => {
  const edit = (path, plus = 1) => ({
    tool: "project_edit", status: "done", info: {work:{kind:"edit", files:[{path, plus, minus:0}]}},
  });
  const plan = cleanPlan(event(["running", "todo", "todo"], {source:"model"}));
  const steps = [
    {...edit("draft.js"), status:"running"}, {...edit("bad.js"), status:"error"},
    {...edit("other.js"), agent:"agent1"}, edit("ignored.js", 0),
    {tool:"project_write", status:"done", arguments:{path:"missing.css"}},
    {tool:"check_page", status:"done", info:{pagecheck:{errors:1}}},
  ];
  const turn = {status:"running", plan, steps};
  assert.equal(planFiles(turn), "");
  steps.push(edit("index.html"),edit("index.html",4));
  assert.equal(planFiles(turn), "1 fichier modifié");
  steps.push(edit("app.js"));
  assert.equal(planFiles(turn), "2 fichiers modifiés");
  try {
    state.prefs.lang = "en";
    assert.equal(planFiles(turn), "2 files changed");
  } finally { state.prefs.lang = "fr"; }
  assert.equal(planHead(plan, turn.status).done, 0);
  assert.equal(planNews(null, plan), "");
  assert.equal(planFiles({...turn, plan:{...plan, source:"canvas"}}), "");
  assert.equal(planFiles({...turn,status:"done",plan:{...plan, final:true, partial:true}}), "2 fichiers modifiés");
  assert.equal(planFiles({...turn,status:"done",plan:cleanPlan(event(["done","done","done"], {source:"model",final:true}))}), "");
  for (const status of ["stopped", "error", "confirm", "slice"])
    assert.equal(planFiles({...turn, status}), "");
});

test("unknown statuses become « to do », labels are capped, at most 8 items", () => {
  const items = Array.from({ length: 12 }, (_, i) => ({ label: `x${i}`.repeat(30), status: i ? "weird" : "done" }));
  const plan = cleanPlan({ items });
  assert.equal(plan.items.length, 8);
  assert.equal(plan.items[0].status, "done");
  assert.equal(plan.items[1].status, "todo");
  assert.ok(plan.items[0].label.length <= 60);
});

test("only newly done items are announced", () => {
  const a = cleanPlan(event(["todo", "todo", "todo"]));
  const b = cleanPlan(event(["done", "todo", "todo"]));
  const c = cleanPlan(event(["done", "done", "done"]));
  assert.equal(planNews(null, a), "");
  assert.equal(planNews(a, b), "Fait\u00a0: tableau");
  assert.equal(planNews(b, c), "Fait\u00a0: totaux, mail");
  assert.equal(planNews(c, c), "");
});

test("a final partial plan keeps what is missing", () => {
  const p = cleanPlan(event(["done", "done", "todo"], { final: true, partial: true, missing: ["mail"] }));
  assert.equal(p.final, true);
  assert.equal(p.partial, true);
  assert.deepEqual(p.missing, ["mail"]);
});

test("the head is ticked only when every item is done (« 0 sur 2 faites » after an error is not)", async () => {
  const { planHead } = await import("../../birds/web/static/plan.js");
  const two = (a, b, extra = {}) => cleanPlan({ items: [{ label: "tableau", status: a }, { label: "mail", status: b }], ...extra });
  assert.equal(planHead(two("todo", "todo"), "running").icon, null);
  assert.equal(planHead(two("todo", "todo"), "error").icon, "alert");
  assert.equal(planHead(two("todo", "todo"), "error").partial, true);
  assert.equal(planHead(two("done", "todo"), "done").icon, "alert");
  assert.equal(planHead(two("done", "done", { final: true }), "done").icon, "check");
  assert.equal(planHead(two("done", "todo"), "stopped").icon, null);
  assert.equal(planHead(two("done", "done", { final: true, partial: true }), "done").icon, "alert");
});

test("the research step before a deck: running, then done with its note (capped)", () => {
  const plan = cleanPlan({
    items: [
      { kind: "research", label: "Recherche sur le sujet", status: "running", note: "Recherche sur « Marie Curie »" },
      { kind: "plan", label: "Plan", status: "todo" },
    ],
  });
  assert.equal(plan.items[0].status, "running");
  assert.equal(plan.items[0].note, "Recherche sur « Marie Curie »");
  assert.equal(plan.items[1].note, "");
  const long = cleanPlan({ items: [{ label: "a", status: "done", note: "x".repeat(90) }, { label: "b" }] });
  assert.equal(long.items[0].note.length, 60);
});

test("a final answer without its own checklist keeps only a previously acknowledged model plan", () => {
  const live = cleanPlan(event(["done","running","todo"], {source:"model"}));
  const stored = JSON.parse(JSON.stringify(live));
  assert.deepEqual(cleanPlan(null, stored), live);
  assert.equal(cleanPlan(null, cleanPlan(event(["done","todo","todo"]))), null);
  assert.equal(cleanPlan({items:[]}, live), null);
  assert.equal(cleanPlan({items:[{label:"single"}]}, live), null);
  const final = event(["done","done","done"], {source:"model",final:true});
  assert.deepEqual(cleanPlan(final, live), cleanPlan(final));
});

test("the 9th model task cannot disappear behind a completion badge", async () => {
  const { planHead } = await import("../../birds/web/static/plan.js");
  const items = Array.from({length:21}, (_, i) => ({kind:"todo",label:"Task "+i,
    status:i<8 ? "done" : i===8 ? "running" : "todo"}));
  for (const count of [9,12,20,21]) {
    const plan = cleanPlan({source:"model",items:items.slice(0,count)});
    assert.equal(plan.items.length,Math.min(count,20));
    assert.equal(plan.items[8].status,"running");
    assert.equal(planHead(plan,"running").icon,null);
    assert.equal(planHead(plan,"done").partial,true);
  }
});
