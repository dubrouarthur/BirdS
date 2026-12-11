// Free accounts on the page (docs/QUOTAS.md § Comptes gratuits): the soft sign-up wall and the account panel.
// Far from the limit: nothing. From 3 messages left without an account: one discreet line under the message box with
// « Créer un compte gratuit ». At the limit: a calm card in the conversation (never a modal over everything), the
// email field, then the 6-digit code; the message being typed stays in the box and goes once signed in. In the
// sidebar: « Créer un compte », or the signed-in address, which opens the panel (today's use, sign out, delete).
// Every call goes to Bird's own server (/api/auth/*): the page never talks to Supabase (strict CSP).
// account-data.js holds the pure logic (tests/js/account.test.mjs), account-i18n.js the strings.

import { $, activeMode, announce, button, h, icon, state, t, toast } from "./core.js";
import { STRINGS } from "./i18n.js";
import {
  accountState,
  authError,
  benefits,
  codeDigits,
  emailParts,
  initials,
  looksLikeEmail,
  legalLinks,
  providerName,
  resendIn,
  shortOffer,
  signInError,
  signInReturn,
  signInWays,
  ssoHref,
  slotParts,
  tierKey,
  usageRows,
  wallLine,
  walls,
  wallShown,
} from "./account-data.js";
import { ACCOUNT_STRINGS } from "./account-i18n.js";
import { refreshQuota, renderQuota, setQuota, setQuotaExtras } from "./quota.js";
import { resetWhen } from "./quota-data.js";

for (const [lang, strings] of Object.entries(ACCOUNT_STRINGS))
  Object.assign(STRINGS[lang], strings);

const CODE_SIZE = 6;
// a person, drawn here (a constant, never model output)
const PERSON =
  '<svg class="icon" viewBox="0 0 20 20" aria-hidden="true" focusable="false"><circle cx="10" cy="7.2" r="3.2"/><path d="M3.8 16.5c.9-3.2 3.3-4.8 6.2-4.8s5.3 1.6 6.2 4.8"/></svg>';

let acc = { enabled: false, account: null, offer: null };
let accQuota = null; // the member's day, from /api/auth/me (the panel)
let loaded = false;
let loading = null;
let hooks = {}; // { typed() -> text in the box, send(), localOffered(), onUseLocal(), closeSide(), refresh() }
// the sign-in flow, shared by the card and the panel: kept across repaints (renderQuota runs at every keystroke)
const flow = { step: "email", email: "", code: "", sentAt: 0, busy: false, error: "", note: "" };
let panelView = "main"; // "main" | "delete"
let tick = 0;
let back = null; // the way back from Google / Microsoft (« ?signin=… »), settled once /api/auth/me has answered
let ssoError = ""; // a calm sentence under the provider buttons
const DRAFT = "bird.signin.draft"; // the message in the box, kept across the trip to the provider (this tab only)

// the providers' own marks, drawn here as their brand guidelines give them (constants, never model output)
const LOGOS = {
  google:
    '<svg class="acct-sso-logo" viewBox="0 0 48 48" aria-hidden="true" focusable="false"><path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"/><path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"/><path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z"/><path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"/></svg>',
  azure:
    '<svg class="acct-sso-logo" viewBox="0 0 21 21" aria-hidden="true" focusable="false"><rect x="1" y="1" width="9" height="9" fill="#F25022"/><rect x="11" y="1" width="9" height="9" fill="#7FBA00"/><rect x="1" y="11" width="9" height="9" fill="#00A4EF"/><rect x="11" y="11" width="9" height="9" fill="#FFB900"/></svg>',
  apple:
    '<svg class="acct-sso-logo acct-sso-apple" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path fill="currentColor" d="M16.37 12.6c-.02-2.3 1.88-3.4 1.96-3.46-1.07-1.56-2.73-1.78-3.32-1.8-1.41-.14-2.76.83-3.48.83-.72 0-1.82-.81-3-.79-1.54.02-2.96.9-3.76 2.28-1.6 2.78-.41 6.9 1.15 9.16.76 1.1 1.67 2.34 2.86 2.3 1.15-.05 1.58-.74 2.97-.74 1.38 0 1.77.74 2.98.72 1.23-.02 2.01-1.12 2.77-2.23.87-1.28 1.23-2.52 1.25-2.58-.03-.01-2.4-.92-2.42-3.65zM14.1 5.86c.63-.77 1.06-1.83.94-2.89-.91.04-2.01.61-2.66 1.37-.58.67-1.09 1.75-.96 2.79 1.02.08 2.05-.52 2.68-1.27z"/></svg>',
};

const online = () => !!state.health?.accounts && activeMode() === "server";
const signedIn = () => online() && !!acc.account;
const ways = () => signInWays(state.health);

/** The address signed in on this page, or null: what « Clés API » keys its kept answer on (api-keys.js). */
export const accountEmail = () => (signedIn() ? acc.account.email : null);

/** « camille.dupont<wbr>@example.org »: a narrow line breaks before « @ », never inside the domain. */
const emailNode = (email, cls) => h("span", { class: cls }, emailParts(email).flatMap((part, i) => (i ? [h("wbr"), part] : [part])));

/** The two-letter disc that stands for the signed-in person (sidebar, panel). */
const avatar = (cls) => h("span", { class: `acct-avatar ${cls || ""}`.trim(), "aria-hidden": "true", text: initials(acc.account) });

/** Wired once by app.js. */
export function initAccount(next) {
  hooks = next || {};
  setQuotaExtras({ member: signedIn, render, line, nudge });
  back = signInReturn(location.search, location.pathname, location.hash);
  if (back) history.replaceState(history.state, "", back.url); // a reload never replays the message
}

function keepDraft() {
  try {
    const text = hooks.typed?.() || "";
    if (text) sessionStorage.setItem(DRAFT, text);
    else sessionStorage.removeItem(DRAFT);
  } catch {
    /* storage refused: the message stays in the box only */
  }
}

function takeDraft() {
  try {
    const text = sessionStorage.getItem(DRAFT) || "";
    sessionStorage.removeItem(DRAFT);
    return text;
  } catch {
    return "";
  }
}

/** Back from the provider: welcome (and the kept message goes), or a calm sentence where the buttons are. */
function settleReturn() {
  const was = back;
  back = null;
  const draft = takeDraft();
  const box = $("composer-input");
  if (draft && box && !box.value.trim()) {
    box.value = draft;
    box.dispatchEvent(new Event("input", { bubbles: true }));
  }
  if (was.outcome === "ok" && acc.account) {
    hooks.refresh?.(); // what the server offers this person now (Bird local's closed beta…)
    toast(t(draft ? "account.welcome.sent" : "account.welcome"), "ok");
    if (draft) hooks.send?.();
    return;
  }
  ssoError = signInError(was.outcome === "ok" ? "down" : was.outcome);
  const wall = $("account-wall");
  if (wall && !wall.hidden) paintForms();
  else openPanel();
  announce(t(ssoError));
}

async function call(path, body) {
  try {
    const r = await fetch(path, {
      method: body === undefined ? "GET" : "POST",
      headers: body === undefined ? {} : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store",
    });
    let data = null;
    try {
      data = await r.json();
    } catch {
      /* an empty or rewritten body: the status says enough */
    }
    return { ok: r.ok, status: r.status, data };
  } catch {
    return { ok: false, status: 0, data: null };
  }
}

// the address last told to the page (undefined: not known yet): « bird:account » goes out when it changes, so what
// was loaded for one person (« Clés API » in Réglages: balance, keys, activity) is never drawn for the next one
let toldEmail;
function personChanged() {
  const email = acc.account?.email || null;
  if (email === toldEmail) return;
  toldEmail = email;
  document.dispatchEvent(new CustomEvent("bird:account", { detail: { email } }));
}

/** Who is signed in (GET /api/auth/me): once when the page knows accounts are offered, again after a change. */
export function loadAccount(force = false) {
  if (!online() || (loaded && !force)) return loading || Promise.resolve();
  loaded = true;
  loading = call("/api/auth/me").then(({ ok, data }) => {
    loading = null;
    if (!ok) return;
    acc = accountState(data);
    accQuota = data?.quota || null;
    personChanged();
    if (acc.account && data?.quota) setQuota(data.quota);
    else renderQuota();
    paintPanel();
    if (back) settleReturn();
    hooks.onAccount?.(acc.account, data?.workspace || null); // the synced workspace (workspace.js)
  });
  return loading;
}

// ------------------------------------------------------------------ the sign-in form (card and panel)

function setFlow(patch) {
  Object.assign(flow, patch);
  paintForms();
}

async function sendCode(again = false) {
  const email = flow.email.trim();
  if (!looksLikeEmail(email)) return setFlow({ error: "account.err.email", note: "" });
  setFlow({ busy: true, error: "", note: "" });
  const { ok, status, data } = await call("/api/auth/start", { email });
  if (!ok)
    return setFlow({ busy: false, error: authError(status, data?.detail?.code) });
  setFlow({ busy: false, step: "code", code: "", sentAt: Date.now(), note: again ? "account.code.resent" : "" });
  focusField();
}

async function checkCode() {
  const code = codeDigits(flow.code, CODE_SIZE);
  if (code.length !== CODE_SIZE || flow.busy) return;
  setFlow({ busy: true, error: "", note: "" });
  const { ok, status, data } = await call("/api/auth/verify", { email: flow.email.trim(), code });
  if (!ok) {
    setFlow({ busy: false, error: authError(status, data?.detail?.code), code: "" });
    return focusField();
  }
  acc = accountState({ enabled: true, account: data?.account, offer: acc.offer });
  accQuota = data?.quota || null;
  personChanged();
  Object.assign(flow, { step: "email", code: "", sentAt: 0, busy: false, error: "", note: "" });
  closePanel();
  if (data?.quota) setQuota(data.quota);
  else refreshQuota();
  paintSide();
  const typed = !!hooks.typed?.();
  hooks.refresh?.(); // what the server offers this person now (Bird local's closed beta…)
  toast(t(typed ? "account.welcome.sent" : "account.welcome"), "ok");
  if (typed) hooks.send?.(); // the message kept in the box goes now
  else $("composer-input")?.focus({ preventScroll: true });
  loadAccount(true); // the person's workspace: the consent sheet, or their conversations from another device
}

function field(id, attrs) {
  return h("input", { id, class: "acct-input", ...attrs });
}

function form(where) {
  const err = flow.error
    ? h("p", { class: "acct-error", role: "alert", id: `acct-err-${where}`, text: t(flow.error) })
    : null;
  const note = flow.note ? h("p", { class: "acct-note", role: "status", text: t(flow.note) }) : null;
  if (flow.step === "code") {
    const wait = resendIn(flow.sentAt);
    const code = field(`acct-code-${where}`, {
      type: "text",
      inputmode: "numeric",
      autocomplete: "one-time-code",
      pattern: "[0-9]*",
      maxlength: String(CODE_SIZE + 2),
      value: flow.code,
      "aria-describedby": err ? `acct-err-${where}` : `acct-sent-${where}`,
      "aria-invalid": err ? "true" : null,
      class: "acct-input acct-code num",
      oninput: (e) => {
        const digits = codeDigits(e.target.value, CODE_SIZE);
        if (e.target.value !== digits) e.target.value = digits;
        flow.code = digits;
        if (digits.length === CODE_SIZE) checkCode(); // typed or pasted in full: no extra tap
      },
    });
    return h(
      "form",
      { class: "acct-form", novalidate: true, "data-step": "code", onsubmit: (e) => (e.preventDefault(), checkCode()) },
      h("p", { class: "acct-sent", id: `acct-sent-${where}` },
        t("account.code.lead", { email: "\u0000" }).split("\u0000").flatMap((part, i) => (i ? [emailNode(flow.email.trim(), "acct-addr"), part] : [part]))),  // prettier-ignore
      h("label", { class: "acct-label", for: `acct-code-${where}`, text: t("account.code.label") }),
      h(
        "div",
        { class: "acct-row" },
        code,
        h(
          "button",
          { class: "btn btn-primary acct-go", type: "submit", disabled: flow.busy || null, "aria-busy": flow.busy ? "true" : null },
          h("span", { text: t(flow.busy ? "account.busy" : "account.code.check") }),
        ),
      ),
      err,
      note,
      h(
        "p",
        { class: "acct-links" },
        h("button", { class: "link", type: "button", onclick: () => (setFlow({ step: "email", error: "", note: "" }), focusField()), text: t("account.code.change") }),
        h("span", { class: "acct-dot", "aria-hidden": "true", text: "·" }),
        h("button", {
          class: "link acct-resend",
          type: "button",
          disabled: wait > 0 || flow.busy || null,
          onclick: () => sendCode(true),
          text: wait > 0 ? t("account.code.resend.wait", { s: wait }) : t("account.code.resend"),
        }),
      ),
      h("p", { class: "acct-fine", text: t("account.code.spam") }),
    ); // prettier-ignore
  }
  const email = field(`acct-email-${where}`, {
    type: "email",
    inputmode: "email",
    autocomplete: "email",
    autocapitalize: "off",
    spellcheck: "false",
    placeholder: t("account.email.placeholder"),
    value: flow.email,
    required: true,
    "aria-describedby": err ? `acct-err-${where}` : null,
    "aria-invalid": err ? "true" : null,
    oninput: (e) => {
      flow.email = e.target.value;
      if (flow.error) setFlow({ error: "" });
    },
  });
  return h(
    "form",
    { class: "acct-form", novalidate: true, "data-step": "email", onsubmit: (e) => (e.preventDefault(), sendCode()) },
    h("label", { class: "acct-label", for: `acct-email-${where}`, text: t("account.email.label") }),
    h(
      "div",
      { class: "acct-row" },
      email,
      h(
        "button",
        { class: "btn btn-primary acct-go", type: "submit", disabled: flow.busy || null, "aria-busy": flow.busy ? "true" : null },
        h("span", { text: t(flow.busy ? "account.busy" : "account.email.send") }),
      ),
    ),
    err,
  ); // prettier-ignore
}

/** « Continuer avec Google » / « … Microsoft »: links to Bird's own server, which sends the person on to the
 *  provider (a top-level navigation: the page itself never talks to Supabase). */
function ssoButtons(where, providers) {
  const here = `${location.pathname}${location.search}`;
  const list = h(
    "div",
    { class: "acct-sso", role: "group", "aria-label": t("account.panel.title.anon") },
    providers.map((p) => {
      const glyph = h("span", { class: "acct-sso-glyph" });
      glyph.innerHTML = LOGOS[p] || "";
      const label = h("span", { class: "acct-sso-label", text: t(`account.sso.${p}`) });
      return h("a", {
        class: "acct-sso-btn",
        id: `acct-sso-${p}-${where}`,
        href: ssoHref(p, here),
        "data-provider": p,
        "aria-describedby": ssoError ? `acct-sso-err-${where}` : null,
        onclick: (e) => {
          if (e.metaKey || e.ctrlKey || e.shiftKey || e.button) return; // a new tab: nothing to keep
          keepDraft();
          ssoError = "";
          const a = e.currentTarget;
          a.setAttribute("aria-busy", "true");
          a.querySelector(".acct-sso-label").textContent = t("account.sso.going");
        },
      }, glyph, label); // prettier-ignore
    }),
  );
  const err = ssoError
    ? h("p", { class: "acct-error", role: "alert", id: `acct-sso-err-${where}`, text: t(ssoError) })
    : null;
  return [list, err];
}

/** What a slot holds: the provider buttons, then the emailed code when this deployment offers it. */
function signInBlock(where) {
  const w = ways();
  if (!w.sso.length) return [form(where)];
  if (w.email && flow.step === "code") return [form(where)]; // a code on its way: that step only
  const out = ssoButtons(where, w.sso);
  if (w.email) out.push(h("p", { class: "acct-or", text: t("account.sso.or") }), form(where));
  return out;
}

/** The sign-in slot of a card in the conversation (an image card asking for an account, docs/IMAGES.md): the same
 *  provider buttons and emailed code as the wall and the panel, then the legal line; null when signed in. */
export function signInSlot(where = "card") {
  if (signedIn()) return null;
  return h("div", { class: "acct-inline" }, h("div", { class: "acct-slot", "data-where": where }, signInBlock(where)), legalLine());
}

/** Repaint every form on the page (the card, the panel) from the flow; focus stays where it was. */
function paintForms() {
  const active = document.activeElement?.id || "";
  for (const slot of document.querySelectorAll(".acct-slot"))
    slot.replaceChildren(...signInBlock(slot.dataset.where));
  if (active) $(active)?.focus({ preventScroll: true });
  clearInterval(tick);
  if (flow.step === "code" && resendIn(flow.sentAt) > 0)
    tick = setInterval(() => {
      const wait = resendIn(flow.sentAt);
      for (const b of document.querySelectorAll(".acct-resend")) {
        b.textContent = wait > 0 ? t("account.code.resend.wait", { s: wait }) : t("account.code.resend");
        b.disabled = wait > 0 || flow.busy;
      }
      if (!wait) clearInterval(tick);
    }, 1000);
}

function focusField() {
  const where = $("account-panel")?.open ? "panel" : "wall";
  const first = document.querySelector(`.acct-slot[data-where="${where}"] .acct-sso-btn`);
  const el = flow.step === "code" ? $(`acct-code-${where}`) : $(`acct-email-${where}`) || first;
  el?.focus({ preventScroll: where === "panel" });
}

/** « En continuant, vous acceptez les conditions d'utilisation et la politique de confidentialité de Bird », both
 * links to the « À propos » site, in a new tab (the typed message and the code flow stay here). No site: nothing. */
function legalLine() {
  const links = legalLinks(state.health?.site_url, state.prefs.lang);
  if (!links) return null;
  const label = { terms: "account.legal.terms", privacy: "account.legal.privacy" };
  return h(
    "p",
    { class: "acct-fine acct-legal" },
    slotParts(t("account.legal")).map((part) =>
      typeof part === "string"
        ? part
        : h("a", { href: links[part.slot], target: "_blank", rel: "noopener", text: t(label[part.slot]) }),
    ),
  );
}

function benefitList(extra = "") {
  return h(
    "ul",
    { class: `acct-benefits ${extra}`.trim() },
    benefits(acc.offer, { sync: !!state.health?.workspace?.sync }).map((b) => h("li", {}, icon("check"), h("span", { text: t(b.key, { n: b.n }) }))),
  );
}

const mark = () => {
  const m = document.querySelector(".side .mark")?.cloneNode(true); // Bird's own mark, as in the sidebar
  if (m) m.setAttribute("class", "mark acct-mark");
  return m;
};

const when = () => {
  const w = resetWhen(state.quota?.resetAt || Date.now(), state.prefs.lang);
  return t(w.key, { time: w.time || "" });
};

// ------------------------------------------------------------------ the card in the conversation

function wallCard(scope) {
  const local = !!hooks.localOffered?.();
  const limit = state.quota?.messages?.limit ?? "";
  const sso = ways().sso.length ? ".sso" : "";
  const short = shortOffer(acc.offer);
  // one decision, few blocks: the title, why (on a phone: one line of what the account gives), the buttons, then one
  // small line (the terms, « Ce que Bird garde » folded) and one quiet way to wait
  return [
    h(
      "div",
      { class: "acct-head" },
      mark(),
      h("h2", { class: "acct-title", id: "account-wall-title", text: t("account.wall.title") }),
    ),
    // on a phone the lead steps aside for the one offer line, except when the network's limit was reached: the
    // person sent few messages and must read why the card came
    h("p", {
      class: `acct-lead${short && scope !== "address" ? " acct-wide" : ""}`,
      text: scope === "address" ? t(`account.wall.lead.address${sso}`) : t(`account.wall.lead${sso}`, { n: limit }),
    }),
    short && h("p", { class: "acct-short", text: t(short.key, { n: short.n, m: short.m }) }),
    short ? benefitList("acct-wide") : benefitList(),
    h("div", { class: "acct-slot", "data-where": "wall" }, signInBlock("wall")),
    h(
      "div",
      { class: "acct-small" },
      legalLine(),
      h(
        "details",
        { class: "acct-what" },
        h("summary", { text: t("account.what") }),
        h("p", { class: "acct-fine", text: t(`account.fine${sso}`) }),
        // Bird local, folded here: one decision on the card (UX audit 03/12/2026)
        (local && button("btn-quiet btn-small acct-local", "monitor", t("error.uselocal"), () => hooks.onUseLocal?.(), { "data-act": "use-local" })) || "",
      ),
    ),
    // one line for the message kept and the hour Bird online comes back (render() words it, typed or not)
    h("p", { class: "acct-later" }, h("span", { text: t("account.later", { when: when() }) })),
  ]; // prettier-ignore
}

/** The card into view: whole when it fits, else from its title (never its title under the header, its end cut). */
function showWall(wall) {
  const room = innerHeight - ($("composer-input")?.closest("form")?.offsetHeight || 0) - 64;
  wall.scrollIntoView({ block: wall.offsetHeight <= room ? "nearest" : "start" });
}

/** « Aller à la fin » (↓) steps aside while the card is up: it would sit on the card's lines. */
const jumpAside = (on) => document.documentElement.classList.toggle("acct-walled", on);

/** Called by renderQuota (every refresh of the message box): true when the sign-up card is the one shown. */
function render(q, scope) {
  if (online() && !loaded) loadAccount();
  paintSide();
  const show = !!q && online() && wallShown(acc, scope) && state.view === "chat";
  let wall = $("account-wall");
  if (!wall && show) {
    wall = h("section", {
      id: "account-wall",
      class: "acct-card acct-wall",
      "aria-labelledby": "account-wall-title",
      "data-error": "quota_reached",
      hidden: true,
    });
    $("conversation")?.after(wall);
  }
  if (!wall) return false;
  const sig = show ? [scope, state.prefs.lang, JSON.stringify(ways()), q.messages?.limit, q.resetAt, JSON.stringify(acc.offer), !!hooks.localOffered?.()].join("|") : ""; // prettier-ignore
  if (wall.dataset.sig !== sig) {
    wall.dataset.sig = sig;
    const focused = wall.contains(document.activeElement) ? document.activeElement.id : "";
    wall.replaceChildren(...(show ? wallCard(scope) : []));
    if (focused) $(focused)?.focus({ preventScroll: true });
  }
  const later = wall.querySelector(".acct-later span");
  if (later) later.textContent = t(hooks.typed?.() ? "account.kept.later" : "account.later", { when: when() });
  const appear = show && wall.hidden;
  wall.hidden = !show;
  jumpAside(show);
  if (appear) {
    announce(`${t("account.wall.title")}. ${wall.querySelector(".acct-lead")?.textContent || ""}`);
    requestAnimationFrame(() => showWall(wall));
  }
  return show;
}

/** The approach line for a visitor without an account: the count, and the way to more. */
function line(left) {
  if (!online() || !walls(acc)) return null;
  const w = wallLine(left);
  if (!w) return null;
  const text = t(w.key, { n: w.n });
  const node = h(
    "span",
    { class: "acct-line" },
    h("span", { class: "num", text }),
    h("span", { class: "acct-dot", "aria-hidden": "true", text: "·" }),
    h("button", { class: "link acct-line-cta", type: "button", onclick: () => openPanel(), text: t("account.line.cta") }),
  ); // prettier-ignore
  return { node, text: `${text} · ${t("account.line.cta")}` };
}

/** « Envoyer » at the limit: the card is brought into view and its field focused. */
function nudge() {
  const wall = $("account-wall");
  if (!wall || wall.hidden) return false;
  showWall(wall);
  focusField();
  announce(t("account.wall.title"));
  return true;
}

// ------------------------------------------------------------------ the sidebar entry and the panel

/** The sidebar's profile row (app.js, N3): who is here, or whether one can sign in on this deployment. */
export const profile = () => ({
  online: online(),
  account: signedIn() ? { name: acc.account.name || "", email: acc.account.email, initials: initials(acc.account) } : null,
});
export const signOutNow = () => signOut();

function paintSide() {
  document.dispatchEvent(new CustomEvent("bird:account")); // the profile row follows (app.js syncProfile)
  const list = document.querySelector(".side-nav");
  if (!list) return;
  let item = $("nav-account")?.closest("li");
  paintTop();
  if (!online()) {
    if (item) item.hidden = true;
    return;
  }
  if (!item) {
    // the first row of the profile menu (app.js): the account, or « Se connecter »
    const btn = h("button", { id: "nav-account", class: "btn btn-quiet btn-nav nav-account", type: "button", role: "menuitem", tabindex: "-1", onclick: () => openPanel() });
    item = h("li", { role: "none" }, btn);
    list.prepend(item);
  } // prettier-ignore
  item.hidden = false;
  const btn = $("nav-account");
  const a = acc.account;
  const label = a ? a.name || a.email : t("account.side.join");
  const sig = `${label}|${a?.email || ""}|${state.prefs.lang}`;
  if (btn.dataset.sig === sig) return;
  btn.dataset.sig = sig;
  btn.classList.toggle("is-member", !!a);
  if (a) {
    // signed in: the person's initials and name (the address under it on the panel), never the signed-out glyph
    btn.replaceChildren(avatar("acct-avatar-s"), h("span", { class: "acct-side-label", text: label }));
    btn.title = a.email;
  } else {
    const glyph = h("span", { class: "acct-glyph" });
    glyph.innerHTML = PERSON;
    btn.replaceChildren(glyph.firstChild, h("span", { class: "acct-side-label", text: label }));
    btn.removeAttribute("title");
  }
  btn.setAttribute("aria-label", a ? `${t("account.side.aria")} : ${a.name ? `${a.name}, ${a.email}` : a.email}` : label);
  btn.setAttribute("aria-haspopup", "dialog");
}

/** « Se connecter » in the top bar for a visitor without an account, where ChatGPT and Claude put it (audit 4: the
 * only way in was a quiet entry at the foot of the sidebar, hidden in the drawer on a phone). Gone once signed in. */
function paintTop() {
  let btn = $("btn-signin-top");
  const want = online() && !acc.account;
  if (!want) {
    if (btn) btn.hidden = true;
    return;
  }
  if (!btn) {
    const glyph = h("span", { class: "acct-glyph" });
    glyph.innerHTML = PERSON;
    btn = h(
      "button",
      { id: "btn-signin-top", class: "btn btn-chip acct-top", type: "button", "aria-haspopup": "dialog", onclick: () => openPanel() },
      glyph.firstChild,
      h("span", { class: "acct-top-label" }),
    );
    const top = document.querySelector("header.top");
    const before = $("btn-new-top");
    if (!top) return;
    if (before?.parentNode === top) top.insertBefore(btn, before);
    else top.append(btn);
  }
  btn.hidden = false;
  const label = t("account.side.join");
  btn.querySelector(".acct-top-label").textContent = label;
  btn.setAttribute("aria-label", label);
}

function panel() {
  let dlg = $("account-panel");
  if (!dlg) {
    dlg = h("dialog", { id: "account-panel", class: "modal acct-modal", "aria-labelledby": "account-panel-title" });
    dlg.addEventListener("close", () => {
      panelView = "main";
      const nav = $("nav-account"); // back where the panel was opened, or to the message box (drawer closed)
      if (nav && !nav.closest("[inert]") && nav.offsetParent) nav.focus({ preventScroll: true });
      else $("composer-input")?.focus({ preventScroll: true });
    });
    document.body.append(dlg);
  }
  return dlg;
}

export function openPanel() {
  hooks.closeSide?.(); // on a phone, the drawer steps aside for the panel
  const dlg = panel();
  panelView = "main";
  paintPanel();
  if (!dlg.open) dlg.showModal();
  if (acc.account) loadAccount(true); // today's use, fresh
  else focusField();
}

function closePanel() {
  const dlg = $("account-panel");
  if (dlg?.open) dlg.close();
}

function head(titleKey) {
  return h(
    "div",
    { class: "modal-head" },
    h("h2", { id: "account-panel-title", class: "acct-title", text: t(titleKey) }),
    button("btn-quiet btn-icon", "cross", t("account.close"), closePanel),
  );
}

/** The filled part of a meter: sized through the CSSOM (a style attribute would be refused by the strict CSP). */
function fill(ratio) {
  const el = h("span");
  el.style.inlineSize = `${Math.round(Math.min(1, Math.max(0, ratio)) * 100)}%`;
  return el;
}

function usage() {
  const rows = usageRows(accQuota);
  if (!rows.length) return null;
  return h(
    "section",
    { class: "acct-usage", "aria-labelledby": "acct-today" },
    h("h3", { class: "acct-sub", id: "acct-today", text: t("account.today") }),
    rows.map((r) =>
      h(
        "div",
        { class: "acct-meter" },
        h(
          "div",
          { class: "acct-meter-head" },
          h("span", { text: t(r.key) }),
          h("span", { class: "num acct-count", text: t("account.use.of", { used: r.used, limit: r.limit }) }),
        ),
        h(
          "div",
          { class: "acct-bar", role: "progressbar", "aria-label": t(r.key), "aria-valuemin": "0", "aria-valuemax": String(r.limit), "aria-valuenow": String(r.used) },
          fill(r.ratio),
        ),
      ),
    ),
    h("p", { class: "acct-fine", text: t("account.reset", { when: when() }) }),
  ); // prettier-ignore
}

/** The account's Studio drafts and session copy leave this browser with the person (studio-lib.js). */
const forgetStudio = () => import("./studio-lib.js").then((m) => m.forgetAccount()).catch(() => {});

async function signOut() {
  // a synced account: « Retirer mes conversations synchronisées de cet appareil » (ticked by default)
  const out = (await hooks.beforeSignOut?.()) || { go: true, remove: false };
  if (!out.go) return;
  await call("/api/auth/logout", {});
  hooks.afterSignOut?.(out.remove);
  acc = { ...acc, account: null };
  personChanged();
  accQuota = null;
  forgetStudio();
  closePanel();
  paintSide();
  await refreshQuota();
  renderQuota();
  hooks.refresh?.();
  toast(t("account.logout.done"), "ok");
}

async function deleteAccount() {
  const { ok, status, data } = await call("/api/auth/delete", { confirm: true });
  if (!ok) return toast(t(authError(status, data?.detail?.code)), "error");
  hooks.afterSignOut?.(false); // the server copies are gone; this device keeps its own
  acc = { ...acc, account: null };
  personChanged();
  accQuota = null;
  forgetStudio();
  closePanel();
  paintSide();
  await refreshQuota();
  renderQuota();
  hooks.refresh?.();
  toast(t("account.delete.done"), "ok");
}

function paintPanel() {
  const dlg = $("account-panel");
  if (!dlg) return;
  let body;
  if (!acc.account) {
    const sso = ways().sso.length ? ".sso" : "";
    body = [
      head("account.panel.title.anon"),
      h("p", { class: "acct-lead", text: t(sso ? "account.panel.lead.sso" : "account.panel.lead.anon") }),
      benefitList(),
      h("div", { class: "acct-slot", "data-where": "panel" }, signInBlock("panel")),
      legalLine(),
      h("p", { class: "acct-fine", text: t(`account.fine${sso}`) }),
    ];
  } else if (panelView === "delete") {
    body = [
      head("account.delete.title"),
      h("p", { class: "acct-lead", text: t("account.delete.body") }),
      h(
        "div",
        { class: "modal-actions" },
        button("btn-outline", "", t("account.cancel"), () => ((panelView = "main"), paintPanel())),
        button("btn-danger btn-outline acct-delete-go", "trash", t("account.delete.confirm"), deleteAccount),
      ),
    ];
  } else {
    const a = acc.account;
    const via = providerName(a);
    body = [
      head("account.title"),
      h(
        "div",
        { class: "acct-who" },
        avatar(),
        h("div", {},
          a.name && h("p", { class: "acct-name", text: a.name }),
          h("p", { class: a.name ? "acct-email is-second" : "acct-email" }, emailNode(a.email)),
          h("p", { class: "acct-tier" }, [t(tierKey(a.tier)), via && t("account.with", { provider: via })].filter(Boolean)
            .flatMap((part, i) => [i ? " · " : "", h("span", { class: "acct-nowrap", text: part })]))),  // prettier-ignore
      ),
      usage(),
      h(
        "div",
        { class: "acct-actions" },
        button("btn-outline", "", t("account.logout"), signOut, { "data-act": "logout" }),
        h("button", { class: "link acct-delete", type: "button", onclick: () => ((panelView = "delete"), paintPanel()), text: t("account.delete") }),
      ),
      // what Bird keeps, as it was said at sign-in: the name too when a provider gave it (kept for a code sign-in too)
      h("p", { class: "acct-fine", text: t(via || a.name ? "account.fine.sso" : "account.fine") }),
    ]; // prettier-ignore
  }
  dlg.replaceChildren(h("div", { class: "modal-body acct-body" }, body));
  if (panelView === "delete") dlg.querySelector(".acct-delete-go")?.focus();
}
