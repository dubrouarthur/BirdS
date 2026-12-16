// Localized error.<code> messages. Keep raw server text in technical details.
export const FRIENDLY_ERRORS = new Set(
  (
    "waking endpoint_down network offline dropped stopped access_code rate_limited confirm_invalid agent_state_used " +
    "quota_reached plan_restricted plan_unavailable unauthorized wrong_route unconfirmed " +
    "unknown_model blocked disabled not_configured host_not_allowed https_only invalid_url address bad_request " +
    "demo invalid_model invalid_token port server timeout unreachable attachment_invalid attachment_too_long attachment_upload attachment_total attachment_busy " +
    "attachment_type cross_origin image_invalid image_too_large image_too_small image_type invalid_mode " +
    "invalid_request message_too_long request_too_large too_large too_many_attachments too_many_messages " +
    "pair_required pair_invalid pair_locked context_too_long context_full models_disabled factory_notice_required"
  ).split(" "),
);

// Offer settings instead of a futile retry.
export const CONFIG_ERRORS = new Set(
  (
    "access_code unauthorized wrong_route unknown_model blocked disabled not_configured host_not_allowed " +
    "https_only invalid_url address invalid_model invalid_token port invalid_mode pair_required pair_invalid"
  ).split(" "),
);

export const planFeature = value =>
  ["chat", "agent", "files", "studio", "connectors", "reflexion"].includes(value) ? value : "";

// Hosted accounts cannot change the endpoint settings.
export function errorText(code, t, mode = "", feature = "") {
  if (code === "monthly_unavailable") return t("md.unavailable");
  if (code === "monthly_limit_reached") return t("md.limit");
  if (code === "plan_restricted" && planFeature(feature)) return t(`error.plan_restricted.${feature}`);
  if (code === "internal") return t("error.internal");
  const hosted = mode === "server" || mode === "demo";
  const key = `error.${code}`;
  const text = FRIENDLY_ERRORS.has(code) ? t(key) : key;
  if (text === key) return t(hosted ? "error.generic.hosted" : "error.generic");
  return hosted && code === "timeout" ? t("error.timeout.hosted") : text;
}

// Mark interrupted history so the model can pick it up.
export const CUT_REASONS = new Set(["stopped", "length", "repetition", "timeout", "interrupted"]);
export const interrupted = (turn) => turn?.resume?.project === true || CUT_REASONS.has(turn?.answer?.stop_reason);
// A question is intact in history, but the next action needs a reply from the user.
export const unfinished = (turn) => turn?.answer?.awaiting_input === true || interrupted(turn);
const CONTINUABLE = new Set(["length", "timeout", "interrupted"]);

// Continue only when the user did not stop the answer.
export function continuable(turn) {
  return !!(turn?.answer?.content && CONTINUABLE.has(turn.answer.stop_reason));
}

/** An answer the person stopped, or the connection cut: its words are a partial stream (shown stabilized). */
export const isCut = (answer) => ["stopped", "interrupted"].includes(answer?.stop_reason);

// Preserve streamed text on the turn for display, storage and continuation.
export function keepPartial(turn) {
  if (!turn || turn.answer || !String(turn.text || "").trim()) return turn;
  if (turn.status !== "stopped" && turn.status !== "error") return turn;
  turn.answer = {
    content: turn.text,
    sources: [],
    draft_email: null,
    stop_reason: turn.status === "stopped" ? "stopped" : "interrupted",
  };
  return turn;
}

// Restoring a running turn must preserve whether a team was involved.
export function droppedTurn(turn, message) {
  const out = { ...turn, status: "error", error: { code: "dropped", message } };
  if (turn.crew) out.crew = { ...turn.crew, next: "", done: { ok: false, dropped: true, caveats: [] } };
  return keepPartial(out);
}

/** Seconds to wait from a Retry-After header (seconds or an HTTP date); `fallback` when absent or odd. */
export function retryAfter(value, fallback = 30, now = Date.now()) {
  const v = String(value ?? "").trim();
  if (!v) return fallback;
  if (/^\d+$/.test(v)) return Math.min(600, Math.max(1, Number(v)));
  const at = Date.parse(v);
  return Number.isFinite(at)
    ? Math.min(600, Math.max(1, Math.ceil((at - now) / 1000)))
    : fallback;
}
