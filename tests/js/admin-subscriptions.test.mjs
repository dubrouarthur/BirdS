import assert from "node:assert/strict";
import { test } from "node:test";
import { assignable, planAccess, planId, priceCents, validatePlan } from "../../birds/web/admin/subscriptions.js";

const draft = Object.freeze({ id: "plus", name: "Bird Plus", tier: "pro", price_cents: null, messages: 300, agent: 30,
  status: "draft", members: 0, version: 0 });

test("monthly prices distinguish unspecified, zero and exact cents in both languages", () => {
  for (const [price, cents] of [[" ", null], ["0", 0], ["9.9", 990], [" 24,50 ", 2450], ["0,29", 29]]) {
    assert.equal(priceCents(price), cents);
    assert.equal(validatePlan({ ...draft, price_cents: cents }), null);
  }
  for (const value of ["9,009", "1.2.3", "-1", "1e2", " €", "100000.01", "99999999999999999"]) {
    assert.equal(validatePlan({ ...draft, price_cents: priceCents(value) }), "price");
  }
});

test("plan IDs are editable suggestions, base identifiers cannot be created twice", () => {
  assert.equal(planId("  🚀 Été en équipe!"), "ete_en_equipe");
  assert.equal(planId("x".repeat(25)), "x".repeat(24));
  for (const id of ["", "8bird", "école", "First", "x".repeat(25), "anon", "free", "pro"]) {
    assert.equal(validatePlan({ ...draft, id }), "id");
  }
  for (const name of ["\n", "a\u0000b", "x".repeat(51)]) assert.equal(validatePlan({ ...draft, name }), "name");
});

test("agent tasks count towards messages and zero disables an individual limit", () => {
  assert.equal(validatePlan({ ...draft, messages: 0, agent: 1000000 }), null);
  assert.equal(validatePlan({ ...draft, agent: 0 }), null);
  assert.equal(validatePlan({ ...draft, agent: 301 }), "agent");
  for (const messages of [-1, 1.1, 1000001, NaN]) assert.equal(validatePlan({ ...draft, messages }), "messages");
});

test("only other active account plans are assignable, never signed-out access", () => {
  const plans = ["anon", "free", "pro"].map(id => ({ ...draft, id, tier: id, version: 1, status: "active" }));
  plans.push(draft, { ...draft, id: "legacy", status: "archived" });
  assert.deepEqual(assignable(plans, "free").map(p => p.id), ["pro"]);
  assert.deepEqual(assignable(plans, "pro").map(p => p.id), ["free"]);
});

test("legacy plans retain defaults, while false, zero and signed-out image policy are preserved", () => {
  const defaults = { max_reflexion: "albatros", chat: true, agent: true, files: true, studio: true, office: true,
    connectors: true, images: null };
  assert.deepEqual(planAccess(draft), defaults);
  const access = { files: false, images: 0, max_reflexion: "hirondelle" };
  assert.deepEqual(planAccess({ ...draft, access }), { ...defaults, ...access });
  assert.equal(planAccess({ id: "anon", access: { images: 9 } }).images, null);
});
