// Bird local in closed beta, on the hosted chat (docs/LOCAL.md § Bêta fermée). The server decides (/api/health
// « local_bird »: {offered, beta, signed_in, requested}); this page shows, to someone not (yet) allowed, a calm
// « Bird local · bêta fermée » with « Demander l'accès » — never an install command. Signed out, the button opens the
// sign-in panel first (account.js). Strings: account-i18n.js (beta.*), merged at load.

import { $, button, h, icon, state, t, toast } from "./core.js";
import { openPanel } from "./account.js";
import { betaView } from "./local-data.js";

const lb = () => state.health?.local_bird || null;

/** Bird local is offered to this person only after an invitation (and not yet to them). */
export const betaClosed = () => lb()?.offered === false && lb()?.beta === "closed";

/** Allowed in the closed beta: the install commands carry a short-lived ticket (installTicket). */
export const betaAllowed = () => lb()?.beta === "allowed";

let ticket = null; // {value, until}
/** A fresh install ticket (POST /api/local/beta/ticket), kept while it has 5 minutes left. null: none to be had. */
export async function installTicket() {
  if (!betaAllowed()) return null;
  if (ticket && ticket.until - Date.now() > 300_000) return ticket.value;
  try {
    const r = await fetch("/api/local/beta/ticket", { method: "POST", headers: { "Content-Type": "application/json" } });
    if (!r.ok) return null;
    const got = await r.json();
    if (!got?.ticket) return null;
    ticket = { value: String(got.ticket), until: Date.now() + (Number(got.expires_in) || 0) * 1000 };
    return ticket.value;
  } catch {
    return null;
  }
}

async function ask(btn) {
  const cur = lb();
  if (!cur) return;
  if (!cur.signed_in) return openPanel(); // a free account first: the request is tied to it
  btn.disabled = true;
  let ok = false;
  try {
    const r = await fetch("/api/local/beta/request", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    ok = r.ok;
  } catch {
    ok = false;
  }
  btn.disabled = false;
  if (!ok) return toast(t("beta.error"), "error");
  cur.requested = true;
  toast(t("beta.asked"), "ok");
  repaint();
}

function fill(el) {
  const cur = lb() || {};
  const card = el.dataset.beta === "card";
  // accounts switched off on this deployment (no sign-in possible yet): the closed beta is said, no request button
  const view = betaView(state.health, cur);
  const canAsk = view.canAsk;
  const action = cur.requested
    ? h("span", { class: "beta-done", role: "status", text: t("beta.requested") })
    : !canAsk
      ? null
      : button(card ? "btn-primary btn-small" : "btn-quiet btn-small ls-act", null, t(cur.signed_in ? "beta.ask" : "beta.ask.signin"), (e) => ask(e.currentTarget), { "data-act": "beta-ask" }); // prettier-ignore
  // the home line: with no way to ask (accounts off), nothing rather than an inert « bêta fermée » (audit 4)
  if (!card) {
    el.hidden = !view.line;
    return el.replaceChildren(...(el.hidden ? [] : [icon("monitor"), h("span", { class: "ls-text", text: t("beta.line") }), action || ""]));
  }
  el.replaceChildren(
    icon("monitor"),
    h(
      "div",
      { class: "notice-text" },
      h("strong", { text: t("beta.title") }),
      h("p", { text: t(view.body) }), // never « demandez votre place » with no way to ask
      canAsk && !cur.signed_in && h("p", { class: "beta-note", text: t("beta.signin") }),
      cur.requested && h("p", { class: "beta-note", text: t("beta.requested.p") }),
    ),
    h("div", { class: "notice-actions" }, action),
  );
}

function repaint() {
  for (const el of document.querySelectorAll("[data-beta]")) fill(el);
}

/** The card of Settings → Modèle (where « Bird local » would be). */
export function betaCard() {
  const el = h("div", { class: "notice notice-calm beta-card", "data-beta": "card", id: "beta-card" });
  fill(el);
  return el;
}

/** The home screen's line (#local-strip), in place of « Bird peut aussi tourner sur votre ordinateur ». */
export function renderBetaStrip(el) {
  el.dataset.beta = "line";
  el.classList.remove("is-on");
  fill(el);
}

/** The strip is given back to Bird local's own line. */
export function leaveBetaStrip(el) {
  if (el?.dataset.beta) {
    delete el.dataset.beta;
    el.hidden = false;
  }
}

export const betaShown = () => !!$("beta-card") || !!document.querySelector("#local-strip[data-beta]");
