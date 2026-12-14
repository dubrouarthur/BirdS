// « Comparer les modèles » (the Arena), without the DOM (tests/js/arena-data.test.mjs): the same message sent to two
// of Bird's models side by side, each answer read from its own /api/chat stream. Which models, the request body, the
// SSE frames, one side's state from its events and the figures shown under each answer (time, tokens, speed,
// energy). Every figure comes from the server's own « usage » event; nothing here is estimated by the page.
import { CUT_REASONS } from "./errors.js";
import { catalogVersion, cloudUsage, explicitModel, hostedModels } from "./model-picker-data.js";

/** A Cloud comparison requires two deliberate, distinct choices in the same live offer. */
export function cloudPair(health, version, selected) {
  const usage = cloudUsage(health);
  if (!version || (usage?.version ?? catalogVersion(health)) !== version ||
      usage?.percent >= 100 || health.model_choice !== true ||
      selected.length !== 2 || !selected[0] || !selected[1] || selected[0] === selected[1]) return [];
  const models = hostedModels(health);
  const pair = selected.map(id => models.find(m => m.id === id && m.available));
  return pair.every(Boolean) ? pair : [];
}

export const ARENA_MAX_CHARS = 4000; // the message compared (a question, not a document)

/** The Arena is offered with the hosted models (or Bird local) when the selector lists at least two of them. */
export function arenaOffered(health, mode) {
  return (mode === "server" || mode === "local") && hostedModels(health).length > 1;
}

/**
 * The two models compared, left then right: the one the person uses now first, then the other one (Bird 35B against
 * Bird S 4B). Each with its label and, when it cannot answer here, the reason the selector gives.
 */
export function arenaPair(health, current, lang = "fr") {
  const lg = lang === "en" ? "en" : "fr";
  const list = hostedModels(health).filter(m => !explicitModel(m.id));
  if (list.length < 2) return [];
  const first = list.find((m) => m.id === current && m.available) || list.find((m) => m.available) || list[0];
  const second = list.find((m) => m.id !== first.id && m.available) || list.find((m) => m.id !== first.id);
  return [first, second].map((m) => ({
    id: m.id,
    label: m.label,
    available: m.available,
    reason: m.available ? "" : (m.reasonText?.[lg] || (lg === "en" ? "Not available here" : "Indisponible ici")),
  }));
}

/** The body of one side's request: a temporary chat of one message (never kept, never a memo), no team, no tool
 *  forced; the same reasoning choice on both sides. */
export function arenaBody(text, model, { lang = "fr", reflexion = "auto", thinking = true, tz = "" } = {}) {
  return {
    messages: [{ role: "user", content: String(text || "").slice(0, ARENA_MAX_CHARS) }],
    temporary: true,
    model,
    lang,
    thinking: !!thinking,
    reflexion,
    agent: "off",
    ...(tz ? { tz } : {}),
  };
}

export { sseEvents, sseFrames } from "./studio-data.js";

/** A side before its first event. */
export function newSide(model) {
  return { model: model.id, label: model.label, status: model.available ? "idle" : "off", reason: model.reason || "",
    text: "", answer: "", steps: 0, thinking: false, thought_s: 0, usage: null, error: "", notice: null, started: 0, ended: 0 }; // prettier-ignore
}

/** One event of a side's stream into its state; true when something shown changed. */
export function applyArena(side, event, now = Date.now()) {
  if (!side || !event || typeof event !== "object") return false;
  switch (event.type) {
    case "reasoning_live":
      side.thinking = true;
      return true;
    case "thought":
      side.thinking = false;
      side.thought_s = Math.round(((side.thought_s || 0) + (Number(event.seconds) || 0)) * 10) / 10;
      return true;
    case "step":
      if (event.status === "running") side.steps += 1;
      return true;
    case "delta":
      side.thinking = false;
      side.text += String(event.content ?? "");
      return true;
    case "delta_reset":
      side.text = "";
      return true;
    case "answer":
      side.cut = CUT_REASONS.has(event.stop_reason);
      side.answer = String(event.content ?? "");
      if (side.answer.trim()) side.text = "";
      else side.answer = "";
      return true;
    case "usage":
      side.usage = cleanUsage(event);
      return true;
    case "notice": {
      // another model answered this message (birds/web/models_web.py): said on the side, never hidden
      const m = event.message;
      if (m && typeof m === "object")
        side.notice = { fr: String(m.fr || m.en || "").slice(0, 200), en: String(m.en || m.fr || "").slice(0, 200) };
      return true;
    }
    case "error":
      side.error = String(event.message || "").slice(0, 300) || "error";
      side.status = "error";
      side.ended = now;
      return true;
    case "final":
    case "done":
      if (side.status === "running") side.status = side.cut ? "stopped" : side.answer ? "done" : "error";
      if (!side.ended) side.ended = now;
      return true;
    default:
      return false;
  }
}

/** A side's notice in the person's language (the server sends both). */
export const noticeText = (side, lang = "fr") => (side?.notice ? side.notice[lang === "en" ? "en" : "fr"] || "" : "");

function cleanUsage(u) {
  const num = (v) => (Number.isFinite(Number(v)) && v !== null && v !== "" ? Number(v) : null);
  return {
    seconds: num(u.seconds),
    first_token_seconds: num(u.first_token_seconds),
    prompt_tokens: num(u.prompt_tokens),
    completion_tokens: num(u.completion_tokens),
    tokens_kind: typeof u.tokens_kind === "string" ? u.tokens_kind : "counted",
    energy_wh: num(u.energy_wh),
    energy_kind: u.energy_kind === "measured" || u.energy_kind === "estimated" ? u.energy_kind : null,
    model_id: typeof u.model_id === "string" ? u.model_id.slice(0, 40) : "",
    model_label: typeof u.model_label === "string" ? u.model_label.slice(0, 40) : "",
  };
}

/**
 * The figures under one answer, as {key, value} the page formats: time, output tokens, speed (tokens per second of
 * the whole turn), energy (with « ≈ » when estimated). A figure the server did not give is left out, never guessed.
 */
export function sideFigures(side) {
  const u = side?.usage;
  if (!u) return [];
  const out = [];
  if (u.seconds !== null && u.seconds > 0) out.push({ key: "time", value: u.seconds });
  if (u.completion_tokens !== null && u.completion_tokens > 0) {
    out.push({ key: "tokens", value: u.completion_tokens, estimated: u.tokens_kind !== "counted" });
    if (u.seconds > 0) out.push({ key: "speed", value: Math.round((u.completion_tokens / u.seconds) * 10) / 10 });
  }
  if (u.energy_wh !== null && u.energy_kind) out.push({ key: "energy", value: u.energy_wh, kind: u.energy_kind });
  return out;
}

/** Which side was faster and which used less energy, when both said it (never a winner on a missing figure). */
export function arenaVerdict(a, b) {
  const fig = (s, k) => sideFigures(s).find((f) => f.key === k)?.value ?? null;
  const pick = (k) => {
    const x = fig(a, k);
    const y = fig(b, k);
    if (x === null || y === null || x === y) return null;
    return x < y ? 0 : 1;
  };
  return { faster: pick("time"), lighter: pick("energy") };
}
