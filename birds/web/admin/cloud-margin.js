// Preview of the publishing rule in birds/web/cloud_pricing.py. Integer thresholds avoid
// accepting a rate just below the floor because the display rounds it up to 60.00%.
export function cloudMargin(pricing) {
  if (!pricing || !Array.isArray(pricing.plans) || pricing.plans.length !== 4) return null;
  const {input_micros: input, output_micros: output, topup_cents: topup, plans} = pricing;
  const valid = (n, max, min = 1) => Number.isSafeInteger(n) && n >= min && n <= max;
  if (!valid(input, 1e11) || !valid(output, 1e11) || !valid(topup, 1e7)) return null;
  // Gross available for inference = (1 - 60% - 10%) / 1.20 - 2.2% - 25 cents / top-up.
  const available = 228 * topup - 25000;
  const floor = cost => {
    if (available <= 0) return Infinity;
    const d = BigInt(available);
    return Number((BigInt(cost) * 1000n * BigInt(topup) + d - 1n) / d);
  };
  const margin = (cost, rate) => .90 - 1.20 * (.022 + 25 / topup + cost / rate);
  const minInput = floor(60000), minOutput = floor(360000);
  let revenues = 0, costs = 0, ok = input >= minInput && output >= minOutput;
  const bundles = [];
  for (const [i, plan] of plans.entries()) {
    if (!plan || plan.id !== ["free", "essential", "plus", "pro"][i] ||
        plan.months !== (i === 1 ? 12 : 1) || !valid(plan.credits, 1e6) ||
        (i === 0 ? plan.price_cents !== 0 : !valid(plan.price_cents, 1e7))) return null;
    // Annual amounts in thousandths of a cent. No card fee on free accounts.
    const revenue = plan.price_cents * 10000;
    const fee = i === 0 ? 0 : 264 * plan.price_cents + 25000 * (12 / plan.months);
    const cost = fee + 720 * plan.credits + [2, 10, 50, 200][i] * 12000;
    const n = [900, 60, 30, 10][i];
    revenues += revenue * n;
    costs += cost * n;
    if (i > 0) {
      bundles.push(1 - cost / revenue);
      if (cost * 5 > revenue * 2) ok = false;
    }
  }
  return {ok: ok && costs * 5 <= revenues * 2, input: margin(60000, input),
    output: margin(360000, output), bundles, portfolio: 1 - costs / revenues, minInput, minOutput};
}
