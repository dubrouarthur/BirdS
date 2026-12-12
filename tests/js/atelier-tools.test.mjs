// The Atelier machine's tools in the page (birds/workshop/agent_tools.py): Qwen Code's tool names (arm « qwen ») and
// the two tools on top of the shell (a page captured, a document converted) are runs of the console and steps of the
// work view like the project tools, with their own words in both languages.
// Run: node --test tests/js/atelier-tools.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
globalThis.CustomEvent = class {};

const D = await import("../../birds/web/static/terminal-data.js");
const W = await import("../../birds/web/static/work-data.js");
const { WORK_STRINGS } = await import("../../birds/web/static/work-view.js");

// a step as birds/harness/extras.py leaves it: the tool's own info (agent_tools.tool) and what its run added (after())
const A = { server: "Projet", project: true, atelier: true };
const step = (index, tool, args, extra = {}) => ({ index, tool, status: "done", arguments: args, info: { ...A, ...extra } });

test("the machine's shell, its page capture and its conversion are runs of the console", () => {
  for (const tool of ["run_shell_command", "screenshot_page", "convert_document"]) {
    assert.equal(D.isRunStep(step(0, tool, {}, { runner: { remote: true } })), true, tool);
    assert.equal(D.isRunStep(step(0, tool, {})), false, `${tool} refused before the machine: no run`);
  }
  assert.equal(D.commandOf("run_shell_command", { command: "npm test" }).line, "npm test");
  const heredoc = D.commandOf("run_shell_command", { command: "cat > a.txt <<'X'\nbonjour\nX" });
  assert.equal(heredoc.line, "cat > a.txt <<'X'");
  assert.equal(heredoc.code, "bonjour\nX");
  assert.equal(D.commandOf("screenshot_page", { url: "http://127.0.0.1:5173/", width: 360 }).line, "bird-shot http://127.0.0.1:5173/ --width 360");
  assert.equal(D.commandOf("screenshot_page", { path: "site/index.html" }).line, "bird-shot site/index.html");
  assert.equal(D.commandOf("convert_document", { source: "README.md", output: "README.pdf" }).line, "bird-convert README.md README.pdf");
  // a hostile argument is quoted, never a second command
  assert.equal(D.commandOf("convert_document", { source: "a.md; rm -rf /", output: "b.pdf" }).line, "bird-convert 'a.md; rm -rf /' b.pdf");
});

test("Qwen Code's tool names are steps of the work view, of the right kind", () => {
  const steps = [
    step(0, "read_file", { file_path: "src/app.py" }),
    step(1, "glob", { pattern: "**/*.py" }),
    step(2, "grep_search", { pattern: "TODO" }),
    step(3, "list_directory", { path: "src" }),
    step(4, "edit", { file_path: "src/app.py" }, { work: { kind: "edit", files: [{ path: "src/app.py", plus: 2, minus: 1 }] } }),
    step(5, "write_file", { file_path: "notes.md" }, { work: { kind: "write", files: [{ path: "notes.md", plus: 3, minus: 0 }] } }),
    step(6, "run_shell_command", { command: "pytest -q" }, { runner: { remote: true }, work: { kind: "run", ok: true, exit: 0 }, widget: { stdout: "3 passed", stderr: "" } }),
    step(7, "run_shell_command", { command: "npm run dev", is_background: true }, { work: { kind: "bg", id: "b1a2b3c4d" } }),
    step(8, "task_stop", { task_id: "b1a2b3c4d" }, { work: { kind: "bg_stop", id: "b1a2b3c4d", status: "stopped" } }),
    step(9, "screenshot_page", { url: "http://127.0.0.1:5173/" }, { runner: { remote: true }, work: { kind: "shot", ok: true } }),
  ];
  assert.deepEqual(steps.map(W.workKind), ["read", "read", "read", "read", "edit", "edit", "run", "bg", "bg", "other"]);
  assert.equal(W.isWorkTurn({ steps }), true);
  // a running command has no result yet: its name alone makes it a run
  assert.equal(W.workKind({ tool: "run_shell_command", status: "running", arguments: { command: "make" }, info: A }), "run");
  assert.equal(W.workKind({ tool: "task_stop", status: "running", arguments: {}, info: A }), "bg");
  // the same generic names from somewhere else (a connector's « edit ») are not the project's work
  assert.equal(W.isWorkStep({ tool: "edit", status: "done", arguments: {}, info: { server: "Notion" } }), false);
  assert.deepEqual(W.changedFiles({ steps }).map((f) => f.path), ["src/app.py", "notes.md"]);
  assert.equal(W.endState({ steps }).tests.ok, true);
});

test("each tool has its words in French and in English", () => {
  const names = ["run_shell_command", "write_file", "edit", "glob", "grep_search", "list_directory", "task_stop",
    "screenshot_page", "convert_document"];
  for (const lang of ["fr", "en"]) {
    for (const n of names) assert.ok(WORK_STRINGS[lang][`tool.${n}`], `${lang} tool.${n}`);
  }
  assert.equal(WORK_STRINGS.fr["tool.screenshot_page"], "Capture de la page");
  assert.equal(WORK_STRINGS.en["tool.convert_document"], "Document conversion");
});
