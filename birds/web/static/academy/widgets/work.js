// Work widgets (docs/ACADEMY.md § 5): prompt-builder (a vague prompt and five switches), versions (a document that
// evolves over three turns, every version kept), framing (five sliders, a radar and the rules that advise, shown),
// roi-calc (the learner's own figures before / after: nothing invented).

import { REFERENCES } from "../../footprint-data.js";
import { add, button, fill, h, live, num, prompt, s, strings, tr, urlLine } from "./kit.js";

export const STR = {
  fr: {
    vague: "Écris un mail à un client.", parts: "Ajoutez des précisions", precision: (n) => `Précision : ${n} sur 5`,
    copy: "Copier la consigne", copied: "Consigne copiée.", result: "Votre consigne",
    context: "Contexte", task: "Tâche précise", format: "Format", example: "Exemple", constraint: "Ton et contrainte",
    p_context: "Je suis responsable du service client d'une librairie en ligne ; la commande 4521 de Mme Martin a cinq jours de retard.",
    p_task: "Écris-lui un mail d'excuses qui explique le retard et propose une solution.",
    p_format: "Trois paragraphes courts, un objet de moins de 60 caractères.",
    p_example: "Exemple de solution : livraison offerte sur sa prochaine commande.",
    p_constraint: "Ton chaleureux et professionnel, pas de jargon, signé « L'équipe Lectures ».",
    version: (n) => `Version ${n}`, choose: "Choisissez la suite :", now: "Version affichée", restart: "Recommencer",
    sliders: "Notez votre projet de 1 à 5", advice: "Recommandations (règles affichées)",
    value: "Valeur attendue", data: "Données disponibles", risk: "Risques (erreurs, personnes concernées)", energy: "Énergie et coût", measure: "Mesure du résultat",
    r_value: "Valeur ≤ 2 : cherchez d'abord un cas d'usage plus utile.",
    r_data: "Données ≤ 2 : commencez par rassembler et nettoyer les données.",
    r_risk: "Risques ≥ 4 : prévoyez une validation humaine à chaque étape sensible.",
    r_energy: "Énergie ≥ 4 : préférez un modèle léger ou un outil exact.",
    r_measure: "Mesure ≤ 2 : définissez un indicateur avant / après avant de commencer.",
    r_go: "Projet bien cadré : lancez un pilote petit et mesurez.",
    before: "Minutes par tâche, avant", after: "Minutes par tâche, avec l'IA", perWeek: "Tâches par semaine",
    answersPer: "Réponses d'IA par tâche", whPer: "Wh par réponse (référence publiée)",
    saved: (m, h) => `Temps gagné : ${m} min par semaine, soit ${h} h sur 52 semaines.`,
    energyUsed: (e) => `Énergie estimée des réponses sur 52 semaines · ${e}.`, none: "Renseignez chaque champ pour voir votre estimation.",
    worse: (m) => `Temps supplémentaire par semaine · ${m} min.`, same: "Le temps de travail reste identique.",
  },
  en: {
    vague: "Write an email to a customer.", parts: "Add details", precision: (n) => `Precision: ${n} out of 5`,
    copy: "Copy the prompt", copied: "Prompt copied.", result: "Your prompt",
    context: "Context", task: "Precise task", format: "Format", example: "Example", constraint: "Tone and constraint",
    p_context: "I run customer service for an online bookshop; Ms Martin's order 4521 is five days late.",
    p_task: "Write her an apology email that explains the delay and offers a solution.",
    p_format: "Three short paragraphs, a subject line under 60 characters.",
    p_example: "Example of a solution: free delivery on her next order.",
    p_constraint: "Warm and professional tone, no jargon, signed \"The Lectures team\".",
    version: (n) => `Version ${n}`, choose: "Choose what comes next:", now: "Version shown", restart: "Start again",
    sliders: "Rate your project from 1 to 5", advice: "Recommendations (rules shown)",
    value: "Expected value", data: "Available data", risk: "Risks (errors, people affected)", energy: "Energy and cost", measure: "Measuring the result",
    r_value: "Value ≤ 2: first look for a more useful use case.",
    r_data: "Data ≤ 2: start by gathering and cleaning the data.",
    r_risk: "Risks ≥ 4: plan a human validation at every sensitive step.",
    r_energy: "Energy ≥ 4: prefer a light model or an exact tool.",
    r_measure: "Measure ≤ 2: define a before / after indicator before starting.",
    r_go: "Well-framed project: launch a small pilot and measure.",
    before: "Minutes per task, before", after: "Minutes per task, with AI", perWeek: "Tasks per week",
    answersPer: "AI answers per task", whPer: "Wh per answer (published reference)",
    saved: (m, hr) => `Time saved: ${m} min per week, or ${hr} h over 52 weeks.`,
    energyUsed: (e) => `Estimated energy of responses over 52 weeks · ${e}.`, none: "Complete each field to see your estimate.",
    worse: (m) => `Extra time per week · ${m} min.`, same: "Working time stays the same.",
  },
};

export const PARTS = ["context", "task", "format", "example", "constraint"];

/** Pure: the prompt built from the switches that are on (the vague prompt when none is). */
export function build(on, t) {
  const kept = PARTS.filter((p) => on[p]);
  return kept.length ? kept.map((p) => t(`p_${p}`)).join(" ") : t("vague");
}

/** Pure: a short key naming the combination (« c1t1f0e0k1 »), stable for tests and analytics-free variants. */
const LETTER = { context: "c", task: "t", format: "f", example: "e", constraint: "k" };
export const variantKey = (on) => PARTS.map((p) => `${LETTER[p]}${on[p] ? 1 : 0}`).join("");

function promptBuilder(el, props, ctx, t) {
  const lang = ctx.lang;
  const on = Object.fromEntries(PARTS.map((p) => [p, false]));
  const say = live(el);
  const out = h("blockquote", { class: "aw-built" });
  const gauge = h("div", { class: "aw-bar", role: "meter", "aria-valuemin": "0", "aria-valuemax": "5" }, h("span"));
  const label = h("p", { class: "aw-muted" });
  const draw = () => {
    const n = PARTS.filter((p) => on[p]).length;
    out.textContent = build(on, t);
    gauge.firstChild.style.setProperty("width", `${(n / 5) * 100}%`);
    gauge.setAttribute("aria-valuenow", String(n));
    gauge.setAttribute("aria-label", t("precision", n));
    label.textContent = t("precision", n);
  };
  add(el, prompt(tr(props.prompt, lang)), h("p", { class: "aw-muted", text: t("parts") }),
    h("div", { class: "aw-options", role: "group", "aria-label": t("parts") }, PARTS.map((p) => h("button", {
      type: "button", class: "aw-opt", "aria-pressed": "false",
      on: { click: (ev) => { on[p] = !on[p]; ev.currentTarget.setAttribute("aria-pressed", String(on[p])); draw(); say(`${t(p)} : ${on[p] ? "✓" : "–"}. ${label.textContent}`); } } }, t(p)))),
    label, gauge, h("p", { class: "aw-label", text: t("result") }), out,
    h("p", { class: "aw-actions" }, button(t("copy"), async () => {
      try { await navigator.clipboard.writeText(out.textContent); say(t("copied")); } catch { /* clipboard refused */ }
    }, { class: "ac-btn ac-btn-quiet" })));
  draw();
}

const DOC = {
  start: { fr: "Réunion d'équipe jeudi. Ordre du jour : budget, planning, divers.", en: "Team meeting Thursday. Agenda: budget, schedule, other business." },
  steps: [
    [{ label: { fr: "Ajoute l'heure et le lieu", en: "Add the time and place" }, text: { fr: "Réunion d'équipe jeudi à 10 h, salle Garance. Ordre du jour : budget, planning, divers.", en: "Team meeting Thursday at 10 am, Garance room. Agenda: budget, schedule, other business." } },
      { label: { fr: "Rends-le plus chaleureux", en: "Make it warmer" }, text: { fr: "Bonjour à toutes et à tous ! Retrouvons-nous jeudi pour faire le point : budget, planning et vos sujets.", en: "Hello everyone! Let's meet on Thursday to take stock: budget, schedule and your topics." } }],
    [{ label: { fr: "Ajoute une durée par point", en: "Add a time per item" }, text: { fr: "… Budget (15 min), planning (20 min), divers (10 min).", en: "… Budget (15 min), schedule (20 min), other business (10 min)." } },
      { label: { fr: "Demande les sujets à l'avance", en: "Ask for topics in advance" }, text: { fr: "… Envoyez vos sujets « divers » avant mercredi midi.", en: "… Send your \"other business\" topics before Wednesday noon." } }],
    [{ label: { fr: "Version courte pour la messagerie", en: "Short version for chat" }, text: { fr: "Jeudi 10 h, salle Garance : budget, planning, divers. Vos sujets avant mercredi midi !", en: "Thursday 10 am, Garance room: budget, schedule, other business. Your topics before Wednesday noon!" } },
      { label: { fr: "Mets-le en liste", en: "Turn it into a list" }, text: { fr: "Jeudi 10 h · salle Garance\n• Budget (15 min)\n• Planning (20 min)\n• Divers (10 min)", en: "Thursday 10 am · Garance room\n• Budget (15 min)\n• Schedule (20 min)\n• Other business (10 min)" } }],
  ],
};

/** Pure: the next state of the document after choosing option `choice` at the current step. */
export function step(state, choice, doc = DOC) {
  const opts = doc.steps[state.versions.length - 1];
  if (!opts || !opts[choice]) return state;
  return { versions: [...state.versions, opts[choice].text], shown: state.versions.length };
}

function versions(el, props, ctx, t) {
  const lang = ctx.lang;
  const doc = props.doc || DOC;
  let st = { versions: [doc.start], shown: 0 };
  const say = live(el);
  const box = h("div", { class: "aw-versions" });
  const draw = () => {
    const opts = doc.steps[st.versions.length - 1];
    fill(box,
      h("ol", { class: "aw-vtl" }, st.versions.map((_, i) => h("li", {}, h("button", {
        type: "button", class: "aw-opt", "aria-pressed": String(i === st.shown), on: { click: () => { st = { ...st, shown: i }; draw(); } } }, t("version", i + 1))))),
      h("p", { class: "aw-muted", text: `${t("now")} : ${t("version", st.shown + 1)}` }),
      h("pre", { class: "aw-doc", text: tr(st.versions[st.shown], lang) }),
      opts ? h("div", {}, h("p", { class: "aw-prompt", text: t("choose") }), h("div", { class: "aw-options aw-chips" }, opts.map((o, i) => h("button", {
        type: "button", class: "aw-chip", on: { click: () => { st = step(st, i, doc); draw(); say(`${t("version", st.versions.length)} : ${tr(st.versions[st.shown], lang)}`); } } }, tr(o.label, lang)))))
        : button(t("restart"), () => { st = { versions: [doc.start], shown: 0 }; draw(); }, { class: "ac-btn ac-btn-quiet" }));
  };
  add(el, prompt(tr(props.prompt, lang)), box);
  draw();
}

export const CRITERIA = ["value", "data", "risk", "energy", "measure"];

/** Pure: the advice for five scores 1-5 (the rules are shown on screen as they are). */
export function advise(sc) {
  const out = [];
  if (sc.value <= 2) out.push("r_value");
  if (sc.data <= 2) out.push("r_data");
  if (sc.risk >= 4) out.push("r_risk");
  if (sc.energy >= 4) out.push("r_energy");
  if (sc.measure <= 2) out.push("r_measure");
  return out.length ? out : ["r_go"];
}

function framing(el, props, ctx, t) {
  const lang = ctx.lang;
  const sc = { value: 3, data: 3, risk: 3, energy: 3, measure: 3 };
  const say = live(el);
  const svg = s("svg", { viewBox: "-160 -122 320 236", class: "aw-radar", "aria-hidden": "true" });
  const adv = h("ul", { class: "aw-advice" });
  const pt = (i, v) => {
    const a = (Math.PI * 2 * i) / 5 - Math.PI / 2;
    return [Math.cos(a) * v * 18, Math.sin(a) * v * 18];
  };
  const draw = () => {
    fill(svg, ...[1, 2, 3, 4, 5].map((r) => s("polygon", { points: CRITERIA.map((_, i) => pt(i, r).join(",")).join(" "), class: "aw-radar-grid" })),
      s("polygon", { points: CRITERIA.map((c, i) => pt(i, sc[c]).join(",")).join(" "), class: "aw-radar-shape" }),
      ...CRITERIA.map((c, i) => {
        const [x, y] = pt(i, 5.6);
        const anchor = Math.abs(x) < 5 ? "middle" : x > 0 ? "start" : "end";
        return s("text", { x: x + Math.sign(Math.round(x)) * 6, y: y < -90 ? y - 6 : y > 0 ? y + 14 : y + 4, "text-anchor": anchor, class: "aw-axis-label", text: t(c).split(" ")[0] });
      }));
    fill(adv, ...advise(sc).map((k) => h("li", { text: t(k) })));
  };
  add(el, prompt(tr(props.prompt, lang)), h("p", { class: "aw-muted", text: t("sliders") }),
    h("div", { class: "aw-frame-row" }, h("div", { class: "aw-sliders" }, CRITERIA.map((c) => {
      const id = `aw-fr-${c}-${Math.random().toString(36).slice(2, 6)}`;
      const o = h("output", { for: id, text: String(sc[c]) });
      return h("div", { class: "aw-slider" }, h("label", { for: id, text: t(c) }), h("input", { type: "range", id, min: "1", max: "5", step: "1", value: "3",
        on: { input: (ev) => { sc[c] = Number(ev.target.value); o.textContent = String(sc[c]); draw(); say(advise(sc).map((k) => t(k)).join(" ")); } } }), o);
    })), svg), h("p", { class: "aw-label", text: t("advice") }), adv);
  draw();
}

/** Pure: minutes saved per week and over 52 weeks, and the answers' energy over 52 weeks. */
export function gain({ before, after, perWeek, answers = 0, wh = 0 }) {
  if (![before, after, perWeek, answers, wh].every((v) => Number.isFinite(v) && v >= 0)) return null;
  const week = (before - after) * perWeek;
  return { minutesWeek: week, hoursYear: (week * 52) / 60, whYear: answers * wh * perWeek * 52 };
}

function roiCalc(el, props, ctx, t) {
  const lang = ctx.lang;
  const ref = REFERENCES.find((r) => r.key === "published");
  const st = { before: null, after: null, perWeek: null, answers: 1, wh: ref.wh };
  const say = live(el);
  const out = h("div", { class: "aw-result" });
  const draw = () => {
    const g = gain(st);
    if (!g) return fill(out, h("p", { class: "aw-muted", text: t("none") }));
    fill(out, g.minutesWeek > 0 ? h("p", {}, h("strong", { text: t("saved", num(g.minutesWeek, lang, 2), num(g.hoursYear, lang, 1)) }))
      : h("p", { text: g.minutesWeek < 0 ? t("worse", num(-g.minutesWeek, lang, 2)) : t("same") }),
      h("p", { text: t("energyUsed", `${num(g.whYear, lang, 1)} Wh`) }));
  };
  const field = (k, label, max, step = 1) => {
    const id = `aw-roi-${k}-${Math.random().toString(36).slice(2, 6)}`;
    return h("div", { class: "aw-field" }, h("label", { for: id, text: label }), h("input", { id, type: "number", class: "aw-number", min: "0", max: String(max), step: String(step), value: String(st[k] ?? ""), inputmode: "decimal",
      on: { input: (ev) => { st[k] = ev.target.validity.valid ? ev.target.valueAsNumber : null; draw(); say(out.textContent); } } }));
  };
  add(el, prompt(tr(props.prompt, lang)), h("div", { class: "aw-fields" }, field("before", t("before"), 10000, 0.01), field("after", t("after"), 10000, 0.01),
    field("perWeek", t("perWeek"), 10000), field("answers", t("answersPer"), 100), field("wh", t("whPer"), 100, 0.01)), out, urlLine(lang, "Google 2025", ref.url));
  draw();
}

export function mount(el, key, props, ctx) {
  const t = strings(STR, ctx.lang);
  el.classList.add("aw-work", `aw-${key}`);
  ({ "prompt-builder": promptBuilder, versions, framing, "roi-calc": roiCalc })[key](el, props, ctx, t);
}
