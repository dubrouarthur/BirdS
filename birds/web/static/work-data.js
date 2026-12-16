// Pure rules for work-view.js, using only structured step events (tests/js/work-view.test.mjs).

const str = (v) => (typeof v === "string" ? v.trim() : "");
const int = (v) => (Number.isFinite(Number(v)) ? Math.max(0, Math.round(Number(v))) : 0);

const READS = new Set(["project_files", "project_read", "project_search", "project_diff", "project_output"]);
const WRITES = new Set(["project_edit", "project_write", "project_delete", "project_move", "project_undo"]);
const WORK_TOOL = /^(project_[a-z_]{2,24}|todo_write)$/;
const pageStep = s => s?.tool === "check_page" || s?.info?.pagecheck ||
  s?.info?.studio?.project && s.info.studio.tool === "check_page";

/** A step of the work loop (a project tool, the to-do list, the page check). */
export const isWorkStep = (step) =>
  !!step && !step.agent && (WORK_TOOL.test(step.tool || "") || !!step.info?.work || !!pageStep(step));

/** A turn Bird spent working on files: its activity is drawn as a work view, not as a plain list of tools. */
export const isWorkTurn = (turn) => (turn?.steps || []).some((s) => isWorkStep(s) && workKind(s) !== "todo");

/** read | edit | run | check | todo | bg | other. */
export function workKind(step) {
  const tool = step?.tool || "";
  const k = step?.info?.work?.kind;
  if (tool === "todo_write" || k === "todo") return "todo";
  if (pageStep(step)) return "check";
  if (tool === "project_run" || k === "run") return k === "bg" ? "bg" : "run";
  if (k === "bg" || k === "bg_read" || k === "bg_stop" || tool === "project_stop") return "bg";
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
  const paths = [str(a.path) || str(a.file_path) || str(step?.info?.work?.path), str(a.to), ...(Array.isArray(a.paths) ? a.paths.map(str) : [])].filter(Boolean);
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

// A test runner must be the command, not text in a file, an argument or a shell fallback.
const SUITE = /^(?:cd\s+[\w./-]+\s*&&\s*)?(?:[\w./-]+\/)?(?:node\s+--test|(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?test(?::unit)?|(?:python[\d.]*\s+(?:-[BIq]+\s+)*-m\s+)?(?:pytest|unittest)|(?:(?:npx|pnpm\s+exec|yarn)\s+)?(?:jest|vitest|mocha)|(?:go|cargo|dotnet|deno)\s+test)(?=\s|$)/;
const MASKED = /[;&|\n<>`$…]|\s(?:--(?:help|version|list\w*|collect-?only|dry-run|no-run|if-present|co|fixtures|markers|setup-plan|showConfig)|-[hV]|list)(?=\s|$)/;
const EMPTY = /(?:\b(?:ran 0 tests|no test(?:s| files) (?:found|ran|to run)|collected 0 items|0 passing|tests: 0 total)|[#ℹ] tests 0)\b/i;
const WRITE = />|(?:^|[;&|\n])\s*(?:tee|cp|mv|rm|touch|install|sed\s+(?:-i\S*|--in-place\S*)|git\s+(?:restore|checkout|reset)|(?:npm|yarn|pnpm)\s+(?:add|install|ci|i))(?=\s|$)/;

function runOf(step) {
  const w = step?.info?.work || {};
  const card = step?.info?.widget && typeof step.info.widget === "object" ? step.info.widget : {};
  const raw = str(step.arguments?.command), done = step.status === "done";
  const suite = raw.match(SUITE), tests = !!suite;
  const exit = Number.isSafeInteger(w.exit) ? w.exit : null;
  // grep and diff may return 1 for a valid result. It never proves a test passed.
  const failed = step.status === "error" || (done && (w.ok === false || (exit !== null && exit !== 0 &&
    !(exit === 1 && w.ok === true && /^(?:grep|rg|diff|test)\s/.test(raw)))));
  const out = [card.stderr, card.stdout, card.output, step.status === "error" ? step.summary : ""].map((v) => (typeof v === "string" ? v : "")).join("\n");
  const uncertain = tests && (MASKED.test(raw.slice(suite[0].length)) || w.empty_suite || EMPTY.test(out) || EMPTY.test(str(step.preview)));
  return {
    command: raw.replace(/\s+/g, " ").slice(0, 120),
    ok: done && w.ok === true && exit === 0 && !uncertain,
    failed, exit, tests,
    writes: WRITE.test(raw.replace(/'[^']*'|"(?:[^"\\]|\\.)*"/g,"arg")) || /^(?:printf|echo|cat)\s[\s\S]*…/.test(raw),
    error: failed ? firstErrorLine(out) : "",
  };
}

// A completed tool call does not imply a completed browser test.
export function browserVerdict(c) {
  if (!c || c.status === "unverified") return "unverified";
  if (c.errors > 0 || c.click_errors > 0 || c.items?.length || c.review?.length || c.layout?.length ||
      c.fits_360 === false || c.overflow_1280 > 1 || c.overflow_360 > 1) return "issues";
  if (!["issues","verified"].includes(c.status)) return "unverified";
  if (c.timed_out || !Array.isArray(c.widths) || ![360,1280].every(w => c.widths.includes(w)) ||
      typeof c.fits_360 !== "boolean" || c.errors !== 0) return "incomplete";
  if (c.rendered !== true) return "issues";
  if (c.source_incomplete === true) return "incomplete";
  if (c.scenarios) {
    const {total, passed, pending, rewritten = 0, omitted = 0, reason} = c.scenarios;
    if (![total, passed, pending, rewritten, omitted].every(n => Number.isSafeInteger(n) && n >= 0) ||
        passed + pending > total || rewritten > total) return "incomplete";
    if (passed + pending < total || rewritten) return "issues";
    if (pending || omitted || reason === "timeout" || reason === "no_results") return "incomplete";
    if (!total) return "display";
  } else if (c.render_only === true) return "display";
  return c.status;
}

export function pageStatus(step) {
  if (!pageStep(step)) return null;
  if (step.status === "running" || step.status === "awaiting") return "";
  const status = browserVerdict(step.info?.pagecheck);
  return step.status === "done" || status === "issues" ? status : "unverified";
}

function checkOf(step) {
  const c = step?.info?.pagecheck && typeof step.info.pagecheck === "object" ? step.info.pagecheck : null;
  const status = pageStatus(step);
  const item = c && Array.isArray(c.items) && c.items[0] ? str(c.items[0].text) : "";
  return {
    status,
    reason: c ? str(c.reason) : "",
    error: status === "issues" ? item || (c.fits_360 === false ? "360" : "") : "",
    errors: c ? Math.max(int(c.errors), int(c.click_errors), item ? 1 : 0) : 0,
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

// Fold matching operations without losing the underlying events.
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
      const run = runOf(step);
      if (run.ok && !run.tests && run.command && last?.kind === kind && last.ok &&
          last.steps[0].tool === step.tool && !step.arguments.command.includes("…") &&
          JSON.stringify(last.steps[0].arguments) === JSON.stringify(step.arguments)) last.steps.push(step);
      else rows.push({ kind, status: step.status, steps: [step], ...run });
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

// Summarise evidence from the latest revision only.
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
      if (r.writes) lastEdit = i;
      if (r.tests) {
        tests = { ok: r.failed ? false : r.ok || null, command: r.command, error: r.error };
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
    return r.tests ? { key: "wk.now.tests", vars: {} } : r.writes ? { key: "wk.shell", vars: {} }
      : { key: "wk.now.run", vars: { what: r.command.slice(0, 60) } };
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
  if (end.tests) parts.push({ key: end.tests.stale ? "wk.end.tests.stale" : end.tests.ok === null ?
    "wk.tests.unknown" : end.tests.ok ? "wk.sum.tests.ok" : "wk.sum.tests.ko", vars: {} });
  if (end.check === "verified") parts.push({ key: "wk.sum.verified", vars: {} });
  else if (end.check === "issues") parts.push({ key: "wk.sum.issues", vars: {} });
  else if (["incomplete", "display"].includes(end.check) || (end.check === "stale" && !end.tests?.stale))
    parts.push({ key: `wk.end.${end.check}`, vars: {} });
  return parts;
}
