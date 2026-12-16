// The daily quota without an account, page side (quota-data.js, quota-i18n.js): thresholds, singular and plural,
// the reset's hour, the 429's headers, FR/EN parity. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { FRIENDLY_ERRORS, errorText } from "../../birds/web/static/errors.js";
import { STRINGS } from "../../birds/web/static/i18n.js";
import * as Q from "../../birds/web/static/quota-data.js";
import { QUOTA_STRINGS } from "../../birds/web/static/quota-i18n.js";

test("monthly holds use only full server readings for the active account and mode", () => {
  const health = { monthly_tracking:true }, owner = "a@example.test";
  const value = { month:"2026-12", percent:100 };
  const receipt = { owner, value };
  const held = (r, h = health) => Q.monthlyBlocked(h, "server", owner, r);
  assert.equal(held(receipt), true);
  for (const mode of ["demo","local","user"]) assert.equal(Q.monthlyBlocked(health,mode,owner,receipt), false);
  for (const r of [null, {owner}, {owner:"b@example.test",value}, {owner,value:{percent:100}},
    {owner,value:{...value,percent:99.99}}]) assert.equal(held(r), false);
  assert.equal(held(receipt,{...health,bird_local:true}), false);
  assert.equal(held(receipt,{}), false);
  const managed = { cloud_usage:value };
  assert.equal(held(null,managed), true);
  assert.equal(held({owner,base:value,value:{...value,percent:10}},managed), false);
  assert.equal(held({owner,base:value,value}, {cloud_usage:{...value,percent:40}}), false);
  assert.equal(Q.monthlyBlocked(managed,"server",null,null), false);
  assert.equal(errorText("monthly_limit_reached", key => key, "server"),"md.limit");
});

const NOW = Date.UTC(2026, 10, 30, 11, 0, 0); // 12:00 in Paris
const MIDNIGHT = Date.UTC(2026, 10, 30, 23, 0, 0) / 1000; // midnight in Paris, epoch seconds
const raw = (left, over = {}) => ({
  messages: { limit: 50, remaining: left },
  agent: { limit: 5, remaining: 5 },
  warn_at: 5,
  reset_at: MIDNIGHT,
  reset_in: 43200,
  ...over,
});

test("the signed-out profile never reuses a member's quota", () => {
  assert.equal(Q.quotaState(raw(3, { tier: "anon" }), NOW).visitor, true);
  assert.equal(Q.quotaState(raw(3, { tier: "anon", plan: { id: "anon", tier: "anon", access: { chat: true } } }), NOW).visitor, true);
  for (const q of [raw(3), raw(3, { tier: "free" }), raw(3, { tier: "pro" }), raw(3, { tier: "anon", plan: {} })])
    assert.equal(Q.quotaState(q, NOW).visitor, false);
});

test("unlimited use has an actual count but never stops chat or agent mode", () => {
  const unlimited = { limit: 0, remaining: null, used: 123 };
  for (const q of [raw(5, { agent: unlimited }), raw(5, { messages: unlimited, agent: unlimited })]) {
    assert.equal(Q.quotaBlocks(Q.quotaState(q, NOW)), null);
    assert.equal(Q.agentSpent(Q.quotaState(q, NOW)), false);
  }
});

test("no quota object, no quota: the demo, Bird local, a deployment without caps", () => {
  for (const v of [null, undefined, "x", {}, { messages: null, agent: null }, { messages: { limit: 0, remaining: 0 } }])
    assert.equal(Q.quotaState(v, NOW), null);
  assert.equal(Q.quotaBlocks(null), null);
  assert.equal(Q.leftLine(null), null);
  assert.equal(Q.agentSpent(null), false);
  assert.equal(Q.quotaDue(null, NOW), false);
});

test("the state keeps the caps, what is left and the reset", () => {
  const q = Q.quotaState(raw(38), NOW);
  assert.deepEqual(q.messages, { limit: 50, remaining: 38 });
  assert.deepEqual(q.agent, { limit: 5, remaining: 5 });
  assert.equal(q.warnAt, 5);
  assert.equal(q.resetAt, MIDNIGHT * 1000);
  assert.equal(q.dueAt, NOW + 43200_000);
  assert.equal(q.stop, null);
  // only an agent cap: messages are free
  const a = Q.quotaState(raw(0, { messages: null, agent: { limit: 5, remaining: 0 } }), NOW);
  assert.equal(a.messages, null);
  assert.equal(Q.quotaBlocks(a), null);
  assert.equal(Q.agentSpent(a), true);
  // odd values never break the page
  assert.deepEqual(Q.quotaState(raw(99), NOW).messages, { limit: 50, remaining: 50 });
  assert.equal(Q.quotaState(raw(-1), NOW).messages, null);
});

test("nothing far from the limit, a line when close, singular and plural", () => {
  assert.equal(Q.leftLine(Q.quotaState(raw(38), NOW)), null);
  assert.equal(Q.leftLine(Q.quotaState(raw(6), NOW)), null);
  assert.deepEqual(Q.leftLine(Q.quotaState(raw(5), NOW)), { key: "quota.left.many", n: 5 });
  assert.deepEqual(Q.leftLine(Q.quotaState(raw(2), NOW)), { key: "quota.left.many", n: 2 });
  assert.deepEqual(Q.leftLine(Q.quotaState(raw(1), NOW)), { key: "quota.left.one", n: 1 });
  assert.equal(Q.leftLine(Q.quotaState(raw(0), NOW)), null); // the card speaks then
});

test("what blocks a message: the message cap or the address cap, never the agent cap", () => {
  assert.equal(Q.quotaBlocks(Q.quotaState(raw(1), NOW)), null);
  assert.equal(Q.quotaBlocks(Q.quotaState(raw(0), NOW)), "messages");
  assert.equal(Q.quotaBlocks(Q.quotaState(raw(30), NOW, "address")), "address");
  assert.equal(Q.quotaBlocks(Q.quotaState(raw(30, { scope: "address" }), NOW)), "address");
  const agent = Q.quotaState(raw(30, { scope: "agent", agent: { limit: 5, remaining: 0 } }), NOW);
  assert.equal(agent.stop, "agent");
  assert.equal(Q.quotaBlocks(agent), null);
  assert.equal(Q.agentSpent(agent), true);
  assert.equal(Q.quotaState(raw(30, { scope: "nonsense" }), NOW).stop, null);
});

const guest = (left, over = {}) => ({
  credits: { limit: 20_000, remaining: left, warn_at: 10_000 },
  messages: null,
  agent: { limit: 2, remaining: 2 },
  warn_at: 0,
  reset_at: MIDNIGHT,
  reset_in: 43200,
  tier: "anon",
  ...over,
});

test("a visitor's day is in credits: a share when close, the card when used up, never a number of messages", () => {
  const q = Q.quotaState(guest(20_000), NOW);
  assert.deepEqual(q.credits, { limit: 20_000, remaining: 20_000 });
  assert.equal(q.messages, null);
  assert.equal(q.visitor, true);
  assert.equal(Q.quotaBlocks(q), null);
  assert.equal(Q.leftLine(q), null); // nothing used yet
  assert.equal(Q.leftLine(Q.quotaState(guest(14_960), NOW)), null); // one short exchange: still far
  assert.deepEqual(Q.leftLine(Q.quotaState(guest(10_000), NOW)), { key: "quota.left.credits", n: 50, credits: true });
  assert.deepEqual(Q.leftLine(Q.quotaState(guest(4_880), NOW)), { key: "quota.left.credits", n: 24, credits: true });
  assert.equal(Q.leftLine(Q.quotaState(guest(120), NOW)).n, 1); // something is left: never « 0 % »
  const spent = Q.quotaState(guest(0), NOW);
  assert.equal(Q.quotaBlocks(spent), "credits");
  assert.equal(Q.leftLine(spent), null); // the card speaks then
  assert.equal(Q.creditsLeft(spent), 0);
  assert.equal(Q.quotaState(guest(0, { scope: "credits" }), NOW).stop, "credits");
  assert.equal(Q.quotaBlocks(Q.quotaState(guest(9_000, { scope: "address" }), NOW)), "address");
  // only credits (no agent cap, no profile): still a quota
  assert.ok(Q.quotaState({ credits: { limit: 20_000, remaining: 5 }, reset_in: 60 }, NOW));
  for (const lang of ["fr", "en"]) {
    for (const key of ["quota.left.credits", "quota.body", "quota.body.address", "quota.back"]) {
      assert.match(QUOTA_STRINGS[lang][key], /crédits|credits/, `${lang} ${key}`);
      assert.doesNotMatch(QUOTA_STRINGS[lang][key], /messages?\b/i, `${lang} ${key}`);
    }
  }
  assert.equal(QUOTA_STRINGS.fr["quota.left.credits"].replace("{n}", 24), "Encore 24 % de vos crédits du jour.");
});

test("the state is asked again once the day is over, on this device's own clock", () => {
  const q = Q.quotaState(raw(0), NOW);
  assert.equal(Q.quotaDue(q, NOW + 43199_000), false);
  assert.equal(Q.quotaDue(q, NOW + 43200_000), true);
  // a device clock a year off still waits reset_in, and still shows the server's instant
  const wrong = Q.quotaState(raw(0), NOW + 365 * 86400_000);
  assert.equal(wrong.dueAt - (NOW + 365 * 86400_000), 43200_000);
  assert.equal(wrong.resetAt, MIDNIGHT * 1000);
});

test("the reset's hour is said in the visitor's zone: midnight in Paris, 18:00 in New York", () => {
  assert.deepEqual(Q.resetWhen(MIDNIGHT * 1000, "fr", "Europe/Paris"), { key: "quota.when.midnight" });
  assert.deepEqual(Q.resetWhen(MIDNIGHT * 1000, "en", "Europe/Paris"), { key: "quota.when.midnight" });
  assert.deepEqual(Q.resetWhen(MIDNIGHT * 1000, "fr", "America/New_York"), { key: "quota.when.time", time: "18\u00a0h" });
  // half-hour zones keep their minutes, the French way
  assert.deepEqual(Q.resetWhen(MIDNIGHT * 1000, "fr", "Asia/Kolkata"), { key: "quota.when.time", time: "4\u00a0h\u00a030" });
  assert.deepEqual(Q.resetWhen(MIDNIGHT * 1000, "en", "Asia/Kolkata"), { key: "quota.when.time", time: "04:30" });
  assert.ok(Q.resetWhen(MIDNIGHT * 1000, "fr").key.startsWith("quota.when.")); // the device's zone by default
});

test("a 429 whose body was lost is still read from its headers", () => {
  const headers = { "ratelimit-limit": "50", "ratelimit-remaining": "0", "ratelimit-reset": "21540", "retry-after": "21540" };
  const q = Q.quotaFromHeaders((name) => headers[name], NOW, "messages"); // an account's daily cap
  assert.deepEqual(q.messages, { limit: 50, remaining: 0 });
  assert.equal(q.dueAt, NOW + 21540_000);
  assert.equal(Q.quotaBlocks(q), "messages");
  const visitor = Q.quotaFromHeaders((name) => ({ ...headers, "ratelimit-limit": "20000" })[name], NOW);
  assert.deepEqual(visitor.credits, { limit: 20_000, remaining: 0 }); // a visitor's headers count micro-credits
  assert.equal(visitor.messages, null);
  assert.equal(Q.quotaBlocks(visitor), "credits");
  assert.equal(Q.quotaFromHeaders(() => null, NOW), null); // a 429 of the per-minute limit has none
  assert.equal(Q.quotaFromHeaders((n) => ({ "retry-after": "30" })[n], NOW), null);
});

test("French first, English parity, calm words", () => {
  assert.deepEqual(Object.keys(QUOTA_STRINGS.fr).sort(), Object.keys(QUOTA_STRINGS.en).sort());
  for (const lang of ["fr", "en"]) {
    for (const [key, text] of Object.entries(QUOTA_STRINGS[lang])) {
      assert.ok(key.startsWith("quota."), key);
      assert.ok(text.trim().length > 3, key);
      assert.ok(!/désolé|sorry|malheureusement|unfortunately|trop de|too many|abus|abuse|!/i.test(text), `${lang} ${key}`);
      assert.ok(!(key in STRINGS[lang]) || STRINGS[lang][key] === text, key);
    }
    assert.deepEqual(QUOTA_STRINGS[lang]["quota.body"].match(/\{\w+\}/g), ["{when}"]); // no figure: credits, when
    for (const text of Object.values(QUOTA_STRINGS[lang])) // a limit is never said as a number of messages
      assert.doesNotMatch(text, /\{n\} messages|\d+ messages?\b|messages (par jour|a day)/i);
    assert.ok(STRINGS[lang]["error.quota_reached"], lang);
  }
  assert.equal(QUOTA_STRINGS.fr["quota.left.many"], "Vous approchez de la limite du jour.");
  assert.ok(FRIENDLY_ERRORS.has("quota_reached"));
  assert.equal(errorText("quota_reached", (k) => STRINGS.fr[k] || k), "Limite du jour atteinte.");
});

test("at the limit the return time is said once, in the card: the line under the box never repeats it", async () => {
  // audit 03/12/2026: « Ils reviennent à minuit » in the card right above « Bird en ligne revient à minuit »
  for (const lang of ["fr", "en"]) {
    assert.ok(QUOTA_STRINGS[lang]["quota.body"].includes("{when}"), `${lang}: the card says when`);
    assert.ok(!QUOTA_STRINGS[lang]["quota.dock.kept"].includes("{when}"), `${lang}: the kept line does not`);
    assert.equal(QUOTA_STRINGS[lang]["quota.dock.kept"], QUOTA_STRINGS[lang]["quota.kept"]);
  }
  const { readFile } = await import("node:fs/promises");
  const src = await readFile(new URL("../../birds/web/static/quota.js", import.meta.url), "utf8");
  const dock = src.slice(src.indexOf("// --- the line under the message box"));
  assert.ok(!/t\("quota\.dock"/.test(dock), "the dock line never uses the timed « quota.dock »");
});

