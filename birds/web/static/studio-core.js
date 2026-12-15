// Shared by the chat and Studio. Keep editor-only helpers in studio-data.js.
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
export const oneLine = (s) => String(s ?? "").normalize("NFC").replace(/\s+/g, " ").trim();

// skills (SKILL.md)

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
  const skill = { name, description, body, size };
  if (front.license) skill.license = front.license.slice(0, 120);
  return { ok: true, skill };
}

export function skillText(skill) {
  const license = skill.license ? `license: ${oneLine(skill.license)}\n` : "";
  return `---\nname: ${skill.name}\ndescription: ${oneLine(skill.description)}\n${license}---\n\n${String(skill.body || "").trim()}\n`;
}

// agents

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

// the browser library (local storage)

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

// a chat turn with an agent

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

// Chat, Studio and Arena: SSE

/** Split a buffer of SSE text into JSON events and the unfinished rest. */
export function sseFrames(buffer) {
  const events = [];
  // Normalize after joining reads: the CR and LF may arrive separately.
  let rest = String(buffer || "").replace(/\r\n/g, "\n");
  let cut;
  while ((cut = rest.indexOf("\n\n")) >= 0) {
    const frame = rest.slice(0, cut);
    rest = rest.slice(cut + 2);
    const data = frame.split("\n").filter((l) => l.startsWith("data:")).map((l) => l.slice(5).trimStart()).join("\n");
    if (!data) continue;
    try {
      const event = JSON.parse(data);
      if (typeof event?.type === "string") events.push(event);
    } catch {
      /* not JSON */
    }
  }
  return { events, rest };
}

/** The SSE frames of a stream that ended: the decoder's last bytes and an unfinished last frame (no blank line). */
export function sseFlush(rest) {
  return sseFrames(`${rest || ""}\n\n`).events;
}

/** Read the same JSON event stream in chat, Studio and Arena. A failed read must not flush a partial frame. */
export async function* sseEvents(reader, onByte) {
  const decoder = new TextDecoder();
  let rest = "";
  for (;;) {
    const { value, done } = await reader.read();
    onByte?.(); // heartbeats also keep the chat watchdog alive
    if (done) {
      for (const event of sseFlush(rest + decoder.decode())) yield event;
      return;
    }
    const batch = sseFrames(rest + decoder.decode(value, { stream: true }));
    rest = batch.rest;
    for (const event of batch.events) yield event;
  }
}

// local drafts (never a version, never sent)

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

// the browser's version history (its own key)

/** History kept apart from the agents ({agentId: [{version, at, spec}]}): the chat and the list never read it. */
export function addHistory(hist, agent, now = Date.now()) {
  const list = [...((hist || {})[agent.id] || []), { version: agent.version, at: now, spec: cleanAgent(agent) }].slice(-LIMITS.versions);
  return { ...(hist || {}), [agent.id]: list };
}

/** On a full storage: the oldest versions go first, the last ``keep`` of each agent stay. */
export function trimHistory(hist, keep = 3) {
  return Object.fromEntries(Object.entries(hist || {}).map(([id, list]) => [id, (list || []).slice(-keep)]));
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
