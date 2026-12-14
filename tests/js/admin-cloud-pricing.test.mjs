import assert from "node:assert/strict";
import { test } from "node:test";
import { compareCloudPlans, tokenRateMicros, validCloudPricing } from "../../birds/web/admin/subscriptions.js";

const book = {
  version: 1, published: false, input_micros: 360000, output_micros: 2160000, topup_cents: 500,
  plans: [
    { id: "free", price_cents: 0, credits: 20, months: 1 },
    { id: "essential", price_cents: 100, credits: 120, months: 12 },
    { id: "plus", price_cents: 500, credits: 600, months: 1 },
    { id: "pro", price_cents: 1999, credits: 3000, months: 1 },
  ],
};

test("match exact IDs and monthly prices independently of plan names, access, limits and billing cycle", () => {
  const accounts = [
    { id: "essential_v1", name: "Essentiel", tier: "free", status: "active", price_cents: 100 },
    { id: "pro", name: "Legacy", status: "active", price_cents: null },
    { id: "plus", status: "draft", price_cents: 500 },
    { id: "free", status: "active", price_cents: 0, messages: 987, tier: "free" },
  ];
  const before = structuredClone([book, accounts]);
  const rows = compareCloudPlans(book, accounts);
  assert.deepEqual(rows.map(r => r.state), ["same", "missing", "inactive", "different"]);
  assert.equal(rows[1].account, undefined);
  assert.equal(rows[0].account.messages, 987);
  assert.deepEqual([book, accounts], before);
  accounts[0].id = "essential";
  accounts[2].status = "archived";
  accounts[1].price_cents = 1998;
  assert.deepEqual(compareCloudPlans(book, accounts).map(r => r.state), ["same", "same", "inactive", "different"]);
});

test("parse EUR per million tokens to integer micro-euros without rounding", () => {
  for (const [input, micros] of [
    [" 0,36 ", 360000], ["2.16", 2160000], ["0.000001", 1], ["9.999999", 9999999],
    ["12", 12000000], ["100000,000000", 100000000000],
  ]) assert.equal(tokenRateMicros(input), micros);
  for (const value of ["", " ", "12€", "0", "1e2", ".1", "1.2.3", "-0,1", "0.0000001", "1.2000000", "100000.000001"]) {
    assert.ok(Number.isNaN(tokenRateMicros(value)), value);
  }
});

test("incomplete or invalid replies cannot become the saved price book", () => {
  assert.ok(validCloudPricing(book));
  assert.ok(validCloudPricing({ ...book, input_micros: 1, topup_cents: 10000000, published: true }));
  assert.equal(validCloudPricing(undefined), false);
  for (const bad of [
    { version: 0 }, { published: 1 }, { input_micros: 0 }, { output_micros: 100000000001 },
    { topup_cents: 0.1 }, { topup_cents: 10000001 }, { plans: [] }, { plans: book.plans.toReversed() },
  ]) assert.equal(validCloudPricing({ ...book, ...bad }), false);
  for (const [index, bad] of [[0, { price_cents: 1 }], [1, { months: 1 }], [2, { credits: 1000001 }], [3, { price_cents: 0 }]]) {
    assert.equal(validCloudPricing({ ...book, plans: book.plans.with(index, { ...book.plans[index], ...bad }) }), false);
  }
});
