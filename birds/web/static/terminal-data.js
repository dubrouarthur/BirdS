// The console of Bird's remote computer (terminal.js), its rules: which steps of a turn are runs on Bird Runner,
// the command line shown for each, the runs of one answer in the order they were launched, and how a program's
// output is cleaned before it is shown. No DOM and no i18n here, so node can test them (tests/js/terminal.test.mjs).
// Nothing is invented: a command is the code or the arguments the harness really sent (the step's own event), an
// output is the runner's.

/** The tools that run on Bird Runner, and the word shown after the prompt. */
export const RUN_BIN = { run_python: "python", file_job: "bird-job", run_command: "sh", project_run: "sh",
  // the Atelier machine's tools (birds/workshop/agent_tools.py): its shell under Qwen Code's name, a page captured,
  // a document converted, each a real command on the project's machine
  run_shell_command: "sh", screenshot_page: "sh", convert_document: "sh" };

export const LIVE_KEEP = 6000; // characters of a running program's output kept in the page (its end)

const CSI = /\x1b\[[0-?]*[ -/]*[@-~]/g; // colours, cursor moves
const OSC = /\x1b[\]PX^_][^\x07\x1b]*(?:\x07|\x1b\\)?/g; // window titles, links, device strings
const ESC = /\x1b[ -/]*[0-~]?/g; // any escape left
// control characters (tab and line feed stay), and the marks that turn the reading direction of a line around
const CTRL = /[\x00-\x08\x0b-\x1f\x7f\u0080-\u009f‪-‮⁦-⁩]/g;

/** A program's output as text to show: escape sequences removed (never interpreted), a line rewritten in place
 *  (« \r », a progress bar) kept as its last state, no control character left. */
export function stripAnsi(text) {
  const s = String(text ?? "")
    .replace(/\x1b(?:\[[0-?]*[ -/]*)?$/, "") // a sequence cut in two at the end: its rest comes with the next piece
    .replace(OSC, "")
    .replace(CSI, "")
    .replace(ESC, "")
    .replace(/\r\n/g, "\n");
  return (s.includes("\r") ? s.split("\n").map(lastState).join("\n") : s).replace(CTRL, "");
}
function lastState(line) {
  const parts = line.split("\r").filter((p) => p !== "");
  return parts.length ? parts[parts.length - 1] : "";
}

/** A step of the turn that Bird Runner ran (the harness marks it: info.runner), not a call the harness turned down. */
export const isRunStep = (s) =>
  !!s && !s.agent && !!RUN_BIN[s.tool] && !!s.info && !!s.info.runner && !s.info.internal;

const word = (v) => {
  const s = String(v).replace(/\s+/g, " ").trim().slice(0, 60);
  return /^[\w./:@%+,=-]+$/.test(s) ? s : `'${s.replace(/'/g, "’")}'`;
};

/** What Bird launched, as a console would show it: {bin, argv, code}. A file job is its name and its settings
 *  (« bird-job pdf_to_images --format jpg »); Python is the program itself; a console command is its line. */
export function commandOf(tool, args) {
  const a = args && typeof args === "object" ? args : {};
  // a console command is its own line after the prompt, exactly as Bird typed it; one that goes on over several lines
  // (a heredoc that writes a project's file) shows its first line there and the rest as a program under it (v5)
  if (tool === "screenshot_page") {
    const width = Number.isInteger(a.width) ? ` --width ${a.width}` : "";
    return { bin: RUN_BIN.run_command, argv: "", code: "", line: `bird-shot ${word(a.url || a.path || "")}${width}` };
  }
  if (tool === "convert_document") {
    return { bin: RUN_BIN.run_command, argv: "", code: "", line: `bird-convert ${word(a.source ?? "")} ${word(a.output ?? "")}` };
  }
  if (tool === "run_command" || tool === "project_run" || tool === "run_shell_command") {
    const full = String(a.command ?? "").trim();
    const at = full.indexOf("\n");
    return at < 0
      ? { bin: RUN_BIN.run_command, argv: "", code: "", line: full }
      : { bin: RUN_BIN.run_command, argv: "", code: full.slice(at + 1), line: full.slice(0, at).trimEnd(), full };
  }
  if (tool !== "file_job") return { bin: RUN_BIN.run_python, argv: "", code: String(a.code ?? "") };
  const params = a.params && typeof a.params === "object" && !Array.isArray(a.params)
    ? a.params
    : Object.fromEntries(Object.entries(a).filter(([k]) => k !== "job" && k !== "params"));
  const flags = [];
  for (const [k, v] of Object.entries(params).slice(0, 8)) {
    if (v === null || v === undefined || v === "" || v === false || (typeof v === "object" && !Array.isArray(v))) continue;
    const name = `--${String(k).replace(/[^\w]+/g, "-").replace(/_/g, "-").slice(0, 24)}`;
    flags.push(v === true ? name : `${name} ${word(Array.isArray(v) ? v.join(",") : v)}`);
  }
  return { bin: RUN_BIN.file_job, argv: [word(a.job ?? ""), ...flags].join(" "), code: "" };
}

const isCard = (w) => !!w && w.type === "terminal";
const stepOf = (turn, index) => (turn?.steps || []).find((s) => s.index === index);

/** The runs of the turn that have no card in ``list`` yet, as cards of their own: a run in progress (``live``:
 *  "running"), one stopped by the person ("stopped"), one that never gave a result ("failed", with the harness's
 *  sentence), or the card the harness left on a step it then refused (a run stopped at the time limit). */
export function pendingRuns(turn, list = []) {
  const cards = (list || []).filter(isCard);
  const shown = new Set(cards.map((w) => w.step).filter((n) => Number.isInteger(n)));
  const down = (list || []).some((w) => w && w.type === "unavailable" && !!RUN_BIN[w.tool]);
  const out = [];
  for (const s of (turn?.steps || []).filter(isRunStep)) {
    if (shown.has(s.index)) continue;
    const base = { type: "terminal", v: 2, step: s.index };
    const left = s.info.widget && s.info.widget.type === "terminal" ? s.info.widget : null;
    if (s.status === "running")
      out.push({ ...base, live: turn.status === "running" || turn.status === "slice" ? "running" : "stopped", at: s.at || null });
    else if (s.status === "stopped") out.push({ ...base, live: "stopped" });
    else if (s.status === "error") {
      // the remote computer did not answer and the answer says so in its own calm card (« Réessayer »): one card
      if (!left && down) continue;
      out.push(left ? { ...left, step: s.index } : { ...base, live: "failed", note: String(s.summary || "").slice(0, 300) });
    }
    else if (s.status === "done" && left && !turn.answer) out.push({ ...left, step: s.index });
  }
  // the answer's cards carry no step number: they are the runs that ended well, in order; a card of this list is
  // not one more run
  if (cards.some((w) => !Number.isInteger(w.step))) return out.filter((w) => w.live || stepOf(turn, w.step)?.status === "error");
  return out;
}

/** The runs of one answer in the order Bird launched them, each with its command line: [{card, cmd, step}].
 *  ``cards``: the « terminal » cards of the answer and the pending ones (pendingRuns). */
export function sessionRuns(turn, cards) {
  let list = (cards || []).filter(isCard);
  const numbered = (w) => Number.isInteger(w.step);
  if (!list.every(numbered)) {
    // the answer's own cards: the n-th is the n-th run that ended well (when the counts agree; else left unnumbered)
    const done = (turn?.steps || []).filter((s) => isRunStep(s) && s.status === "done");
    const plain = list.filter((w) => !numbered(w));
    const nth = (w) => (Number.isInteger(w.run) && w.run >= 0 && w.run < done.length ? done[w.run].index : null);
    if (plain.every((w) => nth(w) !== null) && new Set(plain.map(nth)).size === plain.length) {
      // the server says which run each card is (« run »: its rank among the runs that ended, widgets.py): right even
      // when a card of the answer was left out (two runs that printed the same, a card over the size limit)
      list = list.map((w) => (numbered(w) ? w : { ...w, step: nth(w) }));
    } else if (done.length === plain.length) {
      let i = 0;
      list = list.map((w) => (numbered(w) ? w : { ...w, step: done[i++].index }));
    }
  }
  if (list.every(numbered)) list = [...list].sort((a, b) => a.step - b.step);
  return list.map((card) => {
    const step = numbered(card) ? stepOf(turn, card.step) : null;
    const cmd =
      step && isRunStep(step)
        ? commandOf(step.tool, step.arguments)
        : card.lang === "sh"
          ? commandOf("run_command", { command: card.code })
          : commandOf("run_python", { code: card.code });
    // the program a file job ran is the harness's own: kept, folded, under the job's command
    if (!cmd.code && card.code && cmd.bin !== RUN_BIN.run_command) cmd.code = String(card.code);
    return { card, cmd, step: step || null, folded: cmd.bin !== RUN_BIN.run_python };
  });
}

const BG_STATES = new Set(["running", "done", "stopped", "timed_out"]);

/** A command Bird started in the background (Bird Runner v8: the card's ``bg``), with its latest state: the turn's
 *  « bg_task » events (turn.bg[id], sent by the harness from the runner) over the card's own. A turn that ended
 *  with no later state stopped it (no task outlives its turn). {id, status, exit, out, ms} or null. */
export function bgOf(w, turn) {
  if (!w || !w.bg || typeof w.bg.id !== "string" || !/^b[0-9a-f]{8}$/.test(w.bg.id)) return null;
  const live = turn && turn.bg && typeof turn.bg === "object" ? turn.bg[w.bg.id] : null;
  let status = BG_STATES.has(live?.status) ? live.status : BG_STATES.has(w.bg.status) ? w.bg.status : "running";
  const working = !turn || turn.status === "running" || turn.status === "slice" || turn.status === "confirm";
  if (status === "running" && !working) status = "stopped";
  const exit = Number.isInteger(live?.exit_code) ? live.exit_code : Number.isInteger(w.exit_code) ? w.exit_code : null;
  const out = typeof live?.out === "string" && live.out.length >= String(w.stdout || "").length ? live.out : w.stdout;
  const ms = Number.isFinite(Number(live?.ms)) && live?.ms !== null ? Number(live.ms) : w.ms;
  return { id: w.bg.id, status, exit, out: String(out || ""), ms: Number.isFinite(Number(ms)) ? Number(ms) : null };
}

/** How a run ended, from its card: "running" | "stopped" | "failed" (no result) | "timeout" | "syntax" (not run:
 *  the harness found a syntax error before sending it) | "error" | "ok"; a background task: "bg" while it runs,
 *  "bgstopped" once stopped, else as a run. */
export function runState(w, turn) {
  const bg = bgOf(w, turn);
  if (bg) {
    if (bg.status === "running") return "bg";
    if (bg.status === "stopped") return "bgstopped";
    if (bg.status === "timed_out") return "timeout";
    return bg.exit ? "error" : "ok";
  }
  if (w.live) return w.live;
  if (w.timed_out) return "timeout";
  if (w.checked === "syntax") return "syntax";
  return Number(w.exit_code) !== 0 ? "error" : "ok";
}

/** The kinds of failure the harness tells apart (birds/harness/pyfix.py Diag.kind): known ones only. */
export const DIAG_KINDS = new Set([
  "syntax", "import", "name", "file", "key", "attribute", "moved", "type", "value", "index", "zero", "encoding",
  "network", "memory", "recursion", "input", "timeout", "other",
]);

/** The story of a fix, from a run's card (all of it written by the harness from the runs, never by the model):
 *  {diag: {kind, error, line, message} | null, tries: "n of max" while Bird may still fix it, stop: true after the
 *  last allowed failure, fixed: {error, line, lines: [changed lines], diff: [{sign, text}]} on a run that repaired
 *  the one before}. */
export function fixStory(w) {
  const okKind = (d) => d && typeof d === "object" && DIAG_KINDS.has(d.kind);
  const diag = okKind(w?.diag)
    ? { kind: w.diag.kind, error: String(w.diag.error || ""), line: Number.isInteger(w.diag.line) ? w.diag.line : null,
        message: String(w.diag.message || "") }
    : null;
  const fails = Number.isInteger(w?.fails) ? w.fails : 0;
  const max = Number.isInteger(w?.max_fails) ? w.max_fails : 0;
  let fixed = null;
  if (w?.fix && typeof w.fix === "object" && okKind(w.fix.after)) {
    const diff = String(w.fix.diff || "")
      .split("\n")
      .filter((l) => l && !l.startsWith("@@"))
      .slice(0, 40)
      .map((l) => ({ sign: l[0] === "+" ? "+" : l[0] === "-" ? "-" : " ", text: l.slice(1) }));
    fixed = {
      error: String(w.fix.after.error || ""),
      line: Number.isInteger(w.fix.after.line) ? w.fix.after.line : null,
      lines: (Array.isArray(w.fix.lines) ? w.fix.lines : []).filter(Number.isInteger).slice(0, 12),
      diff,
    };
  }
  return { diag, tries: diag && max ? { n: fails, max } : null, stop: !!diag && max > 0 && fails >= max, fixed };
}

/** The end of a long text: its last ``n`` lines, and how many lines it has. */
export function tailLines(text, n) {
  const lines = String(text || "").split("\n");
  return { total: lines.length, tail: lines.slice(-n).join("\n"), head: lines.slice(0, n).join("\n") };
}

/** A running program's output so far with ``more`` added: its end only (LIVE_KEEP), cut at a line when it can. */
export function feed(sofar, more) {
  const s = String(sofar || "") + String(more || "");
  if (s.length <= LIVE_KEEP) return s;
  const cut = s.slice(-LIVE_KEEP);
  const nl = cut.indexOf("\n");
  return nl >= 0 && nl < 400 ? cut.slice(nl + 1) : cut;
}

/** One address per picture, however many times the console is drawn again: ``make(key)`` is called once per key,
 *  and past ``max`` pictures the oldest address is given back (``drop``). A console redrawn at each event of a long
 *  conversation used to create a new blob address every time and release none. */
export function onceEach(make, drop, max = 120) {
  const kept = new Map();
  return (key) => {
    if (kept.has(key)) {
      const v = kept.get(key);
      kept.delete(key); // seen again: the newest
      kept.set(key, v);
      return v;
    }
    const v = make(key);
    if (v === null || v === undefined || v === "") return v;
    kept.set(key, v);
    if (kept.size > max) {
      const [oldest, gone] = kept.entries().next().value;
      kept.delete(oldest);
      drop(gone);
    }
    return v;
  };
}

/** The cards of an answer as the thread shows them: never the console of Bird Runner (owner, 11/12/2026: « pas besoin
 *  d'afficher le runner dans l'UI si on clique pas sur le détail du think ») — it is opened from its step in the
 *  turn's details (runCardOf). The pictures a run drew are a result the person asked for: they stay, as ONE card of
 *  their own (« run_figures », terminal.js renderRunFigures), where the console was. */
export function threadCards(list) {
  const all = Array.isArray(list) ? list : [];
  const runs = all.filter(isCard);
  if (!runs.length) return all;
  const images = runs.flatMap((w) => (Array.isArray(w.images) ? w.images : []));
  const out = [];
  let placed = false;
  for (const w of all) {
    if (!isCard(w)) out.push(w);
    else if (!placed && images.length) {
      out.push({ type: "run_figures", images });
      placed = true;
    }
  }
  return out;
}

/** The console card of one run step of the turn (what its row in the details opens on): the answer's own card, the
 *  card sent when the run ended, or the run in progress (its command at once, its output as it prints). Null for a
 *  step that is not a run, or a run with nothing to show. */
export function runCardOf(turn, index) {
  const step = stepOf(turn, index);
  if (!step || !isRunStep(step)) return null;
  const list = turn?.answer?.widgets?.length ? turn.answer.widgets : turn?.widgets || [];
  const runs = sessionRuns(turn, [...list.filter(isCard), ...pendingRuns(turn, list)]);
  const hit = runs.find((r) => r.card.step === index);
  if (hit) return { ...hit.card, step: index };
  const left = step.info.widget && step.info.widget.type === "terminal" ? step.info.widget : null;
  if (left) return { ...left, step: index };
  if (step.status === "running")
    return { type: "terminal", v: 2, step: index, live: turn.status === "running" || turn.status === "slice" ? "running" : "stopped", at: step.at || null };
  return null;
}
