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
    "pair_required pair_invalid pair_locked context_too_long context_full"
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

/** The sentence of a code, or the generic one; never a server's raw text. */
export function errorText(code, t) {
  if (code === "internal") return t("error.internal");
  const key = `error.${code}`;
  const text = FRIENDLY_ERRORS.has(code) ? t(key) : key;
  return text === key ? t("error.generic") : text;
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
