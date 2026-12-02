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
};
export const COLORS = ["cobalt", "teal", "amber", "rose", "violet", "slate"];
export const REFLEXION = ["auto", "colibri", "hirondelle", "faucon", "chouette", "albatros"];
// Bird's built-in tools, in groups the person reads (the toggles); run_python is never offered (not a sandbox)
export const TOOL_GROUPS = [
  { key: "web", tools: ["web_search", "read_page"] },
  { key: "files", tools: ["read_file", "make_document", "make_slides", "make_sheet"] },
  { key: "mail", tools: ["draft_email"] },
  { key: "charts", tools: ["make_chart", "plot_function"] },
  { key: "places", tools: ["find_places", "get_weather", "route_travel", "find_commune", "water_quality", "get_brief"] },
  {
    key: "data",
    tools: ["find_company", "lookup_entity", "convert_currency", "get_quote", "get_statistics", "work_calendar",
      "find_tenders", "find_papers", "check_identifier"],
  },
];
export const DEFAULT_TOOLS = ["web_search", "read_page", "read_file", "make_chart"];
const ID = /^[A-Za-z0-9_-]{6,64}$/;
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
  };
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

/** What a server card shows of its secret: never the value (the browser only ever holds it sealed). */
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
  const { id: _id, skills: _s, mcp: _m, ...rest } = a;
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
