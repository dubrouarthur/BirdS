// The console of Bird Runner lives in the turn's details, never in the thread (owner, 11/12/2026: « pas besoin
// d'afficher le runner dans l'UI si on clique pas sur le détail du think … ça pollue l'UI »): the thread's cards drop
// every « terminal » card (held or done, pending runs included) and keep the pictures a run drew as their own card;
// a run step of the details opens on its console (its command, its output live while it runs, how it ended).
// Run: node --test tests/js/terminal-details.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

const document = install();
globalThis.CustomEvent = class {};

const { state } = await import("../../birds/web/static/core.js");
const D = await import("../../birds/web/static/terminal-data.js");
const { TERMINAL_STRINGS, feedLive, renderRunFigures, stepConsole } = await import("../../birds/web/static/terminal.js");

state.prefs.lang = "fr";
const text = (el) => el.textContent;
const all = (el, sel) => el.querySelectorAll(sel);

const PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==";
const CARD = { type: "terminal", v: 1, lang: "sh", code: "ls -la", stdout: "total 24\nrapport.docx", stderr: "", exit_code: 0, ms: 412, files: [], isolated: true };
const run = (index, status, extra = {}) => ({
  type: "step",
  index,
  tool: "run_command",
  arguments: { command: `echo ${index}` },
  status,
  summary: "",
  info: { runner: { remote: true } },
  ...extra,
});
const search = (index) => ({ type: "step", index, tool: "web_search", arguments: { query: "x" }, status: "done", info: {} });

test("the thread never holds the console: terminal cards go, the other cards stay in order", () => {
  const weather = { type: "weather", city: "Lyon" };
  const chart = { type: "plot", title: "Ventes" };
  assert.deepEqual(D.threadCards([weather, { ...CARD, step: 0 }, chart, { ...CARD, step: 1 }]), [weather, chart]);
  assert.deepEqual(D.threadCards([{ ...CARD }]), []);
  assert.deepEqual(D.threadCards([]), []);
  assert.deepEqual(D.threadCards(undefined), []);
  const list = [weather];
  assert.equal(D.threadCards(list), list, "a list without a run is kept as it is (the same cards keep their DOM)");
});

test("the pictures a run drew stay in the thread as ONE card of their own, where the console was", () => {
  const img = (name) => ({ name, mime: "image/png", data: PNG });
  const out = D.threadCards([{ type: "weather" }, { ...CARD, images: [img("a.png")] }, { ...CARD, images: [img("b.png")] }, { type: "plot" }]);
  assert.deepEqual(out.map((w) => w.type), ["weather", "run_figures", "plot"]);
  assert.deepEqual(out[1].images.map((i) => i.name), ["a.png", "b.png"]);
  const el = renderRunFigures(out[1]);
  assert.equal(el.getAttribute("data-widget"), "run_figures");
  assert.equal(all(el, "img").length, 2);
  assert.equal(all(el, ".term-run").length, 0, "no command, no output: only the pictures");
  assert.equal(all(el, ".widget-source").length, 1, "where they come from is said");
  assert.equal(renderRunFigures({ type: "run_figures", images: [{ name: "x.svg", mime: "image/svg+xml", data: PNG }] }), null);
});

test("French first, English parity for the pictures' note", () => {
  assert.ok(TERMINAL_STRINGS.fr.figuresNote && TERMINAL_STRINGS.en.figuresNote);
  assert.notEqual(TERMINAL_STRINGS.fr.figuresNote, TERMINAL_STRINGS.en.figuresNote);
});

test("a run step's console: the answer's card, the run in progress, a pending run; never for another step", () => {
  // done, the answer's own cards (no step number: the n-th card is the n-th run that ended well)
  const done = { status: "done", steps: [search(0), run(1, "done"), run(2, "done")], answer: { widgets: [{ ...CARD, stdout: "one" }, { ...CARD, stdout: "two" }] } };
  assert.equal(D.runCardOf(done, 1).stdout, "one");
  assert.equal(D.runCardOf(done, 2).stdout, "two");
  assert.equal(D.runCardOf(done, 2).step, 2);
  assert.equal(D.runCardOf(done, 0), null, "a search is not a run");
  assert.equal(D.runCardOf(done, 9), null);
  // running: the card sent when a run ended (widget event), and the one in progress
  const live = { status: "running", steps: [run(0, "done"), run(1, "running", { at: 5 })], widgets: [{ ...CARD, step: 0 }] };
  assert.equal(D.runCardOf(live, 0).stdout, CARD.stdout);
  assert.deepEqual(D.runCardOf(live, 1), { type: "terminal", v: 2, step: 1, live: "running", at: 5 });
  // a run that gave no result: said in its console
  const lost = { status: "done", answer: { widgets: [] }, steps: [run(0, "error", { summary: "no answer" })] };
  assert.equal(D.runCardOf(lost, 0).live, "failed");
  // a call the harness refused (no runner mark) has no console
  assert.equal(D.runCardOf({ status: "done", steps: [{ ...run(0, "done"), info: {} }] }, 0), null);
});

test("the details row opens on the console: command, status, output; live output while it runs", () => {
  const step = run(1, "running", { at: Date.now() - 2000 });
  const turn = { status: "running", steps: [run(0, "done"), step], widgets: [{ ...CARD, step: 0 }] };
  const first = stepConsole(turn, 0);
  assert.ok(first.classList.contains("widget-terminal"));
  assert.equal(all(first, ".term-run").length, 1, "one step, one command: not the whole session");
  assert.equal(all(first, ".term-run")[0].getAttribute("data-state"), "ok");
  assert.match(text(first), /rapport\.docx/);
  const el = stepConsole(turn, 1);
  document.body.replaceChildren(el);
  assert.equal(el.getAttribute("aria-busy"), "true");
  assert.equal(text(all(el, ".term-bin")[0]), "echo 1");
  feedLive(step, "stdout", "hello\n", el);
  assert.equal(text(all(el, "[data-term-live]")[0]), "hello\n", "what the program prints arrives in the opened row");
  // drawn again (another event): the output so far is there
  assert.equal(text(all(stepConsole(turn, 1), "[data-term-live]")[0]), "hello\n");
  assert.equal(stepConsole(turn, 5), null);
  document.body.replaceChildren();
});

test("turns.js: no terminal card and no pending run in the thread, held or done; run steps open on the console", () => {
  const src = readFileSync(new URL("../../birds/web/static/turns.js", import.meta.url), "utf8");
  const body = (head) => {
    const at = src.indexOf(head);
    assert.ok(at >= 0, head);
    return src.slice(at, src.indexOf("\n}\n", at));
  };
  const widgetsFor = body("function widgetsFor(");
  assert.ok(!/pendingRuns/.test(src), "the runs in progress are never added to the thread");
  assert.match(widgetsFor, /threadCards\(cards\)/);
  assert.match(widgetsFor, /held \? cards\.filter\(\(w\) => !w \|\| w\.type !== "terminal"\)/);
  assert.match(body("function stepRow("), /isRunStep\(step\)[\s\S]*stepConsole\(turn, step\.index\)/);
  assert.match(body("function runConsoles("), /stepConsole\(turn, s\.index\)/);
  assert.match(body("function workBody("), /runConsoles\(turn, steps\)/);
});

test("the pictures' note points to the details only when the turn has a run step to open (never on a shared page)", () => {
  const card = { type: "run_figures", images: [{ name: "a.png", mime: "image/png", data: PNG }] };
  const withRun = renderRunFigures(card, { steps: [run(0, "done")] });
  assert.equal(text(all(withRun, ".widget-source")[0]), `${TERMINAL_STRINGS.fr.figuresNote} ${TERMINAL_STRINGS.fr.figuresMore}`);
  const shared = renderRunFigures(card, { status: "done", ui: {} });
  assert.equal(text(all(shared, ".widget-source")[0]), TERMINAL_STRINGS.fr.figuresNote);
  assert.ok(TERMINAL_STRINGS.en.figuresMore && TERMINAL_STRINGS.en.figuresMore !== TERMINAL_STRINGS.fr.figuresMore);
});

test("renderWidgets never draws a console, in the chat as on a shared page: the pictures stay as their own card", async () => {
  const widgets = await import("../../birds/web/static/widgets.js");
  const turn = { id: "t1", status: "done", ui: {}, steps: [], answer: {} };
  const img = { name: "ventes.png", mime: "image/png", data: PNG };
  const el = widgets.renderWidgets(turn, [{ ...CARD }, { ...CARD, lang: "python", code: "print(1)", images: [img] }]);
  assert.equal(all(el, ".widget-terminal").length, 0);
  assert.equal(all(el, ".term-run").length, 0);
  const figures = all(el, ".widget-run-figures");
  assert.equal(figures.length, 1);
  assert.equal(figures[0].getAttribute("data-widget"), "run_figures");
  assert.equal(all(figures[0], "img").length, 1);
  assert.equal(widgets.renderWidgets(turn, [{ ...CARD }]), null, "a console alone: nothing in the thread");
});

test("turns.js: a run step with nothing to show keeps its own lines; the partial note ignores a console alone", () => {
  const src = readFileSync(new URL("../../birds/web/static/turns.js", import.meta.url), "utf8");
  assert.match(src, /run\.replaceChildren\(\.\.\.\(el \? \[el\] : stepLines\(step\)\.filter\(Boolean\)\)\)/);
  assert.match(src, /threadCards\(resultCards\(state\.conv\?\.turns \|\| \[\], turn, turn\.widgets \|\| \[\]\)\)\.length \|\| turn\.charts\?\.length/);
});
