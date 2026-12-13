// The composer's reasoning slider and the reasoning summary of an answer.
import { activeMode, modelLabel, h, icon, state, t } from "./core.js";
import { STRINGS } from "./i18n.js";
import { BIRDS, CHOICES, LEVELS, availableChoices, flightFacts, flightMetaKeys, flightShown, flightTagKeys, isLimited, normalizeChoice, offReason } from "./reflexion-data.js";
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
  // The limit is already explained inside this popover.
  for (const el of [...(document.getElementById("toasts")?.children || [])])
    if ([t("rf.local.adapted"), t("rf.plan.adapted")].includes(el.dataset?.text)) el.remove();
  const phone = window.matchMedia("(max-width: 640px)").matches;
  const box = picker.button.getBoundingClientRect();
  // fixed, never absolute: the dock scrolls and would clip a popover (the photo menu's lesson); a phone gets a sheet
  picker.menu.style.insetInlineStart = phone ? "" : `${Math.max(12, Math.min(box.left, window.innerWidth - 352))}px`;
  picker.menu.style.insetBlockEnd = phone ? "" : `${Math.max(12, window.innerHeight - box.top + 8)}px`;
  picker.menu.hidden = false;
  picker.scrim.hidden = !phone;
  picker.button.setAttribute("aria-expanded", "true");
  document.addEventListener("pointerdown", outside, true);
  if (byKeyboard) picker.ui.range.focus({preventScroll:true});
  else picker.menu.focus({preventScroll:true});
}

function renderMenu() {
  picker.lang = state.prefs.lang;
  const title = h("strong",{id:"rf-current"});
  const hint = h("span",{class:"rf-description","aria-hidden":"true"});
  const model = h("span",{class:"rf-model"});
  const note = h("p",{id:"rf-local-note",class:"rf-local-note"});
  const summary = h("span",{id:"rf-summary",class:"sr-only"});
  const range = h("input",{id:"rf-range",type:"range",min:0,step:1,"aria-labelledby":"rf-menu-title",
    "aria-describedby":"rf-summary rf-local-note",oninput:()=>{
      const key = choices()[Number(range.value)];
      if (key && key !== state.reflexion) picker.onPick(key);
      syncMenu();
    }});
  const stops = h("span",{class:"rf-stops","aria-hidden":"true"});
  const thumb = h("span",{class:"rf-thumb","aria-hidden":"true"});
  // The native range selects whole levels. The visible bird follows the pointer between stops.
  for (const name of ["transitionrun", "transitioncancel", "transitionend"]) {
    thumb.addEventListener(name, e => {
      if (e.propertyName === "left") stops.classList.toggle("rf-sliding", name === "transitionrun");
    });
  }
  let drag;
  range.addEventListener("pointerdown", e => {
    if (!e.isPrimary || e.button !== 0) return;
    const box = range.getBoundingClientRect(), r = thumb.offsetWidth / 2;
    const offset = e.clientX - thumb.getBoundingClientRect().left - r;
    drag = {id:e.pointerId, start:e.clientX, left:box.left + r + (Math.abs(offset) < r ? offset : 0), width:box.width - 2*r};
    range.setPointerCapture(e.pointerId);
  });
  range.addEventListener("pointermove", e => {
    if (drag?.id !== e.pointerId || !(drag.width > 0)) return;
    if (!drag.moved && Math.abs(drag.start - e.clientX) < 2) return;
    drag.moved = true;
    thumb.style.setProperty("--point", Math.max(0, Math.min(1, (e.clientX - drag.left) / drag.width)));
    thumb.classList.add("rf-held");
  });
  const release = e => {
    if (drag?.id !== e.pointerId) return;
    drag = null;
    thumb.classList.remove("rf-held");
  };
  for (const name of ["pointerup", "pointercancel", "lostpointercapture"]) range.addEventListener(name, release);
  picker.ui = {range,title,hint,model,summary,note,stops,thumb};
  picker.menu.replaceChildren(h("span",{id:"rf-menu-title",class:"sr-only",text:t("rf.menu")}),
    h("div",{class:"rf-heading"},title,model),hint,h("div",{class:"rf-track"},stops,thumb,range),summary,note);
  syncMenu();
}

// The scale contains only the levels the current model supports, including sparse local lists.
const choices = () => availableChoices(state.reflexionLimits);

function syncMenu() {
  const ui = picker.ui;
  if (!ui) return;
  const levels = choices();
  const i = Math.max(0,levels.indexOf(state.reflexion)), key = levels[i];
  const label = key === "auto" ? nameOf(key) : t("rf.level."+key+".label");
  const hint = key === "auto" ? t("rf.slider.auto") : t("rf.level."+key+".hint");
  const effort = modelData?.capsOf(state.prefs.hostedModel || modelData.DEFAULT_MODEL,state.health,activeMode())?.effortLevels?.[key];
  const lim = state.reflexionLimits;
  const why = isLimited(lim) && offReason(lim,LEVELS.find(k=>!levels.includes(k)));
  ui.note.hidden = !why;
  ui.note.textContent = !why ? "" : lim.plan
    ? t("rf.plan.limit", { name: t(`rf.level.${lim.levels.at(-1)}.label`) })
    : t("rf.local.adapted")+" · "+t(why.key,why.vars);
  ui.summary.textContent = effort && effort !== "off" ? hint+" · "+t("rf.effort."+effort) : hint;
  ui.title.textContent = label;
  ui.model.textContent = document.getElementById("md-button")?.querySelector(".md-pill-name")?.textContent || modelLabel();
  const brief = {
    fr: ["Bird choisit selon votre demande", "Une réponse directe", "E-mails et résumés", "Calculs, comparaisons et code", "Analyse et relecture", "Recherche et tâches longues"],
    en: ["Bird chooses for each request", "A direct answer", "Emails and summaries", "Calculations, comparisons and code", "Analysis and review", "Research and longer tasks"],
  };
  ui.hint.textContent = (brief[state.prefs.lang] || brief.en)[CHOICES.indexOf(key)];
  if (ui.scale !== levels.join()) {
    ui.scale = levels.join();
    ui.range.max = String(levels.length-1);
    ui.points = levels.map(k=>h("span",{"data-level":k},birdIcon(k)));
    ui.stops.replaceChildren(...ui.points);
  }
  ui.points.forEach((point,n)=>point.setAttribute("data-state", n===i ? "current" : n<i ? "past" : "next"));
  ui.thumb.style.setProperty("--stop", i / Math.max(1, levels.length - 1));
  if (ui.thumb.dataset.level !== key) {
    ui.thumb.setAttribute("data-level", key);
    ui.thumb.replaceChildren(birdIcon(key));
  }
  if (ui.range.value !== String(i)) ui.range.value = String(i);
  ui.range.setAttribute("aria-valuetext",label);
  ui.range.title = ui.summary.textContent;
}

function onKey(e) {
  if (e.key === "Escape" || e.key === "Enter") {
    e.preventDefault();
    close();
  } else if (e.key === "Tab") {
    if (e.target === picker.menu && !e.shiftKey) {
      e.preventDefault();
      picker.ui.range.focus();
    } else close(false);
  }
}

/** Wires the picker into the composer row (``slot``); ``onPick(choice)`` stores the choice and redraws. */
export function mountPicker(slot, onPick) {
  const button = h("button", {
    id: "rf-button",
    class: "rf-pill",
    type: "button",
    "aria-haspopup": "dialog",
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
