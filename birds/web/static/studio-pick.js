// Bird AI Studio in the chat: the agent picker next to the reasoning picker, the agent's hello and starters in an
// empty conversation, the ``studio`` field of /api/chat, the answer's byline (turns.js reads turn.studio). The
// conversation remembers its agent (conv.studio); a new conversation starts with Bird.

import { $, extraToolLabels, h, icon, state, t } from "./core.js";
import { STRINGS } from "./i18n.js";
import * as D from "./studio-data.js";
import * as L from "./studio-lib.js";
import { STUDIO_STRINGS } from "./studio-i18n.js";

for (const [lang, strings] of Object.entries(STUDIO_STRINGS)) Object.assign(STRINGS[lang], strings);

const pick = { hooks: { onChange: () => {}, openStudio: () => {}, fill: () => {}, newChat: () => {} }, open: false };

export function setStudioHooks(hooks) {
  Object.assign(pick.hooks, hooks);
  if (hooks.headers) L.hooks.headers = hooks.headers;
}

export const currentAgent = (conv = state.conv) => (conv?.studio ? L.findAgent(conv.studio) : null);

/** The ``studio`` field of /api/chat (and the agent's default reasoning when the person left « Auto »). */
export function studioPayload(conv, reflexion) {
  const agent = currentAgent(conv);
  if (!agent) return {};
  const out = { studio: L.payload(agent) };
  if (agent.reflexion && agent.reflexion !== "auto" && (reflexion || "auto") === "auto") out.reflexion = agent.reflexion;
  return out;
}

/** The byline of a new turn, before the server's event says it again. */
export const turnByline = (conv) => D.bylineOf(currentAgent(conv));

/** The server's ``studio`` event: the byline, and the labels of the agent's MCP tools for the steps. */
export function studioEvent(event) {
  for (const [name, label] of Object.entries(event?.tools || {}))
    if (typeof label === "string") extraToolLabels.set(String(name), label.slice(0, 120));
  return { ...D.bylineOf(event), skills: (event.skills || []).map(String).slice(0, 2), unavailable: (event.unavailable || []).map(String) };
}

/** Use an agent in the current conversation (an empty one), or start a new one with it. */
export function useAgent(id) {
  const conv = state.conv;
  if (!conv) return;
  conv.studio = id || null;
  pick.hooks.onChange(conv);
  syncPick();
}

/** « Utiliser dans le chat »: a new conversation with this agent. */
export function openChatWith(id) {
  pick.hooks.newChat();
  useAgent(id);
}

export function tile(agent, cls = "") {
  return h("span", { class: `sd-tile sd-c-${agent?.color || "cobalt"} ${cls}`, "aria-hidden": "true", text: D.initial(agent?.name) });
}

function closeMenu(focus = true) {
  const menu = $("sd-menu");
  if (menu) menu.remove();
  pick.open = false;
  const btn = $("sd-pick");
  if (btn) {
    btn.setAttribute("aria-expanded", "false");
    if (focus) btn.focus();
  }
}

function openMenu() {
  const btn = $("sd-pick");
  if (!btn) return;
  if (pick.open) return closeMenu();
  pick.open = true;
  btn.setAttribute("aria-expanded", "true");
  const conv = state.conv;
  const choose = (id) => {
    closeMenu();
    useAgent(id);
  };
  const option = (id, label, hint, lead) =>
    h(
      "button",
      { class: "sd-opt", type: "button", role: "menuitemradio", "aria-checked": String((conv?.studio || null) === id), onclick: () => choose(id) },
      lead,
      h("span", { class: "sd-opt-text" }, h("span", { class: "sd-opt-name", text: label }), hint && h("span", { class: "sd-opt-hint", text: hint })),
      (conv?.studio || null) === id && icon("check", "sd-opt-check"),
    );
  const menu = h(
    "div",
    { id: "sd-menu", class: "sd-menu", role: "menu", "aria-label": t("studio.pick.aria") },
    option(null, t("studio.pick.none"), t("studio.pick.none.hint"), h("span", { class: "sd-tile sd-tile-bird", "aria-hidden": "true" }, icon("spark"))),
    ...L.lib.data.agents.map((a) => option(a.id, a.name || t("studio.untitled"), a.description, tile(a))),
    h("button", { class: "sd-opt sd-opt-manage", type: "button", role: "menuitem", onclick: () => (closeMenu(false), pick.hooks.openStudio()) },
      h("span", { class: "sd-tile sd-tile-ghost", "aria-hidden": "true" }, icon("gear")), h("span", { class: "sd-opt-name", text: t("studio.pick.manage") })),
  );
  menu.addEventListener("keydown", (e) => {
    const items = [...menu.querySelectorAll(".sd-opt")];
    const i = items.indexOf(document.activeElement);
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      closeMenu();
    } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      items[(i + (e.key === "ArrowDown" ? 1 : items.length - 1)) % items.length]?.focus();
    } else if (e.key === "Tab") closeMenu(false);
  });
  btn.parentElement.append(menu);
  (menu.querySelector('[aria-checked="true"]') || menu.querySelector(".sd-opt"))?.focus();
  setTimeout(() => document.addEventListener("pointerdown", outside, { once: true }), 0);
}

function outside(e) {
  if (!pick.open) return;
  if (e.target.closest?.("#sd-menu, #sd-pick")) {
    document.addEventListener("pointerdown", outside, { once: true });
    return;
  }
  closeMenu(false);
}

/** Draw the chip (only once there is an agent to choose) and the empty conversation's hello. */
export function syncPick() {
  const slot = $("sd-slot");
  if (!slot) return;
  const agent = currentAgent();
  const any = L.lib.data.agents.length > 0 || !!agent;
  if (!any) {
    slot.replaceChildren();
  } else {
    const btn = h(
      "button",
      { id: "sd-pick", class: `btn btn-quiet sd-pick${agent ? " is-on" : ""}`, type: "button", "aria-haspopup": "menu", "aria-expanded": String(pick.open),
        "aria-label": agent ? t("studio.pick.with", { name: agent.name }) : t("studio.pick.aria"), title: t("studio.pick.aria"), onclick: openMenu },
      agent ? tile(agent, "sd-tile-s") : icon("spark"),
      h("span", { class: "sd-pick-name", text: agent ? agent.name : t("studio.pick.label") }),
    );
    slot.replaceChildren(btn);
  }
  const input = $("composer-input");
  if (input) input.placeholder = agent ? t("studio.pick.placeholder", { name: agent.name }) : t("composer.placeholder");
  const empty = $("empty");
  const hello = $("sd-hello");
  if (!empty || !hello) return;
  const fresh = !(state.conv?.turns || []).length;
  if (!agent || !fresh) {
    empty.removeAttribute("data-agent");
    hello.hidden = true;
    hello.replaceChildren();
    return;
  }
  empty.setAttribute("data-agent", agent.id);
  hello.hidden = false;
  hello.replaceChildren(
    tile(agent, "sd-tile-l"),
    h("h2", { class: "sd-hello-name", text: agent.name }),
    agent.description && h("p", { class: "sd-hello-desc", text: agent.description }),
    h("p", { class: "sd-hello-by", text: t("studio.pick.hello") }),
    agent.starters.length > 0 &&
      h("ul", { class: "sd-hello-starters" }, agent.starters.map((s) => h("li", null, h("button", { class: "sd-starter", type: "button", onclick: () => pick.hooks.fill(s) }, h("span", { text: s }), icon("send"))))),
  );
}

export function initStudioPick() {
  L.loadQuick();
  L.onChange(() => syncPick());
  syncPick();
  // the account's library (or the browser's, checked by the server's /api/studio), when the page is idle
  const later = window.requestIdleCallback || ((fn) => setTimeout(fn, 1200));
  later(() => L.load().catch(() => null));
}
