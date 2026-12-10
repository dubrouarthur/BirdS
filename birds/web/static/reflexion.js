// Mode Réflexion in the page: the composer's bird slider (an « Auto » switch and five birds, as Claude's) and the « Bird a pris son vol en
// Faucon » header of an answer, with the reasoning summary and the checks the server ran
// (birds/harness/reflexion.py). Drawings and facts: reflexion-data.js; strings: reflexion-i18n.js (rf.* keys).
import { activeMode, h, icon, state, t } from "./core.js";
import { STRINGS } from "./i18n.js";
import { BIRDS, CHOICES, LEVELS, clampLevel, flightFacts, flightMetaKeys, flightShown, flightTagKeys, isLimited, normalizeChoice, offReason } from "./reflexion-data.js";
import { REFLEXION_STRINGS } from "./reflexion-i18n.js";

// the models' capabilities come with the selector's data, loaded after the first screen (the pill shows until then)
let modelData = null;

for (const [lang, strings] of Object.entries(REFLEXION_STRINGS)) Object.assign(STRINGS[lang], strings);

/** An inline SVG of one bird (a constant drawing of reflexion-data.js). */
export function birdIcon(key, cls = "") {
  const wrap = document.createElement("span");
  wrap.innerHTML = `<svg class="rf-bird ${cls}" viewBox="0 0 24 24" aria-hidden="true" focusable="false">${BIRDS[key] || BIRDS.auto}</svg>`;
  return wrap.firstChild;
}

const nameOf = (key) => t(`rf.level.${key}`);
// the menu: Auto and three levels in view, the instant and the long-task levels under « Plus » (N2)
const MAIN = ["hirondelle", "faucon", "chouette"];
const MORE = ["colibri", "albatros"];

// ------------------------------------------------------------------ the picker

let picker = null; // {button, menu, scrim, onPick}

function close(focusButton = true) {
  if (!picker || picker.menu.hidden) return;
  picker.menu.hidden = true;
  picker.scrim.hidden = true;
  picker.button.setAttribute("aria-expanded", "false");
  document.removeEventListener("pointerdown", outside, true);
  if (focusButton) picker.button.focus();
}

function outside(e) {
  if (!picker.menu.contains(e.target) && !picker.button.contains(e.target)) close(false);
}

function open(byKeyboard = true) {
  renderMenu();
  // the menu says it itself (its last line): the quiet line of the switch to Bird local never covers the list
  for (const el of [...(document.getElementById("toasts")?.children || [])])
    if (el.dataset?.text === t("rf.local.adapted")) el.remove();
  const phone = window.matchMedia("(max-width: 640px)").matches;
  const box = picker.button.getBoundingClientRect();
  // fixed, never absolute: the dock scrolls and would clip a popover (the photo menu's lesson); a phone gets a sheet
  picker.menu.style.insetInlineStart = phone ? "" : `${Math.max(12, Math.min(box.left, window.innerWidth - 352))}px`;
  picker.menu.style.insetBlockEnd = phone ? "" : `${Math.max(12, window.innerHeight - box.top + 8)}px`;
  picker.menu.hidden = false;
  picker.scrim.hidden = !phone;
  picker.button.setAttribute("aria-expanded", "true");
  document.addEventListener("pointerdown", outside, true);
  // from the keyboard, onto the current choice (arrows move, Enter picks); from a tap, onto the list itself
  if (byKeyboard) (picker.menu.querySelector('.rf-opt[aria-checked="true"]') || picker.menu.querySelector(".rf-opt"))?.focus();
  else picker.menu.focus({ preventScroll: true });
}

const valueText = (key) => `${t(`rf.level.${key}.label`)} · ${nameOf(key)}`;
// Bird local: the levels its model server holds (app.js sets state.reflexionLimits from /api/health), null elsewhere
const limits = () => state.reflexionLimits || null;
const reasonText = (key) => {
  const r = offReason(limits(), key);
  return r ? t(r.key, r.vars) : "";
};

/** The menu, as ChatGPT's model picker: « Auto » then the five birds, one row each (the bird, what it does, which
 *  bird it is, a check on the current one). A choice applies and closes. Built once per opening, synced in place. */
function renderMenu() {
  picker.lang = state.prefs.lang;
  const row = (key) => {
    const hint = h("span", { class: "rf-opt-hint", id: `rf-hint-${key}` });
    const el = h(
      "button",
      {
        class: "rf-opt rf-tick",
        type: "button",
        role: "menuitemradio",
        "data-level": key,
        tabindex: "-1",
        "aria-describedby": `rf-hint-${key}`,
        onclick: () => choose(key),
      },
      h("span", { class: "rf-opt-icon", "data-level": key }, birdIcon(key)),
      h(
        "span",
        { class: "rf-opt-text" },
        h(
          "span",
          { class: "rf-opt-name" },
          h("b", { text: key === "auto" ? t("rf.level.auto") : t(`rf.level.${key}.label`) }),
          // the bird's name is the row's tooltip only (N2): the words say what the level does
          // the chosen model's own effort for this bird (Bird 35B: « Effort élevé »), from /api/health
          key === "auto" ? null : h("span", { class: "rf-opt-effort", hidden: true }),
        ),
        hint,
      ),
      h("span", { class: "rf-opt-check", "aria-hidden": "true" }, icon("check")),
    );
    return { key, el, hint };
  };
  const rows = ["auto", ...LEVELS].map(row);
  // Auto and three levels in view (N2); Instantané and Endurance under « Plus », open when one of them is chosen
  const extra = rows.filter((r) => MORE.includes(r.key));
  const moreOpen = MORE.includes(normalizeChoice(state.reflexion));
  const more = h(
    "button",
    {
      class: "rf-opt rf-more",
      type: "button",
      role: "menuitem",
      tabindex: "-1",
      "aria-expanded": String(moreOpen),
      onclick: () => toggleMore(),
    },
    h("span", { class: "rf-opt-icon", "aria-hidden": "true" }, icon("chevron", "rf-more-chev")),
    h("span", { class: "rf-opt-text" }, h("span", { class: "rf-opt-name" }, h("b", { text: t("rf.more") })), h("span", { class: "rf-opt-hint", text: t("rf.more.hint") })),
    h("span"),
  );
  for (const r of extra) r.el.hidden = !moreOpen;
  // Bird local: one quiet line, only when its model server holds fewer levels than the hosted model
  const note = h("p", { class: "rf-local-note", id: "rf-local-note", text: t("rf.local.adapted") });
  // the reason of a bird out of reach, read aloud when one is tried (the row itself says it too)
  const live = h("p", { class: "sr-only", id: "rf-now-hint", "aria-live": "polite" });
  picker.menu.replaceChildren(
    h("p", { class: "rf-menu-title", id: "rf-menu-title", text: t("rf.menu") }),
    h(
      "div",
      { class: "rf-list", role: "menu", "aria-labelledby": "rf-menu-title" },
      rows[0].el,
      h("div", { class: "rf-sep", role: "separator" }),
      ...rows.filter((r) => MAIN.includes(r.key)).map((r) => r.el),
      more,
      ...extra.map((r) => r.el),
    ),
    note,
    live,
  );
  picker.ui = { rows, note, live, more, extra };
  syncMenu();
}

function syncMenu() {
  const ui = picker.ui;
  if (!ui) return;
  const current = normalizeChoice(state.reflexion);
  const lim = limits();
  ui.note.hidden = !isLimited(lim);
  const levels = modelData?.capsOf(state.prefs.hostedModel || modelData.DEFAULT_MODEL, state.health, activeMode())?.effortLevels || null;
  for (const { key, el, hint } of ui.rows) {
    const why = key === "auto" ? "" : reasonText(key);
    const effort = el.querySelector(".rf-opt-effort");
    if (effort) {
      const e = levels?.[key] === "off" ? null : levels?.[key]; // Colibri already says « sans réflexion »
      effort.hidden = !e;
      effort.textContent = e ? t(`rf.effort.${e}`) : "";
    }
    const on = key === current;
    el.setAttribute("aria-checked", String(on));
    el.classList.toggle("is-on", on);
    el.classList.toggle("rf-off", !!why);
    if (why) el.setAttribute("aria-disabled", "true");
    else el.removeAttribute("aria-disabled");
    el.title = why ? `${valueText(key)} · ${why}` : key === "auto" ? t("rf.level.auto.hint") : valueText(key);
    hint.textContent = why || (key === "auto" ? t("rf.slider.auto") : t(`rf.level.${key}.hint`));
  }
}

/** « Plus »: shows or hides Instantané and Endurance, the focus staying on it. */
function toggleMore() {
  const ui = picker.ui;
  if (!ui) return;
  const open = ui.more.getAttribute("aria-expanded") !== "true";
  ui.more.setAttribute("aria-expanded", String(open));
  for (const r of ui.extra) r.el.hidden = !open;
  if (open) ui.extra[0]?.el.focus();
}

/** A row: chosen and the menu closes; on a Bird local that cannot hold it (aria-disabled), only its reason is read:
 *  nothing chosen, nothing stored, so the person's own bird comes back with the hosted model. */
function choose(key) {
  if (key !== "auto" && clampLevel(key, limits()) !== key) {
    if (picker.ui) picker.ui.live.textContent = reasonText(key);
    return;
  }
  const next = normalizeChoice(key);
  if (next !== state.reflexion) picker.onPick(next);
  syncMenu();
  close();
}

function onKey(e) {
  const items = [...picker.menu.querySelectorAll(".rf-opt:not([hidden])")];
  const i = items.indexOf(document.activeElement);
  if (e.key === "Escape") {
    e.preventDefault();
    close();
  } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    const j = i < 0 ? 0 : (i + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
    items[j]?.focus();
  } else if (e.key === "Home" || e.key === "End") {
    e.preventDefault();
    items[e.key === "Home" ? 0 : items.length - 1]?.focus();
  } else if (e.key === "Tab") {
    close(false);
  }
}

/** Wires the picker into the composer row (``slot``); ``onPick(choice)`` stores the choice and redraws. */
export function mountPicker(slot, onPick) {
  const button = h("button", {
    id: "rf-button",
    class: "rf-pill",
    type: "button",
    "aria-haspopup": "dialog", // #rf-menu is a dialog (its levels a menu inside it)
    "aria-expanded": "false",
    "aria-controls": "rf-menu",
  });
  const menu = h("div", { id: "rf-menu", class: "rf-menu", role: "dialog", "aria-labelledby": "rf-menu-title", tabindex: "-1", hidden: true });
  const scrim = h("div", { class: "rf-scrim", hidden: true, onclick: () => close(false) });
  menu.addEventListener("keydown", onKey);
  // no focus on press (as the send button): focusing the dock shows it « typing », hides its note and moves it,
  // and the release then landed on the text box (seen at 360 px): the click opened nothing
  button.addEventListener("mousedown", (e) => e.preventDefault());
  button.addEventListener("click", (e) => (menu.hidden ? open(e.detail === 0) : close())); // detail 0: Enter or Space
  button.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      open();
    }
  });
  slot.replaceWith(button);
  button.after(scrim, menu);
  picker = { button, menu, scrim, onPick };
  updatePicker();
}

/** The pill shows the bird chosen (its drawing and its name, « Auto » for Bird's own choice). */
export function updatePicker() {
  if (!picker) return;
  // a model that cannot reason gets no Mode Réflexion pill (/api/health capabilities; unknown: shown, as before)
  if (!modelData) {
    // the effort tags of an open menu need the models too: synced once they are here
    import("./model-picker-data.js").then((m) => { modelData = m; updatePicker(); if (picker?.ui) syncMenu(); }, () => {});
  } else {
    picker.button.hidden = !modelData.offersThinking(state.prefs.hostedModel || modelData.DEFAULT_MODEL, state.health, activeMode());
    if (picker.button.hidden) return close(false);
  }
  const key = normalizeChoice(state.reflexion);
  // the level in words (« Précis »), the bird only in the tooltip (N2)
  const name = key === "auto" ? t("rf.level.auto") : t(`rf.level.${key}.label`);
  picker.button.dataset.level = key;
  picker.button.setAttribute("aria-label", t("rf.button", { name }));
  picker.button.title = key === "auto" ? t("rf.level.auto.hint") : `${nameOf(key)} · ${t(`rf.level.${key}.hint`)}`;
  // the children are rebuilt only when the bird or the language changes: a redraw between pointerdown and pointerup
  // would remove the pressed drawing and the browser would drop the click
  const sig = `${key}|${state.prefs.lang}`;
  if (picker.sig !== sig) {
    picker.sig = sig;
    picker.button.replaceChildren(
    birdIcon(key),
    h("span", { class: "rf-pill-name", text: name }),
    h("span", { class: "rf-pill-caret", "aria-hidden": "true" }, icon("chevron")),
    );
  }
  // an open menu is redrawn only when its language changed: the composer redraws often, and a menu rebuilt under
  // the pointer or the focus would lose the click and the arrow keys
  if (!picker.menu.hidden) picker.lang !== state.prefs.lang ? renderMenu() : syncMenu();
}

// ------------------------------------------------------------------ in the conversation

const arrived = new Set(); // the arrival flight plays once per answer, never at each redraw

/** The live line's bird while Bird reasons: the level the server announced (event « reflexion »), flapping. */
export function flyingBird(_turn) {
  // the live line keeps its spinner: Bird's own mark in the byline already flies while it reasons (one logo only)
  return null;
}

/** The live line while Bird reasons: plain words (« Réflexion… »), never the bird's name (C2). */
export function flyingText(turn) {
  const key = turn.flight?.level;
  return LEVELS.includes(key) ? t("rf.flying") : "";
}

/** The quiet line under it: the level in words, then the bird (« Précis · Faucon »). */
export function flyingSub(turn) {
  const key = turn.flight?.level;
  return LEVELS.includes(key) ? t("rf.flying.sub", { label: t(`rf.level.${key}.label`), bird: nameOf(key) }) : "";
}

/** « A réfléchi 6 s » when the time before the answer is known (a whole second or more), else « Réflexion ». */
export function thoughtLine(turn) {
  const s = Math.round(Number(turn?.thought_s) || 0);
  if (s < 1) return t("rf.flight.notime");
  const time = s < 60 ? `${s} ${t("unit.s")}` : `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")}`;
  return t("rf.flight", { time });
}

/**
 * The answer's flight header: « Bird a pris son vol en Faucon · Précis · choisi par Bird », opened on the
 * reasoning summary, the checks and the full reasoning. Null when the server sent no ``reflexion`` field.
 */
export function renderFlight(turn, detailsFn, fullReasoning, thinkMeta = "") {
  const rf = turn.answer?.reflexion;
  if (!flightShown(rf)) return null; // a quick answer Bird chose: its level is in the receipt line (flightTag)
  const facts = flightFacts(rf);
  const summary = Array.isArray(rf.summary) ? rf.summary.filter((s) => typeof s === "string" && s) : [];
  const first = !arrived.has(turn.id);
  arrived.add(turn.id);
  // the bird's name and who chose it are the quiet second part (C2); the line says what Bird did, in plain words
  const meta = t("rf.flight.sub", { label: t(`rf.level.${rf.level}.label`), bird: nameOf(rf.level) });
  const who = flightMetaKeys(rf).slice(1).map((k) => t(k));
  const body = h(
    "div",
    { class: "rf-body" },
    summary.length > 0 && [
      // « Réflexion · 4 s · 310 jetons »: the trace's total, the Consumption panel's « dont réflexion » (turns.js thinkMeta)
      h("p", { class: "rf-h", text: thinkMeta ? `${t("trace.thought")} · ${thinkMeta}` : t("rf.summary") }),
      h("ul", { class: "rf-sum" }, summary.map((s) => h("li", { text: s }))),
    ],
    facts.length > 0 && [
      h("p", { class: "rf-h", text: t("rf.checks") }),
      h(
        "ul",
        { class: "rf-facts" },
        facts.map((f) =>
          h(
            "li",
            { "data-kind": f.kind },
            icon(f.kind === "ok" || f.kind === "fixed" ? "check" : f.kind === "warn" ? "alert" : "info"),
            h("span", { text: t(f.key, f.vars) }),
          ),
        ),
      ),
    ],
    fullReasoning,
  );
  const el = detailsFn(
    `rf-flight${first ? " rf-arrive" : ""}`,
    turn.ui.flight ?? false,
    (value) => (turn.ui.flight = value),
    [
      // no bird drawing here (owner, 02/12/2026): Bird's own mark above is the one logo; the words name the flight
      h(
        "span",
        { class: "rf-sumtext" },
        h("span", { class: "rf-line", text: thoughtLine(turn) }),
        h("span", { class: "rf-meta", text: meta, title: [meta, ...who].join(" · ") }),
      ),
      icon("chevron", "chev"),
    ],
    body,
  );
  el.dataset.level = rf.level;
  return el;
}

/** The level in the receipt line when the flight header is not shown: « Rapide », and in the tooltip the bird with
 *  one line on what it means (« Hirondelle : le niveau rapide, choisi par Bird pour une demande simple »). */
export function flightTag(turn) {
  const k = flightTagKeys(turn?.answer?.reflexion);
  if (!k) return null;
  const vars = { bird: t(k.bird), who: k.who ? t(k.who) : "", hint: t(k.hint) };
  return { text: t(k.label), title: t(k.who ? "rf.receipt.tip" : "rf.receipt.tip.plain", vars) };
}

export function flightText(rf, turn) {
  return rf && LEVELS.includes(rf.level) ? thoughtLine(turn) : "";
}
