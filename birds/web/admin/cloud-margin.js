// Gross margin is a guide. Only the data format determines validity.
// The image model's public name in the console, as people read it everywhere else: the same string as
// IMAGE_PUBLIC_NAME in birds/harness/imagegen.py and birds/web/static/answers-i18n.js (tests/test_image_public_name.py).
export const IMAGE_PUBLIC_NAME = "BirdImage v1";
// The built-in endpoint's stored label is the internal id (IMAGE_BRAND in birds/harness/imagegen.py) and a list saved
// before the rename may still name the old engine: both read as the public name. A form that keeps the public name
// stores the internal id back, so the data stays as the server wrote it (docs/IMAGES.md § 4).
const IMAGE_BRAND = "birdimage";
export const imageEndpointLabel = ep =>
  /qwen/i.test(ep?.label || "") || ep?.label === IMAGE_BRAND ? IMAGE_PUBLIC_NAME : String(ep?.label || ep?.id || "");
export const storedImageLabel = label => (label === IMAGE_PUBLIC_NAME ? IMAGE_BRAND : label);
const valid = (n, max) => Number.isSafeInteger(n) && n > 0 && n <= max;
const baseRates = ["input_micros", "output_micros", "cost_input_micros", "cost_output_micros"];
export const cacheRates = ["cached_input_micros", "cost_cached_input_micros"];
export const modelRates = [...baseRates, ...cacheRates];
const plansByTier = ["free", "essential", "plus", "pro", "max"];
export function includedOnPlan(book, model, plan) {
  const index = id => book.plans.findIndex(p => p.id === id);
  const start = index(model.min_plan ?? "free");
  return model.enabled && index(plan) >= 0 &&
    (model.plan_ids ? model.plan_ids.includes(plan) : start >= 0 && index(plan) >= start);
}

// Mirror birds.web.credit_pricing. One nominal credit is €1 before VAT.
// Apply VAT only to the public plan price, never to the model debit.
export const DEFAULT_MARGIN_BPS = 4000;

export function suggestedDebit(cost, target = DEFAULT_MARGIN_BPS) {
  if (!valid(cost, 1e11) || !Number.isInteger(target) || target < 0 || target >= 10000) return NaN;
  const d = BigInt(10000 - target);
  return Number((BigInt(cost) * 10000n + d - 1n) / d);
}

// Price is monthly even when billed annually. Round down to a hundredth
// of a credit. A free allowance has no price to derive it from.
export function suggestedAllowance(price, target = DEFAULT_MARGIN_BPS) {
  if (!valid(price, 1e7) || !Number.isInteger(target) || target < 0 || target >= 10000) return NaN;
  return Math.floor(price * (10000 - target) / 12000);
}

// A result just below the target must not round up to an apparent success.
// Ignore floating-point noise on an exact target.
export function formatMargin(rate, locale) {
  const format = new Intl.NumberFormat(locale, { style:"percent", maximumFractionDigits:2 }).format;
  const target = DEFAULT_MARGIN_BPS / 10000;
  return rate < target - Number.EPSILON && format(rate) === format(target)
    ? "< " + format(target) : format(rate);
}

export const minimumImageDebit = cost => valid(cost, 1e8) ? suggestedDebit(cost) : NaN;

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

export function cloudMargin(pricing, imageRates, excluded = new Set()) {
  const { models, topup_cents: topup, plans } = pricing || {};
  if (!Array.isArray(plans) || plans.length !== plansByTier.length || !valid(topup, 1e7) || !Array.isArray(models) ||
      !models.length || models.length > 32 || models.some(modelProblem)) return null;
  const ids = new Set(models.map(m => m.id));
  const labels = new Set(models.map(m => m.label.toLowerCase()));
  if (!ids.has("bird35") || ids.size !== models.length || labels.size !== models.length) return null;
  for (const [i, plan] of plans.entries()) {
    if (!plan || plan.id !== plansByTier[i] ||
        plan.months !== (i === 1 ? 12 : 1) || !valid(plan.credit_cents, 1e7) ||
        (i === 0 ? plan.price_cents !== 0 : !valid(plan.price_cents, 1e7))) return null;
  }
  const estimates = models.map(m => {
    const gross = key => m[key] ? unitEconomics(m["cost_" + key], m[key]).grossMargin : null;
    return { input:gross("input_micros"), output:gross("output_micros"), cached:gross("cached_input_micros") };
  });
  const imageKnown = Array.isArray(imageRates) && imageRates.every(r =>
    valid(r?.cost_micros, 1e8) && valid(r?.price_micros, 1e8));
  const images = imageKnown ? imageRates.map(r => r.cost_micros / r.price_micros) : [];
  const breakdown = {};
  for (const plan of plans) {
    const available = models.filter(m => includedOnPlan(pricing, m, plan.id));
    const text = available.flatMap(m => ["input_micros","output_micros","cached_input_micros"]
      .filter(k => m[k]).map(k => m["cost_" + k] / m[k]));
    const withImages = plan.id !== "free" && !excluded.has(plan.id);
    // One shared allowance. Full use at the highest cost per credit, never
    // a full text budget PLUS a full image budget. No assumed subscriber mix.
    const costPerCredit = Math.max(0, ...text, ...(withImages ? images : []));
    const credits = plan.credit_cents / 100, gross = plan.price_cents / 100;
    const net = gross / 1.2, inference = credits * costPerCredit;
    breakdown[plan.id] = {
      gross, net, credits, inference, costPerCredit, result:net - inference,
      allowanceMargin:net ? 1 - credits / net : null,
      modelMargin:costPerCredit > 0 ? 1 - costPerCredit : null,
      margin:net ? 1 - inference / net : null, months:plan.months,
      imageIncluded:withImages && images.length > 0, imageUnknown:withImages && !imageKnown,
      available:costPerCredit > 0,
    };
  }
  return { models:estimates, breakdown };
}

// A multiple in credits per euro of cost is not a profit percentage.
export function unitEconomics(cost, debit) {
  if (!valid(cost, 1e11) || !valid(debit, 1e11)) return null;
  return { ratio: debit / cost, net: debit, grossMargin: 1 - cost / debit };
}
