// The day's quota of a visitor without an account, as the page sees it (docs/QUOTAS.md): credits, never a number of
// messages (the message caps below are those of an account on an installation without monthly credits).
// Pure: tests/js/quota.test.mjs.
// The server decides everything (the day, the caps, what is left); the page only shows it and avoids a request it
// knows will be refused.

const count = (v) => (Number.isFinite(v) && v >= 0 ? Math.floor(v) : null);
const cap = (c) => {
  const limit = count(c?.limit);
  const remaining = count(c?.remaining);
  return limit && remaining !== null ? { limit, remaining: Math.min(limit, remaining) } : null;
};

/** The page's state from the server's object (/api/health « quota », the stream's event, POST /api/quota, a 429's
 *  detail). null: no quota applies. `scope`: the cap a 429 just named ("credits" | "messages" | "agent" |
 *  "address"). `credits`: a visitor's day in micro-credits ({ limit, remaining }), shown as a share, never a figure. */
export function quotaState(raw, now = Date.now(), scope = null) {
  if (!raw || typeof raw !== "object") return null;
  const messages = cap(raw.messages);
  const agent = cap(raw.agent);
  const credits = cap(raw.credits);
  const plan = raw.plan && typeof raw.plan === "object" && !Array.isArray(raw.plan) ? raw.plan : null;
  if (!messages && !agent && !plan && !credits) return null;
  const resetIn = count(raw.reset_in) ?? 0;
  const resetAt = (count(raw.reset_at) ?? 0) * 1000;
  return {
    messages,
    agent,
    credits,
    creditsWarnAt: count(raw.credits?.warn_at) ?? 0,
    plan,
    visitor: raw.tier === "anon" && (!raw.plan || (raw.plan.id === "anon" && raw.plan.tier === "anon")),
    warnAt: count(raw.warn_at) ?? 0,
    // the instant shown (« à minuit »): the server's, formatted in the visitor's zone, whatever the device clock says
    resetAt: resetAt || now + resetIn * 1000,
    // when to ask again: counted from now on this device's clock, so a wrong clock does not move it
    dueAt: now + (resetIn || 60) * 1000,
    stop: ["credits", "messages", "agent", "address"].includes(scope || raw.scope) ? scope || raw.scope : null,
  };
}

/** A 429 without a readable body (a proxy rewrote it): the RateLimit-* and Retry-After headers still say enough.
 *  `unit`: what they count — a visitor's "credits" (micro-credits), or the "messages" of an account. */
export function quotaFromHeaders(get, now = Date.now(), unit = "credits") {
  const num = (name) => {
    const v = String(get(name) ?? "").trim();
    return /^\d+$/.test(v) ? Number(v) : null;
  };
  const limit = num("ratelimit-limit");
  const wait = num("ratelimit-reset") ?? num("retry-after");
  if (!limit || wait === null) return null;
  return quotaState(
    {
      [unit]: { limit, remaining: num("ratelimit-remaining") ?? 0 },
      reset_in: wait,
      reset_at: Math.floor(now / 1000) + wait,
    },
    now,
    unit,
  );
}

/** Why a new message cannot go ("credits" | "messages" | "address"), or null. An agent cap never blocks a message. */
export function quotaBlocks(q) {
  if (!q) return null;
  if (q.stop === "address") return "address";
  if (q.credits && q.credits.remaining <= 0) return "credits";
  return q.messages && q.messages.remaining <= 0 ? "messages" : null;
}

/** No Mode Agent mission left today (the turn then runs as a simple one). */
export const agentSpent = (q) => !!q?.agent && q.agent.remaining <= 0;

/** The share of the day's credits a visitor has left, in whole percent (1 at least while something is left). */
export const creditsLeft = (q) =>
  q?.credits ? (q.credits.remaining > 0 ? Math.max(1, Math.floor((q.credits.remaining * 100) / q.credits.limit)) : 0) : null;

/** The discreet line near the message box: nothing far from the limit; close to it, « Encore 40 % de vos crédits »
 *  for a visitor (« Encore N messages » for an account on an installation without monthly credits). */
export function leftLine(q) {
  if (q?.credits) {
    const { limit, remaining } = q.credits;
    if (remaining <= 0 || remaining >= limit || remaining > q.creditsWarnAt) return null;
    return { key: "quota.left.credits", n: creditsLeft(q), credits: true };
  }
  const left = q?.messages?.remaining;
  if (!q?.messages || left <= 0 || left > q.warnAt) return null;
  return left === 1 ? { key: "quota.left.one", n: 1 } : { key: "quota.left.many", n: left };
}

/** The day is over on the server: the state is to be asked again. */
export const quotaDue = (q, now = Date.now()) => !!q && now >= q.dueAt;

/** « à minuit » / « à 18 h »: the reset, in the visitor's own zone (`timeZone` only for the tests). */
export function resetWhen(resetAt, lang = "fr", timeZone = undefined) {
  const parts = new Intl.DateTimeFormat(lang === "en" ? "en-GB" : "fr-FR", {
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
    ...(timeZone ? { timeZone } : {}),
  }).formatToParts(new Date(resetAt));
  const pick = (type) => parts.find((p) => p.type === type)?.value || "00";
  const [hour, minute] = [pick("hour"), pick("minute")];
  if (hour === "00" && minute === "00") return { key: "quota.when.midnight" };
  // French typography: « 23 h », « 18 h 30 » (a clock's « 23:00 » in English only)
  const time = lang === "en" ? `${hour}:${minute}` : `${+hour}\u00a0h${minute === "00" ? "" : `\u00a0${minute}`}`;
  return { key: "quota.when.time", time };
}
// A monthly reading is tied to one account and supersedes only the matching health snapshot.
export function monthlyBlocked(health, mode, owner, receipt) {
  if (!owner || mode !== "server" || health?.bird_local || !(health?.monthly_tracking || health?.cloud_usage)) return false;
  const u = receipt?.owner === owner && receipt.base === health.cloud_usage ? receipt.value : health.cloud_usage;
  return u?.percent === 100 && /^\d{4}-(0[1-9]|1[0-2])$/.test(u.month);
}
