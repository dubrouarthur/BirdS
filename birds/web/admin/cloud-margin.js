// Preview of the publishing rule in birds/web/cloud_pricing.py. Decide against
// exact integer ratios even when a value below the target displays as 60.00%.
const valid = (n, max) => Number.isSafeInteger(n) && n > 0 && n <= max;
const baseRates = ["input_micros", "output_micros", "cost_input_micros", "cost_output_micros"];
export const cacheRates = ["cached_input_micros", "cost_cached_input_micros"];
export const modelRates = [...baseRates, ...cacheRates];
const plansByTier = ["free", "essential", "plus", "pro", "max"];
// Bound shared by image generation and retouching. The provider may change
// independently of this price book, so reserve the full permitted cost.
export const IMAGE_COST = 89n, IMAGE_DEBIT = 500n;

export function includedOnPlan(book, model, plan) {
  const index = id => book.plans.findIndex(p => p.id === id);
  const start = index(model.min_plan ?? "free");
  return model.enabled && index(plan) >= 0 &&
    (model.plan_ids ? model.plan_ids.includes(plan) : start >= 0 && index(plan) >= start);
}

// Target in basis points. The supplier can use (90% - target) / 1.20 of
// gross revenue, minus the 2.2% fee and 25 cents per minimum top-up.
export function saleFloor(cost, topup, target = 6000) {
  if (!valid(cost, 1e11) || !valid(topup, 1e7) || !valid(target, 10000) || target < 6000) return NaN;
  const available = (9000 - target - 264) * topup - 300000;
  if (available <= 0) return Infinity;
  const d = BigInt(available);
  return Number((BigInt(cost) * 12000n * BigInt(topup) + d - 1n) / d);
}

export function modelProblem(model) {
  if (!model || typeof model.id !== "string" || !/^[a-z][a-z0-9-]{0,47}$/.test(model.id)) return "id";
  if (typeof model.label !== "string" || model.label !== model.label.trim() || model.label.includes("  ") ||
      !/^[\p{L}0-9 .()_+-]{1,48}$/u.test(model.label)) return "label";
  if (typeof model.enabled !== "boolean" || (model.id === "bird35" && !model.enabled)) return "enabled";
  if ("min_plan" in model && !plansByTier.includes(model.min_plan)) return "min_plan";
  // Only explicit catalogue routes may carry provider metadata. No URL or credential fields.
  const custom = model.id.startsWith("ext-") || "provider" in model || "remote_model" in model ||
    "context" in model || "vision" in model;
  if (custom) {
    if (!/^ext-[a-z0-9-]{1,36}$/.test(model.id)) return "id";
    if (/^bird\s*(?:35b?|4b?|full|factory)/i.test(model.label)) return "label";
    if (!["hf", "ovh"].includes(model.provider)) return "provider";
    const remote = model.provider === "hf"
      ? /^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}\/[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}:[a-z0-9][a-z0-9-]{0,47}$/
      : /^[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}$/;
    if (typeof model.remote_model !== "string" || model.remote_model.includes("..") || !remote.test(model.remote_model) ||
        (model.provider === "hf" && /:(auto|fastest|cheapest|preferred|balanced)$/.test(model.remote_model))) return "remote_model";
    if (!valid(model.context, 1048576) || model.context < 8192) return "context";
    if (typeof model.vision !== "boolean") return "vision";
  }
  if (custom || "plan_ids" in model) {
    const ids = model.plan_ids;
    if (!Array.isArray(ids) || !ids.length || ids.some(id => !plansByTier.includes(id)) ||
        new Set(ids).size !== ids.length || plansByTier.find(id => ids.includes(id)) !== model.min_plan ||
        ["bird35", "bird-factory"].includes(model.id)) return "plan_ids";
  }
  const missing = baseRates.find(k => !valid(model[k], 1e11));
  if (missing) return missing;
  if (cacheRates.some(k => k in model)) {
    if (!valid(model.cached_input_micros, model.input_micros)) return "cached_input_micros";
    if (!valid(model.cost_cached_input_micros, model.cost_input_micros)) return "cost_cached_input_micros";
  }
  return null;
}

export function cloudMargin(pricing) {
  const { models, topup_cents: topup, plans } = pricing || {};
  if (!Array.isArray(plans) || plans.length !== plansByTier.length || !valid(topup, 1e7) || !Array.isArray(models) ||
      !models.length || models.length > 32 || models.some(modelProblem)) return null;
  const ids = new Set(models.map(m => m.id));
  const labels = new Set(models.map(m => m.label.toLowerCase()));
  if (!ids.has("bird35") || ids.size !== models.length || labels.size !== models.length) return null;
  const floor = cost => saleFloor(cost, topup);
  const margin = (cost, rate) => .90 - 1.20 * (.022 + 25 / topup + cost / rate);
  for (const [i, plan] of plans.entries()) {
    if (!plan || plan.id !== plansByTier[i] ||
        plan.months !== (i === 1 ? 12 : 1) || !valid(plan.credit_cents, 1e7) ||
        (i === 0 ? plan.price_cents !== 0 : !valid(plan.price_cents, 1e7))) return null;
  }
  const worst = plans.map(p => ({ id:p.id, cost:0n, price:1n, image:false }));
  const estimates = models.map(m => {
    const minInput = floor(m.cost_input_micros), minOutput = floor(m.cost_output_micros);
    const minCache = m.cached_input_micros ? floor(m.cost_cached_input_micros) : null;
    if (m.enabled) {
      for (const key of ["input_micros", "output_micros", "cached_input_micros"]) {
        if (m[key] === undefined) continue;
        const cost = BigInt(m["cost_" + key]), price = BigInt(m[key]);
        for (const r of worst) {
          if (cost * r.price > r.cost * price && includedOnPlan(pricing, m, r.id)) {
            r.cost = cost;
            r.price = price;
          }
        }
      }
    }
    return { id: m.id, enabled: m.enabled, minInput, minOutput, minCache,
      ok: m.input_micros >= minInput && m.output_micros >= minOutput && (minCache === null || m.cached_input_micros >= minCache),
      cached: minCache === null ? null : margin(m.cost_cached_input_micros, m.cached_input_micros),
      input: margin(m.cost_input_micros, m.input_micros), output: margin(m.cost_output_micros, m.output_micros) };
  });
  const active = estimates.filter(m => m.enabled);
  const imageOk = Number(IMAGE_DEBIT) >= floor(Number(IMAGE_COST));
  for (const r of worst) {
    r.textCost = Number(r.cost) / Number(r.price);
    if (r.id !== "free" && IMAGE_COST * r.price > IMAGE_DEBIT * r.cost)
      Object.assign(r, {cost:IMAGE_COST, price:IMAGE_DEBIT, image:true});
  }
  // Only five denominators; keep the portfolio comparison exact as well.
  const denominator = worst.reduce((d, r) => d * r.price, 1n);
  let revenues = 0n, costs = 0n, ok = imageOk && active.every(m => m.ok);
  const bundles = [], breakdown = {};
  // The exact amounts below are scaled annual costs. Convert to euros per
  // account per month for display only, after computing the publication rule.
  const monthly = value => Number(value) / Number(1_200_000n * denominator);
  for (const [i, plan] of plans.entries()) {
    // Annual amounts in thousandths of a cent, scaled by the same denominator.
    // 1 credit = €1 incl. VAT. All credits spent at the worst active purchase/sale ratio.
    const revenue = BigInt(plan.price_cents * 10000) * denominator;
    const fee = i === 0 ? 0n : BigInt(264 * plan.price_cents + 25000 * (12 / plan.months)) * denominator;
    const reserve = BigInt([2, 10, 50, 200, 1500][i] * 12000) * denominator;
    const r = worst[i];
    const ratio = r.cost * (denominator / r.price);
    const inference = BigInt(plan.credit_cents * 12000) * ratio;
    const cost = fee + reserve + inference;
    const n = [900n, 60n, 30n, 10n, 1n][i];
    revenues += revenue * n;
    costs += cost * n;
    const margin = revenue ? 1 - Number(cost) / Number(revenue) : null;
    const belowTarget = i > 0 && cost * 5n > revenue * 2n;
    if (i > 0) {
      bundles.push(margin);
      if (belowTarget) ok = false;
    }
    const net = monthly(revenue), credits = plan.credit_cents / 100;
    const textInference = credits * r.textCost;
    breakdown[plan.id] = {
      gross: plan.price_cents / 100, net, credits,
      fee: monthly(fee), reserve: monthly(reserve), inference: monthly(inference),
      costPerCredit: Number(r.cost) / Number(r.price), result: monthly(revenue - cost),
      textInference, textMargin: net ? (monthly(revenue - fee - reserve) - textInference) / net : null,
      margin, belowTarget, months: plan.months, imageWorst:r.image,
    };
  }
  return { ok: ok && costs * 5n <= revenues * 2n, models: estimates, imageOk,
    image: margin(Number(IMAGE_COST), Number(IMAGE_DEBIT)),
    input: Math.min(...active.map(m => Math.min(m.input, m.cached ?? m.input))),
    output: Math.min(...active.map(m => m.output)),
    bundles, breakdown, portfolio: 1 - Number(costs) / Number(revenues) };
}

// Prices are millionths of a credit. Round up once, never per token or per payment.
export function minimumImageDebit(cost) {
  return valid(cost, 100000000)
    ? Number((BigInt(cost) * IMAGE_DEBIT + IMAGE_COST - 1n) / IMAGE_COST) : NaN;
}

// A multiple in credits per euro of cost is not a profit percentage.
// Compare a unit to its VAT-exclusive revenue before payment and operating costs.
export function unitEconomics(cost, debit, grossPerCredit = 1) {
  if (!valid(cost, 1e11) || !valid(debit, 1e11) || !Number.isFinite(grossPerCredit) || grossPerCredit <= 0) return null;
  const gross = debit * grossPerCredit, net = gross / 1.2;
  return { ratio: debit / cost, gross, net, grossMargin: 1 - cost / net };
}
