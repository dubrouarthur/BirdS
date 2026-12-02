// Bird AI Studio's library: where the agents, skills and MCP servers are kept. Two storages, never mixed:
// « browser » (a visitor: localStorage, the server keeps nothing; a token is held only sealed by the server's key)
// and « account » (a signed-in person: /api/studio/*, Bird's database, tokens stay on the server).
// Besides: the local drafts of the editor (bird.studio.drafts.v1, both storages: a draft is not a version and never
// leaves the browser), and the browser's version history under its own key (bird.studio.v1.hist), read only by
// « Historique ».

import { store } from "./core.js";
import * as D from "./studio-data.js";

const KEY = "bird.studio.v1";
const HIST = "bird.studio.v1.hist";
const DRAFTS = "bird.studio.drafts.v1";
const CACHE = "bird.studio.cache.v1"; // sessionStorage: an account's library, non-secret fields, for an instant open
export const hooks = { headers: () => ({ "Content-Type": "application/json" }) }; // set by app.js (studio-pick.js)
export const lib = { info: null, data: D.emptyLibrary(), storage: "browser", loaded: false, error: null, cached: false };
const listeners = new Set();
export const onChange = (fn) => (listeners.add(fn), () => listeners.delete(fn));
const changed = () => listeners.forEach((fn) => fn(lib));

export class StudioError extends Error {
  constructor(code, message) {
    super(message || code);
    this.code = code;
  }
}

async function api(path, { method = "GET", body, keepalive = false } = {}) {
  let res;
  try {
    res = await fetch(path, {
      method,
      keepalive,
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

// ------------------------------------------------------------------ browser storage

/** The agents without their history (the history has its own key since 12/2026: an older library is split once). */
function readLocal() {
  const raw = store.json(KEY, null);
  if (raw && Array.isArray(raw.agents) && raw.agents.some((a) => Array.isArray(a?.versions) && a.versions.length)) {
    let hist = store.json(HIST, {}) || {};
    for (const a of raw.agents) if (a?.id && a.versions?.length && !hist[a.id]) hist = { ...hist, [a.id]: a.versions.slice(-D.LIMITS.versions) };
    if (writeJson(HIST, hist)) {
      for (const a of raw.agents) if (a) a.versions = [];
      writeJson(KEY, raw);
    }
  }
  return D.readLibrary(raw);
}

const writeJson = (key, value) => store.set(key, JSON.stringify(value));
const strip = (data) => ({ ...data, agents: data.agents.map((a) => ({ ...a, versions: [] })) });

/** Write the browser library (and, for a save, its history). A full storage first drops old versions, then says so:
 *  never « Version N enregistrée » when nothing was written. */
function persist(data, histFn = null) {
  if (lib.storage !== "browser") return;
  if (histFn) {
    let hist = histFn(readHist());
    if (!writeJson(HIST, hist)) {
      hist = D.trimHistory(hist, 3);
      if (!writeJson(HIST, hist) && !writeJson(HIST, D.trimHistory(hist, 1))) throw new StudioError("quota");
    }
  }
  if (!writeJson(KEY, strip(data))) {
    writeJson(HIST, D.trimHistory(readHist(), 1)); // room for the agents themselves
    if (!writeJson(KEY, strip(data))) throw new StudioError("quota");
  }
}
const readHist = () => {
  const got = store.json(HIST, {});
  return got && typeof got === "object" ? got : {};
};

/** Apply a change to the library: written first (browser), shown only once it is kept. */
function commit(data, histFn = null) {
  persist(data, histFn);
  lib.data = data;
  if (lib.storage === "account") cacheAccount();
  changed();
}

function cacheAccount() {
  try {
    // non-secret fields only: agents, skills, servers' public part (an account's tokens never reach the page)
    const servers = lib.data.servers.map(({ id, label, url, auth, tools }) => ({ id, label, url, auth: { kind: auth?.kind || "none", ...(auth?.header ? { header: auth.header } : {}), ...(auth?.saved ? { saved: true } : {}) }, tools }));
    sessionStorage.setItem(CACHE, JSON.stringify({ info: lib.info, data: { ...strip(lib.data), servers } }));
  } catch {
    /* private mode: the next open waits for the network */
  }
}

// ------------------------------------------------------------------ loading

let loading = null;

/** Where things are kept, then the library itself; both requests at once. Never throws: offline, the browser copy
 *  (or the last account copy) is shown, ``lib.error`` says the load failed and the page offers to try again. */
export function load({ force = false } = {}) {
  if (lib.loaded && !force) return Promise.resolve(lib);
  if (loading) return loading;
  loading = (async () => {
    // one round trip: a signed-in person's library comes with the answer (?library=1)
    const [info] = await Promise.allSettled([api("/api/studio?library=1")]);
    const { library, library_error: libError, ...rest } = info.status === "fulfilled" ? info.value || {} : {};
    lib.info = info.status === "fulfilled" ? rest : lib.info || { storage: "browser", tools: D.TOOL_GROUPS.flatMap((g) => g.tools) };
    lib.storage = lib.info.storage === "account" ? "account" : "browser";
    lib.error = null;
    if (lib.storage === "account") {
      if (library && !libError) {
        const got = library;
        lib.data = { v: 1, agents: (got.agents || []).map((a) => ({ ...D.cleanAgent(a), version: a.version, updated_at: (a.updated_at || 0) * 1000, versions: [] })),
          skills: got.skills || [], servers: got.servers || [] };
        cacheAccount();
      } else {
        lib.error = libError || "unreachable"; // the cached copy stays; « Réessayer »
        lib.loaded = false;
        changed();
        return lib;
      }
    } else {
      lib.data = readLocal(); // offline too: the browser copy is whole
    }
    lib.loaded = true;
    lib.cached = false;
    changed();
    return lib;
  })().finally(() => (loading = null));
  return loading;
}

/** At once, before any request: the browser copy, or the account's copy of this session (studio opening, picker). */
export function loadQuick() {
  if (lib.loaded) return lib;
  try {
    const got = JSON.parse(sessionStorage.getItem(CACHE) || "null");
    if (got?.info?.storage === "account" && got.data) {
      lib.info = got.info;
      lib.storage = "account";
      lib.data = { v: 1, agents: (got.data.agents || []).map((a) => ({ ...D.cleanAgent(a), version: a.version, updated_at: a.updated_at, versions: [] })), skills: got.data.skills || [], servers: got.data.servers || [] };
      lib.cached = true;
      return lib;
    }
  } catch {
    /* no session copy */
  }
  lib.data = readLocal();
  return lib;
}

export const findAgent = (id) => lib.data.agents.find((a) => a.id === id) || null;
export const payload = (agent) => D.chatPayload(lib.data, agent);
export const available = () => lib.info?.tools || D.TOOL_GROUPS.flatMap((g) => g.tools);

// ------------------------------------------------------------------ agents

export async function saveAgent(draft) {
  if (lib.storage === "account") {
    const got = await api(`/api/studio/agents/${encodeURIComponent(draft.id)}`, { method: "PUT", body: { agent: D.cleanAgent(draft) } });
    const saved = { ...got.agent, version: got.version, updated_at: Date.now(), versions: [] };
    const agents = lib.data.agents.some((a) => a.id === saved.id) ? lib.data.agents.map((a) => (a.id === saved.id ? saved : a)) : [saved, ...lib.data.agents];
    commit({ ...lib.data, agents });
    return saved;
  }
  const got = D.saveAgent(lib.data, draft);
  if (got.error) throw new StudioError(got.error);
  commit(got.lib, (hist) => D.addHistory(hist, got.agent, got.agent.updated_at));
  return got.agent;
}

/** The versions, newest first: {version, at, name, spec?} (an account's list has no spec: no change summary). */
export async function versions(id) {
  if (lib.storage === "account") {
    const got = await api(`/api/studio/agents/${encodeURIComponent(id)}/versions`);
    return (got.versions || []).map((v) => ({ version: v.version, at: (v.created_at || 0) * 1000, name: v.name, spec: v.spec || null }));
  }
  return [...(readHist()[id] || [])].reverse().map((v) => ({ version: v.version, at: v.at, name: v.spec?.name, spec: v.spec }));
}

/** Restore = a new version made of an old one; the one agent is patched from the answer (no reload). */
export async function restore(id, version) {
  if (lib.storage === "account") {
    const got = await api(`/api/studio/agents/${encodeURIComponent(id)}/restore`, { method: "POST", body: { version } });
    const prev = findAgent(id);
    const saved = { ...D.cleanAgent({ ...(prev || {}), ...(got.agent || {}) }), version: got.version, updated_at: Date.now(), versions: [] };
    commit({ ...lib.data, agents: lib.data.agents.map((a) => (a.id === id ? saved : a)) });
    return saved;
  }
  const spec = (readHist()[id] || []).find((v) => v.version === version)?.spec;
  if (!spec) throw new StudioError("not_found");
  return saveAgent({ ...spec, id });
}

export async function removeAgent(id, { keepalive = false } = {}) {
  if (lib.storage === "account") await api(`/api/studio/agents/${encodeURIComponent(id)}`, { method: "DELETE", keepalive });
  const data = D.deleteAgent(lib.data, id);
  commit(data, (hist) => {
    const { [id]: _gone, ...rest } = hist;
    return rest;
  });
  dropDraft(id);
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
  commit(got.lib, (hist) => D.addHistory(hist, got.agent, got.agent.updated_at));
  return { agent: got.agent, notes: got.notes };
}

// ------------------------------------------------------------------ skills

/** Browser mode only: the server's check (with an account the save itself checks, a 422 says why). */
export async function checkSkill(text, lang = "fr") {
  const local = D.parseSkill(text);
  if (!local.ok || lib.storage === "account") return local;
  try {
    const got = await api("/api/studio/skills/check", { method: "POST", body: { text, lang } });
    return got.ok ? { ok: true, skill: { ...local.skill } } : { ok: false, code: got.code };
  } catch {
    return local; // offline: the page's own rules (the server checks again on every run)
  }
}

export async function saveSkill(skill) {
  if (lib.storage === "account") {
    const got = await api(`/api/studio/skills/${encodeURIComponent(skill.id)}`, { method: "PUT", body: { text: D.skillText(skill) } });
    const saved = { id: got.skill.id, name: got.skill.name, description: got.skill.description, body: got.skill.body };
    commit({ ...lib.data, skills: lib.data.skills.some((s) => s.id === saved.id) ? lib.data.skills.map((s) => (s.id === saved.id ? saved : s)) : [...lib.data.skills, saved] });
    return saved;
  }
  const got = D.saveSkill(lib.data, skill);
  if (got.error) throw new StudioError(got.error);
  commit(got.lib);
  return got.skill;
}

export async function removeSkill(id) {
  if (lib.storage === "account") await api(`/api/studio/skills/${encodeURIComponent(id)}`, { method: "DELETE" });
  commit(D.deleteSkill(lib.data, id));
}

// ------------------------------------------------------------------ MCP servers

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
    commit({ ...lib.data, servers: lib.data.servers.some((s) => s.id === saved.id) ? lib.data.servers.map((s) => (s.id === saved.id ? saved : s)) : [...lib.data.servers, saved] });
    return saved;
  }
  const keep = lib.data.servers.find((s) => s.id === server.id)?.auth?.sealed;
  const auth = { ...clean.auth, ...(clean.auth.kind !== "none" && (sealed || keep) ? { sealed: sealed || keep } : {}) };
  const got = D.saveServer(lib.data, { ...clean, auth });
  if (got.error) throw new StudioError(got.error);
  commit(got.lib);
  return got.server;
}

export async function removeServer(id) {
  if (lib.storage === "account") await api(`/api/studio/servers/${encodeURIComponent(id)}`, { method: "DELETE" });
  commit(D.deleteServer(lib.data, id));
}

// ------------------------------------------------------------------ « Décrivez votre agent »

/** A draft agent from a sentence (the model on the server, or the demo's script): {agent, source, flagged}.
 *  ``current``: the agent being edited (« Améliorer »); its skills and servers come back untouched. */
export function draftAgent(description, current, lang) {
  return api("/api/studio/draft", { method: "POST", body: { description, lang, ...(current ? { current: D.cleanAgent(current) } : {}) } });
}

// ------------------------------------------------------------------ local drafts

const readDrafts = () => store.json(DRAFTS, {}) || {};

/** The editor's draft of an agent: {agent, base, at} or null. */
export const getDraft = (id) => D.readDraft(readDrafts(), id);

/** Keep a draft (debounced by the editor). Returns false when the browser cannot keep it (private mode, full). */
export function putDraft(agent, base) {
  return store.set(DRAFTS, JSON.stringify(D.putDraft(readDrafts(), agent, base)));
}

export function dropDraft(id) {
  const all = readDrafts();
  if (!all[id]) return;
  delete all[id];
  store.set(DRAFTS, JSON.stringify(all));
}

/** Drafts of agents never published (shown in the list as « Brouillon »). */
export function orphanDrafts() {
  const all = D.pruneDrafts(readDrafts());
  return Object.keys(all).filter((id) => !findAgent(id)).map((id) => D.readDraft(all, id)).filter(Boolean);
}
