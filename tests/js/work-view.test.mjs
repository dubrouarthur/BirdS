// A code / document work turn as the person follows it (owner, 11/12/2026): the to-do list, the steps grouped, the
// per-file diff stats, the checks, the end state. Pure rules (work-data.js) and both languages' words.
// Run: node --test tests/js/work-view.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import { STRINGS, makeT } from "../../birds/web/static/i18n.js";
import * as W from "../../birds/web/static/work-data.js";

const P = { server: "Projet", project: true };
const todo = (index, items, status = "done") => ({ index, tool: "todo_write", status, arguments: { todos: items }, info: status === "done" ? { ...P, work: { kind: "todo", todos: items } } : P });
const read = (index, path, status = "done") => ({ index, tool: "project_read", status, arguments: { path }, info: P });
const edit = (index, path, plus, minus, status = "done") => ({ index, tool: "project_edit", status, arguments: { path, message: "m" }, info: { ...P, ...(status === "done" ? { work: { kind: "edit", files: [{ path, plus, minus }] } } : {}) } });
const run = (index, command, ok, out = "", status = "done") => ({ index, tool: "project_run", status, arguments: { command }, info: { ...P, work: { kind: "run", ok, exit: ok ? 0 : 1 }, widget: { stdout: out, stderr: "" } } });
const check = (index, status, items = []) => ({ index, tool: "check_page", status: "done", arguments: {}, info: { ...P,
  pagecheck: { status, items, errors:items.length, rendered:true, widths:[360,1280], fits_360:true } } });

test("the browser verdict follows measurements, not the tool completion flag", () => {
  const verdict = (detail) => {
    const s = check(0, "issues");
    Object.assign(s.info.pagecheck,detail);
    const summary = W.endState({steps:[s]});
    assert.equal(W.workRows([s])[0].check.status, summary.check);
    return summary.check;
  };
  const timeout = { timed_out:true, rendered:false, widths:[], fits_360:null };
  assert.equal(verdict(timeout),"incomplete");
  assert.equal(verdict({...timeout,errors:1}),"issues");
  assert.equal(verdict({...timeout,click_errors:1}),"issues");
  assert.equal(verdict({...timeout,items:[{text:"ReferenceError: init"}]}),"issues");
  assert.equal(verdict({render_only:true}),"display");
  assert.equal(verdict({scenarios:{total:0,passed:0,pending:0}}),"display");
  assert.equal(verdict({scenarios:{total:2,passed:0,pending:2}}),"incomplete");
  assert.equal(verdict({scenarios:{total:2,passed:0,pending:1}}),"issues");
  assert.equal(verdict({status:"verified",scenarios:{total:2,passed:2,pending:0}}),"verified");
});

test("a work turn is recognised from its steps; a search turn is not", () => {
  assert.equal(W.isWorkTurn({ steps: [read(0, "a.js")] }), true);
  assert.equal(W.isWorkTurn({ steps: [{ index: 0, tool: "web_search", status: "done", arguments: {} }] }), false);
  assert.equal(W.isWorkTurn({ steps: [{ index: 0, tool: "project_read", status: "done", agent: "a1" }] }), false);
  assert.equal(W.isWorkTurn({}), false);
});

test("the to-do list is the latest one saved, else the one being written", () => {
  const a = [{ id: "1", text: "Lire", status: "in_progress" }, { text: "Corriger", status: "pending" }];
  const b = [{ id: "1", text: "Lire", status: "done" }, { id: "2", text: "Corriger", status: "in_progress" }, { text: "", status: "done" }, { text: "x", status: "weird" }];
  assert.deepEqual(W.todosOf({ steps: [todo(0, a), read(1, "a.js"), todo(2, b)] }).map((t) => [t.text, t.status]), [["Lire", "done"], ["Corriger", "in_progress"], ["x", "pending"]]);
  assert.deepEqual(W.todosOf({ steps: [todo(0, a, "running")] }).length, 2);
  assert.deepEqual(W.todosOf({ steps: [read(0, "a")] }), []);
  assert.deepEqual(W.todoProgress(W.todosOf({ steps: [todo(0, b)] })), { done: 1, total: 3 });
});

test("consecutive readings fold into one row; a change keeps its files and lines; to-do steps give no row", () => {
  const rows = W.workRows([todo(0, []), read(1, "index.html"), read(2, "script.js"), { index: 3, tool: "project_search", status: "done", arguments: { text: "score" } }, edit(4, "script.js", 12, 3), read(5, "a.css")]);
  assert.deepEqual(rows.map((r) => r.kind), ["read", "edit", "read"]);
  assert.equal(rows[0].n, 3);
  assert.deepEqual(rows[0].files, ["index.html", "script.js", "score"]);
  assert.deepEqual([rows[1].plus, rows[1].minus, rows[1].files[0].path, rows[1].verb], [12, 3, "script.js", "edit"]);
  assert.equal(rows[2].n, 1);
});

test("a failed run says why with its first telling line; a passing one says passed", () => {
  const out = "TAP version 13\nok 1 - a\nnot ok 2 - points au niveau 3\n  AssertionError: 30 !== 20\n# fail 1";
  const [bad, good] = W.workRows([run(0, "node --test", false, out), run(1, "node --test", true, "# pass 2")]);
  assert.deepEqual([bad.failed, bad.ok, bad.exit, bad.tests, bad.error], [true, false, 1, true, "not ok 2 - points au niveau 3"]);
  assert.deepEqual([good.failed, good.ok, good.error], [false, true, ""]);
  assert.equal(W.firstErrorLine("\u001b[31mTypeError: x is not a function\u001b[0m\n  at a.js:3"), "TypeError: x is not a function");
  assert.equal(W.firstErrorLine("line one\nlast line"), "last line");
  assert.equal(W.firstErrorLine("e".repeat(400)).length, 160);
  assert.equal(W.workRows([run(0, "ls -la", true)])[0].tests, false);
});

test("an internal refusal gives no row; a failed change says so", () => {
  const refused = { ...edit(0, "a.js", 0, 0, "error"), info: { ...P, internal: true } };
  const failed = { ...edit(1, "a.js", 0, 0, "error"), summary: "old text not found" };
  const rows = W.workRows([refused, failed]);
  assert.equal(rows.length, 1);
  assert.deepEqual([rows[0].status, rows[0].error, rows[0].files[0].path], ["error", "old text not found", "a.js"]);
});

test("the end state: files summed once each, the last check and test run, stale when a change came after", () => {
  const steps = [edit(0, "script.js", 12, 3), edit(1, "index.html", 6, 1), run(2, "npm test", false, "FAIL"), edit(3, "script.js", 2, 2), run(4, "npm test", true), check(5, "verified")];
  const end = W.endState({ steps });
  assert.deepEqual(end.files, [{ path: "script.js", plus: 14, minus: 5 }, { path: "index.html", plus: 6, minus: 1 }]);
  assert.deepEqual([end.plus, end.minus, end.check, end.tests.ok, !!end.tests.stale], [20, 6, "verified", true, false]);
  const later = W.endState({ steps: [...steps, edit(6, "a.css", 1, 0)] });
  assert.deepEqual([later.check, later.tests.stale], ["stale", true]);
  const issues = W.endState({ steps: [edit(0, "a.js", 1, 0), check(1, "issues", [{ text: "TypeError: replay is not a function" }])] });
  assert.deepEqual([issues.check, issues.checkError], ["issues", "TypeError: replay is not a function"]);
  assert.deepEqual(W.endState({ steps: [read(0, "a")] }), { files: [], plus: 0, minus: 0, check: "", checkError: "", tests: null });
  // a change that failed is not a changed file
  assert.deepEqual(W.endState({ steps: [edit(0, "a.js", 0, 0, "error")] }).files, []);
});

test("what Bird is doing now, in the person's words, in both languages", () => {
  const cases = [
    [read(0, "src/index.html", "running"), "Lit index.html", "Reading index.html"],
    [edit(0, "src/script.js", 0, 0, "running"), "Modifie script.js", "Editing script.js"],
    [run(0, "node --test", true, "", "running"), "Lance les tests", "Running the tests"],
    [run(0, "npm run build", true, "", "running"), "Lance npm run build", "Running npm run build"],
    [{ index: 0, tool: "check_page", status: "running", arguments: {}, info: P }, "Vérifie la page dans le navigateur", "Checking the page in the browser"],
    [{ index: 0, tool: "project_write", status: "running", arguments: { path: "tests/a.test.js" }, info: P }, "Écrit a.test.js", "Writing a.test.js"],
    [{ index: 0, tool: "project_search", status: "running", arguments: { text: "score" }, info: P }, "Cherche « score » dans le projet", "Searching the project for “score”"],
  ];
  // the words live in work-view.js (a DOM module): read from its exported table through i18n's STRINGS once loaded
  return import("../../birds/web/static/work-view.js").then(({ WORK_STRINGS }) => {
    for (const lang of ["fr", "en"]) Object.assign(STRINGS[lang], WORK_STRINGS[lang]);
    for (const [step, fr, en] of cases) {
      const now = W.workNow({ steps: [step] });
      // (the French typography's no-break spaces inside « » are i18n's own: compared as plain spaces)
      assert.equal(makeT(() => "fr")(now.key, now.vars).replace(/[\u00a0\u202f]/g, " "), fr);
      assert.equal(makeT(() => "en")(now.key, now.vars), en);
    }
    assert.equal(W.workNow({ steps: [read(0, "a", "done")] }), null);
    assert.deepEqual(Object.keys(WORK_STRINGS.fr).sort(), Object.keys(WORK_STRINGS.en).sort());
    const sum = W.workSummary({ steps: [edit(0, "script.js", 12, 3), run(1, "pytest -q", true), check(2, "verified")] });
    assert.equal(sum.map((p) => makeT(() => "fr")(p.key, p.vars)).join(" · "), "script.js modifié · +12 −3 · tests réussis · page vérifiée");
    assert.equal(sum.map((p) => makeT(() => "en")(p.key, p.vars)).join(" · "), "script.js changed · +12 −3 · tests passed · page verified");
  });
});

test("a to-do list alone is the chat's plan card, not a work turn", () => {
  assert.equal(W.isWorkTurn({ steps: [todo(0, [{ text: "Chercher", status: "in_progress" }])] }), false);
  assert.equal(W.isWorkTurn({ steps: [todo(0, []), read(1, "a.js")] }), true);
});

test("planProgress: an item left running in a turn that no longer runs is not « busy » (the page threw on it)", async () => {
  const { planProgress } = await import("../../birds/web/static/activity-data.js");
  const plan = { items: [{ label: "a", status: "done" }, { label: "b", status: "running" }] };
  assert.deepEqual(planProgress(plan, false), { done: 1, total: 2, current: -1, busy: false });
  assert.deepEqual(planProgress(plan, true), { done: 1, total: 2, current: 1, busy: true });
});

// ---- the same change refused again and again (owner, 11/12/2026: « A lu index.html », « Modification non
// appliquée : index.html », four times over): one row with its count, the reason once
const S = (failed) => ({ studio: { server: "Projet · Mini GTA 3D", tool: "project_edit", project: true, ...(failed ? { failed } : {}) } });
const failEdit = (index, path, code = "edit_not_found", summary = `Le texte à remplacer n'a pas été trouvé dans ${path}.`) => ({ index, tool: "project_edit", status: "error", summary, arguments: { path, edits: [{ old: "a", new: "b" }], message: "m" }, info: S({ code }) });
const reRead = (index, path) => ({ index, tool: "project_read", status: "done", arguments: { path }, info: S() });

test("a change refused several times on the same file is ONE row with its count, re-readings folded inside", () => {
  const steps = [reRead(0, "index.html"), failEdit(1, "index.html"), reRead(2, "index.html"), failEdit(3, "index.html"), reRead(4, "index.html"), failEdit(5, "index.html"), reRead(6, "index.html"), failEdit(7, "index.html")];
  const rows = W.workRows(steps);
  assert.deepEqual(rows.map((r) => [r.kind, r.status, r.steps.length]), [["read", "done", 1], ["edit", "error", 7]]);
  assert.equal(rows[1].tries, 4);
  assert.deepEqual(rows[1].steps.map((s) => s.index), [1, 2, 3, 4, 5, 6, 7]); // opened: every try and re-reading, in order
  assert.equal(rows[1].error, "Le texte à remplacer n'a pas été trouvé dans index.html.");
  // two tries with nothing between fold too; a single one keeps its plain line
  assert.equal(W.workRows([failEdit(0, "a.js"), failEdit(1, "a.js")])[0].tries, 2);
  assert.equal(W.workRows([failEdit(0, "a.js")])[0].tries, 1);
});

test("what does not fold: another file, another reason, a reading of another file, a change that went through", () => {
  const n = (steps) => W.workRows(steps).filter((r) => r.kind === "edit" && r.status === "error").map((r) => r.tries);
  assert.deepEqual(n([failEdit(0, "a.js"), failEdit(1, "b.js")]), [1, 1]);
  assert.deepEqual(n([failEdit(0, "a.js"), failEdit(1, "a.js", "edit_many", "Le texte à remplacer apparaît 3 fois dans a.js.")]), [1, 1]);
  assert.deepEqual(n([failEdit(0, "a.js"), reRead(1, "b.js"), failEdit(2, "a.js")]), [1, 1]);
  assert.deepEqual(n([failEdit(0, "a.js"), reRead(1, "a.js"), { index: 2, tool: "project_search", status: "done", arguments: { text: "x" }, info: S() }, failEdit(3, "a.js")]), [1, 1]);
  assert.deepEqual(n([failEdit(0, "a.js"), edit(1, "a.js", 1, 1), failEdit(2, "a.js")]), [1, 1]);
  assert.deepEqual(n([failEdit(0, "a.js"), { ...failEdit(1, "a.js"), tool: "project_write" }]), [1, 1]);
  // a reading still running between two tries is left where it is
  const live = W.workRows([failEdit(0, "a.js"), { ...reRead(1, "a.js"), status: "running" }]);
  assert.deepEqual(live.map((r) => r.kind), ["edit", "read"]);
  // the rows of a turn that went well are untouched
  assert.deepEqual(W.workRows([read(0, "a"), edit(1, "a", 1, 1), edit(2, "a", 2, 0)]).map((r) => [r.kind, r.tries]), [["read", undefined], ["edit", 1], ["edit", 1]]);
});

test("the folded row's words, and no remote server's sentence under a step stored before the reason travelled", async () => {
  const { WORK_STRINGS } = await import("../../birds/web/static/work-view.js");
  for (const lang of ["fr", "en"]) Object.assign(STRINGS[lang], WORK_STRINGS[lang]);
  const plainText = (s) => s.replace(/[  ]/g, " ");
  const said = (lang) => plainText(`${makeT(() => lang)("wk.row.edit.failed", { file: "index.html" })} · ${makeT(() => lang)("wk.row.tries", { n: 4 })}`);
  assert.equal(said("fr"), "Modification non appliquée : index.html · 4 essais");
  assert.equal(said("en"), "Change not applied: index.html · 4 tries");
  const old = failEdit(0, "index.html", "tool_error", "L'outil a répondu par une erreur : rien d'autre n'a été fait.");
  const rows = W.workRows([old, reRead(1, "index.html"), { ...old, index: 2 }]);
  assert.equal(rows.length, 1);
  assert.equal(rows[0].tries, 2);
  assert.equal(rows[0].error, ""); // nothing true to say: no line, rather than the MCP sentence
});

test("three failed patches and repeated printf writes never pass the tests or the browser check", async () => {
  const { rowParts } = await import("../../birds/web/static/work-view.js");
  const command = "printf '%s' '<!DOCTYPE html><title>test</title>' > index.html";
  const attempts = [0,1,2].map(n => failEdit(n, "index.html", "not_found", "Impossible"));
  const writes = [run(3,command,true),run(4,command,true)];
  const [failed, shell, other] = W.workRows([...attempts, ...writes]);
  assert.equal(other, undefined);
  assert.equal(failed.tries, 3);
  assert.equal(shell.tests, false);
  assert.equal(shell.writes, true);
  assert.equal(shell.steps.length, 2);
  const result = rowParts(shell);
  assert.match(result.verdict, /terminée|completed/);
  assert.ok(result.tries && !result.good && !result.text.includes("DOCTYPE"));
  assert.equal(W.endState({steps:writes}).tests, null);
  assert.deepEqual(W.workSummary({ steps:[check(0,"verified"),...writes]}).map(p=>p.key), ["wk.end.stale"]);
  const turn = {steps:[run(0,"node --test",true),check(1,"verified"),...writes]};
  assert.equal(W.endState(turn).check, "stale");
  assert.equal(W.endState(turn).tests.stale, true);
  assert.deepEqual(W.workSummary(turn).map(p=>p.key), ["wk.end.tests.stale"]);
  const fresh = {...turn,steps:[...turn.steps,run(5,"cd site && npm test",true),check(6,"verified")]};
  assert.deepEqual(W.workSummary(fresh).map(p=>p.key), ["wk.sum.tests.ok","wk.sum.verified"]);
  const prefix="printf '%s' '"+"x".repeat(130);
  for (const pair of [
    [run(0,prefix+"a' > f",true),run(1,prefix+"b' > f",true)],
    [run(0,command,true),run(1,command,false)],
    [run(0,"npm test",true),run(1,"npm test",true)],
    [run(0,"printf '…'",true),run(1,"printf '…'",true)],
  ]) assert.equal(W.workRows(pair).length,2);
});

test("a stopped, incomplete, empty or masked test is neutral, never passed", async () => {
  const { rowParts } = await import("../../birds/web/static/work-view.js");
  const absent = run(0,"npm test",true);
  absent.info.work.exit=null;
  assert.equal(W.workRows([absent])[0].exit,null);
  for(const s of [absent, run(0,"pytest",true,"","stopped"),run(0,"pytest || true",true),
    run(0,"pytest --collect-only",true),run(0,"node --test",true,"# tests 0"),run(0,"npm test",true,"No tests found")]){
    const r = W.workRows([s])[0];
    assert.equal(r.ok,false);
    assert.equal(rowParts(r).good,false);
    assert.match(rowParts(r).verdict,/à confirmer|unconfirmed/);
    assert.equal(W.endState({steps:[s]}).tests.ok,null);
    assert.deepEqual(W.workSummary({ steps:[s] }).map(p=>p.key), ["wk.tests.unknown"]);
  }
  const wrong = run(0,"pytest",true);
  wrong.info.work.exit=2;
  assert.equal(W.workRows([wrong])[0].failed,true);
  const noMatch=run(0,"grep test index.html",true);
  noMatch.info.work.exit=1;
  const [row]=W.workRows([noMatch]);
  assert.ok(!row.tests && !row.failed && !rowParts(row).good);
  assert.ok(rowParts(W.workRows([run(0,"node --test",true,"# pass 3")])[0]).good);
  const later=W.endState({steps:[check(0,"verified"),run(1,"printf 'x > hi'",true)]});
  assert.equal(later.check,"verified");
  assert.equal(W.endState({steps:[{...check(0,"verified"),status:"stopped"}]}).check,"unverified");
});
