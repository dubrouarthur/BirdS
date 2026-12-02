// « Clés API » as the page sees it (GET /api/account/api, birds/web/api_account.py). Pure: tests/js/api-keys.test.mjs.
// The server decides everything (beta, balance, keys); the page only shows it. No price, no payment: credits only.

/** The panel's view from the answer: hidden (no accounts or no API here), signed_out, none, requested, enabled, down. */
export function panelView(status, body) {
  if (status === 404) return { view: "hidden" };
  if (status === 401) return { view: "signed_out" };
  if (status !== 200 || !body || typeof body !== "object") return { view: "down" };
  if (body.beta === "enabled") {
    return {
      view: "enabled",
      balance: Number.isFinite(body.balance) ? Math.max(0, Math.floor(body.balance)) : 0,
      keys: Array.isArray(body.keys) ? body.keys.filter((k) => k && typeof k.prefix === "string") : [],
      ledger: Array.isArray(body.ledger) ? body.ledger.slice(0, 20) : [],
      docs: typeof body.docs_url === "string" && body.docs_url.startsWith("/") ? body.docs_url : null,
    };
  }
  return { view: body.beta === "requested" ? "requested" : "none" };
}

/** A kept answer is drawn again only for the person it was asked for (``owner``: the address signed in when it was
 *  asked, null signed out), and a signed-out answer is always asked again: after a sign-out on a shared computer,
 *  never the previous person's balance; after a sign-in, never « connectez-vous » until a reload. */
export function keepView(cached, owner, who) {
  return !!cached && cached.view !== "signed_out" && (owner || null) === (who || null);
}

/** active | revoked | expired, for one key row. */
export function keyState(key, now = Date.now()) {
  if (key?.revoked_at) return "revoked";
  const exp = key?.expires_at ? Date.parse(key.expires_at) : NaN;
  if (Number.isFinite(exp) && exp <= now) return "expired";
  return "active";
}

/** Active keys first (newest first), then the others. */
export function sortKeys(keys, now = Date.now()) {
  const rank = (k) => (keyState(k, now) === "active" ? 0 : 1);
  return [...keys].sort((a, b) => rank(a) - rank(b) || String(b.created_at || "").localeCompare(String(a.created_at || "")));
}

/** "+1 000" / "−12" in the page's language (a real minus sign). */
export function fmtDelta(n, lang = "fr") {
  const v = Math.trunc(Number(n) || 0);
  const s = new Intl.NumberFormat(lang === "en" ? "en-GB" : "fr-FR").format(Math.abs(v));
  return v > 0 ? `+${s}` : v < 0 ? `−${s}` : "0";
}

/** The error code of a refused request, for its sentence (apikeys.error.<code>). */
export function errorCode(body) {
  const code = body?.detail?.code;
  return ["beta_required", "too_many_keys", "rate_limited"].includes(code) ? code : "";
}
