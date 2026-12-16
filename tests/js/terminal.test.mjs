// Unit tests of the console of Bird's remote computer (terminal.js, terminal-data.js): the rules (which steps are
// runs, the command line, the order of a session, the cleaning of a program's output) and the console itself under
// the tiny DOM (several runs in one session, a run in progress with its timer and its live output, a failed run,
// a card stored before the console existed, nothing from a hostile output interpreted).
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

const document = install();
globalThis.CustomEvent = class {};

const { state } = await import("../../birds/web/static/core.js");
const D = await import("../../birds/web/static/terminal-data.js");
const { TERMINAL_STRINGS, feedLive, renderConsole, renderTerminal, terminalText } = await import(
  "../../birds/web/static/terminal.js"
);

state.prefs.lang = "fr";
const text = (el) => el.textContent;
const all = (el, sel) => el.querySelectorAll(sel);

// the card as birds/harness/tools/actions.py terminal_card builds it (v1: stored conversations keep this shape)
const CARD = {
  type: "terminal",
  v: 1,
  lang: "python",
  code: "import statistics\nprint(statistics.mean([1, 2, 3, 6]))",
  stdout: "3",
  stderr: "",
  cut: false,
  exit_code: 0,
  timed_out: false,
  ms: 1840,
  files: ["ventes.csv"],
  isolated: true,
};
const run = (index, status, extra = {}) => ({
  type: "step",
  index,
  tool: "run_python",
  arguments: { code: `print(${index})` },
  status,
  summary: "",
  info: { runner: { remote: true } },
  ...extra,
});

test("French first, English parity: the same keys, no empty string, the same placeholders", () => {
  const { fr, en } = TERMINAL_STRINGS;
  assert.deepEqual(Object.keys(fr).sort(), Object.keys(en).sort());
  for (const k of Object.keys(fr)) {
    assert.ok(fr[k] && en[k], k);
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(fr[k]), vars(en[k]), k);
  }
});

test("a program's output is cleaned, never interpreted: escape sequences, rewritten lines, control characters", () => {
  assert.equal(D.stripAnsi("\x1b[1;31mErreur\x1b[0m : fichier"), "Erreur : fichier");
  assert.equal(D.stripAnsi("\x1b]0;titre de fenêtre\x07ok"), "ok");
  assert.equal(D.stripAnsi("\x1b]8;;https://exemple.fr\x1b\\lien\x1b]8;;\x1b\\"), "lien");
  assert.equal(D.stripAnsi("a\x1b[2Kb\x1b[10;5Hc\x1bMd"), "abcd");
  assert.equal(D.stripAnsi(" 10%\r 50%\r100%\nfini\r\n"), "100%\nfini\n"); // a progress bar: its last state
  assert.equal(D.stripAnsi("a\x00b\x07c\x08d\x7f\u009b31m"), "abcd31m");
  assert.equal(D.stripAnsi("col1\tcol2\nligne"), "col1\tcol2\nligne"); // tabs and line feeds stay
  assert.equal(D.stripAnsi("facture‮gnp.exe"), "facturegnp.exe"); // no line turned around
  assert.equal(D.stripAnsi("a\x1b[3"), "a"); // a sequence cut in two (the rest comes with the next piece)
  assert.equal(D.stripAnsi(null), "");
  assert.equal(D.stripAnsi("<img src=x onerror=alert(1)>"), "<img src=x onerror=alert(1)>"); // text stays text
});

test("only a step the harness marked as run on Bird Runner is a run", () => {
  assert.equal(D.isRunStep(run(0, "running")), true);
  assert.equal(D.isRunStep({ ...run(0, "running"), tool: "file_job" }), true);
  assert.equal(D.isRunStep({ ...run(0, "running"), info: {} }), false); // the application's own machine, or off
  assert.equal(D.isRunStep({ ...run(0, "error"), info: { runner: { remote: true }, internal: true } }), false);
  assert.equal(D.isRunStep({ ...run(0, "running"), agent: "a1" }), false);
  assert.equal(D.isRunStep({ ...run(0, "running"), tool: "web_search" }), false);
  assert.equal(D.isRunStep(null), false);
});

test("the command line is what the harness sent: the program, or the file job and its settings", () => {
  assert.deepEqual(D.commandOf("run_python", { code: "print(1)" }), { bin: "python", argv: "", code: "print(1)" });
  assert.equal(D.commandOf("file_job", { job: "pdf_to_images", params: { format: "jpg", dpi: 150 } }).argv, "pdf_to_images --format jpg --dpi 150");
  assert.equal(D.commandOf("file_job", { job: "pdf_to_images", format: "jpg" }).argv, "pdf_to_images --format jpg"); // flat arguments
  const c = D.commandOf("file_job", { job: "split_pdf", params: { pages: "1, 2", keep_all: true, none: null, off: false, deep: { a: 1 }, list: [1, 2] } });
  assert.equal(c.bin, "bird-job");
  assert.equal(c.argv, "split_pdf --pages '1, 2' --keep-all --list 1,2");
  assert.equal(D.commandOf("file_job", { job: "x'; rm -rf /" }).argv, "'x’; rm -rf /'"); // one quoted word, whatever it holds
  assert.deepEqual(D.commandOf("run_python", null), { bin: "python", argv: "", code: "" });
});

test("a command the work loop runs in the open project is a console line, like run_command", () => {
  assert.equal(D.RUN_BIN.project_run, "sh");
  assert.deepEqual(D.commandOf("project_run", { command: "pytest -q" }), { bin: "sh", argv: "", code: "", line: "pytest -q" });
  assert.equal(D.commandOf("project_run", { command: "cat <<EOF\nx\nEOF" }).line, "cat <<EOF");
});

test("pending runs: in progress, stopped, without result; a run that has its card is not one more", () => {
  const turn = { status: "running", steps: [run(0, "done"), run(1, "running", { at: 1234 }), { ...run(2, "running"), info: {} }], widgets: [{ ...CARD, step: 0 }] };
  assert.deepEqual(D.pendingRuns(turn, turn.widgets), [{ type: "terminal", v: 2, step: 1, live: "running", at: 1234 }]);
  // the person pressed Stop (the step is marked), or the turn ended while it ran
  assert.equal(D.pendingRuns({ status: "done", steps: [run(0, "stopped")] }, [])[0].live, "stopped");
  assert.equal(D.pendingRuns({ status: "error", steps: [run(0, "running")] }, [])[0].live, "stopped");
  // no result (the runner did not answer): the harness's own sentence
  const failed = D.pendingRuns({ status: "done", steps: [run(0, "error", { summary: "the remote computer is busy" })] }, []);
  assert.deepEqual(failed, [{ type: "terminal", v: 2, step: 0, live: "failed", note: "the remote computer is busy" }]);
  // stopped at the time limit: the card the harness left on the step (what it printed until then)
  const left = { ...CARD, timed_out: true, stdout: "avant", exit_code: -9 };
  const late = { status: "done", answer: { widgets: [] }, steps: [run(0, "error", { info: { runner: { remote: true }, widget: left } })] };
  assert.deepEqual(D.pendingRuns(late, []), [{ ...left, step: 0 }]);
  // before the « widget » event (or when the server sends none): the finished step's own card
  const early = { status: "running", steps: [run(0, "done", { info: { runner: { remote: true }, widget: CARD } })] };
  assert.deepEqual(D.pendingRuns(early, []), [{ ...CARD, step: 0 }]);
  // the answer's cards have no step number: they are the runs that ended well, never doubled
  const answered = { status: "done", answer: { widgets: [CARD] }, steps: [run(0, "done", { info: { runner: { remote: true }, widget: CARD } }), run(1, "error", { summary: "busy" })] };
  assert.deepEqual(D.pendingRuns(answered, answered.answer.widgets).map((w) => [w.step, w.live]), [[1, "failed"]]);
  assert.deepEqual(D.pendingRuns({ steps: [] }, []), []);
  assert.deepEqual(D.pendingRuns(null, null), []);
});

test("one session: the runs in the order Bird launched them, each with its command", () => {
  const second = { ...CARD, code: "print(2)", stdout: "2" };
  const turn = {
    status: "done",
    answer: { widgets: [CARD, second] },
    steps: [run(0, "done"), run(1, "error", { summary: "busy" }), { ...run(2, "done"), tool: "file_job", arguments: { job: "merge_pdf" } }],
  };
  const cards = [...turn.answer.widgets, ...D.pendingRuns(turn, turn.answer.widgets)];
  const runs = D.sessionRuns(turn, cards);
  assert.deepEqual(runs.map((r) => r.card.step), [0, 1, 2]);
  assert.deepEqual(runs.map((r) => D.runState(r.card)), ["ok", "failed", "ok"]);
  assert.equal(runs[0].cmd.bin, "python");
  assert.equal(runs[0].cmd.code, "print(0)"); // the step's own arguments
  assert.deepEqual([runs[2].cmd.bin, runs[2].cmd.argv, runs[2].folded], ["bird-job", "merge_pdf", true]);
  assert.equal(runs[2].cmd.code, "print(2)"); // the program the harness wrote for the job, kept folded
  // a stored conversation without its steps: the cards as they are, in their order
  const bare = D.sessionRuns({ steps: [] }, [CARD, second]);
  assert.deepEqual(bare.map((r) => [r.cmd.bin, r.cmd.code, r.step]), [["python", CARD.code, null], ["python", "print(2)", null]]);
  assert.deepEqual(D.sessionRuns(undefined, [CARD]).length, 1);
  assert.deepEqual(D.sessionRuns({}, [{ type: "weather" }]), []);
});

test("the states of a run, the end of a long text, the end of a live output", () => {
  assert.equal(D.runState(CARD), "ok");
  assert.equal(D.runState({ ...CARD, exit_code: 1 }), "error");
  assert.equal(D.runState({ ...CARD, exit_code: -9, timed_out: true }), "timeout");
  assert.equal(D.runState({ live: "running" }), "running");
  assert.deepEqual(D.tailLines("a\nb\nc\nd", 2), { total: 4, tail: "c\nd", head: "a\nb" });
  assert.equal(D.feed("ab", "cd"), "abcd");
  const long = D.feed("x".repeat(100) + "\n" + "y".repeat(D.LIVE_KEEP - 50) + "\n", "suite\n");
  assert.ok(long.length <= D.LIVE_KEEP && long.endsWith("suite\n") && long.startsWith("y")); // cut at a line
  assert.equal(D.feed("", "y".repeat(D.LIVE_KEEP * 2)).length, D.LIVE_KEEP); // one endless line: its end
});

test("a stored card (v1) alone: one console, one command, its output, status, files and note", () => {
  const el = renderTerminal(CARD, undefined);
  assert.equal(el.tagName, "SECTION");
  assert.ok(el.classList.contains("widget-terminal"));
  assert.equal(all(el, ".term-run").length, 1);
  const r = all(el, ".term-run")[0];
  assert.equal(r.getAttribute("data-state"), "ok");
  assert.equal(r.getAttribute("aria-label"), null); // « Commande 1 » only when there are several
  assert.equal(text(all(r, ".term-ps")[0]), "$");
  assert.equal(text(all(r, ".term-bin")[0]), "python");
  assert.equal(text(all(r, ".term-code")[0]), CARD.code);
  assert.equal(text(all(r, ".term-out")[0]), "3");
  assert.equal(all(r, ".term-err").length, 0);
  assert.equal(text(all(r, ".term-status")[0]), "Terminé · 1,84 s");
  assert.deepEqual(all(r, ".term-files")[0].children.map(text), ["ventes.csv"]);
  assert.match(text(all(el, ".widget-source")[0]), /Bird Runner.*sans accès au réseau/);
  assert.deepEqual(all(el, "[data-act]").map((b) => b.getAttribute("aria-label")), ["Copier la commande", "Copier la sortie"]);
  for (const pre of all(el, ".term-pre")) assert.equal(pre.getAttribute("tabindex"), "0"); // scroll areas reachable
  assert.equal(el.getAttribute("aria-labelledby"), all(el, ".term-title")[0].id);
  assert.equal(renderTerminal({ type: "weather" }), null);
  assert.equal(renderTerminal(null), null);
  // English
  state.prefs.lang = "en";
  assert.equal(text(all(renderTerminal({ ...CARD, isolated: false }), ".term-status")[0]), "Done · 1.84 s");
  state.prefs.lang = "fr";
  // the plain-text export keeps working, on cleaned text
  assert.equal(terminalText({ ...CARD, stdout: "\x1b[32m3\x1b[0m", stderr: "attention" }), `Console de Bird\n\nCode exécuté :\n${CARD.code}\n\nSortie :\n3\n\nErreurs :\nattention`);
  assert.equal(terminalText({ type: "fx" }), "");
});

test("a failed run: the error stream apart, the status in words, hostile output kept as text", () => {
  const bad = { ...CARD, exit_code: 1, stdout: "<b>gras</b>\x1b[31m rouge\x1b[0m", stderr: 'Traceback (most recent call last):\n  File ".bird_run.py", line 1\nZeroDivisionError: division by zero', files: [], cut: true };
  const el = renderTerminal(bad);
  const r = all(el, ".term-run")[0];
  assert.equal(r.getAttribute("data-state"), "error");
  assert.equal(text(all(r, ".term-out")[0]), "<b>gras</b> rouge");
  assert.equal(all(el, "b").length, 0); // never an element of the program's making
  assert.match(text(all(r, ".term-err")[0]), /ZeroDivisionError/);
  assert.equal(all(r, ".term-err")[0].getAttribute("aria-label"), "Erreurs");
  const status = all(r, ".term-status")[0];
  assert.ok(status.classList.contains("term-failed"));
  assert.equal(text(status), "Erreur (code 1) · 1,84 s");
  assert.equal(text(all(r, ".term-cut")[0]), "Début tronqué : seule la fin est affichée.");
  assert.equal(text(all(renderTerminal({ ...CARD, timed_out: true, exit_code: -9 }), ".term-status")[0]), "Arrêté : temps dépassé · 1,84 s");
  // no output at all is said
  assert.equal(text(all(renderTerminal({ ...CARD, stdout: "" }), ".term-none")[0]), "Aucune sortie.");
});

test("long program, long output: the start of one, the END of the other, a button shows the whole", () => {
  const code = Array.from({ length: 40 }, (_, i) => `ligne_${i + 1} = ${i}`).join("\n");
  const out = Array.from({ length: 100 }, (_, i) => `résultat ${i + 1}`).join("\n");
  const el = renderTerminal({ ...CARD, code, stdout: out });
  const [more, tail] = all(el, ".term-more");
  const pre = all(el, ".term-code")[0];
  assert.equal(text(pre).split("\n").length, 6);
  assert.ok(text(pre).startsWith("ligne_1 = 0"));
  assert.equal(text(more), "Afficher les 40 lignes du programme");
  assert.equal(more.getAttribute("aria-expanded"), "false");
  more.click();
  assert.equal(text(pre), code);
  assert.equal(text(more), "Réduire");
  assert.equal(more.getAttribute("aria-expanded"), "true");
  more.click();
  assert.equal(text(pre).split("\n").length, 6);
  const shown = all(el, ".term-out")[0];
  assert.equal(text(shown).split("\n").length, 12);
  assert.ok(text(shown).endsWith("résultat 100")); // the end stays visible
  assert.equal(text(tail), "Afficher les 100 lignes de la sortie");
  tail.click();
  assert.equal(text(shown), out);
  // a few lines more than the limit are simply shown
  assert.equal(all(renderTerminal({ ...CARD, code: "a\nb\nc\nd\ne\nf\ng\nh" }), ".term-more").length, 0);
});

test("several runs of one answer are the successive commands of ONE console", () => {
  const job = { ...CARD, code: "# programme du harnais\nimport fitz", stdout: "2 files, 5 pages", job: "Fusionner des PDF", files: ["fusion.pdf"] };
  const turn = {
    status: "done",
    answer: { widgets: [CARD, job] },
    steps: [run(0, "done"), { ...run(1, "done"), tool: "file_job", arguments: { job: "merge_pdf", params: { order: "name" } } }],
  };
  const el = renderConsole(turn.answer.widgets, turn);
  assert.equal(all(el, ".term-screen").length, 1);
  assert.equal(all(el, ".term-bar").length, 1);
  const runs = all(el, ".term-run");
  assert.deepEqual(runs.map((r) => r.getAttribute("aria-label")), ["Commande 1", "Commande 2"]);
  assert.deepEqual(runs.map((r) => text(all(r, ".term-bin")[0])), ["python", "bird-job merge_pdf --order name"]);
  assert.equal(text(all(runs[1], ".term-job")[0]), "# Fusionner des PDF");
  // the job's program is the harness's: folded, one press away
  const fold = all(runs[1], ".term-more")[0];
  assert.equal(text(fold), "Voir le programme (2 lignes)");
  assert.equal(all(runs[1], ".term-code")[0].hidden, true);
  fold.click();
  assert.equal(all(runs[1], ".term-code")[0].hidden, false);
  assert.equal(text(all(runs[1], ".term-code")[0]), job.code);
  assert.equal(all(el, ".widget-source").length, 1);
});

test("live: the command and a timer while the program runs, its output as it prints, then the card", () => {
  const step = run(1, "running", { at: Date.now() - 4000, arguments: { code: "import time\nprint('a')\ntime.sleep(3)" } });
  const turn = { status: "running", steps: [run(0, "done"), step], widgets: [{ ...CARD, step: 0 }] };
  const el = renderConsole([...turn.widgets, ...D.pendingRuns(turn, turn.widgets)], turn);
  document.body.replaceChildren(el);
  assert.equal(el.getAttribute("aria-busy"), "true");
  const live = all(el, ".term-run")[1];
  assert.equal(live.getAttribute("data-state"), "running");
  assert.equal(text(all(live, ".term-code")[0]), step.arguments.code);
  const status = all(live, ".term-status")[0];
  assert.ok(status.classList.contains("term-running"));
  assert.equal(all(status, ".term-cursor").length, 1);
  assert.match(text(status), /^En cours\d s$/);
  assert.equal(all(status, "[data-since]")[0].getAttribute("data-since"), String(step.at)); // turns.js tick() refreshes it
  assert.equal(all(live, "[data-act]").length, 1); // the command can be copied; no output to copy yet
  // nothing printed yet: the output's place is there, hidden
  const [out, err] = all(live, "[data-term-live]");
  assert.equal(out.getAttribute("hidden"), "");
  // the « step_output » events: written in place, cleaned, kept on the step
  feedLive(step, "stdout", "a\n\x1b[32mvert\x1b[0m\n", el);
  feedLive(step, "stderr", "attention\n", el);
  feedLive(step, "stdout", "b\n", el);
  assert.equal(out.hidden, false);
  assert.equal(text(out), "a\nvert\nb\n");
  assert.equal(text(err), "attention\n");
  assert.equal(step.out, "a\n\x1b[32mvert\x1b[0m\nb\n");
  // drawn again (another card arrived): the output so far is there from the start
  const again = renderConsole([...turn.widgets, ...D.pendingRuns(turn, turn.widgets)], turn);
  assert.equal(text(all(again, "[data-term-live]")[0]), "a\nvert\nb\n");
  // the run ends: its card takes its place, nothing is pending
  const done = { ...turn, steps: [turn.steps[0], { ...step, status: "done" }], widgets: [...turn.widgets, { ...CARD, step: 1, stdout: "a\nvert\nb" }] };
  assert.deepEqual(D.pendingRuns(done, done.widgets), []);
  const end = renderConsole(done.widgets, done);
  assert.equal(end.getAttribute("aria-busy"), null);
  assert.deepEqual(all(end, ".term-run").map((r) => r.getAttribute("data-state")), ["ok", "ok"]);
  document.body.replaceChildren();
});

test("a run without result or interrupted stays in the session, in words", () => {
  const turn = { status: "done", answer: { widgets: [] }, steps: [run(0, "error", { summary: "the remote computer did not answer (ConnectError)" }), run(1, "stopped")] };
  const el = renderConsole(D.pendingRuns(turn, []), turn);
  const [failed, stopped] = all(el, ".term-run");
  assert.equal(text(all(failed, ".term-status")[0]), "Pas de résultat");
  assert.equal(text(all(failed, ".term-notice")[0]), "the remote computer did not answer (ConnectError)");
  assert.equal(text(all(stopped, ".term-status")[0]), "Interrompu");
  assert.equal(all(el, ".term-cursor").length, 0);
  assert.equal(all(el, ".term-none").length, 0);
  assert.equal(renderConsole([], turn), null);
});

test("pictures: only real picture types, from the runner's bytes, as Blob addresses", () => {
  const png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==";
  const el = renderTerminal({ ...CARD, images: [{ name: "figure-1.png", mime: "image/png", data: png }, { name: "x.svg", mime: "image/svg+xml", data: png }, { name: "bad.png", mime: "image/png", data: "%%%" }, null] });
  const imgs = all(el, "img");
  assert.equal(imgs.length, 1);
  assert.match(imgs[0].getAttribute("src"), /^blob:/);
  assert.equal(imgs[0].getAttribute("alt"), "Image produite par le code : figure-1.png");
  assert.equal(text(all(el, ".term-cap")[0]), "figure-1.png");
});

test("a console command is shown as its own line after the prompt", () => {
  const cmd = D.commandOf("run_command", { command: "  unzip -o a.zip && ls -la " });
  assert.equal(cmd.line, "unzip -o a.zip && ls -la");
  assert.equal(cmd.code, "");
  assert.ok(D.isRunStep({ tool: "run_command", info: { runner: { remote: true } } }));
  // a card read again from the conversation (no step): the command is the card's own
  const [run] = D.sessionRuns({ steps: [] }, [{ type: "terminal", lang: "sh", code: "wc -l notes.txt", stdout: "2 notes.txt" }]);
  assert.equal(run.cmd.line, "wc -l notes.txt");
  assert.equal(run.cmd.code, "");
});

test("the server says which run each card is: right when a card of the answer is missing", () => {
  // three runs ended, the answer carries two cards (one was left out): by count alone nothing could be numbered,
  // and a file job was then shown as « $ python » over the harness's own program
  const job = { ...run(1, "done"), tool: "file_job", arguments: { job: "pdf_to_images", format: "jpg" } };
  const turn = { status: "done", answer: {}, steps: [run(0, "done"), job, run(2, "error"), run(3, "done")] };
  const cards = [
    { ...CARD, run: 1, code: "import json", job: "PDF en images" },
    { ...CARD, run: 2, stdout: "trois" },
  ];
  const runs = D.sessionRuns(turn, cards);
  assert.deepEqual(
    runs.map((r) => [r.card.step, r.cmd.bin, r.cmd.argv]),
    [
      [1, "bird-job", "pdf_to_images --format jpg"],
      [3, "python", ""],
    ],
  );
  // a card stored before « run » existed, or a rank that names no run: the count rule, as before
  const old = D.sessionRuns({ steps: [run(0, "done"), run(1, "done")] }, [{ ...CARD }, { ...CARD, stdout: "b" }]);
  assert.deepEqual(old.map((r) => r.card.step), [0, 1]);
  assert.equal(D.sessionRuns({ steps: [run(0, "done")] }, [{ ...CARD, run: 7 }])[0].card.step, 0);
  const twice = D.sessionRuns({ steps: [run(0, "done"), run(1, "done")] }, [{ ...CARD, run: 0 }, { ...CARD, run: 0 }]);
  assert.deepEqual(twice.map((r) => r.card.step), [0, 1]);
});

test("a runner that did not answer is said once: by the calm card of the answer, not by the console too", () => {
  const said = "L'ordinateur distant de Bird ne répond pas pour le moment : réessayez dans un instant.";
  const failed = run(0, "error", { summary: said });
  const turn = { status: "done", steps: [failed] };
  // while the answer is not there, the run stays in the console with the harness's sentence (never English)
  assert.deepEqual(D.pendingRuns(turn, []).map((w) => [w.live, w.note]), [["failed", said]]);
  const down = { type: "unavailable", tool: "run_python", summary: said, retry: true };
  assert.deepEqual(D.pendingRuns(turn, [down]), []);
  // another tool's card does not hide a run, and a run that left its card (stopped at the time limit) stays
  assert.equal(D.pendingRuns(turn, [{ type: "unavailable", tool: "get_weather" }]).length, 1);
  const late = run(0, "error", { info: { runner: { remote: true }, widget: { ...CARD, timed_out: true } } });
  assert.equal(D.pendingRuns({ status: "done", steps: [late] }, [down]).length, 1);
});

test("one address per picture however often the console is drawn again, the oldest given back", () => {
  const made = [];
  const dropped = [];
  const make = (key) => (key === "bad" ? null : (made.push(key), `blob:${made.length}`));
  const url = D.onceEach(make, (u) => dropped.push(u), 2);
  assert.equal(url("a"), "blob:1");
  assert.equal(url("a"), "blob:1"); // drawn again: the same address, nothing new
  assert.equal(url("b"), "blob:2");
  assert.equal(url("bad"), null);
  assert.equal(url("bad"), null); // a failure is not kept
  assert.deepEqual([made, dropped], [["a", "b"], []]);
  assert.equal(url("a"), "blob:1"); // seen again: « b » is now the oldest
  assert.equal(url("c"), "blob:3");
  assert.deepEqual(dropped, ["blob:2"]);
  // the console itself: three redraws of the same picture create one Blob address
  const before = URL.createObjectURL;
  let count = 0;
  URL.createObjectURL = () => `blob:x${++count}`;
  try {
    const card = { ...CARD, images: [{ name: "figure-9.png", mime: "image/png", data: "QUJDRA==" }] };
    const srcs = [1, 2, 3].map(() => all(renderTerminal(card, null), "img")[0].getAttribute("src"));
    assert.equal(count, 1);
    assert.equal(new Set(srcs).size, 1);
  } finally {
    URL.createObjectURL = before;
  }
});

// ---- run → observe → fix (birds/harness/pyfix.py): the card keeps the story of a repaired program
const { DIAG_LABELS } = await import("../../birds/web/static/terminal.js");

test("the kinds of failure are labelled in both languages", () => {
  assert.deepEqual(Object.keys(DIAG_LABELS.fr).sort(), Object.keys(DIAG_LABELS.en).sort());
  assert.deepEqual(new Set(Object.keys(DIAG_LABELS.fr)), D.DIAG_KINDS);
});

test("a failed run says where the error is and that Bird is fixing it; a syntax error was not run", () => {
  const failed = {
    ...CARD, exit_code: 1, stdout: "", stderr: "KeyError: 'region'", attempt: 1, fails: 1, max_fails: 3,
    diag: { kind: "key", error: "KeyError", line: 3, message: "'region'" },
  };
  const r = all(renderTerminal(failed), ".term-run")[0];
  assert.equal(text(all(r, ".term-diag")[0]), "Erreur repérée ligne 3 : KeyError (clé ou colonne absente)");
  assert.equal(text(all(r, ".term-tries")[0]), "Bird corrige son programme (essai 1 sur 3)");
  const last = all(renderTerminal({ ...failed, fails: 3 }), ".term-tries")[0];
  assert.equal(text(last), "Bird s'arrête après 3 essais et explique ce qui bloque");
  const syntax = { ...failed, checked: "syntax", diag: { kind: "syntax", error: "SyntaxError", line: 1, message: "x" } };
  const s = all(renderTerminal(syntax), ".term-run")[0];
  assert.equal(s.getAttribute("data-state"), "syntax");
  assert.match(text(all(s, ".term-status")[0]), /^Non lancé : erreur de syntaxe/);
  // an unknown kind (a card from elsewhere) shows nothing made up
  assert.equal(all(renderTerminal({ ...failed, diag: { kind: "<b>x</b>", error: "E" } }), ".term-diag").length, 0);
});

test("the run that repaired the one before says what it fixed and shows the changes on demand", () => {
  const fixedCard = {
    ...CARD, attempt: 2,
    fix: { after: { kind: "key", error: "KeyError", line: 3 }, lines: [2, 3],
           diff: "@@ -1,3 +1,3 @@\n import pandas as pd\n-df = pd.read_csv('v.csv')\n+df = pd.read_csv('v.csv', sep=';')" },
  };
  const r = all(renderTerminal(fixedCard), ".term-run")[0];
  assert.equal(text(all(r, ".term-fixed")[0]), "Corrige KeyError ligne 3 · Lignes modifiées : 2, 3");
  const diff = all(r, ".term-diff")[0];
  assert.equal(diff.hidden, true);
  const toggle = all(r, ".term-more").find((b) => text(b) === "Voir les modifications");
  toggle.click();
  assert.equal(diff.hidden, false);
  assert.equal(toggle.getAttribute("aria-expanded"), "true");
  assert.equal(all(diff, ".term-add").length, 1);
  assert.equal(all(diff, ".term-del").length, 1);
  state.prefs.lang = "en";
  assert.equal(text(all(renderTerminal(fixedCard), ".term-fixed")[0]), "Fixes KeyError on line 3 · Lines changed: 2, 3");
  state.prefs.lang = "fr";
});

test("v5: what a run reached through the gate is shown per host, a refusal in words; no gate, no line", () => {
  const card = {
    ...CARD,
    lang: "sh",
    code: "pip install tabulate && curl -sS https://example.com",
    packages: true,
    egress: [
      { host: "files.pythonhosted.org", down: 87540, denied: 0 },
      { host: "example.com", down: 0, denied: 1 },
    ],
  };
  const el = renderTerminal(card, null);
  const chips = [...all(all(el, ".term-net")[0], "li")].map(text);
  assert.deepEqual(chips, ["files.pythonhosted.org · 88 ko", "example.com · refusé"]);
  assert.equal(all(el, ".term-denied").length, 1);
  assert.ok(text(all(el, ".term-note")[0]).includes("hors registres de paquets"));
  // the gate cut the session: said in words
  const cut = renderTerminal({ ...card, egress: [], blocked: true }, null);
  assert.deepEqual([...all(all(cut, ".term-net")[0], "li")].map(text), ["Accès coupé : trafic inhabituel"]);
  // a card without the gate (every card before v5): no network line, the note says « sans accès au réseau »
  const plain = renderTerminal(CARD, null);
  assert.equal(all(plain, ".term-net").length, 0);
  assert.ok(text(all(plain, ".term-note")[0]).includes("sans accès au réseau"));
  // a command over several lines (a heredoc): its first line after the prompt, the rest as a program under it, the
  // whole command copied
  const heredoc = "cat > a.ts <<'EOF'\nexport const a = 1;\nEOF\nnpx tsc a.ts";
  assert.deepEqual(D.commandOf("run_command", { command: heredoc }), {
    bin: "sh", argv: "", line: "cat > a.ts <<'EOF'", code: "export const a = 1;\nEOF\nnpx tsc a.ts", full: heredoc,
  });
  assert.equal(D.commandOf("run_command", { command: "ls -la" }).code, "");
  // files of a project keep their folder in the list of files written
  const nested = renderTerminal({ ...CARD, files: ["site/index.html", "site.zip"] }, null);
  assert.deepEqual([...all(all(nested, ".term-files")[0], "li")].map(text), ["site/index.html", "site.zip"]);
});

test("« Relancer » asks Bird to run a finished shell command again, never a program's code", async () => {
  const { rerunText } = await import("../../birds/web/static/terminal.js");
  const shell = { bin: "ls", argv: "-la", code: "", line: "ls -la" };
  assert.equal(rerunText(shell, "ls -la", false), "Relance la commande `ls -la` et montre-moi la sortie.");
  assert.equal(rerunText(shell, "ls -la", true), "", "a run in progress is not run again");
  assert.equal(rerunText({ bin: "python", code: "print(1)" }, "python", false), "", "the code is never resent");
  assert.equal(rerunText(shell, "x".repeat(201), false), "", "too long to be said in one message");
  assert.equal(rerunText(shell, "echo `id`", false), "", "a backtick would break the quoted command");
  state.prefs.lang = "en";
  assert.equal(rerunText(shell, "ls -la", false), "Run the command `ls -la` again and show me the output.");
  state.prefs.lang = "fr";
  // the button is in the console of a finished command, not in one of a Python program
  const card = { type: "terminal", lang: "sh", code: "wc -l notes.txt", stdout: "2 notes.txt", exit_code: 0 };
  const btn = renderConsole([card], { steps: [] }).querySelector(".term-rerun");
  assert.ok(btn, "a finished shell command offers « Relancer »");
  assert.match(text(btn), /Relancer/);
  assert.equal(renderConsole([CARD], { steps: [] }).querySelector(".term-rerun"), null, "not for Python");
});

test("a command started in the background: its card follows the harness's state, the turn's end stops it", () => {
  const card = { type: "terminal", lang: "sh", code: "npm run dev", stdout: "", exit_code: 0, bg: { id: "b0123abcd", status: "running" } };
  const turn = { status: "running", steps: [] };
  assert.equal(D.bgOf({ ...card, bg: { id: "nope" } }, turn), null); // an id the runner never gives: not a task
  assert.equal(D.runState(card, turn), "bg");
  let el = renderConsole([card], turn);
  const r = all(el, ".term-run")[0];
  assert.equal(r.getAttribute("data-bg"), "running");
  assert.equal(text(all(r, ".term-bgtag")[0]), "arrière-plan");
  assert.match(all(r, ".term-bgtag")[0].getAttribute("title"), /b0123abcd/);
  assert.match(text(all(r, ".term-status")[0]), /En arrière-plan/);
  assert.equal(el.getAttribute("aria-busy"), "true");
  assert.equal(el.querySelector(".term-rerun"), null, "a background task is not « relancée » from its card");
  // the harness's « bg_task » events: the output so far, then the end with its exit code
  turn.bg = { b0123abcd: { status: "running", out: "ready on :5173\n", ms: 4000, exit_code: null } };
  el = renderConsole([card], turn);
  assert.match(text(all(el, ".term-out")[0]), /ready on :5173/);
  turn.bg.b0123abcd = { status: "done", out: "ready on :5173\nbye\n", ms: 9000, exit_code: 2 };
  assert.equal(D.runState(card, turn), "error");
  el = renderConsole([card], turn);
  assert.match(text(all(el, ".term-status")[0]), /Erreur \(code 2\)/);
  // a turn that ended with no later state: the task was stopped with it
  const ended = { status: "done", steps: [] };
  assert.equal(D.bgOf(card, ended).status, "stopped");
  assert.match(text(all(renderConsole([card], ended), ".term-status")[0]), /Tâche arrêtée/);
  state.prefs.lang = "en";
  assert.match(text(all(renderConsole([card], turn), ".term-bgtag")[0]), /background/);
  state.prefs.lang = "fr";
});

test("network refusal survives a successful pipeline, preserves the confirmed per-step machine and avoids a blind retry", () => {
  const card = { ...CARD, step: 4, lang: "sh", code: "curl -s https://example.com | head", stdout: "",
    packages: true, egress: [{ host: "example.com", denied: 1, down: 0 }] };
  const display = runner_kind => renderTerminal({ ...card, runner_kind }, { steps: [
    { tool: "run_command", status: "done", arguments: { command: card.code }, index: 4, runnerKind:"private" }
  ], ui: { vm: "preparing" } });
  assert.equal(D.runState(card), "networkDenied");
  assert.equal(D.runState({ ...card, exit_code: 3 }), "error");
  assert.equal(D.runState({ ...card, egress: [], blocked: true }), "networkDenied");
  assert.equal(D.runState({ ...card, egress: [{ denied: 0, down: 250 }] }), "ok");
  const el = display("private");
  assert.match(text(all(el, ".term-status")[0]), /Accès réseau refusé/);
  assert.match(text(all(el, ".term-note")[0]), /sans récupérer les données/);
  assert.equal(all(el, ".term-rerun").length, 0);
  assert.equal(text(all(el, ".term-by")[0]), "Sandbox privée");
  assert.equal(text(all(display("shared"), ".term-by")[0]), "Sandbox publique");
  assert.equal(text(all(display(null), ".term-by")[0]), "Sandbox non confirmée");
});

test("each command uses its own attestation across changes of sandbox, even on a denied connection", () => {
  for (const [lang, vm, shared, unknown, denied] of [
    ["fr", "Sandbox privée", "Sandbox publique", "Sandbox non confirmée", "Accès réseau refusé"],
    ["en", "Private sandbox", "Public sandbox", "Sandbox unconfirmed", "Network access denied"],
  ]) {
    state.prefs.lang = lang;
    const steps = [run(0,"done",{runnerKind:"shared"}), run(1,"done"), run(2,"done"), run(3,"done")];
    steps[0].info.widget = { type:"terminal", runner_kind:"private" };
    assert.equal(D.sandboxOf(steps[0], { ...CARD, runner_kind:"shared" }), "unknown");
    const cards = [
      { ...CARD, step:0, blocked:true },
      { ...CARD, step:1, runner_kind:"shared" },
      { ...CARD, step:2, runner_kind:"bogus", isolated:false },
      { ...CARD, step:3, checked:"syntax", runner_kind:"private" },
    ];
    const turn = {status:"done", ui:{vm:"ready"}, steps};
    const display = i => renderTerminal(cards[i], turn);
    assert.equal(text(all(display(0), ".term-by")[0]), vm);
    assert.match(text(all(display(0), ".term-note")[0]), /\(VM\)/);
    assert.ok(text(all(display(0), ".term-status")[0]).includes(denied));
    assert.equal(text(all(display(1), ".term-by")[0]), shared);
    assert.match(text(all(display(1), ".term-note")[0]), /Service partagé, exécution isolée|Shared service, isolated execution/);
    assert.equal(text(all(display(2), ".term-by")[0]), unknown);
    assert.doesNotMatch(text(display(2)), /isolée|isolated|VM/);
    assert.ok(!text(display(3)).includes(vm));
    const mixed = renderConsole(cards, turn);
    const rows = all(mixed, ".term-run");
    for (const [i, label] of [vm, shared, unknown].entries())
      assert.ok(text(all(rows[i], ".term-by")[0]).startsWith(label));
    assert.equal(all(rows[3], ".term-by").length, 0);
    assert.doesNotMatch(text(all(mixed, ".term-note")[0]), /sans accès au réseau|no network access/);
  }
  state.prefs.lang = "fr";
});

test("the status says what the harness knows: hour's computing time used up, reply lost, no network in the sandbox", () => {
  const sh = { ...CARD, lang: "sh", code: "python long.py", stdout: "" };
  const quota = { ...sh, exit_code: -9, timed_out: true, quota: "session_run", limit_s: 2 };
  assert.equal(D.runState(quota), "quota");
  assert.equal(D.runState({ ...quota, quota: undefined }), "timeout"); // a plain time limit stays a time limit
  const lost = { type: "terminal", v: 1, lang: "sh", code: "python long.py", live: "failed", lost: true, runner_kind: "shared" };
  assert.equal(D.runState(lost), "lost");
  assert.equal(D.runState({ ...lost, lost: undefined }), "failed");
  const refused = { ...sh, code: "curl -s https://example.com | head", net_refused: true };
  assert.equal(D.networkDenied(refused), true);
  assert.equal(D.runState(refused), "networkDenied");
  assert.equal(D.runState({ ...refused, net_refused: undefined }), "ok");
  for (const [lang, q, l] of [["fr", /temps de calcul de l’heure épuisé/, /Réponse perdue/], ["en", /hour’s computing time/, /Reply lost/]]) {
    state.prefs.lang = lang;
    assert.match(text(all(renderTerminal(quota, { steps: [] }), ".term-status")[0]), q);
    assert.match(text(all(renderTerminal(lost, { steps: [] }), ".term-status")[0]), l);
  }
  state.prefs.lang = "fr";
  assert.match(text(all(renderTerminal(refused, { steps: [] }), ".term-status")[0]), /Accès réseau refusé/);
  for (const lang of ["fr", "en"]) for (const k of ["quota", "lost"]) assert.ok(TERMINAL_STRINGS[lang][k]);
});
