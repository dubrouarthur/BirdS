// The model selector's logic, without the DOM (tests/js/model-picker.test.mjs): which hosted models /api/health
// lists (birds/harness/models.py), which can be chosen here and which one a message is sent with.
// The server checks the choice again (birds/web/models_web.py).

export const DEFAULT_MODEL = "bird-s-4b";
const FACTORY = "bird-35b-factory";
const bird35 = id => id === FACTORY || id === "bird-35b";
const BRAND = "Bird35B";
const legacyName = label => /^Bird(?:\s?35B|(?:\s?35B?)?\s(?:Factory|Full))$/i.test(label || "");
export const publicLabel = label => legacyName(label) ? BRAND : label;
const EXPLICIT = new Map([
  ["gpt-oss-120b", "GPT-OSS 120B"], ["deepseek-v41-flash", "DeepSeek V4.1 Flash"],
  ["qwen3-coder", "Qwen3 Coder"], ["qwen3-vl", "Qwen3 VL"],
  ["deepseek-v4-pro", "DeepSeek V4 Pro"], ["mimo-v26-pro", "MiMo V2.6 Pro"],
]);
export const explicitModel = id => EXPLICIT.has(id);

/** Only the monthly percentage belongs in the chat. Zero and a full allowance are both meaningful. */
export function cloudUsage(health) {
  const u = health?.cloud_usage;
  if (!u || !Number.isFinite(u.percent) || u.percent < 0 || u.percent > 100 ||
      typeof u.month !== "string" || !/^\d{4}-(0[1-9]|1[0-2])$/.test(u.month)) return null;
  return { percent: u.percent, month: u.month, simulation: u.simulation === true,
    version: Number.isSafeInteger(u.version) && u.version > 0 ? u.version : null };
}

export function monthlyUse(usage, lang) {
  const en = lang === "en";
  const percent = (usage.percent / 100).toLocaleString(en ? "en-GB" : "fr-FR",
    { style: "percent", maximumFractionDigits: 2 });
  const label = en ? "Monthly usage" : "Consommation du mois";
  const note = usage.simulation ? (en ? "Estimate" : "Estimation") : "";
  return { label, percent, note };
}

const INTENSITY = {
  fr: { higher: "Consommation plus rapide", high: "Consommation élevée" },
  en: { higher: "Uses your allowance faster", high: "High usage" },
};
const SPECIALTY = new Map([
  [FACTORY, ["Documents et outils", "Documents and tools"]],
  ["bird-35b", ["Documents et outils", "Documents and tools"]],
  ["gpt-oss-120b", ["Raisonnement et outils", "Reasoning and tools"]],
  ["deepseek-v41-flash", ["Textes longs et images", "Long documents and images"]],
  ["deepseek-v4-pro", ["Analyse approfondie", "In-depth analysis"]],
  ["qwen3-coder", ["Code et outils", "Coding and tools"]],
  ["qwen3-vl", ["Images et documents", "Images and documents"]],
  ["mimo-v26-pro", ["Textes longs et outils", "Long documents and tools"]],
]);
const ID = /^[a-z0-9-]{1,40}$/;

const line = (v) =>
  v && typeof v === "object"
    ? { fr: String(v.fr || "").slice(0, 160), en: String(v.en || v.fr || "").slice(0, 160) }
    : { fr: "", en: "" };

function routes(health) {
  const list = Array.isArray(health?.models) ? health.models : [];
  return list.filter((m) => m && typeof m.id === "string" && ID.test(m.id) && typeof m.label === "string");
}

/** Older registries can list both routes. Display only the server's preferred available route,
 * keeping its actual id, capability, intensity and energy data together. */
export function publicModels(health) {
  const list = routes(health);
  const birds = list.filter(m => bird35(m.id));
  const active = birds.find(m => m.default === true && m.available === true)
    || birds.find(m => m.available === true) || birds.find(m => m.default === true) || birds[0];
  const index = list.indexOf(active);
  return list.filter((m, i) => !bird35(m.id) || i === index)
    .map(m => m === active ? { ...m, label: BRAND } : m);
}

/** The models /api/health lists, cleaned (an unknown shape is left out); [] when there is no choice to make. */
export function hostedModels(health) {
  return publicModels(health).map((m) => ({
      id: m.id,
      label: m.label.slice(0, 40),
      description: line(m.description),
      intensity: ["higher", "high"].includes(m.intensity) ? m.intensity : "standard",
      available: m.available === true,
      reason: typeof m.reason === "string" ? m.reason : null,
      reasonText: m.reason_text ? line(m.reason_text) : null,
      local: m.local !== false,
      isDefault: m.default === true,
      caps: caps(m.capabilities),
    }));
}

/** What a model can do, from /api/health (birds/harness/models.py ``capabilities``); null for an older server. */
function caps(c) {
  if (!c || typeof c !== "object") return null;
  const n = Number(c.context_tokens);
  return {
    images: c.images === "native" || c.images === "read" ? c.images : null,
    thinking: c.thinking !== false,
    effort: c.effort === true,
    tools: c.tools !== false,
    context: Number.isFinite(n) && n > 0 ? n : null,
    effortLevels: efforts(c.effort_levels),
  };
}

const EFFORTS = ["off", "none", "low", "medium", "high", "xhigh", "max"]; // the 35B template's own levels (chat_template_35b.jinja)

/** The model's effort per Mode Réflexion level ({colibri: "off", faucon: "high", …}), null when it has none. */
function efforts(v) {
  if (!v || typeof v !== "object") return null;
  const out = {};
  for (const [k, e] of Object.entries(v)) if (/^[a-z]{1,20}$/.test(k) && EFFORTS.includes(e)) out[k] = e;
  return Object.keys(out).length ? out : null;
}

/** « 8 k », « 128 k », « 1 M » (tokens of context, the way people read it). */
export function shortTokens(n) {
  if (!n) return "";
  if (n >= 1_000_000) return `${Math.round(n / 104_857.6) / 10} M`.replace(".0 ", " ").replace(".", ",");
  return `${Math.round(n / 1024)} k`;
}

const HINTS = {
  fr: { native: "Voit les images", read: "Lit les images", deep: "Réflexion approfondie", think: "Réflexion",
        tools: "Outils", ctx: "Contexte {n}" },
  en: { native: "Sees images", read: "Reads images", deep: "Deep reasoning", think: "Reasoning",
        tools: "Tools", ctx: "{n} context" },
};

/** The short capability hints of a selector row (« Voit les images · Réflexion approfondie · Outils · Contexte 1 M »),
 *  [] for an older server that does not say. */
export function capabilityHints(model, lang = "fr") {
  const c = model?.caps;
  if (!c) return [];
  const w = HINTS[lang === "en" ? "en" : "fr"];
  const out = [];
  if (c.images) out.push(w[c.images]);
  if (c.thinking) out.push(c.effort ? w.deep : w.think);
  if (c.tools) out.push(w.tools);
  if (c.context) out.push(w.ctx.replace("{n}", lang === "en" ? shortTokens(c.context).replace(" ", "").replace(",", ".") : shortTokens(c.context)));
  return out;
}

/** The capabilities of the model the next message goes with (null: unknown, an older server: nothing is refused). */
export function capsOf(chosen, health, mode) {
  const id = effectiveModel(chosen, health, mode);
  return hostedModels(health).find((m) => m.id === id)?.caps || null;
}

/** Images can be attached for this model: unknown capabilities (an older server, the demo) keep today's behaviour. */
export const acceptsImages = (chosen, health, mode) => {
  const c = capsOf(chosen, health, mode);
  return !c || c.images !== null;
};

/** The Mode Réflexion pill is offered for this model (hidden for a model that cannot reason). */
export const offersThinking = (chosen, health, mode) => {
  const c = capsOf(chosen, health, mode);
  return !c || c.thinking;
};

/** A Cloud account can check its monthly usage even with a single model. */
export const pickerShown = (health, mode) =>
  (mode === "server" && !!cloudUsage(health)) || ((mode === "server" || mode === "local") && hostedModels(health).length > 1);

/** Bird chooses the model (/api/health ``model_choice: false``, birds/harness/models.py PRIORITY): the menu shows
 *  the one in use and the others on standby, none can be picked, and no ``model`` is sent. */
export const autoPicked = (health, mode) => mode === "server" && health?.model_choice === false;

/** The rows of the selector for this way of running Bird: Bird local runs the models made for it only. */
export function pickerRows(health, mode, lang = "fr") {
  const lg = lang === "en" ? "en" : "fr";
  const ONLINE = { fr: "En ligne uniquement", en: "Online only" };
  const STANDBY = { fr: "En réserve", en: "On standby" };
  const auto = autoPicked(health, mode);
  const cloud = mode === "server" && cloudUsage(health);
  const list = hostedModels(health).filter(m => !explicitModel(m.id) || (!auto && mode === "server"));
  const inUse = auto ? (list.find((m) => m.isDefault && m.available) || list.find((m) => m.available))?.id : null;
  return list.map((m) => {
    const offLocal = mode === "local" && !m.local;
    // chosen by Bird: the model in use is the only one « on », the others wait in reserve (or say why they cannot)
    const available = offLocal ? false : auto ? m.id === inUse : m.available;
    const why = offLocal ? ONLINE : available ? null : auto && m.available ? STANDBY
      : m.reasonText || { fr: "Bientôt disponible", en: "Coming soon" };
    return {
      id: m.id,
      label: m.label,
      line: cloud && SPECIALTY.has(m.id) ? SPECIALTY.get(m.id)[lg === "en" ? 1 : 0] : m.description[lg],
      intensity: INTENSITY[lg][m.intensity] || "",
      disabled: !available,
      isDefault: auto ? m.id === inUse : m.isDefault,
      reason: why ? why[lg] : "",
      reasonCode: offLocal ? "online_only" : available ? null : auto && m.available ? "standby" : m.reason || "not_configured",
      hints: capabilityHints(m, lg),
    };
  });
}

/** The model the next message goes with: the stored choice when it can answer here, else the default. */
export function effectiveModel(chosen, health, mode) {
  if (mode === "server" && health?.cloud_usage?.unavailable) return "";
  const rows = pickerRows(health, mode).filter(r => !explicitModel(r.id) || chosen === r.id);
  const row = !autoPicked(health, mode) && rows.find((r) => r.id === chosen && !r.disabled);
  if (row) return row.id;
  // An offer can disappear between two tab visits. Require a new choice, including for a one-row catalogue.
  if (mode === "server" && cloudUsage(health) &&
      ((chosen && !autoPicked(health, mode)) || !rows.some(r => !r.disabled))) return "";
  // With automatic routing no id is sent. Keep the name of the hosted model during maintenance.
  if (autoPicked(health, mode) && !rows.some(r => !r.disabled))
    return hostedModels(health).find(m => m.isDefault && m.reason === "down")?.id || DEFAULT_MODEL;
  // no choice made: the model the server starts conversations on (Bird 35B when it is ready), else the default
  return (
    (rows.find((r) => r.isDefault && !r.disabled) ||
      rows.find((r) => r.id === DEFAULT_MODEL && !r.disabled) ||
      rows.find((r) => !r.disabled))?.id || DEFAULT_MODEL
  );
}

/** The request body's ``model``: only for the hosted model, and only when there is a choice (an older server or one
 *  with a single model gets nothing new). */
export function modelForRequest(chosen, health, mode) {
  if (mode !== "server" || autoPicked(health, mode)) return undefined;
  const id = effectiveModel(chosen, health, mode);
  return id && (routes(health).length > 1 || explicitModel(id) || (cloudUsage(health) && id !== FACTORY))
    ? id : undefined;
}

/** Comparisons bind a draft to the displayed offer, independently of live consumption updates. */
export function cloudOffer(chosen, health, mode) {
  if (mode === "server" && health?.cloud_usage?.unavailable) return { id: "", version: null, key: "unavailable" };
  const usage = mode === "server" && cloudUsage(health);
  if (!usage) return null;
  const id = effectiveModel(chosen, health, mode);
  return { id, version: usage.version, key: `cloud:${id}:${usage.version || ""}` };
}

/** A hosted route, not a stored preference. Automatic selection and a single model omit body.model. */
export function factoryRoute(chosen, health, mode) {
  if (mode !== "server" || health?.bird_local || health?.models_off || health?.model_state === "off") return "";
  if (explicitModel(chosen) && modelForRequest(chosen, health, mode) === chosen) return chosen;
  if (health?.model_state !== "ready") return "";
  if (!Array.isArray(health.models) || !health.models.some(row => row?.id === FACTORY && row.available === true)) return "";
  return effectiveModel(chosen, health, mode) === FACTORY ? FACTORY : "";
}

/** The product name of ``id`` from /api/health, or ``fallback``. */
export function labelOf(id, health, fallback = "") {
  if (bird35(id)) return BRAND;
  return hostedModels(health).find((m) => m.id === id)?.label || fallback;
}

/** Public receipt name for this answer. Never echo provider metadata or infer it from today's picker. */
export function receiptModel(usage) {
  if (explicitModel(usage?.model_id)) return EXPLICIT.get(usage.model_id);
  const known = usage?.model_id ? bird35(usage.model_id) : legacyName(usage?.model_label);
  return known ? BRAND : "";
}
