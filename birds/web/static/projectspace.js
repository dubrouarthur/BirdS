// « Espace de projets plein » (birds/web/project_space.py, docs/CODE_PROJECTS.md « Espace plein »): Bird checked the
// person's project space before coding and found it full. The card shows that space as the store counted it (projects,
// storage: two small meters with their numbers) and, for a signed-in account online, the button that opens « Gérer
// mes dépôts Bird » (repo-picker.js manageRepos, through the modules' hooks set by app.js). Every number comes from
// the server's card (type « projectspace »), never from the model's text. Built with h() only (text nodes); the bars'
// lengths are CSSOM custom properties (no style attribute: CSP); each bar is drawn for the eye and said in words for
// a screen reader. Styles: projectspace.css (loaded with the other cards' sheets, lazy.js).
import { button, fmtBytes, fmtInt, h, icon, t } from "./core.js";
import { STRINGS } from "./i18n.js";

const labels = {
  title: ["Espace de projets plein", "Project space full"],
  projects: ["Projets", "Projects"],
  storage: ["Stockage", "Storage"],
  "projects.sr": ["Projets : {n} sur {max}", "Projects: {n} of {max}"],
  "storage.sr": ["Stockage : {n} utilisés sur {max}", "Storage: {n} of {max} used"],
  limit: ["limite atteinte", "limit reached"],
  room: ["plus de place pour un nouveau projet", "no room for a new project"],
  manage: ["Gérer mes dépôts Bird", "Manage Bird repositories"],
  elsewhere: ["Libérez de la place dans « Gérer mes dépôts Bird », depuis votre compte Bird en ligne.",
    "Free up space in “Manage Bird repositories”, from your online Bird account."],
  "freed.one": ["1 projet supprimé : vous pouvez relancer la demande.", "1 project deleted: you can send the request again."],
  freed: ["{n} projets supprimés : vous pouvez relancer la demande.", "{n} projects deleted: you can send the request again."],
  source: ["Chiffres de votre espace de projets Bird, lus au moment de la demande.",
    "Figures from your Bird project space, read when you asked."],
};
for (const [k, [fr, en]] of Object.entries(labels)) {
  STRINGS.fr["ps." + k] ??= fr;
  STRINGS.en["ps." + k] ??= en;
}

const fmt = (s, vars) => String(s).replace(/\{(\w+)\}/g, (_, k) => (k in vars ? String(vars[k]) : ""));
const count = (v) => (Number.isSafeInteger(v) && v >= 0 ? v : null);
// a bar's length: the share used, a sliver at least when something is used, a full bar at a zero ceiling
const share = (used, max) => (max > 0 ? Math.min(100, Math.max(used > 0 ? 2 : 0, Math.round((used / max) * 1000) / 10)) : 100);

/** The card's content as data (pure, tested on its own), or null when the numbers are not whole and positive:
 * {title, rows: [{kind, label, value, sr, pct, full}], manage, elsewhere, source}. ``manage``: the button is offered
 * (a signed-in account online: the hooks say so). */
export function projectSpaceView(w, hooks = {}) {
  const n = count(w?.projects), top = count(w?.max_projects), used = count(w?.bytes), max = count(w?.max_bytes);
  if (n == null || top == null || used == null || max == null) return null;
  const which = w.full === "projects" || w.full === "bytes" ? w.full : n >= top ? "projects" : "bytes";
  const pFull = which === "projects" || n >= top;
  const bFull = which === "bytes" || used >= max;
  const rows = [
    { kind: "projects", label: t("ps.projects"), value: `${fmtInt(n)} / ${fmtInt(top)}`, pct: share(n, top), full: pFull,
      sr: `${fmt(t("ps.projects.sr"), { n: fmtInt(n), max: fmtInt(top) })}${pFull ? `, ${t("ps.limit")}` : ""}.` },
    { kind: "bytes", label: t("ps.storage"), value: `${fmtBytes(used)} / ${fmtBytes(max)}`, pct: share(used, max), full: bFull,
      sr: `${fmt(t("ps.storage.sr"), { n: fmtBytes(used), max: fmtBytes(max) })}${bFull ? `, ${t("ps.room")}` : ""}.` },
  ];
  let manage = false;
  try {
    manage = !!hooks.canManageRepos?.() && typeof hooks.manageRepos === "function";
  } catch {}
  return { title: t("ps.title"), rows, manage, elsewhere: t("ps.elsewhere"), source: t("ps.source") };
}

function meter(r) {
  const fill = h("span", { class: "ps-fill" });
  fill.style.setProperty("--ps-fill", `${r.pct}%`);
  return h(
    "li",
    { class: `ps-meter${r.full ? " is-full" : ""}`, "data-kind": r.kind },
    h("span", { class: "ps-row", "aria-hidden": "true" },
      h("span", { class: "ps-label", text: r.label }), h("span", { class: "ps-value num", text: r.value })),
    h("span", { class: "ps-bar", "aria-hidden": "true" }, fill),
    h("span", { class: "sr-only", text: r.sr }),
  );
}

/** The card (modules.js MODULES.projectspace). ``hooks``: {canManageRepos(), manageRepos(extra)} from app.js. */
export function renderProjectSpace(w, hooks = {}) {
  const v = projectSpaceView(w, hooks);
  if (!v) return null;
  const note = h("p", { class: "ps-note", role: "status" });
  let removed = 0;
  let opening = false;
  const changed = (_id, repo) => {
    if (repo) return; // a rename or a choice: nothing freed
    removed += 1;
    note.textContent = removed === 1 ? t("ps.freed.one") : fmt(t("ps.freed"), { n: removed });
  };
  const open = async () => {
    if (opening) return;
    opening = true;
    try {
      await hooks.manageRepos({ changed });
    } catch {
      // repo-picker.js says it with a toast; the button stays
    } finally {
      opening = false;
    }
  };
  return h(
    "section",
    { class: "widget mod mod-projectspace", "aria-label": v.title },
    h("h3", { class: "widget-title mod-title" }, icon("folder", "ps-icon"), h("span", { text: v.title })),
    h("ul", { class: "ps-meters" }, v.rows.map(meter)),
    v.manage
      ? h("div", { class: "ps-actions" }, button("btn-primary ps-manage", "branch", t("ps.manage"), open,
        { "data-act": "ps-manage", "aria-haspopup": "dialog" }))
      : h("p", { class: "ps-elsewhere", text: v.elsewhere }),
    note,
    h("p", { class: "widget-source", text: v.source }),
  );
}

/** The card as plain text (copy, export). */
export function projectSpaceText(w) {
  const v = projectSpaceView(w);
  return v ? [v.title, ...v.rows.map((r) => r.sr), v.source].join("\n") : "";
}
