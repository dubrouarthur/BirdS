// Spot widgets (docs/ACADEMY.md § 5): mark the passages to check or that are false. flag-claims, spot-hallucination,
// hidden-instruction (a pale passage to find), bug-hunt (lines of code, progressive hints), deepfake-clues (an SVG
// drawing of our own with clues to find). Every passage is a toggle button: reachable with Tab, never by pointer only.
// props: { prompt?, segments: [{ text, flag?, why? }], hints?: [L], label? }

import { add, button, fill, h, icon, live, prompt, s, strings, tr } from "./kit.js";

export const STR = {
  fr: {
    check: "Vérifier", again: "Recommencer", hint: "Un indice", noHint: "Plus d'indice : regardez chaque ligne.",
    result: (f, n, w) => `${f} sur ${n}${w ? ` · ${w} choix en trop` : ""}.`, all: "Tout est trouvé, bravo.",
    edit: "Corriger mes choix",
    marked: "marqué", unmarked: "non marqué", found: "À repérer", fine: "Correct", wrongly: "Marqué à tort",
    hiddenNote: "Ce passage est écrit presque invisible : un humain ne le voit pas, un modèle le lit.",
    offline: "L’exercice pratique n’a pas pu se charger. Réessayez une fois en ligne.",
  },
  en: {
    check: "Check", again: "Start again", hint: "A hint", noHint: "No more hints: look at every line.",
    result: (f, n, w) => `${f} found out of ${n}${w ? `, ${w} marked by mistake` : ""}.`, all: "All found, well done.",
    edit: "Edit choices",
    marked: "marked", unmarked: "not marked", found: "To spot", fine: "Correct", wrongly: "Marked by mistake",
    hiddenNote: "This passage is written almost invisibly: a human does not see it, a model reads it.",
    offline: "The practice activity could not load. Try again when online.",
  },
};

/** Pure: what was found, missed and marked by mistake. */
export function score(selected, segments) {
  const flags = segments.map((sg, i) => [i, !!sg.flag]);
  const found = flags.filter(([i, f]) => f && selected.has(i)).length;
  const total = flags.filter(([, f]) => f).length;
  const wrong = flags.filter(([i, f]) => !f && selected.has(i)).length;
  return { found, total, wrong, missed: total - found, perfect: found === total && wrong === 0 };
}

// the deepfake drawing: a portrait with six clues (our own SVG, no photo)
const CLUES = {
  fr: ["Une main à six doigts", "Des boucles d'oreilles différentes", "Un reflet qui ne correspond pas", "Un texte illisible sur l'affiche",
    "Une ombre dans le mauvais sens", "Un arrière-plan déformé"],
  en: ["A hand with six fingers", "Mismatched earrings", "A reflection that does not match", "Unreadable text on the poster",
    "A shadow in the wrong direction", "A warped background"],
};

// Duplicate touch targets for the buttons in CLUES order. Both earrings represent the same choice.
const AREAS = [
  [0, 165, 152, 23, 24], [1, 87, 93, 17, 17], [1, 153, 93, 17, 17], [2, 215, 138, 24, 35],
  [3, 248, 63, 26, 38], [4, 60, 194, 44, 18], [5, 38, 109, 30, 40], [6, 120, 73, 20, 16], [7, 44, 34, 25, 25],
];

function portrait(toggle) {
  return s("svg", { viewBox: "0 0 320 220", class: "aw-portrait", role: "img", "aria-hidden": "true" },
    s("rect", { x: 0, y: 0, width: 320, height: 220, rx: 14, class: "aw-p-bg" }),
    s("circle", { cx: 44, cy: 34, r: 15, fill: "#efb83e" }),
    s("path", { d: "M19 158 Q44 119 19 87 L52 77 Q39 104 62 148", fill: "#98b7ce" }),
    s("path", { d: "M31 95 L44 91 M34 106 L44 103 M36 119 L47 116 M34 131 L51 130", stroke: "#edf4ff", "stroke-width": 5 }),
    s("path", { d: "M0 150 Q80 120 160 150 T320 140 V220 H0Z", class: "aw-p-ground" }),
    s("path", { d: "M228 30 l40 0 l-6 60 l-30 6z", class: "aw-p-poster" }),
    s("path", { d: "M236 48 v-9 l6 8 v-8 m6 9 v-9 h9 v4 h-9 M234 58 l4 -6 3 7 5 -6 5 5 6 -6 M238 70 h14", class: "aw-p-scrawl" }),
    s("circle", { cx: 120, cy: 80, r: 34, class: "aw-p-face" }),
    s("path", { d: "M85 83 C72 23 167 22 155 82 Q139 72 136 59 Q108 75 85 71Z", fill: "#443345" }),
    s("path", { d: "M110 75v1 M130 75v1", stroke: "#342639", "stroke-width": 5, "stroke-linecap": "round" }),
    s("path", { d: "M113 92 q7 7 14 0", stroke: "#834337", fill: "none", "stroke-width": 2 }),
    s("circle", { cx: 87, cy: 92, r: 4, class: "aw-p-ear" }), s("rect", { x: 150, y: 88, width: 7, height: 9, class: "aw-p-ear" }),
    s("path", { d: "M80 190 Q84 117 120 117 Q153 117 160 190Z", class: "aw-p-body" }),
    s("path", { d: "M132 185 L159 158", stroke: "#597cc2", "stroke-width": 18 }),
    s("ellipse", { cx: 161, cy: 158, rx: 12, ry: 11, fill: "#c48d6a" }),
    s("path", { d: "M151 157 l-4 -10 M155 151 l-3 -16 M160 149 v-17 M165 150 l4 -16 M169 154 l9 -13 M171 159 l12 -6", class: "aw-p-hand" }),
    s("ellipse", { cx: 60, cy: 196, rx: 40, ry: 6, class: "aw-p-shadow" }),
    s("rect", { x: 195, y: 108, width: 40, height: 60, rx: 6, class: "aw-p-mirror" }),
    s("circle", { cx: 215, cy: 132, r: 13, class: "aw-p-face aw-p-mirror-face" }),
    s("path", { d: "M210 130h2 M218 130h2 M211 139q4 -5 8 0", stroke: "#342639", fill: "none", "stroke-width": 2 }),
    ...AREAS.map(([i, cx, cy, rx, ry]) => s("ellipse", { cx, cy, rx, ry, fill: "transparent",
      "data-clue": i, "stroke-width": 3, on: { click: () => toggle(i) } })));
}

export function mount(el, key, props, ctx) {
  const lang = ctx.lang;
  const t = strings(STR, lang);
  let segments = props.segments || [];
  if (key === "deepfake-clues" && !segments.length)
    segments = CLUES.fr.map((_, i) => ({ text: { fr: CLUES.fr[i], en: CLUES.en[i] }, flag: true }))
      .concat([{ text: { fr: "Un regard vers l'objectif", en: "Eyes looking at the camera" } }, { text: { fr: "Un ciel clair", en: "A clear sky" } }]);
  const selected = new Set();
  let shown = null;
  let hints = 0;
  el.classList.add("aw-spot", `aw-${key}`);
  const say = live(el);
  const code = key === "bug-hunt";
  if (props.practice) el.classList.add("aw-practice");
  const body = h(code ? "ol" : "div", { class: code ? "aw-code" : key === "deepfake-clues" ? "aw-clues" : "aw-text" });
  const foot = h("div", { class: "aw-foot" });
  const hasFlags = segments.some(sg => sg.flag);
  const picture = key === "deepfake-clues" ? portrait(i => toggle(i)) : null;
  const paint = (i, focus = false) => {
    if (!picture) return;
    const on = selected.has(i), flag = segments[i].flag;
    const mark = !shown ? (on || focus ? "var(--accent)" : "none") : flag
      ? (on ? "var(--eco)" : "var(--warn-ink)") : on ? "var(--danger-ink)" : "none";
    for (const node of picture.querySelectorAll(`[data-clue="${i}"]`)) {
      node.setAttribute("stroke", mark);
      node.setAttribute("stroke-dasharray", !on ? "4 4" : "none");
    }
  };
  const toggle = i => {
    if (shown || !segments[i]) return;
    selected.has(i) ? selected.delete(i) : selected.add(i);
    const on = selected.has(i);
    body.querySelectorAll(".aw-seg")[i].setAttribute("aria-pressed", String(on));
    paint(i);
    foot.querySelector(".aw-actions button").disabled = hasFlags && !selected.size;
    say(`${tr(segments[i].text, lang)} · ${t(on ? "marked" : "unmarked")}`);
  };
  const draw = () => {
    picture?.toggleAttribute("data-locked", !!shown);
    fill(body, ...segments.map((sg, i) => {
      paint(i);
      const on = selected.has(i);
      const state = shown ? (sg.flag ? (on ? "is-right" : "is-missed") : on ? "is-wrong" : "") : "";
      const label = tr(sg.text, lang);
      const btn = h("button", {
        type: "button", class: `aw-seg ${state}`.trim(), "aria-pressed": String(on), disabled: !!shown,
        "data-hidden": sg.hidden && !shown,
        on: { click: () => toggle(i), focus: () => paint(i, true), blur: () => paint(i) },
      }, code ? h("code", { text: label }) : label,
      shown && state && h("span", { class: "ac-sr", text: " · " + t(on ? (sg.flag ? "fine" : "wrongly") : "found") }));
      const why = shown && (sg.flag || on) && sg.why ? h("span", { class: "aw-seg-why", text: tr(sg.why, lang) }) : null;
      const hiddenWhy = shown && sg.hidden ? h("span", { class: "aw-seg-why", text: t("hiddenNote") }) : null;
      return code ? h("li", {}, btn, why) : h("span", { class: "aw-seg-wrap" }, btn, why, hiddenWhy, " ");
    }));
  };
  const reset = clear => {
    shown = null;
    if (clear) selected.clear();
    hints = 0;
    fill(foot, actions());
    draw();
    body.querySelector("button")?.focus();
  };
  const actions = () => h("p", { class: "aw-actions" },
    button(t(!shown ? "check" : shown.perfect ? "again" : "edit"), () => {
      if (shown) return reset(shown.perfect);
      shown = score(selected, segments);
      const msg = shown.perfect ? t("all") : t("result", shown.found, shown.total, shown.wrong);
      const result = h("p", { class: `aw-result ${shown.perfect ? "is-right" : ""}`, tabindex: "-1" },
        icon(shown.perfect ? "check" : "cross"), " ", msg);
      fill(foot, result, actions());
      draw();
      result.focus();
      if (props.practice && shown.perfect) {
        // A restart while this loads detaches the target rather than restoring a stale example.
        const target = h("div");
        result.after(target);
        import("./practice.js").then(({ mount }) => mount(target, props.practice, lang))
          .catch(() => fill(target, h("p", { class: "aw-hint", text: t("offline") })));
      }
    }, { class: "ac-btn", disabled: !shown && hasFlags && !selected.size }),
    shown && !shown.perfect ? button(t("again"), () => reset(true), { class: "ac-btn ac-btn-quiet" }) : null,
    code && props.hints?.length && !shown ? button(t("hint"), (event) => {
      const hint = props.hints[hints];
      hints += 1;
      if (hints >= props.hints.length) event.currentTarget.disabled = true;
      const p = h("p", { class: "aw-hint", text: hint ? tr(hint, lang) : t("noHint") });
      foot.append(p);
      say(p.textContent);
    }, { class: "ac-btn ac-btn-quiet" }) : null);
  add(el, prompt(tr(props.prompt, lang)), picture,
    props.label ? h("p", { class: "aw-tag", text: tr(props.label, lang) }) : null, body, foot);
  foot.append(actions());
  draw();
}
