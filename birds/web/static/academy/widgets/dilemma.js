// Dilemma cards and pledges (docs/ACADEMY.md § 5). dilemma: a situation, choose the principle(s) at stake, reveal the
// UNESCO principle (paraphrased, linked). pledge: choose three commitments among ten (kept on this device, shown on the
// certificate if the learner wishes).
// props (dilemma): { prompt?, cases: [{ text, principles: [1-10], reveal }] }

import { add, button, fill, h, icon, live, prompt, sourceLine, strings, tr } from "./kit.js";

export const PRINCIPLES = {
  fr: ["Proportionnalité et innocuité", "Sûreté et sécurité", "Équité et non-discrimination", "Durabilité",
    "Vie privée et protection des données", "Contrôle et décision humains", "Transparence et explicabilité",
    "Responsabilité", "Sensibilisation et éducation", "Gouvernance multipartite"],
  en: ["Proportionality and do no harm", "Safety and security", "Fairness and non-discrimination", "Sustainability",
    "Privacy and data protection", "Human oversight and determination", "Transparency and explainability",
    "Responsibility and accountability", "Awareness and literacy", "Multi-stakeholder governance"],
};

export const PLEDGES = ["verifier", "sources", "donnees", "juste-taille", "sobriete", "humain", "transparence", "inclusion", "apprendre", "partager"];

export const STR = {
  fr: {
    pick: "Quels principes sont en jeu ? Choisissez-en jusqu’à trois.", reveal: "Voir l’explication", next: "Situation suivante", again: "Recommencer",
    expected: "À retenir", overlap: (a, b) => `${a} sur ${b}.`, caseOf: (i, n) => `Situation ${i} sur ${n}`,
    extra: n => `${n} choix en trop.`, edit: "Corriger mes choix",
    paraphrase: "paraphrase", choose3: "Choisissez trois engagements.", chosen: (n) => `${n} sur 3 choisis`,
    saved: "Vos trois engagements sont gardés sur cet appareil ; vous pourrez les afficher sur votre certificat.",
    p_verifier: "Je vérifie les faits importants avant de les reprendre.", p_sources: "Je demande et je lis les sources.",
    p_donnees: "Je ne confie pas de données personnelles sans nécessité.", p_juste_taille: "J'utilise la juste taille d'outil pour chaque tâche.",
    p_sobriete: "Je garde un usage sobre : moins de requêtes inutiles.", p_humain: "Je garde la décision finale sur ce qui compte.",
    p_transparence: "Je dis quand un contenu a été produit avec l'IA.", p_inclusion: "Je veille à ce que l'IA n'exclue personne autour de moi.",
    p_apprendre: "Je continue d'apprendre comment fonctionne l'IA.", p_partager: "J'explique ce que j'ai appris à mon entourage.",
  },
  en: {
    pick: "Which principles are at stake? Choose up to three.", reveal: "Show explanation", next: "Next situation", again: "Start again",
    expected: "Key principles", overlap: (a, b) => `${a} of ${b} found.`, caseOf: (i, n) => `Situation ${i} of ${n}`,
    extra: n => `${n} extra choice${n > 1 ? "s" : ""}.`, edit: "Edit choices",
    paraphrase: "paraphrase", choose3: "Choose three commitments.", chosen: (n) => `${n} of 3 chosen`,
    saved: "Your three commitments are kept on this device; you can show them on your certificate.",
    p_verifier: "I check important facts before repeating them.", p_sources: "I ask for sources and read them.",
    p_donnees: "I do not share personal data without need.", p_juste_taille: "I use the right size of tool for each task.",
    p_sobriete: "I keep my use frugal: fewer needless requests.", p_humain: "I keep the final decision on what matters.",
    p_transparence: "I say when content was produced with AI.", p_inclusion: "I make sure AI excludes no one around me.",
    p_apprendre: "I keep learning how AI works.", p_partager: "I explain what I learned to the people around me.",
  },
};

export const pledgeLabel = (key, lang) => strings(STR, lang)(`p_${key.replaceAll("-", "_")}`);

/** Pure: principles found among those expected. */
export function score(chosen, principles) {
  const found = principles.filter((p) => chosen.includes(p)).length;
  return { found, total: principles.length, extra: chosen.filter((p) => !principles.includes(p)).length };
}

/** Pure: a pledge choice is exactly three distinct keys of the list. */
export const valid = (choice) => Array.isArray(choice) && choice.length === 3 && new Set(choice).size === 3 && choice.every((c) => PLEDGES.includes(c));

function dilemma(el, props, ctx, t) {
  const lang = ctx.lang;
  const cases = props.cases || [];
  let at = 0;
  let chosen = [];
  let shown = false;
  const say = live(el);
  const box = h("div", { class: "aw-dilemma" });
  const draw = () => {
    const c = cases[at];
    const sc = score(chosen, c.principles);
    const perfect = sc.found === sc.total && !sc.extra;
    const feedback = t("overlap", sc.found, sc.total) + (sc.extra ? " " + t("extra", sc.extra) : "");
    fill(box,
      h("p", { class: "aw-muted", text: t("caseOf", at + 1, cases.length) }),
      h("blockquote", { class: "aw-case", tabindex: "-1", text: tr(c.text, lang) }),
      h("p", { class: "aw-prompt", text: t("pick") }),
      h("div", { class: "aw-options aw-principles", role: "group", "aria-label": t("pick") }, PRINCIPLES[lang].map((name, i) => {
        const n = i + 1;
        const on = chosen.includes(n);
        const state = shown ? (c.principles.includes(n) ? "is-answer" : on ? "is-wrong" : "") : "";
        return h("button", { type: "button", class: `aw-opt ${state}`.trim(), "aria-pressed": String(on), disabled: shown || (!on && chosen.length >= 3),
          on: { click: () => { chosen = on ? chosen.filter((x) => x !== n) : [...chosen, n]; draw(); box.querySelectorAll(".aw-principles .aw-opt")[i].focus(); } } },
        h("span", { class: "aw-num", text: String(n) }), name);
      })),
      shown ? h("div", { class: "aw-reveal-box", tabindex: "-1" },
        h("p", {}, icon(perfect ? "check" : "spark"), " ", h("strong", { text: feedback }), " ",
          `${t("expected")} · ${c.principles.map((p) => PRINCIPLES[lang][p - 1]).join(", ")}.`),
        h("p", { text: tr(c.reveal, lang) }), sourceLine(ctx, "unesco-2021", t("paraphrase"))) : null,
      h("p", { class: "aw-actions" }, !shown ? button(t("reveal"), () => { shown = true; draw(); box.querySelector(".aw-reveal-box")?.focus(); say(feedback); }, { class: "ac-btn", disabled: !chosen.length })
        : button(t(at < cases.length - 1 ? "next" : "again"), () => {
          at = (at + 1) % cases.length; chosen = []; shown = false; draw();
          box.querySelector(".aw-case").focus();
        }, { class: "ac-btn" }),
      shown && !perfect ? button(t("edit"), () => {
        shown = false;
        draw();
        box.querySelector('[aria-pressed="true"]').focus();
      }, { class: "ac-btn ac-btn-quiet" }) : null));
  };
  add(el, prompt(tr(props.prompt, lang)), box);
  if (cases.length) draw();
}

function pledge(el, props, ctx, t) {
  const saved = ctx.pledges?.();
  let chosen = [...new Set(Array.isArray(saved) ? saved : [])].filter((p) => PLEDGES.includes(p)).slice(0, 3);
  const say = live(el);
  const list = h("div", { class: "aw-pledges" });
  const status = h("p", { class: "aw-muted" });
  const draw = () => {
    fill(list, ...PLEDGES.map((p, i) => {
      const on = chosen.includes(p);
      return h("button", { type: "button", class: "aw-pledge", "aria-pressed": String(on), disabled: !on && chosen.length >= 3,
        on: { click: () => {
          chosen = on ? chosen.filter((x) => x !== p) : [...chosen, p];
          ctx.savePledges?.(chosen);
          draw(); list.children[i].focus();
          say(valid(chosen) ? t("saved") : t("chosen", chosen.length));
        } } }, icon(on ? "check" : "spark"), h("span", { text: pledgeLabel(p, ctx.lang) }));
    }));
    status.textContent = valid(chosen) ? t("saved") : t("chosen", chosen.length);
  };
  add(el, prompt(tr(props.prompt, ctx.lang) || t("choose3")), list, status);
  draw();
}

export function mount(el, key, props, ctx) {
  const t = strings(STR, ctx.lang);
  el.classList.add("aw-dilemma-w", `aw-${key}`);
  (key === "pledge" ? pledge : dilemma)(el, props, ctx, t);
}
