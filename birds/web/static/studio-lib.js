// Separate browser and account libraries. Local drafts never leave the browser.
// Account tokens stay on the server. Browser tokens are sealed with the server key.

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

// browser storage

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
  const next = { ...strip(data), revision: Math.max(Date.now(), revision() + 1) };
  const original = readHist();
  if (histFn) {
    let hist = histFn(original);
    if (!writeJson(HIST, hist)) {
      hist = D.trimHistory(hist, 3);
      if (!writeJson(HIST, hist) && !writeJson(HIST, D.trimHistory(hist, 1))) throw new StudioError("quota");
    }
  }
  if (!writeJson(KEY, next)) {
    writeJson(HIST, D.trimHistory(readHist(), 1));
    if (!writeJson(KEY, next)) {
      writeJson(HIST, original);
      throw new StudioError("quota");
    }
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

// loading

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

// a deletion waits behind « Annuler » (studio.js): the agent is hidden from the page and the picker, never taken out
// of the stored library before it really goes (another save in those seconds keeps it)
export const pendingDeletes = new Set();
export const shownAgents = () => (pendingDeletes.size ? lib.data.agents.filter((a) => !pendingDeletes.has(a.id)) : lib.data.agents);
export function hideAgent(id, hidden = true) {
  if (hidden) pendingDeletes.add(id);
  else pendingDeletes.delete(id);
  changed();
}
export const payload = (agent) => D.chatPayload(lib.data, agent);
export const available = () => lib.info?.tools || D.TOOL_GROUPS.flatMap((g) => g.tools);

// agents

// A Web Lock can change hands before Chromium propagates localStorage to
// another renderer. Order writes with an IndexedDB transaction. Only the
// revision number crosses this boundary, never an agent or a connector.
const revision = () => Number(store.json(KEY, null)?.revision) || 0;
async function ordered(run) {
  if (!globalThis.indexedDB) return run();
  const db = await new Promise((resolve) => {
    const req = indexedDB.open(KEY, 1);
    req.onupgradeneeded = () => req.result.createObjectStore("clock");
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => resolve(null);
  });
  if (!db) return run();
  try {
    return await new Promise((resolve, reject) => {
      const tx = db.transaction("clock", "readwrite");
      const clock = tx.objectStore("clock");
      const get = clock.get(KEY);
      let result;
      tx.onabort = () => reject(new StudioError("quota"));
      tx.oncomplete = () => resolve(result);
      get.onsuccess = () => {
        try {
          const seen = revision();
          // A manual localStorage reset can leave just the clock behind.
          if (get.result > seen && (seen || get.result > Date.now() - 30000))
            throw new StudioError("version_conflict");
          result = run();
          clock.put(revision(), KEY);
        } catch (e) {
          reject(e);
        }
      };
    });
  } finally {
    db.close();
  }
}


function localWrite(write, id, expected) {
  const scope = draftsKey();
  const run = () => {
    if (draftsKey() !== scope) throw new StudioError("generic");
    const data = readLocal();
    if (id && (data.agents.find((a) => a.id === id)?.version || 0) !== expected) throw new StudioError("version_conflict");
    return write(data);
  };
  const locks = globalThis.window?.navigator?.locks;
  return locks ? locks.request(KEY, () => ordered(run)) : ordered(run);
}

const agentPath = (id) => `/api/studio/agents/${encodeURIComponent(id)}`;
async function publish(id, expected, body, restore = false) {
  const scope = draftsKey();
  const got = await api(agentPath(id) + (restore ? "/restore" : ""), {
    method: restore ? "POST" : "PUT", body: { ...body, expected_version: expected },
  });
  const agent = got?.agent;
  if (draftsKey() !== scope || agent?.id !== id || got.version !== expected + 1 ||
      !Object.entries(D.cleanAgent({ id })).every(([k, v]) => Array.isArray(v) ? Array.isArray(agent[k]) : typeof agent[k] === "string"))
    throw new StudioError("generic");
  const saved = { ...D.cleanAgent(agent), version: got.version, updated_at: Date.now(), versions: [] };
  const agents = findAgent(id) ? lib.data.agents.map((a) => a.id === id ? saved : a) : [saved, ...lib.data.agents];
  commit({ ...lib.data, agents });
  return saved;
}

export async function saveAgent(draft, expected = findAgent(draft.id)?.version || 0) {
  if (lib.storage === "account") return publish(draft.id, expected, { agent: D.cleanAgent(draft) });
  return localWrite((data) => saveLocal(D.saveAgent(data, draft)).agent, draft.id, expected);
}

function saveLocal(got) {
  if (got.error) throw new StudioError(got.error);
  commit(got.lib, got.agent && ((hist) => D.addHistory(hist, got.agent, got.agent.updated_at)));
  return got;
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
export async function restore(id, version, expected = findAgent(id)?.version || 0) {
  if (lib.storage === "account") return publish(id, expected, { version }, true);
  const spec = (readHist()[id] || []).find((v) => v.version === version)?.spec;
  if (!spec) throw new StudioError("not_found");
  return saveAgent({ ...spec, id }, expected);
}

export async function removeAgent(id, { keepalive = false, expected = findAgent(id)?.version || 0, draft } = {}) {
  if (lib.storage === "account") {
    const scope = draftsKey();
    const got = await api(agentPath(id) + "?expected_version=" + expected, { method: "DELETE", keepalive });
    if (draftsKey() !== scope || got?.ok !== true) throw new StudioError("generic");
    commit(D.deleteAgent(lib.data, id));
  } else {
    await localWrite((data) => commit(D.deleteAgent(data, id), (hist) => {
      const { [id]: _gone, ...rest } = hist;
      return rest;
    }), id, expected);
  }
  dropDraft(id, draft);
}

export async function importAgent(data) {
  if (lib.storage === "browser") return localWrite((latest) => {
    const { agent, notes } = saveLocal(D.importAgent(latest, data));
    return { agent, notes };
  });
  const got = D.importAgent(lib.data, data);
  if (got.error) throw new StudioError(got.error);
  for (const s of got.lib.skills.filter((x) => !lib.data.skills.some((y) => y.id === x.id))) await saveSkill(s);
  for (const s of got.lib.servers.filter((x) => !lib.data.servers.some((y) => y.id === x.id))) await saveServer(s, null);
  return { agent: await saveAgent(got.agent, 0), notes: got.notes };
}

// skills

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
  return localWrite((data) => saveLocal(D.saveSkill(data, skill)).skill);
}

export async function removeSkill(id) {
  if (lib.storage === "browser") return localWrite((data) => commit(D.deleteSkill(data, id)));
  await api(`/api/studio/skills/${encodeURIComponent(id)}`, { method: "DELETE" });
  commit(D.deleteSkill(lib.data, id));
}

// MCP servers

/** Connect (on the server) and list the tools. ``token``: typed now; otherwise the saved one is used. */
export async function connect(server, token) {
  const sealed = server.auth?.sealed;
  return api("/api/studio/mcp/connect", {
    method: "POST",
    body: { server: { id: server.id, label: server.label, url: server.url, auth: { kind: server.auth?.kind || "none", ...(server.auth?.header ? { header: server.auth.header } : {}) } },
      ...(token ? { token } : {}), ...(!token && sealed ? { sealed } : {}), lang: document.documentElement.lang === "en" ? "en" : "fr" },
  });
}

/** « Tester la connexion »: a new handshake and listing through Bird's server, with the saved token (never typed
 *  again). The saved tool list follows the server's when it changed. → {server, tools, ms, changed}. */
export async function testServer(server) {
  const got = await connect(server, null);
  const tools = got.tools || [];
  const sig = (list) => JSON.stringify((list || []).map((x) => [x.name, x.title, x.description, x.read_only, x.supported, !!x.suspicious]));
  const changed = sig(tools) !== sig(server.tools);
  const saved = changed ? await saveServer({ ...server, tools }, null, null) : server;
  return { server: saved, tools, ms: got.ms, changed };
}

/** The connector library (birds/web/studio/connectors.json): reviewed suggestions, no secret. */
export const connectors = () => api("/api/studio/connectors");

/** Save a server and its listed tools. The browser keeps a sealed token at most; an account keeps it server side. */
export async function saveServer(server, token, sealed) {
  const clean = { id: server.id, label: server.label, url: server.url, auth: { kind: server.auth?.kind || "none", ...(server.auth?.header ? { header: server.auth.header } : {}) }, tools: server.tools || [] };
  if (lib.storage === "account") {
    const got = await api(`/api/studio/servers/${encodeURIComponent(server.id)}`, { method: "PUT", body: { server: clean, ...(token ? { token } : { keep_token: true }) } });
    const saved = { ...got.server, tools: clean.tools };
    commit({ ...lib.data, servers: lib.data.servers.some((s) => s.id === saved.id) ? lib.data.servers.map((s) => (s.id === saved.id ? saved : s)) : [...lib.data.servers, saved] });
    return saved;
  }
  return localWrite((data) => {
    const keep = data.servers.find((s) => s.id === server.id)?.auth?.sealed;
    const auth = { ...clean.auth, ...(clean.auth.kind !== "none" && (sealed || keep) ? { sealed: sealed || keep } : {}) };
    return saveLocal(D.saveServer(data, { ...clean, auth })).server;
  });
}

export async function removeServer(id) {
  if (lib.storage === "browser") return localWrite((data) => commit(D.deleteServer(data, id)));
  await api(`/api/studio/servers/${encodeURIComponent(id)}`, { method: "DELETE" });
  commit(D.deleteServer(lib.data, id));
}

// « Décrivez votre agent »

/** A draft agent from a sentence (the model on the server, or the demo's script): {agent, source, flagged}.
 *  ``current``: the agent being edited (« Améliorer »); its skills and servers come back untouched. */
export function draftAgent(description, current, lang) {
  return api("/api/studio/draft", { method: "POST", body: { description, lang, ...(current ? { current: D.cleanAgent(current) } : {}) } });
}

// local drafts

// Drafts are kept per storage and per owner (bird.studio.drafts.v1:browser, …:account:<hash of the email>): an
// account's drafts never show in the browser library or to the next person on this browser (cleared on sign-out,
// account.js), and the list shows orphan drafts only once the library they belong to is loaded.
const DRAFTS_ACCOUNT = `${DRAFTS}:account:`;
const hash = (text) => {
  let x = 0x811c9dc5;
  for (const ch of String(text || "")) x = Math.imul(x ^ ch.codePointAt(0), 0x01000193) >>> 0;
  return x.toString(36);
};
export const draftsKey = (storage = lib.storage, email = lib.info?.email) => (storage === "account" ? `${DRAFTS_ACCOUNT}${hash(email)}` : `${DRAFTS}:browser`);
store.set(DRAFTS, null); // the first, unscoped key (12/2026, never released): gone
const readDrafts = () => store.json(draftsKey(), {}) || {};

// Remember the exact local revision read or written by each editor. A clean
// editor closing in another tab must not erase a more recent draft.
const draftCopies = new WeakMap();
export function getDraft(id) {
  const all = readDrafts();
  const d = D.readDraft(all, id);
  if (d) draftCopies.set(d.agent, JSON.stringify(all[id]));
  return d;
}

export function putDraft(agent, base) {
  const all = D.putDraft(readDrafts(), agent, base);
  if (!store.set(draftsKey(), JSON.stringify(all))) return false;
  draftCopies.set(agent, JSON.stringify(all[agent.id]));
  return true;
}

export function dropDraft(id, owner) {
  const all = readDrafts();
  if (!all[id] || (owner && draftCopies.get(owner) !== JSON.stringify(all[id]))) return;
  delete all[id];
  store.set(draftsKey(), JSON.stringify(all));
}

/** Drafts of agents never published (shown in the list as « Brouillon »): only once the library is loaded, so an
 *  account's agents still loading never look like orphans. */
export function orphanDrafts() {
  if (!lib.loaded) return [];
  const all = D.pruneDrafts(readDrafts());
  return Object.keys(all).filter((id) => !findAgent(id)).map((id) => D.readDraft(all, id)).filter(Boolean);
}

/** Sign-out or account deleted (account.js): the account's drafts and its session copy leave this browser. */
export function forgetAccount() {
  for (const key of store.keys?.(DRAFTS_ACCOUNT) || []) store.set(key, null);
  try {
    sessionStorage.removeItem(CACHE);
  } catch {
    /* nothing kept */
  }
  if (lib.storage === "account") Object.assign(lib, { info: null, data: D.emptyLibrary(), storage: "browser", loaded: false, cached: false });
}
