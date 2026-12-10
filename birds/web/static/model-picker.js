// The one model control (docs/MODELS.md, UI/UX audit N1): a quiet pill in the composer, next to Send, that names what
// answers (« Démo », « Bird S 4B », « Mon serveur », « Bird local »), and one menu: the way Bird runs here (demo,
// hosted, one's own server, Bird local, from app.js), the hosted models when there is a choice (birds/harness/models.py
// via /api/health), the reasoning level as one row that opens the composer's « Auto » pill (its list is reflexion.js's),
// « Conversation temporaire » on a phone, « Comparer les modèles » and « Plus de réglages ». The top bar's status dot
// opens the same menu. A model that cannot answer here is shown greyed with its reason, never chosen, never an error
// at send time. The menu reuses the Mode Réflexion menu's look (reflexion.css .rf-menu / .rf-opt); its own placement
// and section labels are app.css's (.mp-*). Logic: model-picker-data.js.
import { activeMode, announce, h, icon, savePrefs, state, t } from "./core.js";
import { STRINGS } from "./i18n.js";
import { autoPicked, DEFAULT_MODEL, effectiveModel, labelOf, pickerRows, pickerShown } from "./model-picker-data.js";

const MODEL_STRINGS = {
  fr: {
    "md.menu": "Modèle",
    "md.button": "Modèle : {name}. Changer de modèle",
    "md.changed": "{name} répondra à vos prochains messages",
    "md.unavailable": "{name} : {why}",
    "md.answered": "Répondu par {name}",
    "md.auto": "Modèle : {name}, choisi automatiquement par Bird. Voir les modèles",
    "md.autoNote":
      "Bird utilise automatiquement le modèle le plus optimisé disponible, le plus sobre pour vos échanges. Les autres restent en réserve.",
    "md.standby": "{name} est en réserve : Bird choisit le modèle le plus optimisé pour vos échanges",
    "md.arena": "Comparer les modèles",
    "md.arena.hint": "La même question à deux modèles, côte à côte",
    "md.source": "Où Bird répond",
    "md.models": "Modèles",
    "md.reasoning": "Niveau de réflexion",
    "md.pill.demo": "Démo",
    "md.pill.user": "Mon serveur",
    "md.pill.local": "Bird local",
  },
  en: {
    "md.menu": "Model",
    "md.button": "Model: {name}. Change the model",
    "md.changed": "{name} will answer your next messages",
    "md.unavailable": "{name}: {why}",
    "md.answered": "Answered by {name}",
    "md.auto": "Model: {name}, chosen automatically by Bird. See the models",
    "md.autoNote":
      "Bird automatically uses the most optimised model available, the most frugal one for your conversations. The others stay on standby.",
    "md.standby": "{name} is on standby: Bird picks the most optimised model for your conversations",
    "md.arena": "Compare models",
    "md.arena.hint": "The same question to two models, side by side",
    "md.source": "Where Bird answers",
    "md.models": "Models",
    "md.reasoning": "Reasoning level",
    "md.pill.demo": "Demo",
    "md.pill.user": "My server",
    "md.pill.local": "Bird local",
  },
};
for (const [lang, strings] of Object.entries(MODEL_STRINGS)) Object.assign(STRINGS[lang], strings);

let picker = null; // {button, menu, scrim, live, from}
let hooks = {}; // app.js: modes(), chooseMode(mode), more(), reasoning(), temp(), onClose()

/** The id the next message goes with (the stored choice when it can answer here, else the default). */
export const currentModel = () => effectiveModel(state.prefs.hostedModel || DEFAULT_MODEL, state.health, activeMode());

/** The element the open menu came from (the pill or the top bar's dot), or null when it is closed. */
export const pickerFrom = () => (picker && !picker.menu.hidden ? picker.from : null);

const phone = () => window.matchMedia("(max-width: 640px)").matches;

export function closeModelPicker(focusButton = true) {
  if (!picker || picker.menu.hidden) return;
  const from = picker.from;
  picker.menu.hidden = true;
  picker.scrim.hidden = true;
  picker.from = null;
  for (const b of [picker.button, document.getElementById("btn-model")]) b?.setAttribute("aria-expanded", "false");
  document.removeEventListener("pointerdown", outside, true);
  hooks.onClose?.();
  if (focusButton) (from?.isConnected && from.offsetParent ? from : picker.button).focus({ preventScroll: true });
}

function outside(e) {
  if (!picker.menu.contains(e.target) && !picker.button.contains(e.target) && !picker.from?.contains(e.target))
    closeModelPicker(false);
}

/** Open from `from` (the pill by default), or close when it is already open from there. */
export function toggleModelPicker(from = null, byKeyboard = true) {
  if (!picker) return;
  const anchor = from || picker.button;
  if (!picker.menu.hidden) {
    const same = picker.from === anchor;
    closeModelPicker(same);
    if (same) return;
  }
  open(anchor, byKeyboard);
}

function open(anchor, byKeyboard = true) {
  render();
  picker.from = anchor;
  const sheet = phone();
  picker.menu.classList.toggle("mp-sheet", sheet);
  picker.menu.hidden = false;
  picker.scrim.hidden = !sheet;
  if (!sheet) {
    // fixed beside the control that opened it (the dock scrolls and would clip a popover): above the composer's pill,
    // under the top bar's dot; its end edge on the control's, never off screen
    const box = anchor.getBoundingClientRect();
    const w = picker.menu.offsetWidth;
    const x = Math.max(12, Math.min(box.right - w, window.innerWidth - w - 12));
    picker.menu.style.insetInlineStart = `${x}px`;
    if (box.top < window.innerHeight / 2) {
      picker.menu.style.insetBlockStart = `${box.bottom + 6}px`;
      picker.menu.style.insetBlockEnd = "";
    } else {
      picker.menu.style.insetBlockStart = "";
      picker.menu.style.insetBlockEnd = `${Math.max(12, window.innerHeight - box.top + 8)}px`;
    }
  } else {
    picker.menu.style.insetInlineStart = picker.menu.style.insetBlockStart = picker.menu.style.insetBlockEnd = "";
  }
  anchor.setAttribute("aria-expanded", "true");
  document.addEventListener("pointerdown", outside, true);
  const on = picker.menu.querySelector('.rf-opt[aria-checked="true"]') || picker.menu.querySelector(".rf-opt");
  if (byKeyboard) on?.focus();
  else picker.menu.focus({ preventScroll: true });
}

const label = (id, text) => h("p", { class: "mp-label", id, role: "presentation", text });
const sep = () => h("div", { class: "rf-sep", role: "separator" });

function render() {
  const lang = state.prefs.lang === "en" ? "en" : "fr";
  const now = currentModel();
  const modes = hooks.modes?.() || [];
  // the ways to run Bird here (app.js modeRows): the one in use is checked
  const modeRows = modes.map((m) =>
    h(
      "button",
      {
        class: `rf-opt mp-mode${m.on ? " is-on" : ""}`,
        type: "button",
        role: "menuitemradio",
        tabindex: "-1",
        "data-mode": m.mode,
        "aria-checked": String(!!m.on),
        onclick: () => {
          closeModelPicker(false);
          hooks.chooseMode?.(m.mode);
        },
      },
      h("span", { class: "rf-opt-icon" }, icon(m.icon)),
      h("span", { class: "rf-opt-text" }, h("span", { class: "rf-opt-name" }, h("b", { text: m.title })), h("span", { class: "rf-opt-hint", text: m.sub })),
      h("span", { class: "rf-opt-check", "aria-hidden": "true" }, icon("check")),
    ),
  );
  const shown = pickerShown(state.health, activeMode());
  const rows = shown
    ? pickerRows(state.health, activeMode(), lang).map((r) => {
        const hint = h("span", { class: "rf-opt-hint", id: `md-hint-${r.id}`, text: r.line });
        return h(
          "button",
          {
            class: `rf-opt md-opt${r.id === now ? " is-on" : ""}${r.disabled ? " rf-off" : ""}`,
            type: "button",
            role: "menuitemradio",
            tabindex: "-1",
            "data-model": r.id,
            "aria-checked": String(r.id === now),
            "aria-disabled": r.disabled ? "true" : null,
            "aria-describedby": [`md-hint-${r.id}`, r.hints.length && `md-caps-${r.id}`, r.disabled && `md-why-${r.id}`]
              .filter(Boolean).join(" "),
            title: r.disabled ? t("md.unavailable", { name: r.label, why: r.reason }) : r.line,
            onclick: () => choose(r),
          },
          h("span", { class: "rf-opt-text" }, h("span", { class: "rf-opt-name" }, h("b", { text: r.label })),
            hint,
            r.hints.length > 0 && h("span", { class: "md-caps", id: `md-caps-${r.id}` },
              ...r.hints.map((x) => h("span", { text: x }))),
            r.disabled && h("span", { class: "md-why", id: `md-why-${r.id}`, text: r.reason })),
          h("span", { class: "rf-opt-check", "aria-hidden": "true" }, icon("check")),
        );
      })
    : [];
  picker.live = h("p", { class: "sr-only", "aria-live": "polite" });
  const auto = autoPicked(state.health, activeMode());
  // the reasoning level: one row that opens the composer's own picker (its list is reflexion.js's)
  const rf = hooks.reasoning?.();
  const reasoning =
    rf &&
    h(
      "button",
      {
        class: "rf-opt mp-link",
        type: "button",
        role: "menuitem",
        tabindex: "-1",
        "data-act": "reasoning",
        "aria-haspopup": "dialog",
        onclick: () => {
          closeModelPicker(false);
          rf.open();
        },
      },
      h("span", { class: "rf-opt-icon" }, icon("spark")),
      h("span", { class: "rf-opt-text" }, h("span", { class: "rf-opt-name" }, h("b", { text: t("md.reasoning") })), h("span", { class: "rf-opt-hint", text: rf.label })),
      h("span", { class: "mp-chev", "aria-hidden": "true" }, icon("chevron")),
    );
  // « Conversation temporaire »: a phone has it here, not in the top bar (C12)
  const tc = phone() ? hooks.temp?.() : null;
  const temp =
    tc?.shown &&
    h(
      "button",
      {
        class: `rf-opt mp-temp${tc.on ? " is-on" : ""}`,
        type: "button",
        role: "menuitemcheckbox",
        tabindex: "-1",
        "data-act": "temp",
        "aria-checked": String(!!tc.on),
        onclick: () => {
          closeModelPicker(false);
          tc.toggle();
        },
      },
      h("span", { class: "rf-opt-icon mp-temp-icon" }),
      h("span", { class: "rf-opt-text" }, h("span", { class: "rf-opt-name" }, h("b", { text: tc.label })), h("span", { class: "rf-opt-hint", text: tc.hint })),
      h("span", { class: "rf-opt-check", "aria-hidden": "true" }, icon("check")),
    );
  if (temp) {
    // the same dashed clock as the top bar's switch (personal.js draws it)
    const glyph = document.querySelector("#pz-temp svg")?.cloneNode(true);
    if (glyph) temp.querySelector(".mp-temp-icon").append(glyph);
  }
  // « Comparer les modèles » (arena.js): the same question to two models side by side, from this menu
  const arena = h(
    "button",
    {
      class: "rf-opt md-arena",
      type: "button",
      role: "menuitem",
      tabindex: "-1",
      "data-act": "arena",
      "aria-describedby": "md-arena-hint",
      onclick: () => {
        closeModelPicker(false);
        document.dispatchEvent(new CustomEvent("bird:arena"));
      },
    },
    h("span", { class: "md-arena-icon", "aria-hidden": "true" }, icon("split")),
    h("span", { class: "rf-opt-text" }, h("span", { class: "rf-opt-name" }, h("b", { text: t("md.arena") })),
      h("span", { class: "rf-opt-hint", id: "md-arena-hint", text: t("md.arena.hint") })),
  );
  const more = h("button", {
    class: "rf-opt mm-more",
    type: "button",
    role: "menuitem",
    tabindex: "-1",
    "data-act": "more",
    text: t("mm.more"),
    onclick: () => {
      closeModelPicker(false);
      hooks.more?.();
    },
  });
  picker.menu.replaceChildren(
    h("p", { class: "rf-menu-title", id: "md-menu-title", text: t("md.menu") }),
    auto && shown ? h("p", { class: "md-auto", id: "md-auto-note" }, icon("leaf"), h("span", { text: t("md.autoNote") })) : "",
    h(
      "div",
      { class: "rf-list", role: "menu", "aria-labelledby": "md-menu-title" },
      modeRows.length > 1 && label("mp-source", t("md.source")),
      ...(modeRows.length > 1 ? modeRows : []),
      rows.length > 0 && modeRows.length > 1 && sep(),
      rows.length > 0 && label("mp-models", t("md.models")),
      ...rows,
      // the arena asks each model by name: only where people may choose the model
      shown && !auto && arena,
      (reasoning || temp) && sep(),
      reasoning,
      temp,
      sep(),
      more,
    ),
    picker.live,
  );
  picker.lang = lang;
}

/** A row: chosen, stored in the preferences, the menu closes; a greyed one only says its reason. */
function choose(row) {
  if (autoPicked(state.health, activeMode())) {
    // Bird chooses: a row only says why it is the one in use, or on standby
    if (picker.live && row.disabled) {
      picker.live.textContent = t(row.reasonCode === "standby" || row.reasonCode === "disabled" ? "md.standby" : "md.unavailable", { name: row.label, why: row.reason });
    }
    return;
  }
  if (row.disabled) {
    if (picker.live) picker.live.textContent = t("md.unavailable", { name: row.label, why: row.reason });
    return;
  }
  if (state.prefs.hostedModel !== row.id) {
    state.prefs.hostedModel = row.id;
    savePrefs();
    announce(t("md.changed", { name: row.label }));
  }
  closeModelPicker();
  updateModelPicker();
}

function onKey(e) {
  const items = [...picker.menu.querySelectorAll(".rf-opt")];
  const i = items.indexOf(document.activeElement);
  if (e.key === "Escape") {
    e.preventDefault();
    e.stopPropagation();
    closeModelPicker();
  } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    const j = i < 0 ? 0 : (i + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
    items[j]?.focus();
  } else if (e.key === "Home" || e.key === "End") {
    e.preventDefault();
    items[e.key === "Home" ? 0 : items.length - 1]?.focus();
  } else if (e.key === "Tab") closeModelPicker(false);
}

/** Wires the pill into the composer row in place of ``slot``; `next`: app.js's hooks (the ways to run Bird…). */
export function mountModelPicker(slot, next = {}) {
  if (!slot) return;
  hooks = next;
  const button = h("button", {
    id: "md-button",
    class: "rf-pill md-pill",
    type: "button",
    "aria-haspopup": "dialog",
    "aria-expanded": "false",
    "aria-controls": "model-menu",
    hidden: true,
  });
  const menu = h("div", { id: "model-menu", class: "rf-menu mp-menu", role: "dialog", "aria-labelledby": "md-menu-title", tabindex: "-1", hidden: true });
  const scrim = h("div", { class: "rf-scrim", hidden: true, onclick: () => closeModelPicker(false) });
  menu.addEventListener("keydown", onKey);
  button.addEventListener("mousedown", (e) => e.preventDefault()); // as the bird pill: no focus jump of the dock
  button.addEventListener("click", (e) => toggleModelPicker(button, e.detail === 0));
  button.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (menu.hidden) open(button);
    }
  });
  slot.replaceWith(button);
  // the menu and its scrim live at the end of the page (fixed): never clipped by the dock, above the top bar
  document.body.append(scrim, menu);
  picker = { button, menu, scrim, live: null, from: null };
  updateModelPicker();
}

/** The pill names what answers the next message: the way Bird runs, or the hosted model (always shown once the
 *  health is known: it is the one model control, N1). */
export function updateModelPicker() {
  if (!picker) return;
  const mode = activeMode();
  const shown = pickerShown(state.health, mode);
  const id = currentModel();
  // every model switched off in the console (« Bird est en bêta »): no model named as if it answered
  const name = state.health?.models_off === true ? "Bird" : labelOf(id, state.health, "Bird S 4B");
  // core.modelLabel(): the header's name follows the choice, or the priority system's model (no selector)
  state.hostedLabel = shown ? name : "";
  picker.button.hidden = !state.health; // until /api/health answers, nothing is claimed (N9)
  const pill =
    mode === "demo" ? t("md.pill.demo") : mode === "user" ? t("md.pill.user") : mode === "local" ? t("md.pill.local") : name;
  picker.button.dataset.model = id;
  picker.button.dataset.mode = mode;
  picker.button.setAttribute(
    "aria-label",
    shown ? t(autoPicked(state.health, mode) ? "md.auto" : "md.button", { name }) : t("md.button", { name: pill }),
  );
  picker.button.title = pill;
  const sig = `${pill}|${state.prefs.lang}`;
  if (picker.sig !== sig) {
    picker.sig = sig;
    picker.button.replaceChildren(
      h("span", { class: "md-pill-name", text: pill }),
      // a phone: the short name, without « Bird » for a hosted model (« 4B », « 35B », « 35B Fast »); a way of running
      // in one word (« Démo »); the full name is in the label
      h("span", {
        class: "md-pill-short",
        "aria-hidden": "true",
        text: pill === name ? name.replace(/^Bird(?: S)?\s+/, "") || name : pill.length <= 8 ? pill : pill.split(/\s+/).pop(),
      }),
      h("span", { class: "rf-pill-caret", "aria-hidden": "true" }, icon("chevron")),
    );
  }
  if (!picker.menu.hidden && picker.lang !== (state.prefs.lang === "en" ? "en" : "fr")) render();
}
