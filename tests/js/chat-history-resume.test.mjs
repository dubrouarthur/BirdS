// Exercise the real chat serialization and reconnect loop with a synthetic clock and streams.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { deviceOnly } from "../../birds/web/static/sync-data.js";

const app = readFileSync(new URL("../../birds/web/static/app.js", import.meta.url), "utf8");
const source = app.slice(app.indexOf("const RESUME_WAITS ="), app.indexOf("// Preserve deliveries across a second interruption.")) +
  app.slice(app.indexOf("function resumeTurn("), app.indexOf("async function prepareTurn("));

function fixture(statuses = [], hosted = true) {
  const member = { email: "member@example.test", owner: "one", history: true };
  const entry = { id: "c123", own: member.owner };
  const turn = { mode: "server", role: "assistant", id: "a1", status: "error", error: { code: "dropped" },
    resume: { id: "turn/one", n: 9, at: Date.now() } };
  const conv = { id: entry.id, cid: "engine-id", turns: [turn] };
  const calls = [], waits = [];
  const deps = {
    accountHistory: hosted, accountEmail: () => member.email, deviceOnly,
    wsp: { owner: () => member.owner, historyOn: () => member.history },
    pz: { isTemp: c => !!c.temp }, state: { conv, convs: [entry] },
    window: { setTimeout(fn, ms) { waits.push(ms); fn(); } },
    document: { dispatchEvent() {} }, navigator: { onLine: true },
    announce() {}, updateTurn() {}, t: x => x, requestHeaders: () => ({}),
    CU: {}, restoring: new WeakMap(), replays: new WeakMap(), kept: { replayFiles: f => f },
    runTurn(t, extra) { assert.equal(t, turn); assert.equal(extra.reattach, true); return read(); },
    async fetch(url, init) {
      calls.push({ url, method: init.method || "GET", body: init.body });
      const code = statuses.shift();
      if (typeof code === "function") return code(member);
      if (!code) throw new Error("offline");
      return new Response("data: {}", { status: code });
    },
  };
  const { chatBody, reattach, resumeTurn, canResume } = new Function(...Object.keys(deps), source +
    "\nreturn { chatBody, reattach, resumeTurn, canResume };")(...Object.values(deps));
  const read = () => reattach(conv, turn, new AbortController(), () => {});
  const payload = (extra, mode = turn.mode) =>
    JSON.parse(chatBody({ conversation_id: conv.cid, ...extra }, conv, mode));
  return { member, entry, turn, conv, calls, waits, read, payload, resumeTurn, canResume };
}

test("only account-owned hosted conversations carry history consent and the separate index id", () => {
  const { payload, member, entry, conv } = fixture();
  const initial = payload();
  assert.deepEqual(initial, { conversation_id: "engine-id", sync_history: true, history_id: "c123" });
  const excluded = body => {
    assert.ok(!("history_id" in body));
    assert.ok(!("sync_history" in body));
    assert.equal(body.conversation_id, "engine-id");
  };
  excluded(fixture([], false).payload());
  for (const mode of ["demo", "user", "local"]) excluded(payload({}, mode));
  excluded(payload({ temporary: true }));
  excluded(payload({ temp: true }));
  for (const [object, change] of [[member, { email: null }], [member, { history: false }],
    [member, { owner: "other" }], [entry, { device: true }], [entry, { own: undefined }],
    [conv, { temp: true }], [conv, { id: "deleted" }], [conv, { turns: [{ mode: "local" }] }]]) {
    const before = { ...object };
    Object.assign(object, change);
    excluded(payload(initial));
    Object.assign(object, before);
  }
});

test("two workers miss the same account turn before a successful read at the same cursor", async () => {
  const { read, calls, waits, turn } = fixture([404, 404, 200]);
  assert.equal((await read()).status, 200);
  assert.deepEqual(waits, [400, 1500, 4000]);
  assert.deepEqual(calls, Array(3).fill({
    method: "GET", url: "/api/chat/resume?turn=turn%2Fone&after=9", body: undefined,
  }));
  assert.ok(!turn.resume.gone);
});

test("a missing synced stream can still be resumed manually after all four attempts", async () => {
  for (const transient of [null, 503, 404]) {
    const { read, calls, waits, turn, canResume, resumeTurn } = fixture([404, transient, 404, 404, 200]);
    assert.equal(await read(), null);
    assert.ok(!turn.resume.gone);
    assert.equal(turn.resume.tries, transient === 404 ? 0 : 4);
    assert.deepEqual(waits, [400, 1500, 4000, 8000]);
    assert.equal(calls.length, 4);
    assert.equal(turn.resume.id, "turn/one");
    assert.ok(canResume(turn));
    const at = turn.resume.at;
    resumeTurn(turn);
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(turn.resume.at, at);
    assert.deepEqual(calls.at(-1), { method: "GET", url: "/api/chat/resume?turn=turn%2Fone&after=0", body: undefined });
    turn.resume.at -= 15 * 60 * 1000;
    assert.ok(!canResume(turn));
  }
});

test("guest and project checks retain their original bounds", async () => {
  for (const project of [false, true]) {
    const { read, member, turn, calls } = fixture([404, 404, 200]);
    if (project) turn.resume.project = true;
    else member.email = null;
    assert.equal(await read(), null);
    assert.equal(calls.length, project ? 1 : 2);
    assert.equal(turn.resume.gone, true);
  }
});

test("a change of account or consent during a GET prevents replay and further reads", async () => {
  for (const change of [{ history: false }, { owner: "another" }, { email: null }]) {
    const { read, calls, turn } = fixture([member => {
      Object.assign(member, change);
      return new Response("private result");
    }, 200]);
    assert.equal(await read(), null);
    assert.equal(calls.length, 1);
    assert.ok(!turn.resume.gone);
  }
});
