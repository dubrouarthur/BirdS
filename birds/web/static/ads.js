// Bird Ads (docs/ADS.md, birds/web/ads.py): the sponsored card under an answer. Loaded only when the deployment
// offers ads (health.ads). The server chooses from the words of the current message only; this file asks once an
// answer is done, draws the card with textContent (never HTML), reports it once it was really seen, and keeps the
// conversation's own pace. Nothing here is written to the conversation, the browser's storage or a cookie.

import { h, state } from "./core.js";

export const ADS_STRINGS = {
  fr: {
    tag: "Sponsorisé",
    label: "Annonce sponsorisée de {name}",
    why: "Pourquoi cette annonce ?",
    because:
      "Elle a été choisie d'après les mots de votre dernier message, et seulement eux. Bird n'utilise ni profil, ni historique, ni traceur ; l'annonceur ne sait rien de vous.",
    more: "En savoir plus sur Bird Ads",
    hide: "Masquer",
    hideLabel: "Masquer cette annonce",
    opens: "{host} · nouvel onglet",
  },
  en: {
    tag: "Sponsored",
    label: "Sponsored ad from {name}",
    why: "Why this ad?",
    because:
      "It was chosen from the words of your last message, and only those. Bird uses no profile, no history and no tracker; the advertiser knows nothing about you.",
    more: "Learn more about Bird Ads",
    hide: "Hide",
    hideLabel: "Hide this ad",
    opens: "{host} · new tab",
  },
};

const tr = (key, vars = {}) =>
  String((ADS_STRINGS[state.prefs?.lang] || ADS_STRINGS.fr)[key]).replace(/\{(\w+)\}/g, (m, k) => vars[k] ?? m);

// ------------------------------------------------------------------ pure rules (tests/js/ads.test.mjs)

/** The conversation's pace, the same rule as the server's (ads.Ads.paced): one ad every `gap` answers at most,
 *  `max` per conversation. `answers` is this answer's rank, `seen` = {shown, last}. */
export function paced(cfg, answers, seen) {
  if (!cfg || answers < 1 || (seen?.shown || 0) >= cfg.max) return false;
  return !seen?.last || answers - seen.last >= cfg.gap;
}

/** Whether the page even asks: a plain finished answer of the hosted model (or the demo, which the server refuses
 *  unless it is a demo of the ads), never a temporary chat, a Studio agent, Bird local or one's own endpoint. */
export function asks(cfg, turn, { temp = false } = {}) {
  if (!cfg || !turn || turn.role !== "assistant" || turn.status !== "done" || !turn.answer) return false;
  if (temp || turn.studio || turn.crew || turn.error) return false;
  return turn.mode === "server" || turn.mode === "demo";
}

/** The text of the message this answer replies to, and the answer's rank among the conversation's answers. */
export function context(turns, turn) {
  const i = turns.indexOf(turn);
  if (i < 0) return null;
  let message = "";
  for (let k = i - 1; k >= 0; k--)
    if (turns[k].role === "user" && !turns[k].hidden) {
      message = String(turns[k].content || "");
      break;
    }
  const answers = turns.slice(0, i + 1).filter((x) => x.role === "assistant").length;
  return message.trim() ? { message, answers } : null;
}

/** Only what the server sends for a card, as plain strings, and only its own redirect path as a link. */
export function cleanAd(ad) {
  if (!ad || typeof ad !== "object") return null;
  const s = (v, n) => (typeof v === "string" ? v.slice(0, n).trim() : "");
  const out = { advertiser: s(ad.advertiser, 80), title: s(ad.title, 120), text: s(ad.text, 280), host: s(ad.host, 120), token: s(ad.token, 600), go: s(ad.go, 700) };
  if (!out.advertiser || !out.title || !out.token || !/^\/api\/ads\/go\?t=[\w.-]+$/.test(out.go)) return null;
  return out;
}

// ------------------------------------------------------------------ the page

const cards = new Map(); // turn id -> the card's element, for this page's life only
const seenBy = new WeakMap(); // conversation -> {shown, last}
let off = false; // the server said this visitor never gets ads (Pro, Bird local…): the page stops asking
let sheetAsked = false;

function sheet() {
  if (sheetAsked) return;
  sheetAsked = true;
  const href = new URL("./ads.css", import.meta.url).href; // versioned like this file (birds/web/assets.py)
  document.head.append(Object.assign(document.createElement("link"), { rel: "stylesheet", href }));
}

/** 1 credit is charged when the card was really on screen: half of it visible for a second, the tab in front. */
function watch(el, token) {
  let timer = 0;
  let done = false;
  const report = () => {
    if (done) return;
    done = true;
    io?.disconnect();
    fetch("/api/ads/seen", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token }), keepalive: true }).catch(() => {});
  };
  const io = typeof IntersectionObserver === "function"
    ? new IntersectionObserver((entries) => {
        const on = entries.some((e) => e.isIntersecting && e.intersectionRatio >= 0.5) && document.visibilityState === "visible";
        clearTimeout(timer);
        if (on) timer = setTimeout(report, 1000);
      }, { threshold: [0, 0.5, 1] })
    : null;
  if (io) io.observe(el);
  else report();
}

function card(ad, turnId) {
  const hide = h("button", {
    class: "ad-hide", type: "button", "aria-label": tr("hideLabel"), text: tr("hide"),
    onclick: () => {
      cards.delete(turnId);
      el.remove();
    },
  });
  const el = h(
    "div",
    { class: "ad-card", role: "group", "aria-label": tr("label", { name: ad.advertiser }), "data-ad": "" },
    h("div", { class: "ad-head" }, h("span", { class: "ad-tag", text: tr("tag") }), h("span", { class: "ad-by", text: ad.advertiser }), hide),
    h(
      "a",
      { class: "ad-link", href: ad.go, target: "_blank", rel: "noopener noreferrer sponsored nofollow" },
      h("span", { class: "ad-title", text: ad.title }),
      ad.text && h("span", { class: "ad-text", text: ad.text }),
      ad.host && h("span", { class: "ad-host", text: tr("opens", { host: ad.host }) }),
    ),
    h(
      "details",
      { class: "ad-why" },
      h("summary", { text: tr("why") }),
      h("p", {}, tr("because"), " ", h("a", { href: "/ads", target: "_blank", rel: "noopener", text: tr("more") })),
    ),
  );
  return el;
}

/** Put every card back under its answer: turns.js redraws an answer's children, and a conversation is drawn again
 *  when it is reopened. Called after each drawing (app.js onDrawn). */
export function place() {
  for (const [id, el] of cards) {
    const turn = document.querySelector(`#conversation [data-turn="${CSS.escape(id)}"]`);
    if (turn && el.parentNode !== turn) turn.append(el);
    else if (!turn && el.isConnected) el.remove();
  }
}

/** After an answer: ask the server whether a sponsored card goes under it. `headers`: the request's own headers
 *  (mode, language, access code); `temp`: a temporary chat. Any failure shows nothing. */
export async function after(turn, conv, { headers = {}, temp = false } = {}) {
  const cfg = state.health?.ads;
  if (off || !asks(cfg, turn, { temp }) || cards.has(turn.id)) return;
  const ctx = context(conv.turns, turn);
  const seen = seenBy.get(conv) || { shown: 0, last: 0 };
  if (!ctx || !paced(cfg, ctx.answers, seen)) return;
  let data;
  try {
    const r = await fetch("/api/ads/pick", {
      method: "POST",
      headers: { ...headers, "Content-Type": "application/json" },
      body: JSON.stringify({ message: ctx.message.slice(0, 8000), lang: conv.lang === "en" || conv.lang === "fr" ? conv.lang : state.prefs.lang === "en" ? "en" : "fr",
        temporary: !!temp, studio: !!turn.studio, answers: ctx.answers, shown: seen.shown, ...(seen.last ? { last: seen.last } : {}) }),
    });
    if (!r.ok) return;
    data = await r.json();
  } catch {
    return;
  }
  if (["tier", "local", "mode"].includes(data?.why)) off = turn.mode === "server"; // nothing changes it in this page's life
  const ad = cleanAd(data?.ad);
  if (!ad || !conv.turns.includes(turn)) return;
  sheet();
  seenBy.set(conv, { shown: seen.shown + 1, last: ctx.answers });
  const el = card(ad, turn.id);
  cards.set(turn.id, el);
  place();
  watch(el, ad.token);
}
