// Bird AI Studio (docs/STUDIO.md). Patch the workspace in place to retain focus, scroll and drafts.
// One node per turn. Show user text via textContent and answers through the chat's Markdown renderer.

import { $, activeMode, button, download, h, icon, state, t, toast, toolLabel } from "./core.js";
import * as cx from "./conversation.js";
import { renderMarkdown } from "./markdown.js";
import { isMcpStep, mcpCard } from "./mcp-step.js";
import { birdIcon } from "./reflexion.js";
import * as D from "./studio-data.js";
import { STRINGS } from "./i18n.js";
import { errorText, retryAfter } from "./errors.js";
import { accountEmail } from "./account.js";
import { cloudOffer, factoryRoute, labelOf, modelForRequest, pickerRows } from "./model-picker-data.js";
import { updateModelPicker } from "./model-picker.js";
import { STUDIO_STRINGS } from "./studio-i18n.js";
import * as TPL from "./studio-templates.js";
import * as L from "./studio-lib.js";
import { openChatWith, tile, useAgent } from "./studio-pick.js";
import { agentKnowledge, sourcesSection } from "./studio-sources.js";
import { renderKnowledge } from "./knowledge-card.js";

for (const [l, strings] of Object.entries(STUDIO_STRINGS)) Object.assign(STRINGS[l], strings); // with the page only

const view = { mode: "list", tab: "agents", key: null, draft: null, revision: 0, base: null, pane: "edit", test: null, ui: null, query: "", idea: "", tried: false };
const tests = new Map(); // agent id → its Tester conversation (kept while the page lives)
const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const locale = () => (lang() === "en" ? "en-GB" : "fr-FR");
const errText = (e) => {
  const key = `studio.err.${e?.code}`;
  const s = t(key);
  return s === key ? t("studio.err.generic") : s;
};
const TOKEN_CODES = ["unauthorized", "token_required", "token_lost"];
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

// Only one Studio message at a time.
function note(text, kind = "info", opts = {}) {
  for (const old of document.querySelectorAll('#toasts [data-scope="studio"]')) old.remove();
  const el = toast(text, kind, opts);
  if (el) el.dataset.scope = "studio";
  return el;
}

/** Guard double clicks without disabling the button: losing focus would let Escape close the editor. */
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
document.addEventListener("click", (e) => {
  const b = e.target instanceof Element ? e.target.closest("button[data-busy]") : null;
  if (b) (e.preventDefault(), e.stopImmediatePropagation());
}, true);

// Load the versioned stylesheet on demand.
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
  const id = route.startsWith("agent/") ? route.slice(6) : route;
  if (id) return edit(id);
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
  dropPristine();
  view.test?.controller?.abort();
  setTitle(baseTitle);
  for (const old of document.querySelectorAll('#toasts [data-scope="studio"]')) old.remove();
}

// menus and popovers (top layer)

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

// the list

function infoLine() {
  const account = L.lib.storage === "account";
  const demo = activeMode() === "demo";
  return h("p", { class: "sd-where", id: "sd-where" }, icon(account ? "shield" : "folder"),
    h("span", { text: account ? t("studio.where.account", { email: L.lib.info?.email || "" }) : t("studio.where.browser") }),
    demo && h("span", { class: "sd-where-demo", text: t("studio.demo.short"), title: t("studio.demo") }));
}

function tabs() {
  const order = ["agents", "skills", "servers"];
  const list = h("div", { class: "sd-tabs", role: "tablist", "aria-label": t("studio.title") });
  const counts = { agents: L.shownAgents().length + L.orphanDrafts().length, skills: L.lib.data.skills.length, servers: L.lib.data.servers.length };
  for (const key of order) {
    const on = view.tab === key;
    list.append(h("button", { class: "sd-tab", type: "button", role: "tab", id: `sd-tab-${key}`, "aria-selected": String(on), "aria-controls": "sd-panel", tabindex: on ? "0" : "-1",
      onclick: () => ((view.tab = key), drawList(), $(`sd-tab-${key}`)?.focus()) }, icon({ agents: "spark", skills: "markdown", servers: "connect_mcp" }[key]), t(`studio.tab.${key}`),
      counts[key] > 0 && h("span", { class: "sd-tab-n num", text: String(counts[key]) })));
  }
  list.addEventListener("keydown", (e) => {
    const i = order.indexOf(view.tab);
    const next = { ArrowRight: i + 1, ArrowLeft: i + 2, Home: 0, End: 2 }[e.key];
    if (next === undefined) return;
    e.preventDefault();
    view.tab = order[next % 3];
    drawList();
    $(`sd-tab-${view.tab}`)?.focus();
  });
  return list;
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
      tpl ? h("span", { class: `sd-tile sd-c-${tpl.color}`, "aria-hidden": "true" }, icon(({ watch: "web_search", docs: "make_document", public: "make_chart", minutes: "read_file" })[tpl.key] || tools[0] || "spark")) : h("span", { class: "sd-tile sd-tile-ghost", "aria-hidden": "true" }, icon("plus")),
      h("span", { class: "sd-tpl-text" }, h("span", { class: "sd-tpl-name", text: name }), h("span", { class: "sd-tpl-desc", text: desc }),
        tpl && !compact && h("span", { class: "sd-tpl-tools", text: [...new Set(tools.map((x) => D.TOOL_GROUPS.find((g) => g.tools.includes(x))?.key))].filter(Boolean).map((g) => t(`studio.group.${g}`)).join(" · ") }))));
}

const AI_FIELDS = ["name", "description", "instructions", "starters", "reflexion", "tools"];

/** « Décrivez votre agent » (list) or « Améliorer avec Bird » (workspace): one sentence, Bird drafts or changes the
 *  agent (POST /api/studio/draft: the model, validated by the agent schema; never a server or a token). */
function describeForm(where) {
  const list = where === "list";
  const id = list ? "sd-describe" : "sd-refine";
  const input = h(list ? "textarea" : "input", { id, class: "sd-describe-input", rows: list ? "2" : null, maxlength: "4000", autocomplete: "off", enterkeyhint: "send",
    // a phone: the short hint (the long one was cut at « plus fo… »)
    placeholder: t(list ? "studio.describe.ph" : matchMedia("(max-width: 560px)").matches ? "studio.refine.ph.short" : "studio.refine.ph"), "aria-label": t(list ? "studio.describe.label" : "studio.refine.label") });
  if (list) {
    input.value = view.idea;
    input.addEventListener("input", () => { view.idea = input.value; });
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.isComposing && !e.shiftKey && !e.altKey) {
        e.preventDefault();
        input.form.requestSubmit();
      }
    });
  }
  const go = button(`${list ? "btn-primary" : "btn-outline"} btn-small sd-describe-go`, "spark", t(list ? "studio.describe.go" : "studio.refine.go"), null, { type: "submit", id: `${id}-go` });
  return h("form", { class: `sd-describe${list ? "" : " sd-refine"}`, onsubmit: async (e) => {
    e.preventDefault();
    const raw = input.value, text = raw.trim();
    if (!text) return input.focus();
    if (go.hasAttribute("data-busy")) return;
    const { draft: owner, revision } = view;
    // Typing changes the draft in place. Its identity alone cannot protect a newer edit.
    const current = () => {
      if (!input.isConnected || input.closest("[hidden]") || input.value !== raw || owner !== view.draft) return false;
      if (list || revision === view.revision) return true;
      note(t("studio.refine.changed"));
      return false;
    };
    await busy(go, async () => {
      try {
        const got = await L.draftAgent(text, list ? null : owner, lang());
        if (!current()) return;
        if (!AI_FIELDS.every((f) => {
          const v = got?.agent?.[f];
          return f === "tools" || f === "starters" ? Array.isArray(v) && v.every((s) => typeof s === "string") : typeof v === "string";
        })) return note(t("studio.err.draft_failed"), "error");
        if (list) {
          view.idea = "";
          fromDescription(got);
        } else {
          applyRefine(got);
          input.value = "";
        }
      } catch (err) {
        if (!current()) return;
        // the server tried again and still changed nothing: said in the banner, with requests that would
        // (422 « draft_unchanged »: the server's sentence says why; the tries come from what this agent lacks)
        if (!list && ["draft_unchanged", "unchanged", "no_change", "same"].includes(err?.code)) {
          view.ai = { prev: JSON.parse(JSON.stringify(view.draft)), fields: [], source: "model", flagged: false, why: err.code === "draft_unchanged" ? String(err.message || "") : "" };
          banner();
        } else note(errText(err), "error");
      }
    });
  } }, !list && icon("spark"), input, go);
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
  const ideas = h("div", { class: "sd-ideas" }, ["brief", "compare", "study"].map((key) =>
    h("button", { type: "button", text: t(`studio.idea.${key}`), onclick: () => {
      const field = $("sd-describe");
      if (!field) return;
      field.value = view.idea = t(`studio.idea.${key}.text`);
      field.focus();
      field.setSelectionRange(0, 0);
    } })));
  const composer = describeForm("list");
  if (!agents.length && !drafts.length)
    return [
      h("section", { class: "sd-create" }, h("h3", { class: "sd-hero-title", text: t("studio.empty.title") }),
        h("p", { class: "sd-hero-text", text: t("studio.empty.text") }), composer, ideas),
      h("section", { class: "sd-sub" }, h("div", { class: "sd-bar" }, h("h3", { class: "sd-sub-title", id: "sd-tpl-title", text: t("studio.tpl.title") }), ...importButton()),
        h("ul", { class: "sd-tpls", "aria-labelledby": "sd-tpl-title" }, ...tpls.map((x) => templateCard(x)), templateCard(null))),
    ];
  const searchable = agents.length + drafts.length >= 6;
  if (!searchable) view.query = "";
  const matches = (a) => `${a.name} ${a.description}`.toLowerCase().includes(view.query.trim().toLowerCase());
  const grid = () => agentGrid(agents.filter(matches), drafts.filter((d) => matches(d.agent)));
  const search = searchable && h("input", { id: "sd-search", class: "sd-input sd-search", type: "search", placeholder: t("studio.search"), "aria-label": t("studio.search"), value: view.query,
    oninput: (e) => {
      view.query = e.target.value;
      $("sd-agents")?.replaceWith(grid());
    } });
  const more = h("details", { class: "sd-sub sd-more-tpl", id: "sd-tpl-more", open: view.tplOpen || null, ontoggle: (e) => (view.tplOpen = e.currentTarget.open) },
    h("summary", { class: "sd-more-head" }, h("h3", { class: "sd-sub-title", id: "sd-tpl-title", text: t("studio.tpl.more") }), icon("chevron", "sd-adv-chev")),
    h("ul", { class: "sd-tpls is-grid", "aria-labelledby": "sd-tpl-title" }, ...tpls.map((x) => templateCard(x, true)), templateCard(null, true)));
  return [
    h("section", { class: "sd-sub", "aria-labelledby": "sd-mine-title" },
      h("div", { class: "sd-bar" }, h("h3", { class: "sd-sub-title", id: "sd-mine-title", text: t("studio.mine") }), search, ...importButton()),
      composer, grid()),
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
  L.dropDraft(id, kept?.agent);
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

// Hide during the undo window. Only delete the selected version.
const pendingDeletes = new Map();
function removeWithUndo(a) {
  const scope = L.draftsKey();
  const draft = L.getDraft(a.id)?.agent || a;
  L.hideAgent(a.id);
  if (state.conv?.studio === a.id) useAgent(null);
  const finish = () => {
    const p = pendingDeletes.get(a.id);
    if (!p) return;
    pendingDeletes.delete(a.id);
    clearTimeout(p.timer);
    if (scope !== L.draftsKey()) return L.hideAgent(a.id, false);
    L.removeAgent(a.id, { keepalive: true, expected: a.version, draft })
      .catch(async (e) => {
        if (e.code === "version_conflict") await L.load({ force: true });
        note(errText(e), "error");
      })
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

// the connector library (studio-connectors.js)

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

// the editor: open, close, address

function testFor(id) {
  if (!tests.has(id)) tests.set(id, { agentKey: id, turns: [], busy: false, cid: null, controller: null, sig: "" });
  return tests.get(id);
}

// Open an agent, a blank draft or a template.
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
  const v = saved?.version || 0;
  view.draftBase = local && (!saved || view.resumed) ? local.base || 0 : v;
  view.stale = view.draftBase !== v ? { v } : null;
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
  L.dropDraft(view.key, view.draft);
  tests.delete(view.key);
  const skill = view.tplSkill; // view.pristine stays: flushDraft writes nothing for it
  view.tplSkill = null;
  if (skill && !L.lib.data.agents.some((x) => x.skills.includes(skill))) L.removeSkill?.(skill)?.catch?.(() => {});
}

function leaveEditor(byButton = true) {
  document.querySelector('#toasts .toast-error[data-scope="studio"]')?.remove();
  dropPristine();
  flushDraft();
  view.test?.controller?.abort();
  if (byButton) cx.closedLayer("studio-editor");
  view.mode = "list";
  drawList();
  $(`sd-agents`)?.querySelector(`[data-agent="${view.key}"] .sd-card-link`)?.focus({ preventScroll: true });
}
const closeEditor = () => leaveEditor(true);

// the editor: drawn once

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

// Keep each pane mounted when switching tabs.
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
  if (p === "test" && !view.test.busy) paintTestModel();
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
    ? h("div", { class: "sd-banner sd-warn", id: "sd-banner", role: "alert" }, icon("alert"), h("span", { text: t(st.v ? "studio.draft.stale" : "studio.draft.removed", st) }),
        !!st.v && button("btn-quiet btn-small sd-keep", "eye", t("studio.draft.stale.diff"), (e) => aiDiffDialog(e.currentTarget, true), { id: "sd-stale-diff", "aria-haspopup": "dialog" }),
        button("btn-quiet btn-small sd-keep", null, t("studio.draft.stale.mine"), keepMine, { id: "sd-stale-mine" }),
        !!st.v && button("btn-outline btn-small", "retry", t("studio.draft.stale.take", { v: st.v }), revertToBase, { id: "sd-stale-take" }))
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

/** Compare a proposal or a local draft against its published version. */
function aiDiffDialog(trigger, compare = false) {
  const prev = compare ? view.base : view.ai?.prev;
  if (!prev) return;
  const label = (f) => t(f === "knowledge" ? "studio.src.title" : f === "mcp" ? "studio.f.servers" : `studio.f.${f}`);
  const line = (kind, text) => h("div", { class: `sd-diff-line is-${kind}` }, h("span", { class: "sd-diff-op", "aria-hidden": "true", text: kind === "add" ? "+" : kind === "del" ? "−" : " " }),
    h("span", { class: "sr-only", text: kind === "add" ? t("studio.diff.add") : kind === "del" ? t("studio.diff.del") : "" }), h("span", { text: text || " " }));
  const shown = (f, v) => (f === "reflexion" ? (v === "auto" ? t("rf.level.auto") : t(`rf.level.${v}.label`)) : v);
  const changes = D.aiChanges(prev, view.draft).filter((c) => !compare || c.field !== "starters");
  if (compare) {
    const names = (a, f) => f === "color" ? a.color : a[f].map((x) => {
      if (f === "starters") return x;
      if (f === "skills") return L.lib.data.skills.find((s) => s.id === x)?.name || x;
      if (f === "mcp") return [L.lib.data.servers.find((s) => s.id === x.server)?.label || x.server, ...x.tools].join(" · ");
      return x.name;
    }).join("\n");
    for (const field of D.changedFields(view.draft, prev))
      if (!changes.some((c) => c.field === field))
        changes.push({ field, before: names(prev, field), after: names(view.draft, field) });
  }
  const blocks = changes.map((c) => {
    let body;
    if (c.diff) body = c.diff.filter((x) => x.op !== "=" || x.text.trim()).map((x) => line(x.op === "+" ? "add" : x.op === "-" ? "del" : "same", x.text));
    else if (c.field === "tools")
      body = [...c.toolsAdded.map((x) => line("add", toolLabel(x))), ...c.toolsRemoved.map((x) => line("del", toolLabel(x)))];
    else if (c.added) body = [...c.added.map((x) => line("add", x)), ...c.removed.map((x) => line("del", x))];
    else body = [c.before && line("del", shown(c.field, c.before)), line("add", shown(c.field, c.after))].filter(Boolean);
    return h("section", { class: "sd-ai-block" }, h("h3", { class: "sd-ai-field", text: label(c.field) }), h("div", { class: compare ? "sd-diff sd-compare" : "sd-diff" }, ...body));
  });
  dialog(t(compare ? "studio.draft.stale.diff" : "studio.ai.diff.title"), trigger,
    h("p", { class: "sd-hint", text: t(compare ? "studio.draft.compare" : "studio.ai.diff.lead", { v: prev.version }) }), ...blocks).classList.add("sd-dialog-wide");
}

// Only an explicit choice rebases a draft.
function keepMine() {
  view.stale = null;
  view.resumed = null;
  view.draftBase = view.base?.version || 0;
  flushDraft();
  banner();
  $("sd-instructions")?.focus();
}

function revertToBase() {
  if (!view.base) return;
  Object.assign(view.draft, D.cleanAgent(view.base));
  L.dropDraft(view.key, view.draft);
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
  L.dropDraft(view.key, view.draft);
  tests.delete(view.key);
  clearTimeout(view.draftTimer);
  view.draftTimer = 0;
  closeEditor();
}

// Keep the Tester and scroll position.
function redrawForm() {
  const ui = view.ui;
  if (!ui) return;
  const top = ui.edit.scrollTop;
  ui.name.value = view.draft.name;
  ui.edit.replaceChildren(...form());
  ui.edit.scrollTop = top;
  refresh();
}

// the form

function section(id, title, hint, ...children) {
  return h("section", { class: "sd-sec", "aria-labelledby": id }, h("div", { class: "sd-sec-head" }, h("h3", { class: "sd-sec-title", id, text: title }), hint && h("p", { class: "sd-hint", text: hint })), ...children);
}

const fieldSizing = typeof CSS !== "undefined" && CSS.supports?.("field-sizing", "content");

/** A growing oneLine field folds pasted line breaks into spaces. */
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
  const field = h("div", { class: "sd-field", "data-field": id.replace(/^sd-/, "") },
    h("div", { class: "sd-label-row" }, h("label", { for: id, class: labelHidden ? "sr-only" : "sd-label", text: label }), counter),
    control, hint && h("p", { class: "sd-hint", id: `${id}-hint`, text: hint }), msg);
  if (id === "sd-instructions") {
    const ui = view.ui;
    ui.flow = null;
    const open = button("btn-quiet btn-small", "branch", lang() === "fr" ? "Vue en blocs" : "Flow view", async () => {
      try {
        const { showFlow } = await import("./studio-flow.js");
        if (!open.isConnected || ui.flow) return;
        ui.flow = showFlow(field, open, control, {
          lang: lang(), close() { ui.flow = null; grow(); },
          linkGoal(id) {
            ui.edit.querySelector(".sd-jumps button").setAttribute("aria-controls", id);
            field.querySelector("label").htmlFor = id;
          },
          jump(target) { ui.edit.querySelector(`.sd-jumps [aria-controls="${target}"]`)?.click(); },
          test() { if (narrow()) setPane("test"); $("sd-test-input")?.focus(); },
        });
        ui.flow.refresh(view.draft);
      } catch {
        note(t("studio.err.generic"), "error");
      }
    }, { id: "sd-flow-open", "aria-expanded": "false" });
    field.firstChild.append(open);
  }
  return field;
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
    jumps(),
    textField("sd-description", t("studio.f.description"), a.description, D.LIMITS.description, (v) => (a.description = v), { multiline: true, oneLine: true, rows: 2, placeholder: t("studio.f.description.ph") }),
    textField("sd-instructions", t("studio.f.instructions"), a.instructions, D.LIMITS.instructions, (v) => (a.instructions = v),
      { multiline: true, rows: 8, placeholder: t("studio.f.instructions.ph"), hint: t("studio.f.instructions.hint") }),
    section("sd-s-starters", t("studio.f.starters"), t("studio.f.starters.hint"), ui.starters),
    ui.sources.el,
    h("section", { class: "sd-sec", "aria-labelledby": "sd-s-tools" }, h("div", { class: "sd-sec-head" }, ui.toolsTitle, h("p", { class: "sd-hint", text: t("studio.f.tools.hint") })), ui.tools),
    sec(ui.skillsTitle, t("studio.f.skills.hint"), ui.skills),
    sec(ui.serversTitle, t("studio.f.servers.hint"), ui.servers),
    ui.adv,
  ];
}

function jumps() {
  const links = [
    ["sd-instructions", "studio.f.instructions"], ["sd-s-sources", "studio.src.title"],
    ["sd-s-tools", "studio.f.tools"], ["sd-s-skills", "studio.f.skills"], ["sd-s-servers", "studio.f.servers"],
  ];
  const jump = (id) => {
    const target = $(id);
    if (!target) return;
    if (target.tagName === "H3") target.tabIndex = -1;
    target.focus({ preventScroll: true });
    const pane = $("sd-pane-edit");
    pane.scrollTop += target.getBoundingClientRect().top - pane.getBoundingClientRect().top - nav.offsetHeight - parseFloat(getComputedStyle(pane).paddingTop) - 12;
  };
  const nav = h("nav", { class: "sd-jumps", "aria-label": t("studio.jump") },
    links.map(([id, label]) => h("button", { type: "button", text: t(label), "aria-controls": id,
      onclick: e => jump(e.currentTarget.getAttribute("aria-controls")) })));
  return nav;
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

/** Ask for credentials on 401. Only preselect read-only tools. */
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
  let timer = 0, revision = 0;
  // Only the latest successful check may enable saving credentials and tools.
  function invalidate() {
    revision++;
    listed = sealed = null;
    say("", "");
    drawTools();
    saveLabel();
  }
  token.addEventListener("input", invalidate);
  header.addEventListener("input", invalidate);
  authChoice.addEventListener("change", invalidate);
  async function connect(manual = false) {
    const v = url.value.trim();
    clearTimeout(timer);
    if (!valid(v)) return manual ? say("bad", t("studio.err.bad_url")) : undefined;
    if (s.auth.kind === "header" && !D.headerNameOk(header.value)) {
      if (manual) (say("bad", t("studio.err.bad_header")), header.focus());
      return undefined;
    }
    if (!manual && (v === lastUrl || token.value)) return;
    if (connectBtn.dataset.busy) return;
    lastUrl = v;
    dup = server ? null : D.findServerByUrl(L.lib.data.servers, v);
    invalidate();
    if (dup) {
      say("info", t("studio.server.exists", { name: dup.label }));
      return undefined;
    }
    const check = revision;
    say("", t("studio.server.connecting"));
    return busy(connectBtn, async () => {
      try {
        const got = await L.connect(current(), token.value.trim() || null);
        if (revision !== check || !card.isConnected) return;
        listed = got.tools || [];
        sealed = got.sealed || null;
        if (!label.value.trim() && got.server?.name) label.value = got.server.name.slice(0, 40);
        say("ok", t("studio.server.connected", { name: got.server?.name || label.value || hostOf(v), n: listed.length }));
        drawTools();
      } catch (e) {
        if (revision !== check || !card.isConnected) return;
        if (e?.code === "unauthorized" || e?.code === "token_required" || e?.code === "token_lost") {
          needToken = true;
          tokenField.hidden = false;
          say("info", e.code === "token_lost" ? t("studio.err.token_lost") : token.value ? t("studio.err.unauthorized") : t("studio.server.needs_token"));
          token.focus();
        } else say("bad", errText(e));
      }
    });
  }
  url.addEventListener("input", () => {
    clearTimeout(timer);
    dup = null;
    picked.clear();
    invalidate();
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

// live state: status, problems, autosave

function touch() {
  if (!view.ui) return;
  if (view.ai && !view.aiHold) {
    view.ai = null;
    banner();
  }
  if (!view.aiHold) {
    view.pristine = false;
    view.revision++;
  }
  if (!view.raf) view.raf = requestAnimationFrame(refresh);
  scheduleDraft();
}

// Patch changed fields once per frame.
function refresh() {
  view.raf = 0;
  const ui = view.ui;
  if (!ui) return;
  const a = view.draft;
  view.changes = D.changedFields(a, view.base);
  ui.flow?.refresh(a);
  view.dirty = !view.base || view.changes.length > 0;
  view.problems = D.agentProblems(a);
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
    if (p.field === "instructions") ui.flow?.close();
    $(FIELD_OF[p.field])?.focus();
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
    L.dropDraft(view.key, view.draft);
    view.draftOk = true;
    return;
  }
  const empty = !view.base && !view.draft.name.trim() && !view.draft.instructions.trim() && !view.draft.description.trim();
  if (empty) return;
  view.draftOk = L.putDraft(view.draft, view.draftBase || 0);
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

// publish, use, export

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
    $("sd-banner")?.querySelector("button")?.focus();
    return null;
  }
  const snap = JSON.parse(JSON.stringify(a));
  const current = () => view.ui === ui && !ui.save.closest("[hidden]");
  return busy(ui.save, async () => {
    try {
      const saved = await L.saveAgent(snap, view.draftBase || 0);
      // After navigation only reconcile the original draft, never recreate a discarded one.
      if (!current() && D.changedFields(a, L.getDraft(a.id)?.agent).length) return null;
      if (D.changedFields(a, snap).length) L.putDraft(a, saved.version);
      else L.dropDraft(a.id, a);
      if (!current()) return null;
      view.base = saved;
      view.draftBase = saved.version;
      view.resumed = null;
      banner();
      view.test.agentKey = saved.id;
      refresh();
      ui.check.classList.remove("is-pop");
      void ui.check.offsetWidth;
      ui.check.classList.add("is-pop");
      $("sd-test-status") && setText($("sd-test-status"), t("studio.published", { v: saved.version }));
      return saved;
    } catch (e) {
      if (current() && e?.code === "version_conflict" && await conflict(current)) return null;
      if (current()) note(errText(e), "error");
      return null;
    }
  });
}

/** Reload the library but keep local edits. */
async function conflict(current) {
  const scope = L.draftsKey();
  await L.load({ force: true });
  if (!current() || L.lib.error || !L.lib.loaded || scope !== L.draftsKey()) return false;
  view.base = L.findAgent(view.key);
  view.stale = { v: view.base?.version || 0 };
  refresh();
  flushDraft();
  banner();
  $("sd-banner")?.querySelector("button")?.focus();
  return true;
}

/** « Utiliser dans le chat »: published first when there is something to publish. */
async function useFromEditor() {
  const saved = await publish();
  if (!saved || view.dirty) return;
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

// dialogs (skills, versions, keys)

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
          diffBox.append(...D.lineDiff(view.draft.instructions, v.spec?.instructions || "").filter((x) => x.op !== "=" || x.text.trim())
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
  const { ui, revision, base: { id, version: before } } = view;
  const current = () => view.ui === ui && view.mode === "edit";
  const unsaved = view.dirty ? structuredClone(view.draft) : null;
  async function failed(e) {
    if (!current()) return;
    if (e.code === "version_conflict") {
      dlg.close();
      if (await conflict(current)) return;
    }
    note(errText(e), "error");
  }
  await busy(btn, async () => {
    try {
      const got = await L.restore(id, version, before);
      dlg.close();
      if (!current()) return;
      applyRestored(got, revision !== view.revision && view.draft);
      note(t("studio.version.restored.undo", { v: version }), "ok", {
        ms: 10000,
        action: { label: t("studio.undo"), run: async () => {
          if (!current()) return;
          try {
            const restored = await L.restore(id, before, got.version);
            if (current()) applyRestored(restored, view.dirty || revision !== view.revision ? view.draft : unsaved);
          } catch (e) {
            await failed(e);
          }
        } },
      });
    } catch (e) {
      await failed(e);
    }
  });
}

function applyRestored(got, draft) {
  view.base = got;
  view.draftBase = got.version;
  if (draft !== view.draft) Object.assign(view.draft, draft || D.cleanAgent(got));
  view.resumed = view.stale = view.ai = null;
  redrawForm();
  flushDraft();
  banner();
  if (draft && view.dirty) note(t("studio.restore.kept"), "ok");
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

// « Tester »: one node per turn, painted per frame

// Start with the chat's choice. Trying another model in Studio does not change the chat.
function testRoute() {
  const mode = activeMode(), chosen = view.ui.testChoice || state.prefs.hostedModel;
  const offer = cloudOffer(chosen, state.health, mode);
  const route = factoryRoute(chosen, state.health, mode);
  const id = offer?.id ?? route;
  const model = offer ? id : route && modelForRequest(chosen, state.health, mode);
  return { mode, id, model, offer, key: offer?.key || mode + "/" + route };
}

function paintTestModel() {
  const ui = view.ui, route = testRoute();
  ui.testRoute = route;
  ui.modelRow.hidden = !route.offer && !route.id;
  ui.modelRow.classList.toggle("sd-wait", !ui.modelRow.hidden);
  if (ui.modelRow.hidden) return;
  const rows = pickerRows(state.health, route.mode, lang()).filter(r => !r.disabled && (route.offer || r.id === route.id));
  ui.model.replaceChildren(...[
    !route.id && h("option", { value: "", disabled: true, text: t("md.choose") }),
    ...rows.map(r => h("option", { value: r.id, text: r.label })),
  ].filter(Boolean));
  ui.model.value = route.id;
  ui.model.disabled = view.test.busy || !rows.length || (rows.length === 1 && !!route.id);
}

function reviewTestModel(route) {
  const ui = view.ui, current = testRoute();
  if (current.mode === "server" && state.health?.cloud_usage) {
    if (state.health.cloud_usage.percent === 100) return t("md.limit");
    if (!current.offer?.version) return t("md.unavailable");
  }
  if (route.key !== current.key || ui.testRoute.key !== current.key || (current.offer && !current.id) ||
      (current.id && ui.model.selectedOptions[0]?.textContent !== labelOf(current.id, state.health)) ||
      (current.id && (ui.model.value !== current.id || !ui.model.getClientRects().length)))
    return t("md.check");
  return "";
}

function canRunTest() {
  const ui = view.ui;
  const review = reviewTestModel(ui.testRoute);
  if (!review) return true;
  paintTestModel();
  ui.testStatus.className = "sd-field-msg sd-wait";
  setText(ui.testStatus, review);
  return false;
}

// A 409 comes before forwarding. Refresh the catalogue, never replay the prompt.
async function refreshTestOffer(owner) {
  const previous = state.health;
  const res = await fetch("/api/health", { cache: "no-store", signal: AbortSignal.timeout(10000) });
  if (!res.ok) return;
  const health = await res.json();
  if (health?.modes?.server && state.health === previous && activeMode() === "server" && accountEmail() === owner) {
    state.health = health;
    updateModelPicker();
  }
}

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
  const latest = t("studio.test.latest");
  ui.jump = h("button", { class: "sd-jump", "aria-label": latest, id: "sd-test-jump", type: "button", hidden: true, onclick: () => {
    stickBottom(true);
    requestAnimationFrame(() => requestAnimationFrame(() => view.ui === ui && stickBottom(true)));
  } }, icon("down"), h("span", { text: latest }));
  ui.stale = h("button", { class: "sd-stale", id: "sd-test-stale", type: "button", hidden: true, onclick: rerunLast }, icon("retry"), h("span", { text: t("studio.test.stale") }));
  ui.testStatus = h("p", { class: "sr-only", id: "sd-test-status", "aria-live": "polite" });
  // The pane header is hidden on phones. Keep the model next to the input on every screen.
  ui.model = h("select", { id: "sd-test-model", class: "btn btn-quiet btn-small", "aria-label": t("md.menu"),
    onchange: () => { ui.testChoice = ui.model.value; paintTestModel(); } });
  ui.modelRow = h("label", { class: "sd-hint" }, t("md.menu"), " ", ui.model);
  paintTestModel();
  const reset = button("btn-quiet btn-icon btn-small", "trash", t("studio.test.reset"), clearTest, { id: "sd-test-reset", "aria-keyshortcuts": mac() ? "Meta+Shift+K" : "Control+Shift+K", title: `${t("studio.test.reset")} (${mac() ? "⌘" : "Ctrl+"}⇧K)` });
  return [
    h("div", { class: "sd-test-head" }, h("h3", { class: "sr-only", text: t("studio.test.title") }), h("span", { class: "sd-test-label", text: t("studio.test.preview") }), reset),
    h("div", { class: "sd-test-body" }, ui.log, ui.jump),
    ui.testStatus,
    ui.stale,
    ui.modelRow,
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
  paintTestModel();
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
  ui.testStatus.className = "sr-only";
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
  const key = JSON.stringify([a.name, a.description, a.color, starters, a.tools.length, a.skills.length, a.mcp.length]);
  if (!force && ui.emptyKey === key) return;
  ui.emptyKey = key;
  const box = h("div", { class: "sd-test-empty" },
    h("div", { class: "sd-identity" }, tile(a),
      h("h3", { text: a.name.trim() || t("studio.untitled") }),
      a.description.trim() && h("p", { text: a.description }),
      h("div", { class: "sd-capabilities" }, ["tools", "skills", "servers"].map((k, i) => {
        const n = [a.tools.length, a.skills.length, a.mcp.length][i];
        return n > 0 && h("span", { text: t(`studio.f.${k}`) + " · " + n });
      }))),
    starters.length > 0 && h("ul", { class: "sd-hello-starters sd-test-starters" }, starters.map((s) => h("li", null, h("button", { class: "sd-starter", type: "button", onclick: () => (view.ui?.input.focus({ preventScroll: true }), send(s)) }, h("span", { text: s }), icon("send"))))),
    h("p", { class: "sd-test-hint" }, h("span", { text: t("studio.test.empty") })));
  const old = ui.log.querySelector(".sd-test-empty");
  if (old) old.replaceWith(box);
  else ui.log.replaceChildren(box);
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
    .filter((x) => (x.role === "user" && !x.notSent) || (x.role === "assistant" && x.done))
    .map((x) => ({ role: x.role, content: x.role === "user" ? x.sent || x.content : x.text }));
}

function send(text) {
  const ui = view.ui;
  const raw = String(text ?? ui?.input.value ?? "");
  const words = raw.trim();
  if (!words) return;
  if (view.test.busy) {
    ui.testStatus.className = "sd-hint sd-wait";
    return setText(ui.testStatus, t("studio.test.wait"));
  }
  if (narrow() && view.pane !== "test") setPane("test");
  if (!canRunTest()) return;
  // Trying a template alone never saves it as a personal draft.
  if (ui && text === undefined) {
    ui.input.value = "";
    view.test.unsent = "";
    if (!fieldSizing) ui.input.style.blockSize = "auto";
  }
  const turn = { role: "user", content: words, raw };
  view.test.turns.push(turn);
  if (ui) {
    ui.log.querySelector(".sd-test-empty")?.remove();
    paintTurn(turn);
  }
  run(history());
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
      const el = { notes: h("div", { class: "sd-msg-notes" }), steps: h("div", { class: "sd-steps-box" }), think: h("div", { class: "sd-think", role: "status" }),
        body: h("div", { class: "sd-msg-body markdown" }), cards: h("div", { class: "sd-msg-cards" }), confirm: h("div", { class: "sd-confirm-box" }), tail: h("div", { class: "sd-msg-tail" }), stable: null, live: null };
      el.root = h("div", { class: "sd-msg sd-msg-bot" }, by, el.notes, el.steps, el.think, el.body, el.cards, el.confirm, el.tail);
      turn.el = el;
      turn.keys = {};
    }
    ui.log.append(turn.el.root);
  }
  if (turn.role === "assistant") paintAssistant(turn);
  if (stick) stickBottom(true);
  else if (view.test.busy) ui.jump.hidden = false;
}

function testFailure(turn) {
  const retry = button("btn-outline btn-small", "retry", t("studio.test.retry"), () => regenerate(turn), { "data-sd-retry": "1" });
  const wait = h("p", { class: "sd-msg-note" });
  const failure = h("div", { class: "sd-msg-fail" },
    h("p", { class: "sd-msg-note is-bad", role: "alert" }, icon("alert"), h("span", { text: t("studio.test.error", { message: turn.error }) })),
    wait, retry);
  // Only the person can resend. A detached Studio stops ticking and rebuilds from the deadline on return.
  function tick() {
    const s = Math.ceil((turn.retryAt - Date.now()) / 1000);
    retry.disabled = s > 0;
    if (!retry.disabled) return wait.remove();
    wait.textContent = t("error.rate.wait", { s });
    setTimeout(() => retry.isConnected && tick(), 1000);
  }
  tick();
  return failure;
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
  const steps = turn.steps;
  const ended = !!(turn.stopped || turn.error || turn.done);
  const stepsKey = JSON.stringify(steps.map((s) => [s.index, s.tool, s.label, s.status, s.seconds, (s.flags || []).length, s.status === "running" && ended]));
  if (k.steps !== stepsKey) {
    k.steps = stepsKey;
    el.steps.replaceChildren(steps.length ? h("ul", { class: "sd-steps" }, steps.map((s) =>
      stepCard(s.status === "running" && ended ? { ...s, status: "stopped" } : s))) : "");
  }
  const thinking = !turn.done && !turn.error && !turn.stopped && !turn.text && !turn.confirm && !turn.steps.some((s) => s.status === "running");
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
  const tailKey = `${turn.done}|${turn.error || ""}|${turn.stopped || ""}`;
  if (k.tail !== tailKey) {
    k.tail = tailKey;
    el.root.classList.toggle("sd-msg-done", !!(turn.done || turn.error || turn.stopped));
    el.tail.replaceChildren(
      turn.error ? testFailure(turn) : "",
      turn.stopped ? h("p", { class: "sd-msg-note", text: t("studio.test.stopped") }) : "",
      turn.done && turn.text ? h("div", { class: "sd-msg-actions" },
        button("btn-quiet btn-icon btn-small", "copy", t("studio.test.copy"), () => copyAnswer(turn)),
        button("btn-quiet btn-icon btn-small", "retry", t("studio.test.regen"), () => regenerate(turn))) : "");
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
  const label = s.label || toolLabel(s.tool);
  const status = s.status === "error" ? t("plan.status.failed") : t(`status.${s.status}`);
  const args = Object.entries(s.arguments || {}).slice(0, 8);
  const secs = s.seconds ? `${s.seconds.toLocaleString(locale(), { maximumFractionDigits: 1 })} s` : "";
  return h("li", { class: `sd-step is-${s.status}` },
    h("details", { class: "sd-step-card" },
      h("summary", null, s.status === "running" ? h("span", { class: "spinner sd-step-spin", "aria-hidden": "true" }) : icon(s.status === "done" ? "check" : s.status === "error" ? "alert" : s.status === "denied" ? "ban" : "tool"),
        h("span", { class: "sd-step-label", text: label, title: label }), (s.flags || []).includes("possible_injection") && h("span", { class: "sd-badge is-write", text: t("studio.test.flagged") }),
        status !== `status.${s.status}` && h("span", { class: "sd-step-time", text: status }),
        secs && h("span", { class: "sd-step-time num", text: secs })),
      // an MCP tool: the chat's card (mcp-step.js), so « Tester » shows exactly what the chat will
      isMcpStep(s) ? h("div", { class: "sd-step-body sd-step-mcp" }, mcpCard(s, { flat: true })) : h("div", { class: "sd-step-body" },
        args.length > 0 && h("dl", { class: "sd-step-args" }, args.flatMap(([key, v]) => [h("dt", { text: key }), h("dd", { text: typeof v === "string" ? v.slice(0, 300) : JSON.stringify(v).slice(0, 300) })])),
        s.summary && h("p", { class: "sd-hint", text: s.summary }),
        s.preview && h("pre", { class: "sd-step-preview", text: String(s.preview).slice(0, 300) }),
        s.status === "done" && !s.label && D.TOOL_GROUPS.some(g => g.tools.includes(s.tool)) &&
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
  if (tt.busy || !canRunTest()) return;
  const i = tt.turns.indexOf(turn);
  if (i < 0) return;
  for (const x of tt.turns.splice(i)) x.el?.root?.remove();
  if (tt.turns.at(-1)?.role === "user") tt.turns.at(-1).notSent = false;
  run(history());
}

function failTest(turn, error, status) {
  let code = D.testErrorCode({ status, code: error?.code, offline: navigator.onLine === false });
  if (status === 429 && code !== "quota_reached") code = "rate_limited";
  if (code === "rate_limited") {
    const seconds = retryAfter(error.retryHeader, retryAfter(error.retry_after, 60));
    turn.retryAt = Date.now() + seconds * 1000;
  }
  turn.error = errorText(code, t, activeMode());
}

async function run(messages, extra = {}, resumeTurn = null) {
  const tt = view.test;
  const owner = accountEmail();
  const user = !resumeTurn && tt.turns.at(-1);
  tt.cid ||= crypto.randomUUID?.() || "00000000-0000-4000-8000-000000000000";
  const turn = resumeTurn || { role: "assistant", text: "", steps: [], done: false, messages, route: view.ui.testRoute };
  const route = turn.route;
  if (!resumeTurn) tt.turns.push(turn);
  turn.done = false;
  turn.answered = false;
  turn.error = null;
  turn.retryAt = 0;
  turn.stopped = false;
  tt.busy = true;
  view.ui.model.disabled = true;
  tt.sig = testSig();
  paintTurn(turn); // the thinking dots at once, before any byte
  paintBusy();
  paintStale();
  const controller = new AbortController();
  tt.controller = controller;
  // the same body as the chat's (app.js, studio-pick.js studioPayload): the agent's reasoning level when it has one,
  // the agent mode of the person's settings, the passages of the agent's « Sources » preselected on this device
  try {
    const users = messages.filter((m) => m.role === "user");
    const sources = extra.approved || extra.denied ? turn.knowledge : await agentKnowledge(view.draft, users.at(-1)?.content, users.at(-2)?.content).catch(() => null);
    controller.signal.throwIfAborted();
    const headers = { ...L.hooks.headers(), Accept: "text/event-stream" };
    if (!view.ui || view.test !== tt || owner !== accountEmail() || headers["X-Bird-Mode"] !== route.mode || reviewTestModel(route))
      throw Object.assign(new Error("route changed"), { code: "cloud_price_changed" });
    turn.knowledge = sources;
    const mode = state.agent || "auto";
    const body = { messages, lang: lang(), conv_lang: lang(), conversation_id: tt.cid, temporary: true,
      ...(route.model ? { model: route.model } : {}), agent: mode, ...(mode !== "off" ? { agent_flow: "run" } : {}),
      reflexion: view.draft.reflexion || "auto", studio: D.withSearch(L.payload(view.draft), sources), ...(sources ? { knowledge: sources } : {}), ...extra };
    if (route.offer) headers["X-Bird-Price-Version"] = String(route.offer.version);
    if (route.id) headers["X-Bird-Displayed-Model"] = route.id;
    const res = await fetch("/api/chat", { method: "POST", headers, body: JSON.stringify(body), signal: controller.signal });
    if (!res.ok || !res.body) {
      let detail = null;
      try {
        detail = (await res.json()).detail;
      } catch {
        /* not JSON */
      }
      throw Object.assign(new Error("test failed"), { status: res.status, code: detail?.code,
        retryHeader: res.headers.get("Retry-After"), retry_after: detail?.retry_after });
    }
    for await (const ev of D.sseEvents(res.body.getReader())) {
      apply(turn, ev);
      paintSoon(turn);
    }
  } catch (e) {
    if (controller.signal.aborted) turn.stopped = !turn.confirm;
    else if ((!e.status || e.status === 409) && ["cloud_price_changed", "factory_notice_required"].includes(e.code)) {
      if (e.status === 409) await refreshTestOffer(owner).catch(() => {});
      turn.error = t(state.health?.cloud_usage?.unavailable ? "md.unavailable" :
        state.health?.cloud_usage?.percent === 100 ? "md.limit" : "md.check");
      if (user?.role === "user") {
        // A newer draft wins. Keep the rejected prompt available for explicit retry only.
        user.notSent = true;
        if (!tt.unsent && tt.turns.at(-1) === turn) {
          tt.unsent = user.raw ?? user.content;
          for (const x of tt.turns.splice(-2)) x.el?.root?.remove();
          if (view.test === tt && view.ui) {
            view.ui.input.value = tt.unsent;
            view.ui.input.dispatchEvent(new Event("input"));
            if (!tt.turns.length) paintEmpty(true);
          }
        }
      }
    }
    // the chat's own sentences (errors.js), never the browser's « Failed to fetch » nor a bare « HTTP 429 »
    else failTest(turn, e, e?.status || 0);
  } finally {
    if (tt.controller === controller) tt.controller = null;
    tt.busy = false;
    // A clean HTTP close can still truncate SSE. Deltas and stopped turns never enter history.
    if (!turn.confirm && !turn.error && !turn.stopped) {
      if (turn.answered) turn.done = true;
      else failTest(turn, { code: "dropped" }, 200);
    }
    clearTimeout(turn.timer);
    cancelAnimationFrame(turn.raf);
    turn.timer = turn.raf = 0;
    if (view.test === tt && view.ui) {
      const stick = nearBottom();
      paintTestModel();
      paintTurn(turn);
      paintBusy();
      paintStale();
      if (turn.error && !tt.turns.includes(turn)) {
        view.ui.testStatus.className = "sd-field-msg sd-wait";
        setText(view.ui.testStatus, turn.error);
      } else setText(view.ui?.testStatus, turn.error ? t("studio.test.error", { message: turn.error }) : turn.confirm ? t("studio.test.confirm", { label: turn.confirm.label }) : t(turn.stopped ? "studio.test.stopped" : "studio.test.done"));
      // Let offscreen messages acquire their real height.
      if (!tt.turns.length) view.ui.log.scrollTop = 0;
      else if (stick || turn.error) requestAnimationFrame(() => requestAnimationFrame(() => view.test === tt && stickBottom(true)));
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
      turn.tools = new Map(Object.entries(ev.tools || {}));
      turn.skills = (ev.skills || []).map(String);
      turn.unavailable = (ev.unavailable || []).map(String);
      break;
    case "step": {
      if (!ev.tool) break;
      const i = turn.steps.findIndex((s) => s.index === ev.index);
      // A refused call may carry only its id, with no MCP details on resumption.
      ev.label = ev.info?.studio?.label || turn.tools?.get(ev.tool) || (turn.steps[i]?.tool === ev.tool && turn.steps[i].label);
      if (i >= 0) turn.steps[i] = ev;
      else turn.steps.push(ev);
      paintTurn(turn); // a step chip shows at once
      break;
    }
    case "confirm": {
      // The approval replaces the provisional step. Wait for the server to report what happened.
      const i = turn.steps.findLastIndex(s => s.tool === ev.tool && s.status === "running");
      const label = ev.label || turn.steps[i]?.label || turn.tools?.get(ev.tool);
      if (label) (turn.tools ||= new Map()).set(ev.tool, label);
      if (i >= 0) turn.steps.splice(i, 1);
      turn.confirm = { token: ev.token, label: label || toolLabel(ev.tool), reason: ev.reason };
      break;
    }
    case "answer":
      turn.text = String(ev.content ?? "");
      turn.sources = (Array.isArray(ev.sources) ? ev.sources : []).filter((x) => x?.kind === "kb" && x.kb);
      if (Array.isArray(ev.widgets) && ev.widgets.length) turn.widgets = ev.widgets;
      turn.answered = !!(turn.text.trim() || turn.widgets?.length);
      break;
    case "widget": // a tool's card sent as soon as it returns (the chat's own event): « Dans vos documents »
      turn.widgets = [...(turn.widgets || []).filter((w) => w.step !== ev.index), ...(Array.isArray(ev.widgets) ? ev.widgets : []).map((w) => ({ ...w, step: ev.index }))];
      break;
    case "error":
      failTest(turn, ev, 200);
      break;
    default:
  }
}

// keyboard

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
    if (view.ui.testRoute.id && narrow() && view.pane !== "test") {
      setPane("test");
      return view.ui.input.focus();
    }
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
