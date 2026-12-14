import assert from "node:assert/strict";
import { test } from "node:test";
import { cloudMargin, saleFloor } from "../../birds/web/admin/cloud-margin.js";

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

test("initial prices protect both token directions and account for free usage", () => {
  const m = cloudMargin(defaults());
  assert.equal(m.ok, true);
  assert.equal(m.input.toFixed(4), "0.6136");
  assert.equal(m.output.toFixed(4), "0.6136");
  assert.equal(m.portfolio.toFixed(4), "0.6455"); // Discovery can use only the second model.
  assert.deepEqual(m.bundles.map(n => n.toFixed(4)), ["0.7368", "0.7013", "0.7231", "0.6197"]);
  assert.equal(m.models.length, 2);
  assert.ok(m.models[1].input > m.models[0].input);
});

test("per-account estimates use the public monthly price, not the value of credits or another 60% deduction", () => {
  const p = defaults();
  p.plans[3].price_cents = 1790;
  const m = cloudMargin(p);
  const {pro, essential, free} = m.breakdown;
  assert.equal(pro.gross, 17.9);
  assert.equal(pro.net.toFixed(2), "14.92");
  assert.equal(pro.credits, 10.8);
  assert.equal(pro.costPerCredit, .178);
  assert.equal(pro.inference.toFixed(4), "1.9224");
  assert.equal(pro.textInference.toFixed(2), "1.80");
  assert.equal((pro.textMargin * 100).toFixed(2), "70.21");
  assert.equal(pro.fee.toFixed(4), "0.6438");
  assert.equal(pro.reserve.toFixed(2), "2.00");
  assert.equal(pro.result.toFixed(2), "10.35");
  assert.equal((pro.margin * 100).toFixed(2), "69.39");
  assert.equal(pro.margin, m.bundles[2]);
  assert.ok(Math.abs(essential.fee - (.022 + .25 / 12)) < 1e-12);
  assert.equal(free.fee, 0);
  assert.equal(free.margin, null);
  assert.ok(free.result < 0);
});

test("an expensive cached rate applies only to plans entitled to the model", () => {
  const p = defaults();
  const baseline = cloudMargin(p);
  p.models.push({...p.models[0],id:"special",label:"Special",min_plan:"plus",plan_ids:["plus","max"],
    cached_input_micros:100000, cost_cached_input_micros:20000});
  const m = cloudMargin(p);
  assert.equal(m.ok,false,"all active rates are checked for pay-as-you-go");
  assert.ok(m.input < .60);
  for (const id of ["free","essential","pro"]) assert.equal(m.breakdown[id].result.toFixed(6),baseline.breakdown[id].result.toFixed(6));
  for (const id of ["plus","max"]) assert.equal(m.breakdown[id].costPerCredit,.2);
  delete p.models[2].plan_ids;
  assert.equal(cloudMargin(p).breakdown.pro.costPerCredit,.2);
  p.models[2].enabled=false;
  assert.equal(cloudMargin(p).portfolio,baseline.portfolio);
});

test("paid users can spend their entire allowance on images even with very high text markups", () => {
  const p = defaults();
  p.models[0].min_plan = "free";
  Object.assign(p.models[0], { input_micros: 720000, output_micros: 4320000 });
  p.plans[1].credit_cents = 170;
  const m = cloudMargin(p);
  assert.equal(m.bundles[0].toFixed(4), "0.4655");
  assert.equal(m.ok, false);
  p.plans[1].credit_cents = 108;
  assert.equal(cloudMargin(p).ok, false);
  p.plans[1].credit_cents = 107;
  assert.equal(cloudMargin(p).ok, true);
  p.plans[1].credit_cents = 43;
  p.plans[0].credit_cents = 31;
  assert.equal(cloudMargin(p).ok, true);
  p.plans[0].credit_cents = 32;
  assert.equal(cloudMargin(p).ok, false);
});

test("Max must meet the floor on its own even if the global margin remains over 60%", () => {
  const p = defaults();
  p.plans[4].credit_cents = 8923;
  assert.ok(cloudMargin(p).ok);
  p.plans[4].credit_cents++;
  const m = cloudMargin(p);
  assert.ok(m.bundles[3] < .6 && m.portfolio > .6);
  assert.equal(m.ok, false);
});

test("suggestions round up to the exact target including taxes, reserves and processing fees", () => {
  assert.equal(saleFloor(60000, 500), 337079);
  assert.equal(saleFloor(150000, 500, 6550), 1134931);
  for (const [topup, bps] of [[110,6000],[500,6550],[1000,7000],[10_000_000,8601]]) {
    for (const cost of [1,3000,60000,600000,1e11]) {
      const rate = saleFloor(cost, topup, bps);
      const margin = sale => 9000 - 12000 * (.022 + 25 / topup + cost / sale);
      assert.ok(margin(rate) >= bps - 1e-10);
      if (rate <= 1e11) assert.ok(margin(rate - 1) < bps);
    }
  }
  assert.equal(saleFloor(178000, 500), 1000000);
  assert.equal(saleFloor(1000, 109), Infinity);
  assert.equal(saleFloor(1000, 500, 8136), Infinity);
  assert.equal(saleFloor(1000, 1e7, 8736), Infinity);
  for (const args of [[1,500,5999],[1,500,6000.1],[1,0],[0,500],[NaN,500],[1e11+1,500]])
    assert.ok(Number.isNaN(saleFloor(...args)));
});

test("enforce exact floors despite rounding and reject insufficient top-ups", () => {
  const p = defaults();
  p.models.pop();
  p.plans.forEach(plan => { plan.credit_cents = 1; }); // Isolate rate floors from plan margins.
  for (const n of [110, 125, 500, 9876543]) {
    p.topup_cents = n;
    const { minInput, minOutput } = cloudMargin(p).models[0];
    const exact = { ...p.models[0], input_micros: minInput, output_micros: minOutput };
    const result = cloudMargin({ ...p, models:[exact] });
    assert.equal(result.models[0].ok, true);
    assert.equal(result.ok, result.imageOk);
    for (const field of ["input_micros", "output_micros"]) {
      assert.equal(cloudMargin({ ...p, models:[{ ...exact, [field]: exact[field] - 1 }] }).ok, false);
    }
  }
  assert.equal(cloudMargin({ ...p, topup_cents: 109 }).ok, false);
});

test("the top-up has to cover images even when all text rates are cheaper", () => {
  const p = defaults();
  p.models[0].input_micros *= 10;
  p.models[0].output_micros *= 10;
  const low = cloudMargin({...p,topup_cents:499});
  assert.ok(low.models.every(m => m.ok));
  assert.equal(low.imageOk,false);
  assert.equal(low.ok,false);
  const exact = cloudMargin({...p,topup_cents:500});
  assert.equal(exact.ok,true);
  assert.equal(exact.image.toFixed(4),"0.6000");
});

test("a single unprofitable plan or too much free usage blocks publication", () => {
  for (let i = 0; i < 5; i++) {
    const p = defaults();
    p.plans[i].credit_cents = 100000;
    assert.equal(cloudMargin(p).ok, false);
  }
  const p = defaults();
  p.plans[1].months = 1;
  assert.equal(cloudMargin(p), null);
});

test("the worst enabled input or output cost governs every plan and hidden models are excluded", () => {
  for (const side of ["input", "output"]) {
    const p = defaults();
    const base = cloudMargin(p);
    const model = p.models[1];
    model["cost_" + side + "_micros"] = model[side + "_micros"] / 2;
    const bad = cloudMargin(p);
    assert.equal(bad.ok, false);
    assert.ok(bad.portfolio < base.portfolio);
    assert.ok(bad.bundles.every((value,i) => value < base.bundles[i]));
    model.enabled = false;
    const hidden = cloudMargin(p);
    assert.equal(hidden.ok, true);
    assert.equal(hidden.portfolio, cloudMargin({...p,models:[p.models[0]]}).portfolio);
    assert.equal(hidden.breakdown.free.inference,0,"no enabled model is available on Discovery");
    assert.equal(hidden.models[1].ok, false);
  }
});

test("profitable individual token directions do not guarantee profitable bundles", () => {
  const p = defaults();
  p.topup_cents = 5000;
  p.models[1].cost_output_micros = 718000;
  const m = cloudMargin(p);
  assert.ok(m.models.every(model => model.ok));
  assert.ok(m.portfolio < .60);
  assert.equal(m.ok, false);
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
  assert.ok(discounted.ok);
  assert.equal(discounted.portfolio, regular.portfolio);
  assert.equal(discounted.models[2].cached, discounted.models[2].input);
  model.cached_input_micros = discounted.models[2].minCache;
  assert.ok(cloudMargin(p).ok);
  model.cached_input_micros--;
  assert.equal(cloudMargin(p).ok, false);
  assert.ok(cloudMargin(p).portfolio < regular.portfolio);
  model.enabled = false;
  assert.ok(cloudMargin(p).ok);
  for (const bad of [{cost_cached_input_micros:0}, {cached_input_micros:null}, {cached_input_micros:900001},
    {cost_cached_input_micros:150001}, {cached_input_micros:1.5}]) {
    assert.equal(cloudMargin({...p, models:[p.models[0],{...model,...bad}]}),null);
  }
  delete model.cached_input_micros;
  assert.equal(cloudMargin(p), null);
});
