// Bird AI Studio, the pure part (tests/js/studio.test.mjs): agents, skills (SKILL.md), MCP servers, versions, export
// and import, the payload a chat turn carries, the SSE frames of « Tester ». No DOM, no storage, no network here.
// The server checks everything again (birds/web/studio/spec.py, skills.py): these rules give instant feedback.

export const LIMITS = {
  name: 60,
  description: 200,
  instructions: 8000,
  starters: 4,
  starter: 160,
  skillBytes: 20000,
  skillsPerAgent: 6,
  mcpTools: 8,
  serversPerAgent: 4,
  versions: 30,
  agents: 50,
  skills: 100,
  servers: 20,
  sources: 3, // knowledge bases per agent (« Sources »)
};
export const COLORS = ["cobalt", "teal", "amber", "rose", "violet", "slate"];
export const REFLEXION = ["auto", "colibri", "hirondelle", "faucon", "chouette", "albatros"];
// Bird's built-in tools, in groups the person reads (the toggles); run_python is never offered (not a sandbox)
export const TOOL_GROUPS = [
  { key: "web", tools: ["web_search", "read_page", "find_recipe"] },
  { key: "files", tools: ["read_file", "make_document", "make_slides", "make_sheet"] },
  { key: "mail", tools: ["draft_email"] },
  { key: "charts", tools: ["make_chart", "plot_function", "draw_scene", "make_diagram", "make_qr"] },
  { key: "places", tools: ["find_places", "get_weather", "route_travel", "find_commune", "water_quality", "get_brief", "air_quality", "natural_risks", "energy_label", "fuel_prices", "find_school"] },
  {
    key: "data",
    tools: ["find_company", "lookup_entity", "convert_currency", "get_quote", "get_statistics", "work_calendar",
      "find_tenders", "find_papers", "check_identifier", "energy_now", "find_demarche", "find_medicine"],
  },
];
export const DEFAULT_TOOLS = ["web_search", "read_page", "read_file", "make_chart"];
const ID = /^[A-Za-z0-9_-]{6,64}$/;
const KB_ID = /^[A-Za-z0-9_-]{1,40}$/; // a knowledge base's id (knowledge-data.js, birds/web/knowledge_api.py)
const SKILL_NAME = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
// eslint-disable-next-line no-control-regex
const CONTROL = /[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/;
const TEMPLATE = /<\|[^|<>\n]{1,40}\|>|<\/?(?:tool_call|tool_response|think)>/i;

export function newId(prefix, rand = Math.random) {
  let s = "";
  for (let i = 0; i < 12; i += 1) s += "abcdefghijklmnopqrstuvwxyz0123456789"[Math.floor(rand() * 36)];
  return `${prefix}-${s}`;
}

/** The letter on an agent's tile: the first letter or digit of its name. */
export function initial(name) {
  const m = String(name || "").match(/[\p{L}\p{N}]/u);
  return m ? m[0].toUpperCase() : "A";
}

export const byteLength = (s) => new TextEncoder().encode(String(s ?? "")).length;
const oneLine = (s) => String(s ?? "").normalize("NFC").replace(/\s+/g, " ").trim();

// ------------------------------------------------------------------ skills (SKILL.md)

function unquote(v) {
  const s = v.trim();
  if (s.length >= 2 && s[0] === s.at(-1) && (s[0] === '"' || s[0] === "'"))
    return s[0] === '"' ? s.slice(1, -1).replace(/\\"/g, '"').replace(/\\n/g, "\n") : s.slice(1, -1).replace(/''/g, "'");
  return s;
}

function parseFront(head) {
  const out = {};
  const lines = head.split(/\r?\n/);
  for (let i = 0; i < lines.length; ) {
    const line = lines[i];
    if (!line.trim() || line.trimStart().startsWith("#")) {
      i += 1;
      continue;
    }
    const m = line.match(/^([A-Za-z][\w-]{0,40})\s*:\s*(.*)$/);
    if (!m) return null;
    const key = m[1].toLowerCase();
    const value = m[2].trim();
    i += 1;
    if (["", ">", "|", ">-", "|-", ">+", "|+"].includes(value)) {
      const block = [];
      while (i < lines.length && (!lines[i].trim() || /^\s/.test(lines[i]))) {
        block.push(lines[i].trim());
        i += 1;
      }
      out[key] = value.startsWith("|") ? block.join("\n").trim() : block.filter(Boolean).join(" ").trim();
    } else out[key] = unquote(value);
  }
  return out;
}

/** {ok: true, skill: {name, description, body, size}} or {ok: false, code} (codes of birds/web/studio/skills.py). */
export function parseSkill(text) {
  const raw = String(text ?? "");
  const size = byteLength(raw);
  if (size > LIMITS.skillBytes) return { ok: false, code: "too_large", size };
  const src = raw.normalize("NFC");
  if (CONTROL.test(src)) return { ok: false, code: "control" };
  if (TEMPLATE.test(src)) return { ok: false, code: "template" };
  const m = src.match(/^﻿?---[ \t]*\r?\n([\s\S]*?)\r?\n---[ \t]*(?:\r?\n|$)([\s\S]*)$/);
  if (!m) return { ok: false, code: "no_frontmatter" };
  const front = parseFront(m[1]);
  if (!front) return { ok: false, code: "bad_yaml" };
  const name = String(front.name || "").trim();
  const description = oneLine(front.description);
  const body = m[2].trim();
  if (!name) return { ok: false, code: "no_name" };
  if (name.length > 64 || !SKILL_NAME.test(name)) return { ok: false, code: "bad_name" };
  if (!description) return { ok: false, code: "no_description" };
  if (description.length > 1024) return { ok: false, code: "long_description" };
  if (!body) return { ok: false, code: "empty_body" };
  return { ok: true, skill: { name, description, body, size } };
}

export function skillText(skill) {
  return `---\nname: ${skill.name}\ndescription: ${oneLine(skill.description)}\n---\n\n${String(skill.body || "").trim()}\n`;
}

export const SKILL_TEMPLATE = {
  fr: "---\nname: ma-competence\ndescription: Ce que fait la compétence et quand l'utiliser, en une phrase.\n---\n\n# Ma compétence\n\n1. Étape…\n",
  en: "---\nname: my-skill\ndescription: What the skill does and when to use it, in one sentence.\n---\n\n# My skill\n\n1. Step…\n",
};

// ------------------------------------------------------------------ agents

export function emptyAgent(tools = DEFAULT_TOOLS, rand = Math.random) {
  return {
    id: newId("agent", rand),
    name: "",
    description: "",
    instructions: "",
    starters: [],
    reflexion: "auto",
    color: COLORS[Math.floor(rand() * COLORS.length)],
    tools: [...tools],
    skills: [],
    mcp: [],
    knowledge: [],
  };
}

/** An agent's « Sources »: references to knowledge bases of the device ({id, name}), 3 at most, never their text. */
export function cleanSources(list) {
  const out = [];
  for (const r of Array.isArray(list) ? list : []) {
    if (!r || !KB_ID.test(String(r.id || "")) || out.some((x) => x.id === r.id)) continue;
    const name = oneLine(r.name).slice(0, 60);
    if (name) out.push({ id: r.id, name });
  }
  return out.slice(0, LIMITS.sources);
}

/** An agent's « Déroulé » as the page keeps it: a plain copy (4 inputs, 8 steps, 3 deliverables at most), or null.
 *  The server cleans it for real (birds/web/studio/workflow.py); the editor's checks are in studio-workflow-data.js,
 *  loaded with the Studio only (this module goes with the chat). */
export function copyFlow(raw) {
  if (!raw || typeof raw !== "object" || Array.isArray(raw) || !Array.isArray(raw.steps) || !raw.steps.length) return null;
  try {
    const c = JSON.parse(JSON.stringify(raw));
    return { inputs: Array.isArray(c.inputs) ? c.inputs.slice(0, 4) : [], steps: c.steps.slice(0, 8), deliverable: Array.isArray(c.deliverable) ? c.deliverable.slice(0, 3) : [] };
  } catch {
    return null;
  }
}

/** The agent as it is saved: fields trimmed and cut, unknown tools dropped (the server does the same). */
export function cleanAgent(a, available = null) {
  const known = new Set(TOOL_GROUPS.flatMap((g) => g.tools));
  const ok = (t) => known.has(t) && (!available || available.includes(t));
  return {
    id: ID.test(a?.id || "") ? a.id : newId("agent"),
    name: oneLine(a?.name).slice(0, LIMITS.name),
    description: oneLine(a?.description).slice(0, LIMITS.description),
    instructions: String(a?.instructions ?? "").trim().slice(0, LIMITS.instructions),
    starters: (Array.isArray(a?.starters) ? a.starters : []).map(oneLine).filter(Boolean).slice(0, LIMITS.starters)
      .map((s) => s.slice(0, LIMITS.starter)),
    reflexion: REFLEXION.includes(a?.reflexion) ? a.reflexion : "auto",
    color: COLORS.includes(a?.color) ? a.color : "cobalt",
    tools: [...new Set((a?.tools || []).filter(ok))],
    skills: [...new Set((a?.skills || []).filter((s) => ID.test(s)))].slice(0, LIMITS.skillsPerAgent),
    mcp: (Array.isArray(a?.mcp) ? a.mcp : [])
      .filter((m) => m && ID.test(m.server || ""))
      .slice(0, LIMITS.serversPerAgent)
      .map((m) => ({ server: m.server, tools: [...new Set((m.tools || []).filter((t) => typeof t === "string"))] })),
    knowledge: cleanSources(a?.knowledge),
    // the agent's « Déroulé » (docs/STUDIO_WORKFLOWS.md): kept as it is, the server judges it; ``v: 2`` tells the
    // server this page knows the field (an older page's save keeps the stored déroulé)
    v: 2,
    workflow: copyFlow(a?.workflow),
  };
}

export const enabledMcpTools = (a) => (a?.mcp || []).reduce((n, m) => n + (m.tools?.length || 0), 0);

/** [{field, code}] of what blocks a save (empty: it can be saved). */
export function agentProblems(a) {
  const out = [];
  if (!oneLine(a?.name)) out.push({ field: "name", code: "required" });
  if (String(a?.name || "").length > LIMITS.name) out.push({ field: "name", code: "too_long" });
  if (String(a?.instructions || "").length > LIMITS.instructions) out.push({ field: "instructions", code: "too_long" });
  for (const f of ["name", "description", "instructions"])
    if (TEMPLATE.test(String(a?.[f] || ""))) out.push({ field: f, code: "template" });
  if ((a?.skills || []).length > LIMITS.skillsPerAgent) out.push({ field: "skills", code: "too_many" });
  if (enabledMcpTools(a) > LIMITS.mcpTools) out.push({ field: "mcp", code: "too_many" });
  return out;
}

/** What a card says: tools in all (built-in + MCP), skills. */
export function agentCounts(a) {
  return { tools: (a?.tools || []).length + enabledMcpTools(a), skills: (a?.skills || []).length };
}

export const sameAgent = (a, b) => JSON.stringify(cleanAgent(a)) === JSON.stringify(cleanAgent(b));

// ------------------------------------------------------------------ the browser library (local storage)

export const emptyLibrary = () => ({ v: 1, agents: [], skills: [], servers: [] });

export function readLibrary(raw) {
  const lib = emptyLibrary();
  if (!raw || typeof raw !== "object") return lib;
  for (const a of Array.isArray(raw.agents) ? raw.agents : [])
    if (a && ID.test(a.id || ""))
      lib.agents.push({
        ...cleanAgent(a),
        version: Number(a.version) || 1,
        updated_at: Number(a.updated_at) || 0,
        versions: (Array.isArray(a.versions) ? a.versions : []).filter((v) => v && v.spec).slice(-LIMITS.versions),
      });
  for (const s of Array.isArray(raw.skills) ? raw.skills : [])
    if (s && ID.test(s.id || "") && parseSkill(skillText(s)).ok) lib.skills.push({ ...s });
  for (const s of Array.isArray(raw.servers) ? raw.servers : [])
    if (s && ID.test(s.id || "") && typeof s.url === "string") lib.servers.push({ ...s, tools: s.tools || [] });
  return lib;
}

/** Save = a new version (the last 30 are kept). Returns the new library and the saved agent. */
export function saveAgent(lib, draft, now = Date.now()) {
  const agent = cleanAgent(draft);
  const prev = lib.agents.find((a) => a.id === agent.id);
  if (!prev && lib.agents.length >= LIMITS.agents) return { lib, error: "limit_agents" };
  const version = (prev?.version || 0) + 1;
  const versions = [...(prev?.versions || []), { version, at: now, spec: agent }].slice(-LIMITS.versions);
  const saved = { ...agent, version, updated_at: now, versions };
  const agents = prev ? lib.agents.map((a) => (a.id === agent.id ? saved : a)) : [saved, ...lib.agents];
  return { lib: { ...lib, agents }, agent: saved };
}

export function restoreVersion(lib, id, version, now = Date.now()) {
  const a = lib.agents.find((x) => x.id === id);
  const v = a?.versions.find((x) => x.version === version);
  if (!v) return { lib, error: "not_found" };
  return saveAgent(lib, v.spec, now);
}

export const deleteAgent = (lib, id) => ({ ...lib, agents: lib.agents.filter((a) => a.id !== id) });

export function saveSkill(lib, skill, now = Date.now()) {
  const got = parseSkill(skillText(skill));
  if (!got.ok) return { lib, error: got.code };
  if (!lib.skills.some((s) => s.id === skill.id) && lib.skills.length >= LIMITS.skills) return { lib, error: "limit_skills" };
  const saved = { id: skill.id, ...got.skill, updated_at: now };
  delete saved.size;
  const skills = lib.skills.some((s) => s.id === skill.id)
    ? lib.skills.map((s) => (s.id === skill.id ? saved : s))
    : [...lib.skills, saved];
  return { lib: { ...lib, skills }, skill: saved };
}

/** A skill leaves the library and every agent that used it. */
export const deleteSkill = (lib, id) => ({
  ...lib,
  skills: lib.skills.filter((s) => s.id !== id),
  agents: lib.agents.map((a) => ({ ...a, skills: a.skills.filter((s) => s !== id) })),
});

export function saveServer(lib, server, now = Date.now()) {
  if (!lib.servers.some((s) => s.id === server.id) && lib.servers.length >= LIMITS.servers)
    return { lib, error: "limit_servers" };
  const saved = { ...server, updated_at: now };
  const servers = lib.servers.some((s) => s.id === server.id)
    ? lib.servers.map((s) => (s.id === server.id ? saved : s))
    : [...lib.servers, saved];
  return { lib: { ...lib, servers }, server: saved };
}

export const deleteServer = (lib, id) => ({
  ...lib,
  servers: lib.servers.filter((s) => s.id !== id),
  agents: lib.agents.map((a) => ({ ...a, mcp: a.mcp.filter((m) => m.server !== id) })),
});

/** One address, one server: the same URL typed again (host case, a trailing slash, an explicit :443) is the same
 *  server, never a second card. */
export function serverKey(url) {
  const raw = String(url || "").trim();
  try {
    const u = new URL(raw);
    return `${u.protocol}//${u.host}${u.pathname.replace(/\/+$/, "")}${u.search}`;
  } catch {
    return raw.toLowerCase();
  }
}

export const findServerByUrl = (servers, url, exceptId = "") =>
  (servers || []).find((s) => s.id !== exceptId && serverKey(s.url) === serverKey(url)) || null;

/** The tools an agent gets when it adds a library server in one click: the read-only ones, up to its room (write
 *  tools are left to the person: they ask before each use). */
export function defaultPicks(server, agent) {
  let room = LIMITS.mcpTools - enabledMcpTools({ mcp: (agent?.mcp || []).filter((m) => m.server !== server.id) });
  const out = [];
  for (const x of server.tools || []) if (x.supported && x.read_only && !x.suspicious && room > 0) (out.push(x.name), (room -= 1));
  return out;
}

/** What a tool's badge says: « trop complexe », « description suspecte » (what the server wrote about it looks like
 *  orders to the assistant: Bird hides it from the model and asks before each call), « lecture » or « demande votre
 *  accord ». The server decides (birds/web/studio/mcp.py normalize_tool); the page only reads it. */
export const toolState = (x) => (!x?.supported ? "unsupported" : x.suspicious ? "suspicious" : x.read_only ? "readonly" : "write");

/** A new agent built around one server (« Utiliser dans un agent »): its read-only tools enabled; when none says it
 *  is read-only, the first ones the agent has room for (each asks before every call). Never a suspicious tool. */
export function agentForServer(server, { name = "", description = "", instructions = "", tools = DEFAULT_TOOLS } = {}, rand = Math.random) {
  const base = emptyAgent(tools, rand);
  let picks = defaultPicks(server, base);
  if (!picks.length) picks = (server.tools || []).filter((x) => x.supported && !x.suspicious).slice(0, LIMITS.mcpTools).map((x) => x.name);
  return { ...cleanAgent({ ...base, name, description, instructions }), mcp: picks.length ? [{ server: server.id, tools: picks }] : [] };
}

/** The agents that call a server (at least one of its tools enabled). */
export const agentsUsing = (lib, serverId) => (lib?.agents || []).filter((a) => (a.mcp || []).some((m) => m.server === serverId && (m.tools || []).length));

/** « 120 ms », « 1,2 s »: how long a connection test took. */
export function testTime(ms, locale = "fr-FR") {
  const n = Math.max(0, Number(ms) || 0);
  return n < 1000 ? `${Math.round(n)} ms` : `${(n / 1000).toLocaleString(locale, { maximumFractionDigits: 1 })} s`;
}

/** What a server card shows of its secret: never the value (the browser only ever holds it sealed). */
// a custom header for the token (X-Api-Key…): the same rule as the server (birds/web/studio/mcp.py check_header_name)
const HEADER_NAME = /^[A-Za-z0-9][A-Za-z0-9-]{0,39}$/;
const FORBIDDEN_HEADERS = new Set(["host", "content-length", "content-type", "accept", "connection", "cookie",
  "transfer-encoding", "te", "upgrade", "mcp-session-id", "mcp-protocol-version", "proxy-authorization",
  "x-forwarded-for", "x-forwarded-host", "x-real-ip", "forwarded", "origin", "referer", "user-agent", "keep-alive",
  "expect"]);
export const headerNameOk = (name) => {
  const n = String(name ?? "").trim();
  return HEADER_NAME.test(n) && !FORBIDDEN_HEADERS.has(n.toLowerCase());
};

export const tokenSaved = (server) => !!(server?.auth?.sealed || server?.auth?.saved);

// ------------------------------------------------------------------ export / import

/** An agent as a portable JSON file: its skills inside, its MCP servers without any token. */
export function exportAgent(lib, agent) {
  const a = cleanAgent(agent);
  const skills = a.skills.map((id) => lib.skills.find((s) => s.id === id)).filter(Boolean);
  const servers = a.mcp
    .map((m) => {
      const s = lib.servers.find((x) => x.id === m.server);
      return s && { label: s.label, url: s.url, auth: { kind: s.auth?.kind || "none", ...(s.auth?.header ? { header: s.auth.header } : {}) }, tools: m.tools };
    })
    .filter(Boolean);
  // the agent's « Sources » stay out: their documents live on this device only (the file says so on import)
  const { id: _id, skills: _s, mcp: _m, knowledge: _k, ...rest } = a;
  return {
    format: "bird-agent",
    v: 1,
    agent: rest,
    skills: skills.map((s) => ({ name: s.name, description: s.description, body: s.body })),
    servers,
  };
}

/** {lib, agent, notes} from an exported file, with new ids; the servers come without a token (connect again).
 * Skills of the same name and servers of the same URL already in the library are reused. */
export function importAgent(lib, data, rand = Math.random, now = Date.now()) {
  if (!data || data.format !== "bird-agent" || data.v !== 1 || typeof data.agent !== "object")
    return { lib, error: "bad_file" };
  let out = { ...lib };
  const notes = [];
  const skillIds = [];
  for (const s of (Array.isArray(data.skills) ? data.skills : []).slice(0, LIMITS.skillsPerAgent)) {
    const parsed = parseSkill(skillText(s || {}));
    if (!parsed.ok) {
      notes.push({ code: "skill_skipped", name: String(s?.name || "") });
      continue;
    }
    const same = out.skills.find((x) => x.name === parsed.skill.name && x.body === parsed.skill.body);
    if (same) skillIds.push(same.id);
    else {
      const got = saveSkill(out, { id: newId("skill", rand), ...parsed.skill }, now);
      if (got.error) notes.push({ code: got.error, name: parsed.skill.name });
      else ((out = got.lib), skillIds.push(got.skill.id));
    }
  }
  const mcp = [];
  for (const s of (Array.isArray(data.servers) ? data.servers : []).slice(0, LIMITS.serversPerAgent)) {
    if (!s || typeof s.url !== "string" || !/^https?:\/\//.test(s.url)) continue;
    let server = out.servers.find((x) => x.url === s.url);
    if (!server) {
      const kind = ["none", "bearer", "header"].includes(s.auth?.kind) ? s.auth.kind : "none";
      const got = saveServer(out, { id: newId("srv", rand), label: oneLine(s.label).slice(0, 40) || "MCP", url: s.url,
        auth: { kind, ...(kind === "header" && s.auth?.header ? { header: String(s.auth.header) } : {}) }, tools: [] }, now);
      if (got.error) continue;
      out = got.lib;
      server = got.server;
      notes.push({ code: "server_connect", name: server.label });
    }
    mcp.push({ server: server.id, tools: (s.tools || []).filter((t) => typeof t === "string") });
  }
  const draft = cleanAgent({ ...data.agent, id: newId("agent", rand), skills: skillIds, mcp });
  const saved = saveAgent(out, draft, now);
  if (saved.error) return { lib, error: saved.error };
  return { lib: saved.lib, agent: saved.agent, notes };
}

// ------------------------------------------------------------------ a chat turn with an agent

/** The ``studio`` field of /api/chat: the agent, its skills as SKILL.md text, its servers (sealed token at most). */
export function chatPayload(lib, agent) {
  const a = cleanAgent(agent);
  return {
    agent: a,
    skills: a.skills
      .map((id) => lib.skills.find((s) => s.id === id))
      .filter(Boolean)
      .map((s) => ({ id: s.id, text: skillText(s) })),
    servers: a.mcp
      .map((m) => lib.servers.find((s) => s.id === m.server))
      .filter(Boolean)
      .map((s) => ({
        id: s.id,
        label: s.label,
        url: s.url,
        auth: { kind: s.auth?.kind || "none", ...(s.auth?.header ? { header: s.auth.header } : {}), ...(s.auth?.sealed ? { sealed: s.auth.sealed } : {}) },
        tools: [],
      })),
  };
}

/** The byline of a turn: from the server's ``studio`` event (or the picked agent before it arrives). */
export function bylineOf(ev) {
  const a = ev?.agent || ev;
  if (!a || !a.name) return null;
  return { id: String(a.id || ""), name: oneLine(a.name).slice(0, LIMITS.name), initial: initial(a.name),
    color: COLORS.includes(a.color) ? a.color : "cobalt" };
}

// ------------------------------------------------------------------ « Tester »: SSE frames

/** Split a buffer of SSE text into JSON events and the unfinished rest. */
export function sseFrames(buffer) {
  const events = [];
  let rest = buffer;
  let cut;
  while ((cut = rest.indexOf("\n\n")) >= 0) {
    const frame = rest.slice(0, cut);
    rest = rest.slice(cut + 2);
    const data = frame.split("\n").filter((l) => l.startsWith("data:")).map((l) => l.slice(5).trimStart()).join("\n");
    if (!data) continue;
    try {
      events.push(JSON.parse(data));
    } catch {
      /* not JSON */
    }
  }
  return { events, rest };
}

/** A relative time for the version list (« il y a 3 min »). */
export function ago(ts, now, lang = "fr") {
  const s = Math.max(0, Math.round((now - ts) / 1000));
  const fr = lang !== "en";
  if (s < 60) return fr ? "à l'instant" : "just now";
  const m = Math.round(s / 60);
  if (m < 60) return fr ? `il y a ${m} min` : `${m} min ago`;
  const h = Math.round(m / 60);
  if (h < 24) return fr ? `il y a ${h} h` : `${h} h ago`;
  const d = Math.round(h / 24);
  return fr ? `il y a ${d} j` : `${d} d ago`;
}

// ------------------------------------------------------------------ the end of a stream

/** The SSE frames of a stream that ended: the decoder's last bytes and an unfinished last frame (no blank line). */
export function sseFlush(rest) {
  return sseFrames(`${rest || ""}\n\n`).events;
}

// ------------------------------------------------------------------ file names

/** « Assistant réunions » → « assistant-reunions »: accents dropped (NFKD, then the combining marks), never « re-unions ». */
export function slugify(name, max = 40) {
  const s = String(name || "")
    .normalize("NFKD")
    .replace(/\p{M}/gu, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, max)
    .replace(/-+$/, "");
  return s;
}

// ------------------------------------------------------------------ what changed (the editor's status, the history)

const sameList = (x, y) => x.length === y.length && x.every((v, i) => v === y[i]);
const mcpKey = (a) => (a?.mcp || []).map((m) => `${m.server}:${[...(m.tools || [])].sort().join(",")}`).sort().join("|");

/** The fields that differ between two agents, compared field by field the way they are saved (no JSON of the whole
 *  agent: this runs at most once per frame while the person types). */
export function changedFields(a, b) {
  if (!b) return ["new"];
  const out = [];
  if (oneLine(a?.name) !== oneLine(b.name)) out.push("name");
  if (oneLine(a?.description) !== oneLine(b.description)) out.push("description");
  if (String(a?.instructions ?? "").trim() !== String(b.instructions ?? "").trim()) out.push("instructions");
  const st = (x) => (x?.starters || []).map(oneLine).filter(Boolean);
  if (!sameList(st(a), st(b))) out.push("starters");
  if ((a?.reflexion || "auto") !== (b.reflexion || "auto")) out.push("reflexion");
  if ((a?.color || "cobalt") !== (b.color || "cobalt")) out.push("color");
  if (!sameList([...(a?.tools || [])].sort(), [...(b.tools || [])].sort())) out.push("tools");
  if (!sameList([...(a?.skills || [])].sort(), [...(b.skills || [])].sort())) out.push("skills");
  if (mcpKey(a) !== mcpKey(b)) out.push("mcp");
  const kbKey = (x) => (x?.knowledge || []).map((r) => r.id).sort().join(",");
  if (kbKey(a) !== kbKey(b)) out.push("knowledge");
  if (JSON.stringify(copyFlow(a?.workflow)) !== JSON.stringify(copyFlow(b.workflow))) out.push("workflow");
  return out;
}

const groupsOf = (tools) => TOOL_GROUPS.filter((g) => g.tools.some((t) => (tools || []).includes(t))).map((g) => g.key);

/** What a version changed against the one before, as codes the page puts in words:
 *  [{code: "instructions"}, {code: "starters", n: +1}, {code: "tools", on: ["charts"], off: []}, …]. */
export function versionSummary(prev, cur) {
  if (!prev) return [{ code: "created" }];
  const out = [];
  for (const f of changedFields(cur, prev)) {
    if (f === "starters") out.push({ code: "starters", n: (cur.starters || []).filter(Boolean).length - (prev.starters || []).filter(Boolean).length });
    else if (f === "tools") {
      const was = groupsOf(prev.tools);
      const now = groupsOf(cur.tools);
      out.push({ code: "tools", on: now.filter((g) => !was.includes(g)), off: was.filter((g) => !now.includes(g)) });
    } else if (f === "skills") out.push({ code: "skills", n: (cur.skills || []).length - (prev.skills || []).length });
    else if (f === "mcp") out.push({ code: "mcp", n: enabledMcpTools(cur) - enabledMcpTools(prev) });
    else if (f === "knowledge") out.push({ code: "knowledge", n: (cur.knowledge || []).length - (prev.knowledge || []).length });
    else out.push({ code: f });
  }
  return out.length ? out : [{ code: "same" }];
}

/** A line diff of two texts (the instructions before « Restaurer »): [{op: "=", "+", "-", text}]. LCS on lines,
 *  400 lines at most each side (the instructions are 8 000 characters at most). */
export function lineDiff(before, after) {
  const a = String(before || "").split("\n").slice(0, 400);
  const b = String(after || "").split("\n").slice(0, 400);
  const n = a.length;
  const m = b.length;
  const dp = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
  for (let i = n - 1; i >= 0; i -= 1)
    for (let j = m - 1; j >= 0; j -= 1) dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
  const out = [];
  let i = 0;
  let j = 0;
  while (i < n && j < m) {
    if (a[i] === b[j]) (out.push({ op: "=", text: a[i] }), (i += 1), (j += 1));
    else if (dp[i + 1][j] >= dp[i][j + 1]) (out.push({ op: "-", text: a[i] }), (i += 1));
    else (out.push({ op: "+", text: b[j] }), (j += 1));
  }
  while (i < n) (out.push({ op: "-", text: a[i] }), (i += 1));
  while (j < m) (out.push({ op: "+", text: b[j] }), (j += 1));
  return out;
}

// ------------------------------------------------------------------ the skill form (Nom, Quand l'utiliser, Méthode)

/** A SKILL.md from the simple form; the name (kebab-case) is derived from the title. */
export function skillFromForm({ title, when, method }) {
  const name = slugify(title, 64) || "competence";
  const head = oneLine(title) || name;
  return `---\nname: ${name}\ndescription: ${oneLine(when)}\n---\n\n# ${head}\n\n${String(method || "").trim()}\n`;
}

/** The form's fields from a skill (the title is the body's first heading when there is one). */
export function skillToForm(skill) {
  const body = String(skill?.body || "").trim();
  const m = body.match(/^#\s+(.+)\n*/);
  return { title: m ? m[1].trim() : String(skill?.name || ""), when: String(skill?.description || ""), method: m ? body.slice(m[0].length).trim() : body };
}

// ------------------------------------------------------------------ local drafts (never a version, never sent)

export const DRAFT_DAYS = 30;
export const DRAFT_MAX = 20;

/** The drafts kept: younger than 30 days, the 20 most recent. ``map``: {agentId: {agent, base, at}}. */
export function pruneDrafts(map, now = Date.now()) {
  const keep = Object.entries(map && typeof map === "object" ? map : {})
    .filter(([id, d]) => ID.test(id) && d && typeof d.agent === "object" && now - (Number(d.at) || 0) < DRAFT_DAYS * 86400_000)
    .sort((x, y) => y[1].at - x[1].at)
    .slice(0, DRAFT_MAX);
  return Object.fromEntries(keep);
}

export function putDraft(map, agent, base, now = Date.now()) {
  return pruneDrafts({ ...(map || {}), [agent.id]: { agent: cleanDraft(agent), base: Number(base) || 0, at: now } }, now);
}

/** A draft as typed (not trimmed: the caret stays where it was), cut to the limits. */
function cleanDraft(a) {
  return {
    id: a.id,
    name: String(a.name || "").slice(0, LIMITS.name),
    description: String(a.description || "").slice(0, LIMITS.description),
    instructions: String(a.instructions || "").slice(0, LIMITS.instructions),
    starters: (a.starters || []).slice(0, LIMITS.starters).map((s) => String(s || "").slice(0, LIMITS.starter)),
    reflexion: a.reflexion,
    color: a.color,
    tools: [...(a.tools || [])],
    skills: [...(a.skills || [])],
    mcp: (a.mcp || []).map((m) => ({ server: m.server, tools: [...(m.tools || [])] })),
    knowledge: cleanSources(a.knowledge),
  };
}

export function readDraft(map, id, now = Date.now()) {
  const d = pruneDrafts(map, now)[id];
  if (!d) return null;
  const agent = { ...cleanAgent({ ...d.agent, id }), name: String(d.agent.name || ""), instructions: String(d.agent.instructions || ""),
    description: String(d.agent.description || ""), starters: (d.agent.starters || []).map(String) };
  return { agent, base: d.base, at: d.at };
}

// ------------------------------------------------------------------ the browser's version history (its own key)

/** History kept apart from the agents ({agentId: [{version, at, spec}]}): the chat and the list never read it. */
export function addHistory(hist, agent, now = Date.now()) {
  const list = [...((hist || {})[agent.id] || []), { version: agent.version, at: now, spec: cleanAgent(agent) }].slice(-LIMITS.versions);
  return { ...(hist || {}), [agent.id]: list };
}

/** On a full storage: the oldest versions go first, the last ``keep`` of each agent stay. */
export function trimHistory(hist, keep = 3) {
  return Object.fromEntries(Object.entries(hist || {}).map(([id, list]) => [id, (list || []).slice(-keep)]));
}

// ------------------------------------------------------------------ the Tester's failures, in words for people

/** The code of a failed test turn, read as the chat reads its own (errors.js « error.<code> »): never the browser's
 *  raw text (« Failed to fetch ») nor a bare status (« HTTP 429 »). ``status`` 0: the request never got an answer. */
export function testErrorCode({ status = 0, code = "", offline = false } = {}) {
  if (offline) return "offline";
  const c = String(code || "");
  if (/quota|daily_cap/.test(c)) return "quota_reached";
  if (c) return c;
  if (status === 429) return "rate_limited";
  if (status === 504 || status === 408) return "timeout";
  if (!status) return "network";
  return "generic";
}

// ------------------------------------------------------------------ « Sources »: the agent's documents (knowledge bases)

/** The name of the base Studio makes for an agent's own files: « Sources · Veille solaire ». */
export function sourcesBaseName(agentName, lang = "fr") {
  const name = oneLine(agentName).slice(0, 48) || (lang === "en" ? "agent" : "agent");
  return `Sources · ${name}`;
}

/** What the « Sources » section shows for each reference: the base found on this device (its documents and
 *  passages) or ``present: false`` (an account agent opened on another device: the documents stayed there). */
export function sourceRows(refs, bases) {
  return cleanSources(refs).map((r) => {
    const b = (bases || []).find((x) => x.id === r.id);
    if (!b) return { id: r.id, name: r.name, present: false, docs: [], passages: 0 };
    return { id: r.id, name: b.name, present: true, docs: b.docs || [], passages: (b.docs || []).reduce((n, d) => n + (d.passages || 0), 0) };
  });
}

// the turn's caps of a knowledge payload: the same numbers as knowledge-data.js LIMITS (turnBases, turnPassages,
// turnChars; tests/js/studio.test.mjs compares them) without loading that module with the chat's first screen
export const KB_TURN = { bases: 8, passages: 80, chars: 72_000 };

/** One ``knowledge`` field from two (the bases attached with « # » or the project, and the agent's « Sources »):
 *  bases joined, passages taken in turns from each within the turn's caps, ``explicit`` kept. */
export function mergeKnowledge(a, b) {
  if (!a?.bases?.length) return b?.bases?.length ? b : a || b || null;
  if (!b?.bases?.length) return a;
  const bases = [...a.bases];
  for (const x of b.bases) if (!bases.some((y) => y.id === x.id)) bases.push(x);
  const kept = bases.slice(0, KB_TURN.bases);
  const ids = new Set(kept.map((x) => x.id));
  const passages = [];
  const seen = new Set();
  let chars = 0;
  const lists = [a.passages || [], b.passages || []];
  for (let i = 0; passages.length < KB_TURN.passages && i < Math.max(lists[0].length, lists[1].length); i += 1)
    for (const l of lists) {
      const p = l[i];
      if (!p || !ids.has(p.base) || passages.length >= KB_TURN.passages) continue;
      const key = `${p.base}/${p.doc}/${p.id}`;
      const n = String(p.text || "").length;
      if (seen.has(key) || chars + n > KB_TURN.chars) continue;
      seen.add(key);
      chars += n;
      passages.push(p);
    }
  const docs = kept.reduce((n, x) => n + (x.docs || []).length, 0);
  const total = (k) => (a.totals?.[k] || 0) + (b.totals?.[k] || 0);
  return { bases: kept, passages, explicit: !!(a.explicit || b.explicit), totals: { docs, passages: Math.max(passages.length, total("passages")) } };
}

/** The ``studio`` field of a turn that carries documents: the agent may search them (``search_knowledge``; the
 *  model decides when). Never added without a base on the turn. */
export function withSearch(studio, knowledge) {
  if (!studio?.agent || !knowledge?.bases?.length) return studio;
  const tools = studio.agent.tools.includes("search_knowledge") ? studio.agent.tools : [...studio.agent.tools, "search_knowledge"];
  return { ...studio, agent: { ...studio.agent, tools } };
}

// ------------------------------------------------------------------ « Améliorer avec Bird »: what changed, what next

const groupNames = (tools) => groupsOf(tools);

/** The fields « Améliorer » changed, before and after, for the comparison view: name, description, starters and
 *  tool families as lists; the instructions as a line diff. */
export function aiChanges(prev, cur) {
  const out = [];
  for (const f of changedFields(cur, prev)) {
    if (f === "instructions") out.push({ field: f, diff: lineDiff(prev.instructions, cur.instructions) });
    else if (f === "starters") {
      const was = (prev.starters || []).map(oneLine).filter(Boolean);
      const now = (cur.starters || []).map(oneLine).filter(Boolean);
      out.push({ field: f, added: now.filter((x) => !was.includes(x)), removed: was.filter((x) => !now.includes(x)) });
    } else if (f === "tools") {
      const was = groupNames(prev.tools);
      const now = groupNames(cur.tools);
      out.push({ field: f, added: now.filter((g) => !was.includes(g)), removed: was.filter((g) => !now.includes(g)),
        toolsAdded: (cur.tools || []).filter((x) => !(prev.tools || []).includes(x)), toolsRemoved: (prev.tools || []).filter((x) => !(cur.tools || []).includes(x)) });
    } else if (["name", "description", "reflexion"].includes(f)) out.push({ field: f, before: String(prev[f] ?? ""), after: String(cur[f] ?? "") });
  }
  return out;
}

const SUGGEST = {
  fr: {
    steps: "Détaille la méthode étape par étape",
    starters: "Propose trois questions pour démarrer",
    formal: "Vouvoie la personne, ton plus formel",
    format: "Réponds avec des titres et des listes courtes",
    sources: "Cite toujours la source de chaque chiffre",
    short: "Des réponses plus courtes, l'essentiel d'abord",
  },
  en: {
    steps: "Spell out the method step by step",
    starters: "Suggest three questions to start with",
    formal: "A more formal tone",
    format: "Answer with headings and short lists",
    sources: "Always cite the source of each figure",
    short: "Shorter answers, the key point first",
  },
};

/** Two or three requests for « Améliorer » that would change this agent (shown when Bird changed nothing): chosen
 *  from what the agent lacks, never a change it already has. */
export function refineSuggestions(agent, lang = "fr") {
  const s = SUGGEST[lang === "en" ? "en" : "fr"];
  const text = String(agent?.instructions || "");
  const out = [];
  if (text.length < 400) out.push(s.steps);
  if ((agent?.starters || []).filter((x) => oneLine(x)).length < 2) out.push(s.starters);
  if (!/\bvous\b|vouvo|formal/i.test(text)) out.push(s.formal);
  if (!/titre|liste|heading|list/i.test(text)) out.push(s.format);
  if ((agent?.tools || []).includes("web_search") && !/source|cite/i.test(text)) out.push(s.sources);
  out.push(s.short);
  return [...new Set(out)].slice(0, 3);
}
