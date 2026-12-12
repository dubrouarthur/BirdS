// Bird Academy (docs/ACADEMY.md): router and pages. The server returns the same shell for every Academy address
// (/academie/… in French, /en/academy/… in English); this module draws the page the address names, from the course
// data files (static/academy/courses/<id>.json). Internal links move with history.pushState; Back works.

import { art, credit, loadArt } from "./art.js";
import { certificatePNG, certificateView } from "./cert.js";
import { button, fill, h, icon, tr } from "./dom.js";
import { guide } from "./guide.js";
import { translator } from "./i18n.js";
import * as P from "./progress.js";
import { lessonCheck, remoteQuiz } from "./quiz.js";
import { mountWidget } from "../widgets/index.js";

const ROOT = new URL("../", import.meta.url);
const STATIC = new URL("../../", import.meta.url).href;
const lang = document.documentElement.lang === "en" ? "en" : "fr";
const t = translator(lang);
const BASE = lang === "en" ? "/en/academy" : "/academie";
const SEG = lang === "en" ? { exam: "exam", cert: "certificate", glossary: "glossary" } : { exam: "examen", cert: "certificat", glossary: "glossaire" };
const OTHER = lang === "en" ? { base: "/academie", exam: "examen", cert: "certificat", glossary: "glossaire" } : { base: "/en/academy", exam: "exam", cert: "certificate", glossary: "glossary" };
const kv = {
  get: (k) => window.localStorage.getItem(k),
  set: (k, v) => (v === null ? window.localStorage.removeItem(k) : window.localStorage.setItem(k, v)),
};
let progress = P.read(kv);
const save = () => P.save(kv, progress);
const cache = new Map();
let catalog = null;
let sources = {};
const main = document.getElementById("ac");

async function json(rel) {
  if (!cache.has(rel)) cache.set(rel, fetch(new URL(rel, ROOT)).then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status))))));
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
      h("a", { href: `${BASE}/${SEG.exam}`, data: { nav: "" }, text: t("nav.exam") })),
    h("div", { class: "ac-bar-end" }, langLink, themeBtn, h("a", { class: "ac-btn ac-btn-small", href: "/", text: t("nav.chat") }))));
  const skip = document.getElementById("ac-skip");
  skip.textContent = t("nav.skip");
}

function footer() {
  const foot = document.getElementById("ac-foot");
  fill(foot, h("div", { class: "ac-foot-in" },
    h("div", { class: "ac-foot-brand" }, h("p", { class: "ac-foot-line", text: t("app.brand") }),
      h("p", { class: "ac-muted" }, art("obj-france", { cls: "ac-foot-flag" }), t("app.made"), " · Bird Academy")),
    h("div", { class: "ac-foot-notes" },
      h("p", { text: credit(lang) || t("foot.credit") }),
      h("p", {}, t("foot.unesco"), " ", h("a", { href: "https://unesdoc.unesco.org/ark:/48223/pf0000380455_fre", rel: "noopener noreferrer", text: t("lesson.unescoLink") })),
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

function courseCard(c) {
  const ids = (c.lessons || []).map((l) => l.id);
  const st = P.courseStatus(progress, c.id, ids);
  const img = art(c.hero, { lang, sizes: "(max-width: 700px) 92vw, 360px" });
  const body = h("div", { class: "ac-card-body" },
    h("p", { class: "ac-card-n", text: t("course.n", c.order) }),
    h("h3", { class: "ac-card-title" }, c.published ? link(courseUrl(c.id), tr(c.title, lang), "ac-card-link") : h("span", { text: tr(c.title, lang) })),
    h("p", { class: "ac-card-lead", text: tr(c.lead, lang) }),
    c.published
      ? h("div", { class: "ac-card-meta" }, h("span", {}, icon("book"), t("course.lessons", ids.length)), h("span", {}, icon("clock"), t("course.minutes", c.minutes)),
        st.passed ? h("span", { class: "ac-pill is-pass" }, icon("check"), t("course.badge")) : null)
      : h("p", { class: "ac-card-meta" }, h("span", { class: "ac-pill", text: t("course.soon") }), h("span", { text: t("course.lessons", c.lessonsPlanned) })),
    c.published ? progressBar(st.seen, st.total, t("home.progress", st.seen, st.total)) : null);
  return h("li", { class: `ac-card is-tint-${c.tint || "blue"} ${c.published ? "" : "is-soon"}`.trim() }, h("div", { class: "ac-card-art" }, img), body);
}

async function home() {
  document.title = `${t("app.name")} · ${t("app.tagline")}`;
  const next = P.resumeLesson(progress, catalog);
  const started = seenCount() > 0;
  const first = catalog.courses.find((c) => c.published);
  const cta = next ? lessonUrl(next.course, next.lesson) : first ? courseUrl(first.id) : `${BASE}#parcours`;
  fill(main,
    h("section", { class: "ac-hero" },
      h("div", { class: "ac-hero-text" },
        h("p", { class: "ac-kicker", text: t("home.kicker") }),
        h("h1", { tabindex: "-1", text: t("home.title") }),
        h("p", { class: "ac-lead", text: catalog.exam.open ? t("home.lead")
          : t("home.available", catalog.courses.filter((c) => c.published).length, totalLessons()) }),
        h("div", { class: "ac-actions" }, link(cta, started ? t("home.resume") : t("home.start"), "ac-btn ac-btn-primary"), link(`${BASE}#parcours`, t("home.see"), "ac-btn ac-btn-quiet")),
        started ? h("p", { class: "ac-muted", text: t("home.progress", seenCount(), totalLessons()) }) : null),
      h("div", { class: "ac-hero-art" }, art("chemin-drapeaux", { lang, eager: true, decorative: false, sizes: "(max-width: 700px) 92vw, 520px" }))),
    h("section", { class: "ac-brandline" },
      h("p", { class: "ac-brandline-k", text: `« ${t("app.brand")} »` }),
      h("p", { text: t("app.brandLead") })),
    h("section", { class: "ac-section", id: "parcours", "aria-labelledby": "ac-courses-h" },
      h("h2", { id: "ac-courses-h", text: t("home.courses") }),
      h("p", { class: "ac-section-lead", text: t("home.coursesLead") }),
      h("ol", { class: "ac-grid" }, catalog.courses.map(courseCard))),
    h("section", { class: "ac-split ac-exam-card" },
      h("div", { class: "ac-split-art" }, art("oiseau-sage", { lang }), art("obj-parchemin", { lang, cls: "ac-seal-mini" })),
      h("div", {}, h("h2", { text: t("home.examTitle") }), h("p", { text: t(catalog.exam.open ? "home.examText" : "exam.closed") }), link(`${BASE}/${SEG.exam}`, t("home.examCta"), "ac-btn"))),
    h("section", { class: "ac-story" },
      h("div", { class: "ac-story-photo" }, art("bandeau-geants", { lang, decorative: false, sizes: "(max-width: 700px) 92vw, 1024px" })),
      h("div", { class: "ac-story-text" }, h("h2", { text: t("home.storyTitle") }), h("p", { text: t("home.storyText") }),
        catalog.courses.find((c) => c.id === "consomme" && c.published) ? link(courseUrl("consomme"), t("home.storyCta"), "ac-btn ac-btn-quiet") : null)),
    h("section", { class: "ac-inspired" }, art("obj-globe", { lang, cls: "ac-inspired-art" }), h("p", { text: t("home.inspired") })),
    progressPanel());
}

function progressPanel() {
  const status = h("p", { class: "ac-muted", role: "status", tabindex: "-1" });
  return h("section", { class: "ac-progress-panel", "aria-labelledby": "ac-prog-h" },
    h("h2", { id: "ac-prog-h", text: t("progress.title") }), h("p", { class: "ac-muted", text: t("progress.local") }),
    h("p", { class: "ac-actions" },
      button(t("progress.export"), () => {
        const url = URL.createObjectURL(new Blob([P.exportJSON(progress)], { type: "application/json" }));
        const a = h("a", { href: url, download: "bird-academy.json" });
        document.body.append(a);
        a.click();
        a.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      }, { class: "ac-btn ac-btn-quiet" }),
      button(t("progress.clear"), () => {
        if (!window.confirm(t("progress.confirm"))) return;
        P.clear(kv);
        progress = P.read(kv);
        home();
        const message = main.querySelector(".ac-progress-panel [role=status]");
        message.textContent = t("progress.cleared");
        message.focus();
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
    return h("li", { class: `ac-lesson-row ${progress.seen[k] ? "is-seen" : ""}` },
      h("div", { class: "ac-lesson-thumb" }, art(l.art, { lang })),
      h("div", { class: "ac-lesson-row-text" }, h("p", { class: "ac-card-n", text: t("lesson.of", i + 1, ids.length) }),
        h("h3", {}, link(lessonUrl(id, l.id), tr(l.title, lang), "ac-card-link")),
        h("p", { class: "ac-muted", text: tr(l.goal, lang) })),
      h("p", { class: "ac-lesson-row-end" }, h("span", { class: "ac-muted" }, icon("clock"), t("course.minutes", l.minutes)),
        !done ? null : results.includes(0)
          ? link(`${lessonUrl(id, l.id)}#ac-ck`, t("quiz.review"), "ac-pill is-review")
          : h("span", { class: "ac-pill is-pass" }, icon("check"), t("quiz.right"))));
  }));
  fill(main, crumbs([t("app.name"), BASE], [tr(entry.title, lang)]), hero,
    h("section", { class: "ac-section" }, list), quizSection(entry));
}

function quizSection(entry) {
  const st = progress.receipts[entry.id] ? P.peek(progress.receipts[entry.id]) : null;
  return h("section", { class: "ac-quiz-card", id: "quiz", "aria-labelledby": "ac-quiz-h" },
    h("div", { class: "ac-quiz-art" }, art("obj-badge", { lang })),
    h("div", { class: "ac-quiz-body" },
      h("h2", { id: "ac-quiz-h", text: t("course.quiz") }),
      st ? h("p", { class: "ac-pill is-pass" }, icon("check"), t("course.passed", st.s, st.n)) : null,
      entry.quiz ? h("p", { text: t("course.quizText") }) : h("p", { class: "ac-muted", text: t("course.quizSoon") }),
      entry.quiz ? remoteQuiz({ url: `/api/academy/quiz/${entry.id}`, lang, t, kind: "course", onResult: (res) => {
        if (res.passed && res.receipt) {
          P.setReceipt(progress, entry.id, res.receipt);
          save();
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

async function lessonPage(cid, lid) {
  const entry = catalog.courses.find((c) => c.id === cid);
  if (!entry || !entry.published) return notFound();
  const c = await course(cid);
  const i = c.lessons.findIndex((l) => l.id === lid);
  if (i < 0) return notFound();
  const l = c.lessons[i];
  document.title = `${tr(l.title, lang)} · ${t("app.name")}`;
  P.markSeen(progress, cid, lid);
  save();
  const k = P.lessonKey(cid, lid);
  const prev = c.lessons[i - 1];
  const next = c.lessons[i + 1];
  fill(main,
    crumbs([t("app.name"), BASE], [tr(c.title, lang), courseUrl(cid)], [tr(l.title, lang)]),
    h("header", { class: "ac-lesson-head" },
      h("div", { class: "ac-lesson-art" }, art(l.art, { lang, eager: true })),
      h("div", {},
        h("p", { class: "ac-kicker" }, t("lesson.of", i + 1, c.lessons.length), h("span", { "aria-hidden": "true", text: " · " }), t("course.minutes", l.minutes)),
        h("h1", { tabindex: "-1", text: tr(l.title, lang) }),
        h("p", { class: "ac-goal" }, h("strong", { text: `${t("lesson.goal")}${lang === "fr" ? " : " : ": "}` }), tr(l.goal, lang)),
        progressBar(i + 1, c.lessons.length, t("lesson.of", i + 1, c.lessons.length)))),
    h("article", { class: "ac-article" }, l.sections.map((sec) => h("section", { class: "ac-sec" }, h("h2", { text: tr(sec.title, lang) }), sec.blocks.map(block)))),
    h("section", { class: "ac-box ac-takeaways", "aria-labelledby": "ac-tk" }, h("h2", { id: "ac-tk", text: t("lesson.takeaways") }),
      h("ul", {}, l.takeaways.map((x) => h("li", {}, icon("check"), h("span", { text: tr(x, lang) }))))),
    h("section", { class: "ac-box", "aria-labelledby": "ac-gl" }, h("h2", { id: "ac-gl", text: t("lesson.glossary") }),
      h("dl", { class: "ac-gloss" }, l.glossary.map((g) => h("div", {}, h("dt", { text: tr(g.term, lang) }), h("dd", { text: tr(g.def, lang) }))))),
    h("section", { class: "ac-box ac-check-box", "aria-labelledby": "ac-ck" }, h("h2", { id: "ac-ck", text: t("lesson.check") }), h("p", { class: "ac-muted", text: t("lesson.checkLead") }),
      lessonCheck(l.check, { lang, t, previous: progress.check[k], onDone: (results) => { P.recordCheck(progress, cid, lid, results); save(); } })),
    h("section", { class: "ac-box ac-try", "aria-labelledby": "ac-try" }, h("h2", { id: "ac-try", text: t("lesson.try") }), h("p", { class: "ac-muted", text: t("lesson.tryLead") }),
      h("blockquote", { class: "ac-try-text", text: tr(l.tryIt, lang) }),
      h("p", {}, h("a", { class: "ac-btn ac-btn-primary", href: `/?academie=${cid}.${lid}` }, icon("spark"), t("lesson.tryCta")))),
    h("section", { class: "ac-sources", "aria-labelledby": "ac-src" }, h("h2", { id: "ac-src", text: t("lesson.sources") }),
      h("ol", {}, l.sources.map(sourceItem)), l.checked ? null : h("p", { class: "ac-muted ac-small", text: t("lesson.toCheck") })),
    h("nav", { class: "ac-pager", "aria-label": t("lesson.back") },
      prev ? link(lessonUrl(cid, prev.id), h("span", {}, h("small", { text: t("lesson.prev") }), h("strong", { text: tr(prev.title, lang) })), "ac-pager-prev") : link(courseUrl(cid), h("span", {}, h("small", { text: t("lesson.back") }), h("strong", { text: tr(c.title, lang) })), "ac-pager-prev"),
      next ? link(lessonUrl(cid, next.id), h("span", {}, h("small", { text: t("lesson.next") }), h("strong", { text: tr(next.title, lang) })), "ac-pager-next")
        : link(`${courseUrl(cid)}#quiz`, h("span", {}, h("small", { text: t("course.quiz") }), h("strong", { text: t("lesson.toQuiz") })), "ac-pager-next")));
}

async function examPage() {
  document.title = `${t("exam.title")} · ${t("app.name")}`;
  const open = catalog.exam.open;
  const status = h("ul", { class: "ac-status" }, catalog.courses.map((c) => {
    const ok = !!progress.receipts[c.id];
    return h("li", { class: ok ? "is-pass" : "" }, icon(ok ? "check" : "clock"), h("span", { text: tr(c.title, lang) }),
      h("span", { class: "ac-muted", text: ok ? ` · ${t("course.badge")}` : c.published ? "" : ` · ${t("course.soon")}` }));
  }));
  fill(main, crumbs([t("app.name"), BASE], [t("exam.title")]),
    h("section", { class: "ac-split ac-exam-head" },
      h("div", { class: "ac-split-art" }, art("oiseau-sage", { lang, eager: true }), art("obj-mortier", { lang, cls: "ac-seal-mini" })),
      h("div", {}, h("h1", { tabindex: "-1", text: t("exam.title") }), h("p", { class: "ac-lead", text: t("exam.lead") }), h("p", { class: "ac-muted", text: t("exam.rules") }))),
    h("section", { class: "ac-box" }, h("h2", { text: t("exam.status") }), status),
    open ? h("section", { class: "ac-box" }, remoteQuiz({ url: "/api/academy/exam", lang, t, kind: "exam", onResult: (res) => {
      if (res.passed && res.receipt) {
        progress.exam = res.receipt;
        save();
        main.querySelector(".ac-remote")?.append(h("p", {}, link(`${BASE}/${SEG.cert}`, t("exam.toCert"), "ac-btn ac-btn-primary")));
      }
    } })) : guide("thinking", t("exam.closed"), { lang }),
    progress.exam ? h("p", {}, link(`${BASE}/${SEG.cert}`, t("exam.toCert"), "ac-btn ac-btn-primary")) : null);
}

async function certPage() {
  document.title = `${t("cert.title")} · ${t("app.name")}`;
  const head = h("section", { class: "ac-split" },
    h("div", { class: "ac-split-art" }, art("oiseau-diplome", { lang, eager: true }), art("obj-parchemin", { lang, cls: "ac-seal-mini" })),
    h("div", {}, h("h1", { tabindex: "-1", text: t("cert.title") }), h("p", { class: "ac-lead", text: t("cert.lead") })));
  const parts = [crumbs([t("app.name"), BASE], [t("cert.title")]), head];
  if (progress.cert) parts.push(h("p", {}, link(`${BASE}/${SEG.cert}/${progress.cert}`, t("cert.yours"), "ac-btn ac-btn-primary")));
  if (!P.eligible(progress, catalog)) {
    const missing = catalog.courses.filter((c) => !progress.receipts[c.id]).map((c) => h("li", { text: t("cert.missingCourse", tr(c.title, lang)) }));
    if (!progress.exam) missing.push(h("li", {}, link(`${BASE}/${SEG.exam}`, t("cert.missingExam"))));
    parts.push(h("section", { class: "ac-box" }, h("h2", { text: t("cert.missing") }), h("ul", { class: "ac-list" }, missing)));
    fill(main, ...parts);
    return;
  }
  if (document.documentElement.dataset.cert === "off") {
    parts.push(guide("thinking", t("cert.unavailable"), { lang }));
    fill(main, ...parts);
    return;
  }
  const msg = h("p", { class: "ac-form-msg", role: "alert" });
  const name = h("input", { id: "ac-name", class: "aw-input", type: "text", autocomplete: "name", minlength: "2", maxlength: "60", required: true, "aria-describedby": "ac-name-hint" });
  const withPledges = h("input", { id: "ac-pl", type: "checkbox" });
  const form = h("form", { class: "ac-form", novalidate: true },
    h("label", { for: "ac-name", text: t("cert.name") }), name, h("p", { id: "ac-name-hint", class: "ac-muted", text: t("cert.nameHint") }),
    progress.pledges.length === 3 ? h("p", { class: "ac-check-line" }, withPledges, h("label", { for: "ac-pl", text: t("cert.pledges") })) : null,
    h("button", { type: "submit", class: "ac-btn ac-btn-primary", text: t("cert.get") }), msg);
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    msg.textContent = "";
    let r;
    try {
      r = await fetch("/api/academy/certificate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({
        name: name.value, lang, receipts: Object.values(progress.receipts), exam: progress.exam, pledges: withPledges.checked ? progress.pledges : [] }) });
    } catch {
      msg.textContent = t("cert.offline");
      return;
    }
    if (r.status === 503) { msg.textContent = t("cert.unavailable"); return; }
    if (!r.ok) { msg.textContent = t("cert.error"); return; }
    const body = await r.json();
    progress.cert = body.token;
    save();
    go(body.url);
  });
  parts.push(h("section", { class: "ac-box" }, form));
  fill(main, ...parts);
}

async function verifyPage(token) {
  document.title = `${t("cert.heading")} · ${t("app.name")}`;
  const banner = h("p", { class: "ac-banner", role: "status", text: t("cert.checking") });
  fill(main, banner);
  let data;
  try {
    const r = await fetch(`/api/academy/certificate/${encodeURIComponent(token)}`);
    data = await r.json();
  } catch {
    data = { valid: false, reason: "unavailable" };
  }
  if (!data.valid) {
    banner.className = "ac-banner is-bad";
    fill(banner, icon("cross"), h("strong", { text: t("cert.invalid") }), " ", t(`cert.reason.${["signature", "revoked", "format", "unavailable"].includes(data.reason) ? data.reason : "other"}`));
    main.prepend(h("h1", { class: "ac-sr", tabindex: "-1", text: t("cert.invalid") }));
    return;
  }
  banner.className = "ac-banner is-good";
  fill(banner, icon("check"), h("strong", { text: t("cert.valid") }), h("span", { class: "ac-muted", text: ` · ${data.id}` }));
  const say = h("p", { class: "ac-sr", "aria-live": "polite" });
  const view = certificateView(data, { lang: data.lang || lang, t: translator(data.lang || lang), staticBase: STATIC });
  fill(main, h("h1", { class: "ac-sr", tabindex: "-1", text: `${t("cert.heading")} · ${data.name}` }), banner,
    h("p", { class: "ac-actions ac-cert-actions" },
      button([icon("print"), t("cert.print")], () => window.print(), { class: "ac-btn" }),
      button([icon("download"), t("cert.png")], async () => {
        const blob = await certificatePNG(data, { lang: data.lang || lang, t: translator(data.lang || lang), staticBase: STATIC });
        if (!blob) return;
        const url = URL.createObjectURL(blob);
        const a = h("a", { href: url, download: `bird-academy-${data.id}.png` });
        document.body.append(a);
        a.click();
        a.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 2000);
      }, { class: "ac-btn ac-btn-quiet" }),
      button([icon("link"), t("cert.copy")], async () => {
        try { await navigator.clipboard.writeText(data.url || location.href); say.textContent = t("cert.copied"); } catch { /* refused */ }
      }, { class: "ac-btn ac-btn-quiet" })), say, view);
}

async function glossaryPage() {
  document.title = `${t("glossary.title")} · ${t("app.name")}`;
  const entries = [];
  for (const c of catalog.courses.filter((x) => x.published)) {
    const data = await course(c.id);
    for (const l of data.lessons) for (const g of l.glossary) entries.push({ g, c: c.id, l });
  }
  entries.sort((a, b) => tr(a.g.term, lang).localeCompare(tr(b.g.term, lang), lang));
  fill(main, crumbs([t("app.name"), BASE], [t("glossary.title")]),
    h("h1", { tabindex: "-1", text: t("glossary.title") }), h("p", { class: "ac-lead", text: t("glossary.lead") }),
    h("dl", { class: "ac-gloss ac-gloss-all" }, entries.map(({ g, c, l }) => h("div", {}, h("dt", { text: tr(g.term, lang) }),
      h("dd", {}, h("span", { text: tr(g.def, lang) }), " ", h("span", { class: "ac-muted" }, `${t("glossary.in")} `, link(lessonUrl(c, l.id), tr(l.title, lang))))))));
}

function notFound() {
  document.title = `${t("err.notFound")} · ${t("app.name")}`;
  fill(main, h("h1", { tabindex: "-1", text: t("err.notFound") }), guide("surprised", t("err.notFound"), { lang }), h("p", {}, link(BASE, t("nav.home"), "ac-btn")));
}

// ------------------------------------------------------------------ router

async function route(focus = false) {
  const parts = location.pathname.replace(/\/+$/, "").split("/").filter(Boolean).slice(lang === "en" ? 2 : 1).map(decodeURIComponent);
  try {
    if (!parts.length) await home();
    else if (parts[0] === SEG.exam && parts.length === 1) await examPage();
    else if (parts[0] === SEG.cert && parts.length === 1) await certPage();
    else if (parts[0] === SEG.cert && parts.length === 2) await verifyPage(parts[1]);
    else if (parts[0] === SEG.glossary && parts.length === 1) await glossaryPage();
    else if (parts.length === 1) await coursePage(parts[0]);
    else if (parts.length === 2) await lessonPage(parts[0], parts[1]);
    else notFound();
  } catch (err) {
    console.error("academy", err);
    fill(main, guide("surprised", t("err.load"), { lang }));
  }
  header();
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
    document.getElementById(url.hash.slice(1))?.scrollIntoView();
    return;
  }
  history.pushState(null, "", url.pathname + url.hash);
  route(true);
});
window.addEventListener("popstate", () => route(true));
window.addEventListener("storage", (ev) => {
  if (ev.key === P.KEY) progress = P.read(kv);
  if (ev.key === "bird.prefs") applyTheme();
});

async function boot() {
  applyTheme();
  header();
  try {
    [catalog, sources] = await Promise.all([json("catalog.json"), json("sources.json"), loadArt()]);
  } catch {
    fill(main, h("p", { text: t("err.load") }));
    return;
  }
  footer();
  await route(false);
  document.documentElement.classList.add("ac-ready");
}

boot();
