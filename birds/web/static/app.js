import { accountHistory, openingHealth, selectedRow, selectionMark } from "./chat-memory.js";
import { accountFile, deviceOnly, INLINE_BYTES, binaryBytes, uploadLimit } from "./sync-data.js";
// Bird chat (ES modules).
import {
  $,
  activeMode,
  announce,
  b64ToBytes,
  button,
  copyText,
  download,
  extraToolLabels,
  fmtCo2,
  fmtDate,
  fmtEnergy,
  fmtBytes,
  fmtInt,
  h,
  icon,
  isDemo,
  localPair,
  downKey,
  modelLabel,
  modelState,
  confirmedPause,
  onLocalOrigin,
  prefsListeners,
  savePrefs,
  smooth,
  state,
  stepTool,
  store,
  t,
  toast,
  uid,
  A1_RANGE,
  selectionOf,
} from "./core.js";
import * as qa from "./quick-actions.js"; // the one catalogue: starters, « / », « + Outils », welcome
import * as am from "./answer-menu.js"; // « Mes demandes », quotes, branches (docs/UX.md § Menu des réponses)
import { agentSeed, branchAttachments, branchTitle, branchTurns, firstZone, slashRequests, redoBody, redoOf, touched as touchedRequest, withQuotes, wordCount } from "./answer-menu-data.js";
import { droppedTurn, errorText, interrupted, keepPartial, planFeature, retryAfter, unfinished } from "./errors.js";
import { monthlyBlocked } from "./quota-data.js";
import {
  clearQuotaStop,
  quotaEvent,
  quotaHold,
  quotaNudge,
  quotaRefused,
  quotaStop,
  refreshQuota,
  renderQuota,
  setQuota,
  setQuotaHandlers,
} from "./quota.js"; // the daily quota without an account (docs/QUOTAS.md)
import { greeting, legalLinks, sitePage, TERMS_AT, termsNews, usageHash } from "./account-data.js"; // the site's pages in the page's language
import { accountEmail, initAccount, loadAccount, openPanel as openAccountPanel, profile, signOutNow, upgradeAction, upgradeButton } from "./account.js";
// docs/WAKING.md
import { closeWaking, openWaking, setWakingHooks, wakeCard, wakingReady, wakingShown, wakingWatched, watchWaking } from "./waking.js";
import {
  addImage,
  BINARY_EXT,
  bindLightbox,
  busyImages,
  computerFile,
  docCard,
  imageCard,
  isImageFile,
  openLightbox,
  pending,
  readDocument,
  readyImages,
  removeImage,
  safeName,
  TEXT_EXT,
} from "./attach.js";
import * as lazy from "./lazy.js"; // the canvas (decks, documents, code, sheets), widgets, charts: on first need
import { mountPicker, updatePicker } from "./reflexion.js"; // Mode Réflexion: the bird picker
import { applyPlan, effectiveChoice, isLimited, localLimits, normalizeChoice, planAccess, planLimits, thinks } from "./reflexion-data.js";
import * as cx from "./conversation.js"; // versions, inline edit, documents in context, dialogs, back button
import * as kept from "./keep.js"; // PDFs, office files and image thumbnails kept across a reload (IndexedDB)
import {
  autoTitle,
  cleanTitle,
  contextDocs,
  relinkDocs,
  convLangToSend,
  convText,
  deliverableTitle,
  outputsOf,
  findIn,
  fork,
  interruptedCode,
  keepConvLang,
  switchVersion,
  userTitled,
  validGroup,
} from "./conversation-data.js";

import {
  installRouting,
  localKnown,
  localOffered,
  localizeEvent,
  offerLocal,
  openPairDialog,
  refreshLocal,
  renderLocalStrip,
  useLocal,
} from "./local.js"; // Bird local (docs/LOCAL.md)
import { loadAgentMode, saveAgentMode } from "./agent-mode.js"; // Mode Agent: Auto by default; Activé for this session only
import * as pz from "./personal.js"; // custom instructions, temporary chat, pin / archive, read aloud
import * as wsp from "./workspace.js"; // the synced workspace and the memory (signed in, with the person's yes)
// Load projects after first paint and redraw when ready (docs/PROJECTS.md).
let prj = null;
let prjAsk = null;
let projectHooks = {};
function projects() {
  prjAsk ||= import("./projects.js").then(
    (m) => {
      prj = m;
      m.setProjectHooks(projectHooks);
      // The synced index may have moved this conversation.
      if (state.conv) m.reconcile(state.conv);
      renderSidebar();
      updateTop();
      m.pull(); // the account's projects, when the sync is on (its first pull may have gone before they were here)
      return m;
    },
    (err) => {
      prjAsk = null; // asked again at the next need
      throw err;
    },
  );
  return prjAsk;
}
// Lazy local document index for # and project sources (docs/KNOWLEDGE.md).
let kb = null;
let kbAsk = null;
function knowledge() {
  kbAsk ||= import("./knowledge.js").then(
    (m) => {
      kb = m;
      m.setKnowledgeHooks({ conv: () => state.conv, showView, saveConv: () => saveConv(), updateTop, input });
      m.syncChips();
      return m;
    },
    (err) => {
      kbAsk = null;
      throw err;
    },
  );
  return kbAsk;
}
import { sseEvents } from "./studio-core.js";
import { agentPlaceholder, initStudioPick, setStudioHooks, studioEvent, studioPayload, studioReady, syncPick, turnByline } from "./studio-pick.js"; // Bird AI Studio

// Load conversation modules at idle or first use. afterEngine redraws the active view.
let MA = null; // made-data.js
let placePayload; // brief-place.js, first needed by the first message
let T = null; // turns.js
let V = null; // views.js
const MOD = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || "") ? "⌘" : "Ctrl"; // shortcut tooltips
let AG = null; // agents.js
let PL = null; // plan.js
let RS = null; // research.js
let FU = null; // followups.js
let engineAsk = null;
let MP = null; // model-picker.js
let NT = null; // notes.js
let CU = null; // chatux.js
let RP = null; // repo-picker.js
let engineToldFail = false;
const engineSetup = []; // hooks and wiring given to the modules once they are here (init)

// Append the full cascade before module styles and retire the first-screen sheet after load.
let allCss = null;
function loadAllCss() {
  allCss ||= new Promise((done, failed) => {
    const first = document.querySelector("link[data-all]");
    if (!first) return done();
    const link = Object.assign(document.createElement("link"), { rel: "stylesheet", href: first.dataset.all });
    link.dataset.bundle = first.dataset.bundle || "";
    link.onload = () => {
      first.remove(); // the same rules again, in the same order: nothing on screen changes
      done();
    };
    link.onerror = () => {
      allCss = null; // asked again at the next need
      link.remove();
      failed(new Error("all.css"));
    };
    first.after(link); // before any sheet a module adds later (canvas.css…): the cascade's order stays
  });
  return allCss;
}

function engine() {
  if (!engineAsk) {
    const base = new URL("./", import.meta.url).href;
    for (const name of (document.querySelector('meta[name="bird-engine"]')?.content || "").split(/\s+/).filter(Boolean))
      if (!document.querySelector(`link[href="${base}${name}"]`))
        document.head.append(Object.assign(document.createElement("link"), { rel: "modulepreload", href: base + name }));
    engineAsk = Promise.all([
      import("./turns.js"),
      import("./made-data.js"),
      import("./views.js"),
      import("./agents.js"),
      import("./plan.js"),
      import("./research.js"),
      import("./followups.js"),
      import("./modules.js"),
      import("./richcode.js"),
      import("./brief-place.js"),
      import("./delight.js"), // the bird lands when an answer is metered, the receipt's leaf sprouts, an Easter egg
      loadAllCss(),
    ]).then(([turns, made, views, agents, plan, research, followups, modules, richcode, place]) => {
      placePayload = place.placePayload;
      [T, V, AG, PL, RS, FU, MA] = [turns, views, agents, plan, research, followups, made];
      for (const set of engineSetup) set({ turns, views, modules, richcode });
      afterEngine();
    }, (err) => {
      engineAsk = null; // asked again at the next need
      throw err;
    });
  }
  return engineAsk;
}
function needEngine() {
  engine().catch(() => {
    if (engineToldFail) return;
    engineToldFail = true;
    toast(t("lazy.failed"), "error", { action: { label: t("lazy.reload"), run: () => location.reload() } });
  });
}
const onEngine = (set) => engineSetup.push(set);
let booted = false; // init drew the first screen: from then on the modules' arrival draws what is open
function afterEngine() {
  if (!booted) return; // init draws once it has them
  renderChat();
  if (PAGES.includes(state.view)) drawPage(state.view);
}
const PAGES = ["footprint", "settings", "about"];
function drawPage(view) {
  if (!V) return needEngine();
  if (view === "footprint") V.renderFootprint();
  if (view === "settings") V.renderSettings();
  if (view === "about") V.renderAbout();
}
const renderConversation = () => (T ? T.renderConversation() : state.conv?.turns?.length && needEngine());
const updateTurn = (turn) => (T ? T.updateTurn(turn) : needEngine());
const applyThinkEvent = (turn, event) => !!T && T.applyThinkEvent(turn, event);
const endThinking = (turn) => void (turn && delete turn.thinkingLive);
// WCAG 3.1.2. Mark each rendered message with its language, leaving controls in the UI language.
function markConvLang(turn = null) {
  const lang = state.conv?.lang === "fr" || state.conv?.lang === "en" ? state.conv.lang : "";
  const other = lang && lang !== state.prefs.lang ? lang : "";
  const root = turn?.id ? document.querySelector(`#conversation [data-turn="${CSS.escape(turn.id)}"]`) : $("conversation");
  for (const el of root?.querySelectorAll(".md, .bubble-text") || []) {
    if (other) el.lang = other;
    else el.removeAttribute("lang");
  }
}
const updateStream = (turn) => (T ? T.updateStream(turn) : needEngine());
const forgetRendered = () => T?.forgetRendered();
const tick = () => T?.tick();
let planTimer = 0; // the plan card's countdown (Auto, high confidence)
let teamDone = false; // a team finished while the tab was hidden: « ✓ » in the tab title
// Keep the reasoning switch in sync with the more precise bird selection.
if (!!state.prefs.thinking !== state.thinking) {
  state.prefs.thinking = state.thinking;
  savePrefs();
}
let prefsThinking = !!state.prefs.thinking;
// Three missed 10 s heartbeats plus network jitter.
const STALL_MS = 35000;
state.agent = loadAgentMode(globalThis.localStorage, globalThis.sessionStorage);

const PASTE_AS_FILE = 3000; // characters: longer pasted text becomes an attached document

// Account conversations live in the tab until the server acknowledges them.
let leavingAccount = false;
const readable = id => {
  const e = state.convs.find(c => c.id === id);
  return !!e && (!e.own || e.own === state.wsOwner);
};

// The composer follows only the visible chat's stream.
const running = new Map();
function syncBusy() {
  const r = state.conv && running.get(state.conv.id);
  state.busy = !!r;
  state.abort = r ? r.controller : null;
  if (unsaved.size) saveNotice();
  document.getElementById("conversation")?.classList.toggle("is-busy", state.busy);
  renderQueue();
  document.dispatchEvent(new Event("bird:workspace"));
}

// — the message queue (chatux.js, queue-data.js)

// Documents attached to a queued message leave the composer with it (`queued`: the message's id) and come back
// when that message is removed or handed to a running agent as plain text.
function releaseQueuedDocs(conv = state.conv) {
  if (!CU || !conv) return;
  const ids = new Set(CU.Q.queueOf(conv).map((q) => q.id));
  const back = (conv.attachments || []).filter((a) => a.queued && !ids.has(a.queued));
  if (!back.length) return;
  for (const a of back) {
    delete a.queued;
    a.sent = false;
  }
  if (state.conv !== conv) return;
  renderAttachments();
  updateComposer();
}
const queuedDocs = (conv, id) => (conv?.attachments || []).filter((a) => a.queued === id && !a.lost);

function renderQueue() {
  const r = state.conv && running.get(state.conv.id);
  const steerTurn = r?.turn || null;
  releaseQueuedDocs();
  CU?.renderQueue(state.conv, state.busy, {
    onChange: () => (releaseQueuedDocs(), saveConv()),
    docsOf: (id) => queuedDocs(state.conv, id).map((a) => a.name),
    onSendNow: (id) => sendQueued(id),
    steers: steerTurn ? CU.Q.steersOf(steerTurn) : [],
    onSteer: steerTurn && CU.Q.canSteer(steerTurn) ? (id) => sendSteer(steerTurn, id) : null,
    onResume: () => sendQueued(),
    onEditEnd: () => {
      if (state.conv?.queuePaused === "edit" && !state.busy) sendQueued();
    },
  });
}

function enqueueMessage(text, displayedModel) {
  if (!CU) return false;
  const conv = state.conv;
  const item = CU.Q.enqueue(conv, text, displayedModel);
  if (!item) {
    toast(t("qu.full", { n: CU.Q.MAX_QUEUE }), "info");
    return true; // the text stays in the box
  }
  // Its files go with it: out of the composer now, shown on its message when it is sent.
  const docs = conv.attachments.filter((a) => !a.sent && !a.lost);
  for (const a of docs) {
    a.queued = item.id;
    a.sent = true;
  }
  if (docs.length) renderAttachments();
  delete conv.queuePaused;
  input().value = "";
  setDraft(conv, "");
  autosize();
  saveConv(conv);
  renderQueue();
  updateComposer();
  announce(t("qu.added", { n: CU.Q.queueOf(conv).length }));
  return true;
}

function sendQueued(id = null) {
  const conv = state.conv;
  if (!CU || !conv || state.busy) return;
  const item = id ? CU.Q.queueOf(conv).find((q) => q.id === id) : CU.Q.peek(conv);
  if (!item) return;
  // Pause if the tab hides the model identity.
  const displayedModel = displayedFactory();
  if (MP?.factory() && !displayedModel) {
    conv.queuePaused = true;
    saveConv(conv);
    renderQueue();
    return;
  }
  delete conv.queuePaused;
  const before = conv.turns.length;
  send(item.text, { queued: item }, displayedModel);
  if (conv.turns.length > before) {
    CU.Q.remove(conv, item.id); // it left: out of the queue (never before, so a refusal keeps it)
    saveConv(conv);
    announce(t("qu.sending"));
  } else {
    conv.queuePaused = true;
    saveConv(conv);
  }
  renderQueue();
}

// Carry an unacknowledged steering message into the next segment.
async function sendSteer(turn, id) {
  const conv = state.conv;
  if (!CU || !conv || !turn.steerRun) return;
  const item = CU.Q.queueOf(conv).find((q) => q.id === id);
  if (!item || !CU.Q.canSteer(turn)) return;
  CU.Q.remove(conv, item.id);
  CU.Q.addSteer(turn, item, "pending");
  renderQueue();
  let delivered = false;
  try {
    const r = await fetch("/api/agent/steer", {
      method: "POST",
      headers: requestHeaders(),
      body: JSON.stringify({ run: turn.steerRun, id: item.id, text: item.text }),
    });
    if (r.ok) delivered = !!(await r.json()).delivered;
    else if (r.status === 422 && (await r.json().catch(() => null))?.detail?.code === "usage_policy") {
      CU.Q.dropSteer(turn, item.id); // declined under the usage policy: never carried, never queued again
      saveConv(conv);
      if (state.conv === conv) renderQueue();
      toast(t("policy.body"), "error");
      return announce(t("policy.body"));
    }
  } catch {
    /* offline or another instance: the message rides with the next segment, or goes back to the queue */
  }
  const now = CU.Q.steersOf(turn).find((s) => s.id === item.id);
  if (delivered && now && now.status === "pending") CU.Q.addSteer(turn, item, "sent");
  saveConv(conv);
  if (state.conv === conv) renderQueue();
  announce(t("qu.steer.sent"));
}

function endSteers(conv, turn) {
  delete turn.steerRun;
  if (!CU || !CU.Q.steersOf(turn).length) return;
  if (CU.Q.requeueUnseen(conv, turn)) saveConv(conv);
}

function afterTurnQueue(conv, turn) {
  if (!CU) return;
  const what = CU.Q.afterTurn(conv, turn.status, unfinished(turn), MP?.offer()?.key || MP?.factory());
  if (what === "none" || what === "wait") return;
  if (what === "send" && state.conv === conv && !state.busy && !CU.editingQueued()) return sendQueued();
  // Manual resume after errors or a conversation switch.
  conv.queuePaused = what === "send" && state.conv === conv && CU.editingQueued() ? "edit" : true;
  saveConv(conv);
  if (state.conv === conv) renderQueue();
}

const randomId = () =>
  globalThis.crypto?.randomUUID
    ? crypto.randomUUID()
    : "10000000-1000-4000-8000-100000000000".replace(/[018]/g, (c) =>
        (
          c ^
          (crypto.getRandomValues(new Uint8Array(1))[0] & (15 >> (c / 4)))
        ).toString(16),
      );
const newConv = () => ({
  id: uid("c"),
  cid: randomId(), // 122 random bits: prefix-cache salt and log id on the server, never shown
  title: "",
  created: Date.now(),
  updated: Date.now(),
  turns: [],
  attachments: [],
});

// Skip personalization once on request, including server notes (docs/PERSONALIZATION.md).
let noPersonalOnce = false;
const pzHooksShow = (id) => {
  showView("settings");
  requestAnimationFrame(() => $(id)?.scrollIntoView({ block: "start", behavior: smooth() }));
};
function personalPayload(conv) {
  if (noPersonalOnce) {
    noPersonalOnce = false;
    return { nopers: true };
  }
  const p = wsp.perso();
  const candidate = p.on ? pz.prefCandidate(conv, { perso: true, recall: p.recall, memoryOffered: p.memory && !wsp.memoryRev() }) : "";
  return pz.customPayload(state.prefs, { temp: pz.isTemp(conv), candidate });
}

/** {temp} for a temporary chat, else the memory snapshot this conversation pinned at its first message (stable prompt). */
function memoryPayload(conv) {
  if (pz.isTemp(conv)) return { temp: true };
  if (conv.mem_rev === undefined) {
    const rev = wsp.memoryRev();
    if (rev === null) return {};
    conv.mem_rev = rev;
  }
  return { mem_rev: conv.mem_rev };
}

function browserTz() {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || null;
  } catch {
    return null;
  }
}

function slim(conv) {
  return {
    ...conv,
    // Large attachments are restored separately from IndexedDB.
    attachments: (conv.attachments || []).map((a) =>
      a.encoding === "base64" ? { ...a, content: null, lost: true } : a,
    ),
    turns: slimTurns(conv.turns),
  };
}

// Include hidden answer versions.
function slimTurns(list) {
  return (
    list
      // Drop expired checkpoints (~160 kB).
      .map((turn) =>
        turn.crew?.checkpoint && !(turn.crew.checkpointExp > Date.now() / 1000)
          ? {
              ...turn,
              crew: {
                ...turn.crew,
                checkpoint: "",
                next: "",
                checkpointExp: 0,
              },
            }
          : turn,
      )
      // Keep interrupted tasks with checkpoints, versions or a live server stream (docs/RESUME.md).
      // The last answer stays even when nothing arrived yet (files still uploading): after a reload it is an
      // interrupted answer with its retry, never a question left alone.
      .filter(
        (turn, i) =>
          turn.role === "user" ||
          turn.status !== "running" ||
          turn.crew?.checkpoint ||
          turn.resume?.id ||
          turn.cont ||
          turn.alts ||
          (i === list.length - 1 && list[i - 1]?.role === "user"),
      )
      .map((turn) => {
        const out = slimTurn(turn);
        if (turn.alts && Array.isArray(turn.alts.list))
          out.alts = {
            at: turn.alts.at,
            list: turn.alts.list.map((tail) =>
              Array.isArray(tail) ? slimTurns(tail) : null,
            ),
          };
        return out;
      })
  );
}

function slimTurn(turn) {
  if (turn.role === "assistant" && ["running", "slice"].includes(turn.status)) {
    const prior = replays.get(turn);
    turn = droppedTurn(turn, t("error.dropped"));
    if (prior) keepReplay(turn, prior);
  }
  if (turn.role === "user")
    return {
      ...turn,
      // Keep metadata only.
      images: (turn.images || []).map(({ name, w, h: hh, sent }) => ({
        name,
        w,
        h: hh,
        sent,
      })),
    };
  const { ui, live, text, thinkingLive, thinkDrawn, workFrom, cont, stepBase, ...rest } = turn; // transient: never stored
  return {
    ...rest,
    files: (rest.files || []).map((f) =>
      // Hosted chat bodies stay in RAM. Keep the originals until the account
      // save can budget them together. Never raise the on-disk threshold.
      f.data && f.data.length > kept.KEEP_FILE_B64 && !(accountHistory && accountFile(turn, f))
        ? { ...f, data: null } : f,
    ),
  };
}

// Keep failed writes in the originating tab and account.
const unsaved = new Map();
function pendingSave(id) {
  const item = unsaved.get(id);
  return item?.owner === accountEmail() ? item?.conv : null;
}
function saveNotice() {
  const box = $("chat-unsaved");
  box.hidden = !pendingSave(state.conv?.id);
  box.querySelector("button").disabled = !!state.busy;
}
function guardSave(e) {
  if (unsaved.size) {
    e.preventDefault();
    e.returnValue = true;
  }
}
function saveResult(conv, saved) {
  if (saved && !unsaved.delete(conv.id)) return;
  if (!saved) unsaved.set(conv.id, {conv, owner:accountEmail()});
  if (unsaved.size) window.addEventListener("beforeunload", guardSave);
  else window.removeEventListener("beforeunload", guardSave);
  if (conv === state.conv) saveNotice();
}

function saveConv(conv = state.conv) {
  if (leavingAccount || replacedByOtherTab.has(conv)) return; // (a late event of a copy this tab no longer shows)
  if (!conv || pz.isTemp(conv)) return; // a temporary chat is never written to this browser
  let persisted;
  if (!conv.turns.length) {
    store.set(`bird.conv.${conv.id}`, null);
    state.convs = state.convs.filter((c) => c.id !== conv.id);
  } else {
    conv.updated = Date.now();
    const entry = pz.keepFlags(state.convs.find((c) => c.id === conv.id), {
      id: conv.id,
      title: conv.title,
      created: conv.created,
      updated: conv.updated,
      n: conv.turns.length,
      att: conv.turns.some((x) => (x.attachments || []).length)
        ? "doc"
        : conv.turns.some((x) => (x.images || []).length)
          ? "image"
          : "",
      ...(conv.project ? { project: conv.project } : {}), // « Projets »
    });
    state.convs = [entry, ...state.convs.filter((c) => c.id !== conv.id)];
    // Coalesce streaming saves only.
    if (running.has(conv.id)) {
      laterBodies.set(conv.id, conv);
      if (!bodyTimer) bodyTimer = window.setTimeout(flushBodies, 1000);
      sidebarSoon();
      return;
    }
    laterBodies.delete(conv.id);
    persisted = writeBody(conv);
  }
  const saved = persisted !== false && store.set("bird.convs", JSON.stringify(state.convs));
  saveResult(conv, !conv.turns.length || saved);
  // Never select a background chat.
  if (saved && conv === state.conv)
    store.set("bird.current", conv.turns.length ? conv.id : null);
  if (conv.turns.length) wsp.touch(conv);
  sidebarSoon();
  return saved;
}

const laterBodies = new Map(); // conversation id -> conversation: a write coalesced during its answer
const savedStreams = new WeakMap();
let bodyTimer = 0;
// Flush before hiding the page or changing chats.
function flushBodies() {
  window.clearTimeout(bodyTimer);
  bodyTimer = 0;
  if (!laterBodies.size) return;
  const written = [];
  for (const [id, conv] of laterBodies) {
    laterBodies.delete(id);
    if (conv.turns.length && state.convs.some((c) => c.id === id)) written.push([conv, writeBody(conv)]);
  }
  const indexed = store.set("bird.convs", JSON.stringify(state.convs));
  for (const [conv, saved] of written) {
    saveResult(conv, saved && indexed);
    if (!accountHistory || !saved) continue;
    const active = running.get(conv.id);
    if (active?.following) continue; // a second reader must not overwrite the producer's checkpoint
    const stream = active?.turn;
    // A background chat needs its own recovery token too. Avoid uploading
    // the same checkpoint on every streaming save.
    if (stream) {
      const signature = [stream.resume?.id, stream.crew?.checkpoint, stream.files?.length].join("|");
      if (!document.hidden && savedStreams.get(stream) === signature) continue;
      savedStreams.set(stream, signature);
    }
    wsp.touch(conv);
  }
  if (state.conv?.turns.length && !pz.isTemp(state.conv)) {
    if (!pendingSave(state.conv.id)) store.set("bird.current", state.conv.id);
    if (!accountHistory) wsp.touch(state.conv);
  }
}

// Coalesce sidebar rebuilds.
let sidebarFrame = 0;
function sidebarSoon() {
  if (sidebarFrame) return;
  sidebarFrame = requestAnimationFrame(() => {
    sidebarFrame = 0;
    renderSidebar();
  });
}

// Parse history only after an external write. Merge revisions into the saved copy.
const changedElsewhere = new WeakSet();
window.addEventListener("storage", e => {
  if (!e.newValue || !e.key?.startsWith("bird.conv.")) return;
  const id = e.key.slice("bird.conv.".length);
  const conv = state.conv?.id === id ? state.conv : running.get(id)?.conv;
  if (conv) changedElsewhere.add(conv);
  if (state.conv?.id === id) otherTabSoon(id);
});

// Another tab of this browser went on with the open conversation (history kept in this browser, no account
// sync): an idle tab shows the newer copy, so its next message continues that conversation instead of forking it.
let otherTabTimer = 0;
const replacedByOtherTab = new WeakSet();
function otherTabSoon(id) {
  clearTimeout(otherTabTimer);
  otherTabTimer = setTimeout(() => {
    const mine = state.conv;
    if (accountHistory || leavingAccount || switchingChat || mine?.id !== id) return;
    if (state.busy || state.editing || state.waitTurn || running.has(id) || pendingSave(id) || laterBodies.has(id) ||
        document.querySelector(".dr[data-modified]")) return;
    const next = loadConv(id);
    if (!next || next === mine || !(next.updated > mine.updated)) return;
    if (next.turns.some((x) => x.resume || x.pending)) return; // still being written there: its end comes next
    relinkDocs(next, mine);
    state.conv = next;
    replacedByOtherTab.add(mine);
    restoreKept(next);
    forgetRendered();
    renderChat();
    renderSidebar();
    updateComposer();
    scrollToEnd(true);
  }, 400);
}

function writeBody(conv) {
  const key = `bird.conv.${conv.id}`, body = slim(conv);
  if (changedElsewhere.has(conv)) kept.includeRevisions(kept.revisions(body, store.json(key, null)));
  let json = JSON.stringify(body);
  let saved = store.set(key, json);
  if (!saved && kept.compactPreviews(body)) {
    json = JSON.stringify(body);
    saved = store.set(key, json);
  }
  // Evict synced copies only.
  for (let i = 0; !saved && i < 20 && wsp.evictOne(conv.id); i++)
    saved = store.set(key, json);
  return saved;
}
// Print lazy turns too.
window.addEventListener("beforeprint", () => T?.drawAll?.());
// Include deltas since the last flush.
function saveRunning() {
  for (const [id, { turn, conv }] of running)
    if (turn.resume?.id && !pz.isTemp(conv)) laterBodies.set(id, conv);
  flushBodies();
  if (accountHistory && !leavingAccount) wsp.flushSaved();
}
window.addEventListener("pagehide", saveRunning);
document.addEventListener("visibilitychange", () => {
  if (document.hidden) saveRunning();
  else if (accountHistory && state.conv?.turns.at(-1)?.resume?.tries) followAccountTurn(state.conv);
});

function loadConv(id) {
  if (leavingAccount || !readable(id)) return null;
  flushBodies();
  const held = pendingSave(id);
  if (held) return prj ? prj.reconcile(held) : held;
  const raw = store.json(`bird.conv.${id}`, null);
  if (!raw || !Array.isArray(raw.turns)) return null;
  raw.attachments = Array.isArray(raw.attachments) ? raw.attachments : [];
  raw.turns = loadTurns(raw.turns);
  return prj ? prj.reconcile(raw) : raw; // « Projets »: the index entry says which project (it follows the account)
}

// Discard broken version groups as a unit.
function loadTurns(list) {
  return (Array.isArray(list) ? list : [])
    .filter((x) => x && (x.role === "user" || x.role === "assistant"))
    .map((x) => {
      const out =
        x.role === "user"
          ? {
              role: "user",
              ...(typeof x.id === "string" ? { id: x.id } : {}),
              content: String(x.content ?? ""),
              // Replay the exact prompt, including transcriptions.
              sent: typeof x.sent === "string" ? x.sent : undefined,
              attachments: (x.attachments || []).map((a) =>
                typeof a === "string" ? { name: a } : a,
              ),
              images: Array.isArray(x.images) ? x.images : [],
              // Keep quotes with the question.
              ...(Array.isArray(x.quotes) && x.quotes.length
                ? { quotes: x.quotes.filter((q) => typeof q === "string" && q).slice(0, 3) }
                : {}),
              ...(x.scope?.kind === "photo" ? { scope: x.scope } : {}),
              ...(x.hidden ? { hidden: true } : {}),
              ...(x.shared ? { shared: true } : {}), // copied from someone else's link (share.js): quoted, never replayed
              // Workbook panel and selected range.
              ...(x.scope?.kind === "workbook" && typeof x.scope.name === "string" && typeof x.scope.sheet === "string"
                ? { scope: { kind: "workbook", name: x.scope.name.slice(0, 160), sheet: x.scope.sheet.slice(0, 64),
                    ...(typeof x.scope.range === "string" ? { range: x.scope.range.slice(0, 40) } : {}) } }
                : {}), // prettier-ignore
            }
          : { steps: [], ...x, files: kept.uniqueFiles(x.files), ui: {} };
      if (out.error?.code === "rate_limited") {
        delete out.error.detail;
        delete out.error.message;
      }
      delete out.alts;
      if (validGroup(x.alts, x.role))
        out.alts = {
          at: x.alts.at,
          list: x.alts.list.map((tail) =>
            Array.isArray(tail) ? loadTurns(tail) : null,
          ),
        };
      return out;
    });
}

// Per-chat drafts. Temporary ones stay in memory. Clear on send.
const drafts = new Map();
let draftTimer = 0;

function setDraft(conv, text) {
  if (!conv?.id) return;
  window.clearTimeout(draftTimer);
  const value = String(text ?? "");
  if (value.trim()) drafts.set(conv.id, value);
  else drafts.delete(conv.id);
  if (pz.isTemp(conv)) return;
  const saved = state.convs.some((c) => c.id === conv.id);
  return store.set(`bird.draft.${conv.id}`, value.trim() && saved ? value.slice(0, 24000) : null);
}

// Debounce draft writes.
function draftSoon() {
  const conv = state.conv;
  if (!conv || state.editing) return;
  if (!input().value.trim()) MA?.bindReview(conv, null);
  window.clearTimeout(draftTimer);
  draftTimer = window.setTimeout(() => state.conv === conv && setDraft(conv, input().value), 400);
}

function getDraft(conv) {
  if (!conv?.id) return "";
  return drafts.get(conv.id) ?? (pz.isTemp(conv) ? "" : store.get(`bird.draft.${conv.id}`) || "");
}

// Ask the open editor before replacing its conversation. Keep Office code lazy.
const leaveOffice = () => document.querySelector("dialog.dr[open]")?.dispatchEvent(
  new Event("bird:leave-office", { cancelable: true })) !== false;

let selection = 0, switchingChat = false;
// An explicit selection keeps the previous chat (and its draft) until the
// requested body arrives. Initial reload is different: typing cancels it.
function waitForChat(on) {
  if (switchingChat === on) return;
  switchingChat = on;
  const area = $("conversation");
  area.classList.toggle("ws-loading", on);
  if (on) area.setAttribute("aria-busy", "true");
  else area.removeAttribute("aria-busy");
  input().readOnly = on;
  for (const id of ["btn-attach", "btn-photo", "btn-tools"]) $(id).disabled = on;
  updateComposer();
}

function openConv(id) {
  if (leavingAccount || (id && !readable(id))) return;
  const ticket = ++selection;
  reloadTarget = reloadHint = null;
  endRestore();
  if (menuFor !== null) {
    menuFor = null;
    document.removeEventListener("pointerdown", convMenuOutside, true);
  }
  // Fetch account-only chats before switching.
  const current = id && id === state.conv?.id;
  const remote = id && !current && !running.has(id) && !pendingSave(id) && state.convs.find((c) => c.id === id && c.remote);
  if (remote && !store.get(`bird.conv.${id}`)) {
    waitForChat(true);
    announce(t("ws.loading"));
    wsp.fetchBody(id).catch(() => null).then((got) => {
      if (selection !== ticket || leavingAccount) return;
      if (got && readable(id)) return openConv(id);
      waitForChat(false);
      toast(t("ws.load.failed"), "error");
    });
    return;
  }
  waitForChat(false);
  if (current) {
    // Keep live streams.
    showView("chat");
    closeDrawer();
    return;
  }
  // Only after a successful remote load. A failed fetch must not discard a draft.
  if (!leaveOffice()) return false;
  // An answer in progress still belongs to the live conversation in memory.
  const conv =
    (id && running.get(id)?.conv) || (id && loadConv(id)) || newConv();
  if (state.waitTurn) stopWaiting(false);
  if (state.conv && !state.editing) setDraft(state.conv, input().value); // the text typed stays with its conversation
  if (state.conv && !state.convs.some(c => c.id === state.conv.id)) pending.drop(state.conv.id);
  state.conv = conv;
  input().value = getDraft(conv);
  autosize();
  syncBusy();
  restoreKept(conv);
  state.editing = false;
  forgetRendered();
  showView("chat");
  renderChat();
  renderSidebar();
  scrollToEnd(true);
  closeDrawer();
  followAccountTurn(conv);
}

// Thumbnails never leave this browser.
function keepThumbs(conv, user) {
  if (pz.isTemp(conv)) return;
  for (const img of user?.images || []) {
    const blob = img.thumb && kept.blobs.get(img.thumb);
    if (blob) kept.keep(conv.id, "img", `${user.id}:${img.name}`, { blob });
  }
}

// Transient states only. Neither local history nor account sync should replay them.
const fileState = new WeakMap(), restoring = new WeakMap();

// Restore local files and thumbnails. Missing originals require reattachment.
async function restoreKept(conv) {
  if (pz.isTemp(conv)) return;
  const lost = (conv.attachments || []).filter((a) => a.lost);
  const ghosts = [], generated = [], previews = [], decks = [];
  const walk = (list) => {
    for (const turn of list || []) {
      if (turn.role === "user" && turn.id)
        for (const img of turn.images || [])
          if (!img.thumb) ghosts.push([turn, img]);
      if (turn.role === "assistant" && !turn.shared && !turn.resume && turn.files?.length > 1 &&
          turn.files.some(f => f?.name?.endsWith?.(".pptx"))) decks.push(turn);
      if (turn.role === "assistant" && !turn.shared)
        for (const f of turn.files || []) {
          if (!f?.data && kept.generatedKey(turn, f)) generated.push([turn, f]);
          if (f?.localPreview && !f.preview?.media) previews.push(f);
        }
      for (const tail of turn.alts?.list || [])
        if (Array.isArray(tail)) walk(tail);
    }
  };
  walk(conv.turns);
  const needsStore = lost.length || ghosts.length || generated.length || previews.length;
  if (!needsStore && !decks.length) return;
  for (const [, f] of generated) fileState.set(f, "files.opening");
  const load = needsStore ? kept.load(conv.id).catch(() => new Map()) : Promise.resolve(new Map());
  restoring.set(conv, load);
  const map = await load;
  restoring.delete(conv);
  let changed = generated.length > 0;
  for (const f of previews) if (kept.restorePreview(f, map, conv.id)) changed = true;
  for (const doc of lost) {
    const got = map.get(`doc/${doc.name}`);
    if (got?.content) {
      Object.assign(doc, {
        content: got.content,
        encoding: got.encoding || "base64",
        size: got.size || doc.size,
        lost: false,
      });
      changed = true;
    }
  }
  for (const [turn, f] of generated) {
    fileState.delete(f);
    const data = map.get(`generated/${kept.generatedKey(turn, f)}`)?.content;
    if (!f.data && data) { f.data = data; changed = true; }
  }
  for (const turn of new Set(generated.map(([turn]) => turn))) turn.files = kept.uniqueFiles(turn.files);
  for (const turn of decks) {
    const check = kept.indexDecks(turn.files);
    if (!check) continue;
    const regrouped = await check;
    if (turn.resume || turn.status === "running") continue;
    const unique = kept.uniqueFiles(turn.files);
    if (regrouped || unique.length !== turn.files.length) { turn.files = unique; changed = true; }
    if (regrouped && state.conv === conv && conv.turns.includes(turn)) updateTurn(turn);
  }
  for (const [turn, img] of ghosts) {
    const blob = map.get(`img/${turn.id}:${img.name}`)?.blob;
    if (blob instanceof Blob) {
      img.thumb = URL.createObjectURL(blob);
      kept.blobs.set(img.thumb, blob);
      changed = true;
    }
  }
  if (!changed || state.conv !== conv) return;
  renderAttachments();
  updateComposer();
  renderConversation();
  refreshDeliverables(conv);
}

function refreshDeliverables(conv) {
  if (state.conv !== conv) return;
  syncDeliverableCount();
  if ($("deliverables").open) T.openDeliverables(conv, openTools);
}

function syncDeliverableCount() {
  const count = state.view === "chat" ? outputsOf(state.conv, true) : 0;
  const outputs = $("btn-deliverables");
  outputs.hidden = !count;
  $("deliverables-n").textContent = count ? String(count) : "";
  if (count) {
    outputs.title = t("deliv.open");
    outputs.setAttribute("aria-label", `${outputs.title} · ${count}`);
  }
}

/** After the first answer: a short title summarised by the model (or a mail's subject), checked here too; the
 * start of the question stays when nothing usable comes back, or when the user renamed it meanwhile. */
async function proposeTitle(conv, turn) {
  const users = conv.turns.filter((x) => x.role === "user" && !x.hidden);
  if (users.length !== 1 || !turn.answer?.content || MP?.explicitModel(turn.usage?.model_id) ||
      MP?.explicitModel(turnOffers.get(turn)?.id)) return;
  conv.titled = true;
  const before = conv.title;
  try {
    const response = await fetch("/api/title", {
      method: "POST",
      headers: requestHeaders(),
      body: JSON.stringify({
        question: users[0].content.slice(0, 4000),
        answer: String(turn.answer.content).slice(0, 1500),
        lang: (conv.lang || state.prefs.lang) === "en" ? "en" : "fr",
        ticket: turn.titleTicket || "", // the hosted model: one title call for an admitted turn (its « final » event)
        subject: String(turn.answer.draft_email?.subject || deliverableTitle(conv, turn)).slice(0, 300),
      }),
    });
    if (!response.ok) return;
    const title = cleanTitle((await response.json())?.title, "");
    if (!title || conv.title !== before || title === before) return;
    conv.title = title;
    conv.proposed = title; // told apart from a title the user typed (editSend keeps that one)
    if (state.convs.some((c) => c.id === conv.id)) saveConv(conv);
    if (state.conv === conv) {
      updateTop();
      syncTitle();
    }
  } catch {
    /* the start of the question stays */
  }
}

// — sidebar

let search = "";
let menuFor = null;
let renaming = null;
let sideFocus = null; // {id, what: "more" | "open" | "menu"}: where focus goes once the list is drawn again

/** Close a row's menu (Escape, outside click, navigation); `refocus` puts focus back on its « … » button. */
function closeConvMenu(refocus = false) {
  if (menuFor === null) return;
  const id = menuFor;
  menuFor = null;
  document.removeEventListener("pointerdown", convMenuOutside, true);
  if (refocus) sideFocus = { id, what: "more" };
  renderSidebar();
}
function convMenuOutside(e) {
  if (!e.target.closest?.(`[data-conv="${CSS.escape(menuFor || "")}"], #conv-pop`))
    closeConvMenu(false);
}
/** The row's « ⋯ » menu (N6): a popover over the list, under its button, or above it when the row is near the bottom
 *  of the screen; a phone gets a sheet at the bottom with a scrim (the thumb's zone). Fixed, so the list's scrolling
 *  box never clips it; it closes when the list scrolls (it would float away from its row). */
function placeConvMenu(menu) {
  let pop = $("conv-pop");
  if (!menu) {
    if (pop) pop.hidden = true;
    pop?.replaceChildren();
    return;
  }
  if (!pop) {
    pop = h("div", { id: "conv-pop", class: "conv-pop" });
    pop.addEventListener("click", (e) => e.target === pop && closeConvMenu(true)); // the phone's scrim
    document.body.append(pop);
  }
  pop.hidden = false;
  pop.replaceChildren(menu);
  const sheet = window.matchMedia("(max-width: 640px)").matches;
  pop.classList.toggle("conv-sheet", sheet);
  const more = document.querySelector(`[data-conv-more="${CSS.escape(menuFor || "")}"]`);
  if (sheet || !more) return;
  const r = more.getBoundingClientRect();
  const h0 = menu.offsetHeight;
  const below = window.innerHeight - r.bottom - 8;
  const up = below < h0 && r.top - 8 > below; // near the bottom: it opens upward
  const left = Math.max(8, Math.min(r.right - menu.offsetWidth, window.innerWidth - menu.offsetWidth - 8));
  menu.style.setProperty("--pop-x", `${Math.round(left)}px`);
  menu.style.setProperty("--pop-y", `${Math.round(up ? Math.max(8, r.top - h0 - 4) : r.bottom + 4)}px`);
  menu.classList.toggle("conv-up", up);
}
function convMenuKeys(e) {
  const items = [...e.currentTarget.querySelectorAll("[role=menuitem]")];
  const i = items.indexOf(document.activeElement);
  const go = {
    ArrowDown: i + 1,
    ArrowUp: i - 1,
    Home: 0,
    End: items.length - 1,
  }[e.key];
  if (go !== undefined) {
    e.preventDefault();
    items[(go + items.length) % items.length]?.focus();
  } else if (e.key === "Escape") {
    e.preventDefault();
    e.stopPropagation();
    closeConvMenu(true);
  } else if (e.key === "Tab") closeConvMenu(false);
}

const textCache = new Map(); // conversation id -> {updated, text}: what the sidebar search reads
function searchText(c) {
  const hit = textCache.get(c.id);
  if (hit && hit.updated === c.updated) return hit.text;
  const conv =
    state.conv?.id === c.id
      ? state.conv
      : running.get(c.id)?.conv || loadConv(c.id);
  const text = conv ? convText(conv) : "";
  textCache.set(c.id, { updated: c.updated, text });
  return text;
}

/** « Nouvelle conversation » in the sidebar: always there (N8: it appeared with the first message and the column
 *  jumped); on an empty chat it is only disabled-looking for nothing, so it stays a plain, quiet row. */
function syncNewButton() {
  $("btn-new").hidden = false;
}

let historyPhase = accountHistory && !["user", "local"].includes(state.prefs.mode) ? "loading" : "";
function endRestore() {
  if ($("opening-chat")) {
    $("opening-chat").remove();
    selectionMark();
  }
  delete document.documentElement.dataset.restoring;
}
function historyStatus(phase) {
  if (accountHistory && (phase === "failed" || (!phase && !wsp.historyOn()))) endRestore();
  if (!accountHistory || historyPhase === phase) return;
  historyPhase = phase;
  if (!phase && $("conv-list").querySelector(".conv-open")) {
    $("history-phase")?.remove();
    $("conv-list").setAttribute("aria-busy", "false");
  }
  else if (state.conv) renderSidebar();
}

function renderSidebar() {
  const list = $("conv-list");
  if (accountHistory && !$("opening-chat")) selectionMark(!leavingAccount && wsp.historyOn() && !pz.isTemp(state.conv) &&
    state.convs.find(c => c.id === state.conv?.id && c.rev && c.own === wsp.owner() && !c.device && !c.arch));
  const q = search.trim();
  list.setAttribute("aria-busy", String(historyPhase === "loading"));
  // Keep keyboard focus on redraw.
  const had = !sideFocus && list.contains(document.activeElement) && document.activeElement.closest("[data-conv]");
  if (had && document.activeElement.matches(".conv-open, .conv-more"))
    sideFocus = { id: had.dataset.conv, what: document.activeElement.matches(".conv-more") ? "more" : "open" };
  const box = $("conv-search");
  box.closest(".side-search").hidden = false;
  box.disabled = !state.convs.length && !q;
  $("conv-search-clear").hidden = !search;
  syncNewButton();
  delete document.documentElement.dataset.first; // theme.js's guess before this ran: the attributes above say it now
  const snippets = new Map();
  // Wait for project ownership before listing chats.
  const inProjects = prj ? prj.knownIds() : { has: (id) => !!id };
  const items = state.convs.filter((c) => !c.arch && (!c.own || c.own === state.wsOwner)).filter((c) => {
    if (!q && c.project && inProjects.has(c.project)) return false;
    if (!q || findIn(c.title || "", q)) return true;
    const hit = findIn(searchText(c), q, 12);
    if (hit) snippets.set(c.id, hit);
    return !!hit;
  });
  const historySettings = !q && accountHistory && (items.length || wsp.historyOff() || wsp.historyOn())
    ? h("button", { class: "btn btn-quiet btn-nav", type: "button", id: "history-settings",
        onclick: () => {
          if (!accountEmail()) return openAccountPanel();
          showSettingsAt("#reglages-donnees");
          engine().then(() => requestAnimationFrame(() => $("sync-on")?.focus()), needEngine);
        } }) : "";
  if (historySettings) wsp.paintHistory(historySettings);
  const notice = !q && historyPhase ? h("div", { id: "history-phase", class: "side-empty", role: "status" },
    h("span", { text: t(items.length && historyPhase === "failed" ? "ws.list.partial" : "ws.list." + historyPhase) }), " ",
    historyPhase === "failed" && h("button", { class: "link", type: "button", text: t("turn.retry"),
      onclick: () => {
        historyStatus("loading");
        if (wsp.historyOn()) wsp.pull();
        else loadAccount(true);
      } })) : "";
  if (!items.length) {
    const arch = state.convs.filter((c) => c.arch && (!c.own || c.own === state.wsOwner));
    const archHits = q ? arch.filter((c) => findIn(c.title || "", q) || findIn(searchText(c), q, 12)).length : 0;
    const projects = q ? null : prj?.sideSection();
    list.replaceChildren(
      projects || "",
      historySettings,
      notice || h("p", {
        class: "side-empty",
        hidden: !q && !arch.length && state.convs.some((c) => c.project && inProjects.has(c.project)),
        text: q ? t("side.none.q", { q }) : t(arch.length ? "side.emptyActive" : "side.empty"),
      }),
      ...(archHits > 0 ? [h(
          "p",
          { class: "side-empty side-arch-hits" },
          h("span", { text: `${t(archHits === 1 ? "side.archHits.one" : "side.archHits", { n: archHits })} · ` }),
          h("button", {
            class: "link",
            type: "button",
            text: t("side.archHits.see"),
            onclick: () => {
              showView("settings");
              V?.revealInSettings("settings-archived")?.focus();
            },
          }),
        )] : []),
    );
    pz.syncArchivedLink();
    return;
  }
  const groups = pz.sideGroups(items, new Date().setHours(0, 0, 0, 0)); // « Épinglées » first, archived apart
  const row = (c) => {
    const title = c.title || t("side.untitled");
    const current = state.conv?.id === c.id && state.view !== "project"; // a project's page: its own row is current
    if (renaming === c.id) {
      const input = h("input", {
        class: "rename",
        type: "text",
        value: title,
        maxlength: "80",
        "aria-label": t("side.rename.prompt"),
      });
      const done = (save) => {
        if (renaming !== c.id) return;
        renaming = null;
        sideFocus = { id: c.id, what: save ? "open" : "more" }; // back to the row, never to <body>
        const value = input.value.trim();
        if (save && value) {
          c.title = value;
          const conv = current ? state.conv : loadConv(c.id);
          if (conv) {
            conv.title = value;
            conv.titled = true; // the user's own title: never replaced by a proposed one
            conv.userTitled = true; // nor by editing the first question
            writeBody(conv);
          }
          store.set("bird.convs", JSON.stringify(state.convs));
          wsp.flagged(c.id); // the new title follows on the other devices
          updateTop();
        }
        renderSidebar();
      };
      input.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault(); // focus moves to the row: the same Enter must not open it (and close the drawer)
          done(true);
        }
        if (e.key === "Escape") {
          e.stopPropagation();
          done(false);
        }
      });
      input.addEventListener("blur", () => done(true));
      window.setTimeout(() => {
        input.focus();
        input.select();
      }, 0);
      return h("li", { class: "conv is-renaming" }, input);
    }
    const open = menuFor === c.id;
    return h(
      "li",
      { class: `conv${current ? " is-current" : ""}`, "data-conv": c.id },
      h(
        "button",
        {
          class: "conv-open",
          type: "button",
          "aria-current": current ? "page" : null,
          title: `${title} — ${fmtDate(c.updated)}`,
          onclick: () => openConv(c.id),
        },
        snippets.has(c.id)
          ? h(
              "span",
              { class: "cx-hit" },
              h("span", { class: "conv-title", text: title }),
              h(
                "span",
                { class: "cx-snippet", title: t("cx.search.in") },
                snippets.get(c.id).before,
                h("mark", { text: snippets.get(c.id).match }),
                snippets.get(c.id).after,
              ),
            )
          : h("span", { class: "conv-title", text: title }),
        (c.device || (accountHistory && (!wsp.historyOn() || c.own !== state.wsOwner))) &&
          h("span", { class: "ws-device-icon", role: "img", "aria-label": t("ws.device"), title: t("ws.device") }, icon("monitor")),
        running.has(c.id) &&
          h("span", {
            class: "cx-live",
            role: "img",
            "aria-label": t("cx.live.side"),
            title: t("cx.live.side"),
          }),
        c.att &&
          h(
            "span",
            {
              class: "conv-att",
              title: t(c.att === "image" ? "att.has.image" : "att.has.doc"),
            },
            icon(c.att === "image" ? "image" : "clip"),
            h("span", {
              class: "sr-only",
              text: t(c.att === "image" ? "att.has.image" : "att.has.doc"),
            }),
          ),
      ),
      h(
        "button",
        {
          class: "btn btn-quiet btn-icon btn-small conv-more",
          type: "button",
          "aria-label": t("side.more", { title }),
          "aria-haspopup": "menu",
          "aria-expanded": String(open),
          "data-conv-more": c.id,
          onclick: () => {
            if (open) return closeConvMenu(true);
            menuFor = c.id;
            sideFocus = { id: c.id, what: "menu" };
            document.addEventListener("pointerdown", convMenuOutside, true);
            renderSidebar();
          },
          onkeydown: (e) => {
            if (e.key === "ArrowDown" && !open) {
              e.preventDefault();
              e.currentTarget.click();
            }
          },
        },
        icon("more"),
      ),
      // N6: the menu floats over the list, anchored to « ⋯ » (placeConvMenu): nothing pushes the rows down
      open &&
        void (convMenuEl = h(
          "div",
          {
            class: "conv-menu cx-menu",
            id: "conv-menu",
            "data-conv-menu": c.id,
            role: "menu",
            "aria-label": t("side.more", { title }),
            onkeydown: convMenuKeys,
          },
          button(
            "btn-quiet btn-small",
            "edit",
            t("side.rename"),
            () => {
              document.removeEventListener(
                "pointerdown",
                convMenuOutside,
                true,
              );
              renaming = c.id;
              menuFor = null;
              renderSidebar();
            },
            { "data-conv-act": "rename", role: "menuitem", tabindex: "-1" },
          ),
          button(
            "btn-quiet btn-small",
            "download",
            t("side.export"),
            () => exportConv(c.id),
            { "data-conv-act": "export", role: "menuitem", tabindex: "-1" },
          ),
          prj?.menuItem(c) || "", // « Déplacer vers un projet »
          ...pz.menuItems(c, (id) => {
            document.removeEventListener("pointerdown", convMenuOutside, true);
            menuFor = null;
            if (id) sideFocus = { id, what: "more" };
          }),
          ...(V?.share.menuItems(c, () => closeConvMenu(false)) || []), // « Partager » (share.js)
          h("div", { class: "conv-menu-sep", role: "separator" }), // « Supprimer » last, set apart, in red
          button(
            "btn-quiet btn-small btn-danger",
            "trash",
            t("side.delete"),
            () => deleteConv(c.id, title),
            { "data-conv-act": "delete", role: "menuitem", tabindex: "-1" },
          ),
        )),
    );
  };
  let convMenuEl = null;
  pz.syncArchivedLink();
  list.replaceChildren(
    (!q && prj?.sideSection()) || "",
    historySettings,
    notice,
    ...groups
      .filter(([, g]) => g.length)
      .map(([label, g]) =>
        h(
          "section",
          null,
          h("h3", { class: "eyebrow", text: t(label) }),
          h("ul", null, g.map(row)),
        ),
      ),
  );
  placeConvMenu(convMenuEl);
  if (sideFocus) {
    const { id, what } = sideFocus;
    sideFocus = null;
    const row = list.querySelector(`[data-conv="${CSS.escape(id)}"]`);
    const el =
      what === "menu"
        ? convMenuEl?.querySelector("[role=menuitem]")
        : what === "open"
          ? row?.querySelector(".conv-open")
          : row?.querySelector(".conv-more");
    el?.focus({ preventScroll: true });
  }
  prj?.decorate(list); // a conversation dragged onto a project (desktop)
}

function exportConv(id) {
  const conv = state.conv?.id === id ? state.conv : loadConv(id);
  if (!conv) return;
  const name = `${
    (conv.title || "bird")
      .toLowerCase()
      .normalize("NFKD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "")
      .slice(0, 40) || "bird"
  }.md`;
  closeConvMenu(true);
  engine().then(() => {
    download(name, "text/markdown;charset=utf-8", T.exportMarkdown(conv));
    toast(t("toast.exported"), "ok");
  }, needEngine);
}

/** Delete at once, with « Annuler » in the toast for a few seconds (no blocking confirm()). */
function deleteConv(id, title) {
  const wasOpen = state.conv?.id === id;
  if (wasOpen && !leaveOffice()) return;
  flushBodies();
  running.get(id)?.controller.abort(); // an answer still being written there stops with it
  pz.forgetHabits(id); // its clicks leave « Vos habitudes » too
  const latest = wasOpen ? state.conv : pendingSave(id);
  const backup = latest || loadConv(id);
  const raw = latest?.turns.length ? JSON.stringify(slim(latest)) : store.get(`bird.conv.${id}`);
  const owner = accountEmail(), draft = wasOpen && !state.editing ? input().value : getDraft({id});
  unsaved.delete(id);
  const at = state.convs.findIndex((c) => c.id === id);
  const entry = state.convs[at];
  store.set(`bird.conv.${id}`, null);
  store.set(`bird.draft.${id}`, null);
  drafts.delete(id);
  pending.drop(id);
  state.convs = state.convs.filter((c) => c.id !== id);
  store.set("bird.convs", JSON.stringify(state.convs));
  if (menuFor !== null) {
    menuFor = null;
    document.removeEventListener("pointerdown", convMenuOutside, true);
  }
  placeConvMenu(null); // the floating menu (a phone's sheet and its scrim) goes with its row
  if (wasOpen) openConv(null);
  else renderSidebar();
  if (
    !$("sidebar").contains(document.activeElement) ||
    document.activeElement === document.body
  )
    $("conv-search").focus({ preventScroll: true });
  window.setTimeout(() => {
    if (state.convs.some((c) => c.id === id)) return;
    kept.drop(id);
    wsp.removed(id, entry); // the other devices delete it too
    V?.share.forgetConvs([id]); // its public links stop opening too (share.js)
  }, 9000); // after « Annuler »
  toast(t("cx.side.deleted", { title }), "ok", {
    ms: 8000,
    action: {
      label: t("act.undo"),
      run: () => {
        if (!raw || !entry || accountEmail() !== owner || state.convs.some((c) => c.id === id)) return;
        const saved = store.set(`bird.conv.${id}`, raw);
        state.convs.splice(
          Math.min(Math.max(at, 0), state.convs.length),
          0,
          entry,
        );
        const indexed = store.set("bird.convs", JSON.stringify(state.convs));
        if (draft) drafts.set(id, draft);
        const noted = !draft || store.set(`bird.draft.${id}`, draft.slice(0, 24000));
        if (backup && (!saved || !indexed || !noted)) saveResult(backup, false);
        if (wasOpen && !state.conv?.turns.length) openConv(id);
        else renderSidebar();
        sideFocus = null;
        announce(t("cx.side.restored"));
        document
          .querySelector(`[data-conv="${CSS.escape(id)}"] .conv-open`)
          ?.focus({ preventScroll: true });
      },
    },
  });
}

/** « Effacer toutes les conversations » (Réglages › Données, never beside the sidebar's navigation): a styled
 * dialog (light and dark, the app's tone), the safe answer focused. */
async function clearAll() {
  const ok = await cx.confirmDialog({
    title: t("cx.clear.title"),
    text: [t("cx.clear.text"), wsp.historyOn() && t("ws.clear.synced"), prj?.liveProjects().length > 0 && t("prj.clear.keep")]
      .filter(Boolean)
      .join(" "), // « Projets » are not conversations: they stay, and the dialog says so
    ok: t("cx.clear.ok"),
    cancel: t("cx.clear.cancel"),
  });
  if (!ok || !leaveOffice()) return;
  for (const r of running.values()) r.controller.abort();
  for (const c of state.convs) wsp.removed(c.id, c); // synced ones: deleted on the other devices too
  V?.share.forgetConvs(state.convs.map((c) => c.id), { all: true }); // and every public link (share.js)
  for (const key of store.keys("bird.conv.")) store.set(key, null);
  for (const key of store.keys("bird.draft.")) store.set(key, null); // nor what was typed and not sent
  window.clearTimeout(draftTimer);
  drafts.clear();
  unsaved.clear();
  pending.drop();
  input().value = "";
  kept.dropAll();
  state.convs = [];
  store.set("bird.convs", null);
  store.set("bird.current", null);
  openConv(null);
  toast(t("toast.cleared"), "ok");
}

const photoItems = () =>
  [...$("photo-menu").querySelectorAll("[role=menuitem]")].filter(
    (b) => !b.hidden && b.getClientRects().length > 0, // the « + » sheet's own rows are a phone's only (app.css)
  );
/** Open or close the photo sheet and its scrim; `refocus` puts focus back on the button that opened it. */
function setPhotoMenu(open, refocus = false) {
  $("photo-menu").hidden = !open;
  $("photo-scrim").hidden = !open;
  $("btn-photo").setAttribute("aria-expanded", String(open));
  if (!open && refocus) $("btn-photo").focus();
  if (open) cx.openLayer("photo", () => setPhotoMenu(false, true));
  else cx.closedLayer("photo");
}

const isNarrow = () => window.matchMedia("(max-width: 900px)").matches;
/** FLIP: the chat (.main) and its columns are put back where they were (a transform: never a layout shift), then
 * glide to their new place. A column only makes up for what .main's own glide does not. */
function glide(before) {
  if (
    !before?.length ||
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  )
    return;
  const moves = before.map(([el, left]) => [
    el,
    left - el.getBoundingClientRect().left,
  ]);
  const parent = moves.find(([el]) => el.classList.contains("main"))?.[1] || 0;
  const live = [];
  for (const [el, moved] of moves) {
    const dx = el.classList.contains("main") ? moved : moved - parent;
    if (!el.isConnected || Math.abs(dx) < 1) continue;
    el.style.setProperty("--glide", `${dx}px`); // a custom property (CSP: no inline style attribute is parsed)
    el.classList.add("is-gliding");
    live.push(el);
  }
  if (!live.length) return;
  document.body.getBoundingClientRect(); // the start frame is laid out before the transition runs
  for (const el of live) el.classList.add("glide-go");
  setTimeout(() => {
    for (const el of live) {
      el.classList.remove("is-gliding", "glide-go");
      el.style.removeProperty("--glide");
    }
  }, 320);
}

function setSidebar(open) {
  const side = $("sidebar");
  const modal = open && isNarrow(); // on phones and tablets the open drawer is a modal: what is behind it is inert
  document.body.classList.toggle("side-open", open);
  document.body.classList.toggle("side-closed", !open);
  delete document.documentElement.dataset.side;
  $("btn-menu").setAttribute("aria-expanded", String(open));
  $("backdrop").hidden = !modal;
  for (const el of document.querySelectorAll(".main, .skip")) el.inert = modal;
  // focus leaves the drawer before it turns inert, back to the button that opened it
  if (!open && side.contains(document.activeElement)) $("btn-menu").focus();
  side.inert = !open;
  if (!isNarrow()) store.set("bird.side", open ? "1" : "0");
  // The first visible control gets focus in a modal drawer.
  if (modal) {
    side.setAttribute("role", "dialog");
    side.setAttribute("aria-modal", "true");
  } else {
    side.removeAttribute("role");
    side.removeAttribute("aria-modal");
  }
  if (modal) {
    const first = [...side.querySelectorAll("button, input, a[href]")].find(
      (el) => !el.disabled && el.getClientRects().length,
    );
    (first || $("btn-side-close"))?.focus();
  }
  // the open drawer on a phone is closed by the back button, not the app
  if (modal) cx.openLayer("drawer", () => setSidebar(false));
  else cx.closedLayer("drawer");
}
/** Tab and Shift+Tab wrap inside the open drawer on narrow screens, so focus never leaves the modal. */
function trapDrawer(e) {
  if (
    e.key !== "Tab" ||
    !isNarrow() ||
    !document.body.classList.contains("side-open")
  )
    return;
  const items = [
    ...$("sidebar").querySelectorAll(
      "button, input, a[href], [tabindex]:not([tabindex='-1'])",
    ),
  ].filter((el) => !el.disabled && !el.hidden && el.getClientRects().length);
  if (!items.length) return;
  const first = items[0];
  const last = items[items.length - 1];
  if (e.shiftKey && document.activeElement === first) {
    e.preventDefault();
    last.focus();
  } else if (!e.shiftKey && document.activeElement === last) {
    e.preventDefault();
    first.focus();
  }
}
const closeDrawer = () => isNarrow() && setSidebar(false);
const showOffice = pair => import("./office-install.js").then(m=>m.openOffice(pair),needEngine);

// Profile menu

let personGlyph = null; // the signed-out drawing of the row, kept to come back after a sign-out
const profileItems = () =>
  [...$("side-menu").querySelectorAll("[role=menuitem]")].filter((el) => !el.closest("[hidden]") && el.getClientRects().length);
let greetingTick;
function greet() {
  clearTimeout(greetingTick);
  const title = $("empty-title"), hint = $("empty")?.querySelector(".empty-promise");
  if (!title || !hint) return;
  const now = new Date();
  const hello = greeting(profile().account, state.prefs.lang, now.getHours(), state.prefs.voice?.name);
  const text = hello || t("empty.brand"), prompt = t(hello ? "empty.brand" : "empty.promise");
  if (title.textContent !== text) title.textContent = text;
  if (hint.textContent !== prompt) hint.textContent = prompt;
  if (hello && !document.hidden)
    greetingTick = setTimeout(greet, now.setMinutes(60, 0, 0) - Date.now() + 100);
}
function syncProfile() {
  greet();
  const { online, account } = profile();
  const btn = $("side-profile");
  const avatar = $("side-profile-avatar");
  const name = account ? account.name || account.email :
    t(!startupReady && historyPhase === "loading" ? "side.profile.menu" :
      online ? "side.profile.signin" : "side.profile.device");
  $("side-profile-name").textContent = name;
  $("side-profile-name").removeAttribute("data-i18n"); // its words come from here (the account, the language)
  avatar.classList.toggle("is-member", !!account);
  personGlyph ||= avatar.querySelector("svg")?.cloneNode(true) || null;
  if (account) avatar.textContent = account.initials;
  else if (!avatar.querySelector("svg") && personGlyph) avatar.replaceChildren(personGlyph.cloneNode(true));
  btn.setAttribute("aria-label", t("side.profile.aria", { name }));
  $("nav-signout-item").hidden = !account;
  // the shortcuts need a keyboard: a touch screen alone does not list them (N7)
  $("nav-shortcuts-item").hidden = window.matchMedia("(hover: none) and (pointer: coarse)").matches;
}
function closeProfileMenu(refocus = true) {
  const menu = $("side-menu");
  if (menu.hidden) return;
  menu.hidden = true;
  $("side-profile").setAttribute("aria-expanded", "false");
  document.removeEventListener("pointerdown", profileOutside, true);
  if (refocus) $("side-profile").focus({ preventScroll: true });
}
function profileOutside(e) {
  if (!e.target.closest?.("#side-menu, #side-profile")) closeProfileMenu(false);
}
function openProfileMenu(byKeyboard) {
  syncProfile();
  $("side-menu").hidden = false;
  $("side-profile").setAttribute("aria-expanded", "true");
  document.addEventListener("pointerdown", profileOutside, true);
  const first = profileItems()[0];
  if (byKeyboard) first?.focus({ preventScroll: true });
  else $("side-menu").focus({ preventScroll: true });
}
function bindProfileMenu() {
  const menu = $("side-menu");
  menu.tabIndex = -1;
  $("side-profile").addEventListener("click", (e) => (menu.hidden ? openProfileMenu(e.detail === 0) : closeProfileMenu()));
  $("side-profile").addEventListener("keydown", (e) => {
    if ((e.key === "ArrowUp" || e.key === "ArrowDown") && menu.hidden) {
      e.preventDefault();
      openProfileMenu(true);
    }
  });
  menu.addEventListener("keydown", (e) => {
    const items = profileItems();
    const i = items.indexOf(document.activeElement);
    const go = { ArrowDown: i + 1, ArrowUp: i < 0 ? items.length - 1 : i - 1, Home: 0, End: items.length - 1 }[e.key];
    if (go !== undefined) {
      e.preventDefault();
      items[(go + items.length) % items.length]?.focus();
    } else if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      closeProfileMenu(true);
    } else if (e.key === "Tab") closeProfileMenu(false);
  });
  // a menu item that opens a dialog or a page closes the menu first (the account panel, the legal pages)
  menu.addEventListener("click", (e) => {
    if (e.target.closest?.("#nav-account, a")) closeProfileMenu(false);
  });
  $("nav-signout").addEventListener("click", () => {
    closeProfileMenu(false);
    signOutNow();
  });
  prefsListeners.add(greet);
  document.addEventListener("visibilitychange", greet);
  let member;
  document.addEventListener("bird:account", ({ detail }) => {
    syncProfile();
    if (!detail) return;
    if (member !== undefined && member !== detail.email)
      balance = { owner:detail.email, base:state.health?.cloud_usage };
    if (member && member !== detail.email) {
      pending.drop();
      sentImages = new WeakMap();
      stopWaiting(false);
      state.late?.abort();
      for (const { turn, controller } of running.values())
        if (turn.mode === "server") controller.abort();
      renderAttachments();
      updateComposer();
    }
    member = detail.email;
  });
  syncProfile();
}

// — views and chrome

function showView(view, hash = VIEW_HASH[view]) {
  if (view !== "settings") state.userPanel = false; // an unfinished « Mon propre serveur » draft is dropped
  closeModelMenu(false);
  if (state.view === "studio" && view !== "studio") import("./studio.js").then((m) => m.leaveStudio()); // draft kept, test stopped
  state.view = view;
  if (view === "studio") $("nav-studio").setAttribute("aria-current", "page");
  else $("nav-studio").removeAttribute("aria-current");
  for (const name of ["chat", "footprint", "settings", "about", "studio", "api", "project", "knowledge"])
    $(`view-${name}`).hidden = name !== view;
  $("dock").hidden = view !== "chat";
  $("btn-back").hidden = view === "chat";
  syncNewButton();
  if (PAGES.includes(view)) drawPage(view); // views.js: drawn now, or on its arrival
  if (view === "studio") {
    const route = studioRoute; // #studio/agent/<id> or #studio/new, read once at start (Back, reload)
    studioRoute = "";
    import("./studio.js").then((m) => m.renderStudio(route)); // Bird AI Studio, on first need
  }
  if (view === "api") import("./api-console.js").then((m) => m.renderApiConsole()); // « Bird API », on first need
  if (view === "project") prj?.renderPage(); // « Projets »: the project's page (only projects.js opens it)
  if (view === "knowledge") knowledge().then((m) => m.renderPage()); // « Connaissances », on first need
  if (view === "project" || document.querySelector(".prj-row.is-current")) renderSidebar(); // the current project's row
  updateTop();
  syncHome();
  if (view !== "chat") {
    $("scroll").scrollTop = 0;
    closeDrawer();
    $(`view-${view}`).querySelector("h2").focus();
  }
  // the back button (or swipe-back) brings Settings, Empreinte and À propos back to the chat, never out of the app

  if (view !== "chat")
    cx.openLayer(
      "view",
      () => (showView("chat"), input().focus({ preventScroll: true })),
      hash,
    );
  else cx.closedLayer("view");
  if (view !== "chat") setHash(hash); // an address to reload or share (NAV-01); Back drops it
  updateJump();
}

const VIEW_HASH = {
  settings: "#reglages",
  footprint: "#empreinte",
  about: "#a-propos",
  studio: "#studio",
  api: "#api", // « Bird API »: the API console
  knowledge: "#connaissances", // « Bases de connaissances » and « Bird sur mesure »
};
function setHash(hash, st = history.state) {
  try {
    history.replaceState(
      st,
      "",
      `${location.pathname}${location.search}${hash || ""}`,
    );
  } catch {
    /* a sandboxed frame: the page still works */
  }
}
/** Réglages, on the model section (the model pill's « Plus de réglages », Bird local, one's own server). */
function showModelSettings() {
  showView("settings", "#reglages-modele");
  // Avoid scrolling the body.
  const go = () => {
    // N4: the « Modèle » section (a phone: its own page; a large screen: the rail scrolls to it)
    if (state.view === "settings") V.showSettingsSection("model");
  };
  if (V) go();
  else engine().then(go, needEngine);
}
/** « À propos », on « Bird dans mon entreprise » (#a-propos-entreprise: an address to share with a decision-maker). */
function showCompanySection() {
  showView("about", COMPANY_HASH);
  const go = () => state.view === "about" && import("./company.js").then((m) => m.showCompany($("scroll")));
  if (V) go();
  else engine().then(go, needEngine);
}
const COMPANY_HASH = "#a-propos-entreprise";
// N4: each settings section has an address; #reglages-modele (older links) stays the « Modèle » one
const SETTINGS_HASH = { "#reglages-environnement": "cloud", "#reglages-perso": "perso", "#reglages-donnees": "data", "#reglages-compte": "account" };
/** Réglages on one section (#reglages-donnees…). */
function showSettingsAt(hash) {
  showView("settings", hash);
  const go = () => state.view === "settings" && V.showSettingsSection(SETTINGS_HASH[hash]);
  if (V) go();
  else engine().then(go, needEngine);
}
let studioRoute = ""; // Bird AI Studio: the workspace of one agent (#studio/agent/<id>), or a new one (#studio/new)
function canCompareKpi(docs, imgs) {
  return !imgs.length && docs.length === 2 && docs.every(doc => doc.content && /\.(csv|xlsx)$/i.test(doc.name));
}

// Only adjust an unchanged KPI suggestion after adding or removing a table.
// Never take focus from the tray or rewrite a custom request.
function syncKpiSuggestion(docs) {
  const el = input();
  if (!el.value || pending.images.length) return;
  if (canCompareKpi(docs, pending.images) && el.value === t("qa.kpi.tpl")) {
    el.value = t("qa.kpi.compare.tpl");
  } else if (docs.length === 1 && el.value === t("qa.kpi.compare.tpl")) {
    el.value = t("qa.kpi.tpl");
  } else return;
  autosize();
}

function kpiPrompt() {
  if (state.view !== "chat") showView("chat");
  const el = input();
  const compare = canCompareKpi(contextDocs(state.conv?.attachments).pending, pending.images);
  const standard = t("qa.kpi.tpl"), comparison = t("qa.kpi.compare.tpl");
  // A second attachment can change the suggestion. Keep the person's own draft intact.
  if (!el.value.trim() || /^\/[^\s]*$/.test(el.value) || [standard, comparison].includes(el.value)) {
    el.value = compare ? comparison : standard;
    autosize();
    updateComposer();
  }
  slashBrowse = false;
  updateSlash();
  el.focus();
  el.setSelectionRange(el.value.length, el.value.length);
}
function openFromHash() {
  let hash = location.hash;
  if (hash === "#kpi") {
    setHash("", null);
    kpiPrompt();
    return true;
  }
  if (/^#studio\/(new|agent\/[A-Za-z0-9_-]{6,64})$/.test(hash)) {
    studioRoute = hash.slice(8);
    hash = "#studio";
  }
  const view =
    hash === "#reglages-modele"
      ? "model"
      : hash === COMPANY_HASH
        ? "company"
      : hash === "#reglages-api" // « Demander l'accès » of the site (older links): the API console, where it lives
        ? "api"
        : SETTINGS_HASH[hash]
          ? "section"
          : Object.keys(VIEW_HASH).find((v) => VIEW_HASH[v] === hash);
  if (!view) return false;
  // Clear the layer on reload so Back returns to the chat.
  setHash("", null);
  if (view === "model") showModelSettings();
  else if (view === "company") showCompanySection();
  else if (view === "section") showSettingsAt(hash);
  else showView(view);
  return true;
}

// Forward after Back (a page, the Studio's workspace): the entry is opened again where it was
cx.onForward((st) => {
  const hash = location.hash;
  if (st.birdLayer === "view" && state.view === "chat") {
    if (hash === COMPANY_HASH) {
      cx.adoptLayer("view");
      showCompanySection(); // « À propos », on « Bird dans mon entreprise » again
      return true;
    }
    if (SETTINGS_HASH[hash]) {
      cx.adoptLayer("view");
      showSettingsAt(hash);
      return true;
    }
    const route = /^#studio\/(new|agent\/[A-Za-z0-9_-]{6,64})$/.test(hash) ? hash.slice(8) : "";
    const view = route ? "studio" : hash === "#reglages-modele" ? "settings" : Object.keys(VIEW_HASH).find((v) => VIEW_HASH[v] === hash);
    if (!view) return false;
    studioRoute = route;
    cx.adoptLayer("view");
    showView(view, route ? "#studio" : hash);
    return true;
  }
  if (st.birdLayer === "studio-editor" && state.view === "studio" && /^#studio\/agent\/[A-Za-z0-9_-]{6,64}$/.test(hash)) {
    cx.adoptLayer("studio-editor");
    import("./studio.js").then((m) => m.renderStudio(hash.slice(8)));
    return true;
  }
  return false;
});

function updateTop() {
  syncPick(); // Bird AI Studio: the conversation's agent, in the composer and the empty chat
  syncReflexionLimits(); // health or the local Bird just answered: its levels, before anything is drawn
  updatePicker();
  const titles = {
    footprint: t("fp.title"),
    settings: t("set.title"),
    about: t("about.title"),
    studio: t("studio.title"),
    api: t("apikeys.console.title"),
    project: prj?.pageTitle() || "",
    knowledge: t("kb.title"),
  };
  const empty = !(state.conv?.turns || []).length;
  const page = titles[state.view];
  const quiet = !page && empty ? t("nav.new") : "";
  const title = page || quiet || state.conv?.title || t("side.untitled");
  const top = $("top-title");
  if (quiet) top.replaceChildren(h("span", { class: "sr-only", text: title }));
  else top.textContent = title;
  top.classList.toggle("is-empty", !!quiet);
  top.classList.toggle("is-page-name", !!page);
  prj?.syncTop(); // « Projets »: the open conversation's project, one tap to its page
  NT?.syncTop(); // the notepad's chip: there when this conversation (or its project) has notes
  kb?.syncChips(); // « Bases de connaissances »: the bases attached to the open conversation, above the message box
  document.querySelector(".top")?.classList.toggle("is-page", !!page);
  // the pencil: nothing to start on an empty chat (HOME-06)
  $("btn-new-top").disabled = empty && state.view === "chat";
  // Bird local is experimental: « bêta » wherever it appears, the header pill included (the owner's rule)
  const model = isDemo()
    ? `${modelLabel()} · ${t("demo.badge")}`
    : activeMode() === "local"
      ? t("mm.local")
      : modelLabel();
  const ms = modelState();
  const pill = $("btn-model");
  // Avoid claiming a model until health loads.
  const known = !!state.health && !loadingSelection();
  pill.classList.toggle("is-pending", !known);
  $("model-name").textContent = !known
    ? t("top.status.pending")
    : ms === "setup" ? `${modelLabel()} · ${t("model.setup")}` : model;
  pill.classList.toggle("is-demo", known && isDemo());
  pill.classList.toggle(
    "is-local",
    known && (activeMode() === "local" || !!state.health?.bird_local),
  );
  const cls = known
    ? {
        ready: "is-ready",
        waking: "is-waking",
        down: "is-asleep",
        off: "is-asleep",
        setup: "is-setup",
      }[ms]
    : "";
  for (const c of ["is-ready", "is-waking", "is-asleep", "is-setup"]) {
    pill.classList.toggle(c, c === cls);
    $("btn-menu").classList.toggle(c, c === cls); // on a phone the pill is hidden: the dot sits on the menu button
  }
  const said = offerMissing() ? t("md.unavailable") : monthlyLimit() ? t("md.limit") : !known
    ? t("top.status.pending")
    : t(ms === "down" ? downKey("pill") : `model.state.${ms}`, {
        model: isDemo() ? model : modelLabel(),
      });
  pill.setAttribute("aria-label", `${said}. ${t("top.status.open")}`);
  pill.title = said;
  pill.setAttribute("aria-haspopup", "menu");
  pill.setAttribute("aria-expanded", String(MP?.pickerFrom() === pill));
  $("btn-menu").dataset.state = said;
  // a phone shows the state as a dot on this button only when there is something to know: its name says it too
  $("btn-menu").setAttribute("aria-label", cls && cls !== "is-ready" ? `${t("nav.menu")} · ${said}` : t("nav.menu"));
  syncStatusLine(ms);
  pauseUI?.refreshPause();
  // « Bird API »: only where the deployment opens the API and its accounts (the console holds a person's keys)
  $("nav-api-item").hidden = !(state.health?.api?.enabled && state.health?.accounts);
  syncDeliverableCount();
  if (V) syncFootprintChip(V.totals(V.convUsages(state.conv))); // no answer measured before views.js is here
  pz.syncTemp(); // « Conversation temporaire »: its switch on an empty chat, its banner
  MP?.updateModelPicker(); // the hosted models offered here, the one chosen (model-picker.js)
  RP?.updateRepoPicker(); // « Connecter un dépôt »: the conversation's repository (repo-picker.js)
  V?.share.syncButton(); // « Partager » (share.js, with the conversation's modules)
  syncTitle();
}

/** The top-bar footprint: hidden until a first measured answer, then its energy (or emissions), never tokens,
 * which go in the tooltip (HOME-10). A scripted demo answer has no energy: it counts answers. */
function syncFootprintChip(s) {
  const chip = $("btn-footprint");
  chip.hidden = !s.n;
  if (!s.n) return;
  // Scripted demos have no measured footprint.
  const value = s.energyN ? fmtEnergy(s.energy, s.energyKind) : s.co2N ? fmtCo2(s.co2) : "";
  $("footprint-total").textContent = value;
  $("footprint-total").hidden = !value;
  chip.classList.toggle("has-figure", !!value);
  chip.setAttribute("aria-label", value ? t("fp.chip.aria", { value }) : t("fp.chip.aria.none"));
  chip.title = t("fp.chip.tip", { tokens: fmtInt(s.prompt + s.completion) });
}

/** While the model wakes up and the tab is in the background, the tab title says so. */
const VIEW_TITLE = { footprint: "fp.title", settings: "set.title", about: "about.title", studio: "studio.title",
  api: "apikeys.console.title" };
function syncTitle() {
  // the tab names the page shown (Réglages, Empreinte…), else the conversation
  const page = VIEW_TITLE[state.view];
  const base = page
    ? `${t(page)} — Bird`
    : state.conv?.title
      ? `${state.conv.title} — Bird`
      : t("app.title");
  const last = state.conv?.turns?.[state.conv.turns.length - 1];
  const waking = state.busy && last?.live?.state === "waking";
  // a team that finished while the tab was hidden: a mark in the tab title until the user comes back
  const mark = teamDone && document.hidden ? "✓ " : "";
  if (!document.hidden) backMark = false;
  // « Me prévenir »: the tab says Bird is waking up, then that it is back (the message went on its own)
  if (state.waitTurn) document.title = `${t(modelState() === "down" ? downKey("title") : "title.waking")} · ${base}`;
  else if (backMark) document.title = `${t("title.back")} · ${base}`;
  else
    document.title =
      waking && document.hidden
        ? `${t("title.waking")} · ${base}`
        : mark + base;
}

function applyTheme() {
  const theme = state.prefs.theme;
  if (theme === "light" || theme === "dark")
    document.documentElement.dataset.theme = theme;
  else delete document.documentElement.dataset.theme;
  const dark =
    theme === "dark" ||
    (theme !== "light" &&
      window.matchMedia("(prefers-color-scheme: dark)").matches);
  document
    .querySelector('meta[name="theme-color"]')
    .setAttribute("content", dark ? "#0b1220" : "#f6f5f0");
}

function applyStrings() {
  document.documentElement.lang = state.prefs.lang;
  for (const el of document.querySelectorAll("[data-i18n]"))
    el.textContent = t(el.dataset.i18n);
  for (const el of document.querySelectorAll("[data-i18n-aria]")) {
    el.setAttribute("aria-label", t(el.dataset.i18nAria));
    if (el.classList.contains("btn-icon")) el.title = t(el.dataset.i18nAria);
  }
  for (const el of document.querySelectorAll("[data-i18n-placeholder]"))
    el.placeholder = t(el.dataset.i18nPlaceholder);
  // link previews and search engines read the description in the page's language, as the title
  document.querySelector('meta[name="description"]')?.setAttribute("content", t("app.description"));
  // the sidebar's own fold button (N15): its tooltip names the shortcut, ⌘ on a Mac
  $("btn-side-close").title = `${t("side.collapse")} (${MOD}+B)`;
  syncLegal();
  syncProfile();
}

/** « Confidentialité · Conditions d'utilisation » under the message box: the site's pages in the page's language
 * (en/privacy, en/terms in English); without a site (no `site_url`), the line is hidden rather than a dead link. */
function syncLegal() {
  $("nav-academy")?.setAttribute("href", state.prefs.lang === "en" ? "/en/academy" : "/academie");
  // the line under the message box (a first visit only, C11) and the two links of the profile menu
  for (const line of document.querySelectorAll(".dock-legal, .side-menu-legal")) {
    if (!state.health) return; // before the health: the static French paths stay until it says
    const links = legalLinks(state.health.site_url, state.prefs.lang);
    line.hidden = !links;
    if (!links) continue;
    const [privacy, terms] = line.querySelectorAll("a");
    if (privacy) privacy.href = links.privacy;
    if (terms) terms.href = links.terms;
  }
}

let termsSaid = false;
/** Once per browser, a change of the terms of use announced before it applies (account-data.js termsNews,
 * site/conditions.html « Modifications »): a toast with « Lire » for a returning visitor; nothing for a first visit,
 * whose « Démarrer » accepts the terms as they are. */
function termsNotice() {
  if (termsSaid) return;
  termsSaid = true;
  const news = termsNews(store.get("bird.terms"), state.prefs.welcomed);
  if (!news) return;
  store.set("bird.terms", TERMS_AT);
  if (news !== "say") return;
  const terms = legalLinks(state.health?.site_url, state.prefs.lang)?.terms;
  const read = terms && { label: t("terms.news.read"), run: () => window.open(terms + usageHash(state.prefs.lang), "_blank", "noopener") };
  toast(t("terms.news"), "info", { ms: 12000, key: "terms", ...(read ? { action: read } : {}) });
}

function showBanner(text) {
  $("banner").textContent = text || "";
  $("banner").hidden = !text;
}

// — empty state and suggestions

/** An empty chat (C1): the title and the message box sit together in the middle of the page, the chips under the box;
 *  the first message brings the box down to its place. A first visit also shows legal links below the chips. */
function syncHome() {
  const home = state.view === "chat" && !(state.conv?.turns || []).length;
  document.querySelector(".main")?.classList.toggle("is-home", home);
  const first = !state.convs.length;
  $("home-below")?.toggleAttribute("data-first", first);
  $("dock").classList.toggle("is-first", first);
}

/** A document action that needs a word from the person (« Traduire »: the language): its request waits in the
 * message box, that word selected; Enter sends it as it is. */
function fillDocAction(key) {
  const el = input();
  const tpl = qa.template(key, t, { withDoc: true });
  el.value = tpl.text;
  autosize();
  updateComposer();
  el.focus();
  el.setSelectionRange(tpl.from, tpl.to);
}

function renderEmpty() {
  const empty = $("empty");
  const turns = state.conv?.turns || [];
  empty.hidden = turns.length > 0;
  $("home-below").hidden = turns.length > 0; // the chips under the message box: an empty chat only
  $("dock").classList.toggle("has-turns", turns.length > 0); // a phone drops the dock's note once a chat started
  syncHome();
  syncPlaceholder();
  if (turns.length) return;
  // Limit document actions to four relevant suggestions.
  const docActions = withFiles() ? qa.docActions(fileNames(), { runner: hasComputer() }) : [];
  $("examples-title").textContent = t(filesTitle());
  $("demo-note").hidden = !isDemo();
  $("examples").replaceChildren(
    ...docActions.map((a) =>
      h(
        "li",
        null,
        h(
          "button",
          {
            class: "chip",
            type: "button",
            "data-example": `doc.${a.key}`,
            title: t(`qa.${a.key}.doc`),
            "aria-label": `${t(`qa.${a.key}`)} — ${t(a.fill ? "qa.fills" : "qa.sends", { text: t(`qa.${a.key}.doc`) })}`,
            onclick: () => (a.fill ? fillDocAction(a.key) : send(t(`qa.${a.key}.doc`))),
          },
          h("span", { class: "chip-icon" }, icon(a.icon)),
          h(
            "span",
            { class: "chip-text" },
            h("span", { class: "chip-title", text: t(`qa.${a.key}`) }),
            h("span", { class: "chip-prompt", text: t(`qa.${a.key}.doc`) }),
          ),
        ),
      ),
    ),
  );
}

const canvasFollows = (m) => m.canvas.setConversation(state.conv);

/** The conversation shows cards, charts or a deliverable: the lazy modules draw them (lazy.js). */
const needsHeavy = (conv) =>
  (conv?.turns || []).some(
    (x) =>
      x.role === "assistant" &&
      (x.answer?.widgets?.length || x.widgets?.length || x.answer?.charts?.length || x.charts?.length || x.answer?.canvas || x.canvasLive),
  );

function renderChat() {
  saveNotice();
  // the canvas follows the conversation shown: loaded now when it has something for it, else whenever it comes
  if (needsHeavy(state.conv) || Object.keys(state.conv?.canvas?.list || {}).length) lazy.whenReady(canvasFollows);
  else lazy.whenLoaded(canvasFollows);
  renderEmpty();
  renderConversation();
  renderAttachments();
  renderQuotes();
  updateComposer();
  updateTop();
}

// — scrolling

let stick = true;
// Hold a long answer at its start until a jump, send or conversation switch.
let pinned = false;
let followTurn = null; // id of the answer being streamed: the only one we anchor to
let scrolledDuring = false; // the person scrolled while the answer was written: its end does not move the view
const scroller = () => $("scroll");
const nearBottom = () =>
  scroller().scrollHeight - scroller().scrollTop - scroller().clientHeight <
  120;
/** Top of the user turn that asked for `turnId`, in the scroller's content coordinates (null when not found). */
function anchorOf(turnId) {
  const el = turnId && document.querySelector(`[data-turn="${turnId}"]`);
  if (!el) return null;
  const prev = el.previousElementSibling;
  const target = prev?.classList.contains("turn-user") ? prev : el;
  const sc = scroller();
  return (
    target.getBoundingClientRect().top -
    sc.getBoundingClientRect().top +
    sc.scrollTop
  );
}
let anchorFor = { id: null, at: null };
function scrollToEnd(force) {
  const sc = scroller();
  if (state.view === "chat" && !(state.conv?.turns || []).length) {
    // an empty chat opens at its top (the welcome lines and the examples), never scrolled to its bottom
    stick = true;
    pinned = false;
    sc.scrollTop = 0;
    updateJump();
    return;
  }
  if (force) {
    stick = true;
    pinned = false;
    followTurn = null;
  }
  const bottom = sc.scrollHeight - sc.clientHeight;
  // once the stream is over, an answer that overflows by less than the "near bottom" margin just ends at the bottom
  const slack = state.busy ? 0 : 120;
  if (pinned && !state.busy && bottom - sc.scrollTop <= slack) pinned = false;
  if (stick && !pinned) {
    // the question's place does not move while its answer streams below it: measured once per answer
    if (anchorFor.id !== followTurn || anchorFor.at === null || force) anchorFor = { id: followTurn, at: anchorOf(followTurn) };
    const anchor = anchorFor.at;
    if (anchor !== null && anchor - 8 < bottom - slack) {
      sc.scrollTop = Math.max(0, anchor - 8); // the answer is taller than the view: stop at its question
      pinned = true;
    } else sc.scrollTop = sc.scrollHeight;
  }
  updateJump();
}
/** The end of the last turn (its actions, its next steps) is on screen, above the message box. */
function lastTurnInView() {
  const last = $("conversation")?.lastElementChild;
  if (!last) return true;
  return last.getBoundingClientRect().bottom <= scroller().getBoundingClientRect().bottom + 2;
}
/** The end of a turn (C6, K12): when the person did not scroll while it was written, the view follows to the real
 * end of the turn, its actions, receipt and next steps included, never past the start of the answer (a long one
 * is read from its top). Otherwise nothing moves: « Aller à la fin » is there. */
function followEnd(turnId) {
  const sc = scroller();
  const el = turnId && document.querySelector(`[data-turn="${CSS.escape(turnId)}"]`);
  if (!sc || !el || state.view !== "chat") return scrollToEnd(false);
  const start = el.getBoundingClientRect().top - sc.getBoundingClientRect().top + sc.scrollTop;
  const bottom = sc.scrollHeight - sc.clientHeight;
  pinned = false;
  followTurn = null; // a late receipt or next steps then keep the view at the bottom, never back at the question
  sc.scrollTop = Math.max(sc.scrollTop, Math.min(bottom, start - 8));
  stick = nearBottom();
  updateJump();
}
// Hit-test only the jump button centre and rim. Keep its box measurable.
let jumpFrame;
const jumpPoints = [[0,0],[0,1],[0,-1],[1,0],[-1,0],[.7,.7],[.7,-.7],[-.7,.7],[-.7,-.7]];
function clearJump() {
  jumpFrame = 0;
  const btn = $("btn-jump");
  if (btn.hidden) return;
  const r = btn.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2;
  const radius = r.width / 2 + 4; // includes the extended touch target
  const blocked = jumpPoints.some(([dx,dy]) =>
    document.elementsFromPoint(x + dx * radius, y + dy * radius).some(el =>
      el.matches("#conversation :is(button,a,summary,input,select,textarea,[role=button],[role=menuitem],[contenteditable])")));
  btn.style.visibility = blocked ? "hidden" : "";
}
function updateJump() {
  const btn = $("btn-jump");
  // hidden as soon as the end of the last turn is in view (K12): it covered the chips it pointed to
  const away = (pinned ? !nearBottom() : !stick) && !lastTurnInView();
  btn.hidden =
    state.view !== "chat" || !away || !(state.conv?.turns || []).length;
  if (!btn.hidden) jumpFrame ||= requestAnimationFrame(clearJump);
  // while an answer is still being written, the button says so (scrolled away from it, or held at its question)
  const key = state.busy ? (pinned ? "turn.jump.more" : "turn.jump.busy") : "turn.jump";
  const label = btn.querySelector("span");
  if (label && label.dataset.i18n !== key) {
    label.dataset.i18n = key;
    label.textContent = t(key);
  }
  if (btn.title !== t(key)) btn.title = t(key);
}

// — composer

const input = () => $("composer-input");

function autosize() {
  const el = input();
  el.style.height = "auto";
  // never more than 28% of what is visible (the keyboard takes the rest on phones), never more than 240px
  const visible = window.visualViewport?.height || window.innerHeight || 857;
  el.style.height = `${Math.min(el.scrollHeight, Math.round(visible * 0.28), 240)}px`;
}

// The app fills the visual viewport, so the dock stays above an on-screen keyboard.
function trackViewport() {
  const vv = window.visualViewport;
  if (!vv) return;
  let frame = 0;
  // Detect a soft keyboard by focus and a 30% height drop at the same width.
  let tallest = 0;
  let width = 0;
  const apply = () => {
    frame = 0;
    document.documentElement.style.setProperty(
      "--vvh",
      `${Math.round(vv.height)}px`,
    );
    if (Math.round(vv.width) !== width) {
      width = Math.round(vv.width);
      tallest = 0;
    }
    tallest = Math.max(tallest, vv.height, window.innerHeight || 0);
    const a = document.activeElement;
    const typing = !!a && (a.tagName === "TEXTAREA" || a.tagName === "INPUT" || a.isContentEditable);
    document.documentElement.classList.toggle("kb-open", typing && vv.height < tallest * 0.7);
    autosize();
  };
  const soon = () => frame || (frame = requestAnimationFrame(apply));
  vv.addEventListener("resize", soon);
  vv.addEventListener("scroll", soon);
  document.addEventListener("focusin", soon);
  document.addEventListener("focusout", soon);
  apply();
}

// Keep the dock stable until a tap outside has fired, especially on short screens. Show focus rings for keyboard navigation.
function trackKeyboardNav() {
  const root = document.documentElement;
  document.addEventListener(
    "keydown",
    (e) => {
      if (e.key === "Tab" || e.key === "Escape" || e.key === "F6") root.classList.add("kb-nav");
    },
    true,
  );
  document.addEventListener("pointerdown", () => root.classList.remove("kb-nav"), true);
}

// The note under the message box: one short line on a narrow phone (two lines took the conversation's room)
function trackNote() {
  const note = document.querySelector(".dock-note");
  const mq = window.matchMedia("(max-width: 520px)");
  if (!note || !mq) return;
  const apply = () => {
    note.dataset.i18n = mq.matches ? "composer.caution.short" : "composer.caution";
    if (!note.classList.contains("is-quota") && !note.children.length) note.textContent = t(note.dataset.i18n);
  };
  mq.addEventListener?.("change", apply);
  apply();
}

function trackTyping() {
  const dock = $("dock");
  let held = false;
  let timer = 0;
  // Only the input should move the dock.
  const sync = () => {
    // Keep the dock open until the photo menu returns focus.
    const at = document.activeElement;
    if (!held) dock.classList.toggle("is-typing", at === input() || !!at?.closest?.("#btn-photo, #photo-menu"));
  };
  dock.addEventListener("focusin", (e) => e.target === input() && dock.classList.add("is-typing"));
  dock.addEventListener("focusout", () => setTimeout(sync, 0));
  document.addEventListener(
    "pointerdown",
    (e) => {
      if (dock.classList.contains("is-typing") && !dock.contains(e.target)) {
        held = true;
        clearTimeout(timer);
      }
    },
    true,
  );
  const release = () => {
    if (!held) return;
    clearTimeout(timer);
    // the click of a touch comes after pointerup (up to ~300 ms on older WebKit): let it land first
    timer = setTimeout(() => {
      held = false;
      sync();
    }, 400);
  };
  document.addEventListener("pointerup", release, true);
  document.addEventListener("pointercancel", release, true);
}

function pendingConfirm() {
  const turns = state.conv?.turns || [];
  const last = turns[turns.length - 1];
  return last && last.role === "assistant" && last.status === "confirm"
    ? last
    : null;
}

// One failed request cannot certify an outage.
function hostedDown(health = state.health) {
  return activeMode() === "server" && !health?.bird_local && (health?.model_selection_pending ||
    (health?.model_state === "down" && Array.isArray(health.models) &&
      health.models.some(m => m?.reason === "down") && !health.models.some(m => m?.available)));
}

function serverDown(health = state.health) {
  return activeMode() === "server" && !health?.bird_local && !health?.cloud_usage?.unavailable &&
    (health?.models_off === true || health?.model_state === "off" || hostedDown(health));
}
let balance;
const monthlyLimit = () => monthlyBlocked(state.health, activeMode(), accountEmail(), balance);
function setBalance({owner, value}) {
  if (!owner || owner !== accountEmail()) return;
  const before = monthlyLimit();
  balance = {owner, value, base:state.health?.cloud_usage};
  if (before !== monthlyLimit()) {
    updateComposer();
    syncStatusLine();
  }
}
document.addEventListener("bird:balance", e => setBalance(e.detail));
const offerMissing = () => activeMode() === "server" && state.health?.cloud_usage?.unavailable === true;

function planHold(files) {
  const access = planAccess(activeMode(), state);
  if (access?.chat === false) return t("error.plan_restricted.chat");
  return files && access?.files === false ? t("error.plan_restricted.files") : "";
}

function updateComposer() {
  renderQuota(); // the day's quota: a line when close to the limit, a card at the limit (quota.js)
  const el = input();
  const text = el.value;
  const send = $("btn-send");
  const awaiting = pendingConfirm();
  const images = readyImages().length;
  // A lost attachment must be restored or removed before sending.
  const lostDoc = (state.conv?.attachments || []).find((a) => a.lost);
  const pendingDocs = (state.conv?.attachments || []).filter((a) => !a.sent && !a.lost).length;
  // while Bird answers, a typed message goes to the queue (chatux.js): Send says « Ajouter à la file d'attente »
  const queues = state.busy && !!CU && !!text.trim();
  const reason = switchingChat
    ? "ws.loading"
    : !state.online
    ? "composer.send.offline"
    : modelState() === "off"
      ? "composer.send.off"
      : !queues && hostedDown()
      ? "status.draft"
      : state.busy && !queues
      ? "composer.send.busy"
      : queues
        ? ""
        : awaiting
        ? "composer.send.pending"
        : readingFiles()
          ? "att.reading"
          : lostDoc
            ? "cx.ctx.lost.block"
            : !text.trim() && !images && !pendingDocs
              ? "composer.send.empty"
              : "";
  const nAtt = images + pendingDocs;
  send.disabled = !!reason;
  send.hidden = state.busy && !queues;
  send.classList.toggle("is-queue", queues);
  const label = queues
    ? t("qu.add")
    : nAtt
      ? t(nAtt === 1 ? "att.send.one" : "att.send.many", { n: nAtt })
      : t("composer.send");
  send.title = reason ? t(reason, { name: lostDoc?.name || "" }) : label;
  send.setAttribute("aria-label", label);
  // the day's quota used up: Send is held (it still answers a press: the card in the conversation is shown again)
  const blocked = !switchingChat && !state.busy && planHold(nAtt);
  const held = activeMode() === "server" && state.online && !state.busy ?
    (offerMissing() ? t("md.unavailable") : monthlyLimit() ? t("md.limit") : blocked || quotaHold()) : "";
  if (held && !switchingChat) {
    send.title = held;
    send.setAttribute("aria-label", `${label} · ${held}`);
  }
  if (held && !send.disabled) send.setAttribute("aria-disabled", "true");
  else send.removeAttribute("aria-disabled");
  const photo = $("btn-photo");
  const canImages = imagesAvailable();
  // The phone’s single + opens photos, files and tools.
  const plus = window.matchMedia("(max-width: 640px)").matches;
  photo.setAttribute("aria-disabled", String(!canImages && !plus));
  photo.title = plus ? t("composer.plus") : canImages ? t("att.photo") : t("att.img.unsupported");
  photo.setAttribute("aria-label", plus ? t("composer.plus") : t("att.photo"));
  $("photo-take").hidden = $("photo-pick").hidden = !canImages;
  $("photo-note").textContent = canImages
    ? t("att.photo.note")
    : t("att.img.unsupported");
  // the paperclip counts the images too where it is the only button (no photo button on a large screen)
  const photoShown =
    photo.offsetParent !== null && getComputedStyle(photo).display !== "none";
  // a phone's « + » stands alone (the paperclip is hidden): it counts every attachment
  const attachShown = $("btn-attach").offsetParent !== null;
  const nDocs = !attachShown ? 0 : photoShown ? nAtt - images : nAtt;
  const nPlus = !photoShown ? 0 : attachShown ? images : nAtt;
  $("btn-attach").dataset.count = nDocs ? String(nDocs) : "";
  $("btn-photo").dataset.count = nPlus ? String(nPlus) : "";
  // most reasons stay for screen readers only; a pending approval is shown, with a way to reach the request
  const why = $("send-why");
  const fileNote = $("attachments").querySelector(".att-note");
  if (fileNote) fileNote.hidden = !!blocked;
  const shown = switchingChat || blocked ||
    reason === "composer.send.pending" ||
    reason === "composer.send.offline" ||
    reason === "cx.ctx.lost.block";
  why.className = shown ? "send-why" : "sr-only";
  why.replaceChildren(
    reason || blocked ? h("span", { text: blocked || t(reason, { name: lostDoc?.name || "" }) }) : "",
    blocked && !monthlyLimit() ? upgradeButton() : "",
    // One tap from the sentence that holds Send: the file picker, then the same name takes its place back.
    reason === "cx.ctx.lost.block" && !blocked
      ? h("button", { class: "link", type: "button", "data-act": "lost-reattach", text: t("cx.ctx.reattach"),
          onclick: () => $("file-input").click() })
      : "",
    reason === "composer.send.pending"
      ? h("button", {
          class: "link",
          type: "button",
          text: t("composer.send.pending.see"),
          onclick: () => {
            const deny = document.querySelector("[data-confirm-deny]");
            deny?.scrollIntoView({ block: "center" });
            deny?.focus();
          },
        })
      : "",
  );
  $("btn-stop").hidden = !state.busy;
  $("btn-stop").title = t("composer.stop");
  const count = $("composer-count");
  if (text.length > 1200) {
    count.hidden = false;
    count.textContent = `${t("composer.count", { chars: fmtInt(text.length), tokens: fmtInt(Math.ceil(text.length / 4)) })}${text.length > 6000 ? ` — ${t("composer.count.long")}` : ""}`;
    count.classList.toggle("is-long", text.length > 6000);
  } else count.hidden = true;
  $("editing").hidden = !state.editing;
  syncContextMeter();
  syncReflexionLimits();
  updatePicker();
  updateSlash();
}

// The context meter beside Send loads on demand.
let cmKey = "";
function syncContextMeter() {
  const slot = $("cm-slot");
  if (!slot) return;
  const turns = state.conv?.turns || [];
  const usage = [...turns].reverse().find((tn) => tn.usage?.history)?.usage || null;
  const hist = usage?.history;
  const key = hist ? `${state.conv?.id}|${hist.history_tokens_est}|${hist.budget}|${hist.dropped_turns}|${state.prefs.lang}` : "";
  if (key === cmKey) return;
  const sameConv = cmKey.split("|")[0] === String(state.conv?.id);
  cmKey = key;
  if (!usage) return slot.replaceChildren();
  // Keep the same meter on subsequent renders.
  import("./context-note.js")
    .then(({ contextMeterEl }) => {
      if (cmKey !== key) return; // the conversation moved on while the module came
      const el = contextMeterEl(usage, sameConv);
      slot.replaceChildren(...(el ? [el] : []));
    })
    .catch(() => {});
}

// Keep the preference when the current local model or hosted plan restricts reasoning.
let rfAdaptedSaid = false;
let rfPref = null; // the person's own choice in memory too: storage may be off (private window, blocked site data)
function syncReflexionLimits() {
  const lm = activeMode() === "local" ? state.localHealth?.local_model : state.health?.local_model;
  const limits = localLimits(lm) || planLimits(planAccess(activeMode(), state));
  state.reflexionLimits = limits;
  const pref = normalizeChoice(store.get("bird.reflexion") || rfPref || state.reflexion);
  rfPref = pref;
  const next = effectiveChoice(pref, limits);
  const changed = next !== state.reflexion;
  state.reflexion = next;
  if (state.view === "settings") V?.syncPlanSettings();
  if (!changed) return;
  state.thinking = thinks(next);
  if (next !== pref && isLimited(limits) && !rfAdaptedSaid) {
    rfAdaptedSaid = true;
    toast(t(limits.plan ? "rf.plan.adapted" : "rf.local.adapted"), "info");
  }
}

const shownAttachments = new Set(); // the entrance animation plays once per attachment, not at every redraw
const isNew = (key) => !shownAttachments.has(key) && shownAttachments.add(key);
/** Where focus goes after the tray is redrawn: the same card, else the one now at that place, else the input. */
function keepTrayFocus(box, draw) {
  const removes = () => [...box.querySelectorAll(".att-x")];
  const was = document.activeElement;
  const index = removes().indexOf(was);
  const key = index >= 0 ? was.closest("[data-att]")?.dataset.att : null;
  draw();
  if (index < 0 || box.contains(document.activeElement)) return;
  const now = removes();
  const same =
    key && now.find((b) => b.closest("[data-att]")?.dataset.att === key);
  (same || now[index] || now[index - 1] || input()).focus();
}

function renderAttachments() {
  const box = $("attachments");
  keepTrayFocus(box, () => drawAttachments(box));
}
function drawAttachments(box) {
  const all = state.conv?.attachments || [];
  // Only pending files belong in the tray. Earlier ones appear under context.
  const { pending: docs, context, lost } = contextDocs(all);
  const imgs = pending.images;
  const reading = readingDocs.get(state.conv) || [];
  box.hidden = !docs.length && !imgs.length && !context.length && !lost.length && !reading.length;
  if (box.hidden) return box.replaceChildren();
  const rerender = () => (renderAttachments(), updateComposer());
  const dropDoc = (doc, said) => {
    const i = all.indexOf(doc);
    if (i < 0) return;
    announce(t(said, { name: doc.name }));
    all.splice(i, 1);
    syncKpiSuggestion(contextDocs(all).pending);
    rerender();
    renderEmpty();
    saveIfStarted();
  };
  const compare = canCompareKpi(docs, imgs);
  const swapPeriods = () => {
    const [first, second] = docs.map(doc => all.indexOf(doc));
    if (first < 0 || second < 0 || !canCompareKpi(contextDocs(all).pending, pending.images)) return;
    [all[first], all[second]] = [all[second], all[first]];
    rerender();
    saveIfStarted();
    box.querySelector(".att-swap")?.focus({preventScroll:true});
    announce(t("qa.kpi.order", {first:all[first].name, second:all[second].name}));
  };
  const tray = (docs.length || imgs.length || reading.length) && [
    h(
      "ul",
      { class: "att-tray cx-tray", "aria-label": t("att.tray") },
      imgs.map((img) =>
        h(
          "li",
          { class: `att-in${isNew(img.id) ? " att-new" : ""}` },
          imageCard(img, {
            onRemove: () => removeImage(img.id, () => (rerender(), renderEmpty())),
            onOpen: () =>
              openLightbox(readyImages(), readyImages().indexOf(img)),
          }),
        ),
      ),
      docs.map((doc, i) =>
        h(
          "li",
          { class: `att-in${isNew(doc.name) ? " att-new" : ""}` },
          compare && h("span", {class:"att-period"}, t(i ? "qa.kpi.current" : "qa.kpi.base")),
          docCard(
            {
              ...doc,
              size: doc.size || (doc.content ? doc.content.length : 0),
            },
            {
              paired: compare,
              onRemove: () => dropDoc(doc, "att.removed"),
              onOpen: () => cx.previewDialog(doc),
              status: { kind: "ok", text: t("att.ready") },
            },
          ),
          !compare && doc.content && /\.(csv|tsv|xlsx|zip)$/i.test(doc.name) && h("button", {
            type: "button", class: "btn btn-quiet att-kpi",
            "aria-label": t("qa.kpi") + " · " + doc.name, onclick: kpiPrompt,
          }, icon("dashboard"), t("qa.kpi")),
        ),
      ),
      reading.map((doc) =>
        h("li", { class: "att-in att-new" }, docCard(doc, { status: { kind: "busy", text: t("att.reading") } })),
      ),
    ),
    compare ? h("div", {class:"att-compare"},
      h("button", {type:"button", class:"btn btn-quiet att-kpi", onclick:kpiPrompt},
        icon("dashboard"), t("qa.kpi.compare")),
      h("button", {type:"button", class:"btn btn-quiet att-swap", onclick:swapPeriods,
        "aria-label":t("qa.kpi.reverse"), title:t("qa.kpi.reverse")}, icon("swap"), t("qa.kpi.swap")),
    ) : h(
      "p",
      { class: "att-note" },
      icon("info"),
      t(imgs.length ? "att.note.images" : "composer.attach.note"),
    ),
  ];
  box.replaceChildren(
    ...(tray || []),
    cx.contextPill(context, lost, {
      onRemove: (doc) => dropDoc(doc, "cx.ctx.removed"),
      onPreview: (doc) => cx.previewDialog(doc),
      onReattach: () => $("file-input").click(),
    }) || [],
  );
}
const saveIfStarted = () => state.conv.turns.length && saveConv();

// Earlier documents sit behind the context pill: a refusal that depends on them opens it.
function showContextDocs() {
  const pill = document.querySelector('#attachments [data-act="ctx-pill"]');
  if (!pill) return;
  if (pill.getAttribute("aria-expanded") !== "true") pill.click();
  pill.focus({ preventScroll: true });
}
const contextAction = (list) => list.some((a) => a.sent && !a.lost)
  ? { action: { label: t("att.context.show"), run: showContextDocs }, ms: 12000 } : { ms: 9000 };

/** Why a file was not added: one toast, or one line of a batch's summary (attachBatch). */
function refuse(report, name, key, vars = {}, short = "", opts = {}) {
  const item = { name, text: t(key, { name, ...vars }), short: short ? t(short, vars) : "", opts };
  if (report) return void report.push(item);
  toast(item.text, "error", opts);
}

function addAttachment(name, content, encoding = "text", size = 0, report = null) {
  const limits = state.health?.limits || {};
  const maxBytes = uploadLimit(limits);
  const maxChars = limits.max_attachment_chars || 60_000;
  const maxCount = limits.max_attachments || 4;
  const list = state.conv.attachments;
  if (maxBytes && encoding === "base64") {
    // The same rule as at Send (chat-upload.js): every document of the conversation travels with the message.
    const held = list.filter((a) => !a.lost && a.encoding === "base64" && a.content);
    if (held.reduce((n, a) => n + binaryBytes(a.content), 0) + binaryBytes(content) > maxBytes) {
      const earlier = held.filter((a) => a.sent).sort((a, b) => b.content.length - a.content.length)[0];
      return refuse(report, name, earlier ? "att.total.context" : "att.total.pending",
        { limit: maxBytes / 1_000_000, other: earlier?.name }, "att.refused.total", contextAction(list));
    }
  }
  if (
    list.filter((a) => !a.lost).length >= maxCount &&
    !list.some((a) => a.lost)
  )
    return refuse(report, name, "composer.attach.toomany", { max: maxCount }, "att.refused.count", contextAction(list));
  if (encoding === "text" && content.length > maxChars)
    return refuse(report, name, "composer.attach.toolarge", { n: fmtInt(content.length), max: fmtInt(maxChars) },
      "att.refused.long");
  if (!content)
    return refuse(report, name, "att.doc.empty", {}, "att.refused.empty");
  let safe = safeName(name, "document.txt");
  if (!/\.[A-Za-z0-9]{1,8}$/.test(safe)) safe += ".txt";
  const stem = safe.replace(/(\.[^.]+)$/, "");
  const ext = safe.slice(stem.length);
  // the same file attached again after a reload took its content away: it takes its place back (same name)
  const lost = list.find((a) => a.lost && a.name === safe);
  if (lost)
    Object.assign(lost, {
      content,
      encoding,
      size: size || content.length,
      lost: false,
    });
  else {
    for (let n = 2; list.some((a) => a.name === safe); n++)
      safe = `${stem}-${n}${ext}`;
    list.push({ name: safe, content, encoding, size: size || content.length });
  }
  if (encoding === "base64" && !pz.isTemp(state.conv))
    kept.keep(state.conv.id, "doc", safe, {
      content,
      encoding,
      size: size || content.length,
    });
  announce(t("att.added", { name: safe }));
  syncKpiSuggestion(contextDocs(list).pending);
  renderAttachments();
  updateComposer();
  renderEmpty();
  saveIfStarted();
  // the composer grew with the file's card: the « Avec votre document » grid scrolls into view above it
  if (!state.conv.turns.length)
    requestAnimationFrame(() => $("examples")?.lastElementChild?.scrollIntoView({ block: "nearest", behavior: smooth() }));
  return true;
}

// Respect the image support of the current mode.
function imagesAvailable() {
  const modes = state.health?.images_modes || {};
  const mode = activeMode();
  if (mode === "user")
    return modes.user !== false && state.prefs.userImages !== false;
  return !!modes[mode];
}

// Prevent browser navigation on drop. Dialogs and the composer handle their own files.
function bindPageDrop() {
  const hasFiles = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
  const own = (e) => !!e.target?.closest?.("dialog, #composer");
  let layer = null;
  let depth = 0;
  const show = (on) => {
    if (on && !layer) {
      layer = document.createElement("div");
      layer.className = "page-drop";
      layer.setAttribute("aria-hidden", "true");
      const box = document.createElement("div");
      box.className = "page-drop-box";
      box.innerHTML = '<svg class="icon" viewBox="0 0 20 20" focusable="false"><path d="M10 3.500v9M6 9l4 4 4-4M4 16.500h12" /></svg>';
      const label = document.createElement("span");
      box.append(label, document.createElement("small"));
      layer.append(box);
      document.body.append(layer);
    }
    if (on) {
      const limits = state.health?.limits || {};
      layer.querySelector("span").textContent = t("att.drop.page");
      layer.querySelector("small").textContent = t("att.drop.limits", {
        max: limits.max_attachments || 4, limit: (uploadLimit(limits) || INLINE_BYTES) / 1_000_000 });
    }
    document.body.classList.toggle("is-page-drop", on);
  };
  document.addEventListener("dragenter", (e) => {
    if (!hasFiles(e)) return;
    depth += 1;
    if (state.view === "chat" && !document.querySelector("dialog[open]")) show(true);
  });
  document.addEventListener("dragleave", (e) => {
    if (!hasFiles(e)) return;
    depth = Math.max(0, depth - 1);
    if (!depth) show(false);
  });
  document.addEventListener("dragover", (e) => {
    if (!hasFiles(e) || e.defaultPrevented) return;
    e.preventDefault(); // without it the drop below never fires and the browser opens the file
    if (e.dataTransfer) e.dataTransfer.dropEffect = own(e) || state.view !== "chat" ? "none" : "copy";
  });
  document.addEventListener("drop", (e) => {
    depth = 0;
    show(false);
    if (!hasFiles(e)) return;
    const handled = e.defaultPrevented; // the composer (or a dialog) took it already
    e.preventDefault();
    if (handled || own(e) || state.view !== "chat" || document.querySelector("dialog[open]")) return;
    onFiles([...(e.dataTransfer?.files || [])]);
    $("composer-input").focus({ preventScroll: true });
  });
}

const reads = new WeakMap();
const readingFiles = () => busyImages() || reads.has(state.conv);

async function onFiles(files) {
  if (switchingChat) return announce(t("ws.loading"));
  const conv = state.conv, owner = accountEmail();
  const here = () => state.conv === conv && owner === accountEmail();
  reads.set(conv, (reads.get(conv) || 0) + 1);
  updateComposer();
  try {
    await loadAllCss();
    if (here()) await attachBatch(files, here);
  } catch {
    if (here()) toast(t("error.attachment_invalid"), "error");
  } finally {
    const n = reads.get(conv) - 1;
    if (n) reads.set(conv, n);
    else reads.delete(conv);
    if (here()) updateComposer();
  }
}

// Files being read: shown at once in the tray, so a large one never looks ignored.
const readingDocs = new WeakMap();

async function attachBatch(files, here) {
  const conv = state.conv;
  const imageMode = imagesAvailable();
  const images = [];
  const refused = [];
  const maxImages = state.health?.image_limits?.max || 3;
  let room = Math.max(0, maxImages - pending.images.length); // computed once: one message for the whole drop
  let skipped = 0;
  for (const file of files) {
    if (isImageFile(file)) {
      if (!imageMode) {
        refuse(refused, file.name, "att.img.unsupported", {}, "att.refused.image");
        continue;
      }
      if (room <= 0) {
        skipped++;
        continue;
      }
      room--;
      images.push(addImage(file, () => (renderAttachments(), updateComposer(), renderEmpty())));
      continue;
    }
    if (file.size > INLINE_BYTES && !BINARY_EXT.test(file.name) && !computerFile(file.name)) {
      const text = TEXT_EXT.test(file.name) || /^text\//.test(file.type);
      refuse(refused, file.name, text ? "att.text.toolarge" : "att.doc.type",
        { size: fmtBytes(file.size), max: fmtInt(state.health?.limits?.max_attachment_chars || 60_000) },
        text ? "att.refused.long" : "att.refused.type");
      continue;
    }
    const shown = file.size > 400_000 && { name: safeName(file.name, "document.txt"), size: file.size };
    if (shown) {
      readingDocs.set(conv, [...(readingDocs.get(conv) || []), shown]);
      renderAttachments();
      await new Promise((done) => window.setTimeout(done, 30)); // let the card paint before the read starts
    }
    let doc;
    try {
      doc = await readDocument(file, uploadLimit(state.health?.limits) || INLINE_BYTES);
    } finally {
      if (shown) {
        readingDocs.set(conv, readingDocs.get(conv).filter((x) => x !== shown));
        if (here()) renderAttachments();
      }
    }
    if (!here()) return;
    if (doc.error) {
      refuse(refused, doc.name, doc.error, { limit: doc.limit },
        doc.error === "att.doc.type" ? "att.refused.type" : doc.error === "att.doc.empty" ? "att.refused.empty" : "att.refused.large");
      continue;
    }
    addAttachment(doc.name, doc.content, doc.encoding, doc.size, refused);
  }
  await Promise.all(images);
  if (!here()) return;
  if (refused.length === 1) toast(refused[0].text, "error", refused[0].opts);
  else if (refused.length) {
    // One toast for the batch (a phone shows a single one): the files by reason.
    const groups = new Map();
    for (const r of refused) groups.set(r.short, [...(groups.get(r.short) || []), r.name]);
    const detail = [...groups].map(([why, names]) => `${names.join(", ")} (${why})`).join(" ; ");
    const opts = refused.find((r) => r.opts.action)?.opts || {};
    toast(t("att.refused.many", { n: refused.length, detail }), "error", { ...opts, ms: 12000 });
  }
  if (skipped)
    toast(
      t(skipped > 1 ? "att.img.skipped" : "att.img.skipped1", {
        n: skipped,
        max: maxImages,
      }),
      "error",
    );
  input().focus();
}

// quick actions: the one catalogue (quick-actions.js) behind « / », « + Outils » and the starter cards
let slashIndex = 0;
let slashBrowse = false; // « + Outils » (or « Plus d'outils »): the whole list, whatever is typed
const kpiFiles = () => (state.conv?.attachments || []).filter(doc =>
  !doc.lost && doc.content && /\.(csv|tsv|xlsx|zip)$/i.test(doc.name));
const withDoc = () => (state.conv?.attachments || []).length > 0;
const docNames = () => (state.conv?.attachments || []).map((a) => a.name);
// Quick actions follow the pending files.
const fileNames = () => [...docNames(), ...readyImages().map((x) => x.name || "image.jpg")];
const withFiles = () => fileNames().length > 0;
// Bird's remote computer is there (/api/health lists the files only it opens): its jobs are offered
const hasComputer = () => Array.isArray(state.health?.computer_files) && state.health.computer_files.length > 0;
const filesTitle = () => ({ doc: "qa.withdoc" })[qa.filesWord(fileNames())] || `qa.with.${qa.filesWord(fileNames())}`;
const docOpts = () => ({ withDoc: withDoc(), sheet: docNames().some((n) => qa.SHEET_FILE.test(n)) });
/** The rows of « / » and « + Outils »: the person's kept requests first (« Mes demandes »), then Bird's actions. */
function slashMatches() {
  let q = "";
  if (!slashBrowse) {
    const value = input().value;
    if (!/^\/[^\s]*$/.test(value)) return null;
    q = value.slice(1);
  }
  const fq = q.toLowerCase();
  const exact = !!fq && actionWords().some((w) => String(w).toLowerCase() === fq);
  const { top, after } = slashRequests(am.loadRequests(), q, exact);
  const row = (r) => ({ key: `req-${r.id}`, req: r });
  // with no word typed (« + Outils », « / » alone) the list opens on five kept requests, « Tout voir » for the rest
  const shown = !q && !slashAllMine && top.length > SLASH_MINE ? [...top.slice(0, SLASH_MINE).map(row), { key: "req-all", more: top.length - SLASH_MINE }] : top.map(row);
  const actions = qa.slashList(q, t, docOpts());
  if (withDoc() && qa.slashList(q, t).some(a => a.key === "kpi") && kpiFiles().length)
    actions.push(qa.byKey("kpi"));
  return [...shown, ...(slashBrowse && CU && !withDoc() ? CU.browseTools(actions) : actions), ...after.map(row)];
}
const SLASH_MINE = 5;
let slashAllMine = false;
/** Every « / » word Bird's own actions answer to (a kept request never takes one). */
const actionWords = () =>
  qa.ACTIONS.flatMap((a) => [a.cmd, a.cmdFr, a.cmdEn, ...(a.aliases || [])]).filter(Boolean);
function updateSlash() {
  const menu = $("slash-menu");
  const matches = slashMatches();
  const open = !!matches && matches.length > 0 && !state.busy && !switchingChat;
  menu.hidden = !open;
  input().setAttribute("aria-expanded", String(open));
  $("btn-tools")?.setAttribute("aria-expanded", String(open));
  // aria-controls names the listbox only while it exists (#slash-list is drawn on opening): never a missing id
  for (const el of [input(), $("btn-tools"), $("starters-more")])
    if (open) el?.setAttribute("aria-controls", "slash-list");
    else el?.removeAttribute("aria-controls");
  if (!open) {
    slashBrowse = false;
    slashAllMine = false;
    return input().removeAttribute("aria-activedescendant");
  }
  slashIndex = Math.min(slashIndex, matches.length - 1);
  const row = (a, i) =>
    a.more
      ? h(
          "li",
          {
            role: "option",
            id: `slash-${a.key}`,
            class: `slash-more${i === slashIndex ? " is-active" : ""}`,
            "aria-selected": String(i === slashIndex),
            onmousedown: (e) => (e.preventDefault(), pickSlash(a.key)),
          },
          h("span", { class: "chip-icon" }, icon("chevron")),
          h("span", { class: "slash-title", text: t("am.slash.all", { n: a.more }) }),
        )
      : h(
      "li",
      {
        role: "option",
        id: `slash-${a.key}`,
        class: `${i === slashIndex ? "is-active" : ""}${a.featured ? " is-featured" : ""}${a.req ? " is-mine" : ""}`,
        "aria-selected": String(i === slashIndex),
        onmousedown: (e) => (e.preventDefault(), pickSlash(a.key)),
      },
      h("span", { class: "chip-icon" }, icon(a.req ? "star" : a.icon)),
      h("span", { class: "slash-name", text: `/${a.req ? a.req.cmd : qa.cmdOf(a, state.prefs.lang)}` }),
      h("span", { class: "slash-title", text: a.req ? a.req.name : t(`qa.${a.key}`) }),
      h("span", { class: "slash-hint", text: a.req ? a.req.text.replace(/\s+/g, " ") : t(`qa.${a.key}.p`) }),
    );
  const isMine = (a) => !!(a.req || a.more);
  const mine = matches.filter(isMine).length;
  // Group saved requests and built-in actions in a single list.
  const runs = [];
  matches.forEach((a, i) => {
    const last = runs[runs.length - 1];
    if (last && last.mine === isMine(a) && last.section === a.section) last.list.push(a);
    else runs.push({ mine: isMine(a), section: a.section, from: i, list: [a] });
  });
  const group = (id, label, list, from) =>
    h(
      "li",
      { role: "group", class: "slash-group", "aria-labelledby": id },
      h("p", { class: "eyebrow", id, role: "presentation", text: label }),
      h("ul", { role: "none" }, list.map((a, k) => row(a, from + k))),
    );
  const title = t(withDoc() ? "qa.withdoc" : "qa.title");
  const grouped = mine || runs.some(r => r.section);
  const header = slashBrowse && CU ? CU.toolsHeader(grouped ? "" : title, () => openChatConnectors(input()), closeTools)
    : mine ? null : h("p", { class: "eyebrow", text: title });
  menu.replaceChildren(
    ...(header ? [header] : []),
    h(
      "ul",
      // Arrow navigation stays on the combobox. A scrollable list must not introduce a dead Tab stop.
      { role: "listbox", id: "slash-list", tabindex: "-1", "aria-label": t("qa.title") },
      grouped
        ? runs.map((r, k) => {
            const label = r.mine ? "am.slash.mine" : r.section || (withDoc() ? "qa.withdoc" : "am.slash.bird");
            const id = r.mine ? (k ? "mine-more" : "mine") : r.section ? `tools-${k}` : "bird";
            return group(`slash-g-${id}`, t(label), r.list, r.from);
          })
        : matches.map(row),
    ),
  );
  if (slashBrowse && CU) {
    const runner = (state.health?.tools || []).some((x) => ["run_python", "run_command", "file_job"].includes(x)) || !!state.health?.runner || !!state.conv?.repo;
    menu.append(CU.scopeFooter({ onChange: markScope, onLeave: closeTools, runner, notes: NT?.menuRow(closeTools) }));
  }
  input().setAttribute(
    "aria-activedescendant",
    `slash-${matches[slashIndex].key}`,
  );
  menu.querySelector(".is-active")?.scrollIntoView({ block: "nearest" });
}
async function openChatConnectors(trigger) {
  const view = state.view;
  if (slashBrowse) closeTools();
  try {
    const [, connectors] = await Promise.all([loadConnectorsData(), import("./connectors.js")]);
    if (state.view === view) await connectors.openConnectorCatalog(trigger);
  } catch {
    toast(t("lazy.failed"), "error", { action: { label: t("lazy.reload"), run: () => location.reload() } });
  }
}
/** « + Outils » closed, the message box focused again (Escape from the search choice). */
function closeTools() {
  slashBrowse = false;
  updateSlash();
  input().focus();
}
/** The « + Outils » button says when the searches are narrowed (a dot, and its description). */
function markScope() {
  const btn = $("btn-tools");
  const mark = CU?.scopeMark() || "";
  btn?.classList.toggle("has-scope", !!mark);
  if (mark) btn?.setAttribute("aria-description", mark);
  else btn?.removeAttribute("aria-description");
  if (btn) btn.title = mark;
  // a phone's « + » holds « Outils » (UI/UX batch B): it carries the same dot and description
  const plus = $("btn-photo");
  plus?.classList.toggle("has-scope", !!mark);
  if (mark) plus?.setAttribute("aria-description", mark);
  else plus?.removeAttribute("aria-description");
}
/** « + Outils »: the whole catalogue above the message box, keyboard ready (arrows, Enter, Escape). */
function openTools() {
  if (state.busy) return;
  slashBrowse = !$("slash-menu").hidden && slashBrowse ? false : true;
  slashIndex = 0;
  updateSlash();
  $("slash-menu").scrollTop = 0;
  input().focus();
}
/** An action fills the message box with its request and selects the part to make one's own (never sent as is,
 * with a document attached too: « 5 diapositives » selected, Enter sends; UX audit 03/12/2026). */
function pickSlash(key) {
  if (switchingChat) return announce(t("ws.loading"));
  if (key === "req-all") {
    // « Tout voir »: every kept request, the same row stays active
    slashAllMine = true;
    updateSlash();
    return input().focus();
  }
  slashBrowse = false;
  if (key === "kpi") return kpiPrompt();
  if (String(key).startsWith("req-")) return useRequest(am.loadRequests().find((r) => `req-${r.id}` === key));
  const el = input();
  const tpl = qa.template(key, t, {
    withDoc: withDoc() && !!qa.byKey(key)?.doc,
    demo: isDemo(),
  });
  if (tpl.send) {
    el.value = "";
    updateSlash();
    send(tpl.text);
    return;
  }
  el.value = tpl.text;
  autosize();
  updateComposer();
  updateSlash();
  el.focus();
  el.setSelectionRange(tpl.from, tpl.to);
  // With no attached file, pick a workbook before sending.
  if (qa.byKey(key)?.pick && !withDoc()) $("file-input")?.click();
}

/** « Mes demandes »: a kept request fills the message box (its zones asked first in a small form); never sent. */
function useRequest(req) {
  if (!req) return;
  const el = input();
  el.value = "";
  updateSlash();
  if (state.view !== "chat") showView("chat");
  am.saveRequests(touchedRequest(am.loadRequests(), req.id));
  am.fillDialog(req, (text) => {
    el.value = text;
    autosize();
    updateComposer();
    draftSoon();
    el.focus();
    const zone = firstZone(text); // a zone left empty stays selected, to type over
    if (zone) el.setSelectionRange(zone.from, zone.to);
    else el.setSelectionRange(text.length, text.length);
    announce(t("am.fill.done"));
  });
}

/** « Citer un passage »: the quotes waiting above the message box, sent with the next message. */
function renderQuotes() {
  const box = $("quotes");
  if (!box) return;
  const list = state.conv?.quotes || [];
  box.hidden = !list.length;
  box.replaceChildren(
    ...(list.length
      ? [am.quoteChips(list, (i) => {
          state.conv.quotes.splice(i, 1);
          saveConv(); // a quote waiting is kept with its conversation: removed, it stays removed after a reload
          announce(t("am.quote.removed"));
          renderQuotes();
          // the focus never falls to the page: the next chip's « Retirer », else the message box
          (box.querySelectorAll('[data-act="quote-remove"]')[Math.min(i, state.conv.quotes.length - 1)] || input()).focus();
        })]
      : []),
  );
}
function addQuote(text, prompt = "") {
  if (!state.conv) return;
  if (state.busy) return toast(t("am.quote.busy"), "info"); // Alt+Maj+C while an answer is written: said, not silent
  state.conv.quotes = am.pushQuote(state.conv.quotes || [], text);
  saveConv();
  renderQuotes();
  const el = input();
  if (prompt && !el.value.trim()) {
    el.value = prompt;
    autosize();
    el.setSelectionRange(0, prompt.length);
  }
  updateComposer();
  el.focus();
  announce(t("am.quote.added"));
}

/** « Ramifier ici »: a new conversation holding the history up to this answer; the original stays as it was. No
 * model call (0 Wh): the turns, their documents and the canvas as this branch left it are copied in this browser. */
function branchAt(turn) {
  const from = state.conv;
  if (!from) return;
  if (pz.isTemp(from)) return toast(t("am.branch.temp"), "info");
  if (state.busy) return toast(t("am.branch.busy"), "info");
  const i = from.turns.indexOf(turn);
  const turns = branchTurns(from.turns, i);
  if (!turns.length || !leaveOffice()) return;
  flushBodies();
  const conv = newConv();
  conv.title = branchTitle(from.title || autoTitle(from.turns[0]?.content || ""), state.prefs.lang);
  conv.titled = true;
  conv.turns = turns;
  conv.attachments = branchAttachments(from.attachments, turns);
  if (from.lang) (conv.lang = from.lang), (conv.langFrom = from.langFrom);
  if (from.canvas) conv.canvas = JSON.parse(JSON.stringify(from.canvas));
  // the same Bird AI Studio agent and memory snapshot: the branch goes on as the original would have
  if (from.studio) conv.studio = from.studio;
  if (from.mem_rev !== undefined) conv.mem_rev = from.mem_rev;
  // a conversation kept on this device (Bird local, too large, « non » to sending it) has a branch kept here too
  if (from.device || wsp.keptHere(from.id)) conv.device = true;
  conv.branchFrom = { id: from.id, title: from.title || "", turn: turn.id };
  turn.branches = [...(turn.branches || []), { id: conv.id, title: conv.title }].slice(-6);
  saveConv(from);
  if (state.conv && !state.editing) setDraft(state.conv, input().value);
  state.conv = conv;
  lazy.mods.canvas?.followBranch(conv); // the deliverable shows the version this branch ended on
  saveConv(conv);
  input().value = "";
  autosize();
  syncBusy();
  forgetRendered();
  showView("chat");
  renderChat();
  renderSidebar();
  scrollToEnd(true);
  closeDrawer();
  const msg = `${t("am.branch.done")} ${t("am.branch.zero")}`;
  toast(msg, "ok");
  announce(msg);
  input().focus();
}

// Disable rotating examples for reduced motion.
let phTimer = 0;
let phI = 0;
let phCtx = null;
function placeholderFits(el, text) {
  const room = el.clientWidth;
  if (!room) return true; // not laid out yet: the next turn of the examples measures again
  try {
    const cs = getComputedStyle(el);
    phCtx ||= document.createElement("canvas").getContext("2d");
    phCtx.font = `${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
    return phCtx.measureText(text).width <= room - parseFloat(cs.paddingInlineStart) - parseFloat(cs.paddingInlineEnd);
  } catch {
    return true;
  }
}
function syncPlaceholder() {
  const el = input();
  clearInterval(phTimer);
  phTimer = 0;
  if ($("composer").inert) return; // « Modifiez le message ci-dessus » stays while an edit waits
  // an agent answers: its own name, fixed (Bird's examples may be requests the agent is not made for)
  const agentPh = agentPlaceholder();
  if (agentPh || (state.conv?.turns || []).length) {
    el.placeholder = agentPh || t("composer.placeholder");
    return;
  }
  // a document waits: the question is about it, never « Crée un site pour mon café… »
  if (withFiles()) {
    el.placeholder = t(`composer.ph.${qa.filesWord(fileNames())}`);
    return;
  }
  // A long example should not scroll the input horizontally.
  const show = () => {
    const n = qa.PLACEHOLDERS.length;
    for (let k = 0; k < n; k++) {
      const text = t(qa.PLACEHOLDERS[(phI + k) % n]);
      if (placeholderFits(el, text)) {
        phI += k;
        el.placeholder = text;
        return;
      }
    }
    el.placeholder = t("composer.placeholder");
  };
  show();
  if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
  phTimer = setInterval(() => {
    if (document.hidden || el.value || document.activeElement === el) return;
    phI += 1;
    show();
  }, 4500);
}

// — the model: state, menu, pauses (TURN-01/07)

let checkingModel = false;
let checkedDown = null;
function loadingSelection() {
  return activeMode() === "server" && state.health?.model_selection_pending &&
    state.health.model_state === "probing" && checkedDown !== state.health;
}
async function checkHosted() {
  const r = await fetch("/api/health", { cache: "no-store", signal: AbortSignal.timeout(10000) });
  if (!r.ok) throw new Error();
  return r.json();
}

// Only a confirmed outage holds the composer.
async function recheckModel({ background = false, version } = {}) {
  if (checkingModel || (!background && !serverDown() && !offerMissing())) return;
  const previous = state.health;
  const quota = state.quota;
  const owner = accountEmail();
  checkingModel = true;
  if (!background) syncStatusLine();
  try {
    const health = await checkHosted();
    if (version !== undefined) sawVersion(health.version, version);
    if (previous !== state.health || activeMode() !== "server" || accountEmail() !== owner) return;
    if (!health?.modes?.server || !["down", "waking", "ready", "off", "probing"].includes(health.model_state))
      throw new Error();
    if (background && (state.busy || state.waitTurn)) return;
    if (health.model_state === "probing" && !health.model_selection_pending) return settleProbe();
    state.health = health;
    if (quota === state.quota && "quota" in health) setQuota(health.quota);
    if (health.model_selection_pending) settleProbe();
    state.modelTrouble = null;
    if (health.model_state === "ready") {
      if (state.waitTurn && waitCheck) {
        clearTimeout(waitTimer);
        waitCheck(true);
      } else if (serverDown(previous) || previous?.cloud_usage?.unavailable) announce(t("status.back"));
    } else if (serverDown() && !background) checkedDown = health;
  } catch {
    if (!background && state.health === previous && (serverDown() || offerMissing())) {
      toast(t("error.network"), "error");
    }
  } finally {
    checkingModel = false;
    if (!background || previous !== state.health) {
      updateComposer();
      updateTop();
      if (!background && state.view === "chat" && document.activeElement === document.body)
        ($("model-status").querySelector("[data-check-model]") || input()).focus({ preventScroll: true });
    }
  }
}

function syncStatusLine(ms = modelState()) {
  const line = $("model-status");
  if (!line) return;
  const show = state.view === "chat" && (offerMissing() || monthlyLimit() || ms === "waking" || ms === "down" || ms === "off");
  line.hidden = !show;
  const waking = show && ms === "waking";
  watchWaking(waking && activeMode() === "server"); // the card asks the health every 5 s while it shows
  if (!show) return line.replaceChildren();
  if (offerMissing() || monthlyLimit()) {
    line.className = "model-status";
    line.replaceChildren(h("span", { text: t(offerMissing() ? "md.unavailable" : "md.limit") }),
      monthlyLimit() && !offerMissing() ? upgradeButton() : "",
      h("button", { class: "link", type: "button", "data-check-model": "", disabled: checkingModel,
        text: t(checkingModel ? "status.checking" : "status.check"), onclick: offerMissing() ? recheckModel : checkBalance }));
    return;
  }
  line.className = `model-status is-${ms === "down" || ms === "off" ? "asleep" : "waking"}${waking ? " is-card" : ""}`;
  if (waking) {
    // Reuse the waking card across refreshes.
    const queued = !!state.waitTurn || (state.busy && activeMode() === "server");
    const turns = state.conv?.turns || [];
    const live = state.busy && turns[turns.length - 1]?.live?.state === "waking"; // its own line and bar, in the thread
    const el = wakeCard({ queued, compact: live });
    if (line.firstChild !== el || line.childNodes.length !== 1) line.replaceChildren(el);
    return;
  }
  // The last error card may already offer local mode.
  const turns = state.conv?.turns || [];
  const last = turns[turns.length - 1];
  const cardOffers = last?.role === "assistant" && last.status === "error" && last.mode === "server";
  const localLink = () =>
    (!cardOffers &&
      localOffered() &&
      activeMode() !== "local" &&
      h("button", { class: "link", type: "button", text: t("error.uselocal"), onclick: () => useLocalNow() })) ||
    "";
  line.replaceChildren(
    h("span", { class: "model-status-dot", "aria-hidden": "true" }),
    h("span", { text: t(checkedDown === state.health ? "status.still" : confirmedPause() ? "status.paused"
      : loadingSelection() ? "top.status.pending"
      : ms === "down" ? downKey("status") : "status.off") }),
    (serverDown() && h("button", { class: "link", type: "button", "data-check-model": "",
      disabled: checkingModel, text: t(checkingModel ? "status.checking" : "status.check"), onclick: recheckModel })) || "",
    // Offer the demo only on demo-only deployments.
    (ms === "down" &&
      state.health?.modes?.demo &&
      !state.health?.modes?.server &&
      h("button", { class: "link", type: "button", text: t("status.demo"), onclick: () => useDemoNow() })) ||
      "",
    (!loadingSelection() && serverDown() && h("button", { class: "link", type: "button", text: t("status.off.more"),
      onclick: () => openPause(false) })) || "",
    (!loadingSelection() && (ms === "down" || ms === "off") && localLink()) || "",
  );
}

let pauseUI;
function openPause(automatic) {
  // Auto-open only on an empty first screen. Recheck after loading.
  const active = () => state.view === "chat" && serverDown() && (!automatic ||
    (confirmedPause() && state.health.models_off && !document.hidden && !state.busy &&
      !input().value && !state.conv?.attachments?.length && !state.conv?.turns?.length));
  if (active()) import("./beta-pause.js").then(m => {
    pauseUI = m;
    return m.openBetaPause(active);
  }).catch(() => {});
}

/** « Essayer en mode démo »: the demo for this visit (never saved), the last message sent there. */
function useDemoNow(turn) {
  state.demoNow = true;
  stopWaiting(false);
  refreshAll();
  toast(t("demo.note"), "ok");
  const i = turn ? state.conv?.turns.indexOf(turn) : -1;
  if (i >= 0 && i === state.conv.turns.length - 1) regenerate(i);
  else input().focus({ preventScroll: true });
}

// Connect locally on request, otherwise offer setup.
function useLocalNow(turn) {
  useLocal({ onPrefs: refreshAll }).then((r) => {
    if (r !== "ok") return showLocalSettings();
    stopWaiting(false);
    const i = turn ? state.conv?.turns.indexOf(turn) : -1;
    if (i >= 0 && i === state.conv.turns.length - 1) regenerate(i);
  });
}

let waitTimer = 0;
let waitCheck = null; // the armed « Me prévenir » check, run at once when the waiting sheet sees the model ready
let backMark = false; // the tab title says « Bird est de retour » until the tab is seen again
// every 30 s, every 5 s while the waiting card or sheet asks the health
const waitEvery = () => (wakingWatched() ? 5000 : 30000);
/** « Me prévenir »: the health is asked every 30 s; when the hosted model is ready, the message goes on its own. */
function waitForModel(turn) {
  const conv = state.conv;
  const owner = accountEmail();
  const model = state.prefs.hostedModel;
  const eligible = () => state.conv === conv && conv.turns.at(-1) === turn && turn.status === "error" &&
    turn.mode === "server" && activeMode() === "server" && accountEmail() === owner &&
    state.prefs.hostedModel === model && !state.busy;
  if (!eligible()) return;
  const user = conv.turns.at(-2);
  if (user?.role !== "user") return;
  if (missingOriginals(conv, user)) return requestFiles(conv, user);
  state.waitTurn = turn.id;
  clearTimeout(waitTimer);
  const current = () => waitCheck === check && state.waitTurn === turn.id;
  const check = async (ready = false) => {
    if (!current()) return;
    if (!eligible()) return stopWaiting();
    // the waiting card or sheet already asks the health every 5 s and runs this check at once on « Prêt »: one poller
    if (!ready && wakingWatched()) {
      waitTimer = setTimeout(check, waitEvery());
      return;
    }
    if (!ready) {
      try {
        const health = await checkHosted();
        // The user can cancel, change thread, switch mode or arm another wait while fetching.
        if (!current()) return;
        if (!eligible()) return stopWaiting();
        if (health?.model_state === "ready" && !health.models_off && !health.model_selection_pending) {
          if (state.health) state.health = { ...state.health, model_selection_pending: false, ...health };
          ready = true;
        }
      } catch {
        /* the next check */
      }
    }
    if (!current()) return;
    if (!eligible()) return stopWaiting();
    if (!ready || !state.online) {
      waitTimer = setTimeout(check, waitEvery());
      return;
    }
    state.modelTrouble = null;
    stopWaiting(false);
    if (MP?.factory() || MP?.offer()) {
      refreshAll();
      if (MP.factory()) $("factory-held").hidden = false;
      else toast(t("md.check"), "info");
      return;
    }
    if (missingOriginals(conv, user)) {
      renderConversation();
      syncTitle();
      return requestFiles(conv, user);
    }
    backMark = document.hidden;
    regenerate(conv.turns.length - 1);
    if (conv.turns.at(-1) !== turn) announce(t("error.notify.sent"));
  };
  waitCheck = check;
  waitTimer = setTimeout(check, waitEvery());
  announce(t("error.notify.on"));
  renderConversation();
  syncTitle();
}
function stopWaiting(redraw = true) {
  clearTimeout(waitTimer);
  waitTimer = 0;
  waitCheck = null;
  state.waitTurn = null;
  if (redraw) {
    renderConversation();
    syncTitle();
  }
}

// Manual retry only. Never persist a gateway diagnostic.
function rateLimitError(detail, response) {
  const wait = retryAfter(response?.headers.get("retry-after"), retryAfter(detail?.retry_after, 60));
  return {
    code: "rate_limited",
    cause: detail?.code === "concurrency_limit" ? "concurrency_limit" : undefined,
    retryAt: Date.now() + wait * 1000,
  };
}

let rateTimer = 0;
// One timer for the visible notices, including after reload.
function rateCountdown(turn) {
  if (rateTimer || (turn && turn.error?.code !== "rate_limited")) return;
  for (const el of document.querySelectorAll(".notice[data-error=rate_limited] [data-until]")) {
    const s = Math.ceil((el.dataset.until - Date.now()) / 1000);
    if (s > 0) {
      el.textContent = t("error.rate.wait", { s });
      rateTimer ||= setTimeout(() => {
        rateTimer = 0;
        rateCountdown();
      }, 1000);
    } else {
      el.closest(".notice")?.querySelector("[data-act=retry]")?.removeAttribute("disabled");
      el.remove();
    }
  }
}

function afterTurn(turn) {
  if (turn.mode === "server") document.dispatchEvent(new Event("bird:usage"));
  if (turn.mode === "server" || turn.mode === "user") {
    if (turn.status === "done") {
      state.modelTrouble = null;
      if (turn.mode === "server" && hostedDown() && turn.usage?.model_id) {
        state.health.model_state = "ready";
        updateComposer();
      }
    }
    else if (turn.status === "error" && ["waking", "endpoint_down"].includes(turn.error?.code))
      state.modelTrouble = turn.error.code === "waking" ? "waking" : "down";
    else if (turn.status === "error" && turn.error?.code === "unreachable" && turn.mode === "user")
      state.modelTrouble = "down";
  }
  // Confirm an outage without retrying the turn.
  if (turn.mode === "server" && turn.status === "error" && ["endpoint_down", "models_disabled"].includes(turn.error?.code) &&
      activeMode() === "server" && state.conv?.turns.at(-1) === turn && !serverDown())
    recheckModel({ background: true });
  // Only a starting model can arm an automatic retry.
  if (turn.mode === "server") {
    if (turn.status === "done") wakingReady();
    else if (turn.status === "error" && turn.error?.code === "waking") {
      if (state.conv?.turns.at(-1) === turn && state.waitTurn !== turn.id) waitForModel(turn);
    } else if (wakingShown()) closeWaking();
  }
  updateTop();
}

// The composer and the top bar share a model picker.
function closeModelMenu(focusPill = true) {
  MP?.closeModelPicker(focusPill);
}
function chooseMode(mode) {
  closeModelMenu();
  if (state.waitTurn && mode !== "server") stopWaiting();
  if (mode === "demo") {
    if (state.health?.modes?.server)
      state.demoNow = true; // a deployment with a real model: the demo for this visit
    else ((state.prefs.mode = "demo"), (state.prefs.demoChosen = true));
  } else if (mode === "server") {
    state.demoNow = false;
    state.prefs.mode = "server";
    state.prefs.demoChosen = false;
  } else if (mode === "user" && state.prefs.endpoint) {
    state.demoNow = false;
    state.prefs.mode = "user";
  } else if (mode === "local") {
    // Open settings directly when pairing is needed.
    useLocal({ onPrefs: refreshAll }).then((r) => {
      if (r !== "ok") showLocalSettings();
    });
    return;
  } else {
    // my own server without an address, or Bird local (its pairing): the settings, on the right panel
    state.userPanel = mode === "user";
    state.localPanel = mode === "local";
    showModelSettings();
    return;
  }
  savePrefs();
  refreshAll();
}
/** The ways to run Bird here, each with its state: the rows of the model menu (model-picker.js). */
function modeRows() {
  const modes = state.health?.modes || { demo: true };
  const now = activeMode();
  const hostedState =
    { ready: "mm.ready", waking: "mm.waking", down: "mm.down", off: "mm.beta" }[
      // a personal server outage does not affect the hosted model
      (now === "server" && state.modelTrouble) || state.health?.model_state || "ready"
    ] || "mm.ready";
  return [
    modes.demo &&
      !modes.server && ["demo", "spark", t("mm.demo"), t("mm.demo.p")], // never beside a real model
    modes.server && ["server", "leaf", t("mm.server"), t(hostedState)],
    modes.user && [
      "user",
      "gear",
      t("mm.user"),
      t(!state.prefs.endpoint ? "mm.setup" : now === "user" && state.modelTrouble === "down" ? downKey("menu") : "mm.ready"),
    ],
    localOffered() && [
      "local",
      "monitor",
      t("mm.local"),
      t(localKnown() ? "local.menu.ready" : "mm.local.p"),
    ],
  ]
    .filter(Boolean)
    .map(([mode, ico, title, sub]) => ({ mode, icon: ico, title, sub, on: now === mode }));
}
/** The model menu, from `anchor` (the status dot) or the composer's pill; on a page, the model's settings. */
function openModelMenu(anchor) {
  if (!MP) return;
  if (state.view !== "chat") return showModelSettings();
  MP.toggleModelPicker(anchor);
}

// — chat engine

function newAssistantTurn() {
  return {
    role: "assistant",
    id: uid("a"),
    steps: [],
    files: [],
    reasoning: "",
    text: "",
    answer: null,
    usage: null,
    error: null,
    confirm: null,
    status: "running",
    started: Date.now(),
    thinking: thinks(state.reflexion),
    reflexion: state.reflexion, // Mode Réflexion: « auto » or the bird chosen when the turn was sent
    studio: turnByline(state.conv), // Bird AI Studio: the agent that answers (the byline), null for Bird
    mode: activeMode(),
    ts: Date.now(),
    feedback: null,
    ui: {},
  };
}

// a public series' source line, sent back with its chart (server.py ChartIn.data_source: strings of known keys)
const SOURCE_KEYS = ["label", "dataset", "url", "license", "license_url", "updated", "subtitle", "note"];
function sentSource(ds) {
  if (!ds || typeof ds !== "object") return null;
  const out = {};
  for (const k of SOURCE_KEYS) if (typeof ds[k] === "string" && ds[k]) out[k] = ds[k].slice(0, 300);
  return out.label ? out : null;
}

function apiMessages(resend = false, conv = state.conv, canvas = null) {
  const messages = [];
  const turns = conv.turns;
  const lastUser = turns.map((x) => x.role).lastIndexOf("user");
  const cut = canvas?.doc?.kind === "code" && interruptedCode(conv);
  const saved = cut && cut.a.aid === canvas.aid && !cut.turn.answer?.content ? cut.turn : null;
  // Quote shared exchanges once, ahead of the visitor's first message.
  let quoted = V?.share.quotedContext(turns, state.prefs.lang) || "";
  const withQuoted = (text) => {
    const out = !quoted || V.share.startsQuoted(text) ? text : `${quoted}\n\n${text}`;
    quoted = "";
    return out;
  };
  // Keep the last two code answers' reasoning for codearms.py « keepthink ».
  const codeKind = (x) => conv.canvas?.list?.[x.answer?.canvas?.aid]?.kind === "code";
  const thought = new Set(
    turns
      .map((x, i) => (x.role === "assistant" && !x.shared && x.answer?.content && codeKind(x) && x.reasoning?.trim() ? i : -1))
      .filter((i) => i >= 0)
      .slice(-2),
  );
  turns.forEach((turn, i) => {
    if (turn.shared) return;
    if (turn.role === "user") {
      const answered = turns[i + 1]?.role === "assistant" && (turns[i + 1].answer?.content || turns[i + 1] === saved);
      if (i !== lastUser && !answered) return; // a request that never got an answer is not history
      // the exact text the model received for that turn (image transcriptions and notes included)
      if (turn.sent && (i !== lastUser || resend)) {
        messages.push({ role: "user", content: withQuoted(turn.sent) });
        return;
      }
      // past images are never sent again: only a mention (what Bird read in them is in its memo)
      const notes =
        i === lastUser
          ? []
          : (turn.images || []).map(
              (img) => `[${t("att.img.note")} : ${img.name}]`,
            );
      messages.push({
        role: "user",
        // Quote each line and prepend any shared exchanges.
        content: withQuoted(withQuotes([turn.content, ...notes].join("\n"), turn.quotes, conv.lang || state.prefs.lang)),
      });
    } else if (turn === saved) {
      messages.push({ role: "assistant", interrupted: true, content: (conv.lang || state.prefs.lang) === "en"
        ? "[Code project saved. Response interrupted.]" : "[Projet de code enregistré. Réponse interrompue.]" });
    } else if (turn.answer?.content) {
      const m = { role: "assistant", content: turn.answer.content };
      if (turn.answer.memo) m.memo = turn.answer.memo;
      // the chart it showed, as data: « Trie par valeur » edits these rows (birds/harness/followup.previous_chart)
      const ch = (turn.answer.charts || [])[0];
      if (ch && Array.isArray(ch.columns) && Array.isArray(ch.rows))
        m.chart = { title: ch.title, type: ch.type, columns: ch.columns, rows: ch.rows, unit: ch.unit || null,
          source: ch.source || null, colors: ch.colors || null, horizontal: ch.horizontal === true || null,
          version: ch.version || null, data_source: ch.source === "data" ? sentSource(ch.data_source) : null };
      // the drawing it showed, as data: « Ajoute un soleil » makes its next version (birds/harness/draw.py)
      const dr = (turn.answer.widgets || []).find((w) => w && w.type === "draw" && w.scene);
      if (dr)
        m.drawing = { scene: dr.scene, version: dr.version || 1,
          history: Array.isArray(dr.history) ? dr.history.slice(-19) : [] };
      // the diagram it showed, as its code: « Ajoute une étape » makes its next version (birds/harness/diagram.py)
      const dg = (turn.answer.widgets || []).find((w) => w && w.type === "diagram" && typeof w.code === "string");
      if (dg)
        m.diagram = { code: dg.code, title: dg.title || "", kind: dg.kind || "", version: dg.version || 1,
          history: Array.isArray(dg.history) ? dg.history.slice(-11) : [] };
      if (interrupted(turn) || turn.status === "error" || turn.status === "stopped") m.interrupted = true;
      if (thought.has(i)) m.reasoning = turn.reasoning.trim().slice(-24000); // its end holds the plan of the page
      messages.push(m);
    }
  });
  // The API expects the conversation to end with the user's message.
  while (messages.length && messages[messages.length - 1].role !== "user")
    messages.pop();
  // the screen's French spaces (i18n.frenchSpaces) are typography only: the model reads plain spaces, as before
  for (const m of messages) if (m.role === "user") m.content = m.content.replace(/ /g, " ");
  return messages;
}

/** The chat's MCP connectors a turn carries (docs/MCP.md): signed in, « the account's » when it has some; signed
 *  out, this browser's records with their sealed values (never a token in clear). */
// connectors-data.js loads after the first screen (tests/test_lot3.py): on the first turn or the first event
let connectorsData = null;
const loadConnectorsData = () =>
  (connectorsData ||= import("./connectors-data.js").then((CN) => {
    Object.assign(CN.hooks, { headers: () => requestHeaders(), owner: () => accountEmail() }); // connectors.js
    return CN;
  }));

async function connectorsPayload() {
  const CN = await loadConnectorsData();
  let st = null;
  try {
    st = window.localStorage;
  } catch {
    return {};
  }
  const owner = accountEmail();
  if (owner && store.get("bird.github.sync")) {
    try {
      const r = await fetch("/api/connectors", { headers: requestHeaders(), cache: "no-store" });
      const data = r.ok && await r.json();
      if (data.storage === "account" && owner === accountEmail()) {
        CN.setAccountCount(st, owner, data.connectors.length);
        store.set("bird.github.sync", null);
      }
    } catch { /* Retain the previous count until the account store is available. */ }
  }
  return CN.payload({ owner, local: owner ? [] : CN.readLocal(st), count: CN.accountCount(st, owner) });
}

/** The server's ``connectors`` event: the steps' labels, a refreshed OAuth access to keep, who could not answer. */
async function connectorsEvent(event) {
  const CN = await loadConnectorsData();
  let st = null;
  try {
    st = window.localStorage;
  } catch {
    /* storage off */
  }
  const got = CN.applyEvent(st ? CN.readLocal(st) : [], event);
  for (const [name, label] of Object.entries(got.labels)) extraToolLabels.set(name, label);
  if (st && got.changed) CN.writeLocal(st, got.list);
  const [key, names] = got.expired.length ? ["cn.step.expired", got.expired] : ["cn.step.unavailable", got.unavailable];
  // its words come with connectors.js (on first need)
  if (names.length) import("./connectors.js").then(() => toast(t(key, { names: names.join(", ") }), "info"), () => {});
}

function requestHeaders(forMode) {
  const p = state.prefs;
  const mode = forMode || activeMode();
  const headers = {
    "Content-Type": "application/json",
    "X-Bird-Mode": mode,
    "X-Bird-Lang": p.lang,
  };
  if (mode !== "demo" && p.access) headers["X-Bird-Access"] = p.access;
  if (mode === "user") {
    headers["X-Bird-Endpoint"] = p.endpoint;
    if (p.token) headers["X-Bird-Token"] = p.token;
    if (p.model) headers["X-Bird-Model"] = p.model;
  }
  return headers;
}

async function testEndpoint(forMode) {
  try {
    const response = await fetch("/api/endpoint/test", {
      method: "POST",
      headers: requestHeaders(forMode), // the « Mon propre serveur » draft is tested before it is the mode
      body: JSON.stringify({ lang: state.prefs.lang }),
    });
    const data = await response.json();
    if (!response.ok)
      return {
        ok: false,
        status: data?.detail?.code || "server",
        message: httpMessage(response.status, data?.detail),
      };
    return data;
  } catch {
    return { ok: false, status: "network", message: t("error.network") };
  }
}

function httpMessage(status, detail) {
  const code = detail?.code || "";
  // Bird local refuses calls without its pairing key: open (or paste) its link; the right key always gets through
  if (code === "pair_required" || code === "pair_invalid" || code === "pair_locked")
    return t("local.err.pair");
  if (code === "quota_reached") return t("error.quota_reached"); // the day's quota, not the minute's
  // answers already running from this network (another tab, a shared office line): said as such, the countdown follows
  if (code === "concurrency_limit") return t("error.concurrency_limit");
  // a 429 from our server, the Vercel gateway or a proxy: the same words, whatever its body (SYS-06)
  if (status === 429) return t("error.rate_limited");
  if (code === "access_code") return t("error.access");
  if (code === "confirm_invalid") return t("confirm.expired");
  if (code === "agent_state_used") return t("agent.used");
  if (status === 413) return t("error.toolong");
  // a code reads its own sentence (FR and EN); the server's text (English) only goes under « Détails techniques »
  if (code) return errorText(code, t, "", detail?.feature);
  // a gateway or a cold start answers 502/503/504 with an HTML page: say it in words; the status goes in the details
  if ([502, 503, 504].includes(status)) return t("error.unavailable");
  if (status >= 500) return t("error.internal");
  return t("error.generic");
}

const painting = new Set(); // one frame per streaming turn (two conversations can stream at once)
// following the stream reads the scroller's geometry (a layout): about ten times a second is enough to keep up
const FOLLOW_MS = 100;
let followedAt = 0;
let followLater = 0;
function followSoon() {
  const wait = followedAt + FOLLOW_MS - performance.now();
  if (wait <= 0) {
    followedAt = performance.now();
    return scrollToEnd(false);
  }
  if (!followLater)
    followLater = window.setTimeout(() => {
      followLater = 0;
      followedAt = performance.now();
      scrollToEnd(false);
    }, wait);
}
// Throttle live reasoning to one frame every 150 ms.
const thinkingTurns = new Map();
function thinkSoon(turn) {
  if (thinkingTurns.has(turn)) return;
  const wait = Math.max(0, 150 - (Date.now() - (turn.thinkDrawn || 0)));
  thinkingTurns.set(
    turn,
    window.setTimeout(
      () =>
        requestAnimationFrame(() => {
          thinkingTurns.delete(turn);
          if (turn.status !== "running" || typeof turn.thinkingLive !== "string" || !state.conv?.turns.includes(turn)) return;
          turn.thinkDrawn = Date.now();
          updateTurn(turn);
        }),
      wait,
    ),
  );
}

function paintSoon(turn) {
  turnNews(turn);
  if (painting.has(turn)) return;
  painting.add(turn);
  requestAnimationFrame(() => {
    painting.delete(turn);
    if (!state.conv?.turns.includes(turn)) return; // written in the background: drawn when its conversation opens
    updateStream(turn);
    followSoon();
  });
}

// Coalesce updates to other views per frame and turn.
const newsing = new Set();
function turnNews(turn) {
  if (newsing.has(turn)) return;
  newsing.add(turn);
  requestAnimationFrame(() => {
    newsing.delete(turn);
    if (!state.conv?.turns.includes(turn)) return;
    document.dispatchEvent(new CustomEvent("bird:turn", { detail: { turn, conv: state.conv } }));
  });
}

/** The model answered after a wake-up: keep how long the wait was, for the receipt. */
function endWake(turn) {
  if (turn.wakeStart && !turn.wake_s)
    turn.wake_s = Math.round((Date.now() - turn.wakeStart) / 100) / 10;
  if (turn.wakeStart) turn.workFrom = Date.now(); // the wake-up is not Bird's work: « A travaillé » starts here
  turn.wakeStart = 0;
  if (turn.live?.state === "waking") {
    turn.live = null;
    syncTitle();
  }
}

// Assign local keys before saveConv strips large files, including approvals and retries.
function addGenerated(conv, turn, files) {
  for (const file of files || []) {
    if (!kept.acceptFile(turn.files, file, replays.has(turn))) continue;
    kept.keepGenerated(conv, turn, file).catch(() => false).then(saved => {
      if (saved || !file.data || turn.shared || pz.isTemp(conv)) return;
      fileState.set(file, "files.localOnly");
      if (state.conv === conv && conv.turns.includes(turn)) {
        updateTurn(turn);
        refreshDeliverables(conv);
      }
    });
  }
}

function handleEvent(turn, event, conv = state.conv, docs = []) {
  if (turn.wakeStart && event.type !== "status") endWake(turn);
  switch (event.type) {
    case "workspace": {
      const { kind, state: phase, fallback } = event;
      const key = kind === "private" && phase === "unavailable" && event.reason === "starting" ? "starting"
        : kind === "private" && ["preparing", "ready", "unavailable"].includes(phase) ? phase
        : kind === "shared" && phase === "ready" ? (fallback === true ? "fallback" : "shared")
        : kind === "shared" && phase === "unavailable" ? "offline" : null;
      const previous = turn.ui?.vm;
      Object.assign(turn.ui ||= {}, { vm: key, webMode: event.web_mode, packages: event.packages, vmReason: event.reason });
      if (state.conv === conv) {
        document.dispatchEvent(new Event("bird:workspace"));
        if (key && key !== previous) announce(t(`vm.${key}`));
      }
      break;
    }
    case "delta":
      if (turn.mode === "server" && wakingShown()) wakingReady(); // the model writes: its machine runs, « Prêt »
      // Time to first text excludes server startup.
      if (turn.started && (turn.redraft || !turn.text || turn.text === (turn.cont || ""))) {
        turn.thought_s = Math.round((Date.now() - (turn.workFrom || turn.started)) / 100) / 10;
        if (turn.redraft) turn.worked = true;
      }
      endThinking(turn);
      if (turn.redraft) {
        turn.text = turn.cont || ""; // the checked answer replaces the draft
        delete turn.redraft;
      }
      if (turn.cont && turn.text === turn.cont)
        turn.text += joinCont(turn.cont, String(event.content ?? ""));
      turn.text += String(event.content ?? "");
      if (turn.live) endWake(turn);
      turn.live = null;
      return paintSoon(turn);
    case "act":
      // The workbook replays confirmed harness changes.
      if (conv === state.conv) document.dispatchEvent(new CustomEvent("bird:act", { detail: { turn, act: event } }));
      return;
    case "user": {
      // the conversation's language, decided by the server from the person's words: kept and sent back
      if (keepConvLang(conv, event.conv_lang, event.conv_lang_src) && conv === state.conv) markConvLang();
      if (turn.cont) return; // « Continuer »: the question stays as it was
      // the exact user text the model got: stored on the user turn and sent back as history from now on
      const turns = conv.turns;
      const userTurn = turns[turns.indexOf(turn) - 1];
      if (userTurn?.role === "user")
        userTurn.sent = String(event.content ?? "");
      return;
    }
    case "delta_reset":
      // Keep the checked draft visible until its replacement starts.
      if (event.why === "check" && turn.text && turn.text !== (turn.cont || "")) {
        turn.redraft = true;
        // what the check found (server: action « search » | « rewrite », the items still missing): said in the line
        turn.live = {
          state: "checking",
          since: Date.now(),
          action: event.action === "search" ? "search" : "rewrite",
          missing: Array.isArray(event.missing) ? event.missing.filter((m) => typeof m === "string").slice(0, 4) : [],
        };
        turn.checking = { action: turn.live.action, missing: turn.live.missing, steps: turn.steps.length };
        announce(t("act.review")); // one phase change, said once
      } else turn.text = turn.cont || "";
      break;
    case "attachment_text": {
      // Reuse OCR results across turns.
      const doc = docs[event.index];
      if (doc && event.pages && typeof event.pages === "object")
        doc.ocr = event.pages;
      return;
    }
    case "status":
      if (event.state === "compacting") {
        if (turn.status !== "running" || turn.live?.state === "compacting") return;
        endWake(turn);
        turn.live = { state: "compacting" };
        if (state.conv === conv) announce(t("live.compacting"));
        break;
      }
      if (event.state === "compacted") {
        if (turn.live?.state !== "compacting") return;
        turn.live = null;
        break;
      }
      if (event.state === "waking") {
        turn.wakeStart = turn.wakeStart || Date.now();
        turn.live = {
          ...event,
          since: turn.live?.since || Date.now(),
          at: Date.now(),
        };
      } else {
        endWake(turn);
        turn.live = null;
      }
      if (event.state === "waking" && (event.attempt || 1) === 1)
        announce(t("live.waking"));
      // Show startup inline and preserve the queued message.
      if (event.state === "waking" && turn.mode === "server" && state.conv === conv) {
        if (modelState() !== "waking") state.modelTrouble = "waking";
        updateTop(); // the card turns compact: the answer shows its own waking line
        if (wakingShown()) openWaking({ queued: true });
      }
      syncTitle();
      break;
    case "step": {
      if (turn.stepBase)
        event = { ...event, index: event.index + turn.stepBase }; // « Continuer »: after the first steps
      // Workspace events can describe a preview. Only this command's result identifies its sandbox.
      if (event.status === "running") event.at = Date.now(); // the console's timer of a run in progress (terminal.js)
      const i = turn.steps.findIndex((s) => s.index === event.index);
      if (i >= 0) turn.steps[i] = event;
      else turn.steps.push(event);
      turn.live = null;
      // read out sparingly: when the kind of work changes (a search, then a reading), never each of five searches
      if (event.status === "running" && turn.ui && turn.ui.saidTool !== stepTool(event)) {
        turn.ui.saidTool = stepTool(event);
        announce(
          `${t(`live.${stepTool(event)}`) === `live.${stepTool(event)}` ? t("live.tool") : t(`live.${stepTool(event)}`)}…`,
        );
      }
      break;
    }
    case "step_pending": // a tool call being written: its tool and size, until its step (turns.js applyStepPending)
      if (!T || !T.applyStepPending(turn, event)) return;
      break;
    case "step_output": {
      // Stream terminal output until the completed card replaces it.
      const step = turn.steps.find((s) => s.index === event.index + (turn.stepBase || 0));
      if (!step || step.status !== "running" || typeof event.text !== "string") return;
      const key = event.stream === "stderr" ? "err" : "out";
      if (lazy.ready()) lazy.mods.widgets.feedLive(step, event.stream, event.text);
      else step[key] = ((step[key] || "") + event.text).slice(-6000); // the console is drawn when its module arrives
      return; // nothing else is drawn again
    }
    case "widget": {
      // Preserve early tool cards if the answer fails.
      const at = event.index + (turn.stepBase || 0); // « Continuer »: numbered like its step
      const cards = (Array.isArray(event.widgets) ? event.widgets : []).map(
        (w) => ({ ...w, step: at }),
      );
      turn.widgets = [
        ...(turn.widgets || []).filter((w) => w.step !== at),
        ...cards,
      ];
      break;
    }
    case "notes": // Bird changed its notepad (birds/web/notes_web.py): the whole notepad, kept with the conversation
      NT?.onEvent(conv, event);
      return;
    case "partial":
      // the model failed after a tool drew a chart (public statistics): the harness's data stays in the turn
      turn.charts = (Array.isArray(event.charts) ? event.charts : []).filter(
        (c) => c && typeof c === "object",
      );
      break;
    case "confirm":
      turn.confirm = {
        tool: event.tool,
        arguments: event.arguments,
        reason: event.reason,
        token: event.token,
        ...(event.label ? { label: String(event.label).slice(0, 120) } : {}), // a Studio agent's MCP tool
      };
      addGenerated(conv, turn, event.files);
      turn.status = "confirm";
      announce(t("live.confirm"));
      break;
    case "connectors": // the person's MCP connectors this turn: tool labels, refreshed sealed values, who is away
      connectorsEvent(event).catch(() => {});
      break;
    case "studio": // Bird AI Studio: the agent that answers, the skills it loaded, its tools' labels
      turn.studio = studioEvent(event);
      break;
    case "reflexion": // the bird the server chose or was given, before the first word (birds/harness/reflexion.py)
      turn.flight = { level: String(event.level || ""), auto: !!event.auto };
      break;
    case "reasoning_live":
      // Live thoughts are transient.
      if (applyThinkEvent(turn, event) && state.conv === conv) thinkSoon(turn);
      return;
    case "thought":
      // Preserve completed thoughts in trace order.
      endThinking(turn);
      if (T) T.addThought(turn, event);
      else import("./trace-data.js").then((m) => m.addThought(turn, event) && state.conv === conv && updateTurn(turn));
      break;
    case "reasoning":
      endThinking(turn); // the whole reasoning is in: the only one the turn keeps
      turn.reasoning +=
        (turn.reasoning ? "\n\n" : "") + String(event.content ?? "");
      break;
    case "answer":
      delete turn.redraft;
      endThinking(turn);
      turn.answer = {
        content: turn.cont
          ? turn.cont +
            joinCont(turn.cont, String(event.content ?? "")) +
            String(event.content ?? "")
          : String(event.content ?? ""),
        sources: event.sources || [],
        draft_email: event.draft_email || null,
        stop_reason: event.stop_reason || "answer",
        ...(event.awaiting_input === true ? { awaiting_input: true } : {}),
        memo: String(event.memo || ""),
        images: event.images || [],
        charts: Array.isArray(event.charts) ? event.charts : [],
        web_images: Array.isArray(event.web_images) ? event.web_images : [],
        picture_subject: typeof event.picture_subject === "string" ? event.picture_subject.slice(0, 60) : "",
        code_checks: Array.isArray(event.code_checks)
          ? event.code_checks.slice(0, 50)
          : [], // syntax badges
        widgets: Array.isArray(event.widgets) ? event.widgets : [],
        figures: event.figures && typeof event.figures === "object" ? event.figures : null, // checked when drawn (figures.js)
        // A continued stream has no single share signature.
        ...(typeof event.sig === "string" && !turn.cont ? { sig: event.sig.slice(0, 80) } : {}),
        fallback: event.fallback ? String(event.fallback) : "", // written from the results, not by the model
        canvas: event.canvas?.aid ? canvasRef(event.canvas) : null,
        reflexion:
          event.reflexion && typeof event.reflexion === "object"
            ? event.reflexion
            : null, // checked when drawn
        // declined under the usage policy (birds/web/policy_turn.py): the card is the whole answer (policy-card.js
        // checks the category again); a turn whose answer is empty never goes back to the model (apiMessages)
        ...(event.policy && typeof event.policy === "object"
          ? { policy: { category: String(event.policy.category || "").slice(0, 40), reported: event.policy.reported === true } }
          : {}),
      };
      if (event.kpi_sheets) FU.sheetChoices.set(turn.answer, {entries:event.kpi_sheets});
      if (event.plan !== undefined) turn.plan = PL.cleanPlan(event.plan, turn.plan);
      addGenerated(conv, turn, event.files);
      lazy.mods.canvas?.onAnswer(conv, turn, event.canvas);
      turn.text = "";
      if (turn.resume?.id && turn.files.length) {
        saveConv(conv);
        flushBodies();
      }
      announce(t(turn.answer.policy ? "policy.body" : "live.answer"));
      break;
    case "plan": {
      // the task plan ticked from what really happened (birds/harness/plan.py); read out when an item is done
      const next = PL.cleanPlan(event);
      const news = PL.planNews(turn.plan, next);
      turn.plan = next;
      if (news) announce(news);
      break;
    }
    case "usage":
      turn.usage = event;
      if (typeof event.model_id === "string") turn.model = event.model_id; // the model that answered
      break;
    case "notice": // another model answers this message (birds/web/models_web.py): said once, kept on the turn
      if (event.message && typeof event.message === "object") {
        const said = String(event.message[state.prefs.lang === "en" ? "en" : "fr"] || "").slice(0, 200);
        if (said) {
          turn.notice = said;
          if (state.conv === conv) toast(said, "info");
          announce(said);
        }
      }
      break;
    case "personal": // what shaped this answer (« Personnalisé · Pourquoi ? »): fields and counts, never a text
      turn.personal = { applied: event.applied && typeof event.applied === "object" ? event.applied : null, tokens: Number(event.tokens) || 0 };
      break;
    case "suggestions": // Bird's next steps (birds/harness/nextsteps.py): normally late, after « final »
      if (turn.answer) turn.answer.suggestions = FU.cleanSuggestions(event.items);
      if (turn.answer && typeof event.pref === "string" && /^[a-z_.]+=[a-z0-9_-]+$|^discover\.[a-z]+$/.test(event.pref))
        turn.answer.pref = event.pref; // a proposal the model kept among the next steps (personal-data.js « Vos habitudes »)
      FU.chipsWaiting.delete(turn);
      break;
    case "agent_plan": {
      const said = AG.applyAgentEvent(turn, event);
      if (turn.crewPlan) {
        turn.ui.planArmed = turn.crewPlan.auto > 0; // the countdown runs in this page only, never after a reload
        armPlanTimer();
      }
      if (said) announce(said);
      break;
    }
    case "bg_task": {
      // Background command status comes from the runner.
      if (typeof event.id !== "string" || !/^b[0-9a-f]{8}$/.test(event.id)) return;
      turn.bg = { ...(turn.bg || {}) };
      turn.bg[event.id] = {
        status: String(event.status || ""),
        exit_code: Number.isInteger(event.exit_code) ? event.exit_code : null,
        ms: Number.isFinite(Number(event.ms)) ? Number(event.ms) : null,
        out: typeof event.out === "string" ? event.out.slice(-3200) : "",
      };
      break;
    }
    case "work_steer_open":
      // the code work loop has an inbox for this turn: a queued message can go to the agent now (queue-data.js)
      if (typeof event.run === "string" && /^[A-Za-z0-9_-]{8,40}$/.test(event.run)) {
        turn.steerRun = event.run;
        if (state.conv?.turns?.includes(turn)) renderQueue();
      }
      break;
    case "work_steer_seen":
      // the agent read these messages between two steps: they show as read, and never go back to the queue
      if (CU && CU.Q.markSeen(turn, event.ids) && state.conv?.turns?.includes(turn)) {
        renderQueue();
        announce(t("qu.steer.seen"));
      }
      break;
    case "work_continue":
      // Resume the signed checkpoint unless stopped.
      if (typeof event.token === "string" && event.token) {
        turn.workNext = event.token;
        turn.workStep = { n: Number(event.step) || 0, max: Number(event.max) || 0 };
      }
      return;
    case "project": // a version Bird saved in the open code project while it works: the Projet tab follows
    case "canvas":
    case "canvas_media":
      if (!lazy.mods.canvas?.onEvent(conv, turn, event)) return;
      if (event.type === "canvas" && event.phase === "final") saveConv(conv); // a reload keeps each version
      break;
    case "agent_research": {
      // deep research's live board: replaced whole by each event; only its transitions are read out
      const said = RS.applyResearchEvent(turn, event);
      if (said) announce(said);
      break;
    }
    case "agent_start":
    case "agent_step":
    case "agent_done":
    case "agent_note":
    case "agent_checks":
    case "agent_deliverable":
    case "agent_slice": {
      // the board itself is not a live region (it is redrawn on every event): only the transitions are read out
      const said = AG.applyAgentEvent(turn, event);
      if (event.type === "agent_start" && !turn.crew?.slice)
        announce(t("agent.chip"));
      else if (said) announce(said);
      if (event.type === "agent_slice") saveConv(conv); // the checkpoint survives a reload
      break;
    }
    case "error":
      if (event.code === "turn_gone") turn.resume = null;
      turn.error = event.code === "rate_limited" ? rateLimitError(event) : {
        code: event.code || "internal",
        message: event.code === "turn_gone" ? t("rs.gone") : String(event.message || t("turn.error")),
        detail: event.detail ? String(event.detail) : "",
      };
      turn.status = "error";
      break;
    default:
      break;
  }
  if (state.conv !== conv) return; // the user switched conversation: nothing on screen to update
  updateTurn(turn);
  turnNews(turn);
  scrollToEnd(false);
  if (event.type === "suggestions") revealChips(turn);
}

/** Bird's next steps arrived after the answer: when their row lands just under the message box (a third of the view
 * at most) and the person has not scrolled away, the view moves just enough to show it (audit 4: chips half hidden
 * behind the composer at the end of a turn). Further down, the answer is still being read: nothing moves. */
function revealChips(turn) {
  if (!stick) return;
  const row = turn?.id && document.querySelector(`#conversation [data-turn="${CSS.escape(turn.id)}"] .chips-row`);
  const sc = scroller();
  if (!row || !sc) return;
  const view = sc.getBoundingClientRect();
  const dock = $("dock");
  const bottom = Math.min(view.bottom, dock && !dock.hidden ? dock.getBoundingClientRect().top : view.bottom);
  const r = row.getBoundingClientRect();
  const delta = Math.ceil(r.bottom + 12 - bottom);
  if (delta > 0 && delta < sc.clientHeight / 3 && r.top - delta > view.top) {
    sc.scrollTop += delta;
    updateJump();
  }
}

// Keep late suggestions and usage until done. A disconnect cannot undo the answer.
async function readLate(turn, conv, events, controller, stopWatch) {
  state.late = controller;
  try {
    for (;;) {
      const { value: event, done } = await events.next();
      if (done || event.type === "done") break;
      if (event.type === "suggestions" || event.type === "usage")
        handleEvent(turn, event, conv);
      else if (event.type === "quota" && turn.mode === "server") quotaEvent(event); // a late refund ticket
      if (event.type === "usage") syncConvFootprint(conv);
    }
  } catch {
    /* aborted (a new turn) or dropped: nothing to undo */
  } finally {
    stopWatch();
    if (state.late === controller) state.late = null;
    const waited = FU.chipsWaiting.delete(turn);
    countUsage(turn, conv);
    saveConv(conv);
    if (waited && state.conv === conv) updateTurn(turn);
    syncConvFootprint(conv);
  }
}

// Include late usage in the visible chat's total.
function syncConvFootprint(conv) {
  if (state.conv === conv && V) syncFootprintChip(V.totals(V.convUsages(conv)));
}

/** The turn's receipt in the local ledger (« Consommation »), once, when its last usage event is in. */
function countUsage(turn, conv) {
  if (turn.usage && turn.status === "done" && !turn.counted) {
    turn.counted = true;
    // A guest or private reply can arrive after sign-in. Its receipt remains on the turn.
    if (accountHistory && wsp.owner() && (pz.isTemp(conv) || wsp.keptHere(conv.id))) return;
    V.ledgerAdd(turn.usage, pz.isTemp(conv) ? null : conv.id);
    if (accountHistory) wsp.prefsChanged();
  }
}

// Load the optional ads module only after a completed reply.
let adsMod = null;
function adsAfter(turn, conv) {
  if (!state.health?.ads || turn.status !== "done") return;
  import("./ads.js")
    .then((m) => (adsMod = m).after(turn, conv, { headers: requestHeaders(turn.mode), temp: !!pz.isTemp(conv) }))
    .catch(() => {});
}

// — answers that pick up (docs/RESUME.md)

const RESUME_WAITS = [400, 1500, 4000, 8000];
const RESUME_OFFLINE_MS = 30000;
const RESUME_MAX_AGE_MS = 15 * 60 * 1000;
const KEPT_ON_RESUME = ["id", "role", "plan", "mode", "reflexion", "thinking", "studio", "agent", "redo", "alts", "ts"];

// Stop cancels all reads.
function linkedAbort(parent) {
  const a = new AbortController();
  if (parent.signal.aborted) a.abort();
  else parent.signal.addEventListener("abort", () => a.abort(), { once: true });
  return a;
}

const pause = (ms, signal) =>
  new Promise((resolve) => {
    const id = window.setTimeout(resolve, ms);
    signal.addEventListener("abort", () => (window.clearTimeout(id), resolve()), { once: true });
  });

const backOnline = (ms, signal) =>
  navigator.onLine === false
    ? new Promise((resolve) => {
        const done = () => (window.clearTimeout(id), window.removeEventListener("online", done), resolve());
        const id = window.setTimeout(done, ms);
        window.addEventListener("online", done);
        signal.addEventListener("abort", done, { once: true });
      })
    : Promise.resolve();

function streamNotice(turn, key, percent) {
  if (turn.ui?.streamNotice === key && turn.ui?.uploadPercent === percent) return;
  (turn.ui ||= {}).streamNotice = key;
  turn.ui.uploadPercent = percent;
  if (state.conv?.turns.includes(turn)) updateTurn(turn);
}

// An owned index entry excludes guest chats and chats started before consent.
function historyId(conv, mode) {
  if (!accountHistory || mode !== "server" || !accountEmail() || !wsp.historyOn() ||
      !conv?.id || pz.isTemp(conv) || deviceOnly(conv)) return;
  const owner = wsp.owner();
  if (owner && state.convs.some(e => e.id === conv.id && e.own === owner && !e.device)) return conv.id;
}

// Check at dispatch, including each continuation. Never reuse an earlier opt-in.
function chatBody(body, conv, mode) {
  const { sync_history, history_id, ...payload } = body;
  const id = !body.temp && !body.temporary && historyId(conv, mode);
  if (id) Object.assign(payload, { sync_history: true, history_id: id });
  return JSON.stringify(payload);
}

// Explicit project checks make one request per click.
async function reattach(conv, turn, controller, setAttempt, said = "rs.reconnecting") {
  const r = turn.resume;
  if (!r?.id) return null;
  const account = accountEmail(), owner = wsp.owner();
  const synced = !r.project && historyId(conv, turn.mode);
  const allowed = () => !controller.signal.aborted && accountEmail() === account &&
    (!synced || (wsp.owner() === owner && historyId(conv, turn.mode) === synced));
  let misses = 0;
  // A resumed stream skips workspace frames already delivered for this turn.
  document.dispatchEvent(new Event("bird:workspace"));
  streamNotice(turn, said);
  if (!r.tries && state.conv?.turns.includes(turn)) announce(t(said));
  try {
    // Only a new frame resets the backoff.
    for (const wait of r.project ? [0] : RESUME_WAITS.slice(r.tries || 0)) {
      await pause(wait, controller.signal);
      controller.signal.throwIfAborted();
      await backOnline(RESUME_OFFLINE_MS, controller.signal);
      if (!allowed() || navigator.onLine === false) return null;
      r.tries = (r.tries || 0) + 1;
      const a = linkedAbort(controller);
      setAttempt(a);
      try {
        const res = await fetch(`/api/chat/resume?turn=${encodeURIComponent(r.id)}&after=${r.n | 0}${r.project ? "&project=1&wait=1" : ""}`, {
          headers: { ...requestHeaders(), Accept: "text/event-stream" },
          signal: a.signal,
          cache: "no-store",
        });
        if (!allowed()) return null;
        if (res.status === 404) {
          // A different worker may see a missing turn before the account copy arrives.
          misses++;
          if (!r.project && r.tries < (synced ? RESUME_WAITS.length : 2)) continue;
          if (!synced) r.gone = true;
          else if (misses === RESUME_WAITS.length) r.tries = 0; // Manual resume only until the receipt expires.
          return null;
        }
        if (res.ok && res.body) return res;
      } catch {
        if (controller.signal.aborted) return null; // Stop
      }
    }
    return null;
  } finally {
    streamNotice(turn);
  }
}

function canResume(turn) {
  return (
    !!CU &&
    turn?.role === "assistant" &&
    ((turn.status === "error" && turn.error?.code === "dropped") || (turn.status === "done" && turn.resume?.project)) &&
    !!turn.resume?.id &&
    !turn.resume.gone &&
    Date.now() - (turn.resume.at || 0) < RESUME_MAX_AGE_MS
  );
}

// Preserve deliveries across a second interruption.
const replays = new WeakMap();
function keepReplay(turn, prior) {
  if ((prior.answer?.content?.length || 0) > (turn.answer?.content?.length || 0)) turn.answer = prior.answer;
  if (prior.files?.length > turn.files.length) turn.files = prior.files;
  if (prior.steps?.length > turn.steps.length) turn.steps = prior.steps;
  if (!turn.canvasMade && prior.canvasMade) turn.canvasMade = prior.canvasMade;
}

// A pending project has an owner-bound receipt. Follow that job once,
 // leaving the manual control available on a prolonged outage. Never POST here.
const projectFollows = new Set();
function followProject(conv) {
  const turn = conv?.turns?.at(-1), id = turn?.resume?.id;
  if (!id || !turn.resume.project || !canResume(turn) || turn.shared || !state.online ||
      turn.status !== "done" || projectFollows.has(id)) return;
  const owner = accountEmail();
  window.setTimeout(() => {
    if (state.conv !== conv || conv.turns.at(-1) !== turn || accountEmail() !== owner ||
        turn.status !== "done" || !state.online || state.busy || state.editing || !canResume(turn) ||
        turn.resume.id !== id || !turn.resume.project || projectFollows.has(id)) return;
    projectFollows.add(id);
    resumeTurn(turn, true);
  }, 1600);
}

// Follow a saved stream once, without sending a prompt or approval.
const followed = new Set();
function followAccountTurn(conv) {
  const turn = conv?.turns?.at(-1);
  if (turn?.resume?.project) return followProject(conv);
  if (!accountHistory || !wsp.historyOn() || !state.online || !canResume(turn) ||
      turn.mode !== "server" || activeMode() !== "server" || turn.resume.project || turn.shared ||
      running.has(conv.id) || followed.has(turn.resume.id) || wsp.keptHere(conv.id)) return;
  const owner = wsp.owner();
  Promise.all([engine(), healthSeen]).then(() => {
    if (state.conv !== conv || conv.turns.at(-1) !== turn || state.busy ||
        owner !== wsp.owner() || !wsp.historyOn() || !state.online || !canResume(turn) ||
        activeMode() !== "server" || followed.has(turn.resume.id)) return;
    followed.add(turn.resume.id);
    resumeTurn(turn, true);
  }, needEngine);
}

// Only a reload, never a new tab. A newer interrupted turn still takes
// priority. Typing, attaching or opening another chat cancels restoration.
let reloadTarget, reloadHint;
async function restoreAccountTurn() {
  const target = reloadTarget;
  if (!target || !wsp.historyOn()) return;
  reloadTarget = null;
  const ticket = selection;
  const available = () => ticket === selection && state.conv === target && state.view === "chat" && !state.busy &&
    !state.editing && !target.turns.length && !target.attachments.length && !pending.images.length &&
    !input().value && !location.hash && !pz.isTemp(target);
  if (!available()) return;
  const rows = state.convs.filter(e => e.own === wsp.owner() && !e.arch && !e.device);
  const last = rows[0], hint = reloadHint;
  reloadHint = null;
  const chosen = await selectedRow(rows, hint).catch(() => null);
  if (!available() || !last || (hint && !chosen)) return;
  if (last.updated && last.updated > (hint?.at || 0) && Date.now() - last.updated < RESUME_MAX_AGE_MS &&
      chosen !== last) {
    const turn = (await wsp.fetchBody(last.id))?.turns?.at(-1);
    if (available() && turn?.mode === "server" && turn.resume?.id && !turn.resume.gone &&
        (turn.resume.project ? turn.status === "done" : turn.error?.code === "dropped")) return openConv(last.id);
  }
  if (chosen && available()) {
    const loaded = await wsp.fetchBody(chosen.id);
    if (available() && wsp.historyOn() && wsp.owner() === chosen.own) {
      if (loaded) openConv(chosen.id);
      else toast(t("ws.load.failed"), "error");
    }
  }
}

// Replay in place, without a new generation.
function resumeTurn(turn, following = false) {
  const conv = state.conv;
  if (state.busy || !conv || conv.turns.at(-1) !== turn || !canResume(turn)) return;
  // Match edited originals after IndexedDB restores their bytes.
  const load = restoring.get(conv);
  if (load && turn.files?.some(f => !f.data && (f.wb || f.recoveredByRetry)))
    return load.then(() => resumeTurn(turn, following));
  const key = { id: turn.resume.id, at: turn.resume.at, n: 0, project: turn.resume.project };
  const partial = { ...turn };
  replays.set(turn, partial);
  const saved = Object.fromEntries(KEPT_ON_RESUME.filter(k => turn[k] !== undefined).map(k => [k, turn[k]]));
  const base = turn.resume.base;
  if (base && Number.isInteger(base.files) && base.files >= 0 && Number.isInteger(base.steps) && base.steps >= 0) {
    key.base = base;
    saved.steps = turn.steps.slice(0, base.steps);
    if (Number.isInteger(base.chars) && base.chars > 0 && turn.answer?.content?.length >= base.chars) {
      saved.text = saved.cont = turn.answer.content.slice(0, base.chars);
      saved.stepBase = base.steps;
    }
  }
  saved.files = kept.replayFiles(turn.files || [], key.base?.files);
  const beginReplay = () => {
    for (const k of Object.keys(turn)) delete turn[k];
    Object.assign(turn, newAssistantTurn(), saved, { resume: key });
    if (state.conv === conv) {
      renderChat();
      scrollToEnd(true);
    }
  };
  // Keep the text, steps and deliveries on screen until the GET succeeds.
  turn.resume = key;
  runTurn(turn, { reattach: true, beginReplay, following }, partial);
}

async function prepareTurn(conv, turn, extra, resend, headers, agent, model, repo) {
  await studioReady(conv);
  if (conv.project) await projects().catch(() => null);
  await prj?.ready(conv);
  const lastUser = conv.turns.filter((x) => x.role === "user").pop();
  const photo = lastUser?.scope?.kind === "photo";
  const target = photo ? null : MA.reviewFor(lastUser, lastUser?.content);
  let docs = photo ? [] : MA.turnDocs(conv, target, lastUser?.content);
  if (!photo && !target && conv.turns.some(t => Array.isArray(t.files) && t.files.some(f => /\.xls[xm]?$/i.test(f?.name))))
    docs = (await import("./workbook-core.js")).workbookDocs(conv, docs, lastUser);
  const inProject = !photo && prj ? prj.turnExtras(conv, docs, target, lastUser?.content) : { attachments: [], payload: {} };
  // Retrieve matching passages on this device.
  const inKb = !photo && (kb || conv.kb?.length || conv.project) ? await knowledge().then((m) => m.turnPayload(conv, !!resend), () => ({})) : {};
  // Distinguish new files from previous context.
  const brought = new Set((lastUser?.attachments || []).map((a) => a.name));
  const problem = MA.reviewError(target, conv, state, extra.images, false, lastUser?.content);
  const files = photo ? (await import("./image-edit.js")).editPayload(conv, lastUser, sentImages)
    : !problem && MA.madePayload(conv, turn, {
    target, docs: docs.concat(inProject.attachments), images: extra.images, health: state.health,
    canvas: lazy.mods.canvas, lastUser, resend, sent: (tn) => sentImages.get(tn) || [],
  });
  // The person's own file stays next to the versions Bird made from it, in the room the newer ones leave.
  if (files && !photo && !target)
    docs = MA.withOriginals(conv, docs, { health: state.health, images: extra.images, payload: files, others: inProject.attachments });
  if (!files) {
    const message = photo ? t("error.rate.file") : problem || t("error.attachment_too_long");
    turn.status = "error";
    turn.error = { code: "attachment_invalid", message };
    if (state.conv === conv) toast(message, "error");
    return;
  }
  const sentModel = (await import("./model-picker-data.js")).modelForRequest(model, state.health, headers["X-Bird-Mode"]);
  const sentRepo = photo || state.health?.bird_local ? {} : (await import("./repo-picker-data.js")).repoPayload({repo});
  const body = photo ? {
    ...files, lang: state.prefs.lang, conversation_id: conv.cid, temporary: !!pz.isTemp(conv),
    ...(sentModel ? { model: sentModel } : {}),
  } : {
    messages: apiMessages(!!resend, conv, files.canvas),
    ...convLangToSend(conv),
    conversation_id: conv.cid,
    // No server memo for a temporary chat.
    temporary: !!pz.isTemp(conv),
    tz: browserTz(),
    thinking: !!turn.thinking,
    reflexion: normalizeChoice(turn.reflexion || state.reflexion),
    ...(sentModel ? { model: sentModel } : {}),
    agent, // "off" for the resend of « Revenir au mode simple »
    ...(CU ? CU.scopePayload() : {}),
    ...(NT ? NT.payload(conv) : {}),
    ...(CU ? CU.runAskPayload() : {}),
    // Teams start directly unless the plan approval flow was requested.
    ...(agent !== "off"
      ? { agent_flow: store.get("bird.agentPlan") === "1" ? "plan" : "run" }
      : {}),
    lang: state.prefs.lang,
    attachments: docs.map(({ name, content, encoding, ocr, wb }) => ({
      name,
      content,
      encoding: encoding || "text",
      fresh: brought.has(name),
      ...(ocr && encoding === "base64" ? { ocr } : {}),
      // The server replays edits on the original workbook.
      ...(wb?.patches?.length ? { patches: wb.patches } : {}),
      ...selectionOf(lastUser, name),
    })).concat(inProject.attachments),
    ...inProject.payload,
    ...inKb,
    ...files,
    ...placePayload(),
    ...personalPayload(conv),
    ...memoryPayload(conv),
    ...studioPayload(conv, normalizeChoice(turn.reflexion || state.reflexion), inKb.knowledge),
    ...(await connectorsPayload().catch(() => ({}))),
    ...sentRepo,
    ...extra,
  };
  return { body, docs };
}

// Capture the model visible at Send before async preparation.
function displayedFactory() {
  const pill = $("md-button"), route = MP?.factory();
  return route && !document.hidden && state.view === "chat" && pill?.dataset.model === route &&
    pill.dataset.mode === "server" && !pill.hidden && pill.offsetWidth ? route : "";
}

// Continuations and approvals keep their original offer.
const turnOffers = new WeakMap();
const uploadRefs = new WeakMap(); // conversation -> upload references (chat-upload.js)
const UPLOAD_NOTICES = ["att.uploading", "att.paused"];
async function runTurn(turn, extra = {}, partial = null, displayedModel = displayedFactory()) {
  if (displayedModel) $("factory-held").hidden = true;
  const conv = state.conv, owner = accountEmail(), headers = requestHeaders();
  const repo = conv.repo;
  const agent = turn.agent || state.agent, model = state.prefs.hostedModel, originalModel = MP?.currentModel();
  if (!turnOffers.has(turn)) turnOffers.set(turn, MP?.offer());
  const offer = turnOffers.get(turn);
  if (state.late) state.late.abort();
  const controller = new AbortController();
  const following = !!extra.following;
  const beginReplay = extra.beginReplay;
  running.set(conv.id, { conv, turn, controller, following });
  syncBusy();
  renderSidebar(); // the row shows that an answer is being written
  let release;
  state.runDone = new Promise((resolve) => (release = resolve)); // awaited by « Revenir au mode simple »
  turn.status = "running";
  turn.error = null;
  // Reset the elapsed time after approvals and between slices.
  turn.started = turn.workFrom = Date.now();
  endThinking(turn);
  updateComposer();
  updateTurn(turn);
  followTurn = turn.id;
  scrolledDuring = false;
  let finished = false;
  let late = false;
  let events = null;
  const ticker = window.setInterval(tick, 1000);
  let stalled = false, posting = false, lastByte, lastFrame, attempt, watchdog;
  const sentCheckpoints = new Set();
  // A large file travels once per conversation: its reference stays in memory, never in the saved transcript.
  if (!uploadRefs.has(conv)) uploadRefs.set(conv, new Map());
  const uploaded = uploadRefs.get(conv);
  const sameAccess = (current = requestHeaders()) => !leavingAccount && owner === accountEmail() &&
    Object.keys({ ...headers, ...current }).every(k => k === "X-Bird-Lang" || headers[k] === current[k]);
  const pendingCheckpoint = () => turn.workNext || (!turn.crew?.done && turn.crew?.next);
  // Allow for uploads and closing, even with heartbeats.
  const budgetMs = ((Number(state.health?.limits?.max_seconds) || 300) + 45) * 1000;
  let due;
  const onVisible = () => {
    if (document.hidden) return;
    lastFrame = Date.now();
    // Let buffered data arrive before reconnecting a stale mobile stream.
    lastByte = !posting && turn.resume?.id ? Math.max(lastByte, lastFrame - STALL_MS + 4000) : lastFrame;
  };
  const watch = next => {
    attempt = next;
    lastByte = lastFrame = Date.now();
    if (watchdog) return;
    due = lastByte + budgetMs;
    document.addEventListener("visibilitychange", onVisible);
    watchdog = window.setInterval(() => {
      if (document.hidden || UPLOAD_NOTICES.includes(turn.ui?.streamNotice)) return;
      const now = Date.now();
      if ((!posting && now - lastByte > STALL_MS) || (now >= due && now - lastFrame > STALL_MS)) {
        stalled = true;
        attempt.abort();
      } else if (!finished && !turn.answer && !turn.ui?.streamNotice && turn.status === "running" && now - lastFrame >= 60000)
        streamNotice(turn, posting ? "rs.sending" : "rs.waiting");
    }, 5000);
  };
  async function segment({ body, docs }, continuing) {
    const reattachOnly = !body;
    let checkpoint = false, tailTimer;
    finished = late = stalled = false;
    // Validate the original choice against the live catalogue.
    const pinned = continuing && headers["X-Bird-Mode"] === "server" && MP && await import("./model-picker-data.js");
    controller.signal.throwIfAborted();
    const route = pinned ? pinned.factoryRoute(model, state.health, "server") : MP?.factory();
    const activeOffer = pinned ? pinned.cloudOffer(model, state.health, "server") : MP?.offer();
    const visible = pinned ? route : displayedFactory();
    const current = requestHeaders();
    if (!sameAccess(current)) {
      turn.status = "error";
      turn.error = { code: reattachOnly ? "dropped" : "stopped" };
      return;
    }
    const expected = body?.model || originalModel;
    const changed = pinned && (displayedModel !== route ||
      (expected && expected !== pinned.effectiveModel(model, state.health, "server")));
    if (!reattachOnly && (monthlyLimit() || changed || offer?.key !== activeOffer?.key ||
        (offer && (!offer.id || (body.model && body.model !== offer.id) || (route && (!displayedModel || displayedModel !== visible)))))) {
      turn.status = "error";
      turn.error = { code: "cloud_price_changed", message: t(monthlyLimit() ? "md.limit" : "md.check") };
      return;
    }
    const feature = body && applyPlan(body, planAccess(current["X-Bird-Mode"], state));
    if (feature) {
      turn.status = "error";
      turn.error = { code: "plan_restricted", feature, message: errorText("plan_restricted", t, "", feature) };
      refreshQuota();
      return;
    }
    attempt = linkedAbort(controller);
    // Large documents go first, by parts. Returns nothing once the turn carries the refusal.
    const transfer = async source => {
      if (!source.attachments?.some(a => a.encoding === "base64")) return source;
      const { uploadAttachments, UploadError } = await import("./chat-upload.js");
      try {
        const ready = await uploadAttachments(source, {
          limits: state.health?.limits, headers: current, signal: attempt.signal, allowed: sameAccess,
          progress: percent => {
            // Said once to a screen reader when the transfer starts; the line on screen follows the percentage.
            if (!turn.ui?.streamNotice && state.conv === conv) announce(t("att.uploading", { percent }));
            streamNotice(turn, "att.uploading", percent);
          },
          cache: uploaded,
          paused: seconds => seconds && streamNotice(turn, "att.paused", seconds),
        });
        controller.signal.throwIfAborted();
        if (!sameAccess()) throw new UploadError("stopped");
        return ready;
      } catch (error) {
        controller.signal.throwIfAborted();
        // The upload limit is not Bird's load: name the real cause and the wait.
        const raw = error instanceof UploadError ? error.code : "attachment_upload";
        const code = raw === "rate_limited" ? "attachment_busy" : raw;
        turn.status = "error";
        if (code === "quota_reached") {
          // Refused before the transfer, as /api/chat would.
          if (owner === accountEmail()) quotaRefused(error.detail, error.headers);
          turn.error = { code, message: httpMessage(429, error.detail) };
        } else turn.error = { code, message: errorText(code, t, turn.mode) };
      } finally {
        streamNotice(turn);
      }
    };
    const post = ready => fetch("/api/chat", {
      method: "POST",
      headers: { ...current, Accept: "text/event-stream",
        ...(offer?.version && current["X-Bird-Mode"] === "server" ? { "X-Bird-Price-Version": String(offer.version) } : {}),
        ...(displayedModel && displayedModel === visible && (!ready.model || ready.model === displayedModel)
          ? { "X-Bird-Displayed-Model": displayedModel } : {}) },
      body: chatBody(ready, conv, current["X-Bird-Mode"]),
      signal: attempt.signal,
    });
    const original = body;
    if (!reattachOnly) {
      body = await transfer(original);
      if (!body) return;
      const token = body.agent_slice || body.approved?.[0] || body.denied?.[0];
      if (token) sentCheckpoints.add(token);
      due = Date.now() + budgetMs;
      posting = true;
      watch(attempt);
    }
    let response = reattachOnly
      ? await reattach(conv, turn, controller, watch, "rs.picking")
      : await post(body);
    if (!reattachOnly && [410, 422].includes(response.status) && body.attachments?.some(a => a.upload_id)) {
      // A kept reference ended on the server (30 minutes, another session) or is unusable (422): the files travel once more.
      const why = (await response.clone().json().catch(() => null))?.detail;
      if (why?.code === "attachment_invalid" && (response.status === 410 || why.upload)) {
        uploaded.clear();
        body = await transfer(original);
        if (!body) return;
        due = Date.now() + budgetMs;
        response = await post(body);
      }
    }
    if (posting) {
      posting = false;
      due = Date.now() + budgetMs;
      lastByte = lastFrame = Date.now();
      streamNotice(turn);
    }
    if (!response) {
      controller.signal.throwIfAborted();
      turn.status = "error";
      turn.error = { code: "dropped", message: t(turn.resume?.gone ? "rs.gone" : "error.dropped") };
      return;
    }
    if (!response.ok || !response.body) {
      let detail = null;
      try {
        detail = (await response.json()).detail;
      } catch {
        /* not JSON */
      }
      const unpaired = detail?.code === "pair_locked";
      if (response.status === 409 && ["factory_notice_required", "cloud_price_changed"].includes(detail?.code)) {
        turn.status = "error";
        turn.error = { code: detail.code, message: t(detail.code === "cloud_price_changed" ? "md.check" : "error.factory_notice_required") };
        // Refresh without replay.
        const health = await checkHosted().catch(() => null);
        if (owner === accountEmail() && activeMode() === "server" && health?.modes?.server) {
          state.health = health;
          state.modelTrouble = null;
          if (detail.code === "cloud_price_changed" && health.cloud_usage?.percent === 100)
            turn.error.message = t("md.limit");
        }
        return;
      }
      if (response.status === 503 && detail?.code === "monthly_unavailable") {
        turn.status = "error";
        turn.error = { code: detail.code, message: t("md.unavailable"), continuing };
        return;
      }
      if (response.status === 403 && detail?.code === "plan_restricted") {
        if (owner === accountEmail() && detail.quota && current["X-Bird-Mode"] === "server" && !state.health?.bird_local) setQuota(detail.quota);
        turn.status = "error";
        turn.error = { code: "plan_restricted", feature: planFeature(detail.feature), message: httpMessage(403, detail) };
        return;
      }
      if (response.status === 429 && detail?.code === "monthly_limit_reached" && current["X-Bird-Mode"] === "server") {
        turn.status = "error";
        turn.error = { code:detail.code, message:t("md.limit"), continuing };
        setBalance({owner, value:detail.cloud_usage});
        if (owner === accountEmail() && !monthlyLimit())
          toast(turn.error.message, "info", { ms: 8000, action: upgradeAction() });
        return;
      }
      const quotaHit = response.status === 429 && detail?.code === "quota_reached";
      if (quotaHit && owner === accountEmail()) quotaRefused(detail, response.headers);
      turn.error = response.status === 429 && !unpaired && !quotaHit ? rateLimitError(detail, response) : {
        code: quotaHit ? "quota_reached" : detail?.code || `http_${response.status}`,
        message: httpMessage(response.status, detail),
        detail: [`HTTP ${response.status}`, detail?.message].filter(Boolean).join(" · "),
      };
      if (detail?.code === "confirm_invalid" && turn.confirm) {
        // An expired approval authorized nothing.
        delete turn.confirm.decision;
        for (const step of turn.steps || []) if (step.status === "running") step.status = "stopped";
      }
      turn.status = "error";
      return;
    }
    responseVersion(response);
    if (reattachOnly) beginReplay?.();
    if (!reattachOnly) {
      const liveId = response.headers.get("x-bird-turn");
      turn.resume = liveId ? { id: liveId, n: 0, at: Date.now() } : null;
      if (liveId && (turn.cont || turn.files.length || turn.steps.length)) turn.resume.base = {
        chars: turn.cont?.length || 0, steps: turn.steps.length, files: turn.files.filter(f => !f.nativeEdit).length,
      };
      if (liveId) {
        saveConv(conv);
        if (accountHistory && wsp.historyOn() && !pz.isTemp(conv)) {
          flushBodies();
          wsp.flushSaved();
        }
      }
    }
    watch(attempt);
    for (;;) {
      events = sseEvents(response.body.getReader(), () => (lastByte = Date.now()));
      try {
        for (;;) {
          const { value: event, done } = await events.next();
          if (done) break;
          // A worker can lose its local frames while an account copy remains readable.
          if (event.type === "error" && event.code === "turn_gone" && turn.resume?.id &&
              !turn.resume.project && historyId(conv, turn.mode)) {
            turn.resume.tries = 0;
            turn.status = "error";
            turn.error = { code: "dropped", message: t("error.dropped") };
            return;
          }
          if (typeof event.token === "string" && event.token &&
              (event.type === "work_continue" || (event.type === "agent_slice" && event.auto))) {
            checkpoint = true;
            // Bound the wait for trailing quota updates.
            tailTimer ??= window.setTimeout(() => attempt.abort(), 2500);
          }
          if ((event.type === "answer" || event.type === "confirm") && Array.isArray(event.files) && event.files.length) {
            const check = kept.indexDecks([...turn.files, ...event.files]);
            if (check) {
              await check;
              controller.signal.throwIfAborted();
            }
          }
          lastFrame = Date.now();
          streamNotice(turn);
          if (turn.resume) {
            if (turn.resume.tries && state.conv === conv && !["done", "error"].includes(event.type))
              announce(t("rs.resumed"));
            turn.resume.tries = 0;
            turn.resume.n++;
          }
          if (event.type === "done") {
            finished = true;
            break;
          }
          // A closing timeout cannot undo a signed handoff.
          if (checkpoint && event.type === "error" && event.code === "timeout" && pendingCheckpoint()) continue;
          if (event.type === "quota") {
            if (turn.mode === "server" && owner === accountEmail()) quotaEvent(event);
          } else if (event.type === "final") {
            // readLate handles remaining events.
            finished = true;
            if (event.atelier_pending === true) (turn.resume ||= {}).project = true;
            else if (turn.resume) turn.resume.project = false;
            if (typeof event.title_ticket === "string") turn.titleTicket = event.title_ticket;
            late = Array.isArray(event.pending) && event.pending.length > 0;
            if (late && event.pending.includes("suggestions") && turn.answer)
              FU.chipsWaiting.add(turn);
            break;
          } else if (partial?.canvasMade && event.type === "canvas" && event.aid === partial.canvasMade.aid &&
                     ["stream", "final"].includes(event.phase)) {
            // Keep the original version on replay.
            turn.canvasMade = partial.canvasMade;
            turn.canvasLive = partial.canvasLive;
            if (event.phase === "final") partial.canvasMade = null;
          } else
            handleEvent(
              turn,
              turn.mode === "local" ? localizeEvent(event) : event,
              conv,
              docs,
            );
        }
      } catch (error) {
        if (controller.signal.aborted || (!turn.resume && !checkpoint)) throw error;
      } finally {
        window.clearTimeout(tailTimer);
      }
      const token = pendingCheckpoint();
      if (checkpoint && token && turn.status === "running" && !turn.answer && !turn.resume?.project) {
        controller.signal.throwIfAborted();
        // Another tab may own the handoff. In this tab, reject cycles before consuming queued notes.
        if (following || sentCheckpoints.has(token)) {
          if (!following) {
            turn.resume = null;
            turn.workNext = "";
            if (turn.crew?.checkpoint === token) turn.crew.checkpoint = "";
          }
          turn.status = "error";
          // Resume fetches the one-use token again. Never save it.
          if (following && turn.workNext) {
            delete turn.workNext;
            turn.error = { code: "dropped", handoff: true };
          } else turn.error = { code: "dropped", message: t("error.dropped") };
          return;
        }
        turn.resume = null;
        return nextSegment(turn);
      }
      if (finished || controller.signal.aborted || !turn.resume || turn.resume.project) break;
      response = await reattach(conv, turn, controller, watch);
      if (!response) break;
      stalled = false;
      lastByte = Date.now();
    }
    if (!finished) controller.signal.throwIfAborted();
    if (finished && !turn.resume?.project) turn.resume = null;
    if (finished && turn.status === "running" && !turn.answer) {
      if (turn.crewPlan && ["pending", "editing"].includes(turn.crewPlan.status) && !turn.crew)
        turn.status = "plan";
    }
    if (!finished && turn.status === "running") {
      turn.status = "error";
      turn.error = { code: "dropped", message: turn.resume?.gone ? t("rs.gone") : t("error.dropped") };
    } else if (turn.status === "running")
      turn.status = turn.answer ? "done" : "error";
    if (turn.status === "error" && !turn.error)
      turn.error = { code: "dropped", message: t("error.dropped") };
  }
  try {
    const { resend, reattach: reattachOnly, ...rest } = extra;
    extra = reattachOnly ? {} : rest;
    if (!conv.cid) conv.cid = randomId();
    await lazy.load().catch(() => null);
    let prepared = reattachOnly ? { docs: MA.reviewDocs(conv.attachments) }
      : await prepareTurn(conv, turn, extra, resend, headers, agent, model, repo);
    if (!prepared) return;
    let continuing = false;
    for (;;) {
      const next = await segment(prepared, continuing);
      if (continuing && turn.error) turn.error.continuing = true;
      if (!next) break;
      controller.signal.throwIfAborted();
      if (!prepared.body) {
        prepared = await prepareTurn(conv, turn, {}, false, headers, agent, model, repo);
        if (!prepared) return;
      }
      const body = { ...prepared.body };
      for (const key of ["approved", "denied", "agent_plan", "agent_slice", "agent_notes", "work_steer", "fresh"])
        delete body[key];
      if (body.connectors) {
        const { connectors } = await connectorsPayload().catch(() => ({}));
        if (body.connectors.items && connectors?.items) {
          connectors.items = connectors.items.filter(x => body.connectors.items.some(old => old.id === x.id && old.url === x.url));
          body.connectors = connectors.items.length ? connectors : undefined;
        } else if (!connectors?.account || !body.connectors.account) delete body.connectors;
      }
      prepared.body = Object.assign(body, next);
      continuing = true;
    }
  } catch (error) {
    if (controller.signal.aborted) turn.status = "stopped";
    else if (posting && stalled) {
      // We have neither a turn id nor proof that the server did not start a write.
      turn.status = "error";
      turn.error = { code: "unconfirmed", message: t("error.unconfirmed") };
    } else if (stalled) {
      turn.status = "error";
      turn.error = { code: "dropped", message: t("error.dropped") };
    } else if (turn.mode === "local" && !finished && state.online) {
      turn.status = "error";
      turn.error = {
        code: "local_unreachable",
        message: t("local.down.title"),
      };
    } else {
      turn.status = "error";
      turn.error = {
        code: state.online ? "network" : "offline",
        message: finished
          ? String(error?.message || error)
          : t(state.online ? "error.dropped" : "toast.offline"),
      };
      if (!turn.text && !turn.steps.length)
        turn.error.message = t(
          state.online ? "error.network" : "toast.offline",
        );
    }
  } finally {
    window.clearInterval(ticker);
    if (turn.ui) {
      delete turn.ui.streamNotice;
      delete turn.ui.uploadPercent;
      delete turn.ui.vm;
    }
    const stopWatch = () => {
      window.clearInterval(watchdog);
      document.removeEventListener("visibilitychange", onVisible);
    };
    late = late && turn.status === "done";
    FU?.chipsLive.add(turn);
    if (late) readLate(turn, conv, events, controller, stopWatch);
    else {
      stopWatch();
      FU.chipsWaiting.delete(turn);
    }
    // Close interrupted teams.
    if (turn.status === "stopped" && turn.crew) turn.crew.checkpoint = ""; // Stop frees everything: no resume
    if (
      turn.crew &&
      !turn.crew.done &&
      !["confirm", "slice"].includes(turn.status)
    )
      AG.applyAgentEvent(turn, {
        type: "agent_done",
        ok: false,
        stopped: turn.status === "stopped",
        error: turn.status !== "stopped",
        dropped:
          turn.status === "error" &&
          ["dropped", "network", "offline"].includes(turn.error?.code),
        caveats: [],
      });
    if (running.get(conv.id)?.controller === controller)
      running.delete(conv.id);
    if (leavingAccount) { release(); return; }
    syncBusy();
    if (turn.wakeStart) endWake(turn);
    turn.live = null;
    syncTitle();
    if (!["confirm", "slice"].includes(turn.status))
      for (const step of turn.steps)
        if (step.status === "running") {
          if (turn.status === "stopped") turn.stoppedAt = step.tool; // named in the notice
          step.status = turn.status === "stopped" ? "stopped" : "error";
        }
    // Keep interrupted text as history for Continue.
    delete turn.redraft;
    endThinking(turn);
    delete turn.workFrom;
    lazy.mods.canvas?.finishCode(conv, turn);
    keepPartial(turn);
    if (partial) {
      if (turn.status === "error" || turn.status === "stopped") keepReplay(turn, partial);
      if (turn.status === "done" && !turn.resume) kept.finishReplay(turn.files);
      replays.delete(turn);
    }
    if (turn.cont) {
      delete turn.cont;
      delete turn.stepBase;
    }
    if (turn.status === "done" && !conv.titled) proposeTitle(conv, turn);
    if (!late) countUsage(turn, conv);
    const shown = state.conv === conv;
    if (shown)
      renderConversation();
    else if (turn.status === "done" && !unfinished(turn))
      toast(
        t("cx.live.done", { title: conv.title || t("side.untitled") }),
        "ok",
        {
          action: { label: t("deliv.show"), run: () => openConv(conv.id) },
        },
      );
    if (shown && turn.status === "stopped") announce(t("turn.stopped"));
    else if (shown && turn.status === "error" && turn.error) {
      // Never read out internal diagnostics.
      const shownText = document.querySelector(
        `[data-turn="${turn.id}"] .notice-text p`,
      )?.textContent;
      announce(shownText || turn.error.message || errorText(turn.error.code, t));
    }
    if (shown) {
      updateComposer();
      updateTop();
    }
    if (!following || turn.status !== "error") {
      saveConv(conv);
      if (accountHistory) wsp.flushSaved();
    } else {
      laterBodies.delete(conv.id);
      if (!state.online || (turn.resume?.tries && !turn.resume.gone)) followed.delete(turn.resume?.id);
      wsp.refreshNewer(conv.id);
    }
    adsAfter(turn, conv);
    afterTurn(turn);
    if (shown) turnNews(turn);
    if (shown && turn.resume?.project) followProject(conv);
    if (shown) scrolledDuring ? scrollToEnd(false) : followEnd(turn.id);
    if (turn.status === "done" && turn.crew?.done?.ok && !unfinished(turn)) notifyDone(turn);
    const sheet = document.querySelector("[data-confirm-deny]");
    if (turn.status === "confirm" && sheet) sheet.focus();
    release();
    // a next segment or an approval asked: the turn goes on (its state carries what the agent has not read yet)
    if (turn.status !== "confirm") endSteers(conv, turn);
    afterTurnQueue(conv, turn); // the messages written meanwhile: the next one goes, or the queue pauses
  }
}

/** Return the message and its files to the original composer when dispatch was refused. */
function restoreRefusedDraft(conv, turn, content, images, docs, queued) {
  if (turn.error?.continuing || !["quota_reached", "monthly_limit_reached", "monthly_unavailable", "plan_restricted", "factory_notice_required", "cloud_price_changed", "attachment_upload", "attachment_total", "attachment_busy"].includes(turn.error?.code)) return;
  const n = conv.turns.length;
  const user = conv.turns[n - 2];
  if (conv.turns[n - 1] !== turn || user?.role !== "user") return;
  if (queued) {
    const rest = CU.Q.queueOf(conv);
    if (rest.length >= CU.Q.MAX_QUEUE) return;
    conv.turns.splice(n - 2, 2);
    for (const a of docs) if (conv.attachments.includes(a)) a.queued = queued.id;
    conv.queue = [queued, ...rest];
    conv.queuePaused = true;
    saveConv(conv);
    if (state.conv === conv) {
      renderChat();
      renderQueue();
    }
    return;
  }
  // Restore refused input only into its original empty composer.
  if (state.conv !== conv || user.scope || input().value || pending.images.length || readingFiles() || conv.quotes?.length ||
      state.editing || conv.attachments.some(a => !a.sent && !docs.includes(a))) return;
  conv.turns.splice(n - 2, 2);
  for (const a of docs) a.sent = false;
  input().value = content;
  setDraft(conv, content);
  pending.images = images;
  conv.quotes = user.quotes || [];
  autosize();
  renderChat();
  updateComposer();
  saveConv(conv);
  if (["monthly_unavailable", "cloud_price_changed"].includes(turn.error.code)) toast(turn.error.message, "info", { ms: 9000 });
  if (["attachment_upload", "attachment_total", "attachment_busy"].includes(turn.error.code)) toast(turn.error.message, "error", { ms: 9000 });
  if (turn.error.code === "factory_notice_required") {
    if (MP?.factory()) $("factory-held").hidden = false;
    else toast(turn.error.message, "info", { ms: 9000 });
  }
  if (turn.error.code === "plan_restricted" && !planHold(images.length || docs.length))
    toast(turn.error.message, "error", { ms: 8000, action: upgradeAction() });
  return true;
}

let sendWaits = null; // the message waiting for the conversation's modules: the last one asked
function checkBalance() {
  document.dispatchEvent(new Event("bird:usage"));
  return recheckModel({background:true});
}
// Return a selection only from this conversation and the requested workbook.
function openSheetSelection(conv, panel = null) {
  const d = panel ? { any: true } : {}; // from the workbook's own panel: full screen too, for that file only
  document.dispatchEvent(new CustomEvent("bird:selection-request", { detail: d }));
  const sc = d.scope;
  if (state.conv !== conv || !sc || (!d.workbookSource && !(conv.attachments || []).some((a) => a.name === sc.name && !a.lost))) return null;
  if (panel && sc.name !== panel.name) return null;
  return Object.keys(selectionOf({ sel: sc }, sc.name)).length ? sc : null;
}

function send(text, opts = {}, displayedModel = displayedFactory(), offer = MP?.offer()) {
  if (switchingChat) return announce(t("ws.loading"));
  if (!opts.scope && !opts.queued && document.querySelector(".dr[data-modified]")) {
    return toast(state.prefs.lang === "en" ? "Save your document first so Bird can use your changes." :
      "Enregistrez d’abord le document pour que Bird voie vos modifications.");
  }
  // Hold only the last send while loading. Read the draft again when ready.
  if (!T || !startupReady || sendWaits) {
    const first = !sendWaits;
    sendWaits = { text, opts, displayedModel, offer, typed: text === input().value, conv: state.conv, repo: state.conv?.repo?.id, owner: accountEmail(), mode: activeMode(), cold: !state.health };
    if (first)
      Promise.all([engine(), healthSeen]).then(
        () => {
          const w = sendWaits;
          sendWaits = null;
          // On a cold start the mode is provisional until the server answers.
          const demo = w.cold && w.mode === "server" && isDemo() && !state.health?.modes?.server;
          if (leavingAccount || !state.health || w.conv !== state.conv || w.repo !== state.conv?.repo?.id ||
              w.owner !== accountEmail() || (!demo && w.mode !== activeMode()) || (w.typed && w.text !== input().value)) return;
          send(w.text, w.opts, w.displayedModel, w.offer);
        },
        () => ((sendWaits = null), needEngine()),
      );
    return;
  }
  if (offerMissing()) return recheckModel();
  if (monthlyLimit()) {
    toast(t("md.limit"), "info");
    return checkBalance();
  }
  if (activeMode() === "server" && (state.health?.cloud_usage || state.health?.monthly_tracking) && !MP)
    return toast(t("error.factory_notice_required"), "info");
  if (offer?.key !== MP?.offer()?.key || (offer && !offer.id)) {
    toast(t("md.check"), "info");
    if (offer && !offer.id && !MP.pickerFrom()) MP.toggleModelPicker();
    return;
  }
  // a turn asked from a workbook's Bird panel (sheet-assist.js): the message box and its images stay as they are
  const panel = opts.scope && typeof opts.scope === "object" ? opts.scope : null;
  const review = panel ? null : MA.reviewFor(state.conv, text);
  if (review) {
    const problem = MA.reviewError(review, state.conv, state, readyImages(), state.busy || state.editing || opts.queued || opts.resumed, text);
    if (problem) return toast(problem, "error");
  }
  // written while Bird answers: the message waits in the queue above the box (chatux.js), sent once the answer ends
  if (state.busy && !panel && !opts.queued && String(text ?? "").trim() && enqueueMessage(text, offer?.key || displayedModel)) return;
  // Queued messages leave the current draft and its attachments alone.
  const scope = panel || (opts.queued ? { kind: "queued" } : null);
  const images = scope ? [] : readyImages();
  let content = String(text ?? "").trim();
  if (!content && images.length) content = t("att.img.default");
  // A file alone is a request too: ask for its content, in the reader's language.
  else if (!content && !scope && !state.busy && state.conv.attachments.some((a) => !a.sent && !a.lost))
    content = t("att.doc.default");
  if (
    !content ||
    state.busy ||
    pendingConfirm() ||
    !state.online ||
    (scope?.kind !== "photo" && (readingFiles() || (state.conv.attachments || []).some((a) => a.lost)))
  )
    return;
  // the day's quota is used up: nothing is sent, the message and its files stay in the box (quota.js)
  if (modelState() === "off") return announce(t("composer.send.off"));
  if (hostedDown()) return announce(t("status.draft"));
  if (!scope) {
    const blocked = planHold(images.length || state.conv.attachments.some(a => !a.sent && !a.lost));
    if (blocked) {
      announce(blocked);
      return refreshQuota();
    }
  }
  if (activeMode() === "server" && quotaStop()) return quotaNudge();
  // a newer deployment is known: a typed message goes right after a reload, with the code that knows its tools
  if (!accountHistory && scope?.kind !== "photo" && !review && state.stale && upd && !opts.resumed && text === input().value && !images.length &&
      upd.beforeSend(content, state.conv.turns.length ? state.conv.id : ""))
    return;
  const conv = state.conv;
  if (state.waitTurn) stopWaiting(false);
  const edited = !!state.editing && !scope;
  const prev = conv.turns[conv.turns.length - 1];
  if (prev?.status === "plan" && prev.crewPlan) {
    prev.crewPlan.status = "declined"; // a new message instead of « Lancer »: the plan is set aside
    prev.status = "done";
    prev.crewNote = t("agent.plan.declined");
  }
  if (edited) {
    while (
      conv.turns.length &&
      conv.turns[conv.turns.length - 1].role !== "user"
    )
      conv.turns.pop();
    conv.turns.pop();
    state.editing = false;
  }
  if (!conv.turns.length) conv.title = autoTitle(content);
  const turn = newAssistantTurn();
  if (opts.agent) turn.agent = opts.agent; // « Envoyer en mode simple »
  // A panel must leave pending files and quotes in the composer.
  const newDocs = scope ? [] : conv.attachments.filter((a) => !a.sent && !a.lost);
  // A queued message brings the files that were attached when it was written, and only those.
  if (opts.queued) newDocs.push(...queuedDocs(conv, opts.queued.id));
  // An explicit range or image overrides the sheet selection.
  const sheetSel = scope?.range || scope?.kind === "photo" ? null : openSheetSelection(conv, scope);
  const quotes = scope ? [] : (conv.quotes || []).slice(); // « Citer un passage »: shown apart, sent delimited (withQuotes)
  const followUp = !scope && !edited && !review && !sheetSel && !quotes.length && !images.length && !newDocs.length &&
    state.health?.tools?.includes("generate_image") && activeMode() === "server" &&
    MA.photoFollowUp(conv, content, sentImages, state.prefs.lang);
  if (followUp?.lost) return reattachPhoto(conv, conv.turns.at(-2), content);
  if (followUp?.error) return toast(followUp.error, "info");
  if (!scope) conv.quotes = [];
  conv.turns.push(
    {
      role: "user",
      id: uid("u"),
      content,
      ...(quotes.length ? { quotes } : {}),
      ...(panel || followUp?.scope ? { scope: panel || followUp.scope } : {}),
      ...(sheetSel ? { sel: sheetSel } : {}),
      attachments: newDocs.map(({ name, size, encoding, content: c }) => ({
        name,
        size: size || (c ? c.length : 0),
        encoding: encoding || "text",
      })),
      images: images.map(({ name, w, h: hh, sent, thumb, view }) => ({
        name,
        w,
        h: hh,
        sent,
        thumb,
        view,
      })),
    },
    turn,
  );
  if (opts.fromEdit) T.endEdit(opts.fromEdit);
  for (const a of newDocs) {
    a.sent = true;
    delete a.queued;
  }
  keepThumbs(conv, conv.turns[conv.turns.length - 2]);
  saveConv(conv); // Save the question before the answer starts.
  const payload = images.map(({ name, url }) => ({ name, url }));
  sentImages.set(conv.turns[conv.turns.length - 2], payload);
  if (review) MA.bindReview(conv.turns.at(-2), review);
  if (!scope) {
    pending.images = [];
    input().value = "";
    setDraft(conv, "");
    renderQuotes();
    MA.bindReview(conv, null);
    autosize();
  }
  renderChat();
  scrollToEnd(true);
  announce(t("live.sent"));
  if (!scope) afterSend(); // the panel keeps the focus in its own input
  // Open only the unambiguous original requested by the spreadsheet shortcut.
  if (!scope && !sheetSel && [t("qa.sheet.doc"), t("qa.sheet.tpl")].includes(content)) {
    const books = (newDocs.some((a) => qa.SHEET_FILE.test(a.name)) ? newDocs : conv.attachments)
      .filter((a) => !a.lost && a.content && /\.(xlsx|xlsm|xls|csv|tsv)$/i.test(a.name));
    if (books.length === 1) import("./workbook.js").then((m) => {
      if (state.conv === conv && state.view === "chat" && conv.turns.at(-1) === turn && conv.attachments.includes(books[0]))
        return m.openViewer(books[0].name);
    }).catch(() => { if (state.conv === conv) toast(t("files.lost"), "error"); });
  }
  // Show the queued message on an open wake sheet.
  if (turn.mode === "server" && modelState() === "waking" && wakingShown()) openWaking({ queued: true });
  const owner = accountEmail();
  runTurn(turn, payload.length ? { images: payload } : {}, null, displayedModel).then(() => {
    if (!edited && (!scope || opts.queued) && owner === accountEmail() &&
        restoreRefusedDraft(conv, turn, content, images, newDocs, opts.queued) && review)
      MA.bindReview(conv, review);
  });
}

// Keep replacements off the old turn and the composer.
function reattachPhoto(conv, user, prompt = "") {
  const sent = sentImages, tail = conv.turns.at(-1), back = document.activeElement, owner = accountEmail();
  const editor = () => document.querySelector(".cx-edit-input");
  const field = editor();
  const current = () => state.conv === conv && state.view === "chat" && sent === sentImages &&
    owner === accountEmail() && conv.turns.includes(user) && conv.turns.at(-1) === tail && !user.hidden && !user.shared &&
    field === editor() && (!field || field.value.trim() === prompt);
  if (!current()) return;
  const run = () => {
    if (!current()) return;
    const pick = h("input", { type: "file", accept: "image/*", hidden: true });
    const done = () => {
      pick.remove();
      if (current() && back?.isConnected) back.focus({ preventScroll: true });
    };
    pick.oncancel = done;
    pick.onchange = async () => {
      const file = pick.files[0];
      done();
      if (!file || !current()) return;
      if (!isImageFile(file)) return toast(t("att.img.unreadable"), "error");
      const photo = await addImage(file, null, true).catch(() => {
        if (current()) toast(t("att.img.unreadable"), "error");
      });
      if (!photo || !current()) return;
      const upload = { kind: "photo", name: photo.name, index: 0 };
      sent.set(upload, [photo]);
      editPhoto({ upload, back, fromEdit: user, prompt: prompt.replace(/^(?:Retouche cette image|Edit this image)\. /, "") }, current);
    };
    document.body.append(pick);
    pick.click();
  };
  const lang = state.prefs.lang;
  const el = toast(MA.attachOriginal(lang), "info", { key: "photo", ms: 15000,
    action: { label: lang === "en" ? "Attach\u00a0image" : "Joindre\u00a0l’image", run } });
  if (back?.matches(":focus-visible")) el.querySelector("button").focus({ preventScroll: true });
}

function editPhoto(detail, current = () => true) {
  if (detail.turn && !sentImages.get(detail.turn)?.[detail.index])
    return reattachPhoto(state.conv, detail.turn);
  import("./image-edit.js").then(m => current() && m.openEdit(detail, sentImages, (text, scope) => {
    if (!current()) return false;
    const n = state.conv.turns.length;
    send(text, { scope, agent: "auto", fromEdit: detail.fromEdit });
    return state.conv.turns.length > n;
  })).catch(() => toast(t("error.network"), "error"));
}
let sentImages = new WeakMap(); // user turn or one-off scope -> originals

function againFor(user) {
  const imgs = (user && sentImages.get(user)) || [];
  if ((user?.images || []).length && imgs.length) {
    user.sent = undefined; // the images are still here: read them again
    return { images: imgs };
  }
  return user?.sent ? { resend: true } : {};
}

function missingOriginals(conv, user) {
  if (user.scope?.kind === "photo") return !MA.photoSource(conv, user.scope, sentImages, user);
  if ((user.images?.length || 0) > (sentImages.get(user)?.length || 0)) return true;
  return user.attachments?.some(({ name }) => !conv.attachments.some(a => a.name === name && !a.lost && a.content));
}

// A direct upload has no photo scope. Never replay a retouch from a thumbnail or transcript.
function photoRequest(user, prompt = user.content) {
  return user.scope?.kind === "photo" || (!user.scope && !user.shared && !user.hidden &&
    user.images?.length === 1 && !user.attachments?.length && !user.quotes?.length &&
    state.health?.tools?.includes("generate_image") && MA.editIntent(prompt, false, true));
}

function requestFiles(conv, user, prompt = user.content) {
  if (photoRequest(user, prompt)) return reattachPhoto(conv, user, prompt);
  if (!input().value && !state.editing) {
    input().value = user.content;
    setDraft(conv, user.content);
    autosize();
    updateComposer();
  }
  input().focus();
  toast(t("error.rate.file"), "info");
}

// Branch an answer and keep the original in its version picker.
function regenerate(at, intent = "retry") {
  if (state.busy) return;
  const conv = state.conv;
  const turns = conv.turns;
  const i = Number.isInteger(at) ? at : turns.length - 1;
  if (turns[i]?.role !== "assistant" || turns[i - 1]?.role !== "user") return;
  const dropped = turns[i], user = turns[i - 1];
  const failed = dropped.status === "error";
  if (dropped.error?.code === "rate_limited" && dropped.error.retryAt > Date.now()) return;
  if ((failed || photoRequest(user)) && missingOriginals(conv, user)) return requestFiles(conv, user);
  if (state.waitTurn) stopWaiting(false);
  const turn = newAssistantTurn();
  // Record redo intent and the size used for comparison.
  const r = redoOf(intent);
  const prevText = dropped.answer?.content || "";
  if (r.reflexion) {
    turn.reflexion = r.reflexion;
    turn.thinking = thinks(r.reflexion);
  }
  // Failed answers inherit the last length target.
  const sized = r.redo === "shorter" || r.redo === "longer";
  const fromWords = sized ? (prevText ? wordCount(prevText) : dropped.redo?.key === r.key ? dropped.redo.from : 0) || null : null;
  if (r.key !== "retry") turn.redo = { key: r.key, from: fromWords };
  const asked = redoBody(r.key, prevText);
  if (sized && fromWords) asked.redo_words = Math.min(20000, fromWords);
  fork(turns, i, [turn]);
  lazy.mods.canvas?.followBranch(conv, dropped); // its deck or document edit starts again from the same version
  if ($("scroll").contains(document.activeElement)) keepFocus(); // the Regenerate button is about to be redrawn
  renderChat();
  scrollToEnd(true);
  announce(r.key === "retry" ? t(failed ? "cx.retry.note" : "toast.regenerated") : t("am.redo.asked", { what: t(`am.redo.${r.key}`) }));
  runTurn(turn, { ...againFor(user), fresh: true, ...asked });
}

function joinCont(before, next) {
  return !before || /\s$/.test(before) || /^[\s.,;:!?)\]»]/.test(next)
    ? ""
    : " ";
}

// Continue in place.
function continueAnswer(turn) {
  const conv = state.conv;
  const turns = conv.turns;
  if (
    state.busy ||
    turns[turns.length - 1] !== turn ||
    !turn.answer?.content ||
    !state.online
  )
    return;
  const partial = turn.answer.content;
  const messages = [
    ...apiMessages(true), // up to the question (its exact text)
    { role: "assistant", content: partial, interrupted: true },
    { role: "user", content: t("cx.continue.prompt") },
  ];
  turn.resume = null; // Never attach a new continuation to the previous request.
  turn.cont = partial;
  turn.text = partial;
  turn.answer = null;
  turn.stepBase = turn.steps.length;
  turn.counted = false;
  keepFocus();
  delete turn.copied; // continued in this branch: what it spends now counts here
  runTurn(turn, { messages });
}

// Show version j of turn i.
function showVersion(i, j) {
  if (state.busy) return;
  const turns = state.conv.turns;
  if (!switchVersion(turns, i, j)) return;
  lazy.mods.canvas?.followBranch(state.conv); // the deliverable shows the version this branch ended on
  const g = turns[i].alts;
  renderChat();
  saveConv();
  updateComposer();
  announce(t("cx.ver.shown", { at: g.at + 1, n: g.list.length }));
  const at = document.querySelectorAll("#conversation > .turn")[i];
  at?.querySelector(
    `[data-act="${j < g.list.length - 1 ? "ver-prev" : "ver-next"}"]:not(:disabled), [data-act^="ver-"]:not(:disabled)`,
  )?.focus({ preventScroll: true });
}

// — helpers that need no model

// The notice and the step details share one request, even after changing chats.
const retries = new Set();
const retryId = (turn, step) => JSON.stringify([state.conv?.id, turn.id, step.index]);
async function retryStep(turn, step) {
  const id = retryId(turn, step);
  if (retries.has(id) || step.status !== "error") return;
  retries.add(id);
  try {
    updateTurn(turn);
    await retryFile(turn, step);
  } finally {
    retries.delete(id);
    const visible = state.conv?.turns.find(t => t.id === turn.id);
    if (visible && retryId(visible, step) === id) updateTurn(visible);
  }
}

// Retry with the same generator and no model call.
async function retryFile(turn, step) {
  const conv = state.conv, owner = accountEmail();
  const { index, tool } = step, args = JSON.stringify(step.arguments || {});
  // Only self-hosted users can inspect raw tool errors.
  const failed = (current, retry, raw) => {
    retry.retryFailed = current.mode === "user" ? String(raw || "").slice(0, 400) : "";
    retry.retryFailedOnce = true;
    toast(t("retry.failed"), "error");
  };
  let response;
  try {
    response = await fetch("/api/tool", {
      method: "POST",
      headers: requestHeaders(),
      body: JSON.stringify({
        tool,
        arguments: step.arguments || {},
        lang: conv.lang || state.prefs.lang,
      }),
    });
  } catch {
    if (state.conv === conv && owner === accountEmail()) toast(t(state.online ? "error.network" : "toast.offline"), "error");
    return;
  }
  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }
  // Resolve the latest copy. Never restore a deleted chat.
  if (owner !== accountEmail()) return;
  const open = state.conv?.id === conv.id;
  if (!open && !state.convs.some(c => c.id === conv.id && !c.remote)) return;
  const target = open ? state.conv : running.get(conv.id)?.conv || loadConv(conv.id);
  // Regeneration may have moved this answer into an inactive version.
  function original(list) {
    for (const t of list || []) {
      if (t === turn || (turn.id && t.id === turn.id)) return t;
      for (const tail of t.alts?.list || []) {
        const found = tail && original(tail);
        if (found) return found;
      }
    }
  }
  const current = original(target?.turns);
  if (!current || current.shared) return;
  const shown = open && target.turns.includes(current);
  const retry = current?.steps?.find(s => Number.isInteger(index) ? s.index === index : s === step);
  if (retry?.status !== "error" || retry.tool !== tool || JSON.stringify(retry.arguments || {}) !== args) return;
  const files = Array.isArray(data?.files)
    ? data.files.filter(f => f?.name && !f.error && typeof f.data === "string" && f.data) : [];
  if (!response.ok || !data?.ok || !files.length) {
    if (shown) return response.ok ? failed(current, retry, data?.error) : toast(httpMessage(response.status, data?.detail), "error");
    return;
  }
  addGenerated(target, current, files.map(file => ({ ...file, recoveredByRetry: true })));
  retry.retried = true;
  retry.status = "done";
  retry.summary = t("retry.done");
  T.recovered(current, tool);
  saveConv(target);
  if (shown) {
    refreshDeliverables(target);
    toast(t("retry.done"), "ok");
  }
}

/** A chart's data as an .xlsx, made by the existing make_sheet generator on the server (no model call). */
async function chartXlsx(turn, spec) {
  try {
    const response = await fetch("/api/tool", {
      method: "POST",
      headers: requestHeaders(),
      body: JSON.stringify({
        tool: "make_sheet",
        arguments: {
          title: String(spec.title || "Graphique").slice(0, 120),
          columns: spec.columns,
          rows: spec.rows,
        },
        // Only chart exports add a native chart alongside the table.
        chart: spec.type
          ? {
              type: spec.type,
              title: spec.title,
              horizontal: spec.horizontal === true,
              colors: spec.colors || {},
            }
          : null,
        lang: state.conv?.lang || state.prefs.lang,
      }),
    });
    const data = await response.json();
    if (!response.ok)
      throw new Error(httpMessage(response.status, data?.detail));
    const file = (data.files || [])[0];
    if (!data.ok || !file?.data) return toast(t("chart.xlsx.error"), "error");
    download(
      file.name,
      file.mime,
      new Blob([b64ToBytes(file.data)], { type: file.mime }),
    );
  } catch {
    toast(t("chart.xlsx.error"), "error");
  }
}

/** Any answer as a Word document (made on the server from its Markdown) or as a Markdown file (here). */
async function exportAnswer(turn, format) {
  const content = String(turn.answer?.content || "");
  const userTurn = state.conv.turns[state.conv.turns.indexOf(turn) - 1];
  const title = (state.conv.title || userTurn?.content || "Bird").slice(0, 80);
  const base =
    title
      .normalize("NFKD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/[^A-Za-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, 50) || "bird";
  if (format === "md")
    return download(
      `${base}.md`,
      "text/markdown",
      new Blob([content], { type: "text/markdown" }),
    );
  try {
    const response = await fetch("/api/export", {
      method: "POST",
      headers: requestHeaders(),
      body: JSON.stringify({ format: "docx", title, content }),
    });
    if (!response.ok) {
      let detail = null;
      try {
        detail = (await response.json()).detail;
      } catch {
        /* not JSON */
      }
      throw new Error(httpMessage(response.status, detail));
    }
    const mime =
      "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
    download(
      `${base}.docx`,
      mime,
      new Blob([await response.arrayBuffer()], { type: mime }),
    );
    toast(t("export.done"), "ok");
  } catch (error) {
    toast(
      t("export.failed", { error: String(error?.message || error) }),
      "error",
    );
  }
}

/** « Modifier » on the last question (shortcut): it opens in place, like any other. */
function editLast() {
  if (state.busy) return;
  const last = [...(state.conv?.turns || [])].reverse().find((x) => x.role === "user" && !x.hidden);
  if (last) T?.editUser(last);
}

const offlineNotice = () => toast(t("toast.offline"), "error", { key: "network" });

// Return false to keep the editor and both drafts open.
function editSend(i, text) {
  const conv = state.conv;
  const turns = conv.turns;
  const old = turns[i];
  if (state.busy || old?.role !== "user") return renderChat();
  if (!state.online) {
    offlineNotice();
    return false;
  }
  if (photoRequest(old, text) && missingOriginals(conv, old)) {
    requestFiles(conv, old, text);
    return false;
  }
  // Preserve quotes, transcripts and file notes.
  const quotes = (old.quotes || []).filter(Boolean);
  const lang = conv.lang || state.prefs.lang;
  const before = withQuotes(old.content, quotes, lang);
  const sent =
    old.sent && old.sent.startsWith(before)
      ? withQuotes(text, quotes, lang) + old.sent.slice(before.length)
      : undefined;
  const user = {
    role: "user",
    id: uid("u"),
    content: text,
    ...(old.scope?.kind === "photo" ? { scope: old.scope } : {}),
    attachments: (old.attachments || []).map((a) => ({ ...a })),
    images: (old.images || []).map((img) => ({ ...img })),
    ...(quotes.length ? { quotes: quotes.slice() } : {}),
    ...(sent ? { sent } : {}),
  };
  const imgs = sentImages.get(old);
  if (imgs) sentImages.set(user, imgs);
  MA.bindReview(user, MA.reviewFor(old, text));
  const turn = newAssistantTurn();
  fork(turns, i, [user, turn]);
  lazy.mods.canvas?.followBranch(conv);
  keepThumbs(conv, user);
  // Refresh automatically generated titles only.
  if (i === 0 && !userTitled(conv, old)) {
    conv.title = autoTitle(text);
    conv.titled = false;
    delete conv.proposed;
  }
  saveConv(conv);
  renderChat();
  scrollToEnd(true);
  announce(t("live.sent"));
  afterSend();
  runTurn(turn, againFor(user));
}

/** After a send: the keyboard user stays in the composer; a phone closes its keyboard so the answer has the screen
 * (SYS-05: with it open, about 190 px were left for the answer at 360 px). */
function afterSend() {
  if (window.matchMedia?.("(pointer: coarse)").matches) {
    if (document.activeElement instanceof HTMLElement)
      document.activeElement.blur();
  } else input().focus();
}

/** While a question is edited in place, the composer below waits (TURN-12): two live text boxes invited typing in
 * the wrong one. It says where the edit is, and comes back as it was. */
function composerWaits(on) {
  const form = $("composer");
  if (form.inert === on) return;
  form.inert = on;
  form.classList.toggle("is-waiting", on);
  if (on) input().placeholder = t("composer.editing.above");
  else syncPlaceholder();
}

function answerConfirm(turn, allow, { refine = false } = {}) {
  if (state.busy || turn.status !== "confirm" || !turn.confirm) return;
  const token = turn.confirm.token;
  turn.confirm.decision = allow;
  turn.confirm.token = null; // one use: the server continues the paused run from this token
  const el = input();
  el.focus(); // whatever was typed meanwhile stays in the composer
  if (refine) {
    el.setSelectionRange(el.value.length, el.value.length);
    announce(t("confirm.refine.next"));
  }
  const steers = CU ? CU.Q.carrySteers(turn) : []; // what the agent has not read yet rides with the answer
  const answer = allow ? { approved: [token] } : { denied: [token] };
  runTurn(turn, steers.length ? { ...answer, work_steer: steers } : answer);
}

/** Keep the keyboard user's place when the button they pressed disappears (Stop, Regenerate). On a touch
 * screen the focus is left alone: moving it would pop the keyboard up. */
function keepFocus() {
  if (window.matchMedia?.("(pointer: fine)").matches)
    input().focus({ preventScroll: true });
}

/** « Revenir au mode simple »: stop the team, then send the same request again with Mode Agent off, for this
 * request only (the composer setting is unchanged). */
async function agentOff(turn) {
  const conv = state.conv;
  if (conv.turns[conv.turns.length - 1] !== turn) return;
  const done = state.runDone;
  stop();
  await done;
  if (
    state.conv !== conv ||
    conv.turns[conv.turns.length - 1] !== turn ||
    state.busy
  )
    return;
  const fresh = newAssistantTurn();
  fresh.agent = "off";
  conv.turns[conv.turns.length - 1] = fresh;
  renderChat();
  keepFocus(); // the button pressed is gone with the team: the keyboard user lands in the composer, not on <body>
  scrollToEnd(true);
  runTurn(fresh, againFor(conv.turns[conv.turns.length - 2]));
}

// — Mode Agent, wave 2: plan, notes, slices

document.addEventListener("visibilitychange", () => {
  if (!document.hidden && teamDone) {
    teamDone = false;
    syncTitle();
  }
});

/** The plan cards counting down (Auto, high confidence): the text is updated in place, the team starts at 0. */
function armPlanTimer() {
  if (planTimer) return;
  planTimer = window.setInterval(() => {
    const turn = state.conv?.turns?.[state.conv.turns.length - 1];
    const cp = turn?.crewPlan;
    if (
      !cp ||
      turn.status !== "plan" ||
      cp.status !== "pending" ||
      !turn.ui?.planArmed
    ) {
      window.clearInterval(planTimer);
      planTimer = 0;
      return;
    }
    const left = document.querySelector(
      `[data-turn="${turn.id}"] [data-plan-count]`,
    );
    if (left) left.textContent = AG.countdownText(cp);
    if (Date.now() >= cp.deadline) {
      window.clearInterval(planTimer);
      planTimer = 0;
      launchPlan(turn);
    }
  }, 250);
}

/** « Lancer »: the signed plan and the typed fields the user changed (the server validates each one again). */
function launchPlan(turn) {
  const cp = turn.crewPlan;
  if (state.busy || turn.status !== "plan" || !cp || !cp.token) return;
  cp.status = "launched";
  turn.ui.planArmed = false;
  const edits = {};
  for (const k of [
    "audience",
    "length",
    "n_slides",
    "sections",
    "prefer",
    "exclude",
    "focus",
  ])
    if (cp.edits[k] !== undefined) edits[k] = cp.edits[k];
  cp.plan = { ...cp.plan, ...edits };
  const token = cp.token;
  cp.token = null; // one use
  keepFocus(); // the card and its buttons are gone: the keyboard user lands in the composer, never on <body>
  runTurn(turn, { agent_plan: { token, edits } });
}

function editPlan(turn) {
  const cp = turn.crewPlan;
  if (!cp || turn.status !== "plan") return;
  cp.status = cp.status === "editing" ? "pending" : "editing";
  turn.ui.planArmed = false; // editing stops the countdown: the user launches when ready
  cp.deadline = 0;
  updateTurn(turn);
  const first = document.querySelector(
    `[data-turn="${turn.id}"] ${cp.status === "editing" ? ".plan-editor input" : '[data-act="plan-edit"]'}`,
  );
  first?.focus({ preventScroll: true });
}

/** « Ajouter une consigne »: sent at once to the team at work, or queued for its next slice. */
async function sendNote(turn, note) {
  const crew = turn.crew;
  if (!crew || crew.done) return;
  const id = `n${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
  let delivered = false;
  let value = note.value;
  try {
    const r = await fetch("/api/agent/note", {
      method: "POST",
      headers: requestHeaders(),
      body: JSON.stringify({
        run: crew.run,
        kind: note.kind,
        value: note.value,
        id,
      }),
    });
    if (r.status === 422) {
      const declined = (await r.json().catch(() => null))?.detail?.code === "usage_policy";
      toast(t(declined ? "policy.body" : "agent.note.invalid"), "error");
      return;
    }
    if (r.ok) {
      const got = await r.json();
      delivered = !!got.delivered;
      value = String(got.value || value);
    }
  } catch {
    /* offline or another instance: the note goes with the next slice */
  }
  AG.addNote(turn, { id, kind: note.kind, value }, delivered);
  updateTurn(turn);
  document
    .querySelector(`[data-turn="${turn.id}"] [data-act="agent-note"]`)
    ?.focus({ preventScroll: true });
}

function nextSegment(turn) {
  if (turn.workNext) {
    const token = turn.workNext;
    turn.workNext = "";
    const steers = CU ? CU.Q.carrySteers(turn) : [];
    return steers.length ? { approved: [token], work_steer: steers } : { approved: [token] };
  }
  const token = turn.crew.next;
  turn.crew.next = "";
  const notes = turn.crew.notes.filter(n => n.status === "queued");
  for (const n of notes) n.status = "sent";
  return { agent_slice: token, agent_notes: notes.map(({ id, kind, value }) => ({ id, kind, value })) };
}

/** « Reprendre la tâche » after a reload or a lost connection: from the last checkpoint (the research is kept). */
function resumeTask(turn) {
  const conv = state.conv;
  if (
    state.busy ||
    !turn.crew?.checkpoint ||
    conv.turns[conv.turns.length - 1] !== turn
  )
    return;
  const token = turn.crew.checkpoint;
  turn.crew.done = null;
  turn.error = null;
  turn.crew.next = "";
  runTurn(turn, { agent_slice: token });
}

/** The team finished while the tab was hidden: a mark in the tab title, and a notification if allowed. */
function notifyDone(turn) {
  if (!document.hidden) return;
  teamDone = true;
  syncTitle();
  try {
    if (window.Notification?.permission === "granted") {
      const name = (turn.files || [])[0]?.name || state.conv?.title || "";
      new Notification(t("agent.notify.title"), {
        body: t("agent.notify.body", { t: name }),
        tag: turn.id,
      });
    }
  } catch {
    /* notifications blocked: the title mark is enough */
  }
}

function askNotify() {
  try {
    window.Notification?.requestPermission?.().then(() => renderConversation());
  } catch {
    /* not supported */
  }
}

function stop() {
  syncBusy();
  if (!state.abort) return;
  // the server goes on with a turn whose page left (docs/RESUME.md): « Arrêter » tells it to stop, too
  const live = running.get(state.conv?.id)?.turn?.resume?.id;
  if (live)
    fetch("/api/chat/cancel", {
      method: "POST",
      headers: { ...requestHeaders(), "Content-Type": "application/json" },
      body: JSON.stringify({ turn: live }),
      keepalive: true,
    }).catch(() => {});
  if (document.activeElement?.id === "btn-stop") keepFocus();
  state.abort.abort();
}

// — wiring

function bind() {
  $("chat-unsaved").querySelector("button").addEventListener("click", () => {
    if (state.busy || !pendingSave(state.conv?.id)) return;
    const saved = saveConv();
    if (!state.editing && setDraft(state.conv, input().value) === false) saveResult(state.conv, false);
    if (saved && !pendingSave(state.conv.id)) {
      input().focus({preventScroll:true});
      announce(t("set.saved"));
    } else toast(t("chat.saveFailed"), "error");
  });
  const el = input();
  $("composer").addEventListener("submit", (e) => {
    e.preventDefault();
    send(el.value);
  });
  // a tap on Send keeps the focus (and the phone keyboard) in the message box, so the layout does not move under the finger
  $("btn-send").addEventListener("mousedown", (e) => e.preventDefault());
  window.addEventListener("pagehide", () => state.conv && !state.editing && setDraft(state.conv, el.value));
  el.addEventListener("input", () => {
    draftSoon();
    slashIndex = 0;
    slashBrowse = false; // typing closes « + Outils » (a « / » opens the filtered list again)
    autosize();
    updateComposer();
  });
  el.enterKeyHint = cx.touchNewline() ? "enter" : "send"; // the phone keyboard's key says what it does
  el.addEventListener("keydown", (e) => {
    if (switchingChat) return;
    const matches = !$("slash-menu").hidden && slashMatches();
    if (matches && matches.length) {
      if (slashBrowse && CU && /^Arrow(Down|Up|Right|Left)$/.test(e.key)) {
        e.preventDefault();
        slashIndex = CU.moveAction($("slash-list"), slashIndex, e.key);
        return updateSlash();
      }
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        slashIndex =
          (slashIndex + (e.key === "ArrowDown" ? 1 : matches.length - 1)) %
          matches.length;
        return updateSlash();
      }
      if (e.key === "Enter" || (e.key === "Tab" && !e.shiftKey)) {
        e.preventDefault();
        return pickSlash(matches[slashIndex].key);
      }
      if (e.key === "Escape") {
        e.stopPropagation();
        if (slashBrowse) {
          slashBrowse = false;
          return updateSlash();
        }
        el.value = "";
        return updateComposer();
      }
    }
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      // Touch keyboards use Enter for a newline.
      if (cx.touchNewline() && !e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      send(el.value);
    } else if (
      e.key === "ArrowUp" &&
      !e.shiftKey &&
      !e.altKey &&
      !e.ctrlKey &&
      !e.metaKey &&
      !e.isComposing &&
      !el.value &&
      !state.busy
    ) {
      // ↑ in the empty box: the last question opens in place, to fix it (ChatGPT, Slack)
      e.preventDefault();
      editLast();
    }
  });
  el.addEventListener("paste", (e) => {
    if (switchingChat) return e.preventDefault();
    const files = [...(e.clipboardData?.files || [])];
    if (files.length) {
      e.preventDefault(); // a pasted screenshot or a copied file (PDF, Word…) becomes an attachment
      onFiles(files);
      return;
    }
    const text = e.clipboardData?.getData("text/plain") || "";
    if (text.length < PASTE_AS_FILE) return;
    e.preventDefault(); // a long paste becomes a document chip instead of flooding the message
    const n =
      state.conv.attachments.filter((a) =>
        a.name.startsWith(t("composer.pasted.name")),
      ).length + 1;
    if (addAttachment(`${t("composer.pasted.name")}-${n}.txt`, text) === true)
      toast(t("composer.attach.pasted"), "ok");
  });
  $("btn-attach").addEventListener("click", () => {
    // with Bird's remote computer, the picker also offers the files only it can open (a zip, a database…)
    const input = $("file-input");
    const more = (state.health?.computer_files || []).map((e) => `.${e}`).filter((e) => !input.accept.split(",").includes(e));
    if (more.length) input.accept = [input.accept, ...more].join(",");
    input.click();
  });
  $("btn-tools").addEventListener("click", openTools);
  $("btn-tools").addEventListener("mousedown", (e) => e.preventDefault()); // the message box keeps the focus
  el.addEventListener("blur", () => {
    if (slashBrowse)
      setTimeout(
        () =>
          document.activeElement !== el &&
          !$("slash-menu").contains(document.activeElement) &&
          ((slashBrowse = false), updateSlash()),
        0,
      );
  });
  // the search choice at the foot of « + Outils »: leaving it for anything but the message box closes the menu
  $("slash-menu").addEventListener("focusout", () =>
    setTimeout(() => {
      const at = document.activeElement;
      if (slashBrowse && at !== el && !$("slash-menu").contains(at)) {
        slashBrowse = false;
        updateSlash();
      }
    }, 0),
  );
  for (const id of ["file-input", "photo-camera", "photo-library"])
    $(id).addEventListener("change", (e) => {
      onFiles([...e.target.files]);
      e.target.value = "";
      setPhotoMenu(false);
    });
  $("btn-photo").addEventListener("click", () => {
    const open = $("photo-menu").hidden;
    setPhotoMenu(open);
    if (open) photoItems()[0]?.focus();
  });
  $("photo-take").addEventListener("click", () => $("photo-camera").click());
  // the phone's « + » sheet: a file (the paperclip's picker) and the tools (« + Outils »' catalogue)
  $("plus-file").addEventListener("click", () => {
    setPhotoMenu(false);
    $("btn-attach").click();
  });
  $("plus-tools").addEventListener("click", () => {
    setPhotoMenu(false);
    openTools();
  });
  for (const id of ["nav-connectors", "plus-connectors"]) $(id).prepend(icon("connect_mcp"));
  $("nav-office").prepend(icon("make_document"));
  $("nav-office").onclick = () => { closeDrawer(); showOffice(); };
  $("nav-connectors").addEventListener("click", () => {
    closeDrawer();
    openChatConnectors($(isNarrow() ? "btn-menu" : "nav-connectors"));
  });
  $("plus-connectors").addEventListener("click", () => {
    setPhotoMenu(false);
    openChatConnectors($("btn-photo"));
  });
  $("photo-pick").addEventListener("click", () => $("photo-library").click());
  // the scrim takes the tap that closes the sheet, so it never reaches the example card under it
  $("photo-scrim").addEventListener("click", (e) => {
    e.preventDefault();
    e.stopPropagation();
    setPhotoMenu(false, true);
  });
  $("photo-menu").addEventListener("keydown", (e) => {
    const items = photoItems();
    const i = items.indexOf(document.activeElement);
    let next = null;
    if (e.key === "Escape") {
      e.stopPropagation(); // never reaches the global Escape, which would stop a streaming answer
      e.preventDefault();
      setPhotoMenu(false, true);
      return;
    }
    if (e.key === "ArrowDown") next = items[(i + 1) % items.length];
    else if (e.key === "ArrowUp")
      next = items[(i - 1 + items.length) % items.length];
    else if (e.key === "Home") next = items[0];
    else if (e.key === "End") next = items[items.length - 1];
    if (next) {
      e.preventDefault();
      next.focus();
    }
  });
  $("photo-menu").addEventListener("focusout", (e) => {
    if (e.relatedTarget && !e.relatedTarget.closest("#photo-menu, #btn-photo"))
      setPhotoMenu(false);
  });
  document.addEventListener("click", (e) => {
    if (!e.target.closest?.("#photo-menu, #btn-photo")) setPhotoMenu(false);
  });
  // drag-and-drop anywhere on the composer
  const zone = $("composer");
  let depth = 0;
  zone.addEventListener("dragenter", (e) => {
    if (![...(e.dataTransfer?.types || [])].includes("Files")) return;
    e.preventDefault();
    depth += 1;
    zone.classList.add("is-drop");
  });
  zone.addEventListener("dragover", (e) => {
    if ([...(e.dataTransfer?.types || [])].includes("Files"))
      e.preventDefault();
  });
  zone.addEventListener("dragleave", () => {
    depth = Math.max(0, depth - 1);
    if (!depth) zone.classList.remove("is-drop");
  });
  zone.addEventListener("drop", (e) => {
    e.preventDefault();
    depth = 0;
    zone.classList.remove("is-drop");
    onFiles([...(e.dataTransfer?.files || [])]);
  });
  bindPageDrop();
  bindLightbox();
  $("btn-stop").addEventListener("click", stop);
  // the hosted models' selector: hidden until /api/health lists a choice, so it never holds up the first screen
  import("./notes.js")
    .then((m) => {
      NT = m;
      m.setNotesHooks({ conv: () => state.conv, temporary: (c) => !!pz.isTemp(c), save: (c) => saveConv(c) });
      $("btn-notes")?.addEventListener("click", (e) => m.openNotes(e.currentTarget));
      m.syncTop();
      if (slashBrowse) updateSlash();
    })
    .catch(() => {});
  import("./chatux.js")
    .then((m) => {
      CU = m;
      renderQueue();
      updateComposer();
      markScope();
      // a reload while the last answer was being written: the server may still keep it, it goes on by itself
      const turns = state.conv?.turns || [];
      const last = turns[turns.length - 1];
      if (last?.resume?.project) followProject(state.conv);
      else if (accountHistory) followAccountTurn(state.conv);
      else if (canResume(last))
        Promise.all([engine(), healthSeen]).then(() => loadAccount()).then(() => resumeTurn(last), () => {});
    })
    .catch(() => {});
  import("./model-picker.js")
    .then((m) => {
      MP = m;
      m.mountModelPicker($("md-slot"), {
        modes: modeRows,
        chooseMode,
        more: showModelSettings,
        // the reasoning level: its own list stays the composer's « Auto » pill (reflexion.js); the menu links to it
        reasoning: () => {
          const rf = $("rf-button");
          const name = rf?.querySelector(".rf-pill-name")?.textContent || rf?.textContent || "";
          return rf && !rf.hidden ? { label: name.trim(), open: () => rf.click() } : null;
        },
        // a phone: « Conversation temporaire » lives in this menu, not in the top bar (C12)
        temp: () => pz.tempControl(),
        onClose: () => $("btn-model").setAttribute("aria-expanded", "false"),
      });
      m.updateModelPicker();
      updateTop();
    })
    .catch(() => {});
  // the Session panel (session-panel.js): its chip mounts itself, absent in a plain chat
  import("./session-panel.js").then((m) => m.mountSessionPanel({
    headers: () => requestHeaders(), activeTurn: () => running.get(state.conv?.id)?.turn,
  })).catch(() => {});
  // « Connecter un dépôt »: the small git button, loaded after the first screen like the model selector
  import("./repo-picker.js")
    .then((m) => {
      RP = m;
      m.mountRepoPicker($("rp-slot"), {
        headers: () => requestHeaders(),
        onChange: (conv) => {
          saveIfStarted(); // an empty conversation keeps its choice in memory until its first message
          if (conv === state.conv) input().focus({ preventScroll: true });
        },
      });
    })
    .catch(() => {});
  mountPicker($("rf-slot"), (choice) => {
    pz.noteHabit(`reflexion.${choice}`); // a level chosen by hand, counted (« Vos habitudes »)
    state.reflexion = choice;
    state.thinking = thinks(choice);
    store.set("bird.reflexion", choice);
    rfPref = choice;
    // the Settings switch follows the bird picked, so a later Settings change never undoes this choice
    if (!!state.prefs.thinking !== state.thinking) {
      state.prefs.thinking = state.thinking;
      savePrefs();
    }
    prefsThinking = state.thinking;
    announce(t("rf.changed", { name: t(`rf.level.${choice}`) }));
    updateComposer();
  });
  $("editing-cancel").addEventListener("click", () => {
    state.editing = false;
    el.value = "";
    autosize();
    updateComposer();
  });
  const startChat = () => openConv(null) !== false && el.focus();
  $("btn-new").addEventListener("click", startChat);
  $("btn-new-top").addEventListener("click", startChat);
  $("btn-menu").addEventListener("click", () =>
    setSidebar(!document.body.classList.contains("side-open")),
  );
  $("btn-side-close").addEventListener("click", () => setSidebar(false));
  $("backdrop").addEventListener("click", () => setSidebar(false));
  $("sidebar").addEventListener("keydown", trapDrawer);
  // Debounce full-text scans, but clear search immediately.
  let searchTimer = 0;
  $("conv-search").addEventListener("input", (e) => {
    search = e.target.value;
    $("conv-search-clear").hidden = !search;
    window.clearTimeout(searchTimer);
    if (!search.trim()) renderSidebar();
    else searchTimer = window.setTimeout(renderSidebar, 120);
  });
  // N12: a quiet clear button of our own (the browser's blue one clashed with the grey icons)
  $("conv-search-clear").addEventListener("click", () => {
    const box = $("conv-search");
    box.value = "";
    search = "";
    renderSidebar();
    box.focus();
  });
  $("conv-list").addEventListener("scroll", () => menuFor !== null && closeConvMenu(false), { passive: true });
  window.addEventListener("resize", () => menuFor !== null && closeConvMenu(false));
  bindProfileMenu();
  $("btn-back").addEventListener("click", () => showView("chat") || el.focus());
  // the top bar's status dot opens the one model menu (N1), the composer's; on a page, the model settings
  $("btn-model").addEventListener("click", () => openModelMenu($("btn-model")));
  $("btn-footprint").addEventListener("click", () => showView("footprint"));
  for (const [id, view] of [
    ["nav-studio", "studio"],
    ["nav-knowledge", "knowledge"],
    ["nav-api", "api"],
    ["nav-footprint", "footprint"],
    ["nav-settings", "settings"],
  ])
    $(id).addEventListener("click", () => (closeProfileMenu(false), showView(view)));
  $("nav-shortcuts").addEventListener("click", () => {
    closeProfileMenu(false);
    engine().then(() => V.openShortcuts(), needEngine);
  });
  // Open About separately during a stream to avoid interrupting it.
  $("nav-about").addEventListener("click", () => {
    closeProfileMenu(false);
    const site = state.health?.site_url;
    if (!site) return showView("about");
    const url = sitePage(site, state.prefs.lang) || site;
    if (state.busy) window.open(url, "_blank", "noopener");
    else location.assign(url);
  });
  document.addEventListener("bird:open-api", () => showView("api")); // « Ouvrir la console API » of Réglages
  document.addEventListener("bird:open-footprint", () => showView("footprint")); // « Voir l'empreinte » of À propos
  $("btn-jump").addEventListener("click", () => scrollToEnd(true));
  scroller().addEventListener("toggle", updateJump, true);
  document.addEventListener("visibilitychange", syncTitle);
  // Only user input cancels following. Layout changes also fire scroll.
  let userScrollAt = -1e9;
  const byUser = () => {
    userScrollAt = performance.now();
    if (state.busy) scrolledDuring = true; // the end of this answer leaves the view where they put it
  };
  // the thread's last lines always clear the message box: its height + 16 px, kept as it grows (a long text, files)
  const dock = $("dock");
  if (dock && globalThis.ResizeObserver)
    new ResizeObserver(() => {
      const hgt = dock.hidden ? 0 : Math.round(dock.getBoundingClientRect().height);
      $("conversation")?.style.setProperty("--thread-pad", `${hgt + 16}px`);
      updateJump();
    }).observe(dock);
  for (const type of ["wheel", "touchmove", "pointerdown"])
    scroller().addEventListener(type, byUser, { passive: true });
  scroller().addEventListener("keydown", (e) => {
    if (["PageUp", "PageDown", "ArrowUp", "ArrowDown", "Home", "End", " "].includes(e.key)) byUser();
  });
  scroller().addEventListener(
    "scroll",
    () => {
      if (performance.now() - userScrollAt < 600) stick = nearBottom(); // scrolled up: stop following the stream
      else if (nearBottom()) stick = true;
      updateJump();
    },
    { passive: true },
  );
  $("btn-deliverables").addEventListener("click", () => {
    const conv = state.conv;
    engine().then(() => {
      if (state.view === "chat" && state.conv === conv) T.openDeliverables(conv, openTools);
    }, needEngine);
  });
  $("deliverables").addEventListener("close", () => {
    if ($("deliverables").open) return;
    $("deliverables-body").replaceChildren(); // release file data held by the rows
    const back = $("deliverables").returnTo;
    $("deliverables").returnTo = null;
    if (back?.isConnected) back.focus({ preventScroll: true });
  });
  for (const id of ["shortcuts", "deliverables"]) {
    $(id).addEventListener(
      "click",
      (e) => e.target === e.currentTarget && e.currentTarget.close(),
    );
    $(`${id}-close`)?.addEventListener("click", () => $(id).close());
  }
  $("welcome").addEventListener("close", () => {
    // a first visit goes on with « Démarrer » only (it accepts the terms of use): closed otherwise, the card comes back
    if ($("welcome").dataset.accept === "due") return $("welcome").showModal();
    state.prefs.welcomed = true;
    savePrefs();
    pauseUI?.refreshPause();
    const back = $("welcome").returnTo;
    $("welcome").returnTo = null;
    // reopened from About: focus goes back to its button (redrawn if the language changed meanwhile)
    const target =
      back?.isConnected && back !== document.body
        ? back
        : back?.id && $(back.id);
    // Keep the keyboard closed on first visit, just as on a returning touch screen.
    if (target) target.focus({ preventScroll: true });
    else if (!window.matchMedia("(pointer: coarse)").matches) el.focus({ preventScroll: true });
  });

  // Code blocks: wrap, download, expand; formula chips; folded lists (delegated once, see richcode.js).
  onEngine(({ richcode }) =>
    richcode.wire($("conversation"), {
      copy: (text, done) => copyText(text, done),
      download,
    }),
  );
  // Code blocks: copy only the code (read at click time, so a block redrawn while streaming copies its latest text).
  $("conversation").addEventListener("click", (e) => {
    const btn = e.target.closest?.("[data-copy-code]");
    if (!btn) return;
    const code = btn.closest(".code-block")?.querySelector("pre code");
    if (code) copyText(code.textContent, t("code.copied"), { button: btn });
  });
  // Citation links move focus to the source entry.
  $("conversation").addEventListener("click", (e) => {
    const link = e.target.closest?.(".cite a");
    if (!link) return;
    const targetEl = document.getElementById(
      link.getAttribute("href").slice(1),
    );
    if (targetEl) {
      e.preventDefault();
      targetEl.focus();
      targetEl.scrollIntoView({ block: "center" });
    }
  });
  document.addEventListener("keydown", (e) => {
    // Inline edits own typing shortcuts.
    const a = document.activeElement;
    const inline = !!a?.isContentEditable;
    const typing = inline || /^(INPUT|TEXTAREA|SELECT)$/.test(a?.tagName || "");
    const mod = e.ctrlKey || e.metaKey;
    if (inline && mod && /^[bko]$/i.test(e.key)) return;
    // Respect a shortcut already handled by the focused module.
    if (mod && e.defaultPrevented && /^[bko]$/i.test(e.key)) return;
    // Global search and new chat shortcuts.
    const searchKey = mod && !e.altKey && ((!e.shiftKey && e.key.toLowerCase() === "k") || (e.shiftKey && e.key.toLowerCase() === "f"));
    if (mod && e.shiftKey && !e.altKey && (e.code === "KeyO" || e.key.toLowerCase() === "o")) {
      e.preventDefault();
      startChat();
    } else if (searchKey) {
      e.preventDefault();
      if (state.view !== "chat") showView("chat");
      if (!document.body.classList.contains("side-open")) setSidebar(true);
      const box = $("conv-search");
      box.closest(".side-search").hidden = false;
      box.disabled = false; // nothing to find yet: the box still takes the focus the key asked for
      box.focus();
      box.select();
    } else if (mod && e.key.toLowerCase() === "b") {
      e.preventDefault();
      setSidebar(!document.body.classList.contains("side-open"));
    } else if (mod && e.shiftKey && !e.altKey && (e.code === "Semicolon" || e.key === ";")) {
      // copy the last answer, as its Copy button does (text/html + text/plain)
      e.preventDefault();
      const copy = [...document.querySelectorAll('#conversation .turn-bird [data-act="copy"]')].pop();
      if (copy) copy.click();
      else toast(t("keys.copy.none"), "error");
    } else if (e.key === "Escape") {
      if (e.defaultPrevented || document.querySelector("dialog[open]")) return;
      const target = e.target;
      // Close floating menus first. Escape inside another field must not stop generation.
      if (menuFor !== null) closeConvMenu(true);
      else if (!$("side-menu").hidden) closeProfileMenu(true);
      else if (isNarrow() && document.body.classList.contains("side-open"))
        setSidebar(false); // the open drawer is on top: Escape closes it first, an answer keeps streaming
      else if (state.busy) {
        const where = target?.id || (target === document.body ? "body" : "");
        if (
          !target ||
          ["composer-input", "body", "scroll", "btn-stop"].includes(where)
        )
          stop();
      } else if (state.view !== "chat") showView("chat");
    } else if (!typing && !mod && !e.altKey && e.key === "/") {
      e.preventDefault();
      if (state.view !== "chat") showView("chat");
      el.focus();
    } else if (!typing && !mod && e.key === "?" && !a?.closest?.("#canvas")) {
      // (in the canvas, « ? » shows the canvas's own shortcuts: canvas.js showKeys)
      e.preventDefault();
      engine().then(() => V.openShortcuts(), needEngine);
    }
  });
  // Handle incoming hashes unless navigation already restored the view.
  window.addEventListener("hashchange", () => {
    const hash = location.hash;
    if (!hash || hash.length < 2) return;
    // Forward navigation restores its own layer.
    if (history.state?.birdLayer) return;
    openFromHash();
  });
  const connectivity = online => {
    state.online = online;
    toast(t(online ? "toast.online" : "toast.offline"), online ? "ok" : "error", { key: "network" });
    updateComposer();
    const last = state.conv?.turns.at(-1);
    if (last?.error) updateTurn(last);
    if (online) followAccountTurn(state.conv);
  };
  window.addEventListener("online", () => connectivity(true));
  window.addEventListener("offline", () => connectivity(false));
  window
    .matchMedia("(prefers-color-scheme: dark)")
    .addEventListener("change", applyTheme);
  window
    .matchMedia("(max-width: 900px)")
    .addEventListener("change", () =>
      setSidebar(!isNarrow() && store.get("bird.side") !== "0"),
    );
}

async function loadHealth() {
  // a cold start or a slow network must never drop a visitor into the demo: retry before giving up
  let health = await openingHealth();
  for (const wait of [0, 800, 2000, 4000]) {
    if (health) break;
    if (wait) await new Promise((r) => setTimeout(r, wait));
    try {
      const response = await fetch("/api/health");
      if (!response.ok) throw new Error(String(response.status));
      health = await response.json();
      break;
    } catch {
      /* next attempt */
    }
  }
  if (!health) {
    state.health = null;
    showBanner(t("error.health"));
    // never leave the page believing there is no model: keep asking quietly, then show the real state
    clearTimeout(loadHealth.retry);
    loadHealth.retry = setTimeout(
      () => loadHealth().then(() => state.health && refreshAll()),
      5000,
    );
    return;
  }
  state.health = health;
  if (startupReady) checkOpeningModel();
  syncLegal();
  termsNotice();
  versionAt = Date.now();
  sawVersion(health.version); // a page older than its server reloads, or says so (update.js)
  setQuota(health.quota); // the day's quota of a visitor without an account, or none
  showBanner("");
  if (state.prefs.mode === "demo" && state.health?.modes?.server) {
    // a real model is connected: the demo is gone, whatever an earlier visit stored
    state.prefs.mode = "";
    state.prefs.demoChosen = false;
    savePrefs();
  }
}

// the home screen's Bird local line; « L'utiliser » falls back to the settings panel (install card, or a code)
function showLocalSettings() {
  state.localPanel = true;
  showModelSettings();
}
const localStrip = () => {
  renderLocalStrip({ onPrefs: refreshAll, onSettings: showLocalSettings });
  syncFolders();
};

// Bird local only. Do not fetch the folder browser or its API for the hosted chat.
let foldersFor = null, folders = null;
const folderKey = () => activeMode() === "local" || onLocalOrigin() ? `${activeMode()}|${state.prefs.localBase || ""}` : null;
const foldersChip = () => folders?.renderFoldersChip({ onOpen: showComputerSettings });
function syncFolders() {
  const key = folderKey();
  if (key === foldersFor) return foldersChip();
  foldersFor = key;
  state.localFolders = undefined;
  if (!key) return foldersChip();
  import("./folders.js").then(m => {
    if (key !== folderKey()) return;
    folders = m;
    m.loadFolders().then(foldersChip);
  }, () => { foldersFor = null; });
}
function folderPanel() {
  if (!folderKey()) return null;
  if (folders) return folders.foldersPanel();
  const slot = h("div", { hidden: true });
  import("./folders.js").then(m => {
    if (slot.isConnected && folderKey()) slot.replaceWith(m.foldersPanel());
  }, () => {
    if (slot.isConnected) slot.replaceWith(h("p", { text: t("lazy.failed") }));
  });
  return slot;
}
function showComputerSettings() {
  showView("settings");
  const go = () => {
    const panel = V.revealInSettings("settings-computer"); // its section first (N4)
    const scroller = $("scroll");
    if (panel && scroller) scroller.scrollTop += panel.getBoundingClientRect().top - scroller.getBoundingClientRect().top;
    document.getElementById("set-computer-title")?.focus({ preventScroll: true });
  };
  if (V) go();
  else engine().then(go, needEngine);
}

const REOPEN = "bird.reopen"; // the conversation open when the page reloaded for a newer version (sessionStorage)
/** The conversation this tab had open before reloading for a newer version ("" a new chat), once; null: none. */
function reloadedOn() {
  try {
    const item = JSON.parse(sessionStorage.getItem(REOPEN) || "null");
    sessionStorage.removeItem(REOPEN);
    if (item && typeof item.id === "string" && Date.now() - Number(item.at || 0) < 120000) return item.id;
  } catch {
    /* none */
  }
  return null;
}

/** A message the page reloaded for (update.js beforeSend): sent now, in the same conversation, once. */
function resendAfterReload() {
  let waiting = false;
  try {
    waiting = !!sessionStorage.getItem("bird.resend");
  } catch {
    return;
  }
  if (!waiting) return;
  import("./update.js").then((m) => {
    const item = m.takeResend(state.conv.turns.length ? state.conv.id : "");
    if (!item) return;
    const there = input().value; // the saved draft came back (it may be this very message)
    if (item.send) input().value = item.text;
    // too late, or another conversation opened: the message waits in the box, never lost, next to a draft
    else if (there.trim() !== item.text.trim()) input().value = there.trim() ? `${there}\n\n${item.text}` : item.text;
    autosize();
    if (item.send && !MP?.factory()) send(item.text, { resumed: true });
    else {
      updateComposer();
      input().focus();
    }
  }, () => {});
}

function refreshAll() {
  applyTheme();
  applyStrings();
  forgetRendered();
  renderSidebar();
  renderChat();
  localStrip();
  if (PAGES.includes(state.view)) drawPage(state.view);
  updateTop();
}

let canvasClosedSide = false; // the canvas closed the sidebar: it opens again when the canvas closes
let startupReady = false, healthSeenDone = () => {};
/** Resolves once the first health answer is in (or failed): the page then knows whether Bird local serves it. */
const healthSeen = new Promise((done) => (healthSeenDone = done));
async function init() {
  cx.ensureStyles();
  // Answer actions include saved requests, agent templates and quotations.
  am.setRequestHooks({
    changed: () => wsp.prefsChanged(),
    taken: actionWords,
    use: (r) => useRequest(r),
    agent: (r) => {
      studioRoute = { seed: agentSeed(r, state.prefs.lang) };
      showView("studio");
    },
  });
  am.initQuotes({ onQuote: addQuote, busy: () => !!state.busy || state.view !== "chat" });
  setStudioHooks({
    ready: () => healthSeen, // the library's idle load waits for the first health (Bird local's pairing header)
    headers: () => requestHeaders(),
    onChange: (conv) => (saveConv(conv), updateTop()),
    openStudio: () => showView("studio"),
    fill: (text) => send(text),
    newChat: () => openConv(null),
    placeholder: () => syncPlaceholder(),
  });
  initStudioPick();
  cx.bindLayers(); // back closes the open layer (drawer, canvas, sheet, Settings, a dialog)
  const backFromCanvas = () => {
    if (leaveOffice()) lazy.mods.canvas?.close();
    else cx.openLayer("canvas", backFromCanvas);
  };
  cx.watchLayer(
    "canvas",
    document.documentElement,
    () => document.documentElement.classList.contains("cv-open"),
    backFromCanvas,
  );
  installRouting(); // Bird local: in its mode, the page's /api/ calls go to the user's machine
  setWakingHooks({
    onHealth: (health) => {
      state.health = health;
      if (health.model_state === "ready" || health.model_state === "down") state.modelTrouble = null;
      refreshAll();
    },
    onReady: () => {
      state.modelTrouble = null;
      if (state.health) state.health.model_state = "ready";
      if (state.waitTurn && waitCheck) {
        clearTimeout(waitTimer);
        waitCheck(true); // waking.js has already seen the ready response
      }
      updateTop();
    },
    onClosed: () => state.view === "chat" && input().focus({ preventScroll: true }),
  });
  setQuotaHandlers({
    localOffered: () => localOffered() && activeMode() !== "local",
    onUseLocal: () => useLocalNow(),
    onSimple: () => {
      clearQuotaStop();
      send(input().value, { agent: "off" });
    },
    onChange: () => updateComposer(), // Send held or free again (quotaHold) as soon as the state changes
  });
  // The first visit's welcome (views.js), for a visitor or an account, once per browser: it waits for the account's
  // workspace (and for its sync question, answered first) and never covers a dialog, a draft, a file or a conversation.
  let workspaceSettled = Promise.resolve(), welcomeArmed = false, welcomeOwner = null;
  const tryWelcome = () => workspaceSettled.catch(() => null).then(engine).then(() => {
    if (state.prefs.welcomed || state.view !== "chat" || state.busy || serverDown()) return;
    const front = document.querySelector("dialog[open]");
    if (front?.id === "ws-consent") return front.addEventListener("close", tryWelcome, { once: true });
    if (!front && !input().value && !state.conv.attachments?.length && !state.conv.turns.length) V.openWelcome();
  }, needEngine);
  initAccount({
    // Leave the sync prompt for a chat visit.
    onAccount: (account, ws, index, unavailable) => {
      const arrived = welcomeArmed && !!account && account.email !== welcomeOwner; // signed in on this page
      welcomeOwner = account?.email || null;
      workspaceSettled = wsp.initWorkspace(account, office && ws ? {...ws, ask:false} : ws, index, unavailable);
      if (arrived && !state.prefs.welcomed) tryWelcome();
      return workspaceSettled;
    },
    loadFailed: () => historyStatus("failed"),
    beforeSignOut: () => {
      flushBodies();
      return wsp.signingOut();
    },
    afterSignOut: (remove) => {
      if (accountHistory) {
        leavingAccount = true;
        reloadTarget = reloadHint = null;
        for (const r of running.values()) r.controller.abort();
        state.late?.abort();
        clearTimeout(bodyTimer);
        clearTimeout(draftTimer);
        laterBodies.clear();
        followed.clear();
        unsaved.clear();
        drafts.clear();
        input().value = "";
        window.removeEventListener("beforeunload", guardSave);
      }
      pending.drop();
      stopWaiting(false);
      const owner = wsp.owner();
      if (remove && owner)
        for (const entry of state.convs) if (entry.own === owner) {
          unsaved.delete(entry.id);
          kept.drop(entry.id);
        }
      wsp.signedOut(remove);
      if (leavingAccount) {
        state.convs = [];
        state.conv = newConv();
        $("conversation").replaceChildren();
        $("conv-list").replaceChildren();
      }
    },
    typed: () => input().value.trim(),
    send: () => send(input().value),
    localOffered: () => localOffered() && activeMode() !== "local",
    onUseLocal: () => useLocalNow(),
    closeSide: () => isNarrow() && setSidebar(false),
    refresh: () => loadHealth().then(() => state.health && refreshAll()),
  });
  const office = location.search === "?office=1";
  onEngine(({ turns }) => turns.setHandlers({
    onConfirm: answerConfirm,
    onRegenerate: (turn) => regenerate(state.conv.turns.indexOf(turn)),
    onRedo: (turn, key) => regenerate(state.conv.turns.indexOf(turn), key), // « Refaire autrement »
    onBranch: branchAt, // « Ramifier ici »
    canBranch: () => !pz.isTemp(state.conv),
    onKeep: (turn) => am.keepDialog({ text: turn.content }), // « ☆ Garder cette demande »
    onOpenConv: (id) => openConv(id),
    convExists: (id) => id === state.conv?.id || running.has(id) || state.convs.some((c) => c.id === id),
    onRetry: (turn) => regenerate(state.conv.turns.indexOf(turn), turn.redo?.key || "retry"), // its intent kept
    onVersion: showVersion,
    onEdit: editLast,
    onEditSend: editSend,
    missingPhoto: turn => (turn.scope?.kind === "photo" || (turn.images?.length && !turn.attachments?.length)) &&
      missingOriginals(state.conv, turn),
    onEditing: composerWaits,
    onDrawn: (turn) => (markConvLang(turn), rateCountdown(turn), adsMod?.place()), // a redrawn answer keeps its sponsored card
    onContinue: continueAnswer,
    canResume,
    onResumeTurn: resumeTurn,
    onChange: (turn) => (updateTurn(turn), saveConv()),
    onOpenFootprint: () => showView("footprint"),
    onOpenSettings: () => showView("settings"),
    upgradeButton,
    onLocalOff: () => {
      state.prefs.mode = "";
      savePrefs();
      refreshAll();
    },
    onRetryStep: retryStep,
    retrying: (turn, step) => retries.has(retryId(turn, step)),
    fileState,
    onChartXlsx: chartXlsx,
    onExport: exportAnswer,
    onLightbox: openLightbox,
    onPhoto: editPhoto,
    onAgentOff: agentOff,
    onSuggest: (text) => send(text), // follow-up chips and transforms (followups.js)
    onPlanLaunch: launchPlan,
    onPlanEdit: editPlan,
    onAgentNote: sendNote,
    onNoteToggle: (turn) => {
      turn.ui.noteOpen = !turn.ui.noteOpen;
      updateTurn(turn);
      if (turn.ui.noteOpen)
        document
          .querySelector(
            `[data-turn="${turn.id}"] [data-note-form] [data-note-value]`,
          )
          ?.focus({ preventScroll: true });
    },
    onCrewToggle: (turn) => {
      turn.ui.crewCollapsed = !turn.ui.crewCollapsed;
      updateTurn(turn);
      document
        .querySelector(`[data-turn="${turn.id}"] [data-act="agent-toggle"]`)
        ?.focus({ preventScroll: true });
    },
    onStop: stop,
    onResume: resumeTask,
    onNotify: askNotify,
    onTryDemo: (turn) => useDemoNow(turn),
    onUseLocal: (turn) => useLocalNow(turn),
    onWaitModel: (turn) => waitForModel(turn),
    onStopWait: () => stopWaiting(),
  }));
  // data card hook (datakit.js): « Modifier le graphique » sends its edit as the next message
  window.addEventListener("bird:send", (e) => {
    if (state.busy || !state.online || pendingConfirm()) return; // the composer gets the text instead
    e.preventDefault();
    send(String(e.detail?.text || ""));
  });
  lazy.init((m) =>
    m.canvas.setup({
      send: (text) => send(text),
      compose: (text) => {
        input().value = text;
        autosize();
        input().focus();
        input().setSelectionRange(text.length, text.length);
      },
      headers: requestHeaders,
      save: (c) => saveConv(c),
      // a document changed in the canvas (an edit, a chosen variant, a restore): its cards in the chat follow
      changed: (aid) => {
        for (const tn of state.conv?.turns || [])
          if (tn.answer?.canvas?.aid === aid) updateTurn(tn);
      },
      busy: () => state.busy || !!pendingConfirm(),
      mode: activeMode,
      // Record the initial bounds for a transform-only panel transition.
      beforeOpen: () =>
        isNarrow()
          ? null
          : [...document.querySelectorAll(".main, .main .column")].map((el) => [el, el.getBoundingClientRect().left]),
      // on a laptop the canvas takes the sidebar's room while it is open; the saved preference is kept
      onOpen: (before) => {
        if (!isNarrow() && window.innerWidth < 1700 && document.body.classList.contains("side-open")) {
          const keep = store.get("bird.side");
          document.body.classList.add("side-instant"); // in the same frame as the panel, not over 200 ms of reflows
          setSidebar(false);
          store.set("bird.side", keep);
          canvasClosedSide = true;
          requestAnimationFrame(() => document.body.classList.remove("side-instant"));
        }
        glide(before);
      },
      onClose: () => {
        if (!canvasClosedSide || isNarrow()) return;
        canvasClosedSide = false;
        const keep = store.get("bird.side");
        setSidebar(true);
        store.set("bird.side", keep);
      },
    }),
  );
  // a module that cannot load (offline, or a newer deployment replaced the files): say how to get it back
  lazy.onFail(() =>
    toast(t("lazy.failed"), "error", { action: { label: t("lazy.reload"), run: () => location.reload() } }),
  );
  onEngine(({ modules }) => modules.setModuleHooks({
    onChange: () => saveConv(),
    onSuggest: (text) => send(text),
    headers: requestHeaders,
    onTableXlsx: chartXlsx, // a Markdown table's « Excel » button: the same make_sheet export, without a chart
  }));
  wsp.setWorkspaceHooks({
    historyStatus,
    slim,
    loadConv,
    signIn: () => openAccountPanel(), // Réglages › Données › Synchronisation : « Se connecter »
    saveIndex: () => {
      store.set("bird.convs", JSON.stringify(state.convs));
      renderSidebar();
      pz.syncArchivedLink();
    },
    renderSidebar,
    openConv,
    restoreAccountTurn: () => restoreAccountTurn().finally(endRestore),
    reopen: (id) => {
      if (state.conv?.id !== id || running.has(id) || document.querySelector(".dr[data-modified]")) return;
      const conv = loadConv(id);
      if (!conv) return;
      // The copy of another tab or device carries no file: the ones this tab holds stay attached.
      relinkDocs(conv, state.conv);
      state.conv = conv;
      forgetRendered();
      renderChat();
      renderSidebar();
      restoreKept(conv);
      followAccountTurn(conv);
    },
    runningIds: () => [...running.keys()],
    currentId: () => state.conv?.id || null,
    settings: () => ({
      reflexion: rfPref || state.reflexion,
      agent: state.agent,
      brief_city: store.get("bird.brief.city") || "",
      footprint: { totals: store.json("bird.footprint.totals", null) },
      requests: am.loadRequests(), // « Mes demandes »: sealed with the settings (docs/SYNC.md)
    }),
    applySettings: (p) => {
      if (p.reflexion) {
        state.reflexion = normalizeChoice(p.reflexion);
        store.set("bird.reflexion", state.reflexion);
        rfPref = state.reflexion;
        state.thinking = thinks(state.reflexion);
      }
      if (p.agent) state.agent = saveAgentMode(p.agent, globalThis.localStorage, globalThis.sessionStorage);
      if ("brief_city" in p) store.set("bird.brief.city", p.brief_city);
      if (accountHistory && "footprint" in p) {
        if (p.footprint?.totals?.v === 1) store.set("bird.footprint.totals", JSON.stringify(p.footprint.totals));
        if (Object.keys(p).length === 1) return;
      }
      if (p.requests === null) am.syncRequests([]);
      if (Array.isArray(p.requests)) am.syncRequests(p.requests); // the account's list (merged only on the first sync)
      prefsThinking = !!state.prefs.thinking;
      refreshAll();
    },
  });
  projectHooks = {
    openConv,
    // « Nouvelle conversation dans ce projet »: a new chat that belongs to it from its first message
    newChat: (projectId) => {
      if (openConv(null) === false) return;
      state.conv.project = projectId;
      updateTop();
      renderSidebar();
      input().focus({ preventScroll: true });
    },
    showView,
    renderSidebar,
    saveIndex: () => {
      store.set("bird.convs", JSON.stringify(state.convs));
      renderSidebar();
    },
    closeMenu: () => {
      document.removeEventListener("pointerdown", convMenuOutside, true);
      menuFor = null;
      renderSidebar();
    },
  };
  pz.setPersonalHooks({
    openConv,
    deleteConv,
    redraw: (turn) => (updateTurn(turn), saveConv()),
    showPersonal: (id) => {
      showView("settings");
      requestAnimationFrame(() => {
        const el = $(id || "settings-voice") || $("settings-personal");
        el?.scrollIntoView({ block: "start", behavior: smooth() });
        el?.querySelector("button, input, [tabindex='0']")?.focus({ preventScroll: true });
      });
    },
    regenerateWithout: (turn) => {
      noPersonalOnce = true;
      regenerate(state.conv.turns.indexOf(turn));
    },
    fillComposer: (text) => {
      const box = input();
      box.value = text;
      box.dispatchEvent(new Event("input", { bubbles: true }));
      box.focus();
      box.setSelectionRange(text.length, text.length);
    },
    setReflexion: (level) => {
      state.reflexion = normalizeChoice(level);
      state.thinking = thinks(state.reflexion);
      store.set("bird.reflexion", state.reflexion);
      rfPref = state.reflexion;
      syncReflexionLimits();
      updatePicker();
    },
    flagged: (id) => wsp.flagged(id),
    saveIndex: () => {
      store.set("bird.convs", JSON.stringify(state.convs));
      renderSidebar();
    },
    showArchived: () => {
      showView("settings");
      V?.revealInSettings("settings-archived")?.focus();
    },
  });
  pz.initSpeech(() => (forgetRendered(), renderConversation())); // an on-device voice appeared: « Lire à voix haute »
  // « Lien de partage » (share.js): « Reprendre dans Bird » makes the snapshot this visitor's own new conversation
  onEngine(({ views }) => views.share.setShareHooks({
    adopt: (conv) => {
      saveConv(conv);
      openConv(conv.id);
    },
    loadConv: (id) => loadConv(id),
    busy: (conv) => !!conv && running.has(conv.id),
  }));
  onEngine(({ views }) => views.setViewHooks({
    cloudHeaders: () => requestHeaders("server"),
    folderPanel,
    onClearAll: () => clearAll(),
    // Réglages › « Niveau de réflexion par défaut »: the composer's own choice (one state, remembered)
    onReflexion: (level) => {
      state.reflexion = normalizeChoice(level);
      state.thinking = thinks(state.reflexion);
      store.set("bird.reflexion", state.reflexion);
      rfPref = state.reflexion;
      if (!!state.prefs.thinking !== state.thinking) {
        state.prefs.thinking = state.thinking;
        savePrefs();
      }
      prefsThinking = state.thinking;
      updatePicker();
      updateComposer();
    },
    onPrefs: () => {
      // Only changing the switch resets the reasoning preference.
      const now = !!state.prefs.thinking;
      if (now !== prefsThinking) {
        if (!now) state.reflexion = "colibri";
        else if (state.reflexion === "colibri") state.reflexion = "auto";
        store.set("bird.reflexion", state.reflexion);
        rfPref = state.reflexion;
        state.thinking = thinks(state.reflexion);
      }
      prefsThinking = now;
      refreshAll();
    },
    onReset: () => {
      pending.drop();
      unsaved.clear();
      state.convs = [];
      state.reflexion = "auto";
      store.set("bird.reflexion", "auto");
      rfPref = "auto";
      state.thinking = thinks(state.reflexion);
      prefsThinking = !!state.prefs.thinking;
      state.conv = newConv();
      refreshAll();
    },
    onSaved: updateTop,
    onImported: () => {
      state.convs = store.json("bird.convs", []).filter((c) => c && c.id); // as at start
      prj?.reload(); // « Projets » came with the file (read at their arrival otherwise)
      renderSidebar();
    },
    onExample: (text) => send(text),
    onQuickAction: (key) => pickSlash(key),
    onTools: openTools,
    onGuardDemo: (text) => {
      if (openConv(null) !== false) send(text);
    },
    testEndpoint,
  }));
  // Respect the running turn when dispatching a card action.
  document.addEventListener("bird:open", (e) => {
    const { conv, aid } = e.detail || {};
    if (!conv || !/^[\w-]{1,80}$/.test(conv)) return;
    if (!state.convs.some((c) => c.id === conv)) return toast(t("pz.rc.missing"), "info");
    pz.noteHabit("recall.used");
    if (openConv(conv) === false) return;
    if (aid) setTimeout(() => lazy.load().then((m) => state.conv?.id === conv && m.canvas.open(aid)), 60);
  });
  document.addEventListener("bird:settings", (e) => pzHooksShow(String(e.detail || "")));
  document.addEventListener("bird:redraw", (e) => e.detail && (updateTurn(e.detail), saveConv()));
  document.addEventListener("bird:saveconv", () => saveConv()); // a workbook's patch log changed (workbook.js)
  // « Comparer les modèles » from the model selector (arena.js, loaded on first use): the same message to two models
  document.addEventListener("bird:arena", async () => {
    const owner = accountEmail();
    const [arena, md] = await Promise.all([import("./arena.js"), import("./model-picker-data.js")]);
    arena.openArena({
      headers: () => requestHeaders(),
      currentAccount: () => !!owner && owner === accountEmail(),
      text: $("composer-input")?.value || "",
      current: md.effectiveModel(state.prefs.hostedModel, state.health, activeMode()),
      reflexion: normalizeChoice(state.reflexion),
      tz: browserTz(),
      back: $("md-button"),
    });
  });
  document.addEventListener("bird:retouch", e => editPhoto(e.detail));
  document.addEventListener("bird:ask", (e) => {
    const text = typeof e.detail === "string" ? e.detail.trim() : "";
    if (text && text.length <= 300 && !state.busy && !pendingConfirm()) send(text);
    else e.preventDefault(); // ask-user.js keeps its card open: nothing was sent
  });
  // Report workbook submission status back to its panel.
  document.addEventListener("bird:send-scoped", (e) => {
    const d = e.detail && typeof e.detail === "object" ? e.detail : {};
    const text = typeof d.text === "string" ? d.text.trim().slice(0, 2000) : "";
    const sc = d.scope && typeof d.scope === "object" ? d.scope : null;
    const ok = (v, n) => typeof v === "string" && v.length > 0 && v.length <= n;
    if (!text || !sc || !ok(sc.name, 160) || !ok(sc.sheet, 64) || (sc.range && !/^[A-Z]{1,3}\d{1,7}(:[A-Z]{1,3}\d{1,7})?$/.test(sc.range))) {
      d.status = "invalid";
      return;
    }
    if (state.busy) return void (d.status = "busy");
    if (!state.online) return void (d.status = "offline");
    if (pendingConfirm()) return void (d.status = "confirm");
    // a message being edited in the chat: the panel never cuts the conversation under it (nor takes its files)
    if (state.editing) return void (d.status = "editing");
    if (readingFiles()) return void (d.status = "busy");
    if ((state.conv.attachments || []).some((a) => a.lost)) return void (d.status = "lost");
    if (activeMode() === "server" && quotaStop()) return void (d.status = "quota");
    const ranges = sc.range && Array.isArray(sc.ranges) ? sc.ranges.filter((r) => typeof r === "string" && A1_RANGE.test(r)).slice(0, 10) : [];
    const scope = { kind: "workbook", name: sc.name, sheet: sc.sheet, ...(sc.range ? { range: sc.range } : {}),
      ...(ranges.length > 1 ? { ranges } : {}) }; // prettier-ignore
    const before = state.conv.turns.length;
    send(text, { scope });
    d.status = state.conv.turns.length > before ? "sent" : !T ? "queued" : "refused";
  });
  document.addEventListener("bird:stop", () => stop()); // the panel's « Arrêter »
  // Attach the table CSV as context without changing the draft.
  document.addEventListener("bird:table-workbook", (e) => {
    const d = e.detail && typeof e.detail === "object" ? e.detail : {};
    if (typeof d.name !== "string" || typeof d.content !== "string" || !d.content.trim()) return;
    const list = state.conv.attachments;
    let att = list.find((a) => !a.lost && (a.encoding || "text") === "text" && a.content === d.content);
    if (!att) {
      if (!addAttachment(d.name, d.content, "text")) return; // too many files, too large: said by the toast
      att = list.find((a) => a.content === d.content);
      if (!att) return;
      att.sent = true;
      renderAttachments();
      updateComposer();
      saveIfStarted();
    }
    import("./workbook.js").then((m) => m.openViewer(att.name, { lang: state.prefs.lang === "en" ? "en" : "fr" }));
  });
  state.convs = store.json("bird.convs", []).filter((c) => c && c.id);
  // Standalone tabs may reopen their own conversation after an update.
  const reopen = accountHistory ? null : reloadedOn();
  const current = reopen === null ? store.get("bird.current") : reopen;
  state.conv = (current && loadConv(current)) || newConv();
  if (accountHistory && performance.getEntriesByType("navigation")[0]?.type === "reload" && !location.search && !location.hash) {
    reloadHint = history.state?.birdRead;
    reloadTarget = state.conv;
    if (reloadHint) {
      needEngine();
      $("empty").before(h("div", { id: "opening-chat", role: "status", class: "side-empty", text: t("ws.loading") }));
    }
  }
  restoreKept(state.conv);
  if (!input().value) input().value = getDraft(state.conv); // a reload gives back what was typed and not sent
  bind();
  trackViewport();
  trackTyping();
  trackKeyboardNav();
  trackNote();
  applyTheme();
  applyStrings();
  setSidebar(!isNarrow() && store.get("bird.side") !== "0");
  renderSidebar();
  // Preload for a saved chat, a deep link or a first visit.
  const turnsShown = !!state.conv.turns.length;
  if (turnsShown || !state.prefs.welcomed || location.hash.length > 1) needEngine();
  // Draw a saved chat once with its cards to avoid a layout shift (CLS 0.25).
  await Promise.all([
    turnsShown && engine().catch(() => null),
    needsHeavy(state.conv) &&
      Promise.race([lazy.load().catch(() => null), new Promise((done) => window.setTimeout(done, 1200))]),
  ]);
  renderChat();
  if (!reloadHint) endRestore();
  booted = true;
  projects().catch(() => null); // « Projets »: their section and chip come now (asked again at the next send if this failed)
  knowledge().catch(() => null); // « Bases de connaissances »: the « # » of the message box and the attached bases' chips
  await loadHealth();
  if (state.health?.accounts) await loadAccount();
  if (!state.health?.accounts || activeMode() !== "server") historyStatus("");
  startupReady = true;
  checkOpeningModel();
  syncProfile();
  healthSeenDone();
  renderChat();
  localStrip();
  // Only a paired local server receives a pairing code.
  if (
    state.health?.bird_local &&
    !state.health.bird_local.paired &&
    localPair.get()
  ) {
    await loadHealth(); // the first health call went without the code (the page did not know it was Bird local yet)
    refreshAll();
  }
  if (state.health?.bird_local && !state.health.bird_local.paired)
    openPairDialog(() => loadHealth().then(refreshAll));
  else if (activeMode() === "local") refreshLocal().then(() => updateTop());
  // opened by the installer: connect (probe, then pair), say so only when it answered; else the settings panel
  if (state.localLinkPending) {
    state.localLinkPending = false;
    useLocal({ onPrefs: refreshAll }).then(
      (r) => r !== "ok" && showLocalSettings(),
    );
  } else if (state.localLinkOtherPort)
    toast(t("local.otherport", { port: state.localLinkOtherPort }), "info", {
      ms: 12000,
    });
  // a browser that already used Bird local: if it runs now, offer it (no look for first-time visitors)
  else offerLocal({ onPrefs: refreshAll });
  autosize();
  scrollToEnd(true);
  document.body.classList.add("ready");
  // Enter typed before this script had loaded (theme.js kept the intent): the message is sent now
  const earlySend = document.documentElement.dataset.earlySend;
  delete document.documentElement.dataset.earlySend;
  if (earlySend && (earlySend === "mod" || !cx.touchNewline()) && $("composer-input").value.trim() && !state.busy) {
    $("composer-input").value = $("composer-input").value.replace(/\n+$/, "");
    send($("composer-input").value);
  }
  // Load chat and connector hooks at first interaction or idle time, then the canvas.
  const early = () => (loadConnectorsData().catch(() => null), engine().catch(() => null));
  for (const type of ["pointerdown", "keydown", "focusin"])
    document.addEventListener(type, early, { capture: true, once: true, passive: true });
  const idle = window.requestIdleCallback || ((fn) => window.setTimeout(fn, 300));
  // on Save-Data or 2G, nothing ahead of need: the first touch, key or focus still loads the engine (lazy.thrifty)
  if (!lazy.thrifty()) idle(() => early().then(() => lazy.soon()), { timeout: 1500 });
  if (!accountHistory) resendAfterReload();
  // A shared link takes precedence over the welcome.
  const sharedIn = /[?&]partage=/.test(location.search);
  if (sharedIn) engine().then(() => V.share.resume(), needEngine);
  if (openFromHash()) return; // a reloaded or shared #reglages / #empreinte opens that page
  const install = location.search === "?office=install";
  const catalog = office || install || location.search === "?connecteurs=1";
  if (catalog) {
    history.replaceState(history.state, "", location.pathname + location.hash);
    if (office || install) {
      showOffice(office);
    } else openChatConnectors($(isNarrow() ? "btn-menu" : "nav-connectors"));
  }
  const linked = catalog || quickFromLink() || academyFromLink();
  if (!linked && !sharedIn) openPause(true);
  welcomeArmed = true;
  if (!state.prefs.welcomed && !linked && !sharedIn && !serverDown()) tryWelcome();
  else {
    if (!linked && document.activeElement === document.body && !window.matchMedia("(pointer: coarse)").matches)
      input().focus();
  }
}

// Load update.js on a version mismatch only. Never auto-reload with unsaved work.
const BAKED = /\/static\/v\/([0-9a-f]{12})\//.exec(import.meta.url)?.[1] || "";
let upd = null;
let versionAt = 0;
function sawVersion(ver, now = false) {
  if (!BAKED || typeof ver !== "string" || !/^[0-9a-f]{12}$/.test(ver) || ver === BAKED) return;
  import("./update.js").then((m) => {
    if (!upd) {
      upd = m;
      m.setUpdateHooks({
        snapshot: () => ({
          busy: !!state.busy || unsaved.size > 0 || (accountHistory && (wsp.waiting() || !!state.convs.length)),
          editing: !!state.editing,
          dialog: !!document.querySelector("dialog[open]"),
          view: state.view,
          temp: !!pz.isTemp(state.conv),
          turns: state.conv?.turns.length || 0,
          text: input().value,
          draftKept: !pz.isTemp(state.conv) && state.convs.some((c) => c.id === state.conv?.id),
          // A new chat's attached repository is only in memory until the first send.
          files: (state.conv?.attachments || []).filter((a) => !a.sent).length + readyImages().length +
            Number(!!state.conv?.repo && !state.conv.turns.length),
        }),
        beforeReload: () => {
          if (accountHistory) return;
          if (state.conv && !state.editing) setDraft(state.conv, input().value);
          try {
            const id = state.conv?.turns.length ? state.conv.id : "";
            sessionStorage.setItem(REOPEN, JSON.stringify({ id, at: Date.now() }));
          } catch {}
        },
        redraw: () => booted && T && renderConversation(),
        grew: () => booted && scrollToEnd(false),
      });
    }
    m.seen(ver, now);
  }, () => {});
}
// Ignore versions reported by remote endpoints.
function responseVersion(response) {
  try {
    if (new URL(response.url, location.href).origin === location.origin)
      sawVersion(response.headers.get("x-bird-version"));
  } catch {}
}
// Response headers can offer an update but never trigger a reload.
if (BAKED && typeof window.fetch === "function") {
  const rawFetch = window.fetch.bind(window);
  window.fetch = async (...args) => {
    const response = await rawFetch(...args);
    responseVersion(response);
    return response;
  };
}
async function checkVersion(now = true, catalogue = false) {
  if (!catalogue && (!BAKED || Date.now() - versionAt < 60000)) return;
  versionAt = Date.now();
  if (state.health && activeMode() === "server" && !state.busy && !state.waitTurn)
    return recheckModel({ background: true, version: now });
  try {
    sawVersion((await (await fetch("/api/health", { cache: "no-store" })).json()).version, now);
  } catch {}
}
let catalogueTimer;
function refreshCatalogue() {
  clearTimeout(catalogueTimer);
  if (document.hidden || !booted) return;
  if (state.stale && upd) return upd.moment() || upd.offer();
  if (activeMode() !== "server") return checkVersion();
  if (checkingModel || state.busy || state.waitTurn) {
    catalogueTimer = setTimeout(refreshCatalogue, 1500);
    return;
  }
  checkVersion(false, true);
  document.dispatchEvent(new Event("bird:catalogue"));
}
try {
  const notice = new BroadcastChannel("bird.catalogue");
  notice.onmessage = e => { if (e.data === "changed") refreshCatalogue(); };
} catch {}
document.addEventListener("visibilitychange", refreshCatalogue);
window.addEventListener("focus", () => booted && !state.stale && checkVersion(false));
window.addEventListener("pageshow", e => e.persisted && refreshCatalogue());
window.addEventListener("online", () => booted && !state.stale && checkVersion(false, serverDown()));
setInterval(() => booted && !document.hidden && !state.stale && checkVersion(false), 30 * 60 * 1000);

function checkOpeningModel() {
  const h = state.health;
  if (h?.model_state === "probing" || h?.model_selection_pending) settleProbe();
  else if (h?.model_state === "down" && !h.models_off && serverDown()) {
    const owner = accountEmail();
    for (const ms of [2500, 9000, 24000]) setTimeout(() => {
      if (accountEmail() === owner && !document.hidden && !state.busy && !state.waitTurn &&
          state.health?.model_state === "down" && !state.health.models_off && serverDown() &&
          checkedDown !== state.health) recheckModel({background:true});
    }, ms);
  }
}

// A late probe must not overwrite a newer catalogue, a completed turn or another account.
function settleProbe(tries = 13) {
  clearTimeout(settleProbe.timer);
  const previous = state.health, owner = accountEmail();
  const current = () => previous === state.health && owner === accountEmail() &&
    activeMode() === "server" && timer === settleProbe.timer;
  const timer = settleProbe.timer = setTimeout(async () => {
    if (!current()) return;
    let health;
    try { health = await checkHosted(); } catch {}
    if (!current()) return;
    if (!health?.modes?.server || health.model_selection_pending ||
        !["ready", "waking", "down", "off"].includes(health.model_state)) {
      if (tries > 1) settleProbe(tries - 1);
      else if (previous?.model_selection_pending) { checkedDown = previous; updateTop(); }
      return;
    }
    state.health = health;
    state.modelTrouble = null;
    refreshAll();
  }, 1500);
}

// A catalogue link pre-fills the composer. Never accept message text or send from the URL.
function quickFromLink() {
  let key = "";
  try {
    key = new URLSearchParams(location.search).get("qa") || "";
  } catch {
    return false;
  }
  if (!key) return false;
  history.replaceState(history.state, "", location.pathname + location.hash);
  const a = qa.byKey(key);
  if (!a || a.docOnly) return false;
  pickSlash(a.key);
  return true;
}

function academyFromLink() {
  let key = "";
  try {
    key = new URLSearchParams(location.search).get("academie") || "";
  } catch {
    return false;
  }
  if (!key) return false;
  history.replaceState(history.state, "", location.pathname + location.hash);
  if (!/^[a-z0-9-]{2,24}\.[a-z0-9-]{2,24}$/.test(key)) return false;
  fetch(new URL("academy/prompts.json", import.meta.url))
    .then((r) => (r.ok ? r.json() : {}))
    .then((all) => {
      const p = all && Object.hasOwn(all, key) ? all[key] : null;
      const text = p && typeof p[state.prefs.lang] === "string" ? p[state.prefs.lang] : p && typeof p.fr === "string" ? p.fr : "";
      if (!text || input().value.trim()) return; // a draft already there is never replaced
      input().value = text.slice(0, 2000);
      autosize();
      input().focus();
    }, () => {});
  return true;
}

init();

/** The answer's link to its canvas artifact, as kept on the turn: the next-step chips the harness computed from
 * the document's structure, the file cards it replaces (a Word document is one card, in the canvas), and for a
 * code page what it already has (for its next-step chips). */
function canvasRef(c) {
  const str = (x) => typeof x === "string";
  const out = {
    aid: c.aid,
    version: c.version,
    doc: !!c.doc,
    variants: !!c.variants,
    next: (Array.isArray(c.next) ? c.next : [])
      .filter((x) => x && str(x.label) && str(x.prompt))
      .slice(0, 3)
      .map((x) => ({
        label: x.label.slice(0, 60),
        prompt: x.prompt.slice(0, 200),
      })),
    files: (Array.isArray(c.files) ? c.files : []).filter(str).slice(0, 8),
  };
  if (c.kind === "code" && c.hints && typeof c.hints === "object") {
    out.kind = "code";
    // Keep all hints needed to replay the suggestion.
    out.hints = Object.fromEntries(
      ["web", "dark", "mobile", "js", "a11y", "motion", "images", "gallery"].map((k) => [k, c.hints[k] === true]),
    );
    out.hints.lang =
      typeof c.hints.lang === "string" ? c.hints.lang.slice(0, 12) : "";
    const count = (x) => (Number.isInteger(x) && x >= 0 ? Math.min(x, 99) : 0);
    out.hints.pictures = count(c.hints.pictures);
    out.hints.files = count(c.hints.files);
    out.hints.sections = (Array.isArray(c.hints.sections) ? c.hints.sections : [])
      .filter((s) => str(s) && /^[\w-]{1,30}$/.test(s)).slice(0, 20);
    out.hints.accent = str(c.hints.accent) && /^#[0-9a-f]{3,8}$/i.test(c.hints.accent) ? c.hints.accent : "";
  }
  return out;
}
