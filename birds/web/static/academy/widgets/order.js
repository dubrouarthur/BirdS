// Order widgets (docs/ACADEMY.md § 5): reason-steps (put the steps of a reasoning back in order) and workflow (order
// an agent's steps; sending before a human validates is flagged: human oversight). Up / down buttons, no drag needed.
// props: { prompt?, steps: [{ id, text }] in the right order, rule?: { before, after, message } }

import { button, h, icon, live, prompt, shuffled, strings, tr } from "./kit.js";

export const STR = {
  fr: {
    up: (x) => `Monter : ${x}`, down: (x) => `Descendre : ${x}`, check: "Vérifier l'ordre", again: "Mélanger",
    ok: "Bravo, l'ordre est le bon.", partial: (a, b) => `${a} étape(s) bien placée(s) sur ${b}.`,
    moved: (x, n) => `${x} : position ${n}`, rule: "Contrôle humain",
  },
  en: {
    up: (x) => `Move up: ${x}`, down: (x) => `Move down: ${x}`, check: "Check the order", again: "Shuffle",
    ok: "Well done, the order is right.", partial: (a, b) => `${a} step(s) in the right place out of ${b}.`,
    moved: (x, n) => `${x}: position ${n}`, rule: "Human oversight",
  },
};

/** Pure: which positions hold the right step, and whether the whole order is right. */
export function check(order, steps) {
  const positions = order.map((id, i) => steps[i] && steps[i].id === id);
  return { ok: positions.every(Boolean) && order.length === steps.length, positions, right: positions.filter(Boolean).length };
}

/** Pure: is `before` placed after `after` (a rule broken, e.g. « send » before « validate »)? */
export const breaks = (order, rule) => !!rule && order.indexOf(rule.before) > order.indexOf(rule.after);

/** Pure: move the item at index i by delta (-1 up, +1 down), within bounds. */
export function move(order, i, delta) {
  const j = i + delta;
  if (j < 0 || j >= order.length) return order;
  const out = [...order];
  [out[i], out[j]] = [out[j], out[i]];
  return out;
}

export function mount(el, key, props, ctx) {
  const lang = ctx.lang;
  const t = strings(STR, lang);
  const steps = props.steps || [];
  const text = Object.fromEntries(steps.map((st) => [st.id, tr(st.text, lang)]));
  let order = shuffled(steps.map((st) => st.id), steps.length + 3);
  let result = null;
  el.classList.add("aw-order", `aw-${key}`);
  const say = live(el);
  const list = h("ol", { class: "aw-steps" });
  const foot = h("div", { class: "aw-foot" });
  const draw = (focus) => {
    list.replaceChildren(...order.map((id, i) => {
      const mark = result ? (result.positions[i] ? "is-right" : "is-wrong") : "";
      return h("li", { class: `aw-step ${mark}`.trim() },
        h("span", { class: "aw-step-n", text: String(i + 1), "aria-hidden": "true" }),
        h("span", { class: "aw-step-text", text: text[id] }),
        h("span", { class: "aw-step-moves" },
          h("button", { type: "button", class: "aw-move", "aria-label": t("up", text[id]), disabled: i === 0, data: { id, d: "-1" },
            on: { click: () => shift(i, -1) } }, "↑"),
          h("button", { type: "button", class: "aw-move", "aria-label": t("down", text[id]), disabled: i === order.length - 1, data: { id, d: "1" },
            on: { click: () => shift(i, 1) } }, "↓")));
    }));
    if (focus) list.querySelector(`[data-id="${focus.id}"][data-d="${focus.d}"]`)?.focus()
      || list.querySelector(`[data-id="${focus.id}"]:not([disabled])`)?.focus();
  };
  const shift = (i, d) => {
    const id = order[i];
    order = move(order, i, d);
    result = null;
    foot.replaceChildren(actions());
    say(t("moved", text[id], order.indexOf(id) + 1));
    draw({ id, d: String(d) });
  };
  const actions = () => h("p", { class: "aw-actions" },
    button(t("check"), () => {
      result = check(order, steps);
      const msg = result.ok ? t("ok") : t("partial", result.right, steps.length);
      const broken = breaks(order, props.rule);
      foot.replaceChildren(actions(), h("p", { class: `aw-result ${result.ok ? "is-right" : ""}` }, icon(result.ok ? "check" : "cross"), " ", msg),
        broken ? h("p", { class: "aw-rule" }, h("strong", { text: `${t("rule")} · ` }), tr(props.rule.message, lang)) : null);
      say(msg + (broken ? ` ${tr(props.rule.message, lang)}` : ""));
      draw();
    }, { class: "ac-btn" }),
    button(t("again"), () => { order = shuffled(order, order.length + Math.floor(Math.random() * 97)); result = null; foot.replaceChildren(actions()); draw(); }, { class: "ac-btn ac-btn-quiet" }));
  el.append(prompt(tr(props.prompt, lang)), list, foot);
  foot.append(actions());
  draw();
}
