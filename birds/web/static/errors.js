// Error codes, in words for people (FR and EN, i18n.js « error.<code> »). The server's own sentence (often English,
// written for an administrator) never takes the card: it goes under « Détails techniques ». Pure: tests/js.

// codes with a sentence of their own (error.<code>); anything else reads error.generic (or error.internal)
export const FRIENDLY_ERRORS = new Set(
  (
    "waking endpoint_down network offline dropped stopped access_code rate_limited confirm_invalid agent_state_used " +
    "quota_reached unauthorized wrong_route " +
    "unknown_model blocked disabled not_configured host_not_allowed https_only invalid_url address bad_request " +
    "demo invalid_model invalid_token port server timeout unreachable attachment_invalid attachment_too_long " +
    "attachment_type cross_origin image_invalid image_too_large image_too_small image_type invalid_mode " +
    "invalid_request message_too_long request_too_large too_large too_many_attachments too_many_messages " +
    "pair_required pair_invalid pair_locked context_too_long context_full models_disabled"
  ).split(" "),
);

// the cause is the configuration (address, token, model name, access code): « Réessayer » would fail the same way,
// the card offers « Ouvrir les réglages » only
export const CONFIG_ERRORS = new Set(
  (
    "access_code unauthorized wrong_route unknown_model blocked disabled not_configured host_not_allowed " +
    "https_only invalid_url address invalid_model invalid_token port invalid_mode pair_required pair_invalid"
  ).split(" "),
);

/** The sentence of a code, or the generic one; never a server's raw text. ``mode``: on the hosted model
 * (« server », « demo ») the visitor has no settings to change and the request is not at fault, so a timeout and
 * the generic failure read a calm line of their own (« error.<code>.hosted »); one's own server or Bird local keep
 * the sentence that points to the settings. */
export function errorText(code, t, mode = "") {
  if (code === "internal") return t("error.internal");
  const hosted = mode === "server" || mode === "demo";
  const key = `error.${code}`;
  const text = FRIENDLY_ERRORS.has(code) ? t(key) : key;
  if (text === key) return t(hosted ? "error.generic.hosted" : "error.generic");
  return hosted && code === "timeout" ? t("error.timeout.hosted") : text;
}

// ---- answers cut before their end (audit « errors-waits », 02/12/2026)

// an answer that stopped before its end: sent back as « interrupted » history, so the model knows it was cut
export const CUT_REASONS = new Set(["stopped", "length", "repetition", "timeout", "interrupted"]);
export const interrupted = (turn) => turn?.resume?.project === true || CUT_REASONS.has(turn?.answer?.stop_reason);
// A question is intact in history, but the next action needs a reply from the user.
export const unfinished = (turn) => turn?.answer?.awaiting_input === true || interrupted(turn);
// cut by the time budget, max_tokens or a lost connection: « Continuer » picks it up where it stopped
const CONTINUABLE = new Set(["length", "timeout", "interrupted"]);

/** Can « Continuer » pick this answer up (words written, cut by the budget or a failure, not by the user)? */
export function continuable(turn) {
  return !!(turn?.answer?.content && CONTINUABLE.has(turn.answer.stop_reason));
}

/** An answer the person stopped, or the connection cut: its words are a partial stream (shown stabilized). */
export const isCut = (answer) => ["stopped", "interrupted"].includes(answer?.stop_reason);

/** The words already streamed are never lost: a stopped or failed turn keeps them as its answer (« stopped » when
 * the person pressed Stop, « interrupted » when the connection or the server failed), so they are saved, shown
 * after a reload, continuable and sent back as interrupted history. Returns the turn, changed in place. */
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

/** A turn saved while it ran (a reload, a closed tab): kept as a dropped error, its words as an interrupted answer.
 * A team's state is rewritten only for a turn that had a team: a plain answer never gets a « Mode Agent » chip. */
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
