// « Bird API »: the API console of the app (#api), opened from Réglages and the sidebar (docs/API.md « Console »).
// Five sections: Vue d'ensemble (balance, credits used today / 7 / 30 days, calls, error rate, median latency, a chart
// by day filterable by key and route), Clés (create, shown once, revoke, daily cap), Journal des appels (metadata only),
// Crédits (the ledger made readable), Appels types (curl / Python / JavaScript with the person's real API address, the
// expected answer, the hold; « Tester » runs a fixed sample through Bird's server with the session, never a key in the
// browser, after a confirmation). Beta states: not signed in, request, request sent, no credits.
//
// Everything comes from the server (/api/account/api*): the page draws, it decides nothing. Pure logic in
// api-console-data.js (tests/js/api-console.test.mjs); strings in api-console-i18n.js (FR first, EN parity).
import { accountEmail, openPanel } from "./account.js";
import { createDialog, requestCard, send } from "./api-keys.js";
import * as K from "./api-keys-data.js";
import { API_CONSOLE_STRINGS } from "./api-console-i18n.js";
import * as D from "./api-console-data.js";
import { confirmDialog } from "./conversation.js";
import { $, announce, button, copyText, fmtInt, h, icon, state, t, toast } from "./core.js";
import { STRINGS } from "./i18n.js";

for (const [lang, strings] of Object.entries(API_CONSOLE_STRINGS)) Object.assign(STRINGS[lang], strings);

const BASE = "/api/account/api";
const SVG_NS = "http://www.w3.org/2000/svg";
const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const locale = () => (lang() === "en" ? "en-GB" : "fr-FR");
const credits = (n) => t(n === 1 ? "apic.credit" : "apic.credits", { n: fmtInt(n) });
const calls = (n) => t(n === 1 ? "apic.stat.call" : "apic.stat.calls", { n: fmtInt(n) });
const routeName = (r) => t(`apic.route.${r}`);

// the console's state, kept while the app runs (a tab, filters, the chosen example survive a visit to the chat)
const S = {
  v: null, // D.consoleView(...)
  tab: "overview",
  filters: { key: "", route: "", days: 30 },
  calls: { key: "", route: "" },
  usage: null, // D.overview(...) | "down"
  log: null, // {rows, next} | "down"
  ledger: null, // readable rows | "down"
  ex: "extract",
  code: "curl",
  tryOut: null, // {state: "running"|"done"|"failed", ...}
};
let root = null;
let seq = 0; // the latest load wins
let owner; // the address S was loaded for (null: signed out): another person never sees it, even for a moment

/** Forget what was loaded (the data only: the tab and the filters stay). */
function forget() {
  S.v = S.usage = S.log = S.ledger = S.tryOut = null;
  seq += 1; // an answer still on its way for the previous person is dropped
}

// a sign-in, a sign-out or a deletion: the console asks again, redrawn in place when it is on screen
document.addEventListener("bird:account", (e) => {
  const who = e.detail?.email || null;
  if (owner === undefined || owner === who) return;
  owner = undefined;
  forget();
  if (root?.isConnected) renderApiConsole();
});

function sheet() {
  for (const name of ["./api-keys.css", "./api-console.css"]) {
    const href = new URL(name, import.meta.url).href; // versioned like this file (birds/web/assets.py)
    if (!document.querySelector(`link[href="${href}"]`))
      document.head.append(Object.assign(document.createElement("link"), { rel: "stylesheet", href }));
  }
}

async function getJSON(path) {
  try {
    const r = await fetch(path, { cache: "no-store", credentials: "same-origin" });
    let body = null;
    try {
      body = await r.json();
    } catch {
      body = null;
    }
    return { status: r.status, body };
  } catch {
    return { status: 0, body: null };
  }
}

/** Draws the console in #view-api-body (each visit asks the server again: a sign-in or a grant shows at once). */
export async function renderApiConsole() {
  sheet();
  root = $("view-api-body");
  if (!root) return;
  const who = accountEmail();
  if (owner !== undefined && owner !== who) forget();
  owner = who;
  const mine = ++seq;
  const early = D.healthView(state.health);
  if (early) {
    S.v = early;
    return paint();
  }
  if (!S.v) root.replaceChildren(h("p", { class: "hint", role: "status", text: t("apic.loading") }));
  const r = await getJSON(BASE);
  if (mine !== seq) return;
  S.v = D.consoleView(r.status, r.body);
  // the API is served by this very origin: the page's own origin is the base URL the person calls (behind a proxy,
  // the server's request.base_url can read http:// while the browser is on https://)
  if (/^https?:\/\//.test(location.origin)) S.v.base = `${location.origin}/api/v1`;
  paint();
  if (S.v.view === "enabled") {
    await Promise.all([loadUsage(), loadCalls(), loadLedger()]);
    if (mine === seq) paint();
  }
}

async function loadUsage() {
  const r = await getJSON(`${BASE}/usage${D.query({ ...S.filters })}`);
  S.usage = r.status === 200 ? D.overview(r.body) : "down";
}
async function loadCalls(before = null) {
  const r = await getJSON(`${BASE}/calls${D.query({ ...S.calls, before, limit: 25 })}`);
  if (r.status !== 200) {
    if (!before) S.log = "down";
    return;
  }
  const page = D.callRows(r.body);
  S.log = before && S.log && S.log !== "down" ? { rows: [...S.log.rows, ...page.rows], next: page.next } : page;
}
async function loadLedger() {
  const r = await getJSON(`${BASE}/ledger?n=100`);
  S.ledger = r.status === 200 ? D.readableLedger(r.body?.ledger) : "down";
  if (r.status === 200 && S.v?.view === "enabled" && Number.isFinite(r.body?.balance)) S.v.balance = r.body.balance;
}

function paint() {
  if (!root) return;
  const focusId = document.activeElement?.id;
  root.replaceChildren(head(), ...body().filter(Boolean));
  // at 360 px the tab bar scrolls: keep the selected tab in view (« Appels types » is the last one)
  const bar = root.querySelector(".apic-tabs");
  const on = bar?.querySelector(".apic-tab.is-on");
  if (bar && on && bar.scrollWidth > bar.clientWidth) {
    const b = bar.getBoundingClientRect();
    const o = on.getBoundingClientRect();
    bar.scrollLeft += o.left - b.left - (b.width - o.width) / 2;
  }
  if (focusId) document.getElementById(focusId)?.focus({ preventScroll: true });
}

function head() {
  const v = S.v || {};
  return h("div", { class: "apic-head" },
    h("p", { class: "apic-status", text: t("apic.status") }),
    h("p", { class: "apic-links" },
      v.docs && h("a", { href: v.docs, target: "_blank", rel: "noopener" }, icon("read_file"), t("apic.docs")),
      v.openapi && h("a", { href: v.openapi, target: "_blank", rel: "noopener" }, icon("code"), t("apic.openapi"))));  // prettier-ignore
}

function body() {
  const v = S.v;
  if (v.view === "hidden") return [h("p", { class: "hint", text: t("apic.hidden") })];
  if (v.view === "no_accounts")
    return [h("div", { class: "apic-card apic-gate" }, h("h3", { text: t("apic.noaccounts.title") }),
      h("p", { class: "apic-muted", text: t("apic.noaccounts.text") }))];  // the documentation: the links above
  if (v.view === "down")
    return [h("div", { class: "apic-card" }, h("p", { text: t("apic.down") }),
      button("btn-outline btn-small btn-natural", "retry", t("apic.retry"), () => renderApiConsole()))];  // prettier-ignore
  if (v.view === "signed_out")
    return [
      h("div", { class: "apic-card apic-gate" },
        h("h3", { text: t("apic.signedout.title") }),
        h("p", { class: "apic-muted", text: t("apic.signedout.text") }),
        h("div", { class: "apic-acts" }, button("btn-primary btn-natural", null, t("apic.signin"), () => openPanel()))),
      startSection(false),
    ];  // prettier-ignore
  if (v.view === "none")
    return [
      h("div", { class: "apic-card apic-gate" },
        ...requestCard(h("h3", { text: t("apic.none.title") }), () => renderApiConsole())),
      startSection(false),
    ];
  if (v.view === "requested")
    return [
      h("div", { class: "apic-card apic-gate apic-waiting", role: "status" },
        h("span", { class: "apic-gate-icon", "aria-hidden": "true" }, icon("check")),
        h("div", {}, h("h3", { text: t("apic.requested.title") }), h("p", { class: "apic-muted", text: t("apic.requested.text") }))),
      startSection(false),
    ];  // prettier-ignore
  return [noCredits(), tabs()];
}

function noCredits() {
  if (S.v.balance > 0) return null;
  return h("div", { class: "apic-alert", role: "note" }, icon("alert"),
    h("div", {}, h("strong", { text: t("apic.nocredits.title") }), h("p", { text: t("apic.nocredits.text") })));  // prettier-ignore
}

// ------------------------------------------------------------------ tabs

function tabs() {
  const list = h("div", { class: "apic-tabs", role: "tablist", "aria-label": t("apic.tabs") });
  const panel = h("div", { class: "apic-panel", role: "tabpanel", id: "apic-panel", "aria-labelledby": `apic-tab-${S.tab}`, tabindex: "0" });
  for (const name of D.TABS) {
    const on = name === S.tab;
    list.append(h("button", {
      class: `apic-tab${on ? " is-on" : ""}`, type: "button", role: "tab", id: `apic-tab-${name}`,
      "aria-selected": on ? "true" : "false", "aria-controls": "apic-panel", tabindex: on ? "0" : "-1",
      text: t(`apic.tab.${name}`), onclick: () => choose(name),
    }));  // prettier-ignore
  }
  list.addEventListener("keydown", (e) => {
    const i = D.TABS.indexOf(S.tab);
    const next = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: D.TABS.length - 1 }[e.key];
    if (next === undefined) return;
    e.preventDefault();
    choose(D.TABS[(next + D.TABS.length) % D.TABS.length]);
  });
  const draw = { overview, keys: keysPanel, calls: callsPanel, credits: creditsPanel, start: () => startSection(true) }[S.tab];
  panel.append(...[draw()].flat().filter(Boolean));
  return h("div", { class: "apic-main" }, list, panel);
}

function choose(name) {
  S.tab = name;
  paint();
  document.getElementById(`apic-tab-${name}`)?.focus({ preventScroll: true });
}

// ------------------------------------------------------------------ overview

function tile(label, value, sub, cls = "") {
  return h("div", { class: `apic-tile ${cls}` },
    h("span", { class: "apic-tile-k", text: label }),
    h("strong", { class: "apic-tile-v num", text: value }),
    sub && h("span", { class: "apic-tile-sub", text: sub }));  // prettier-ignore
}

/** Under the balance, what it buys at least (the extraction example's hold, the most such a call can cost); the beta
 *  pricing is already said in the header line above (audit 4). */
function balanceSub() {
  const n = D.atLeastCalls(S.v.balance, S.v.examples?.extract);
  return n === null ? null : t(n === 1 ? "apic.balance.sub.one" : "apic.balance.sub", { n: fmtInt(n) });
}

function overview() {
  const u = S.usage;
  const tiles = h("div", { class: "apic-tiles" }, tile(t("apic.balance"), credits(S.v.balance), balanceSub(), "is-balance"));
  if (u && u !== "down") {
    tiles.append(
      tile(t("apic.stat.today"), credits(u.today.credits), calls(u.today.calls)),
      tile(t("apic.stat.d7"), credits(u.d7.credits), calls(u.d7.calls)),
      tile(t("apic.stat.d30"), credits(u.d30.credits), calls(u.d30.calls)),
      tile(t("apic.stat.errors"), D.fmtRate(u.errorRate, lang()), t("apic.stat.errors.sub", { n: fmtInt(u.d30.errors) })),
      tile(t("apic.stat.p50"), D.fmtMs(u.p50 ?? NaN, lang()), t("apic.stat.p50.sub")),
    );
  }
  const filters = h("div", { class: "apic-filters" },
    select("apic-f-key", t("apic.filter.key"), keyOptions(), S.filters.key, (v) => ((S.filters.key = v), refreshUsage())),
    select("apic-f-route", t("apic.filter.route"), routeOptions(u && u !== "down" ? u.routes : []), S.filters.route,
      (v) => ((S.filters.route = v), refreshUsage())),
    select("apic-f-days", t("apic.filter.period"), D.PERIODS.map((n) => [String(n), t("apic.period", { n })]),
      String(S.filters.days), (v) => ((S.filters.days = Number(v)), refreshUsage())));  // prettier-ignore
  const card = h("section", { class: "apic-card apic-chart-card", "aria-labelledby": "apic-chart-title" },
    h("div", { class: "apic-card-head" }, h("h3", { id: "apic-chart-title", text: t("apic.chart") }), filters));  // prettier-ignore
  if (u === null) card.append(h("p", { class: "hint", text: t("apic.loading") }));
  else if (u === "down") card.append(h("p", { class: "hint", text: t("apic.calls.unavailable") }));
  else card.append(chart(u.days));
  return [tiles, card];
}

async function refreshUsage() {
  await loadUsage();
  paint();
}

function select(id, label, options, value, onchange) {
  const el = h("select", { id, onchange: (e) => onchange(e.target.value) },
    options.map(([v, text]) => h("option", { value: v, text, selected: v === value })));  // prettier-ignore
  return h("label", { class: "apic-select", for: id }, h("span", { text: label }), el);
}

function keyOptions() {
  return [["", t("apic.filter.allkeys")], ...K.sortKeys(S.v.keys).map((k) => [k.id, `${k.prefix}…${k.label ? ` · ${k.label}` : ""}`])];
}
function routeOptions(used) {
  const list = D.ROUTES.filter((r) => used.includes(r) || r === S.filters.route || r === S.calls.route);
  return [["", t("apic.filter.allroutes")], ...(list.length ? list : D.ROUTES.slice(0, 6)).map((r) => [r, routeName(r)])];
}

function svg(tag, attrs, ...children) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) el.setAttribute(k, v);
  el.append(...children);
  return el;
}

const dayLabel = (iso, opts) => {
  try {
    return new Intl.DateTimeFormat(locale(), { timeZone: "UTC", ...opts }).format(new Date(`${iso}T12:00:00Z`));
  } catch {
    return iso;
  }
};

/** Credits per day: one bar a day, the busiest on top, keyboard (one tab stop, the arrows) and a live readout. */
function chart(days) {
  const wrap = h("div", { class: "apic-chart" });
  const total = days.reduce((n, d) => n + d.calls, 0);
  if (!total) {
    wrap.append(h("p", { class: "apic-empty", text: t("apic.chart.empty") }));
    return wrap;
  }
  const { max, items } = D.bars(days, "credits");
  const readout = h("p", { class: "chart-readout num", "aria-live": "polite", text: t("apic.chart.hint") });
  const label = (d) =>
    t("apic.chart.bar", { day: dayLabel(d.day, { weekday: "short", day: "numeric", month: "short" }), credits: credits(d.credits),
      calls: calls(d.calls), errors: fmtInt(d.errors) });  // prettier-ignore
  let current = items.length - 1;
  const draw = () => {
    const W = Math.max(240, Math.floor(wrap.clientWidth || 640));
    const H = 168;
    const top = 18;
    const bottom = 22;
    const plot = H - top - bottom;
    const slot = W / items.length;
    const barW = Math.max(2, Math.min(28, Math.floor(slot * 0.62)));
    const el = svg("svg", { class: "chart apic-svg", viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "group",
      "aria-label": t("apic.chart") });  // prettier-ignore
    el.append(
      svg("line", { class: "chart-grid", x1: 0, x2: W, y1: top + 0.5, y2: top + 0.5 }),
      svg("text", { class: "chart-scale", x: 0, y: top - 6 }, document.createTextNode(t("apic.chart.max", { n: credits(max) }))),
      svg("line", { class: "chart-axis", x1: 0, x2: W, y1: H - bottom + 0.5, y2: H - bottom + 0.5 }),
    );
    const every = Math.ceil(items.length / Math.max(2, Math.floor(W / 64)));
    const groups = items.map((d, i) => {
      const x = Math.round(i * slot + (slot - barW) / 2);
      const bh = d.credits ? Math.max(2, d.ratio * plot) : d.calls ? 1 : 0;
      const g = svg("g", { class: "chart-bar", role: "img", "aria-label": label(d), tabindex: i === current ? "0" : "-1" });
      g.append(svg("rect", { class: "chart-hit", x: Math.round(i * slot), y: 0, width: Math.ceil(slot), height: H }));
      if (bh) g.append(svg("rect", { class: "apic-bar", x, y: H - bottom - bh, width: barW, height: bh, rx: Math.min(3, barW / 2) }));
      if (d.errors) g.append(svg("circle", { class: "apic-err-dot", cx: x + barW / 2, cy: H - bottom - bh - 5, r: 2.2 }));
      const show = () => {
        current = i;
        readout.textContent = label(d);
      };
      g.addEventListener("mouseenter", show);
      g.addEventListener("focus", show);
      g.addEventListener("keydown", (e) => {
        const to = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: items.length - 1 }[e.key];
        if (to === undefined || to < 0 || to >= items.length) return;
        e.preventDefault();
        g.setAttribute("tabindex", "-1");
        const next = groups[to];
        next.setAttribute("tabindex", "0");
        next.focus();
      });
      return g;
    });
    el.append(...groups);
    items.forEach((d, i) => {
      if ((items.length - 1 - i) % every) return;
      const anchor = i === items.length - 1 ? "end" : i === 0 ? "start" : "middle";
      const tx = anchor === "end" ? W - 1 : anchor === "start" ? 1 : Math.round(i * slot + slot / 2);
      el.append(svg("text", { class: "chart-tick", x: tx, y: H - 6, "text-anchor": anchor },
        document.createTextNode(dayLabel(d.day, { day: "numeric", month: "short" }))));  // prettier-ignore
    });
    const had = wrap.contains(document.activeElement);
    wrap.querySelector("svg")?.remove();
    wrap.prepend(el);
    if (had) groups[current]?.focus({ preventScroll: true });
  };
  const legend = days.some((d) => d.errors)
    ? h("p", { class: "apic-legend" }, h("span", { class: "apic-legend-dot", "aria-hidden": "true" }), t("apic.chart.errors"))
    : null;
  wrap.append(readout, legend || "");
  requestAnimationFrame(draw);
  if ("ResizeObserver" in window) {
    let w = 0;
    new ResizeObserver(([e]) => {
      const nw = Math.floor(e.contentRect.width);
      if (nw && Math.abs(nw - w) > 8) ((w = nw), draw());
    }).observe(wrap);
  }
  return wrap;
}

// ------------------------------------------------------------------ keys

const fmtDay = (iso) => {
  try {
    const at = typeof iso === "number" && iso < 1e12 ? iso * 1000 : iso; // an instant in seconds (a local store)
    return new Intl.DateTimeFormat(locale(), { dateStyle: "medium" }).format(new Date(at));
  } catch {
    return "";
  }
};

function keysPanel() {
  const keys = K.sortKeys(S.v.keys);
  return [
    h("div", { class: "apic-row" },
      h("p", { class: "apic-muted apic-grow", text: t("apic.keys.lead") }),
      button("btn-primary btn-small btn-natural", "plus", t("apikeys.create"), (e) => createDialog(e.currentTarget, () => renderApiConsole()))),
    keys.length ? h("ul", { class: "apic-keys" }, keys.map(keyCard)) : h("p", { class: "apic-empty", text: t("apikeys.keys.none") }),
  ];  // prettier-ignore
}

function keyCard(k) {
  const st = K.keyState(k);
  const cap = D.capOf(k);
  const meta = [
    t(`apikeys.mode.${k.mode === "test" ? "test" : "live"}`),
    t("apic.key.created", { date: fmtDay(k.created_at) }),
    k.last_used_on ? t("apikeys.used", { date: fmtDay(k.last_used_on) }) : t("apikeys.unused"),
    k.expires_at && st === "active" ? t("apikeys.expires", { date: fmtDay(k.expires_at) }) : null,
    Number.isInteger(k.rate_per_min) ? t("apic.key.rate", { n: k.rate_per_min }) : null,
  ].filter(Boolean);
  let meter = null;
  if (cap) {
    const fill = h("span", { class: "apic-meter-fill" });
    fill.style.inlineSize = `${Math.round(cap.ratio * 100)}%`; // CSSOM: the strict CSP refuses a style attribute
    meter = h("div", { class: "apic-cap" },
      h("span", { class: "apic-meter", role: "meter", "aria-valuemin": "0", "aria-valuemax": String(cap.cap),
        "aria-valuenow": String(Math.min(cap.spent, cap.cap)), "aria-label": t("apic.key.cap", { spent: fmtInt(cap.spent), cap: fmtInt(cap.cap) }) }, fill),
      h("span", { text: t("apic.key.cap", { spent: fmtInt(cap.spent), cap: fmtInt(cap.cap) }) }));  // prettier-ignore
  } else if (st === "active") meter = h("p", { class: "apic-muted apic-small", text: t("apic.key.nocap") });
  return h("li", { class: `apic-key is-${st} apic-key-${st}` },
    h("div", { class: "apic-key-id" },
      h("code", { text: `${k.prefix}…` }),
      k.label && h("span", { class: "apic-key-label", text: k.label }),
      k.mode === "test" && h("span", { class: "tag", text: t("apic.mode.test") }),
      st !== "active" && h("span", { class: "tag", text: t(`apikeys.${st}`) })),
    h("p", { class: "apic-muted apic-small", text: meta.join(" · ") }),
    meter,
    st === "active" &&
      button("btn-quiet btn-small btn-danger btn-natural apic-revoke", null, t("apikeys.revoke"), () => revoke(k),
        { "aria-label": `${t("apikeys.revoke")} ${k.prefix}…` }));  // prettier-ignore
}

async function revoke(k) {
  const ok = await confirmDialog({ title: t("apikeys.revoke.title"), text: t("apikeys.revoke.text", { prefix: k.prefix }),
    ok: t("apikeys.revoke.ok"), cancel: t("apikeys.cancel") });  // prettier-ignore
  if (!ok) return;
  const res = await send("DELETE", `${BASE}/keys/${encodeURIComponent(k.id)}`);
  if (!res.ok) return toast(errText(res.body), "error");
  toast(t("apikeys.revoke.done"), "ok");
  await renderApiConsole();
}

const errText = (body) => (D.errorCode(body) ? t(`apic.error.${D.errorCode(body)}`) : t("apic.error"));

// ------------------------------------------------------------------ call log

const when = (at) => {
  try {
    // an ISO instant from the database; epoch seconds from the in-memory store of a local server
    const d = new Date(typeof at === "number" ? at * 1000 : at);
    return new Intl.DateTimeFormat(locale(), { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }).format(d);
  } catch {
    return "";
  }
};

function callsPanel() {
  const filters = h("div", { class: "apic-filters" },
    select("apic-c-key", t("apic.filter.key"), keyOptions(), S.calls.key, (v) => ((S.calls.key = v), refreshCalls())),
    select("apic-c-route", t("apic.filter.route"), routeOptions(S.usage && S.usage !== "down" ? S.usage.routes : []), S.calls.route,
      (v) => ((S.calls.route = v), refreshCalls())));  // prettier-ignore
  const out = [h("div", { class: "apic-row" }, h("p", { class: "apic-muted apic-small apic-grow" }, icon("shield"), t("apic.calls.privacy")), filters)];
  const log = S.log;
  if (log === null) return [...out, h("p", { class: "hint", text: t("apic.loading") })];
  if (log === "down") return [...out, h("p", { class: "hint", text: t("apic.calls.unavailable") })];
  if (!log.rows.length) return [...out, h("p", { class: "apic-empty", text: t("apic.calls.none") })];
  const cols = ["time", "route", "key", "status", "credits", "ms", "level", "units"];
  const table = h("table", { class: "apic-table" },
    h("thead", {}, h("tr", {}, cols.map((c) => h("th", { scope: "col", text: t(`apic.col.${c}`) })))),
    h("tbody", {}, log.rows.map((r) => {
      const kind = D.statusKind(r.status);
      const units = D.units(r).map(([u, n]) => t(`apic.unit.${u}`, { n: fmtInt(n) })).join(" · ") || "—";
      return h("tr", {},
        h("td", { "data-label": t("apic.col.time") }, h("time", { datetime: r.at, title: r.ref, text: when(r.at) })),
        h("td", { "data-label": t("apic.col.route"), text: routeName(r.route) }),
        h("td", { "data-label": t("apic.col.key") }, r.key_prefix ? h("code", { text: `${r.key_prefix}…` }) : "—",
          r.mode === "test" && h("span", { class: "tag apic-tag", text: t("apic.mode.test") })),
        h("td", { "data-label": t("apic.col.status") }, h("span", { class: `apic-http is-${kind}`, text: String(r.status) })),
        h("td", { "data-label": t("apic.col.credits"), class: "num apic-n", text: fmtInt(r.credits) }),
        h("td", { "data-label": t("apic.col.ms"), class: "num apic-n", text: D.fmtMs(r.ms, lang()) }),
        h("td", { "data-label": t("apic.col.level"), class: "apic-level", text: r.level || "—" }),
        h("td", { "data-label": t("apic.col.units"), text: units }));
    })));  // prettier-ignore
  out.push(h("div", { class: "apic-table-wrap" }, table));
  if (log.next)
    out.push(button("btn-outline btn-small btn-natural apic-more", null, t("apic.calls.more"), async (e) => {
      e.currentTarget.disabled = true;
      await loadCalls(log.next);
      paint();
    }));  // prettier-ignore
  return out;
}

async function refreshCalls() {
  S.log = null;
  await loadCalls();
  paint();
}

// ------------------------------------------------------------------ credits

function creditsPanel() {
  const out = [
    h("div", { class: "apic-tiles" }, tile(t("apic.balance"), credits(S.v.balance), balanceSub(), "is-balance")),
    h("p", { class: "apic-muted", text: t("apic.ledger.explain") }),
  ];
  const L = S.ledger;
  if (L === null) return [...out, h("p", { class: "hint", text: t("apic.loading") })];
  if (L === "down") return [...out, h("p", { class: "hint", text: t("apic.down") })];
  if (!L.length) return [...out, h("p", { class: "apic-empty", text: t("apic.ledger.none") })];
  out.push(h("ul", { class: "apic-ledger" }, L.map((x) => {
    let title;
    let detail = "";
    let delta;
    if (x.kind === "call") {
      title = t("apic.ledger.call");
      detail = x.stale ? t("apic.ledger.stale") : x.settled ? t("apic.ledger.detail", { held: fmtInt(x.held), back: fmtInt(x.back) })
        : t("apic.ledger.open", { held: fmtInt(x.held) });  // prettier-ignore
      delta = -x.net;
    } else {
      title = t(`apic.ledger.${x.kind}`);
      detail = x.note || "";
      delta = x.delta;
    }
    return h("li", {},
      h("span", { class: "apic-when", text: when(x.at) }),
      h("span", { class: "apic-what" }, h("strong", { text: title }),
        x.kind === "call" && h("code", { class: "apic-ref", text: x.ref }),
        x.key_prefix && h("code", { class: "apic-ref", text: `${x.key_prefix}…` }),
        detail && h("span", { class: "apic-muted apic-small", text: detail })),
      h("span", { class: `apic-delta num${delta > 0 ? " apic-in" : ""}`, text: K.fmtDelta(delta, lang()) }));
  })));  // prettier-ignore
  return out;
}

// ------------------------------------------------------------------ quick start (« Appels types ») and « Tester »

function radios(name, label, values, current, text, onpick) {
  const group = h("div", { class: "apic-seg", role: "radiogroup", "aria-label": label });
  values.forEach((v) => {
    const on = v === current;
    group.append(h("button", { type: "button", role: "radio", class: `apic-seg-btn${on ? " is-on" : ""}`, id: `${name}-${v}`,
      "aria-checked": on ? "true" : "false", tabindex: on ? "0" : "-1", text: text(v), onclick: () => onpick(v) }));  // prettier-ignore
  });
  group.addEventListener("keydown", (e) => {
    const i = values.indexOf(current);
    const to = { ArrowRight: i + 1, ArrowDown: i + 1, ArrowLeft: i - 1, ArrowUp: i - 1 }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    const v = values[(to + values.length) % values.length];
    onpick(v);
    document.getElementById(`${name}-${v}`)?.focus({ preventScroll: true });
  });
  return group;
}

const CODE_NAME = { curl: "curl", python: "Python", javascript: "JavaScript" };

function startSection(open) {
  const v = S.v;
  const ex = S.ex;
  const code = D.snippet(ex, S.code, v.base, lang());
  const est = v.examples?.[ex];
  const repaint = () => paint();
  const sec = h("section", { class: "apic-start", "aria-labelledby": "apic-start-title" },
    !open && h("h3", { id: "apic-start-title", class: "apic-start-title", text: t("apic.tab.start") }),
    open && h("h3", { id: "apic-start-title", class: "sr-only", text: t("apic.tab.start") }),
    h("p", { class: "apic-muted", text: t("apic.start.lead") }),
    h("div", { class: "apic-base" },
      h("span", { class: "apic-base-k", text: t("apic.start.base") }),
      h("code", { class: "apic-base-v", text: v.base }),
      button("btn-quiet btn-icon btn-small", "copy", t("apic.copy"), () => copyText(v.base, t("apic.copied")))),
    radios("apic-ex", t("apic.ex"), D.EXAMPLES, ex, (x) => t(`apic.ex.${x}`), (x) => ((S.ex = x), (S.tryOut = null), repaint())),
    h("p", { class: "apic-ex-text" }, h("code", { class: "apic-route", text: `POST ${D.exampleRoute(ex)}` }), " ", t(`apic.ex.${ex}.text`)),
    h("div", { class: "apic-code" },
      h("div", { class: "apic-code-bar" },
        radios("apic-lang", t("apic.lang"), D.LANGS, S.code, (x) => CODE_NAME[x], (x) => ((S.code = x), repaint())),
        button("btn-quiet btn-small btn-natural", "copy", t("apic.copy"), () => copyText(code, t("apic.copied")))),
      h("pre", { class: "apic-pre", tabindex: "0", "aria-label": `${t(`apic.ex.${ex}`)} · ${CODE_NAME[S.code]}` }, h("code", { text: code }))),
    h("div", { class: "apic-resp" },
      h("h4", { class: "apic-resp-title", text: t("apic.response") }),
      h("pre", { class: "apic-pre is-resp", tabindex: "0", "aria-label": t("apic.response") }, h("code", { text: D.excerpt(ex) }))),
    est && h("p", { class: "apic-est" }, icon("info"), t(ex === "chat" ? "apic.estimate.chat" : "apic.estimate", { n: fmtInt(est) })),
    tryBlock(open));  // prettier-ignore
  return sec;
}

function tryBlock(open) {
  const sample = S.ex === "ocr" ? null : S.ex;
  if (!sample) return null;
  if (!open || !S.v.samples?.[sample])
    return h("p", { class: "apic-muted apic-small apic-try-locked" }, icon("play"), t("apic.try.locked"));
  const n = S.v.samples[sample];
  const out = S.tryOut;
  const go = button("btn-outline btn-natural", "play", t("apic.try"), () => runTry(sample, n, go), { id: "apic-try" });
  if (out?.state === "running") go.disabled = true;
  const box = h("div", { class: "apic-try" }, go);
  if (out?.state === "running") box.append(h("p", { class: "apic-muted", role: "status", text: t("apic.try.running") }));
  if (out?.state === "failed") box.append(h("p", { class: "apic-msg", role: "alert", text: out.text }));
  if (out?.state === "done") {
    const r = out.result;
    box.append(h("div", { class: "apic-try-out", role: "status" },
      h("p", { class: "apic-try-done" }, icon("check"), t("apic.try.done", { n: credits(r.charged ?? 0) })),
      r.text && h("div", {}, h("h4", { text: t("apic.try.answer") }), h("pre", { class: "apic-pre is-resp", tabindex: "0" }, h("code", { text: r.text }))),
      h("details", { class: "apic-resp" }, h("summary", { text: t("apic.try.raw") }),
        h("pre", { class: "apic-pre is-resp", tabindex: "0" }, h("code", { text: r.raw })))));  // prettier-ignore
  }
  return box;
}

async function runTry(sample, n, opener) {
  const ok = await confirmDialog({ title: t("apic.try.title"), text: t("apic.try.text", { n: fmtInt(n) }),
    ok: t("apic.try.ok"), cancel: t("apic.try.cancel"), danger: false });  // prettier-ignore
  if (!ok) return opener?.focus();
  S.tryOut = { state: "running" };
  paint();
  const res = await send("POST", `${BASE}/try`, { sample, confirm: true, lang: lang() });
  if (!res.ok) {
    S.tryOut = { state: "failed", text: errText(res.body) };
    paint();
    return;
  }
  const result = D.tryResult(res.body);
  S.tryOut = { state: "done", result };
  if (Number.isFinite(result?.balance)) S.v.balance = result.balance;
  announce(t("apic.try.done", { n: credits(result?.charged ?? 0) }));
  paint();
  document.getElementById("apic-try")?.focus({ preventScroll: true });
  Promise.all([loadUsage(), loadCalls(), loadLedger()]).then(() => S.tab === "start" || paint());
}

/** Tests and the screenshot script: forget what was loaded. */
export function _reset() {
  forget();
  owner = undefined;
  S.tab = "overview";
}
