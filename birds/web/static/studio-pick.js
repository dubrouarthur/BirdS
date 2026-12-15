// Bird AI Studio in the chat: the agent picker next to the reasoning picker, the agent's hello and starters in an
// empty conversation, the ``studio`` field of /api/chat, the answer's byline (turns.js reads turn.studio). The
// conversation remembers its agent (conv.studio); a new conversation starts with Bird.

import { $, extraToolLabels, h, icon, state, t } from "./core.js";
import { STRINGS } from "./i18n.js";
import * as D from "./studio-core.js";
import * as L from "./studio-lib.js";
import { CHIP_STRINGS } from "./studio-chip-i18n.js";

// the chat's few Studio strings at once; the page's own come with it (studio.js, studio-i18n.js)
for (const [lang, strings] of Object.entries(CHIP_STRINGS)) Object.assign(STRINGS[lang], strings);

const pick = { hooks: { ready: () => Promise.resolve(), onChange: () => {}, openStudio: () => {}, fill: () => {}, newChat: () => {}, placeholder: () => {} }, open: false, btn: null, menu: null, abort: null, key: "", hello: "", ph: null };

export function setStudioHooks(hooks) {
  Object.assign(pick.hooks, hooks);
  if (hooks.headers) L.hooks.headers = hooks.headers;
}

export const currentAgent = (conv = state.conv) => (conv?.studio ? L.findAgent(conv.studio) : null);

/** The composer's placeholder while an agent answers (« Écrire à Comptes rendus… »), or "" for plain Bird. */
export function agentPlaceholder(conv = state.conv) {
  const agent = currentAgent(conv);
  return agent ? t("studio.pick.placeholder", { name: agent.name }) : "";
}

/** The ``studio`` field of /api/chat (and the agent's default reasoning when the person left « Auto »). ``kb``: the
 *  ``knowledge`` field the turn already carries (bases attached with « # » or by the project): the agent's own
 *  « Sources », read before the turn left (studioReady), join it; a turn with documents lets the agent search them. */
export function studioPayload(conv, reflexion, kb = null) {
  const agent = currentAgent(conv);
  if (!agent) return {};
  const own = pick.sources?.conv === conv && pick.sources.agent === agent.id ? pick.sources.knowledge : null;
  const knowledge = D.mergeKnowledge(kb, own);
  const out = { studio: D.withSearch(L.payload(agent), knowledge) };
  if (knowledge && knowledge !== kb) out.knowledge = knowledge;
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

/** « Utiliser dans le chat »: a new conversation with this agent, the composer ready to type (a computer: a phone
 *  keeps its keyboard down until the person taps the box). */
export function openChatWith(id) {
  if (pick.hooks.newChat() === false) return;
  useAgent(id);
  if (!window.matchMedia("(max-width: 720px)").matches) requestAnimationFrame(() => $("composer-input")?.focus({ preventScroll: true }));
}

export function tile(agent, cls = "") {
  return h("span", { class: `sd-tile sd-c-${agent?.color || "cobalt"} ${cls}`, "aria-hidden": "true", text: D.initial(agent?.name) });
}

function closeMenu(focus = true) {
  pick.abort?.abort();
  pick.abort = null;
  const menu = pick.menu;
  pick.menu = null;
  pick.open = false;
  if (menu) {
    try {
      menu.hidePopover?.();
    } catch {
      /* already hidden */
    }
    menu.remove();
  }
  const btn = pick.btn;
  if (btn) {
    btn.setAttribute("aria-expanded", "false");
    if (focus && btn.isConnected) btn.focus();
  }
}

/** Where the menu goes: from the chip's box, clamped to the viewport (16 px), up by default, down when there is no
 *  room above. A phone (≤ 560 px) gets a bottom sheet (CSS). The menu is in the top layer (popover): the dock's
 *  scrolling box can no longer clip it. */
function place(menu, btn) {
  if (window.matchMedia("(max-width: 560px)").matches) {
    menu.classList.add("sd-sheet");
    for (const p of ["left", "top", "bottom"]) menu.style[p] = "";
    return;
  }
  menu.classList.remove("sd-sheet");
  const box = btn.getBoundingClientRect();
  const vw = document.documentElement.clientWidth;
  const vh = window.innerHeight;
  const width = menu.offsetWidth;
  const height = menu.offsetHeight;
  menu.style.left = `${Math.max(16, Math.min(box.left, vw - 16 - width))}px`;
  if (box.top - 8 - height >= 16 || box.top > vh - box.bottom) {
    menu.style.top = "";
    menu.style.bottom = `${Math.max(16, vh - box.top + 8)}px`;
  } else {
    menu.style.bottom = "";
    menu.style.top = `${Math.max(16, Math.min(vh - 16 - height, box.bottom + 8))}px`;
  }
}

function openMenu() {
  const btn = pick.btn;
  if (!btn) return;
  if (pick.open) return closeMenu();
  pick.open = true;
  btn.setAttribute("aria-expanded", "true");
  const current = state.conv?.studio || null;
  const choose = (id) => {
    closeMenu();
    useAgent(id);
  };
  const option = (id, label, hint, lead) =>
    h(
      "button",
      { class: "sd-opt", type: "button", role: "menuitemradio", tabindex: "-1", "aria-checked": String(current === id), "data-agent": id || "", onclick: () => choose(id) },
      lead,
      h("span", { class: "sd-opt-text" }, h("span", { class: "sd-opt-name", text: label }), hint && h("span", { class: "sd-opt-hint", text: hint })),
      current === id && icon("check", "sd-opt-check"),
    );
  const menu = h(
    "div",
    { id: "sd-menu", class: "sd-menu", role: "menu", "aria-label": t("studio.pick.aria"), popover: "manual" },
    option(null, t("studio.pick.none"), t("studio.pick.none.hint"), h("span", { class: "sd-tile sd-tile-bird", "aria-hidden": "true" }, icon("spark"))),
    ...L.shownAgents().map((a) => option(a.id, a.name || t("studio.untitled"), a.description, tile(a))),
    h("div", { class: "sd-opt-sep", role: "separator" }),
    h("button", { class: "sd-opt sd-opt-manage", type: "button", role: "menuitem", tabindex: "-1", onclick: () => (closeMenu(false), pick.hooks.openStudio()) },
      h("span", { class: "sd-tile sd-tile-ghost", "aria-hidden": "true" }, icon("edit")), h("span", { class: "sd-opt-name", text: t("studio.pick.manage") })),
  );
  const items = () => [...menu.querySelectorAll(".sd-opt")];
  menu.addEventListener("keydown", (ev) => {
    const list = items();
    const i = list.indexOf(document.activeElement);
    const go = (n) => (ev.preventDefault(), list[(n + list.length) % list.length]?.focus());
    if (ev.key === "ArrowDown") go(i + 1);
    else if (ev.key === "ArrowUp") go(i - 1);
    else if (ev.key === "Home") go(0);
    else if (ev.key === "End") go(list.length - 1);
    else if (ev.key === "Tab") closeMenu(false);
  });
  document.body.append(menu);
  pick.menu = menu;
  try {
    menu.showPopover?.();
  } catch {
    /* no popover support: fixed positioning still keeps it out of the dock's scroll */
  }
  place(menu, btn);
  // one controller for every listener of this opening: nothing piles up, whatever closes it
  const ctl = new AbortController();
  pick.abort = ctl;
  const opts = { signal: ctl.signal, capture: true };
  document.addEventListener("keydown", (ev) => {
    if (ev.key !== "Escape") return;
    ev.preventDefault();
    ev.stopPropagation();
    closeMenu();
  }, opts);
  document.addEventListener("pointerdown", (ev) => !menu.contains(ev.target) && !btn.contains(ev.target) && closeMenu(false), opts);
  window.addEventListener("resize", () => closeMenu(false), { signal: ctl.signal });
  (menu.querySelector('[aria-checked="true"]') || items()[0])?.focus({ preventScroll: true });
}

/** The chip, made once and kept: its label, tile and state change in place (an open menu is never pulled away). */
function chip() {
  if (!pick.btn) {
    pick.lead = h("span", { class: "sd-pick-lead" });
    pick.name = h("span", { class: "sd-pick-name" });
    pick.btn = h("button", { id: "sd-pick", class: "btn btn-quiet sd-pick", type: "button", "aria-haspopup": "menu", "aria-expanded": "false", onclick: openMenu }, pick.lead, pick.name);
  }
  return pick.btn;
}

/** Draw the chip (only once there is an agent to choose) and the empty conversation's hello. Called on every
 *  updateTop: it touches the DOM only when something it shows has changed. */
export function syncPick() {
  const slot = $("sd-slot");
  if (!slot) return;
  const agent = currentAgent();
  const waiting = !agent && !!state.conv?.studio && !L.lib.loaded; // an account's agent, not known yet
  const any = L.shownAgents().length > 0 || !!agent || waiting;
  if (!any) {
    if (pick.open) closeMenu(false);
    if (slot.firstChild) slot.replaceChildren();
    pick.key = "";
  } else {
    const btn = chip();
    if (btn.parentElement !== slot) slot.replaceChildren(btn);
    const key = `${agent?.id || ""}|${agent?.name || ""}|${agent?.color || ""}|${waiting}|${state.prefs.lang}`;
    if (pick.key !== key) {
      pick.key = key;
      btn.classList.toggle("is-on", !!agent);
      btn.classList.toggle("sd-waiting", waiting);
      btn.setAttribute("aria-label", agent ? t("studio.pick.with", { name: agent.name }) : t("studio.pick.aria"));
      btn.title = t("studio.pick.aria");
      pick.lead.replaceChildren(agent ? tile(agent, "sd-tile-s") : waiting ? h("span", { class: "sd-tile sd-tile-s sd-tile-ghost", "aria-hidden": "true" }) : icon("spark"));
      pick.name.textContent = agent ? agent.name : waiting ? "…" : t("studio.pick.label");
    }
  }
  // the placeholder names the agent and stays fixed while one answers (the chat's rotating examples are Bird's,
  // not the agent's): app.js draws it, once per change of agent
  const phKey = agent ? `${agent.id}|${agent.name}|${state.prefs.lang}` : "";
  if (pick.ph !== phKey) {
    pick.ph = phKey;
    pick.hooks.placeholder();
  }
  const empty = $("empty");
  const hello = $("sd-hello");
  if (!empty || !hello) return;
  const fresh = !(state.conv?.turns || []).length;
  // the servers this agent can call, by name, with the number of tools enabled on each (never an address)
  const linked = agent && fresh ? (agent.mcp || []).map((m) => ({ label: L.lib.data.servers.find((x) => x.id === m.server)?.label, n: (m.tools || []).length })).filter((x) => x.label && x.n) : [];
  const hkey = agent && fresh ? JSON.stringify([agent.id, agent.name, agent.color, agent.description, agent.starters, linked, state.prefs.lang]) : "";
  if (pick.hello === hkey) return;
  pick.hello = hkey;
  if (!hkey) {
    empty.removeAttribute("data-agent");
    hello.hidden = true;
    hello.replaceChildren();
    return;
  }
  empty.setAttribute("data-agent", agent.id);
  hello.hidden = false;
  // replaceChildren writes a non-node as text (« false »): only the parts that exist are passed
  hello.replaceChildren(...[
    tile(agent, "sd-tile-l"),
    h("h2", { class: "sd-hello-name", text: agent.name }),
    agent.description && h("p", { class: "sd-hello-desc", text: agent.description }),
    h("p", { class: "sd-hello-by", text: t("studio.pick.hello") }),
    linked.length > 0 &&
      h("ul", { class: "sd-hello-mcp", "aria-label": t("studio.pick.mcp.aria") }, linked.map((x) => h("li", null, icon("tool"), h("b", { text: x.label }), h("span", { text: t(x.n === 1 ? "studio.pick.mcp.one" : "studio.pick.mcp", { n: x.n }) })))),
    agent.starters.length > 0 &&
      h("ul", { class: "sd-hello-starters" }, agent.starters.map((s) => h("li", null, h("button", { class: "sd-starter", type: "button", onclick: () => pick.hooks.fill(s) }, h("span", { text: s }), icon("send"))))),
  ].filter(Boolean));
}

/** Before a turn leaves: a conversation's agent that is not known yet (an account's library still loading) is
 *  waited for, so the turn never silently goes to plain Bird. At most one round trip, shared with the idle load. */
export async function studioReady(conv) {
  pick.sources = null;
  if (!conv?.studio) return;
  if (!currentAgent(conv) && !L.lib.loaded) await L.load().catch(() => null);
  // the agent's « Sources »: the passages that best match this message, read on this device (studio-sources.js)
  const agent = currentAgent(conv);
  if (!agent?.knowledge?.length) return;
  const users = (conv.turns || []).filter((x) => x.role === "user");
  const knowledge = await import("./studio-sources.js")
    .then((m) => m.agentKnowledge(agent, users.at(-1)?.content, users.at(-2)?.content))
    .catch(() => null);
  pick.sources = { conv, agent: agent.id, knowledge };
}

export function initStudioPick() {
  L.loadQuick();
  L.onChange(() => syncPick());
  syncPick();
  // a Studio page that failed to load its library tries again when the page comes back (focus, network)
  for (const ev of ["focus", "online"]) window.addEventListener(ev, () => L.lib.error && L.load({ force: true }).catch(() => null));
  // the account's library (or the browser's, checked by the server's /api/studio), when the page is idle
  const later = window.requestIdleCallback || ((fn) => setTimeout(fn, 1200));
  // once the page knows where it runs (its health): on the page Bird local serves, the request then carries the
  // pairing code (local.js routing reads the health); sent before, Bird local answered 401 « pair_required »
  later(() => pick.hooks.ready().then(() => L.load()).catch(() => null));
}
