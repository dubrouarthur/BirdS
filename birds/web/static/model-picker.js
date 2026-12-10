// The model selector in the composer (docs/MODELS.md): a quiet pill next to Send, « Bird S 4B ⌄ », and a short menu of
// the hosted models (birds/harness/models.py via /api/health). A model that cannot answer here is shown greyed with
// its reason (« Bientôt disponible », « En ligne uniquement »), never chosen, never an error at send time. The menu
// reuses the Mode Réflexion menu's look (reflexion.css .rf-menu / .rf-opt). Logic: model-picker-data.js.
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
  },
};
for (const [lang, strings] of Object.entries(MODEL_STRINGS)) Object.assign(STRINGS[lang], strings);

let picker = null; // {button, menu, scrim, live}

/** The id the next message goes with (the stored choice when it can answer here, else the default). */
export const currentModel = () => effectiveModel(state.prefs.hostedModel || DEFAULT_MODEL, state.health, activeMode());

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
  render();
  const phone = window.matchMedia("(max-width: 640px)").matches;
  const box = picker.button.getBoundingClientRect();
  // fixed above the pill, its right edge on the pill's (the dock scrolls and would clip a popover); a phone: a sheet
  picker.menu.style.insetInlineStart = phone ? "" : `${Math.max(12, Math.min(box.right - 336, window.innerWidth - 352))}px`;
  picker.menu.style.insetBlockEnd = phone ? "" : `${Math.max(12, window.innerHeight - box.top + 8)}px`;
  picker.menu.hidden = false;
  picker.scrim.hidden = !phone;
  picker.button.setAttribute("aria-expanded", "true");
  document.addEventListener("pointerdown", outside, true);
  const on = picker.menu.querySelector('.rf-opt[aria-checked="true"]') || picker.menu.querySelector(".rf-opt");
  if (byKeyboard) on?.focus();
  else picker.menu.focus({ preventScroll: true });
}

function render() {
  const lang = state.prefs.lang === "en" ? "en" : "fr";
  const now = currentModel();
  const rows = pickerRows(state.health, activeMode(), lang).map((r) => {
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
  });
  picker.live = h("p", { class: "sr-only", "aria-live": "polite" });
  const auto = autoPicked(state.health, activeMode());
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
        close(false);
        document.dispatchEvent(new CustomEvent("bird:arena"));
      },
    },
    h("span", { class: "md-arena-icon", "aria-hidden": "true" }, icon("split")),
    h("span", { class: "rf-opt-text" }, h("span", { class: "rf-opt-name" }, h("b", { text: t("md.arena") })),
      h("span", { class: "rf-opt-hint", id: "md-arena-hint", text: t("md.arena.hint") })),
  );
  picker.menu.replaceChildren(
    h("p", { class: "rf-menu-title", id: "md-menu-title", text: t("md.menu") }),
    auto && h("p", { class: "md-auto", id: "md-auto-note" }, icon("leaf"), h("span", { text: t("md.autoNote") })),
    h("div", { class: "rf-list", role: "menu", "aria-labelledby": "md-menu-title" }, ...rows,
      // the arena asks each model by name: only where people may choose the model
      !auto && h("div", { class: "rf-sep", role: "separator" }), !auto && arena),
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
  close();
  updateModelPicker();
}

function onKey(e) {
  const items = [...picker.menu.querySelectorAll(".rf-opt")];
  const i = items.indexOf(document.activeElement);
  if (e.key === "Escape") {
    e.preventDefault();
    e.stopPropagation();
    close();
  } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    const j = i < 0 ? 0 : (i + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
    items[j]?.focus();
  } else if (e.key === "Home" || e.key === "End") {
    e.preventDefault();
    items[e.key === "Home" ? 0 : items.length - 1]?.focus();
  } else if (e.key === "Tab") close(false);
}

/** Wires the pill into the composer row in place of ``slot`` (hidden while there is no choice to make). */
export function mountModelPicker(slot) {
  if (!slot) return;
  const button = h("button", {
    id: "md-button",
    class: "rf-pill md-pill",
    type: "button",
    "aria-haspopup": "dialog",
    "aria-expanded": "false",
    "aria-controls": "md-menu",
    hidden: true,
  });
  const menu = h("div", { id: "md-menu", class: "rf-menu md-menu", role: "dialog", "aria-labelledby": "md-menu-title", tabindex: "-1", hidden: true });
  const scrim = h("div", { class: "rf-scrim", hidden: true, onclick: () => close(false) });
  menu.addEventListener("keydown", onKey);
  button.addEventListener("mousedown", (e) => e.preventDefault()); // as the bird pill: no focus jump of the dock
  button.addEventListener("click", (e) => (menu.hidden ? open(e.detail === 0) : close()));
  button.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      open();
    }
  });
  slot.replaceWith(button);
  button.after(scrim, menu);
  picker = { button, menu, scrim, live: null };
  updateModelPicker();
}

/** The pill shows the model the next message goes with; hidden without a choice (demo, one model, own server). */
export function updateModelPicker() {
  if (!picker) return;
  const shown = pickerShown(state.health, activeMode());
  picker.button.hidden = !shown;
  const id = currentModel();
  // every model switched off in the console (« Bird est en bêta »): no model named as if it answered
  const name = state.health?.models_off === true ? "Bird" : labelOf(id, state.health, "Bird S 4B");
  // core.modelLabel(): the header's name follows the choice, or the priority system's model (no selector)
  state.hostedLabel = shown ? name : "";
  if (!shown) return close(false);
  picker.button.dataset.model = id;
  picker.button.setAttribute("aria-label", t(autoPicked(state.health, activeMode()) ? "md.auto" : "md.button", { name }));
  picker.button.title = name;
  const sig = `${id}|${state.prefs.lang}`;
  if (picker.sig !== sig) {
    picker.sig = sig;
    picker.button.replaceChildren(
      h("span", { class: "md-pill-name", text: name }),
      // a phone: the short name without « Bird » (« 4B », « 35B », « 35B Fast »), the full one is in the label
      h("span", { class: "md-pill-short", "aria-hidden": "true", text: name.replace(/^Bird(?: S)?\s+/, "") || name }),
      h("span", { class: "rf-pill-caret", "aria-hidden": "true" }, icon("chevron")),
    );
  }
  if (!picker.menu.hidden && picker.lang !== (state.prefs.lang === "en" ? "en" : "fr")) render();
}
