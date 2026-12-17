// Free accounts on the page (docs/QUOTAS.md § Comptes gratuits), the pure part: tests/js/account.test.mjs. The server
// decides everything (who is signed in, the tier, the caps, what is left); the page shows it and asks for a code.

const count = (v) => (Number.isFinite(v) && v >= 0 ? Math.floor(v) : null);

/** The page's view of GET /api/auth/me: accounts offered?, who is signed in, what a free account gives. */
export function accountState(me) {
  if (!me || typeof me !== "object" || !me.enabled) return { enabled: false, account: null, offer: null };
  const a = me.account;
  const account =
    a && typeof a === "object" && typeof a.email === "string" && a.email
      ? {
          email: a.email,
          tier: typeof a.tier === "string" && a.tier ? a.tier : "free",
          name: typeof a.name === "string" ? a.name.replace(/\s+/g, " ").trim().slice(0, 80) : "",
          provider: SSO_NAMES[a.provider] ? a.provider : "",
        }
      : null;
  const o = me.offer && typeof me.offer === "object" ? me.offer : {};
  return {
    enabled: true,
    account,
    offer: { messages: count(o.messages), agent: count(o.agent) },
  };
}

// the providers a person may have signed in with (docs/SSO.md), by their own names: never translated
const SSO_NAMES = { google: "Google", azure: "Microsoft", apple: "Apple" };

/** « Google » for a person signed in through Google, "" for the emailed code. */
export const providerName = (account) => SSO_NAMES[account?.provider] || "";

// No email fallback on the shared home screen. Only the local clock is needed.
export function greeting(account, lang, hour, preferred) {
  if (!account) return "";
  const day = hour >= 5 && hour < 18;
  const hello = lang === "en" ? !day ? "Good evening" : hour < 12 ? "Good morning" : "Good afternoon"
    : day ? "Bonjour" : "Bonsoir";
  const clean = s => typeof s === "string" && /^\p{L}[\p{L}\p{M}’' -]{0,21}$/u.test(s) ? s : "";
  const name = clean(preferred) || clean(account.name?.trim().split(/\s/)[0]);
  return name ? hello + (lang === "en" ? ", " : " ") + name : hello;
}

/** Two letters for the disc that stands for the person: from the name the provider gave (« Camille Dupont » → CD),
 *  else from the address's local part (« camille.dupont@… » → CD, « camille@… » → CA). */
export function initials(account) {
  const letters = (s) => [...s].filter((c) => /\p{L}|\p{N}/u.test(c));
  const words = (s) => s.split(/[\s._+\-']+/).map(letters).filter((w) => w.length);
  const name = words(account?.name || "");
  const from = name.length ? name : words(String(account?.email || "").split("@")[0]);
  if (!from.length) return "?";
  const two = from.length > 1 ? [from[0][0], from[from.length - 1][0]] : from[0].slice(0, 2);
  return two.join("").toLocaleUpperCase();
}

/** The address cut where a line may break: after the local part, before « @ » (never « example.or / g »). */
export function emailParts(email) {
  const s = String(email || "");
  const at = s.lastIndexOf("@");
  return at > 0 ? [s.slice(0, at), s.slice(at)] : [s];
}

/** The one short line of the sign-up card on a phone: what a free account gives, from the server's offer. */
export function shortOffer(offer) {
  if (offer?.credits) return { key: "account.wall.short.credits" };
  if (!offer?.messages) return null;
  return offer.agent ? { key: "account.wall.short", n: offer.messages, m: offer.agent } : { key: "account.wall.short.m", n: offer.messages };
}

/** The soft wall applies: accounts are offered and nobody is signed in. */
export const walls = (acc) => !!acc?.enabled && !acc.account;

/** The sign-up card takes the place of the limit card: the day's messages without an account are used up (a cap on
 *  the agent alone never shows it: Bird answers in simple mode). */
export const wallShown = (acc, scope) => walls(acc) && ["credits", "messages", "address"].includes(scope);

/** The approach line, with the sign-up link: « Encore 40 % de vos crédits sans compte » (a share of the day's
 *  credits, never a number of messages). */
export function wallLine(left) {
  if (!left || !(left.n > 0)) return null;
  return { key: "account.line", n: left.n };
}

/** The benefits a free account really has, from the server's offer (never promised beyond it). Where the deployment
 *  offers sync, « on all your devices, if you want » (never « they stay on this device » next to Réglages' offer). */
export function benefits(offer, { sync = false } = {}) {
  const out = [];
  // monthly credits (the server says so), else the daily caps of an installation without them
  if (offer?.credits) out.push({ key: "account.benefit.credits" });
  else if (offer?.messages) out.push({ key: "account.benefit.messages", n: offer.messages });
  if (!offer?.credits && offer?.agent) out.push({ key: "account.benefit.agent", n: offer.agent });
  out.push({ key: sync ? "account.benefit.sync" : "account.benefit.device" });
  return out;
}

/** A plausible address (the server checks again): enables « Recevoir mon code ». */
export function looksLikeEmail(text) {
  const v = String(text || "").trim();
  return v.length <= 254 && /^[^@\s]{1,64}@[^@\s.]+(\.[^@\s.]+)+$/.test(v);
}

/** What is kept of a typed or pasted code: its digits (« 123 456 », « 123-456 »), six at most. */
export const codeDigits = (text, size = 6) => String(text || "").replace(/\D/g, "").slice(0, size);

/** The string of a refusal of /api/auth/* (its stable code), never the server's own text. */
export function authError(status, code) {
  if (code === "invalid_email") return "account.err.email";
  if (code === "invalid_code") return "account.err.code";
  if (status === 429 || code === "busy") return "account.err.busy";
  if (status === 0) return "account.err.offline";
  return "account.err.down";
}

/** The rows of the account panel: what is used today and the cap, for messages and missions. */
export function usageRows(q) {
  const rows = [];
  for (const [key, c] of [
    ["account.use.messages", q?.messages],
    ["account.use.agent", q?.agent],
  ]) {
    const limit = count(c?.limit);
    const remaining = count(c?.remaining);
    const used = count(c?.used) ?? (limit && remaining !== null ? Math.max(0, limit - remaining) : null);
    if (limit === null || used === null) continue;
    rows.push({ key, used, limit, ratio: limit ? Math.min(1, used / limit) : null });
  }
  return rows;
}

export const tierKey = tier => "account.tier." + (tier === "pro" || tier === "anon" ? tier : "free");

/** Seconds before « Renvoyer le code » is offered again. */
export const resendIn = (sentAt, now = Date.now(), wait = 30) =>
  sentAt ? Math.max(0, Math.ceil(wait - (now - sentAt) / 1000)) : 0;

// ------------------------------------------------------------------ sign-in with Google / Microsoft (docs/SSO.md)

/** Supabase's provider names, in the order the buttons show; « azure » is Microsoft. */
export const SSO_PROVIDERS = ["google", "azure", "apple"];

/** How a person signs in here, from /api/health's « auth » (an older server without it: the emailed code only). */
export function signInWays(health) {
  const a = health?.auth;
  if (!a || typeof a !== "object") return { email: true, sso: [] };
  const sso = Array.isArray(a.sso) ? SSO_PROVIDERS.filter((p) => a.sso.includes(p)) : [];
  return { email: a.email !== false || !sso.length, sso };
}

/** The button's link: a top-level navigation to Bird's own server (never to Supabase from the page), with the page
 *  to come back to (the server keeps a same-origin path only). */
export function ssoHref(provider, path = "/") {
  const back = typeof path === "string" && path.startsWith("/") && !path.startsWith("//") ? path : "/";
  return `/api/auth/sso/${encodeURIComponent(provider)}?next=${encodeURIComponent(back)}`;
}

const OUTCOMES = new Set(["ok", "cancelled", "expired", "unverified", "busy", "down", "failed"]);

/** What the server said on the way back (« ?signin=ok »), and the address without it (history.replaceState). */
export function signInReturn(search, path = "/", hash = "") {
  const params = new URLSearchParams(search || "");
  const raw = params.get("signin");
  if (raw === null) return null;
  params.delete("signin");
  const rest = params.toString();
  const keep = hash && !/error/.test(hash) ? hash : ""; // a provider's error in the fragment goes too
  return { outcome: OUTCOMES.has(raw) ? raw : "failed", url: `${path}${rest ? `?${rest}` : ""}${keep}` };
}

/** The calm sentence of an outcome that is not « ok ». */
export function signInError(outcome) {
  if (outcome === "cancelled") return "account.sso.err.cancelled";
  if (outcome === "expired") return "account.sso.err.expired";
  if (outcome === "unverified") return "account.sso.err.unverified";
  if (outcome === "busy") return "account.err.busy";
  return "account.sso.err.down";
}

// The legal pages of the « À propos » site (site/confidentialite.html, site/conditions.html and their English pages),
// under the site's address that /api/health gives (`site_url`, "/a-propos/"). No site: no link.
const LEGAL_PATHS = {
  fr: { privacy: "confidentialite", terms: "conditions" },
  en: { privacy: "en/privacy", terms: "en/terms" },
};

/** {privacy, terms}: the legal pages in the page's language, or null without the site (a same-origin path only). */
export function legalLinks(siteUrl, lang) {
  if (typeof siteUrl !== "string" || !siteUrl.startsWith("/") || siteUrl.startsWith("//")) return null;
  const base = siteUrl.endsWith("/") ? siteUrl : `${siteUrl}/`;
  const paths = LEGAL_PATHS[lang] || LEGAL_PATHS.fr;
  return { privacy: base + paths.privacy, terms: base + paths.terms };
}

// « Usage acceptable » in the terms (site/conditions.html#usage, site/en/terms.html#use): the policy-card's link
export const usageHash = (lang) => (lang === "en" ? "#use" : "#usage");

/** The version of the terms of use the app last announced before it applied (site/conditions.html « Modifications »):
 * 18/12/2026, « Usage acceptable » names attempts to subvert Bird and the two requests declined without exception. */
export const TERMS_AT = "2026-12-18";
/** "say": tell a returning visitor, once; "mark": a first visit, whose « Démarrer » accepts the terms as they are;
 * null: this browser already knows. `seen`: the version this browser last heard of. */
export const termsNews = (seen, welcomed) => (seen === TERMS_AT ? null : welcomed ? "say" : "mark");

/** The site's energy page (site/energie.html, site/en/energy.html) in the page's language, or null without the site. */
export function energyLink(siteUrl, lang) {
  if (typeof siteUrl !== "string" || !siteUrl.startsWith("/") || siteUrl.startsWith("//")) return null;
  const base = siteUrl.endsWith("/") ? siteUrl : `${siteUrl}/`;
  return base + (lang === "en" ? "en/energy" : "energie");
}

// The other pages of the site the chat links to, in the page's language (site/empreinte.html, site/en/footprint.html…)
const SITE_PATHS = {
  fr: { home: "", footprint: "empreinte", training: "entrainer" },
  en: { home: "en/", footprint: "en/footprint", training: "en/training" },
};

/** A page of the « À propos » site in the page's language ("home", "footprint"), or null without the site. One rule
 * for every entry point (the sidebar's « À propos », the welcome's « En savoir plus », the footprint's method). */
export function sitePage(siteUrl, lang, key = "home") {
  if (typeof siteUrl !== "string" || !siteUrl.startsWith("/") || siteUrl.startsWith("//")) return null;
  const base = siteUrl.endsWith("/") ? siteUrl : `${siteUrl}/`;
  const paths = SITE_PATHS[lang] || SITE_PATHS.fr;
  return key in paths ? base + paths[key] : null;
}

/** A sentence cut at its {slots}: plain strings, and {slot: name} where a link goes. */
export function slotParts(text) {
  return String(text)
    .split(/(\{[a-z]+\})/)
    .filter(Boolean)
    .map((part) => (/^\{[a-z]+\}$/.test(part) ? { slot: part.slice(1, -1) } : part));
}
