// ChatGPT-level basics (personal-data.js holds the pure logic, personal-i18n.js the strings, personal.css the look):
//   - « Personnalisation » in Réglages: custom instructions, on/off, kept in the browser prefs (bird.prefs)
//   - « Conversation temporaire »: a switch in the top bar of an empty chat and a calm banner; nothing is written
//   - « Épingler » / « Archiver » in a conversation's « ⋯ » menu, « Conversations archivées » in Réglages
//   - « Lire à voix haute » on an answer: speechSynthesis with an ON-DEVICE voice only (localService), never a
//     network voice; hidden when the device has none for the answer's language. No dictation (Chrome's speech
//     recognition streams the audio to a third party).
// app.js gives the hooks (open, delete, save the index, show a settings section) with setPersonalHooks.

import { $, announce, fmtDate, h, savePrefs, state, store, t, toast } from "./core.js";
import { STRINGS } from "./i18n.js";
import { PERSONAL_STRINGS } from "./personal-i18n.js";
import * as D from "./personal-data.js";
import { deviceCustomNote, syncing } from "./workspace.js";

for (const [lang, strings] of Object.entries(PERSONAL_STRINGS)) Object.assign(STRINGS[lang], strings);

export const { customPayload, isTemp, keepFlags, sideGroups } = D;

let hooks = {};
export const setPersonalHooks = (value) => (hooks = value);

// Icons are constants here, never model output (same drawing rules as core.js: 20×20, stroke 1.6).
const ICONS = {
  // a dashed circle with a clock's hands: a chat that passes (C12: a dashed bubble read as a second « new chat »)
  temp: '<circle cx="10" cy="10" r="6.600" stroke-dasharray="2.600 1.900"/><path d="M10 6.600V10l2.400 1.600"/>',
  pin: '<path d="M7.500 3.500h5M8.500 3.500v4.200L6 10.300v1.500h8v-1.500l-2.500-2.600V3.500M10 11.800v4.700"/>',
  unpin: '<path d="M7.500 3.500h5M8.500 3.500v4.200L6 10.300v1.500h8v-1.500l-2.500-2.600V3.500M10 11.800v4.700M3.500 3.500l13 13"/>',
  archive: '<rect x="3" y="4" width="14" height="3.600" rx="1"/><path d="M4.500 7.600v7a1.500 1.500 0 0 0 1.500 1.500h8a1.500 1.500 0 0 0 1.500-1.500v-7M8 10.800h4"/>',
  restore: '<path d="M4.500 10a5.500 5.500 0 1 0 1.800-4.100M4.500 4v3h3"/>',
  trash: '<path d="M4.500 6h11M8 6V4.200h4V6M6 6l.700 10h6.600L14 6M8.500 9v4.500M11.500 9v4.500"/>',
  speak: '<path d="M3.500 8v4h3l4 3.500v-11l-4 3.500z"/><path d="M13.200 7.600a3.400 3.400 0 0 1 0 4.800M15.300 5.500a6.300 6.300 0 0 1 0 9"/>',
  stop: '<rect class="fill" x="6" y="6" width="8" height="8" rx="1.500"/>',
  shield: '<path d="M10 3l6 2.200v4.300c0 3.600-2.400 6.300-6 7.500-3.600-1.200-6-3.900-6-7.500V5.200z"/><path d="M7.500 10l1.800 1.800 3.200-3.600"/>',
};
function picon(name) {
  const wrap = document.createElement("span");
  wrap.innerHTML = `<svg class="icon" viewBox="0 0 20 20" aria-hidden="true" focusable="false">${ICONS[name]}</svg>`;
  return wrap.firstChild;
}

// ------------------------------------------------------------------ « Personnalisation » (Réglages)

let saveTimer = 0;
function saveCustom(patch, near) {
  state.prefs.custom = { ...D.readCustom(state.prefs), ...patch };
  window.clearTimeout(saveTimer);
  saveTimer = window.setTimeout(() => {
    savePrefs();
    // views.js draws Réglages, where this is typed: already here (not part of the first screen's modules)
    if (near) import("./views.js").then((v) => v.savedNear(near));
  }, 450);
}

function textField(key, value, on) {
  const id = `pz-${key}`;
  const count = h("p", { class: "pz-count num", id: `${id}-count`, "aria-hidden": "true" });
  const said = h("span", { class: "sr-only", id: `${id}-said` });
  const area = h("textarea", {
    id,
    rows: "4",
    maxlength: String(D.MAX_CHARS),
    placeholder: t(`pz.${key}.ph`),
    spellcheck: "true",
    disabled: !on,
    "aria-describedby": `${id}-said`,
  });
  area.value = value;
  const sync = () => {
    const c = D.counter(area.value, state.prefs.lang);
    count.textContent = c.text;
    count.classList.toggle("is-low", c.near);
    said.textContent = t("pz.count.aria", { n: c.n, max: D.MAX_CHARS });
  };
  sync();
  area.addEventListener("input", () => {
    sync();
    saveCustom({ [key]: area.value }, id);
    syncClear();
  });
  return h(
    "div",
    { class: "field pz-field" },
    h("label", { for: id, text: t(`pz.${key}`) }),
    area,
    h("div", { class: "pz-under" }, said, count),
  );
}

let clearBtn = null;
function syncClear() {
  const c = D.readCustom(state.prefs);
  if (clearBtn) clearBtn.hidden = !(c.about || c.style);
}

/** The « Personnalisation » section of Réglages: the switch, the two fields, what they can and cannot change. */
export function personalPanel() {
  const c = D.readCustom(state.prefs);
  const fields = h("div", { class: "pz-fields" }, textField("about", c.about, c.on), textField("style", c.style, c.on));
  fields.classList.toggle("pz-off", !c.on);
  clearBtn = h("button", {
    class: "link pz-clear",
    type: "button",
    text: t("pz.clear"),
    onclick: () => {
      saveCustom({ about: "", style: "" });
      for (const k of ["about", "style"]) {
        const area = $(`pz-${k}`);
        if (area) {
          area.value = "";
          area.dispatchEvent(new Event("input"));
        }
      }
      savePrefs();
      $("pz-about")?.focus();
      announce(t("pz.cleared"));
    },
  });
  syncClear();
  return h(
    "section",
    { class: "panel pz-panel", id: "settings-personal", "aria-labelledby": "pz-title" },
    h("h3", { id: "pz-title", text: t("pz.set.title") }),
    h("p", { class: "hint", text: t(syncing() ? "pz.set.lead.sync" : "pz.set.lead") }),
    h(
      "label",
      { class: "check" },
      h("input", {
        type: "checkbox",
        id: "pz-on",
        role: "switch", // read as a switch; its name is the title alone, the hint its description
        "aria-labelledby": "pz-on-title",
        "aria-describedby": "pz-on-hint",
        checked: c.on,
        onchange: (e) => {
          const on = e.target.checked;
          saveCustom({ on }, "pz-on");
          fields.classList.toggle("pz-off", !on);
          for (const area of fields.querySelectorAll("textarea")) area.disabled = !on;
        },
      }),
      h(
        "span",
        null,
        h("span", { class: "check-title", id: "pz-on-title", text: t("pz.custom.on") }),
        h("span", { class: "hint", id: "pz-on-hint", text: t("pz.custom.on.hint") }),
      ),
    ),
    fields,
    deviceCustomNote(), // the synced account's text won: this device's own, once, with « Utiliser celui-ci »
    h("p", { class: "pz-safe" }, picon("shield"), h("span", { text: t("pz.safe") })),
    clearBtn,
  );
}

// ------------------------------------------------------------------ « Conversations archivées »

/** The archived conversations (Réglages), or null when there are none: open, restore, delete. */
export function archivedPanel() {
  const list = D.archived(state.convs);
  if (!list.length) return null;
  return h(
    "section",
    { class: "panel pz-panel", id: "settings-archived", "aria-labelledby": "pz-arch-title", tabindex: "-1" },
    h("h3", { id: "pz-arch-title", text: t("pz.arch.title") }),
    h("p", { class: "hint", text: t("pz.arch.lead") }),
    h(
      "ul",
      { class: "pz-arch-list" },
      list.map((c) => {
        const title = c.title || t("side.untitled");
        return h(
          "li",
          { class: "pz-arch-row", "data-arch": c.id },
          h(
            "button",
            { class: "pz-arch-open", type: "button", "aria-label": t("pz.arch.open", { title }), onclick: () => hooks.openConv?.(c.id) },
            h("span", { class: "pz-arch-name", text: title }),
            h("span", { class: "pz-arch-date", text: fmtDate(c.updated) }),
          ),
          h(
            "button",
            { class: "btn btn-outline btn-small", type: "button", "data-pz": "restore", "aria-label": t("pz.restore.aria", { title }), onclick: () => restore(c.id, title) },
            picon("restore"),
            h("span", { class: "btn-label", text: t("pz.restore") }),
          ),
          h(
            "button",
            { class: "btn btn-quiet btn-icon btn-small btn-danger", type: "button", "data-pz": "delete", "aria-label": t("pz.delete.aria", { title }), title: t("pz.delete"), onclick: () => remove(c.id, title) },
            picon("trash"),
          ),
        );
      }),
    ),
  );
}

/** Draw the archived section again in place (or take it away), focus on the next row when one was used. */
function redrawArchived(focusAfter) {
  const old = $("settings-archived");
  const order = old ? [...old.querySelectorAll("[data-arch]")].map((li) => li.dataset.arch) : [];
  const next = archivedPanel();
  if (old) {
    if (next) old.replaceWith(next);
    else old.remove();
  }
  syncArchivedLink();
  if (!focusAfter) return;
  const at = order.indexOf(focusAfter);
  const rows = next ? [...next.querySelectorAll("[data-arch]")] : [];
  const target = rows[Math.min(Math.max(at, 0), rows.length - 1)];
  (target?.querySelector(".pz-arch-open") || $("pz-title") || $("set-title"))?.focus({ preventScroll: true });
}

function restore(id, title) {
  state.convs = D.setFlag(state.convs, id, "arch", false);
  hooks.saveIndex?.();
  hooks.flagged?.(id);
  redrawArchived(id);
  announce(t("pz.restored", { title }));
}

function remove(id, title) {
  hooks.deleteConv?.(id, title); // with its « Annuler » toast
  redrawArchived(id);
}

/** « Archivées · 2 » under the list, only while some are archived: Réglages, on that section. */
export function syncArchivedLink() {
  const foot = document.querySelector(".side-foot");
  if (!foot) return;
  let link = $("pz-arch-link");
  if (!link) {
    link = h("button", { id: "pz-arch-link", class: "link pz-arch-link", type: "button", onclick: () => hooks.showArchived?.() });
    foot.prepend(link); // above the navigation, alone (« Effacer » moved to Réglages › Données)
  }
  const n = D.archived(state.convs).length;
  link.hidden = !n;
  link.textContent = t("pz.arch.link", { n });
}

// ------------------------------------------------------------------ pin and archive (the « ⋯ » menu)

/** The two menu items of a row; `close` is app.js's own (menu state, outside-click listener). */
export function menuItems(c, close) {
  const title = c.title || t("side.untitled");
  const item = (act, name, label, run) =>
    h(
      "button",
      { class: "btn btn-quiet btn-small", type: "button", role: "menuitem", tabindex: "-1", "data-conv-act": act, onclick: run },
      picon(name),
      h("span", { class: "btn-label", text: label }),
    );
  return [
    item("pin", c.pin ? "unpin" : "pin", t(c.pin ? "pz.unpin" : "pz.pin"), () => {
      close(c.id);
      state.convs = D.setFlag(state.convs, c.id, "pin", !c.pin);
      hooks.saveIndex?.();
      hooks.flagged?.(c.id);
      announce(c.pin ? t("pz.unpin") : t("pz.pinned", { title }));
    }),
    item("archive", "archive", t("pz.archive"), () => {
      close(null);
      archive(c.id, title);
    }),
  ];
}

function archive(id, title) {
  state.convs = D.setFlag(state.convs, id, "arch", true);
  hooks.saveIndex?.();
  hooks.flagged?.(id);
  if (state.conv?.id === id) hooks.openConv?.(null); // the open one goes: a new chat, as ChatGPT
  syncArchivedLink();
  const search = $("conv-search");
  (search && !search.closest("[hidden]") ? search : $("btn-new-top"))?.focus({ preventScroll: true });
  toast(t("pz.archived", { title }), "ok", {
    ms: 8000,
    action: { label: t("act.undo"), run: () => restore(id, title) },
  });
}

// ------------------------------------------------------------------ « Conversation temporaire »

/** The top-bar switch (an empty chat only) and the calm banner of a temporary chat; called by updateTop. */
export function syncTemp() {
  const conv = state.conv;
  let sw = $("pz-temp");
  if (!sw) {
    sw = h(
      "button",
      { id: "pz-temp", class: "btn btn-quiet pz-temp-btn", type: "button", onclick: toggleTemp },
      picon("temp"),
      h("span", { class: "pz-temp-word" }), // « Temporaire », shown while it is on (a clear active state)
    );
    $("btn-new-top")?.before(sw);
  }
  const on = isTemp(conv);
  sw.hidden = !D.tempSwitchShown(conv, state.view);
  sw.setAttribute("aria-pressed", String(on));
  sw.setAttribute("aria-label", t("pz.temp"));
  sw.title = t("top.temp.tip"); // a large screen's tooltip; a phone reaches it in the model menu (personal.css)
  sw.querySelector(".pz-temp-word").textContent = t("top.temp.short");
  sw.classList.toggle("is-on", on);
  // an empty temporary chat: the home's title becomes « Conversation temporaire » with one short line under it (the
  // promise and the question step aside, as ChatGPT does); once it has messages, one quiet line above them
  const empty = $("empty");
  const fresh = on && !(conv?.turns || []).length;
  let hero = $("pz-temp-hero");
  if (!hero && empty) {
    hero = h(
      "div",
      { id: "pz-temp-hero", class: "pz-temp-hero" },
      h("h2", { id: "pz-temp-title", class: "empty-title pz-temp-title" }),
      h("p", { class: "pz-temp-lead" }),
    );
    empty.querySelector(".empty-title")?.after(hero);
  }
  if (empty) {
    empty.toggleAttribute("data-temp", fresh);
    empty.setAttribute("aria-labelledby", fresh ? "pz-temp-title" : "empty-title");
  }
  if (hero && fresh) {
    hero.querySelector("h2").textContent = t("pz.temp");
    hero.querySelector("p").textContent = t("pz.temp.banner");
  }
  let banner = $("pz-temp-banner");
  if (!banner) {
    banner = h("div", { id: "pz-temp-banner", class: "pz-temp" });
    empty?.before(banner);
  }
  banner.hidden = !on || fresh;
  if (on) {
    const custom = Object.keys(customPayload(state.prefs)).length > 0;
    banner.replaceChildren(
      picon("temp"),
      h(
        "p",
        null,
        h("strong", { text: t("pz.temp") }),
        h("span", { text: ` — ${t("pz.temp.banner")}` }),
        custom && h("span", { text: ` ${t("pz.temp.personal")}` }),
      ),
    );
  }
  // a reading that belongs to another conversation stops when that one is left
  if (speaking && !(conv?.turns || []).some((x) => x.id === speaking)) stopSpeaking();
}

/** The switch for the model menu (a phone, C12): shown where the top bar's would be, its state, the same toggle. */
export const tempControl = () => ({
  shown: D.tempSwitchShown(state.conv, state.view),
  on: isTemp(state.conv),
  label: t("pz.temp"),
  hint: t("top.temp.tip"),
  toggle: toggleTemp,
});

function toggleTemp() {
  const conv = state.conv;
  if (!conv) return;
  if ((conv.turns || []).length) {
    // leaving a temporary chat that has messages: it is gone, a new (normal) chat starts, as ChatGPT does
    if (isTemp(conv)) hooks.openConv?.(null);
    announce(t("pz.temp.ended"));
  } else {
    conv.temp = !conv.temp;
    syncTemp();
    announce(t(conv.temp ? "pz.temp.started" : "pz.temp.ended"));
  }
  $("composer-input")?.focus({ preventScroll: true });
}

// ------------------------------------------------------------------ « Lire à voix haute »

const synth = () => (typeof window !== "undefined" && "speechSynthesis" in window ? window.speechSynthesis : null);
let voices = [];
let speaking = null; // id of the answer being read
let run = 0; // a stop or a new reading makes the old utterances' end events stale

/** Read the device's voices now and whenever they change; `onChange` draws the answers again (the button appears). */
export function initSpeech(onChange) {
  const s = synth();
  if (!s) return;
  const load = () => {
    const before = voices.filter((v) => v.localService === true).length;
    try {
      voices = s.getVoices() || [];
    } catch {
      voices = [];
    }
    if (voices.filter((v) => v.localService === true).length !== before) onChange?.();
  };
  load();
  s.addEventListener?.("voiceschanged", load);
  window.addEventListener("pagehide", stopSpeaking);
}

function syncSpeakButtons() {
  for (const b of document.querySelectorAll("[data-speak]")) {
    const on = b.dataset.speak === speaking;
    b.setAttribute("aria-pressed", String(on));
    const label = t(on ? "pz.speak.stop" : "pz.speak");
    b.setAttribute("aria-label", label);
    b.title = on ? label : t("pz.speak.tip");
    b.replaceChildren(picon(on ? "stop" : "speak"));
    b.classList.toggle("is-on", on);
  }
}

export function stopSpeaking() {
  run += 1;
  speaking = null;
  synth()?.cancel();
  syncSpeakButtons();
}

function speak(id, text, voice) {
  const s = synth();
  if (!s) return;
  stopSpeaking();
  const mine = run;
  speaking = id;
  const parts = D.speechChunks(text);
  const done = () => {
    if (mine !== run) return; // stopped, or another answer started
    speaking = null;
    syncSpeakButtons();
  };
  parts.forEach((part, i) => {
    const u = new SpeechSynthesisUtterance(part);
    u.voice = voice;
    u.lang = voice.lang;
    if (i === parts.length - 1) u.onend = done;
    u.onerror = done;
    s.speak(u);
  });
  syncSpeakButtons();
}

/** The « Lire à voix haute » button of an answer, or null: no text, no speech engine, or no on-device voice for its
 * language (a network voice would send the answer away: never used). */
export function speakButton(turn) {
  if (!synth()) return null;
  const text = D.speechText(turn?.answer?.content);
  if (!text) return null;
  const voice = D.pickVoice(voices, D.textLang(text, state.conv?.lang || state.prefs.lang));
  if (!voice) return null;
  const on = speaking === turn.id;
  return h(
    "button",
    {
      class: `btn btn-quiet btn-icon btn-small${on ? " is-on" : ""}`,
      type: "button",
      "data-act": "speak",
      "data-speak": turn.id,
      "aria-pressed": String(on),
      "aria-label": t(on ? "pz.speak.stop" : "pz.speak"),
      title: on ? t("pz.speak.stop") : t("pz.speak.tip"),
      onclick: () => (speaking === turn.id ? stopSpeaking() : speak(turn.id, text, voice)),
    },
    picon(on ? "stop" : "speak"),
  );
}

// ------------------------------------------------------------------ « Personnalisé · Pourquoi ? » (docs/PERSONALIZATION.md)

ICONS.feather = '<path d="M15.500 4.500c-4.500 0-8 3.500-8.500 8l-2 3"/><path d="M15.500 4.500c0 4.500-3 8-7.500 8.500M9 9.500h4"/>';

/** The fields of « Votre ton » a turn applied, as the popover's words (from the server's ``applied``, never guessed). */
export function whyLines(applied, voice) {
  if (!applied || typeof applied !== "object") return [];
  const v = D.readVoice({ voice });
  const out = [];
  for (const f of applied.voice || []) {
    const k = String(f).replace(/^voice\./, "");
    if (k === "name" || k === "audience") out.push(t(`pz.why.f.${k}`));
    else if (D.VOICE[k] && v[k] !== D.VOICE[k][0]) out.push(t(`pz.why.f.${k}.${v[k]}`));
  }
  if ((applied.hints || []).length) out.push(t("pz.why.theme"));
  const n = Number(applied.n_notes) || 0;
  if (n) out.push(n === 1 ? t("pz.why.notes.one") : t("pz.why.notes", { n }));
  if (applied.custom) out.push(t("pz.why.custom"));
  return out.filter((x) => x && !x.startsWith("pz."));
}

/** The badge under an answer the person's settings shaped, and its « Pourquoi ? » panel: what applied, « Ajuster »
 * (Réglages › Personnalisation), « Pas cette fois » (the same question again, without any personalization). */
export function personalBadge(turn) {
  const lines = whyLines(turn?.personal?.applied, state.prefs.voice);
  if (!lines.length || turn.status === "running") return null;
  const open = !!turn.ui?.whyOpen;
  const id = `why-${turn.id}`;
  const toggle = () => {
    turn.ui = { ...(turn.ui || {}), whyOpen: !open };
    hooks.redraw?.(turn);
    requestAnimationFrame(() => document.querySelector(`[data-why="${CSS.escape(turn.id)}"]`)?.focus());
  };
  return h(
    "span",
    { class: "pz-why-wrap" },
    h(
      "button",
      { class: `btn btn-quiet btn-small pz-why${open ? " is-on" : ""}`, type: "button", "data-act": "why", "data-why": turn.id, "aria-expanded": String(open), "aria-controls": id, "aria-label": t("pz.why.aria"), title: t("pz.why.aria"), onclick: toggle },
      picon("feather"),
      h("span", { class: "btn-label", text: t("pz.why.badge") }),
    ),
    open
      ? h(
          "div",
          { class: "pz-why-pop", id, role: "region", "aria-label": t("pz.why.title") },
          h("p", { class: "pz-why-title", text: t("pz.why.title") }),
          h("ul", { class: "pz-why-list" }, lines.map((l) => h("li", { text: l }))),
          h(
            "div",
            { class: "pz-why-acts" },
            h("button", { class: "btn btn-outline btn-small", type: "button", "data-act": "why-adjust", text: t("pz.why.adjust"), onclick: () => hooks.showPersonal?.("settings-voice") }),
            h("button", { class: "btn btn-quiet btn-small", type: "button", "data-act": "why-notnow", title: t("pz.why.notnow.tip"), text: t("pz.why.notnow"), onclick: () => hooks.regenerateWithout?.(turn) }),
          ),
        )
      : null,
  );
}

// ------------------------------------------------------------------ habits, proposals and discoveries

const readH = () => D.readHabits(store.get(D.HABITS_KEY));
const readL = () => D.readLog(store.get(D.SUGGEST_KEY));
const saveL = (l) => store.set(D.SUGGEST_KEY, JSON.stringify(l));

/** One click counted (« Plus court », a deck theme, a reasoning level chosen by hand): never in a temporary chat. */
export function noteHabit(key, conv = state.conv) {
  if (!conv?.id || isTemp(conv) || conv.nopers) return;
  store.set(D.HABITS_KEY, JSON.stringify(D.record(readH(), key, conv.id)));
}

/** A conversation deleted or kept out of personalization: its clicks go. */
export function forgetHabits(convId) {
  if (store.get(D.HABITS_KEY)) store.set(D.HABITS_KEY, JSON.stringify(D.forgetConv(readH(), convId)));
}

/** The one proposal (or discovery) the next request may carry, or "": the model then decides to offer it. */
export function prefCandidate(conv, ctx = {}) {
  if (!ctx.perso || !conv) return "";
  const turns = conv.turns || [];
  const last = [...turns].reverse().find((x) => x.role === "assistant" && x.status !== "running");
  return D.candidate(readH(), readL(), {
    ...ctx,
    conv: conv.id,
    lang: state.prefs.lang,
    temp: isTemp(conv),
    nopers: !!conv.nopers,
    userMessages: turns.filter((x) => x.role === "user").length,
    error: last?.status === "error",
    voice: D.readVoice(state.prefs),
    defaults: D.readDefaults(state.prefs),
    voiceNeutral: !D.voicePayload(state.prefs),
    convCount: (state.convs || []).length,
    usedRecall: readH().ev.some((e) => e.k === "recall.used"),
  });
}

function prefQuestion(key) {
  const fx = D.effect(key);
  if (fx?.field === "theme_deck") return t("pz.pref.theme", { name: t(`pz.theme.${fx.value}`) });
  if (fx?.field === "reflexion") return t("pz.pref.reflexion", { name: t(`pz.rf.${fx.value}`) });
  const k = `pz.pref.${key.replace("=", ".")}`;
  return t(k);
}

/** The person said yes: the typed setting changes (provenance « confirmed »), undoable for ten seconds. */
function acceptPref(key, conv) {
  const fx = D.effect(key);
  const before = { voice: state.prefs.voice && { ...state.prefs.voice }, defaults: state.prefs.defaults && { ...state.prefs.defaults } };
  if (fx?.layer === "voice") Object.assign(state.prefs, D.setVoice(state.prefs, fx.field, fx.value, "confirmed", Date.now(), conv?.id || null));
  else if (fx?.layer === "defaults") {
    Object.assign(state.prefs, D.setDefault(state.prefs, fx.field, fx.value, "confirmed"));
    if (fx.field === "reflexion") hooks.setReflexion?.(fx.value);
  }
  savePrefs();
  toast(t("pz.pref.done"), "ok", {
    ms: 10000,
    action: {
      label: t("act.undo"),
      run: () => {
        if (before.voice) state.prefs.voice = before.voice;
        else delete state.prefs.voice;
        if (before.defaults) state.prefs.defaults = before.defaults;
        else delete state.prefs.defaults;
        savePrefs();
        announce(t("pz.pref.undone"));
      },
    },
  });
}

const SHORTER = { fr: "Raccourcis ta réponse précédente.", en: "Make your previous answer shorter." };

/** The proposal the model kept after this answer (``answer.pref``): one discreet row after the next steps, with the
 * page's own words (never the model's). Oui · Non merci · Pas cette fois; a discovery has its own action. */
export function prefChip(turn, onSuggest) {
  const key = turn?.answer?.pref;
  if (!key || turn.status === "running") return null;
  const conv = state.conv;
  const said = turn.ui?.pref; // "yes" | "no" | "later": answered, the row goes (or leaves its one follow-up)
  if (!turn.ui?.prefShown) {
    turn.ui = { ...(turn.ui || {}), prefShown: true };
    saveL(D.shown(readL(), key, conv?.id || ""));
  }
  const answer = (a) => {
    saveL(D.answered(readL(), key, a));
    turn.ui = { ...(turn.ui || {}), pref: a };
    if (a === "yes") {
      if (key === "discover.voice" || key === "discover.memory") hooks.showPersonal?.(key === "discover.memory" ? "settings-memory" : "settings-voice");
      else if (key === "discover.recall") hooks.fillComposer?.(t("pz.pref.try.text"));
      else acceptPref(key, conv);
    }
    hooks.redraw?.(turn);
  };
  if (said === "yes" && key === "voice.length=short" && onSuggest)
    return h(
      "div",
      { class: "chips-row pz-pref-after" },
      h(
        "button",
        { class: "mchip", type: "button", "data-act": "pref-shorter", onclick: () => onSuggest(SHORTER[state.prefs.lang === "en" ? "en" : "fr"]) },
        h("span", { class: "mchip-arrow", "aria-hidden": "true" }, "↳"),
        h("span", { class: "mchip-text", text: t("pz.pref.shorter") }),
      ),
    );
  if (said) return null;
  const q = key.startsWith("discover.") ? t(`pz.pref.${key}`) : prefQuestion(key);
  if (!q || q.startsWith("pz.")) return null;
  const yes = key === "discover.recall" ? t("pz.pref.try") : key.startsWith("discover.") ? t("pz.pref.see") : t("pz.pref.yes");
  return h(
    "div",
    { class: "pz-pref", role: "group", "aria-label": t("pz.pref.aria"), "data-pref": key },
    h("span", { class: "pz-pref-tag" }, picon("feather"), h("span", { text: t("pz.pref.label") })),
    h("span", { class: "pz-pref-q", text: q }),
    h(
      "span",
      { class: "pz-pref-acts" },
      h("button", { class: "btn btn-outline btn-small", type: "button", "data-act": "pref-yes", text: yes, onclick: () => answer("yes") }),
      h("button", { class: "btn btn-quiet btn-small", type: "button", "data-act": "pref-no", text: t("pz.pref.no"), onclick: () => answer("no") }),
      key.startsWith("discover.") ? null : h("button", { class: "btn btn-quiet btn-small", type: "button", "data-act": "pref-later", text: t("pz.pref.later"), onclick: () => answer("later") }),
    ),
  );
}

/** After the consent sheet (or a sign-in), once: « Faisons connaissance » (two taps), never again after a choice. */
export function maybeFirstDay({ on, name } = {}) {
  if (!on || store.get("bird.j0") || D.voicePayload(state.prefs)) return;
  import("./personal-ui.js").then((m) => m.openFirstDay({ name }));
}
