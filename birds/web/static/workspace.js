import { accountHistory } from "./chat-memory.js";
// Account sync and memory. Consent, storage and privacy boundaries in docs/SYNC.md.

import { skillText } from "./studio-data.js";
import { load as loadStudio } from "./studio-lib.js";
import { $, announce, button, h, icon, onLocalOrigin, prefsListeners, savePrefs, state, store, t, toast } from "./core.js";
import { legalLinks } from "./account-data.js";
import { STRINGS } from "./i18n.js";
import * as D from "./sync-data.js";
import { WORKSPACE_STRINGS } from "./workspace-i18n.js";

for (const [lang, strings] of Object.entries(WORKSPACE_STRINGS)) Object.assign(STRINGS[lang], strings);

const KEY = "bird.sync";
const POLL_MS = 30_000;
const DEBOUNCE_MS = 350;
let hooks = {};
export const setWorkspaceHooks = (value) => (hooks = value || {});
// Projects listen for pulls, sign-out and unlinks.
export const pullListeners = new Set();
export const signOutListeners = new Set();
export const keepListeners = new Set();
/** Other things made on this device that join the account only with the person's yes, asked with the conversations
 * (step 2): {ready(): Promise (their pull), count(): n, note(nConvs): line, add(nConvs): button | null, settle(yes)}. */
export const adoptProviders = new Set();
const adoptExtra = () => [...adoptProviders].reduce((n, p) => n + (p.count() || 0), 0);
const adoptPending = () => !!ws.adopt && (ws.adopt.length || adoptExtra() || ws.studio);
function studioLocal() {
  const lib = store.json("bird.studio.v1", null);
  return Array.isArray(lib?.agents) && lib.agents.length ? lib : null;
}

function resetConsent() {
  ws.transfer?.abort();
  Object.assign(ws, { answers: {}, changing: null, adopt: null, studio: null, sheetShown: false });
  $("ws-consent")?.close();
}

const ws = {
  account: null, // {email, tier}
  info: null, // the server's « workspace » object (/api/auth/me, GET /api/workspace)
  owner: "",
  st: null, // bird.sync, this device's state of the sync
  timers: new Map(),
  pushing: false,
  failures: 0,
  retryAt: 0,
  quotaFull: false,
  prefsTimer: 0,
  applying: false,
  sheetShown: false,
  answers: {}, // the consent sheet: what was answered on this page
  memory: null, // {items, on, paused, last_run, manual_ok}
  deviceCustom: null, // the device's own custom instructions, shown once under the field
  stopped: false,
};

prefsListeners.add(() => prefsChanged());

const syncOn = () => !!(ws.info?.sync?.on && ws.owner && !onLocalOrigin() && !ws.stopped);
export const syncing = () => syncOn();
export const owner = () => (ws.account ? ws.owner : "");
// Personalization can be enabled globally or per account. Recall requires sync.
export const perso = () => ({
  on: state.health?.personalize === true || !!ws.info?.perso?.on,
  recall: !!ws.info?.perso?.recall && syncOn(),
  memory: !!ws.info?.memory?.available,
  account: !!ws.account,
});
export const memoryRev = () => (ws.info?.memory?.on && !ws.info.memory.paused ? ws.info.memory.rev || 0 : null);

function readState() {
  const s = store.json(KEY, null);
  return s && typeof s === "object" ? { pending: {}, cursor: 0, epoch: 0, ...s } : null;
}
function saveState() {
  if (ws.st) store.set(KEY, JSON.stringify(ws.st));
}

export const ownerHeaders = () => ws.owner ? { "X-Bird-Workspace": ws.owner } : {};
async function api(path, { method = "GET", body, signal, keepalive = false } = {}) {
  const expected = ws.owner;
  let r;
  try {
    r = await fetch(path, {
      method,
      cache: "no-store",
      keepalive, signal,
      headers: { ...ownerHeaders(), ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    return { ok: false, status: 0, data: null };
  }
  let data = null;
  try {
    data = r.status === 204 ? null : await r.json();
  } catch {
    /* empty */
  }
  if (expected !== ws.owner) return { ok: false, status: 0, data: null };
  if (expected && (r.status === 401 || r.status === 412)) {
    document.dispatchEvent(new Event("bird:expired"));
    return { ok: false, status: 0, data: null };
  }
  return { ok: r.ok, status: r.status, data };
}

// start, sign-in, sign-out

export async function initWorkspace(account, info) {
  if (ws.account?.email !== account?.email) resetConsent();
  ws.account = account || null;
  ws.info = account ? info || null : null;
  if (!account) {
    ws.owner = "";
    state.wsOwner = "";
    return;
  }
  const owner = await D.ownerOf(account.email);
  if (ws.account !== account) return;
  ws.owner = owner;
  state.wsOwner = ws.owner;
  if (!info || onLocalOrigin()) return hooks.renderSidebar?.();
  let st = readState();
  if (!st || st.owner !== ws.owner) st = { owner: ws.owner, epoch: info.epoch, cursor: 0, pending: {}, last: 0, device: deviceId() };
  if (st.epoch !== info.epoch) {
    // « Effacer mes conversations synchronisées » or « Désactiver » elsewhere: this device stops, keeps its copies
    keepHere();
    st = { ...st, epoch: info.epoch, cursor: 0, pending: {}, last: 0 };
    ws.stopped = !info.sync?.on;
  }
  ws.st = st;
  saveState();
  hooks.renderSidebar?.();
  if (info.sync?.on) {
    ws.stopped = false;
    await firstPull();
    if (accountHistory && owner === ws.owner && syncOn()) retireCache(owner);
  }
  if (info.memory?.on) maybeRefreshMemory();
  if (D.consentDue(info, { busy: state.busy, shown: ws.sheetShown })) openConsent();
  watch();
}

// Drop only old, acknowledged cache entries of this authenticated account.
// A legacy draft, unsent edit or local-only history may be its only copy.
function retireCache(owner) {
  try {
    const sync = JSON.parse(localStorage.getItem(KEY) || "null");
    if (sync?.owner !== owner || !sync.pending || sync.epoch !== ws.st.epoch) return;
    const old = JSON.parse(localStorage.getItem("bird.convs") || "[]");
    const keep = old.filter(e => {
      if (!e?.id || e.own !== owner || !e.rev || e.device || sync.pending[e.id] ||
          localStorage.getItem("bird.draft." + e.id)) return true;
      // Never discard content that the server hasn't acknowledged.
      const remote = state.convs.find(r => r.id === e.id && r.own === owner);
      if (!remote || remote.rev !== e.rev || remote.updated !== e.updated) return true;
      localStorage.removeItem("bird.conv." + e.id);
      if (localStorage.getItem("bird.current") === e.id) localStorage.removeItem("bird.current");
      return false;
    });
    if (keep.length !== old.length) {
      if (keep.length) localStorage.setItem("bird.convs", JSON.stringify(keep));
      else {
        localStorage.removeItem("bird.convs");
        localStorage.removeItem(KEY);
      }
    }
  } catch { /* An older cache may be corrupt or storage disabled. */ }
}

function deviceId() {
  const a = new Uint8Array(6);
  globalThis.crypto?.getRandomValues?.(a);
  return [...a].map((b) => b.toString(16).padStart(2, "0")).join("");
}

/** The synced conversations stay on this device, as its own (never sent again under this epoch). */
function keepHere() {
  let n = 0;
  state.convs = state.convs.map((e) => {
    if (e.own !== ws.owner) return e;
    n++;
    const { own, rev, remote, ...rest } = e;
    return remote ? null : { ...rest, device: true };
  }).filter(Boolean);
  if (n) hooks.saveIndex?.();
  ws.stopped = true;
  for (const fn of keepListeners) fn({ owner: ws.owner });
}

// Sign-out always clears the tab, never the server. Drain a just-finished
// turn before the cookie disappears. Never claim a failed save succeeded.
export const waiting = () => !!Object.keys(ws.st?.pending || {}).length;
export async function signingOut() {
  if (syncOn() && waiting()) {
    const end = Date.now() + 4000;
    const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
    while (ws.pushing && Date.now() < end) await pause(50);
    if (waiting() && !ws.pushing) await Promise.race([push(), pause(Math.max(0, end - Date.now()))]);
  }
  const risk = waiting() || hooks.runningIds?.().length || state.convs.some(e => !e.rev || e.device);
  return { go: !risk || window.confirm(t("ws.out.unsaved")), remove: true };
}

export function signedOut(remove) {
  resetConsent();
  const synced = !!ws.info?.sync?.on;
  const oldOwner = ws.owner;
  if (remove && ws.owner) {
    for (const e of state.convs) if (e.own === ws.owner) store.set(`bird.conv.${e.id}`, null);
    state.convs = state.convs.filter((e) => e.own !== ws.owner);
    store.set(KEY, null);
    if (state.conv && !state.convs.some((e) => e.id === state.conv.id) && state.conv.turns?.length) hooks.openConv?.(null);
    hooks.saveIndex?.();
  }
  clearTimeout(ws.prefsTimer);
  for (const timer of ws.timers.values()) clearTimeout(timer);
  ws.timers.clear();
  Object.assign(ws, { account: null, info: null, owner: "", st: null, memory: null, stopped: false, deviceCustom: null });
  for (const fn of signOutListeners) fn({ remove, owner: oldOwner });
  state.wsOwner = "";
  if (remove && synced && state.prefs.custom) {
    // Remove account instructions from a shared device.
    state.prefs.custom = { on: false, about: "", style: "" };
    savePrefs(); // the sync is off by now (no account): nothing is sent
  }
  hooks.renderSidebar?.();
}

// pull

let pulling = null;
export function pull() {
  if (!syncOn() || pulling) return pulling || Promise.resolve();
  pulling = (async () => {
    let more = true;
    let guard = 0;
    while (more && guard++ < 50) {
      const { ok, status, data } = await api(`/api/workspace/changes?since=${ws.st.cursor || 0}&limit=200`);
      if (!ok) {
        if (status === 403 || status === 404) await refreshInfo();
        return;
      }
      if (data.epoch !== ws.st.epoch) {
        keepHere();
        return;
      }
      if (data.reset) {
        ws.st.cursor = 0;
        saveState();
        continue;
      }
      applyChanges(data.items || []);
      ws.st.cursor = data.cursor || ws.st.cursor;
      ws.st.last = Date.now();
      saveState();
      more = !!data.more;
    }
  })().finally(() => {
    pulling = null;
    paintSync();
    for (const fn of pullListeners) fn();
  });
  return pulling;
}

function applyChanges(items) {
  if (!items.length) return;
  const got = D.mergeIndex(state.convs, items, ws.owner, ws.st.pending);
  for (const id of got.drop) {
    store.set(`bird.conv.${id}`, null);
    delete ws.st.pending[id];
  }
  for (const id of got.forks) forkLocal(id, null);
  const open = hooks.currentId?.();
  for (const id of got.changed) {
    if (id === open && !(hooks.runningIds?.() || []).includes(id)) continue; // the open one is fetched below
    if (id !== open) store.set(`bird.conv.${id}`, null);
  }
  state.convs = got.index.filter((e) => !got.forks.includes(e.id) || store.get(`bird.conv.${e.id}`));
  hooks.saveIndex?.();
  if (got.drop.includes(open)) hooks.openConv?.(null);
  else if (got.changed.includes(open) && !(hooks.runningIds?.() || []).includes(open))
    fetchBody(open).then((conv) => conv && hooks.reopen?.(open));
}

// Cache a remote conversation on first open.
export async function fetchBody(id) {
  if (!syncOn() || !state.convs.some(e => e.id === id && e.own === ws.owner)) return null;
  const { ok, data } = await api(`/api/workspace/convs/${encodeURIComponent(id)}`);
  if (!ok || !data?.conv || !syncOn() || !state.convs.some(e => e.id === id && e.own === ws.owner)
      || ws.st.pending[id] === "put") return null;
  const conv = { ...data.conv, id };
  if (!store.set(`bird.conv.${id}`, JSON.stringify(conv))) {
    evictOne(id);
    store.set(`bird.conv.${id}`, JSON.stringify(conv));
  }
  state.convs = state.convs.map((e) => (e.id === id ? { ...e, rev: data.rev, remote: false } : e));
  hooks.saveIndex?.();
  return conv;
}

/** Storage full: drop one synced body (safe on the server), oldest first; its id, or null. */
export function evictOne(except = null) {
  if (!ws.st) return null;
  const id = D.evictable(state.convs, ws.st.pending, except || hooks.currentId?.(), ws.owner)[0];
  if (!id) return null;
  store.set(`bird.conv.${id}`, null);
  state.convs = state.convs.map((e) => (e.id === id ? { ...e, remote: true } : e));
  store.set("bird.convs", JSON.stringify(state.convs));
  return id;
}

// push

function eligibleEntry(entry, conv) {
  return D.eligible(conv, entry, { on: syncOn(), owner: ws.owner, localOrigin: onLocalOrigin() });
}

// Local-only branches include unadopted, oversized and other accounts’ chats.
export function keptHere(id) {
  const entry = state.convs.find((e) => e.id === id);
  if (!entry) return false;
  if (entry.device) return true;
  return syncOn() && !!ws.owner && entry.own !== ws.owner;
}

// Debounce local edits until the reply ends.
export function touch(conv) {
  if (!syncOn() || !conv?.id) return;
  const entry = state.convs.find((e) => e.id === conv.id);
  if (!entry) return;
  if (D.deviceOnly(conv) && !entry.device) {
    entry.device = true; // Bird local or one's own server answered here: it never leaves this device
    store.set("bird.convs", JSON.stringify(state.convs));
    return;
  }
  if (!eligibleEntry(entry, conv)) return;
  entry.own = ws.owner;
  queue(conv.id, "put");
}

// Propagate a tombstone after the undo window.
export function removed(id, entry) {
  if (!syncOn() || !entry || entry.own !== ws.owner) return;
  queue(id, entry.rev ? "del" : null);
}

// Last write wins for metadata only.
export function flagged(id) {
  if (!syncOn()) return;
  const entry = state.convs.find((e) => e.id === id);
  if (!entry || entry.own !== ws.owner || !entry.rev) return;
  entry.flagsAt = Date.now();
  if (ws.st.pending[id] !== "put") queue(id, "flags");
}

const mutations = new Map();
function queue(id, op) {
  if (!ws.st) return;
  mutations.set(id, (mutations.get(id) || 0) + 1);
  if (op === null) delete ws.st.pending[id];
  else if (!(op === "flags" && ws.st.pending[id] === "put")) ws.st.pending[id] = op;
  saveState();
  clearTimeout(ws.timers.get("push"));
  ws.timers.set("push", setTimeout(push, DEBOUNCE_MS));
  paintSync();
}

export function flushSaved() {
  if (!waiting() || !syncOn()) return;
  clearTimeout(ws.timers.get("push"));
  void push();
}

async function push() {
  if (!syncOn() || ws.pushing || !navigator.onLine) return;
  if (Date.now() < ws.retryAt) return schedule(ws.retryAt - Date.now());
  ws.pushing = true;
  try {
    const running = new Set(hooks.runningIds?.() || []);
    const ids = Object.keys(ws.st.pending).filter((id) => !running.has(id));
    // two at a time
    for (let i = 0; i < ids.length; i += 2) {
      const results = await Promise.all(ids.slice(i, i + 2).map(sendOne));
      if (!ws.st) return;
      if (results.includes("retry")) {
        ws.failures++;
        ws.retryAt = Date.now() + D.backoff(ws.failures);
        schedule(D.backoff(ws.failures));
        return;
      }
      if (results.includes("quota")) break;
    }
    ws.failures = 0;
    if (ids.length) refreshInfo(); // the space used, after what was sent

  } finally {
    ws.pushing = false;
    if (syncOn() && waiting() && !ws.quotaFull && !ws.failures) schedule(1000);
    saveState();
    paintSync();
  }
}

function schedule(ms) {
  clearTimeout(ws.timers.get("push"));
  ws.timers.set("push", setTimeout(push, Math.max(500, ms)));
}

async function sendOne(id) {
  const op = ws.st.pending[id];
  const entry = state.convs.find((e) => e.id === id);
  const done = () => (delete ws.st.pending[id], "ok");
  if (op === "del") {
    const r = await api(`/api/workspace/convs/${encodeURIComponent(id)}`, { method: "DELETE" });
    return r.ok || r.status === 404 ? done() : r.status === 0 || r.status >= 429 ? "retry" : done();
  }
  if (!entry) return done();
  if (op === "flags") {
    const r = await api(`/api/workspace/convs/${encodeURIComponent(id)}/flags`, {
      method: "PATCH",
      body: { pin: entry.pin || null, arch: entry.arch || null, title: entry.title || "", project: entry.project || "", at: entry.flagsAt || Date.now() },
    });
    if (r.ok) entry.rev = r.data.rev;
    store.set("bird.convs", JSON.stringify(state.convs));
    return r.ok || r.status === 404 ? done() : r.status === 0 || r.status >= 429 ? "retry" : done();
  }
  const conv = hooks.loadConv?.(id);
  if (!conv || !eligibleEntry(entry, conv)) return done();
  return putConv(entry, conv, entry.rev || 0, 0);
}

async function putConv(entry, conv, base, depth) {
  const id = entry.id;
  const version = mutations.get(id);
  const body = { base_rev: base, updated: entry.updated || Date.now(), meta: D.metaOf(entry, conv), conv: D.slimForSync(hooks.slim(conv)) };
  const keepalive = document.hidden && JSON.stringify(body).length < 15000;
  const r = await api(`/api/workspace/convs/${encodeURIComponent(id)}`, { method: "PUT", body, keepalive });
  if (r.ok) {
    setEntry(id, { rev: r.data.rev, own: ws.owner, remote: false });
    if (mutations.get(id) === version) delete ws.st.pending[id];
    else schedule(0);
    ws.quotaFull = false;
    return "ok";
  }
  if (r.status === 413) {
    if (r.data?.detail?.code === "quota") {
      ws.quotaFull = true;
      return "quota";
    }
    setEntry(id, { device: true }); // too large to travel: it stays here
    delete ws.st.pending[id];
    return "ok";
  }
  if (r.status === 409 && depth < 2) return resolveConflict(entry, conv, r.data?.detail || {}, depth);
  if (r.status === 0 || r.status >= 429) return "retry";
  setEntry(id, { device: true });
  delete ws.st.pending[id];
  return "ok";
}

// Merge prefixes. Fork divergent conversations to keep both edits.
async function resolveConflict(entry, conv, detail, depth) {
  if (detail.deleted) {
    forkLocal(entry.id, conv);
    return "ok";
  }
  const { ok, data } = await api(`/api/workspace/convs/${encodeURIComponent(entry.id)}`);
  if (!ok) return "retry";
  const how = D.resolve(conv.turns, data.conv?.turns);
  if (how === "push") return putConv(entry, conv, data.rev, depth + 1);
  if (how === "fork") forkLocal(entry.id, conv);
  takeServer(entry.id, data);
  delete ws.st.pending[entry.id];
  return "ok";
}

function takeServer(id, data) {
  store.set(`bird.conv.${id}`, JSON.stringify({ ...data.conv, id }));
  setEntry(id, { rev: data.rev, remote: false, title: data.meta?.title ?? undefined, updated: data.updated });
  if (hooks.currentId?.() === id) hooks.reopen?.(id);
}

function forkLocal(id, conv) {
  const local = conv || hooks.loadConv?.(id);
  const entry = state.convs.find((e) => e.id === id);
  if (!local || !entry) return;
  const nid = `c${Date.now().toString(36)}${Math.random().toString(36).slice(2, 7)}`;
  const title = t("ws.copy.title", { title: entry.title || t("side.untitled") });
  const copy = { ...hooks.slim(local), id: nid, title, titled: true, cid: undefined };
  store.set(`bird.conv.${nid}`, JSON.stringify(copy));
  state.convs = [{ ...entry, id: nid, title, rev: 0, own: ws.owner, remote: false }, ...state.convs.filter((e) => e.id !== nid)];
  if (ws.st) ws.st.pending[nid] = "put";
  store.set("bird.convs", JSON.stringify(state.convs));
  toast(t("ws.copy.made"), "info");
}

function setEntry(id, patch) {
  state.convs = state.convs.map((e) => {
    if (e.id !== id) return e;
    const out = { ...e };
    for (const [k, v] of Object.entries(patch)) if (v !== undefined) out[k] = v;
    return out;
  });
  store.set("bird.convs", JSON.stringify(state.convs));
  hooks.renderSidebar?.();
}

// first pull, adoption, settings

// Hosted sync state lives in this tab. Offer the import when enabling sync,
// never on each reload. The settings action remains available at any time.
async function firstPull(offerStudio = !accountHistory) {
  const owner = ws.owner;
  await pull();
  if (!syncOn() || owner !== ws.owner) return;
  await pullSettings();
  const local = state.convs.filter((e) => !e.own && !e.device && store.get(`bird.conv.${e.id}`));
  const mine = local.filter((e) => eligibleEntry(e, hooks.loadConv?.(e.id)));
  await Promise.all([...adoptProviders].map((p) => p.ready?.().catch(() => null)));
  if (!syncOn() || owner !== ws.owner || ws.adopt) return;
  const convs = ws.st.adoptAsked ? [] : mine;
  const studio = offerStudio && !ws.st.studioAsked && !ws.st.studioMoved && studioLocal();
  if (convs.length || adoptExtra() || studio) offerAdoption(convs, studio);
  push();
}

async function pullSettings() {
  const owner = ws.owner;
  const { ok, data } = await api("/api/workspace/prefs");
  if (!ok || !syncOn() || owner !== ws.owner) return;
  ws.st.prefsRev = data?.rev || 0;
  const localOut = D.settingsOut(state.prefs, hooks.settings?.() || {});
  const m = D.mergeSettings(localOut, data?.prefs);
  if (m.push) return pushSettings();
  ws.deviceCustom = m.keepLocal;
  applySettings(m.apply);
  if (m.pushAfter) return pushSettings();
}

function applySettings(p) {
  if (!p) return;
  ws.applying = true;
  try {
    if (p.lang) state.prefs.lang = p.lang;
    if (p.theme) state.prefs.theme = p.theme;
    if (typeof p.thinking === "boolean") state.prefs.thinking = p.thinking;
    if (p.custom) state.prefs.custom = { ...p.custom };
    if (p.voice) state.prefs.voice = { ...p.voice }; // « Votre ton »: the account's (docs/PERSONALIZATION.md)
    if (p.defaults) state.prefs.defaults = { ...p.defaults };
    savePrefs();
    hooks.applySettings?.(p);
  } finally {
    ws.applying = false;
  }
}

export function prefsChanged() {
  if (!syncOn() || ws.applying) return;
  clearTimeout(ws.prefsTimer);
  ws.prefsTimer = setTimeout(pushSettings, 1000);
}

async function pushSettings(again = true) {
  if (!syncOn()) return;
  const extra = hooks.settings?.() || {};
  if (!ws.info?.sync?.footprint) delete extra.footprint;
  const prefs = D.settingsOut(state.prefs, extra);
  const r = await api("/api/workspace/prefs", { method: "PUT", body: { base_rev: ws.st.prefsRev || 0, updated: Date.now(), prefs } });
  if (r.ok) {
    ws.st.prefsRev = r.data.rev;
    saveState();
  } else if (r.status === 409 && again) {
    ws.st.prefsRev = r.data?.detail?.rev || 0; // the latest change here wins: written again on the new revision
    return pushSettings(false);
  }
}

function offerAdoption(list, studio = null) {
  ws.studio = studio;
  ws.adopt = list;
  const dlg = $("ws-consent");
  if (!dlg?.open || !questionsLeft()) openConsent({ step: 2 });
}

// Also offer newly imported projects.
export function askAdoption() {
  if (!syncOn() || ws.adopt || !adoptExtra()) return;
  offerAdoption([]);
}

function adopt(yes) {
  const list = ws.adopt || [];
  if (ws.studio) ws.st.studioAsked = true;
  ws.studio = null;
  ws.adopt = null;
  if (list.length) ws.st.adoptAsked = true;
  for (const p of adoptProviders) p.settle(yes);
  for (const e of list) {
    const entry = state.convs.find((x) => x.id === e.id);
    if (!entry) continue;
    if (yes) {
      entry.own = ws.owner;
      ws.st.pending[e.id] = "put";
    } else entry.device = true;
  }
  store.set("bird.convs", JSON.stringify(state.convs));
  saveState();
  hooks.renderSidebar?.();
  if (yes && list.length) push();
  paintSync();
}

// Copy only the agents shown at consent and their linked skills. Never include
// credentials, server definitions, local sources, drafts or history.
async function copyStudio(signal) {
  const lib = ws.studio;
  const agents = lib.agents.map(a => {
    const spec = { mcp: [], knowledge: [] };
    for (const key of ["id", "name", "description", "instructions", "color", "reflexion", "starters", "tools", "skills"]) {
      const value = a[key];
      if (value === undefined) continue;
      if (typeof value !== "string" && !(Array.isArray(value) && value.every(v => typeof v === "string"))) throw Error();
      spec[key] = value;
    }
    return spec;
  });
  const needed = new Set(agents.flatMap(a => a.skills));
  const skills = (lib.skills || []).filter(s => needed.has(s.id)).map(s => ({ id: s.id, text: skillText(s) }));
  const body = { owner: ws.owner, agents, skills };
  const { ok, data, status } = await api("/api/studio/import", { method: "POST", body, signal });
  if (ok && data?.ok === true && ["agents", "skills"].every(k => Array.isArray(data[k]) &&
      data[k].length === body[k].length && data[k].every((id, i) => id === body[k][i].id))) return;
  if (data?.detail?.code === "import_conflict") return "ws.step2.conflict";
  return status === 409 || status === 422 ? "ws.step2.review" : "ws.step2.failed";
}

// watching

let watching = false;
function watch() {
  if (watching) return;
  watching = true;
  document.addEventListener("visibilitychange", () => document.visibilityState === "visible" && syncOn() && (pull(), push()));
  window.addEventListener("online", () => syncOn() && ((ws.retryAt = 0), pull(), push()));
  setInterval(() => document.visibilityState === "visible" && syncOn() && pull(), POLL_MS);
}

async function refreshInfo() {
  const { ok, data } = await api("/api/workspace");
  if (ok && data) {
    ws.info = { ...ws.info, ...data };
    if (!data.sync?.on && ws.st?.cursor) keepHere();
  } else ws.info = { ...(ws.info || {}), sync: { ...(ws.info?.sync || {}), on: false } };
  paintSync();
}

// consent sheet

export function openConsent({ step = 1 } = {}) {
  ws.sheetShown = true;
  let dlg = $("ws-consent");
  if (!dlg) {
    dlg = h("dialog", { id: "ws-consent", class: "ws-sheet", "aria-labelledby": "ws-consent-title", "aria-modal": "true" });
    dlg.addEventListener("cancel", (e) => {
      e.preventDefault();
      ws.transfer?.abort();
      laterBoth();
      dlg.close();
    });
    dlg.addEventListener("close", () => {
      if ($("ws-studio-import")?.offsetWidth) $("ws-studio-import").focus({ preventScroll: true });
      else if (!document.querySelector("dialog[open]")) $("composer-input")?.focus({ preventScroll: true });
    });
    document.body.append(dlg);
  }
  paintConsent(step);
  if (!dlg.open) dlg.showModal();
  dlg.querySelector("[data-ws-focus]")?.focus();
}

function adoptionCard(dlg) {
  const list = ws.adopt, n = list.length, k = ws.studio?.agents?.length;
  const extra = [...adoptProviders].filter(p => p.count());
  const label = n ? t(n === 1 ? "ws.step2.add.one" : "ws.step2.add", { n }) : extra[0]?.add(n);
  const agents = k && t(k === 1 ? "ws.step2.agent" : "ws.step2.agents", { k, name: ws.studio.agents[0]?.name });
  const pick = k && label ? h("input", { type: "checkbox", id: "ws-studio-add", "aria-describedby": "ws-scope" }) : null;
  const error = h("p", { class: "ws-error", role: "alert", hidden: true });
  const submit = button("btn-primary", "", label || t("ws.step2.copy"), accept, { "data-ws-focus": "", "data-act": "ws-adopt" });
  const keep = button("btn-outline", "", t("ws.step2.keep"), () => (adopt(false), dlg.close()), { "data-act": "ws-keep" });
  if (pick) pick.onchange = () => {
    error.hidden = true;
    submit.textContent = pick.checked ? t("ws.step2.copy") : label;
  };
  async function accept() {
    if (list !== ws.adopt || !syncOn() || ws.transfer) return;
    if (k && (!pick || pick.checked)) {
      submit.textContent = t("ws.step2.busy");
      keep.textContent = t("ws.close");
      const ctrl = ws.transfer = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), 20000);
      error.hidden = true;
      submit.disabled = keep.disabled = true;
      if (pick) pick.disabled = true;
      const failed = await copyStudio(ctrl.signal).catch(() => "ws.step2.review");
      clearTimeout(timer);
      ws.transfer = null;
      if (list !== ws.adopt || !dlg.open) return;
      if (!syncOn()) return resetConsent();
      if (failed) {
        error.textContent = t(failed);
        error.hidden = false;
        submit.disabled = keep.disabled = false;
        if (failed === "ws.step2.failed") {
          if (pick) pick.disabled = false;
          submit.textContent = t("turn.retry");
        } else if (pick) {
          pick.checked = false;
          submit.textContent = label;
        } else {
          const view = button("btn-primary", "", t("ws.step2.open"), () => {
            adopt(false);
            dlg.close();
            loadStudio({ force: true });
            $("nav-studio").click();
          });
          submit.replaceWith(view);
          view.focus();
          return;
        }
        submit.focus();
        return;
      }
      ws.st.studioMoved = true;
      loadStudio({ force: true }).catch(() => {});
    }
    adopt(true);
    dlg.close();
  }
  dlg.replaceChildren(h("div", { class: "ws-card" },
    h("div", { class: "ws-grip", "aria-hidden": "true" }),
    h("h2", { id: "ws-consent-title", class: "ws-title", text: n ? t("ws.step2.title") : extra.length ? t("ws.step2.title.other") : agents }),
    n ? h("p", { class: "ws-body", text: t(n === 1 ? "ws.step2.body.one" : "ws.step2.body", { n }) }) : null,
    ...extra.map(p => h("p", { class: "ws-body", "data-adopt": "extra", text: p.note(n) })),
    pick && h("label", { class: "check" }, pick, h("span", { class: "check-title", text: agents })),
    k && h("p", { class: "ws-body", id: "ws-scope", text: t("ws.step2.scope") }),
    k > 1 && h("details", { class: "ws-more" }, h("summary", { text: t("ws.step2.list") }),
      h("ul", { class: "ws-examples" }, ws.studio.agents.map(a => h("li", { text: a?.name })))),
    error, h("div", { class: "ws-actions ws-actions-col" }, submit, keep)));
}

function paintConsent(step) {
  const dlg = $("ws-consent");
  if (!dlg) return;
  if (step === 2 && adoptPending()) return adoptionCard(dlg);
  const info = ws.info || {};
  const extra = (kind) =>
    kind === "memory"
      ? [
          h("ul", { class: "ws-examples", "aria-label": t("ws.mem.examples") }, ["ws.mem.ex1", "ws.mem.ex2", "ws.mem.ex3"].map((k) => h("li", { text: t(k) }))),
          h("p", { class: "ws-trust" }, icon("shield"), h("span", { text: t("ws.mem.trust") })),
        ]
      : [h("details", { class: "ws-more" }, h("summary", { text: t("ws.sync.never") }), h("p", { class: "ws-body", text: t("ws.sync.never.body") }))]; // prettier-ignore
  const row = (kind, q, body, available) => {
    if (!available) return null;
    const chosen = ws.changing === kind ? null : ws.answers[kind];
    return h(
      "section",
      { class: `ws-q${chosen ? " is-done" : ""}`, "aria-labelledby": `ws-q-${kind}` },
      h("div", { class: "ws-q-icon", "aria-hidden": "true" }, icon(kind === "sync" ? "monitor" : "spark")),
      h(
        "div",
        { class: "ws-q-text" },
        h("h3", { id: `ws-q-${kind}`, class: "ws-q-title", text: t(q) }),
        h("p", { class: "ws-body", text: t(body) }),
        ...extra(kind),
        chosen
          ? h(
              "div",
              { class: "ws-chosen-row" },
              h("p", { class: `ws-chosen ws-chosen-${chosen}`, role: "status" }, icon(chosen === "yes" ? "check" : "minus"), h("span", { text: t(`ws.chosen.${chosen}`) })),
              h("button", { class: "link ws-change", type: "button", text: t("ws.change"), "aria-label": t("ws.change.aria", { q: t(q) }), "data-act": `ws-${kind}-change`, onclick: () => ((ws.changing = kind), paintConsent(1), $("ws-consent")?.querySelector(`[data-act="ws-${kind}-yes"]`)?.focus()) }),
            )
          : h(
              "div",
              { class: "ws-actions" },
              button("btn-primary", "", t("ws.yes"), () => answer(kind, true), { "data-act": `ws-${kind}-yes`, "data-ws-focus": kind === firstOpen() ? "" : null }),
              button("btn-outline", "", t("ws.no"), () => answer(kind, false), { "data-act": `ws-${kind}-no` }),
            ),
      ),
    ); // prettier-ignore
  };
  const legal = legalLinks(state.health?.site_url, state.prefs.lang);
  const left = questionsLeft();
  dlg.replaceChildren(
    h(
      "div",
      { class: "ws-card" },
      h("div", { class: "ws-grip", "aria-hidden": "true" }),
      h("div", { class: "ws-head" }, h("h2", { id: "ws-consent-title", class: "ws-title", text: t("ws.title") }), button("btn-quiet btn-icon ws-x", "cross", t("ws.close"), () => (laterBoth(), dlg.close()))),
      h("p", { class: "ws-lead", text: t("ws.lead") }),
      row("sync", "ws.sync.q", "ws.sync.body", info.sync?.available && (!info.sync?.decided || ws.answers.sync)),
      row("memory", "ws.mem.q", "ws.mem.body", info.memory?.available && (!info.memory?.decided || ws.answers.memory)),
      h(
        "div",
        { class: "ws-foot" },
        h("p", null, h("span", { text: `${t("ws.foot")} ` }), legal && h("a", { href: `${legal.privacy}#d-sync`, target: "_blank", rel: "noopener", text: t("ws.privacy") })),
        left
          ? h(
              "div",
              { class: "ws-later" },
              button("btn-outline", "", t("ws.later.both"), () => (laterBoth(), dlg.close()), { "data-act": "ws-later-both", "aria-describedby": "ws-again" }),
              h("p", { id: "ws-again", class: "ws-again", text: t("ws.again") }),
            )
          : button("btn-primary", "", t("ws.done"), () => dlg.close(), { "data-act": "ws-done" }),
      ),
    ),
  ); // prettier-ignore
}

function firstOpen() {
  const info = ws.info || {};
  if (info.sync?.available && !info.sync?.decided && !ws.answers.sync) return "sync";
  return "memory";
}

function questionsLeft() {
  return ws.changing || ["sync", "memory"].some(k => ws.info?.[k]?.available && !ws.info[k].decided && !ws.answers[k]);
}

async function answer(kind, value) {
  const owner = ws.owner, dlg = $("ws-consent");
  const card = dlg?.open && dlg.querySelector(".ws-card");
  if (card) {
    if (card.hasAttribute("aria-busy")) return;
    card.setAttribute("aria-busy", "true");
    card.querySelector(".ws-error")?.remove();
  }
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 20000);
  const { ok, data } = await api("/api/workspace/consent", { method: "POST", body: { [kind]: value, v: 1 }, signal: ctrl.signal });
  clearTimeout(timer);
  if (owner !== ws.owner || (card && (!card.isConnected || !dlg.open))) return;
  if (!ok || data?.[kind]?.on !== value || !data[kind].decided) {
    if (card) {
      card.removeAttribute("aria-busy");
      card.querySelector("#ws-q-" + kind).parentNode.append(h("p", { class: "ws-error", role: "alert", text: t("ws.err") }));
    } else toast(t("ws.err"), "error");
    paintSync();
    return;
  }
  ws.answers[kind] = value ? "yes" : "no";
  ws.changing = null;
  ws.info = { ...ws.info, ...data };
  if (!syncOn()) ws.adopt = ws.studio = null;
  const info = ws.info;
  const left = questionsLeft();
  if (value === true && kind === "sync") {
    announce(t("ws.announce.on"));
    toast(t("ws.announce.on"), "ok");
    const st = readState();
    ws.st = st && st.owner === ws.owner ? { ...st, epoch: info.epoch } : { owner: ws.owner, epoch: info.epoch, cursor: 0, pending: {}, last: 0, device: deviceId() };
    ws.stopped = false;
    hooks.renderSidebar?.();
    saveState();
    watch();
    firstPull(true);
  }
  if (value === true && kind === "memory") {
    const view = () => ($("ws-consent")?.open && $("ws-consent").close(), document.dispatchEvent(new CustomEvent("bird:settings", { detail: "settings-memory" })));
    toast(t("ws.announce.mem"), "ok", { ms: 8000, action: { label: t("ws.view"), run: view } });
  }
  if (!left && !adoptPending()) {
    setTimeout(() => {
      if (owner !== ws.owner || adoptPending() || ws.changing) return;
      if ($("ws-consent")?.open) $("ws-consent").close();
      // First-day prompts (docs/PERSONALIZATION.md).
      import("./personal.js").then((m) => m.maybeFirstDay({ on: perso().on }));
    }, value === true && kind === "sync" ? 900 : 300);
  }
  paintConsent(left ? 1 : 2);
  $("ws-consent")?.querySelector("[data-ws-focus]")?.focus();
  paintSync();
  paintMemory();
}

function laterBoth() {
  if (ws.adopt) adopt(false);
  const body = { v: 1 };
  const info = ws.info || {};
  if (info.sync?.available && !info.sync?.decided && !ws.answers?.sync) body.sync = "later";
  if (info.memory?.available && !info.memory?.decided && !ws.answers?.memory) body.memory = "later";
  if (body.sync || body.memory) api("/api/workspace/consent", { method: "POST", body });
}

const ago = (ms) => {
  const s = Math.max(0, Date.now() - ms) / 1000;
  if (s < 60) return t("ws.now.min");
  if (s < 3600) return t("ws.now.mins", { n: Math.floor(s / 60) });
  if (s < 86400) return t("ws.now.hours", { n: Math.floor(s / 3600) });
  const d = Math.floor(s / 86400);
  return d === 1 ? t("ws.now.day") : t("ws.now.days", { n: d });
};

let offStep = null; // null | "ask" | "wipe"

export function syncPanel() {
  const body = h("div", { id: "ws-sync", class: "ws-panel" });
  paintSync(body);
  return body;
}

function paintSync(el = $("ws-sync")) {
  if (!el) return;
  const info = ws.info;
  const title = h("h4", { class: "ws-sub", id: "ws-sync-title", text: t("ws.sync.title") });
  const shown = D.syncSection(state.health, { local: onLocalOrigin(), account: !!ws.account, available: !!info?.sync?.available });
  el.hidden = shown === "none";
  if (shown === "none") return el.replaceChildren();
  if (shown === "local") return el.replaceChildren(title, h("p", { class: "hint", text: t("ws.sync.local") }));
  if (shown === "signin")
    return el.replaceChildren(title, h("p", { class: "hint", text: t("ws.sync.signin") }),
      button("btn-outline btn-small", "", t("ws.sync.signin.cta"), () => hooks.signIn?.(), { id: "ws-sync-signin" }));
  if (shown === "unavailable") return el.replaceChildren(title, h("p", { class: "hint ws-off-line", text: t("ws.sync.unavailable") }));
  const on = !!info.sync.on && !ws.stopped;
  const sw = h("input", {
    type: "checkbox",
    id: "sync-on",
    role: "switch",
    checked: on,
    onchange: (e) => {
      if (e.target.checked) answer("sync", true);
      else {
        e.target.checked = true; // the inline choice decides
        offStep = "ask";
        paintSync();
        $("ws-off-wipe")?.focus();
      }
    },
  });
  const parts = [
    title,
    h("p", { class: "hint", text: t("ws.sync.lead") }),
    h("label", { class: "check ws-switch" }, sw, h("span", { class: "check-title", text: t("ws.sync.switch") })),
  ];
  if (ws.stopped || (!on && info.sync.decided)) parts.push(h("p", { class: "ws-status", role: "status", text: t(info.sync.partial ? "ws.wipe.partial" : "ws.sync.stopped") }));
  if (on) {
    if (studioLocal()) parts.push(button("btn-outline btn-small", "", t("ws.step2.import"), () => {
      const lib = studioLocal();
      if (lib && syncOn()) offerAdoption([], lib);
    }, { id: "ws-studio-import" }));
    const n = Object.keys(ws.st?.pending || {}).length;
    const status = ws.quotaFull
      ? t("ws.sync.full")
      : n && !navigator.onLine
        ? t(n === 1 ? "ws.sync.pending.one" : "ws.sync.pending", { n })
        : ws.st?.last
          ? t("ws.sync.uptodate", { when: ago(ws.st.last) })
          : t("ws.sync.never");
    const q = D.quotaLine(info.quota, state.prefs.lang);
    const fill = h("span", { class: "ws-meter-fill" });
    fill.style.inlineSize = `${Math.round(q.ratio * 100)}%`;
    parts.push(
      h("p", { class: `ws-status${ws.quotaFull ? " ws-status-warn" : ""}`, role: "status", text: status }),
      h(
        "div",
        { class: "ws-meter-row" },
        h("span", { class: "ws-meter-label", id: "ws-space", text: t("ws.sync.space", { used: q.used, max: q.max }) }),
        h("div", { class: "ws-meter", role: "meter", "aria-labelledby": "ws-space", "aria-valuemin": "0", "aria-valuemax": String(info.quota?.max_bytes || 0), "aria-valuenow": String(info.quota?.bytes || 0) }, fill),
      ),
      h(
        "label",
        { class: "check ws-check" },
        h("input", { type: "checkbox", id: "ws-footprint", checked: !!info.sync.footprint, onchange: async (e) => {
          const { ok, data } = await api("/api/workspace/consent", { method: "POST", body: { footprint: e.target.checked, v: 1 } });
          if (ok) (ws.info = { ...ws.info, ...data }), prefsChanged();
        } }),
        h(
          "span",
          { class: "ws-check-text" },
          h("span", { class: "check-title", text: t("ws.sync.footprint") }),
          h("span", { class: "ws-check-desc", text: t("ws.sync.footprint.desc") }),
        ),
      ),
    ); // prettier-ignore
    if (offStep === "ask")
      parts.push(
        h(
          "div",
          { class: "ws-inline", role: "group", "aria-labelledby": "ws-off-q" },
          h("p", { id: "ws-off-q", class: "ws-inline-q", text: t("ws.sync.off.ask") }),
          button("btn-primary", "", t("ws.sync.off.wipe"), wipe, { id: "ws-off-wipe" }),
          button("btn-outline", "", t("ws.sync.off.keep"), turnOff),
          h("p", { class: "hint ws-inline-hint", text: t("ws.sync.off.keep.hint") }),
          button("btn-quiet btn-small", "", t("ws.cancel"), () => ((offStep = null), paintSync())),
        ),
      ); // prettier-ignore
  }
  parts.push(
    h(
      "div",
      { class: "data-row ws-data-row" },
      button("btn-outline", "download", t("ws.export"), exportAll, { "data-act": "ws-export" }),
      info.quota?.convs || on
        ? button("btn-outline btn-danger", "trash", t("ws.wipe"), () => ((offStep = "wipe"), paintSync(), $("ws-wipe-go")?.focus()), { "data-act": "ws-wipe" })
        : null,
    ),
  ); // prettier-ignore
  if (offStep === "wipe")
    parts.push(
      h(
        "div",
        { class: "ws-inline", role: "group", "aria-labelledby": "ws-wipe-q" },
        h("p", { id: "ws-wipe-q", class: "ws-inline-q", text: t("ws.wipe.ask") }),
        button("btn-danger-solid", "", t("ws.wipe.go"), wipe, { id: "ws-wipe-go" }),
        button("btn-outline", "", t("ws.cancel"), () => ((offStep = null), paintSync())),
      ),
    ); // prettier-ignore
  el.replaceChildren(...parts.filter(Boolean));
}

async function wipe() {
  const owner = ws.owner;
  const { ok, data } = await api("/api/workspace/convs", { method: "DELETE", body: { confirm: true, stop: true } });
  if (owner !== ws.owner) return;
  const { epoch, incomplete = [] } = data || {};
  if (!ok || data?.ok !== true || !Number.isSafeInteger(epoch) || epoch < 1)
    return toast(t("ws.wipe.unknown"), "error", { key: "wipe" });
  const partial = !Array.isArray(incomplete) || incomplete.length > 0;
  const note = t(partial ? "ws.wipe.partial" : "ws.wipe.done");
  stopSync({ epoch, sync: { ...ws.info.sync, on: false, partial }, quota: { ...ws.info.quota, bytes: 0, convs: 0 } }, note);
  toast(note, partial ? "error" : "ok", { key: "wipe" });
}

async function turnOff() {
  const { ok, data } = await api("/api/workspace/consent", { method: "POST", body: { sync: false, v: 1 } });
  if (!ok) return toast(t("ws.err"), "error");
  stopSync(data, t("ws.sync.stopped"));
}

function stopSync(data, note) {
  offStep = null;
  keepHere();
  ws.info = { ...ws.info, ...data };
  ws.st = { ...ws.st, epoch: data.epoch, cursor: 0, pending: {} };
  saveState();
  announce(note);
  paintSync();
  $("sync-on")?.focus();
}

async function exportAll() {
  let r;
  try {
    r = await fetch("/api/workspace/export", { cache: "no-store", headers: ownerHeaders() });
  } catch {
    r = null;
  }
  if (!r?.ok) return toast(t("ws.err"), "error");
  const blob = await r.blob();
  // Return valid JSON marked incomplete.
  let partial = false;
  try {
    partial = (await blob.slice(-400).text()).includes('"incomplete":true');
  } catch {}
  const a = h("a", { href: URL.createObjectURL(blob), download: `bird-export-${new Date().toISOString().slice(0, 10)}.json` });
  document.body.append(a);
  a.click();
  setTimeout(() => (URL.revokeObjectURL(a.href), a.remove()), 1000);
  if (partial) return toast(t("ws.export.partial"), "error");
  announce(t("ws.export.done"));
}

// Réglages › Personnalisation › Mémoire

let memEditing = null; // id being edited, or "new"
let memError = "";
let memBusy = false;

export function memoryPanel() {
  if (!ws.account || !ws.info?.memory?.available || onLocalOrigin()) return null;
  const el = h("section", { class: "panel pz-panel ws-mem", id: "settings-memory", "aria-labelledby": "ws-mem-title" });
  paintMemory(el);
  if (ws.info.memory.on && !ws.memory) loadMemory();
  return el;
}

async function loadMemory() {
  const { ok, data } = await api("/api/workspace/memory");
  if (ok) ws.memory = data;
  paintMemory();
}

function paintMemory(el = $("settings-memory")) {
  if (!el) return;
  const info = ws.info?.memory || {};
  const mem = ws.memory || { items: [], ...info };
  const on = !!info.on;
  const items = on ? mem.items || [] : [];
  const sw = h("input", {
    type: "checkbox",
    id: "mem-on",
    role: "switch",
    checked: on,
    "aria-describedby": "ws-mem-switch-hint",
    onchange: async (e) => {
      const yes = e.target.checked;
      if (!yes && items.length) {
        // never a silent erase (audit 02/12): ask inline, with « pause » as the gentler way out
        e.target.checked = true;
        memEditing = "off";
        paintMemory();
        $("ws-mem-off-go")?.focus();
        return;
      }
      if (!yes) return turnMemoryOff();
      // switched back on while the erase is still waiting: that is an « Annuler », not a new consent (else the
      // waiting erase would land 8 s later and turn memory off behind the person's back)
      if (offUndo) return offUndo();
      const { ok, data } = await api("/api/workspace/consent", { method: "POST", body: { memory: true, v: 1 } });
      if (!ok) return toast(t("ws.err"), "error");
      ws.info = { ...ws.info, ...data };
      ws.memory = null;
      loadMemory();
      paintMemory();
      $("mem-on")?.focus();
    },
  });
  const parts = [
    h("h3", { id: "ws-mem-title", text: t("ws.mem.title") }),
    h("label", { class: "check ws-switch" }, sw, h("span", null, h("span", { class: "check-title", text: t("ws.mem.switch") }), h("span", { class: "hint", id: "ws-mem-switch-hint", text: t(on ? "ws.mem.switch.hint" : "ws.mem.switch.off") }))),
  ]; // prettier-ignore
  if (memEditing === "off" && on)
    parts.push(
      h(
        "div",
        { class: "ws-inline", role: "group", "aria-labelledby": "ws-mem-off-q" },
        h("p", { id: "ws-mem-off-q", class: "ws-inline-q", text: t(items.length === 1 ? "ws.mem.off.ask.one" : "ws.mem.off.ask", { n: items.length }) }),
        button("btn-danger-solid", "", t("ws.mem.off.go"), () => turnMemoryOff(), { id: "ws-mem-off-go", "data-act": "mem-off-go" }),
        mem.paused ? null : button("btn-outline", "pause", t("ws.mem.off.pause"), () => ((memEditing = null), pauseAll(true)), { "data-act": "mem-off-pause" }),
        button("btn-quiet", "", t("ws.cancel"), () => ((memEditing = null), paintMemory(), $("mem-on")?.focus()), { "data-act": "mem-off-cancel" }),
      ),
    ); // prettier-ignore
  if (on) {
    const c = D.memoryCounts(items);
    const days = D.ageDays(mem.last_run);
    const when = days === null ? "" : days === 0 ? t("ws.now.min") : days === 1 ? t("ws.now.day") : t("ws.now.days", { n: days });
    const status = mem.paused
      ? t("ws.mem.paused.banner")
      : !items.length
        ? t("ws.mem.empty")
        : t(c.n === 1 ? "ws.mem.status.one" : "ws.mem.status", { when: when || t("ws.now.min"), n: c.n });
    parts.push(h("p", { class: `ws-status${mem.paused ? " is-paused" : ""}`, role: "status", text: status }));
    if (items.length)
      parts.push(
        h(
          "div",
          { class: `ws-list${mem.paused ? " is-paused" : ""}` },
          h("h4", { class: "ws-sub", text: t("ws.mem.list") }),
          h("p", { class: "hint ws-list-hint", text: t("ws.mem.list.hint") }),
          ...D.memoryGroups(items).map(groupBlock),
        ),
      ); // prettier-ignore
    if (memEditing === "new") parts.push(noteForm(null));
    const manualOk = info.manual_ok !== false && !mem.paused;
    const why = mem.paused ? "ws.mem.now.paused" : !manualOk ? "ws.mem.now.wait" : "ws.mem.now.once";
    parts.push(
      h(
        "div",
        { class: "ws-mem-actions" },
        memEditing !== "new" && items.length < D.MEMORY_MAX.items
          ? button("btn-outline btn-small", "plus", t("ws.mem.add"), () => ((memEditing = "new"), (memError = ""), paintMemory(), $("ws-note-text")?.focus()), { "data-act": "mem-add" })
          : null,
        button(`${items.length ? "btn-outline" : "btn-primary"} btn-small`, "retry", t(memBusy ? "ws.mem.now.running" : "ws.mem.now"), () => refreshMemory(true), { disabled: !manualOk || memBusy, "aria-describedby": "ws-mem-wait", "data-act": "mem-now" }),
        items.length || mem.paused
          ? button("btn-quiet btn-small", mem.paused ? "play" : "pause", t(mem.paused ? "ws.mem.resume.all" : "ws.mem.pause.all"), () => pauseAll(), { "aria-pressed": String(!!mem.paused), "data-act": "mem-pause" })
          : null,
        items.length ? button("btn-quiet btn-small btn-danger", "trash", t("ws.mem.clear"), () => ((memEditing = "clear"), paintMemory(), $("ws-mem-clear-go")?.focus()), { "data-act": "mem-clear" }) : null,
      ),
      h("p", { class: "hint", id: "ws-mem-wait", text: t(why) }),
    ); // prettier-ignore
    if (memEditing === "clear")
      parts.push(
        h(
          "div",
          { class: "ws-inline", role: "group", "aria-labelledby": "ws-mem-clear-q" },
          h("p", { id: "ws-mem-clear-q", class: "ws-inline-q", text: t("ws.mem.clear.ask") }),
          button("btn-danger-solid", "", t("ws.mem.clear"), clearMemory, { id: "ws-mem-clear-go" }),
          button("btn-outline", "", t("ws.cancel"), () => ((memEditing = null), paintMemory())),
        ),
      ); // prettier-ignore
  }
  parts.push(h("p", { class: "pz-safe" }, icon("shield"), h("span", { text: t("ws.mem.safe") })));
  el.replaceChildren(...parts.filter(Boolean));
}

// Delay erasure for undo, flushing on exit.
let offPending = null;
let offUndo = null;
function turnMemoryOff() {
  const before = { info: ws.info?.memory, memory: ws.memory };
  memEditing = null;
  ws.info = { ...ws.info, memory: { ...(ws.info?.memory || {}), on: false } };
  ws.memory = { items: [] };
  paintMemory();
  $("mem-on")?.focus();
  const send = async () => {
    if (offPending !== send) return;
    offPending = offUndo = null;
    window.removeEventListener("pagehide", send);
    const { ok, data } = await api("/api/workspace/consent", { method: "POST", body: { memory: false, v: 1 }, keepalive: true });
    if (ok && data) ws.info = { ...ws.info, ...data };
    else {
      ws.info = { ...ws.info, memory: before.info };
      ws.memory = before.memory;
      toast(t("ws.err"), "error");
    }
    paintMemory();
  };
  offPending = send;
  window.addEventListener("pagehide", send);
  const timer = setTimeout(send, 8000);
  const undo = () => {
    if (offPending !== send) return;
    offPending = offUndo = null;
    clearTimeout(timer);
    window.removeEventListener("pagehide", send);
    ws.info = { ...ws.info, memory: before.info };
    ws.memory = before.memory;
    paintMemory();
    $("mem-on")?.focus();
  };
  offUndo = undo;
  toast(t("ws.mem.off.done"), "ok", { ms: 8000, action: { label: t("act.undo"), run: undo } });
}

function groupBlock(g) {
  return h(
    "div",
    { class: "ws-group" },
    h("h5", { class: "ws-group-title", text: t(`ws.mem.kind.${g.kind}`) }),
    h("ul", { class: "ws-notes" }, g.items.map((it) => (memEditing === it.id ? h("li", { class: "ws-note ws-note-editing" }, noteForm(it)) : noteRow(it)))),
  );
}

function noteRow(it) {
  const paused = it.status === "paused";
  return h(
    "li",
    { class: `ws-note${paused ? " is-paused" : ""}`, "data-note": it.id },
    h(
      "div",
      { class: "ws-note-text" },
      h("span", { class: "ws-note-body", text: it.text }),
      paused ? h("span", { class: "ws-chip ws-chip-paused", text: t("ws.mem.chip.paused") }) : null,
      it.source === "you" ? h("span", { class: "ws-chip ws-chip-you", text: t("ws.mem.by.you") }) : null,
      provenanceText(it) ? h("span", { class: "ws-note-prov", text: provenanceText(it) }) : null,
    ),
    h(
      "div",
      { class: "ws-note-acts" },
      button("btn-quiet btn-icon btn-small", "edit", t("ws.mem.edit.aria", { text: it.text }), () => ((memEditing = it.id), (memError = ""), paintMemory(), $("ws-note-text")?.focus())),
      button("btn-quiet btn-icon btn-small", paused ? "play" : "pause", t(paused ? "ws.mem.resume.aria" : "ws.mem.pause.aria", { text: it.text }), () => saveNote({ ...it, status: paused ? "on" : "paused" }), { "aria-pressed": String(paused) }),
      button("btn-quiet btn-icon btn-small btn-danger", "trash", t("ws.mem.delete.aria", { text: it.text }), () => deleteNote(it)),
    ),
  ); // prettier-ignore
}

function noteForm(it) {
  const kind = h(
    "select",
    { id: "ws-note-kind" },
    D.MEMORY_KINDS.map((k) => h("option", { value: k, selected: (it?.kind || "role") === k }, t(`ws.mem.kind.${k}`))),
  );
  const count = h("span", { class: "ws-count num", "aria-hidden": "true" });
  const text = h("input", {
    id: "ws-note-text",
    type: "text",
    maxlength: String(D.MEMORY_MAX.text),
    placeholder: t("ws.mem.add.ph"),
    value: it?.text || "",
    "aria-invalid": memError ? "true" : null,
    "aria-describedby": memError ? "ws-note-error" : null,
  });
  const sync = () => (count.textContent = `${text.value.length} / ${D.MEMORY_MAX.text}`);
  text.addEventListener("input", sync);
  sync();
  const save = () => text.value.trim() && saveNote({ id: it?.id || D.newNoteId(), kind: kind.value, text: text.value.trim(), status: it?.status || "on" });
  text.addEventListener("keydown", (e) => {
    if (e.key === "Enter") (e.preventDefault(), save());
    if (e.key === "Escape") (e.preventDefault(), e.stopPropagation(), (memEditing = null), (memError = ""), paintMemory());
  });
  return h(
    "div",
    { class: "ws-note-form" },
    h("label", { class: "ws-field ws-field-kind" }, h("span", { class: "ws-field-label", text: t("ws.mem.add.kind") }), kind),
    h(
      "div",
      { class: "ws-field ws-field-text" },
      h("label", { class: "ws-field-label", for: "ws-note-text", text: t("ws.mem.add.text") }),
      h("div", { class: "ws-note-input" }, text, count),
      memError ? h("p", { class: "ws-error", id: "ws-note-error", role: "alert", text: t(memError) }) : null,
    ),
    h(
      "div",
      { class: "ws-note-form-acts" },
      button("btn-primary btn-small", "", t("ws.mem.save"), save, { "data-act": "mem-save" }),
      button("btn-quiet btn-small", "", t("ws.cancel"), () => ((memEditing = null), (memError = ""), paintMemory())),
    ),
  );
}

async function saveNote(it) {
  const { ok, status, data } = await api(`/api/workspace/memory/items/${encodeURIComponent(it.id)}`, {
    method: "PUT",
    body: { kind: it.kind, text: it.text, status: it.status, lang: state.prefs.lang === "en" ? "en" : "fr" },
  });
  if (!ok) {
    const code = data?.detail?.code;
    memError = status === 422 && ["sensitive", "instruction", "too_long"].includes(code) ? `ws.mem.${code}` : status === 409 ? "ws.mem.limit" : "ws.err";
    if (memEditing === null) memEditing = it.id; // a row action that failed shows its form with the reason
    paintMemory();
    $("ws-note-text")?.focus();
    return false;
  }
  memEditing = null;
  memError = "";
  const items = (ws.memory?.items || []).filter((x) => x.id !== it.id);
  ws.memory = { ...(ws.memory || {}), items: [...items, data.item] };
  paintMemory();
  document.querySelector(`[data-note="${CSS.escape(it.id)}"] button`)?.focus();
  return true;
}

async function deleteNote(it) {
  const rows = [...document.querySelectorAll("#settings-memory [data-note]")].map((x) => x.dataset.note);
  const at = rows.indexOf(it.id);
  const next = rows[at + 1] || rows[at - 1] || null;
  const { ok } = await api(`/api/workspace/memory/items/${encodeURIComponent(it.id)}`, { method: "DELETE" });
  if (!ok) return toast(t("ws.err"), "error");
  ws.memory = { ...ws.memory, items: (ws.memory?.items || []).filter((x) => x.id !== it.id) };
  paintMemory();
  const target = next && document.querySelector(`[data-note="${CSS.escape(next)}"] button`);
  (target || $("mem-on"))?.focus();
  toast(t("ws.mem.deleted"), "ok", { ms: 8000, action: { label: t("act.undo"), run: () => saveNote(it) } });
}

async function pauseAll(force) {
  const paused = force === undefined ? !ws.memory?.paused : force;
  const { ok, data } = await api("/api/workspace/memory/pause", { method: "POST", body: { paused } });
  if (!ok) return toast(t("ws.err"), "error");
  ws.memory = { ...ws.memory, paused: data.paused };
  ws.info = { ...ws.info, memory: { ...ws.info.memory, paused: data.paused } };
  paintMemory();
  if (force) toast(t("ws.mem.paused.done"), "ok");
  document.querySelector('[data-act="mem-pause"]')?.focus();
}

async function clearMemory() {
  const { ok } = await api("/api/workspace/memory", { method: "DELETE" });
  if (!ok) return toast(t("ws.err"), "error");
  memEditing = null;
  ws.memory = { ...ws.memory, items: [] };
  announce(t("ws.mem.cleared"));
  paintMemory();
  $("mem-on")?.focus();
}

function newMessagesSince(iso) {
  const since = iso ? Date.parse(iso) : 0;
  let n = 0;
  for (const e of state.convs) {
    if ((e.updated || 0) <= since || e.device) continue;
    const conv = hooks.loadConv?.(e.id);
    if (conv && !D.deviceOnly(conv)) n += (conv.turns || []).filter((x) => x.role === "user").length;
    if (n >= D.MEMORY_MIN_NEW) break;
  }
  return n;
}

// Run daily when idle, after five new user messages.
function maybeRefreshMemory() {
  const mem = ws.info?.memory;
  if (!mem?.on || mem.paused) return;
  const run = () => D.memoryDue(mem, newMessagesSince(mem.last_run)) && refreshMemory(false);
  (globalThis.requestIdleCallback || ((fn) => setTimeout(fn, 2000)))(run);
}

async function refreshMemory(manual) {
  const mem = ws.info?.memory || {};
  const since = manual ? 0 : mem.last_run ? Date.parse(mem.last_run) : 0;
  const convs = state.convs
    .filter((e) => !e.device && (!e.own || e.own === ws.owner))
    .slice(0, 40)
    .map((e) => ({ ...(hooks.loadConv?.(e.id) || {}), updated: e.updated }));
  const excerpt = D.excerptFrom(convs, since, { owner: ws.owner });
  if (!excerpt.length) {
    if (manual) toast(t("ws.mem.now.few"), "info");
    return;
  }
  memBusy = manual;
  paintMemory();
  const { ok, status, data } = await api("/api/workspace/memory/refresh", { method: "POST", body: { excerpt, manual, lang: state.prefs.lang } });
  memBusy = false;
  if (ok && data) {
    ws.memory = data;
    ws.info = { ...ws.info, memory: { ...ws.info.memory, last_run: data.last_run, manual_ok: manual ? false : ws.info.memory.manual_ok, rev: (ws.info.memory.rev || 0) + (data.changed ? 1 : 0) } };
    if (manual) toast(t(data.failed ? "ws.mem.now.failed" : data.changed ? "ws.mem.now.done" : "ws.mem.now.none"), data.failed ? "error" : "ok");
  } else if (manual && status === 204) {
    ws.info = { ...ws.info, memory: { ...ws.info.memory, manual_ok: false } };
    toast(t("ws.mem.now.wait"), "info");
  }
  paintMemory();
}

// true on success, "local" for this browser only, false on failure.
export async function forgetPersonal() {
  if (!ws.account || (!ws.info?.sync?.available && !ws.info?.memory?.available)) return "local";
  const { ok } = await api("/api/workspace/personal", { method: "DELETE" });
  if (!ok) return false;
  ws.memory = { ...(ws.memory || {}), items: [] };
  paintMemory();
  return true;
}

export async function forgetNote(id) {
  const { ok } = await api(`/api/workspace/memory/items/${encodeURIComponent(id)}`, { method: "DELETE" });
  if (ok && ws.memory?.items) ws.memory = { ...ws.memory, items: ws.memory.items.filter((x) => x.id !== id) };
  return ok;
}

// Server provenance, device-local titles.
export function provenanceText(it) {
  const when = it.created ? shortDay(it.created) : "";
  const parts = [];
  if (it.source !== "you" && when) {
    const conv = it.origin ? state.convs.find((c) => c.id === it.origin) : null;
    parts.push(conv ? t("pz.mn.learned.in", { date: when, title: conv.title || t("pz.rc.untitled") }) :
      it.origin ? t("pz.mn.deleted", { date: when }) : t("pz.mn.learned", { date: when })); // prettier-ignore
  }
  const n = Number(it.uses) || 0;
  if (n) parts.push(n === 1 ? t("pz.mn.uses.one") : t("pz.mn.uses", { n }));
  return parts.join(" · ");
}

function shortDay(iso) {
  try {
    return new Intl.DateTimeFormat(state.prefs.lang === "en" ? "en-GB" : "fr-FR", { day: "numeric", month: "short" }).format(new Date(iso));
  } catch {
    return "";
  }
}

// Offer local instructions if account preferences won.
export function deviceCustomNote() {
  const c = ws.deviceCustom;
  if (!c) return null;
  const text = [c.about, c.style].filter(Boolean).join(" · ");
  return h(
    "p",
    { class: "ws-device-note", id: "ws-device-note" },
    h("span", { text: t("ws.mem.device", { text: text.length > 140 ? `${text.slice(0, 140)}…` : text }) }),
    button("btn-quiet btn-small", "", t("ws.mem.device.use"), () => {
      state.prefs.custom = { ...(state.prefs.custom || {}), about: c.about, style: c.style };
      ws.deviceCustom = null;
      savePrefs();
      hooks.applySettings?.({ custom: state.prefs.custom });
    }),
  );
}
