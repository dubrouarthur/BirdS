import assert from "node:assert/strict";
import { test } from "node:test";
import { compareCloudPlans, imagePricePair, tokenRateMicros, validCloudPricing } from "../../birds/web/admin/subscriptions.js";

test("image provider cost and Bird credits use exact micros, both or neither", () => {
  assert.deepEqual(imagePricePair("  ", ""), [null, null]);
  assert.deepEqual(imagePricePair("0,000001", "0.000006"), [1, 6]);
  assert.deepEqual(imagePricePair("0.027", "0,162"), [27000, 162000]);
  assert.deepEqual(imagePricePair("0.02", "0,112360"), [20000, 112360]);
  assert.deepEqual(imagePricePair("0.03", "0,168540"), [30000, 168540]);
  assert.deepEqual(imagePricePair("10", "100"), [10000000, 100000000]);
  assert.deepEqual(imagePricePair("0.027", "0,001"), [27000, 1000]);
  for (const [cost, price] of [["0", "1"], ["1", "100.000001"],
    ["0.0000001", "1"], ["", "2"], ["1", ""], ["1e-2", "1"]]) {
    assert.equal(imagePricePair(cost, price), null);
  }
});

const book = {
  version: 1, published: false, topup_cents: 500,
  models: [
    { id:"bird35", label:"Bird Full", min_plan:"essential", enabled:true, input_micros:360000, output_micros:2160000,
      cost_input_micros:60000, cost_output_micros:360000 },
    { id:"gpt-oss-120b", label:"GPT-OSS 120B", enabled:true, input_micros:540000, output_micros:3240000,
      cost_input_micros:37000, cost_output_micros:170000 },
  ],
  plans: [
    { id: "free", price_cents: 0, credit_cents: 7, months: 1 },
    { id: "essential", price_cents: 100, credit_cents: 43, months: 12 },
    { id: "plus", price_cents: 500, credit_cents: 216, months: 1 },
    { id: "pro", price_cents: 1999, credit_cents: 1080, months: 1 },
    { id: "max", price_cents: 10000, credit_cents: 8000, months: 1 },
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
  assert.deepEqual(rows.map(r => r.state), ["same", "missing", "inactive", "different", "missing"]);
  assert.equal(rows[1].account, undefined);
  assert.equal(rows[0].account.messages, 987);
  assert.deepEqual([book, accounts], before);
  accounts[0].id = "essential";
  accounts[2].status = "archived";
  accounts[1].price_cents = 1998;
  assert.deepEqual(compareCloudPlans(book, accounts).map(r => r.state), ["same", "same", "inactive", "different", "missing"]);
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
  assert.ok(validCloudPricing({ ...book, topup_cents: 10000000, published: true }));
  assert.equal(validCloudPricing(undefined), false);
  for (const bad of [
    { version: 0 }, { published: 1 }, { models:undefined, input_micros:360000, output_micros:2160000 },
    { models:[] }, { models:book.models.slice(1) }, { models:[...book.models, book.models[0]] },
    { topup_cents: 0.1 }, { topup_cents: 10000001 }, { plans: [] }, { plans: book.plans.slice(0,4) }, { plans: book.plans.toReversed() },
  ]) assert.equal(validCloudPricing({ ...book, ...bad }), false);
  for (const [index, bad] of [[0, { price_cents: 1 }], [1, { months: 1 }], [2, { credit_cents: 10000001 }], [3, { price_cents: 0 }]]) {
    assert.equal(validCloudPricing({ ...book, plans: book.plans.with(index, { ...book.plans[index], ...bad }) }), false);
  }
  for (const bad of [{input_micros:0}, {cost_input_micros:0.1}, {cost_output_micros:100000000001},
    {label:"<Bird>"}, {label:""}, {label:"a".repeat(49)}, {enabled:false}, {enabled:1}, {min_plan:null}, {min_plan:"other"}, {id:"bad name"}]) {
    assert.equal(validCloudPricing({...book, models:[{...book.models[0], ...bad}]}), false);
  }
  assert.equal(validCloudPricing({...book, models:[book.models[0],{...book.models[1],label:"BIRD FULL"}]}),false);
  const full = Array.from({length:32},(_,i) => ({...book.models[0],id:i ? "extra-"+i : "bird35",label:"Model "+i}));
  assert.ok(validCloudPricing({...book, models:full}));
  assert.equal(validCloudPricing({...book, models:[...full, book.models[1]]}),false);
});

test("supplier cost, credit price and gross margin are three separate amounts", async () => {
  const { minimumImageDebit, unitEconomics, suggestedDebit } = await import("../../birds/web/admin/cloud-margin.js");
  const doubled = unitEconomics(120000, 240000);
  assert.equal(doubled.ratio, 2);
  assert.equal(doubled.net, 240000);
  assert.equal(doubled.grossMargin, 0.5);
  assert.equal(unitEconomics(120000, 360000).grossMargin, 1-1/3);
  assert.equal(unitEconomics(20000, 120000).grossMargin, 1-1/6);
  assert.equal(minimumImageDebit(20000), 33334);
  assert.equal(minimumImageDebit(30000), 50000);
  assert.equal(minimumImageDebit(120000), 200000);
  for (const n of [1, 20000, 30000, 120000, 1e8]) assert.equal(minimumImageDebit(n), suggestedDebit(n));
});
