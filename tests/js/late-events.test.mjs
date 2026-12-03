// The events that come after « final » (app.js readLate), run from the real source with stubbed neighbours: a late
// quota ticket (a mission given back) is posted, the top bar's footprint is redrawn without a ReferenceError
// (views.js is loaded on demand), and the stream is read until « done ». Audit of the chat systems, P1.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const APP = readFileSync(new URL("../../birds/web/static/app.js", import.meta.url), "utf8");
const SRC = APP.slice(APP.indexOf("async function readLate("), APP.indexOf("/** The turn's receipt in the local ledger"));

function load(deps) {
  // eslint-disable-next-line no-new-func
  const make = new Function(...Object.keys(deps), `${SRC}\nreturn readLate;`);
  return make(...Object.values(deps));
}

async function* stream(list) {
  for (const e of list) yield e;
}

function harness(V) {
  const calls = { quota: [], handled: [], chip: [], saved: 0 };
  const conv = { turns: [] };
  const deps = {
    state: { late: null, conv },
    V,
    handleEvent: (_t, e) => calls.handled.push(e.type),
    quotaEvent: (e) => calls.quota.push(e),
    syncFootprintChip: (x) => calls.chip.push(x),
    countUsage: () => {},
    saveConv: () => (calls.saved += 1),
    updateTurn: () => {},
    FU: { chipsWaiting: new Set() },
  };
  return { calls, conv, readLate: load(deps) };
}

test("a quota ticket after « final » is posted, then the stream is read until « done »", async () => {
  const V = { totals: (u) => ({ n: u.length }), convUsages: () => [1, 2] };
  const { calls, conv, readLate } = harness(V);
  const ticket = { type: "quota", ticket: "t1", quota: { agent: { limit: 1, remaining: 1 } } };
  const events = stream([{ type: "suggestions", items: [] }, ticket, { type: "usage" }, { type: "done" }, ticket]);
  await readLate({ mode: "server" }, conv, events, {}, () => {});
  assert.deepEqual(calls.quota, [ticket]); // once: nothing is read after « done »
  assert.deepEqual(calls.handled, ["suggestions", "usage"]);
  assert.equal(calls.saved, 1);
  assert.deepEqual(calls.chip.at(-1), { n: 2 }); // the footprint chip redrawn through views.js
});

test("a local turn never posts a server ticket; no views.js yet: no error", async () => {
  const { calls, conv, readLate } = harness(null);
  await readLate({ mode: "local" }, conv, stream([{ type: "quota", ticket: "x" }, { type: "usage" }, { type: "done" }]), {}, () => {});
  assert.deepEqual(calls.quota, []);
  assert.deepEqual(calls.chip, []);
});
