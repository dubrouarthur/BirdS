// Browser measurements from PageCheck.card(). Keep visual review separate and errors as text.
import { fmtNum, h, icon, t } from "./core.js";
import { sheet } from "./lazy.js";
import { STRINGS } from "./i18n.js";

const FR = {
  "pc.viewed": "{n} images vues",
  "pc.one": "1 image vue",
  "pc.shots": "{n} captures",
  "pc.capture": "1 capture",
  "pc.open": "Agrandir la capture « {shot} »",
  "pc.in": "Zoom avant",
  "pc.out": "Zoom arrière",
  "pc.close": "Fermer",
  "pc.details": "Détails de la vérification",
  "pc.measures": "Mesures Playwright",
  "pc.visual": "Analyse visuelle de Bird",
  "pc.unavailable": "Analyse visuelle indisponible",
  "pc.skipped": "Captures non analysées",
  "pc.noissue": "Aucun défaut visuel signalé",
  "pc.overflow": "Débordement",
  "pc.overlap": "Chevauchement",
  "pc.contrast": "Contraste insuffisant",
  "pc.clipped": "Contenu coupé",
  "pc.spacing": "Espacement",
  "pc.readability": "Lisibilité",
  "pc.hierarchy": "Hiérarchie visuelle",
  "pc.missing": "Élément manquant",
  "pc.title.verified": "Page vérifiée",
  "pc.title.issues": "Page vérifiée : points à revoir",
  "pc.title.unverified": "Page non vérifiée",
  "pc.renders": "S'affiche à {widths} px",
  "pc.renders.no": "N'affiche rien à au moins une largeur",
  "pc.errors.none": "0 erreur JavaScript",
  "pc.errors.none.clicks": "0 erreur JavaScript, au chargement et après {n} clic(s)",
  "pc.errors": "{n} erreur(s) JavaScript",
  "pc.fits": "Tient sur un écran de 360 px",
  "pc.fits.no": "Dépasse de {px} px sur un écran de {w} px",
  "pc.partial": "Vérification incomplète",
  "pc.missing": "Mesure manquante à {widths} px",
  "pc.timeout": "Le délai de vérification a été atteint",
  "pc.csp": "{n} ressource(s) en ligne non chargée(s) : l'aperçu n'a pas de réseau",
  "pc.fixed": "Corrigée automatiquement : {n} problème(s) réglé(s) en {r} passage(s)",
  "pc.tried": "{r} correction(s) automatique(s) tentée(s)",
  "pc.looked": "Relue en image par Bird : {shots}",
  "pc.seen": "Retouchée après relecture en image : {r} passage(s)",
  "pc.shot.dark": "{w} px en mode sombre",
  "pc.after": "Après action · 1 280 px",
  "pc.at": "{file}, ligne {line}",
  "pc.ok": "Réussi :",
  "pc.and": "et",
  "pc.ko": "À revoir :",
  "pc.source": "Mesuré dans un vrai navigateur (Chromium) sur l'ordinateur distant de Bird, sans réseau · {s} s",
  "pc.why.runner_off": "L'ordinateur distant de Bird n'est pas configuré sur ce service : la page n'a pas été lancée dans un navigateur.",
  "pc.why.runner_down": "L'ordinateur distant de Bird n'a pas répondu : la page n'a pas été lancée dans un navigateur.",
  "pc.why.no_browser": "L'ordinateur distant de Bird n'a pas encore de navigateur : la page n'a pas été lancée.",
  "pc.why.busy": "L'ordinateur distant de Bird était occupé : la page n'a pas été lancée.",
  "pc.why.quota": "Le temps de calcul de cette conversation est épuisé pour l'heure : la page n'a pas été lancée.",
  "pc.why.time": "Plus assez de temps dans ce tour pour lancer la page dans un navigateur.",
  "pc.why.failed": "La vérification n'a pas abouti : la page n'a pas été lancée jusqu'au bout.",
  "pc.why.not_page": "Ce code n'a pas de page à afficher.",
  "pc.why.hint": "Regardez l'aperçu : sa console signale les erreurs.",
};
const EN = {
  "pc.viewed": "{n} images viewed",
  "pc.one": "1 image viewed",
  "pc.shots": "{n} screenshots",
  "pc.capture": "1 screenshot",
  "pc.open": "Enlarge screenshot “{shot}”",
  "pc.in": "Zoom in",
  "pc.out": "Zoom out",
  "pc.close": "Close",
  "pc.details": "Check details",
  "pc.measures": "Playwright measurements",
  "pc.visual": "Bird’s visual review",
  "pc.unavailable": "Visual review unavailable",
  "pc.skipped": "Screenshots not reviewed",
  "pc.noissue": "No visual issues reported",
  "pc.overflow": "Overflow",
  "pc.overlap": "Overlap",
  "pc.contrast": "Low contrast",
  "pc.clipped": "Clipped content",
  "pc.spacing": "Spacing",
  "pc.readability": "Readability",
  "pc.hierarchy": "Visual hierarchy",
  "pc.missing": "Missing element",
  "pc.title.verified": "Page verified",
  "pc.title.issues": "Page verified: points to review",
  "pc.title.unverified": "Page not verified",
  "pc.renders": "Shows at {widths} px",
  "pc.renders.no": "Shows nothing at one width at least",
  "pc.errors.none": "0 JavaScript errors",
  "pc.errors.none.clicks": "0 JavaScript errors, on load and after {n} click(s)",
  "pc.errors": "{n} JavaScript error(s)",
  "pc.fits": "Fits a 360 px screen",
  "pc.fits.no": "{px} px too wide on a {w} px screen",
  "pc.partial": "Incomplete check",
  "pc.missing": "Missing measurement at {widths} px",
  "pc.timeout": "The browser check timed out",
  "pc.csp": "{n} online resource(s) not loaded: the preview has no network",
  "pc.fixed": "Fixed automatically: {n} problem(s) solved in {r} round(s)",
  "pc.tried": "{r} automatic fix round(s) tried",
  "pc.looked": "Looked over in screenshots by Bird: {shots}",
  "pc.seen": "Touched up after looking at the screenshots: {r} round(s)",
  "pc.shot.dark": "{w} px in dark mode",
  "pc.after": "After action · 1,280 px",
  "pc.at": "{file}, line {line}",
  "pc.ok": "Passed:",
  "pc.and": "and",
  "pc.ko": "To review:",
  "pc.source": "Measured in a real browser (Chromium) on Bird's remote computer, without network · {s} s",
  "pc.why.runner_off": "Bird's remote computer is not set up on this service: the page was not run in a browser.",
  "pc.why.runner_down": "Bird's remote computer did not answer: the page was not run in a browser.",
  "pc.why.no_browser": "Bird's remote computer has no browser yet: the page was not run.",
  "pc.why.busy": "Bird's remote computer was busy: the page was not run.",
  "pc.why.quota": "This conversation's computing time is used up for the hour: the page was not run.",
  "pc.why.time": "Not enough time left in this turn to run the page in a browser.",
  "pc.why.failed": "The check did not finish: the page was not run to the end.",
  "pc.why.not_page": "This code has no page to show.",
  "pc.why.hint": "Look at the preview: its console reports errors.",
};
for (const [k, v] of Object.entries(FR)) STRINGS.fr[k] ??= v;
for (const [k, v] of Object.entries(EN)) STRINGS.en[k] ??= v;

const REASONS = new Set(["runner_off", "runner_down", "no_browser", "busy", "quota", "time", "failed", "not_page"]);
const fmt = (s, vars) => String(s).replace(/\{(\w+)\}/g, (_, k) => (k in vars ? String(vars[k]) : ""));
const num = (v) => (Number.isFinite(Number(v)) ? Math.max(0, Math.round(Number(v))) : 0);
export const shotLabel = key => key === "1280-after" ? t("pc.after") :
  key.endsWith("-dark") ? fmt(t("pc.shot.dark"), { w: key.split("-")[0] }) : key + " px";
const defects = new Set(["overflow", "overlap", "contrast", "clipped", "spacing", "readability", "hierarchy", "missing"]);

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
  const errors = Math.max(num(w.errors), num(w.click_errors));
  if (partial || w.rendered !== true || w.errors !== 0 || errors || !w.fits_360 || w.overflow_1280 > 1) {
    view.status = "issues";
    view.title = t(partial ? "pc.partial" : "pc.title.issues");
  }
  const join = a => a.join(` ${t("pc.and")} `);
  const row = (ok, text) => view.rows.push({ ok, text });
  if (w.timed_out) row(false, t("pc.timeout"));
  if (missing.length) row(false, fmt(t("pc.missing"), { widths: join(missing) }));
  if (!partial) row(w.rendered === true, w.rendered === true ? fmt(t("pc.renders"), { widths: join(widths) }) : t("pc.renders.no"));
  // Older receipts only counted targets. Only the runner's completed clicks are evidence.
  const n = Number.isInteger(w.clicked) && w.clicked > 0 ? w.clicked : 0;
  if (errors) row(false, fmt(t("pc.errors"), { n: errors }));
  else if (!partial && w.errors === 0) row(true, n ? fmt(t("pc.errors.none.clicks"), { n }) : t("pc.errors.none"));
  if (!missing.includes(360)) row(w.fits_360, w.fits_360 ? t("pc.fits") : fmt(t("pc.fits.no"), { px: num(w.overflow_360), w: 360 }));
  if (!missing.includes(1280) && w.overflow_1280 > 1) row(false, fmt(t("pc.fits.no"), { px: num(w.overflow_1280), w: 1280 }));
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
  view.source = fmt(t("pc.source"), { s: Number.isFinite(s) && s > 0 ? fmtNum(s, 1) : "—" });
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
