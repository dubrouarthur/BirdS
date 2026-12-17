import assert from "node:assert/strict";
import { test } from "node:test";
import { cloudMargin, DEFAULT_MARGIN_BPS, formatMargin, IMAGE_PUBLIC_NAME, imageEndpointLabel, storedImageLabel,
  suggestedAllowance, suggestedDebit, unitEconomics } from "../../birds/web/admin/cloud-margin.js";

function defaults() {
  return {
    topup_cents: 500,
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
}

test("Bird35B example compares supplier cost to sales excluding VAT on both sides", () => {
  const p = defaults(), m = p.models[0];
  Object.assign(m, {output_micros:500000,cost_output_micros:150000,cached_input_micros:18000,cost_cached_input_micros:3000});
  const estimate = cloudMargin(p);
  assert.deepEqual(estimate.models[0],{input:1-1/6,output:.7,cached:1-1/6});
  const cost = m.cost_input_micros + m.cost_output_micros / 4;
  const debit = m.input_micros + m.output_micros / 4;
  assert.equal(cost,97500);
  assert.equal(debit,485000);
  assert.equal(unitEconomics(cost,debit).grossMargin.toFixed(5),"0.79897");
  assert.deepEqual([60000,150000,3000].map(c=>suggestedDebit(c)),[100000,250000,5000]);
});

test("default 40% margin uses the net credit price and distinguishes near misses", () => {
  assert.equal(DEFAULT_MARGIN_BPS, 4000);
  for (const cost of [1, 20000, 30000, 37000, 120000, 170000, 360000]) {
    const debit = suggestedDebit(cost);
    assert.equal(debit, Math.ceil(5 * cost / 3));
    if (cost < 20000) continue;
    const rate = unitEconomics(cost, debit).grossMargin;
    for (const locale of ["fr-FR", "en-GB"]) {
      assert.match(formatMargin(rate, locale), /^40\s*%$/);
      assert.match(formatMargin(0.399999, locale), /^< 40\s*%$/);
    }
  }
  assert.equal(suggestedDebit(120000, 6000), 300000); // different custom target
});

test("gross targets round upward at one microcredit, regardless of recharge size", () => {
  for (const cost of [1,3,20000,60000,150000,33333333333,100000000000]) {
    for (const bps of [0,3000,3999,4000,5999,6000,6550,8736,9999]) {
      const rate = suggestedDebit(cost,bps);
      assert.ok(BigInt(rate)*BigInt(10000-bps)>=BigInt(cost)*10000n);
      assert.ok(BigInt(rate-1)*BigInt(10000-bps)<BigInt(cost)*10000n);
    }
  }
  for (const args of [[0],[1.2],[1,10000],[1,-1],[1,.1],[1e11 + 1]])
    assert.ok(Number.isNaN(suggestedDebit(...args)));
  const p = defaults();
  for (const topup_cents of [1,109,499,10000000]) assert.deepEqual(cloudMargin({...p,topup_cents}),cloudMargin(p));
});

test("one allowance at the most expensive available rate, free has no margin or images", () => {
  const p = defaults();
  const text = cloudMargin(p,[]).breakdown;
  const priced = cloudMargin(p,[{cost_micros:20000,price_micros:120000},{cost_micros:30000,price_micros:90000}]).breakdown;
  assert.deepEqual(priced.free,text.free);
  assert.equal(priced.free.margin,null);
  assert.equal(priced.free.costPerCredit,37000/540000);
  assert.equal(priced.pro.inference,3.6);
  assert.equal(text.pro.inference,1.8);
  assert.equal(priced.pro.net,19.99/1.2);
  assert.equal(priced.pro.margin,1-3.6/priced.pro.net);
  assert.equal(priced.essential.gross,1);
  assert.equal(priced.essential.months,12);
  assert.equal(text.pro.imageUnknown,false);
  for (const missing of [undefined,null,[{}],[{price_micros:0,cost_micros:5}]])
    assert.equal(cloudMargin(p,missing).breakdown.pro.imageUnknown,true);
  assert.deepEqual(cloudMargin(p,[{cost_micros:1,price_micros:1}],new Set(["pro"])).breakdown.pro,text.pro);
});

test("a negative gross result is informative, not an invalid edit", () => {
  for (const k of ["input_micros","output_micros"]) {
    const p = defaults(), m = p.models[1];
    m.plan_ids = ["max"]; m.min_plan = "max";
    m[k] = 1;
    const r = cloudMargin(p);
    assert.ok(r.breakdown.max.margin<0);
    assert.ok(r.breakdown.pro.margin>.6);
    m.enabled = false;
    assert.ok(cloudMargin(p).breakdown.max.margin>.6);
    m[k] = 0;
    assert.equal(cloudMargin(p),null);
  }
  const p = defaults();
  p.plans[4].credit_cents = 1e7;
  assert.ok(cloudMargin(p).breakdown.max.margin<0);
  p.plans[1].months = 1;
  assert.equal(cloudMargin(p),null);
});

test("cached rates are paired, capped and included in both on-demand and bundle margin checks", () => {
  const p = defaults();
  const model = {id:"deepseek-v41-flash", label:"DeepSeek V4.1 Flash", enabled:true,
    input_micros:900000, output_micros:3600000, cost_input_micros:150000, cost_output_micros:600000};
  p.models.push(model);
  const regular = cloudMargin(p);
  assert.equal(regular.models[2].cached, null);
  model.cached_input_micros = 18000;
  assert.equal(cloudMargin(p), null);
  model.cost_cached_input_micros = 3000;
  const discounted = cloudMargin(p);
  assert.deepEqual(discounted.breakdown, regular.breakdown);
  assert.equal(discounted.models[2].cached, discounted.models[2].input);
  model.cached_input_micros = 1;
  assert.ok(cloudMargin(p).models[2].cached < 0);
  assert.ok(cloudMargin(p).breakdown.max.margin < 0);
  model.enabled = false;
  assert.ok(cloudMargin(p).breakdown.max.margin > .6);
  for (const bad of [{cost_cached_input_micros:0}, {cached_input_micros:null}, {cached_input_micros:900001},
    {cost_cached_input_micros:150001}, {cached_input_micros:1.5}]) {
    assert.equal(cloudMargin({...p, models:[p.models[0],{...model,...bad}]}),null);
  }
  delete model.cached_input_micros;
  assert.equal(cloudMargin(p), null);
});


test("the plan pays for credits, then credits pay for models, VAT is applied once", () => {
  const p = defaults(), plan = p.plans[3], m = p.models[0];
  plan.price_cents = 1200;
  plan.credit_cents = suggestedAllowance(plan.price_cents);
  m.output_micros = suggestedDebit(m.cost_output_micros);
  assert.equal(plan.credit_cents, 600);
  assert.equal(m.output_micros, 600000);
  const {pro} = cloudMargin(p, []).breakdown;
  assert.equal(pro.net, 10);
  assert.equal(pro.allowanceMargin, .4);
  assert.equal(pro.modelMargin, .4);
  assert.ok(Math.abs(pro.margin - .64) < 1e-12);
  assert.ok(Math.abs(pro.result - 6.4) < 1e-12);
  assert.equal(suggestedAllowance(100), 50); // monthly, even if billed annually
  assert.equal(suggestedAllowance(1999), 999);
  assert.equal(suggestedAllowance(1200, 2500), 750);
  assert.equal(suggestedAllowance(1), 0);
  for (const args of [[0],[1.2],[1,10000],[1,-1],[1,.1],[1e7+1]])
    assert.ok(Number.isNaN(suggestedAllowance(...args)));
});

test("an image endpoint reads with the public name, and keeping it stores the internal id back", () => {
  assert.equal(IMAGE_PUBLIC_NAME, "BirdImage v1");
  // the built-in endpoint (the internal id) and a list saved before the rename (an older engine's name)
  for (const label of ["birdimage", "Qwen-Image (Hugging Face)", "qwen image"])
    assert.equal(imageEndpointLabel({ id: "hf-qwen-image", label }), "BirdImage v1");
  assert.equal(imageEndpointLabel({ id: "flux", label: "Flux (atelier)" }), "Flux (atelier)"); // an owner's own label
  assert.equal(imageEndpointLabel({ id: "hf-image" }), "hf-image");
  assert.equal(imageEndpointLabel({}), "");
  assert.equal(imageEndpointLabel(undefined), "");
  // the console's form shows the public name: kept as it is, the data keeps the server's own label
  assert.equal(storedImageLabel("BirdImage v1"), "birdimage");
  assert.equal(storedImageLabel("Flux (atelier)"), "Flux (atelier)");
  assert.equal(storedImageLabel(""), "");
});
