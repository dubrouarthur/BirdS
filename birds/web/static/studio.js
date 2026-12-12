// Bird AI Studio, the page (docs/STUDIO.md): the agents (templates first), the skills library, the MCP servers, and
// the agent workspace in two panes — « Configurer » on the left, « Tester » on the right (one at a time on a phone).
// Loaded on first visit of the page (app.js showView). Drawn once, then patched: typing, publishing, switching panes
// or adding a server never rebuild the workspace (focus, scroll and unsent text stay). The Tester paints like the
// chat: one node per turn, the streaming turn at most once per frame. Drafts are kept in the browser as they are
// typed (bird.studio.drafts.v1); « Publier » makes a version. Everything the person types is shown with
// textContent; answers go through the app's own Markdown renderer. The server checks again whatever is saved or sent.

import { $, activeMode, button, download, h, icon, state, t, toast, toolLabel } from "./core.js";
import * as cx from "./conversation.js";
import { renderMarkdown } from "./markdown.js";
import { isMcpStep, mcpCard } from "./mcp-step.js";
import { birdIcon } from "./reflexion.js";
import * as D from "./studio-data.js";
import { STRINGS } from "./i18n.js";
import { errorText } from "./errors.js";
import { STUDIO_STRINGS } from "./studio-i18n.js";
import * as TPL from "./studio-templates.js";
import * as L from "./studio-lib.js";
import { openChatWith, tile, useAgent } from "./studio-pick.js";
import { agentKnowledge, sourcesSection } from "./studio-sources.js";
import { renderKnowledge } from "./knowledge-card.js";
import * as W from "./studio-workflow-data.js";
import * as WC from "./workflow-card.js";

for (const [l, strings] of Object.entries(STUDIO_STRINGS)) Object.assign(STRINGS[l], strings); // with the page only

const view = { mode: "list", tab: "agents", key: null, draft: null, base: null, pane: "edit", test: null, ui: null, query: "", tried: false };
const tests = new Map(); // agent id → its Tester conversation (kept while the page lives)
const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const locale = () => (lang() === "en" ? "en-GB" : "fr-FR");
const errText = (e) => {
  const key = `studio.err.${e?.code}`;
  const s = t(key);
  return s === key ? t("studio.err.generic") : s;
};
const TOKEN_CODES = ["unauthorized", "token_required", "token_lost"];
/** A tool's badge and, for a suspicious one, why (studio-data.js toolState). */
const toolBadge = (x) => {
  const st = D.toolState(x);
  return h("span", { class: `sd-badge${st === "readonly" ? "" : " is-write"}`, text: t(`studio.server.${st}`) });
};
const toolWarn = (x) => D.toolState(x) === "suspicious" && h("span", { class: "sd-check-desc sd-tool-warn", text: t("studio.server.suspicious.hint") });
const kb = (n) => `${(n / 1000).toLocaleString(locale(), { maximumFractionDigits: 1 })} ${lang() === "en" ? "kB" : "ko"}`;
const mac = () => /Mac|iPhone|iPad/.test(navigator.platform || "");
const mod = (key) => `${mac() ? "⌘" : "Ctrl+"}${key}`;
const narrow = () => window.matchMedia("(max-width: 960px)").matches;
const setText = (el, text) => el && el.textContent !== text && (el.textContent = text);
const setAttr = (el, name, value) => el && el.getAttribute(name) !== value && el.setAttribute(name, value);
let unsubscribe = null;
const baseTitle = document.title;
const setTitle = (text) => document.title !== text && (document.title = text);
const backBtn = (shown) => $("btn-back") && ($("btn-back").hidden = !shown); // one back affordance in the workspace

/** A Studio message: one at a time (a new one replaces the last), gone when the page is left (app.js). */
function note(text, kind = "info", opts = {}) {
  for (const old of document.querySelectorAll('#toasts [data-scope="studio"]')) old.remove();
  const el = toast(text, kind, opts);
  if (el) el.dataset.scope = "studio";
  return el;
}

/** An async action on a button: inert while it runs (a double click does it once: dataset.busy), aria-busy and
 *  aria-disabled, a spinner. Never `disabled`: a browser blurs a focused button it disables, the focus fell on the
 *  page and Escape then left the Studio with the form typed in (audit 4). The focus stays where the person is. */
async function busy(btn, work) {
  if (btn?.dataset.busy) return undefined;
  if (btn) {
    btn.dataset.busy = "1";
    btn.setAttribute("aria-disabled", "true");
    btn.setAttribute("aria-busy", "true");
    btn.classList.add("is-busy");
  }
  try {
    return await (typeof work === "function" ? work() : work);
  } finally {
    if (btn) {
      delete btn.dataset.busy;
      btn.removeAttribute("aria-disabled");
      btn.removeAttribute("aria-busy");
      btn.classList.remove("is-busy");
    }
  }
}
// a click on a busy button does nothing (its action is already running): caught before any handler of the button
document.addEventListener("click", (e) => {
  const b = e.target instanceof Element ? e.target.closest("button[data-busy]") : null;
  if (b) (e.preventDefault(), e.stopImmediatePropagation());
}, true);

/** The page's own style sheet, versioned like this module (birds/web/assets.py): with the page, never with the chat. */
const styled = new Promise((done) => {
  const href = new URL("./studio.css", import.meta.url).href;
  if (document.querySelector(`link[href="${href}"]`)) return done();
  const link = Object.assign(document.createElement("link"), { rel: "stylesheet", href });
  link.onload = link.onerror = () => done();
  document.head.append(link);
});

/** Draw the page. ``open``: "new", "agent/<id>" (an address, app.js), or an agent id. */
export async function renderStudio(open) {
  await styled;
  const body = $("view-studio-body");
  if (!body) return;
  L.loadQuick(); // at once: the browser's copy, or this session's copy of the account's library
  if (!unsubscribe) unsubscribe = L.onChange(onLibrary);
  if (!L.lib.loaded) L.load();
  // « Transformer en agent » (« Mes demandes », answer-menu.js): a new agent prefilled with the request, kept as a
  // draft even if left untouched (the person asked for it)
  if (open && typeof open === "object" && open.seed) {
    const base = D.emptyAgent(L.lib.info?.default_tools || D.DEFAULT_TOOLS);
    const seed = open.seed;
    edit(null, D.cleanAgent({ ...base, name: seed.name, description: seed.description, instructions: seed.instructions, starters: seed.starters, id: base.id }, L.lib.info?.tools || null));
    view.pristine = false;
    return;
  }
  const route = String(open || "");
  if (route === "new") return edit(null);
  if (route.startsWith("case/")) return openCase(route.slice(5)); // « Cas d'usage »: a use case's page (#studio/case/<id>)
  const id = route.startsWith("agent/") ? route.slice(6) : route;
  if (id) return edit(id);
  if (view.mode === "case" && view.caseId) return openCase(view.caseId);
  if (view.mode === "edit" && view.draft) {
    backBtn(false);
    drawEditor();
    cx.openLayer("studio-editor", () => leaveEditor(false), `#studio/agent/${view.key}`);
    return;
  }
  drawList();
}

function onLibrary() {
  if ($("view-studio")?.hidden) return;
  if (view.mode === "list") drawList({ keepFocus: true });
  else if (view.ui) {
    banner();
    // the background load landed while the workspace was open: its blocks once (the actions redraw their own)
    if (L.lib.loaded && !view.ui.loadedSeen) {
      view.ui.loadedSeen = true;
      const inside = view.ui.edit.contains(document.activeElement);
      view.ui.tools.replaceWith((view.ui.tools = toolsBlock()));
      if (!inside) redrawBlock("skills", null, false);
      if (!inside && !view.ui.servers.querySelector(".sd-srv-open")) redrawBlock("servers", null, false);
    }
  }
}

/** The page is left (app.js showView): the draft is written, a test answer stops, Studio messages go. */
export function leaveStudio() {
  flushDraft();
  CS?.leave(); // a use case's pending change saved
  dropPristine();
  view.test?.controller?.abort();
  setTitle(baseTitle);
  for (const old of document.querySelectorAll('#toasts [data-scope="studio"]')) old.remove();
}

// ------------------------------------------------------------------ menus and popovers (top layer)

/** A small popover anchored to ``trigger``: in the top layer, clamped to the viewport, closed on Escape and outside
 *  click, focus back to the trigger. ``build(close)`` returns its content. Menus get arrow keys, Home and End. */
function popover(trigger, build, { cls = "", role = "menu", label = "" } = {}) {
  if (trigger.getAttribute("aria-expanded") === "true") return;
  const pop = h("div", { class: `sd-pop ${cls}`, role, "aria-label": label || null, popover: "manual" });
  const ctl = new AbortController();
  const close = (focus = true) => {
    ctl.abort();
    try {
      pop.hidePopover?.();
    } catch {
      /* hidden */
    }
    pop.remove();
    trigger.setAttribute("aria-expanded", "false");
    if (focus && trigger.isConnected) trigger.focus();
  };
  pop.append(...[build(close)].flat().filter(Boolean));
  document.body.append(pop);
  try {
    pop.showPopover?.();
  } catch {
    /* fixed position anyway */
  }
  trigger.setAttribute("aria-expanded", "true");
  const box = trigger.getBoundingClientRect();
  const vw = document.documentElement.clientWidth;
  const vh = window.innerHeight;
  const below = box.bottom + 6 + pop.offsetHeight <= vh - 16 || box.top < vh / 2;
  pop.style.left = `${Math.max(16, Math.min(box.right - pop.offsetWidth, vw - 16 - pop.offsetWidth, Math.max(box.left, 16)))}px`;
  if (box.left + pop.offsetWidth <= vw - 16) pop.style.left = `${Math.max(16, box.left)}px`;
  pop.style.top = below ? `${Math.min(box.bottom + 6, vh - 16 - pop.offsetHeight)}px` : `${Math.max(16, box.top - 6 - pop.offsetHeight)}px`;
  const items = () => [...pop.querySelectorAll('[role^="menuitem"], [role="radio"]')].filter((x) => !x.disabled);
  pop.addEventListener("keydown", (e) => {
    const list = items();
    const i = list.indexOf(document.activeElement);
    const go = (n) => (e.preventDefault(), list[(n + list.length) % list.length]?.focus());
    if (e.key === "ArrowDown" || e.key === "ArrowRight") go(i + 1);
    else if (e.key === "ArrowUp" || e.key === "ArrowLeft") go(i - 1);
    else if (e.key === "Home") go(0);
    else if (e.key === "End") go(list.length - 1);
    else if (e.key === "Tab") close(false);
  });
  const opts = { signal: ctl.signal, capture: true };
  document.addEventListener("keydown", (e) => e.key === "Escape" && (e.preventDefault(), e.stopPropagation(), close()), opts);
  document.addEventListener("pointerdown", (e) => !pop.contains(e.target) && !trigger.contains(e.target) && close(false), opts);
  window.addEventListener("resize", () => close(false), { signal: ctl.signal });
  (pop.querySelector('[aria-checked="true"]') || items()[0])?.focus({ preventScroll: true });
  return close;
}

const menuItem = (iconName, label, fn, close, extra = {}) =>
  h("button", { class: `sd-pop-item${extra.danger ? " is-danger" : ""}`, type: "button", role: "menuitem", tabindex: "-1", disabled: extra.disabled || null, "data-act": extra.act || null,
    onclick: () => (close(false), fn()) }, typeof iconName === "string" ? icon(iconName) : iconName, h("span", { text: label }));

/** « Utilisée par 1 agent », « 2 agents »: the ``.one`` sentence where the language says so (French: 0 and 1). */
const tn = (key, n, vars = {}) => t(new Intl.PluralRules(locale()).select(Math.abs(Number(n) || 0)) === "one" ? `${key}.one` : key, { n, ...vars });

function moreButton(label, items, id) {
  const btn = h("button", { class: "btn btn-quiet btn-icon sd-more", type: "button", id: id || null, "aria-label": label, title: label, "aria-haspopup": "menu", "aria-expanded": "false" }, icon("more"));
  btn.addEventListener("click", (e) => {
    e.stopPropagation();
    popover(btn, (close) => items(close).filter(Boolean), { label });
  });
  return btn;
}

// ------------------------------------------------------------------ the list

function infoLine() {
  const account = L.lib.storage === "account";
  const demo = activeMode() === "demo";
  return h("p", { class: "sd-where", id: "sd-where" }, icon(account ? "shield" : "folder"),
    h("span", { text: account ? t("studio.where.account", { email: L.lib.info?.email || "" }) : t("studio.where.browser") }),
    demo && h("span", { class: "sd-where-demo", text: t("studio.demo.short"), title: t("studio.demo") }));
}

function tabs() {
  const order = casesOn() ? ["agents", "cases", "skills", "servers"] : ["agents", "skills", "servers"];
  if (!order.includes(view.tab)) view.tab = "agents";
  const list = h("div", { class: "sd-tabs", role: "tablist", "aria-label": t("studio.title") });
  const counts = { agents: L.shownAgents().length + L.orphanDrafts().length, cases: casesCount(), skills: L.lib.data.skills.length, servers: L.lib.data.servers.length };
  for (const key of order) {
    const on = view.tab === key;
    list.append(h("button", { class: "sd-tab", type: "button", role: "tab", id: `sd-tab-${key}`, "aria-selected": String(on), "aria-controls": "sd-panel", tabindex: on ? "0" : "-1",
      onclick: () => ((view.tab = key), drawList(), $(`sd-tab-${key}`)?.focus()) }, t(`studio.tab.${key}`),
      h("span", { class: "sd-tab-n num", text: String(counts[key]) })));
  }
  list.addEventListener("keydown", (e) => {
    const i = order.indexOf(view.tab);
    const next = { ArrowRight: i + 1, ArrowLeft: i + order.length - 1, Home: 0, End: order.length - 1 }[e.key];
    if (next === undefined) return;
    e.preventDefault();
    view.tab = order[next % order.length];
    drawList();
    $(`sd-tab-${view.tab}`)?.focus();
  });
  return list;
}

// ------------------------------------------------------------------ « Cas d'usage » (studio-cases/, loaded with the tab)

let CS = null; // studio-cases/cases.js once loaded
const casesOn = () => (L.lib.info ? L.lib.info.cases !== false : true);
function casesCount() {
  if (CS) return CS.count();
  try {
    return JSON.parse(localStorage.getItem("bird.studio.cases.v1") || "{}")?.cases?.length || 0; // the browser's copy, read once
  } catch {
    return 0;
  }
}
function casesModule() {
  if (CS) return Promise.resolve(CS);
  return import("./studio-cases/cases.js").then((m) => {
    CS = m;
    m.init({ note, busy, openAgent: (id) => (leaveCase(true), edit(id)), backToList: () => leaveCase(true), openCase: (id, opts) => openCase(id, opts),
      redrawList: () => view.mode === "list" && view.tab === "cases" && !$("view-studio")?.hidden && drawList({ keepFocus: true }) });
    return m;
  });
}
function casesPanel() {
  if (CS) return CS.listPanel();
  casesModule().then(() => view.mode === "list" && view.tab === "cases" && drawList({ keepFocus: true }));
  return [skeleton(2)];
}
async function openCase(id, opts = {}) {
  const m = await casesModule();
  view.mode = "case";
  view.caseId = id;
  view.draft = null;
  view.ui = null;
  backBtn(false);
  setTitle(t("studio.tab.cases"));
  cx.openLayer("studio-case", () => leaveCase(false), `#studio/case/${id}`);
  await m.openCase(id, opts);
}
/** Back to the list of use cases (the button, Back, an agent opened from the case). */
function leaveCase(byButton) {
  if (view.mode !== "case") return;
  CS?.leave();
  view.mode = "list";
  view.caseId = null;
  if (byButton) cx.closedLayer("studio-case");
  view.tab = "cases";
  drawList();
  $("sd-tab-cases")?.focus({ preventScroll: true });
}

function skeleton(n = 3) {
  return h("ul", { class: "sd-grid sd-skeleton", "aria-hidden": "true" }, Array.from({ length: n }, () => h("li", { class: "sd-card is-ghost" }, h("span", { class: "sd-ghost-line" }), h("span", { class: "sd-ghost-line is-short" }))));
}

function errorBanner() {
  if (!L.lib.error) return null;
  const retry = button("btn-outline btn-small", "retry", t("studio.load.retry"), () => busy(retry, L.load({ force: true })), { id: "sd-retry" });
  return h("div", { class: "sd-banner is-bad", role: "alert" }, icon("alert"), h("span", { text: t("studio.load.failed") }), retry);
}

function drawList({ keepFocus = false } = {}) {
  view.mode = "list";
  view.draft = null;
  view.ui = null;
  setTitle(t("studio.title"));
  if (!$("view-studio")?.hidden) backBtn(true);
  const body = $("view-studio-body");
  const active = keepFocus && document.activeElement?.id;
  $("view-studio")?.classList.remove("sd-editing");
  const waiting = !L.lib.loaded && !L.lib.cached && !L.lib.data.agents.length && !L.lib.info;
  const panel = h("div", { id: "sd-panel", class: "sd-panel", role: "tabpanel", "aria-labelledby": `sd-tab-${view.tab}` });
  if (waiting && view.tab === "agents") panel.append(skeleton());
  else if (view.tab === "agents") panel.append(...agentsPanel());
  else if (view.tab === "cases") panel.append(...casesPanel());
  else if (view.tab === "skills") panel.append(...skillsPanel());
  else panel.append(...serversPanel());
  $("view-studio")?.classList.toggle("sd-has-agents", L.shownAgents().length > 0);
  body.replaceChildren(h("div", { class: "sd-list" }, errorBanner(), h("div", { class: "sd-listhead" }, tabs(), infoLine()), panel));
  // at 360 px the tab bar scrolls: the selected tab is centred in view (« Serveurs MCP » was cut off), as in the API console
  const bar = body.querySelector(".sd-tabs");
  const on = bar?.querySelector('[aria-selected="true"]');
  if (bar && on && bar.scrollWidth > bar.clientWidth) {
    const b = bar.getBoundingClientRect();
    const o = on.getBoundingClientRect();
    bar.scrollLeft += o.left - b.left - (b.width - o.width) / 2;
    // the fade at the right edge says « more »: gone once the last tab is in view
    const end = () => bar.classList.toggle("is-end", bar.scrollLeft + bar.clientWidth >= bar.scrollWidth - 2);
    bar.addEventListener("scroll", end, { passive: true });
    end();
  }
  if (active) $(active)?.focus({ preventScroll: true });
}

function importButton() {
  const input = h("input", { type: "file", accept: ".json,application/json", class: "sr-only", tabindex: "-1", "aria-hidden": "true" });
  const btn = button("btn-quiet sd-btn", "upload", t("studio.import"), () => input.click(), { id: "sd-import" });
  input.addEventListener("change", async () => {
    const file = input.files?.[0];
    input.value = "";
    if (!file || file.size > 400_000) return note(t("studio.import.bad"), "error");
    await busy(btn, async () => {
      try {
        const got = await L.importAgent(JSON.parse(await file.text()));
        note(t("studio.import.done", { name: got.agent.name }), "ok");
        for (const n of got.notes.filter((x) => x.code === "server_connect")) note(t("studio.import.connect", { name: n.name }), "info");
      } catch (e) {
        note(e?.code === "bad_file" || e instanceof SyntaxError ? t("studio.import.bad") : errText(e), "error");
      }
    });
  });
  return [btn, input];
}

function templateCard(tpl, compact = false) {
  const text = tpl ? tpl[lang()] : null;
  const name = text ? text.name : t("studio.tpl.blank");
  const desc = text ? text.description : t("studio.tpl.blank.desc");
  const tools = tpl ? tpl.tools.filter((x) => L.available().includes(x)) : [];
  return h("li", { class: `sd-tpl${compact ? " sd-compact" : ""}` },
    h("button", { class: "sd-tpl-btn", type: "button", "data-template": tpl?.key || "blank", onclick: (e) => fromTemplate(tpl?.key || "blank", e.currentTarget) },
      tpl ? h("span", { class: `sd-tile sd-c-${tpl.color}`, "aria-hidden": "true" }, icon(tools[0] || "spark")) : h("span", { class: "sd-tile sd-tile-ghost", "aria-hidden": "true" }, icon("plus")),
      h("span", { class: "sd-tpl-text" }, h("span", { class: "sd-tpl-name", text: name }), h("span", { class: "sd-tpl-desc", text: desc }),
        tpl && !compact && h("span", { class: "sd-tpl-tools", text: [...new Set(tools.map((x) => D.TOOL_GROUPS.find((g) => g.tools.includes(x))?.key))].filter(Boolean).map((g) => t(`studio.group.${g}`)).join(" · ") }))));
}

/** « Cas complexes »: the agents with a déroulé (GET /api/studio/templates), each with what its steps are
 *  (« 4 étapes · 1 validation · livrable Word »). Shown only where workflows are on. */
function complexRow() {
  if (!L.lib.info?.workflows) return "";
  const list = h("ul", { class: "sd-tpls is-grid sd-complex", "aria-labelledby": "sd-complex-title" });
  const row = h("section", { class: "sd-sub", "aria-labelledby": "sd-complex-title", hidden: true },
    h("h3", { class: "sd-sub-title", id: "sd-complex-title", text: t("studio.wf.tpl.row") }), h("p", { class: "sd-hint", text: t("studio.wf.tpl.row.hint") }), list);
  L.complexTemplates().then((tpls) => {
    if (!tpls.length) return;
    row.hidden = false;
    list.replaceChildren(...tpls.map((tpl) => {
      const tx = tpl[lang()] || tpl.fr;
      const sum = W.summary(tx.workflow);
      const kinds = [...new Set(sum.deliverable.map((k) => t(`studio.wf.kind.${k}`)))].join(" + ");
      const line = sum.checks === 0 ? t("studio.wf.sum.nocheck", { steps: sum.steps, kinds }) : sum.checks === 1 ? t("studio.wf.sum.one", { steps: sum.steps, kinds }) : t("studio.wf.sum", { steps: sum.steps, checks: sum.checks, kinds });
      return h("li", { class: "sd-tpl sd-compact" },
        h("button", { class: "sd-tpl-btn", type: "button", "data-complex": tpl.key, onclick: () => fromComplex(tpl) },
          h("span", { class: `sd-tile sd-c-${tpl.color}`, "aria-hidden": "true" }, icon("branch")),
          h("span", { class: "sd-tpl-text" }, h("span", { class: "sd-tpl-name", text: tx.name }), h("span", { class: "sd-tpl-desc", text: tx.description }),
            h("span", { class: "sd-tpl-tools num", text: line }))));
    }));
  });
  return row;
}

function fromComplex(tpl) {
  const tx = tpl[lang()] || tpl.fr;
  const base = D.emptyAgent(L.lib.info?.default_tools || D.DEFAULT_TOOLS);
  const draft = D.cleanAgent({ ...base, name: tx.name, description: tx.description, instructions: tx.instructions, starters: tx.starters, reflexion: tpl.reflexion, color: tpl.color,
    tools: tpl.tools, workflow: tx.workflow, id: base.id }, L.lib.info?.tools || null);
  view.wfDemo = { ...(view.wfDemo || {}), [draft.id]: tx.demo || [] }; // the template's sample inputs, for « Tester »
  edit(null, draft);
}

const AI_FIELDS = ["name", "description", "instructions", "starters", "reflexion", "tools"];

/** « Décrivez votre agent » (list) or « Améliorer avec Bird » (workspace): one sentence, Bird drafts or changes the
 *  agent (POST /api/studio/draft: the model, validated by the agent schema; never a server or a token). */
function describeForm(where) {
  const list = where === "list";
  const id = list ? "sd-describe" : "sd-refine";
  const input = h("input", { id, class: "sd-describe-input", type: "text", maxlength: "4000", autocomplete: "off", enterkeyhint: "send",
    // a phone: the short hint (the long one was cut at « plus fo… »)
    placeholder: t(list ? "studio.describe.ph" : matchMedia("(max-width: 560px)").matches ? "studio.refine.ph.short" : "studio.refine.ph"), "aria-label": t(list ? "studio.describe.label" : "studio.refine.label") });
  const go = button(`${list ? "btn-primary" : "btn-outline"} btn-small sd-describe-go`, "spark", t(list ? "studio.describe.go" : "studio.refine.go"), null, { type: "submit", id: `${id}-go` });
  return h("form", { class: `sd-describe${list ? "" : " sd-refine"}`, onsubmit: async (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text) return input.focus();
    await busy(go, async () => {
      try {
        const got = await L.draftAgent(text, list ? null : view.draft, lang());
        if (list) fromDescription(got);
        else {
          applyRefine(got);
          input.value = "";
        }
      } catch (err) {
        // the server tried again and still changed nothing: said in the banner, with requests that would
        // (422 « draft_unchanged »: the server's sentence says why; the tries come from what this agent lacks)
        if (!list && ["draft_unchanged", "unchanged", "no_change", "same"].includes(err?.code)) {
          view.ai = { prev: JSON.parse(JSON.stringify(view.draft)), fields: [], source: "model", flagged: false, why: err.code === "draft_unchanged" ? String(err.message || "") : "" };
          banner();
        } else note(errText(err), "error");
      }
    });
  } }, icon("spark"), input, go);
}

function fromDescription(got) {
  const agent = { ...D.cleanAgent({ ...got.agent, id: D.newId("agent") }), color: D.COLORS[Math.floor(Math.random() * D.COLORS.length)] };
  edit(null, agent);
  view.pristine = false; // asked for: a draft at once (a reload keeps it)
  scheduleDraft(0);
  view.ai = { prev: null, fields: AI_FIELDS.filter((f) => f !== "reflexion" || agent.reflexion !== "auto"), source: got.source, flagged: got.flagged };
  banner();
  highlight(view.ai.fields);
}

function applyRefine(got) {
  const prev = JSON.parse(JSON.stringify(view.draft));
  for (const f of AI_FIELDS) view.draft[f] = Array.isArray(got.agent[f]) ? [...got.agent[f]] : got.agent[f];
  const fields = D.changedFields(view.draft, prev).filter((f) => AI_FIELDS.includes(f));
  view.ai = { prev, fields, source: got.source, flagged: got.flagged };
  view.aiHold = true; // the form drawn again is not an edit of the person's
  redrawForm();
  touch();
  view.aiHold = false;
  view.pristine = false; // asked by the person: kept as a draft
  scheduleDraft(0);
  banner();
  highlight(fields);
  $("sd-refine")?.focus({ preventScroll: true }); // the form was drawn again: the focus stays where the person typed
}

function undoAi() {
  const ai = view.ai;
  view.ai = null;
  if (!ai?.prev) return discardNew();
  Object.assign(view.draft, ai.prev);
  redrawForm();
  touch();
  banner();
  $("sd-refine")?.focus();
}

const AI_TARGET = { name: "sd-name", description: "sd-description", instructions: "sd-instructions", starters: "sd-starters", reflexion: "sd-reflexion", tools: "sd-tools" };
function highlight(fields) {
  for (const f of fields) {
    const el = $(AI_TARGET[f]);
    if (!el) continue;
    el.classList.remove("sd-ai");
    void el.offsetWidth;
    el.classList.add("sd-ai");
  }
}

function agentsPanel() {
  const agents = L.shownAgents();
  const drafts = L.orphanDrafts();
  const tpls = TPL.templatesFor(L.lib.info?.tools || null);
  if (!agents.length && !drafts.length)
    return [
      h("div", { class: "sd-hero" }, h("h3", { class: "sd-hero-title", text: t("studio.empty.title") }), h("p", { class: "sd-hero-text", text: t("studio.empty.text") }), describeForm("list")),
      h("ul", { class: "sd-tpls", "aria-label": t("studio.tpl.title") }, ...tpls.map((x) => templateCard(x)), templateCard(null)),
      complexRow(),
      h("div", { class: "sd-bar is-end" }, ...importButton()),
    ];
  const q = view.query.trim().toLowerCase();
  const shown = q ? agents.filter((a) => `${a.name} ${a.description}`.toLowerCase().includes(q)) : agents;
  const search = agents.length >= 6 && h("input", { id: "sd-search", class: "sd-input sd-search", type: "search", placeholder: t("studio.search"), "aria-label": t("studio.search"), value: view.query,
    oninput: (e) => {
      view.query = e.target.value;
      const grid = $("sd-agents");
      if (grid) grid.replaceWith(agentGrid(e.target.value.trim().toLowerCase() ? agents.filter((a) => `${a.name} ${a.description}`.toLowerCase().includes(e.target.value.trim().toLowerCase())) : agents, drafts));
    } });
  // the person's own agents first; « Partir d'un modèle » (a sentence or a template) folded under them, a grid
  const more = h("details", { class: "sd-sub sd-more-tpl", id: "sd-tpl-more", open: view.tplOpen || null, ontoggle: (e) => (view.tplOpen = e.currentTarget.open) },
    h("summary", { class: "sd-more-head" }, h("h3", { class: "sd-sub-title", id: "sd-tpl-title", text: t("studio.tpl.more") }), icon("chevron", "sd-adv-chev")),
    describeForm("list"),
    h("ul", { class: "sd-tpls is-grid", "aria-labelledby": "sd-tpl-title" }, ...tpls.map((x) => templateCard(x, true)), templateCard(null, true)),
    complexRow());
  return [
    h("section", { class: "sd-sub", "aria-labelledby": "sd-mine-title" },
      h("div", { class: "sd-bar" }, h("h3", { class: "sd-sub-title", id: "sd-mine-title", text: t("studio.mine") }), search, ...importButton()),
      agentGrid(shown, q ? [] : drafts)),
    more,
  ];
}

const ago = (ts) => (ts ? D.ago(ts, Date.now(), lang()) : "");

function agentGrid(agents, drafts) {
  const grid = h("ul", { class: "sd-grid", id: "sd-agents", "aria-label": t("studio.tab.agents") },
    h("li", { class: "sd-card sd-card-new" }, h("button", { class: "sd-card-link sd-new", id: "sd-new", type: "button", onclick: () => edit(null) }, h("span", { class: "sd-tile sd-tile-ghost", "aria-hidden": "true" }, icon("plus")), h("span", { text: t("studio.new") }))),
    drafts.map((d) => agentCard(d.agent, { draft: true, at: d.at })),
    agents.map((a) => agentCard(a)));
  return grid;
}

const familiesOf = (a) => D.TOOL_GROUPS.filter((g) => g.tools.some((x) => a.tools.includes(x) && L.available().includes(x))).length;

function agentCard(a, { draft = false, at = 0 } = {}) {
  const c = { ...D.agentCounts(a), families: familiesOf(a) }; // the same unit as the editor's « Outils · n familles »
  const local = !draft && L.getDraft(a.id);
  const meta = [
    draft || local ? t("studio.card.draft") : null,
    t("studio.card.modified", { ago: ago(draft ? at : a.updated_at) || "—" }),
    c.families === 1 ? t("studio.card.family") : t("studio.card.families", { n: c.families }),
    c.skills ? (c.skills === 1 ? t("studio.card.skill") : t("studio.card.skills", { n: c.skills })) : null,
  ].filter(Boolean).join(" · ");
  return h("li", { class: `sd-card${draft ? " is-draft" : ""}`, "data-agent": a.id },
    h("div", { class: "sd-card-top" }, tile(a),
      h("div", { class: "sd-card-text" },
        h("h4", { class: "sd-card-name" }, h("button", { class: "sd-card-link", type: "button", onclick: () => edit(a.id), text: a.name || t("studio.untitled") })),
        a.description && h("p", { class: "sd-card-desc", text: a.description }))),
    a.starters?.filter(Boolean).length > 0 && h("ul", { class: "sd-card-starters", "aria-label": t("studio.f.starters") }, a.starters.filter(Boolean).slice(0, 2).map((s) => h("li", { text: s }))),
    h("div", { class: "sd-card-foot" }, h("p", { class: "sd-card-meta num", text: meta }),
      h("div", { class: "sd-card-actions" },
        !draft && button("btn-outline btn-small", "chat", t("studio.card.use"), () => openChatWith(a.id), { "data-use": a.id }),
        !draft && moreButton(t("studio.more"), (close) => [
          menuItem("copy", t("studio.duplicate"), () => duplicate(a), close, { act: "duplicate" }),
          menuItem("download", t("studio.export"), () => exportIt(a), close, { act: "export" }),
          menuItem("trash", t("studio.delete"), () => removeWithUndo(a), close, { danger: true, act: "delete" }),
        ]),
        draft && moreButton(t("studio.more"), (close) => [
          menuItem("trash", t("studio.draft.delete"), () => removeDraft(a.id), close, { danger: true, act: "delete-draft" }),
        ]))));
}

/** A draft of an agent never published goes (with « Annuler »: written back as it was). */
function removeDraft(id) {
  const kept = L.getDraft(id);
  L.dropDraft(id);
  tests.delete(id);
  drawList();
  $("sd-new")?.focus({ preventScroll: true });
  if (kept) note(t("studio.draft.deleted"), "ok", { ms: 5000, action: { label: t("studio.undo"), run: () => (L.putDraft(kept.agent, kept.base), view.mode === "list" && drawList()) } });
}

async function duplicate(a) {
  const copy = { ...D.cleanAgent(a), id: D.newId("agent"), name: `${a.name} (${t("studio.copy")})`.slice(0, D.LIMITS.name) };
  try {
    await L.saveAgent(copy);
    note(t("studio.duplicated", { name: copy.name }), "ok");
  } catch (e) {
    note(errText(e), "error");
  }
}

// a deletion waits 5 s behind « Annuler », then goes to the storage (page left: at once). Meanwhile the agent is only
// hidden (L.hideAgent: the list and the composer's picker); the stored library keeps it, whatever else is saved.
const pendingDeletes = new Map();
function removeWithUndo(a) {
  L.hideAgent(a.id);
  if (state.conv?.studio === a.id) useAgent(null);
  const finish = () => {
    const p = pendingDeletes.get(a.id);
    if (!p) return;
    pendingDeletes.delete(a.id);
    clearTimeout(p.timer);
    L.removeAgent(a.id, { keepalive: true })
      .catch((e) => note(errText(e), "error"))
      .finally(() => L.hideAgent(a.id, false));
  };
  pendingDeletes.set(a.id, { timer: setTimeout(finish, 5000), finish });
  if (view.mode === "edit" && view.key === a.id) closeEditor();
  else drawList();
  note(t("studio.delete.done.undo", { name: a.name || t("studio.untitled") }), "ok", {
    ms: 5000,
    action: { label: t("studio.undo"), run: () => {
      const p = pendingDeletes.get(a.id);
      if (!p) return;
      clearTimeout(p.timer);
      pendingDeletes.delete(a.id);
      L.hideAgent(a.id, false); // the list redraws itself (onLibrary)
    } },
  });
}
window.addEventListener("pagehide", () => [...pendingDeletes.values()].forEach((p) => p.finish()));

function skillsPanel() {
  const head = h("div", { class: "sd-bar" }, button("btn-primary sd-btn", "plus", t("studio.skill.new"), (e) => skillDialog(null, { trigger: e.currentTarget }), { id: "sd-skill-new" }));
  const skills = L.lib.data.skills;
  if (!skills.length)
    return [h("div", { class: "sd-hero is-small" }, h("span", { class: "sd-hero-mark", "aria-hidden": "true" }, icon("markdown")), h("h3", { class: "sd-hero-title", text: t("studio.skill.empty.title") }),
      h("p", { class: "sd-hero-text", text: t("studio.skill.empty") }),
      h("div", { class: "sd-bar is-center" }, button("btn-primary sd-btn", "plus", t("studio.skill.new"), (e) => skillDialog(null, { trigger: e.currentTarget }), { id: "sd-skill-new" }),
        button("btn-outline sd-btn", "spark", t("studio.skill.example"), (e) => skillDialog(null, { trigger: e.currentTarget, example: true }))))];
  return [
    head,
    h("ul", { class: "sd-rows" }, skills.map((s) => {
      const used = L.lib.data.agents.filter((a) => a.skills.includes(s.id)).length;
      return h("li", { class: "sd-row" },
        h("button", { class: "sd-row-main", type: "button", onclick: (e) => skillDialog(s, { trigger: e.currentTarget }) },
          h("span", { class: "sd-row-icon", "aria-hidden": "true" }, icon("markdown")),
          h("span", { class: "sd-row-text" }, h("span", { class: "sd-row-name", text: D.skillToForm(s).title || s.name }), h("span", { class: "sd-row-desc", text: s.description })),
          h("span", { class: "sd-row-meta num", text: used ? tn("studio.skill.used", used) : t("studio.skill.unused") })));
    })),
  ];
}

/** The Servers tab, as the Skills tab: an empty library is one hero with its call to action inside; the open form
 *  takes the place of the button (one way forward at a time) and carries its own safety line. */
function serversPanel() {
  const offered = libraryOffered();
  if (!offered) view.srv = "mine";
  const pill = (key) => h("button", { class: "sdc-pill", type: "button", id: `sd-srv-${key}`, "aria-pressed": String((view.srv || "mine") === key),
    onclick: () => ((view.srv = key), drawList(), $(`sd-srv-${key}`)?.focus()) }, t(`studio.lib.tab.${key}`));
  const sw = offered && h("div", { class: "sdc-switch", role: "group", "aria-label": t("studio.lib.tab.aria") }, pill("mine"), pill("library"));
  if (offered && view.srv === "library")
    return [sw, libraryHost({ onMine: (srv) => {
      view.srv = "mine";
      drawList();
      ($("sd-lib-servers")?.querySelector(`[data-edit-server="${srv?.id}"]`) || $("sd-srv-mine"))?.focus();
    } })];
  const list = h("div", { class: "sd-servers", id: "sd-lib-servers" });
  const servers = L.lib.data.servers;
  let lead = null; // the bar (or the hero) with « Ajouter un serveur MCP »: away while the form is open
  // an empty tab offers the library first; with servers, the switch above is the way to it (one way, not two)
  const browse = offered && !servers.length && button("btn-primary sd-btn", "search", t("studio.lib.browse"), () => ((view.srv = "library"), drawList(), $("sd-srv-library")?.focus()), { id: "sd-server-browse" });
  const add = button(offered && !servers.length ? "btn-outline sd-btn" : "btn-primary sd-btn", "plus", t(offered ? "studio.lib.by_url" : "studio.server.new"), () => {
    if (list.querySelector(".sd-server.is-new")) return list.querySelector(".sd-server.is-new input")?.focus();
    const card = serverEditor(null, { onDone: () => drawList() });
    lead.hidden = true;
    list.prepend(card);
    card.querySelector("input")?.focus();
  }, { id: "sd-server-new" });
  for (const s of servers) list.append(serverRow(s, list));
  lead = servers.length
    ? h("div", { class: "sd-bar sd-servers-bar" }, add)
    : h("div", { class: "sd-hero is-small" }, h("span", { class: "sd-hero-mark", "aria-hidden": "true" }, icon("tool")),
      h("h3", { class: "sd-hero-title", text: t("studio.server.empty.title") }), h("p", { class: "sd-hero-text", text: t("studio.server.empty") }),
      h("div", { class: "sd-bar is-center" }, browse, add));
  return [sw, lead, list];
}

// ------------------------------------------------------------------ the connector library (studio-connectors.js)

/** Offered by this deployment (BIRD_STUDIO_LIBRARY, /api/studio): otherwise the tab is today's, address only. */
const libraryOffered = () => !!L.lib.info?.connectors;
let connectorsMod = null; // loaded on first need: never with the chat, nor with the Studio's first screen
const connectorsModule = () => import("./studio-connectors.js").then((m) => m.styled.then(() => (connectorsMod = m)));

/** Where the library is drawn: at once when its module is here (focus and search survive a redraw), else after a
 *  short skeleton. ``extra``: {agent?, onChange?, onMine?}. */
function libraryHost(extra = {}) {
  // outside an agent, a connected connector offers its next step: « Utiliser dans un agent »
  const ctx = { busy, note, errText, dialog, onAgent: extra.agent ? null : (server, trigger, about) => useServer(server, trigger, about), ...extra };
  const box = h("div", { class: "sdc-host" });
  if (connectorsMod) box.append(connectorsMod.libraryView(ctx));
  else {
    box.append(skeleton(6));
    const mount = () => connectorsModule().then((m) => box.isConnected && box.replaceChildren(m.libraryView(ctx)), () => {
      const retry = button("btn-outline btn-small", "retry", t("studio.load.retry"), () => busy(retry, mount()));
      box.replaceChildren(h("div", { class: "sd-banner is-bad", role: "alert" }, icon("alert"), h("span", { text: t("studio.err.generic") }), retry));
    });
    mount();
  }
  return box;
}

/** The library opened from an agent (« Avancé », serveurs MCP): a dialog; a connector's sheet adds it to the agent
 *  with the tools chosen there. */
function libraryDialog(trigger) {
  const a = view.draft;
  let added = null;
  const dlg = dialog(t("studio.lib.title"), trigger, libraryHost({ agent: a, onChange: (server) => {
    (view.srvOpen || (view.srvOpen = new Set())).add(server.id);
    redrawBlock("servers");
    added = server.id;
    dlg.close();
  } }));
  // after the dialogs' own focus return: the server just added, its first tool (the block may have been redrawn since)
  dlg.addEventListener("close", () => added && view.ui?.servers.querySelector(`[data-server="${added}"] .sd-tools input:not(:disabled), [data-server="${added}"] [data-edit-server]`)?.focus());
  dlg.classList.add("sd-dialog-wide", "sdc-dialog");
  return dlg;
}

const hostOf = (url) => {
  try {
    return new URL(url).host;
  } catch {
    return url;
  }
};

function serverHead(s, onEdit, { extra = [], used = null } = {}) {
  const facts = [(s.tools || []).length === 1 ? t("studio.server.ntools1") : t("studio.server.ntools", { n: (s.tools || []).length }),
    D.tokenSaved(s) && t("studio.server.token.kept"), used !== null && (used ? tn("studio.server.used", used) : t("studio.server.unused"))].filter(Boolean);
  return h("div", { class: `sd-server-head${extra.length ? " has-acts" : ""}` },
    h("span", { class: "sd-row-icon", "aria-hidden": "true" }, icon("tool")),
    h("span", { class: "sd-row-text" }, h("span", { class: "sd-row-name", text: s.label }),
      h("span", { class: "sd-row-desc" }, h("span", { class: "sd-mono", text: hostOf(s.url) }), ` · ${facts.join(" · ")}`)),
    h("span", { class: "sd-server-acts" }, ...extra, button("btn-quiet btn-small", "edit", t("studio.card.edit"), onEdit, { "data-edit-server": s.id, "aria-label": t("studio.server.edit.aria", { name: s.label }) })));
}

/** A server of « Mes serveurs »: what it is, and the next steps in one tap — « Tester » (a real handshake and
 *  listing, the answer said in plain words under the row) and « Utiliser dans un agent ». */
function serverRow(s, list) {
  const row = h("div", { class: "sd-server", "data-server": s.id });
  const status = h("p", { class: "sd-check-line sd-srv-test", role: "status" });
  const say = (kind, text) => {
    status.className = `sd-check-line sd-srv-test${kind ? ` is-${kind}` : ""}`;
    status.replaceChildren(...(text ? [icon(kind === "ok" ? "check" : kind === "bad" ? "alert" : "info"), h("span", { text })] : []));
  };
  const paint = (srv, focus = null) => {
    const onEdit = () => row.replaceWith(serverEditor(srv, { onDone: () => drawList() }));
    const test = button("btn-quiet btn-small", "retry", t("studio.server.test"), () => busy(test, async () => {
      say("", t("studio.server.test.running", { name: srv.label }));
      try {
        const got = await L.testServer(srv);
        const ok = `${tn("studio.server.test.ok", got.tools.length, { time: D.testTime(got.ms, locale()) })}${got.changed ? ` ${t("studio.server.test.changed")}` : ""}`;
        if (got.changed) paint(got.server, "[data-test-server]"); // the row says the new count; the focus stays on « Tester »
        say("ok", ok);
      } catch (e) {
        say("bad", `${t("studio.server.test.fail")} ${errText(e)}${TOKEN_CODES.includes(e?.code) ? ` ${t("studio.server.test.token")}` : ""}`);
      }
    }), { "data-test-server": srv.id, "aria-label": t("studio.server.test.aria", { name: srv.label }) });
    const use = button("btn-outline btn-small", "spark", t("studio.server.use"), (e) => useServer(srv, e.currentTarget), { "data-use-server": srv.id, "aria-label": t("studio.server.use.aria", { name: srv.label }) });
    row.replaceChildren(serverHead(srv, onEdit, { extra: [test, use], used: D.agentsUsing(L.lib.data, srv.id).length }), status);
    if (focus) row.querySelector(focus)?.focus();
  };
  paint(s);
  return row;
}

/** « Utiliser dans un agent »: with no agent yet, a new one built around the server, ready in « Tester »; otherwise
 *  the choice — a new agent, or one of the person's (the server is linked in its draft, they publish). */
function useServer(s, trigger, about = {}) {
  const agents = L.shownAgents();
  if (!agents.length) return agentWith(s, about);
  let dlg = null;
  const go = (fn) => () => {
    dlg.returnFocus = null;
    dlg.close();
    fn();
  };
  const option = (lead, name, hint, onclick, attrs) => h("li", null, h("button", { class: "sd-use-opt", type: "button", onclick, ...attrs }, lead,
    h("span", { class: "sd-use-text" }, h("span", { class: "sd-use-name", text: name }), hint && h("span", { class: "sd-use-hint", text: hint }))));
  dlg = dialog(t("studio.server.use.title", { name: s.label }), trigger,
    h("p", { class: "sd-hint", text: t("studio.server.use.lead") }),
    h("ul", { class: "sd-use-list" },
      option(h("span", { class: "sd-tile sd-tile-ghost", "aria-hidden": "true" }, icon("plus")), t("studio.server.use.new", { name: s.label }), t("studio.server.use.new.hint"), go(() => agentWith(s, about)), { id: "sd-use-new" }),
      ...agents.map((a) => option(tile(a), a.name || t("studio.untitled"), (a.mcp || []).some((m) => m.server === s.id) ? t("studio.server.use.linked") : a.description, go(() => linkToAgent(a.id, s)), { "data-use-agent": a.id }))));
  dlg.querySelector("#sd-use-new")?.focus();
  return dlg;
}

/** A new agent around one server: named after it, its read-only tools enabled, « Avancé » open on them, « Tester »
 *  beside. Only looked at, it is not a draft (as a template). */
function agentWith(s, about = {}) {
  const draft = D.agentForServer(s, { name: t("studio.server.agent.name", { name: s.label }), description: about.description || "",
    instructions: t("studio.server.agent.instructions", { name: s.label }), tools: L.lib.info?.default_tools || D.DEFAULT_TOOLS });
  edit(null, draft);
  view.ui?.servers?.scrollIntoView({ block: "center" });
  note(t(draft.mcp.length ? "studio.server.agent.ready" : "studio.server.agent.notools", { name: s.label }), draft.mcp.length ? "ok" : "info");
}

/** An existing agent opened with the server linked in its draft (read-only tools checked): the person adjusts, tests
 *  and publishes. */
function linkToAgent(id, s) {
  edit(id);
  if (view.mode !== "edit" || view.key !== id) return;
  linkServer(s);
}

// ------------------------------------------------------------------ the editor: open, close, address

function testFor(id) {
  if (!tests.has(id)) tests.set(id, { agentKey: id, turns: [], busy: false, cid: null, controller: null, sig: "" });
  return tests.get(id);
}

/** Open the workspace on an agent (``id``), a new blank agent (null) or a template's agent (``seed``). */
function edit(id, seed = null) {
  const saved = id ? L.findAgent(id) : null;
  const local = id ? L.getDraft(id) : null;
  if (id && !saved && !local) {
    if (!L.lib.loaded && L.lib.storage === "account") return L.load().then(() => (L.findAgent(id) ? edit(id) : drawList()));
    return drawList();
  }
  if (view.test && view.test.agentKey !== id) view.test.controller?.abort(); // a test answer of another agent stops
  const draft = seed || (local ? local.agent : saved ? D.cleanAgent(saved) : D.emptyAgent(L.lib.info?.default_tools || D.DEFAULT_TOOLS));
  view.mode = "edit";
  view.srvOpen = new Set(); // the library servers unfolded in this agent's « Avancé » (its own ones always are)
  view.draft = draft;
  view.base = saved;
  view.key = draft.id;
  view.tried = false;
  view.resumed = local && saved && D.changedFields(local.agent, saved).length ? local : null;
  // a draft started on an older version than the one published since (another tab, another device)
  view.stale = view.resumed && (local.base || 0) < (saved.version || 0) ? { base: local.base || 0, v: saved.version } : null;
  view.draftBase = view.resumed ? local.base || 0 : saved?.version ?? null;
  view.pristine = !!seed && !local && !saved; // a template only looked at is not a draft (dropPristine)
  view.ai = null;
  view.savedAt = local ? local.at : 0;
  view.test = testFor(draft.id);
  view.pane = "edit";
  drawEditor();
  cx.openLayer("studio-editor", () => leaveEditor(false), `#studio/agent/${draft.id}`);
  // a blank agent starts at its name; a template or an agent at the instructions
  const first = (seed || saved) && draft.name.trim() ? $("sd-instructions") : $("sd-name");
  // a phone keeps its keyboard down for a template (read first); the pane takes the focus
  if (narrow() && seed && draft.name.trim()) view.ui.edit.focus({ preventScroll: true });
  else first?.focus({ preventScroll: true });
}

async function fromTemplate(key, btn) {
  const draft = TPL.templateAgent(key, lang(), L.lib.info?.tools || null);
  let created = null;
  const tpl = TPL.TEMPLATES.find((x) => x.key === key);
  if (tpl?.skill) {
    // the template's skill joins the library once (the same name is reused), then the agent
    await busy(btn, async () => {
      try {
        const text = D.skillFromForm(tpl.skill[lang()]);
        const parsed = D.parseSkill(text).skill;
        const same = L.lib.data.skills.find((s) => s.name === parsed.name);
        const skill = same || (await L.saveSkill({ id: D.newId("skill"), ...parsed }));
        draft.skills = [skill.id];
        created = same ? null : skill.id;
      } catch {
        /* the agent still opens, without the skill */
      }
    });
  }
  edit(null, draft);
  view.tplSkill = created;
}

/** A template opened and left untouched: no draft, and the skill it added to the library goes with it. */
function dropPristine() {
  if (view.mode !== "edit" || !view.pristine || view.base) return;
  clearTimeout(view.draftTimer);
  view.draftTimer = 0;
  L.dropDraft(view.key);
  tests.delete(view.key);
  const skill = view.tplSkill; // view.pristine stays: flushDraft writes nothing for it
  view.tplSkill = null;
  if (skill && !L.lib.data.agents.some((x) => x.skills.includes(skill))) L.removeSkill?.(skill)?.catch?.(() => {});
}

function leaveEditor(byButton = true) {
  dropPristine();
  flushDraft();
  view.test?.controller?.abort();
  if (byButton) cx.closedLayer("studio-editor");
  view.mode = "list";
  drawList();
  $(`sd-agents`)?.querySelector(`[data-agent="${view.key}"] .sd-card-link`)?.focus({ preventScroll: true });
}
const closeEditor = () => leaveEditor(true);

// ------------------------------------------------------------------ the editor: drawn once

function drawEditor() {
  const body = $("view-studio-body");
  const a = view.draft;
  $("view-studio")?.classList.add("sd-editing");
  const ui = (view.ui = { loadedSeen: L.lib.loaded });
  ui.tile = h("button", { id: "sd-ed-tile", class: `sd-tile sd-tile-m sd-c-${a.color} sd-tile-btn`, type: "button", "aria-label": t("studio.f.color"), title: t("studio.f.color"), "aria-haspopup": "dialog", "aria-expanded": "false", text: D.initial(a.name) });
  ui.tileKey = `${D.initial(a.name)}${a.color}`;
  ui.tile.addEventListener("click", () => colorPopover(ui.tile));
  ui.name = h("input", { id: "sd-name", class: "sd-name", type: "text", maxlength: String(D.LIMITS.name), placeholder: t("studio.f.name.ph"), "aria-label": t("studio.f.name"), "aria-describedby": "sd-name-msg", autocomplete: "off", spellcheck: "false" });
  ui.name.value = a.name;
  ui.name.addEventListener("input", () => ((a.name = ui.name.value), touch()));
  ui.name.addEventListener("keydown", (e) => e.key === "Enter" && !e.isComposing && (e.preventDefault(), $("sd-instructions")?.focus()));
  ui.status = h("span", { id: "sd-status", class: "sd-status", role: "status" });
  ui.check = h("span", { class: "sd-saved-check", "aria-hidden": "true" }, icon("check"));
  ui.nameMsg = h("span", { id: "sd-name-msg", class: "sd-name-msg", role: "alert" });
  ui.history = h("button", { class: "sd-linkbtn", id: "sd-history", type: "button", text: t("studio.history"), "aria-haspopup": "dialog", onclick: (e) => versionsDialog(e.currentTarget) });
  ui.save = h("button", { id: "sd-save", class: "btn btn-primary sd-btn sd-publish", type: "button", "aria-keyshortcuts": mac() ? "Meta+S" : "Control+S", title: `${t("studio.publish.title")} (${mod("S")})`, onclick: publish },
    icon("check"), h("span", { class: "btn-label sd-publish-long" }), h("span", { class: "btn-label sd-publish-short", text: t("studio.publish.short") }));
  ui.use = button("btn-outline sd-btn sd-use", "chat", t("studio.use"), useFromEditor, { id: "sd-use", title: t("studio.use") });
  const more = moreButton(t("studio.more"), (close) => [
    // the agent's own colour as the icon (the sparkle is Studio's and « Améliorer avec Bird »'s)
    menuItem(h("span", { class: `sd-swatch sd-c-${view.draft.color || "cobalt"}`, "aria-hidden": "true" }), t("studio.f.color"), () => colorPopover(ui.tile.getClientRects().length ? ui.tile : more), close, { act: "color" }),
    // a draft never published has no copy, export nor history yet: one line says why, rather than three greyed items
    ...(view.base ? [
      menuItem("copy", t("studio.duplicate"), () => duplicate(view.base), close, { act: "duplicate" }),
      menuItem("download", t("studio.export"), () => exportIt(view.base), close, { act: "export" }),
      menuItem("retry", t("studio.versions"), () => versionsDialog(ui.history.getClientRects().length ? ui.history : more), close, { act: "versions" }),
    ] : [h("p", { class: "sd-pop-hint", role: "none", text: t("studio.more.draft") })]),
    menuItem("keyboard", t("studio.keys"), () => keysDialog(more), close, { act: "keys" }),
    menuItem("trash", t("studio.delete"), () => (view.base ? removeWithUndo(view.base) : discardNew()), close, { danger: true, act: "delete" }),
  ], "sd-more");
  ui.heading = h("h2", { class: "sr-only", id: "sd-ed-title" });
  const top = h("header", { class: "sd-top" },
    h("button", { class: "btn btn-quiet btn-icon sd-back", type: "button", "aria-label": t("studio.back"), title: t("studio.back"), onclick: closeEditor }, icon("back")),
    ui.tile,
    h("div", { class: "sd-top-titles" }, ui.heading, ui.name, h("p", { class: "sd-top-status" }, ui.check, ui.status, ui.nameMsg, ui.history)),
    h("div", { class: "sd-top-actions" }, ui.use, ui.save, more));
  ui.paneTabs = paneTabs();
  ui.edit = h("section", { id: "sd-pane-edit", class: "sd-pane sd-pane-edit", role: "tabpanel", "aria-labelledby": "sd-ptab-edit", tabindex: "-1" }, ...form());
  ui.testPane = h("section", { id: "sd-pane-test", class: "sd-pane sd-pane-test", role: "tabpanel", "aria-labelledby": "sd-ptab-test", tabindex: "-1" }, ...tester());
  ui.panes = h("div", { class: `sd-panes is-${view.pane}` }, ui.edit, ui.testPane);
  ui.ws = h("div", { class: "sd-ws", "data-sd-ws": "" }, top, ui.paneTabs, ui.panes); // app.css: one header on a phone
  body.replaceChildren(ui.ws);
  backBtn(false);
  sizeWorkspace();
  refresh();
  paintTests(true);
  banner();
}

function sizeWorkspace() {
  const scroll = $("scroll") || document.documentElement;
  const topOf = Math.max(0, Math.round(scroll.getBoundingClientRect().top));
  document.documentElement.style.setProperty("--sd-top", `${topOf}px`);
}
window.addEventListener("resize", () => view.ui && sizeWorkspace());

function paneTabs() {
  const tab = (p) => h("button", { class: "sd-ptab", type: "button", role: "tab", id: `sd-ptab-${p}`, "aria-controls": `sd-pane-${p}`, "aria-selected": String(view.pane === p), tabindex: view.pane === p ? "0" : "-1",
    "aria-keyshortcuts": p === "edit" ? "Alt+1" : "Alt+2", onclick: () => setPane(p, true) }, icon(p === "edit" ? "edit" : "play"), t(p === "edit" ? "studio.edit.title" : "studio.test.title"));
  const list = h("div", { class: "sd-panes-tabs", role: "tablist", "aria-label": t("studio.test.tabs") }, tab("edit"), tab("test"));
  list.addEventListener("keydown", (e) => {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
    e.preventDefault();
    const p = e.key === "Home" ? "edit" : e.key === "End" ? "test" : view.pane === "edit" ? "test" : "edit";
    setPane(p, true);
  });
  return list;
}

/** Configurer / Tester on a phone: a class and aria-selected, nothing redrawn; each pane keeps its scroll. */
function setPane(p, focusTab = false) {
  const ui = view.ui;
  if (!ui || view.pane === p) return;
  const pane = (q) => (q === "edit" ? ui.edit : ui.log);
  ui.scrolls = { ...(ui.scrolls || {}), [view.pane]: pane(view.pane).scrollTop };
  view.pane = p;
  ui.panes.classList.toggle("is-edit", p === "edit");
  ui.panes.classList.toggle("is-test", p === "test");
  for (const q of ["edit", "test"]) {
    const b = $(`sd-ptab-${q}`);
    setAttr(b, "aria-selected", String(q === p));
    setAttr(b, "tabindex", q === p ? "0" : "-1");
  }
  if (ui.scrolls[p] !== undefined) pane(p).scrollTop = ui.scrolls[p];
  if (focusTab) $(`sd-ptab-${p}`)?.focus();
  if (p === "test" && ui.scrolls.test === undefined) stickBottom(true);
}

function banner() {
  const ui = view.ui;
  if (!ui) return;
  const old = $("sd-banner");
  const r = view.resumed;
  const err = errorBanner();
  const ai = view.ai;
  const st = view.stale;
  if (!r && !err && !ai && !st) return old?.remove();
  const el = st
    ? h("div", { class: "sd-banner sd-warn", id: "sd-banner", role: "alert" }, icon("alert"), h("span", { text: t("studio.draft.stale", { base: st.base, v: st.v }) }),
        button("btn-quiet btn-small sd-keep", "eye", t("studio.draft.stale.diff"), (e) => versionsDialog(e.currentTarget), { id: "sd-stale-diff" }),
        button("btn-quiet btn-small sd-keep", null, t("studio.draft.stale.mine"), keepMine, { id: "sd-stale-mine" }),
        button("btn-outline btn-small", "retry", t("studio.draft.stale.take", { v: st.v }), revertToBase, { id: "sd-stale-take" }))
    : ai && !ai.fields.length && ai.prev
    ? aiSameBanner(ai)
    : ai
    ? h("div", { class: "sd-banner is-ai", id: "sd-banner", role: "status" }, icon("spark"),
        h("span", { text: [ai.fields.length ? t(ai.prev ? "studio.ai.changed" : "studio.ai.done", { fields: ai.fields.map((f) => t(`studio.ai.f.${f}`)).join(", ") }) : t("studio.ai.same"),
          ai.flagged ? t("studio.ai.flagged") : "", ai.source === "script" ? t("studio.ai.script") : ""].filter(Boolean).join(" ") }),
        ai.prev && ai.fields.length > 0 && button("btn-quiet btn-small sd-keep", "eye", t("studio.ai.diff"), (e) => aiDiffDialog(e.currentTarget), { id: "sd-ai-diff", "aria-haspopup": "dialog" }),
        button("btn-quiet btn-small sd-keep", null, t("studio.draft.keep.ai"), () => ((view.ai = null), banner(), $("sd-instructions")?.focus()), { id: "sd-ai-keep" }),
        button("btn-outline btn-small", "retry", t("studio.undo"), undoAi, { id: "sd-ai-undo" }))
    : r
    ? h("div", { class: "sd-banner", id: "sd-banner", role: "status" }, icon("info"), h("span", { text: t("studio.draft.resumed", { ago: ago(r.at) }) }),
        button("btn-quiet btn-small sd-keep", null, t("studio.draft.keep"), () => ((view.resumed = null), banner(), $("sd-instructions")?.focus())),
        button("btn-outline btn-small", "retry", t("studio.draft.revert", { v: view.base?.version || 1 }), revertToBase, { id: "sd-revert" }))
    : Object.assign(err, { id: "sd-banner" });
  if (old) old.replaceWith(el);
  else ui.edit.prepend(el);
}

/** « Améliorer » left the agent as it was: why, in a sentence, and two or three requests that would change it
 *  (from what the agent lacks: studio-data.js refineSuggestions), one tap each. */
function aiSameBanner(ai) {
  const ask = (text) => {
    const input = $("sd-refine");
    if (!input) return;
    input.value = text;
    input.form?.requestSubmit();
  };
  return h("div", { class: "sd-banner is-ai is-same", id: "sd-banner", role: "status" }, icon("info"),
    h("div", { class: "sd-same" },
      h("p", { class: "sd-same-why", text: [ai.why || t("studio.ai.same.why"), ai.flagged ? t("studio.ai.flagged") : "", ai.source === "script" ? t("studio.ai.script") : ""].filter(Boolean).join(" ") }),
      h("ul", { class: "sd-same-tries", "aria-label": t("studio.ai.same.try") }, D.refineSuggestions(view.draft, lang()).map((x) =>
        h("li", null, h("button", { class: "sd-try", type: "button", "data-ai-try": "1", onclick: () => ask(x) }, icon("spark"), h("span", { text: x })))))),
    button("btn-quiet btn-icon btn-small", "cross", t("studio.ai.same.close"), () => ((view.ai = null), banner(), $("sd-refine")?.focus()), { id: "sd-ai-close" }));
}

/** What « Améliorer » changed, before and after, field by field (the instructions as a line diff). */
function aiDiffDialog(trigger) {
  const ai = view.ai;
  if (!ai?.prev) return;
  const label = (f) => t(`studio.f.${f}`);
  const line = (kind, text) => h("div", { class: `sd-diff-line is-${kind}` }, h("span", { class: "sd-diff-op", "aria-hidden": "true", text: kind === "add" ? "+" : kind === "del" ? "−" : " " }),
    h("span", { class: "sr-only", text: kind === "add" ? t("studio.diff.add") : kind === "del" ? t("studio.diff.del") : "" }), h("span", { text: text || " " }));
  const shown = (f, v) => (f === "reflexion" ? (v === "auto" ? t("rf.level.auto") : t(`rf.level.${v}.label`)) : v);
  const blocks = D.aiChanges(ai.prev, view.draft).map((c) => {
    let body;
    if (c.diff) body = c.diff.filter((x) => x.op !== "=" || x.text.trim()).slice(0, 200).map((x) => line(x.op === "+" ? "add" : x.op === "-" ? "del" : "same", x.text));
    else if (c.field === "tools")
      body = [...c.toolsAdded.map((x) => line("add", toolLabel(x))), ...c.toolsRemoved.map((x) => line("del", toolLabel(x)))];
    else if (c.added) body = [...c.added.map((x) => line("add", x)), ...c.removed.map((x) => line("del", x))];
    else body = [c.before && line("del", shown(c.field, c.before)), line("add", shown(c.field, c.after))].filter(Boolean);
    return h("section", { class: "sd-ai-block" }, h("h3", { class: "sd-ai-field", text: label(c.field) }), h("div", { class: "sd-diff" }, ...body));
  });
  dialog(t("studio.ai.diff.title"), trigger, h("p", { class: "sd-hint", text: t("studio.ai.diff.lead") }), ...blocks).classList.add("sd-dialog-wide");
}

/** « Garder mon brouillon »: the person has seen the newer version; their draft is published over it knowingly. */
function keepMine() {
  view.stale = null;
  view.draftBase = view.base?.version ?? null;
  banner();
  $("sd-instructions")?.focus();
}

function revertToBase() {
  if (!view.base) return;
  Object.assign(view.draft, D.cleanAgent(view.base));
  L.dropDraft(view.key);
  view.resumed = null;
  view.stale = null;
  view.draftBase = view.base.version;
  view.savedAt = 0;
  redrawForm();
  banner();
  $("sd-instructions")?.focus();
}

function discardNew() {
  view.pristine = true;
  dropPristine();
  L.dropDraft(view.key);
  tests.delete(view.key);
  clearTimeout(view.draftTimer);
  view.draftTimer = 0;
  closeEditor();
}

/** The form again from the draft (after « Revenir à la version », a restore): the panes and the Tester stay. */
function redrawForm() {
  const ui = view.ui;
  if (!ui) return;
  const top = ui.edit.scrollTop;
  ui.name.value = view.draft.name;
  ui.edit.replaceChildren(...form());
  ui.edit.scrollTop = top;
  refresh();
}

// ------------------------------------------------------------------ the form

function section(id, title, hint, ...children) {
  return h("section", { class: "sd-sec", "aria-labelledby": id }, h("div", { class: "sd-sec-head" }, h("h3", { class: "sd-sec-title", id, text: title }), hint && h("p", { class: "sd-hint", text: hint })), ...children);
}

const fieldSizing = typeof CSS !== "undefined" && CSS.supports?.("field-sizing", "content");

/** A labelled field. ``oneLine``: a text that grows on two lines or more while it stays one paragraph (Enter and
 *  pasted line breaks become spaces), so a 200-character description is read whole while edited. */
function textField(id, label, value, max, onInput, { multiline = false, oneLine = false, placeholder = "", rows = 8, hint = "", labelHidden = false } = {}) {
  const counter = h("span", { class: "sd-count num", id: `${id}-count`, hidden: true });
  const msg = h("p", { class: "sd-field-msg", id: `${id}-msg` });
  const control = h(multiline ? "textarea" : "input", { id, class: `sd-input${multiline ? " sd-auto" : ""}`, ...(multiline ? { rows } : { type: "text" }), maxlength: String(max), placeholder,
    "aria-describedby": [hint && `${id}-hint`, `${id}-msg`, `${id}-count`].filter(Boolean).join(" ") });
  control.value = value || "";
  const maxText = max.toLocaleString(locale());
  const near = Math.floor(max * 0.8);
  let shown = false;
  const count = () => {
    const n = control.value.length;
    const show = n >= near;
    if (show !== shown) ((shown = show), (counter.hidden = !show));
    if (show) {
      setText(counter, t("studio.f.count", { n: n.toLocaleString(locale()), max: maxText }));
      counter.classList.toggle("is-near", n > max * 0.95);
    }
  };
  const grow = () => {
    if (!multiline || fieldSizing) return;
    control.style.blockSize = "auto";
    control.style.blockSize = `${Math.min(control.scrollHeight + 2, 640)}px`;
  };
  if (oneLine) {
    control.classList.add("sd-oneline");
    control.addEventListener("keydown", (e) => e.key === "Enter" && !e.isComposing && e.preventDefault());
    control.addEventListener("input", () => {
      if (!/[\r\n]/.test(control.value)) return;
      const at = control.selectionStart;
      control.value = control.value.replace(/\s*[\r\n]+\s*/g, " ");
      control.setSelectionRange(at, at);
    });
  }
  control.addEventListener("input", () => (onInput(control.value), count(), grow(), touch()));
  control.addEventListener("blur", () => view.tried && showProblems(false));
  count();
  requestAnimationFrame(grow);
  return h("div", { class: "sd-field", "data-field": id.replace(/^sd-/, "") },
    h("div", { class: "sd-label-row" }, h("label", { for: id, class: labelHidden ? "sr-only" : "sd-label", text: label }), counter),
    control, hint && h("p", { class: "sd-hint", id: `${id}-hint`, text: hint }), msg);
}

function form() {
  const a = view.draft;
  const ui = view.ui;
  ui.starters = h("div", { class: "sd-starters", id: "sd-starters" });
  drawStarters();
  ui.tools = toolsBlock();
  ui.toolsTitle = h("h3", { class: "sd-sec-title", id: "sd-s-tools" });
  ui.skills = h("div", { class: "sd-checks", id: "sd-skills" });
  ui.servers = h("div", { class: "sd-servers", id: "sd-servers" });
  redrawBlock("skills", null, false); // drawn, not edited: no draft for that
  redrawBlock("servers", null, false);
  ui.advSummary = h("span", { class: "sd-adv-sum num", id: "sd-adv-sum" });
  // only the reasoning level stays folded: sources, skills and servers are what an agent is made of (audit 14)
  ui.adv = h("details", { class: "sd-adv", id: "sd-adv" },
    h("summary", { class: "sd-adv-head" }, h("span", { class: "sd-adv-title", text: t("studio.adv") }), ui.advSummary, icon("chevron", "sd-adv-chev")),
    h("div", { class: "sd-adv-body" },
      section("sd-s-reflexion", t("studio.f.reflexion"), t("studio.f.reflexion.hint"), reflexionControl())));
  ui.sources = sourcesSection({ draft: () => view.draft, touch, note, busy, popover });
  ui.skillsTitle = h("h3", { class: "sd-sec-title", id: "sd-s-skills" });
  ui.serversTitle = h("h3", { class: "sd-sec-title", id: "sd-s-servers" });
  const sec = (titleEl, hint, body) => h("section", { class: "sd-sec", "aria-labelledby": titleEl.id }, h("div", { class: "sd-sec-head" }, titleEl, h("p", { class: "sd-hint", text: hint })), body);
  return [
    describeForm("edit"),
    textField("sd-description", t("studio.f.description"), a.description, D.LIMITS.description, (v) => (a.description = v), { multiline: true, oneLine: true, rows: 2, placeholder: t("studio.f.description.ph") }),
    textField("sd-instructions", t("studio.f.instructions"), a.instructions, D.LIMITS.instructions, (v) => (a.instructions = v),
      { multiline: true, rows: 8, placeholder: t("studio.f.instructions.ph"), hint: t("studio.f.instructions.hint") }),
    wfSection(),
    section("sd-s-starters", t("studio.f.starters"), t("studio.f.starters.hint"), ui.starters),
    ui.sources.el,
    h("section", { class: "sd-sec", "aria-labelledby": "sd-s-tools" }, h("div", { class: "sd-sec-head" }, ui.toolsTitle, h("p", { class: "sd-hint", text: t("studio.f.tools.hint") })), ui.tools),
    sec(ui.skillsTitle, t("studio.f.skills.hint"), ui.skills),
    sec(ui.serversTitle, t("studio.f.servers.hint"), ui.servers),
    ui.adv,
  ];
}

// ------------------------------------------------------------------ « Déroulé » (docs/STUDIO_WORKFLOWS.md § 4)

let wfModule = null;
const loadWf = () => (wfModule ||= import("./studio-workflow.js"));
const wfOn = (a = view.draft) => !!(L.lib.info?.workflows || a?.workflow);
/** The agent's tools a step may use: its built-in tools and its enabled MCP tools (mcp:<server>:<tool>). */
const wfTools = (a) => [...(a?.tools || []), ...(a?.mcp || []).flatMap((m) => (m.tools || []).map((x) => `mcp:${m.server}:${x}`))];
const wfProblems = (a) => (a?.workflow ? W.checkWorkflow(a.workflow, wfTools(a)).problems : []);

/** The « Déroulé » section: hidden while workflows are off on this service and the agent has none; its editor is
 *  loaded on demand (studio-workflow.js). */
function wfSection() {
  const ui = view.ui;
  ui.wfTitle = h("h3", { class: "sd-sec-title", id: "sd-s-wf", text: t("studio.wf.title") });
  ui.wfHost = h("div", { class: "sd-wf-host" }, h("p", { class: "sd-hint", text: t("studio.wf.hint") }));
  ui.wfApi = null;
  ui.wfSec = h("section", { class: "sd-sec", id: "sd-wf-sec", "aria-labelledby": "sd-s-wf", hidden: wfOn() ? null : true }, h("div", { class: "sd-sec-head" }, ui.wfTitle), ui.wfHost);
  mountWf(ui);
  return ui.wfSec;
}

function mountWf(ui) {
  if (!wfOn() || ui.wfApi || ui.wfLoading) return;
  ui.wfLoading = true;
  loadWf().then((m) => {
    ui.wfLoading = false;
    if (view.ui !== ui) return;
    ui.wfSec.hidden = false;
    ui.wfApi = m.mountWorkflow({ draft: () => view.draft, tools: () => wfTools(view.draft), hasSources: () => (view.draft.knowledge || []).length > 0, changed: touch, lang, narrow });
    ui.wfHost.replaceChildren(ui.wfApi.el);
  }, () => (ui.wfLoading = false));
}

function drawStarters(focusIndex = -1) {
  const a = view.draft;
  const box = view.ui.starters;
  box.replaceChildren(
    ...a.starters.map((s, i) => {
      const input = h("input", { class: "sd-chip-input", type: "text", maxlength: String(D.LIMITS.starter), placeholder: t("studio.f.starter.ph"), "aria-label": `${t("studio.f.starter")} ${i + 1}` });
      input.value = s;
      input.addEventListener("input", () => ((a.starters[i] = input.value), touch()));
      input.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !e.isComposing) (e.preventDefault(), addStarter());
        if (e.key === "Backspace" && !input.value) (e.preventDefault(), removeStarter(i));
      });
      return h("div", { class: "sd-chip sd-starter-row" }, input,
        h("button", { class: "sd-chip-x", type: "button", "aria-label": t("studio.f.starter.remove", { n: i + 1 }), title: t("studio.f.starter.remove", { n: i + 1 }), onclick: () => removeStarter(i) }, icon("cross")));
    }),
    a.starters.length < D.LIMITS.starters ? h("button", { class: "sd-chip sd-chip-add sd-add", type: "button", onclick: addStarter }, icon("plus"), h("span", { text: t("studio.f.starter.add") })) : "",
  ); // four starters: no « Ajouter » (a bare `false` was drawn as the word « false »)
  if (focusIndex >= 0) box.querySelectorAll(".sd-chip-input")[focusIndex]?.focus();
}
function addStarter() {
  const a = view.draft;
  if (a.starters.length >= D.LIMITS.starters) return;
  a.starters.push("");
  drawStarters(a.starters.length - 1);
  touch();
}
function removeStarter(i) {
  const a = view.draft;
  a.starters.splice(i, 1);
  drawStarters(Math.max(0, Math.min(i, a.starters.length - 1)));
  if (!a.starters.length) view.ui.starters.querySelector(".sd-chip-add")?.focus();
  touch();
}

function colorPopover(trigger) {
  const a = view.draft;
  popover(trigger, (close) => h("div", { class: "sd-colors", role: "radiogroup", "aria-label": t("studio.f.color") },
    D.COLORS.map((c) => h("button", { class: `sd-swatch sd-c-${c}`, type: "button", role: "radio", tabindex: "-1", "aria-checked": String(a.color === c), "aria-label": t(`studio.color.${c}`), title: t(`studio.color.${c}`),
      onclick: () => ((a.color = c), touch(), close()) }))), { cls: "sd-pop-colors", role: "dialog", label: t("studio.f.color") });
}

function reflexionControl() {
  const a = view.draft;
  const group = h("div", { class: "sd-seg", role: "radiogroup", "aria-label": t("studio.f.reflexion"), id: "sd-reflexion" });
  const paint = () => {
    for (const b of group.children) {
      const on = b.dataset.level === a.reflexion;
      setAttr(b, "aria-checked", String(on));
      setAttr(b, "tabindex", on ? "0" : "-1");
    }
  };
  for (const k of D.REFLEXION)
    group.append(h("button", { class: "sd-seg-opt", type: "button", role: "radio", "data-level": k, title: `${t(`rf.level.${k}`)} · ${t(`rf.level.${k}.label`)}`,
      onclick: () => ((a.reflexion = k), paint(), touch()) }, k === "auto" ? icon("spark") : birdIcon(k), h("span", { text: k === "auto" ? t("rf.level.auto") : t(`rf.level.${k}.label`) })));
  group.addEventListener("keydown", (e) => {
    const i = D.REFLEXION.indexOf(a.reflexion);
    const next = { ArrowRight: i + 1, ArrowDown: i + 1, ArrowLeft: i - 1, ArrowUp: i - 1, Home: 0, End: D.REFLEXION.length - 1 }[e.key];
    if (next === undefined) return;
    e.preventDefault();
    a.reflexion = D.REFLEXION[(next + D.REFLEXION.length) % D.REFLEXION.length];
    paint();
    group.querySelector(`[data-level="${a.reflexion}"]`)?.focus();
    touch();
  });
  paint();
  return group;
}

/** A switch (app.css .switch): role=switch, its whole row is the label. */
function sw(id, on, labelledby) {
  return h("button", { id, class: "switch", type: "button", role: "switch", "aria-checked": String(on), "aria-labelledby": labelledby }, h("span", { class: "switch-track", "aria-hidden": "true" }, h("span", { class: "switch-thumb" })));
}

function toolsBlock() {
  const a = view.draft;
  const avail = L.available();
  const grid = h("ul", { class: "sd-groups", id: "sd-tools" });
  for (const g of D.TOOL_GROUPS) {
    const tools = g.tools.filter((x) => avail.includes(x));
    if (!tools.length) continue;
    const on = tools.some((x) => a.tools.includes(x));
    const s = sw(`sd-sw-${g.key}`, on, `sd-g-${g.key}`);
    const row = h("li", { class: `sd-group${on ? " is-on" : ""}` },
      h("span", { class: "sd-group-icon", "aria-hidden": "true" }, icon(tools[0])),
      h("span", { class: "sd-group-text" }, h("span", { class: "sd-group-name", id: `sd-g-${g.key}`, text: t(`studio.group.${g.key}`) }),
        h("span", { class: "sd-group-tools", text: tools.map(toolLabel).join(" · ") })), s);
    const toggle = () => {
      const next = s.getAttribute("aria-checked") !== "true";
      s.setAttribute("aria-checked", String(next));
      row.classList.toggle("is-on", next);
      a.tools = next ? [...new Set([...a.tools, ...tools])] : a.tools.filter((x) => !tools.includes(x));
      touch();
    };
    s.addEventListener("click", (e) => (e.stopPropagation(), toggle()));
    row.addEventListener("click", () => (toggle(), s.focus({ preventScroll: true })));
    grid.append(row);
  }
  return grid;
}

function redrawBlock(which, focusSel = null, person = true) {
  const ui = view.ui;
  if (!ui) return;
  if (which === "skills") ui.skills.replaceChildren(...skillsBlock());
  else ui.servers.replaceChildren(...serversBlock());
  if (focusSel) (ui[which].querySelector(focusSel) || ui[which].querySelector(".sd-add"))?.focus();
  if (person) touch();
  else if (!view.raf) view.raf = requestAnimationFrame(refresh);
}

function skillsBlock() {
  const a = view.draft;
  const out = [];
  const skills = L.lib.data.skills;
  if (!skills.length) out.push(h("p", { class: "sd-none", text: t("studio.f.skills.none") }));
  for (const s of skills) {
    const id = `sd-k-${s.id}`;
    const box = h("input", { type: "checkbox", id, checked: a.skills.includes(s.id), disabled: !a.skills.includes(s.id) && a.skills.length >= D.LIMITS.skillsPerAgent });
    box.addEventListener("change", () => {
      a.skills = box.checked ? [...a.skills, s.id] : a.skills.filter((x) => x !== s.id);
      touch();
    });
    out.push(h("div", { class: "sd-check-row" }, h("label", { class: "sd-check", for: id }, box, h("span", { class: "sd-check-text" }, h("span", { class: "sd-check-name", text: D.skillToForm(s).title || s.name }), h("span", { class: "sd-check-desc", text: s.description }))),
      button("btn-quiet btn-icon btn-small", "edit", t("studio.skill.edit"), (e) => skillDialog(s, { attach: true, trigger: e.currentTarget }))));
  }
  out.push(button("btn-quiet btn-small sd-add", "plus", t("studio.f.skills.add"), (e) => skillDialog(null, { attach: true, trigger: e.currentTarget }), { id: "sd-skill-add" }));
  return out;
}

function serversBlock() {
  const a = view.draft;
  const out = [];
  const count = h("p", { class: "sd-count num", id: "sd-mcp-count" });
  const setCount = () => {
    const n = D.enabledMcpTools(a);
    setText(count, t("studio.f.mcp.count", { n, max: D.LIMITS.mcpTools }));
    count.classList.toggle("is-near", n >= D.LIMITS.mcpTools);
  };
  // the servers this agent uses (or just added) unfold with their tools; the rest of the library is one line each,
  // « Ajouter » (as GPT builder shows only the Actions of the GPT at hand)
  const open = view.srvOpen || (view.srvOpen = new Set());
  const others = [];
  for (const s of L.lib.data.servers) {
    if (!a.mcp.some((m) => m.server === s.id) && !open.has(s.id)) {
      others.push(s);
      continue;
    }
    const card = h("div", { class: "sd-server", "data-server": s.id });
    const edit = () => {
      const ed = serverEditor(s, { agent: a, onDone: (focus) => redrawBlock("servers", focus) });
      card.replaceWith(ed);
      ed.querySelector("input")?.focus();
    };
    card.append(serverHead(s, edit));
    if (!(s.tools || []).length) card.append(h("p", { class: "sd-hint", text: t("studio.server.need_connect") }));
    card.append(toolChecks(s, a, setCount));
    out.push(card);
  }
  setCount();
  if (out.length) out.push(count);
  if (others.length)
    out.push(h("ul", { class: "sd-srv-others", "aria-label": t("studio.server.library") }, others.map((s) =>
      h("li", { class: "sd-srv-row", "data-server": s.id },
        h("span", { class: "sd-row-icon", "aria-hidden": "true" }, icon("tool")),
        h("span", { class: "sd-row-text" }, h("span", { class: "sd-row-name", text: s.label }),
          h("span", { class: "sd-row-desc" }, h("span", { class: "sd-mono", text: hostOf(s.url) }), ` · ${(s.tools || []).length === 1 ? t("studio.server.ntools1") : t("studio.server.ntools", { n: (s.tools || []).length })}`)),
        button("btn-outline btn-small", "plus", t("studio.server.link"), () => linkServer(s), { "data-link-server": s.id, "aria-label": t("studio.server.link.aria", { name: s.label }) })))));
  const add = button("btn-quiet btn-small sd-add", "plus", t("studio.f.servers.add"), () => {
    if (view.ui.servers.querySelector(".sd-server.is-new")) return view.ui.servers.querySelector(".sd-server.is-new input")?.focus();
    const ed = serverEditor(null, { agent: a, onDone: (focus) => redrawBlock("servers", focus) });
    add.before(ed);
    ed.querySelector("input")?.focus();
  }, { id: "sd-server-add" });
  out.push(add);
  if (libraryOffered()) out.push(button("btn-quiet btn-small sd-add", "search", t("studio.lib.open"), (e) => libraryDialog(e.currentTarget), { id: "sd-server-lib" }));
  return out;
}

/** A library server added to the agent in one click: its read-only tools checked (up to the agent's room), its card
 *  unfolded so the person sees and adjusts them. */
function linkServer(s) {
  const a = view.draft;
  if (!a.mcp.some((m) => m.server === s.id)) {
    const names = D.defaultPicks(s, a);
    if (names.length) a.mcp.push({ server: s.id, tools: names });
  }
  (view.srvOpen || (view.srvOpen = new Set())).add(s.id);
  redrawBlock("servers", `[data-server="${s.id}"] .sd-tools input, [data-server="${s.id}"] [data-edit-server]`);
}

/** An agent's checkboxes for a server's tools (badge « lecture » or « demande votre accord »). */
function toolChecks(s, a, setCount, picked = null) {
  const list = h("ul", { class: "sd-tools" });
  const link = () => a.mcp.find((m) => m.server === s.id);
  for (const tool of s.tools || []) {
    const id = `sd-t-${s.id}-${tool.name}`.replace(/[^\w-]/g, "_");
    const on = picked ? picked.has(tool.name) : !!link()?.tools.includes(tool.name);
    const chk = h("input", { type: "checkbox", id, checked: on, "data-tool": tool.name, disabled: !tool.supported || (!on && !picked && D.enabledMcpTools(a) >= D.LIMITS.mcpTools) });
    if (!tool.supported) chk.dataset.unsupported = "1";
    chk.addEventListener("change", () => {
      if (picked) {
        if (chk.checked) picked.add(tool.name);
        else picked.delete(tool.name);
        setCount?.();
        return;
      }
      let m = link();
      if (!m) a.mcp.push((m = { server: s.id, tools: [] }));
      m.tools = chk.checked ? [...new Set([...m.tools, tool.name])] : m.tools.filter((x) => x !== tool.name);
      if (!m.tools.length) a.mcp = a.mcp.filter((x) => x !== m);
      setCount?.();
      for (const other of view.ui.servers.querySelectorAll(".sd-tools input")) if (!other.checked) other.disabled = other.dataset.unsupported === "1" || D.enabledMcpTools(a) >= D.LIMITS.mcpTools;
      touch();
    });
    list.append(h("li", null, h("label", { class: "sd-check", for: id }, chk, h("span", { class: "sd-check-text" },
      h("span", { class: "sd-check-name" }, tool.title || tool.name, toolBadge(tool)),
      tool.description && h("span", { class: "sd-check-desc", text: tool.description }), toolWarn(tool)))));
  }
  return list;
}

/** A server, edited in place (no dialog): one URL field, connection on paste or blur, the token asked only when the
 *  server says so (401), its tools checkable at once when opened from an agent (read-only ones pre-checked up to the
 *  limit, write tools left to the person: they ask before each use). The server side is unchanged: SSRF guard,
 *  sealing, the /mcp/connect rate limit. */
function serverEditor(server, { agent = null, onDone = () => {} } = {}) {
  const s = server ? { ...server, auth: { ...(server.auth || { kind: "none" }) } } : { id: D.newId("srv"), label: "", url: "", auth: { kind: "none" }, tools: [] };
  let listed = server ? s.tools || [] : null;
  let sealed = null;
  let lastUrl = server ? s.url : "";
  let needToken = s.auth.kind !== "none";
  let dup = null; // a new server whose address is already in the library: that one is used, never a second card
  const picked = new Set(agent ? (agent.mcp.find((m) => m.server === s.id)?.tools || []) : []);
  const card = h("div", { class: `sd-server sd-srv-open${server ? "" : " is-new"}`, "data-server": s.id, "data-esc-own": "" });
  const url = h("input", { id: "sd-srv-url", class: "sd-input sd-mono", type: "url", inputmode: "url", placeholder: t("studio.server.url.ph"), maxlength: "500", autocomplete: "off", spellcheck: "false", "aria-describedby": "sd-srv-msg" });
  url.value = s.url;
  const label = h("input", { id: "sd-srv-label", class: "sd-input", type: "text", placeholder: t("studio.server.label.ph"), maxlength: "40" });
  label.value = s.label;
  const saved = server && D.tokenSaved(server);
  const token = h("input", { id: "sd-srv-token", class: "sd-input sd-mono", type: "password", autocomplete: "off", maxlength: "4096", placeholder: saved ? t("studio.server.token.saved") : "" });
  const header = h("input", { id: "sd-srv-header", class: "sd-input sd-mono", type: "text", maxlength: "40", autocomplete: "off" });
  header.value = s.auth.header || "";
  const tokenHint = h("p", { class: "sd-hint", text: t("studio.server.token.hint") });
  const tokenField = h("div", { class: "sd-field", hidden: !needToken },
    h("label", { for: "sd-srv-token", class: "sd-label", text: saved ? t("studio.server.token.replace") : t("studio.server.token") }), token,
    tokenHint);
  // where the token goes: « Authorization: Bearer » (most servers) or a header of the server's choosing (X-Api-Key…)
  const headerField = h("div", { class: "sd-field", hidden: s.auth.kind !== "header" },
    h("label", { for: "sd-srv-header", class: "sd-label", text: t("studio.server.header") }), header,
    h("p", { class: "sd-hint", text: t("studio.server.header.hint") }));
  header.placeholder = "X-Api-Key";
  const authKind = (kind) => h("label", { class: "sd-auth-opt" },
    h("input", { type: "radio", name: "sd-srv-auth", value: kind, checked: (s.auth.kind === "header") === (kind === "header") || null }),
    h("span", { text: t(`studio.server.auth.${kind}`) }));
  const authChoice = h("div", { class: "sd-auth", role: "radiogroup", "aria-label": t("studio.server.auth") }, authKind("bearer"), authKind("header"));
  authChoice.addEventListener("change", (e) => {
    const kind = e.target?.value === "header" ? "header" : "bearer";
    s.auth = { ...s.auth, kind };
    headerField.hidden = kind !== "header";
    if (kind === "header") header.focus();
  });
  tokenField.insertBefore(authChoice, tokenHint);
  header.addEventListener("input", () => header.setAttribute("aria-invalid", header.value.trim() && !D.headerNameOk(header.value) ? "true" : "false"));
  const msg = h("p", { class: "sd-check-line", id: "sd-srv-msg", role: "status" });
  const tools = h("div", { class: "sd-listing" });
  const connectBtn = button("btn-outline btn-small", "retry", t("studio.server.connect"), () => connect(true), { id: "sd-srv-connect" });
  const saveBtn = button("btn-primary btn-small", "check", "", () => saveIt(), { id: "sd-srv-save" });
  const saveLabel = () => {
    if (dup) {
      setText(saveBtn.querySelector(".btn-label"), agent ? t("studio.server.use_existing") : t("studio.server.show_existing"));
      saveBtn.disabled = false;
      return;
    }
    const n = picked.size;
    setText(saveBtn.querySelector(".btn-label"), agent ? t("studio.server.add_to_agent", { n }) : t("studio.server.save"));
    saveBtn.disabled = !listed || (agent && D.enabledMcpTools({ mcp: agent.mcp.filter((m) => m.server !== s.id) }) + n > D.LIMITS.mcpTools);
  };
  const say = (kind, text) => {
    msg.className = `sd-check-line${kind ? ` is-${kind}` : ""}`;
    msg.replaceChildren(...(text ? [icon(kind === "ok" ? "check" : kind === "bad" ? "alert" : "info"), h("span", { text })] : []));
  };
  const current = () => {
    const kind = s.auth.kind === "header" ? "header" : needToken || token.value.trim() ? "bearer" : "none";
    return { ...s, url: url.value.trim(), label: label.value.trim() || hostOf(url.value.trim()).slice(0, 40),
      auth: { kind, ...(kind === "header" ? { header: header.value.trim() } : {}), ...(s.auth.sealed && !token.value ? { sealed: s.auth.sealed } : {}) } };
  };
  const drawTools = () => {
    if (!listed) return tools.replaceChildren();
    if (agent && !server) {
      // pre-checked: read-only tools, up to the agent's room
      let room = D.LIMITS.mcpTools - D.enabledMcpTools({ mcp: agent.mcp.filter((m) => m.server !== s.id) });
      if (!picked.size) for (const x of listed) if (x.supported && x.read_only && room > 0) (picked.add(x.name), (room -= 1));
    }
    tools.replaceChildren(h("p", { class: "sd-label", text: t("studio.server.tools") }),
      agent ? toolChecks({ ...s, tools: listed }, agent, saveLabel, picked) : h("ul", { class: "sd-tools sd-tools-read" }, listed.map((x) => h("li", null, h("span", { class: "sd-check-name" }, x.title || x.name, toolBadge(x)),
        x.description && h("span", { class: "sd-check-desc", text: x.description }), toolWarn(x)))));
    saveLabel();
  };
  const valid = (v) => /^https?:\/\/[^\s/]+\.?[^\s]*$/i.test(v);
  let timer = 0;
  async function connect(manual = false) {
    const v = url.value.trim();
    clearTimeout(timer);
    if (!valid(v)) return manual ? say("bad", t("studio.err.bad_url")) : undefined;
    if (s.auth.kind === "header" && !D.headerNameOk(header.value)) {
      if (manual) (say("bad", t("studio.err.bad_header")), header.focus());
      return undefined;
    }
    if (!manual && v === lastUrl) return undefined; // the same address again: only « Connecter » (or Enter) retries
    lastUrl = v;
    dup = server ? null : D.findServerByUrl(L.lib.data.servers, v);
    if (dup) {
      listed = null;
      drawTools();
      say("info", t("studio.server.exists", { name: dup.label }));
      saveLabel(); // « Utiliser ce serveur »
      return undefined;
    }
    say("", t("studio.server.connecting"));
    return busy(connectBtn, async () => {
      try {
        const got = await L.connect(current(), token.value.trim() || null);
        listed = got.tools || [];
        sealed = got.sealed || null;
        if (!label.value.trim() && got.server?.name) label.value = got.server.name.slice(0, 40);
        say("ok", t("studio.server.connected", { name: got.server?.name || label.value || hostOf(v), n: listed.length }));
        drawTools();
      } catch (e) {
        listed = server ? listed : null;
        if (e?.code === "unauthorized" || e?.code === "token_required" || e?.code === "token_lost") {
          needToken = true;
          tokenField.hidden = false;
          say("info", e.code === "token_lost" ? t("studio.err.token_lost") : token.value ? t("studio.err.unauthorized") : t("studio.server.needs_token"));
          token.focus();
        } else say("bad", errText(e));
        drawTools();
        saveLabel();
      }
    });
  }
  url.addEventListener("input", () => {
    clearTimeout(timer);
    // the address changed away from the library's server: « Utiliser ce serveur » no longer applies
    if (dup && D.serverKey(url.value.trim()) !== D.serverKey(dup.url)) {
      dup = null;
      lastUrl = "";
      say("", "");
      saveLabel();
    }
    timer = setTimeout(() => connect(false), 700);
  });
  url.addEventListener("paste", () => setTimeout(() => connect(false), 0));
  url.addEventListener("blur", () => (clearTimeout(timer), connect(false)));
  url.addEventListener("keydown", (e) => e.key === "Enter" && !e.isComposing && (e.preventDefault(), connect(true)));
  token.addEventListener("keydown", (e) => e.key === "Enter" && !e.isComposing && (e.preventDefault(), connect(true)));
  function reuse(found) {
    token.value = "";
    if (agent) {
      if (!agent.mcp.some((m) => m.server === found.id)) {
        const names = D.defaultPicks(found, agent);
        if (names.length) agent.mcp.push({ server: found.id, tools: names });
      }
      (view.srvOpen || (view.srvOpen = new Set())).add(found.id);
    }
    setText($("sd-test-status"), t("studio.server.exists", { name: found.label }));
    onDone(`[data-server="${found.id}"] [data-edit-server]`);
  }
  async function saveIt() {
    if (!server) dup = D.findServerByUrl(L.lib.data.servers, url.value.trim()); // the address as it is now, never a stale match
    if (dup) return reuse(dup);
    await busy(saveBtn, async () => {
      try {
        if (!listed) await connect(true);
        if (!listed) return;
        const typed = token.value.trim() || null;
        const got = await L.saveServer({ ...current(), tools: listed }, typed, sealed);
        token.value = ""; // the token leaves the page: only « •••• enregistré » from now on
        if (agent) {
          agent.mcp = agent.mcp.filter((m) => m.server !== got.id);
          const names = [...picked].filter((n) => listed.some((x) => x.name === n && x.supported));
          if (names.length) agent.mcp.push({ server: got.id, tools: names });
        }
        setText($("sd-test-status"), t("studio.server.added", { name: got.label })); // the card says it; no toast over the composer
        onDone(`[data-server="${got.id}"] [data-edit-server]`);
      } catch (e) {
        say("bad", errText(e));
      }
    });
  }
  const cancel = button("btn-quiet btn-small", null, t("studio.cancel"), () => (token.value = "", onDone(server ? `[data-server="${s.id}"] [data-edit-server]` : null)));
  const del = server && button("btn-quiet btn-small sd-danger-quiet", "trash", t("studio.server.delete"), async (e) => {
    await busy(e.currentTarget, async () => {
      try {
        await L.removeServer(server.id);
        if (view.draft) view.draft.mcp = view.draft.mcp.filter((m) => m.server !== server.id);
        note(t("studio.server.deleted"), "ok");
        onDone(null);
      } catch (err) {
        say("bad", errText(err));
      }
    });
  });
  card.append(
    h("div", { class: "sd-field" }, h("label", { for: "sd-srv-url", class: "sd-label", text: t("studio.server.url") }), h("div", { class: "sd-inline" }, url, connectBtn)),
    msg, tokenField, headerField,
    h("div", { class: "sd-field" }, h("label", { for: "sd-srv-label", class: "sd-label", text: t("studio.server.label") }), label),
    tools,
    h("p", { class: "sd-safety is-small" }, icon("shield"), h("span", { text: t(agent ? "studio.server.safety.short" : "studio.server.safety") })),
    h("div", { class: "sd-server-actions" }, del, h("span", { class: "sd-grow" }), cancel, saveBtn));
  card.addEventListener("keydown", (e) => e.key === "Escape" && (e.stopPropagation(), cancel.click()));
  drawTools();
  saveLabel();
  return card;
}

// ------------------------------------------------------------------ live state: status, problems, autosave

function touch() {
  if (!view.ui) return;
  if (view.ai && !view.aiHold) {
    view.ai = null;
    banner();
  }
  if (!view.aiHold) view.pristine = false; // the person changed something: a draft from now on
  if (!view.raf) view.raf = requestAnimationFrame(refresh);
  scheduleDraft();
}

/** Once per frame at most: the tile, the status, the publish button, the problems, the counts. Each setter writes
 *  only what changed (typing a letter changes the counter at most). */
function refresh() {
  view.raf = 0;
  const ui = view.ui;
  if (!ui) return;
  const a = view.draft;
  view.changes = D.changedFields(a, view.base);
  view.dirty = !view.base || view.changes.length > 0;
  view.problems = [...D.agentProblems(a), ...wfProblems(a).map((p) => ({ field: "workflow", code: p.code, path: p.path }))];
  const key = `${D.initial(a.name)}${a.color}`;
  if (ui.tileKey !== key) {
    ui.tileKey = key;
    ui.tile.textContent = D.initial(a.name);
    ui.tile.className = `sd-tile sd-tile-m sd-c-${a.color} sd-tile-btn`;
  }
  paintStatus();
  const shownName = a.name.trim() || t("studio.untitled");
  setTitle(`${shownName} · ${t("studio.title")}`);
  setText(ui.heading, t("studio.ed.title", { name: shownName }));
  const next = (view.base?.version || 0) + 1;
  setText(ui.save.querySelector(".sd-publish-long"), view.dirty ? t("studio.publish", { v: next }) : t("studio.published.btn"));
  setAttr(ui.save, "aria-disabled", String(!view.dirty));
  ui.save.classList.toggle("is-clean", !view.dirty);
  if (ui.history && ui.history.hidden !== !view.base) ui.history.hidden = !view.base;
  const n = familiesOf(a);
  setText(ui.toolsTitle, n === 1 ? t("studio.f.tools.on1") : n ? t("studio.f.tools.on", { n }) : t("studio.f.tools"));
  setText(ui.advSummary, a.reflexion === "auto" ? t("rf.level.auto") : t(`rf.level.${a.reflexion}.label`));
  // what the agent is made of, said in each title (« Compétences · 1 », « Serveurs MCP · 3 outils »)
  setText(ui.skillsTitle, a.skills.length ? t("studio.f.skills.on", { n: a.skills.length }) : t("studio.f.skills"));
  const mcpN = D.enabledMcpTools(a);
  setText(ui.serversTitle, mcpN ? (mcpN === 1 ? t("studio.f.servers.on1") : t("studio.f.servers.on", { n: mcpN })) : t("studio.f.servers"));
  if (ui.wfTitle) {
    const n = a.workflow?.steps?.length || 0;
    setText(ui.wfTitle, n === 1 ? t("studio.wf.title.on1") : n ? t("studio.wf.title.on", { n }) : t("studio.wf.title"));
    if (wfOn(a)) mountWf(ui);
  }
  if (view.tried) showProblems(false);
  paintEmpty();
  paintStale();
}

function paintStatus() {
  const ui = view.ui;
  let text;
  if (!view.dirty) text = t("studio.published", { v: view.base?.version || 1 });
  else if (view.savedAt && view.draftOk !== false) text = t("studio.draft.saved", { ago: ago(view.savedAt) });
  else if (view.draftOk === false) text = t("studio.unsaved");
  else text = view.base ? t("studio.unsaved.edits") : t("studio.draft.new");
  setText(ui.status, text);
  ui.status.closest(".sd-top-status")?.classList.toggle("is-clean", !view.dirty);
}
setInterval(() => view.ui && view.dirty && view.savedAt && paintStatus(), 10_000);

const FIELD_OF = { name: "sd-name", description: "sd-description", instructions: "sd-instructions", skills: "sd-skill-add", mcp: "sd-server-add" };

/** Inline problems: aria-invalid on the field, its message under it (the name's in the top bar). */
function showProblems(focusFirst) {
  const ui = view.ui;
  if (!ui) return; // a blur after the workspace was left (Back during a publish)
  const by = Object.fromEntries((view.problems || []).map((p) => [p.field, p]));
  for (const [field, id] of Object.entries(FIELD_OF)) {
    const el = $(id);
    if (!el) continue;
    const p = by[field];
    if (["name", "description", "instructions"].includes(field)) {
      setAttr(el, "aria-invalid", p ? "true" : "false");
      const msg = field === "name" ? ui.nameMsg : $(`${id}-msg`);
      setText(msg, p ? t(field === "name" && p.code === "required" ? "studio.problem.name" : `studio.problem.${p.code}`) : "");
    }
  }
  if (focusFirst && view.problems?.length) {
    const p = view.problems[0];
    if (p.field === "workflow") view.ui.wfApi?.focusFirst();
    else $(FIELD_OF[p.field])?.focus();
  }
}

// a draft is written 600 ms after the last change (both storages: a draft never leaves the browser)
function scheduleDraft(ms = 600) {
  clearTimeout(view.draftTimer);
  view.draftTimer = setTimeout(flushDraft, ms);
}
function flushDraft() {
  clearTimeout(view.draftTimer);
  view.draftTimer = 0;
  if (!view.draft || view.mode !== "edit" || view.pristine) return; // a template only looked at is no draft
  const differs = !view.base || D.changedFields(view.draft, view.base).length > 0;
  if (!differs) {
    L.dropDraft(view.key);
    view.draftOk = true;
    return;
  }
  const empty = !view.base && !view.draft.name.trim() && !view.draft.instructions.trim() && !view.draft.description.trim();
  if (empty) return;
  view.draftOk = L.putDraft(view.draft, view.base?.version || 0);
  if (view.draftOk) {
    view.savedAt = Date.now();
    view.ui?.check.classList.remove("is-pop");
  }
  if (view.ui) paintStatus();
}
window.addEventListener("beforeunload", (e) => {
  if (view.draftTimer) flushDraft(); // a pending draft is written now: nothing to ask
  if (view.mode === "edit" && view.dirty && view.draftOk === false) e.preventDefault(); // the browser cannot keep it
});

// ------------------------------------------------------------------ publish, use, export

function nameFromInstructions(text) {
  const line = String(text || "").split("\n").map((x) => x.replace(/^[#>*\-\d.\s]+/, "").trim()).find(Boolean) || "";
  if (!line) return "";
  const words = line.replace(/[.:;!?].*$/, "").split(/\s+/);
  let out = "";
  for (const w of words) if (`${out} ${w}`.trim().length <= 40) out = `${out} ${w}`.trim();
  return out.charAt(0).toUpperCase() + out.slice(1);
}

async function publish() {
  const ui = view.ui;
  if (!ui) return null;
  const a = view.draft;
  if (!a.name.trim() && a.instructions.trim()) {
    a.name = nameFromInstructions(a.instructions);
    ui.name.value = a.name;
  }
  refresh();
  view.tried = true;
  if (view.problems.length) {
    showProblems(true);
    return null;
  }
  if (!view.dirty) return view.base;
  if (view.stale) {
    note(t("studio.err.version_conflict"), "error");
    $("sd-banner")?.querySelector("button")?.focus();
    return null;
  }
  const snap = JSON.parse(JSON.stringify(a));
  return busy(ui.save, async () => {
    try {
      const saved = await L.saveAgent(snap, view.base ? view.draftBase ?? view.base.version : null);
      view.base = saved;
      view.draftBase = saved.version;
      view.resumed = null;
      banner();
      const later = D.changedFields(view.draft, snap).length > 0; // typed during the save: kept, still a draft
      if (later) L.putDraft(view.draft, saved.version);
      else L.dropDraft(saved.id);
      view.test.agentKey = saved.id;
      refresh();
      ui.check.classList.remove("is-pop");
      void ui.check.offsetWidth;
      ui.check.classList.add("is-pop");
      $("sd-test-status") && setText($("sd-test-status"), t("studio.published", { v: saved.version }));
      return saved;
    } catch (e) {
      if (e?.code === "version_conflict") await conflict();
      note(errText(e), "error");
      return null;
    }
  });
}

/** A newer version was published elsewhere: the library is read again, the draft kept, the choice offered. */
async function conflict() {
  const from = view.draftBase ?? view.base?.version ?? 0;
  await L.load({ force: true }).catch(() => {});
  const saved = L.findAgent(view.key);
  if (!view.ui || !saved) return;
  view.base = saved;
  view.stale = { base: from, v: saved.version };
  refresh();
  banner();
}

/** « Utiliser dans le chat »: published first when there is something to publish. */
async function useFromEditor() {
  const saved = view.dirty || !view.base ? await publish() : view.base;
  if (!saved) return;
  flushDraft();
  view.test?.controller?.abort();
  cx.closedLayer("studio-editor");
  view.mode = "list";
  openChatWith(saved.id);
}

function exportIt(agent) {
  const data = D.exportAgent(L.lib.data, agent);
  download(`${D.slugify(agent.name || "agent") || "agent"}.bird-agent.json`, "application/json", JSON.stringify(data, null, 2));
}

// ------------------------------------------------------------------ dialogs (skills, versions, keys)

function dialog(title, trigger, ...content) {
  const dlg = h("dialog", { class: "modal sd-dialog", "aria-labelledby": "sd-dlg-title" });
  const close = () => dlg.close();
  dlg.append(h("div", { class: "modal-body" },
    h("div", { class: "modal-head" }, h("h2", { id: "sd-dlg-title", text: title }), button("btn-quiet btn-icon", "cross", t("studio.close"), close)),
    ...content));
  dlg.addEventListener("close", () => {
    dlg.remove();
    const back = dlg.returnFocus === undefined ? trigger : dlg.returnFocus;
    if (back?.isConnected && back.getClientRects().length) back.focus();
    else if (view.ui) view.ui.save.focus();
  });
  document.body.append(dlg);
  dlg.showModal();
  return dlg;
}

function versionLine(parts) {
  return parts.map((p) => {
    if (p.code === "tools") {
      const on = p.on.map((g) => `+${t(`studio.group.${g}`)}`);
      const off = p.off.map((g) => `−${t(`studio.group.${g}`)}`);
      return t("studio.ch.tools", { list: [...on, ...off].join(", ") || "±" });
    }
    if (p.n !== undefined) return tn(`studio.ch.${p.code}`, p.n, { n: p.n > 0 ? `+${p.n}` : String(p.n) });
    return t(`studio.ch.${p.code}`);
  }).join(" · ");
}

function versionsDialog(trigger) {
  if (!view.base) return;
  const id = view.base.id;
  const list = h("ol", { class: "sd-versions", "aria-busy": "true" }, Array.from({ length: 3 }, () => h("li", { class: "sd-version is-ghost" }, h("span", { class: "sd-ghost-line" }))));
  const dlg = dialog(t("studio.versions"), trigger, list);
  dlg.classList.add("sd-dialog-wide");
  const exact = new Intl.DateTimeFormat(locale(), { dateStyle: "medium", timeStyle: "short" });
  L.versions(id).then((items) => {
    list.removeAttribute("aria-busy");
    if (!items.length) return list.replaceChildren(h("li", { class: "sd-none", text: t("studio.versions.none") }));
    list.replaceChildren(...items.map((v, i) => {
      const prev = items[i + 1];
      const current = v.version === view.base.version;
      const summary = v.spec ? versionLine(D.versionSummary(prev?.spec || null, v.spec)) : v.name || "";
      const diffBox = h("div", { class: "sd-diff", hidden: true });
      const showDiff = button("btn-quiet btn-small", "eye", t("studio.version.diff"), () => {
        if (diffBox.hidden && !diffBox.childElementCount)
          diffBox.append(...D.lineDiff(view.draft.instructions, v.spec?.instructions || "").filter((x) => x.op !== "=" || x.text.trim()).slice(0, 200)
            .map((x) => h("div", { class: `sd-diff-line is-${x.op === "+" ? "add" : x.op === "-" ? "del" : "same"}` }, h("span", { class: "sd-diff-op", "aria-hidden": "true", text: x.op === "=" ? " " : x.op }),
              h("span", { class: "sr-only", text: x.op === "+" ? t("studio.diff.add") : x.op === "-" ? t("studio.diff.del") : "" }), h("span", { text: x.text || " " }))));
        diffBox.hidden = !diffBox.hidden;
      });
      return h("li", { class: "sd-version" },
        h("div", { class: "sd-version-row" },
          h("span", { class: "sd-version-text" }, h("span", { class: "sd-version-n", text: t("studio.version", { v: v.version }) }),
            h("span", { class: "sd-hint num", text: `${v.at ? exact.format(new Date(v.at)) : ""}` }),
            summary && h("span", { class: "sd-version-sum", text: summary })),
          current ? h("span", { class: "sd-badge", text: t("studio.version.current") }) : h("span", { class: "sd-version-actions" }, v.spec && showDiff,
            button("btn-outline btn-small", "retry", t("studio.version.restore"), (e) => restoreVersion(v.version, e.currentTarget, dlg), { "data-restore": String(v.version) }))),
        diffBox);
    }));
  }).catch((e) => list.replaceChildren(h("li", { class: "sd-check-line is-bad", role: "alert" }, icon("alert"), h("span", { text: errText(e) }))));
}

async function restoreVersion(version, btn, dlg) {
  const before = view.base.version;
  const id = view.base.id;
  // unpublished edits are never lost to a restore: « Annuler » brings them back as the draft they were
  const unsaved = view.dirty ? { agent: JSON.parse(JSON.stringify(view.draft)), base: view.draftBase ?? before } : null;
  await busy(btn, async () => {
    try {
      const got = await L.restore(id, version);
      applyRestored(got);
      dlg?.close();
      note(t("studio.version.restored.undo", { v: version }), "ok", {
        ms: 10000,
        action: { label: t("studio.undo"), run: async () => {
          try {
            applyRestored(await L.restore(id, before));
            if (unsaved && view.mode === "edit" && view.key === id) {
              Object.assign(view.draft, unsaved.agent);
              view.draftBase = view.base.version;
              L.putDraft(view.draft, view.base.version);
              redrawForm();
              note(t("studio.restore.kept"), "ok");
            }
          } catch (e) {
            note(errText(e), "error");
          }
        } },
      });
    } catch (e) {
      note(errText(e), "error");
    }
  });
}

function applyRestored(got) {
  if (view.mode !== "edit" || view.key !== got.id) return;
  view.base = got;
  view.draftBase = got.version;
  Object.assign(view.draft, D.cleanAgent(got));
  L.dropDraft(got.id);
  view.resumed = null;
  view.stale = null;
  redrawForm();
  banner();
}

function keysDialog(trigger) {
  const row = (keys, label) => h("li", null, h("kbd", { text: keys }), h("span", { text: label }));
  dialog(t("studio.keys"), trigger, h("ul", { class: "sd-keys" },
    row(mod("S"), t("studio.keys.publish")), row(mod("↵"), t("studio.keys.test")), row(`${mac() ? "⌘" : "Ctrl+"}⇧K`, t("studio.keys.clear")),
    row("Alt+1 / Alt+2", t("studio.keys.panes")), row("Esc", t("studio.keys.close"))));
}

function skillDialog(skill, { attach = false, trigger = null, example = false } = {}) {
  const startForm = skill ? D.skillToForm(skill) : example ? TPL.TEMPLATES[0].skill[lang()] : { title: "", when: "", method: "" };
  const title = h("input", { id: "sd-skill-title", class: "sd-input", type: "text", maxlength: "64", placeholder: t("studio.skill.f.title.ph") });
  const when = h("textarea", { id: "sd-skill-when", class: "sd-input sd-auto", rows: 2, maxlength: "1024", placeholder: t("studio.skill.f.when.ph") });
  const method = h("textarea", { id: "sd-skill-method", class: "sd-input sd-auto", rows: 8, placeholder: t("studio.skill.f.method.ph") });
  title.value = startForm.title;
  when.value = startForm.when;
  method.value = startForm.method;
  const area = h("textarea", { id: "sd-skill-text", class: "sd-input sd-mono sd-skill-text", rows: 14, spellcheck: "false", "aria-describedby": "sd-skill-hint sd-skill-check" });
  area.value = skill ? D.skillText(skill) : D.skillFromForm(startForm);
  let mode = "form";
  // nothing is wrong before the person has typed (audit 9): a new, empty form says what it needs, in grey
  let typed = !!skill || example;
  const check = h("p", { id: "sd-skill-check", class: "sd-check-line", role: "status" });
  const text = () => (mode === "form" ? D.skillFromForm({ title: title.value, when: when.value, method: method.value }) : area.value);
  // the form speaks of its own fields (« Quand l'utiliser », « Méthode »); the SKILL.md tab of the file's
  const FORM_CODE = { no_name: "studio.skill.form.title", bad_name: "studio.skill.form.title", no_description: "studio.skill.form.when",
    long_description: "studio.skill.form.when.long", empty_body: "studio.skill.form.method" };
  const why = (code) => t(mode === "form" && FORM_CODE[code] ? FORM_CODE[code] : `studio.skill.${code}`);
  const paint = () => {
    const got = D.parseSkill(text());
    saveBtn.disabled = !got.ok;
    if (!got.ok && !typed) {
      check.className = "sd-check-line";
      check.replaceChildren(icon("info"), h("span", { text: t("studio.skill.form.start") }));
      return;
    }
    check.className = `sd-check-line ${got.ok ? "is-ok" : "is-bad"}`;
    check.replaceChildren(icon(got.ok ? "check" : "alert"), h("span", { text: got.ok ? t("studio.skill.valid", { name: got.skill.name, size: kb(got.skill.size) }) : why(got.code) }));
  };
  const saveBtn = button("btn-primary", "check", t("studio.skill.save"), async () => {
    await busy(saveBtn, async () => {
      const got = await L.checkSkill(text(), lang());
      if (!got.ok) return paint();
      try {
        const saved = await L.saveSkill({ id: skill?.id || D.newId("skill"), ...got.skill });
        if (attach && view.draft && !view.draft.skills.includes(saved.id) && view.draft.skills.length < D.LIMITS.skillsPerAgent) view.draft.skills.push(saved.id);
        setText($("sd-test-status"), t("studio.skill.saved", { name: saved.name })); // the list says it
        if (view.mode === "edit") {
          dlg.returnFocus = null;
          dlg.close();
          redrawBlock("skills", `#sd-k-${saved.id}`);
        } else {
          dlg.close();
          drawList();
        }
      } catch (e) {
        const key = `studio.skill.${e?.code}`;
        check.className = "sd-check-line is-bad";
        check.replaceChildren(icon("alert"), h("span", { text: t(key) !== key ? t(key) : errText(e) }));
      }
    });
  }, { id: "sd-skill-save" });
  for (const el of [title, when, method, area]) el.addEventListener("input", () => ((typed = true), paint()));
  const file = h("input", { type: "file", accept: ".md,.markdown,text/markdown,text/plain", class: "sr-only", tabindex: "-1", "aria-hidden": "true" });
  const loadFile = async (f) => {
    if (!f) return;
    if (f.size > D.LIMITS.skillBytes * 2) return (check.textContent = t("studio.skill.too_large"));
    area.value = await f.text();
    typed = true;
    setMode("file");
    paint();
  };
  file.addEventListener("change", () => (loadFile(file.files?.[0]), (file.value = "")));
  const formBox = h("div", { class: "sd-skill-form", id: "sd-skill-form", role: "tabpanel", "aria-labelledby": "sd-sk-tab-form" },
    h("div", { class: "sd-field" }, h("label", { for: "sd-skill-title", class: "sd-label", text: t("studio.skill.f.title") }), title),
    h("div", { class: "sd-field" }, h("label", { for: "sd-skill-when", class: "sd-label", text: t("studio.skill.f.when") }), when, h("p", { class: "sd-hint", text: t("studio.skill.f.when.hint") })),
    h("div", { class: "sd-field" }, h("label", { for: "sd-skill-method", class: "sd-label", text: t("studio.skill.f.method") }), method));
  const fileBox = h("div", { class: "sd-field", id: "sd-skill-file", role: "tabpanel", "aria-labelledby": "sd-sk-tab-file", hidden: true },
    h("div", { class: "sd-label-row" }, h("label", { for: "sd-skill-text", class: "sd-label", text: t("studio.skill.text") }), button("btn-quiet btn-small", "upload", t("studio.skill.upload"), () => file.click())),
    area, file, h("p", { class: "sd-hint", id: "sd-skill-hint", text: t("studio.skill.hint") }));
  const tabBtn = (m, label) => h("button", { class: "sd-ptab", type: "button", role: "tab", id: `sd-sk-tab-${m}`, "aria-controls": m === "form" ? "sd-skill-form" : "sd-skill-file", "aria-selected": String(mode === m), tabindex: mode === m ? "0" : "-1", onclick: () => setMode(m, true) }, label);
  const skTabs = h("div", { class: "sd-panes-tabs is-always", role: "tablist", "aria-label": t("studio.skill.text") }, tabBtn("form", t("studio.skill.tab.form")), tabBtn("file", t("studio.skill.tab.file")));
  skTabs.addEventListener("keydown", (e) => ["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key) && (e.preventDefault(), setMode(mode === "form" ? "file" : "form", true)));
  function setMode(m, focus = false) {
    if (m === mode) return;
    if (m === "file") area.value = text();
    else {
      const got = D.parseSkill(area.value);
      if (got.ok) Object.assign(startForm, D.skillToForm(got.skill)), (title.value = startForm.title), (when.value = startForm.when), (method.value = startForm.method);
    }
    mode = m;
    formBox.hidden = m !== "form";
    fileBox.hidden = m !== "file";
    for (const b of skTabs.children) (b.setAttribute("aria-selected", String(b.id === `sd-sk-tab-${m}`)), b.setAttribute("tabindex", b.id === `sd-sk-tab-${m}` ? "0" : "-1"));
    if (focus) $(`sd-sk-tab-${m}`)?.focus();
    paint();
  }
  const dlg = dialog(skill ? t("studio.skill.edit") : t("studio.skill.new"), trigger, skTabs, formBox, fileBox, check,
    h("div", { class: "modal-actions" },
      skill && button("btn-quiet sd-danger-quiet", "trash", t("studio.skill.delete"), async (e) => {
        await busy(e.currentTarget, async () => {
          try {
            await L.removeSkill(skill.id);
            if (view.draft) view.draft.skills = view.draft.skills.filter((x) => x !== skill.id);
            note(t("studio.skill.deleted"), "ok");
            dlg.returnFocus = null;
            dlg.close();
            if (view.mode === "edit") redrawBlock("skills", ".sd-add");
            else drawList();
          } catch (err) {
            note(errText(err), "error");
          }
        });
      }),
      saveBtn));
  dlg.classList.add("sd-dialog-wide");
  dlg.addEventListener("dragover", (e) => (e.preventDefault(), dlg.classList.add("sd-drop")));
  dlg.addEventListener("dragleave", () => dlg.classList.remove("sd-drop"));
  dlg.addEventListener("drop", (e) => (e.preventDefault(), dlg.classList.remove("sd-drop"), loadFile(e.dataTransfer?.files?.[0])));
  paint();
  title.focus();
}

// ------------------------------------------------------------------ « Tester »: one node per turn, painted per frame

function tester() {
  const ui = view.ui;
  ui.input = h("textarea", { id: "sd-test-input", class: "sd-test-input", rows: 1, placeholder: t("studio.test.ph"), "aria-label": t("studio.test.ph"), maxlength: "24000",
    "aria-keyshortcuts": "Enter" });
  ui.input.value = view.test.unsent || "";
  ui.input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing && !e.ctrlKey && !e.metaKey) {
      e.preventDefault();
      send();
    }
  });
  ui.input.addEventListener("input", () => {
    view.test.unsent = ui.input.value;
    if (!fieldSizing) {
      ui.input.style.blockSize = "auto";
      ui.input.style.blockSize = `${Math.min(ui.input.scrollHeight, 160)}px`;
    }
  });
  ui.sendBtn = h("button", { id: "sd-test-send", class: "btn btn-primary btn-icon sd-test-send", type: "submit", "aria-label": t("studio.test.send"), title: t("studio.test.send") }, icon("send"));
  ui.log = h("div", { id: "sd-test-log", class: "sd-test-log", role: "log", "aria-label": t("studio.test.log"), tabindex: "0" });
  ui.log.addEventListener("scroll", () => {
    const near = nearBottom();
    if (near !== !ui.jump.hidden) return;
    ui.jump.hidden = near;
  }, { passive: true });
  ui.jump = h("button", { class: "sd-jump", id: "sd-test-jump", type: "button", hidden: true, onclick: () => stickBottom(true) }, icon("down"), h("span", { text: t("studio.test.latest") }));
  ui.stale = h("button", { class: "sd-stale", id: "sd-test-stale", type: "button", hidden: true, onclick: rerunLast }, icon("retry"), h("span", { text: t("studio.test.stale") }));
  ui.testStatus = h("p", { class: "sr-only", id: "sd-test-status", "aria-live": "polite" });
  const reset = button("btn-quiet btn-icon btn-small", "trash", t("studio.test.reset"), clearTest, { id: "sd-test-reset", "aria-keyshortcuts": mac() ? "Meta+Shift+K" : "Control+Shift+K", title: `${t("studio.test.reset")} (${mac() ? "⌘" : "Ctrl+"}⇧K)` });
  return [
    h("div", { class: "sd-test-head" }, h("h3", { class: "sr-only", text: t("studio.test.title") }), h("span", { class: "sd-test-label", text: t("studio.test.preview") }), reset),
    h("div", { class: "sd-test-body" }, ui.log, ui.jump),
    ui.testStatus,
    ui.stale,
    h("form", { class: "sd-test-form", onsubmit: (e) => (e.preventDefault(), view.test.busy ? stop() : send()) }, ui.input, ui.sendBtn),
  ];
}

const nearBottom = () => {
  const log = view.ui?.log;
  return !log || log.scrollHeight - log.scrollTop - log.clientHeight < 40;
};
function stickBottom(force = false) {
  const ui = view.ui;
  if (!ui) return;
  if (force || ui.stuck !== false) ui.log.scrollTop = ui.log.scrollHeight;
  ui.jump.hidden = true;
}

function clearTest() {
  view.test.controller?.abort();
  const fresh = { agentKey: view.key, turns: [], busy: false, cid: null, controller: null, sig: "", unsent: view.ui?.input.value || "" };
  tests.set(view.key, fresh);
  view.test = fresh;
  paintTests(true);
  view.ui?.input.focus();
}

function stop() {
  view.test.controller?.abort();
}

/** Every turn's node (once), the empty state, the send / stop button. ``rebuild``: a new log (workspace drawn). */
function paintTests(rebuild = false) {
  const ui = view.ui;
  if (!ui) return;
  const tt = view.test;
  if (rebuild) {
    ui.log.replaceChildren();
    ui.emptyKey = "";
    for (const turn of tt.turns) turn.el = null;
  }
  if (!tt.turns.length) paintEmpty(true);
  else {
    ui.log.querySelector(".sd-test-empty")?.remove();
    ui.emptyKey = "";
    for (const turn of tt.turns) paintTurn(turn);
    stickBottom(true);
  }
  paintBusy();
}

function paintBusy() {
  const ui = view.ui;
  if (!ui) return;
  const on = !!view.test.busy;
  if (ui.sendBtn.classList.contains("is-stop") === on) return;
  ui.sendBtn.classList.toggle("is-stop", on);
  ui.sendBtn.replaceChildren(icon(on ? "stop" : "send"));
  const label = on ? t("studio.test.stop") : t("studio.test.send");
  ui.sendBtn.setAttribute("aria-label", label);
  ui.sendBtn.title = on ? label : `${label} (↵ · ${mod("↵")})`;
}

/** The empty Tester: the agent's tile, one line, its starters first. Rebuilt only when they change. */
function paintEmpty(force = false) {
  const ui = view.ui;
  if (!ui || view.test.turns.length) return;
  const a = view.draft;
  const starters = a.starters.map((s) => s.trim()).filter(Boolean);
  const runnable = !!(a.workflow && L.lib.info?.workflows && !wfProblems(a).length);
  const key = JSON.stringify([D.initial(a.name), a.color, starters, runnable && a.workflow, !!wfMod]);
  if (!force && ui.emptyKey === key) return;
  ui.emptyKey = key;
  const launch = runnable && launchFor(a);
  const box = h("div", { class: "sd-test-empty" }, launch || "",
    starters.length > 0 && h("ul", { class: "sd-hello-starters sd-test-starters" }, starters.map((s) => h("li", null, h("button", { class: "sd-starter", type: "button", onclick: () => (view.ui?.input.focus({ preventScroll: true }), send(s)) }, h("span", { text: s }), icon("send"))))),
    h("p", { class: "sd-test-hint" }, tile(a, "sd-tile-s"), h("span", { text: t("studio.test.empty") })));
  const old = ui.log.querySelector(".sd-test-empty");
  if (old) old.replaceWith(box);
  else ui.log.replaceChildren(box);
}

let wfMod = null; // the loaded editor module (launch card), once loadWf resolved
function launchFor(a) {
  if (!wfMod) {
    loadWf().then((m) => ((wfMod = m), paintEmpty(true)));
    return null;
  }
  return wfMod.launchCard(a, { demo: (view.wfDemo || {})[a.id] || [], start: startWorkflow });
}

/** « Lancer le déroulé »: a user turn, then the chat request with ``workflow: {start}`` (and the files dropped). */
function startWorkflow(field, attachments = []) {
  if (view.test.busy) return;
  if (narrow() && view.pane !== "test") setPane("test");
  const turn = { role: "user", content: t("studio.wf.run") };
  view.test.turns.push(turn);
  view.ui?.log.querySelector(".sd-test-empty")?.remove();
  paintTurn(turn);
  run(history(), { workflow: field, ...(attachments.length ? { attachments } : {}) });
}

function wfActions(turn) {
  return {
    decide: (decision, edited) => {
      if (!turn.wf?.pause || view.test.busy) return;
      const wf = WC.resumeBody(turn.wf, decision, edited);
      turn.wf = { ...turn.wf, sent: decision };
      turn.wfLocal = {};
      turn.text = ""; // the turn's sentence is the run's latest (the card keeps the steps)
      turn.chips = null;
      turn.keys.wf = null;
      // the files dropped at launch go again: the resume token is bound to the conversation (its files included),
      // and a later step may read them (workflow_web.read_inputs)
      const atts = turn.wfStart?.attachments;
      run(turn.messages, { workflow: wf, ...(atts?.length ? { attachments: atts } : {}) }, turn);
    },
    edit: () => {
      turn.wfLocal = { editing: true, edits: {} };
      turn.keys.wf = null;
      paintTurn(turn);
      turn.el.wf.querySelector(".wfc-cell, .wfc-edit")?.focus();
    },
    retry: () => turn.wfStart && !view.test.busy && ((turn.text = ""), (turn.chips = null), run(turn.messages, turn.wfStart, turn)),
    exportStep: async (step, format, btn) => {
      const x = WC.exportDoc(step.kind, turn.wf.outputs[step.id], format, lang(), step.title);
      if (!x) return note(t("studio.wf.export.failed"), "error");
      await busy(btn, async () => {
        try {
          const res = await fetch("/api/canvas/export", { method: "POST", headers: { ...L.hooks.headers(), "Content-Type": "application/json" }, body: JSON.stringify(x) });
          if (!res.ok) throw new Error(String(res.status));
          const name = /filename\*?=(?:UTF-8'')?"?([^";]+)/i.exec(res.headers.get("Content-Disposition") || "")?.[1];
          download(name ? decodeURIComponent(name) : `${step.title || "Bird"}.${x.format}`, res.headers.get("Content-Type") || "application/octet-stream", await res.blob());
        } catch {
          note(t("studio.wf.export.failed"), "error");
        }
      });
    },
  };
}

const testSig = () => JSON.stringify(D.cleanAgent(view.draft));
function paintStale() {
  const ui = view.ui;
  if (!ui) return;
  const tt = view.test;
  const show = !tt.busy && tt.turns.length > 0 && !!tt.sig && testSig() !== tt.sig;
  if (ui.stale.hidden === !show) return;
  ui.stale.hidden = !show;
}

function rerunLast() {
  const tt = view.test;
  const lastUser = [...tt.turns].reverse().find((x) => x.role === "user");
  if (!lastUser || tt.busy) return;
  send(lastUser.content);
}

function history() {
  return view.test.turns
    .filter((x) => x.role === "user" || (x.role === "assistant" && x.done))
    .map((x) => ({ role: x.role, content: x.role === "user" ? x.sent || x.content : x.text }));
}

function send(text, attachments = null) {
  const ui = view.ui;
  const words = String(text ?? ui?.input.value ?? "").trim();
  if (!words || view.test.busy) return;
  // a template only tried in « Tester » stays a template: no draft, no « Brouillon » card (audit 8); an edit or a
  // publish makes it the person's
  if (ui && text === undefined) {
    ui.input.value = "";
    view.test.unsent = "";
    if (!fieldSizing) ui.input.style.blockSize = "auto";
  }
  if (narrow() && view.pane !== "test") setPane("test");
  const turn = { role: "user", content: words };
  view.test.turns.push(turn);
  if (ui) {
    ui.log.querySelector(".sd-test-empty")?.remove();
    paintTurn(turn);
  }
  run(history(), attachments?.length ? { attachments } : {});
}

/** A déroulé's next step (the harness's chip): an export downloads the step's file and a retry relaunches the run,
 *  here; the others go as a message with that step's validated output as a document: the agent's ordinary turn sees
 *  the answer line only, and would otherwise claim a change it cannot make (live check 12/12/2026). */
function wfChip(turn, c, btn) {
  const act = wfActions(turn);
  const step = c.step ? turn.wf?.steps.find((s) => s.id === c.step) : null;
  if (c.kind === "workflow_retry" && turn.wfStart) return act.retry();
  if (c.kind === "workflow_export" && step && c.format && turn.wf.outputs[step.id] != null) return act.exportStep(step, c.format, btn);
  const value = step ? turn.wf.outputs[step.id] : null;
  const text = value == null ? "" : typeof value === "string" ? value : JSON.stringify(value, null, 2);
  if (!text || text.length > 60000) return send(c.prompt);
  const name = `${String(step.title || step.id).replace(/[\\/:*?"<>|]+/g, " ").trim().slice(0, 80) || step.id}.${typeof value === "string" ? "md" : "json"}`;
  send(c.prompt, [{ name, content: text, encoding: "text" }]);
}

function decide(turn, allow) {
  const token = turn.confirm?.token;
  turn.confirm = null;
  turn.dirty = true;
  run(turn.messages, { [allow ? "approved" : "denied"]: [token] }, turn);
}

/** Paint a turn now (its node made once); a streaming turn is painted at most once per frame (``paintSoon``). */
function paintSoon(turn) {
  if (turn.raf || turn.timer) return;
  const wait = Math.max(0, 32 - (performance.now() - (turn.painted || 0))); // ≈ 30 paints a second at most
  turn.timer = setTimeout(() => {
    turn.timer = 0;
    turn.raf = requestAnimationFrame(() => {
      turn.raf = 0;
      turn.painted = performance.now();
      paintTurn(turn);
    });
  }, wait);
}

function paintTurn(turn) {
  const ui = view.ui;
  if (!ui || !view.test.turns.includes(turn)) return;
  const stick = nearBottom();
  if (!turn.el || !turn.el.root.isConnected) {
    if (turn.role === "user") {
      turn.el = { root: h("div", { class: "sd-msg sd-msg-user sd-msg-done", text: turn.content }) };
    } else {
      const by = h("div", { class: "sd-msg-by" }, tile(view.draft, "sd-tile-s"), h("span", { text: view.draft.name || t("studio.untitled") }));
      const el = { notes: h("div", { class: "sd-msg-notes" }), steps: h("div", { class: "sd-steps-box" }), wf: h("div", { class: "sd-wf-box" }), think: h("div", { class: "sd-think", role: "status" }),
        body: h("div", { class: "sd-msg-body markdown" }), cards: h("div", { class: "sd-msg-cards" }), confirm: h("div", { class: "sd-confirm-box" }), tail: h("div", { class: "sd-msg-tail" }), stable: null, live: null };
      el.root = h("div", { class: "sd-msg sd-msg-bot" }, by, el.notes, el.steps, el.wf, el.think, el.body, el.cards, el.confirm, el.tail);
      turn.el = el;
      turn.keys = {};
    }
    ui.log.append(turn.el.root);
  }
  if (turn.role === "assistant") paintAssistant(turn);
  if (stick) stickBottom(true);
  else if (view.test.busy) ui.jump.hidden = false;
}

function paintAssistant(turn) {
  const el = turn.el;
  const k = turn.keys;
  const notesKey = JSON.stringify([turn.skills, turn.unavailable]);
  if (k.notes !== notesKey) {
    k.notes = notesKey;
    el.notes.replaceChildren(...[
      turn.skills?.length > 0 && h("p", { class: "sd-msg-note" }, icon("markdown"), h("span", { text: t("studio.test.skills", { names: turn.skills.join(", ") }) })),
      turn.unavailable?.length > 0 && h("p", { class: "sd-msg-note is-bad" }, icon("alert"), h("span", { text: t("studio.test.unavailable", { names: turn.unavailable.join(", ") }) })),
    ].filter(Boolean));
  }
  const stepsKey = JSON.stringify(turn.steps.map((s) => [s.index, s.status, s.seconds, (s.flags || []).length]));
  if (k.steps !== stepsKey) {
    k.steps = stepsKey;
    el.steps.replaceChildren(turn.steps.length ? h("ul", { class: "sd-steps" }, turn.steps.map(stepCard)) : "");
  }
  const wfKey = turn.wf ? JSON.stringify([turn.wf.steps.map((s) => [s.status, s.ms, s.item?.i, s.flagged]), turn.wf.pause?.token, turn.wf.done, turn.wf.sent, turn.wfLocal?.editing, view.test.busy]) : "";
  if (k.wf !== wfKey) {
    k.wf = wfKey;
    el.wf.replaceChildren(turn.wf ? WC.renderCard({ ...turn.wf, sent: turn.wf.sent || (view.test.busy ? "busy" : null) }, { h, icon, t, locale: locale() }, wfActions(turn), (turn.wfLocal ||= {})) : "");
  }
  const thinking = !turn.done && !turn.error && !turn.stopped && !turn.text && !turn.confirm && !turn.steps.some((s) => s.status === "running") && !turn.wf?.steps.some((s) => s.status === "running");
  if (k.think !== thinking) {
    k.think = thinking;
    el.think.replaceChildren(...(thinking ? [h("span", { class: "sd-dots", "aria-hidden": "true" }, h("i"), h("i"), h("i")), h("span", { class: "sd-think-text", text: t("studio.test.thinking", { name: view.draft.name || t("studio.untitled") }) })] : []));
  }
  paintBody(turn);
  paintCards(turn);
  const confirmKey = turn.confirm ? turn.confirm.token : "";
  if (k.confirm !== confirmKey) {
    k.confirm = confirmKey;
    el.confirm.replaceChildren(turn.confirm ? h("div", { class: "sd-confirm", role: "group", "aria-label": t("studio.test.confirm", { label: turn.confirm.label }) },
      h("p", null, icon("shield"), h("span", { text: t("studio.test.confirm", { label: turn.confirm.label }) })),
      turn.confirm.reason && h("p", { class: "sd-hint", text: turn.confirm.reason }),
      h("div", { class: "sd-confirm-actions" },
        button("btn-outline btn-small", null, t("studio.test.deny"), () => decide(turn, false), { "data-sd-deny": "1" }),
        button("btn-primary btn-small", null, t("studio.test.allow"), () => decide(turn, true), { "data-sd-allow": "1" }))) : "");
    if (turn.confirm) el.confirm.querySelector("[data-sd-allow]")?.focus({ preventScroll: true });
  }
  const tailKey = `${turn.done}|${turn.error || ""}|${turn.stopped || ""}|${(turn.chips || []).length}`;
  if (k.tail !== tailKey) {
    k.tail = tailKey;
    el.root.classList.toggle("sd-msg-done", !!(turn.done || turn.error || turn.stopped));
    el.tail.replaceChildren(
      turn.error ? h("div", { class: "sd-msg-fail" },
        h("p", { class: "sd-msg-note is-bad", role: "alert" }, icon("alert"), h("span", { text: t("studio.test.error", { message: turn.error }) })),
        button("btn-outline btn-small", "retry", t("studio.test.retry"), () => regenerate(turn), { "data-sd-retry": "1" })) : "",
      turn.stopped ? h("p", { class: "sd-msg-note", text: t("studio.test.stopped") }) : "",
      turn.done && turn.text ? h("div", { class: "sd-msg-actions" },
        button("btn-quiet btn-icon btn-small", "copy", t("studio.test.copy"), () => copyAnswer(turn)),
        button("btn-quiet btn-icon btn-small", "retry", t("studio.test.regen"), () => regenerate(turn))) : "",
      // the next steps the harness proposed after a déroulé (continuity: 2-3 concrete chips)
      turn.done && turn.chips?.length ? h("div", { class: "sd-chips", role: "group", "aria-label": t("studio.wf.card.title") },
        ...turn.chips.map((c) => h("button", { class: "sd-chip sd-next", type: "button", onclick: (e) => wfChip(turn, c, e.currentTarget), text: c.label }))) : "");
  }
}

/** Markdown while streaming: the finished blocks once (appended), only the last block again on each frame; one full
 *  render at the end. A block ends at a blank line outside a code fence. */
function paintBody(turn) {
  const el = turn.el;
  const text = turn.text || "";
  if (turn.done || turn.error || turn.stopped) {
    if (turn.keys.final === text) return;
    turn.keys.final = text;
    el.stable = el.live = null;
    turn.cut = 0;
    el.body.innerHTML = renderMarkdown(text);
    return;
  }
  if (!el.stable) {
    el.stable = h("div", { class: "sd-md-stable" });
    el.live = h("div", { class: "sd-md-live" });
    el.body.replaceChildren(el.stable, el.live);
    turn.cut = 0;
    turn.keys.live = "";
  }
  if (text.length < turn.cut) {
    el.stable.replaceChildren();
    turn.cut = 0;
  }
  let cut = text.lastIndexOf("\n\n");
  while (cut > turn.cut && (text.slice(0, cut).match(/^```/gm) || []).length % 2 === 1) cut = text.lastIndexOf("\n\n", cut - 1);
  if (cut > turn.cut) {
    el.stable.insertAdjacentHTML("beforeend", renderMarkdown(text.slice(turn.cut, cut)));
    turn.cut = cut;
  }
  const rest = text.slice(turn.cut);
  if (turn.keys.live !== rest) {
    turn.keys.live = rest;
    el.live.innerHTML = renderMarkdown(rest);
  }
}

/** The answer's documents, as in the chat: the « Dans vos documents » card (knowledge-card.js, from the tool's
 *  result only) and the cited passages, each opening the viewer at its page on this device (« bird:kb-open »). */
function paintCards(turn) {
  const el = turn.el;
  const kbCards = (turn.widgets || []).filter((w) => w?.type === "knowledge");
  const key = JSON.stringify([kbCards.map((w) => (w.hits || []).length), (turn.sources || []).map((x) => x.n)]);
  if (turn.keys.cards === key) return;
  turn.keys.cards = key;
  const cited = turn.sources || [];
  el.cards.replaceChildren(
    ...kbCards.map((w) => renderKnowledge(w)).filter(Boolean),
    cited.length === 0 ? "" : h("div", { class: "sd-cited" }, h("p", { class: "sd-cited-title", text: t("studio.test.cited") }),
      h("ol", { class: "sd-cited-list" }, cited.slice(0, 8).map((x) => h("li", null,
        h("span", { class: "sd-cited-n num", "aria-hidden": "true", text: String(x.n || "") }),
        h("button", { class: "sd-cited-open", type: "button", "data-kb-doc": String(x.kb.doc || ""),
          text: [String(x.title || ""), String(x.title || "").includes(String(x.kb.label || "")) ? "" : String(x.kb.label || "")].filter(Boolean).join(" · "),
          onclick: () => document.dispatchEvent(new CustomEvent("bird:kb-open", { detail: { base: String(x.kb.base || ""), doc: String(x.kb.doc || ""), passage: String(x.kb.id || "") } })) }))))),
  );
}

/** A tool step as in the chat: label, status, duration; unfolded, its arguments, its result and where it ran. */
function stepCard(s) {
  const label = s.info?.studio?.label || toolLabel(s.tool);
  const args = Object.entries(s.arguments || {}).slice(0, 8);
  const secs = s.seconds ? `${s.seconds.toLocaleString(locale(), { maximumFractionDigits: 1 })} s` : "";
  return h("li", { class: `sd-step is-${s.status}` },
    h("details", { class: "sd-step-card" },
      h("summary", null, s.status === "running" ? h("span", { class: "spinner sd-step-spin", "aria-hidden": "true" }) : icon(s.status === "done" ? "check" : s.status === "error" || s.status === "denied" ? "ban" : "tool"),
        h("span", { class: "sd-step-label", text: label }), (s.flags || []).includes("possible_injection") && h("span", { class: "sd-badge is-write", text: t("studio.test.flagged") }),
        secs && h("span", { class: "sd-step-time num", text: secs })),
      // an MCP tool: the chat's card (mcp-step.js), so « Tester » shows exactly what the chat will
      isMcpStep(s) ? h("div", { class: "sd-step-body sd-step-mcp" }, mcpCard(s, { flat: true })) : h("div", { class: "sd-step-body" },
        args.length > 0 && h("dl", { class: "sd-step-args" }, args.flatMap(([key, v]) => [h("dt", { text: key }), h("dd", { text: typeof v === "string" ? v.slice(0, 300) : JSON.stringify(v).slice(0, 300) })])),
        s.summary && h("p", { class: "sd-hint", text: s.summary }),
        s.preview && h("pre", { class: "sd-step-preview", text: String(s.preview).slice(0, 300) }),
        h("p", { class: "sd-step-source" }, icon("shield"), h("span", { text: t("studio.test.source.bird") })))));
}

async function copyAnswer(turn) {
  try {
    await navigator.clipboard.writeText(turn.text);
    note(t("studio.test.copied"), "ok");
  } catch {
    note(t("studio.err.generic"), "error");
  }
}

function regenerate(turn) {
  const tt = view.test;
  if (tt.busy) return;
  const i = tt.turns.indexOf(turn);
  if (i < 0) return;
  for (const x of tt.turns.splice(i)) x.el?.root?.remove();
  run(history());
}

async function run(messages, extra = {}, resumeTurn = null) {
  const tt = view.test;
  tt.cid ||= crypto.randomUUID?.() || "00000000-0000-4000-8000-000000000000";
  const turn = resumeTurn || { role: "assistant", text: "", steps: [], done: false, messages };
  if (!resumeTurn) tt.turns.push(turn);
  if (extra.workflow?.start) turn.wfStart = extra;
  turn.done = false;
  turn.error = null;
  turn.stopped = false;
  tt.busy = true;
  tt.sig = testSig();
  paintTurn(turn); // the thinking dots at once, before any byte
  paintBusy();
  paintStale();
  const controller = new AbortController();
  tt.controller = controller;
  // the same body as the chat's (app.js, studio-pick.js studioPayload): the agent's reasoning level when it has one,
  // the agent mode of the person's settings, the passages of the agent's « Sources » preselected on this device
  const users = messages.filter((m) => m.role === "user");
  const sources = extra.approved || extra.denied ? turn.knowledge : await agentKnowledge(view.draft, users.at(-1)?.content, users.at(-2)?.content).catch(() => null);
  turn.knowledge = sources;
  const mode = state.agent || "auto";
  const body = { messages, lang: lang(), conv_lang: lang(), conversation_id: tt.cid, agent: mode, ...(mode !== "off" ? { agent_flow: "run" } : {}),
    reflexion: view.draft.reflexion || "auto", studio: D.withSearch(L.payload(wfProblems(view.draft).length ? { ...view.draft, workflow: null } : view.draft), sources), ...(sources ? { knowledge: sources } : {}), ...extra };
  try {
    const res = await fetch("/api/chat", { method: "POST", headers: { ...L.hooks.headers(), Accept: "text/event-stream" }, body: JSON.stringify(body), signal: controller.signal });
    if (!res.ok || !res.body) {
      let detail = null;
      try {
        detail = (await res.json()).detail;
      } catch {
        /* not JSON */
      }
      throw Object.assign(new Error("test failed"), { status: res.status, code: detail?.code });
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      const got = D.sseFrames(buf + decoder.decode(value, { stream: true }));
      buf = got.rest;
      for (const ev of got.events) apply(turn, ev);
      if (got.events.length) paintSoon(turn);
    }
    for (const ev of D.sseFlush(buf + decoder.decode())) apply(turn, ev); // a last frame without its blank line
  } catch (e) {
    if (controller.signal.aborted) turn.stopped = !turn.confirm;
    // the chat's own sentences (errors.js), never the browser's « Failed to fetch » nor a bare « HTTP 429 »
    else turn.error = errorText(D.testErrorCode({ status: e?.status || 0, code: e?.code, offline: navigator.onLine === false }), t, activeMode());
  } finally {
    if (tt.controller === controller) tt.controller = null;
    tt.busy = false;
    if (!turn.confirm) turn.done = !turn.error;
    clearTimeout(turn.timer);
    cancelAnimationFrame(turn.raf);
    turn.timer = turn.raf = 0;
    if (view.test === tt) {
      const stick = nearBottom();
      paintTurn(turn);
      paintBusy();
      paintStale();
      setText(view.ui?.testStatus, turn.error ? t("studio.test.error", { message: turn.error }) : turn.confirm ? t("studio.test.confirm", { label: turn.confirm.label }) : t("studio.test.done"));
      // a failure's « Réessayer » never left under the composer: two frames later, once the finished turn's
      // content-visibility has measured its real height (its placeholder size held before, without the new tail)
      if (stick || turn.error) requestAnimationFrame(() => requestAnimationFrame(() => view.test === tt && stickBottom(true)));
    }
  }
}

function apply(turn, ev) {
  switch (ev.type) {
    case "user": {
      const u = [...view.test.turns].reverse().find((x) => x.role === "user");
      if (u) u.sent = String(ev.content ?? "");
      break;
    }
    case "delta":
      turn.text += String(ev.content ?? "");
      break;
    case "delta_reset":
      turn.text = "";
      break;
    case "studio":
      turn.skills = (ev.skills || []).map(String);
      turn.unavailable = (ev.unavailable || []).map(String);
      break;
    case "step": {
      const i = turn.steps.findIndex((s) => s.index === ev.index);
      if (i >= 0) turn.steps[i] = ev;
      else turn.steps.push(ev);
      paintTurn(turn); // a step chip shows at once
      break;
    }
    case "confirm":
      turn.confirm = { token: ev.token, label: ev.label || toolLabel(ev.tool), reason: ev.reason };
      break;
    case "answer":
      turn.text = String(ev.content ?? "");
      turn.sources = (Array.isArray(ev.sources) ? ev.sources : []).filter((x) => x?.kind === "kb" && x.kb);
      if (Array.isArray(ev.widgets) && ev.widgets.length) turn.widgets = ev.widgets;
      // a déroulé's next steps in demo mode come with the answer (the chat's « demo_next »), as the harness's chips
      if (turn.wf && !turn.chips?.length && Array.isArray(ev.demo_next)) turn.chips = ev.demo_next.filter((x) => x?.label && x?.prompt).slice(0, 3);
      break;
    case "widget": // a tool's card sent as soon as it returns (the chat's own event): « Dans vos documents »
      turn.widgets = [...(turn.widgets || []).filter((w) => w.step !== ev.index), ...(Array.isArray(ev.widgets) ? ev.widgets : []).map((w) => ({ ...w, step: ev.index }))];
      break;
    case "workflow":
    case "workflow_step":
    case "workflow_pause":
    case "workflow_done":
      turn.wf = WC.reduce(turn.wf, ev);
      if (ev.type !== "workflow_step") turn.wfLocal = {};
      paintTurn(turn); // a step's status shows at once
      break;
    case "suggestions": // the harness's next steps after a déroulé (2-3 chips)
      if (ev.source === "harness" || turn.wf) turn.chips = (Array.isArray(ev.items) ? ev.items : []).filter((x) => x?.label && x?.prompt).slice(0, 3);
      break;
    case "error":
      turn.error = errorText(D.testErrorCode({ status: 200, code: ev.code || "internal" }), t, activeMode()); // the server's own sentence is for logs
      break;
    default:
  }
}

// ------------------------------------------------------------------ keyboard

/** Escape in the Studio, before the app's own (which leaves any page for the chat): a test answer being written
 *  stops; a field lets go of the focus (autocomplete, an IME, a half-typed starter: the workspace stays); else one
 *  level back (workspace → list). From the list, the app's Escape goes back to the chat. Menus, dialogs and an open
 *  server card close themselves first. */
function onEscape(e) {
  if (e.key !== "Escape" || e.isComposing || e.defaultPrevented || $("view-studio")?.hidden) return;
  // an open server card is work in progress: Escape inside it cancels it (its own handler); with the focus lost
  // on the page, Escape brings it back to the card rather than leaving the Studio and its typed address
  const srv = document.querySelector("#view-studio .sd-srv-open");
  if (srv && !document.querySelector("dialog[open], .sd-pop")) {
    const at = e.target instanceof Element ? e.target : null;
    if (!at || at === document.body || !at.closest("#view-studio") || at.closest(".sd-srv-open") === srv) {
      if (!at?.closest(".sd-srv-open")) {
        e.preventDefault();
        e.stopPropagation();
        (srv.querySelector("input:not([type=hidden]), button") || srv).focus({ preventScroll: true });
      }
      return;
    }
  }
  // the connector library is a level of « Serveurs MCP »: Escape goes back to « Mes serveurs », never out of the
  // Studio (audit 13); a search with words in it empties first (its own handler)
  if (view.mode === "list" && view.tab === "servers" && view.srv === "library" && !document.querySelector("dialog[open], .sd-pop")) {
    const at = e.target instanceof Element ? e.target : null;
    if (at && /^(INPUT|TEXTAREA)$/.test(at.tagName) && at.value) return;
    e.preventDefault();
    e.stopPropagation();
    view.srv = "mine";
    drawList();
    $("sd-srv-mine")?.focus();
    return;
  }
  if (view.mode !== "edit" || !view.ui || document.querySelector("dialog[open], .sd-pop")) return;
  const target = e.target instanceof Element ? e.target : null;
  if (target?.closest("[data-esc-own]")) return;
  e.preventDefault();
  const ui = view.ui;
  const inTest = !target || target === document.body || ui.testPane.contains(target);
  if (view.test?.busy && inTest) return stop();
  if (target && (/^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName) || target.isContentEditable)) {
    (ui.testPane.contains(target) ? ui.testPane : ui.edit).focus({ preventScroll: true });
    return;
  }
  closeEditor();
}
document.addEventListener("keydown", onEscape, true);

document.addEventListener("keydown", (e) => {
  if (view.mode !== "edit" || !view.ui || e.isComposing || $("view-studio")?.hidden || document.querySelector("dialog[open]")) return;
  const cmd = e.metaKey || e.ctrlKey;
  const k = e.key.toLowerCase();
  if (cmd && !e.shiftKey && k === "s") {
    e.preventDefault();
    publish();
  } else if (cmd && k === "enter") {
    e.preventDefault();
    const typed = view.ui.input.value.trim();
    if (typed) send();
    else {
      const first = view.draft.starters.find((s) => s.trim());
      if (narrow()) setPane("test");
      view.ui.input.focus();
      if (!typed && first && !view.test.turns.length) send(first);
    }
  } else if (cmd && e.shiftKey && k === "k") {
    e.preventDefault();
    clearTest();
  } else if (e.altKey && (e.key === "1" || e.key === "2" || e.code === "Digit1" || e.code === "Digit2")) {
    e.preventDefault();
    setPane(e.key === "1" || e.code === "Digit1" ? "edit" : "test", true);
  }
});
