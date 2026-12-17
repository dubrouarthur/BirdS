// Session (env-DECISION.md § 5): merge /api/session/state with browser events, never with model text.

import { bgOf, isRunStep, runCardOf, sandboxOf } from "./terminal-data.js";
import { STRINGS } from "./i18n.js";
import { tr } from "./session-panel-i18n.js";
import { outputsOf } from "./conversation-data.js";
import { safeUrl } from "./markdown.js";
export { outputsOf };

export const ORDER = ["outputs", "agents", "tasks", "sources", "environment", "changes", "context", "connectors"];
// Room for chat (420), canvas (480), rail (320).
export const SHARE_MIN = 1220;
export function panelMode({ phone = false, wide = false, canvas = false, room = 0 } = {}) {
  if (phone) return "sheet";
  if (!wide) return "drawer";
  return !canvas || room >= SHARE_MIN ? "rail" : "drawer";
}
export const opensByItself = ({ run = false, mode = "", canvasOpen = false, already = false, quiet = false } = {}) =>
  !!run && mode === "rail" && !canvasOpen && !already && !quiet;
export const closesForCanvas = ({ open = false, byAuto = false, canvasWas = false, canvasNow = false } = {}) =>
  open && byAuto && canvasNow && !canvasWas;
export const SHOWN_OUTPUTS = 5; // newest first; the rest behind « Afficher les fichiers précédents »
const TOKEN = /^cp_[0-9a-f]{32}$/;
const BG_ID = /^b[0-9a-f]{8}$/;
const READ_TOOLS = new Set(["project_read", "read_file"]);
const WORKING = new Set(["running", "slice", "confirm"]);

const str = (v, n = 200) => (typeof v === "string" ? v.replace(/\s+/g, " ").trim().slice(0, n) : "");
const int = (v) => (Number.isFinite(Number(v)) ? Math.max(0, Math.round(Number(v))) : 0);

export const isRunning = (task) => !!task && task.status === "running";

export function fmtElapsed(ms, lang) {
  const s = Math.max(0, Math.floor((Number(ms) || 0) / 1000));
  if (s < 60) return tr(lang, "t.s", { n: s });
  if (s < 3600) return tr(lang, "t.min", { n: Math.floor(s / 60) });
  return tr(lang, "t.h", { h: Math.floor(s / 3600), m: String(Math.floor((s % 3600) / 60)).padStart(2, "0") });
}

export function fmtAgo(at, now, lang) {
  if (!(Number(at) > 1e11)) return ""; // not a date (an older turn kept its rank instead)
  const s = Math.max(0, (now - at) / 1000);
  if (s < 60) return tr(lang, "ago.now");
  if (s < 3600) return tr(lang, "ago.min", { n: Math.floor(s / 60) });
  if (s < 86400) return tr(lang, "ago.h", { n: Math.floor(s / 3600) });
  return tr(lang, "ago.d", { n: Math.floor(s / 86400) });
}

export function midTruncate(text, max = 34) {
  const s = String(text ?? "");
  if (s.length <= max) return s;
  const tail = Math.ceil((max - 1) * 0.55);
  return `${s.slice(0, max - 1 - tail)}…${s.slice(-tail)}`;
}

const MINUS = "−";
export const fmtDiff = (add, del) => `+${int(add)} ${MINUS}${int(del)}`;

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

const cardsOf = (turn) => [
  ...(turn?.answer?.widgets || []),
  ...(turn?.widgets || []),
  ...(turn?.steps || []).map((s) => (s?.info?.widget ? { ...s.info.widget, step: s.index } : null)),
];

// Background tasks belong to their turn. Running first, newest first.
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

// Only server tool events in this reply can attest to the agent used.
const atelier = (s) => s?.info?.engine === true;
const classic = (s) => s?.info?.studio?.project === true;
function executionOf(conv) {
  const turn = [...(conv?.turns || [])].reverse().find((x) => x?.role === "assistant");
  if (!turn || turn.copied || turn.shared) return { execution: "" };
  const steps = turn.steps || [];
  const step = steps.findLast(isRunStep);
  const sandbox = step && sandboxOf(step, runCardOf(turn, step.index));
  if (steps.some(atelier)) return { execution: "atelier", sandbox };
  const project = steps.find(classic)?.info.studio;
  if (!project) return { execution: "", sandbox };
  const reason = project.atelier_fallback, n = project.atelier_limit;
  if (reason === "cap") return { sandbox, execution: reason, cap: Number.isInteger(n) && n > 0 && n <= 10 ? n : null };
  return { sandbox, execution: ["confirmation", "untrusted", "unavailable", "fleet"].includes(reason) ? reason : "classic" };
}

// A plain answer being written is not a run.
export function runOf(conv) {
  const turn = [...(conv?.turns || [])].reverse().find((x) => x?.role === "assistant" && WORKING.has(x.status));
  if (!turn || turn.copied || turn.shared) return null;
  const steps = turn.steps || [];
  const works = (turn.canvasLive?.phase === "stream" && conv?.canvas?.list?.[turn.canvasLive.aid]?.draft?.kind === "code") || !!turn.workStep || !!turn.steerRun || steps.some((s) => s?.tool === "check_page" || atelier(s) || classic(s) || s?.info?.project || (s?.info?.runner && !s.info.internal));
  return works ? { turn: turn.id, step: int(turn.workStep?.n) || steps.length || 0 } : null;
}

export const ranSomething = (conv) =>
  (conv?.turns || []).some((x) => (x?.steps || []).some((s) => s?.info?.runner && !s.info.internal));

// Only citations supplied in the answer, newest first. Never fetch a site's icon.
export function sourcesOf(conv) {
  const links = new Map();
  for (const turn of [...(conv?.turns || [])].reverse()) {
    if (turn?.role !== "assistant" || turn.hidden || !Array.isArray(turn.answer?.sources)) continue;
    for (const s of turn.answer.sources) {
      if (s?.kind === "kb" || typeof s?.url !== "string") continue;
      const url = safeUrl(s.url);
      if (!url || links.has(url)) continue;
      const { hostname, username, password } = new URL(url);
      if (!username && !password) links.set(url, { url, host:hostname, title:str(s.title) || hostname });
    }
  }
  return [...links.values()];
}

function activity(conv, lang) {
  const last = conv?.turns?.findLast(t => t?.role === "assistant" && !t.hidden);
  if (!last || last.shared || last.copied) return null;
  const lanes = Array.isArray(last.crew?.lanes) ? last.crew.lanes : [];
  // Match agents.js: checking and packaging are code, not additional agents.
  const rows = lanes.filter(l => l?.status === "done" && !["verificateur","assembleur"].includes(l.role) && str(l.label))
    .map(l => ({ name:str(l.label,80), role:str(l.role,24) }));
  const n = rows.length || (!lanes.length && last.steps?.filter(s => s?.status === "done" && s.tool && !s.info?.internal).length);
  return n ? { id:"agents", title:tr(lang,"b.agents"), rows,
    summary:tr(lang,rows.length ? "agent.done" : "step.done",{n}) } : null;
}

export function pageOf(conv, { health = null, connectors = [], now = Date.now(), lang = "fr" } = {}) {
  return {
    lang: lang === "en" ? "en" : "fr",
    now,
    project: projectOf(conv),
    context: contextOf(conv, health),
    outputs: outputsOf(conv),
    sources: sourcesOf(conv),
    agents: activity(conv, lang),
    tasks: tasksOf(conv, now),
    run: runOf(conv),
    writing: conv?.canvas?.list?.[conv?.canvas?.active]?.draft?.kind === "code",
    checking: conv?.turns?.at(-1)?.steps?.some(s => s?.tool === "check_page" || s?.info?.runner) || false,
    ...executionOf(conv),
    ran: ranSomething(conv),
    connectors: (Array.isArray(connectors) ? connectors : [])
      .map((c) => ({ id: str(c?.id, 80), name: str(c?.name || c?.label, 60), state: c?.state === "signin" ? "signin" : "connected" }))
      .filter((c) => c.name),
  };
}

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

export const haveOf = (snap) =>
  Object.fromEntries(Object.entries(snap || {}).filter(([, b]) => b && typeof b === "object" && typeof b.etag === "string").map(([k, b]) => [k, b.etag]));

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
  if (!raw || !["off", "ask", "hosts", "auto"].includes(raw.mode) || !Array.isArray(raw.hosts)) return null;
  const max = raw.max_hosts;
  if (!Number.isInteger(max) || max < 1 || max > 8 || raw.hosts.length > max) return null;
  if (raw.mode === "hosts") {
    if (raw.hosts.some((s) => typeof s !== "string" || /[,;\n]/.test(s))) return null;
    const { hosts } = webHosts(raw.hosts.join("\n"), max);
    if (!hosts || hosts.length !== raw.hosts.length) return null;
    return { mode: raw.mode, hosts, max_hosts: max };
  }
  return raw.hosts.length ? null : { mode: raw.mode, hosts: [], max_hosts: max };
}

export function networkPolicy(env) {
  const web = webPolicy(env?.public_web);
  return typeof env?.package_access === "boolean" ?
    { ...(web || { mode: null, hosts: [], max_hosts: 8 }), packages: env.package_access } : web;
}

function environmentBlock(env, page) {
  const L = page.lang;
  const web = page.project && env?.mode === "online" && networkPolicy(env);
  const settings = (terminal, pending) => ({kind:"web",policy:web,terminal,
    value:[web.mode && tr(L,"web." + web.mode,{n:web.hosts.length}),
      (!web.mode || env.state === "ready") && web.packages != null &&
        (web.packages ? "npm + PyPI" : tr(L,"vm.noPackages"))].filter(Boolean).join(" · "),
    pending:pending ? tr(L,"web.next") : ""});
  // The snapshot may still describe the shared default. The project policy is
  // editable independently of the current sandbox and applies to the next task.
  if (page.vm) {
    const {vm, signal:{webMode,packages,vmReason} = {}} = page;
    const active = ["ready","shared","fallback"].includes(vm);
    const match = vm === "ready" && page.project && env?.kind === "dedicated" &&
      env.mode === "online" && !env.fallback && env.state === "ready";
    const rows = [];
    const pair = (icon,key,value) => rows.push({kind:"pair",icon,label:tr(L,key),value,wrap:true});
    if (active) rows.push({kind:"note", text:STRINGS[L][vm === "ready" ? "sandbox.private.detail" : "sandbox.shared.detail"]});
    if (!["ready","shared"].includes(vm) && ["cap","fleet","starting","unavailable","health","budget"].includes(vmReason))
      rows.push({kind:"note",text:tr(L,"vm."+vmReason)});
    if (page.project) pair("folder","env.project",page.project.name);
    if (vm === "ready" && ["off","ask","auto","hosts"].includes(webMode))
      pair("net","web.current",tr(L,webMode === "hosts" ? "web.hosts.title" : "web."+webMode));
    // A verified, isolated private runner is authoritative even when the panel
    // snapshot still describes the shared machine. Web tools go through Bird.
    const declared = vm === "ready" && typeof packages === "boolean" ? "none" : match && env.network?.declared;
    const network = tr(L,declared === "open" ? "env.net.open" : declared === "none" ? "web.isolated" : "env.net.unconfirmed");
    if (active) pair("terminal","web.terminal",network);
    if (vm === "ready" && typeof packages === "boolean")
      rows.push({kind:"note",icon:"download",text:tr(L,packages ? "env.net.download" : "vm.noPackages",{names:"npm + PyPI"})});
    if (web) rows.push(settings(network,true));
    if (!rows.length) rows.push({kind:"note",text:tr(L,"env.live")});
    return {id:"environment", title:tr(L,"b.environment"), summary:page.vmLabel, rows,
      state:active ? "ready" : "unknown", tone:["ready","shared"].includes(page.vm) ? "active" : ["preparing","starting"].includes(page.vm) ? "idle" : "warn"};
  }
  // Before a project exists the account's private machine can already be online.
  const confirmed = !env?.project && env?.kind === "dedicated" && env.mode === "online" && env.state === "ready" && !env.fallback;
  const waiting = env?.state === "unavailable" && ["idle","starting","cap","fleet"].includes(env.issue);
  if (env?.mode === "online" && (waiting || (!confirmed && page.run && !env.project && !page.execution && !page.project))) {
    const starting = env.issue === "starting";
    const failed = !starting && env.issue !== "idle" && ["unavailable","not_configured"].includes(env.state);
    const label = failed ? "env.state." + env.state : starting ? "env.starting" : page.checking ? "env.check" : "env.demand";
    const note = ["cap","fleet"].includes(env.issue) ? "vm." + env.issue
      : failed ? (env.state === "not_configured" ? "env.not_configured" : "env.unavailable")
      : starting || page.checking ? "env.pending" : page.writing ? "env.writing" : "env.demand.note";
    const rows = [{kind:failed ? "warn" : "note",text:tr(L,note)}];
    if (page.project) rows.push({kind:"pair",icon:"folder",label:tr(L,"env.project"),value:page.project.name});
    if (web) rows.push(settings(tr(L,"env.net.unconfirmed"),true));
    return {id:"environment", title:tr(L,"b.environment"), summary:tr(L,label), tone:failed ? "warn" : "idle",
      state:failed ? env.state : "unknown", rows};
  }
  if (!env) return null;
  if (!page.project && !page.execution && !page.ran && !page.tasks.length && !page.run) return null; // a plain chat: nothing ran
  const execution = page.execution && { kind: "note", text: tr(L, "env.last") + " · " + tr(L, "env.via." + page.execution, { limit: page.cap ? " (" + page.cap + ")" : "" }) };
  // Before the first commit there is no project to query. A shared default says nothing about this machine.
  if (!confirmed && page.execution === "atelier" && !page.project)
    return { id: "environment", title: tr(L, "b.environment"), summary: tr(L, "env.via.atelier"), tone: "idle", state: "unknown", rows: [execution] };
  const state = ["ready", "unavailable", "not_configured", "none"].includes(env.state) ? env.state : "unknown";
  const net = env.network || {};
  const level = ["none", "packages", "hosts"].includes(net.level) ? net.level : "unconfirmed";
  const access = net.declared === "open" ? "open" : level;
  const dedicated = env.kind === "dedicated" && env.mode === "online";
  const ready = dedicated && state === "ready" && !env.fallback;
  const shared = env.mode === "online" && env.kind === "shared" && state === "ready";
  // Only live registry attestations can establish package access on a dedicated machine.
  const stores = ready && access !== "open" && Array.isArray(net.registries)
    ? ["npm", "PyPI"].filter(name => net.registries.includes(name.toLowerCase())) : [];
  let network = tr(L, "env.net." + access, { n: (net.hosts || []).length });
  if (access === "none") network = tr(L, web ? "web.isolated" : ready ? "env.net.atelier" : "env.net.none");
  if (dedicated && ["packages", "hosts"].includes(access)) network = tr(L, "env.net.unconfirmed");
  if (stores.length) network = tr(L, "env.net.download", { names: stores.join(L === "en" ? " and " : " et ") });
  const p = env.project || (page.project ? { name: page.project.name, github: page.project.github || null, branch: page.project.branch, unpublished_versions: null } : null);
  const tools = (env.tools || []).map((k) => tr(L, `env.tool.${k}`)).filter((s) => !s.startsWith("env.tool."));
  const rows = [];
  if (state !== "not_configured") rows.push({ kind: "place", text: str(env.place, 120) }); // no computer: no place to describe
  if (ready || shared) rows.push({ kind:"note", text:STRINGS[L][ready ? "sandbox.private.detail" : "sandbox.shared.detail"] });
  if (execution) rows.push(execution);
  if (env.mode === "local") rows.push({ kind: "note", text: tr(L, "env.mode.local") });
  if (env.fallback) rows.push({ kind: "warn", text: tr(L, "env.fallback") });
  if (state === "not_configured") rows.push({ kind: "warn", text: tr(L, "env.not_configured") });
  if (state === "unavailable") {
    const model = env.issue === "model";
    rows.push({ kind: "warn", text: tr(L, model ? "env.model" : env.issue && env.issue !== "not_ready" ? "env.incompatible" : "env.unavailable"), retry: !model });
  }
  if (p) rows.push({ kind: "pair", icon: p.github ? "github" : "folder", label: tr(L, "env.project"), value: str(p.github || p.name, 140) });
  if (p?.branch)
    rows.push({ kind: "pair", icon: "branch", label: tr(L, "env.branch"), value: str(p.branch, 100), mono: true,
      extra: int(p.unpublished_versions) ? tr(L, "env.unpublished", { n: int(p.unpublished_versions) }) : "" }); // prettier-ignore
  rows.push({ kind: "pair", icon: stores.length ? "download" : access === "none" ? "nonet" : "net",
    label: tr(L, web ? "web.terminal" : "env.network"), value: network, wrap: true,
    hosts: !dedicated && level === "hosts" ? (net.hosts || []).map((x) => str(x, 253)) : [] }); // prettier-ignore
  if (web) rows.push(settings(network,!ready));
  if (tools.length && state === "ready") rows.push({ kind: "pair", icon: "tools", label: tr(L, "env.tools"), value: tools.join(", "), wrap: true });
  if (env.kind === "dedicated" && int(env.limits?.idle_min)) rows.push({ kind: "note", text: tr(L, "env.idle", { n: int(env.limits.idle_min) }) });
  if (env.kind !== "secure") rows.push({ kind: "note", icon: "key", text: tr(L, "env.keys") });
  const summary = ready ? tr(L, "env.machine") : shared ? tr(L, "env.shared") :
    str(env.name, 40) + " · " + tr(L, "env.state." + state);
  return { id: "environment", title: tr(L, "b.environment"), summary,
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
    const version = o.selected ? o.selected + "/" + o.version : o.version;
    const meta = [o.version > 1 || o.type === "canvas" ? tr(L, "out.version", { n: version || 1 }) : "", fmtAgo(o.at, page.now, L),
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
  // an app put online with « Publier » (the server only sends an address on vercel.app)
  const on = changes.online;
  const online = on && /^https:\/\/[a-z0-9-]{1,63}\.vercel\.app$/.test(String(on.url || ""))
    ? { host: str(on.host, 80), url: String(on.url), in_sync: !!on.in_sync,
        title: tr(L, on.in_sync ? "ch.online" : "ch.online.behind", { host: str(on.host, 80) }), link: tr(L, "ch.online.open") } // prettier-ignore
    : null;
  return { id: "changes", title: tr(L, "b.changes"), summary: headline ? headline.text : tr(L, "ch.versions", { n: int(changes.versions) }),
    stat: headline, rows, published, online, local: published || online ? "" : tr(L, "ch.local") }; // prettier-ignore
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

// What « Paramètres de la sandbox » opens. The project's VM controls once its policy is known; without a project, the
// account's private VM (Réglages › Sandbox). A project still waiting for its snapshot waits; a failed one says so.
export function settingsTarget(v, snapState, hasProject) {
  const row = v?.blocks?.find((b) => b.id === "environment")?.rows?.find((r) => r.kind === "web" || r.setup) || null;
  if (row?.kind === "web" && row.policy) return { kind: "project", row };
  if (hasProject && (snapState === "idle" || snapState === "loading")) return { kind: "wait", row };
  return { kind: hasProject && snapState === "error" ? "error" : "account", row };
}

export function view(snapshot, page) {
  const L = page.lang;
  const machine = !!(page.vm || page.project || page.tasks.length || page.run || page.ran || page.execution);
  const sources = page.sources.length ? { id:"sources", title:tr(L,"b.sources"), rows:page.sources } : null;
  const show = !!(machine || page.outputs.length || sources || page.agents);
  const made = { environment: environmentBlock(snapshot?.environment, page), context: contextBlock(page), connectors: connectorsBlock(page),
    sources, agents:page.agents, outputs: outputsBlock(page), changes: machine && changesBlock(snapshot?.changes, page), tasks: tasksBlock(page) };
  const blocks = show ? ORDER.map((id) => made[id]).filter(Boolean) : [];
  const running = page.tasks.filter(isRunning).length;
  // The folder next to Session already has the output count.
  const fact = running ? tr(L, "chip.tasks", { n: running }) : made.changes?.stat?.text || "";
  const short = running ? String(running) : fact;
  const env = made.environment;
  const account = snapshot?.environment;
  // Availability now and the machine used for the last command can differ.
  if (env && page.sandbox) env.rows.push({kind:"note", icon:"terminal",
    text:tr(L,"env.command") + " · " + STRINGS[L][`sandbox.${page.sandbox}`]});
  if (env && !page.project && !account?.project && account?.mode === "online" && account.can_configure_project === true)
    env.rows.push({kind:"setup", setup:true, value:tr(L,"env.choose.note")});
  const dot = running || page.run ? "running" : env?.tone === "warn" ? "warn" : "idle";
  return { show, machine, blocks, chip: { label: tr(L, "chip"), fact, short, dot, name: [tr(L, "chip.open"), fact, env?.summary].filter(Boolean).join(" · ") } };
}
