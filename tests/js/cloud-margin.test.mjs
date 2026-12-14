import assert from "node:assert/strict";
import { test } from "node:test";
import { cloudMargin } from "../../birds/web/admin/cloud-margin.js";

function defaults() {
  return {
    input_micros: 360000, output_micros: 2160000, topup_cents: 500,
    plans: [
      { id: "free", price_cents: 0, credits: 20, months: 1 },
      { id: "essential", price_cents: 100, credits: 120, months: 12 },
      { id: "plus", price_cents: 500, credits: 600, months: 1 },
      { id: "pro", price_cents: 1999, credits: 3000, months: 1 },
    ],
  };
}

test("initial prices protect both token directions and account for free usage", () => {
  const m = cloudMargin(defaults());
  assert.equal(m.ok, true);
  assert.equal(m.input.toFixed(4), "0.6136");
  assert.equal(m.output.toFixed(4), "0.6136");
  assert.equal(m.portfolio.toFixed(4), "0.6394");
  assert.deepEqual(m.bundles.map(n => n.toFixed(4)), ["0.7422", "0.7072", "0.7305"]);
});

test("enforce exact floors despite rounding and reject insufficient top-ups", () => {
  const p = defaults();
  for (const n of [110, 125, 500, 9876543]) {
    p.topup_cents = n;
    const { minInput, minOutput } = cloudMargin(p);
    const exact = { ...p, input_micros: minInput, output_micros: minOutput };
    assert.equal(cloudMargin(exact).ok, true);
    for (const field of ["input_micros", "output_micros"]) {
      assert.equal(cloudMargin({ ...exact, [field]: exact[field] - 1 }).ok, false);
    }
  }
  assert.equal(cloudMargin({ ...p, topup_cents: 109 }).ok, false);
});

test("a single unprofitable plan or too much free usage blocks publication", () => {
  for (let i = 0; i < 4; i++) {
    const p = defaults();
    p.plans[i].credits = 100000;
    assert.equal(cloudMargin(p).ok, false);
  }
  const p = defaults();
  p.plans[1].months = 1;
  assert.equal(cloudMargin(p), null);
  assert.equal(cloudMargin({ ...defaults(), input_micros: 10.1 }), null);
});
