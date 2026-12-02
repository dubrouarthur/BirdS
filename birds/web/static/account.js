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
  looksLikeEmail,
  legalLinks,
  resendIn,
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

const online = () => !!state.health?.accounts && activeMode() === "server";
const signedIn = () => online() && !!acc.account;

/** Wired once by app.js. */
export function initAccount(next) {
  hooks = next || {};
  setQuotaExtras({ member: signedIn, render, line, nudge });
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

/** Who is signed in (GET /api/auth/me): once when the page knows accounts are offered, again after a change. */
export function loadAccount(force = false) {
  if (!online() || (loaded && !force)) return loading || Promise.resolve();
  loaded = true;
  loading = call("/api/auth/me").then(({ ok, data }) => {
    loading = null;
    if (!ok) return;
    acc = accountState(data);
    accQuota = data?.quota || null;
    if (acc.account && data?.quota) setQuota(data.quota);
    else renderQuota();
    paintPanel();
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
      h("p", { class: "acct-sent", id: `acct-sent-${where}` }, t("account.code.lead", { email: flow.email.trim() })),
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

/** Repaint every form on the page (the card, the panel) from the flow; focus stays where it was. */
function paintForms() {
  const active = document.activeElement?.id || "";
  for (const slot of document.querySelectorAll(".acct-slot"))
    slot.replaceChildren(form(slot.dataset.where));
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
  const el = $(flow.step === "code" ? `acct-code-${where}` : `acct-email-${where}`);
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

function benefitList() {
  return h(
    "ul",
    { class: "acct-benefits" },
    benefits(acc.offer).map((b) => h("li", {}, icon("check"), h("span", { text: t(b.key, { n: b.n }) }))),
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
  return [
    h(
      "div",
      { class: "acct-head" },
      mark(),
      h("h2", { class: "acct-title", id: "account-wall-title", text: t("account.wall.title") }),
    ),
    h("p", {
      class: "acct-lead",
      text: scope === "address" ? t("account.wall.lead.address") : t("account.wall.lead", { n: limit }),
    }),
    benefitList(),
    h("div", { class: "acct-slot", "data-where": "wall" }, form("wall")),
    legalLine(),
    h("p", { class: "acct-kept", hidden: true, text: t("account.kept") }),
    h(
      "p",
      { class: "acct-later" },
      h("span", { text: t("account.later", { when: when() }) }),
      (local && button("btn-outline btn-small acct-local", "monitor", t("error.uselocal"), () => hooks.onUseLocal?.(), { "data-act": "use-local" })) || "",
    ), // prettier-ignore
    h("p", { class: "acct-fine", text: t("account.fine") }),
  ];
}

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
  const sig = show ? [scope, state.prefs.lang, q.messages?.limit, q.resetAt, JSON.stringify(acc.offer), !!hooks.localOffered?.()].join("|") : ""; // prettier-ignore
  if (wall.dataset.sig !== sig) {
    wall.dataset.sig = sig;
    const focused = wall.contains(document.activeElement) ? document.activeElement.id : "";
    wall.replaceChildren(...(show ? wallCard(scope) : []));
    if (focused) $(focused)?.focus({ preventScroll: true });
  }
  const kept = wall.querySelector(".acct-kept");
  if (kept) kept.hidden = !hooks.typed?.();
  const appear = show && wall.hidden;
  wall.hidden = !show;
  if (appear) {
    announce(`${t("account.wall.title")}. ${wall.querySelector(".acct-lead")?.textContent || ""}`);
    requestAnimationFrame(() => wall.scrollIntoView({ block: "nearest" }));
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
  wall.scrollIntoView({ block: "nearest" });
  focusField();
  announce(t("account.wall.title"));
  return true;
}

// ------------------------------------------------------------------ the sidebar entry and the panel

function paintSide() {
  const list = document.querySelector(".side-nav");
  if (!list) return;
  let item = $("nav-account")?.closest("li");
  if (!online()) {
    if (item) item.hidden = true;
    return;
  }
  if (!item) {
    const btn = h("button", { id: "nav-account", class: "btn btn-quiet btn-nav nav-account", type: "button", onclick: () => openPanel() });
    item = h("li", {}, btn);
    list.prepend(item);
  } // prettier-ignore
  item.hidden = false;
  const btn = $("nav-account");
  const label = acc.account ? acc.account.email : t("account.side.join");
  const sig = `${label}|${state.prefs.lang}`;
  if (btn.dataset.sig === sig) return;
  btn.dataset.sig = sig;
  const glyph = h("span", { class: "acct-glyph" });
  glyph.innerHTML = PERSON;
  btn.replaceChildren(glyph.firstChild, h("span", { class: "acct-side-label", text: label }));
  btn.setAttribute("aria-label", acc.account ? `${t("account.side.aria")} : ${label}` : label);
  btn.setAttribute("aria-haspopup", "dialog");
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
  await call("/api/auth/logout", {});
  acc = { ...acc, account: null };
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
  acc = { ...acc, account: null };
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
    body = [
      head("account.panel.title.anon"),
      h("p", { class: "acct-lead", text: t("account.panel.lead.anon") }),
      benefitList(),
      h("div", { class: "acct-slot", "data-where": "panel" }, form("panel")),
      legalLine(),
      h("p", { class: "acct-fine", text: t("account.fine") }),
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
    body = [
      head("account.title"),
      h(
        "div",
        { class: "acct-who" },
        h("span", { class: "acct-avatar", "aria-hidden": "true", text: acc.account.email.slice(0, 1).toUpperCase() }),
        h("div", {}, h("p", { class: "acct-email", text: acc.account.email }), h("p", { class: "acct-tier", text: t(tierKey(acc.account.tier)) })),
      ),
      usage(),
      h(
        "div",
        { class: "acct-actions" },
        button("btn-outline", "", t("account.logout"), signOut, { "data-act": "logout" }),
        h("button", { class: "link acct-delete", type: "button", onclick: () => ((panelView = "delete"), paintPanel()), text: t("account.delete") }),
      ),
      h("p", { class: "acct-fine", text: t("account.fine") }),
    ]; // prettier-ignore
  }
  dlg.replaceChildren(h("div", { class: "modal-body acct-body" }, body));
  if (panelView === "delete") dlg.querySelector(".acct-delete-go")?.focus();
}
