// Unit tests of the « Fiche démarche » card (demarche.js): strings in both languages, the situation tabs (ARIA and
// keyboard), numbered steps, cases and « Lire la suite », the CERFA buttons, the delays, the source line and the
// plain-text copy; nothing from a hostile string is interpreted. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
globalThis.CustomEvent = class {};

const { state } = await import("../../birds/web/static/core.js");
const {
  DEMARCHE_STRINGS,
  demarcheText,
  fmtDay,
  formLabel,
  lineNodes,
  openCase,
  renderDemarche,
  selectedIndex,
  shownCount,
  sourceLine,
} = await import("../../birds/web/static/demarche.js");

state.prefs.lang = "fr";

test("French first, English parity: the same keys, no empty string, the same placeholders", () => {
  const { fr, en } = DEMARCHE_STRINGS;
  assert.deepEqual(Object.keys(fr).sort(), Object.keys(en).sort());
  for (const k of Object.keys(fr)) {
    assert.ok(fr[k] && en[k], k);
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(fr[k]), vars(en[k]), k);
  }
});

// the shape the harness builds (birds/harness/tools/opendata/demarches.py card()), text from fiche F1420
const step = (title, n = 1, extra = {}) => ({
  title,
  lines: Array.from({ length: n }, (_, i) => ({ t: "p", x: `Paragraphe ${i + 1} de « ${title} ».` })),
  more: false,
  cases: [],
  ...extra,
});
const W = {
  type: "demarche",
  id: "F1420",
  title: "Demande d'extrait de casier judiciaire (bulletin n°3)",
  intro: "Le bulletin n°3 du casier judiciaire est un extrait qui comporte les condamnations les plus graves.",
  kind: "Fiche pratique",
  audience: "Particuliers",
  url: "https://www.service-public.fr/particuliers/vosdroits/F1420",
  updated: "2023-08-11",
  asof: "2026-12-04",
  situations: [
    { title: "Vous êtes né en métropole", steps: [step("Comment faire la demande ?", 2)] },
    { title: "Vous êtes né en outre-mer", steps: [step("En Guadeloupe", 1)] },
    {
      title: "Vous êtes né à l'étranger",
      steps: [
        step("Comment faire la demande d'extrait de casier judiciaire ?", 5, {
          more: true,
          cases: [{ title: "Par internet", lines: [{ t: "li", x: "Remplir le formulaire" }, { t: "li", x: "Valider" }] }],
        }),
      ],
    },
  ],
  selected: 2,
  partial: true,
  cerfa: [{ title: "Demande d'extrait de casier judiciaire", url: "https://www.formulaires.service-public.fr/gf/cerfa_10071.do", num: "10071*16", kind: "Formulaire" }],
  services: [{ title: "Demande en ligne <img src=x onerror=alert(1)>", url: "javascript:alert(1)", kind: "Téléservice", source: "Ministère de la justice" }],
  body: { title: "Casier judiciaire national", url: "", detail: "" },
  deadlines: [{ text: "dans un délai de 2 semaines maximum", n: 2, unit: "weeks", step: 1, date: "2026-12-18" }],
  source: { label: "Service-Public.gouv.fr (DILA)", url: "https://www.service-public.fr/particuliers/vosdroits/F1420" },
  license: { label: "Licence Ouverte 2.0", url: "https://www.etalab.gouv.fr/licence-ouverte-open-licence/" },
  asks: [],
};

test("dates in the reader's locale, the selected situation within range, the form's number", () => {
  assert.equal(fmtDay("2023-08-11"), "11 août 2023");
  assert.equal(fmtDay("août"), "");
  assert.equal(selectedIndex(W), 2);
  assert.equal(selectedIndex({ ...W, selected: 9 }), 0);
  assert.equal(formLabel(W.cerfa[0]), "Cerfa n° 10071*16");
  assert.equal(formLabel({ title: "Modèle de lettre" }), "Modèle de lettre");
  state.prefs.lang = "en";
  assert.equal(fmtDay("2023-08-11"), "11 August 2023");
  assert.equal(formLabel(W.cerfa[0]), "Cerfa no. 10071*16");
  state.prefs.lang = "fr";
});

test("the source line: last update, Service-Public.gouv.fr (DILA), the licence", () => {
  assert.equal(sourceLine(W), "Mis à jour le 11 août 2023 · Source : Service-Public.gouv.fr (DILA) · Licence Ouverte 2.0");
  state.prefs.lang = "en";
  assert.equal(sourceLine(W), "Updated on 11 August 2023 · Source: Service-Public.gouv.fr (DILA) · Licence Ouverte 2.0");
  state.prefs.lang = "fr";
});

test("lines: a list grouped, a note labelled, a service as a link", () => {
  const nodes = lineNodes([{ t: "li", x: "a" }, { t: "li", x: "b" }, { t: "note", k: "Attention", x: "c" }, { t: "p", x: "d" }]);
  assert.equal(nodes.length, 3);
  assert.equal(nodes[0].tagName, "UL");
  assert.equal(nodes[0].children.length, 2);
  assert.match(nodes[1].textContent, /^Attention c$/);
  assert.ok(nodes[1].classList.contains("dm-note-warn"));
});

test("the copy holds the chosen situation's numbered steps, the form, the delay, the body and the source", () => {
  const t = demarcheText(W);
  assert.match(t, /^Vos droits et démarches — Demande d'extrait de casier judiciaire \(bulletin n°3\) \(Vous êtes né à l'étranger\)/);
  assert.match(t, /\n1\. Comment faire la demande d'extrait de casier judiciaire \?/);
  assert.match(t, /- Par internet : Remplir le formulaire Valider/);
  assert.match(t, /Formulaires : Cerfa n° 10071\*16 — Demande d'extrait/);
  assert.match(t, /Délais écrits dans la fiche : dans un délai de 2 semaines maximum/);
  assert.match(t, /Organisme compétent : Casier judiciaire national/);
  assert.match(t, /Licence Ouverte 2.0 — https:\/\/www.service-public.fr\/particuliers\/vosdroits\/F1420$/);
  assert.match(demarcheText(W, true), /\[Cerfa n° 10071\*16\]\(https:\/\/www.formulaires/);
  assert.equal(demarcheText({ type: "other" }), "");
});

test("the card: tabs with ARIA, the picked situation open, numbered steps, « Lire la suite », cases", () => {
  const el = renderDemarche(W);
  assert.equal(el.getAttribute("data-widget"), "demarche");
  assert.equal(el.getAttribute("data-fiche"), "F1420");
  const tabs = el.querySelectorAll(".dm-tab");
  assert.equal(tabs.length, 3);
  assert.equal(el.querySelector(".dm-tabs").getAttribute("role"), "tablist");
  assert.deepEqual(tabs.map((b) => b.getAttribute("aria-selected")), ["false", "false", "true"]);
  const panels = el.querySelectorAll(".dm-panel");
  assert.deepEqual(panels.map((p) => p.hidden), [true, true, false]);
  assert.equal(panels[2].getAttribute("aria-labelledby"), tabs[2].getAttribute("id"));
  assert.equal(tabs[2].getAttribute("aria-controls"), panels[2].getAttribute("id"));
  // the open panel: one step numbered 1, three paragraphs shown, two more and the fiche's « suite » behind a disclosure
  const shown = panels[2];
  assert.equal(shown.querySelector(".dm-num").textContent, "1");
  assert.equal(shown.querySelectorAll(".dm-p").length, 6); // 3 shown + 2 in « Lire la suite » + « La suite sur la fiche »
  assert.equal(shown.querySelector(".dm-more").querySelector("summary").textContent, "Lire la suite");
  assert.equal(shown.querySelector(".dm-case").querySelector("summary").textContent, "Par internet");
  assert.equal(shown.querySelector(".dm-step-body").getAttribute("lang"), "fr");
  // a click and the keyboard move the tab
  tabs[0].click();
  assert.deepEqual(panels.map((p) => p.hidden), [false, true, true]);
  assert.equal(tabs[0].getAttribute("aria-selected"), "true");
  tabs[0].focus();
  el.querySelector(".dm-tabs").dispatch("keydown", { key: "End" });
  assert.deepEqual(panels.map((p) => p.hidden), [true, true, false]);
  assert.equal(document.activeElement, tabs[2]);
  el.querySelector(".dm-tabs").dispatch("keydown", { key: "ArrowRight" });
  assert.equal(tabs[0].getAttribute("aria-selected"), "true");
});

test("the card: CERFA button, delay with its date, body, partial note, actions and the sourced footer", () => {
  const el = renderDemarche(W);
  const cerfa = el.querySelector(".dm-cerfa");
  assert.equal(cerfa.tagName, "A");
  assert.equal(cerfa.getAttribute("href"), W.cerfa[0].url);
  assert.equal(cerfa.getAttribute("rel"), "noopener noreferrer");
  assert.match(cerfa.textContent, /Cerfa n° 10071\*16/);
  const text = el.textContent;
  assert.match(text, /dans un délai de 2 semaines maximum/);
  assert.match(text, /si le délai court à partir d'aujourd'hui : 18 décembre 2026/);
  assert.match(text, /Organisme compétent/);
  assert.match(text, /dépend de vos réponses sur service-public.fr/);
  assert.match(text, /Ouvrir la fiche complète/);
  const footer = el.querySelector("footer");
  assert.match(footer.textContent, /Mis à jour le 11 août 2023 · Source : Service-Public.gouv.fr \(DILA\) · Licence Ouverte 2.0/);
  const hrefs = el.querySelectorAll("a").map((a) => a.getAttribute("href"));
  assert.ok(hrefs.includes(W.source.url) && hrefs.includes(W.license.url));
  // a hostile service: its title is text, its javascript: link is no link at all
  assert.match(text, /Demande en ligne <img src=x onerror=alert\(1\)>/);
  assert.ok(!hrefs.some((u) => String(u).startsWith("javascript")));
  assert.equal(el.querySelectorAll("img").length, 0);
});

test("a section opening on sub-headings shows its first paragraph too, never headings alone", () => {
  const lines = [{ t: "h", x: "Conditions" }, { t: "h", x: "Cas général" }, { t: "h", x: "Depuis 2023" }, { t: "p", x: "Le texte." }, { t: "p", x: "Suite." }];
  const el = renderDemarche({ ...W, situations: [{ title: "", steps: [step("Indemnisation", 0, { lines })] }], selected: 0 });
  const body = el.querySelector(".dm-step-body");
  const shown = body.children.filter((c) => !c.classList.contains("dm-more")).map((c) => c.textContent);
  assert.ok(shown.includes("Le texte."));
  assert.equal(body.querySelector(".dm-more").querySelectorAll(".dm-p").length, 1);
});

test("one situation: no tabs; nothing to show: no card", () => {
  const one = renderDemarche({ ...W, situations: [{ title: "", steps: [step("Qui peut en bénéficier ?")] }], selected: 0, partial: false });
  assert.equal(one.querySelectorAll(".dm-tab").length, 0);
  assert.equal(one.querySelectorAll(".dm-panel").length, 1);
  assert.equal(one.querySelectorAll(".dm-partial").length, 0);
  assert.equal(renderDemarche({ type: "demarche", situations: [] }), null);
  assert.equal(renderDemarche({ type: "water" }), null);
});

// the review of 2026-12-04: the answer the person asked for is never behind a click, the card stays short, the date
// is said once, and the labels are the reader's language
test("a step with one or two cases opens the first one, or the case of the person's situation", () => {
  const two = [{ title: "Naissance d'un seul enfant" }, { title: "Naissances multiples" }];
  assert.equal(openCase(two, ""), 0);
  assert.equal(openCase([...two, { title: "Adoption" }], ""), -1);
  assert.equal(openCase([...two, { title: "Adoption" }], "Adoption"), 2);
  assert.equal(openCase([], "x"), -1);
});

test("a line ending on « : » never hides the list it announces", () => {
  const ln = (t, x) => ({ t, x });
  const lines = [ln("p", "Un."), ln("p", "Deux."), ln("p", "Vous devez remplir les conditions suivantes :"), ln("li", "a"), ln("li", "b"), ln("p", "Après.")];
  assert.equal(shownCount(lines), 5);
  assert.equal(shownCount([ln("p", "Un."), ln("p", "Deux."), ln("p", "Trois."), ln("li", "a")]), 3);
  assert.equal(shownCount([ln("h", "Titre"), ln("h", "Sous-titre"), ln("h", "Cas"), ln("p", "Texte.")]), 4);
});

test("sections past the second show by title; a step with no title says « Présentation »; the date only in the footer", () => {
  const w = {
    ...W,
    selected: 0,
    situations: [{ title: "", steps: [step("", 1), step("Conditions", 1), step("Démarche", 2), step("Délais", 1)] }],
  };
  state.prefs.lang = "fr";
  const el = renderDemarche(w);
  const steps = el.querySelectorAll(".dm-step");
  assert.equal(steps.length, 4);
  assert.equal(steps[0].querySelector(".dm-step-title").textContent, "Présentation");
  assert.equal(steps[1].querySelector(".dm-fold"), null);
  const fold = steps[2].querySelector(".dm-fold");
  assert.ok(fold && !fold.open);
  assert.equal(fold.querySelector("summary").textContent, "Démarche");
  assert.equal(steps[2].querySelector(".dm-num").textContent, "3");
  assert.doesNotMatch(el.querySelector(".dm-meta").textContent, /Mis à jour/);
  assert.match(el.querySelector("footer").textContent, /Mis à jour le 11 août 2023/);
  assert.match(demarcheText(w), /\n1\. Présentation/);
});

test("forms and online services under their own labels; every note kind in both languages", () => {
  const w = {
    ...W,
    services: [{ title: "Demande en ligne", url: "https://www.service-public.fr/x", kind: "Téléservice", source: "Ministère" }],
  };
  state.prefs.lang = "en";
  const el = renderDemarche(w);
  const labels = el.querySelectorAll(".dm-label").map((x) => x.textContent);
  assert.ok(labels.includes("Forms") && labels.includes("Online"));
  const notes = lineNodes([{ t: "note", k: "ASavoir", x: "a" }, { t: "note", k: "Rappel", x: "b" }, { t: "note", k: "ANoter", x: "c" }]);
  assert.deepEqual(notes.map((n) => n.textContent), ["Good to know a", "Reminder b", "Note c"]);
  assert.match(el.querySelector(".dm-meta").textContent, /^Fact sheet/);
  state.prefs.lang = "fr";
  assert.deepEqual(
    lineNodes([{ t: "note", k: "ASavoir", x: "a" }, { t: "note", k: "Rappel", x: "b" }]).map((n) => n.textContent),
    ["À savoir a", "Rappel b"],
  );
});
