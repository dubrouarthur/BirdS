// Bird Academy (docs/ACADEMY.md): router and pages. The server returns the same shell for every Academy address
// (/academie/… in French, /en/academy/… in English); this module draws the page the address names, from the course
// data files (static/academy/courses/<id>.json). Internal links move with history.pushState; Back works.

import { accountControls } from "./account.js";
import { ProgressSync, request, submissionId } from "./sync.js";
import { art, credit, loadArt } from "./art.js";
import { learnerProgram } from "./program.js";
import { button, fill, h, icon, tr } from "./dom.js";
import { guide } from "./guide.js";
import { translator } from "./i18n.js";
import * as P from "./progress.js";
import { clearAttempts, lessonCheck, remoteQuiz } from "./quiz.js";
import { mountWidget } from "../widgets/index.js";

const ROOT = new URL("../", import.meta.url);
const STATIC = new URL("../../", import.meta.url).href;
const lang = document.documentElement.lang === "en" ? "en" : "fr";
const t = translator(lang);
const BASE = lang === "en" ? "/en/academy" : "/academie";
const COMPANY = lang === "en" ? "companies" : "entreprises";
const SEG = lang === "en" ? { exam: "exam", cert: "certificate", glossary: "glossary" } : { exam: "examen", cert: "certificat", glossary: "glossaire" };
const OTHER = lang === "en" ? { base: "/academie", exam: "examen", cert: "certificat", glossary: "glossaire" } : { base: "/en/academy", exam: "exam", cert: "certificate", glossary: "glossary" };
const kv = {
  get: (k) => window.localStorage.getItem(k),
  set: (k, v) => (v === null ? window.localStorage.removeItem(k) : window.localStorage.setItem(k, v)),
};
const sync = new ProgressSync(kv, (changed) => {
  progress = sync.progress;
  const switched = scope !== sync.scope;
  const was = scope;
  scope = sync.scope;
  if (!catalog) return;
  if (switched) {
    if (was && was.split(":")[0] === scope.split(":")[0]) clearAttempts(was);
    document.querySelector(".ac-claim")?.close();
    account.close();
    program.reset();
    program.refresh();
  }
  // Keep the current activity intact when another device merely advances a different lesson.
  if (switched || (changed && main.querySelector(".ac-progress-panel, .ac-diplomas"))) route(false, false);
  else if (changed) header();
  account.update();
});
const program = learnerProgram({
  sync, t, lang, base: BASE, login: () => account.open(), go,
  update: () => { if (catalog && main.querySelector(".ac-progress-panel")) home(); },
});
const account = accountControls(sync, lang, t, program);
let progress = sync.progress;
let scope = sync.scope;
const save = () => sync.save();
const cache = new Map();
let catalog = null;
let sources = {};
const main = document.getElementById("ac");

async function json(rel) {
  if (!cache.has(rel)) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 15000);
    const loading = fetch(new URL(rel, ROOT), { signal: controller.signal }).then(r => {
      if (!r.ok) throw new Error(String(r.status));
      return r.json();
    }).catch(error => {
      cache.delete(rel);
      throw error;
    }).finally(() => clearTimeout(timer));
    cache.set(rel, loading);
  }
  return cache.get(rel);
}
const course = (id) => json(`courses/${id}.json`);

// ------------------------------------------------------------------ theme, header, footer

function prefs() {
  try {
    return JSON.parse(window.localStorage.getItem("bird.prefs") || "{}") || {};
  } catch {
    return {};
  }
}
function isDark() {
  const th = prefs().theme;
  return th === "dark" || (th !== "light" && window.matchMedia("(prefers-color-scheme: dark)").matches);
}
function applyTheme() {
  const th = prefs().theme;
  if (th === "light" || th === "dark") document.documentElement.dataset.theme = th;
  else delete document.documentElement.dataset.theme;
}
function setPref(k, v) {
  try {
    window.localStorage.setItem("bird.prefs", JSON.stringify({ ...prefs(), [k]: v }));
  } catch {
    /* storage refused: this visit only */
  }
}

function altHref() {
  const parts = location.pathname.replace(/\/+$/, "").split("/").filter(Boolean).slice(lang === "en" ? 2 : 1);
  const map = { [SEG.exam]: OTHER.exam, [SEG.cert]: OTHER.cert, [SEG.glossary]: OTHER.glossary };
  map[COMPANY] = lang === "en" ? "entreprises" : "companies";
  if (parts[0] in map) parts[0] = map[parts[0]];
  return [OTHER.base, ...parts].join("/");
}

function header() {
  const themeBtn = h("button", { type: "button", class: "ac-icon-btn", "aria-pressed": String(isDark()) });
  const drawTheme = () => {
    fill(themeBtn, icon(isDark() ? "sun" : "moon"), h("span", { class: "ac-sr", text: isDark() ? t("nav.theme.light") : t("nav.theme.dark") }));
    themeBtn.setAttribute("aria-pressed", String(isDark()));
    themeBtn.title = isDark() ? t("nav.theme.light") : t("nav.theme.dark");
  };
  themeBtn.addEventListener("click", () => {
    setPref("theme", isDark() ? "light" : "dark");
    applyTheme();
    drawTheme();
  });
  drawTheme();
  const langLink = h("a", { class: "ac-lang", href: altHref(), hreflang: lang === "en" ? "fr" : "en", lang: lang === "en" ? "fr" : "en", "aria-label": t("nav.langAria"),
    on: { click: () => setPref("lang", lang === "en" ? "fr" : "en") } }, lang === "en" ? "FR" : "EN");
  const head = document.getElementById("ac-head");
  fill(head, h("div", { class: "ac-topbar" },
    h("a", { class: "ac-brand", href: BASE, data: { nav: "" }, "aria-label": t("nav.home") },
      h("img", { class: "ac-logo is-light", src: `${STATIC}brand/logo-horizontal.svg`, alt: "", width: 96, height: 26 }),
      h("img", { class: "ac-logo is-dark", src: `${STATIC}brand/logo-horizontal-dark.svg`, alt: "", width: 96, height: 26 }),
      h("span", { class: "ac-brand-word", text: "Academy" })),
    h("nav", { class: "ac-nav", "aria-label": t("app.name") },
      h("a", { href: `${BASE}#parcours`, data: { nav: "" }, text: t("nav.courses") }),
      h("a", { href: `${BASE}/${SEG.glossary}`, data: { nav: "" }, text: t("nav.glossary") }),
      h("a", { href: `${BASE}/${SEG.cert}`, data: { nav: "" }, text: t("nav.cert") })),
    h("div", { class: "ac-bar-end" }, langLink, themeBtn, account.header(), h("a", { class: "ac-btn ac-btn-small", href: "/", text: t("nav.chat") }))));
  const skip = document.getElementById("ac-skip");
  skip.textContent = t("nav.skip");
}

function footer() {
  const foot = document.getElementById("ac-foot");
  fill(foot, h("div", { class: "ac-foot-in" },
    h("div", { class: "ac-foot-brand" }, h("p", { class: "ac-foot-line", text: t("app.tagline") }),
      h("p", { class: "ac-muted" }, art("obj-france", { cls: "ac-foot-flag" }), t("app.made"), " · Bird Academy")),
    h("div", { class: "ac-foot-notes" },
      h("p", { text: credit(lang) || t("foot.credit") }),
      h("p", {}, t("foot.unesco"), " ", h("a", { href: sources["unesco-2021"].url, rel: "noopener noreferrer", text: t("lesson.unescoLink") })),
      h("p", { text: t("foot.sources") }),
      h("p", {}, h("a", { href: "/a-propos/confidentialite", text: t("foot.privacy") }), " · ", h("a", { href: altHref(), text: t("nav.lang") })))));
}

// ------------------------------------------------------------------ helpers

const link = (href, text, cls = "") => h("a", { href, class: cls, data: { nav: "" } }, text);
const crumbs = (...items) => h("nav", { class: "ac-crumbs", "aria-label": t("nav.crumbs") },
  h("ol", {}, items.map(([label, href], i) => h("li", {}, href && i < items.length - 1 ? link(href, label) : h("span", { "aria-current": i === items.length - 1 ? "page" : null, text: label })))));
const lessonUrl = (c, l) => `${BASE}/${c}/${l}`;
const courseUrl = (c) => `${BASE}/${c}`;
const totalLessons = () => (catalog?.courses || []).reduce((a, c) => a + (c.lessons ? c.lessons.length : 0), 0);
const seenCount = () => (catalog?.courses || []).reduce((a, c) => a + (c.lessons || []).filter((l) => progress.seen[P.lessonKey(c.id, l.id)]).length, 0);

function sourceItem(id) {
  const src = sources[id];
  if (!src) return null;
  return h("li", { class: "ac-src" },
    h("a", { href: src.url, rel: "noopener noreferrer", text: src.title }),
    h("span", { class: "ac-muted", text: ` · ${src.publisher}, ${src.year}` }),
    h("span", { class: "ac-src-lic", text: ` · ${tr(src.licence, lang)}` }));
}

function sourceInline(id) {
  const src = sources[id];
  return src ? h("p", { class: "ac-fig-src" }, `${t("lesson.source")} `, h("a", { href: src.url, rel: "noopener noreferrer", text: `${src.publisher}, ${src.year}` })) : null;
}

function progressBar(done, total, label) {
  return h("div", { class: "ac-bar", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": String(total), "aria-valuenow": String(done), "aria-label": label },
    h("span", { style: { width: `${total ? (done / total) * 100 : 0}%` } }));
}

const widgetCtx = () => ({
  lang,
  t,
  sources,
  art: (name, opts = {}) => art(name, { lang, ...opts }),
  pledges: () => progress.pledges,
  savePledges: (list) => { P.setPledges(progress, list); save(); },
});

// ------------------------------------------------------------------ pages

const copy = (fr, en) => lang === "en" ? en : fr;

// Keep the chosen goal on return from a lesson, without storing a profile.
let interest = 0;
function practiceLinks() {
  const groups = [
    [copy("Au quotidien", "Everyday life"), [
      ["usage", "consigne", copy("Écrire une consigne", "Write a prompt")],
      ["usage", "iterer", copy("Améliorer un texte", "Improve a draft")],
      ["usage", "sources", copy("Retrouver une source", "Trace a source")],
      ["usage", "donnees-perso", copy("Protéger mes données", "Protect my data")],
    ]],
    [copy("Au travail", "At work"), [
      ["travail", "documents", copy("Réviser un document", "Revise a document")],
      ["travail", "tableaux", copy("Vérifier un budget", "Check a budget")],
      ["travail", "atelier", copy("Corriger du code", "Fix a code error")],
      ["travail", "agents", copy("Déléguer une tâche", "Delegate a task")],
    ]],
    [copy("Vérifier une réponse", "Check an answer"), [
      ["limites", "hallucinations", copy("Repérer une invention", "Spot a fabrication")],
      ["limites", "biais", copy("Détecter un biais", "Recognise bias")],
      ["limites", "hypertrucages", copy("Examiner une image", "Examine an image")],
      ["limites", "consignes-cachees", copy("Repérer un piège", "Find hidden instructions")],
    ]],
    [copy("Comprendre l’IA", "Understand AI"), [
      ["decouvrir", "une-idee", copy("Découvrir les bases", "Start with the basics")],
      ["langage", "mot-suivant", copy("Prédire le mot suivant", "Predict the next word")],
      ["consomme", "une-reponse", copy("Estimer l’énergie", "Estimate energy use")],
      ["ethique", "principes", copy("Discuter d’un dilemme", "Explore a dilemma")],
    ]],
  ];
  const grid = h("div", { class: "ac-practice-grid", "aria-live": "polite" });
  const switchers = groups.map(([name], i) => button(name, () => {
    interest = i;
    show();
  }, { class: "aw-opt" }));
  function show() {
    switchers.forEach((b, i) => b.setAttribute("aria-pressed", String(interest === i)));
    fill(grid, groups[interest][1].map(([cid, lid, label]) => {
      const lesson = catalog.courses.find((c) => c.id === cid && c.published)?.lessons.find((l) => l.id === lid);
      if (!lesson) return null;
      const done = P.completed(progress, P.lessonKey(cid, lid));
      return link(lessonUrl(cid, lid), [art(lesson.art, { lang, sizes: "76px" }),
        h("span", {}, h("strong", { text: label }), h("small", { text: done ? copy("Déjà vérifié", "Checked") : t("course.minutes", lesson.minutes) })),
        icon(done ? "check" : "arrow")], "ac-practice-link");
    }));
  }
  show();
  return h("section", { class: "ac-practice", "aria-labelledby": "ac-practice-title" },
    h("h2", { id: "ac-practice-title", text: copy("Que voulez-vous apprendre ?", "What would you like to learn?") }),
    h("div", { class: "aw-options ac-interests", role: "group", "aria-labelledby": "ac-practice-title" }, switchers), grid);
}

function tryPrompt(lesson, cid, lid) {
  const text = tr(lesson.tryIt, lang);
  const example = h("blockquote", { class: "ac-try-text", text });
  const status = h("span", { class: "ac-muted", role: "status" });
  const copyButton = button(t("lesson.copy"), async () => {
    try {
      await navigator.clipboard.writeText(text);
      status.textContent = t("lesson.copied");
    } catch {
      const range = document.createRange();
      range.selectNodeContents(example);
      const selection = window.getSelection();
      selection?.removeAllRanges();
      selection?.addRange(range);
      status.textContent = t("lesson.manual");
    }
  }, { class: "ac-btn ac-btn-primary" });
  return h("section", { class: "ac-box ac-try", "aria-labelledby": "ac-try" },
    h("h2", { id: "ac-try", text: t("lesson.try") }), h("p", { class: "ac-muted", text: t("lesson.tryLead") }),
    example, h("div", { class: "ac-actions" }, copyButton,
      h("a", { class: "ac-btn ac-btn-quiet", href: `/?academie=${cid}.${lid}` }, t("lesson.tryCta"))), status);
}

function courseCard(c) {
  const ids = (c.lessons || []).map((l) => l.id);
  const st = P.courseStatus(progress, c.id, ids);
  const img = art(c.hero, { lang, sizes: "(max-width: 700px) 92vw, 360px" });
  const body = h("div", { class: "ac-card-body" },
    h("p", { class: "ac-card-n", text: `${t("course.n", c.order)} · ${t(`course.level${c.level}`)}` }),
    h("h3", { class: "ac-card-title" }, c.published ? link(courseUrl(c.id), tr(c.title, lang), "ac-card-link") : h("span", { text: tr(c.title, lang) })),
    h("p", { class: "ac-card-lead", text: tr(c.lead, lang) }),
    c.published
      ? h("div", { class: "ac-card-meta" }, h("span", {}, icon("book"), t("course.lessons", ids.length)), h("span", {}, icon("clock"), t("course.minutes", c.minutes)),
        st.passed ? h("span", { class: "ac-pill is-pass" }, icon("check"), t("course.badge")) : null)
      : h("p", { class: "ac-card-meta" }, h("span", { class: "ac-pill", text: t("course.soon") }), h("span", { text: t("course.lessons", c.lessonsPlanned) })),
    c.published && st.seen ? h("div", { class: "ac-checked" },
      progressBar(st.done, st.total, t("course.done", st.done, st.total)),
      h("span", { text: t("course.done", st.done, st.total) })) : null);
  return h("li", { class: `ac-card is-tint-${c.tint || "blue"} ${c.published ? "" : "is-soon"}`.trim() }, h("div", { class: "ac-card-art" }, img), body);
}

async function home() {
  document.title = `${t("app.name")} · ${t("app.tagline")}`;
  const next = P.resumeLesson(progress, catalog);
  const started = seenCount() > 0;
  const first = catalog.courses.find((c) => c.published);
  const resume = catalog.courses.find((c) => c.id === next?.course)?.lessons.find((l) => l.id === next.lesson);
  const completed = catalog.courses.reduce((count, c) => count + (c.lessons || []).filter((l) => P.completed(progress, P.lessonKey(c.id, l.id))).length, 0);
  const review = catalog.courses.find((c) => c.quiz && !progress.receipts[c.id]);
  const earned = P.eligible(progress, catalog);
  const cta = earned ? `${BASE}/${SEG.cert}` : next ? lessonUrl(next.course, next.lesson) : review ? `${courseUrl(review.id)}#quiz`
    : catalog.certificate?.open ? `${BASE}/${SEG.cert}` : first ? courseUrl(first.id) : `${BASE}#parcours`;
  const start = earned ? t("home.certCta") : started && next ? copy("Reprendre", "Resume") : started && review ? t("lesson.toQuiz")
    : started && catalog.certificate?.open ? t("home.certCta") : copy("Commencer", "Get started");
  fill(main, program.notice(),
    program.board(catalog, progressBar) || h("section", { class: "ac-hero" },
      h("div", { class: "ac-hero-text" },
        h("p", { class: "ac-kicker", text: copy("Gratuit · Compte facultatif", "Free · Optional account") }),
        h("h1", { tabindex: "-1" }, copy("L’IA, ça ", "Learn AI "), h("span", { text: copy("s’apprend.", "by doing.") })),
        h("p", { class: "ac-lead", text: copy(
          "Découvrez comment l’IA écrit, vérifiez ses réponses et estimez sa consommation d’énergie. Chaque leçon vous propose une expérience à faire vous-même.",
          "Explore how AI writes, learn to check its answers and estimate its energy use. Try a hands-on activity in every lesson.") }),
        h("div", { class: "ac-actions" }, link(cta, [start, icon("arrow")], "ac-btn ac-btn-primary"), link(`${BASE}#parcours`, t("home.see"), "ac-btn ac-btn-quiet")),
        !earned && started && resume ? h("p", { class: "ac-resume", text: `${tr(resume.title, lang)} · ${t("course.minutes", resume.minutes)}` }) : null,
        h("div", { class: "ac-business-links" },
          link(`${BASE}/${COMPANY}`, [copy("Créez un parcours personnalisé", "Create a custom learning path"), icon("arrow")], "ac-company-entry"),
          program.entry())),
      h("div", { class: "ac-hero-art" }, art("chemin-drapeaux", { lang, eager: true, decorative: false, sizes: "(max-width: 700px) 68vw, 460px" }))),
    practiceLinks(),
    h("section", { class: "ac-section", id: "parcours", "aria-labelledby": "ac-courses-h" },
      h("div", { class: "ac-program" },
        h("div", {}, h("p", { class: "ac-kicker", text: copy("Le programme", "The programme") }),
          h("h2", { id: "ac-courses-h", text: copy("Avancez à votre rythme", "Learn at your own pace") }),
          h("p", { class: "ac-section-lead", text: copy("Suivez les parcours dans l’ordre ou choisissez un sujet. Chaque parcours se termine par un quiz.",
            "Follow the courses in order or pick a topic. Every course ends with a quiz.") })),
        h("div", { class: "ac-program-meter" },
          h("strong", { text: started ? t("course.done", completed, totalLessons()) :
            copy(`${catalog.courses.filter(c => c.published).length} parcours · ${totalLessons()} leçons`, `${catalog.courses.filter(c => c.published).length} courses · ${totalLessons()} lessons`) }),
          started ? progressBar(completed, totalLessons(), t("course.done", completed, totalLessons())) : null,
          link(`${BASE}#ac-prog-h`, t("progress.title"), "ac-muted"))),
      program.shared ? null : account.invitation(),
      h("ol", { class: "ac-grid" }, catalog.courses.map(courseCard))),
    h("section", { class: "ac-split ac-cert-card" },
      h("div", { class: "ac-split-art" }, art("oiseau-sage", { lang }), art("obj-parchemin", { lang, cls: "ac-seal-mini" })),
      h("div", {}, h("h2", { text: t("home.certTitle") }), h("p", { text: t("home.certText") }), link(`${BASE}/${SEG.cert}`, t("home.certCta"), "ac-btn"))),
    h("section", { class: "ac-story" },
      h("div", { class: "ac-story-photo" }, art("bandeau-geants", { lang, decorative: false, sizes: "(max-width: 700px) 92vw, 1024px" })),
      h("div", { class: "ac-story-text" }, h("p", { class: "ac-kicker", text: copy("Énergie et environnement", "Energy and the environment") }), h("h2", { text: t("home.storyTitle") }), h("p", { text: t("home.storyText") }),
        catalog.courses.find((c) => c.id === "consomme" && c.published) ? link(courseUrl("consomme"), t("home.storyCta"), "ac-btn ac-btn-quiet") : null)),
    h("section", { class: "ac-inspired" }, art("obj-globe", { lang, cls: "ac-inspired-art" }), h("p", { text: t("home.inspired") })),
    progressPanel());
}

function progressPanel() {
  const status = h("p", { class: "ac-muted", id: "ac-reset-result", role: "status", tabindex: "-1" });
  return h("section", { class: "ac-progress-panel", "aria-labelledby": "ac-prog-h" },
    h("h2", { id: "ac-prog-h", text: t("progress.title") }), account.note(),
    h("p", { class: "ac-muted", text: sync.session ? t("account.private") : t("progress.local") }),
    sync.session ? button(t(sync.hasGuest ? "account.import" : "account.account"), () => account.open()) : null,
    h("p", { class: "ac-actions" },
      button(t("progress.export"), () => {
        const url = URL.createObjectURL(new Blob([P.exportJSON(progress)], { type: "application/json" }));
        const a = h("a", { href: url, download: "bird-academy.json" });
        document.body.append(a);
        a.click();
        a.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      }, { class: "ac-btn ac-btn-quiet" }),
      button(t("progress.clear"), async (event) => {
        if (!window.confirm(t(sync.session ? "account.confirm" : "progress.confirm"))) return;
        const btn = event.currentTarget;
        btn.disabled = true;
        const previous = sync.scope;
        const ok = await sync.reset();
        btn.disabled = false;
        if (ok) clearAttempts(previous);
        const message = document.getElementById("ac-reset-result");
        if (message) {
          message.textContent = t(ok ? "progress.cleared" : "account.resetFailed");
          message.focus();
        }
      }, { class: "ac-btn ac-btn-quiet" })), status);
}

async function coursePage(id) {
  const entry = catalog.courses.find((c) => c.id === id);
  if (!entry) return notFound();
  document.title = `${tr(entry.title, lang)} · ${t("app.name")}`;
  const hero = h("section", { class: `ac-course-hero is-tint-${entry.tint || "blue"}` },
    h("div", { class: "ac-course-hero-text" },
      h("p", { class: "ac-kicker", text: `${t("course.n", entry.order)} · ${t(`course.level${entry.level}`)}` }),
      h("h1", { tabindex: "-1", text: tr(entry.title, lang) }),
      h("p", { class: "ac-lead", text: tr(entry.lead, lang) })),
    h("div", { class: "ac-course-hero-art" }, art(entry.hero, { lang, eager: true, decorative: false, sizes: "(max-width: 700px) 92vw, 520px" })));
  if (!entry.published) {
    fill(main, crumbs([t("app.name"), BASE], [tr(entry.title, lang)]), hero, guide("thinking", t("course.soonText"), { lang }));
    return;
  }
  const c = await course(id);
  const ids = c.lessons.map((l) => l.id);
  const st = P.courseStatus(progress, id, ids);
  const next = P.resumeLesson(progress, { courses: [c] });
  const toQuiz = !next && entry.quiz;
  hero.querySelector(".ac-course-hero-text").append(
    h("p", { class: "ac-card-meta" }, h("span", {}, icon("book"), t("course.lessons", ids.length)), h("span", {}, icon("clock"), t("course.minutes", entry.minutes))),
    progressBar(st.done, st.total, t("course.done", st.done, st.total)),
    h("p", { class: "ac-muted", text: t("course.done", st.done, st.total) }),
    h("p", { class: "ac-actions" }, link(toQuiz ? `${courseUrl(id)}#quiz` : lessonUrl(id, next?.lesson || ids[0]),
      toQuiz ? t("lesson.toQuiz") : st.seen ? t("course.continue") : t("course.start"), "ac-btn ac-btn-primary")));
  const list = h("ol", { class: "ac-lessons" }, c.lessons.map((l, i) => {
    const k = P.lessonKey(id, l.id);
    const results = progress.check[k];
    const done = results?.length === l.check.length;
    return h("li", { class: `ac-lesson-row ${progress.seen[k] ? "is-seen" : ""} ${next?.lesson === l.id ? "is-next" : ""}` },
      h("div", { class: "ac-lesson-thumb" }, art(l.art, { lang })),
      h("div", { class: "ac-lesson-row-text" }, h("p", { class: "ac-card-n", text: t("lesson.of", i + 1, ids.length) }),
        h("h3", {}, link(lessonUrl(id, l.id), tr(l.title, lang), "ac-card-link")),
        h("p", { class: "ac-muted", text: tr(l.goal, lang) })),
      h("p", { class: "ac-lesson-row-end" }, h("span", { class: "ac-muted" }, icon("clock"), t("course.minutes", l.minutes)),
        !done ? (P.completed(progress, k) ? h("span", { class: "ac-pill" }, icon("check"), t("account.done")) : null) : results.includes(0)
          ? link(`${lessonUrl(id, l.id)}#ac-ck`, t("quiz.review"), "ac-pill is-review")
          : h("span", { class: "ac-pill is-pass" }, icon("check"), t("quiz.right"))));
  }));
  fill(main, crumbs([t("app.name"), BASE], [tr(entry.title, lang)]), program.back(id), hero,
    h("section", { class: "ac-section ac-syllabus" },
      h("h2", { text: copy("Au programme", "What you’ll learn") }), list), quizSection(entry));
}

function quizSection(entry) {
  const owner = sync.scope;
  const st = P.peek(progress.receipts[entry.id]);
  const earned = h("div", { class: "ac-quiz-earned" },
    st ? h("p", { class: "ac-pill is-pass" }, icon("check"), t("course.passed", st.s, st.n)) : null,
    st || progress.certificates[entry.id] ? certActions(entry) : null);
  return h("section", { class: "ac-quiz-card", id: "quiz", "aria-labelledby": "ac-quiz-h" },
    h("div", { class: "ac-quiz-art" }, art("obj-badge", { lang })),
    h("div", { class: "ac-quiz-body" },
      h("h2", { id: "ac-quiz-h", text: t("course.quiz") }),
      earned,
      entry.quiz ? h("p", { text: t("course.quizText") }) : h("p", { class: "ac-muted", text: t("course.quizSoon") }),
      entry.quiz ? remoteQuiz({ url: `/api/academy/quiz/${entry.id}`, lang, t, scope: owner, onResult: (res) => {
        if (owner === sync.scope && res.passed && res.receipt) {
          P.setReceipt(progress, entry.id, res.receipt);
          save();
          earned.replaceChildren();
          return [certActions(entry, true), program.back(entry.id)];
        }
      } }) : null));
}

function block(b) {
  switch (b.kind) {
    case "p":
      return h("p", { text: tr(b.text, lang) });
    case "list":
      return h("ul", { class: "ac-list" }, b.items.map((x) => h("li", { text: tr(x, lang) })));
    case "figure":
      return h("figure", { class: "ac-figure" }, h("p", { class: "ac-figure-value", text: tr(b.value, lang) }),
        h("figcaption", {}, h("span", { text: tr(b.caption, lang) }), sourceInline(b.source)));
    case "tip":
      return guide(b.mood || "neutral", tr(b.text, lang), { lang, label: t("lesson.didYouKnow") });
    case "unesco":
      return h("aside", { class: "ac-unesco" }, h("p", { class: "ac-unesco-k" }, icon("spark"), t("lesson.unesco", b.principle)),
        h("p", { text: tr(b.text, lang) }),
        h("p", { class: "ac-fig-src" }, t("lesson.paraphrase"), " ", h("a", { href: sources["unesco-2021"]?.url, rel: "noopener noreferrer", text: t("lesson.unescoLink") })));
    case "quote":
      return h("figure", { class: "ac-quote" }, h("blockquote", { text: tr(b.text, lang) }), sourceInline(b.source));
    case "art":
      return h("figure", { class: "ac-art-block" }, art(b.key, { lang }), b.caption ? h("figcaption", { text: tr(b.caption, lang) }) : null);
    case "widget": {
      const host = h("div", { class: "ac-widget-body" });
      const box = h("section", { class: "ac-widget", "aria-label": t("lesson.yourTurn") }, h("p", { class: "ac-widget-k" }, icon("spark"), t("lesson.yourTurn")), host);
      mountWidget(host, b.key, b.props || {}, widgetCtx()).then((ok) => {
        if (!ok) fill(host, h("p", { class: "ac-muted", text: t("lesson.widgetError") }));
      });
      return box;
    }
    default:
      return null;
  }
}

function lessonTrail(c, current) {
  return h("nav", { class: "ac-trail", "aria-label": tr(c.title, lang) }, c.lessons.map((lesson, j) => {
    const key = P.lessonKey(c.id, lesson.id);
    const results = progress.check[key];
    const ok = results?.length ? !results.includes(0) : P.completed(progress, key);
    const title = `${j + 1}. ${tr(lesson.title, lang)}`;
    return h("a", { href: lessonUrl(c.id, lesson.id), data: { nav: "" }, title, "aria-label": ok ? `${title} · ${t(results?.length ? "quiz.right" : "account.done")}` : title,
      "aria-current": j === current ? "step" : null, class: ok ? "is-done" : "" }, ok ? icon("check") : j + 1);
  }));
}

function lessonPlan(l, start) {
  const nav = h("nav", { class: "ac-outline", "aria-label": copy("Plan de la leçon", "Lesson outline") });
  const targets = l.sections.map((sec, j) => [`part-${j + 1}`, tr(sec.title, lang), j + 1]);
  if (start) targets.unshift(["ac-explore", copy("À vous d’essayer", "Try it"), icon("spark")]);
  targets.push(["ac-tk", t("lesson.takeaways"), icon("check")], ["ac-gl", t("lesson.glossary"), icon("book")],
    ["ac-ck", t("lesson.check"), icon("check")], ["ac-try", t("lesson.try"), icon("spark")]);
  const label = copy("Dans cette leçon", "In this lesson");
  const toggle = button(label, () => {
    toggle.setAttribute("aria-expanded", String(toggle.getAttribute("aria-expanded") !== "true"));
  }, { class: "ac-outline-toggle", "aria-expanded": "false", "aria-controls": "ac-outline-list" });
  nav.addEventListener("click", (ev) => {
    if (ev.target.closest("a")) toggle.setAttribute("aria-expanded", "false");
  });
  nav.append(h("p", { class: "ac-kicker", text: label }), toggle, h("div", { id: "ac-outline-list" },
    h("p", { class: "ac-compact-goal", text: tr(l.goal, lang) }),
    targets.map(([id, title, mark]) => link(`${location.pathname}#${id}`, [h("span", {}, mark), title], "ac-anchor"))));
  return nav;
}

function glossaryCards(entries) {
  const cards = entries.map((entry) => h("details", { class: "ac-term" },
    h("summary", { text: tr(entry.term, lang) }), h("p", { text: tr(entry.def, lang) })));
  const allOpen = () => cards.every((card) => card.open);
  const toggle = button("", () => {
    const show = !allOpen();
    for (const card of cards) card.open = show;
    update();
  }, { class: "ac-btn ac-btn-quiet", "aria-controls": "ac-terms" });
  function update() {
    toggle.textContent = allOpen() ? copy("Masquer les définitions", "Hide definitions") : copy("Voir toutes les définitions", "Show all definitions");
    toggle.setAttribute("aria-expanded", String(allOpen()));
  }
  for (const card of cards) card.addEventListener("toggle", update);
  update();
  return h("section", { class: "ac-box", "aria-labelledby": "ac-gl" },
    h("h2", { id: "ac-gl", text: t("lesson.glossary") }),
    h("p", { class: "ac-muted", text: copy("Expliquez chaque terme avec vos mots, puis ouvrez la carte pour comparer.",
      "Explain each term in your own words, then open the card to compare.") }),
    h("div", { id: "ac-terms" }, cards), toggle);
}

// Highlight the current section without setting a new URL on every scroll.
let outlineFrame;
function updateOutline() {
  if (outlineFrame) return;
  outlineFrame = requestAnimationFrame(() => {
    outlineFrame = 0;
    const anchors = main.querySelectorAll(".ac-outline a");
    if (!anchors.length) return;
    let active = anchors[0];
    for (const a of anchors) {
      const section = document.getElementById(a.hash.slice(1));
      if (section.getBoundingClientRect().top <= 160) active = a;
    }
    for (const a of anchors) {
      if (a === active) a.setAttribute("aria-current", "location");
      else a.removeAttribute("aria-current");
    }
  });
}
window.addEventListener("scroll", updateOutline, { passive: true });

function offlineExercise() {
  const file = "chateaux-de-la-loire.zip";
  return h("section", { class: "ac-box", id: "ac-offline", "aria-labelledby": "ac-offline-title" },
    h("p", { class: "ac-kicker", text: copy("Exercice bonus · 5 min", "Bonus exercise · 5 min") }),
    h("h2", { id: "ac-offline-title", text: copy("Les photos voyagent-elles avec le site ?", "Do the photos travel with the site?") }),
    h("p", { text: copy("Ce guide des châteaux de la Loire contient cinq photos et un carnet de visite. Vérifiez ce que reçoit une personne qui ouvre votre projet sans Internet.",
      "This French guide to the Loire castles includes five photos and a trip planner. Check what someone sees when they open your project without internet access.") }),
    h("ol", {},
      h("li", { text: copy("Décompressez le ZIP et ouvrez index.html hors ligne.", "Extract the ZIP and open index.html offline.") }),
      h("li", { text: copy("Faites défiler les cinq photos et ajoutez Blois à votre carnet.", "Browse all five photos and add Blois to your trip planner.") }),
      h("li", { text: copy("Renommez images/blois.jpg et rechargez la page. Repérez la référence dans index.html puis rétablissez le nom du fichier.",
        "Rename images/blois.jpg and reload the page. Find its reference in index.html, then restore the file name.") })),
    h("a", { class: "ac-btn ac-btn-quiet", href: new URL("exemples/" + file, ROOT).href, download: file },
      icon("download"), copy("Télécharger · ZIP 1,3 Mo", "Download · ZIP 1.3 MB")));
}

async function lessonPage(cid, lid, visit) {
  const routePath = location.pathname;
  const entry = catalog.courses.find((c) => c.id === cid);
  if (!entry || !entry.published) return notFound();
  const [c, start] = await Promise.all([
    course(cid),
    import("./explore.js").then(m => m.explore(cid, lid, lang)).catch(() => null),
  ]);
  if (location.pathname !== routePath) return;
  const i = c.lessons.findIndex((l) => l.id === lid);
  if (i < 0) return notFound();
  const l = c.lessons[i];
  document.title = `${tr(l.title, lang)} · ${t("app.name")}`;
  if (visit) { P.markSeen(progress, cid, lid); save(); }
  const k = P.lessonKey(cid, lid);
  const prev = c.lessons[i - 1];
  const next = c.lessons[i + 1];
  const trail = lessonTrail(c, i);
  const article = h("article", { class: "ac-article", data: { path: routePath } }, l.sections.map((sec, j) => h("section", { class: "ac-sec" },
    h("h2", { id: `part-${j + 1}`, tabindex: "-1" }, h("span", { class: "ac-section-index", text: j + 1, "aria-hidden": "true" }), tr(sec.title, lang)), sec.blocks.map(block))));
  const workshop = article.querySelector(".ac-widget");
  if (workshop) workshop.id = "ac-activity";
  fill(main,
    crumbs([t("app.name"), BASE], [tr(c.title, lang), courseUrl(cid)], [tr(l.title, lang)]), program.back(cid),
    h("header", { class: `ac-lesson-head is-tint-${entry.tint || "blue"}` },
      h("div", { class: "ac-lesson-art" }, art(l.art, { lang, eager: true })),
      h("div", {},
        h("p", { class: "ac-kicker" }, t("lesson.of", i + 1, c.lessons.length), h("span", { "aria-hidden": "true", text: " · " }), t("course.minutes", l.minutes)),
        h("h1", { tabindex: "-1", text: tr(l.title, lang) }),
        h("p", { class: "ac-goal", text: tr(l.goal, lang) }), trail)),
    h("nav", { class: "ac-shortcuts", "aria-label": copy("Accès rapide", "Quick links") },
      workshop && link(`${location.pathname}#ac-activity`, [icon("spark"), copy("Exercice", "Activity")], "ac-shortcut"),
      link(`${location.pathname}#ac-tk`, [icon("book"), t("lesson.takeaways")], "ac-shortcut"),
      link(`${location.pathname}#ac-ck`, [icon("check"), "Quiz"], "ac-shortcut")),
    h("div", { class: "ac-reader" }, lessonPlan(l, start), h("div", { class: "ac-reading" }, start, article,
    h("section", { class: "ac-box ac-takeaways", "aria-labelledby": "ac-tk" }, h("h2", { id: "ac-tk", text: t("lesson.takeaways") }),
      h("ul", {}, l.takeaways.map((x) => h("li", {}, icon("check"), h("span", { text: tr(x, lang) }))))),
    glossaryCards(l.glossary),
    h("section", { class: "ac-box ac-check-box", "aria-labelledby": "ac-ck" }, h("h2", { id: "ac-ck", text: t("lesson.check") }), h("p", { class: "ac-muted", text: t("lesson.checkLead") }),
      lessonCheck(l.check, { lang, t, previous: progress.check[k], onDone: (results) => { P.recordCheck(progress, cid, lid, results); save(); trail.replaceChildren(...lessonTrail(c, i).children); } })),
    tryPrompt(l, cid, lid),
    cid === "travail" && lid === "atelier" && offlineExercise())),
    h("section", { class: "ac-sources", "aria-labelledby": "ac-src" }, h("h2", { id: "ac-src", text: t("lesson.sources") }),
      h("ol", {}, l.sources.map(sourceItem)), l.checked ? null : h("p", { class: "ac-muted ac-small", text: t("lesson.toCheck") })),
    h("nav", { class: "ac-pager", "aria-label": t("lesson.back") },
      prev ? link(lessonUrl(cid, prev.id), h("span", {}, h("small", { text: t("lesson.prev") }), h("strong", { text: tr(prev.title, lang) })), "ac-pager-prev") : link(courseUrl(cid), h("span", {}, h("small", { text: t("lesson.back") }), h("strong", { text: tr(c.title, lang) })), "ac-pager-prev"),
      next ? link(lessonUrl(cid, next.id), h("span", {}, h("small", { text: t("lesson.next") }), h("strong", { text: tr(next.title, lang) })), "ac-pager-next")
        : link(`${courseUrl(cid)}#quiz`, h("span", {}, h("small", { text: t("course.quiz") }), h("strong", { text: t("lesson.toQuiz") })), "ac-pager-next")));
  updateOutline();
}

const credentials = `${BASE}/${SEG.cert}`;

function certAction(entry, fresh = false) {
  const token = entry ? progress.certificates[entry.id] : progress.cert;
  const cls = `ac-btn ${entry ? "ac-btn-small ac-course-cert" : "ac-btn-primary ac-final-cert"}`;
  const label = entry ? tr(entry.title, lang) : t("cert.final");
  if (token && !fresh) {
    const text = t(entry ? "cert.courseSee" : "cert.finalSee");
    return h("a", { href: `${credentials}/${token}`, class: cls, data: { nav: "" }, "aria-label": `${text} · ${label}` }, icon("check"), text);
  }
  const text = t(entry ? "cert.courseGet" : "cert.finalGet");
  return button(text, () => claimCertificate(entry), { class: cls, "aria-label": `${text} · ${label}`, "aria-haspopup": "dialog" });
}

function certActions(entry, fresh = false) {
  if (document.documentElement.dataset.cert === "off") return h("p", { class: "ac-muted", text: t("cert.unavailable") });
  return h("div", { class: "ac-actions ac-earned-actions" }, certAction(entry, fresh),
    P.eligible(progress, catalog) ? certAction(null) : link(credentials, t("home.certCta")));
}

// /examen and /exam remain useful bookmarks for the same, single overview.
function certPage() {
  document.title = `${t("cert.title")} · ${t("app.name")}`;
  const count = catalog.courses.filter(c => progress.receipts[c.id]).length;
  const ready = P.eligible(progress, catalog);
  const canIssue = document.documentElement.dataset.cert !== "off" && catalog.certificate?.open;
  const rows = catalog.courses.map(c => {
    const passed = !!progress.receipts[c.id], saved = !!progress.certificates[c.id];
    const score = P.peek(progress.receipts[c.id]);
    const title = tr(c.title, lang);
    return h("li", { class: "ac-diploma" + (passed ? " is-pass" : "") },
      art(c.hero, { lang, sizes: "54px" }),
      h("div", {}, h("h3", {}, link(courseUrl(c.id), title)),
        score ? h("span", { class: "ac-grade" }, icon("check"), t("course.passed", score.s, score.n))
          : h("span", { class: "ac-muted", text: t("course.n", c.order) })),
      saved || (passed && canIssue) ? certAction(c) :
        c.quiz ? h("a", { href: courseUrl(c.id) + "#quiz", data: { nav: "" }, class: "ac-take-quiz",
          "aria-label": `${t("cert.action")} · ${title}` }, t("cert.action"), icon("arrow")) : null);
  });
  fill(main, crumbs([t("app.name"), BASE], [t("cert.title")]),
    new URLSearchParams(location.search).get("link") === "incomplete" ?
      h("p", { class: "ac-banner", role: "status" }, copy(
        "Ce lien est incomplet. Scannez le QR code du certificat ou demandez à son titulaire de vous envoyer le lien de vérification complet.",
        "This link is incomplete. Scan the QR code on the certificate or ask its holder for the full verification link."
      )) : null,
    h("section", { class: "ac-credentials" },
      h("div", {}, h("h1", { tabindex: "-1", text: t("cert.title") }),
        h("p", { text: ready ? t("cert.allReady") : t("cert.lead") }),
        h("div", { class: "ac-cert-meter" }, h("strong", { text: t("cert.count", count) }), progressBar(count, 8, t("cert.count", count))),
        progress.cert || (ready && canIssue) ? certAction(null) : null,
        !canIssue ? h("p", { class: "ac-muted", text: t("cert.unavailable") }) : null),
      art(ready ? "oiseau-diplome" : "oiseau-sage", { lang, eager: true, sizes: "178px" })),
    h("h2", { id: "ac-results-title", text: t("cert.overview") }),
    h("ol", { class: "ac-diplomas", "aria-labelledby": "ac-results-title" }, rows),
    h("p", { class: "ac-small ac-muted" }, icon("lock"), " ", t("cert.local")));
}

function claimCertificate(entry) {
  const owner = sync.scope;
  const submission = submissionId();
  const dialog = h("dialog", { class: "ac-account-dialog ac-claim", "aria-labelledby": "ac-claim-title" });
  const selected = entry ? [entry] : catalog.courses;
  const msg = h("p", { class: "ac-form-msg", role: "alert" });
  const name = h("input", { id: "ac-name", class: "aw-input", type: "text", autocomplete: "name", minlength: "2", maxlength: "60", required: true, "aria-describedby": "ac-name-hint" });
  const withPledges = h("input", { id: "ac-pl", type: "checkbox" });
  const form = h("form", { class: "ac-form", novalidate: true },
    h("label", { for: "ac-name", text: t("cert.name") }), name, h("p", { id: "ac-name-hint", class: "ac-muted", text: t("cert.nameHint") }),
    !entry && progress.pledges.length === 3 ? h("p", { class: "ac-check-line" }, withPledges, h("label", { for: "ac-pl", text: t("cert.pledges") })) : null,
    h("button", { type: "submit", class: "ac-btn ac-btn-primary", text: t("cert.get") }), msg);
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    if (form.getAttribute("aria-busy") === "true") return;
    msg.textContent = "";
    name.removeAttribute("aria-invalid");
    const invalidName = () => {
      name.setAttribute("aria-invalid", "true");
      msg.textContent = t("cert.invalidName");
      name.focus();
    };
    const value = name.value.trim().normalize("NFC").replace(/\s+/g, " ");
    if (Array.from(value).length < 2 || !/\p{L}/u.test(value)) return invalidName();
    form.setAttribute("aria-busy", "true");
    const submit = form.querySelector("button");
    submit.disabled = name.readOnly = withPledges.disabled = true;
    const { status, body } = await request("/api/academy/certificate", "POST", {
      submission_id: submission, name: value, lang, course: entry?.id, receipts: selected.map(c => progress.receipts[c.id]),
      pledges: !entry && withPledges.checked ? progress.pledges : [],
    });
    submit.disabled = name.readOnly = withPledges.disabled = false;
    form.removeAttribute("aria-busy");
    if (!form.isConnected || owner !== sync.scope || !dialog.open) return;
    if (status !== 200 || typeof body?.token !== "string" || !P.TOKEN.test(body.token)) {
      const code = body?.detail?.code || "";
      if (code.startsWith("name")) return invalidName();
      msg.textContent = t(!status ? "cert.offline" : status === 503 ? "cert.unavailable" : status === 429 ? "err.rate" : "err.generic");
      if (["bad_receipt", "courses_missing"].includes(code)) {
        msg.textContent = t("cert.error");
        const missing = body?.detail?.missing || [];
        for (const c of selected.filter(c => !missing.length || missing.includes(c.id))) {
          const retry = link(courseUrl(c.id) + "#quiz", tr(c.title, lang));
          retry.addEventListener("click", () => dialog.close());
          msg.append(" ", retry);
        }
      }
      submit.focus();
      return;
    }
    if (entry) progress.certificates[entry.id] = body.token;
    else progress.cert = body.token;
    sync.cache();
    dialog.close();
    go(`${credentials}/${body.token}`);
  });
  dialog.addEventListener("close", () => dialog.remove());
  dialog.append(button([icon("cross"), h("span", { class: "ac-sr", text: t("account.close") })],
    () => dialog.close(), { class: "ac-icon-btn" }),
    art("obj-parchemin", { lang, sizes: "82px" }),
    h("h2", { id: "ac-claim-title", text: t(entry ? "cert.course" : "cert.final") }),
    h("p", { class: "ac-muted", text: entry ? tr(entry.title, lang) : t("cert.count", 8) }), form);
  document.body.append(dialog);
  dialog.showModal();
  name.focus();
}

async function verifyPage(token, partner = false) {
  const href = location.href;
  const { awardText, certificateText, certificatePNG, certificateView, verificationLink } = await import("./cert.js");
  if (location.href !== href) return;
  const ui = partner ? awardText(lang, t) : t;
  document.title = `${ui("cert.heading")} · ${t("app.name")}`;
  const banner = h("p", { class: "ac-banner", role: "status", text: ui("cert.checking") });
  fill(main, banner);
  const path = partner ? "program/verify" : "certificate";
  const { status, body: data } = await request(`/api/academy/${path}/${encodeURIComponent(token)}`);
  if (!banner.isConnected) return;
  if (status !== 200 || typeof data?.valid !== "boolean" || data.reason === "unavailable") {
    fill(banner, icon("clock"), h("strong", { text: copy("Vérification indisponible.", "Verification unavailable.") }),
      button(t("account.retry"), () => verifyPage(token, partner)));
    return;
  }
  if (!data?.valid || (partner && !data.program_id)) {
    banner.className = "ac-banner is-bad";
    fill(banner, icon("cross"), h("strong", { text: ui("cert.invalid") }), " ", ui(`cert.reason.${["signature", "revoked", "format", "unavailable"].includes(data.reason) ? data.reason : "other"}`));
    main.prepend(h("h1", { class: "ac-sr", tabindex: "-1", text: ui("cert.invalid") }));
    return;
  }
  banner.className = "ac-banner is-good";
  fill(banner, icon("check"), h("strong", { text: ui("cert.valid") }), h("span", { class: "ac-muted", text: ` · ${data.id}` }));
  const say = h("p", { class: "ac-muted ac-small", "aria-live": "polite" });
  const action = (key, short) => [h("span", { class: "ac-award-long", text: ui(key) }),
    h("span", { class: "ac-award-short", "aria-hidden": "true", text: short })];
  const language = data.lang || lang;
  const words = partner ? awardText : certificateText;
  const options = { lang: language, t: words(language, translator(language), data), staticBase: STATIC };
  data.url = verificationLink(data.url, href);
  const view = certificateView(data, options);
  document.title = `${options.t("cert.heading")} · ${t("app.name")}`;
  const entry = catalog.courses.find(c => c.id === data.course);
  const local = entry ? progress.certificates[entry.id] : progress.cert;
  const canRename = local === token && (entry ? !!progress.receipts[entry.id] : P.eligible(progress, catalog));
  fill(main, !partner ? h("div", { class: "ac-cert-return" }, link(credentials, [icon("back"), t("cert.title")]),
    canRename ? button(t("cert.change"), () => claimCertificate(entry), { class: "ac-alt" }) : null) : null, h("h1", { class: "ac-sr", tabindex: "-1", text: `${ui("cert.heading")} · ${data.name}` }), banner,
    h("p", { class: "ac-actions ac-cert-actions ac-award-actions" },
      button([icon("print"), action("cert.print", "PDF")], () => window.print(), { class: "ac-btn", "aria-label": ui("cert.print") }),
      button([icon("download"), action("cert.png", "PNG")], async (event) => {
        const btn = event.currentTarget;
        btn.disabled = true;
        say.textContent = "";
        const blob = await certificatePNG(data, options).catch(() => null);
        btn.disabled = false;
        if (!blob) { say.textContent = copy("Export indisponible. Rechargez la page et réessayez.", "Could not export. Reload and try again."); return; }
        const url = URL.createObjectURL(blob);
        const a = h("a", { href: url, download: `bird-academy-${partner ? "attestation-" : ""}${data.id}.png` });
        document.body.append(a);
        a.click();
        a.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 2000);
      }, { class: "ac-btn ac-btn-quiet", "aria-label": ui("cert.png") }),
      button([icon("link"), action("cert.copy", copy("Lien", "Link"))], async () => {
        try { await navigator.clipboard.writeText(data.url); say.textContent = ui("cert.copied"); }
        catch { say.textContent = copy("Copiez le lien depuis la barre d’adresse.", "Copy the link from the address bar."); }
      }, { class: "ac-btn ac-btn-quiet", "aria-label": ui("cert.copy") })), say, view);
}

async function glossaryPage() {
  document.title = `${t("glossary.title")} · ${t("app.name")}`;
  const href = location.href;
  const index = await json("glossary-" + lang + ".json");
  if (location.href !== href) return;
  const norm = s => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().trim();
  const entries = [];
  for (const c of catalog.courses) {
    for (const l of c.lessons || []) {
      const title = tr(l.title, lang);
      for (const [term, def] of index[c.id]?.[l.id] || []) {
        const row = h("div", {}, h("dt", { text: term }), h("dd", {}, h("span", { text: def }), " ",
          h("span", { class: "ac-muted" }, t("glossary.in") + " ", link(lessonUrl(c.id, l.id), title))));
        entries.push({ term, row, text: norm([term, def, title].join(" ")) });
      }
    }
  }
  entries.sort((a, b) => a.term.localeCompare(b.term, lang));
  const search = h("input", { type: "search", class: "aw-input", id: "ac-lookup",
    placeholder: copy("Par exemple, biais ou modèle", "For example, bias or model") });
  const count = h("p", { class: "ac-muted ac-small", role: "status" });
  const filter = () => {
    const words = norm(search.value).split(/\s+/);
    let n = 0;
    for (const item of entries) {
      item.row.hidden = !words.every(w => item.text.includes(w));
      if (!item.row.hidden) n++;
    }
    count.textContent = !n ? copy("Aucun résultat. Essayez un autre mot.", "No results. Try another word.") :
      n === 1 ? copy("1 définition", "1 definition") : n + copy(" définitions", " definitions");
  };
  search.addEventListener("input", filter);
  filter();
  fill(main, crumbs([t("app.name"), BASE], [t("glossary.title")]),
    h("h1", { tabindex: "-1", text: t("glossary.title") }), h("p", { class: "ac-lead", text: t("glossary.lead") }),
    h("label", { class: "aw-field ac-gloss-all" }, copy("Chercher un terme ou une définition", "Find a term or definition"), search),
    count, h("dl", { class: "ac-gloss ac-gloss-all" }, entries.map(e => e.row)));
}

function notFound() {
  document.title = `${t("err.notFound")} · ${t("app.name")}`;
  fill(main, h("h1", { tabindex: "-1", text: t("err.notFound") }), guide("surprised", t("err.notFound"), { lang }), h("p", {}, link(BASE, t("nav.home"), "ac-btn")));
}

// ------------------------------------------------------------------ router

async function companyPage() {
  const href = location.href;
  document.title = copy("Créez un parcours personnalisé", "Create a custom learning path") + " · Bird Academy";
  if (!document.getElementById("ac-creator-css")) {
    document.head.append(h("link", { id: "ac-creator-css", rel: "stylesheet", href: new URL("creator.css", ROOT).href }));
  }
  const { creator } = await import("./creator.js");
  if (location.href === href) await creator({ main, lang, catalog });
}

function loadError(retry) {
  const again = button(t("account.retry"), () => { again.disabled = true; retry(); },
    { class: "ac-btn ac-btn-primary ac-load-retry" });
  fill(main, h("div", { class: "ac-load", role: "alert" }, guide("surprised", t("err.load"), { lang }), again));
  again.focus();
}

async function route(focus = false, visit = true) {
  const href = location.href;
  const parts = location.pathname.replace(/\/+$/, "").split("/").filter(Boolean).slice(lang === "en" ? 2 : 1).map(decodeURIComponent);
  try {
    if (!parts.length) await home();
    else if (parts[0] === COMPANY && parts.length === 1) await companyPage();
    else if (parts[0] === SEG.exam && parts.length === 1) certPage();
    else if (parts[0] === SEG.cert && parts.length === 1) await certPage();
    else if (parts[0] === SEG.cert && parts.length === 2) await verifyPage(parts[1]);
    else if (parts[0] === "attestation" && parts.length === 2) await verifyPage(parts[1], true);
    else if (parts[0] === SEG.glossary && parts.length === 1) await glossaryPage();
    else if (parts.length === 1) await coursePage(parts[0]);
    else if (parts.length === 2) await lessonPage(parts[0], parts[1], visit);
    else notFound();
  } catch (err) {
    console.error("academy", err);
    if (location.href !== href) return;
    loadError(() => route(true, visit));
  }
  header();
  account.update();
  if (!visit) return;
  if (!parts.length) program.onHash();
  positionPage(focus);
}

function positionPage(focus) {
  const target = location.hash ? document.getElementById(location.hash.slice(1)) : null;
  if (target && main.contains(target)) {
    target.setAttribute("tabindex", "-1");
    target.focus({ preventScroll: true });
    target.scrollIntoView();
  } else if (focus) {
    window.scrollTo(0, 0);
    main.querySelector("h1")?.focus({ preventScroll: true });
  }
}

function go(href) {
  history.pushState(null, "", href);
  route(true);
}

document.addEventListener("click", (ev) => {
  const a = ev.target.closest?.("a[data-nav]");
  if (!a || ev.defaultPrevented || ev.button !== 0 || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey) return;
  const url = new URL(a.href, location.href);
  if (url.origin !== location.origin || !url.pathname.startsWith(BASE)) return;
  ev.preventDefault();
  if (url.pathname === location.pathname && url.hash) {
    history.pushState(null, "", url.pathname + url.hash);
    positionPage(false);
    return;
  }
  history.pushState(null, "", url.pathname + url.hash);
  route(true);
});
window.addEventListener("popstate", () => {
  // Back/Forward inside one lesson must preserve unfinished experiments and quiz answers.
  if (main.querySelector(".ac-article")?.dataset.path === location.pathname) {
    positionPage(false);
    return;
  }
  route(true);
});
window.addEventListener("storage", (ev) => {
  if (ev.key === P.KEY && !sync.session) {
    sync.progress = P.read(kv);
    sync.notify(true);
  }
  if (ev.key === "bird.prefs") applyTheme();
});

async function refreshAccount() {
  if (!catalog || document.hidden) return;
  const owner = sync.scope;
  await sync.refresh();
  if (owner === sync.scope) program.refresh();
}
window.addEventListener("online", refreshAccount);
window.addEventListener("pageshow", (e) => { if (e.persisted) refreshAccount(); });
document.addEventListener("visibilitychange", refreshAccount);

async function boot() {
  applyTheme();
  header();
  try {
    [catalog, sources] = await Promise.all([json("catalog.json"), json("sources.json"), loadArt(), sync.refresh().then(program.refresh)]);
  } catch {
    loadError(() => location.reload());
    return;
  }
  footer();
  await route(false);
  account.afterReturn();
  document.documentElement.classList.add("ac-ready");
}

boot();
