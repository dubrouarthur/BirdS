import { accountHistory, forgetPersonalPrefs } from "./chat-memory.js";
// Account sync and memory. Consent, storage and privacy boundaries in docs/SYNC.md.

import { $, announce, button, h, icon, onLocalOrigin, prefsListeners, savePrefs, state, store, t, toast } from "./core.js";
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
export const beforeSignOut = new Set();
export const keepListeners = new Set();
export const fileHistoryListeners = new Set();
// Tab only. Remember which large files the last accepted copy omitted, never their bytes.
const omittedFiles = new Map();
export function fileInTab(id, turn, index) {
  const omitted = omittedFiles.get(id);
  return !historyOn() || !hasHistory(ws.info) || keptHere(id) ||
    omitted === true || !!omitted?.has(D.deliveryKey(turn, index));
}
// Optional imports require a separate choice.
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
// History-only mode excludes preferences and projects. Guest chats stay separate in every mode.
const historyOnly = info => accountHistory && info?.sync?.available && info.sync.history === true && !info.sync.on;
const hasHistory = info => accountHistory && info?.sync?.history_available === true;
export const historyOn = () => syncOn() || !!(historyOnly(ws.info) && ws.owner && !onLocalOrigin() && !ws.stopped);
export const historyOff = () => !!(accountHistory && ws.owner && ws.info?.sync?.available && !historyOn() && !onLocalOrigin());
// Neither set is backfilled. Only signed-in chats can feed optional memory.
const guestIds = new Set(), unsyncedIds = new Set();
export const owner = () => (ws.account ? ws.owner : "");
// Recall requires explicit sync.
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

export async function initWorkspace(account, info, index, unavailable) {
  const first = ws.account?.email !== account?.email;
  const previous = ws.info;
  if (first) { resetConsent(); omittedFiles.clear(); }
  if (accountHistory && first) resetSettings();
  if (accountHistory && first && account) {
    forgetPersonalPrefs(state.prefs);
    for (const fn of prefsListeners) fn();
    for (const entry of state.convs) if (!entry.own) guestIds.add(entry.id);
  }
  ws.account = account || null;
  ws.info = account ? info || null : null;
  if (!account) {
    ws.owner = "";
    state.wsOwner = "";
    hooks.historyStatus?.("");
    return;
  }
  const owner = await D.ownerOf(account.email);
  if (ws.account !== account) return;
  ws.owner = owner;
  state.wsOwner = ws.owner;
  // Retry only the failed profile read. Never infer consent.
  if (accountHistory && unavailable && !info && owner && !onLocalOrigin()) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 3500);
    const { ok, data } = await api("/api/workspace", { signal: controller.signal });
    clearTimeout(timer);
    if (ws.account !== account || ws.owner !== owner || ws.info) return;
    if (ok && data?.sync && Number.isSafeInteger(data.epoch)) ws.info = info = data;
  }
  if (accountHistory && (!info?.sync?.on || info.sync.footprint !== previous?.sync?.footprint)) resetSettings();
  if (!info || onLocalOrigin() || !owner) {
    hooks.historyStatus?.(unavailable ? "failed" : "");
    return hooks.renderSidebar?.();
  }
  // Keep the same epoch object on focus so a pending PUT can settle.
  let st = accountHistory && ws.st?.owner === owner ? ws.st : readState();
  if (!st || st.owner !== ws.owner) st = { owner: ws.owner, epoch: info.epoch, cursor: 0, pending: {}, last: 0, device: deviceId() };
  if (st.epoch !== info.epoch) {
    // Wipe or opt-out on another device.
    keepHere();
    st = { ...st, epoch: info.epoch, cursor: 0, pending: {}, last: 0 };
    ws.stopped = !info.sync?.on && !historyOnly(info);
  }
  ws.st = st;
  if (info.sync?.on || historyOnly(info)) ws.stopped = false;
  saveState();
  hooks.renderSidebar?.();
  watch();
  // Announce defaults on an empty account only. Never write a consent.
  if (first && !info.quota?.convs && info.sync?.decided === false && (info.sync.default_on || historyOnly(info)))
    toast(t(syncOn() ? "ws.sync.default" : "ws.history.default"), "info", { ms: 10000,
      action: { label: t("ws.sync.title"), run: () => $("history-settings")?.click() } });
  if (!historyOn()) hooks.historyStatus?.("");
  if (historyOn()) {
    await firstPull(!accountHistory, first && accountHistory && !st.cursor ? index : null);
    if (accountHistory && owner === ws.owner && historyOn()) retireCache(owner);
  }
  if (info.memory?.on) maybeRefreshMemory();
  if (D.consentDue(info, { busy: state.busy, shown: ws.sheetShown }) && questionsLeft()) {
    // never over the first visit's welcome: asked once that card is closed for good
    const card = $("welcome");
    const ask = () => {
      if (card.open) return;
      card.removeEventListener("close", ask);
      if (ws.info === info && !ws.sheetShown && !state.busy && !document.querySelector("dialog[open]")) openConsent();
    };
    if (card?.open) card.addEventListener("close", ask);
    else openConsent();
  }
}

// Keep legacy drafts, unsent edits and local-only history.
function retireCache(owner) {
  try {
    const sync = JSON.parse(localStorage.getItem(KEY) || "null");
    if (sync?.owner !== owner || !sync.pending || sync.epoch !== ws.st.epoch) return;
    const old = JSON.parse(localStorage.getItem("bird.convs") || "[]");
    const keep = old.filter(e => {
      if (!e?.id || e.own !== owner || !e.rev || e.device || sync.pending[e.id] ||
          localStorage.getItem("bird.draft." + e.id)) return true;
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

// Drain pending saves before the session cookie disappears.
export const waiting = () => !!Object.keys(ws.st?.pending || {}).length;
export async function signingOut() {
  const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
  const saved = accountHistory && ws.owner
    ? await Promise.race([Promise.all([pushSettings(), ...[...beforeSignOut].map(fn => fn())]), pause(3000)])
    : [];
  if (historyOn() && waiting()) {
    const end = Date.now() + 4000;
    while (ws.pushing && Date.now() < end) await pause(50);
    if (waiting() && !ws.pushing) await Promise.race([push(), pause(Math.max(0, end - Date.now()))]);
  }
  const risk = !saved || saved.includes(false) || waiting() || hooks.runningIds?.().length || state.convs.some(e => !e.rev || e.device);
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
  resetSettings();
  if (accountHistory) forgetPersonalPrefs(state.prefs);
  for (const timer of ws.timers.values()) clearTimeout(timer);
  ws.timers.clear();
  guestIds.clear();
  unsyncedIds.clear();
  mutations.clear();
  omittedFiles.clear();
  waitForReply.clear();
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
let pullAgain = false;
export function pull(index) {
  if (!historyOn() || pulling) return pulling || Promise.resolve();
  pulling = (async () => {
    let more = true;
    let guard = 0;
    while ((more || pullAgain) && historyOn() && guard++ < 50) {
      pullAgain = false;
      const { ok, status, data } = index && !ws.st.cursor && !index.reset &&
        index.epoch === ws.st.epoch && Array.isArray(index.items)
        ? { ok: true, data: index }
        : await api(`/api/workspace/changes?since=${ws.st.cursor || 0}&limit=200`);
      index = null;
      if (!historyOn()) return;
      if (!ok || !data) {
        if (status === 403 || status === 404) await refreshInfo();
        if (!ws.st?.last) hooks.historyStatus?.(historyOn() ? "failed" : "");
        return;
      }
      if (data.epoch !== ws.st.epoch) {
        hooks.historyStatus?.("");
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
      more = !!data.more;
      if (!more) ws.st.last = Date.now();
      saveState();
      if (!more && accountHistory) {
        hooks.historyStatus?.("");
        hooks.restoreAccountTurn?.();
      }
    }
    if (more && historyOn() && !ws.st.last) hooks.historyStatus?.("failed");
  })().finally(() => {
    pulling = null;
    paintSync();
    if (syncOn()) for (const fn of pullListeners) fn();
  });
  return pulling;
}

function applyChanges(items) {
  if (!items.length) return;
  const open = hooks.currentId?.();
  const running = new Set(hooks.runningIds?.() || []);
  // An early save can be acknowledged before the reply ends. Advancing
  // its base revision now would overwrite a concurrent edit without a 409.
  const got = D.mergeIndex(state.convs, items.filter(item => !running.has(item.id)), ws.owner, ws.st.pending);
  const copies = new Map(got.forks.map(id => [id, forkLocal(id, null)]));
  for (const id of [...got.drop, ...got.forks]) {
    store.set(`bird.conv.${id}`, null);
    delete ws.st.pending[id];
  }
  for (const id of got.changed) if (id !== open) store.set(`bird.conv.${id}`, null);
  // Only adopt the open chat's new revision together with its body. A
  // message sent during the GET must still collide with the remote edit.
  const current = got.changed.includes(open) && state.convs.find(e => e.id === open);
  state.convs = [...[...copies.values()].filter(Boolean), ...got.index.filter(e => !got.forks.includes(e.id))
    .map(e => current && e.id === open ? current : e)];
  hooks.saveIndex?.();
  if (got.drop.includes(open)) hooks.openConv?.(null);
  else if (got.forks.includes(open)) hooks.openConv?.(copies.get(open)?.id || null);
  else if (current)
    fetchBody(open).then((conv) => conv && hooks.reopen?.(open));
}

// Restore and a click can target the same revision before its first GET finishes.
const reads = new Map();
export async function fetchBody(id, newerOnly = false) {
  const entry = state.convs.find(e => e.id === id && e.own === ws.owner);
  if (!historyOn() || !entry) return null;
  const key = [ws.owner, ws.st.epoch, id, entry.rev, newerOnly].join(":");
  if (!reads.has(key)) reads.set(key, readBody(id, newerOnly).finally(() => reads.delete(key)));
  return reads.get(key);
}

async function readBody(id, newerOnly) {
  const { ok, data } = await api(`/api/workspace/convs/${encodeURIComponent(id)}`);
  const entry = state.convs.find(e => e.id === id && e.own === ws.owner);
  if (!ok || !data?.conv || !historyOn() || !entry || data.rev < entry.rev || (newerOnly && data.rev === entry.rev) ||
      ws.st.pending[id] === "put" || hooks.runningIds?.().includes(id)) return null;
  omittedFiles.delete(id);
  const conv = { ...data.conv, id };
  if (!store.set(`bird.conv.${id}`, JSON.stringify(conv))) {
    evictOne(id);
    store.set(`bird.conv.${id}`, JSON.stringify(conv));
  }
  const update = D.mergeIndex([entry], [{ ...data, id }], ws.owner).index[0];
  state.convs = state.convs.map((e) => (e.id === id ? { ...update, remote: false } : e));
  hooks.saveIndex?.();
  return conv;
}

// A producer may have published the next segment while another tab was
// reading the previous one. Only switch the reader to a newer server revision.
export async function refreshNewer(id) {
  if (await fetchBody(id, true)) hooks.reopen?.(id);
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
  if ((!syncOn() || hasHistory(ws.info)) && (guestIds.has(entry.id) || unsyncedIds.has(entry.id))) return false;
  return D.eligible(conv, entry, { on: historyOn(), owner: ws.owner, localOrigin: onLocalOrigin() });
}

// Local-only branches include unadopted, oversized and other accounts’ chats.
export function keptHere(id) {
  const entry = state.convs.find((e) => e.id === id);
  if (!entry) return false;
  if (entry.device) return true;
  return historyOn() && !!ws.owner && entry.own !== ws.owner;
}

// Guest chats need their own import decision, even if a reply finishes
// between account sign-in and the import prompt.
export function touch(conv) {
  if (!conv?.id) return;
  const entry = state.convs.find((e) => e.id === conv.id);
  if (!entry) return;
  if (D.deviceOnly(conv) && !entry.device) {
    entry.device = true; // Also applies before consent while a local answer is still streaming.
    store.set("bird.convs", JSON.stringify(state.convs));
    return;
  }
  if (!entry.own && (guestIds.has(conv.id) || unsyncedIds.has(conv.id))) return;
  if (!historyOn()) {
    // A previous refusal also covers this chat if history is enabled later.
    if (accountHistory && ws.owner && !entry.own) unsyncedIds.add(conv.id);
    return;
  }
  if (!eligibleEntry(entry, conv)) return;
  entry.own = ws.owner;
  queue(conv.id, "put");
}

// Propagate a tombstone after the undo window.
export function removed(id, entry) {
  if (!historyOn() || !entry || entry.own !== ws.owner) return;
  queue(id, entry.rev ? "del" : null);
}

// Last write wins for metadata only.
export function flagged(id) {
  if (!historyOn()) return;
  const entry = state.convs.find((e) => e.id === id);
  if (!entry || entry.own !== ws.owner || !entry.rev) return;
  entry.flagsAt = Date.now();
  if (ws.st.pending[id] !== "put") queue(id, "flags");
}

const mutations = new Map();
const waitForReply = new Set();
function queue(id, op) {
  if (!ws.st) return;
  if (op !== "put" || !hooks.runningIds?.().includes(id)) waitForReply.delete(id);
  mutations.set(id, (mutations.get(id) || 0) + 1);
  if (op === null) delete ws.st.pending[id];
  else if (!(op === "flags" && ws.st.pending[id] === "put")) ws.st.pending[id] = op;
  saveState();
  clearTimeout(ws.timers.get("push"));
  ws.timers.set("push", setTimeout(push, DEBOUNCE_MS));
  paintSync();
}

export function flushSaved() {
  if (accountHistory && ws.prefsTimer) void pushSettings();
  if (!waiting() || !historyOn()) return;
  clearTimeout(ws.timers.get("push"));
  void push();
}

async function push() {
  if (!historyOn() || ws.pushing || !navigator.onLine) return;
  if (Date.now() < ws.retryAt) return schedule(ws.retryAt - Date.now());
  ws.pushing = true;
  try {
    const running = new Set(hooks.runningIds?.() || []);
    // Hosted chats have no persistent local copy. Save their question and recovery
    // checkpoint while the stream is active, then replace it with the final reply.
    const ids = Object.keys(ws.st.pending).filter((id) => !running.has(id) || (accountHistory && !waitForReply.has(id)));
    // two at a time
    for (let i = 0; i < ids.length; i += 2) {
      const results = await Promise.all(ids.slice(i, i + 2).map(sendOne));
      if (!ws.st || !historyOn()) return;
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
    if (historyOn() && !ws.quotaFull && !ws.failures &&
        Object.keys(ws.st.pending).some(id => !waitForReply.has(id))) schedule(500);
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
  const version = mutations.get(id);
  const entry = state.convs.find((e) => e.id === id);
  const done = () => {
    if (ws.st && mutations.get(id) === version) delete ws.st.pending[id];
    return "ok";
  };
  if (!op) return "ok";
  if (op === "del") {
    const r = await api(`/api/workspace/convs/${encodeURIComponent(id)}`, { method: "DELETE" });
    if (r.ok) notifyPeers();
    return r.ok || r.status === 404 ? done() : r.status === 0 || r.status >= 429 ? "retry" : done();
  }
  if (!entry) return done();
  if (op === "flags") {
    const r = await api(`/api/workspace/convs/${encodeURIComponent(id)}/flags`, {
      method: "PATCH",
      body: { pin: entry.pin || null, arch: entry.arch || null, title: entry.title || "", project: syncOn() ? entry.project || "" : "", at: entry.flagsAt || Date.now() },
    });
    if (r.ok) {
      entry.rev = r.data.rev;
      notifyPeers();
    }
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
  const slimmed = hooks.slim(conv);
  const packed = accountHistory && hasHistory(ws.info) ? D.accountCopy(slimmed) : { conv: D.slimForSync(slimmed) };
  const epoch = ws.st, currentOwner = ws.owner;
  const sameAccount = () => historyOn() && ws.st === epoch && ws.owner === currentOwner;
  function save(copy) {
    const body = { base_rev: base, updated: entry.updated || Date.now(), meta: D.metaOf(entry, conv), conv: copy };
    if (!syncOn()) { delete body.conv.project; delete body.meta.project; }
    const keepalive = (accountHistory || document.hidden) && JSON.stringify(body).length < 15000;
    return api(`/api/workspace/convs/${encodeURIComponent(id)}`, { method: "PUT", body, keepalive });
  }
  let r = await save(packed.conv);
  // A definite size or quota refusal wrote nothing. Never replay a timeout
  // or use another account's credentials after an intervening sign-out.
  if (r.status === 413 && packed.smaller && sameAccount() && mutations.get(id) === version &&
      ws.st.pending[id] === "put" && eligibleEntry(entry, conv)) {
    packed.partial = true;
    packed.omitted = true; // the smaller copy contains no large files
    r = await save(packed.smaller());
  }
  if (!sameAccount()) return "ok";
  if (r.ok) {
    if (accountHistory && mutations.get(id) === version && !hooks.runningIds?.().includes(id)) {
      if (packed.partial) {
        omittedFiles.set(id, packed.omitted === true ? true : new Set(packed.omitted));
        toast(t("ws.history.partial"), "error", { ms: 12000 });
      } else omittedFiles.delete(id);
    }
    setEntry(id, { rev: r.data.rev, own: ws.owner, remote: false });
    if (mutations.get(id) === version) delete ws.st.pending[id];
    else schedule(0);
    ws.quotaFull = false;
    notifyPeers();
    return "ok";
  }
  if (mutations.get(id) !== version) return "ok";
  if (r.status === 413) {
    if (r.data?.detail?.code === "quota") {
      if (accountHistory) omittedFiles.set(id, true);
      ws.quotaFull = true;
      return "quota";
    }
    // A long recovery checkpoint can exceed the limit even if the final
    // answer fits. Give the final save its chance without looping.
    if (accountHistory && hooks.runningIds?.().includes(id)) {
      waitForReply.add(id);
      return "ok";
    }
    return keepInTab();
  }
  if (r.status === 409 && depth < 2) return resolveConflict(entry, conv, r.data?.detail || {}, depth);
  if (r.status === 0 || r.status >= 429) return "retry";
  return keepInTab();

  function keepInTab() {
    delete ws.st.pending[id];
    setEntry(id, { device: true });
    if (accountHistory) toast(t("ws.history.failed"), "error", { ms: 12000 });
    return "ok";
  }
}

// Merge prefixes. Fork divergent conversations to keep both edits.
async function resolveConflict(entry, conv, detail, depth) {
  const version = mutations.get(entry.id);
  // An in-flight reply may still diverge. Its final save will reconcile
  // these versions without delaying unrelated chats or retrying the stream.
  if (hooks.runningIds?.().includes(entry.id)) {
    waitForReply.add(entry.id);
    return "ok";
  }
  if (detail.deleted) {
    applyChanges([{ id: entry.id, ...detail }]);
    return "ok";
  }
  const { ok, data } = await api(`/api/workspace/convs/${encodeURIComponent(entry.id)}`);
  if (!historyOn() || mutations.get(entry.id) !== version || ws.st.pending[entry.id] !== "put") return "ok";
  if (!ok) return "retry";
  const how = D.resolve(conv.turns, data.conv?.turns);
  if (how === "push") return putConv(entry, conv, data.rev, depth + 1);
  if (how === "fork") forkLocal(entry.id, conv);
  takeServer(entry.id, data);
  delete ws.st.pending[entry.id];
  return "ok";
}

function takeServer(id, data) {
  omittedFiles.delete(id);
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
  const saved = { ...entry, id: nid, title, rev: 0, own: ws.owner, remote: false };
  state.convs = [saved, ...state.convs.filter((e) => e.id !== nid)];
  queue(nid, "put");
  store.set("bird.convs", JSON.stringify(state.convs));
  toast(t("ws.copy.made"), "info");
  return saved;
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

// Hosted accounts start empty or from the server. No import or adoption.
async function firstPull(offerStudio = !accountHistory, index) {
  const owner = ws.owner;
  if (accountHistory && syncOn()) beginSettings();
  await pull(index);
  if (owner === ws.owner && historyOn() && !syncOn()) return push();
  if (!syncOn() || owner !== ws.owner) return;
  await pullSettings();
  if (accountHistory) return owner === ws.owner && push();
  const local = state.convs.filter((e) => !e.own && !e.device && store.get(`bird.conv.${e.id}`));
  const mine = local.filter((e) => eligibleEntry(e, hooks.loadConv?.(e.id)));
  await Promise.all([...adoptProviders].map((p) => p.ready?.().catch(() => null)));
  if (!syncOn() || owner !== ws.owner || ws.adopt) return;
  const convs = ws.st.adoptAsked ? [] : mine;
  const studio = offerStudio && !ws.st.studioAsked && !ws.st.studioMoved && studioLocal();
  if (convs.length || adoptExtra() || studio) offerAdoption(convs, studio);
  push();
}

let settings;
function resetSettings() {
  clearTimeout(ws.prefsTimer);
  ws.prefsTimer = 0;
  settings = null;
}

function beginSettings() {
  if (settings) return;
  const owner = ws.owner;
  const metering = () => !!ws.info?.sync?.footprint;
  const read = () => {
    const extra = hooks.settings?.() || {};
    if (!metering()) delete extra.footprint;
    return D.settingsOut(state.prefs, extra);
  };
  const initial = read();
  const active = () => settings === current && owner === ws.owner && syncOn();
  const current = settings = import("./workspace-prefs.js").then(m => m.preferences({
    initial, read, active, metering, api, apply: applySettings, notify: () => notifyPeers("settings"),
  })).catch(() => { if (active()) resetSettings(); });
}

async function pullSettings() {
  if (accountHistory) return (await settings)?.pull();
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
    for (const k of ["custom", "voice", "defaults"]) if (p[k] === null) delete state.prefs[k];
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
  if (accountHistory) {
    clearTimeout(ws.prefsTimer);
    ws.prefsTimer = 0;
    return (await settings)?.push();
  }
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
  if (accountHistory || !syncOn() || ws.adopt || !adoptExtra()) return;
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

// watching

// This signal carries no account, titles, IDs or messages. Always read the
// authenticated server index, including when a second tab was already open.
const channelName = "bird.history.changed";
let peers, peerTimer;
function notifyPeers(kind = "refresh") {
  if (!accountHistory) return;
  if (peers) peers.postMessage(kind);
  else try {
    localStorage.setItem(channelName, kind);
    localStorage.removeItem(channelName);
  } catch { /* Visibility and polling still work. */ }
}
async function changedInPeer(kind) {
  if (kind === "settings" && syncOn()) return pullSettings();
  if (kind === "consent" && ws.owner && ws.account) {
    const account = ws.account;
    const { ok, data } = await api("/api/workspace");
    if (!ok || account !== ws.account || !data?.sync) return;
    if (data.sync.decided && $("ws-consent")?.open && !ws.adopt) {
      resetConsent();
      ws.sheetShown = true;
    }
    if (!data.sync.on && !historyOnly(data) && historyOn()) return stopSync(data, t("ws.sync.stopped"), true);
    await initWorkspace(account, data);
    paintSync();
    return;
  }
  if (kind !== "refresh") return;
  if (!historyOn()) return;
  if (pulling) { pullAgain = true; return; }
  if (!peerTimer) peerTimer = setTimeout(() => { peerTimer = 0; pull(); }, 100);
}
let watching = false;
function watch() {
  if (watching) return;
  watching = true;
  if (accountHistory) {
    try {
      peers = new BroadcastChannel(channelName);
      peers.onmessage = event => changedInPeer(event.data);
    } catch { /* Storage pulse fallback. */ }
    window.addEventListener("storage", event => event.key === channelName && changedInPeer(event.newValue));
  }
  const resume = () => {
    if (!historyOn()) return;
    pull();
    push();
    if (accountHistory && syncOn()) pullSettings().then(() => pushSettings());
  };
  document.addEventListener("visibilitychange", () => document.visibilityState === "visible" && resume());
  window.addEventListener("online", () => { ws.retryAt = 0; resume(); });
  setInterval(() => document.visibilityState === "visible" && historyOn() && pull(), POLL_MS);
}

async function refreshInfo() {
  const before = ws.info;
  const { ok, data } = await api("/api/workspace");
  // A transient read failure, or a stale quota response after opt-out,
  // cannot change the person's choice.
  if (ok && data?.sync && before === ws.info) {
    ws.info = { ...ws.info, ...data };
    if (!historyOn() && ws.st) keepHere();
  }
  paintSync();
}

// consent sheet

let consentSheet;
export async function openConsent({ step = 1 } = {}) {
  const owner = ws.owner;
  if (!owner || !ws.account) return;
  ws.sheetShown = true;
  try {
    const { makeSheet } = await import("./workspace-consent.js");
    if (owner !== ws.owner || !ws.account) return;
    consentSheet ??= makeSheet({
      ws, adoptProviders, syncOn, adopt, api, resetConsent, adoptPending,
      firstOpen, answer, questionsLeft, laterBoth,
    });
    consentSheet.openConsent({ step });
  } catch {
    if (owner === ws.owner) {
      ws.sheetShown = false;
      toast(t("ws.err"), "error");
    }
  }
}

function firstOpen() {
  const info = ws.info || {};
  if (!historyOnly(info) && info.sync?.available && !info.sync?.decided && !ws.answers.sync) return "sync";
  return "memory";
}

function questionsLeft() {
  if (hasHistory(ws.info)) return false; // Optional memory and full sync live in Settings.
  return ws.changing || (historyOnly(ws.info) ? ["memory"] : ["sync", "memory"])
    .some(k => ws.info?.[k]?.available && !ws.info[k].decided && !ws.answers[k]);
}

async function answer(kind, value, focus) {
  const owner = ws.owner, dlg = $("ws-consent");
  const card = dlg?.open && dlg.querySelector(".ws-card");
  if (card) {
    if (card.hasAttribute("aria-busy")) return;
    card.setAttribute("aria-busy", "true");
    card.querySelector(".ws-error")?.remove();
  }
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 20000);
  const body = { [kind]: value, v: 1 };
  if (kind === "history" && value && ws.info.sync.history_after) body.history_after = ws.info.sync.history_after;
  const { ok, data } = await api("/api/workspace/consent", { method: "POST", body, signal: ctrl.signal });
  clearTimeout(timer);
  if (owner !== ws.owner || (card && (!card.isConnected || !dlg.open))) return;
  const accepted = kind === "history"
    ? data?.sync?.decided && !data.sync.on && (data.sync.history === true) === value
    : data?.[kind]?.on === value && data[kind].decided;
  if (!ok || !accepted) {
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
  if (!syncOn()) {
    resetSettings();
    ws.adopt = ws.studio = null;
  }
  const info = ws.info;
  const left = questionsLeft();
  if (kind === "history" || kind === "sync") notifyPeers("consent");
  if (kind === "history") {
    if (value) {
      ws.stopped = false;
      if (ws.st) ws.st.epoch = info.epoch;
      saveState();
      firstPull();
    }
    hooks.renderSidebar?.();
  }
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
  if (!left && !adoptPending() && !accountHistory) {
    setTimeout(() => {
      if (owner !== ws.owner || adoptPending() || ws.changing) return;
      if ($("ws-consent")?.open) $("ws-consent").close();
      // First-day prompts (docs/PERSONALIZATION.md).
      import("./personal.js").then((m) => m.maybeFirstDay({ on: perso().on }));
    }, value === true && kind === "sync" ? 900 : 300);
  }
  if (card) {
    consentSheet?.paintConsent(left ? 1 : 2);
    dlg.querySelector("[data-ws-focus]")?.focus();
  }
  paintSync();
  if (!card && (focus || kind === "history")) $(focus || "sync-on")?.focus();
  paintMemory();
}

function laterBoth() {
  if (ws.adopt) adopt(false);
  const body = { v: 1 };
  const info = ws.info || {};
  if (hasHistory(info)) return;
  if (!historyOnly(info) && info.sync?.available && !info.sync?.decided && !ws.answers?.sync) body.sync = "later";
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

// Only report a saved copy after the server has acknowledged it. Pending
// writes live in this tab, so losing the connection must stay visible.
export function paintHistory(el = $("history-settings")) {
  if (!el) return;
  const on = historyOn();
  const tab = on && keptHere(hooks.currentId?.());
  const key = !on ? historyOff() ? "ws.history.off" : "ws.tab"
    : tab ? "ws.tab"
    : ws.quotaFull ? "ws.history.full"
    : waiting() ? !navigator.onLine ? "ws.history.offline" : ws.failures ? "ws.history.retry" : "ws.history.saving"
    : state.convs.some(e => e.own === ws.owner && e.rev) ? "ws.history.saved" : "ws.history.on";
  const label = t(key);
  if (el.textContent === label) return;
  el.title = t(!on || tab ? "ws.device" : ws.quotaFull ? "ws.sync.full" : waiting() ? "ws.history.wait" : "ws.sync.title");
  el.replaceChildren(icon(!on ? "monitor" : ws.quotaFull || waiting() ? "info" : "check"),
    h("span", { role: "status", text: label }));
}

function paintSync(el = $("ws-sync")) {
  paintHistory();
  if (accountHistory) for (const refresh of fileHistoryListeners) refresh();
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
  const on = historyOn();
  const hosted = hasHistory(info);
  const offer = !on && hosted;
  const confirmWipe = () => {
    offStep = "wipe";
    paintSync();
    $("ws-wipe-cancel")?.focus();
  };
  const cancel = () => {
    offStep = null;
    paintSync();
    $("sync-on")?.focus();
  };
  const sw = h("input", {
    type: "checkbox",
    id: "sync-on",
    role: "switch",
    checked: on,
    onchange: (e) => {
      if (e.target.checked) {
        e.target.checked = false;
        e.target.disabled = true;
        answer(offer ? "history" : "sync", true);
      }
      else {
        e.target.checked = true; // the inline choice decides
        offStep = "ask";
        paintSync();
        $("ws-off-keep")?.focus();
      }
    },
  });
  const parts = [
    title,
    h("p", { class: "hint", text: t(offer ? "ws.history.enable" : hosted ? "ws.history.lead" : "ws.sync.lead") }),
    h("label", { class: "check ws-switch" }, sw, h("span", { class: "check-title", text: t(hosted ? "ws.history.q" : "ws.sync.fullSwitch") })),
  ];
  if (ws.stopped || (!on && info.sync.decided)) parts.push(h("p", { class: "ws-status", role: "status", text: t(info.sync.partial ? "ws.wipe.partial" : "ws.sync.stopped") }));
  if (on) {
    if (hosted) parts.push(h("label", { class: "check ws-switch" },
      h("input", { type: "checkbox", role: "switch", id: "ws-sync-extra", checked: syncOn(), onchange: e => {
        const enable = e.target.checked;
        e.target.checked = !enable;
        e.target.disabled = true;
        answer(enable ? "sync" : "history", true, "ws-sync-extra");
      }}),
      h("span", { class: "ws-check-text" },
        h("span", { class: "check-title", text: t("ws.history.extra") }),
        h("span", { class: "ws-check-desc", text: t("ws.history.extra.desc") }))));
    if (syncOn() && studioLocal()) parts.push(button("btn-outline btn-small", "", t("ws.step2.import"), () => {
      const lib = studioLocal();
      if (lib && syncOn()) offerAdoption([], lib);
    }, { id: "ws-studio-import" }));
    const n = Object.keys(ws.st?.pending || {}).length;
    const status = ws.quotaFull
      ? t("ws.sync.full")
      : n
        ? t(navigator.onLine ? "ws.sync.saving" : n === 1 ? "ws.sync.pending.one" : "ws.sync.pending", { n })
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
      syncOn() && h(
        "label",
        { class: "check ws-check" },
        h("input", { type: "checkbox", id: "ws-footprint", checked: !!info.sync.footprint, onchange: async (e) => {
          const value = e.target.checked;
          e.target.disabled = true;
          const { ok, data } = await api("/api/workspace/consent", { method: "POST", body: { footprint: value, v: 1 } });
          if (ok && data?.sync?.footprint === value) {
            ws.info = { ...ws.info, ...data };
            if (accountHistory) {
              resetSettings();
              beginSettings();
              pullSettings();
              notifyPeers("consent");
            } else prefsChanged();
          } else toast(t("ws.err"), "error");
          paintSync();
          $("ws-footprint")?.focus();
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
          button("btn-primary", "", t("ws.sync.off.keep"), turnOff, { id: "ws-off-keep" }),
          button("btn-outline btn-danger", "", t("ws.sync.off.wipe"), confirmWipe, { id: "ws-off-wipe" }),
          h("p", { class: "hint ws-inline-hint", text: t("ws.sync.off.keep.hint") }),
          button("btn-quiet btn-small", "", t("ws.cancel"), cancel),
        ),
      ); // prettier-ignore
  }
  parts.push(
    h(
      "div",
      { class: "data-row ws-data-row" },
      button("btn-outline", "download", t("ws.export"), exportAll, { "data-act": "ws-export" }),
      info.quota?.convs || on
        ? button("btn-outline btn-danger", "trash", t("ws.wipe"), confirmWipe, { "data-act": "ws-wipe" })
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
        button("btn-outline", "", t("ws.cancel"), cancel, { id: "ws-wipe-cancel" }),
      ),
    ); // prettier-ignore
  const focused = el.contains(document.activeElement) && document.activeElement?.id;
  el.replaceChildren(...parts.filter(Boolean));
  if (focused) $(focused)?.focus({ preventScroll: true });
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
  stopSync({ epoch, sync: { ...ws.info.sync, on: false, history: false, decided: true, partial }, quota: { ...ws.info.quota, bytes: 0, convs: 0 } }, note);
  if (hasHistory(ws.info) && !partial) await refreshInfo(); // New history_after for a later explicit opt-in.
  toast(note, partial ? "error" : "ok", { key: "wipe" });
}

async function turnOff() {
  const { ok, data } = await api("/api/workspace/consent", { method: "POST", body: { sync: false, v: 1 } });
  if (!ok || !data?.sync?.decided || data.sync.on || data.sync.history) return toast(t("ws.err"), "error");
  stopSync(data, t("ws.sync.stopped"));
}

function stopSync(data, note, fromPeer = false) {
  resetSettings();
  offStep = null;
  keepHere();
  ws.info = { ...ws.info, ...data };
  ws.st = { ...ws.st, epoch: data.epoch, cursor: 0, pending: {} };
  saveState();
  announce(note);
  if (!fromPeer) notifyPeers("consent");
  hooks.renderSidebar?.();
  paintSync();
  if (!fromPeer) $("sync-on")?.focus();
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

let editor;
function paintMemory() {
  editor?.paintMemory();
}

export function memoryPanel() {
  if (!ws.account || !ws.info?.memory?.available || onLocalOrigin()) return null;
  const el = h("section", { class: "panel pz-panel ws-mem", id: "settings-memory", "aria-labelledby": "ws-mem-title" },
    h("h3", { id: "ws-mem-title", text: t("ws.mem.title") }));
  const owner = ws.owner;
  const show = () => {
    if (owner !== ws.owner || !ws.info?.memory?.available) return;
    editor.paintMemory(el);
    if (ws.info.memory.on && !ws.memory) editor.loadMemory();
  };
  if (editor) show();
  else import("./workspace-memory.js").then(({ memoryEditor }) => {
    editor ??= memoryEditor({ ws, api, refreshMemory, provenanceText });
    show();
  }).catch(() => el.append(h("p", { role: "alert", text: t("ws.err") })));
  return el;
}

const memoryEligible = e => !e.device && (e.own === ws.owner || (!e.own && (!accountHistory || unsyncedIds.has(e.id))));

function newMessagesSince(iso) {
  const since = iso ? Date.parse(iso) : 0;
  let n = 0;
  for (const e of state.convs) {
    if ((e.updated || 0) <= since || !memoryEligible(e)) continue;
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
    .filter(memoryEligible)
    .slice(0, 40)
    .map((e) => ({ ...(hooks.loadConv?.(e.id) || {}), updated: e.updated }));
  const excerpt = D.excerptFrom(convs, since, { owner: ws.owner });
  if (!excerpt.length) {
    if (manual) toast(t("ws.mem.now.few"), "info");
    return;
  }
  ws.memBusy = manual;
  paintMemory();
  const { ok, status, data } = await api("/api/workspace/memory/refresh", { method: "POST", body: { excerpt, manual, lang: state.prefs.lang } });
  ws.memBusy = false;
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
