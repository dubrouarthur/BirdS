// « Votre ton », « Vos habitudes », « Vos données » in Réglages › Personnalisation, and the first-day step after the
// consent sheet (« Faisons connaissance », two taps). docs/PERSONALIZATION.md. Loaded with Réglages (views.js) or on
// the first day only: never on the first screen. Pure logic in personal-data.js.

import { $, announce, h, savePrefs, state, store, t, toast } from "./core.js";
import * as D from "./personal-data.js";

const LABEL_KEYS = ["address", "length", "layout", "warmth", "emoji"];

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const day = (ms) => {
  try {
    return new Intl.DateTimeFormat(lang() === "en" ? "en-GB" : "fr-FR", { day: "numeric", month: "short", year: "numeric" }).format(new Date(ms));
  } catch {
    return "";
  }
};

function setPrefs(next, near) {
  Object.assign(state.prefs, next);
  savePrefs();
  if (near) announce(near);
}

/** A row of segmented choices (one radiogroup: arrows move and select, one Tab stop), 44 px targets. */
function segmented(field, value, onPick) {
  const values = D.VOICE[field];
  const id = `pz-v-${field}`;
  const group = h("div", { class: "pz-seg", role: "radiogroup", "aria-labelledby": `${id}-l`, id });
  const pick = (v, focus) => {
    for (const b of group.querySelectorAll("[role=radio]")) {
      const on = b.dataset.v === v;
      b.setAttribute("aria-checked", String(on));
      b.tabIndex = on ? 0 : -1;
      if (on && focus) b.focus();
    }
    onPick(v);
  };
  for (const v of values)
    group.append(
      h("button", {
        type: "button",
        role: "radio",
        class: "pz-seg-b",
        "data-v": v,
        "data-k": `voice-${field}-${v}`,
        "aria-checked": String(v === value),
        tabindex: v === value ? "0" : "-1",
        text: t(`pz.voice.${field}.${v}`),
        onclick: () => pick(v, false),
      }),
    );
  group.addEventListener("keydown", (e) => {
    const dir = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
    if (!dir) return;
    e.preventDefault();
    const cur = values.indexOf(group.querySelector('[aria-checked="true"]')?.dataset.v ?? values[0]);
    pick(values[(cur + dir + values.length) % values.length], true);
  });
  return group;
}

function provLine(v, field) {
  const p = v.prov?.[field];
  if (!p?.at) return null;
  return h("p", { class: "pz-prov", text: t(p.src === "confirmed" ? "pz.voice.prov.confirmed" : "pz.voice.prov.you", { date: day(p.at) }) });
}

/** « Votre ton »: the typed fields, a live preview drawn by the same templates as the prompt, the reset. */
export function voicePanel() {
  const v = D.readVoice(state.prefs);
  const preview = h("p", { class: "pz-preview", id: "pz-voice-preview", "aria-live": "polite" });
  const draw = () => (preview.textContent = D.previewText(D.readVoice(state.prefs), lang()));
  draw();
  const set = (field, value) => {
    setPrefs(D.setVoice(state.prefs, field, value, "you"));
    draw();
  };
  const rows = LABEL_KEYS.filter((k) => !(k === "address" && lang() === "en" && v.address === "auto")).map((field) =>
    h(
      "div",
      { class: "pz-vrow", "data-field": field },
      h("p", { class: "pz-vlabel", id: `pz-v-${field}-l`, text: t(`pz.voice.${field}`) }),
      segmented(field, v[field], (val) => set(field, val)),
      provLine(v, field),
    ),
  );
  const text = (field) => {
    const input = h("input", {
      type: "text",
      id: `pz-v-${field}`,
      maxlength: String(D.MAX_NAME),
      autocomplete: field === "name" ? "given-name" : "off",
      placeholder: t(`pz.voice.${field}.ph`),
      value: v[field],
    });
    let timer = 0;
    input.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(() => set(field, input.value), 400);
    });
    return h("div", { class: "field pz-vtext" }, h("label", { for: `pz-v-${field}`, text: t(`pz.voice.${field}`) }), input);
  };
  return h(
    "section",
    { class: "panel pz-panel pz-voice", id: "settings-voice", "aria-labelledby": "pz-voice-title" },
    h("h3", { id: "pz-voice-title", text: t("pz.voice.title") }),
    h("p", { class: "hint", text: t("pz.voice.lead") }),
    ...rows,
    h("div", { class: "pz-vtexts" }, text("name"), text("audience")),
    h("div", { class: "pz-preview-box" }, h("p", { class: "pz-vlabel", text: t("pz.voice.preview") }), preview),
    h("p", { class: "hint pz-temp-note", text: t("pz.voice.temp") }),
    h("button", {
      class: "link pz-clear",
      type: "button",
      "data-act": "voice-reset",
      text: t("pz.voice.reset"),
      onclick: () => {
        delete state.prefs.voice;
        savePrefs();
        $("settings-voice")?.replaceWith(voicePanel());
        announce(t("pz.voice.reset.done"));
        $("settings-voice")?.querySelector("[role=radio][tabindex='0']")?.focus();
      },
    }),
  );
}

/** « Vos habitudes » (folded): the defaults accepted from a proposal, each with « Retirer »; the counters' reset. */
export function habitsPanel() {
  const d = D.readDefaults(state.prefs);
  const rows = [];
  if (d.theme_deck) rows.push(["theme_deck", t("pz.habits.theme", { name: t(`pz.theme.${d.theme_deck}`) })]);
  if (d.reflexion) rows.push(["reflexion", t("pz.habits.reflexion", { name: t(`pz.rf.${d.reflexion}`) })]);
  const list = rows.length
    ? h(
        "ul",
        { class: "pz-habits" },
        rows.map(([key, what]) =>
          h(
            "li",
            { class: "pz-habit", "data-habit": key },
            h("span", { text: what }),
            d.prov[key]?.at ? h("span", { class: "pz-prov", text: t("pz.voice.prov.confirmed", { date: day(d.prov[key].at) }) }) : null,
            h("button", {
              class: "btn btn-quiet btn-small",
              type: "button",
              "aria-label": t("pz.habits.remove.aria", { what }),
              text: t("pz.habits.remove"),
              onclick: () => {
                setPrefs(D.setDefault(state.prefs, key, null, "you"), t("pz.pref.undone"));
                $("settings-habits")?.replaceWith(habitsPanel());
                $("settings-habits")?.setAttribute("open", "");
              },
            }),
          ),
        ),
      )
    : h("p", { class: "hint", text: t("pz.habits.empty") });
  return h(
    "details",
    { class: "panel pz-panel pz-habits-box", id: "settings-habits" },
    h("summary", null, h("h3", { class: "pz-sum", text: t("pz.habits.title") })),
    h("p", { class: "hint", text: t("pz.habits.lead") }),
    list,
    h("button", {
      class: "link pz-clear",
      type: "button",
      "data-act": "habits-reset",
      text: t("pz.habits.reset"),
      onclick: () => {
        store.set(D.HABITS_KEY, null);
        store.set(D.SUGGEST_KEY, null);
        announce(t("pz.habits.reset.done"));
        toast(t("pz.habits.reset.done"), "ok");
      },
    }),
  );
}

/** « Vos données »: « Tout oublier » (type the word), the toast only after the server said yes. */
export function dataPanel({ forgetServer } = {}) {
  const word = t("pz.forget.word");
  const box = h("div", { class: "pz-forget", hidden: true, role: "group", "aria-labelledby": "pz-forget-q" });
  const input = h("input", { type: "text", id: "pz-forget-input", autocomplete: "off", "aria-label": t("pz.forget.field"), spellcheck: "false" });
  const go = h("button", { class: "btn btn-outline", type: "button", disabled: true, "data-act": "forget-go", text: t("pz.forget.go") });
  input.addEventListener("input", () => (go.disabled = input.value.trim().toLowerCase() !== word));
  go.addEventListener("click", async () => {
    go.disabled = true;
    let server = true;
    if (forgetServer) server = await forgetServer();
    if (server === false) {
      toast(t("pz.forget.failed"), "error");
      go.disabled = false;
      return;
    }
    delete state.prefs.voice;
    delete state.prefs.defaults;
    savePrefs();
    store.set(D.HABITS_KEY, null);
    store.set(D.SUGGEST_KEY, null);
    box.hidden = true;
    input.value = "";
    $("settings-voice")?.replaceWith(voicePanel());
    $("settings-habits")?.replaceWith(habitsPanel());
    toast(t(server === "local" ? "pz.forget.local" : "pz.forget.done"), "ok");
    announce(t(server === "local" ? "pz.forget.local" : "pz.forget.done"));
  });
  box.append(
    h("p", { id: "pz-forget-q", class: "pz-forget-q", text: t("pz.forget.ask", { word }) }),
    input,
    h("div", { class: "pz-forget-acts" }, go, h("button", { class: "btn btn-quiet", type: "button", text: t("pz.cancel"), onclick: () => ((box.hidden = true), $("pz-forget-open")?.focus()) })),
  );
  return h(
    "section",
    { class: "panel pz-panel pz-data", id: "settings-pz-data", "aria-labelledby": "pz-data-title" },
    h("h3", { id: "pz-data-title", text: t("pz.data.title") }),
    h("button", { class: "btn btn-outline btn-small", type: "button", id: "pz-forget-open", "data-act": "forget-all", text: t("pz.forget.btn"), onclick: () => ((box.hidden = false), input.focus()) }),
    box,
    h("p", { class: "hint", text: t("pz.forget.foot") }),
  );
}

// ------------------------------------------------------------------ first day (after the consent sheet)

/** « Faisons connaissance »: the first name (prefilled), tu/vous (French), the length; Continuer or Passer. Shown
 * once, never again after either button. */
export function openFirstDay({ name = "" } = {}) {
  let dlg = $("pz-j0");
  if (!dlg) {
    dlg = h("dialog", { id: "pz-j0", class: "ws-sheet pz-j0", "aria-labelledby": "pz-j0-title", "aria-modal": "true" });
    dlg.addEventListener("cancel", () => store.set("bird.j0", "skip"));
    dlg.addEventListener("close", () => $("composer-input")?.focus({ preventScroll: true }));
    document.body.append(dlg);
  }
  const v = D.readVoice(state.prefs);
  const pick = { address: v.address, length: v.length };
  const nameInput = h("input", { type: "text", id: "pz-j0-name", maxlength: String(D.MAX_NAME), autocomplete: "given-name", value: v.name || name || "" });
  const row = (field, label) =>
    h(
      "div",
      { class: "pz-vrow" },
      h("p", { class: "pz-vlabel", id: `pz-v-${field}-l`, text: t(label) }),
      segmented(field, pick[field], (val) => (pick[field] = val)),
    );
  const done = (save) => {
    if (save) {
      let next = state.prefs;
      const now = Date.now();
      if (lang() === "fr" || pick.address !== "auto") next = D.setVoice(next, "address", pick.address, "you", now);
      next = D.setVoice(next, "length", pick.length, "you", now);
      if (nameInput.value.trim()) next = D.setVoice(next, "name", nameInput.value, "you", now);
      setPrefs(next);
      toast(t("pz.j0.done"), "ok");
    }
    store.set("bird.j0", save ? "done" : "skip");
    dlg.close();
  };
  dlg.replaceChildren(
    h(
      "div",
      { class: "ws-card" },
      h("div", { class: "ws-grip", "aria-hidden": "true" }),
      h("h2", { id: "pz-j0-title", class: "ws-title", text: t("pz.j0.title") }),
      h("p", { class: "ws-lead", text: t("pz.j0.sub") }),
      h("div", { class: "field pz-vtext" }, h("label", { for: "pz-j0-name", text: t("pz.j0.name") }), nameInput),
      lang() === "fr" ? row("address", "pz.j0.address") : null,
      row("length", "pz.j0.length"),
      h(
        "div",
        { class: "ws-actions" },
        h("button", { class: "btn btn-primary", type: "button", "data-act": "j0-continue", text: t("pz.j0.continue"), onclick: () => done(true) }),
        h("button", { class: "btn btn-quiet", type: "button", "data-act": "j0-skip", text: t("pz.j0.skip"), onclick: () => done(false) }),
      ),
    ),
  );
  if (!dlg.open) dlg.showModal();
  nameInput.focus();
  return dlg;
}
