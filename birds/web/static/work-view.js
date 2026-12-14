// Work timeline and summary. Only render structured events from work-data.js as text.
import { h, icon, t } from "./core.js";
import { STRINGS } from "./i18n.js";
import * as W from "./work-data.js";

const FR = {
  "wk.title": "Travail de Bird",
  "wk.todo.title": "Tâches",
  "wk.todo.count": "{done}/{total}",
  "wk.todo.done": "fait",
  "wk.todo.doing": "en cours",
  "wk.todo.pending": "à faire",
  "wk.now.todo": "Met à jour la liste de tâches",
  "wk.now.check": "Vérifie la page dans le navigateur",
  "wk.now.tests": "Lance les tests",
  "wk.now.run": "Lance {what}",
  "wk.now.bg": "Suit une tâche en arrière-plan",
  "wk.now.edit": "Modifie {file}",
  "wk.now.edit.bare": "Modifie un fichier",
  "wk.now.write": "Écrit {file}",
  "wk.now.write.bare": "Écrit un fichier",
  "wk.now.delete": "Supprime {file}",
  "wk.now.delete.bare": "Supprime des fichiers",
  "wk.now.move": "Renomme {file}",
  "wk.now.move.bare": "Renomme un fichier",
  "wk.now.undo": "Revient à une version précédente",
  "wk.now.undo.bare": "Revient à une version précédente",
  "wk.now.read": "Lit {file}",
  "wk.now.read.bare": "Lit un fichier",
  "wk.now.read.many": "Lit {n} fichiers",
  "wk.now.search": "Cherche « {what} » dans le projet",
  "wk.now.files": "Parcourt les fichiers du projet",
  "wk.now.diff": "Relit ses changements",
  "wk.now.output": "Lit la sortie de la commande",
  "wk.row.read.one": "A lu {file}",
  "wk.row.read.many": "A lu {n} éléments",
  "wk.row.read.running": "Lit {file}",
  "wk.row.edit": "A modifié {file}",
  "wk.row.write": "A écrit {file}",
  "wk.row.delete": "A supprimé {file}",
  "wk.row.move": "A renommé {file}",
  "wk.row.undo": "Est revenu à une version précédente",
  "wk.row.files": "{n} fichiers",
  "wk.row.edit.failed": "Modification non appliquée : {file}",
  "wk.row.tries": "{n} essais",
  "wk.row.edit.failed.bare": "Modification non appliquée",
  "wk.row.run": "A lancé {what}",
  "wk.row.run.running": "Lance {what}",
  "wk.row.tests": "Tests",
  "wk.row.tests.running": "Lance les tests",
  "wk.row.check": "Navigateur",
  "wk.row.check.running": "Vérifie la page dans le navigateur",
  "wk.row.bg": "Tâche en arrière-plan",
  "wk.row.other": "Étape",
  "wk.rows.earlier.one": "1 étape plus tôt",
  "wk.rows.earlier.many": "{n} étapes plus tôt",
  "wk.ok": "réussis",
  "wk.finished": "terminée",
  "wk.shell": "Commande",
  "wk.unknown": "à confirmer",
  "wk.tests.unknown": "Tests non confirmés",
  "wk.ko": "échec",
  "wk.ko.exit": "échec (code {n})",
  "wk.check.verified": "vérifiée",
  "wk.check.issues": "à revoir",
  "wk.check.incomplete": "contrôle incomplet",
  "wk.check.display": "affichage seul",
  "wk.check.js": "erreur JavaScript",
  "wk.end.incomplete": "Vérification incomplète",
  "wk.end.display": "Affichage vérifié · parcours non vérifiés",
  "wk.check.unverified": "non vérifiée",
  "wk.plus": "{n} lignes ajoutées",
  "wk.minus": "{n} lignes retirées",
  "wk.end.title": "Bilan du travail",
  "wk.end.verified": "Vérifié dans le navigateur",
  "wk.end.issues": "Points à revoir dans le navigateur",
  "wk.end.unverified": "Non vérifié dans le navigateur",
  "wk.end.stale": "Modifié après la dernière vérification",
  "wk.end.tests.ok": "Tests réussis",
  "wk.end.tests.ko": "Tests en échec",
  "wk.end.tests.stale": "Tests lancés avant le dernier changement",
  "wk.end.files.one": "1 fichier modifié",
  "wk.end.files.many": "{n} fichiers modifiés",
  "wk.end.more": "et {n} autres",
  "wk.sum.file.one": "{file} modifié",
  "wk.sum.file.many": "{n} fichiers modifiés",
  "wk.sum.lines": "+{plus} −{minus}",
  "wk.sum.plus": "+{plus}",
  "wk.sum.minus": "−{minus}",
  "wk.sum.tests.ok": "tests réussis",
  "wk.sum.tests.ko": "tests en échec",
  "wk.sum.verified": "page vérifiée",
  "wk.sum.issues": "page à revoir",
  "wk.results.one": "1 résultat prêt",
  "wk.results.many": "{n} résultats prêts",
  "wk.results.title": "Résultats intermédiaires",
  "wk.results.hint": "Ils rejoindront la réponse quand Bird aura terminé.",
  "tool.project_files": "Fichiers du projet",
  "tool.project_read": "Lecture d'un fichier",
  "tool.project_search": "Recherche dans le projet",
  "tool.project_diff": "Changements",
  "tool.project_edit": "Modification",
  "tool.project_write": "Écriture d'un fichier",
  "tool.project_delete": "Suppression de fichiers",
  "tool.project_move": "Renommage",
  "tool.project_undo": "Retour en arrière",
  "tool.project_run": "Commande",
  "tool.project_output": "Sortie de la commande",
  "tool.project_stop": "Arrêt d'une tâche",
};
const EN = {
  "wk.title": "Bird's work",
  "wk.todo.title": "To-do",
  "wk.todo.count": "{done}/{total}",
  "wk.todo.done": "done",
  "wk.todo.doing": "in progress",
  "wk.todo.pending": "to do",
  "wk.now.todo": "Updating the to-do list",
  "wk.now.check": "Checking the page in the browser",
  "wk.now.tests": "Running the tests",
  "wk.now.run": "Running {what}",
  "wk.now.bg": "Following a background task",
  "wk.now.edit": "Editing {file}",
  "wk.now.edit.bare": "Editing a file",
  "wk.now.write": "Writing {file}",
  "wk.now.write.bare": "Writing a file",
  "wk.now.delete": "Deleting {file}",
  "wk.now.delete.bare": "Deleting files",
  "wk.now.move": "Renaming {file}",
  "wk.now.move.bare": "Renaming a file",
  "wk.now.undo": "Going back to an earlier version",
  "wk.now.undo.bare": "Going back to an earlier version",
  "wk.now.read": "Reading {file}",
  "wk.now.read.bare": "Reading a file",
  "wk.now.read.many": "Reading {n} files",
  "wk.now.search": "Searching the project for “{what}”",
  "wk.now.files": "Listing the project's files",
  "wk.now.diff": "Re-reading its changes",
  "wk.now.output": "Reading the command's output",
  "wk.row.read.one": "Read {file}",
  "wk.row.read.many": "Read {n} items",
  "wk.row.read.running": "Reading {file}",
  "wk.row.edit": "Edited {file}",
  "wk.row.write": "Wrote {file}",
  "wk.row.delete": "Deleted {file}",
  "wk.row.move": "Renamed {file}",
  "wk.row.undo": "Went back to an earlier version",
  "wk.row.files": "{n} files",
  "wk.row.edit.failed": "Change not applied: {file}",
  "wk.row.tries": "{n} tries",
  "wk.row.edit.failed.bare": "Change not applied",
  "wk.row.run": "Ran {what}",
  "wk.row.run.running": "Running {what}",
  "wk.row.tests": "Tests",
  "wk.row.tests.running": "Running the tests",
  "wk.row.check": "Browser",
  "wk.row.check.running": "Checking the page in the browser",
  "wk.row.bg": "Background task",
  "wk.row.other": "Step",
  "wk.rows.earlier.one": "1 earlier step",
  "wk.rows.earlier.many": "{n} earlier steps",
  "wk.ok": "passed",
  "wk.finished": "completed",
  "wk.shell": "Command",
  "wk.unknown": "unconfirmed",
  "wk.tests.unknown": "Tests unconfirmed",
  "wk.ko": "failed",
  "wk.ko.exit": "failed (exit {n})",
  "wk.check.verified": "verified",
  "wk.check.issues": "to review",
  "wk.check.incomplete": "incomplete check",
  "wk.check.display": "display only",
  "wk.check.js": "JavaScript error",
  "wk.end.incomplete": "Incomplete check",
  "wk.end.display": "Display checked · user flows not verified",
  "wk.check.unverified": "not verified",
  "wk.plus": "{n} lines added",
  "wk.minus": "{n} lines removed",
  "wk.end.title": "Work summary",
  "wk.end.verified": "Verified in the browser",
  "wk.end.issues": "Browser issues to review",
  "wk.end.unverified": "Not verified in the browser",
  "wk.end.stale": "Changed after the last check",
  "wk.end.tests.ok": "Tests passed",
  "wk.end.tests.ko": "Tests failing",
  "wk.end.tests.stale": "Tests ran before the last change",
  "wk.end.files.one": "1 file changed",
  "wk.end.files.many": "{n} files changed",
  "wk.end.more": "and {n} more",
  "wk.sum.file.one": "{file} changed",
  "wk.sum.file.many": "{n} files changed",
  "wk.sum.lines": "+{plus} −{minus}",
  "wk.sum.plus": "+{plus}",
  "wk.sum.minus": "−{minus}",
  "wk.sum.tests.ok": "tests passed",
  "wk.sum.tests.ko": "tests failing",
  "wk.sum.verified": "page verified",
  "wk.sum.issues": "page to review",
  "wk.results.one": "1 result ready",
  "wk.results.many": "{n} results ready",
  "wk.results.title": "Intermediate results",
  "wk.results.hint": "They will join the answer when Bird is done.",
  "tool.project_files": "Project files",
  "tool.project_read": "File read",
  "tool.project_search": "Project search",
  "tool.project_diff": "Changes",
  "tool.project_edit": "Change",
  "tool.project_write": "File written",
  "tool.project_delete": "Files deleted",
  "tool.project_move": "Rename",
  "tool.project_undo": "Go back",
  "tool.project_run": "Command",
  "tool.project_output": "Command output",
  "tool.project_stop": "Task stopped",
};
for (const [k, v] of Object.entries(FR)) STRINGS.fr[k] ??= v;
for (const [k, v] of Object.entries(EN)) STRINGS.en[k] ??= v;
export const WORK_STRINGS = { fr: FR, en: EN };

/** « +12 −3 », each side with its spoken label; null when nothing was counted. */
// the heading of the results kept in the working area until the answer lands (turns.js heldResults)
export function heldHead() {
  return [h("p", { class: "work-h act-held-h", text: t("wk.results.title") }), h("p", { class: "act-held-hint", text: t("wk.results.hint") })];
}

export function diffStat(plus, minus) {
  if (!plus && !minus) return null;
  return h(
    "span",
    { class: "wk-stat num" },
    // a side with nothing to say is left out (a new file reads « +24 », never « +24 −0 »)
    plus ? h("span", { class: "wk-plus", "aria-label": t("wk.plus", { n: plus }), text: `+${plus}` }) : null,
    plus && minus ? " " : null,
    minus ? h("span", { class: "wk-minus", "aria-label": t("wk.minus", { n: minus }), text: `−${minus}` }) : null,
  );
}

const TODO_ICON = { done: "check", in_progress: "play", pending: "minus" };
const TODO_WORD = { done: "wk.todo.done", in_progress: "wk.todo.doing", pending: "wk.todo.pending" };

/** The to-do list with its ticks; null when the turn keeps none. */
export function todoList(turn) {
  // the harness's own checklist of this turn (a `plan` event, drawn by plan.js) is the same list: never two
  if (Array.isArray(turn?.plan?.items) && turn.plan.items.length) return null;
  const todos = W.todosOf(turn);
  if (!todos.length) return null;
  const p = W.todoProgress(todos);
  return h(
    "div",
    { class: "wk-todos" },
    h("p", { class: "wk-h" }, h("span", { text: t("wk.todo.title") }), h("span", { class: "num wk-count", text: t("wk.todo.count", p) })),
    h(
      "ul",
      { class: "wk-todo-list" },
      todos.map((item) =>
        h(
          "li",
          { class: `wk-todo wk-todo-${item.status}` },
          h("span", { class: "wk-tick", "aria-hidden": "true" }, item.status === "pending" ? null : icon(TODO_ICON[item.status])),
          h("span", { class: "wk-todo-text", text: item.text }),
          h("span", { class: "sr-only", text: ` (${t(TODO_WORD[item.status])})` }),
        ),
      ),
    ),
  );
}

const files = (list) => (list.length === 1 ? W.baseName(list[0].path || list[0]) : t("wk.row.files", { n: list.length }));

// Project tool previews contain instructions for the model. Render the receipt only.
export function pageDetail(step, status) {
  const card = step.info?.pagecheck;
  const result = h("p", { class:"step-summary pc-detail", text:t(status ? `wk.end.${status}` : "wk.now.check") });
  if (card && status && W.browserVerdict(card) === status)
    import("./pagecheck.js").then(m => result.textContent = m.pageCheckText(card)).catch(() => {});
  return result;
}

export function rowParts(row) {
  const running = row.status === "running";
  if (row.kind === "read") {
    const one = row.n === 1 && row.files[0];
    return {
      ico: "read_file",
      text: running && one ? t("wk.row.read.running", { file: W.baseName(row.files[0]) }) : one ? t("wk.row.read.one", { file: W.baseName(row.files[0]) }) : t("wk.row.read.many", { n: row.n }),
      title: row.files.slice(0, 8).join(", "),
    };
  }
  if (row.kind === "edit") {
    const name = row.files.length ? files(row.files) : "";
    if (!running && !["done","error"].includes(row.status)) return { ico: "edit", text: t("wk.unknown"), note: name };
    if (row.status === "error") return { ico: "alert", text: t(name ? "wk.row.edit.failed" : "wk.row.edit.failed.bare", { file: name }), tries: row.tries > 1 ? t("wk.row.tries", { n: row.tries }) : "", bad: true, note: row.error, plain: true };
    return { ico: "edit", text: running ? t(name ? `wk.now.${row.verb}` : `wk.now.${row.verb}.bare`, { file: name }) : t(`wk.row.${row.verb}`, { file: name }), stat: diffStat(row.plus, row.minus), note: row.message };
  }
  if (row.kind === "run") {
    const text = row.tests ? t(running ? "wk.row.tests.running" : "wk.row.tests")
      : row.writes ? t("wk.shell") : t(running ? "wk.row.run.running" : "wk.row.run", { what: row.command });
    const verdict = running ? "" : row.failed ? (row.exit ? t("wk.ko.exit", { n: row.exit }) : t("wk.ko"))
      : t(!row.ok ? "wk.unknown" : row.tests ? "wk.ok" : "wk.finished");
    const tries = row.steps.length > 1 ? t("wk.row.tries", { n: row.steps.length }) : "";
    return { ico: "terminal", text, mono: !row.tests && !row.writes, verdict, tries, bad: row.failed, good: row.ok && row.tests, note: row.error };
  }
  if (row.kind === "check") {
    const s = row.check.status;
    return {
      ico: "eye",
      text: t(running ? "wk.row.check.running" : "wk.row.check"),
      verdict: running || !s ? "" : t(row.check.errors ? "wk.check.js" : `wk.check.${s}`),
      bad: s === "issues",
      good: s === "verified",
      note: row.check.error && row.check.error !== "360" ? row.check.error : "",
    };
  }
  if (row.kind === "bg") return { ico: "terminal", text: t("wk.row.bg") };
  return { ico: row.steps[0]?.tool || "tool", text: row.label || t("wk.row.other") };
}

/**
 * The steps, one line each. `detail(steps)` gives what a row shows when opened (the existing step rows: arguments,
 * diff, console), `label(step)` the name of a step that is not a work tool, `open`/`remember` keep which rows the
 * reader opened across redraws.
 */
export function workRowsEl(turn, { detail, label, open = {}, remember = () => {}, tail = 0 } = {}) {
  const all = W.workRows(turn.steps);
  if (!all.length) return null;
  // while Bird works, the latest rows only (`tail`): the area keeps a calm height, the whole list is in the
  // finished turn's folded line
  const cut = tail && all.length > tail ? all.length - tail : 0;
  const rows = cut ? all.slice(cut) : all;
  return h(
    "ol",
    { class: "wk-rows", "aria-label": t("wk.title") },
    cut ? h("li", { class: "wk-row wk-earlier", text: t(cut === 1 ? "wk.rows.earlier.one" : "wk.rows.earlier.many", { n: cut }) }) : null,
    rows.map((row) => {
      if (row.kind === "other" && label) row.label = label(row.steps[0]);
      const p = rowParts(row);
      const key = `w${row.steps[0].index}`;
      const body = h("div", { class: "wk-row-body" });
      const box = h(
        "details",
        { class: "wk-row-box" },
        h(
          "summary",
          { title: p.title || null },
          h("span", { class: "wk-ico", "aria-hidden": "true" }, row.status === "running" ? h("span", { class: "wk-spin" }) : icon(p.ico)),
          h("span", { class: `wk-text${p.mono ? " wk-mono" : ""}`, text: p.text }),
          // « · 4 essais »: beside the text, never cut with it on a phone
          p.tries && h("span", { class: "wk-tries num", text: `· ${p.tries}` }),
          p.stat,
          p.verdict && h("span", { class: `wk-verdict${p.bad ? " is-bad" : p.good ? " is-good" : ""}`, text: p.verdict }),
          icon("chevron", "chev"),
        ),
        body,
      );
      const fill = () => detail && body.replaceChildren(...[detail(row.steps)].flat().filter(Boolean));
      if (open[key]) {
        box.open = true;
        fill();
      }
      box.addEventListener("toggle", () => {
        remember(key, box.open);
        if (box.open) fill();
        else body.replaceChildren();
      });
      return h(
        "li",
        { class: `wk-row wk-${row.kind} wk-s-${row.status}${p.bad ? " is-bad" : ""}` },
        box,
        // the line that says why a run or a check failed: visible without opening anything
        // (a sentence of Bird's, not a line of a console: `plain`)
        p.bad && p.note ? h("p", { class: `wk-why${p.plain ? " wk-why-plain" : ""}`, text: p.note }) : null,
      );
    }),
  );
}

/** The end state of a finished work turn: verified or not, tests, files changed with their lines. Null when the
 * turn changed nothing and checked nothing. */
export function workEnd(turn) {
  const end = W.endState(turn);
  if (!end.files.length && !end.check && !end.tests) return null;
  const chip = (cls, ico, text) => h("span", { class: `wk-chip ${cls}` }, icon(ico), h("span", { text }));
  const chips = [
    end.check === "verified" && chip("is-good", "check", t("wk.end.verified")),
    end.check === "issues" && chip("is-bad", "alert", t("wk.end.issues")),
    end.check === "stale" && chip("is-quiet", "info", t("wk.end.stale")),
    ["unverified", "incomplete", "display"].includes(end.check) && chip("is-quiet", "info", t(`wk.end.${end.check}`)),
    end.tests && !end.tests.stale && (end.tests.ok === null ? chip("is-quiet", "info", t("wk.tests.unknown")) :
      chip(end.tests.ok ? "is-good" : "is-bad", end.tests.ok ? "check" : "alert", t(end.tests.ok ? "wk.end.tests.ok" : "wk.end.tests.ko"))),
    end.tests?.stale && chip("is-quiet", "info", t("wk.end.tests.stale")),
  ].filter(Boolean);
  const shown = end.files.slice(0, 6);
  const why = (end.check === "issues" && end.checkError && end.checkError !== "360" && end.checkError) || (end.tests && !end.tests.ok && end.tests.error) || "";
  return h(
    "section",
    { class: "wk-end", "aria-label": t("wk.end.title") },
    chips.length ? h("p", { class: "wk-chips" }, chips) : null,
    why ? h("p", { class: "wk-why", text: why }) : null,
    shown.length
      ? h(
          "div",
          { class: "wk-files" },
          h(
            "p",
            { class: "wk-h" },
            h("span", { text: end.files.length === 1 ? t("wk.end.files.one") : t("wk.end.files.many", { n: end.files.length }) }),
            diffStat(end.plus, end.minus),
          ),
          h(
            "ul",
            { class: "wk-file-list" },
            shown.map((f) => h("li", { class: "wk-file" }, icon("file"), h("span", { class: "wk-file-name", title: f.path, text: f.path }), diffStat(f.plus, f.minus))),
            end.files.length > shown.length ? h("li", { class: "wk-file wk-file-more", text: t("wk.end.more", { n: end.files.length - shown.length }) }) : null,
          ),
        )
      : null,
  );
}

/** « Modifie script.js… » for the activity line; "" when no work step runs. */
export function workNowText(turn) {
  const now = W.workNow(turn);
  return now ? t(now.key, now.vars) : "";
}

/** The folded line's words of a finished work turn (« 2 fichiers modifiés · +14 −3 · tests réussis »). */
export function workSummaryText(turn) {
  return W.workSummary(turn)
    .map((p) => t(p.key, p.vars))
    .join(" · ");
}
