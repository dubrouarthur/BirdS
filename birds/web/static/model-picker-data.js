// The model selector's logic, without the DOM (tests/js/model-picker.test.mjs): which hosted models /api/health
// lists (birds/harness/models.py), which can be chosen here, which one a message is sent with, and the name that
// says which model answered a turn. The server checks the choice again (birds/web/models_web.py).

export const DEFAULT_MODEL = "bird-s-4b";
const ID = /^[a-z0-9-]{1,40}$/;

const line = (v) =>
  v && typeof v === "object"
    ? { fr: String(v.fr || "").slice(0, 160), en: String(v.en || v.fr || "").slice(0, 160) }
    : { fr: "", en: "" };

/** The models /api/health lists, cleaned (an unknown shape is left out); [] when there is no choice to make. */
export function hostedModels(health) {
  const list = Array.isArray(health?.models) ? health.models : [];
  return list
    .filter((m) => m && typeof m.id === "string" && ID.test(m.id) && typeof m.label === "string")
    .map((m) => ({
      id: m.id,
      label: m.label.slice(0, 40),
      description: line(m.description),
      available: m.available === true,
      reason: typeof m.reason === "string" ? m.reason : null,
      reasonText: m.reason_text ? line(m.reason_text) : null,
      local: m.local !== false,
      isDefault: m.default === true,
    }));
}

/** The selector is shown with the hosted model or Bird local, and only when there is more than one model. */
export const pickerShown = (health, mode) =>
  (mode === "server" || mode === "local") && hostedModels(health).length > 1;

/** The rows of the selector for this way of running Bird: Bird local runs the models made for it only. */
export function pickerRows(health, mode, lang = "fr") {
  const lg = lang === "en" ? "en" : "fr";
  const ONLINE = { fr: "En ligne uniquement", en: "Online only" };
  return hostedModels(health).map((m) => {
    const offLocal = mode === "local" && !m.local;
    const available = offLocal ? false : m.available;
    const why = offLocal ? ONLINE : available ? null : m.reasonText || { fr: "Bientôt disponible", en: "Coming soon" };
    return {
      id: m.id,
      label: m.label,
      line: m.description[lg],
      disabled: !available,
      reason: why ? why[lg] : "",
      reasonCode: offLocal ? "online_only" : available ? null : m.reason || "not_configured",
    };
  });
}

/** The model the next message goes with: the stored choice when it can answer here, else the default. */
export function effectiveModel(chosen, health, mode) {
  const rows = pickerRows(health, mode);
  const row = rows.find((r) => r.id === chosen && !r.disabled);
  if (row) return row.id;
  return (rows.find((r) => r.id === DEFAULT_MODEL && !r.disabled) || rows.find((r) => !r.disabled))?.id || DEFAULT_MODEL;
}

/** The request body's ``model``: only for the hosted model, and only when there is a choice (an older server or one
 *  with a single model gets nothing new). */
export function modelForRequest(chosen, health, mode) {
  return mode === "server" && pickerShown(health, mode) ? effectiveModel(chosen, health, mode) : undefined;
}

/** The product name of ``id`` from /api/health, or ``fallback``. */
export function labelOf(id, health, fallback = "") {
  return hostedModels(health).find((m) => m.id === id)?.label || fallback;
}

/** The name of the model that answered a turn (its usage event), or ``fallback`` (older turns, other modes). */
export function answeredBy(usage, fallback = "") {
  const label = usage && typeof usage.model_label === "string" ? usage.model_label.slice(0, 40) : "";
  return label || fallback;
}
