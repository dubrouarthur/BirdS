// Browser measurements from PageCheck.card(). Keep visual review separate and errors as text.
import { fmtNum, h, icon, t } from "./core.js";
import { sheet } from "./lazy.js";
import { STRINGS } from "./i18n.js";
import { browserVerdict } from "./work-data.js";

const labels = {
  viewed: ["{n} images vues", "{n} images viewed"],
  one: ["1 image vue", "1 image viewed"],
  shots: ["{n} captures", "{n} screenshots"],
  capture: ["1 capture", "1 screenshot"],
  open: ["Agrandir la capture « {shot} »", "Enlarge screenshot “{shot}”"],
  in: ["Zoom avant", "Zoom in"],
  out: ["Zoom arrière", "Zoom out"],
  close: ["Fermer", "Close"],
  details: ["Détails de la vérification", "Check details"],
  measures: ["Mesures Playwright", "Playwright measurements"],
  visual: ["Analyse visuelle de Bird", "Bird’s visual review"],
  unavailable: ["Analyse visuelle indisponible", "Visual review unavailable"],
  skipped: ["Captures non analysées", "Screenshots not reviewed"],
  noissue: ["Aucun défaut visuel signalé", "No visual issues reported"],
  overflow: ["Débordement", "Overflow"],
  overlap: ["Chevauchement", "Overlap"],
  contrast: ["Contraste insuffisant", "Low contrast"],
  clipped: ["Contenu coupé", "Clipped content"],
  spacing: ["Espacement", "Spacing"],
  readability: ["Lisibilité", "Readability"],
  hierarchy: ["Hiérarchie visuelle", "Visual hierarchy"],
  missing: ["Élément manquant", "Missing element"],
  browser: ["Tests navigateur réussis", "Browser tests passed"],
  "title.verified": ["Page vérifiée", "Page verified"],
  "title.issues": ["Page vérifiée : points à revoir", "Page verified: points to review"],
  "title.unverified": ["Page non vérifiée", "Page not verified"],
  renders: ["S'affiche à {widths} px", "Shows at {widths} px"],
  "renders.no": ["N'affiche rien à au moins une largeur", "Shows nothing at one width at least"],
  "errors.none": ["0 erreur JavaScript", "0 JavaScript errors"],
  "errors.none.clicks": ["0 erreur JavaScript, au chargement et après {n} clic(s)", "0 JavaScript errors, on load and after {n} click(s)"],
  error: ["1 erreur JavaScript", "1 JavaScript error"],
  errors: ["{n} erreur(s) JavaScript", "{n} JavaScript error(s)"],
  fits: ["Tient sur un écran de 360 px", "Fits a 360 px screen"],
  "fits.no": ["Dépasse de {px} px sur un écran de {w} px", "{px} px too wide on a {w} px screen"],
  partial: ["Vérification incomplète", "Incomplete check"],
  draft: ["Code incomplet", "Incomplete code"],
  draftNote: ["Le contrôle porte uniquement sur les fichiers disponibles.", "Only the available files were checked."],
  noResult: ["L’affichage de la page reste à confirmer.", "Page rendering still needs to be confirmed."],
  jsPartial: ["Erreur JavaScript · vérification incomplète", "JavaScript error · incomplete check"],
  renderOnly: ["Affichage testé uniquement", "Display tested only"],
  noFlows: ["Aucun parcours utilisateur vérifié", "No user flows verified"],
  flows: ["Parcours réussis {passed}/{total}", "User flows passed {passed}/{total}"],
  currentFlows: ["Ce passage · parcours réussis {passed}/{total}", "This run · user flows passed {passed}/{total}"],
  completedFlows: ["Parcours terminés · {passed}/{total} réussis", "Completed flows · {passed}/{total} passed"],
  retest: ["Parcours précédents à retester", "Previous flows need retesting"],
  changed: ["Les tests ont changé depuis le dernier échec.", "The tests have changed since the previous failure."],
  replayed: ["Ce passage reprend les tests d’origine.", "This run uses the original tests."],
  flowName: ["« {name} »", "“{name}”"],
  pendingFlows: ["{pending} parcours sans résultat", "{pending} flows without results"],
  pendingOne: ["1 parcours sans résultat", "1 flow without a result"],
  flowTimeout: ["Délai dépassé pendant le test des parcours.", "The user flow check timed out."],
  flowUnknown: ["Des actions ont pu démarrer sans résultat confirmé.", "Some actions may have started without a confirmed result."],
  omitted: ["{n} parcours en échec n’ont pas été retestés.", "{n} previously failed flows were not retested."],
  omittedOne: ["Un parcours en échec n’a pas été retesté.", "One previously failed flow was not retested."],
  changedFlows: ["{n} parcours modifiés depuis leur échec restent à vérifier dans leur version d’origine.", "{n} changed flows still need their original checks after a previous failure."],
  changedOne: ["Un parcours a changé depuis son échec. Sa version d’origine reste à vérifier.", "One flow changed after failing. Its original check is still needed."],
  flowIssues: ["Parcours à revoir", "User flows need review"],
  measure: ["Mesure manquante à {widths} px", "Missing measurement at {widths} px"],
  timeout: ["Le délai de vérification a été atteint", "The browser check timed out"],
  csp: ["{n} ressource(s) en ligne non chargée(s) : l'aperçu n'a pas de réseau", "{n} online resource(s) not loaded: the preview has no network"],
  fixed: ["Corrigée automatiquement : {n} problème(s) réglé(s) en {r} passage(s)", "Fixed automatically: {n} problem(s) solved in {r} round(s)"],
  tried: ["{r} correction(s) automatique(s) tentée(s)", "{r} automatic fix round(s) tried"],
  looked: ["Relue en image par Bird : {shots}", "Looked over in screenshots by Bird: {shots}"],
  seen: ["Retouchée après relecture en image : {r} passage(s)", "Touched up after looking at the screenshots: {r} round(s)"],
  "shot.dark": ["{w} px en mode sombre", "{w} px in dark mode"],
  after: ["Après action · 1 280 px", "After action · 1,280 px"],
  at: ["{file}, ligne {line}", "{file}, line {line}"],
  ok: ["Réussi :", "Passed:"],
  and: ["et", "and"],
  ko: ["À revoir :", "To review:"],
  source: ["Mesuré dans un vrai navigateur (Chromium) sur l'ordinateur distant de Bird, sans réseau · {s} s", "Measured in a real browser (Chromium) on Bird's remote computer, without network · {s} s"],
  "why.runner_off": ["L’ordinateur distant de Bird n’est pas configuré.", "Bird’s remote computer is not configured."],
  "why.runner_down": ["L’ordinateur distant de Bird n'a pas répondu.", "Bird’s remote computer did not respond."],
  "why.no_browser": ["Le navigateur est indisponible sur cet ordinateur.", "This computer has no browser yet."],
  "why.busy": ["L’ordinateur distant de Bird est occupé.", "Bird’s remote computer is busy."],
  "why.quota": ["Le temps de calcul disponible pour cette heure est épuisé.", "The hourly computing budget is exhausted."],
  "why.time": ["Temps insuffisant pour tester la page.", "Too little time to test the page."],
  "why.failed": ["La vérification s’est interrompue.", "The check was interrupted."],
  "why.not_page": ["Ce code n'a pas de page à afficher.", "This code has no page to show."],
  "why.hint": ["Regardez l'aperçu : sa console signale les erreurs.", "Look at the preview: its console reports errors."],
};
for (const [k, [fr, en]] of Object.entries(labels)) {
  STRINGS.fr["pc." + k] ??= fr;
  STRINGS.en["pc." + k] ??= en;
}

const REASONS = new Set(["runner_off", "runner_down", "no_browser", "busy", "quota", "time", "failed", "not_page"]);
const fmt = (s, vars) => String(s).replace(/\{(\w+)\}/g, (_, k) => (k in vars ? String(vars[k]) : ""));
const num = (v) => (Number.isFinite(Number(v)) ? Math.max(0, Math.round(Number(v))) : 0);
export const shotLabel = key => key === "1280-after" ? t("pc.after") :
  key.endsWith("-dark") ? fmt(t("pc.shot.dark"), { w: key.split("-")[0] }) : key + " px";
const defects = new Set(["overflow", "overlap", "contrast", "clipped", "spacing", "readability", "hierarchy", "missing"]);

// Labels are optional on older receipts. Never extract names from tool prompts,
// selectors, typed inputs or the agent's diagnostic text.
function omittedLabels(names, count) {
  if (!Array.isArray(names)) return "";
  const safe = names.slice(0, Math.min(6, count)).filter(name =>
    typeof name === "string" && name.length <= 60 && name.trim() &&
    !/[<>\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/u.test(name)).map(name => name.trim());
  return [...new Set(safe)].map(name => fmt(t("pc.flowName"), { name })).join(" · ");
}

export function pageCheckView(w) {
  const status = ["verified", "issues", "unverified"].includes(w?.status) ? w.status : "unverified";
  const view = { status, title: t(`pc.title.${status}`), rows: [], items: [], notes: [], source: "" };
  if (status === "unverified") {
    const why = REASONS.has(w?.reason) ? w.reason : "runner_down";
    view.notes.push(t(`pc.why.${why}`));
    if (why !== "not_page") view.notes.push(t("pc.why.hint"));
    return view;
  }
  const widths = [360, 1280];
  const missing = widths.filter(n => !Array.isArray(w.widths) || !w.widths.includes(n) || (n === 360 && typeof w.fits_360 !== "boolean"));
  const partial = w.timed_out || missing.length;
  const verdict = browserVerdict(w);
  const errors = Math.max(num(w.errors), num(w.click_errors), Array.isArray(w.items) ? w.items.length : 0);
  if (verdict === "browser") {
    view.status = verdict;
    view.title = t("pc.browser");
  }
  if (verdict === "issues" || partial || w.rendered !== true || w.errors !== 0 || errors || !w.fits_360 || w.overflow_1280 > 1 || w.layout?.length) {
    view.status = "issues";
    view.title = t(!partial ? "pc.title.issues" : errors ? "pc.jsPartial" : "pc.partial");
    if (partial && verdict === "incomplete") view.notes.push(t("pc.noResult"));
  }
  const join = a => a.join(` ${t("pc.and")} `);
  const row = (ok, text) => view.rows.push({ ok, text });
  if (w.timed_out) row(false, t("pc.timeout"));
  if (missing.length) row(false, fmt(t("pc.measure"), { widths: join(missing) }));
  if (!partial) row(w.rendered === true, w.rendered === true ? fmt(t("pc.renders"), { widths: join(widths) }) : t("pc.renders.no"));
  const n = Number.isInteger(w.clicked) && w.clicked > 0 ? w.clicked : 0;
  if (errors) row(false, errors === 1 ? t("pc.error") : fmt(t("pc.errors"), { n: errors }));
  else if (!partial && w.errors === 0) row(true, n ? fmt(t("pc.errors.none.clicks"), { n }) : t("pc.errors.none"));
  if (!missing.includes(360)) row(w.fits_360, w.fits_360 ? t("pc.fits") : fmt(t("pc.fits.no"), { px: num(w.overflow_360), w: 360 }));
  if (!missing.includes(1280) && w.overflow_1280 > 1) row(false, fmt(t("pc.fits.no"), { px: num(w.overflow_1280), w: 1280 }));
  for (const i of Array.isArray(w.layout) ? w.layout.slice(0,8) : []) {
    if (!widths.includes(i?.width)) continue;
    if (i.kind === "contrast") {
      const { tag, ratio, x, y } = i;
      if (typeof tag === "string" && /^(h[1-6]|p|li|a|button|label|td|th|figcaption)$/.test(tag) &&
          Number.isFinite(ratio) && ratio >= 1 && ratio <= 4.49 &&
          [x, y].every(n => Number.isInteger(n) && Math.abs(n) <= 100000))
        row(false, t("pc.contrast") + " · " + i.width + " px · " + tag + " · " + fmtNum(ratio, 2) + ":1 (x " + x + ", y " + y + ")");
      continue;
    }
    if (!["overlap","clipped"].includes(i.kind) || !num(i.px)) continue;
    row(false, t("pc."+i.kind)+" · "+i.width+" px · "+[i.tag,i.other].filter(s=>/^[a-z1-6]{1,10}$/.test(s||"")).join(" / ")+" ("+num(i.px)+" px)");
  }
  if (verdict === "display") {
    view.status = "issues";
    view.title = t("pc.renderOnly");
    view.notes.push(t("pc.noFlows"));
  } else if (w.scenarios) {
    const { total, passed, pending, rewritten = 0, reason, omitted = 0, replayed, omitted_names } = w.scenarios;
    const valid = [total, passed, pending, rewritten, omitted].every(n => Number.isSafeInteger(n) && n >= 0) &&
      total > 0 && passed + pending <= total && rewritten <= total;
    const prior = valid && (rewritten > 0 || omitted > 0);
    if (!valid || passed !== total || prior || verdict === "incomplete") {
      view.status = "issues";
      if (!partial && !errors) {
        if (verdict === "incomplete") {
          const retest = prior && passed === total && !reason && !w.source_incomplete;
          view.title = t(retest ? "pc.retest" : "pc.partial");
        } else if (valid && passed + pending < total) view.title = t("pc.flowIssues");
      }
    }
    if (valid) {
      const completed = total - pending;
      const flowLabel = pending ? "pc.completedFlows" : prior ? "pc.currentFlows" : "pc.flows";
      if (completed) row(passed === completed, fmt(t(flowLabel), { passed, total: completed }));
      if (pending) view.notes.push(pending === 1 ? t("pc.pendingOne") : fmt(t("pc.pendingFlows"), { pending }));
      if (replayed === true && !prior) view.notes.push(t("pc.replayed"));
      // These counters can describe the same failures. Never add them together.
      if (rewritten) view.notes.push(omitted ? t("pc.changed") :
        rewritten === 1 ? t("pc.changedOne") : fmt(t("pc.changedFlows"), { n: rewritten }));
    }
    if (reason === "timeout") view.notes.push(t("pc.flowTimeout"));
    if (reason === "timeout" || reason === "no_results") view.notes.push(t("pc.flowUnknown"));
    if (valid && omitted > 0) {
      view.notes.push(omitted === 1 ? t("pc.omittedOne") : fmt(t("pc.omitted"), { n: omitted }));
      const labels = omittedLabels(omitted_names, omitted);
      if (labels) view.notes.push(labels);
    }
  } else if (w.render_only === true) {
    view.notes.push(t("pc.noFlows"));
  }
  if (w.source_incomplete === true) {
    view.status = "issues";
    if (verdict === "incomplete") view.title = t("pc.draft");
    view.notes.push(t("pc.draftNote"));
  }
  for (const e of (Array.isArray(w.items) ? w.items : []).slice(0, 3)) {
    const text = String(e?.text || "").slice(0, 160);
    if (!text) continue;
    const where = e.file ? (e.line ? fmt(t("pc.at"), { file: String(e.file).slice(0, 80), line: num(e.line) }) : String(e.file).slice(0, 80)) : "";
    view.items.push({ where, text });
  }
  if (num(w.csp)) view.notes.push(fmt(t("pc.csp"), { n: num(w.csp) }));
  if (num(w.rounds) && num(w.fixed)) view.notes.push(fmt(t("pc.fixed"), { n: num(w.fixed), r: num(w.rounds) }));
  else if (num(w.rounds) && num(w.seen_rounds))
    view.notes.push(fmt(t("pc.seen"), { r: Math.min(num(w.seen_rounds), num(w.rounds)) }));
  else if (num(w.rounds)) view.notes.push(fmt(t("pc.tried"), { r: num(w.rounds) }));
  const unavailable = ["unavailable", "skipped"].includes(w.review_state);
  const keys = !unavailable && Array.isArray(w.looked) ? w.looked.slice(0, 8) : [];
  view.looked = [...new Set(keys.filter(k => typeof k === "string" && /^((360|1280)(-dark)?|1280-after)$/.test(k)))];
  if (view.looked.length) {
    view.seen = fmt(t("pc.looked"), { shots: view.looked.map(shotLabel).join(", ") });
    const issues = Array.isArray(w.review) ? w.review.slice(0, 8) : [];
    view.defects = [...new Set(issues.filter(k => defects.has(k)))].map(k => t("pc." + k));
    if (view.defects.length) view.visual = view.defects.join(" · ");
    else if (w.review_state === "complete" && Array.isArray(w.review) && !issues.length) view.visual = t("pc.noissue");
    if (!w.previews?.length) view.notes.push(view.seen);
  } else if (unavailable || w.previews?.length) {
    view.visual = t(w.review_state === "unavailable" ? "pc.unavailable" : "pc.skipped");
  }
  const s = Number(w.seconds);
  if (missing.length < 2) view.source = fmt(t("pc.source"), { s: Number.isFinite(s) && s > 0 ? fmtNum(s, 1) : "—" });
  return view;
}

/** The card (modules.js MODULES.pagecheck). */
export function renderPageCheck(w) {
  const v = pageCheckView(w);
  const head = h(
    "h3",
    { class: "widget-title mod-title" },
    icon(v.status === "verified" ? "check" : v.status === "issues" ? "alert" : "info"),
    h("span", { text: v.title }),
  );
  const rows = v.rows.length
    ? h(
        "ul",
        { class: "pc-rows" },
        v.rows.map((r) =>
          h(
            "li",
            { class: `pc-row ${r.ok ? "is-ok" : "is-ko"}` },
            icon(r.ok ? "check" : "alert"),
            h("span", { class: "sr-only", text: `${r.ok ? t("pc.ok") : t("pc.ko")} ` }),
            h("span", { text: r.text }),
          ),
        ),
      )
    : null;
  const items = v.items.length
    ? h(
        "ol",
        { class: "pc-errors" },
        v.items.map((e) =>
          h("li", {}, e.where && h("span", { class: "pc-where num", text: e.where }), h("code", { class: "pc-msg", text: e.text })),
        ),
      )
    : null;
  const visual = v.visual && h("p", { class: "pc-note", text: v.visual });
  const notes = v.notes.map(n => h("p", { class: "pc-note", text: n }));
  const source = v.source && h("p", { class: "widget-source", text: v.source });
  const fallback = () => h(
    "section",
    { class: `widget mod mod-pagecheck pc-${v.status}`, "aria-label": v.title },
    head,
    rows,
    items,
    ...notes,
    visual,
    source,
  );
  if (!v.looked || !Array.isArray(w.previews) || !w.previews.length) return fallback();
  const slot = h("div", { class: "pc-slot", "aria-busy": "true" });
  Promise.all([import("./pagecheck-preview.js"), sheet("pagecheck.css")]).then(([m]) => {
    const shots = m.captures(w.previews);
    slot.replaceChildren(shots.length ? m.activity(v, shots, [rows, items, ...notes, source], visual) : fallback());
  }).catch(() => slot.replaceChildren(fallback())).finally(() => slot.removeAttribute("aria-busy"));
  return slot;
}

/** The card as plain text (copy, export). */
export function pageCheckText(w) {
  const v = pageCheckView(w);
  return [
    v.title,
    ...v.rows.map((r) => `${r.ok ? "✓" : "✗"} ${r.text}`),
    ...v.items.map((e) => `- ${e.where ? `${e.where} : ` : ""}${e.text}`),
    ...v.notes,
    w?.previews?.length && v.seen,
    v.visual,
    v.source,
  ]
    .filter(Boolean)
    .join("\n");
}
