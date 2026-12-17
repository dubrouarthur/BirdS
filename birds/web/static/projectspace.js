// « Espace de projets plein » (birds/web/project_space.py, docs/CODE_PROJECTS.md « Espace plein »): Bird checked the
// person's project space before coding and found it full. The card shows that space as the store counted it (projects,
// storage: two small meters with their numbers) and, on online Bird, the button that opens « Gérer mes dépôts Bird »
// (repo-picker.js manageRepos, through the modules' hooks set by app.js). Every number comes from the server's card
// (type « projectspace »), never from the model's text. Built with h() only (text nodes); the bars' lengths are CSSOM
// custom properties (no style attribute: CSP); each bar is drawn for the eye and said in words for a screen reader.
// Styles: projectspace.css (loaded with the other cards' sheets, lazy.js).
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
  // after deletions made from the card's button: what they freed, then whether a new project fits (the card's numbers
  // and its ``need``, as birds/web/project_space.py full() decides) or what is still missing
  "gone.one": ["1 projet supprimé", "1 project deleted"],
  gone: ["{n} projets supprimés", "{n} projects deleted"],
  "then.room": ["{gone} : vous pouvez relancer la demande.", "{gone}: you can send the request again."],
  "then.bytes": ["{gone} : libérez encore {size} pour un nouveau projet.",
    "{gone}: free up {size} more for a new project."],
  "then.count": ["{gone} : supprimez-en encore {k} pour un nouveau projet.",
    "{gone}: delete {k} more for a new project."],
  "then.unknown": ["{gone}.", "{gone}."],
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
// a size still to free, rounded UP at the precision fmtBytes shows (« 500 ko », never less than what is missing)
const atLeast = (b) => {
  const step = b >= 1e6 ? 1e5 : b >= 1e4 ? 1e3 : b >= 1e3 ? 100 : 1;
  return Math.ceil(b / step) * step;
};
const allowed = (fn) => {
  try {
    return !!fn?.();
  } catch {
    return false;
  }
};

/** The card's content as data (pure, tested on its own), or null when the numbers are not whole and positive:
 * {title, rows: [{kind, label, value, sr, pct, full}], manage, elsewhere, source}. ``manage``: the button is drawn,
 * on online Bird (``hooks.reposHere``) or for an account signed in now; the account itself is read at the click
 * (renderProjectSpace), as a reload draws the conversation before the account answers. */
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
  const manage = typeof hooks.manageRepos === "function" && (allowed(hooks.reposHere) || allowed(hooks.canManageRepos));
  return { title: t("ps.title"), rows, manage, elsewhere: t("ps.elsewhere"), source: t("ps.source") };
}

/** What a new project still lacks once ``removed`` projects weighing ``freed`` bytes are gone, from the card's numbers
 * and its ``need`` (the free room a first version needs: birds/web/project_space.py): {projects, bytes}, 0 each when
 * a new project fits; null when the card cannot tell (no ``need``, or a first version larger than the whole space,
 * which no deletion makes fit): it then promises nothing. */
export function stillMissing(w, removed, freed) {
  const n = count(w?.projects), top = count(w?.max_projects), used = count(w?.bytes), max = count(w?.max_bytes);
  const need = count(w?.need);
  if (n == null || top == null || used == null || max == null || need == null || need > max) return null;
  return { projects: Math.max(0, n - removed - top + 1), bytes: Math.max(0, used - Math.max(0, freed) - (max - need)) };
}

/** The note after deletions made from the card (role status): never a relaunch the numbers do not allow. */
export function freedNote(w, removed, freed) {
  if (!(removed > 0)) return "";
  const gone = removed === 1 ? t("ps.gone.one") : fmt(t("ps.gone"), { n: fmtInt(removed) });
  const left = stillMissing(w, removed, freed);
  if (!left) return fmt(t("ps.then.unknown"), { gone });
  if (left.projects > 0) return fmt(t("ps.then.count"), { gone, k: fmtInt(left.projects) });
  if (left.bytes > 0) return fmt(t("ps.then.bytes"), { gone, size: fmtBytes(atLeast(left.bytes)) });
  return fmt(t("ps.then.room"), { gone });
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

/** The card (modules.js MODULES.projectspace). ``hooks`` (app.js): reposHere() online Bird, where an account manages
 * its repositories; canManageRepos() an account signed in now; accountReady() resolves once the account is known;
 * manageRepos(extra) opens the manager; signIn() opens the account panel. */
export function renderProjectSpace(w, hooks = {}) {
  const v = projectSpaceView(w, hooks);
  if (!v) return null;
  const note = h("p", { class: "ps-note", role: "status" });
  let removed = 0;
  let cleared = 0;
  let opening = false;
  // every deletion confirmed in the manager (repo-manager.js ``freed``): its size, as the list gave it
  const freed = (bytes) => {
    removed += 1;
    cleared += Number.isSafeInteger(bytes) && bytes > 0 ? bytes : 0;
    note.textContent = freedNote(w, removed, cleared);
  };
  let btn = null;
  const open = async () => {
    if (opening) return;
    opening = true;
    btn?.setAttribute("aria-busy", "true");
    try {
      // read now, not when the card was drawn: a reload or a new tab draws the conversation before the account
      // answers, and a person who signed in or out since is taken as they are
      if (!allowed(hooks.canManageRepos)) await hooks.accountReady?.();
      if (allowed(hooks.canManageRepos)) await hooks.manageRepos({ freed });
      else if (typeof hooks.signIn === "function") hooks.signIn(); // signed out: « Se connecter » first
      else note.textContent = v.elsewhere;
    } catch {
      // repo-picker.js says it with a toast; the button stays
    } finally {
      opening = false;
      btn?.removeAttribute("aria-busy");
    }
  };
  if (v.manage) btn = button("btn-primary ps-manage", "branch", t("ps.manage"), open,
    { "data-act": "ps-manage", "aria-haspopup": "dialog" });
  return h(
    "section",
    { class: "widget mod mod-projectspace", "aria-label": v.title },
    h("h3", { class: "widget-title mod-title" }, icon("folder", "ps-icon"), h("span", { text: v.title })),
    h("ul", { class: "ps-meters" }, v.rows.map(meter)),
    btn ? h("div", { class: "ps-actions" }, btn) : h("p", { class: "ps-elsewhere", text: v.elsewhere }),
    note,
    h("p", { class: "widget-source", text: v.source }),
  );
}

/** The card as plain text (copy, export). */
export function projectSpaceText(w) {
  const v = projectSpaceView(w);
  return v ? [v.title, ...v.rows.map((r) => r.sr), v.source].join("\n") : "";
}
