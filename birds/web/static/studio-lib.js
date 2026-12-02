// Bird AI Studio's library: where the agents, skills and MCP servers are kept. Two storages, never mixed:
// « browser » (a visitor: localStorage, the server keeps nothing; a token is held only sealed by the server's key)
// and « account » (a signed-in person: /api/studio/*, Bird's database, tokens stay on the server).

import { store } from "./core.js";
import * as D from "./studio-data.js";

const KEY = "bird.studio.v1";
export const hooks = { headers: () => ({ "Content-Type": "application/json" }) }; // set by app.js (studio-pick.js)
export const lib = { info: null, data: D.emptyLibrary(), storage: "browser", loaded: false };
const listeners = new Set();
export const onChange = (fn) => (listeners.add(fn), () => listeners.delete(fn));
const changed = () => listeners.forEach((fn) => fn(lib));

class StudioError extends Error {
  constructor(code, message) {
    super(message || code);
    this.code = code;
  }
}

async function api(path, { method = "GET", body } = {}) {
  let res;
  try {
    res = await fetch(path, {
      method,
      headers: { ...hooks.headers(), "Content-Type": "application/json" },
      ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
    });
  } catch {
    throw new StudioError(navigator.onLine === false ? "offline" : "unreachable");
  }
  let data = null;
  try {
    data = await res.json();
  } catch {
    /* empty */
  }
  if (!res.ok) throw new StudioError(data?.detail?.code || `http_${res.status}`, data?.detail?.message);
  return data;
}

function readLocal() {
  return D.readLibrary(store.json(KEY, null));
}
function persist() {
  if (lib.storage === "browser") store.set(KEY, JSON.stringify(lib.data));
}

/** Where things are kept, then the library itself. Never throws: offline, the browser copy is shown. */
export async function load({ force = false } = {}) {
  if (lib.loaded && !force) return lib;
  try {
    lib.info = await api("/api/studio");
  } catch {
    lib.info = lib.info || { storage: "browser", tools: D.TOOL_GROUPS.flatMap((g) => g.tools) };
  }
  lib.storage = lib.info.storage === "account" ? "account" : "browser";
  if (lib.storage === "account") {
    try {
      const got = await api("/api/studio/library");
      lib.data = { v: 1, agents: (got.agents || []).map((a) => ({ ...D.cleanAgent(a), version: a.version, updated_at: (a.updated_at || 0) * 1000, versions: [] })),
        skills: got.skills || [], servers: got.servers || [] };
    } catch {
      lib.data = D.emptyLibrary();
    }
  } else lib.data = readLocal();
  lib.loaded = true;
  changed();
  return lib;
}

/** The browser copy only, at once (the composer's picker at start, before /api/studio answers). */
export function loadQuick() {
  if (!lib.loaded) lib.data = readLocal();
  return lib;
}

export const findAgent = (id) => lib.data.agents.find((a) => a.id === id) || null;
export const payload = (agent) => D.chatPayload(lib.data, agent);
export const available = () => lib.info?.tools || D.TOOL_GROUPS.flatMap((g) => g.tools);

export async function saveAgent(draft) {
  if (lib.storage === "account") {
    const got = await api(`/api/studio/agents/${encodeURIComponent(draft.id)}`, { method: "PUT", body: { agent: D.cleanAgent(draft) } });
    const saved = { ...got.agent, version: got.version, updated_at: Date.now(), versions: [] };
    const agents = lib.data.agents.some((a) => a.id === saved.id)
      ? lib.data.agents.map((a) => (a.id === saved.id ? saved : a))
      : [saved, ...lib.data.agents];
    lib.data = { ...lib.data, agents };
    changed();
    return saved;
  }
  const got = D.saveAgent(lib.data, draft);
  if (got.error) throw new StudioError(got.error);
  lib.data = got.lib;
  persist();
  changed();
  return got.agent;
}

export async function versions(id) {
  if (lib.storage === "account") {
    const got = await api(`/api/studio/agents/${encodeURIComponent(id)}/versions`);
    return (got.versions || []).map((v) => ({ version: v.version, at: (v.created_at || 0) * 1000, name: v.name }));
  }
  return [...(findAgent(id)?.versions || [])].reverse().map((v) => ({ version: v.version, at: v.at, name: v.spec?.name }));
}

export async function restore(id, version) {
  if (lib.storage === "account") {
    const got = await api(`/api/studio/agents/${encodeURIComponent(id)}/restore`, { method: "POST", body: { version } });
    await load({ force: true });
    return findAgent(id) || { ...got.agent, version: got.version };
  }
  const got = D.restoreVersion(lib.data, id, version);
  if (got.error) throw new StudioError(got.error);
  lib.data = got.lib;
  persist();
  changed();
  return got.agent;
}

export async function removeAgent(id) {
  if (lib.storage === "account") await api(`/api/studio/agents/${encodeURIComponent(id)}`, { method: "DELETE" });
  lib.data = D.deleteAgent(lib.data, id);
  persist();
  changed();
}

export async function importAgent(data) {
  const got = D.importAgent(lib.data, data);
  if (got.error) throw new StudioError(got.error);
  if (lib.storage === "account") {
    // the account keeps its own copies: the new skills and servers first, then the agent
    for (const s of got.lib.skills.filter((x) => !lib.data.skills.some((y) => y.id === x.id))) await saveSkill(s);
    for (const s of got.lib.servers.filter((x) => !lib.data.servers.some((y) => y.id === x.id))) await saveServer(s, null);
    return { agent: await saveAgent(got.agent), notes: got.notes };
  }
  lib.data = got.lib;
  persist();
  changed();
  return { agent: got.agent, notes: got.notes };
}

export async function checkSkill(text) {
  const local = D.parseSkill(text);
  if (!local.ok) return local;
  try {
    const got = await api("/api/studio/skills/check", { method: "POST", body: { text } });
    return got.ok ? { ok: true, skill: { ...local.skill } } : { ok: false, code: got.code };
  } catch {
    return local; // offline: the page's own rules (the server checks again on save and on every run)
  }
}

export async function saveSkill(skill) {
  if (lib.storage === "account") {
    const got = await api(`/api/studio/skills/${encodeURIComponent(skill.id)}`, { method: "PUT", body: { text: D.skillText(skill) } });
    const saved = { id: got.skill.id, name: got.skill.name, description: got.skill.description, body: got.skill.body };
    lib.data = { ...lib.data, skills: lib.data.skills.some((s) => s.id === saved.id) ? lib.data.skills.map((s) => (s.id === saved.id ? saved : s)) : [...lib.data.skills, saved] };
    changed();
    return saved;
  }
  const got = D.saveSkill(lib.data, skill);
  if (got.error) throw new StudioError(got.error);
  lib.data = got.lib;
  persist();
  changed();
  return got.skill;
}

export async function removeSkill(id) {
  if (lib.storage === "account") await api(`/api/studio/skills/${encodeURIComponent(id)}`, { method: "DELETE" });
  lib.data = D.deleteSkill(lib.data, id);
  persist();
  changed();
}

/** Connect (on the server) and list the tools. ``token``: typed now; otherwise the saved one is used. */
export async function connect(server, token) {
  const sealed = server.auth?.sealed;
  return api("/api/studio/mcp/connect", {
    method: "POST",
    body: { server: { id: server.id, label: server.label, url: server.url, auth: { kind: server.auth?.kind || "none", ...(server.auth?.header ? { header: server.auth.header } : {}) } },
      ...(token ? { token } : {}), ...(!token && sealed ? { sealed } : {}), lang: document.documentElement.lang === "en" ? "en" : "fr" },
  });
}

/** Save a server and its listed tools. The browser keeps a sealed token at most; an account keeps it server side. */
export async function saveServer(server, token, sealed) {
  const clean = { id: server.id, label: server.label, url: server.url, auth: { kind: server.auth?.kind || "none", ...(server.auth?.header ? { header: server.auth.header } : {}) }, tools: server.tools || [] };
  if (lib.storage === "account") {
    const got = await api(`/api/studio/servers/${encodeURIComponent(server.id)}`, { method: "PUT", body: { server: clean, ...(token ? { token } : { keep_token: true }) } });
    const saved = { ...got.server, tools: clean.tools };
    lib.data = { ...lib.data, servers: lib.data.servers.some((s) => s.id === saved.id) ? lib.data.servers.map((s) => (s.id === saved.id ? saved : s)) : [...lib.data.servers, saved] };
    changed();
    return saved;
  }
  const keep = lib.data.servers.find((s) => s.id === server.id)?.auth?.sealed;
  const auth = { ...clean.auth, ...(clean.auth.kind !== "none" && (sealed || keep) ? { sealed: sealed || keep } : {}) };
  const got = D.saveServer(lib.data, { ...clean, auth });
  if (got.error) throw new StudioError(got.error);
  lib.data = got.lib;
  persist();
  changed();
  return got.server;
}

export async function removeServer(id) {
  if (lib.storage === "account") await api(`/api/studio/servers/${encodeURIComponent(id)}`, { method: "DELETE" });
  lib.data = D.deleteServer(lib.data, id);
  persist();
  changed();
}
