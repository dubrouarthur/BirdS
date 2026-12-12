// Device-local answers must never cross accounts. Each write is guarded by both a revision and a deletion epoch.
import assert from "node:assert/strict";
import { test } from "node:test";

import * as P from "../../birds/web/static/academy/js/progress.js";
import { ProgressSync } from "../../birds/web/static/academy/js/sync.js";

const history = "decouvrir.histoire", idea = "decouvrir.une-idee";
const guest = { signed_in: false, enabled: true };
const user = account => ({ signed_in: true, account, rev: 0, epoch: 0, progress: P.shared(P.empty()) });
const memory = () => {
  const values = new Map();
  return { get: k => values.get(k), set: (k, v) => v === null ? values.delete(k) : values.set(k, v) };
};
const receipt = iat => `${Buffer.from(JSON.stringify({ iat })).toString("base64url")}.${"z".repeat(22)}`;

function fixture() {
  const env = { current: user("alice"), writes: [] };
  env.device = (kv = memory()) => new ProgressSync(kv, () => {}, async (url, method, data) => {
    assert.equal(url, "/api/academy/progress");
    const body = env.current;
    if (env.failure) return { status: env.failure };
    if (method) {
      env.writes.push(data);
      if (env.hold) await env.hold;
      if (!body.signed_in) return { status: 401 };
      if (body.account !== data.account) return { status: 403 };
      if (body.rev !== data.rev || body.epoch !== data.epoch) return { status: 409, body };
      body.rev++;
      if (method === "PUT") body.progress = data.progress;
      else {
        assert.equal(method, "DELETE");
        body.epoch++;
        body.progress = P.shared(P.empty());
      }
      if (env.expired) body.progress.receipts = {};
    }
    return { status: 200, body: structuredClone(body) };
  });
  return env;
}

test("a guest is not imported until requested, detailed checks, certificates and pledges never sync", async () => {
  const env = fixture(), kv = memory(), first = env.device(kv), second = env.device();
  first.progress.seen[idea] = 100;
  first.progress.check[idea] = [1, 0];
  first.progress.cert = receipt(8);
  first.progress.pledges.push("sobriete");
  await first.save();
  await first.refresh();
  assert(first.hasGuest);
  assert.deepEqual(first.progress, P.empty());
  assert.equal(env.writes.length, 0);
  assert(await first.importGuest());
  assert.deepEqual(P.read(kv), P.empty());
  assert.deepEqual(env.current.progress, { v: 1, seen: { [idea]: 100 }, done: [idea], receipts: {}, exam: "" });
  await second.refresh();
  assert(P.completed(second.progress, idea));
  assert.deepEqual(second.progress.check, {});
  assert.equal(second.progress.cert, "");
  assert.deepEqual(second.progress.pledges, []);
  const returning = env.device(kv);
  assert.deepEqual(returning.progress, P.empty());
  await returning.refresh();
  assert.equal(returning.progress.cert, receipt(8));
  assert.deepEqual(returning.progress.check[idea], [1, 0]);
});

test("same-epoch 409 merges timestamps, passed quizzes and completed lessons, then retries once", async () => {
  const env = fixture(), a = env.device(), b = env.device();
  await Promise.all([a.refresh(), b.refresh()]);
  a.progress.seen[idea] = 42;
  a.progress.check[idea] = [0];
  a.progress.receipts.decouvrir = receipt(10);
  b.progress.seen[idea] = 21;
  b.progress.seen[history] = 50;
  b.progress.receipts.decouvrir = receipt(5);
  b.progress.receipts.langage = receipt(11);
  await a.save();
  await b.save();
  assert.equal(env.writes.length, 3);
  assert.deepEqual(env.current.progress, { v: 1, seen: { [idea]: 42, [history]: 50 }, done: [idea],
    receipts: { decouvrir: receipt(10), langage: receipt(11) }, exam: "" });
  assert.equal(b.pending, false);
  assert.deepEqual(b.progress.check, {});
  env.expired = true;
  await b.save();
  assert.deepEqual(b.progress.receipts, {});
  await b.save();
  assert.deepEqual(env.writes.at(-1).progress.receipts, {}, "expired receipts stay gone");
});

test("an edit in flight and a queued account check both complete without losing the latest change", async () => {
  const env = fixture(), a = env.device();
  await a.refresh();
  let unblock;
  env.hold = new Promise(resolve => { unblock = resolve; });
  a.progress.seen[idea] = 12;
  const first = a.save();
  const after = a.refresh();
  a.progress.check[idea] = [1, 1];
  await a.save();
  unblock();
  await Promise.all([first, after]);
  assert.deepEqual(env.current.progress.done, [idea]);
  assert.equal(a.pending || a.busy, false);
});

test("a delete on another device wins over offline edits and late requests, including private data", async () => {
  const env = fixture(), kv = memory(), a = env.device(kv), b = env.device(), stale = env.device();
  await Promise.all([a.refresh(), b.refresh(), stale.refresh()]);
  env.failure = 503;
  a.progress.seen[idea] = 10;
  a.progress.cert = receipt(1);
  await a.save();
  assert(a.offline && a.pending);
  env.failure = null;
  assert(await b.reset());
  const returning = env.device(kv);
  await returning.refresh();
  assert.deepEqual(returning.progress, P.empty());
  stale.progress.seen[history] = 90;
  await stale.save();
  assert.deepEqual(stale.progress, P.empty());
  assert.equal(env.current.rev, 1);
  assert.deepEqual(env.current.progress, P.shared(P.empty()));
});

test("401 and 403 do not attach unsent work to a guest or another account, reload resumes only the owner", async () => {
  const env = fixture(), kv = memory(), a = env.device(kv), alice = env.current;
  await a.refresh();
  a.progress.seen[idea] = 100;
  env.current = user("bob");
  await a.save();
  assert.equal(a.session.account, "bob");
  assert.deepEqual(a.progress, P.empty());
  assert.deepEqual(env.current.progress, P.shared(P.empty()));
  a.progress.seen[history] = 80;
  env.current = guest;
  await a.save();
  assert.equal(a.session, null);
  assert.deepEqual(P.read(kv), P.empty());
  env.current = alice;
  await env.device(kv).refresh();
  assert.deepEqual(alice.progress.seen, { [idea]: 100 });
});

test("failed erasure, blocked storage and unconfirmed transfer never report success", async () => {
  const env = fixture(), kv = memory(), a = env.device(kv);
  a.progress.seen[idea] = 100;
  await a.save();
  await a.refresh();
  env.failure = 503;
  assert.equal(await a.importGuest(), false);
  assert(a.hasGuest);
  assert.equal(await a.reset(), false);
  assert.equal(a.progress.seen[idea], 100);
  env.failure = null;
  env.current.rev++;
  assert.equal(await a.reset(), false, "do not erase unseen changes from a competing device");
  assert.equal(env.current.epoch, 0);
  const blocked = env.device({ get() { throw Error(); }, set() { throw Error(); } });
  assert.equal(await blocked.reset(), false);
  await blocked.save();
  assert(blocked.localError);
});
