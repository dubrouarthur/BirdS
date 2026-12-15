import { accountHistory, clearHistory } from "./chat-memory.js";
// Sign-in, quota prompts and the account panel. Auth stays on Bird’s own server.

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
let resumeOffice; // signing in from the add-in must never send a draft
let tick = 0;
let back = null; // provider return, settled after /api/auth/me
let ssoError = ""; // a calm sentence under the provider buttons
let departing = false;

const online = () => !!state.health?.accounts && activeMode() === "server";
const signedIn = () => online() && !!acc.account;
const ways = () => signInWays(state.health);

/** Signed-in address for this page. */
export const accountEmail = () => (signedIn() ? acc.account.email : null);

/** « camille.dupont<wbr>@example.org »: a narrow line breaks before « @ », never inside the domain. */
const emailNode = (email, cls) => h("span", { class: cls }, emailParts(email).flatMap((part, i) => (i ? [h("wbr"), part] : [part])));

/** The two-letter disc that stands for the signed-in person (sidebar, panel). */
const avatar = (cls) => h("span", { class: `acct-avatar ${cls || ""}`.trim(), "aria-hidden": "true", text: initials(acc.account) });

/** Wired once by app.js. */
export function initAccount(next) {
  hooks = next || {};
  setQuotaExtras({ member: signedIn, render, line, nudge, upgradeButton });
  back = signInReturn(location.search, location.pathname, location.hash);
  if (back) {
    history.replaceState(history.state, "", back.url); // a reload never replays the message
    const trip = back;
    $("composer-input")?.addEventListener("input", () => { trip.edited = true; }, { once:true });
  }
}

async function settleReturn(workspace) {
  const was = back, owner = accountEmail(), chat = state.conv;
  back = null;
  try {
    const [sso] = await Promise.all([import("./account-sso.js"), workspace]);
    if (invalid || owner !== accountEmail()) return;
    if (was.outcome === "ok" && owner) notifyTabs("in");
    await sso.restore(was, hooks, chat, owner, () => !invalid && owner === accountEmail());
  } catch {
    toast(t("account.sso.err.read"), "error");
  }
  if (invalid || owner !== accountEmail() || was.url === "/?office=1" || (was.outcome === "ok" && owner)) return;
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

// Clear account-specific data when the signed-in person changes.
// Every window shares the auth cookie, while each window has its own chat
// state. A boundary change invalidates open files, drafts and active turns.
let invalid = false, channel;
const pulse = "bird.account.changed";
function notifyTabs(kind) {
  if (!accountHistory) return;
  if (channel) channel.postMessage(kind);
  else try {
    localStorage.setItem(pulse, kind);
    localStorage.removeItem(pulse);
  } catch {}
}

function expire() {
  if (invalid || !accountHistory) return;
  invalid = true;
  loading = null;
  document.documentElement.hidden = true;
  hooks.afterSignOut?.(true);
  clearHistory();
  try { sessionStorage.removeItem("bird.signin.tab"); } catch {}
  location.replace(location.pathname);
}
function changed(kind) {
  if (kind === "out") expire();
  else if (kind === "in") loadAccount(true);
}
if (accountHistory) {
  try {
    channel = new BroadcastChannel(pulse);
    channel.onmessage = event => changed(event.data);
  } catch {}
  window.addEventListener("storage", e => e.key === pulse && changed(e.newValue));
  document.addEventListener("bird:expired", expire);
  window.addEventListener("pagehide", e => {
    if (e.persisted && acc.account) document.documentElement.hidden = true;
  });
  window.addEventListener("pageshow", e => {
    if (e.persisted && acc.account) location.reload();
    else if (e.persisted && departing) { departing = false; paintForms(); }
  });
  window.addEventListener("focus", () => { if (acc.account && !loading && !invalid) loadAccount(true); });
}

let toldEmail;
function personChanged() {
  const email = acc.account?.email || null;
  if (email === toldEmail) return;
  toldEmail = email;
  loading = null;
  $("account-panel")?.querySelector(".acct-usage")?.remove();
  document.dispatchEvent(new CustomEvent("bird:account", { detail: { email } }));
}

/** Who is signed in (GET /api/auth/me): once when the page knows accounts are offered, again after a change. */
export function loadAccount(force = false) {
  if (!online() || (loaded && !force)) return loading || Promise.resolve();
  loaded = true;
  const request = call("/api/auth/me").then(({ ok, data }) => {
    if (loading !== request) return; // a newer refresh, sign-in or sign-out wins
    loading = null;
    if (!ok) return back && settleReturn();
    const wasMember = !!acc.account;
    const next = accountState(data);
    if (accountHistory && wasMember && next.account?.email !== acc.account.email) return expire();
    acc = next;
    accQuota = data?.quota || null;
    personChanged();
    if (acc.account && data?.quota) setQuota(data.quota);
    else if (wasMember && !acc.account) {
      setQuota(null);
      refreshQuota();
    } else renderQuota();
    if ($("account-panel")?.open) paintPanel();
    const workspace = hooks.onAccount?.(acc.account, data?.workspace || null);
    if (back) return settleReturn(workspace);
    if (force) return workspace;
  });
  loading = request;
  return loading;
}

// Sign-in form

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
  const office = resumeOffice;
  const { ok, status, data } = await call("/api/auth/verify", { email: flow.email.trim(), code });
  if (!ok) {
    setFlow({ busy: false, error: authError(status, data?.detail?.code), code: "" });
    return focusField();
  }
  completeLogin(data, office);
}

function completeLogin(data, office = resumeOffice) {
  notifyTabs("in");
  acc = accountState({ enabled: true, account: data?.account, offer: acc.offer });
  accQuota = data?.quota || null;
  personChanged();
  Object.assign(flow, { step: "email", code: "", sentAt: 0, busy: false, error: "", note: "" });
  closePanel();
  if (data?.quota) setQuota(data.quota);
  else refreshQuota();
  paintSide();
  hooks.refresh?.();
  if (office) return loadAccount(true);
  const typed = hooks.typed?.(), owner = accountEmail(), chat = state.conv;
  toast(t(typed ? "account.welcome.sent" : "account.welcome"), "ok");
  if (!typed) $("composer-input")?.focus({ preventScroll: true });
  // Bind the first question to the signed-in workspace. Older guest chats
  // remain excluded, and a draft edited during sign-in must never auto-send.
  loadAccount(true).then(() => {
    if (typed && !invalid && owner === accountEmail() && chat === state.conv && typed === hooks.typed?.())
      hooks.send?.();
  });
}

function field(id, attrs) {
  return h("input", { id, class: "acct-input", ...attrs });
}

function devPanel() {
  const slot = h("div");
  import("./account-dev.js").then(({ devSignIn }) => slot.append(devSignIn({ field, call, completeLogin })));
  return slot;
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

/** Bird handles provider redirects and keeps at most one draft for this tab. */
function ssoButtons(where, providers) {
  const here = `${location.pathname}${location.search}`;
  const list = h(
    "div",
    { class: "acct-sso", role: "group", "aria-label": t("account.panel.title.anon") },
    providers.map((p) => {
      const glyph = h("span", { class: "acct-sso-glyph" });
      // The slot already reserves the logo's space. Sign-in works without its optional artwork.
      import("./account-marks.js").then(m => glyph.append(m.providerMark(p))).catch(() => {});
      const label = h("span", { class: "acct-sso-label", text: t(`account.sso.${p}`) });
      return h("a", {
        class: "acct-sso-btn",
        id: `acct-sso-${p}-${where}`,
        href: ssoHref(p, where === "panel" && resumeOffice ? "/?office=1" : here),
        "data-provider": p,
        "aria-describedby": ssoError ? `acct-sso-err-${where}` : null,
        onclick: async e => {
          if (e.metaKey || e.ctrlKey || e.shiftKey || e.button) return;
          e.preventDefault();
          if (departing) return;
          departing = true;
          ssoError = "";
          const link = e.currentTarget, chat = state.conv, office = !!resumeOffice;
          const text = office ? "" : hooks.typed?.() || "";
          link.setAttribute("aria-busy", "true");
          label.textContent = t("account.sso.going");
          try {
            const sso = await import("./account-sso.js");
            ssoError = await sso.leave(link, text, () => !invalid && !acc.account && chat === state.conv &&
              (office || text === (hooks.typed?.() || "")));
          } catch { ssoError = "account.sso.err.save"; }
          if (ssoError) {
            departing = false;
            paintForms();
          }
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

const historyOffered = () => accountHistory && !!state.health?.workspace?.sync;

/** The sign-in slot of a card in the conversation (an image card asking for an account, docs/IMAGES.md): the same
 *  provider buttons and emailed code as the wall and the panel, then the legal line; null when signed in. */
export function signInSlot(where = "card") {
  if (signedIn()) return null;
  return h("div", { class: "acct-inline" },
    historyOffered() && h("p", { class: "acct-fine", text: t("account.benefit.sync") }),
    h("div", { class: "acct-slot", "data-where": where }, signInBlock(where)), legalLine());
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
    benefits(acc.offer, { sync: historyOffered() }).map((b) => h("li", {}, icon("check"), h("span", { text: t(b.key, { n: b.n }) }))),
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
  return [
    h(
      "div",
      { class: "acct-head" },
      mark(),
      h("h2", { class: "acct-title", id: "account-wall-title", text: t("account.wall.title") }),
    ),
    // Keep the network limit visible on mobile.
    h("p", {
      class: `acct-lead${short && scope !== "address" ? " acct-wide" : ""}`,
      text: scope === "address" ? t(`account.wall.lead.address${sso}`) : t(`account.wall.lead${sso}`, { n: limit }),
    }),
    short && h("p", { class: "acct-short", text: t(short.key, { n: short.n, m: short.m }) +
      (historyOffered() ? " " + t("account.benefit.sync") : "") }),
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

// Sidebar and panel

/** Sidebar profile and sign-in state. */
export const profile = () => ({
  online: online(),
  account: signedIn() ? { name: acc.account.name || "", email: acc.account.email, initials: initials(acc.account) } : null,
});
export const signOutNow = () => signOut();

let meter;
const monthly = () => state.health?.monthly_tracking || state.health?.cloud_usage;
const currentPlan = () => state.quota?.plan?.id || accQuota?.plan?.id;

// Only account-linked, hosted plans have a public comparison. No checkout or upgrade API.
export function upgradeAction() {
  const owner = accountEmail();
  if (!owner || !monthly() || state.health.bird_local) return;
  const en = state.prefs.lang === "en";
  const label = currentPlan() === "max" ? (en ? "View plans" : "Voir les offres") : (en ? "Upgrade" : "Mettre à niveau");
  return { label, run: () => import("./upgrade.js").then(m => {
    if (owner === accountEmail() && monthly()) return m.show(owner, accountEmail, currentPlan());
  }).catch(() => toast(t("ws.err"), "error")) };
}
export function upgradeButton(cls = "link") {
  const action = upgradeAction();
  return action ? h("button", { class: cls, type: "button", "data-act": "upgrade",
    "aria-haspopup": "dialog", text: action.label, onclick: action.run }) : "";
}
const planName = (p = accQuota?.plan) => {
  const en = state.prefs.lang === "en";
  if (monthly() && p?.id === "free" && p.name === "Free") return en ? "Discovery" : "Découverte";
  if (monthly() && p?.id === "essential" && p.name === "Essentiel" && en) return "Essential";
  return p?.name || t(tierKey(p?.tier || acc.account?.tier));
};
document.addEventListener("bird:account", () => {
  if (meter || (accountEmail() && monthly()))
    (meter ||= import("./monthly-badge.js")).then(m => m.sync(accountEmail(), planName(), openPanel))
      .catch(() => { meter = null; });
});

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
      if (!dlg.open) dlg.replaceChildren();
      panelView = "main";
      const resume = resumeOffice;
      resumeOffice = null;
      if (resume && acc.account) return resume();
      const nav = $("nav-account"); // back where the panel was opened, or to the message box (drawer closed)
      if (nav && !nav.closest("[inert]") && nav.offsetParent) nav.focus({ preventScroll: true });
      else $("composer-input")?.focus({ preventScroll: true });
    });
    document.body.append(dlg);
  }
  return dlg;
}

export function openPanel(office) {
  resumeOffice = office;
  hooks.closeSide?.(); // on a phone, the drawer steps aside for the panel
  const dlg = panel();
  panelView = "main";
  if (acc.account) loadAccount(true);
  paintPanel();
  if (!dlg.open) dlg.showModal();
  if (!acc.account) focusField();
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

function showPlan(box, plan) {
  const label = box.closest("dialog").querySelector(".acct-tier > span");
  if (!label || !["free", "pro"].includes(plan?.tier)) return;
  const annual = monthly() && plan.id === "essential", en = state.prefs.lang === "en";
  const cents = plan.price_cents;
  label.className = "use-plan";
  label.replaceChildren(h("strong", { text: planName(plan) }));
  if (Number.isSafeInteger(cents) && cents >= 0) {
    const total = annual ? cents * 12 : cents;
    const price = (total / 100).toLocaleString(en ? "en-GB" : "fr-FR", {
      style: "currency", currency: "EUR", minimumFractionDigits: total % 100 ? 2 : 0,
    });
    const period = annual ? (en ? "year" : "an") : (en ? "month" : "mois");
    label.append(h("span", { class: "use-price", text: price + " / " + period }));
  }
}

function usage() {
  const box = h("section", { class: "acct-usage", "aria-busy": "true", "aria-label": t("account.today") });
  const email = accountEmail();
  Promise.all([import("./consumption.js"), loading]).then(([module]) => {
    if (box.closest("dialog[open]") && email === accountEmail())
      module.show(box, accQuota, email, accountEmail, () => loadAccount(true), hooks.refresh, showPlan);
  }).catch(() => box.remove());
  return box;
}

/** The account's Studio drafts and session copy leave this browser with the person (studio-lib.js). */
const forgetStudio = () => import("./studio-lib.js").then((m) => m.forgetAccount()).catch(() => {});

let leaving = false;
async function signOut() {
  if (leaving) return;
  leaving = true;
  try {
    await leaveAccount();
  } finally {
    leaving = false;
  }
}

async function leaveAccount() {
  const who = accountEmail();
  const out = (await hooks.beforeSignOut?.()) || { go: true, remove: false };
  if (!out.go || who !== accountEmail()) return;
  const {ok, data} = await call("/api/auth/logout", {});
  if (who !== accountEmail()) return;
  if (!ok || data?.ok !== true) {
    const text = t("account.logout.error");
    const actions = document.querySelector("#account-panel[open] .acct-actions");
    if (!actions) return toast(text, "error");
    $("acct-signout-error")?.remove();
    actions.before(h("p", { id: "acct-signout-error", class: "acct-error", role: "alert", text }));
    return;
  }
  if (accountHistory) {
    notifyTabs("out");
    forgetStudio();
    return expire();
  }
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
  if (accountHistory) {
    notifyTabs("out");
    forgetStudio();
    return expire();
  }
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
      usage(),
      h("p", { class: "acct-lead", text: t(sso ? "account.panel.lead.sso" : "account.panel.lead.anon") }),
      benefitList(),
      h("div", { class: "acct-slot", "data-where": "panel" }, signInBlock("panel")),
      state.health?.auth?.dev_password === true && devPanel(),
      legalLine(),
      h("p", { class: "acct-fine", text: t(`account.fine${sso}`) }),
    ];
  } else if (panelView === "delete") {
    body = [
      head("account.delete.title"),
      h("p", { class: "acct-lead", text: t("account.delete.body") }),
      h(
        "div",
        { class: "acct-actions" },
        button("btn-outline acct-delete-cancel", "", t("account.cancel"), () => {
          panelView = "main";
          paintPanel();
          dlg.querySelector(".acct-delete")?.focus();
        }),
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
          h("p", { class: "acct-tier" }, [planName(), via && t("account.with", { provider: via })].filter(Boolean)
            .flatMap((part, i) => [i ? " · " : "", h("span", { class: "acct-nowrap", text: part })]))),  // prettier-ignore
      ),
      usage(),
      upgradeButton("btn btn-primary"),
      h(
        "div",
        { class: "acct-actions" },
        button("btn-outline", "", t("account.logout"), signOut, { "data-act": "logout" }),
        h("button", { class: "link acct-delete", type: "button", onclick: () => ((panelView = "delete"), paintPanel()), text: t("account.delete") }),
      ),
      h("p", { class: "acct-fine", text: t(via || a.name ? "account.fine.sso" : "account.fine") }),
    ]; // prettier-ignore
  }
  dlg.replaceChildren(h("div", { class: "modal-body acct-body" }, body));
  if (panelView === "delete") dlg.querySelector(".acct-delete-cancel")?.focus();
}
