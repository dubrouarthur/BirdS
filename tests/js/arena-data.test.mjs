// « Comparer les modèles » (birds/web/static/arena-data.js): which models, the request, the stream, the figures.
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  ARENA_MAX_CHARS,
  applyArena,
  arenaBody,
  arenaOffered,
  arenaPair,
  cloudPair,
  arenaVerdict,
  newSide,
  noticeText,
  sideFigures,
  sseFrames,
} from "../../birds/web/static/arena-data.js";

const HEALTH = {
  models: [
    { id: "bird-s-4b", label: "Bird S 4B", available: true, description: { fr: "Léger", en: "Light" } },
    { id: "bird-35b", label: "Bird 35B", available: true, default: true, description: { fr: "Grand", en: "Large" } },
  ],
};

test("Cloud Arena never substitutes a model or runs against stale, exhausted or unknown offers", () => {
  const cloud_usage = { month: "2026-12", percent: 42, version: 3, simulation: true };
  const h = { ...HEALTH, model_choice: true, cloud_usage };
  const ids = h.models.map(m => m.id);
  assert.deepEqual(cloudPair(h, 3, ids).map(m => m.id), ids);
  for (const pair of [[], [ids[0]], ["", ids[1]], [ids[0], ids[0]], [ids[0], "unknown"]])
    assert.deepEqual(cloudPair(h, 3, pair), []);
  assert.deepEqual(cloudPair(h, 2, ids), []);
  for (const patch of [{ model_choice: false }, { cloud_usage: { unavailable: true } },
    { cloud_usage: { ...cloud_usage, percent: 100 } }, { models: [h.models[0], { ...h.models[1], available: false }] }])
    assert.deepEqual(cloudPair({ ...h, ...patch }, 3, ids), []);
});

test("the Arena is offered with two hosted models, never in the demo or with one model", () => {
  assert.equal(arenaOffered(HEALTH, "server"), true);
  assert.equal(arenaOffered(HEALTH, "local"), true);
  assert.equal(arenaOffered(HEALTH, "demo"), false);
  assert.equal(arenaOffered({ models: [HEALTH.models[0]] }, "server"), false);
  assert.equal(arenaOffered({}, "server"), false);
});

test("the model in use goes left, the other right; one that cannot answer says why", () => {
  const [a, b] = arenaPair(HEALTH, "bird-35b", "fr");
  assert.deepEqual([a.id, b.id], ["bird-35b", "bird-s-4b"]);
  assert.equal(arenaPair(HEALTH, "bird-s-4b")[0].id, "bird-s-4b");
  const paused = { models: [HEALTH.models[0], { ...HEALTH.models[1], available: false, reason_text: { fr: "En pause", en: "Paused" } }] };
  const [x, y] = arenaPair(paused, "bird-35b", "en");
  assert.equal(x.id, "bird-s-4b", "an available model goes first");
  assert.deepEqual([y.id, y.available, y.reason], ["bird-35b", false, "Paused"]);
  assert.deepEqual(arenaPair({ models: [HEALTH.models[0]] }, "bird-s-4b"), []);
});

test("each side is a temporary chat of one message, the same reasoning on both", () => {
  const body = arenaBody("x".repeat(ARENA_MAX_CHARS + 10), "bird-35b", { lang: "en", reflexion: "faucon", tz: "Europe/Paris" });
  assert.equal(body.messages.length, 1);
  assert.equal(body.messages[0].content.length, ARENA_MAX_CHARS);
  assert.deepEqual([body.temporary, body.model, body.lang, body.reflexion, body.agent, body.tz, body.thinking],
    [true, "bird-35b", "en", "faucon", "off", "Europe/Paris", true]);
  assert.equal("tz" in arenaBody("a", "bird-s-4b"), false);
  assert.equal(arenaBody("a", "bird-s-4b", { thinking: false }).thinking, false);
});

test("SSE frames: whole events out, the rest kept, heartbeats and broken frames skipped", () => {
  const { events, rest } = sseFrames('data: {"type":"delta","content":"Bon"}\n\n: ping\n\ndata: nope\n\ndata: {"type":"del');
  assert.deepEqual(events, [{ type: "delta", content: "Bon" }]);
  assert.equal(rest, 'data: {"type":"del');
  assert.deepEqual(sseFrames(`${rest}ta","content":"jour"}\n\n`).events, [{ type: "delta", content: "jour" }]);
});

test("a side's stream: thinking, steps, text, answer, usage, notice and the end", () => {
  const side = newSide({ id: "bird-35b", label: "Bird 35B", available: true });
  side.status = "running";
  for (const ev of [
    { type: "reasoning_live", start: true },
    { type: "thought", at: 0, content: "Je cherche.", seconds: 1.24 },
    { type: "step", index: 0, status: "running" },
    { type: "step", index: 0, status: "done" },
    { type: "thought", at: 1, content: "J'ai lu.", seconds: 0.5 },
    { type: "delta", content: "Bonjour" },
    { type: "delta_reset", why: "check" },
    { type: "delta", content: "Bonjour à vous" },
    { type: "answer", content: "Bonjour à vous." },
    { type: "usage", seconds: 4, completion_tokens: 200, prompt_tokens: 900, energy_wh: 0.12, energy_kind: "estimated", model_id: "bird-35b" },
    { type: "notice", message: { fr: "Bird S 4B répond", en: "Bird S 4B answers" } },
    { type: "final" },
  ])
    assert.equal(applyArena(side, ev, 1000), true);
  assert.equal(applyArena(side, { type: "plan" }), false);
  assert.deepEqual([side.status, side.answer, side.text, side.steps, side.thought_s, side.ended], ["done", "Bonjour à vous.", "", 1, 1.7, 1000]);
  assert.equal(noticeText(side, "en"), "Bird S 4B answers");
  assert.deepEqual(sideFigures(side), [
    { key: "time", value: 4 },
    { key: "tokens", value: 200, estimated: false },
    { key: "speed", value: 50 },
    { key: "energy", value: 0.12, kind: "estimated" },
  ]);
  const failed = newSide({ id: "bird-s-4b", label: "Bird S 4B", available: true });
  failed.status = "running";
  applyArena(failed, { type: "error", code: "waking", message: "Le modèle démarre." }, 5);
  assert.deepEqual([failed.status, failed.error], ["error", "Le modèle démarre."]);
  assert.equal(newSide({ id: "x", label: "X", available: false, reason: "En pause" }).status, "off");
});

test("figures only from the server; a winner only when both said it", () => {
  const side = (usage) => ({ usage: usage && { seconds: null, completion_tokens: null, energy_wh: null, energy_kind: null, tokens_kind: "counted", ...usage } });
  assert.deepEqual(sideFigures(side(null)), []);
  assert.deepEqual(sideFigures(side({ seconds: 2 })), [{ key: "time", value: 2 }], "no tokens, no speed, no energy");
  assert.deepEqual(sideFigures(side({ energy_wh: 0.1 })), [], "an energy of unknown kind is never shown");
  assert.equal(sideFigures(side({ completion_tokens: 10, tokens_kind: "estimated" }))[0].estimated, true);
  const a = side({ seconds: 2, energy_wh: 0.3, energy_kind: "estimated" });
  const b = side({ seconds: 5, energy_wh: 0.1, energy_kind: "estimated" });
  assert.deepEqual(arenaVerdict(a, b), { faster: 0, lighter: 1 });
  assert.deepEqual(arenaVerdict(a, side({ seconds: 2 })), { faster: null, lighter: null });
});

test("a terminal marker alone never promotes a partial, empty, stopped or failed answer in Arena", () => {
  for (const type of ["final", "done"]) {
    const fresh = () => ({ ...newSide(HEALTH.models[0]), status: "running" });
    const partial = fresh();
    applyArena(partial, { type: "delta", content: "Début" });
    applyArena(partial, { type: "answer", content: "  " });
    applyArena(partial, { type });
    assert.deepEqual([partial.status, partial.text], ["error", "Début"]);
    const stopped = { ...fresh(), status: "stopped" };
    applyArena(stopped, { type });
    assert.equal(stopped.status, "stopped");
    const failed = fresh();
    applyArena(failed, { type: "error", message: "En pause" });
    applyArena(failed, { type });
    assert.deepEqual([failed.status, failed.error], ["error", "En pause"]);
    const cut = fresh();
    applyArena(cut, { type: "answer", content: "Début", stop_reason: "length" });
    applyArena(cut, { type });
    assert.deepEqual([cut.status, cut.answer], ["stopped", "Début"]);
    const complete = fresh();
    applyArena(complete, { type: "answer", content: "Fin." });
    applyArena(complete, { type });
    assert.equal(complete.status, "done");
  }
});


test("extensions never enter automatic comparisons and require the current tracking catalogue", () => {
  const model = { id: "ext-test", label: "Custom Model", available: true };
  const h = { model_choice: true, monthly_tracking: true, catalog_version: 4, models: [HEALTH.models[0], model] };
  const ids = h.models.map(m => m.id);
  assert.deepEqual(arenaPair(h, model.id), []);
  assert.deepEqual(cloudPair(h, 4, ids).map(m => m.id), ids);
  assert.deepEqual(cloudPair(h, 3, ids), []);
  assert.deepEqual(cloudPair({ ...h, models: [HEALTH.models[0]] }, 4, ids), []);
});
