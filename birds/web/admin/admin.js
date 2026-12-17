// The owner's console (docs/ADMIN.md). Every call goes to Bird's own server (/api/admin/*), with the admin session
// cookie (HttpOnly, set by the server) and the X-Bird-Admin header on writes. Nothing is stored in the browser except
// the language and theme the app already keeps (bird.prefs); no admin data is cached.

import { ADMIN_STRINGS } from "./admin-i18n.js";

// ------------------------------------------------------------------ pure helpers (tests/js/admin.test.mjs)

export function fill(text, vars = {}) {
  return String(text).replace(/\{(\w+)\}/g, (m, k) => (vars[k] === undefined || vars[k] === null ? m : String(vars[k])));
}

export function translate(lang, key, vars) {
  const table = ADMIN_STRINGS[lang] || ADMIN_STRINGS.fr;
  return fill(table[key] ?? ADMIN_STRINGS.fr[key] ?? key, vars);
}

/** « 1–50 sur 123 », the previous / next pages, for a listing answer {page, size, total}. */
export function pageInfo(page, size, total) {
  const p = Math.max(1, page | 0);
  const n = Math.max(0, total | 0);
  const from = n === 0 ? 0 : (p - 1) * size + 1;
  const to = Math.min(n, p * size);
  return { from, to, total: n, prev: p > 1 ? p - 1 : null, next: p * size < n ? p + 1 : null };
}

/** A day (YYYY-MM-DD) or an instant (ISO) shown in the page's language; "" for none. */
export function shortDate(value, lang) {
  if (!value) return "";
  const s = String(value);
  const d = /^\d{4}-\d{2}-\d{2}$/.test(s) ? new Date(s + "T12:00:00Z") : new Date(s);
  if (Number.isNaN(d.getTime())) return "";
  return new Intl.DateTimeFormat(lang === "en" ? "en-GB" : "fr-FR", { day: "numeric", month: "short", year: "numeric", timeZone: "Europe/Paris" }).format(d);
}

export function looksLikeEmail(value) {
  return /^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$/.test(String(value || "").trim());
}

/** The state of an API key row: live | revoked | expired. */
export function keyState(row, now = Date.now()) {
  if (row?.revoked_at) return "revoked";
  if (row?.expires_at && new Date(row.expires_at).getTime() <= now) return "expired";
  return "live";
}

/** A latency in the console: « 250 ms », « 2,5 s », « ≥ 10 s » (the histogram's open last bucket); "—" for none. */
export function fmtMs(ms, lang = "fr") {
  if (ms === null || ms === undefined) return translate(lang, "svc.none");
  const nf = new Intl.NumberFormat(lang === "en" ? "en-GB" : "fr-FR", { maximumFractionDigits: 1 });
  if (ms >= 10000) return translate(lang, "svc.over", { n: nf.format(ms / 1000) });
  return ms < 1000 ? translate(lang, "svc.ms", { n: nf.format(ms) }) : translate(lang, "svc.s", { n: nf.format(ms / 1000) });
}

/** The name of a service class for people (« Wikipédia », « Pages web lues »); an unknown class as it is. */
export function serviceLabel(lang, name) {
  const key = `svc.name.${name}`;
  const got = translate(lang, key);
  return got === key ? String(name) : got;
}

/** The message key for a failed call: {status, code} of the server's error. */
export function errorKey(status, code) {
  if (status === 0) return "err.offline";
  if (status === 401 && code === "admin_signed_out") return "err.expired";
  if (code === "no_database") return "err.db";
  if (code === "cache_store") return "err.cache_store";
  if (code === "no_data_key") return "vault.off.no_data_key";
  if (code === "bad_value") return "vault.err.form";
  if (code === "account_door") return "vault.err.account_door";
  if (code === "reauth") return "vault.err.reauth";
  if (code === "bad_code") return "vault.err.bad_code";
  if (status === 429) return "vault.err.busy";
  if (status === 503) return "err.down";
  return "err.generic";
}

// --- « Système d'agent par modèle » (GET /api/admin/agent-systems; docs/MODELS.md § 3 bis)

/** Where a model's system comes from: {key, vars} of the line under its choices. */
export function agentSourceLine(row) {
  const src = row?.state?.source;
  if (src === "admin") return { key: "agents.src.admin", vars: {} };
  if (src === "env") return { key: "agents.src.env", vars: { name: row.env?.name || "" } };
  return { key: "agents.src.default", vars: {} };
}

/** The « état actuel » chips of a model: [{key, vars, off}] (what is really in force, read-only). */
export function agentStateItems(row, lang) {
  const st = row?.state || {};
  const chip = (key, tokens) => ({ key: "agents.ctx." + key, info: true,
    vars: tokens ? { n: Number(tokens).toLocaleString(lang === "en" ? "en-GB" : "fr-FR") } : {} });
  const context = [];
  if (st.provider_context_max) context.push(chip("provider", st.provider_context_max));
  if ("endpoint_context_tokens" in st) {
    context.push(st.endpoint_context_tokens ? chip("endpoint", st.endpoint_context_tokens) : chip("undeclared"));
  }
  const request = st.context_source === "service" || ("endpoint_context_tokens" in st && st.context_source === "served");
  context.push(chip(request ? "request" : st.context_source === "served" ? "served" : "profile", st.context_tokens));
  const route = ["chat", "raw", "auto"].includes(st.route) ? st.route : "raw";
  return [
    { key: `agents.route.${route}`, vars: {}, info: true },
    ...context,
    { key: st.agent_loop ? "agents.loop.on" : "agents.loop.off", vars: {}, off: !st.agent_loop },
    { key: st.work_loop ? "agents.work.on" : "agents.work.off", vars: {}, off: !st.work_loop },
    { key: st.router === "model" ? "agents.router.model" : "agents.router.auto", vars: {}, info: true },
  ];
}

// --- « Réglages sécurisés » (GET /api/admin/vault): the server sends labels in both languages, never a secret

/** The text of a catalog field ({fr, en}) in the page's language. */
export function pick(obj, lang) {
  if (!obj || typeof obj !== "object") return "";
  return obj[lang] ?? obj.fr ?? "";
}

/** A setting's state line: {key, vars, tone} (tone: ok | env | none | warn). */
export function vaultStatus(lang, row) {
  if (row.source === "env") return { key: "vault.st.env", vars: { hint: row.hint || "" }, tone: "env" };
  if (row.rolled_back) return { key: "vault.st.rolled_back", vars: {}, tone: "warn" };
  if (row.unreadable) return { key: "vault.st.unreadable", vars: {}, tone: "warn" };
  if (row.source === "vault" && row.reseal) return { key: "vault.st.reseal", vars: { date: shortDate(row.set_at, lang), hint: row.hint || "" }, tone: "warn" };
  if (row.source === "vault") return { key: "vault.st.set", vars: { date: shortDate(row.set_at, lang), hint: row.hint || "" }, tone: "ok" };
  return { key: "vault.st.none", vars: {}, tone: "none" };
}

/** The tone of a « Tester » line: ok, warn (advice only: the id's format, an https callback) or ko. */
export function vaultCheckTone(check) {
  if (check.ok) return "ok";
  return check.id === "id_format" || check.id === "callback_https" ? "warn" : "ko";
}

/**
 * A sealed setting's write, with the step-up the server may ask for (403 « reauth »: the admin code typed again, the
 * session is renewed, the same write is sent once more). ``send`` makes the call; ``ask`` resolves to the code or null.
 */
export async function withStepUp(send, ask, signIn) {
  const r = await send();
  if (r.ok || r.status !== 403 || r.code !== "reauth") return r;
  const code = await ask();
  if (!code) return r;
  const s = await signIn(code);
  if (!s.ok) return s;
  return send();
}

/** What is wrong with a pasted value before it is sent (the server checks the exact form), or null. */
export function vaultCheck(row, value) {
  const v = String(value ?? "").trim();
  if (!v) return "vault.err.empty";
  if (v.length > (row.max || 4096)) return "vault.err.long";
  return null;
}

/** The id part of a setting's elements: BIRD_GITHUB_CLIENT_ID -> bird-github-client-id. */
export function vaultId(name) {
  return String(name).toLowerCase().replace(/[^a-z0-9]+/g, "-");
}

/** What a purge dropped, said in one sentence: here (this instance's memory) and in the shared store. */
export function purgeMessage(lang, res, label) {
  const nf = new Intl.NumberFormat(lang === "en" ? "en-GB" : "fr-FR");
  const name = res?.kind === "all" ? translate(lang, "cache.all") : label;
  const local = nf.format(res?.local || 0);
  if (res?.shared === null || res?.shared === undefined) {
    return translate(lang, res?.shared_store ? "cache.done.nocount" : "cache.done.local", { name, local });
  }
  return translate(lang, "cache.done", { name, local, shared: nf.format(res.shared) });
}

/** The freshness rule of a kind, for the table: bypass | capped (n minutes) | none. */
export function freshLabel(lang, row) {
  if (row?.fresh === "bypass") return translate(lang, "cache.fresh.bypass");
  if (row?.fresh === "capped") return translate(lang, "cache.fresh.capped", { n: Math.round((row.fresh_age || 0) / 60) });
  return translate(lang, "cache.fresh.none");
}

// --- the hosted models switched on (docs/MODELS.md « Activer les modèles »)

const endpoint35 = "bird-35b";
const providers35 = "bird-35b-factory";
const birdRoute = id => id === endpoint35 || id === providers35;

/** A single Bird35B product, including when a legacy snapshot has both routes enabled. */
export function modelsAfter(rows, id, on) {
  return (rows || []).filter(m => {
    if (birdRoute(id) && birdRoute(m.id)) return m.id === id && on;
    return m.id === id ? on : m.enabled;
  }).map(m => m.id);
}

export function stopsAll(rows, id, on) {
  return !on && !rows.some(m => m.id !== id && !(birdRoute(id) && birdRoute(m.id)) && m.configured && m.enabled);
}

export function modelPrompt(rows, row, on) {
  if (on) return row.id === providers35 ? "models.route.hf" : null;
  return row.configured && stopsAll(rows, row.id, on) ? "models.ask" : null;
}

/** State of a model row. An enabled route may still be unconfigured or unavailable. */
export function modelStateKey(row) {
  if (!row?.configured) return row?.id === providers35 ? "models.state.missing" : "models.state.notconf";
  if (!row.enabled) return "models.state.off";
  if (row.reason === "down") return "models.state.down";
  return "models.state.on";
}

// --- Bird Ads (docs/ADS.md)

/** The keywords typed in one field (commas, semicolons or new lines), trimmed, without doubles. */
export function parseKeywords(text) {
  const out = [];
  for (const part of String(text || "").split(/[,;\n]/)) {
    const k = part.trim().replace(/\s+/g, " ");
    if (k && !out.some((x) => x.toLowerCase() === k.toLowerCase())) out.push(k);
  }
  return out;
}

/** What the owner can do next with a campaign: the statuses its buttons lead to. */
export function adNext(status) {
  return { pending: ["active", "rejected"], active: ["paused"], paused: ["active", "rejected"], rejected: ["pending"] }[status] || [];
}

/** Clicks per display, as a percentage (« 9,8 % »); "—" before the first display. */
export function adRate(row, lang = "fr") {
  if (!row?.views) return "—";
  return new Intl.NumberFormat(lang === "en" ? "en-GB" : "fr-FR", { style: "percent", maximumFractionDigits: 1 }).format((row.clicks || 0) / row.views);
}

/** The message key for a refused campaign form: one per field, else the generic one. */
export function adErrorKey(status, code) {
  const known = ["bad_advertiser", "bad_title", "bad_text", "bad_url", "bad_keywords", "sensitive_keyword", "bad_credits"];
  return status === 422 && known.includes(code) ? `ads.err.${code}` : errorKey(status, code);
}

// ------------------------------------------------------------------ the page

const state = {
  lang: "fr",
  session: null,
  leaving: null,
  overview: null,
  refreshing: false,
  showMetrics: false,
  tab: "users",
  lists: { users: { page: 1, q: "" }, keys: { page: 1, q: "" }, webinar: { page: 1, q: "" }, messages: { page: 1, kind: "all" }, incidents: { page: 1, status: "open" }, academy: { page: 1 } },
  serviceDays: 7,
  purged: null, // the last purge's sentence, shown above the table (role=status)
  adEdit: null, // « Annonces »: "new", or the id of the campaign whose form is open
  vaultTest: {}, // « Réglages sécurisés »: the last check of each group (never a secret in it)
};

const t = (key, vars) => translate(state.lang, key, vars);

function h(tag, attrs = {}, children = []) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "text") el.textContent = v;
    else if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (v === true) el.setAttribute(k, "");
    else el.setAttribute(k, String(v));
  }
  for (const c of [].concat(children)) if (c !== null && c !== undefined && c !== false) el.append(c);
  return el;
}

// Authenticated requests renew the session cookie. Finish them before the
// sign-out response clears it, including writes already sent by this tab.
const inflight = new Set();
let catalogueChannel;
function call(path, options) {
  if (state.leaving) return Promise.resolve({ ok:false, status:0 });
  const task = request(path, options);
  inflight.add(task);
  return task.finally(() => inflight.delete(task));
}

async function request(path, { method = "GET", body, signal } = {}) {
  const headers = { Accept: "application/json" };
  if (method !== "GET") {
    headers["Content-Type"] = "application/json";
    headers["X-Bird-Admin"] = "1";
  }
  try {
    const r = await fetch(path, { method, headers, signal, body: body ? JSON.stringify(body) : undefined, credentials: "same-origin", cache: "no-store" });
    let data = null;
    try {
      data = await r.json();
    } catch {
      /* no body */
    }
    if (method === "POST" && r.ok && data?.ok &&
        /^\/api\/admin\/(subscriptions|models|birdcloud\/(pricing|plans\/[^/]+\/models)|images\/[^/]+\/rates|users\/[^/]+\/(access|tier|subscription))$/.test(path)) {
      // Other tabs always re-read their own permissions. Never send account data or prices.
      try { catalogueChannel?.postMessage("changed"); } catch {}
    }
    return { ok: r.ok, status: r.status, data, code: data?.detail?.code };
  } catch {
    return { ok: false, status: 0, data: null, code: null };
  }
}

let toastTimer = 0;
/** A short message at the bottom; with ``action`` ({label, run}), one button (« Annuler ») and a longer stay. */
function toast(text, kind = "ok", action = null) {
  if (state.leaving) return;
  const el = document.getElementById("toast");
  const act = action
    ? h("button", { class: "toast-act", type: "button", text: action.label, onclick: () => (el.classList.remove("show"), action.run()) })
    : null;
  el.replaceChildren(...[h("span", { text }), act].filter(Boolean)); // never the text « null »
  el.dataset.kind = kind;
  el.classList.toggle("has-act", !!act);
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), act ? 9000 : 4200);
}

/** A confirmation in a native <dialog> (focus kept inside, Escape cancels, focus back where it was): true to go on. */
function askConfirm({ title, body, ok, primary = false }) {
  const back = document.activeElement;
  return new Promise((resolve) => {
    let answer = false;
    const dlg = h("dialog", { class: "dialog", "aria-labelledby": "dlg-confirm-title", "aria-describedby": "dlg-confirm-body" });
    const cancel = h("button", { class: "btn btn-quiet", type: "button", text: t("cancel"), onclick: () => dlg.close() });
    const go = h("button", { class: primary ? "btn btn-primary" : "btn btn-danger", type: "button", text: ok, onclick: () => ((answer = true), dlg.close()) });
    dlg.append(h("form", { method: "dialog" }, [
      h("h2", { id: "dlg-confirm-title", text: title }),
      h("p", { id: "dlg-confirm-body", text: body }),
      h("div", { class: "dialog-actions" }, [cancel, go]),
    ]));
    dlg.addEventListener("close", () => {
      dlg.remove();
      if (back?.isConnected) back.focus();
      resolve(answer);
    });
    document.body.append(dlg);
    dlg.showModal();
    cancel.focus(); // a stray Enter never confirms
  });
}

/** The admin code typed again (a sealed setting's write, step-up): resolves to the code, or null when cancelled. */
function askCode() {
  const back = document.activeElement;
  return new Promise((resolve) => {
    let answer = null;
    const dlg = h("dialog", { class: "dialog", "aria-labelledby": "dlg-code-title", "aria-describedby": "dlg-code-body" });
    const input = h("input", {
      id: "dlg-code-input",
      type: "password",
      autocomplete: "off",
      spellcheck: "false",
      "data-lpignore": "true",
      "data-1p-ignore": "true",
      maxlength: "512",
      required: true,
    });
    const cancel = h("button", { class: "btn btn-quiet", type: "button", text: t("cancel"), onclick: () => dlg.close() });
    const go = h("button", { class: "btn btn-primary", type: "submit", text: t("vault.reauth.go") });
    dlg.append(h("form", {
      class: "dialog-code",
      onsubmit: (e) => {
        e.preventDefault();
        if (!input.value.trim()) return input.focus();
        answer = input.value;
        dlg.close();
      },
    }, [
      h("h2", { id: "dlg-code-title", text: t("vault.reauth.title") }),
      h("p", { id: "dlg-code-body", text: t("vault.reauth.body") }),
      h("label", { for: input.id, class: "vault-label", text: t("vault.reauth.label") }),
      input,
      h("div", { class: "dialog-actions" }, [cancel, go]),
    ]));
    dlg.addEventListener("close", () => {
      input.value = "";
      dlg.remove();
      if (back?.isConnected) back.focus();
      resolve(answer);
    });
    document.body.append(dlg);
    dlg.showModal();
    input.focus();
  });
}

function clearConsole() {
  loadSeq++;
  state.session = { ...state.session, signed_in:false };
  state.overview = state.adEdit = state.purged = null;
  state.refreshing = false;
  state.showMetrics = false;
  state.vaultTest = {};
  for (const list of Object.values(state.lists)) {
    list.page = 1;
    if ("q" in list) list.q = "";
  }
  const notice = document.getElementById("toast");
  notice.classList.remove("show");
  notice.replaceChildren();
  for (const dialog of document.querySelectorAll("dialog[open]")) dialog.close();
  const dlg = document.getElementById("dlg-delete");
  delete dlg.dataset.uid;
  delete dlg.dataset.email;
  document.getElementById("dlg-delete-input").value = "";
  document.getElementById("dlg-delete-body").textContent = "";
}

async function signOut() {
  if (state.leaving === "pending") return;
  state.leaving = "pending";
  clearConsole();
  render();
  const signal = AbortSignal.timeout(15000);
  await Promise.race([Promise.allSettled([...inflight]), new Promise(resolve =>
    signal.addEventListener("abort", resolve, {once:true}))]);
  const r = await request("/api/admin/logout", { method:"POST", body:{}, signal });
  state.leaving = r.ok && r.data?.signed_in === false ? null : "failed";
  render();
}

function failed(r) {
  if (r.status === 401 && r.code === "admin_signed_out") {
    clearConsole();
    toast(t("err.expired"), "error");
    render();
    return;
  }
  toast(t(errorKey(r.status, r.code)), "error");
}

function setLang(lang) {
  state.lang = lang === "en" ? "en" : "fr";
  document.documentElement.lang = state.lang;
  try {
    const prefs = JSON.parse(localStorage.getItem("bird.prefs") || "{}") || {};
    prefs.lang = state.lang;
    localStorage.setItem("bird.prefs", JSON.stringify(prefs));
  } catch {
    /* storage unavailable: this page only */
  }
  for (const el of document.querySelectorAll("[data-i18n]")) el.textContent = t(el.dataset.i18n);
  document.getElementById("btn-sections").setAttribute("aria-label", t("nav.search"));
  const btn = document.getElementById("btn-lang");
  btn.textContent = t("lang");
  btn.lang = state.lang === "fr" ? "en" : "fr";
  document.title = `Bird · ${t("title")}`;
}

// ------------------------------------------------------------------ sign-in

function signInView() {
  const doors = state.session?.doors || {};
  const err = h("p", { class: "error", role: "alert", id: "signin-error", hidden: true });
  const code = h("input", { id: "admin-code", type: "password", autocomplete: "off", spellcheck: "false", required: true, "aria-describedby": "signin-error" });
  const go = h("button", { class: "btn btn-primary", type: "submit", text: t("signin.go") });
  const showError = (key) => {
    err.textContent = t(key);
    err.hidden = false;
  };
  const form = h("form", {
    class: "signin-form",
    novalidate: true,
    onsubmit: async (e) => {
      e.preventDefault();
      if (!code.value.trim()) return code.focus();
      go.disabled = true;
      const r = await call("/api/admin/session", { method: "POST", body: { code: code.value } });
      go.disabled = false;
      if (!r.ok) {
        code.select();
        return showError(r.status === 429 ? "signin.busy" : r.code === "bad_code" ? "signin.bad" : errorKey(r.status, r.code));
      }
      code.value = "";
      await boot();
    },
  }, [h("label", { class: "field", for: "admin-code" }, [h("span", { text: t("signin.code") }), code]), go]);
  const parts = [h("h1", { text: t("signin.title") }), h("p", { class: "lead", text: t("signin.lead") })];
  if (doors.code) parts.push(form);
  if (doors.account && state.session?.account) {
    if (doors.code) parts.push(h("p", { class: "or", text: t("signin.or") }));
    parts.push(
      h("button", {
        class: doors.code ? "btn btn-outline wide" : "btn btn-primary wide",
        type: "button",
        text: t("signin.account", { email: state.session.account.email }),
        onclick: async () => {
          const r = await call("/api/admin/session", { method: "POST", body: { via: "account" } });
          if (!r.ok) return showError(r.code === "not_admin" ? "signin.notadmin" : errorKey(r.status, r.code));
          await boot();
        },
      }),
    );
  }
  if (!doors.code && !state.session?.account) parts.push(h("p", { class: "muted", text: t("signin.nodoor") }));
  parts.push(err, h("p", { class: "foot", text: t("signin.foot") }));
  return wrapSignin(parts);
}

function wrapSignin(parts) {
  const sec = h("section", { class: "signin card" }, parts);
  const title = sec.querySelector("h1");
  title.id = "signin-title";
  sec.setAttribute("aria-labelledby", "signin-title");
  return sec;
}

// ------------------------------------------------------------------ console

function stat(label, value, sub, extra) {
  return h("li", { class: "stat" }, [
    h("span", { class: "stat-label", text: label }),
    h("span", { class: "stat-value", text: value }),
    sub ? h("span", { class: "stat-sub", text: sub }) : null,
    extra ? h("span", { class: "stat-sub", text: extra }) : null,
  ]);
}

function count(n) {
  return Number.isSafeInteger(n) && n >= 0 ? n.toLocaleString(state.lang === "en" ? "en-GB" : "fr-FR") : "—";
}

function statsView() {
  const c = state.overview?.counts;
  if (!c) return null;
  const api = c.api || {};
  const sub = (key,n) => Number.isSafeInteger(n) && n >= 0 ? t(key, {n:count(n)}) : null;
  return h("ul", { id:"metrics", class: "stats", "aria-label": t("stat.title") }, [
    stat(t("stat.users"), count(c.users), sub("stat.users.sub", c.new_7d), c.pro ? sub("stat.pro", c.pro) : null),
    stat(t("stat.active"), count(c.active_7d), sub("stat.active.sub", c.active_today)),
    stat(t("stat.beta"), count(c.beta), sub(c.beta_pending === 1 ? "stat.beta.sub.one" : "stat.beta.sub", c.beta_pending)),
    stat(t("stat.api"), api.available ? count(api.beta) : "—", api.available
      ? t(api.keys === 1 ? "stat.api.sub.one" : "stat.api.sub", { keys: count(api.keys), pending: count(api.pending) })
      : api.available === false ? t("stat.api.off") : null),
    stat(t("stat.webinar"), count(c.webinar), t(c.webinar === 1 ? "stat.webinar.sub.one" : "stat.webinar.sub")),
  ]);
}

function overviewView() {
  const data = state.overview;
  const time = data?.at?.toLocaleTimeString(state.lang === "en" ? "en-GB" : "fr-FR", {hour:"2-digit", minute:"2-digit"});
  const refresh = h("button", { id:"overview-refresh", type:"button", class:"btn btn-outline",
    title:t("stat.refresh"), "aria-label":t("stat.refresh"), "aria-disabled":String(state.refreshing),
    onclick:() => { if (!state.refreshing) refreshOverview(); },
  }, h("span", { "aria-hidden":"true", text:"↻" }));
  const items = [];
  for (const [id, key] of [["requests","stat.todo"], ["contact","stat.mail"]]) {
    const n = tabBadge(id, data?.counts);
    if (n) items.push(h("button", { id:"overview-" + id, type:"button", class:"queue-item",
      text:t(n === 1 ? key + ".one" : key, {n:count(n)}), onclick:() => selectTab(id, true) }));
  }
  return h("section", { id:"overview", "aria-labelledby":"overview-title", class:state.showMetrics ? "expanded" : null }, [
    h("div", { class:"overview-head" }, [
      h("h1", { id:"overview-title", text:t("stat.title") }),
      items.length ? h("div", { class:"queue-items" }, items) : null,
      h("div", { class:"overview-time" }, [
        h("span", { role:"status", text:state.refreshing ? t("loading") :
          data?.failed || !time ? "" : t("stat.at", {time}) }),
        data?.counts && h("button", { id:"overview-details", type:"button", class:"btn btn-quiet",
          "aria-label":t("stat.details"), "aria-controls":"metrics", "aria-expanded":String(state.showMetrics),
          onclick:() => { state.showMetrics = !state.showMetrics; updateOverview(); } }),
        refresh,
      ]),
    ]),
    data?.failed && h("div", { class:"overview-error stats-failed", role:"alert" }, [
      h("p", { text:time ? t("stat.stale", {time}) : t("stat.failed") }),
      h("button", { id:"overview-retry", type:"button", class:"btn btn-outline", text:t("retry"),
        "aria-disabled":String(state.refreshing), onclick:() => { if (!state.refreshing) refreshOverview(); } }),
    ]),
    data?.accounts === false && h("p", {class:"note", text:t("accounts.off")}),
    statsView(),
  ]);
}

const SHORT_TABS = new Set(["contact", "keys", "services", "vault"]);
export const ALL_TABS = ["users", "requests", "contact", "incidents", "subscriptions", "academy", "keys", "webinar", "models", "images", "services", "caches", "vault", "ads"];

/** The number on a tab: what waits for the owner there (requests to accept, messages not read yet). */
export function tabBadge(id, counts = {}) {
  if (id === "requests") return (counts.beta_pending || 0) + (counts.api?.pending || 0);
  if (id === "contact") return counts.messages_unread || 0;
  if (id === "incidents") return counts.incidents_open || 0; // usage-policy incidents not reviewed yet
  return 0;
}

const visibleTabs = () => ALL_TABS.filter(id => id !== "ads" || state.session?.ads);
const sections = {
  people:["users", "requests", "incidents", "subscriptions", "keys"],
  content:["contact", "academy", "webinar", "ads"],
  system:["models", "images", "services", "caches", "vault"],
};

function openSections() {
  if (!state.session?.signed_in || document.querySelector("dialog[open]")) return;
  const back = document.activeElement;
  const dlg = h("dialog", { class:"dialog sections", "aria-labelledby":"section-title" });
  const input = h("input", { type:"search", autocomplete:"off", spellcheck:"false",
    "aria-label":t("nav.search"), placeholder:t("nav.placeholder") });
  const results = h("div", { class:"section-results" });
  const close = h("button", { type:"button", class:"btn btn-quiet", "aria-label":t("nav.close"),
    text:"×", onclick:() => dlg.close() });
  const fold = text => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
  const allowed = visibleTabs();
  let selected, email;
  function show() {
    const query = fold(input.value.trim()).split(/\s+/);
    results.replaceChildren();
    for (const [key, ids] of Object.entries(sections)) {
      const group = t(`nav.${key}`);
      const links = [];
      for (const id of ids) {
        if (!allowed.includes(id)) continue;
        const name = t(`tab.${id}`);
        const alias = ADMIN_STRINGS[state.lang]["nav.alias." + id] || "";
        const text = fold([name, alias, group].join(" "));
        if (!query.every(word => text.includes(word))) continue;
        links.push(h("button", { type:"button", class:"section-item", id:"section-" + id,
          "aria-current":id === state.tab ? "page" : null,
          onclick:() => { selected = id; dlg.close(); },
        }, [name, tabBadgeView(id)]));
      }
      if (links.length) results.append(h("div", { class:"section-group" }, [
        h("h3", { text:group }), ...links,
      ]));
    }
    // Keep typed addresses local until Enter or click. Never put them into the route.
    const address = input.value.trim();
    if (/^[^\s@]+@[^\s@]+$/.test(address) && address.length <= 254) {
      results.append(h("button", {type:"button",class:"section-item",id:"section-email",
        text:t("nav.email") + " · " + address, onclick:() => { email = address; dlg.close(); }}));
    }
    if (!results.childElementCount) results.append(h("p", {class:"muted", role:"status", text:t("nav.none")}));
    results.scrollTop = 0;
  }
  input.addEventListener("input", show);
  dlg.addEventListener("keydown", event => {
    if (event.isComposing || event.altKey || event.ctrlKey || event.metaKey) return;
    if (event.key === "Escape") { event.preventDefault(); dlg.close(); return; }
    const items = [...results.querySelectorAll("button")];
    const index = items.indexOf(event.target);
    if (!items.length || (index < 0 && event.target !== input)) return;
    if (event.target === input && event.key === "Enter") {
      event.preventDefault();
      items[0].click();
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const next = index + (event.key === "ArrowDown" ? 1 : -1);
      (index < 0 && next < 0 ? items.at(-1) : items[next] || input).focus();
    }
  });
  dlg.addEventListener("close", () => {
    dlg.remove();
    if (email && state.session?.signed_in) {
      state.lists.users = {page:1, q:email};
      selectTab("users", true);
    } else if (selected && state.session?.signed_in && selected !== state.tab) selectTab(selected, true);
    else if (back?.isConnected) back.focus({preventScroll:true});
  });
  dlg.append(h("div", {class:"section-head"}, [
    h("h2", { id:"section-title", text:t("nav.search") }), close, input,
  ]), results);
  show();
  document.body.append(dlg);
  dlg.showModal();
  input.focus();
}

function tabBadgeView(id) {
  const n = tabBadge(id, state.overview?.counts);
  if (!n) return null;
  const label = id === "contact" ? "msg.unread.n" : id === "incidents" ? "inc.open.n" : "req.pending.n";
  const grave = id === "incidents" && state.overview?.counts?.incidents_open_grave > 0;
  return h("span", { class: grave ? "badge badge-grave" : "badge", text:count(n), "aria-label":t(label, {n:count(n)}) });
}

function tabsView() {
  const allowed = visibleTabs();
  const TABS = Object.values(sections).flat().filter(id => allowed.includes(id));
  const list = h("div", { class: "tabs", role: "tablist", "aria-label": t("title") });
  for (const id of TABS) {
    const selected = state.tab === id;
    const b = h("button", {
      class: "tab",
      title: SHORT_TABS.has(id) ? t(`tab.${id}`) : null,
      role: "tab",
      type: "button",
      id: `tab-${id}`,
      "aria-selected": selected ? "true" : "false",
      "aria-controls": "panel",
      tabindex: selected ? "0" : "-1",
      onclick: () => selectTab(id),
      onkeydown: (e) => {
        const i = TABS.indexOf(id);
        const to = e.key === "ArrowRight" ? TABS[(i + 1) % TABS.length] : e.key === "ArrowLeft" ? TABS[(i + TABS.length - 1) % TABS.length] : e.key === "Home" ? TABS[0] : e.key === "End" ? TABS[TABS.length - 1] : null;
        if (to) {
          e.preventDefault();
          selectTab(to, true);
        }
      },
    }, [
      // Short labels leave room for both model tabs. Keep the full label in the tooltip.
      h("span", { text: t(`tab.${id}${SHORT_TABS.has(id) ? ".short" : ""}`) }),
      tabBadgeView(id),
    ]);
    list.append(b);
  }
  // a narrow screen scrolls the row: the chosen tab centred once drawn, the fade gone at the end of the row
  const end = () => list.classList.toggle("is-end", list.scrollLeft + list.clientWidth >= list.scrollWidth - 2);
  list.addEventListener("scroll", end, { passive: true });
  requestAnimationFrame(() => {
    const on = list.querySelector('[aria-selected="true"]');
    if (list.isConnected && on && list.scrollWidth > list.clientWidth) {
      const b = list.getBoundingClientRect();
      const o = on.getBoundingClientRect();
      list.scrollLeft += o.left - b.left - (b.width - o.width) / 2;
    }
    end();
  });
  return list;
}

function selectTab(id, focus = false, manageModels = false) {
  const linked = ["academy", "subscriptions", "models", "images"];
  if (linked.includes(id) || linked.includes(location.hash.slice(1)))
    history.replaceState(null, "", location.pathname + location.search + (linked.includes(id) ? "#" + id : ""));
  state.tab = id;
  render(manageModels);
  const tab = document.getElementById(`tab-${id}`);
  // at 360 px the tab row scrolls sideways: keep the chosen tab whole on screen
  tab?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
  if (focus) tab?.focus();
}

function pager(kind, info, total) {
  const p = pageInfo(info.page, info.size || 50, total);
  if (!p.total) return null;
  const go = (page) => {
    state.lists[kind].page = page;
    loadPanel();
  };
  return h("nav", { class: "pager", "aria-label": t("page.nav") }, [
    h("span", { class: "muted", text: t("page.range", { from: p.from, to: p.to, total: p.total }) }),
    h("div", { class: "pager-btns" }, [
      h("button", { class: "btn btn-outline", type: "button", disabled: !p.prev, text: t("page.prev"), onclick: () => go(p.prev) }),
      h("button", { class: "btn btn-outline", type: "button", disabled: !p.next, text: t("page.next"), onclick: () => go(p.next) }),
    ]),
  ]);
}

function searchBox(kind, placeholderKey) {
  const input = h("input", { type: "search", id: `q-${kind}`, value: state.lists[kind].q, placeholder: t(placeholderKey), autocomplete: "off", spellcheck: "false" });
  let timer = 0;
  input.addEventListener("input", () => {
    // Invalidate the previous result before the debounce. It could otherwise
    // replace this input and cancel the more recent search along with it.
    loadSeq++;
    state.lists[kind] = { page: 1, q: input.value.trim() };
    const panel = input.closest("#panel");
    panel?.setAttribute("aria-busy", "true");
    for (const el of panel?.querySelectorAll(".table-wrap, .pager") || []) el.inert = true;
    clearTimeout(timer);
    timer = setTimeout(() => {
      if (!input.isConnected) return;
      loadPanel({ keepFocus: `q-${kind}` });
    }, 300);
  });
  return h("div", { class: "search", role: "search" }, [h("label", { class: "sr-only", for: `q-${kind}`, text: t(placeholderKey) }), input]);
}

function emptyRow(text) {
  return h("p", { class: "empty", text });
}

function table(captionKey, columns, rows) {
  return h("div", { class: "table-wrap" }, [
    h("table", { class: "table" }, [
      h("caption", { class: "sr-only", text: t(captionKey) }),
      h("thead", {}, [h("tr", {}, columns.map((c) => h("th", { scope: "col", text: t(c) })))]),
      h("tbody", {}, rows),
    ]),
  ]);
}

function td(colKey, content, cls) {
  return h("td", { "data-label": t(colKey), class: cls }, [].concat(content));
}

// --- users

// Mirror public_usage's truncation. An account with a fraction of a credit left is never at 100%.
export function creditShare(used, included, lang) {
  const hundredths = Number(BigInt(Math.min(used, included)) * 10000n / BigInt(included));
  const percent = new Intl.NumberFormat(lang === "en" ? "en-GB" : "fr-FR",
    { style: "percent", maximumFractionDigits: 2 });
  return used && !hundredths ? "< " + percent.format(.0001) : percent.format(hundredths / 10000);
}

// Use the member's actual monthly snapshot. Do not mix it with an allowance from another plan.
function monthlyCredits(c, detail = false, planId) {
  const valid = n => Number.isSafeInteger(n) && n >= 0;
  if (!c || !planId || c.plan_id !== planId || !/^\d{4}-(0[1-9]|1[0-2])$/.test(c.month) || typeof c.incomplete !== "boolean" ||
      ![c.amount_micros, c.included_micros, c.remaining_micros].every(valid) || !c.included_micros ||
      c.remaining_micros !== Math.max(0, c.included_micros - c.amount_micros)) {
    return h("p", { class:"muted credit-missing", text:t("credits.missing") });
  }
  const locale = state.lang === "en" ? "en-GB" : "fr-FR";
  const nf = new Intl.NumberFormat(locale, { maximumFractionDigits:6 });
  const units = n => nf.format(n / 1e6);
  const month = new Intl.DateTimeFormat(locale, { month:"long", year:"numeric", timeZone:"UTC" })
    .format(new Date(c.month + "-01T00:00:00Z"));
  const partial = c.incomplete || c.image_unknown > 0 || (Array.isArray(c.models) && c.models.some(m => m?.incomplete > 0));
  const balance = t(partial ? "credits.provisional" : "credits.balance", { n:units(c.remaining_micros) });
  const amount = t("credits.used", { used:units(c.amount_micros), total:units(c.included_micros) });
  const share = t("credits.share", { n: creditShare(c.amount_micros, c.included_micros, state.lang) });
  return h("div", { class:"credit-summary" }, [
    detail && h("h3", { text:t("credits.title") + " · " + month }),
    h("strong", { text:detail ? amount : share, title:month + " · " + amount }),
    h("progress", { max:c.included_micros, value:Math.min(c.amount_micros, c.included_micros),
      "aria-label":t("col.credits"), "aria-valuetext":share + " · " + amount }),
    h("span", { class:"muted credit-balance", text:detail ? balance : t("credits.limit", { n:units(c.included_micros) }) }),
    c.amount_micros > c.included_micros && h("span", { class:"credit-partial", text:t("credits.over") }),
    partial && h("span", { class:"credit-partial", text:t("credits.partial") }),
  ]);
}

async function openAccess(user, back) {
  if (back.hasAttribute("aria-busy")) return;
  back.setAttribute("aria-busy", "true");
  const module = await import("./account-access.js").catch(() => null);
  back.removeAttribute("aria-busy");
  if (!back.isConnected || state.leaving || !state.session?.signed_in || document.querySelector("dialog[open]")) return;
  if (!module) return failed({ status:0 });
  module.openAccess(user, { h, call, toast, failed, askConfirm, back, lang:state.lang,
    credits:"credits" in user && monthlyCredits(user.credits, true, user.plan_id),
    plan:document.getElementById("sub-user-" + user.id) });
}

function usersView(list, catalogue) {
  const monthly = catalogue?.tracked || list.rows?.some(row => "credits" in row);
  const usageCol = monthly ? "col.credits" : "col.today";
  const legacy = list.subscriptions == null && !list.rows?.some(row => row.plan_id);
  const rows = (list.rows || []).map((u) => {
    const tier = legacy ? h("select", {
      "aria-label": t("tier.label", { email: u.email }),
      onchange: (e) => setTier(u, e.target.value, e.target),
    }, ["free", "pro"].map((v) => h("option", { value: v, selected: u.tier === v, text: t(`tier.${v}`) })))
      : catalogue?.account(u) || u.plan_id || t(`tier.${u.tier}`);
    // the state and the action are two things: a badge says where the person is, a quiet button changes it
    const beta = h("div", { class: "beta-cell" }, u.beta
      ? [h("span", { class: "state state-on", text: t("beta.on") }),
        h("button", { class: "btn btn-quiet btn-small", type: "button", text: t("beta.revoke"), "aria-label": t("beta.revoke.aria", { email: u.email }), onclick: () => revokeBeta(u.email) })]
      : [u.beta_requested ? h("span", { class: "state state-asked", text: t("beta.state.asked") }) : null,
        h("button", { class: "btn btn-outline btn-small", type: "button", text: t("beta.grant"), "aria-label": t("beta.grant.aria", { email: u.email }), onclick: () => setBeta(u.email, true) })]);
    const api = u.api ? `${t("api.on")} · ${t("api.keys", { n: u.keys || 0 })}` : u.api_requested ? t("api.asked") : t("api.none");
    const last = u.last_day ? shortDate(u.last_day, state.lang) : t("never");
    // on a phone, the low-value columns are one muted line under the address
    const meta = [t("meta.created", { date: shortDate(u.created_at, state.lang) }), t("meta.last", { date: last }),
      !monthly && t("today.short", { m: u.today_m || 0, a: u.today_a || 0 }), list.api ? t("meta.api", { api }) : null].filter(Boolean).join(" · ");
    return h("tr", {}, [
      td("col.email", [h("span", { class: "email", text: u.email }), h("span", { class: "row-meta", text: meta })], "cell-email"),
      td("col.created", shortDate(u.created_at, state.lang), "cell-desk"),
      td("col.tier", tier),
      td("col.last", last, "cell-desk"),
      monthly ? td(usageCol, monthlyCredits(u.credits, false, u.plan_id), "cell-credits") : td(usageCol, h("span", {
        title: t("today.of", { m: u.today_m || 0, a: u.today_a || 0 }),
        text: t("today.short", { m: u.today_m || 0, a: u.today_a || 0 }),
      }), "cell-desk"),
      td("col.beta", beta),
      ...(list.api ? [td("col.api", api, "cell-desk")] : []),
      td("col.actions", h("div", { class:"account-actions" }, [
        !legacy && h("button", { class:"btn btn-small access-open", type:"button", text:t("access.open"),
          "aria-label":t("access.label", {email:u.email}), "aria-haspopup":"dialog", onclick:e => openAccess(u, e.currentTarget) }),
        h("button", { class: "btn btn-danger-quiet", type: "button", text: t("delete"), "aria-label": t("delete.aria", { email: u.email }), onclick: () => askDelete(u) }),
      ])),
    ]);
  });
  const cols = ["col.email", "col.created", "col.tier", "col.last", usageCol, "col.beta", ...(list.api ? ["col.api"] : []), "col.actions"];
  const q = state.lists.users.q;
  return [
    h("div", { class:"account-head" }, [
      h("div", {}, [h("h2", {text:t(legacy ? "tab.users" : "access.title")}, [
        h("span", {class:"account-total", "aria-live":"polite", text:count(list.total)})]),
        !legacy && h("p", {class:"muted",text:t("access.hint")})]),
      searchBox("users", "search.users"),
      h("button", { id: "manage-plans", type: "button", class: "btn btn-outline", text: t("plans.manage"),
        onclick: () => selectTab("subscriptions", true) })]),
    !legacy && !catalogue && h("p", { class: "muted", role: "status", text: t("plans.unavailable") }),
    rows.length ? table("tab.users", cols, rows) : emptyRow(q ? t("users.none", { q }) : t("users.empty")),
    pager("users", list, list.total),
  ];
}

/** Bird local for one address; every change can be undone from its toast (« Annuler » posts the previous value). */
async function setBeta(email, grant, undoing = false) {
  const r = await call("/api/admin/beta", { method: "POST", body: { email, grant } });
  if (!r.ok) return failed(r);
  // undoing a removal lets the person in again but cannot bring back the installs it revoked: said as it is
  if (undoing) toast(t(grant ? "undone.beta.regrant" : "undone.beta.revoke", { email }));
  else toast(t(grant ? "beta.granted" : "beta.revoked", { email }), "ok", { label: t("undo"), run: () => setBeta(email, !grant, true) });
  refreshOverview();
  loadPanel();
}

/** Removing Bird local revokes the person's installs: asked first, in a dialog. */
async function revokeBeta(email) {
  if (!(await askConfirm({ title: t("beta.revoke.title", { email }), body: t("beta.revoke.body"), ok: t("beta.revoke.go") }))) return;
  return setBeta(email, false);
}

async function setTier(u, value, select = null, undoing = false) {
  const before = u.tier;
  if (select) select.disabled = true;
  const r = await call(`/api/admin/users/${u.id}/tier`, { method: "POST", body: { tier: value } });
  if (select) select.disabled = false;
  if (!r.ok) {
    if (select) select.value = before;
    return failed(r);
  }
  u.tier = value;
  if (undoing) {
    toast(t("undone", { email: u.email }));
    loadPanel();
  } else toast(t("tier.done", { email: u.email, tier: t(`tier.${value}`) }), "ok", { label: t("undo"), run: () => setTier(u, before, null, true) });
  refreshOverview();
}

function askDelete(u) {
  const dlg = document.getElementById("dlg-delete");
  const input = document.getElementById("dlg-delete-input");
  const err = document.getElementById("dlg-delete-error");
  document.getElementById("dlg-delete-body").textContent = t("del.body", { email: u.email });
  for (const el of dlg.querySelectorAll("[data-i18n]")) el.textContent = t(el.dataset.i18n);
  input.value = "";
  err.hidden = true;
  dlg.dataset.uid = u.id;
  dlg.dataset.email = u.email;
  dlg.showModal();
  input.focus();
}

function wireDeleteDialog() {
  const dlg = document.getElementById("dlg-delete");
  const input = document.getElementById("dlg-delete-input");
  const err = document.getElementById("dlg-delete-error");
  const go = document.getElementById("dlg-delete-go");
  document.getElementById("dlg-delete-cancel").addEventListener("click", () => dlg.close());
  document.getElementById("form-delete").addEventListener("submit", async (e) => {
    e.preventDefault();
    const email = dlg.dataset.email;
    if (input.value.trim().toLowerCase() !== email) {
      err.textContent = t("del.mismatch");
      err.hidden = false;
      input.focus();
      return;
    }
    go.disabled = true;
    const r = await call(`/api/admin/users/${dlg.dataset.uid}/delete`, { method: "POST", body: { email: input.value.trim() } });
    go.disabled = false;
    if (!r.ok) {
      err.textContent = t(r.code === "confirm" ? "del.mismatch" : errorKey(r.status, r.code));
      err.hidden = false;
      return;
    }
    dlg.close();
    toast(t("del.done"));
    refreshOverview();
    loadPanel();
  });
}

// --- requests

function requestCard(kind, row) {
  const decide = async (decision) => {
    const r = await call(`/api/admin/requests/${kind}/${row.id}`, { method: "POST", body: { decision } });
    if (!r.ok) return failed(r);
    toast(t(decision === "approve" ? "req.approved" : "req.refused", { email: row.email }));
    refreshOverview();
    loadPanel();
  };
  return h("li", { class: "req" }, [
    h("div", { class: "req-main" }, [
      h("span", { class: "email", text: row.email }),
      h("span", { class: "muted", text: t("req.asked", { date: shortDate(row.created_at, state.lang) }) + (row.lang ? ` · ${row.lang.toUpperCase()}` : "") }),
      row.text ? h("p", { class: "req-text", text: row.text }) : null,
    ]),
    h("div", { class: "req-actions" }, [
      h("button", { class: "btn btn-outline", type: "button", text: t("req.refuse"), "aria-label": t("req.refuse.aria", { email: row.email }), onclick: () => decide("refuse") }),
      h("button", { class: "btn btn-primary", type: "button", text: t("req.approve"), "aria-label": t("req.approve.aria", { email: row.email }), onclick: () => decide("approve") }),
    ]),
  ]);
}

// Messages and reminder requests. Only an explicit, dated opt-in allows further contact.

/** The muted line under a message: when, language, and whether it was also e-mailed. */
export function messageMeta(lang, row) {
  const parts = [shortDate(row.created_at, lang), (row.lang || "fr").toUpperCase()];
  if (row.mailed_at) parts.push(translate(lang, "msg.mailed"));
  return parts.join(" · ");
}

/** A reply link: the person's own address and a subject, only when they gave one (never the owner's). */
export function replyHref(row, lang = "fr") {
  if (!row?.email || !looksLikeEmail(row.email) || /[?#%&,:;\s]/.test(row.email)) return null;
  const subject = row.kind === "reminder" ? "msg.write.subject" : "msg.subject";
  return `mailto:${row.email}?subject=${encodeURIComponent(translate(lang, subject))}`;
}

function messageCard(row) {
  const unread = !row.read_at;
  const who = row.name || row.email || t("msg.anon");
  const reminder = row.kind === "reminder";
  const consent = (reminder || row.kind === "message") && row.email && shortDate(row.newsletter_at, state.lang);
  const contacted = !!row.contacted_at;
  const write = async (button, action, body, notice) => {
    if (!button.isConnected || button.disabled) return;
    button.disabled = true;
    const r = await call(`/api/admin/messages/${encodeURIComponent(row.id)}/${action}`, { method: "POST", body });
    if (!r.ok) {
      button.disabled = false;
      if (button.isConnected) button.focus();
      return failed(r);
    }
    toast(t(notice));
    refreshOverview();
    if (state.tab !== "contact") return;
    const filteredOut = action === "unsubscribe" && state.lists.messages.kind === "newsletter";
    const remaining = reminder ? follow : mark;
    loadPanel({ keepFocus: filteredOut ? "msg-filter-newsletter" : action === "unsubscribe" ? remaining.id : button.id });
  };
  const mark = h("button", {
    class: reminder ? "btn btn-quiet msg-read" : unread ? "btn btn-primary" : "btn btn-outline",
    type: "button", id: `msg-mark-${row.id}`, text: t(unread ? "msg.read" : "msg.unread.mark"),
    "aria-label": t(unread ? "msg.read.aria" : "msg.unread.aria", { who }),
    onclick: () => write(mark, "read", { read: unread }, unread ? "msg.marked" : "msg.unmarked"),
  });
  const follow = reminder && h("button", {
    class: contacted ? "btn btn-outline" : "btn btn-primary", type: "button", id: `msg-follow-${row.id}`,
    text: t(contacted ? "msg.undo" : "msg.done"), "aria-describedby": `msg-who-${row.id}`,
    onclick: () => write(follow, "contacted", { contacted: !contacted }, contacted ? "msg.reset" : "msg.saved"),
  });
  const remove = consent ? h("button", {
    class: "btn btn-danger-quiet msg-remove", type: "button", text: t("msg.remove"), "aria-describedby": `msg-who-${row.id}`,
    onclick: async () => {
      const body = t(reminder ? "msg.remove.body" : "msg.remove.message", { email: row.email });
      if (await askConfirm({ title: t("msg.remove.title"), body, ok: t("msg.remove") }))
        await write(remove, "unsubscribe", {}, "msg.removed");
    },
  }) : null;
  const reply = replyHref(row, state.lang);
  const scopeClass = reminder ? " msg-reminder" : consent ? " msg-subscribed" : "";
  return h("li", { class: `req msg${scopeClass}${unread ? " is-unread" : ""}` }, [
    h("div", { class: "req-main" }, [
      h("span", { class: "msg-who", id: `msg-who-${row.id}` }, [
        unread ? h("span", { class: "msg-dot", "aria-hidden": "true" }) : null,
        h("span", { class: "email", text: who }),
        unread ? h("span", { class: "sr-only", text: ` (${t("msg.unread")})` }) : null,
      ]),
      row.name && row.email ? h("span", { class: "muted email", text: row.email }) : null,
      h("div", { class: "msg-meta" }, [
        h("span", { class: "muted", text: messageMeta(state.lang, row) }), reminder && mark,
      ]),
      !reminder && row.message ? h("p", { class: "req-text msg-text", text: row.message }) : null,
    ]),
    (reminder || consent) && h("div", { class: "msg-scope" }, [
      h("strong", { text: t(consent ? "msg.opted" : "msg.once") }),
      consent ? h("span", { class: "muted", text: t("msg.consent", { date: consent }) }) : null,
      remove,
    ]),
    h("div", { class: "msg-actions" }, [
      reminder && h("span", {
        class: contacted ? "state state-live" : "state msg-pending",
        text: contacted ? t("msg.contacted", { date: shortDate(row.contacted_at, state.lang) }) : t("msg.pending"),
      }),
      h("div", { class: "req-actions" }, [
        reply ? h("a", { class: "btn btn-outline", href: reply, text: t(reminder ? "msg.write" : "msg.reply"), "aria-describedby": `msg-who-${row.id}` }) : null,
        reminder ? follow : mark,
      ]),
    ]),
  ]);
}

function messagesSection(list) {
  const id = "req-messages";
  const selected = state.lists.messages.kind;
  const filters = h("div", { class: "msg-filters", role: "group", "aria-label": t("msg.filter") },
    ["all", "reminder", "newsletter", "message"].map(kind => h("button", {
      class: "btn", type: "button", id: `msg-filter-${kind}`, text: t(`msg.${kind}`),
      "aria-pressed": String(kind === selected),
      onclick: () => {
        if (kind === state.lists.messages.kind) return;
        state.lists.messages = { kind, page: 1 };
        loadPanel({ keepFocus: `msg-filter-${kind}` });
      },
    })),
  );
  const body = list.available === false
    ? h("p", { class: "empty", text: t("msg.off") })
    : list.rows?.length
      ? h("ul", { class: "reqs" }, list.rows.map(messageCard))
      : h("p", { class: "empty", role: "status", text: t(selected === "all" ? "msg.empty" : "msg.filtered") });
  return h("section", { class: "block", "aria-labelledby": id }, [
    h("div", { class: "msg-heading" }, [
      h("div", {}, [
        h("h2", { id, text: t("tab.contact") }),
        h("p", { class: "muted", text: t("msg.lead") }),
      ]),
      list.available === false ? null : filters,
    ]),
    body,
    list.available === false ? null : pager("messages", list, list.total),
  ]);
}

// --- « Incidents » (GET /api/admin/incidents; birds/web/policy_turn.py, docs/ADMIN.md): requests declined under the
// usage policy, in closed words only; a severe incident's sealed excerpt opens on an explicit, audited click.

export const INCIDENT_STATUSES = ["open", "reviewed", "actioned", "dismissed"];

/** Who raised it, in words: an account or an API key (a short reference), a visitor's daily fingerprint, or none. */
export function incidentWho(lang, row) {
  const short = (id) => String(id).slice(0, 8);
  if (row?.user_id) return translate(lang, "inc.who.account", { id: short(row.user_id) });
  if (row?.api_key_id) return translate(lang, "inc.who.key", { id: short(row.api_key_id) });
  return translate(lang, row?.has_visitor ? "inc.who.visitor" : "inc.who.none");
}

/** The muted line of an incident: when, where, how it was caught, who, how many times, whether it was mailed. */
export function incidentMeta(lang, row) {
  const parts = [shortDate(row.created_at, lang), translate(lang, `inc.surface.${row.surface}`),
    translate(lang, `inc.detector.${row.detector}`), incidentWho(lang, row)];
  if (row.hits > 1) parts.push(translate(lang, "inc.hits", { n: row.hits }));
  if (row.mailed_at) parts.push(translate(lang, "inc.mailed"));
  return parts.join(" · ");
}

function incidentCard(row, list) {
  const grave = row.severity === "grave";
  const titleId = `inc-title-${row.id}`;
  const review = async (button, status) => {
    if (!button.isConnected || button.disabled) return;
    button.disabled = true;
    const r = await call(`/api/admin/incidents/${encodeURIComponent(row.id)}/review`, { method: "POST", body: { status } });
    if (!r.ok) {
      button.disabled = false;
      if (button.isConnected) button.focus();
      return failed(r);
    }
    toast(t("inc.marked"));
    refreshOverview();
    if (state.tab === "incidents") loadPanel({ keepFocus: `inc-filter-${state.lists.incidents.status}` });
  };
  const excerptBox = h("div", { class: "inc-excerpt-box" });
  const show = row.has_excerpt && list.excerpts && h("button", {
    class: "btn btn-outline", type: "button", id: `inc-show-${row.id}`, text: t("inc.excerpt.show"),
    "aria-describedby": titleId,
    onclick: async () => {
      if (!(await askConfirm({ title: t("inc.excerpt.title"), body: t("inc.excerpt.body"), ok: t("inc.excerpt.show") }))) return;
      const r = await call(`/api/admin/incidents/${encodeURIComponent(row.id)}/excerpt`, { method: "POST", body: {} });
      if (!r.ok || typeof r.data?.text !== "string") return failed(r);
      // shown in this card only, never kept: a new render hides it again
      excerptBox.replaceChildren(h("p", { class: "inc-excerpt-label", text: t("inc.excerpt.label") }),
        h("blockquote", { class: "inc-excerpt", dir: "auto", text: r.data.text }));
      show.remove();
      excerptBox.querySelector("blockquote").tabIndex = -1;
      excerptBox.querySelector("blockquote").focus();
    },
  });
  const actions = row.status === "open"
    ? ["reviewed", "actioned", "dismissed"]
    : ["open"];
  return h("li", { class: `req inc${grave ? " is-grave" : ""}${row.status === "open" ? " is-open" : ""}`, "data-incident": row.id }, [
    h("div", { class: "req-main" }, [
      h("span", { class: "inc-title" }, [
        h("strong", { id: titleId, text: t(`inc.cat.${row.category}`) }),
        grave ? h("span", { class: "state inc-grave", text: t("inc.grave") }) : null,
        row.status !== "open" ? h("span", { class: "state state-revoked", text: t(`inc.${row.status}`) }) : null,
      ]),
      h("span", { class: "muted", text: incidentMeta(state.lang, row) }),
      row.has_excerpt && !list.excerpts ? h("span", { class: "muted", text: t("inc.excerpt.nokey") }) : null,
      excerptBox,
    ]),
    h("div", { class: "req-actions" }, [
      show || null,
      ...actions.map((status) => {
        const b = h("button", {
          class: status === "reviewed" ? "btn btn-primary" : "btn btn-outline", type: "button",
          id: `inc-${status}-${row.id}`, text: t(`inc.mark.${status}`), "aria-describedby": titleId,
          onclick: () => review(b, status),
        });
        return b;
      }),
    ]),
  ]);
}

function incidentsSection(list) {
  const id = "inc-heading";
  const selected = state.lists.incidents.status;
  const filters = h("div", { class: "msg-filters", role: "group", "aria-label": t("inc.filter") },
    [...INCIDENT_STATUSES, "all"].map((status) => h("button", {
      class: "btn", type: "button", id: `inc-filter-${status}`, text: t(`inc.${status}`),
      "aria-pressed": String(status === selected),
      onclick: () => {
        if (status === state.lists.incidents.status) return;
        state.lists.incidents = { status, page: 1 };
        loadPanel({ keepFocus: `inc-filter-${status}` });
      },
    })),
  );
  const body = list.available === false
    ? h("p", { class: "empty", text: t("inc.off") })
    : list.rows?.length
      ? h("ul", { class: "reqs" }, list.rows.map((row) => incidentCard(row, list)))
      : h("p", { class: "empty", role: "status", text: t(selected === "open" ? "inc.empty" : "inc.filtered") });
  return h("section", { class: "block", "aria-labelledby": id }, [
    h("div", { class: "msg-heading" }, [
      h("div", {}, [
        h("h2", { id, text: t("tab.incidents") }),
        h("p", { class: "muted", text: t("inc.lead") }),
        list.available === false ? null
          : h("p", { class: "muted", text: t("inc.counts", { open: count(list.open), grave: count(list.open_grave) }) }),
      ]),
      list.available === false ? null : filters,
    ]),
    body,
    list.available === false ? null : pager("incidents", list, list.total),
  ]);
}

function requestsView(beta, api) {
  const section = (kind, titleKey, list) => {
    const id = `req-${kind}`;
    const body = list.available === false
      ? h("p", { class: "empty", text: t("req.api.off") })
      : list.rows?.length
        ? h("ul", { class: "reqs" }, list.rows.map((row) => requestCard(kind, row)))
        : h("p", { class: "empty", text: t("req.empty") });
    return h("section", { class: "block", "aria-labelledby": id }, [h("h2", { id, text: t(titleKey) }), body]);
  };
  return [section("beta", "req.beta", beta), section("api", "req.api", api), grantForm(api.available !== false)];
}

function grantForm(apiAvailable) {
  const email = h("input", { id: "grant-email", type: "email", autocomplete: "off", spellcheck: "false", required: true });
  const what = h("select", { id: "grant-what", "aria-label": t("grant.title") }, [
    h("option", { value: "beta", text: t("grant.beta") }),
    apiAvailable ? h("option", { value: "api", text: t("grant.api") }) : null,
  ]);
  const err = h("p", { class: "error", role: "alert", hidden: true });
  const act = async (grant) => {
    const addr = email.value.trim().toLowerCase();
    if (!looksLikeEmail(addr)) {
      err.textContent = t("grant.bad");
      err.hidden = false;
      return email.focus();
    }
    err.hidden = true;
    const path = what.value === "api" ? "/api/admin/api-access" : "/api/admin/beta";
    const r = await call(path, { method: "POST", body: { email: addr, grant } });
    if (!r.ok) return failed(r);
    email.value = "";
    toast(t(grant ? "grant.done" : "grant.undone", { what: t(`grant.${what.value}`), email: addr }));
    refreshOverview();
    loadPanel();
  };
  return h("section", { class: "block", "aria-labelledby": "grant-title" }, [
    h("h2", { id: "grant-title", text: t("grant.title") }),
    h("p", { class: "muted", text: t("grant.lead") }),
    h("form", { class: "grant", novalidate: true, onsubmit: (e) => (e.preventDefault(), act(true)) }, [
      h("label", { class: "field grow", for: "grant-email" }, [h("span", { text: t("grant.email") }), email]),
      h("label", { class: "field" }, [h("span", { "aria-hidden": "true", text: " " }), what]),
      h("div", { class: "grant-btns" }, [
        h("button", { class: "btn btn-outline", type: "button", text: t("grant.revoke"), onclick: () => act(false) }),
        h("button", { class: "btn btn-primary", type: "submit", text: t("grant.go") }),
      ]),
    ]),
    err,
  ]);
}

// --- keys

function keysView(list) {
  if (list.available === false) return [h("p", { class: "empty", text: t("keys.off") })];
  const rows = (list.rows || []).map((k) => {
    const st = keyState(k);
    return h("tr", {}, [
      td("col.prefix", h("code", { text: k.prefix + "…" })),
      td("col.label", k.label || "—"),
      td("col.owner", h("span", { class: "email", text: k.email || "—" }), "cell-email"),
      td("col.mode", k.mode),
      td("col.created", shortDate(k.created_at, state.lang)),
      td("col.used", k.last_used_on ? shortDate(k.last_used_on, state.lang) : t("never")),
      td("col.state", h("span", { class: `state state-${st}`, text: t(`keys.${st}`) })),
      td("col.actions", st === "live" ? h("button", {
        class: "btn btn-danger-quiet", type: "button", text: t("keys.revoke"), "aria-label": t("keys.revoke.aria", { prefix: k.prefix }),
        onclick: async () => {
          if (!(await askConfirm({ title: t("keys.revoke.title", { prefix: k.prefix }), body: t("keys.revoke.body"), ok: t("keys.revoke") }))) return;
          const r = await call(`/api/admin/keys/${k.id}/revoke`, { method: "POST", body: {} });
          if (!r.ok) return failed(r);
          toast(t("keys.done", { prefix: k.prefix }));
          refreshOverview();
          loadPanel();
        },
      }) : ""),
    ]);
  });
  return [
    searchBox("keys", "search.keys"),
    rows.length ? table("tab.keys", ["col.prefix", "col.label", "col.owner", "col.mode", "col.created", "col.used", "col.state", "col.actions"], rows) : emptyRow(t("keys.empty")),
    pager("keys", list, list.total),
  ];
}

// --- webinar

function webinarView(list) {
  const rows = (list.rows || []).map((w) =>
    h("tr", {}, [
      td("col.email", h("span", { class: "email", text: w.email }), "cell-email"),
      td("col.name", w.name || "—"),
      td("col.org", w.organisation || "—"),
      td("col.lang", (w.lang || "fr").toUpperCase()),
      td("col.when", shortDate(w.created_at, state.lang)),
    ]),
  );
  return [
    h("div", { class: "row-tools" }, [
      searchBox("webinar", "search.webinar"),
      h("a", { class: "btn btn-outline", href: "/api/admin/webinar.csv", download: "", text: t("web.export") }),
    ]),
    rows.length ? table("tab.webinar", ["col.email", "col.name", "col.org", "col.lang", "col.when"], rows) : emptyRow(t("web.empty")),
    pager("webinar", list, list.total),
  ];
}

// --- services called (GET /api/admin/services: counters per service and per tool, no URL, no person)

/** An element sized through the CSSOM: the console's CSP refuses inline style attributes, not element.style. */
function sized(el, prop, pct) {
  el.style[prop] = `${pct}%`;
  return el;
}

/** A bar for the eye only: the same figure is read in the row's own cells (no double reading). */
function bar(value, max) {
  const pct = max > 0 ? Math.max(2, Math.round((100 * value) / max)) : 0;
  return h("span", { class: "svc-bar", "aria-hidden": "true" }, [sized(h("span", { class: "svc-bar-fill" }), "inlineSize", pct)]);
}

/** The licensed search APIs' month against the operator's cap (BIRD_BRAVE_MONTHLY_CAP…): one line per provider,
 * an alert from 80 %, « SearXNG answers » once the cap is reached. Read in words first, the bar is a hint. */
function budgetsView(budgets, nf, pf) {
  const rows = (budgets || []).filter((b) => b && b.cap);
  if (!rows.length) return null;
  return h("section", { class: "svc-budgets", "aria-labelledby": "svc-budget-h" }, [
    h("h2", { class: "svc-h", id: "svc-budget-h", text: t("svc.budget.h") }),
    ...rows.map((b) => {
      const level = b.exhausted ? "cap" : b.alert ? "alert" : "ok";
      const pct = Math.min(100, Math.round(100 * (b.share || 0)));
      return h("div", { class: `svc-budget svc-budget-${level}`, role: level === "ok" ? null : "status" }, [
        h("p", { class: "svc-budget-line" }, [
          h("strong", { text: serviceLabel(state.lang, b.provider) }),
          h("span", { text: t("svc.budget.used", { used: nf.format(b.used || 0), cap: nf.format(b.cap), share: pf.format(b.share || 0), month: b.month }) }),
        ]),
        h("span", { class: "svc-bar svc-budget-bar", "aria-hidden": "true" }, [sized(h("span", { class: "svc-bar-fill" }), "inlineSize", Math.max(2, pct))]),
        level === "ok" ? null : h("p", { class: "svc-budget-note", text: t(`svc.budget.${level}`) }),
        b.shared ? null : h("p", { class: "muted svc-budget-note", text: t("svc.budget.local") }),
      ]);
    }),
  ]);
}

function servicesView(data) {
  const nf = new Intl.NumberFormat(state.lang === "en" ? "en-GB" : "fr-FR");
  const pf = new Intl.NumberFormat(state.lang === "en" ? "en-GB" : "fr-FR", { style: "percent", maximumFractionDigits: 1 });
  const period = h("div", { class: "svc-period", role: "group", "aria-label": t("svc.period") },
    [7, 30].map((d) => h("button", {
      type: "button",
      id: `svc-d${d}`,
      class: `btn ${state.serviceDays === d ? "btn-primary" : "btn-outline"}`,
      "aria-pressed": state.serviceDays === d ? "true" : "false",
      text: t(d === 7 ? "svc.d7" : "svc.d30"),
      onclick: () => {
        state.serviceDays = d;
        loadPanel({ keepFocus: `svc-d${d}` }); // the keyboard stays on the period chosen, not back at the page top
      },
    })));
  const head = h("div", { class: "row-tools svc-head" }, [h("p", { class: "muted svc-intro", text: t("svc.intro") }), period]);
  const budgets = budgetsView(data.budgets, nf, pf);
  if (!data.available) return [head, budgets, h("p", { class: "note", text: t("svc.off") })];
  const services = data.services || [];
  if (!services.length) return [head, budgets, emptyRow(t("svc.empty"))];
  const max = Math.max(...services.map((s) => s.calls || 0));
  const rows = services.map((s) => h("tr", {}, [
    td("col.service", h("span", { class: "svc-name" }, [h("strong", { text: serviceLabel(state.lang, s.name) }), bar(s.calls, max)])),
    td("col.calls", nf.format(s.calls || 0), "num"),
    td("col.share", pf.format(s.share || 0), "num"),
    td("col.errors", s.errors ? `${nf.format(s.errors)} (${pf.format(s.error_rate || 0)})` : "0", s.error_rate >= 0.2 ? "num svc-warn" : "num"),
    td("col.p50", fmtMs(s.p50_ms, state.lang), "num"),
    td("col.p95", fmtMs(s.p95_ms, state.lang), "num"),
    td("col.cost", h("span", { class: `svc-cost svc-cost-${s.cost}`, text: t(`svc.cost.${s.cost}`) })),
  ]));
  const toolMax = Math.max(1, ...(data.tools || []).map((x) => x.calls || 0));
  const tools = (data.tools || []).map((x) => h("tr", {}, [
    td("col.tool", h("span", { class: "svc-name" }, [h("code", { text: x.name }), bar(x.calls, toolMax)])),
    td("col.calls", nf.format(x.calls || 0), "num"),
    td("col.errors", x.errors ? `${nf.format(x.errors)} (${pf.format(x.error_rate || 0)})` : "0", x.error_rate >= 0.2 ? "num svc-warn" : "num"),
  ]));
  const days = data.daily || [];
  const dayMax = Math.max(1, ...days.map((d) => d.calls || 0));
  const daily = days.length > 1
    ? h("figure", { class: "svc-daily" }, [
        h("figcaption", { class: "muted", text: t("svc.daily") }),
        h("ol", { class: "svc-days" }, days.map((d) => h("li", { title: `${shortDate(d.day, state.lang)} : ${nf.format(d.calls)}` }, [
          sized(h("span", { class: "svc-day-bar" }), "blockSize", Math.max(4, Math.round((100 * d.calls) / dayMax))),
          h("span", { class: "sr-only", text: `${shortDate(d.day, state.lang)} : ${nf.format(d.calls)}` }),
        ]))),
      ])
    : null;
  return [
    head,
    budgets,
    h("p", { class: "svc-total", text: t("svc.total", { n: nf.format(data.total || 0), days: data.days }) }),
    daily,
    h("h2", { class: "svc-h", text: t("svc.services") }),
    table("svc.services", ["col.service", "col.calls", "col.share", "col.errors", "col.p50", "col.p95", "col.cost"], rows),
    tools.length ? h("h2", { class: "svc-h", text: t("svc.tools") }) : null,
    tools.length ? table("svc.tools", ["col.tool", "col.calls", "col.errors"], tools) : null,
  ];
}

// --- caches (GET /api/admin/caches: lives, freshness rules, counts; POST /api/admin/caches/purge)

function askPurge(kind, label) {
  const dlg = document.getElementById("dlg-purge");
  const name = kind === "all" ? t("cache.all") : label;
  document.getElementById("dlg-purge-title").textContent = t(kind === "all" ? "cache.ask.all" : "cache.ask", { name });
  document.getElementById("dlg-purge-body").textContent = t(state.sharedStore ? "cache.ask.body" : "cache.ask.body.local");
  for (const el of dlg.querySelectorAll("[data-i18n]")) el.textContent = t(el.dataset.i18n);
  document.getElementById("dlg-purge-error").hidden = true;
  dlg.dataset.kind = kind;
  dlg.dataset.label = label || "";
  dlg.dataset.back = kind === "all" ? "cache-all" : `cache-purge-${kind}`;
  dlg.showModal();
  document.getElementById("dlg-purge-cancel").focus(); // the safe choice first
}

function wirePurgeDialog() {
  const dlg = document.getElementById("dlg-purge");
  const go = document.getElementById("dlg-purge-go");
  const err = document.getElementById("dlg-purge-error");
  document.getElementById("dlg-purge-cancel").addEventListener("click", () => dlg.close());
  document.getElementById("form-purge").addEventListener("submit", async (e) => {
    e.preventDefault();
    const kind = dlg.dataset.kind;
    go.disabled = true;
    const r = await call("/api/admin/caches/purge", { method: "POST", body: { kind, confirm: kind } });
    go.disabled = false;
    if (!r.ok) {
      if (r.status === 401) {
        dlg.close();
        return failed(r);
      }
      err.textContent = t(errorKey(r.status, r.code));
      err.hidden = false;
      return;
    }
    dlg.close();
    state.purged = r.data; // said once, in the panel's status line (in the page's language, even after a switch)
    loadPanel({ keepFocus: dlg.dataset.back });
  });
}

function cachesView(data) {
  state.sharedStore = !!data.shared_store;
  const nf = new Intl.NumberFormat(state.lang === "en" ? "en-GB" : "fr-FR");
  const head = h("div", { class: "row-tools svc-head" }, [
    h("p", { class: "muted svc-intro", text: t("cache.intro", { s: data.check_s || 30 }) }),
    h("button", { id: "cache-all", class: "btn btn-danger", type: "button", text: t("cache.purge.all"), onclick: () => askPurge("all", "") }),
  ]);
  const notes = [];
  if (!data.shared_store) notes.push(h("p", { class: "note", text: t("cache.noshared") }));
  if (state.purged) {
    const label = (data.kinds || []).find((k) => k.kind === state.purged.kind)?.label || "";
    notes.push(h("p", { class: "cache-done", role: "status", text: purgeMessage(state.lang, state.purged, label) }));
  }
  const rows = (data.kinds || []).map((k) => h("tr", {}, [
    td("col.cache", h("span", { class: "cache-name" }, [
      h("strong", { text: k.label }),
      h("span", { class: "muted cache-src", text: k.sources }),
      k.terms ? h("span", { class: "cache-terms", text: k.terms }) : null,
    ]), "cell-email"),
    td("col.life", h("span", { class: "cache-life" }, [
      h("span", { text: k.life }),
      k.override ? h("span", { class: "badge badge-soft", title: k.env, text: t("cache.override") }) : null,
    ])),
    td("col.fresh", freshLabel(state.lang, k)),
    td("col.here", nf.format(k.local || 0), "num"),
    td("col.shared", k.shared === null || k.shared === undefined ? "—" : nf.format(k.shared), "num"),
    td("col.actions", k.purge
      ? h("button", { id: `cache-purge-${k.kind}`, class: "btn btn-danger-quiet", type: "button", text: t("cache.purge"),
          "aria-label": t("cache.purge.one", { name: k.label }), onclick: () => askPurge(k.kind, k.label) })
      : h("span", { class: "muted", text: t("cache.nopurge") })),
  ]));
  return [
    head,
    ...notes,
    table("tab.caches", ["col.cache", "col.life", "col.fresh", "col.here", "col.shared", "col.actions"], rows),
    h("p", { class: "muted cache-foot", text: t("cache.foot") }),
  ];
}

// --- the hosted models (GET /api/admin/models; POST /api/admin/models {enabled: [...]})

function modelName(row) {
  if (row.id === endpoint35) return "Bird35B · Inference Endpoint";
  if (row.id === providers35) return "Bird35B · Hugging Face Inference Providers";
  return row.label;
}

let changingModel = false;
async function saveModels(rows, enabled, { prompt, primary, focus, done }) {
  if (changingModel) return;
  changingModel = true;
  try {
    if (prompt && !await askConfirm({
      title: t(prompt + ".title"), body: t(prompt === "models.ask" ? "models.ask.body" : "models.disclosure"),
      ok: t(prompt + ".go"), primary,
    })) return;
    const body = { enabled, previous: rows.filter(m => m.enabled).map(m => m.id) };
    const r = await call("/api/admin/models", { method:"POST", body });
    if (r.status === 409) toast(t("models.conflict"), "error");
    else if (r.code === "missing_provider_rate") {
      const key = enabled.includes(providers35) ? "bird-factory" : "bird35";
      toast(t("models.route.noRate"), "error", { label:t("models.route.reviewRate"), run:() => {
        if (state.tab === "models") document.getElementById("edit-" + key)?.click();
      } });
      return;
    }
    else if (!r.ok) return failed(r);
    else if (r.data?.ok && Array.isArray(r.data.models) && rows.every(row =>
      r.data.models.find(m => m.id === row.id)?.enabled === enabled.includes(row.id))) {
      toast(done);
    } else toast(t("models.unconfirmed"), "error");
    if (state.tab === "models") await loadPanel({ keepFocus: focus });
  } finally {
    changingModel = false;
  }
}

function setModel(data, row, on) {
  const rows = data.models || [];
  return saveModels(rows, modelsAfter(rows, row.id, on), {
    prompt: modelPrompt(rows, row, on), primary: on, focus: `model-switch-${row.id}`,
    done: t(on ? "models.done.on" : "models.done.off", { name: modelName(row) }),
  });
}

const modelText = (fr, en) => state.lang === "en" ? en : fr;

function modelJump(label, id) {
  return h("button", { type:"button", class:"btn btn-quiet", "aria-controls":id, text:label, onclick:() => {
    const target = document.getElementById(id);
    if (!target) return;
    if (target.tagName === "DETAILS") target.open = true;
    const focus = target.querySelector("summary, select:not(:disabled), button:not(:disabled)") || target;
    focus.focus({ preventScroll:true });
    target.scrollIntoView({ block:"start" });
  } });
}

// Reuse the catalogue's versioned energy component. Each model keeps its own unsaved inputs,
// and no energy request is made just to open the models tab.
function modelEnergy(catalogue, rows) {
  const editors = new Map();
  const section = h("section", { class:"model-box model-energy", id:"model-energy", hidden:true,
    "aria-labelledby":"model-energy-title" });
  const select = h("select", { id:"energy-model" });
  const slot = h("div", { class:"model-energy-form" });
  const rates = h("button", { type:"button", class:"btn btn-outline",
    text:modelText("Tarifs du modèle", "Model rates"), "aria-haspopup":"dialog",
    onclick:() => selectTab("subscriptions", true, "rate:" + select.value) });
  const show = () => {
    const id = select.value;
    if (!id) return;
    const open = slot.firstElementChild?.open;
    if (!editors.has(id)) editors.set(id, catalogue.energyEditor(id, "calibration-" + id + "-"));
    const editor = editors.get(id);
    slot.replaceChildren(editor);
    if (open) editor.open = true;
  };
  select.onchange = show;
  section.append(h("div", { class:"model-energy-top" }, [
    h("h2", { id:"model-energy-title", text:modelText("Estimation énergétique", "Energy estimates") }),
    h("label", { for:"energy-model", text:modelText("Modèle et fournisseur", "Model and provider") }),
    select, rates,
  ]), slot);
  function populate(book) {
    if (!catalogue?.energyEditor || !book?.models?.length) return;
    const preferred = select.value || (rows.some(m => m.id === providers35 && m.enabled) ? "bird-factory" : "bird35");
    select.replaceChildren(...book.models.map(m => h("option", { value:m.id,
      text:m.id === "bird35" ? "Bird35B · Inference Endpoint" : m.id === "bird-factory" ? "Bird35B · Hugging Face" :
        [m.label || m.id, m.provider === "hf" ? "Hugging Face" : m.provider === "ovh" ? "OVHcloud" : ""].filter(Boolean).join(" · ") })));
    if (book.models.some(m => m.id === preferred)) select.value = preferred;
    show();
    section.hidden = false;
  }
  return { section, populate };
}

function providerChoice(data, prices, systems) {
  const rows = data.models || [];
  const endpoint = rows.find(m => m.id === endpoint35);
  const external = rows.find(m => m.id === providers35);
  if (!endpoint && !external) return null;
  const active = rows.filter(m => birdRoute(m.id) && m.enabled);
  const mixed = active.length === 2;
  const current = mixed || !active.length ? "" : active[0] === endpoint ? "endpoint" : "hf";
  const select = h("select", { id:"model-provider", "aria-label":t("models.route.label"), "aria-describedby":"provider-help" }, [
    mixed && h("option", { value:"", text:t("models.route.choose"), disabled:true, hidden:true }),
    h("option", { value:"endpoint", text:"Inference Endpoint", disabled:!endpoint?.configured }),
    h("option", { value:"hf", text:"Hugging Face", disabled:!external?.configured }),
  ]);
  const apply = h("button", { id:"model-apply", type:"button", class:"btn btn-primary",
    text:t(active.length ? "models.route.apply" : "models.route.activate") });
  const pause = h("button", { id:"model-pause", type:"button", class:"btn btn-outline",
    text:t("models.route.pause"), hidden:!active.length });
  const reset = () => {
    // A previous double selection needs explicit resolution, never silently keep or charge either provider.
    select.value = mixed ? "" : current || (endpoint?.configured ? "endpoint" : "hf");
    select.disabled = !endpoint?.configured && !external?.configured;
    pause.disabled = false;
    select.onchange();
  };
  const preview = h("div", { class:"model-preview", "aria-live":"polite" });
  select.onchange = () => {
    const target = select.value === "hf" ? external : select.value === "endpoint" ? endpoint : null;
    apply.disabled = !target?.configured || select.value === current;
    preview.replaceChildren();
    if (!target) return;
    const configured = systems?.models?.find(m => m.id === target.id);
    const tokens = configured?.state?.context_tokens;
    const system = configured?.systems?.find(s => s.id === configured.state?.system);
    const selected = select.value === current;
    const label = !target.configured || (selected && target.reason === "down") ? t(modelStateKey(target)) :
      selected ? modelText("Fournisseur actif", "Active provider") : modelText("Sélection à appliquer", "Pending selection");
    preview.append(h("span", { class:"model-preview-state", text:label + " · " + select.selectedOptions[0].textContent }));
    if (Number.isSafeInteger(tokens) && tokens > 0) preview.append(h("span", {
      text:tokens.toLocaleString(modelText("fr-FR","en-GB")) + modelText(" jetons de contexte", " context tokens") }));
    if (system) preview.append(h("span", { text:pick(system.label, state.lang) }));
    if (configured) preview.append(modelJump(modelText("Capacités", "Capabilities"), "cap-" + target.id));
    if (["missing", "disabled"].includes(data.provider_pricing?.[target.id])) {
      preview.append(h("span", { class:"model-rate-warning", text:t("models.route.noRate") }));
    }
  };
  async function change(on) {
    if (changingModel || (on && apply.disabled)) return;
    const target = on ? (select.value === "hf" ? external : endpoint) : active.find(m => m.configured) || active[0];
    if (!target || (on && !target.configured)) return;
    select.disabled = pause.disabled = apply.disabled = true;
    try {
      await saveModels(rows, modelsAfter(rows, target.id, on), {
        prompt:modelPrompt(rows, target, on), primary:on, focus:select.id,
        done:on ? t("models.route.saved") : t("models.done.off", { name:"Bird35B" }),
      });
    } finally {
      if (select.isConnected) { reset(); select.focus(); }
    }
  }
  apply.onclick = () => change(true);
  pause.onclick = () => change(false);
  reset();
  const others = rows.filter(m => m.enabled && m.configured && !birdRoute(m.id)).map(m => m.label);
  return h("section", { class:"model-provider", "aria-labelledby":"provider-title" }, [
    h("div", { class:"model-top" }, [
      h("h2", { id:"provider-title", text:"Bird35B" }),
      h("span", { class:"badge badge-soft", text:t(mixed ? "models.route.mixed" :
        active.length ? modelStateKey(active[0]) : "models.state.off") }),
    ]),
    h("div", { class:"model-route-actions" }, [
      h("div", { class:"model-route-picker" }, [h("label", { for:select.id, text:modelText("Fournisseur", "Provider") }), select]),
      apply, pause,
    ]),
    preview,
    h("p", { class:"muted model-line", id:"provider-help", text:t(mixed ? "models.route.resolve" : "models.route.help") +
      (others.length ? " " + t("models.route.others", { names:others.join(", ") }) : "") }),
    prices,
  ]);
}

// --- the agent system of each model (POST /api/admin/agent-systems {model, system | null})

async function setAgentSystem(row, system) {
  const block = document.getElementById("model-systems");
  if (!block || block.hasAttribute("aria-busy")) return;
  block.setAttribute("aria-busy", "true");
  for (const field of block.querySelectorAll("input,button")) field.disabled = true;
  const r = await call("/api/admin/agent-systems", { method:"POST", body:{ model:row.id, system } });
  if (!block.isConnected) return;
  const saved = r.data?.models?.find(m => m.id === row.id);
  if (!r.ok) {
    if (r.code === "incompatible") toast(t("agents.err.incompatible"), "error");
    else failed(r);
  } else if (!r.data?.ok || !saved || saved.chosen !== system || r.data.reachable === false) {
    toast(t("models.unconfirmed"), "error");
  } else {
    const name = pick((row.systems || []).find(x => x.id === system)?.label, state.lang);
    toast(system ? t("agents.done", { name:modelName(row), system:name }) : t("agents.done.reset", { name:modelName(row) }));
  }
  if (state.tab === "models" && block.isConnected) loadPanel({ keepFocus:"agent-settings-" + row.id });
}

function agentCard(row, reachable, keepFocus) {
  const group = `agent-${row.id}`;
  const current = row.state?.system;
  const options = (row.systems || []).map((sys) => {
    const id = `${group}-${sys.id}`;
    const about = `${id}-about`;
    const input = h("input", {
      id,
      type: "radio",
      name: group,
      value: sys.id,
      checked: sys.id === current,
      disabled: !reachable || !sys.allowed,
      "aria-describedby": about,
      onchange: () => setAgentSystem(row, sys.id),
    });
    input.checked = sys.id === current;
    return h("label", { class: `agent-opt${sys.id === current ? " is-on" : ""}${sys.allowed ? "" : " is-no"}`, for: id }, [
      input,
      h("span", { class: "agent-opt-body" }, [
        h("span", { class: "agent-opt-top" }, [
          h("strong", { text: pick(sys.label, state.lang) }),
          sys.default ? h("span", { class: "badge badge-soft", text: t("agents.default") }) : null,
        ]),
        h("span", { id: about, class: "agent-opt-about" }, [
          h("span", { class: "muted", text: pick(sys.description, state.lang) }),
          sys.allowed
            ? h("span", { class: "agent-needs", text: t("agents.needs", { what: pick(sys.needs, state.lang) }) })
            : h("span", { class: "agent-why", text: t("agents.no", { why: pick(sys.reason_text, state.lang) }) }),
        ]),
      ]),
    ]);
  });
  const src = agentSourceLine(row);
  const forced = row.state?.forced || [];
  const skipped = (row.state?.skipped || []).filter((x) => x.source === "env");
  const selected = (row.systems || []).find(sys => sys.id === current);
  const title = pick(selected?.label, state.lang);
  const id = "agent-settings-" + row.id;
  return h("li", { class:"agent-card", id:"cap-" + row.id, tabindex:"-1" }, [
    h("div", { class: "model-top" }, [
      h("strong", { class: "model-name", text: modelName(row) }),
      row.configured ? null : h("span", { class: "badge agent-badge-off", text: t("agents.notconf") }),
    ]),
    options.length > 0 && h("details", { class:"agent-settings", open:keepFocus === id }, [
      h("summary", { id, text:[modelText("Mode de travail", "Working mode"), title].filter(Boolean).join(" · ") }),
      h("fieldset", { class:"agent-opts" }, [h("legend", { class:"sr-only", text:t("agents.legend", { name:modelName(row) }) }), ...options]),
      h("p", { class:"agent-src" }, [
        h("span", { class:"muted", text:t(src.key, src.vars) }),
        row.chosen && h("button", { id:`agent-reset-${row.id}`, class:"btn btn-quiet btn-small", type:"button",
          disabled:!reachable, text:t("agents.reset"), onclick:() => setAgentSystem(row, null) }),
      ]),
    ]),
    skipped.length ? h("p", { class: "note", text: t("agents.env.skipped", { name: row.env?.name || "" }) }) : null,
    h("div", { class: "agent-state" }, [
      h("span", { class: "agent-state-title", text: t("agents.state") }),
      h("ul", { class: "agent-chips", "aria-label": t("agents.state.aria", { name: modelName(row) }) },
        agentStateItems(row, state.lang).filter(it => it.key !== "agents.ctx.profile" || it.vars.n).map((it) => h("li", { class: `agent-chip${it.info ? " is-info" : it.off ? " is-off" : ""}`, text: t(it.key, it.vars) }))),
    ]),
    forced.length ? h("p", { class: "note", text: t("agents.forced", { names: forced.join(", ") }) }) : null,
  ]);
}

function agentSystemsSection(data, keepFocus) {
  const rows = data.models || [];
  if (!rows.length) return null;
  return h("section", { id:"model-systems", class:"block agent-block", "aria-labelledby":"agents-title", tabindex:"-1" }, [
    h("h2", { id: "agents-title", text: t("agents.title") }),
    h("p", { class: "muted svc-intro", text: t("agents.intro", { s: data.check_s || 30 }) }),
    data.shared ? null : h("p", { class: "note", text: t("agents.noshared") }),
    data.shared && data.reachable === false ? h("p", { class: "note", role: "status", text: t("agents.unreachable") }) : null,
    h("ul", { class:"model-list" }, rows.map(row => agentCard(row, data.reachable !== false, keepFocus))),
    h("p", { class: "muted cache-foot", text: t("agents.foot") }),
  ]);
}

function imageProfiles(result, catalogue) {
  const data = result.ok && result.data;
  const rows = Array.isArray(data?.endpoints) ? data.endpoints : [];
  const active = rows.find(row => row.id === data.active);
  const known = data && Array.isArray(data.endpoints) && data.reachable !== false;
  const ep = known && (active || rows.find(row => row.default) || rows[0]);
  const kind = data?.kinds?.find(k => k.id === ep?.kind);
  const supplier = ep && [kind?.[state.lang] || ep.kind, ep.provider].filter(Boolean).join(" · ");
  return h("section", { class:"model-box model-images", "aria-labelledby":"image-model-heading" }, [
    h("div", { class:"model-top" }, [
      h("h2", { id:"image-model-heading", text:"birdimage" }),
      h("span", { class:"badge badge-soft", text:t(!known ? "models.imageUnavailable" :
        active ? "models.state.on" : "models.imageOff") }),
    ]),
    ep && h("p", { class:"model-line", text:supplier }),
    h("p", { class:"muted model-line", text:t("models.imageAccess") }),
    ep && catalogue?.imagePrices(ep),
    h("a", { id:"manage-image-models", class:"btn btn-outline", href:"/admin/images", text:t("models.imageRates") }),
  ]);
}

function modelsView(data) {
  const rows = data.models || [];
  const notes = [];
  if (data.all_off) notes.push(h("p", { class: "note", role: "status", text: t("models.alloff") }));
  if (!data.shared) notes.push(h("p", { class: "note", text: t("models.noshared") }));
  const mixed = rows.filter(m => birdRoute(m.id) && m.enabled).length > 1;
  const cards = rows.filter(m => !birdRoute(m.id)).map((m, i) => {
    const desc = `model-desc-${m.id}`;
    const sw = h("button", {
      id: `model-switch-${m.id}`,
      class: "switch",
      type: "button",
      role: "switch",
      "aria-checked": m.enabled ? "true" : "false",
      "aria-label": t("models.switch", { name: modelName(m) }),
      "aria-describedby": desc,
      disabled: mixed || (!m.configured && !m.enabled),
      onclick: () => setModel(data, m, !m.enabled),
    }, h("span", { class: "switch-knob", "aria-hidden": "true" }));
    return h("li", { class: `model-card${m.enabled ? "" : " is-off"}` }, [
      h("div", { class: "model-main" }, [
        h("div", { class: "model-top" }, [
          h("strong", { class: "model-name", text: modelName(m) }),
          h("span", { class: "badge badge-soft", text: t("models.priority", { n: (m.priority ?? i) + 1 }) }),
        ]),
        h("p", { class: "muted model-line", text: m.description?.[state.lang] || m.description?.fr || "" }),
        h("p", { id: desc, class: `model-state is-${modelStateKey(m).split(".").pop()}` }, [
          h("span", { class: "model-dot", "aria-hidden": "true" }),
          h("span", { text: t(modelStateKey(m)) }),
        ]),
      ]),
      sw,
    ]);
  });
  return [
    ...notes,
    cards.length > 0 && h("section", { id:"other-models", class:"model-others", "aria-labelledby":"other-heading" }, [
      h("h2", { id:"other-heading", text:modelText("Autres modèles hébergés", "Other hosted models") }),
      h("p", { class:"muted model-line", text:t("models.intro", { s:data.check_s || 30 }) }),
      h("ul", { class:"model-list" }, cards),
    ]),
    !data.shared && h("p", { class:"muted cache-foot", text:t("models.foot") }),
  ];
}

// --- « Réglages sécurisés »: paste a value, the server seals it; the page never receives one back

function vaultField(row) {
  const id = vaultId(row.name);
  const label = pick(row.label, state.lang);
  const choices = row.name === "BIRD_GOOGLE_BRIEF" ? ["off", "calendar", "gmail", "both"] : null;
  const choice = choices?.includes(row.hint) ? row.hint : "off";
  const st = vaultStatus(state.lang, choices ? { ...row, hint: t(`vault.google.${choice}`) } : row);
  const err = h("p", { class: "error", role: "alert", id: `vault-err-${id}`, hidden: true });
  const attrs = {
    id: `vault-in-${id}`,
    "aria-describedby": `vault-help-${id} vault-st-${id} vault-err-${id}`,
  };
  const input = choices ? h("select", attrs, choices.map(value =>
    h("option", { value, selected: choice === value, text: t(`vault.google.${value}`) }))) : h("input", {
    ...attrs,
    type: row.secret ? "password" : "text",
    autocomplete: row.secret ? "new-password" : "off", // « off » is ignored on a password field: never offered to a manager
    autocorrect: "off",
    autocapitalize: "off",
    spellcheck: "false",
    "data-lpignore": "true",
    "data-1p-ignore": "true",
    maxlength: String(row.max || 4096),
    placeholder: row.secret ? t("vault.paste") : row.placeholder || t("vault.paste"),
  });
  const reveal = row.secret
    ? h("button", {
        class: "btn btn-quiet btn-small vault-reveal",
        type: "button",
        "aria-pressed": "false",
        "aria-controls": input.id,
        "aria-label": t("vault.show.one", { name: label }),
        text: t("vault.show"),
        onclick: (e) => {
          const on = input.type === "password";
          input.type = on ? "text" : "password";
          e.currentTarget.setAttribute("aria-pressed", on ? "true" : "false");
          e.currentTarget.textContent = t(on ? "vault.hide" : "vault.show");
          input.focus();
        },
      })
    : null;
  const save = h("button", { class: "btn btn-primary", type: "submit", text: t(row.stored && !choices ? "vault.replace" : "vault.save") });
  const del = row.stored
    ? h("button", {
        id: `vault-del-${id}`,
        class: "btn btn-danger-quiet",
        type: "button",
        text: t("vault.delete"),
        "aria-label": t("vault.delete.one", { name: label }),
        onclick: () => vaultDelete(row, label),
      })
    : null;
  const shown = () => {
    // the value leaves the page whatever the answer: never kept in the field, and the field masked again
    input.value = "";
    if (row.secret && input.type !== "password") {
      input.type = "password";
      reveal.setAttribute("aria-pressed", "false");
      reveal.textContent = t("vault.show");
    }
  };
  const form = h("form", {
    class: "vault-form",
    novalidate: true,
    onsubmit: async (e) => {
      e.preventDefault();
      const bad = vaultCheck(row, input.value);
      if (bad) {
        err.textContent = t(bad, { n: row.max });
        err.hidden = false;
        input.setAttribute("aria-invalid", "true");
        input.focus();
        return;
      }
      save.disabled = true;
      const value = input.value;
      if (choices) input.disabled = true;
      else shown(); // never keep credentials in a field while waiting for the server
      const r = await withStepUp(
        () => call(`/api/admin/vault/${encodeURIComponent(row.name)}`, { method: "POST", body: { value } }),
        askCode,
        (code) => call("/api/admin/session", { method: "POST", body: { code } }),
      );
      save.disabled = false;
      if (choices) input.disabled = false;
      if (!r.ok) {
        if (r.status === 401 && r.code === "admin_signed_out") return failed(r);
        err.textContent = t(errorKey(r.status, r.code));
        err.hidden = false;
        input.setAttribute("aria-invalid", "true");
        input.focus();
        return;
      }
      toast(t(row.stored ? "vault.replaced" : "vault.saved", { name: label }));
      delete state.vaultTest[row.group];
      loadPanel({ keepFocus: `vault-st-${id}` });
    },
  }, [
    h("div", { class: "vault-input" }, [input, reveal]),
    h("div", { class: "vault-btns" }, [save, del]),
  ]);
  input.addEventListener("input", () => {
    err.hidden = true;
    input.removeAttribute("aria-invalid");
  });
  return h("div", { class: "vault-item" }, [
    h("div", { class: "vault-head" }, [
      h("label", { for: input.id, class: "vault-label" }, [
        h("strong", { text: label }),
        h("code", { class: "vault-name", text: row.name }),
        row.secret ? h("span", { class: "state vault-kind", text: t("vault.secret") }) : null,
      ]),
      h("p", { id: `vault-st-${id}`, class: `vault-st vault-st-${st.tone}`, tabindex: "-1", text: t(st.key, st.vars) }),
    ]),
    h("p", { id: `vault-help-${id}`, class: "muted vault-help" }, [
      h("span", { text: `${pick(row.help, state.lang)} ${pick(row.where, state.lang)} ` }),
      row.url ? h("a", { href: row.url, target: "_blank", rel: "noopener noreferrer", text: t("vault.open") }) : null,
    ]),
    row.source === "env" ? h("p", { class: "vault-env", text: t("vault.env.note") }) : null,
    form,
    err,
  ]);
}

async function vaultDelete(row, label) {
  const ok = await askConfirm({
    title: t("vault.del.ask", { name: label }),
    body: t(row.source === "env" ? "vault.del.body.env" : "vault.del.body"),
    ok: t("vault.delete"),
  });
  if (!ok) return;
  const r = await withStepUp(
    () => call(`/api/admin/vault/${encodeURIComponent(row.name)}/delete`, { method: "POST", body: {} }),
    askCode,
    (code) => call("/api/admin/session", { method: "POST", body: { code } }),
  );
  if (!r.ok) return failed(r);
  toast(t("vault.deleted", { name: label }));
  delete state.vaultTest[row.group];
  loadPanel({ keepFocus: `vault-st-${vaultId(row.name)}` });
}

function vaultTestView(group, res) {
  if (!res) return null;
  const prefix = group === "google" ? "vault.google" : "vault";
  const items = (res.checks || []).map((c) => {
    const tone = vaultCheckTone(c);
    return h("li", { class: `vault-check vault-check-${tone}` }, [
      h("span", { class: "vault-mark", "aria-hidden": "true", text: c.ok ? "✓" : tone === "warn" ? "!" : "✕" }),
      h("span", { text: t("vault.check.line", { what: t(`vault.check.${c.id}`), answer: t(c.ok ? "vault.check.yes" : "vault.check.no") }) }),
    ]);
  });
  const copy = h("button", {
    class: "btn btn-outline btn-small",
    type: "button",
    text: t("vault.copy"),
    onclick: async () => {
      try {
        await navigator.clipboard.writeText(res.callback);
        toast(t("vault.copied"));
      } catch {
        toast(t("err.generic"), "error");
      }
    },
  });
  return h("div", { class: `vault-result ${res.ok ? "is-ok" : "is-ko"}`, role: "status", id: `vault-res-${group}`, tabindex: "-1" }, [
    h("p", { class: "vault-result-title", text: t(`${prefix}.test.${res.ok ? "ok" : "ko"}`) }),
    h("ul", { class: "vault-checks" }, items),
    res.callback
      ? h("div", { class: "vault-callback" }, [h("span", { class: "muted", text: t(`${prefix}.callback`) }), h("code", { text: res.callback }), copy])
      : null,
    h("p", { class: "muted vault-small", text: t(`${prefix}.test.foot`) }),
  ]);
}

function vaultView(data) {
  const intro = h("div", { class: "vault-intro" }, [
    h("p", { text: t("vault.intro") }),
    h("p", { class: "muted", text: t("vault.order", { s: data.ttl_s || 60 }) }),
  ]);
  const notes = [];
  if (!data.available) notes.push(h("p", { class: "note", role: "status", text: t(`vault.off.${data.reason || "no_database"}`) }));
  if (data.stale) notes.push(h("p", { class: "note", role: "status", text: t("vault.stale") }));
  const groups = (data.groups || []).map((g) => {
    const rows = (data.settings || []).filter((r) => r.group === g.id);
    const test = g.test
      ? h("button", {
          id: `vault-test-${g.id}`,
          class: "btn btn-outline",
          type: "button",
          text: t("vault.test"),
          onclick: async (e) => {
            const btn = e.currentTarget;
            btn.disabled = true;
            const r = await call(`/api/admin/vault/test/${encodeURIComponent(g.id)}`, { method: "POST", body: {} });
            btn.disabled = false;
            if (!r.ok) return failed(r);
            state.vaultTest[g.id] = r.data;
            loadPanel({ keepFocus: `vault-res-${g.id}` });
          },
        })
      : null;
    return h("section", { class: "card vault-group", "aria-labelledby": `vault-g-${g.id}` }, [
      h("div", { class: "vault-group-head" }, [h("h2", { id: `vault-g-${g.id}`, text: pick(g.label, state.lang) }), test]),
      vaultTestView(g.id, state.vaultTest[g.id]),
      ...rows.map(vaultField),
    ]);
  });
  return [intro, ...notes, ...groups, h("p", { class: "muted vault-small", text: t("vault.foot") })];
}

// --- Bird Ads: campaigns, validation, credits (docs/ADS.md)

function adForm(row, limits) {
  const id = (name) => `ad-${name}`;
  const input = (name, value, attrs = {}) => h("input", { id: id(name), type: "text", value: value || "", autocomplete: "off", required: true, ...attrs });
  const advertiser = input("advertiser", row?.advertiser, { maxlength: limits.advertiser });
  const title = input("title", row?.title, { maxlength: limits.title });
  const text = input("text", row?.text, { maxlength: limits.text });
  const url = input("url", row?.url, { type: "url", placeholder: "https://", spellcheck: "false", maxlength: 300 });
  const keywords = input("keywords", (row?.keywords || []).join(", "), { spellcheck: "false", "aria-describedby": "ad-keywords-hint" });
  const lang = h("select", { id: id("lang") }, ["both", "fr", "en"].map((v) => h("option", { value: v, selected: (row?.lang || "both") === v, text: t(`ads.lang.${v}`) })));
  const err = h("p", { class: "error", role: "alert", hidden: true });
  const field = (name, label, control, hint) => h("label", { class: "field", for: id(name) }, [
    h("span", { text: label }), control, hint ? h("span", { class: "ads-hint", id: `${id(name)}-hint`, text: hint }) : null]);
  const save = h("button", { class: "btn btn-primary", type: "submit", text: t(row ? "ads.save" : "ads.create") });
  return h("form", {
    class: "ads-form",
    novalidate: true,
    "aria-labelledby": "ads-form-title",
    onsubmit: async (e) => {
      e.preventDefault();
      const body = { advertiser: advertiser.value, title: title.value, text: text.value, url: url.value.trim(), keywords: parseKeywords(keywords.value), lang: lang.value };
      save.disabled = true;
      const r = await call(row ? `/api/admin/ads/${row.id}` : "/api/admin/ads", { method: "POST", body });
      save.disabled = false;
      if (!r.ok) {
        if (r.status === 401) return failed(r);
        err.textContent = t(adErrorKey(r.status, r.code));
        err.hidden = false;
        return;
      }
      state.adEdit = null;
      toast(t(row ? "ads.saved" : "ads.created", { title: body.title.trim() }));
      loadPanel();
    },
  }, [
    h("h2", { id: "ads-form-title", text: t(row ? "ads.edit.title" : "ads.new.title") }),
    h("div", { class: "ads-form-grid" }, [
      field("advertiser", t("ads.f.advertiser"), advertiser, t("ads.f.max", { n: limits.advertiser })),
      field("url", t("ads.f.url"), url, t("ads.f.url.hint")),
      field("title", t("ads.f.title"), title, t("ads.f.max", { n: limits.title })),
      field("lang", t("ads.f.lang"), lang),
      h("div", { class: "ads-wide" }, field("text", t("ads.f.text"), text, t("ads.f.max", { n: limits.text }))),
      h("div", { class: "ads-wide" }, field("keywords", t("ads.f.keywords"), keywords, t("ads.f.keywords.hint", { min: limits.keywords[0], max: limits.keywords[1] }))),
    ]),
    err,
    h("div", { class: "ads-form-btns" }, [
      h("button", { class: "btn btn-quiet", type: "button", text: t("cancel"), onclick: () => ((state.adEdit = null), loadPanel()) }),
      save,
    ]),
  ]);
}

async function adPost(row, path, body, done) {
  const r = await call(`/api/admin/ads/${row.id}/${path}`, { method: "POST", body });
  if (!r.ok) {
    if (r.status === 401) return failed(r);
    return toast(t(adErrorKey(r.status, r.code)), "error");
  }
  toast(done);
  loadPanel();
}

function adsView(data) {
  const nf = new Intl.NumberFormat(state.lang === "en" ? "en-GB" : "fr-FR");
  const limits = data.limits || { title: 60, text: 140, advertiser: 40, keywords: [2, 20] };
  const price = data.pricing || { view: 1, click: 3, min: 3 };
  const editing = state.adEdit && state.adEdit !== "new" ? (data.rows || []).find((r) => r.id === state.adEdit) : null;
  const head = h("div", { class: "row-tools svc-head" }, [
    h("p", { class: "muted svc-intro", text: t("ads.intro", price) }),
    h("button", { id: "ads-new", class: "btn btn-primary", type: "button", text: t("ads.new"), onclick: () => ((state.adEdit = "new"), loadPanel({ keepFocus: "ad-advertiser" })) }),
  ]);
  const tot = data.totals || {};
  const totals = h("ul", { class: "stats ads-totals", "aria-label": t("tab.ads") }, [
    stat(t("ads.col.views"), nf.format(tot.views || 0)),
    stat(t("ads.col.clicks"), nf.format(tot.clicks || 0), tot.views ? t("ads.rate", { rate: adRate(tot, state.lang) }) : null),
    stat(t("ads.col.spent"), nf.format(tot.spent || 0), t("ads.credits.unit")),
    stat(t("ads.col.balance"), nf.format(tot.balance || 0), t("ads.credits.left")),
  ]);
  const rows = (data.rows || []).map((c) => {
    const credits = h("input", { type: "number", class: "ads-credits-in", step: "1", placeholder: "100", "aria-label": t("ads.grant.aria", { title: c.title }) });
    const grant = h("form", {
      class: "ads-grant",
      novalidate: true,
      onsubmit: (e) => {
        e.preventDefault();
        const n = Math.trunc(Number(credits.value));
        if (!n) return credits.focus();
        adPost(c, "credits", { credits: n }, t(n > 0 ? "ads.granted" : "ads.taken", { n: nf.format(Math.abs(n)), title: c.title }));
      },
    }, [credits, h("button", { class: "btn btn-outline btn-small", type: "submit", text: t("ads.grant") })]);
    const moves = adNext(c.status).map((to) => h("button", {
      class: to === "rejected" ? "btn btn-danger-quiet btn-small" : to === "active" ? "btn btn-primary btn-small" : "btn btn-outline btn-small",
      type: "button",
      text: t(`ads.to.${to}`),
      "aria-label": t(`ads.to.${to}.aria`, { title: c.title }),
      onclick: () => adPost(c, "status", { status: to }, t(`ads.done.${to}`, { title: c.title })),
    }));
    const low = c.status === "active" && c.balance < price.min;
    return h("tr", {}, [
      td("ads.col.campaign", h("div", { class: "ads-camp" }, [
        h("span", { class: "ads-by", text: c.advertiser }),
        h("strong", { class: "ads-title", text: c.title }),
        h("span", { class: "ads-text", text: c.text }),
        h("span", { class: "ads-url", text: c.url }),
        h("span", { class: "ads-kw" }, [...c.keywords.map((k) => h("span", { class: "ads-chip", text: k })), h("span", { class: "ads-chip ads-chip-lang", text: t(`ads.lang.${c.lang}`) })]),
      ]), "cell-email"),
      td("col.state", h("span", { class: "ads-state" }, [
        h("span", { class: `state ads-st-${c.status}`, text: t(`ads.status.${c.status}`) }),
        low ? h("span", { class: "ads-low", text: t("ads.low", { n: price.min }) }) : null,
      ])),
      td("ads.col.views", nf.format(c.views || 0), "num"),
      td("ads.col.clicks", h("span", { title: t("ads.rate", { rate: adRate(c, state.lang) }), text: nf.format(c.clicks || 0) }), "num"),
      td("ads.col.spent", nf.format(c.spent || 0), "num"),
      td("ads.col.balance", h("strong", { class: low ? "ads-bal ads-bal-low" : "ads-bal", text: nf.format(c.balance || 0) }), "num"),
      td("col.actions", h("div", { class: "ads-actions" }, [
        h("div", { class: "ads-moves" }, [...moves, h("button", { class: "btn btn-quiet btn-small", type: "button", text: t("ads.edit"), "aria-label": t("ads.edit.aria", { title: c.title }),
          onclick: () => ((state.adEdit = c.id), loadPanel({ keepFocus: "ad-advertiser" })) })]),
        grant,
      ])),
    ]);
  });
  return [
    head,
    data.demo ? h("p", { class: "note", text: t("ads.demo") }) : null,
    state.adEdit ? adForm(editing, limits) : null,
    totals,
    rows.length
      ? h("div", { class: "ads-table" }, table("tab.ads", ["ads.col.campaign", "col.state", "ads.col.views", "ads.col.clicks", "ads.col.spent", "ads.col.balance", "col.actions"], rows))
      : emptyRow(t("ads.empty")),
    h("p", { class: "muted cache-foot", text: t("ads.foot") }),
  ];
}

// ------------------------------------------------------------------ loading

let overviewSeq = 0;
function updateOverview() {
  const block = document.getElementById("overview");
  if (!block) return;
  const focused = block.contains(document.activeElement) && document.activeElement.id;
  const offset = block.querySelector(".stats")?.scrollLeft;
  const next = overviewView();
  block.replaceWith(next);
  if (offset && next.querySelector(".stats")) next.querySelector(".stats").scrollLeft = offset;
  if (focused) (document.getElementById(focused) || document.getElementById("overview-refresh")).focus({preventScroll:true});
}

async function refreshOverview() {
  const session = state.session;
  if (!session?.signed_in) return;
  const seq = ++overviewSeq;
  state.refreshing = true;
  updateOverview();
  const r = await call("/api/admin/overview", {signal:AbortSignal.timeout(12000)});
  if (session !== state.session || seq !== overviewSeq) return;
  state.refreshing = false;
  if (r.status === 401) return failed({status:401, code:"admin_signed_out"});
  if (!r.ok || !r.data?.counts || typeof r.data.counts !== "object" || Array.isArray(r.data.counts)) {
    state.overview = { ...state.overview, failed:true };
  } else {
    state.overview = { ...r.data, at:new Date() };
    // Keep focus, the current section's draft and a manually scrolled tab row intact.
    for (const id of ["contact", "requests", "incidents"]) {
      for (const button of document.querySelectorAll(`#tab-${id}, #section-${id}`)) {
        button.querySelector(".badge")?.remove();
        const badge = tabBadgeView(id);
        if (badge) button.append(badge);
      }
    }
  }
  updateOverview();
}

let loadSeq = 0;
function watchCatalogue() {
  let pending = false, timer;
  const edited = new WeakSet();
  document.addEventListener("input", e => {
    const panel = e.target.closest?.("#panel");
    if (panel?.firstElementChild && e.target.type !== "search") edited.add(panel.firstElementChild);
  });
  async function check() {
    const panel = document.getElementById("panel");
    if (document.hidden || !pending || !panel || state.leaving || !state.session?.signed_in ||
        !["users", "subscriptions", "models", "images"].includes(state.tab)) return;
    if (document.querySelector("dialog[open]")) return;
    if (panel.hasAttribute("aria-busy")) {
      timer = setTimeout(check, 500);
      return;
    }
    pending = false;
    const active = panel.contains(document.activeElement) ? document.activeElement : null;
    if (active?.matches("input,select,textarea") || edited.has(panel.firstElementChild)) {
      // Never discard an inline simulation, unsaved model setting, or search caret.
      if (!panel.querySelector("#catalogue-refresh")) panel.append(h("button", {
        id: "catalogue-refresh", type:"button", class:"btn btn-outline",
        text:state.lang === "en" ? "Refresh and discard unsaved changes" : "Actualiser et abandonner les modifications en cours",
        onclick:() => loadPanel(),
      }));
      return;
    }
    panel.inert = true;
    try { await loadPanel(); }
    finally { panel.inert = false; }
    if (active?.id && panel.isConnected && document.activeElement === document.body)
      document.getElementById(active.id)?.focus({preventScroll:true});
  }
  const signal = () => {
    pending = true;
    clearTimeout(timer);
    timer = setTimeout(check, 120);
  };
  try {
    catalogueChannel = new BroadcastChannel("bird.catalogue");
    catalogueChannel.onmessage = event => { if (event.data === "changed") signal(); };
  } catch {}
  document.addEventListener("visibilitychange", () => { if (!document.hidden) signal(); });
  window.addEventListener("pageshow", e => { if (e.persisted) signal(); });
  document.addEventListener("close", () => { if (pending) signal(); }, true);
}
async function loadCatalogue(panel, seq, profilesOnly = false) {
  const [module, response] = await Promise.all([import("./subscriptions.js").catch(() => null),
    profilesOnly ? null : call("/api/admin/subscriptions")]);
  const current = () => seq === loadSeq && panel.isConnected;
  if (!module || !current() || (!profilesOnly && (!response.ok || !response.data?.ok || !Array.isArray(response.data.plans))))
    return { error: !response || response.ok ? { status: 503 } : response };
  return { catalogue: module.subscriptions(response?.data, {
    h, call, toast, failed, askConfirm, selectTab, shortDate, monthlyCredits, current, lang: state.lang,
    refresh(keepFocus) {
      if (!current()) return;
      refreshOverview();
      loadPanel({ keepFocus });
    },
  }) };
}

async function loadPanel({ keepFocus, manageModels } = {}) {
  const panel = document.getElementById("panel");
  if (!panel) return;
  const seq = ++loadSeq;
  panel.setAttribute("aria-busy", "true");
  const tab = state.tab;
  let parts;
  if (tab === "subscriptions") {
    const { catalogue, error } = await loadCatalogue(panel, seq);
    if (seq !== loadSeq) return;
    if (!catalogue) return panelError(panel, error);
    parts = [catalogue.dashboard(manageModels)];
  } else if (tab === "requests") {
    const [b, a] = await Promise.all([call("/api/admin/requests?kind=beta"), call("/api/admin/requests?kind=api")]);
    if (seq !== loadSeq) return;
    if (!b.ok) return panelError(panel, b);
    parts = requestsView(b.data, a.ok ? a.data : { available: false });
  } else if (tab === "contact") {
    const { page, kind } = state.lists.messages;
    const m = await call(`/api/admin/messages?page=${page}&kind=${kind}`);
    if (seq !== loadSeq) return;
    if (!m.ok) return panelError(panel, m);
    if (page > 1 && m.data.available !== false && !m.data.rows.length) {
      state.lists.messages.page = 1;
      return loadPanel({ keepFocus });
    }
    parts = [messagesSection(m.data)];
  } else if (tab === "incidents") {
    const { page, status } = state.lists.incidents;
    const r = await call(`/api/admin/incidents?page=${page}&status=${status}`);
    if (seq !== loadSeq) return;
    if (!r.ok) return panelError(panel, r);
    if (page > 1 && r.data.available !== false && !r.data.rows.length) {
      state.lists.incidents.page = 1;
      return loadPanel({ keepFocus });
    }
    parts = [incidentsSection(r.data)];
  } else if (tab === "academy") {
    const url = "/api/admin/academy/programs";
    const [module, response] = await Promise.all([
      import("./programs.js").catch(() => null),
      call(url + "?page=" + state.lists.academy.page),
    ]);
    if (seq !== loadSeq) return;
    if (!response.ok || !module) return panelError(panel, response.ok ? { status: 0 } : response);
    const data = response.data;
    const refresh = (first) => {
      if (seq !== loadSeq || !panel.isConnected) return;
      if (first) state.lists.academy.page = 1;
      loadPanel();
    };
    const pages = data.total > data.size ? pager("academy", data, data.total) : null;
    parts = [module.programs(data, { h, call, url, askConfirm, toast, failed, refresh, pages, lang: state.lang })];
  } else if (tab === "caches") {
    const r = await call(`/api/admin/caches?lang=${state.lang}`);
    if (seq !== loadSeq) return;
    if (!r.ok) return panelError(panel, r);
    parts = cachesView(r.data);
  } else if (tab === "models") {
    const [r, g, quality, profiles] = await Promise.all([call("/api/admin/models"), call("/api/admin/agent-systems"),
      import("./quality.js").catch(() => null), loadCatalogue(panel, seq, true)]);
    if (seq !== loadSeq) return;
    if (!r.ok) return panelError(panel, r);
    const pricing = h("button", { id:"manage-cloud-models", type:"button", class:"btn btn-outline", "aria-haspopup":"dialog",
      text:t("models.manage"), onclick: () => selectTab("subscriptions", true, true) });
    const rates = h("div", { id:"provider-prices" });
    const energy = modelEnergy(profiles.catalogue, r.data.models || []);
    const jumpEnergy = modelJump(modelText("Énergie", "Energy"), "model-energy");
    jumpEnergy.hidden = true;
    const onProfiles = book => {
      energy.populate(book);
      jumpEnergy.hidden = energy.section.hidden;
    };
    const custom = profiles.catalogue?.profiles(pricing, rates, { ...r.data, onProfiles });
    const systems = g.ok && agentSystemsSection(g.data, keepFocus);
    const nav = h("nav", { class:"model-nav", "aria-label":t("tab.models") }, [
      custom && modelJump(modelText("Modèles externes", "External models"), "model-profiles"),
      jumpEnergy, systems && modelJump(modelText("Capacités et agent", "Capabilities and agent"), "model-systems"),
      h("button", { type:"button", class:"btn btn-outline", text:modelText("Voir les offres", "View plans"),
        onclick:() => selectTab("subscriptions", true) }),
    ]);
    parts = [nav, providerChoice(r.data, rates, g.data), custom || pricing, ...modelsView(r.data), energy.section,
      systems, !g.ok && h("p", { class:"note", role:"status", text:modelText(
        "Les capacités de l’agent sont indisponibles pour le moment.", "Agent capabilities are currently unavailable.") })];
    if (quality) parts.push(quality.qualityView(h, state.lang));
  } else if (tab === "images") {
    const [images, profiles] = await Promise.all([call("/api/admin/images"), loadCatalogue(panel, seq, true)]);
    if (seq !== loadSeq) return;
    if (images.status === 401) return panelError(panel, images);
    parts = [imageProfiles(images, profiles.catalogue)];
  } else if (tab === "vault") {
    const r = await call("/api/admin/vault");
    if (seq !== loadSeq) return;
    if (!r.ok) return panelError(panel, r);
    parts = vaultView(r.data);
  } else if (tab === "ads") {
    const r = await call("/api/admin/ads");
    if (seq !== loadSeq) return;
    if (!r.ok) return panelError(panel, r);
    parts = adsView(r.data);
  } else if (tab === "services") {
    const r = await call(`/api/admin/services?days=${state.serviceDays}`);
    if (seq !== loadSeq) return;
    if (!r.ok) return panelError(panel, r);
    parts = servicesView(r.data);
  } else {
    const l = state.lists[tab];
    const qs = new URLSearchParams({ page: String(l.page) });
    if (l.q) qs.set("q", l.q);
    const r = await call(`/api/admin/${tab}?${qs}`);
    if (seq !== loadSeq) return;
    if (!r.ok) return panelError(panel, r);
    if (!Array.isArray(r.data?.rows) && !(tab === "keys" && r.data?.available === false)) {
      return panelError(panel, {status:503});
    }
    let catalogue;
    if (tab === "users" && r.data.subscriptions !== false && (r.data.subscriptions || r.data.rows?.some(u => u.plan_id))) {
      const loaded = await loadCatalogue(panel, seq);
      if (seq !== loadSeq) return;
      if (loaded.error?.status === 401) return panelError(panel, loaded.error);
      catalogue = loaded.catalogue;
    }
    parts = tab === "users" ? usersView(r.data, catalogue) : tab === "keys" ? keysView(r.data) : webinarView(r.data);
  }
  panel.replaceChildren(...parts.filter(Boolean));
  panel.removeAttribute("aria-busy");
  if (keepFocus) {
    const el = document.getElementById(keepFocus);
    if (el) {
      el.focus();
      el.setSelectionRange?.(el.value.length, el.value.length);
    }
  }
}

function panelError(panel, r) {
  panel.removeAttribute("aria-busy");
  if (r.status === 401 && r.code === "admin_signed_out") return failed(r);
  panel.replaceChildren(
    h("div", { class: "state-box", role: "alert" }, [
      h("p", { text: t(errorKey(r.status, r.code)) }),
      h("button", { class:"btn btn-outline", type:"button", text:t("retry"), onclick:async e => {
        const retry = e.currentTarget;
        if (panel.hasAttribute("aria-busy")) return;
        retry.setAttribute("aria-disabled", "true");
        await loadPanel();
        if (panel.isConnected && document.activeElement === document.body) {
          (panel.querySelector(".state-box button, input[type=search]") || panel).focus();
        }
      } }),
    ]),
  );
}

function render(manageModels = false) {
  const main = document.getElementById("main");
  const signed = !!state.session?.signed_in;
  const exit = document.getElementById("btn-logout");
  document.getElementById("btn-sections").hidden = !signed;
  exit.hidden = !signed && !state.leaving;
  exit.disabled = state.leaving === "pending";
  if (state.leaving) {
    main.replaceChildren(h("p", { class:"state-box", role:exit.disabled ? "status" : "alert",
      text:t(exit.disabled ? "logout.pending" : "logout.failed") }));
    if (!exit.disabled) exit.focus();
    return;
  }
  if (!signed) {
    main.replaceChildren(signInView());
    document.getElementById("admin-code")?.focus();
    return;
  }
  main.replaceChildren(
    overviewView(),
    tabsView(),
    h("div", { id: "panel", class: "panel", role: "tabpanel", "aria-labelledby": `tab-${state.tab}`, tabindex: "0" }),
  );
  if (["academy", "subscriptions", "models", "images"].includes(state.tab))
    document.getElementById("tab-" + state.tab)?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
  loadPanel({ manageModels });
}

async function boot() {
  const r = await call("/api/admin/session");
  if (!r.ok || typeof r.data?.signed_in !== "boolean") {
    document.getElementById("main").replaceChildren(
      h("div", { class: "state-box", role: "alert" }, [h("p", { text: t(errorKey(r.status, r.code)) }), h("button", { class: "btn btn-outline", type: "button", text: t("retry"), onclick: boot })]),
    );
    return;
  }
  state.session = r.data;
  render();
  // A slow count query must not block opening Accounts or a deep-linked section.
  if (state.session.signed_in) refreshOverview();
}

if (typeof document !== "undefined" && document.getElementById("main")) {
  if (["#academy", "#subscriptions", "#models", "#images"].includes(location.hash)) state.tab = location.hash.slice(1);
  setLang(document.documentElement.lang === "en" ? "en" : "fr");
  document.getElementById("btn-lang").addEventListener("click", () => {
    setLang(state.lang === "fr" ? "en" : "fr");
    render();
  });
  document.getElementById("btn-logout").addEventListener("click", signOut);
  const jump = document.getElementById("btn-sections");
  jump.addEventListener("click", openSections);
  if (/Mac|iPhone|iPad/.test(navigator.platform)) jump.querySelector("kbd").textContent = "⌘ K";
  document.addEventListener("keydown", event => {
    if ((event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey && event.key.toLowerCase() === "k"
        && state.session?.signed_in && !document.querySelector("dialog[open]")) {
      event.preventDefault();
      openSections();
    }
  });
  wireDeleteDialog();
  wirePurgeDialog();
  watchCatalogue();
  boot();
}
