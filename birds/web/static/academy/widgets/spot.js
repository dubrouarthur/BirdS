// Spot widgets (docs/ACADEMY.md § 5): mark the passages to check or that are false. flag-claims, spot-hallucination,
// hidden-instruction (a pale passage to find), bug-hunt (lines of code, progressive hints), deepfake-clues (an SVG
// drawing of our own with clues to find). Every passage is a toggle button: reachable with Tab, never by pointer only.
// props: { prompt?, segments: [{ text, flag?, why? }], hints?: [L], label? }

import { add, button, fill, h, icon, live, prompt, s, strings, tr } from "./kit.js";

export const STR = {
  fr: {
    check: "Vérifier", again: "Recommencer", hint: "Un indice", noHint: "Plus d'indice : regardez chaque ligne.",
    result: (f, n, w) => `${f} trouvé(s) sur ${n}${w ? `, ${w} marqué(s) à tort` : ""}.`, all: "Tout est trouvé, bravo.",
    marked: "marqué", unmarked: "non marqué", found: "À repérer", fine: "Correct", wrongly: "Marqué à tort",
    hiddenNote: "Ce passage est écrit presque invisible : un humain ne le voit pas, un modèle le lit.",
    offline: "L’exercice pratique n’a pas pu se charger. Réessayez une fois en ligne.",
  },
  en: {
    check: "Check", again: "Start again", hint: "A hint", noHint: "No more hints: look at every line.",
    result: (f, n, w) => `${f} found out of ${n}${w ? `, ${w} marked by mistake` : ""}.`, all: "All found, well done.",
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

function portrait() {
  return s("svg", { viewBox: "0 0 320 220", class: "aw-portrait", role: "img", "aria-hidden": "true" },
    s("rect", { x: 0, y: 0, width: 320, height: 220, rx: 14, class: "aw-p-bg" }),
    s("path", { d: "M0 150 Q80 120 160 150 T320 140 V220 H0Z", class: "aw-p-ground" }),
    s("path", { d: "M228 30 l40 0 l-6 60 l-30 6z", class: "aw-p-poster" }),
    s("path", { d: "M236 46 h20 M234 58 h26 M238 70 h14", class: "aw-p-scrawl" }),
    s("circle", { cx: 120, cy: 80, r: 34, class: "aw-p-face" }),
    s("circle", { cx: 87, cy: 92, r: 4, class: "aw-p-ear" }), s("rect", { x: 150, y: 88, width: 7, height: 9, class: "aw-p-ear" }),
    s("path", { d: "M80 190 Q120 120 160 190", class: "aw-p-body" }),
    s("path", { d: "M150 150 l10 -14 m-4 16 l12 -12 m-6 15 l13 -9 m-6 12 l13 -5 m-7 9 l12 -1 m-9 5 l10 4", class: "aw-p-hand" }),
    s("ellipse", { cx: 60, cy: 196, rx: 40, ry: 6, class: "aw-p-shadow" }),
    s("rect", { x: 186, y: 110, width: 40, height: 60, rx: 6, class: "aw-p-mirror" }),
    s("circle", { cx: 206, cy: 132, r: 9, class: "aw-p-face aw-p-mirror-face" }));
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
  const draw = () => {
    fill(body, ...segments.map((sg, i) => {
      const on = selected.has(i);
      const state = shown ? (sg.flag ? (on ? "is-right" : "is-missed") : on ? "is-wrong" : "") : "";
      const label = tr(sg.text, lang);
      const btn = h("button", {
        type: "button", class: `aw-seg ${sg.hidden ? "is-faint" : ""} ${state}`.trim(), "aria-pressed": String(on), disabled: !!shown,
        on: { click: () => { if (shown) return; on ? selected.delete(i) : selected.add(i); say(`${label} : ${selected.has(i) ? t("marked") : t("unmarked")}`); draw(); body.querySelectorAll(".aw-seg")[i].focus(); } },
      }, code ? h("code", { text: typeof sg.text === "string" ? sg.text : label }) : label);
      const why = shown && (sg.flag || on) && sg.why ? h("span", { class: "aw-seg-why", text: tr(sg.why, lang) }) : null;
      const hiddenWhy = shown && sg.hidden ? h("span", { class: "aw-seg-why", text: t("hiddenNote") }) : null;
      return code ? h("li", {}, btn, why) : h("span", { class: "aw-seg-wrap" }, btn, why, hiddenWhy, " ");
    }));
  };
  const actions = () => h("p", { class: "aw-actions" },
    button(shown ? t("again") : t("check"), () => {
      if (shown) { shown = null; selected.clear(); hints = 0; fill(foot, actions()); draw(); body.querySelector("button")?.focus(); return; }
      shown = score(selected, segments);
      const msg = shown.perfect ? t("all") : t("result", shown.found, shown.total, shown.wrong);
      const result = h("p", { class: `aw-result ${shown.perfect ? "is-right" : ""}`, tabindex: "-1" },
        icon(shown.perfect ? "check" : "cross"), " ", msg);
      fill(foot, result, actions());
      draw();
      result.focus();
      if (props.practice) {
        // A restart while this loads detaches the target rather than restoring a stale example.
        const target = h("div");
        result.after(target);
        import("./practice.js").then(({ mount }) => mount(target, props.practice, lang))
          .catch(() => fill(target, h("p", { class: "aw-hint", text: t("offline") })));
      }
    }, { class: "ac-btn" }),
    code && props.hints?.length && !shown ? button(t("hint"), (event) => {
      const hint = props.hints[hints];
      hints += 1;
      if (hints >= props.hints.length) event.currentTarget.disabled = true;
      const p = h("p", { class: "aw-hint", text: hint ? tr(hint, lang) : t("noHint") });
      foot.append(p);
      say(p.textContent);
    }, { class: "ac-btn ac-btn-quiet" }) : null);
  add(el, prompt(tr(props.prompt, lang)), key === "deepfake-clues" ? portrait() : null,
    props.label ? h("p", { class: "aw-tag", text: tr(props.label, lang) }) : null, body, foot);
  foot.append(actions());
  draw();
}
