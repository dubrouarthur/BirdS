// Errors and waits (audit « errors-waits », 02/12/2026): words already shown are never lost, a plain turn never
// gets a team chip after a reload, error sentences never send the visitor to settings they do not have.
// Run: node --test tests/js/*.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import { STRINGS, makeT } from "../../birds/web/static/i18n.js";
import {
  CUT_REASONS,
  continuable,
  droppedTurn,
  errorText,
  keepPartial,
} from "../../birds/web/static/errors.js";

const T = { fr: makeT(() => "fr"), en: makeT(() => "en") };

test("a plain running turn saved on reload gets no crew (no « Mode Agent activé » chip)", () => {
  const plain = { id: "a", role: "assistant", status: "running", steps: [], text: "" };
  const out = droppedTurn(plain, "Connexion interrompue.");
  assert.equal(out.status, "error");
  assert.equal(out.error.code, "dropped");
  assert.ok(!("crew" in out), "no crew key on a turn that never had a team");
  // a team turn keeps its state, marked as dropped
  const team = { ...plain, crew: { next: "slice-2", checkpoint: "x" } };
  const t2 = droppedTurn(team, "…");
  assert.equal(t2.crew.next, "");
  assert.deepEqual(t2.crew.done, { ok: false, dropped: true, caveats: [] });
  assert.equal(t2.crew.checkpoint, "x");
});

test("the words streamed before a reload are kept as an interrupted, continuable answer", () => {
  const out = droppedTurn({ role: "assistant", status: "running", steps: [], text: "Voici les trois points" }, "…");
  assert.equal(out.answer.content, "Voici les trois points");
  assert.equal(out.answer.stop_reason, "interrupted");
  assert.ok(continuable(out));
});

test("a connection lost or a server failure mid-answer keeps the text; Stop keeps it as « stopped »", () => {
  const failed = keepPartial({ status: "error", text: "Premier point : la trésorerie" });
  assert.equal(failed.answer.stop_reason, "interrupted");
  assert.ok(continuable(failed) && CUT_REASONS.has("interrupted"));
  const stopped = keepPartial({ status: "stopped", text: "Début" });
  assert.equal(stopped.answer.stop_reason, "stopped");
  assert.ok(!continuable(stopped), "Stop has its own row (« Continuer » there)");
  // nothing written, or an answer already there: unchanged
  assert.equal(keepPartial({ status: "error", text: "  " }).answer, undefined);
  const done = { status: "error", text: "x", answer: { content: "y", stop_reason: "answer" } };
  assert.equal(keepPartial(done).answer.content, "y");
  assert.equal(keepPartial({ status: "running", text: "x" }).answer, undefined);
});

test("an answer cut by the time budget or the length limit is continuable and sent as interrupted", () => {
  for (const r of ["timeout", "length", "interrupted"]) {
    assert.ok(continuable({ answer: { content: "abc", stop_reason: r } }), r);
    assert.ok(CUT_REASONS.has(r), r);
  }
  assert.ok(!continuable({ answer: { content: "abc", stop_reason: "answer" } }));
  assert.ok(!continuable({ answer: { content: "", stop_reason: "timeout" } }));
});

test("hosted errors never send the visitor to settings nor blame the request; own server keeps its hint", () => {
  for (const lang of ["fr", "en"]) {
    const t = T[lang];
    for (const code of ["timeout", "some_unmapped_code"]) {
      const hosted = errorText(code, t, "server");
      assert.ok(!/réglages|settings|simplif/i.test(hosted), `${lang} ${code}: ${hosted}`);
      assert.ok(/conservé|kept/.test(hosted), `${lang} ${code}: the message is kept`);
    }
    assert.ok(/réglages|settings/.test(errorText("some_unmapped_code", t, "user")));
    assert.ok(!/simplif/i.test(errorText("timeout", t, "user")), "a timeout never blames the request");
    assert.equal(errorText("timeout", t), errorText("timeout", t, "user")); // no mode: as before
  }
});

test("the new sentences exist in FR and EN, calm and without harness jargon", () => {
  const keys = ["turn.cut", "live.checking", "retry.failed", "retry.again", "retry.ask", "retry.ask.prompt",
    "error.generic.hosted", "error.timeout.hosted", "turn.looped"]; // prettier-ignore
  for (const lang of ["fr", "en"])
    for (const k of keys) {
      const s = STRINGS[lang][k];
      assert.ok(typeof s === "string" && s.trim(), `${lang}: ${k}`);
      assert.ok(!/gaspill|waste|\{error\}|limites fixées|reformul|rephrase/i.test(s), `${lang}: ${k}: ${s}`);
    }
});
