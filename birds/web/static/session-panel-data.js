// Session (env-DECISION.md § 5): merge /api/session/state with browser events, never with model text.

import { bgOf } from "./terminal-data.js";
import { tr } from "./session-panel-i18n.js";

export const ORDER = ["environment", "context", "connectors", "outputs", "changes", "tasks"];
// Where the panel stands. Beside an open canvas it never covers the preview: with room for three columns (the chat
// keeps 420 px, the canvas 480, the rail 320) it is a rail after the canvas; with less, a drawer over the chat.
export const SHARE_MIN = 1220;
/** "sheet" | "drawer" | "rail" from the window ({phone, wide}), the canvas beside the chat, and the px right of the sidebar. */
export function panelMode({ phone = false, wide = false, canvas = false, room = 0 } = {}) {
  if (phone) return "sheet";
  if (!wide) return "drawer";
  return !canvas || room >= SHARE_MIN ? "rail" : "drawer";
}
/** Opens by itself: Bird works on a project, a wide window, no canvas open, once per conversation, never after a « × ». */
export const opensByItself = ({ run = false, mode = "", canvasOpen = false, already = false, quiet = false } = {}) =>
  !!run && mode === "rail" && !canvasOpen && !already && !quiet;
/** The canvas has just opened: a panel that opened by itself steps aside; one the person opened stays. */
export const closesForCanvas = ({ open = false, byAuto = false, canvasWas = false, canvasNow = false } = {}) =>
  open && byAuto && canvasNow && !canvasWas;
export const SHOWN_OUTPUTS = 5; // newest first; the rest behind « Afficher les fichiers précédents »
const TOKEN = /^cp_[0-9a-f]{32}$/;
const BG_ID = /^b[0-9a-f]{8}$/;
const READ_TOOLS = new Set(["project_read", "read_file"]);
const WORKING = new Set(["running", "slice", "confirm"]);

const str = (v, n = 200) => (typeof v === "string" ? v.replace(/\s+/g, " ").trim().slice(0, n) : "");
const int = (v) => (Number.isFinite(Number(v)) ? Math.max(0, Math.round(Number(v))) : 0);

// ------------------------------------------------------------------ small formats

/** The one predicate the chip's dot and the rows' spinners share. */
export const isRunning = (task) => !!task && task.status === "running";

/** « 42 s », « 12 min », « 1 h 05 min » (elapsed time of a task, from milliseconds). */
export function fmtElapsed(ms, lang) {
  const s = Math.max(0, Math.floor((Number(ms) || 0) / 1000));
  if (s < 60) return tr(lang, "t.s", { n: s });
  if (s < 3600) return tr(lang, "t.min", { n: Math.floor(s / 60) });
  return tr(lang, "t.h", { h: Math.floor(s / 3600), m: String(Math.floor((s % 3600) / 60)).padStart(2, "0") });
}

/** « à l'instant », « il y a 2 min »… from two times in milliseconds; "" without a real date. */
export function fmtAgo(at, now, lang) {
  if (!(Number(at) > 1e11)) return ""; // not a date (an older turn kept its rank instead)
  const s = Math.max(0, (now - at) / 1000);
  if (s < 60) return tr(lang, "ago.now");
  if (s < 3600) return tr(lang, "ago.min", { n: Math.floor(s / 60) });
  if (s < 86400) return tr(lang, "ago.h", { n: Math.floor(s / 3600) });
  return tr(lang, "ago.d", { n: Math.floor(s / 86400) });
}

/** A long path keeps its start and its end (« src/compo…/Menu.tsx »): the file's name is what a person looks for. */
export function midTruncate(text, max = 34) {
  const s = String(text ?? "");
  if (s.length <= max) return s;
  const tail = Math.ceil((max - 1) * 0.55);
  return `${s.slice(0, max - 1 - tail)}…${s.slice(-tail)}`;
}

const MINUS = "−";
/** « +40 −2 » (a real minus sign; the row keeps it on one line). */
export const fmtDiff = (add, del) => `+${int(add)} ${MINUS}${int(del)}`;

// ------------------------------------------------------------------ what the page holds

/** The code project of the conversation: the open canvas artifact's, else another artifact's, else the connected
 *  repository (repo-picker.js). {id, name, branch, github} or null. */
export function projectOf(conv) {
  const list = conv?.canvas?.list && typeof conv.canvas.list === "object" ? conv.canvas.list : {};
  const arts = Object.values(list).filter((a) => a?.project && TOKEN.test(String(a.project.id || "")));
  const a = arts.find((x) => x.aid === conv?.canvas?.active) || arts.at(-1);
  if (a) return { id: a.project.id, name: str(a.project.name, 80), branch: str(a.project.branch, 100), github: "", head: str(a.project.head, 40) };
  const r = conv?.repo;
  if (r && typeof r === "object" && TOKEN.test(String(r.id || "")))
    return { id: r.id, name: str(r.name, 80), branch: str(r.branch, 100), github: str(r.full, 140), head: "" };
  return null;
}

/** The window of the model that answered ``turn`` (what /api/health says its engine serves), or 0 when unknown. */
export function windowOf(health, modelId) {
  const models = Array.isArray(health?.models) ? health.models : [];
  const m = models.find((x) => x && x.id === modelId) || models.find((x) => x && x.default) || null;
  return int(m?.capabilities?.context_tokens);
}

/** Prefer usage.context. With tools the aggregate prompt count gives a mean per generation.
 *  An unmetered answer still has documents and reads. */
export function contextOf(conv, health) {
  const turns = Array.isArray(conv?.turns) ? conv.turns : [];
  const last = [...turns].reverse().find((x) => x?.role === "assistant" && x.usage && !x.copied && !x.shared);
  if (!last) return null;
  const u = last.usage;
  const exact = u.context && int(u.context.window) ? u.context : null;
  const window = exact ? int(exact.window) : windowOf(health, last.model || u.model_id);
  const calls = int(u.tool_calls) + 1;
  const used = exact ? int(exact.used) : int(u.prompt_tokens) / calls;
  const pct = window && used ? Math.min(100, Math.round((used / window) * 100)) : null;
  const reads = new Map();
  for (const turn of turns)
    for (const s of turn?.steps || []) {
      const path = READ_TOOLS.has(s?.tool) && s.status === "done" ? str(s.arguments?.path, 300) : "";
      if (path) reads.set(path, (reads.get(path) || 0) + 1);
    }
  const documents = [];
  for (const a of [...(conv.attachments || []), ...turns.flatMap((x) => x?.attachments || [])]) {
    const name = str(a?.name, 160);
    if (name && !a.lost && !documents.includes(name)) documents.push(name);
  }
  return {
    used_pct: pct,
    estimated: pct !== null && !exact && (calls > 1 || u.tokens_kind !== "counted"),
    reads: [...reads].map(([path, count]) => ({ path, count })).sort((a, b) => b.count - a.count || a.path.localeCompare(b.path)),
    documents,
    summarised: int(u.history?.dropped_turns) > 0,
  };
}

const KIND = { deck: "deck", doc: "document", sheet: "sheet", code: "code", page: "page", slides: "deck", document: "document" };

/** Block 4: what the conversation made, newest first — the canvas's artefacts (with their version), the drafted
 *  mails, the other files. A file shown by a canvas card is listed once, as the canvas (as « Livrables » did). */
export function outputsOf(conv) {
  if (!conv) return [];
  const turns = Array.isArray(conv.turns) ? conv.turns : [];
  const inCanvas = new Set(turns.flatMap((x) => x?.answer?.canvas?.files || []));
  const out = [];
  for (const a of Object.values(conv.canvas?.list || {})) {
    const last = a?.versions?.at?.(-1);
    if (!last) continue;
    const doc = a.versions[a.cur]?.doc || last.doc;
    out.push({ id: `c:${a.aid}`, type: "canvas", aid: String(a.aid), kind: KIND[a.kind] || "file", name: str(doc?.title, 120),
      version: a.versions.length, at: Number(last.at) || 0 }); // prettier-ignore
  }
  turns.forEach((turn, i) => {
    if (turn?.role !== "assistant") return;
    const mail = turn.answer?.draft_email;
    if (mail?.subject) out.push({ id: `m:${turn.id}`, type: "mail", kind: "mail", name: str(String(mail.subject), 120), turn: turn.id, at: Number(turn.ts) || i });
    for (const f of turn.files || []) {
      const name = str(f?.name, 160);
      if (!name || inCanvas.has(name)) continue;
      const kind = f.preview?.kind || (/\.pptx$/i.test(name) ? "deck" : /\.docx$/i.test(name) ? "document" : /\.(xlsx|xlsm|xls|csv)$/i.test(name) ? "sheet" : "file");
      out.push({ id: `f:${turn.id}:${name}`, type: "file", kind: KIND[kind] || "file", name: str(f.preview?.title, 120) || name,
        size: int(f.size) || null, turn: turn.id, at: Number(turn.ts) || i }); // prettier-ignore
    }
  });
  return out.sort((x, y) => (y.at || 0) - (x.at || 0));
}

const cardsOf = (turn) => [
  ...(turn?.answer?.widgets || []),
  ...(turn?.widgets || []),
  ...(turn?.steps || []).map((s) => (s?.info?.widget ? { ...s.info.widget, step: s.index } : null)),
];

/** Block 6: the commands Bird started in the background (the console cards that carry ``bg``), with the state the
 *  harness read from the runner (terminal-data.js bgOf). A task of a turn that ended is stopped: none outlives
 *  its turn today. Newest first, the running ones on top. */
export function tasksOf(conv, now = Date.now()) {
  const out = new Map();
  for (const turn of conv?.turns || []) {
    if (turn?.role !== "assistant") continue;
    for (const w of cardsOf(turn)) {
      if (!w || w.type !== "terminal" || !BG_ID.test(String(w.bg?.id || ""))) continue;
      const b = bgOf(w, turn);
      if (!b) continue;
      const step = (turn.steps || []).find((s) => s.index === w.step);
      const command = str(w.code || step?.arguments?.command, 200);
      const started = Number(step?.at) || Number(w.at) || 0;
      const failed = b.status === "done" && Number.isInteger(b.exit) && b.exit !== 0;
      out.set(b.id, {
        id: b.id,
        name: str(command.split(/\s*(?:&&|\|\||;)\s*/).at(-1), 60) || b.id,
        command,
        status: failed ? "failed" : b.status,
        exit_code: b.exit,
        ms: isRunningStatus(b.status) && started ? Math.max(0, now - started) : b.ms,
        started_at: started || null,
        turn: turn.id,
      });
    }
  }
  return [...out.values()].reverse().sort((a, b) => Number(isRunning(b)) - Number(isRunning(a)));
}
const isRunningStatus = (s) => s === "running";

/** Bird's work in progress on a project or on its remote computer, in the turn that runs: {turn, step} or null.
 *  A plain answer being written is not a run (live turn of 11/12/2026: the chip flashed « Calcul » during an
 *  ordinary answer when any running turn counted). */
export function runOf(conv) {
  const turn = [...(conv?.turns || [])].reverse().find((x) => x?.role === "assistant" && WORKING.has(x.status));
  if (!turn) return null;
  const steps = turn.steps || [];
  const works = !!turn.workStep || !!turn.steerRun || steps.some((s) => s?.info?.project || (s?.info?.runner && !s.info.internal));
  return works ? { turn: turn.id, step: int(turn.workStep?.n) || steps.length || 0 } : null;
}

/** Whether a runner ever ran something in this conversation (the environment block then has something to say). */
export const ranSomething = (conv) =>
  (conv?.turns || []).some((x) => (x?.steps || []).some((s) => s?.info?.runner && !s.info.internal));

/** Everything the page holds, in one object (``view``'s second argument). ``connectors``: [{id, name, state}]. */
export function pageOf(conv, { health = null, connectors = [], now = Date.now(), lang = "fr" } = {}) {
  return {
    lang: lang === "en" ? "en" : "fr",
    now,
    project: projectOf(conv),
    context: contextOf(conv, health),
    outputs: outputsOf(conv),
    tasks: tasksOf(conv, now),
    run: runOf(conv),
    ran: ranSomething(conv),
    connectors: (Array.isArray(connectors) ? connectors : [])
      .map((c) => ({ id: str(c?.id, 80), name: str(c?.name || c?.label, 60), state: c?.state === "signin" ? "signin" : "connected" }))
      .filter((c) => c.name),
  };
}

// ------------------------------------------------------------------ the snapshot (server blocks)

/** A new snapshot over the one held: a block answered ``{etag, same: true}`` keeps the block already here. */
export function mergeSnapshot(prev, next) {
  if (!next || typeof next !== "object") return prev || null;
  const out = { v: next.v, generated_at: next.generated_at };
  for (const name of ["environment", "changes", "tasks", "outputs", "connectors"]) {
    const b = next[name];
    if (!b) continue;
    if (b.same === true) {
      if (prev?.[name] && prev[name].etag === b.etag) out[name] = prev[name];
    } else out[name] = b;
  }
  return out;
}

/** The etags of the blocks held, for the next request's ``have``. */
export const haveOf = (snap) =>
  Object.fromEntries(Object.entries(snap || {}).filter(([, b]) => b && typeof b === "object" && typeof b.etag === "string").map(([k, b]) => [k, b.etag]));

// ------------------------------------------------------------------ the view

// Each line is a host, never a URL. Never reduce a path, wildcard or subdomain to a wider permission.
export function webHosts(text, max = 8) {
  const hosts = [...new Set(text.split(/[,;\n]+/).map((s) => s.trim().toLowerCase()).filter(Boolean))];
  if (!hosts.length) return { error: "empty" };
  if (hosts.length > max) return { error: "limit" };
  for (const host of hosts) {
    const labels = host.split(".");
    if (host.length > 253 || labels.length < 2 || labels.some((s) => !/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(s))
        || /^\d+$/.test(labels.at(-1)) || labels.every((s) => /^(?:\d+|0x[\da-f]+)$/.test(s))
        || /\.(?:local|localhost|internal|lan|home|corp|intranet|home\.arpa|test|invalid|example|onion)$/.test(host)) {
      return { error: "invalid" };
    }
  }
  return { hosts };
}

export function webPolicy(raw) {
  if (!raw || !["off", "ask", "hosts"].includes(raw.mode) || !Array.isArray(raw.hosts)) return null;
  const max = raw.max_hosts;
  if (!Number.isInteger(max) || max < 1 || max > 8 || raw.hosts.length > max) return null;
  if (raw.mode === "hosts") {
    if (raw.hosts.some((s) => typeof s !== "string" || /[,;\n]/.test(s))) return null;
    const { hosts } = webHosts(raw.hosts.join("\n"), max);
    if (!hosts || hosts.length !== raw.hosts.length) return null;
    return { mode: raw.mode, hosts, max_hosts: max };
  }
  return { mode: raw.mode, hosts: [], max_hosts: max };
}

function environmentBlock(env, page) {
  const L = page.lang;
  if (!env) return null;
  if (!page.project && !page.ran && !page.tasks.length && !page.run) return null; // a plain chat: nothing ran
  const state = ["ready", "unavailable", "not_configured", "none"].includes(env.state) ? env.state : "unknown";
  const net = env.network || {};
  const level = ["none", "packages", "hosts"].includes(net.level) ? net.level : "none";
  const access = level === "none" && net.declared === "open" ? "open" : level;
  // Only the server can offer project settings. They apply to the next Atelier job, even when the VM is asleep.
  const web = page.project && env.mode === "online" ? webPolicy(env.public_web) : null;
  const isolated = !web && access === "none" && env.kind === "dedicated" && env.mode === "online" && state === "ready" && !env.fallback;
  const network = tr(L, `env.net.${isolated ? "atelier" : access}`, { n: (net.hosts || []).length });
  const p = env.project || (page.project ? { name: page.project.name, github: page.project.github || null, branch: page.project.branch, unpublished_versions: null } : null);
  const tools = (env.tools || []).map((k) => tr(L, `env.tool.${k}`)).filter((s) => !s.startsWith("env.tool."));
  const rows = [];
  if (state !== "not_configured") rows.push({ kind: "place", text: str(env.place, 120) }); // no computer: no place to describe
  if (env.mode === "local") rows.push({ kind: "note", text: tr(L, "env.mode.local") });
  if (env.fallback) rows.push({ kind: "warn", text: tr(L, "env.fallback") });
  if (state === "not_configured") rows.push({ kind: "warn", text: tr(L, "env.not_configured") });
  if (state === "unavailable") rows.push({ kind: "warn", text: tr(L, "env.unavailable"), retry: true });
  if (p) rows.push({ kind: "pair", icon: p.github ? "github" : "folder", label: tr(L, "env.project"), value: str(p.github || p.name, 140) });
  if (p?.branch)
    rows.push({ kind: "pair", icon: "branch", label: tr(L, "env.branch"), value: str(p.branch, 100), mono: true,
      extra: int(p.unpublished_versions) ? tr(L, "env.unpublished", { n: int(p.unpublished_versions) }) : "" }); // prettier-ignore
  rows.push({ kind: "pair", icon: access === "none" ? "nonet" : "net", label: tr(L, web ? "web.terminal" : "env.network"), value: network, wrap: true,
    hosts: level === "hosts" ? (net.hosts || []).map((x) => str(x, 253)) : [] }); // prettier-ignore
  if (web) rows.push({ kind: "web", policy: web, value: tr(L, "web." + web.mode, { n: web.hosts.length }),
    pending: env.fallback || state !== "ready" || env.kind !== "dedicated" ? tr(L, "web.next") : "" });
  if (tools.length && state === "ready") rows.push({ kind: "pair", icon: "tools", label: tr(L, "env.tools"), value: tools.join(", "), wrap: true });
  if (env.kind === "dedicated" && int(env.limits?.idle_min)) rows.push({ kind: "note", text: tr(L, "env.idle", { n: int(env.limits.idle_min) }) });
  if (env.kind !== "secure") rows.push({ kind: "note", icon: "key", text: tr(L, "env.keys") });
  return { id: "environment", title: tr(L, "b.environment"), summary: `${str(env.name, 40)} · ${tr(L, `env.state.${state}`)}`,
    state, tone: state === "ready" ? "ok" : state === "none" ? "idle" : "warn", rows }; // prettier-ignore
}

function contextBlock(page) {
  const L = page.lang;
  const c = page.context;
  if (!c) return null; // hidden until the first answer
  const pct = c.used_pct;
  const n = pct === 0 ? "< 1" : pct;
  const approx = c.estimated && pct > 0;
  const head = pct === null ? tr(L, "ctx.unknown") : tr(L, approx ? "ctx.used.est" : "ctx.used", { n });
  return { id: "context", title: tr(L, "b.context"), summary: pct === null ? "" : `${approx ? "≈ " : ""}${tr(L, "ctx.pct", { n })}`,
    pct, estimated: !!c.estimated, head, bar: pct === null ? "" : tr(L, "ctx.bar", { n }),
    documents: c.documents, reads: c.reads, summarised: c.summarised ? tr(L, "ctx.summarised") : "" }; // prettier-ignore
}

function connectorsBlock(page) {
  const L = page.lang;
  if (!page.connectors.length) return null; // hidden when the person has none
  const n = page.connectors.filter((c) => c.state === "connected").length;
  return { id: "connectors", title: tr(L, "b.connectors"), summary: tr(L, "cn.n", { n }),
    rows: page.connectors.map((c) => ({ ...c, word: tr(L, c.state === "signin" ? "cn.signin" : "cn.connected") })), foot: tr(L, "cn.foot") }; // prettier-ignore
}

function outputsBlock(page) {
  const L = page.lang;
  const all = page.outputs;
  if (!all.length) return null;
  const rows = all.map((o) => {
    const name = o.name || tr(L, `out.kind.${o.kind}`);
    const meta = [o.version > 1 || o.type === "canvas" ? tr(L, "out.version", { n: o.version || 1 }) : "", fmtAgo(o.at, page.now, L),
      o.type !== "file" ? tr(L, "out.device") : ""].filter(Boolean).join(" · "); // prettier-ignore
    return { ...o, name, label: tr(L, `out.kind.${o.kind}`), meta, goto: tr(L, "out.goto", { name }) };
  });
  return { id: "outputs", title: tr(L, "b.outputs"), summary: tr(L, "out.n", { n: all.length }), rows: rows.slice(0, SHOWN_OUTPUTS),
    earlier: rows.slice(SHOWN_OUTPUTS), earlierLabel: all.length > SHOWN_OUTPUTS ? tr(L, "out.earlier", { n: all.length - SHOWN_OUTPUTS }) : "",
    all: tr(L, "out.all") }; // prettier-ignore
}

function changesBlock(changes, page) {
  const L = page.lang;
  if (!changes || !Array.isArray(changes.units) || !changes.units.length) return null; // hidden until the first version
  const stat = (u) => (u.add === null || u.add === undefined ? null : { text: fmtDiff(u.add, u.del), add: int(u.add), del: int(u.del),
    said: tr(L, "ch.stat", { add: int(u.add), del: int(u.del) }) }); // prettier-ignore
  const rows = [];
  let headline = null;
  for (const u of changes.units) {
    if (u.kind === "unpublished") {
      const known = u.versions !== null && u.versions !== undefined;
      rows.push({ kind: "unpublished", title: tr(L, known ? "ch.unpublished" : "ch.unpublished.unknown"),
        meta: known ? [tr(L, "ch.versions", { n: int(u.versions) }), tr(L, "ch.files", { n: int(u.files) })].join(" · ") : "", stat: stat(u), tone: "warn" }); // prettier-ignore
      headline ||= stat(u);
    } else if (u.kind === "last") {
      rows.push({ kind: "last", title: tr(L, "ch.last"), meta: [str(u.subject, 160), fmtAgo(Date.parse(u.at), page.now, L)].filter(Boolean).join(" · "),
        short: str(u.short, 7), stat: stat(u) }); // prettier-ignore
    } else if (u.kind === "project") {
      rows.push({ kind: "project", title: tr(L, u.more ? "ch.project.more" : "ch.project", { n: int(u.versions) }),
        meta: [tr(L, "ch.versions", { n: int(u.versions) }), tr(L, "ch.files", { n: int(u.files) })].join(" · "), stat: stat(u) }); // prettier-ignore
    }
  }
  headline ||= rows.find((r) => r.kind === "project")?.stat || rows.find((r) => r.kind === "last")?.stat || null;
  const pub = changes.published;
  const published = pub
    ? { repo: str(pub.repo, 140), branch: str(pub.branch, 100), word: tr(L, pub.in_sync ? "ch.in_sync" : "ch.behind"), in_sync: !!pub.in_sync,
        title: tr(L, "ch.published"), url: /^https:\/\/github\.com\//.test(String(pub.url || "")) ? String(pub.url) : "", link: tr(L, "ch.github"),
        ago: fmtAgo(Date.parse(pub.at), page.now, L) } // prettier-ignore
    : null;
  return { id: "changes", title: tr(L, "b.changes"), summary: headline ? headline.text : tr(L, "ch.versions", { n: int(changes.versions) }),
    stat: headline, rows, published, local: published ? "" : tr(L, "ch.local") }; // prettier-ignore
}

function tasksBlock(page) {
  const L = page.lang;
  if (!page.tasks.length && !page.run) return null;
  const word = (t) =>
    t.status === "done" ? (Number.isInteger(t.exit_code) ? tr(L, "tk.status.done", { code: t.exit_code }) : tr(L, "tk.status.done.plain"))
      : t.status === "failed" ? tr(L, "tk.status.failed", { code: t.exit_code })
        : tr(L, `tk.status.${["running", "stopped", "timed_out"].includes(t.status) ? t.status : "stopped"}`); // prettier-ignore
  const rows = page.tasks.map((t) => ({ ...t, word: word(t), running: isRunning(t), elapsed: t.ms === null || t.ms === undefined ? "" : fmtElapsed(t.ms, L),
    stopLabel: tr(L, "tk.stop.task", { name: t.name }) })); // prettier-ignore
  const running = rows.filter((r) => r.running);
  const finished = rows.filter((r) => !r.running);
  const run = page.run ? { text: page.run.step ? tr(L, "tk.run.step", { n: page.run.step }) : tr(L, "tk.run"), stop: tr(L, "tk.stop"), stopLabel: tr(L, "tk.stop.run") } : null;
  return { id: "tasks", title: tr(L, "b.tasks"), summary: running.length || run ? tr(L, "tk.n", { n: running.length + (run && !running.length ? 1 : 0) }) : tr(L, "tk.none_running", { n: finished.length }),
    run, running, finished, finishedLabel: finished.length ? tr(L, "tk.finished", { n: finished.length }) : "", note: running.length ? tr(L, "tk.stop.note") : "",
    live: running.length > 0 || !!run }; // prettier-ignore
}

/** What the panel draws: {show, chip, blocks}. ``show`` false in a plain chat (no project, no output, no task, no
 *  run): the chip is then absent. A block with nothing in it is not in ``blocks``. */
export function view(snapshot, page) {
  const L = page.lang;
  const show = !!(page.project || page.outputs.length || page.tasks.length || page.run || page.ran);
  const made = { environment: environmentBlock(snapshot?.environment, page), context: contextBlock(page), connectors: connectorsBlock(page),
    outputs: outputsBlock(page), changes: changesBlock(snapshot?.changes, page), tasks: tasksBlock(page) }; // prettier-ignore
  const blocks = show ? ORDER.map((id) => made[id]).filter(Boolean) : [];
  const running = page.tasks.filter(isRunning).length;
  // at most one live fact, in this order: the tasks, the changes, the outputs
  const fact = running ? tr(L, "chip.tasks", { n: running }) : made.changes?.stat ? made.changes.stat.text : page.outputs.length ? tr(L, "chip.outputs", { n: page.outputs.length }) : "";
  const short = running ? String(running) : made.changes?.stat ? made.changes.stat.text : page.outputs.length ? String(page.outputs.length) : "";
  const env = made.environment;
  const dot = running || page.run ? "running" : env?.tone === "warn" ? "warn" : "idle";
  return { show, blocks, chip: { label: tr(L, "chip"), fact, short, dot, name: [tr(L, "chip.open"), fact, env?.summary].filter(Boolean).join(" · ") } };
}
