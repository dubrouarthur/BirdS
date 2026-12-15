// « step_pending » (unsloth2 lot A3, 10/12/2026): while the model writes a tool call, the activity line says which
// tool, with the size written, until the real step starts. turns.js needs a page to load: its block is read from the
// source and run with the real translator. Run: node --test tests/js/step-pending.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { STRINGS, makeT } from "../../birds/web/static/i18n.js";

const SRC = readFileSync(new URL("../../birds/web/static/turns.js", import.meta.url), "utf8");
const from = SRC.indexOf("export const PENDING_STALE_MS");
const until = SRC.indexOf("function liveLine(", from);
assert.ok(from >= 0 && until > from, "pending block not found");
const block = SRC.slice(from, until);
const plain = (s) => s.replace(/[  ]/g, " ");
const load = (lang) =>
  new Function(
    "t",
    "fmtInt",
    `${block.replace(/export /g, "")}; return { PENDING_STALE_MS, applyStepPending, pendingNow, pendingText };`,
  )(makeT(() => lang), (n) => Number(n).toLocaleString(lang === "en" ? "en-GB" : "fr-FR"));

const running = () => ({ status: "running", text: "", steps: [], ui: {} });

test("a valid event is kept on the turn; anything else is not", () => {
  const P = load("fr");
  const turn = running();
  assert.equal(P.applyStepPending(turn, { type: "step_pending", index: 0, tool: "make_document", chars: 1240 }, 1000), true);
  assert.deepEqual(turn.pending, { tool: "make_document", index: 0, chars: 1240, at: 1000 });
  for (const bad of [
    { type: "step", index: 0, tool: "x" },
    { type: "step_pending", index: -1, tool: "make_document" },
    { type: "step_pending", index: 0, tool: "<function=x>" },
    { type: "step_pending", index: 0, tool: "" },
    { type: "step_pending", index: 1.5, tool: "make_document" },
  ])
    assert.equal(P.applyStepPending(running(), bad), false);
  const t2 = running();
  P.applyStepPending(t2, { type: "step_pending", index: 0, tool: "run_python", chars: "-4" });
  assert.equal(t2.pending.chars, 0); // never a negative size
  const cont = { ...running(), stepBase: 3 }; // « Continuer »: numbered after the first steps
  P.applyStepPending(cont, { type: "step_pending", index: 1, tool: "run_python", chars: 10 });
  assert.equal(cont.pending.index, 4);
});

test("shown until the step starts, the answer writes, the turn ends or the news stops", () => {
  const P = load("fr");
  const turn = running();
  P.applyStepPending(turn, { type: "step_pending", index: 2, tool: "make_slides", chars: 300 }, 1000);
  turn.steps = [{ index: 0, status: "done" }, { index: 1, status: "done" }];
  assert.ok(P.pendingNow(turn, 1500));
  assert.equal(P.pendingNow(turn, 1000 + P.PENDING_STALE_MS + 1), null);
  assert.equal(P.pendingNow({ ...turn, steps: [...turn.steps, { index: 2, status: "running" }] }, 1500), null);
  assert.equal(P.pendingNow({ ...turn, text: "Voici" }, 1500), null);
  assert.equal(P.pendingNow({ ...turn, status: "done" }, 1500), null);
});

test("the size, FR and EN, and nothing for an empty one", () => {
  assert.equal(plain(load("fr").pendingText({ chars: 1240 })), "1 240 caractères écrits");
  assert.equal(load("en").pendingText({ chars: 1240 }), "1,240 characters written");
  assert.equal(load("fr").pendingText({ chars: 0 }), "");
});

test("both languages have the words, and each family of tools its own live label", () => {
  for (const lang of ["fr", "en"]) {
    assert.ok(STRINGS[lang]["live.pending.chars"].includes("{n}"));
    for (const tool of ["make_document", "make_slides", "draft_email", "run_python", "make_sheet"])
      assert.ok(STRINGS[lang][`live.${tool}`], `${lang} live.${tool}`);
  }
});
