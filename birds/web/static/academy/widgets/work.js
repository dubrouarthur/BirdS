// Work widgets (docs/ACADEMY.md § 5): prompt-builder (a vague prompt and five switches), versions (a document that
// evolves over three turns, every version kept), framing (five sliders, a radar and the rules that advise, shown),
// roi-calc (the learner's own figures before / after: nothing invented).

import { REFERENCES } from "../../footprint-data.js";
import { guide } from "../js/guide.js";
import { add, button, fill, h, icon, live, num, prompt, s, strings, tr, urlLine } from "./kit.js";

export const STR = {
  fr: {
    vague: "Écris un mail à un client.", parts: "Précisions", precision: (n) => `${n} sur 5`,
    copy: "Copier la consigne", copied: "Consigne copiée", manual: "Sélectionnez la consigne pour la copier.", result: "Votre consigne",
    context: "Contexte", task: "Tâche", format: "Format", example: "Exemple", constraint: "Ton et signature",
    p_context: "Je travaille en librairie. La commande 4521 de Mme Martin a cinq jours de retard.",
    p_task: "Écris un mail d’excuses pour le retard de livraison et propose une solution sans inventer la cause.",
    p_format: "Un objet court et trois paragraphes.",
    p_example: "La librairie m’autorise par exemple à offrir la livraison sur la prochaine commande.",
    p_constraint: "Adopte un ton chaleureux et signe « L’équipe Lectures ».",
    hint_context: "Pour qui écrivez-vous ? Ajoutez le contexte pour personnaliser le mail.",
    hint_task: "Quel est votre objectif ? Précisez la tâche pour demander des excuses.",
    hint_format: "Ajoutez le format pour distinguer l’objet du corps du message.",
    hint_example: "Quelle solution pouvez-vous offrir ? Donnez un exemple autorisé.",
    hint_constraint: "Choisissez un ton et une signature pour que la cliente sache qui lui écrit.",
    ready: "Avant l’envoi, vérifiez le retard et le geste commercial. Retirez une précision pour voir son effet.",
    preview: "Exemple de mail", subject: "Suivi de la commande 4521", genericSubject: "Suivi de votre commande",
    named: "Bonjour Madame Martin,", greeting: "Bonjour,",
    order: "Votre commande 4521 a cinq jours de retard.", generic: "Je reste à votre disposition pour toute question.",
    sorry: "Nous vous prions de nous excuser pour ce retard.", solution: "Vous pouvez nous contacter pour trouver une solution.",
    offer: "Nous vous offrons la livraison sur votre prochaine commande.",
    warm: "Merci de votre confiance !\nL’équipe Lectures", close: "Bien cordialement.",
    version: (n) => `Version ${n}`, restart: "Recommencer", review: "Relire une version",
    invitation: "Invitation", turn: (n, max) => `Tour ${n} sur ${max}`,
    previous: "Vous relisez une version précédente.", latest: "Revenir à la dernière version",
    first: "Comment améliorer ce premier jet ?", next: "Quelle information ajouter ?", last: "Comment partager l’invitation ?",
    check: "Peut-on savoir où aller et à quelle heure ?", yes: "Oui", no: "Non",
    retry: "Relisez l’invitation. Repérez un horaire et une adresse ou un lieu précis.",
    details: "Bien vu, le jour seul ne suffit pas. L’organisateur confirme le créneau et le lieu.",
    repair: "Ajouter ces précisions", repaired: "L’invitation est complète. Comparez-la à la version précédente pour vérifier que rien n’a disparu.",
    verified: "Exact ! Le créneau et le lieu sont toujours là. Comparez le résultat au brouillon en sélectionnant la première version.",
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
    vague: "Write an email to a customer.", parts: "Details", precision: (n) => `${n} of 5`,
    copy: "Copy the prompt", copied: "Prompt copied", manual: "Select the prompt to copy it.", result: "Your prompt",
    context: "Context", task: "Task", format: "Format", example: "Example", constraint: "Tone and signature",
    p_context: "I work at a bookshop. Ms Martin’s order 4521 is five days late.",
    p_task: "Write an email apologising for the delivery delay and offer a solution without guessing the cause.",
    p_format: "A short subject line and three paragraphs.",
    p_example: "For example, the bookshop allows me to offer free delivery on the next order.",
    p_constraint: "Use a warm tone and sign it “The Lectures team”.",
    hint_context: "Who are you writing to? Add context to personalise the email.",
    hint_task: "What do you want to achieve? Specify the task to ask for an apology.",
    hint_format: "Add a format to separate the subject line from the message.",
    hint_example: "What can you offer? Give an example you’re authorised to use.",
    hint_constraint: "Choose a tone and signature so the customer knows who is writing.",
    ready: "Check the delay and the offer before sending. Remove a detail to see its effect.",
    preview: "Example email", subject: "Update on order 4521", genericSubject: "About your order",
    named: "Hello Ms Martin,", greeting: "Hello,",
    order: "Your order 4521 is five days late.", generic: "Please let me know if you have any questions.",
    sorry: "We apologise for the delay.", solution: "Please contact us so we can find a solution.",
    offer: "Your next order will ship free of charge.",
    warm: "Thank you for shopping with us!\nThe Lectures team", close: "Kind regards",
    version: (n) => `Version ${n}`, restart: "Start again", review: "Review a version",
    invitation: "Invitation", turn: (n, max) => `Round ${n} of ${max}`,
    previous: "You’re reading an earlier version.", latest: "Return to the latest version",
    first: "How would you improve this draft?", next: "Which detail would you add?", last: "How will you share the invitation?",
    check: "Can you tell where and when to turn up?", yes: "Yes", no: "No",
    retry: "Read the invitation again. Look for a time and a specific location.",
    details: "Good catch, the day alone isn’t enough. The organiser confirms the time and place.",
    repair: "Add these details", repaired: "The invitation is complete. Compare it to the previous version to check that nothing was lost.",
    verified: "That’s right! The time and place are still there. Select the first version to compare the result with your draft.",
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

// Keep a real request even if the learner only supplies context, format or tone.
export function build(on, t) {
  return PARTS.map((part) => on[part] ? t(`p_${part}`) : part === "task" ? t("vague") : "").filter(Boolean).join(" ");
}

// Deliberately a local, labelled worked example, not a call to the model.
export function mail(on, t) {
  return {
    subject: on.format ? t(on.context ? "subject" : "genericSubject") : "",
    body: [
      t(on.context ? "named" : "greeting"),
      [on.context ? t("order") : !on.task && t("generic"), on.task && t("sorry"),
        on.example ? t("offer") : on.task && t("solution")].filter(Boolean).join(" "),
      t(on.constraint ? "warm" : "close"),
    ].join(on.format ? "\n\n" : " "),
  };
}

/** Pure: a short key naming the combination (« c1t1f0e0k1 »), stable for tests and analytics-free variants. */
const LETTER = { context: "c", task: "t", format: "f", example: "e", constraint: "k" };
export const variantKey = (on) => PARTS.map((p) => `${LETTER[p]}${on[p] ? 1 : 0}`).join("");

function promptBuilder(el, props, { lang }, t) {
  const on = {};
  const say = live(el);
  const out = h("p", { class: "aw-built" });
  const preview = h("div", { class: "aw-mail" });
  const gauge = h("progress", { max: PARTS.length, value: 0, "aria-label": t("parts") });
  const label = h("strong");
  const hint = h("div", { class: "aw-coach" });
  const copy = button(t("copy"), async () => {
    const text = out.textContent;
    let message;
    try {
      await navigator.clipboard.writeText(text);
      message = t("copied");
    } catch {
      message = t("manual");
    }
    if (text !== out.textContent) return;
    copy.textContent = message;
    say(message);
  }, { class: "ac-btn ac-btn-quiet" });

  const draw = (announce = true) => {
    const n = PARTS.filter((p) => on[p]).length;
    const next = PARTS.find((part) => !on[part]);
    const tip = t(next ? `hint_${next}` : "ready");
    const example = mail(on, t);
    out.textContent = build(on, t);
    copy.textContent = t("copy");
    gauge.value = n;
    label.textContent = t("precision", n);
    fill(preview, example.subject && h("strong", { text: example.subject }), h("p", { text: example.body }));
    fill(hint, guide(next ? "thinking" : "happy", tip, { lang }));
    if (announce) say(`${label.textContent}. ${tip}`);
  };

  const switches = PARTS.map((part) => button([icon("check"), t(part)], (ev) => {
    on[part] = !on[part];
    ev.currentTarget.setAttribute("aria-pressed", String(on[part]));
    draw();
  }, { class: "aw-opt", "aria-pressed": "false" }));
  add(el, prompt(tr(props.prompt, lang)),
    h("div", { class: "aw-progress" }, gauge, label),
    h("div", { class: "aw-options", role: "group", "aria-label": t("parts") }, switches),
    hint,
    h("div", { class: "aw-exchange" },
      h("div", { class: "aw-draft" }, h("strong", { text: t("result") }), out, copy),
      h("div", { class: "aw-draft is-reply" }, h("strong", { text: t("preview") }), preview)));
  draw(false);
}

const bilingual = (text) => ({ fr: text("fr"), en: text("en") });
const append = (prev, addition, sep = " ") => bilingual((lang) => tr(prev, lang) + sep + tr(addition, lang));

// Preserve a complete snapshot for each turn. The final message contains only the
// short forms of details selected by the learner, never facts from another path.
export function step(state, choice, doc) {
  const { versions } = state;
  const option = doc?.steps[versions.length - 1]?.[choice];
  if (!option) return state;
  let text = option.text;
  if (option.append) text = append(versions.at(-1), option.append);
  if (option.format) text = bilingual((lang) => {
    const items = state.choices.map((i, turn) => tr(doc.steps[turn][i].brief, lang));
    return option.format === "list" ? items.map((item) => `• ${item}`).join("\n") : items.join(" ");
  });
  const next = { versions: [...versions, text], shown: versions.length };
  if (option.brief || option.format) next.choices = [...(state.choices || []), choice];
  return next;
}

function versions(el, { prompt: instruction, doc }, { lang }, t) {
  const initial = () => ({ versions: [doc.start], shown: 0 });
  let st = initial();
  let feedback = "";
  const say = live(el);
  const history = h("div", { class: "aw-history", role: "group", "aria-label": t("review") });
  const preview = h("div", { class: "aw-invite" });
  const controls = h("div", { class: "aw-choices" });
  const action = (label, fn) => button(label, fn, { class: "aw-chip" });
  const restart = button(t("restart"), () => {
    st = initial();
    feedback = "";
    draw();
  }, { class: "ac-btn ac-btn-quiet" });

  const check = () => {
    const complete = Boolean(doc.steps[0][st.choices[0]].timeAndPlace);
    const answer = (yes) => {
      feedback = yes !== complete ? "retry" : complete ? "verified" : "details";
      draw();
    };
    const repair = () => {
      const prefix = doc.steps[2][st.choices[2]].format === "list" ? "\n• " : " ";
      const fixed = append(st.versions.at(-1), doc.details, prefix);
      st = { ...st, versions: [...st.versions, fixed], shown: st.versions.length };
      feedback = "repaired";
      draw();
    };
    const solved = feedback && feedback !== "retry";
    fill(controls, !solved && h("strong", { text: t("check") }),
      feedback && guide(solved ? "happy" : "thinking", t(feedback) + (feedback === "details" ? " " + tr(doc.details, lang) : ""), { lang }),
      h("div", { class: "aw-options" }, solved ?
        [feedback === "details" && action(t("repair"), repair), restart] :
        [action(t("yes"), () => answer(true)), action(t("no"), () => answer(false))]));
  };

  const draw = (focus = true) => {
    const last = st.versions.length - 1;
    const display = tr(st.versions[st.shown], lang);
    const choices = doc.steps[last];
    const version = t("version", st.shown + 1);
    fill(history, st.versions.map((_, i) => button(`V${i + 1}`, () => {
      st.shown = i;
      draw();
    }, { class: "aw-opt", "aria-label": t("version", i + 1), "aria-pressed": String(st.shown === i) })));
    fill(preview, h("div", { class: "aw-paper-title" }, icon("book"), t("invitation"), h("span", { text: version })),
      h("p", { text: display }));
    if (st.shown !== last) {
      fill(controls, h("span", { class: "aw-muted", text: t("previous") }),
        action(t("latest"), () => { st.shown = last; draw(); }));
    } else if (choices) {
      fill(controls, h("strong", {}, h("span", { class: "aw-round", text: t("turn", last + 1, doc.steps.length) }),
        t(["first", "next", "last"][last])),
        h("div", { class: "aw-options" }, choices.map((choice, i) => action(tr(choice.label, lang), () => {
          st = step(st, i, doc);
          draw();
        }))));
    } else if (doc.details && st.choices) check();
    else fill(controls, restart);
    if (focus) {
      history.children[st.shown].focus();
      const message = controls.querySelector(".ac-guide") || controls.firstChild;
      say(`${version}. ${display} ${message.textContent}`);
    }
  };

  add(el, prompt(tr(instruction, lang)), history, preview, controls);
  draw(false);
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
