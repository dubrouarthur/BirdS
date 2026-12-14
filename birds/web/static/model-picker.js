// The one model control (docs/MODELS.md, UI/UX audit N1): a quiet pill in the composer, next to Send, that names what
// answers (« Démo », « Bird S 4B », « Mon serveur », « Bird local »), and one menu: the way Bird runs here (demo,
// hosted, one's own server, Bird local, from app.js), the hosted models when there is a choice (birds/harness/models.py
// via /api/health), the reasoning level as one row that opens the composer's « Auto » pill (its list is reflexion.js's),
// « Conversation temporaire » on a phone, « Comparer les modèles » and « Plus de réglages ». The top bar's status dot
// opens the same menu. A model that cannot answer here is listed under details with its reason, never chosen, never an error
// at send time. The menu reuses the Mode Réflexion menu's look (reflexion.css .rf-menu / .rf-opt); its own placement
// and section labels are app.css's (.mp-*). Logic: model-picker-data.js.
import { activeMode, announce, h, icon, modelState, savePrefs, state, t } from "./core.js";
import { STRINGS } from "./i18n.js";
import { autoPicked, cloudOffer, cloudUsage, explicitModel, effectiveModel, factoryRoute, labelOf,
  monthlyUse, pickerRows, pickerShown } from "./model-picker-data.js";

const MODEL_STRINGS = {
  fr: {
    "md.button": "Modèle : {name}. Changer de modèle",
    "md.changed": "{name} répondra à vos prochains messages",
    "md.answered": "Répondu par {name}",
    "md.auto": "{name}. Afficher les détails du modèle",
    "md.autoNote": "Choix automatique",
    "md.details": "Détails des modèles",
    "md.arena": "Comparer les modèles",
    "md.reasoning": "Niveau de réflexion",
    "md.pill.demo": "Démo",
    "md.pill.user": "Mon serveur",
    "md.pill.local": "Bird local",
  },
  en: {
    "md.button": "Model: {name}. Change the model",
    "md.changed": "{name} will answer your next messages",
    "md.answered": "Answered by {name}",
    "md.auto": "{name}. View model details",
    "md.autoNote": "Automatic selection",
    "md.details": "Model details",
    "md.arena": "Compare models",
    "md.reasoning": "Reasoning level",
    "md.pill.demo": "Demo",
    "md.pill.user": "My server",
    "md.pill.local": "Bird local",
  },
};
for (const [lang, strings] of Object.entries(MODEL_STRINGS)) Object.assign(STRINGS[lang], strings);

let picker = null; // {button, menu, scrim, from}
let hooks = {}; // app.js: modes(), chooseMode(mode), more(), reasoning(), temp(), onClose()

/** The id the next message goes with (the stored choice when it can answer here, else the default). */
export const currentModel = () => effectiveModel(state.prefs.hostedModel, state.health, activeMode());
export const offer = (health = state.health) => cloudOffer(state.prefs.hostedModel, health, activeMode());
export { explicitModel };
export const factory = (health = state.health) => factoryRoute(state.prefs.hostedModel, health, activeMode());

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
  picker.menu.scrollTop = 0;
  picker.scrim.hidden = !sheet;
  if (!sheet) {
    // fixed beside the control that opened it (the dock scrolls and would clip a popover): above the composer's pill,
    // under the top bar's dot; its end edge on the control's, never off screen
    const box = anchor.getBoundingClientRect();
    const w = picker.menu.offsetWidth;
    const x = Math.max(12, Math.min(box.right - w, window.innerWidth - w - 12));
    picker.menu.style.insetInlineStart = `${x}px`;
    const below = box.top < window.innerHeight - box.bottom;
    picker.menu.style.maxBlockSize = `${(below ? window.innerHeight - box.bottom : box.top) - 16}px`;
    if (below) {
      picker.menu.style.insetBlockStart = `${box.bottom + 6}px`;
      picker.menu.style.insetBlockEnd = "";
    } else {
      picker.menu.style.insetBlockStart = "";
      picker.menu.style.insetBlockEnd = `${Math.max(12, window.innerHeight - box.top + 8)}px`;
    }
  } else {
    picker.menu.style.maxBlockSize = "";
    picker.menu.style.insetInlineStart = picker.menu.style.insetBlockStart = picker.menu.style.insetBlockEnd = "";
  }
  anchor.setAttribute("aria-expanded", "true");
  document.addEventListener("pointerdown", outside, true);
  const on = picker.menu.querySelector('.rf-opt[aria-checked="true"]') || picker.menu.querySelector(".rf-opt");
  if (byKeyboard) on?.focus();
  else picker.menu.focus({ preventScroll: true });
}

const sep = () => h("div", { class: "rf-sep", role: "separator" });
const check = () => h("span", { class: "rf-opt-check" }, icon("check"));
const row = (name, glyph, click, attrs = {}, hint = "", end = check()) =>
  h("button", { type: "button", role: "menuitem", tabindex: "-1", onclick: click, ...attrs },
    h("span", { class: "rf-opt-icon" }, typeof glyph === "string" ? icon(glyph) : glyph),
    h("span", { class: "rf-opt-text" },
      h("span", { class: "rf-opt-name" }, h("b", { text: name })),
      hint && h("span", { class: "rf-opt-hint", text: hint })),
    end);
const leave = (fn) => () => {
  closeModelPicker(false);
  fn?.();
};

function render() {
  const { menu } = picker;
  const mode = activeMode();
  const now = currentModel();
  const external = factory();
  const auto = autoPicked(state.health, mode);
  // If an explicit route disappeared, let the user accept the active route before resending.
  const reselect = mode === "server" && !now && explicitModel(state.prefs.hostedModel);
  const rows = reselect || pickerShown(state.health, mode) ? pickerRows(state.health, mode, state.prefs.lang) : [];
  const usage = mode === "server" && cloudUsage(state.health);
  const monthly = usage && monthlyUse(usage, state.prefs.lang);
  const selected = rows.find((r) => r.id === now);
  const rf = hooks.reasoning?.();
  const tc = phone() && hooks.temp?.();
  const modes = hooks.modes?.() || [];
  const details = h("div", { class: "md-details", id: "md-details", hidden: true, role: "group", "aria-label": t("md.details") });
  const stateKey = modelState();
  const status = stateKey === "off" ? t("mm.beta")
    : stateKey === "down" || selected?.reasonCode === "down" ? t("mm.down")
    : stateKey === "waking" ? t("mm.waking") : t("md.autoNote");
  const fold = row(auto ? (stateKey === "off" ? "Bird" : selected?.label || t("md.details")) : t("md.details"),
    auto ? "leaf" : "info", (e) => {
      details.hidden = !details.hidden;
      e.currentTarget.setAttribute("aria-expanded", String(!details.hidden));
      e.currentTarget.scrollIntoView({ block: "nearest" });
    }, { class: "rf-opt rf-more", "data-act": "details", "aria-controls": details.id, "aria-expanded": "false" },
    auto ? status : "", icon("chevron", "rf-more-chev"));
  const active = auto && stateKey !== "off" && selected;
  for (const r of active ? [active, ...rows.filter(r => r !== active)] : rows) {
    const line = r.id === external && !explicitModel(r.id) ? "" : r.line;
    if (r === active && !line && !r.hints.length) continue;
    const hint = !auto || r === active;
    details.append(h("div", {},
      r !== active && h("b", { text: r.label }),
      r.disabled && r !== active && h("span", { class: "md-why", text: r.reason }),
      hint && line && h("div", { text: line }),
      hint && r.hints.length > 0 && h("div", { id: "md-caps-" + r.id, text: r.hints.join(" · ") })));
  }
  const action = (act, label, glyph, fn) => row(label, glyph, leave(fn), {
    class: "rf-opt " + (act === "more" ? "mm-more" : "md-arena"), "data-act": act,
  }, "", null);
  const focused = menu.contains(document.activeElement) ? document.activeElement.dataset : null;
  if (menu.querySelector('[aria-expanded="true"]') && !menu.hidden) {
    details.hidden = false;
    fold.setAttribute("aria-expanded", "true");
  }
  menu.replaceChildren(
    h("p", { class: "sr-only", id: "md-menu-title", text: t("md.menu") }),
    ...(monthly ? [h("div", { class: "md-details", id: "md-month" },
      monthly.label + " · ", h("b", { text: monthly.percent }), monthly.note && " · " + monthly.note)] : []),
    h("div", { class: "rf-list md-options", role: "menu", "aria-labelledby": "md-menu-title",
      "aria-describedby": monthly ? "md-month" : null },
      (!auto || reselect) && rows.filter(r => !r.disabled).map(r =>
        row(r.label, "leaf", () => choose(r), {
          class: "rf-opt md-opt" + (r.id === now ? " is-on" : ""), role: "menuitemradio", "data-model": r.id,
          "aria-checked": String(r.id === now), "aria-describedby": r.hints.length ? "md-caps-" + r.id : null,
        }, [usage || explicitModel(r.id) ? r.line : "", r.intensity].filter(Boolean).join(" · "))),
      rows.length > 0 && [fold, details, sep()],
      rf && row(t("md.reasoning"), "spark", leave(rf.open), {
        class: "rf-opt mp-link", "data-act": "reasoning", "aria-haspopup": "dialog",
      }, "", h("span", { class: "md-level" }, rf.label, icon("chevron"))),
      tc?.shown && row(tc.label, document.querySelector("#pz-temp svg")?.cloneNode(true), leave(tc.toggle), {
        class: "rf-opt mp-temp" + (tc.on ? " is-on" : ""), role: "menuitemcheckbox", "data-act": "temp",
        "aria-checked": String(!!tc.on), title: tc.hint,
      }),
      rows.length > 1 && !auto && (!usage || (usage.version && usage.percent < 100 &&
        rows.filter(r => !r.disabled).length > 1)) && action("arena", t("md.arena"), "split", () => document.dispatchEvent(new CustomEvent("bird:arena"))),
      modes.length > 1 && [sep(), ...modes.filter(m => !rows.length || !m.on || mode !== "server").map(m =>
        row(m.title, m.icon, leave(() => hooks.chooseMode?.(m.mode)), {
          class: "rf-opt mp-mode" + (m.on ? " is-on" : ""), "data-mode": m.mode,
          role: "menuitemradio", "aria-checked": String(!!m.on),
        }, m.sub))],
      action("more", t("mm.more"), "more", hooks.more)));
  if (focused) {
    const target = [...menu.querySelectorAll(".rf-opt")].find(b =>
      Object.keys(focused).some(key => focused[key] === b.dataset[key]));
    (target || menu).focus({ preventScroll: true });
  }
  picker.lang = state.prefs.lang;
  picker.status = stateKey;
  picker.health = state.health;
}

function choose(row) {
  if (row.disabled || (autoPicked(state.health, activeMode()) && currentModel())) return;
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
  picker = { button, menu, scrim, from: null };
  updateModelPicker();
}

/** The pill names what answers the next message: the way Bird runs, or the hosted model (always shown once the
 *  health is known: it is the one model control, N1). */
export function updateModelPicker() {
  if (!picker) return;
  const held = document.getElementById("factory-held");
  if (held && !factory()) held.hidden = true;
  const mode = activeMode();
  const shown = pickerShown(state.health, mode);
  const id = currentModel();
  const name = modelState() === "off" || (mode === "server" && state.health?.cloud_usage?.unavailable)
    ? "Bird" : labelOf(id, state.health, id ? "Bird S 4B" : t("md.choose"));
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
  const sig = `${id}|${pill}|${state.prefs.lang}`;
  if (picker.sig !== sig) {
    picker.sig = sig;
    picker.button.replaceChildren(
      h("span", { class: "md-pill-name", text: pill }),
      // a phone: the short name, without « Bird » for a hosted model (« 4B », « 35B », « 35B Fast »); a way of running
      // in one word (« Démo »); the full name is in the label
      h("span", {
        class: "md-pill-short",
        "aria-hidden": "true",
        text: (pill === name && ({ "gpt-oss-120b": "GPT-OSS", "deepseek-v41-flash": "DeepSeek",
          "qwen3-coder": "Coder", "qwen3-vl": "Qwen VL", "deepseek-v4-pro": "V4 Pro",
          "mimo-v26-pro": "MiMo Pro", "ext-inkling-2-small": name === "Inkling-2-Small" && "Inkling" })[id]) ||
          (pill === name ? name.replace(/^Bird(?:35| S)?\s+/, "") || name : pill.length <= 8 ? pill : pill.split(/\s+/).pop()),
      }),
      h("span", { class: "rf-pill-caret", "aria-hidden": "true" }, icon("chevron")),
    );
  }
  if (!picker.menu.hidden && (picker.lang !== state.prefs.lang || picker.status !== modelState() || picker.health !== state.health)) render();
}
