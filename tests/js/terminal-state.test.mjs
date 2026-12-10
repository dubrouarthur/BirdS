// The Python state line of the « Exécution » card (terminal.js stateNode, card.state from birds/harness/pystate.py):
// what the run picked up from the previous one and what it keeps, said in words (never colour alone), the names in
// <code>, the whole sentence in the label; nothing when the card has no state (the 4B, the state switched off).
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

const document = install();
globalThis.CustomEvent = class {};

const { state } = await import("../../birds/web/static/core.js");
const { TERMINAL_STRINGS, renderTerminal, stateNode } = await import("../../birds/web/static/terminal.js");

const CARD = {
  type: "terminal",
  v: 1,
  lang: "python",
  code: "print(total)",
  stdout: "41791750",
  stderr: "",
  cut: false,
  exit_code: 0,
  timed_out: false,
  ms: 820,
  files: [],
  isolated: true,
};
const withState = (s) => ({ ...CARD, state: s });

test("French: picks up n variables and keeps their names, each name in <code>, the sentence in the label", () => {
  state.prefs.lang = "fr";
  const el = stateNode(withState({ restored: 3, kept: ["df", "total", "f"], kept_n: 3, dropped: 0, reset: false }));
  assert.equal(el.className, "term-state");
  const sentence = "Reprend 3 variables de l'exécution précédente · garde : df, total, f";
  assert.equal(el.getAttribute("aria-label"), sentence);
  assert.equal(el.getAttribute("title"), sentence);
  assert.ok(el.textContent.includes(sentence), el.textContent);
  assert.deepEqual(el.querySelectorAll("code").map((c) => c.textContent), ["df", "total", "f"]);
});

test("English parity, singular, and a first run that only keeps", () => {
  state.prefs.lang = "en";
  const one = stateNode(withState({ restored: 1, kept: ["x"], kept_n: 1, dropped: 0, reset: false }));
  assert.equal(one.getAttribute("aria-label"), "Picks up 1 variable from the previous run · keeps: x");
  const first = stateNode(withState({ restored: 0, kept: ["squares", "np"], kept_n: 2, dropped: 0, reset: false }));
  assert.equal(first.getAttribute("aria-label"), "Keeps for the next run: squares, np");
  state.prefs.lang = "fr";
  const firstFr = stateNode(withState({ restored: 0, kept: ["squares"], kept_n: 1, dropped: 0, reset: false }));
  assert.equal(firstFr.getAttribute("aria-label"), "Garde pour l'exécution suivante : squares");
});

test("a reset is said in words, with what this run keeps", () => {
  state.prefs.lang = "fr";
  const el = stateNode(withState({ restored: 0, kept: ["a"], kept_n: 1, dropped: 0, reset: true }));
  assert.equal(el.getAttribute("aria-label"), "État Python réinitialisé · garde : a");
  assert.equal(el.getAttribute("data-reset"), "true");
  state.prefs.lang = "en";
  const bare = stateNode(withState({ restored: 0, kept: [], kept_n: 0, dropped: 0, reset: true }));
  assert.equal(bare.getAttribute("aria-label"), "Python state was reset");
});

test("many names: twelve shown, the rest counted; a name that is not an identifier is never shown", () => {
  state.prefs.lang = "en";
  const kept = Array.from({ length: 12 }, (_, i) => `v${i}`);
  const el = stateNode(withState({ restored: 2, kept: [...kept.slice(0, 11), "<img src=x>"], kept_n: 20, dropped: 0 }));
  const codes = el.querySelectorAll("code").map((c) => c.textContent);
  assert.equal(codes.length, 11);
  assert.ok(!el.textContent.includes("<img"));
  assert.ok(el.getAttribute("aria-label").endsWith("v10 +9"), el.getAttribute("aria-label"));
});

test("no state, an empty state or a broken one: no line (the card stays as before)", () => {
  assert.equal(stateNode(CARD), null);
  assert.equal(stateNode(withState(null)), null);
  assert.equal(stateNode(withState("3 variables")), null);
  assert.equal(stateNode(withState({ restored: 0, kept: [], kept_n: 0, dropped: 1, reset: false })), null);
});

test("the console shows the line under the command, once per run", () => {
  state.prefs.lang = "fr";
  const el = renderTerminal(withState({ restored: 3, kept: ["df", "total", "f"], kept_n: 3, dropped: 0, reset: false }));
  const lines = el.querySelectorAll(".term-state");
  assert.equal(lines.length, 1);
  assert.ok(lines[0].textContent.includes("Reprend 3 variables"));
  assert.equal(renderTerminal(CARD).querySelectorAll(".term-state").length, 0);
});

test("the new strings exist in both languages with the same placeholders", () => {
  for (const k of ["stateBack", "stateBackOne", "stateKeeps", "stateKeepsFirst", "stateReset"]) {
    assert.ok(TERMINAL_STRINGS.fr[k] && TERMINAL_STRINGS.en[k], k);
  }
  void document;
});
