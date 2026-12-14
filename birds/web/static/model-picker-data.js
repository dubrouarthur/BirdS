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
const extension = id => typeof id === "string" && /^ext-[a-z0-9-]{1,36}$/.test(id);
export const explicitModel = id => EXPLICIT.has(id) || extension(id);
const provider = /(?:\s+via\s+)?\b(?:Hugging\s*Face(?:\s+Inference Providers?)?|OVH(?:cloud)?(?:\s+AI Endpoints)?|Inference Providers?)\b/i;
const cleanName = name => name.replace(provider, "").trim();
export function shortName(name) {
  if (name.length <= 8) return name;
  const size = name.match(/\b\d{1,3}B\b/i)?.[0];
  const family = name.match(/^(Qwen|Mistral|Ministral|Inkling|GPT[- ]?OSS)/i)?.[0];
  if (!family) return name.split(/[ -]/)[0].slice(0, 7);
  if (!size) return family;
  const title = /^GPT/i.test(family) ? "OSS" : /^Ministral/i.test(family) ? "Min" : family;
  return title + (title.length + size.length > 7 ? "" : " ") + size;
}
const validLabel = name => typeof name === "string" && /^[\p{L}0-9 .()+_-]{1,48}$/u.test(name)
  && !!cleanName(name) && !/(?:hf_|sk-)[a-z0-9]{12}/i.test(name);
export function catalogVersion(h) {
  const v = h?.catalog_version;
  return h?.monthly_tracking === true && !h.cloud_usage && Number.isSafeInteger(v) && v > 0 ? v : null;
}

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
  return list.filter(m => typeof m?.id === "string" && ID.test(m.id) && typeof m.label === "string"
    && (!m.id.startsWith("ext-") || (extension(m.id) && validLabel(m.label))));
}

// Collapse old duplicate routes without mixing capabilities.
export function publicModels(health) {
  const list = routes(health);
  const birds = list.filter(m => bird35(m.id));
  const active = birds.find(m => m.default === true && m.available === true)
    || birds.find(m => m.available === true) || birds.find(m => m.default === true) || birds[0];
  const seen = new Set();
  return list.filter(m => (!bird35(m.id) || m === active) && !seen.has(m.id) && seen.add(m.id))
    .map(m => m === active ? { ...m, label: BRAND } : m);
}

export function hostedModels(health) {
  return publicModels(health).map((m) => ({
      id: m.id,
      label: extension(m.id) ? cleanName(m.label) : m.label.slice(0, 40),
      description: line(m.description),
      intensity: ["higher", "high"].includes(m.intensity) ? m.intensity : "standard",
      available: m.available === true,
      reason: typeof m.reason === "string" ? m.reason : null,
      reasonText: m.reason_text ? line(m.reason_text) : null,
      local: m.local !== false,
      isDefault: m.default === true,
      caps: caps(m.capabilities, extension(m.id)),
    }));
}

function caps(c, partner) {
  if (!c || typeof c !== "object") return null;
  const n = Number(c.context_tokens);
  return {
    images: c.images === "native" || c.images === "read" ? c.images : null,
    thinking: partner ? c.thinking === true || c.effort === true : c.thinking !== false,
    effort: c.effort === true,
    tools: partner ? c.tools === true : c.tools !== false,
    context: Number.isFinite(n) && n > 0 ? n : null,
    effortLevels: efforts(c.effort_levels),
  };
}

const EFFORTS = ["off", "none", "minimal", "low", "medium", "high", "xhigh", "max"];

function efforts(v) {
  if (!v || typeof v !== "object") return null;
  const out = {};
  for (const [k, e] of Object.entries(v)) if (/^[a-z]{1,20}$/.test(k) && EFFORTS.includes(e)) out[k] = e;
  return Object.keys(out).length ? out : null;
}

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

export function capsOf(chosen, health, mode) {
  const id = effectiveModel(chosen, health, mode);
  return hostedModels(health).find((m) => m.id === id)?.caps || null;
}

export const acceptsImages = (chosen, health, mode) => {
  const c = capsOf(chosen, health, mode);
  return !c || c.images !== null;
};

// Checks and reviews remain configurable even without native reasoning.
export function reasoningControl(chosen, health, mode) {
  const id = effectiveModel(chosen, health, mode);
  const caps = hostedModels(health).find(m => m.id === id)?.caps;
  if (!caps || caps.thinking) return "model";
  return mode === "server" && !health?.bird_local && caps.tools && (id === FACTORY || explicitModel(id)) ? "agent" : null;
}

export const offersThinking = (...args) => reasoningControl(...args) === "model";

export const pickerShown = (health, mode) =>
  (mode === "server" && (!!cloudUsage(health) || health?.monthly_tracking === true ||
    (health?.model_choice === true && hostedModels(health).length > 0))) ||
  ((mode === "server" || mode === "local") && hostedModels(health).length > 1);

// Automatic selection never sends a model id.
export const autoPicked = (health, mode) => mode === "server" && health?.model_choice === false;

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
    const hints = capabilityHints(m, lg);
    const text = cloud && SPECIALTY.has(m.id) ? SPECIALTY.get(m.id)[lg === "en" ? 1 : 0] : m.description[lg];
    return {
      id: m.id,
      label: m.label,
      line: provider.test(text) ? hints.slice(0, 2).join(" · ") ||
        (lg === "en" ? "External model" : "Modèle externe") : text,
      intensity: INTENSITY[lg][m.intensity] || "",
      disabled: !available,
      isDefault: auto ? m.id === inUse : m.isDefault,
      reason: why ? (provider.test(why[lg]) ? (lg === "en" ? "Unavailable" : "Indisponible") : why[lg]) : "",
      reasonCode: offLocal ? "online_only" : available ? null : auto && m.available ? "standby" : m.reason || "not_configured",
      hints,
    };
  });
}

export function effectiveModel(chosen, health, mode) {
  if (mode === "server" && health?.cloud_usage?.unavailable) return "";
  const list = pickerRows(health, mode);
  const rows = list.filter(r => !explicitModel(r.id) || chosen === r.id);
  const row = !autoPicked(health, mode) && rows.find((r) => r.id === chosen && !r.disabled);
  if (row) return row.id;
  if (mode === "server" && (explicitModel(chosen) ||
      (list.some(r => explicitModel(r.id)) && !rows.some(r => !r.disabled)))) return "";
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

export function modelForRequest(chosen, health, mode) {
  if (mode !== "server" || autoPicked(health, mode)) return undefined;
  const id = effectiveModel(chosen, health, mode);
  return id && (routes(health).length > 1 || explicitModel(id) || (cloudUsage(health) && id !== FACTORY))
    ? id : undefined;
}

/** Comparisons bind a draft to the displayed offer, independently of live consumption updates. */
export function cloudOffer(chosen, health, mode) {
  if (mode === "server" && health?.cloud_usage?.unavailable) return { id: "", version: null, key: "unavailable" };
  if (mode !== "server") return null;
  const usage = cloudUsage(health);
  let id = effectiveModel(chosen, health, mode);
  if (!usage && id && (!explicitModel(id) || !health?.monthly_tracking)) return null;
  const version = usage?.version ?? catalogVersion(health);
  if (!usage && !version) id = "";
  return { id, version, key: `cloud:${id}:${version || ""}` };
}

/** A hosted route, not a stored preference. Automatic selection and a single model omit body.model. */
export function factoryRoute(chosen, health, mode) {
  if (mode !== "server" || health?.bird_local || health?.models_off || health?.model_state === "off") return "";
  if (explicitModel(chosen) && modelForRequest(chosen, health, mode) === chosen) return chosen;
  if (health?.model_state !== "ready") return "";
  if (!Array.isArray(health.models) || !health.models.some(row => row?.id === FACTORY && row.available === true)) return "";
  return effectiveModel(chosen, health, mode) === FACTORY ? FACTORY : "";
}

export function labelOf(id, health, fallback = "") {
  if (bird35(id)) return BRAND;
  return hostedModels(health).find((m) => m.id === id)?.label || fallback;
}

/** Public receipt name for this answer. Never echo provider metadata or infer it from today's picker. */
export function receiptModel(usage) {
  if (extension(usage?.model_id)) return validLabel(usage.model_label) ? cleanName(usage.model_label) : "";
  if (EXPLICIT.has(usage?.model_id)) return EXPLICIT.get(usage.model_id);
  const known = usage?.model_id ? bird35(usage.model_id) : legacyName(usage?.model_label);
  return known ? BRAND : "";
}
