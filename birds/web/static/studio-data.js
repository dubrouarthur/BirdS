// Studio editor. The chat imports studio-core.js directly and skips this file.
import { DEFAULT_TOOLS, LIMITS, TOOL_GROUPS, cleanAgent, cleanSources, emptyAgent, enabledMcpTools, oneLine } from "./studio-core.js";
export * from "./studio-core.js";

export const SKILL_TEMPLATE = {
  fr: "---\nname: ma-competence\ndescription: Ce que fait la compétence et quand l'utiliser, en une phrase.\n---\n\n# Ma compétence\n\n1. Étape…\n",
  en: "---\nname: my-skill\ndescription: What the skill does and when to use it, in one sentence.\n---\n\n# My skill\n\n1. Step…\n",
};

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

// export / import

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

// file names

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

// what changed (the editor's status, the history)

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
  const a = String(before || "").split("\n");
  const b = String(after || "").split("\n");
  // Bound quadratic work without losing edits below the first 400 lines.
  if (a.length > 400 || b.length > 400) return [{ op: "-", text: before }, { op: "+", text: after }];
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

// the skill form (Nom, Quand l'utiliser, Méthode)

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

// the Tester's failures, in words for people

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

// « Sources »: the agent's documents (knowledge bases)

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

// « Améliorer avec Bird »: what changed, what next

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
