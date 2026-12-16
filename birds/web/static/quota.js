// The daily quota of a visitor without an account, on the page (docs/QUOTAS.md): nothing far from the limit, a
// discreet line near the message box when close, a calm card at the limit. The card stands in the conversation,
// after the last answer (never in the dock, where it covered that answer on a phone); the dock keeps the message box
// and one short line (« Bird en ligne revient à 23:00 »), and Send says the same (aria-disabled, quotaHold). The server decides; quota-data.js holds
// the pure logic (tests/js/quota.test.mjs), quota-i18n.js the strings. Only the hosted model has a quota: never the
// demo, Bird local or one's own endpoint.

import { $, activeMode, announce, button, h, icon, smooth, state, t } from "./core.js";
import { STRINGS } from "./i18n.js";
import {
  agentSpent,
  leftLine,
  quotaBlocks,
  quotaDue,
  quotaFromHeaders,
  quotaState,
  resetWhen,
} from "./quota-data.js";
import { QUOTA_STRINGS } from "./quota-i18n.js";

for (const [lang, strings] of Object.entries(QUOTA_STRINGS))
  Object.assign(STRINGS[lang], strings);

let handlers = {}; // { onUseLocal(), onSimple(), localOffered(), onChange() }
let said = ""; // the last line read out: once per step, never at each keystroke
let asking = false;

export function setQuotaHandlers(next) {
  handlers = next || {};
}

// free accounts (account.js): { member() -> signed in?, render(q, scope) -> true when the sign-up card takes the
// place of the card above the message box, line(left) -> {node, text} for the approach line, nudge() -> handled? }
let extras = {};
export function setQuotaExtras(next) {
  extras = next || {};
  renderQuota();
}
/** A member's own wording (« Votre compte offre… ») where account-i18n.js has one, else the anonymous one. */
const tk = (key) =>
  extras.member?.() && STRINGS[state.prefs.lang]?.[`${key}.user`] ? `${key}.user` : key;

const applies = () => !!state.quota && activeMode() === "server";

/** The server's quota object (health, the stream, POST /api/quota, a 429): kept and shown. */
export function setQuota(raw, scope = null) {
  const before = applies() ? quotaBlocks(state.quota) : null;
  state.quota = quotaState(raw, Date.now(), scope);
  if (before && applies() && !quotaBlocks(state.quota))
    announce(t("quota.back"));
  if (handlers.onChange) handlers.onChange(); // the message box (Send held or not), which renders the quota too
  else renderQuota();
}

/** Why a new message cannot go now ("credits" | "messages" | "address"), or null: checked before sending, so the message stays
 *  in the box instead of making a request the server would refuse. */
export function quotaStop() {
  return applies() ? quotaBlocks(state.quota) : null;
}

/** Send was pressed at the limit: the card is already there, it is read out again. The server is asked once more
 *  (a wrong device clock, a state kept from another day): what the page believes never holds a message back. */
export function quotaNudge() {
  renderQuota();
  if (extras.nudge?.()) return refreshQuota(); // the sign-up card is shown and focused instead
  const card = $("quota-card");
  if (card && !card.hidden) {
    announce(card.querySelector(".notice-text")?.textContent || "");
    card.scrollIntoView?.({ block: "nearest", behavior: smooth() });
  }
  refreshQuota();
}

/** A 429 « quota_reached »: its detail (or, body lost, its headers) becomes the state. */
export function quotaRefused(detail, headers) {
  const unit = extras.member?.() ? "messages" : "credits"; // a visitor's day is in credits
  const scope = detail?.quota?.scope || unit;
  if (detail?.quota) return setQuota(detail.quota, scope);
  state.quota = quotaFromHeaders((name) => headers?.get(name), Date.now(), unit) || state.quota;
  if (handlers.onChange) handlers.onChange();
  else renderQuota();
}

/** An event of the /api/chat stream: what is left now; with a ticket (a refund, an agent mission decided in
 *  « auto »), the cookie is adjusted by posting it back. */
export function quotaEvent(event) {
  if (event.quota) setQuota(event.quota);
  if (!event.ticket) return;
  fetch("/api/quota", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ticket: String(event.ticket) }),
  })
    .then((r) => (r.ok ? r.json() : null))
    .then((got) => got && "quota" in got && setQuota(got.quota))
    .catch(() => {}); // the unit stays counted until midnight: rare, and never a blocked turn
}

/** « Envoyer en mode simple » was chosen, or a new state is on its way: the agent card steps aside. */
export function clearQuotaStop() {
  if (state.quota?.stop === "agent") state.quota.stop = null;
  renderQuota();
}

/** Ask the server again (the day is over, the tab is back in front at the limit): the cookie decides. */
export async function refreshQuota() {
  if (asking || activeMode() !== "server") return;
  asking = true;
  const previous = state.quota;
  try {
    const response = await fetch("/api/health", { cache: "no-store" });
    if (response.ok) {
      const { quota } = await response.json();
      if (state.quota === previous) setQuota(quota); // a newer plan or sign-in wins
    }
  } catch {
    if (state.quota) state.quota.dueAt = Date.now() + 60_000; // offline: once more in a minute
  } finally {
    asking = false;
  }
}

let timer = 0;
function watch() {
  clearTimeout(timer);
  if (!applies()) return;
  // setTimeout holds 24 days at most and sleeps with the laptop: the tab coming back in front asks too (below)
  timer = setTimeout(
    refreshQuota,
    Math.min(
      Math.max(1000, state.quota.dueAt - Date.now() + 1500),
      2 ** 31 - 1,
    ),
  );
}
if (typeof document !== "undefined")
  document.addEventListener("visibilitychange", () => {
    if (document.hidden || !applies()) return;
    if (quotaDue(state.quota) || quotaBlocks(state.quota) || state.quota.stop)
      refreshQuota();
  });

const when = (q) => {
  const w = resetWhen(q.resetAt, state.prefs.lang);
  return t(w.key, { time: w.time || "" });
};

/** Why Send is held at the limit, said as its tooltip and label (« Bird en ligne revient à 23:00 »), or "". */
export function quotaHold() {
  const scope = quotaStop();
  return scope ? t("quota.dock", { when: when(state.quota) }) : "";
}

function card(q, scope) {
  const local = !!handlers.localOffered?.();
  const agent = scope === "agent";
  const n = (agent ? q.agent?.limit : q.messages?.limit) ?? "";
  const one = n === 1 ? ".one" : "";
  // a visitor's credits are never a figure; « .user »: an account's own daily cap (installations without credits)
  const own = tk(`quota.body${one}`);
  const body = agent
    ? t(tk(`quota.agent.body${one}`), { n, when: when(q) })
    : scope === "address"
      ? t("quota.body.address", { when: when(q) })
      : t(scope === "credits" || !STRINGS[state.prefs.lang]?.[own] ? "quota.body" : own, { n, when: when(q) });
  return [
    icon("moon"),
    h(
      "div",
      { class: "notice-text" },
      h("strong", { text: t(agent ? "quota.agent.title" : "quota.title") }),
      h("p", { text: body }),
      (local &&
        !agent &&
        h("p", { class: "quota-kept quota-local", text: t("quota.local") })) ||
        "",
    ),
    h(
      "div",
      { class: "notice-actions" },
      scope !== "address" && extras.upgradeButton?.("btn btn-outline btn-small"),
      (agent &&
        button(
          "btn-primary btn-small",
          "send",
          t("quota.agent.simple"),
          () => handlers.onSimple?.(),
          {
            "data-act": "quota-simple",
          },
        )) ||
        "",
      (local &&
        button(agent ? "btn-outline btn-small" : "btn-primary btn-small", "monitor", t("error.uselocal"),
          () => handlers.onUseLocal?.(), { "data-act": "use-local" })) ||
        "", // prettier-ignore
    ),
  ];
}

/** The line and the card, from the state. Cheap and idempotent: called with every refresh of the message box. */
export function renderQuota() {
  const dock = $("composer");
  if (!dock) return;
  const q = applies() ? state.quota : null;
  if (q && quotaDue(q)) refreshQuota(); // the day changed while the tab slept
  watch();
  // --- the card, in the conversation after the last answer
  const scope = q
    ? quotaBlocks(q) || (q.stop === "agent" ? "agent" : null)
    : null;
  const walled = !!extras.render?.(q, scope); // the sign-up card, in the conversation (account.js)
  let box = $("quota-card");
  if (!box && scope && !walled) {
    box = h("div", {
      id: "quota-card",
      class: "notice notice-calm quota-card",
      role: "status",
      hidden: true,
    });
    $("conversation")?.after(box);
  }
  if (box) {
    const show = !!scope && !walled && state.view === "chat";
    const sig = show ? [scope, state.prefs.lang, q.resetAt, !!handlers.localOffered?.(), !!extras.member?.(), q.plan?.id].join("|") : ""; // prettier-ignore
    const appear = show && box.hidden;
    if (box.dataset.sig !== sig) {
      box.dataset.sig = sig;
      box.dataset.error = show ? "quota_reached" : "";
      box.dataset.scope = scope || "";
      box.replaceChildren(...(show ? card(q, scope) : []));
    }
    box.hidden = !show;
    if (appear) requestAnimationFrame(() => box.scrollIntoView?.({ block: "nearest" }));
  }
  // --- the line under the message box: the usual note far from the limit
  const note = document.querySelector(".dock-note");
  if (!note) return;
  // at the limit the card in the conversation says when Bird online returns; the line under the box never says it a
  // second time (audit 03/12/2026: « Ils reviennent à minuit » right above « Bird en ligne revient à minuit »). It
  // keeps its usual note, or says the typed message is kept. The sign-up card says it already too (its one « … ou
  // revenez à 23 h » line): the dock keeps its usual note then
  const held = !!(q && scope && scope !== "agent" && !walled && state.view === "chat");
  if (held && $("composer-input")?.value.trim()) {
    delete note.dataset.custom;
    const line = t("quota.dock.kept");
    note.classList.add("is-quota");
    if (note.textContent !== line || note.children.length) note.textContent = line;
    said = line;
    return;
  }
  const monthly = !q?.visitor && (state.health?.monthly_tracking || state.health?.cloud_usage);
  const left = q && !scope && !monthly ? leftLine(q) : null;
  const custom = left && extras.line?.(left); // « Encore 40 % de vos crédits sans compte · Créer un compte gratuit »
  if (custom) {
    if (note.dataset.custom !== custom.text || !note.firstElementChild) {
      note.dataset.custom = custom.text;
      note.replaceChildren(custom.node);
    }
    note.classList.add("is-quota");
    if (custom.text !== said) announce(custom.text);
    said = custom.text;
    return;
  }
  delete note.dataset.custom;
  const text = left
    ? t(left.key, { n: left.n })
    : q && !scope && agentSpent(q) && q.plan?.access?.agent !== false && state.agent !== "off"
      ? t("quota.agent.line", { when: when(q) })
      : "";
  note.classList.toggle("is-quota", !!text);
  const shown = text || t(note.dataset.i18n || "composer.caution");
  if (note.textContent !== shown || note.children.length) note.textContent = shown;
  if (text && text !== said) announce(text);
  said = text;
}
