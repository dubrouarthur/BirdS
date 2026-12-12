// Choice widgets: one engine for every « put each card in the right place » exercise (docs/ACADEMY.md § 5):
// sort-cards, flip-true-false, who-does-what, mode-picker, rights, right-size, risk-sorter, match.
// props: { prompt?, columns?: [{ id, label }], items: [{ id, text, answer, why }] }. Buttons, never drag only.

import { add, button, fill, h, icon, live, prompt, strings, tr } from "./kit.js";

export const STR = {
  fr: {
    true: "Vrai", false: "Faux", model: "Le modèle", tool: "Un outil", online: "En ligne", local: "Sur l’appareil",
    secure: "Décision humaine", small: "Petit modèle", big: "Grand modèle", banned: "Inacceptable", high: "Haut risque",
    transparency: "Transparence", minimal: "Risque minimal", right: "Correct", review: "À revoir",
    place: (item, col) => `${item} : ${col}`, score: (a, b) => `${a} bonne(s) réponse(s) sur ${b}.`,
    again: "Recommencer", left: (n) => `${n} carte(s) restante(s)`, tier: (n) => `${n} exemple(s)`,
  },
  en: {
    true: "True", false: "False", model: "The model", tool: "A tool", online: "Online", local: "On the device",
    secure: "Human decision", small: "Small model", big: "Large model", banned: "Unacceptable", high: "High risk",
    transparency: "Transparency", minimal: "Minimal risk", right: "Correct", review: "To review",
    place: (item, col) => `${item}: ${col}`, score: (a, b) => `${a} right answer(s) out of ${b}.`,
    again: "Start again", left: (n) => `${n} card(s) left`, tier: (n) => `${n} example(s)`,
  },
};

const DEFAULT_COLUMNS = {
  "flip-true-false": ["true", "false"],
  "who-does-what": ["model", "tool"],
  "mode-picker": ["online", "local", "secure"],
  "right-size": ["small", "big", "tool"],
  "risk-sorter": ["banned", "high", "transparency", "minimal"],
};

/** Pure: how many items are placed in their answer column. */
export function score(choices, items) {
  const right = items.filter((it) => choices[it.id] !== undefined && choices[it.id] === it.answer).length;
  return { right, total: items.length, done: items.every((it) => choices[it.id] !== undefined) };
}

/** Pure: the columns of a widget (from props, or the defaults of its key). */
export function columnsFor(key, props, lang) {
  if (Array.isArray(props.columns) && props.columns.length) return props.columns.map((c) => ({ id: c.id, label: tr(c.label, lang) }));
  const t = strings(STR, lang);
  return (DEFAULT_COLUMNS[key] || ["true", "false"]).map((id) => ({ id, label: t(id) }));
}

export function mount(el, key, props, ctx) {
  const lang = ctx.lang;
  const t = strings(STR, lang);
  const cols = columnsFor(key, props, lang);
  const items = props.items || [];
  const choices = {};
  el.classList.add("aw-choice", `aw-${key}`);
  const say = live(el);
  const pyramid = key === "risk-sorter" ? h("div", { class: "aw-pyramid", "aria-hidden": "true" }) : null;
  const list = h("ul", { class: "aw-cards" });
  const foot = h("div", { class: "aw-foot" });

  const drawPyramid = () => {
    if (!pyramid) return;
    fill(pyramid, ...cols.map((c, i) => {
      const n = items.filter((it) => choices[it.id] === c.id).length;
      return h("div", { class: `aw-tier aw-tier-${i}` }, h("span", { text: c.label }), h("small", { text: t("tier", n) }));
    }));
  };

  const draw = () => {
    list.replaceChildren();
    for (const it of items) {
      const chosen = choices[it.id];
      const done = chosen !== undefined;
      const ok = done && chosen === it.answer;
      const group = h("div", { class: "aw-options", role: "group", "aria-label": tr(it.text, lang) },
        cols.map((c) => h("button", {
          type: "button", class: `aw-opt ${done && c.id === it.answer ? "is-answer" : ""} ${done && c.id === chosen && !ok ? "is-wrong" : ""}`.trim(),
          "aria-pressed": String(chosen === c.id), disabled: done,
          on: { click: () => {
            choices[it.id] = c.id;
            const right = c.id === it.answer;
            say(`${right ? t("right") : t("review")}. ${tr(it.why, lang)}`);
            draw();
            list.querySelector(`[data-card="${it.id}"] .aw-why`)?.focus();
          } },
        }, c.label)));
      list.append(h("li", { class: `aw-card ${done ? (ok ? "is-right" : "is-wrong") : ""} ${key === "flip-true-false" && done ? "is-flipped" : ""}`.trim(), data: { card: it.id } },
        h("p", { class: "aw-card-text", text: tr(it.text, lang) }), group,
        done ? h("p", { class: "aw-why", tabindex: "-1" }, icon(ok ? "check" : "cross"), h("strong", { text: ok ? t("right") : t("review") }), " ", tr(it.why, lang)) : null));
    }
    const sc = score(choices, items);
    fill(foot, sc.done
      ? h("p", { class: "aw-result" }, h("strong", { text: t("score", sc.right, sc.total) }), " ",
          button(t("again"), () => { for (const k of Object.keys(choices)) delete choices[k]; draw(); }, { class: "ac-btn ac-btn-quiet" }))
      : h("p", { class: "aw-muted", text: t("left", items.length - Object.keys(choices).length) }));
    drawPyramid();
  };
  add(el, prompt(tr(props.prompt, lang)), pyramid, list, foot);
  draw();
}
