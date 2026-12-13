// Order widgets (docs/ACADEMY.md § 5): reason-steps (put the steps of a reasoning back in order) and workflow (order
// an agent's steps; sending before a human validates is flagged: human oversight). Up / down buttons, no drag needed.
// props: { prompt?, steps: [{ id, text }] in the right order, rule?: { before, after, message } }

import { add, button, fill, h, icon, live, prompt, reduced, shuffled, strings, tr } from "./kit.js";

export const STR = {
  fr: {
    up: (x) => `Monter : ${x}`, down: (x) => `Descendre : ${x}`, check: "Vérifier l'ordre", again: "Mélanger",
    ok: "Bravo, l'ordre est le bon.", partial: (a, b) => `${a} sur ${b} au bon endroit.`,
    right: "Bien placée", wrong: "À déplacer",
    moved: (x, n) => `${x} : position ${n}`, rule: "Contrôle humain",
  },
  en: {
    up: (x) => `Move up: ${x}`, down: (x) => `Move down: ${x}`, check: "Check the order", again: "Shuffle",
    ok: "Well done, the order is right.", partial: (a, b) => `${a} of ${b} in the right place.`,
    right: "Correct position", wrong: "Move this step",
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
  const feedback = h("div");
  const draw = () => {
    fill(list, ...order.map((id, i) => {
      const mark = result ? (result.positions[i] ? "is-right" : "is-wrong") : "";
      return h("li", { class: `aw-step ${mark}`.trim() },
        h("span", { class: "aw-step-n", "aria-hidden": "true" }, result && result.positions[i] ? icon("check") : String(i + 1)),
        h("span", { class: "aw-step-text" }, text[id],
          result && h("span", { class: "ac-sr", text: " · " + t(result.positions[i] ? "right" : "wrong") })),
        h("span", { class: "aw-step-moves" },
          h("button", { type: "button", class: "aw-move", "aria-label": t("up", text[id]), disabled: i === 0, data: { id, d: "-1" },
            on: { click: () => shift(i, -1) } }, "↑"),
          h("button", { type: "button", class: "aw-move", "aria-label": t("down", text[id]), disabled: i === order.length - 1, data: { id, d: "1" },
            on: { click: () => shift(i, 1) } }, "↓")));
    }));
  };
  const shift = (i, d) => {
    const id = order[i];
    const from = list.children[i].offsetTop;
    order = move(order, i, d);
    result = null;
    fill(feedback);
    say(t("moved", text[id], order.indexOf(id) + 1));
    draw();
    const row = list.children[i + d];
    // focus() returns undefined even on success. Fall back only when we reached an end.
    const target = row.querySelector(`[data-d="${d}"]:enabled`) || row.querySelector("button:enabled");
    target.focus({ preventScroll: true });
    row.scrollIntoView({ block: "nearest" });
    if (!reduced()) row.animate?.([{ transform: `translateY(${from - row.offsetTop}px)` }, { transform: "none" }],
      { duration: 170, easing: "ease-out" });
  };
  const actions = () => h("p", { class: "aw-actions" },
    button(t("check"), () => {
      result = check(order, steps);
      const msg = result.ok ? t("ok") : t("partial", result.right, steps.length);
      const broken = breaks(order, props.rule);
      fill(feedback, h("p", { class: `aw-result ${result.ok ? "is-right" : ""}` }, icon(result.ok ? "check" : "cross"), " ", msg),
        broken ? h("p", { class: "aw-rule" }, h("strong", { text: `${t("rule")} · ` }), tr(props.rule.message, lang)) : null);
      say(msg + (broken ? ` ${tr(props.rule.message, lang)}` : ""));
      draw();
      feedback.scrollIntoView({ block: "nearest" });
    }, { class: "ac-btn" }),
    button(t("again"), () => {
      const next = shuffled(order, order.length + Math.floor(Math.random() * 97));
      // The shuffle guarantees a change from the current order, which may itself be wrong.
      if (next.length > 1 && check(next, steps).ok) {
        next.push(next.shift());
        if (next.length > 2 && next.every((id, i) => order[i] === id)) next.push(next.shift());
      }
      order = next; result = null; fill(feedback); draw();
      list.querySelector("button:enabled")?.focus();
    }, { class: "ac-btn ac-btn-quiet" }));
  add(el, prompt(tr(props.prompt, lang)), list, foot);
  foot.append(actions(), feedback);
  draw();
}
