// Reveal widgets (docs/ACADEMY.md § 5): timeline (milestones, arrow keys), tiles (« what the framework says / what you
// can do »), values-rose (UNESCO's four values, paraphrased), balance-sheet (benefits and costs, sourced), task-split
// (a job's tasks in three columns, reflective: no score).

import { add, button, fill, h, live, prompt, s, sourceLine, strings, tr } from "./kit.js";

export const STR = {
  fr: {
    milestone: (y, t) => `${y} : ${t}`, framework: "Ce que dit le cadre", you: "Ce que vous pouvez faire",
    show: "Voir", hide: "Masquer", benefits: "Ce que l'IA apporte", costs: "Ce qu'elle coûte", add: "Révéler le suivant",
    auto: "Automatisable", aug: "Augmentée par l'IA", human: "Humaine", compare: "Comparer avec les suggestions",
    close: "Masquer les suggestions", progress: (a, b) => `${a} tâche${a > 1 ? "s" : ""} classée${a > 1 ? "s" : ""} sur ${b}`,
    timeline: "Frise chronologique", again: "Recommencer",
    suggestion: (x) => `Suggestion : ${x}`, values: "Les quatre valeurs de l'UNESCO (paraphrase)", petal: "Valeur",
    paraphrase: "Paraphrase, voir le texte officiel", balance: (a, b) => `${a} apport(s), ${b} coût(s) révélés`,
  },
  en: {
    milestone: (y, t) => `${y}: ${t}`, framework: "What the framework says", you: "What you can do",
    show: "Show", hide: "Hide", benefits: "What AI brings", costs: "What it costs", add: "Reveal the next one",
    auto: "Automatable", aug: "Augmented by AI", human: "Human", compare: "Compare with suggestions",
    close: "Hide suggestions", progress: (a, b) => `${a} of ${b} tasks sorted`,
    timeline: "Timeline", again: "Start again",
    suggestion: (x) => `Suggestion: ${x}`, values: "UNESCO's four values (paraphrase)", petal: "Value",
    paraphrase: "Paraphrase, see the official text", balance: (a, b) => `${a} benefit(s), ${b} cost(s) revealed`,
  },
};

/** Pure: the index reached from `i` with a key (←/→/Home/End), within `n`. */
export function stepIndex(i, key, n) {
  if (key === "ArrowRight" || key === "ArrowDown") return Math.min(n - 1, i + 1);
  if (key === "ArrowLeft" || key === "ArrowUp") return Math.max(0, i - 1);
  if (key === "Home") return 0;
  if (key === "End") return n - 1;
  return i;
}

let timelineNumber = 0;

function timeline(el, props, ctx, t) {
  const lang = ctx.lang;
  const events = (props.events || []).filter((e) => e && e.year && e.title);
  if (!events.length) return add(el, prompt(tr(props.prompt, lang))); // nothing to show: never a broken widget
  let at = 0;
  const say = live(el);
  const id = `aw-tl-${++timelineNumber}`;
  const bar = h("div", { class: "aw-tl-bar", role: "tablist", "aria-orientation": "horizontal", "aria-label": t("timeline") });
  const panel = h("div", { class: "aw-tl-panel", id, role: "tabpanel", tabindex: "0" });
  const draw = (focus) => {
    fill(bar, ...events.map((e, i) => h("button", {
      type: "button", role: "tab", class: "aw-tl-dot", "aria-selected": String(i === at), tabindex: i === at ? "0" : "-1",
      id: `${id}-${i}`, "aria-controls": id, on: { click: () => { at = i; draw(true); }, keydown: (ev) => {
        if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End"].includes(ev.key)) return;
        ev.preventDefault();
        const j = stepIndex(at, ev.key, events.length);
        if (j !== at) { at = j; draw(true); }
      } },
    }, h("span", { class: "aw-tl-year", text: e.year }), h("span", { class: "aw-tl-title", text: tr(e.title, lang) }))));
    const e = events[at];
    panel.setAttribute("aria-labelledby", `${id}-${at}`);
    fill(panel, h("p", { class: "aw-tl-when", text: e.year }), h("h4", { text: tr(e.title, lang) }),
      h("p", { text: tr(e.text, lang) }), e.source ? sourceLine(ctx, e.source) : null);
    if (focus) {
      bar.children[at].focus();
      bar.children[at].scrollIntoView?.({ block: "nearest", inline: "center" });
      say(t("milestone", e.year, tr(e.title, lang)));
    }
  };
  add(el, prompt(tr(props.prompt, lang)), bar, panel);
  draw(false);
}

function tiles(el, props, ctx, t) {
  const lang = ctx.lang;
  const grid = h("div", { class: "aw-tiles" });
  for (const tile of props.tiles || []) {
    const more = h("div", { class: "aw-tile-more", hidden: true },
      h("p", { class: "aw-tile-k", text: t("you") }), h("p", { text: tr(tile.you, lang) }));
    const btn = h("button", { type: "button", class: "ac-btn ac-btn-quiet", "aria-expanded": "false" }, t("you"));
    btn.addEventListener("click", () => {
      more.hidden = !more.hidden;
      btn.textContent = more.hidden ? t("you") : t("hide");
      btn.setAttribute("aria-expanded", String(!more.hidden));
    });
    grid.append(h("article", { class: "aw-tile" }, tile.art && ctx.art ? ctx.art(tile.art, { cls: "aw-tile-art" }) : null,
      h("h4", { text: tr(tile.title, lang) }), h("p", { class: "aw-tile-k", text: t("framework") }),
      h("p", { text: tr(tile.framework, lang) }), btn, more));
  }
  add(el, prompt(tr(props.prompt, lang)), grid);
}

const VALUES = [
  { title: { fr: "Droits humains et dignité", en: "Human rights and dignity" },
    text: { fr: "Respecter, protéger et promouvoir les droits humains et la dignité à chaque étape de la vie d'un système d'IA.", en: "Respect, protect and promote human rights and dignity at every stage of an AI system's life." } },
  { title: { fr: "Vivre en paix", en: "Living in peace" },
    text: { fr: "Contribuer à des sociétés pacifiques, justes et interconnectées, sans diviser ni mettre en danger.", en: "Contribute to peaceful, just and interconnected societies, without dividing or endangering." } },
  { title: { fr: "Diversité et inclusion", en: "Diversity and inclusion" },
    text: { fr: "Ne laisser personne de côté : langues, cultures, genres, âges et situations de handicap.", en: "Leave no one behind: languages, cultures, genders, ages and disabilities." } },
  { title: { fr: "Environnement florissant", en: "A flourishing environment" },
    text: { fr: "Que l'IA aide à protéger l'environnement et les écosystèmes au lieu de les abîmer, y compris par sa propre consommation.", en: "AI should help protect the environment and ecosystems rather than harm them, including through its own consumption." } },
];

function valuesRose(el, props, ctx, t) {
  const lang = ctx.lang;
  const values = props.values || VALUES;
  const say = live(el);
  const panel = h("div", { class: "aw-rose-panel" }, h("p", { class: "aw-muted", text: t("values") }));
  const svg = s("svg", { viewBox: "-110 -110 220 220", class: "aw-rose", "aria-hidden": "true" });
  const buttons = h("div", { class: "aw-rose-buttons" });
  const select = i => {
    const value = values[i];
    values.forEach((_, j) => {
      svg.children[j].classList.toggle("is-on", i === j);
      buttons.children[j].setAttribute("aria-pressed", String(i === j));
    });
    fill(panel, h("h4", { text: tr(value.title, lang) }), h("p", { text: tr(value.text, lang) }),
      sourceLine(ctx, "unesco-2021", t("paraphrase")));
    say(`${tr(value.title, lang)}. ${tr(value.text, lang)}`);
  };
  values.forEach((v, i) => {
    const click = () => select(i);
    svg.append(s("path", {
      d: "M0 0 C 30 -30 30 -80 0 -100 C -30 -80 -30 -30 0 0Z", transform: `rotate(${i * 90})`,
      class: `aw-petal aw-petal-${i}`, on: { click },
    }));
    buttons.append(h("button", { type: "button", class: "aw-opt", "aria-pressed": "false", on: { click } }, tr(v.title, lang)));
  });
  svg.append(s("circle", { r: 16, class: "aw-rose-heart" }));
  add(el, prompt(tr(props.prompt, lang)), h("div", { class: "aw-rose-wrap" }, svg, h("div", {}, buttons, panel)));
}

function balanceSheet(el, props, ctx, t) {
  const lang = ctx.lang;
  const sides = { benefits: props.benefits || [], costs: props.costs || [] };
  const shown = { benefits: 0, costs: 0 };
  const say = live(el);
  const beam = s("g", {});
  const svg = s("svg", { viewBox: "0 0 240 90", class: "aw-balance", "aria-hidden": "true" },
    s("path", { d: "M120 20 V80 M95 84 h50", class: "aw-balance-post" }), beam);
  const cols = h("div", { class: "aw-sheet" });
  const draw = () => {
    const tilt = Math.max(-12, Math.min(12, (shown.costs - shown.benefits) * 4));
    beam.setAttribute("transform", `rotate(${tilt} 120 20)`);
    fill(beam, s("path", { d: "M30 20 H210", class: "aw-balance-beam" }),
      s("path", { d: "M30 20 l-18 30 h36z", class: "aw-balance-pan is-benefit" }), s("path", { d: "M210 20 l-18 30 h36z", class: "aw-balance-pan is-cost" }));
    fill(cols, ...["benefits", "costs"].map((side) => h("section", { class: `aw-sheet-col is-${side}` },
      h("h4", { text: t(side) }),
      h("ul", {}, sides[side].slice(0, shown[side]).map((it) => h("li", { tabindex: "-1" }, h("p", { text: tr(it.text, lang) }), it.source ? sourceLine(ctx, it.source) : null))),
      shown[side] < sides[side].length ? button(t("add"), () => {
        shown[side] += 1; draw();
        cols.querySelector(`.is-${side} li:last-child`).focus();
        say(t("balance", shown.benefits, shown.costs));
      }, { class: "ac-btn ac-btn-quiet" }) : null)));
  };
  const again = button(t("again"), () => {
    shown.benefits = shown.costs = 0;
    draw();
    cols.querySelector("button")?.focus();
  }, { class: "ac-btn ac-btn-quiet" });
  add(el, prompt(tr(props.prompt, lang)), svg, cols, again);
  draw();
}

function taskSplit(el, props, ctx, t) {
  const lang = ctx.lang;
  const say = live(el);
  const kinds = ["auto", "aug", "human"];
  for (const job of props.jobs || []) {
    const picks = {};
    let compare = false;
    const box = h("div", { class: "aw-split" });
    const draw = () => {
      fill(box, h("h4", { text: tr(job.title, lang) }), h("ul", { class: "aw-cards" }, job.tasks.map((task, i) => h("li", { class: "aw-card" },
        h("p", { class: "aw-card-text", text: tr(task.text, lang) }),
        h("div", { class: "aw-options", role: "group", "aria-label": tr(task.text, lang) }, kinds.map((k) => h("button", {
          type: "button", class: "aw-opt", "aria-pressed": String(picks[i] === k), on: { click: () => {
            picks[i] = k; draw(); box.querySelectorAll(".aw-options")[i].querySelector('[aria-pressed="true"]').focus();
            say(`${tr(task.text, lang)} : ${t(k)}`);
          } },
        }, t(k)))),
        compare && task.hint ? h("p", { class: "aw-why", text: t("suggestion", t(task.hint)) + (task.why ? ` · ${tr(task.why, lang)}` : "") }) : null))),
      h("p", { class: "aw-muted", text: t("progress", Object.keys(picks).length, job.tasks.length) }),
      button(t(compare ? "close" : "compare"), () => {
        compare = !compare;
        draw();
        const first = compare && box.querySelector(".aw-why");
        if (first) { first.tabIndex = -1; first.focus(); }
        else box.querySelector(".ac-btn").focus();
      }, { class: "ac-btn ac-btn-quiet", disabled: Object.keys(picks).length < job.tasks.length, "aria-expanded": String(compare) }));
    };
    add(el, box);
    draw();
  }
  el.prepend(prompt(tr(props.prompt, lang)) || "");
}

export function mount(el, key, props, ctx) {
  const t = strings(STR, ctx.lang);
  el.classList.add("aw-reveal", `aw-${key}`);
  ({ timeline, tiles, "values-rose": valuesRose, "balance-sheet": balanceSheet, "task-split": taskSplit })[key](el, props, ctx, t);
}
