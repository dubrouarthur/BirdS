// A code / document work turn as the person follows it (owner, 11/12/2026: « améliorer l'UI et l'UX de l'agent
// quand il travaille »; audit chat-bird.md defect 6: the turn read like a log, « Outil · Outil », « Projet créé… »).
// Pure rules, tested with node (tests/js/work-view.test.mjs); the elements are in work-view.js. Everything is read
// from the stream's own `step` events (birds/web/codegit_tools.py: `info.work` = {kind: edit|write|run|todo|…,
// files: [{path, plus, minus}], ok, exit}, `info.pagecheck`, `info.widget` = the console card), never from the
// model's text. The shape follows qwen-code's and Claude Code's activity views (a to-do list with ticks, tool calls
// grouped, per-file diff stats, check results, a clear end state); the code here is Bird's own.

const str = (v) => (typeof v === "string" ? v.trim() : "");
const int = (v) => (Number.isFinite(Number(v)) ? Math.max(0, Math.round(Number(v))) : 0);

// with the Atelier machine's tool names (birds/workshop/agent_tools.py, arm « qwen »: Qwen Code's words, same work)
const READS = new Set(["project_files", "project_read", "project_search", "project_diff", "project_output",
  "read_file", "glob", "grep_search", "list_directory"]);
const WRITES = new Set(["project_edit", "project_write", "project_delete", "project_move", "project_undo", "write_file", "edit"]);
const WORK_TOOL = /^(project_[a-z_]{2,24}|todo_write|check_page)$/;

/** A step of the work loop (a project tool, the to-do list, the page check). */
export const isWorkStep = (step) =>
  !!step && !step.agent && (WORK_TOOL.test(step.tool || "") || !!step.info?.work || !!step.info?.pagecheck || !!step.info?.atelier);

/** A turn Bird spent working on files: its activity is drawn as a work view, not as a plain list of tools. */
// (A to-do list alone does not make one: the chat's own agent keeps a `todo_write` plan too, shown as the plan
// card: live 11/12/2026, a deck turn was drawn as a work view beside its checklist.)
export const isWorkTurn = (turn) => (turn?.steps || []).some((s) => isWorkStep(s) && workKind(s) !== "todo");

/** read | edit | run | check | todo | bg | other. */
export function workKind(step) {
  const tool = step?.tool || "";
  const k = step?.info?.work?.kind;
  if (tool === "todo_write" || k === "todo") return "todo";
  if (tool === "check_page" || step?.info?.pagecheck) return "check";
  if (tool === "project_run" || tool === "run_shell_command" || k === "run") return k === "bg" ? "bg" : "run";
  if (k === "bg" || k === "bg_read" || k === "bg_stop" || tool === "project_stop" || tool === "task_stop") return "bg";
  if (WRITES.has(tool) || ["edit", "write", "delete", "move", "undo"].includes(k)) return "edit";
  if (READS.has(tool) || k === "output_read") return "read";
  return "other";
}

const cleanTodo = (t, i) => {
  if (!t || typeof t !== "object" || !str(t.text)) return null;
  const status = ["pending", "in_progress", "done"].includes(t.status) ? t.status : "pending";
  return { id: str(String(t.id ?? "")) || String(i + 1), text: str(t.text).replace(/\s+/g, " ").slice(0, 120), status };
};

/**
 * The to-do list as it stands: the latest list the harness saved (`info.work.todos`), else the one being written
 * (a running `todo_write`: its arguments). `[]` when the turn has none.
 */
export function todosOf(turn) {
  const steps = (turn?.steps || []).filter((s) => !s.agent);
  for (let i = steps.length - 1; i >= 0; i--) {
    const s = steps[i];
    if (workKind(s) !== "todo" || s.status === "error") continue;
    const raw = Array.isArray(s.info?.work?.todos) ? s.info.work.todos : Array.isArray(s.arguments?.todos) ? s.arguments.todos : null;
    if (raw) return raw.slice(0, 30).map(cleanTodo).filter(Boolean);
  }
  return [];
}

/** « 2/5 »: done and total. */
export function todoProgress(todos) {
  return { done: todos.filter((t) => t.status === "done").length, total: todos.length };
}

const filesOf = (step) => {
  const listed = Array.isArray(step?.info?.work?.files) ? step.info.work.files : [];
  const out = listed
    .filter((f) => f && str(f.path))
    .slice(0, 12)
    .map((f) => ({ path: str(f.path).slice(0, 200), plus: int(f.plus), minus: int(f.minus) }));
  if (out.length) return out;
  const a = step?.arguments && typeof step.arguments === "object" ? step.arguments : {};
  const paths = [str(a.path), str(a.to), ...(Array.isArray(a.paths) ? a.paths.map(str) : [])].filter(Boolean);
  return paths.slice(0, 12).map((path) => ({ path: path.slice(0, 200), plus: 0, minus: 0 }));
};

/** The file's name as a person says it (« script.js », not « src/app/script.js »). */
export const baseName = (path) => str(path).split("/").filter(Boolean).pop() || str(path);

const ERR_LINE = /(error|erreur|exception|traceback|assert|not ok|fail|échec|✖|✗|cannot|undefined|refused)/i;

/** The first line of a failed run that says why (« AssertionError: 2 !== 3 »), else its last line; cut at 160. */
export function firstErrorLine(text) {
  const lines = String(text || "")
    .split(/\r?\n/)
    .map((l) => l.replace(/\u001b\[[0-9;]*m/g, "").trim())
    .filter(Boolean);
  if (!lines.length) return "";
  const hit = lines.find((l) => ERR_LINE.test(l)) || lines[lines.length - 1];
  return hit.length > 160 ? `${hit.slice(0, 159)}…` : hit;
}

function runOf(step) {
  const w = step?.info?.work || {};
  const card = step?.info?.widget && typeof step.info.widget === "object" ? step.info.widget : {};
  const failed = step.status === "error" || w.ok === false;
  const out = [card.stderr, card.stdout, card.output, step.status === "error" ? step.summary : ""].map((v) => (typeof v === "string" ? v : "")).join("\n");
  return {
    command: str(step.arguments?.command).replace(/\s+/g, " ").slice(0, 120),
    ok: step.status === "done" && w.ok !== false,
    failed,
    exit: Number.isFinite(Number(w.exit)) ? Number(w.exit) : null,
    error: failed ? firstErrorLine(out) : "",
    tests: /\b(test|pytest|jest|vitest|mocha|unittest|node --test)\b/i.test(str(step.arguments?.command)),
  };
}

function checkOf(step) {
  const c = step?.info?.pagecheck && typeof step.info.pagecheck === "object" ? step.info.pagecheck : null;
  const status = c && ["verified", "issues", "unverified"].includes(c.status) ? c.status : step.status === "error" ? "unverified" : "";
  const item = c && Array.isArray(c.items) && c.items[0] ? str(c.items[0].text) : "";
  return {
    status,
    reason: c ? str(c.reason) : "",
    error: status === "issues" ? item || (c.fits_360 === false ? "360" : "") : "",
    errors: c ? int(c.errors) : 0,
  };
}

const failedOf = (step) => (step?.info?.studio?.failed && typeof step.info.studio.failed === "object" ? step.info.studio.failed : null);

/** Why a change failed, as the server said it from the harness's own code (birds/web/project_errors.py). "" for a
 * step stored before that: its line was a remote server's sentence, said of Bird's own tool. */
function whyOf(step) {
  const failed = failedOf(step);
  if (failed && (!str(failed.code) || failed.code === "tool_error")) return "";
  return str(step.summary).slice(0, 200);
}

/** What makes two failed changes « the same »: the tool, the file and the reason's code. "" for a step with no
 * file (nothing to fold on). */
function failSign(step, files) {
  if (files.length !== 1) return "";
  return [step.tool, files[0].path, str(failedOf(step)?.code) || "failed"].join("\u0000");
}

const VERB = { project_write: "write", project_delete: "delete", project_move: "move", project_undo: "undo" };

/**
 * The work steps as rows, in order: consecutive readings fold into ONE row (`{kind: "read", n, files}`), each
 * change keeps its row with its files' `+n −m`, a run says passed / failed with the line that says why, the page
 * check says verified / to review. The to-do steps give no row (the list above the rows is their view).
 * A step the harness turned down internally is skipped. Row: `{kind, status, steps, …}`.
 */
export function workRows(steps) {
  const rows = [];
  for (const step of steps || []) {
    if (!step || step.agent) continue;
    if (step.status === "error" && (step.info?.internal || step.internal)) continue;
    const kind = workKind(step);
    if (kind === "todo") continue;
    const last = rows[rows.length - 1];
    if (kind === "read") {
      const file = str(step.arguments?.path) || str(step.arguments?.text) || str(step.arguments?.glob);
      if (last && last.kind === "read") {
        last.steps.push(step);
        last.n += 1;
        if (file && !last.files.includes(file)) last.files.push(file);
        last.status = last.steps.some((s) => s.status === "running") ? "running" : "done";
      } else rows.push({ kind, status: step.status === "running" ? "running" : "done", steps: [step], n: 1, files: file ? [file] : [] });
      continue;
    }
    if (kind === "edit") {
      const files = filesOf(step);
      const sign = step.status === "error" ? failSign(step, files) : "";
      if (sign) {
        // the same change refused again on the same file (owner, 11/12/2026: four « Modification non appliquée :
        // index.html » in a row, a re-reading of the file between each): ONE row with its count, the tries and
        // the re-readings inside it when opened
        const reread = last && last.kind === "read" && last.status !== "running" && last.steps.every((s) => s.tool === "project_read" && str(s.arguments?.path) === files[0].path);
        const prev = reread ? rows[rows.length - 2] : last;
        if (prev && prev.kind === "edit" && prev.sign === sign) {
          if (reread) prev.steps.push(...rows.pop().steps);
          prev.steps.push(step);
          prev.tries += 1;
          prev.error = whyOf(step) || prev.error;
          continue;
        }
      }
      rows.push({
        kind,
        status: step.status,
        steps: [step],
        verb: VERB[step.tool] || (step.info?.work?.kind === "write" ? "write" : "edit"),
        files,
        plus: files.reduce((n, f) => n + f.plus, 0),
        minus: files.reduce((n, f) => n + f.minus, 0),
        message: str(step.arguments?.message).slice(0, 120),
        error: step.status === "error" ? whyOf(step) : "",
        sign,
        tries: 1,
      });
      continue;
    }
    if (kind === "run") {
      rows.push({ kind, status: step.status, steps: [step], ...runOf(step) });
      continue;
    }
    if (kind === "check") {
      rows.push({ kind, status: step.status, steps: [step], check: checkOf(step) });
      continue;
    }
    rows.push({ kind, status: step.status, steps: [step] });
  }
  return rows;
}

/** Every file the turn changed, once each, with its added and removed lines summed; the order of first change. */
export function changedFiles(turn) {
  const by = new Map();
  for (const step of turn?.steps || []) {
    if (!step || step.agent || step.status !== "done" || workKind(step) !== "edit") continue;
    for (const f of filesOf(step)) {
      const cur = by.get(f.path) || { path: f.path, plus: 0, minus: 0 };
      cur.plus += f.plus;
      cur.minus += f.minus;
      by.set(f.path, cur);
    }
  }
  return [...by.values()];
}

/**
 * How the work ended, from its steps alone: `{files, plus, minus, check, tests}`.
 * `check`: "verified" | "issues" | "unverified" | "" (no page check ran) — the LAST check after the last change
 * counts; a change made after the last check means the page as it stands was not checked ("stale").
 * `tests`: null, or the last test run `{ok, command, error}`; `stale: true` when a file changed after it.
 */
export function endState(turn) {
  const steps = (turn?.steps || []).filter((s) => s && !s.agent);
  const files = changedFiles(turn);
  let check = "";
  let tests = null;
  let lastEdit = -1;
  let checkAt = -1;
  let testAt = -1;
  let checkError = "";
  steps.forEach((s, i) => {
    const kind = workKind(s);
    if (kind === "edit" && s.status === "done") lastEdit = i;
    if (kind === "check" && s.status !== "running") {
      const c = checkOf(s);
      if (c.status) {
        check = c.status;
        checkError = c.error;
        checkAt = i;
      }
    }
    if (kind === "run" && s.status !== "running") {
      const r = runOf(s);
      if (r.tests) {
        tests = { ok: r.ok, command: r.command, error: r.error };
        testAt = i;
      }
    }
  });
  if (check && check !== "unverified" && lastEdit > checkAt) check = "stale";
  if (tests && lastEdit > testAt) tests.stale = true;
  return {
    files,
    plus: files.reduce((n, f) => n + f.plus, 0),
    minus: files.reduce((n, f) => n + f.minus, 0),
    check,
    checkError,
    tests,
  };
}

/**
 * What Bird is doing now in a work turn, as `{key, vars}` (« Lit index.html », « Modifie script.js »,
 * « Lance les tests », « Vérifie la page dans le navigateur »); null when no work step is running.
 */
export function workNow(turn) {
  const running = (turn?.steps || []).filter((s) => s && !s.agent && s.status === "running" && isWorkStep(s));
  const step = running[running.length - 1];
  if (!step) return null;
  const a = step.arguments && typeof step.arguments === "object" ? step.arguments : {};
  const kind = workKind(step);
  const file = baseName(a.path || a.to || (Array.isArray(a.paths) ? a.paths[0] : ""));
  if (kind === "todo") return { key: "wk.now.todo", vars: {} };
  if (kind === "check") return { key: "wk.now.check", vars: {} };
  if (kind === "run") {
    const r = runOf(step);
    return r.tests ? { key: "wk.now.tests", vars: {} } : { key: "wk.now.run", vars: { what: r.command.slice(0, 60) } };
  }
  if (kind === "bg") return { key: "wk.now.bg", vars: {} };
  if (kind === "edit") {
    const verb = VERB[step.tool] || "edit";
    return { key: file ? `wk.now.${verb}` : `wk.now.${verb}.bare`, vars: { file } };
  }
  if (kind === "read") {
    if (running.filter((s) => workKind(s) === "read").length > 1) return { key: "wk.now.read.many", vars: { n: running.filter((s) => workKind(s) === "read").length } };
    if (step.tool === "project_search") return { key: "wk.now.search", vars: { what: str(a.text).slice(0, 60) } };
    if (step.tool === "project_files") return { key: "wk.now.files", vars: {} };
    if (step.tool === "project_diff") return { key: "wk.now.diff", vars: {} };
    if (step.tool === "project_output") return { key: "wk.now.output", vars: {} };
    return { key: file ? "wk.now.read" : "wk.now.read.bare", vars: { file } };
  }
  return null;
}

/** The folded line of a finished work turn, as parts `{key, vars}`: files changed with their lines, then checks. */
export function workSummary(turn) {
  const end = endState(turn);
  const parts = [];
  if (end.files.length === 1) parts.push({ key: "wk.sum.file.one", vars: { file: baseName(end.files[0].path) } });
  else if (end.files.length > 1) parts.push({ key: "wk.sum.file.many", vars: { n: end.files.length } });
  // a side with nothing to say is left out (live 11/12/2026: a new page read « +54 −0 »)
  if (end.plus && end.minus) parts.push({ key: "wk.sum.lines", vars: { plus: end.plus, minus: end.minus } });
  else if (end.plus) parts.push({ key: "wk.sum.plus", vars: { plus: end.plus } });
  else if (end.minus) parts.push({ key: "wk.sum.minus", vars: { minus: end.minus } });
  if (end.tests) parts.push({ key: end.tests.ok ? "wk.sum.tests.ok" : "wk.sum.tests.ko", vars: {} });
  if (end.check === "verified") parts.push({ key: "wk.sum.verified", vars: {} });
  else if (end.check === "issues") parts.push({ key: "wk.sum.issues", vars: {} });
  return parts;
}
