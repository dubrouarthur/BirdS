// Rendering of a conversation: user bubbles, Bird's turns (live status, steps, answer, cards, receipt).
import {
  $,
  activeMode,
  announce,
  b64ToBytes,
  button,
  copyText,
  download,
  elapsed,
  fmtBytes,
  fmtCo2,
  fmtDate,
  fmtEnergy,
  fmtInt,
  fmtSeconds,
  fmtSig,
  h,
  hasEnergy,
  icon,
  smooth,
  state,
  stepTool,
  t,
  toast,
  toolLabel,
} from "./core.js";
import { renderBlocks, renderMarkdown, safeUrl, stabilize } from "./markdown.js";
import { legalLinks } from "./account-data.js";
import { policyCard } from "./policy-card.js";
import { wrapPref } from "./richcode.js";
import { docCard, imageCard, kindOf, middle } from "./attach.js";
import { deckPreview, docPreview, sheetPreview } from "./previews.js";
import { modelDownCard, unreachableCard } from "./local.js";
import { MODEL_DOWN } from "./local-data.js";
import { CONFIG_ERRORS, continuable, errorText, isCut } from "./errors.js";
import * as lazy from "./lazy.js";
import { renderAgents, renderChecks } from "./agents.js";
import { footprintAnswer } from "./footprint.js";
import { fmtDay } from "./footprint-data.js";
import { renderPlan } from "./plan.js";
import { enhanceAnswer } from "./modules.js";
import { markFigures, renderFigures, wireFigures } from "./figures.js";
import { renderChips, sheetChoices, transforms } from "./followups.js";
import { inlineEditor, versionPager } from "./conversation.js";
import { KEEP_FILE_B64 } from "./keep.js";
import { accountFile } from "./sync-data.js";
import { accountHistory } from "./chat-memory.js";
import { fileHistoryListeners, fileInTab } from "./workspace.js";
import { deliveryView, outputsOf, resultCards, turnCards, versionInfo } from "./conversation-data.js";
import { redoChoices, redoNote } from "./answer-menu-data.js";
import { branchBanner, branchNotes, quotedBlocks } from "./answer-menu.js";
import { noteHabit, personalBadge, prefChip, speakButton } from "./personal.js";
import { contextBadge } from "./context-note.js";
import { receiptModel } from "./model-picker-data.js";
import { birdIcon, flightTag, flyingBird, flyingText, renderFlight, thoughtLine } from "./reflexion.js";
import { activityEl, answerSummary, slowText, sumDuration, summaryNodes, timeText } from "./activity.js";
import { browserRead, groupSteps, isFailure } from "./activity-data.js";
import { isMcpStep, mcpCard } from "./mcp-step.js";
import { pageStatus, isWorkTurn } from "./work-data.js";
import { heldHead, pageDetail, todoList, workEnd, workRowsEl } from "./work-view.js";
import { isRunStep, networkDenied, runCardOf, sandboxOf, threadCards } from "./terminal-data.js";
export { applyThinkEvent } from "./activity-data.js";
import { thinkingTail } from "./activity-data.js";
import { thinkingSeconds, thinkingTokens, thoughtHead, thoughtTokens, thoughtsOf, traceSegments, traced } from "./trace-data.js";
export { addThought } from "./trace-data.js";
import { REWRITE_GLYPHS, copyAnswer, feedbackPanel, feedbackThanks, glyph, serialize, setSourcesOpen, treeOf, typeset } from "./answers.js";

const cache = new Map(); // turn id -> { md, blocks }
// What the turn being drawn read besides its own data (renderConversation keeps its article while none changed)
let deps = null;
const busyNow = () => {
  if (deps) deps.busy = true;
  return !!state.busy;
};
let handlers = {};
export const setHandlers = (value) => (handlers = value);

const hostOf = (url) => {
  const safe = safeUrl(url);
  return safe ? new URL(safe).host.replace(/^www\./, "") : "";
};

function target(tool, args) {
  const a = args && typeof args === "object" ? args : {};
  const str = (k) =>
    typeof a[k] === "string" && a[k].trim() ? a[k].trim() : "";
  if (tool === "draft_email")
    return [Array.isArray(a.to) ? a.to.join(", ") : str("to"), str("subject")]
      .filter(Boolean)
      .join(" — ");
  if (str("url")) return hostOf(str("url")) || str("url");
  return str("query") || str("path") || str("title") || str("subject") || str("name") || "";
}

function details(cls, open, remember, summaryChildren, ...body) {
  const el = h(
    "details",
    { class: cls, open },
    h("summary", null, ...summaryChildren),
    ...body,
  );
  // Only the reader's own toggles are remembered, and at the click (the « toggle » event comes later, as a task: a
  // redraw landing in between would read the old state and snap the details shut).
  el.firstChild.addEventListener("click", (e) => !e.defaultPrevented && remember(!el.open));
  // the turn's work (its steps, its reasoning) is one control across redraws: a keyboard reader who was on the
  // activity line while Bird worked finds the focus on the finished turn's line, never on <body> (focusKey)
  if (/^(steps|reasoning)\b/.test(cls)) el.firstChild.dataset.act = "work";
  return el;
}

// — a tool call being written

// « step_pending » (birds/harness/agent.py AnswerStream._writing, about every 250 ms): the model is writing a call of
// a declared tool. Only its name and its size come, never its arguments: the activity line says « Bird prépare le
// document… · 1 240 caractères écrits » (the tool's own live label) instead of a silent « réfléchit », until the real
// step starts at the same index. Older than PENDING_STALE_MS without news, it is no longer shown.
export const PENDING_STALE_MS = 4000;

/** Keeps the call being written on the turn; false when the event is not a valid one. For app.js (handleEvent). */
export function applyStepPending(turn, event, now = Date.now()) {
  if (!turn || !event || event.type !== "step_pending") return false;
  const tool = typeof event.tool === "string" && /^[A-Za-z_][\w.-]{0,63}$/.test(event.tool) ? event.tool : "";
  if (!tool || !Number.isInteger(event.index) || event.index < 0) return false;
  const chars = Math.min(10_000_000, Math.max(0, Math.floor(Number(event.chars) || 0)));
  turn.pending = { tool, index: event.index + (turn.stepBase || 0), chars, at: now };
  return true;
}

/** The call being written, while nothing newer says more: no answer text, no step started at its index or after. */
export function pendingNow(turn, now = Date.now()) {
  const p = turn?.pending;
  if (!p || turn.status !== "running" || turn.text || now - p.at > PENDING_STALE_MS) return null;
  if ((turn.steps || []).some((s) => s.index >= p.index || s.status === "running")) return null;
  return p;
}

/** The turn as the activity line reads it while a call is written: that call as its running step (no arguments). */
function pendingView(turn, p) {
  return { ...turn, steps: [...(turn.steps || []), { index: p.index, tool: p.tool, status: "running", arguments: {} }] };
}

/** The quiet line under it: the size written so far. */
export function pendingText(p) {
  return p.chars > 0 ? t("live.pending.chars", { n: fmtInt(p.chars) }) : "";
}

// — live status

function liveLine(turn) {
  if (turn.status !== "running") return null;
  const running = turn.steps.find((s) => s.status === "running");
  if (running && !running.agent && turn.live?.state !== "waking") return null;
  let text;
  let sub = "";
  let calm = false;
  if (turn.live?.state === "waking") {
    // the model was asleep (scaled to zero): one calm line, no attempt counter nor retry countdown; Bird retries
    // on its own and the thin bar below fills slowly while the wait lasts
    text = t("live.waking");
    sub = t("live.waking.sub");
    calm = true;
  } else if (turn.live?.state === "checking" && !running) {
    // a full draft went back to the model once: the line says what Bird is doing about it and what was missing
    // (never a greyed answer with no word: owner report 06/12/2026)
    text = t(turn.live.action === "search" ? "live.checking.search" : "live.checking");
    sub = turn.live.missing?.length
      ? t("live.checking.missing", { items: turn.live.missing.join(" · ") })
      : t("live.checking.sub");
  } else if (running) {
    const key = `live.${stepTool(running)}`;
    const label = t(key) === key ? t("live.tool") : t(key);
    const what = target(running.tool, running.arguments);
    text = what ? `${label} : ${what}…` : `${label}…`;
  } else if (turn.text) text = t("live.writing");
  else if (turn.steps.some((s) => s.status === "done")) text = t("live.reading"); // a tool finished: Bird reads it, then writes
  else text = flyingText(turn) || t(turn.thinking ? "live.thinking" : "live.starting");
  // a Bird AI Studio agent answers: its name, not Bird's (« Assistant réunions écrit… »)
  if (turn.studio?.name) text = text.replace(/^Bird\b/, turn.studio.name);
  // while Bird reasons, the bird the server announced flaps in place of the spinner
  const bird = !running && !turn.text && !["waking", "checking"].includes(turn.live?.state) ? flyingBird(turn) : null;
  if (running?.tool === "web_search" && state.health?.tools_info?.web_label)
    sub = t("live.search.via", { label: state.health.tools_info.web_label });
  if (running?.tool === "read_image") sub = t("live.read_image.sub");
  const since = turn.live?.since || turn.started || Date.now();
  // no fixed promise: the "first word in 2 s" line only in the first 3 s of a plain request, then honest updates
  let auto = null;
  if (!sub && !calm && !turn.text && turn.live?.state !== "checking") {
    const first = !turn.steps.length && !turn.thinking ? "1" : "";
    const started = String(turn.started || Date.now());
    const line = autoSub(Number(started), first);
    auto = h("p", { class: "live-sub", "data-auto-sub": first, "data-started": started, hidden: !line, text: line });
  }
  return h(
    "div",
    { class: `live${calm ? " live-calm" : ""}` },
    bird || (calm ? birdIcon("hirondelle", "rf-flap live-wake-bird") : h("span", { class: "spinner", "aria-hidden": "true" })),
    h(
      "div",
      { class: "live-body" },
      h(
        "p",
        { class: "live-text" },
        h("span", { text }),
        h("span", { class: "live-time num", "data-since": String(since), "aria-hidden": "true", text: elapsed(since) }),
      ),
      sub ? h("p", { class: "live-sub", text: sub }) : auto,
      calm && wakeBar(since),
    ),
  );
}

function wakeBar(since) {
  const fill = h("span", { "data-wake-since": String(since) });
  fill.style.inlineSize = `${wakeShare(since)}%`; // CSSOM, not a style attribute: the CSP allows no inline styles
  return h("div", { class: "wake-bar", "aria-hidden": "true" }, fill);
}

// A wake-up lasts from a few tens of seconds to a few minutes: the bar fills fast at first, then ever more slowly
// (time constant 60 s), and never reaches the end before the first word does.
function wakeShare(since) {
  const s = Math.max(0, (Date.now() - Number(since)) / 1000);
  return Math.round(6 + 86 * (1 - Math.exp(-s / 60)));
}

// Nothing to say in the first seconds of a normal answer (Bird may be reasoning): a quiet line from 25 s,
// the Stop hint from 60 s only.
const SLOW_AFTER_S = 25;
const SLOWER_AFTER_S = 60;

function autoSub(started, first) {
  const s = (Date.now() - started) / 1000;
  if (s < 3) return first ? t("live.first") : "";
  if (s < SLOW_AFTER_S) return "";
  return t(s < SLOWER_AFTER_S ? "live.slow" : "live.slower");
}


/** Called every second while a request runs: only the small timers change, nothing else is redrawn. */
export function tick() {
  // the activity line's timer shows once the wait is felt (data-after, activity-data.js); a wake-up's from the start
  for (const el of document.querySelectorAll("[data-since]")) {
    const text = el.dataset.after ? timeText(el.dataset.since, el.dataset.after) : elapsed(el.dataset.since);
    if (el.textContent !== text) el.textContent = text;
  }
  for (const el of document.querySelectorAll("[data-wake-since]")) el.style.inlineSize = `${wakeShare(el.dataset.wakeSince)}%`;
  for (const el of document.querySelectorAll("[data-auto-sub]")) {
    const line = el.dataset.kind ? slowText(el.dataset.started, el.dataset.kind) : autoSub(Number(el.dataset.started), el.dataset.autoSub);
    if (el.textContent !== line) el.textContent = line;
    el.hidden = !line;
  }
}

// — steps

function argRows(args) {
  const a = args && typeof args === "object" ? args : {};
  return Object.entries(a).map(([key, value]) => {
    const name = t(`arg.${key}`) === `arg.${key}` ? key : t(`arg.${key}`);
    let text;
    if (typeof value === "string") text = value;
    else if (Array.isArray(value) && value.every((v) => typeof v === "string"))
      text = value.join(", ");
    else if (Array.isArray(value)) text = fmtInt(value.length);
    else text = String(value);
    return h(
      "div",
      null,
      h("dt", { text: name }),
      h("dd", {
        class: text.length > 90 ? "kv-long" : "",
        text: text.slice(0, 1200),
      }),
    );
  });
}

function fileTitle(step) {
  const title = step.arguments?.title;
  return typeof title === "string" ? title.trim().replace(/\s+/g, " ") : "";
}

// An empty draft is still missing, but supersedes the previous retry.
function unresolvedFiles(turn) {
  const pending = new Map();
  if (turn.status === "running" || turn.shared) return [];
  for (const s of turn.steps || []) {
    if (!/^make_(slides|document|sheet)$/.test(s.tool)) continue;
    const title = fileTitle(s).toLowerCase();
    const key = s.tool + "/" + (title ? "t" + title : s.index);
    if (s.status === "done" || s.status === "denied" || s.retried) pending.delete(key);
    else if (s.status === "error" || s.status === "empty") pending.set(key, s);
  }
  return [...pending.values()];
}

// Complete the group only after the last recovery.
export function recovered(turn, tool) {
  const plan = turn.plan;
  if (!plan?.partial || !plan.final || !Array.isArray(plan.items) || unresolvedFiles(turn).some(s => s.tool === tool) ||
      turn.steps.some(s => s.tool === tool && s.status === "denied")) return;
  const kind = tool.slice(5);
  const item = plan.items.find(i => i.kind === kind && i.status === "failed");
  if (item) item.status = "done";
  else if (plan.items.some(i => i.status !== "done")) return;
  const labels = { slides: ["présentation","slides"], sheet: ["tableur","spreadsheet"], document: ["document"] };
  plan.missing = (plan.missing || []).filter(m => item ? m !== item.label : !labels[kind]?.includes(m));
  plan.partial = plan.missing.length > 0 || plan.items.some(i => i.status !== "done");
}

function retryButton(turn, step, cls, attrs) {
  const waiting = handlers.retrying?.(turn, step);
  const label = t(waiting ? "retry.busy" : "retry.step");
  return button(cls, "retry", label, () => handlers.onRetryStep(turn, step), {
    ...attrs, "aria-label": label + " · " + (fileTitle(step) || toolLabel(step.tool)),
    ...(waiting ? { disabled: "", "aria-busy": "true" } : {}),
  });
}

function renderFailedFile(turn, step) {
  const again = !!step.retryFailedOnce;
  return h(
    "div",
    { class: "notice notice-warn", role: "status" },
    icon("alert"),
    h(
      "div",
      { class: "notice-text" },
      h("strong", { dir:"auto", text: fileTitle(step).slice(0, 140) || t("retry.title") }),
      h("p", { text: t(again ? "retry.again" : "retry.text", { tool: toolLabel(step.tool) }) }),
      // the tool's own words, for one's own server's administrator only, folded
      again &&
        step.retryFailed &&
        h(
          "details",
          { class: "notice-details" },
          h("summary", {}, icon("chevron", "chev"), t("error.details")),
          h("pre", { text: step.retryFailed }),
        ),
    ),
    h(
      "div",
      { class: "notice-actions" },
      // tried once more and failed again: Bird writes the file again from the conversation (first), the same
      // generator stays one click away
      again &&
        handlers.onSuggest &&
        !busyNow() &&
        button("btn-primary btn-small", "send", t("retry.ask"), () => handlers.onSuggest(
          t("retry.ask.prompt", { tool: toolLabel(step.tool), n: turn.steps.indexOf(step) + 1 })), {
          "data-act": "retry-ask",
        }),
      retryButton(turn, step, again ? "btn-outline btn-small" : "btn-primary btn-small", { "data-retry": "1" }),
    ),
  );
}

const STATUS_ICON = { done: "check", empty: "minus", error: "alert", denied: "ban", awaiting: "shield", stopped: "pause" };

// Cache local blob URLs for the life of the page.
const shots = new Map();
function shotUrl(b64) {
  if (!shots.has(b64)) {
    try {
      shots.set(b64, URL.createObjectURL(new Blob([b64ToBytes(b64)], { type: "image/jpeg" })));
    } catch {
      shots.set(b64, "");
    }
  }
  return shots.get(b64);
}

// Bird's server supplies the image. Never load it from the site.
function browserCard(step) {
  const b = browserRead(step);
  if (!b) return null;
  const src = b.thumb ? shotUrl(b.thumb) : "";
  const url = safeUrl(b.url);
  return h(
    "figure",
    { class: "step-browser" },
    src &&
      h("img", {
        class: "step-browser-shot",
        src,
        width: "480",
        height: "300",
        loading: "lazy",
        decoding: "async",
        alt: t("steps.browser.alt", { site: b.site || b.title }),
      }),
    h(
      "figcaption",
      { class: "step-browser-cap" },
      h("span", { class: "step-browser-what" }, icon("read_page"), h("span", { text: t("steps.browser") })),
      b.title && h("span", { class: "step-browser-title", text: b.title }),
      h(
        "span",
        { class: "step-browser-src" },
        h("span", { text: t("steps.browser.source") }),
        url
          ? h("a", { href: url, target: "_blank", rel: "noopener noreferrer nofollow", text: b.site || hostOf(url) })
          : h("span", { text: b.site }),
      ),
      b.consent && h("span", { class: "step-browser-note", text: t("steps.browser.consent") }),
    ),
  );
}

function stepRow(turn, raw, asking) {
  const step = asking && raw.status === "running" ? { ...raw, status: "awaiting" } : raw;
  const page = pageStatus(step);
  const card = page === null && isRunStep(step) ? runCardOf(turn, step.index) : null;
  const sandbox = card && sandboxOf(step, card);
  const refused = step.status === "done" && networkDenied(card);
  const status = refused ? "denied" : !page || page === "verified" ? step.status : page === "issues" ? "error" : "info";
  const injection = (step.flags || []).includes("possible_injection");
  const statusIcon = { done: "check", empty: "minus", error: "alert", denied: "ban", awaiting: "shield", stopped: "pause", info:"info" }[
    status
  ];
  const what = target(step.tool, step.arguments);
  // Only render a console on expansion.
  const run = page === null && isRunStep(step) ? h("div", { class: "step-console" }) : null;
  const box = details(
    "step-box",
    turn.ui.stepOpen[step.index] ?? injection,
    (value) => (turn.ui.stepOpen[step.index] = value),
    [
      h("span", { class: "step-icon" }, icon(step.tool)),
      h(
        "span",
        { class: "step-title" },
        h("span", { class: "step-label", text: toolLabel(stepTool(step)) }),
        what && h("span", { class: "step-target", text: what }),
        sandbox && h("span", { class: "step-target step-sandbox", text: t(`sandbox.${sandbox}`) }),
        refused && h("span", { class: "badge badge-warn", "aria-hidden": "true", text: t("status.networkDenied") }),
        // Wrap retries inside the title on narrow screens.
        step.info?.ladder &&
          h("span", {
            class: "badge badge-auto badge-ladder",
            title: t("step.ladder.title"),
            text: t(`step.ladder.${step.info.ladder}`),
          }),
        !page && step.status === "error" && step.summary && step.info?.code && isFailure(step) && h("span", { class: "step-why", text: step.summary }),
      ),
      step.info?.label &&
        h("span", {
          class: "badge badge-src", // a fallback is a calm line in the step, never a warning
          title: step.info.fallback_from
            ? t("steps.fallback", { from: step.info.fallback_from, label: step.info.label })
            : t("steps.via", { label: step.info.label }),
          "aria-label": step.info.trail
            ? t("steps.trail", { trail: step.info.trail })
            : t("steps.via", { label: step.info.label }),
          text: step.info.label,
        }),
      browserRead(step) &&
        h("span", { class: "badge badge-src", title: t("steps.browser"), text: t("steps.browser.short") }),
      step.info?.auto &&
        !step.info?.ladder &&
        h("span", { class: "badge badge-auto", title: t("step.auto.title"), text: t("step.auto") }),
      injection &&
        h(
          "span",
          { class: "badge badge-warn badge-flag", title: t("steps.flagged") },
          icon("alert"),
          h("span", { class: "badge-flag-text", text: t("steps.flagged") }),
        ),
      h(
        "span",
        { class: "step-status" },
        step.status === "running"
          ? h("span", { class: "spinner", "aria-hidden": "true" })
          : icon(statusIcon || "check", `status-${status === "error" ? "failed" : status}`),
        step.status === "awaiting"
          ? h("span", { class: "step-await-text", text: t("status.awaiting") })
          : h("span", { class: "sr-only", text: t(refused ? "status.networkDenied" : page ? `wk.end.${page}` : `status.${step.status}`) }),
        step.status !== "running" &&
          sumDuration(step.seconds) &&
          h("span", { class: "num", text: sumDuration(step.seconds) }),
      ),
      icon("chevron", "chev"),
    ],
    h(
      "div",
      { class: "step-body" },
      injection &&
        h(
          "p",
          { class: "step-warning" },
          icon("shield"),
          h("span", { text: t("steps.injection") }),
        ),
      injection && step.flagged_excerpt && ignoredQuote(step),
      ...(page !== null ? [pageDetail(step, page)] : run ? [run] : isMcpStep(step) ? [mcpCard(step)] : stepLines(step)),
      browserCard(step),
      step.info?.fallback_from &&
        !step.info?.trail &&
        h("p", {
          class: "hint",
          text: t("steps.fallback", { from: step.info.fallback_from, label: step.info.label }),
        }),
      step.info?.trail &&
        step.status !== "error" &&
        h("p", { class: "hint step-trail", text: t("steps.trail", { trail: step.info.trail }) }),
      (step.repairs || []).length > 0 &&
        h("p", { class: "step-repairs" }, icon("check"), t("steps.repaired", { n: step.repairs.length })),
      step.status === "error" && unresolvedFiles(turn).includes(raw) &&
        retryButton(turn, raw, "btn-outline btn-small", { "data-retry-step": String(raw.index) }),
    ),
  );
  if (run) {
    const fill = () => {
      if (!box.open) return run.replaceChildren();
      // The console module loads lazily. Preserve the runner's error if it is unavailable.
      const el = heavy() ? lazy.mods.widgets.stepConsole(turn, step.index) : null;
      run.replaceChildren(...(el ? [el] : stepLines(step).filter(Boolean)));
    };
    fill();
    box.addEventListener("toggle", fill);
  }
  return h("li", { class: `step step-${status}${injection ? " step-flagged" : ""}` }, box);
}

function stepLines(step) {
  return [
    h("p", { class: "eyebrow", text: t("steps.args") }),
    h("dl", { class: "kv" }, argRows(step.arguments)),
    (step.preview || step.summary) && h("p", { class: "eyebrow", text: t("steps.result") }),
    step.summary && h("p", { class: "step-summary", text: step.summary }),
    step.preview && h("p", { class: "step-preview", text: step.preview }),
  ];
}

/**
 * Searches (or page readings) that followed each other, as ONE row: « 5 recherches » and the last query; open, each
 * one on its line with its quiet « nouvel essai · plus précis » note (never five equal rows: owner, 07/12/2026).
 */
function groupRow(turn, row, asking) {
  const first = row.steps[0];
  const last = row.steps[row.steps.length - 1];
  const n = row.steps.length;
  const search = row.kind === "search";
  const status = asking && row.status === "running" ? "awaiting" : row.status;
  const total = row.steps.reduce((sum, s) => sum + (s.seconds || 0), 0);
  const key = `g${first.index}`;
  // « 5 recherches »; pages: « Lecture de 2 pages » while it reads, then the ones really read (« 1 page lue »)
  const read = row.steps.filter((s) => s.status === "done").length;
  const label = search
    ? t("act.sum.search.many", { n })
    : row.status === "running" || !read
      ? t("act.read.many", { n })
      : t(read === 1 ? "act.sum.read.one" : "act.sum.read.many", { n: read });
  const lost = row.steps.filter(isFailure).pop();
  const shown = row.steps.filter((s) => !isFailure(s)).pop() || last; // the last query, the last page really read
  const tries = row.steps.map((step) => {
    const failed = isFailure(step);
    const note = [
      step.info?.ladder && (t(`step.ladder.${step.info.ladder}`) === `step.ladder.${step.info.ladder}` ? t("step.ladder") : t(`step.ladder.${step.info.ladder}`)),
      step.info?.label,
      browserRead(step) && t("steps.browser"),
      step.status === "empty" && t("status.empty"),
    ].filter(Boolean).join(" · "); // prettier-ignore
    return h(
      "li",
      { class: `try try-${step.status}` },
      h(
        "span",
        { class: "try-mark", "aria-hidden": "true" },
        step.status === "running" ? h("span", { class: "spinner" }) : icon(STATUS_ICON[step.status] || "check", `status-${failed ? "failed" : step.status}`),
      ),
      h(
        "div",
        { class: "try-text" },
        h("p", { class: "try-what", text: target(step.tool, step.arguments) || toolLabel(stepTool(step)) }),
        note && h("p", { class: "try-note", text: note }),
        failed && step.summary && h("p", { class: "step-summary try-note", text: step.summary }),
        h("span", { class: "sr-only", text: t(`status.${step.status}`) }),
      ),
    );
  });
  return h(
    "li",
    { class: `step step-group step-${status}` },
    details(
      "step-box",
      turn.ui.stepOpen[key] ?? false,
      (value) => (turn.ui.stepOpen[key] = value),
      [
        h("span", { class: "step-icon" }, icon(first.tool)),
        h(
          "span",
          { class: "step-title" },
          h("span", { class: "step-label", text: label }),
          h("span", { class: "step-target", text: target(shown.tool, shown.arguments) }),
          // a page that did not answer, a search engine down: said in the row, in the provider's calm sentence
          lost && lost.summary && lost.info?.code && h("span", { class: "step-why", text: `${target(lost.tool, lost.arguments)} — ${lost.summary}` }),
        ),
        h(
          "span",
          { class: "step-status" },
          status === "running"
            ? h("span", { class: "spinner", "aria-hidden": "true" })
            : icon(STATUS_ICON[status] || "check", `status-${status === "error" ? "failed" : status}`),
          h("span", { class: "sr-only", text: t(`status.${status}`) }),
          status !== "running" && sumDuration(total) && h("span", { class: "num", text: sumDuration(total) }),
        ),
        icon("chevron", "chev"),
      ],
      h("div", { class: "step-body" }, h("ol", { class: "tries", "aria-label": t(search ? "act.tries" : "act.pages") }, tries)),
    ),
  );
}

/** The harness turned a call down and Bird went on (activity-data.js isInternal): one muted line, no mark. */
function quietRow(row) {
  return h(
    "li",
    { class: "step step-quiet" },
    h("span", { class: "step-quiet-text", text: t(row.n > 1 ? "act.quiet.many" : "act.quiet", { tool: toolLabel(row.tool), n: row.n }) }),
  );
}

/** « 4 s · 310 jetons »: a reasoning's time and tokens, each only when the server said it (trace-data.js). The
 *  idea of Kimi CLI's « Thought for Xs · N tokens » (MoonshotAI, Apache-2.0); no code taken. */
export function thinkMeta(s, n) {
  return [s > 0 && fmtSeconds(s), n > 0 && t(n === 1 ? "trace.tokens.one" : "trace.tokens", { n: fmtInt(n) })]
    .filter(Boolean)
    .join(" · ");
}

/** The meta of a turn's whole reasoning (a pure reasoning's fold, its heading in the work line), "" when unsaid. */
const turnThinkMeta = (turn) => thinkMeta(thinkingSeconds(turn), thinkingTokens(turn));

/**
 * One reasoning of the trace, in its place among the steps: « Réflexion · 4 s · 310 jetons » and its first sentence;
 * folded by default, open: the whole text (plain text, never Markdown). ``live``: the reasoning being written now
 * (its last two lines, a spinner).
 */
function thoughtRow(turn, thought, key, live = false) {
  if (live) {
    return h(
      "li",
      { class: "step step-thought step-running", "data-thought": "live" },
      h(
        "div",
        { class: "thought-live" },
        h("span", { class: "step-icon" }, icon("spark")),
        h(
          "span",
          { class: "step-title" },
          h("span", { class: "step-label", text: t("trace.thinking") }),
          // the freshest words (hidden from screen readers: the polite « Réflexion… » announcement is enough)
          h("span", { class: "thought-tail", "aria-hidden": "true", text: thinkingTail(turn.thinkingLive, 220) }),
        ),
        h("span", { class: "step-status" }, h("span", { class: "spinner", "aria-hidden": "true" })),
      ),
    );
  }
  return h(
    "li",
    { class: "step step-thought step-done", "data-thought": String(thought.at) },
    details(
      "step-box",
      turn.ui.stepOpen[key] ?? false,
      (value) => (turn.ui.stepOpen[key] = value),
      [
        h("span", { class: "step-icon" }, icon("spark")),
        h(
          "span",
          { class: "step-title" },
          h("span", { class: "step-label", text: t("trace.thought") }),
          h("span", { class: "step-target thought-head", text: thoughtHead(thought.text) }),
        ),
        h(
          "span",
          { class: "step-status" },
          // « 4 s · 310 jetons », never « 0,0 s » (C3: a time under half a second is not said)
          (sumDuration(thought.s) || thoughtTokens(thought) > 0) &&
            h("span", {
              class: "num thought-meta",
              title: t("trace.took", { time: thinkMeta(sumDuration(thought.s) ? thought.s : 0, thoughtTokens(thought)) }),
              text: thinkMeta(sumDuration(thought.s) ? thought.s : 0, thoughtTokens(thought)),
            }),
        ),
        icon("chevron", "chev"),
      ],
      h("div", { class: "step-body" }, h("div", { class: "reasoning-body", text: thought.text })),
    ),
  );
}

/** The steps as the reader sees them: grouped (activity-data.js groupSteps), in the order they ran; with the 35B's
 *  reasonings (« thought » events) in their places between them: one trace, search → pages → thinking → code. */
function timeline(turn) {
  turn.ui.stepOpen = turn.ui.stepOpen || {};
  const asking = turn.status === "confirm";
  const rows = (steps) =>
    groupSteps(steps).map((row) =>
      row.quiet ? quietRow(row) : row.steps.length > 1 ? groupRow(turn, row, asking) : stepRow(turn, row.steps[0], asking),
    );
  const thoughts = thoughtsOf(turn);
  const live = turn.status === "running" && typeof turn.thinkingLive === "string" && thoughts.length > 0;
  const items = thoughts.length
    ? traceSegments(turn.steps, thoughts).flatMap((seg, i) =>
        seg.thought ? [thoughtRow(turn, seg.thought, `t${i}-${seg.thought.at}`)] : rows(seg.steps),
      )
    : rows(turn.steps);
  if (live) items.push(thoughtRow(turn, null, "", true));
  return h("ol", { class: `timeline${thoughts.length ? " trace" : ""}`, "aria-label": t(thoughts.length ? "trace.title" : "steps.title") }, items);
}

function renderSteps(turn) {
  if (!turn.steps.length) return null;
  const flagged = turn.steps.some((s) =>
    (s.flags || []).includes("possible_injection"),
  );
  const total = turn.steps.reduce((sum, s) => sum + (s.seconds || 0), 0);
  const n = turn.steps.length;
  const asking = turn.status === "confirm";
  return details(
    "steps",
    turn.ui.steps ??
      // open by itself while Bird works, folded again as soon as the answer streams (nothing to scroll past)
      ((turn.status === "running" && !turn.text && !turn.answer) || turn.status === "confirm" || flagged),
    (value) => (turn.ui.steps = value),
    [
      h(
        "span",
        { class: "steps-count" },
        // the same words as the line folded while the answer wrote (« 5 recherches · 1 page lue · 2 sources »), then
        // the time in the same line and style (C3: `action · n sources · durée ›`, never « 0,0 s »)
        summaryNodes(
          answerSummary(turn, {
            fallback: n === 1 ? t("steps.count.one") : t("steps.count.many", { n }),
            seconds: turn.status !== "running" && !asking ? total : 0,
          }),
        ),
      ),
      flagged &&
        h(
          "span",
          { class: "badge badge-warn" },
          icon("alert"),
          t("steps.flagged"),
        ),
      asking && h("span", { class: "badge badge-await" }, icon("shield"), t("steps.awaiting")),
      icon("chevron", "chev"),
    ],
    isWorkTurn(turn) ? workBody(turn) : timeline(turn),
  );
}

/** The sentence Bird ignored, quoted as plain text (never Markdown, never a link), with where it came from. */
function ignoredQuote(step) {
  const host = hostOf(String(step.arguments?.url || ""));
  return h(
    "figure",
    { class: "ignored" },
    h("figcaption", { class: "eyebrow", text: host ? t("steps.ignored.from", { host }) : t("steps.ignored") }),
    h("blockquote", { class: "ignored-text", text: String(step.flagged_excerpt) }),
  );
}

// — confirmation sheet

function renderConfirm(turn) {
  const c = turn.confirm;
  if (!c) return null;
  if (turn.status !== "confirm") {
    if (c.decision === undefined) return null;
    return h(
      "p",
      { class: `confirm-done confirm-${c.decision ? "yes" : "no"}` },
      icon(c.decision ? "check" : "ban"),
      t(c.decision ? "confirm.allowed" : "confirm.denied"),
    );
  }
  return h(
    "section",
    {
      class: "sheet",
      role: "group",
      "aria-labelledby": `confirm-${turn.id}`,
      "data-confirm": "1",
    },
    h(
      "header",
      { class: "sheet-head" },
      h("span", { class: "sheet-icon" }, icon("shield")),
      h("h3", { id: `confirm-${turn.id}`, text: t("confirm.title") }),
    ),
    h(
      "div",
      { class: "sheet-grid" },
      h(
        "div",
        null,
        h("p", { class: "eyebrow", text: t("confirm.what") }),
        h("p", { class: "sheet-tool" }, icon(c.tool), toolLabel(c.tool)),
        h("dl", { class: "kv kv-box" }, argRows(c.arguments)),
      ),
      h(
        "div",
        null,
        h("p", { class: "eyebrow", text: t("confirm.why") }),
        h("p", { class: "sheet-why", text: String(c.reason || "") }),
        ...turn.steps
          .filter((s) => s.flagged_excerpt && (s.flags || []).includes("possible_injection"))
          .slice(-1)
          .map((s) =>
            h(
              "details",
              { class: "sheet-ignored", open: !window.matchMedia("(max-width: 640px)").matches },
              h("summary", null, icon("chevron", "chev"), t("steps.ignored")),
              ignoredQuote(s),
            ),
          ),
        h("p", { class: "eyebrow", text: t("confirm.then") }),
        h(
          "ul",
          { class: "sheet-then" },
          // a Studio agent's MCP tool acts on that server, it does not prepare a draft here
          h("li", null, icon("check"), t(c.label ? "studio.confirm.allow" : "confirm.then.allow")),
          h("li", null, icon("ban"), t(c.label ? "studio.confirm.deny" : "confirm.then.deny")),
        ),
      ),
    ),
    h(
      "div",
      { class: "sheet-actions" },
      button(
        "btn-outline",
        null,
        t("confirm.deny"),
        () => handlers.onConfirm(turn, false),
        { "data-confirm-deny": "1" },
      ),
      button(
        "btn-quiet",
        null,
        t("confirm.refine"),
        () => handlers.onConfirm(turn, false, { refine: true }),
        { "data-confirm-refine": "1", title: t("confirm.refine.hint") },
      ),
      button(
        "btn-primary",
        null,
        t("confirm.allow"),
        () => handlers.onConfirm(turn, true),
        { "data-confirm-allow": "1" },
      ),
    ),
  );
}

// — result cards

const ICON_SRC = /^\/api\/icon\?d=[a-z0-9.-]+&s=[0-9a-f]{24}$/;
function monoHue(domain) {
  let x = 0;
  for (const ch of String(domain)) x = (x * 31 + ch.charCodeAt(0)) >>> 0;
  return x % 8;
}

function renderSources(turn) {
  const sources = turn.answer?.sources || [];
  if (!sources.length) return null;
  // « donne-moi tes sources »: the source cards module shows them (modules.js), with the same anchors
  if ((turn.answer?.widgets || []).some((w) => w?.type === "sourcecards")) return null;
  // « 3 sources »: a pill with the sites' marks; the list opens under it (and from a citation's bubble, answers.js)
  const panelId = `srcp-${turn.id}`;
  turn.ui = turn.ui || {};
  const open = Boolean(turn.ui.sourcesOpen);
  const marks = sources.slice(0, 3).map((source) => {
    const url = safeUrl(source.url);
    const domain = String(source.domain || (url ? hostOf(url) : ""));
    return h("span", { class: `src-pill-mark source-mono mono-${monoHue(domain)}`, "aria-hidden": "true", text: (domain[0] || "?").toUpperCase() });
  });
  const pill = h(
    "button",
    {
      type: "button",
      class: "src-pill",
      "aria-expanded": String(open),
      "aria-controls": panelId,
      "data-act": "sources",
      onclick: () => {
        const now = pill.getAttribute("aria-expanded") !== "true";
        setSourcesOpen(pill, now);
        turn.ui.sourcesOpen = now;
      },
    },
    h("span", { class: "src-pill-marks" }, marks),
    h("span", { class: "src-pill-text", text: sources.length === 1 ? t("src.pill.one") : t("src.pill.many", { n: sources.length }) }),
    icon("chevron", "src-pill-chev"),
  );
  return h(
    "section",
    { class: `sources${open ? " is-open" : ""}`, "aria-label": t("sources.title") },
    pill,
    h(
      "ol",
      { class: "source-list src-panel", id: panelId, hidden: !open },
      sources.map((source) => {
        if (source.kind === "kb" && source.kb) return kbSourceCard(turn, source); // the person's own documents
        const url = safeUrl(source.url);
        const title = String(source.title || source.url || "");
        const n = Number(source.n) || 0;
        const domain = String(source.domain || (url ? hostOf(url) : ""));
        const mono = h("span", { class: `source-mono mono-${monoHue(domain)}`, "aria-hidden": "true", text: (domain[0] || "?").toUpperCase() });
        const iconUrl = ICON_SRC.test(String(source.icon || "")) ? source.icon : null;
        const fav =
          iconUrl &&
          h("img", { class: "source-icon", src: iconUrl, width: "16", height: "16", alt: "", loading: "lazy", referrerpolicy: "no-referrer" });
        if (fav) {
          mono.hidden = true;
          fav.addEventListener("error", () => {
            fav.remove();
            mono.hidden = false;
          });
        }
        const meta = [domain, source.date && String(source.date)].filter(Boolean).join(" · ");
        return h(
          "li",
          { id: `src-${turn.id}-${n}`, tabindex: "-1", class: `source-card source-${source.kind || "web"}` },
          h("span", { class: "source-n num", text: String(n || "") }),
          h(
            "span",
            { class: "source-body" },
            url
              ? h("a", {
                  href: url,
                  target: "_blank",
                  rel: "noopener noreferrer",
                  referrerpolicy: "no-referrer",
                  text: title,
                })
              : h("span", { text: title }),
            url &&
              h(
                "span",
                { class: "source-host" },
                fav,
                mono,
                h("span", { text: meta }),
                source.kind === "gov" && h("span", { class: "badge badge-gov", text: t("src.public") }),
              ),
            source.snippet && h("span", { class: "source-snippet", text: String(source.snippet) }),
          ),
        );
      }),
    ),
  );
}

/** A passage of the person's documents (« Bases de connaissances »): its title opens the viewer at that passage on this
 * device (knowledge.js, the « bird:kb-open » event); no link leaves the page. */
function kbSourceCard(turn, source) {
  const n = Number(source.n) || 0;
  const kb = source.kb || {};
  const detail = { base: String(kb.base || ""), doc: String(kb.doc || ""), passage: String(kb.id || "") };
  const open = h("button", {
    type: "button",
    class: "source-kb-open",
    "data-kb-base": detail.base,
    "data-kb-doc": detail.doc,
    "data-kb-passage": detail.passage,
    text: String(source.title || ""),
    onclick: () => document.dispatchEvent(new CustomEvent("bird:kb-open", { detail })),
  });
  return h(
    "li",
    { id: `src-${turn.id}-${n}`, tabindex: "-1", class: "source-card source-kb" },
    h("span", { class: "source-n num", text: String(n || "") }),
    h(
      "span",
      { class: "source-body" },
      open,
      h("span", { class: "source-host" }, h("span", { class: "source-mono source-mono-kb", "aria-hidden": "true", text: "#" }), h("span", { text: t("kb.src.mine") })),
      source.snippet && h("span", { class: "source-snippet", text: String(source.snippet) }),
    ),
  );
}

function slideStrip(preview) {
  const slides = preview.slides || [];
  const card = (n, title, body, cls = "") =>
    h(
      "li",
      { class: `slide ${cls}`, "aria-label": t("files.slide.n", { n }) },
      h("div", { class: "slide-inner" }, h("p", { class: "slide-title", text: title }), body),
      h("span", { class: "slide-num num", "aria-hidden": "true", text: String(n) }),
    );
  return h(
    "ol",
    { class: "slide-strip", tabindex: "0", "aria-label": t("files.preview") },
    card(1, String(preview.title || ""), h("p", { class: "slide-sub", text: preview.subtitle || "" }), "slide-cover"),
    slides.map((s, i) => {
      const bullets = (s.bullets || []).filter((b) => String(b).trim());
      return card(
        i + 2,
        String(s.title || ""),
        bullets.length
          ? h(
              "ul",
              null,
              bullets.slice(0, 6).map((b) =>
                h("li", { class: /^(\s{2,}|-{1,2}\s|>\s?|◦)/.test(b) ? "sub" : "", text: String(b).replace(/^(\s+|-{1,2}\s|>\s?|◦\s?)/, "") }),
              ),
              bullets.length > 6 && h("li", { class: "more", text: t("files.more.bullets", { n: bullets.length - 6 }) }),
            )
          : null,
        bullets.length ? "" : "slide-section",
      );
    }),
  );
}

function filePreview(preview, onDownload, onEdit = null) {
  if (!preview || typeof preview !== "object") return null;
  if (preview.v === 2) {
    // what the file really holds (read back by the server), drawn in the file's own design
    if (preview.kind === "slides") {
      const deck = deckPreview(preview, { onDownload, onEdit });
      return deck && h("div", null, deck, preview.notes > 0 && h("p", { class: "hint", text: t("files.notes", { n: preview.notes }) }));
    }
    if (preview.kind === "document") return docPreview(preview, { onDownload, onEdit });
    if (preview.kind === "sheet") return sheetPreview(preview);
  }
  if (preview.kind === "slides") {
    const notes = (preview.slides || []).filter((s) => s.notes);
    return h(
      "div",
      null,
      slideStrip(preview),
      notes.length > 0 && h("p", { class: "hint", text: t("files.notes", { n: notes.length }) }),
    );
  }
  if (preview.kind === "document") {
    const doc = h("div", { class: "doc-preview" });
    const page = h("div", { class: "doc-page" }, h("p", { class: "doc-title", text: String(preview.title || "") }));
    for (const s of preview.sections || []) {
      page.append(h("p", { class: "doc-h", text: String(s.heading || "") }));
      const body = h("div", { class: "md md-small" });
      // Safe by construction: renderMarkdown escapes the model's text before emitting its own tags.
      body.innerHTML = renderMarkdown(String(s.content || ""));
      page.append(body);
    }
    doc.append(page);
    return doc;
  }
  if (preview.kind === "sheet") {
    const more = (preview.total_rows || 0) - (preview.rows || []).length;
    return h(
      "div",
      { class: "table-wrap", tabindex: "0" },
      h(
        "table",
        { class: "sheet-preview" },
        h(
          "thead",
          null,
          h(
            "tr",
            null,
            (preview.columns || []).map((c) =>
              h("th", { scope: "col", text: String(c) }),
            ),
          ),
        ),
        h(
          "tbody",
          null,
          (preview.rows || []).map((r) =>
            h(
              "tr",
              null,
              r.map((c) =>
                h("td", {
                  class: /^-?[\d\s.,]+$/.test(String(c)) ? "num al-right" : "",
                  text: String(c),
                  title: String(c), // the whole cell on hover: the preview shows one line of it
                }),
              ),
            ),
          ),
        ),
      ),
      more > 0 &&
        h("p", {
          class: "hint",
          text: t("files.more.rows", { n: fmtInt(more) }),
        }),
    );
  }
  return null;
}

// Track the exact file object, including when a turn is redrawn or two versions
// share the same name. The original preview keeps its open/closed state.
const cardFiles = new WeakMap();
let openFile;
function markOffice(file) {
  openFile=file;
  for (const card of document.querySelectorAll(".file-card"))
    card.classList.toggle("file-current",!!file && cardFiles.get(card)===file);
}

// A card and its shortcut in Livrables must open the same version, including a workbook
// whose name is reused. Keep download-only files available without promising an editor.
function fileActions(file, conv, upload = null) {
  const suffix = file.name.match(/\.([A-Za-z0-9]{1,5})$/)?.[0] || "";
  const safe = file.name.replace(/[^A-Za-z0-9._-]/g, "-");
  const name = safe.length > 120 ? safe.slice(0, 120 - suffix.length) + suffix : safe || "fichier";
  const ext = suffix.slice(1).toUpperCase();
  const p = file.preview || {};
  const type = file.mime || "application/octet-stream";
  const save = file.data ? () => {
    if (/^XLS[XM]?$/.test(ext) && file.wb?.patches?.length) {
      return import("./workbook.js").then(m => state.conv === conv && m.downloadWorkbook(file));
    }
    return download(name, type, new Blob([b64ToBytes(file.data)], { type }));
  } : null;
  // A generated Office file has a native source, even in older chats without a page
  // render. Importing it as a new canvas or rebuilding its plan loses the design.
  const office = ext === "DOCX" || ext === "PPTX";
  const review = (office && file.data) || (p.rendered && (p.pages?.length || p.slides?.length))
    ? () => import("./doc-review.js").then(m => state.conv === conv && m.openReview(file, save, conv, {
        upload, markOffice, onChange: turn => handlers.onChange?.(turn), download: next => fileActions(next, conv).save,
      })) : null;
  const sheet = /^(XLSX|XLSM|XLS)$/.test(ext) && file.data && !file.workbook_too_large &&
    (activeMode() !== "server" || file.data.length <= 2800000)
    ? () => import("./workbook.js").then(m => state.conv === conv && m.openDelivered(file.name, { source: file })) : null;
  return { name, ext, save, review, office, sheet };
}

const OUTPUT_ICON = {
  deck: "make_slides", document: "make_document", sheet: "make_sheet", mail: "draft_email",
  code: "code", page: "web_search", file: "file",
};
const OUTPUT_ALIASES = { deck: "pptx PowerPoint", document: "docx Word", sheet: "Excel", code: "projet project" };
const outputTerms = (s) => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

/** Search is local to this conversation. Render metadata only, never a second file preview. */
export function openDeliverables(conv, tools) {
  const dialog = $("deliverables");
  const body = $("deliverables-body");
  const list = outputsOf(conv);
  const turns = new Map();
  for (const turn of conv.turns) if (turn.role === "assistant") turns.set(turn.id, { turn, n: turns.size + 1 });
  const go = (action) => () => {
    dialog.returnTo = null; // focus belongs to the target, not the header button
    dialog.close();
    if (state.conv === conv) action();
  };
  const rows = list.map((d) => {
    const { turn, n } = turns.get(d.turn) || {};
    const file = turn?.files?.[d.index];
    const f = file && fileActions(file, conv);
    const kind = d.kind === "file" ? t("deliv.kind.file") : t(`cx.deliv.kind.${d.kind === "document" ? "doc" : d.kind}`);
    const name = d.name || kind;
    const to = d.type === "mail" && [].concat(turn?.answer?.draft_email?.to || []).join(", ");
    const meta = [
      kind, d.version > 1 && t("cx.deliv.versions", { n: d.version }), to && t("cx.deliv.mail.to", { to }),
      f && file.name !== name && file.name, d.team && t("deliv.team"),
      file && t("cx.deliv.answer", { n }),
      file?.workbook_too_large && t("cx.deliv.download"),
      file && (handlers.fileState?.has(file) ? t(handlers.fileState.get(file)) :
        !file.data && t(file.error === "too_large" ? "files.toolarge" : "deliv.lost")),
    ].filter(Boolean).join(" · ");
    const show = () => {
      drawAll(); // the first exchanges of long chats may not have been drawn yet
      const el = document.querySelector(`[data-turn="${CSS.escape(String(d.turn))}"]`);
      const card = el?.querySelector(f ? `.file-card[data-file-index="${d.index}"],.widget-image[data-file="${CSS.escape(f.name)}"]` : ".email-card") || el;
      card?.scrollIntoView({ block: "center", behavior: smooth() });
      card?.querySelector("button")?.focus({ preventScroll: true });
    };
    const open = d.aid ? () => lazy.load().then(m => state.conv === conv && m.canvas.open(d.aid))
      : f?.sheet || f?.review;
    const action = t(open ? "cx.deliv.open" : "deliv.show");
    const row = h("li", { class: "deliv-item", "data-output": d.id },
      h("button", {
        class: "deliv-main", type: "button", "data-deliv": open ? "open" : "show",
        title: d.at > 1e11 ? `${action} · ${fmtDate(d.at)}` : action,
        "aria-label": `${action} · ${name} · ${meta}`, onclick: go(open || show),
      },
        h("span", { class: `deliv-ic is-${d.kind}` }, icon(OUTPUT_ICON[d.kind])),
        h("span", { class: "deliv-text" },
          h("span", { class: "deliv-name", text: name }),
          h("span", { class: "deliv-meta", text: meta })),
        open && f ? null : icon(open ? "chevron" : "chat")),
      open && f && button("btn-quiet btn-icon", "chat", `${t("deliv.show")} · ${file.name}`, go(show), { "data-deliv": "show" }),
      f?.save && button("btn-quiet btn-icon", "download", `${t("files.download")} · ${file.name} · ${t("cx.deliv.answer", { n })}`, f.save, { "data-deliv": "download" }),
    );
    return { row, text: outputTerms([name, meta, OUTPUT_ALIASES[d.kind]].join(" ")) };
  });
  const ul = h("ul", { class: "deliv-list" }, rows.map(r => r.row));
  const status = h("p", { class: "hint", role: "status", text: list.length ? "" : t("deliv.empty") });
  // A slow local restore can finish while someone is filtering the list.
  const active = document.activeElement;
  const prior = body.querySelector("input");
  const key = active.closest(".deliv-item")?.dataset.output;
  const scroll = body.querySelector("ul")?.scrollTop;
  let next;
  body.replaceChildren();
  if (list.length > 4) {
    const label = t("cx.deliv.search");
    const search = h("input", { type: "search", placeholder: label, "aria-label": label });
    search.addEventListener("input", () => {
      const words = outputTerms(search.value.trim()).split(/\s+/);
      let n = 0;
      for (const { row, text } of rows) {
        row.hidden = !words.every(word => text.includes(word));
        if (!row.hidden) n++;
      }
      ul.scrollTop = 0;
      status.className = n ? "sr-only" : "hint";
      status.textContent = n ? `${n} / ${list.length}` : t("cx.deliv.none");
    });
    body.append(h("label", { class: "deliv-search" }, icon("search"), search));
    if (prior) {
      search.value = prior.value;
      search.setSelectionRange(prior.selectionStart, prior.selectionEnd);
      search.dispatchEvent(new Event("input"));
      if (active === prior) next = search;
    }
  }
  body.append(ul, status);
  if (!state.busy && !$("composer-input").value.trim())
    body.append(button("btn-quiet deliv-more", "plus", t("qa.more"), go(tools), { "data-deliv": "tools" }));
  if (!dialog.open) {
    dialog.returnTo = document.activeElement;
    dialog.showModal();
  } else {
    const same = rows.find(r => !r.row.hidden && r.row.dataset.output === key);
    const area = same?.row || (!key && body);
    if (area && active.dataset.deliv) next = area.querySelector(`[data-deliv="${CSS.escape(active.dataset.deliv)}"]`);
    (next || same?.row.querySelector("button"))?.focus({ preventScroll: true });
    if (scroll) ul.scrollTop = scroll;
  }
}

// A widget can arrive before its JPEG, or survive a redraw. Keep the ordinary file
// card until this exact file is both visible and downloadable in the same answer.
function imageDownloadReady({ target: img }) {
  const file = img._birdImageFile;
  if (!file?.data || !img.naturalWidth) return;
  const widget = img.closest('.widget-image[data-state="ok"]');
  const save = widget?.querySelector('[data-act="image-download"]:enabled');
  if (!save) return;
  for (const card of widget.closest(".turn-bird")?.querySelectorAll(".file-card") || []) {
    if (cardFiles.get(card) !== file) continue;
    widget.dataset.file = file.name;
    if (card.contains(document.activeElement)) save.focus({ preventScroll: true });
    const group = card.parentElement;
    card.remove();
    if (!group.childElementCount) group.remove();
  }
}

// An additional answer may displace an earlier file. Refresh only the notice,
// preserving focus, previews and the download button on every visible card.
const historyNotes = new WeakMap();
fileHistoryListeners.add(() => {
  for (const card of document.querySelectorAll(".file-card")) historyNotes.get(card)?.();
});

function renderFiles(turn) {
  if (!turn.files?.length) return null;
  const inCanvas = turn.answer?.canvas?.files || []; // a Word document is one card: the canvas card
  // one spreadsheet (workbook/made.py): a workbook Bird made is one card too, the Classeur's (workbook.js)
  const inClasseur = turnCards(turn, state.conv)
    .filter((w) => w?.type === "workbook" && typeof w.made?.file === "string")
    .map((w) => w.made.file);
  const turns = state.conv.turns;
  const { groups, scripts } = deliveryView(turn, turns[turns.indexOf(turn) - 1], [...inCanvas, ...inClasseur]);
  if (!groups.length && !scripts.length) return null;
  const files = groups.map(g => turn.files[g.index]);
  lazy.sheet("delivery.css");
  turn.ui.fileOpen = turn.ui.fileOpen || {};
  return h(
    "div",
    { class: "cards" },
    groups.map(function renderCard({index, indexes}, i) {
      const file = turn.files[index];
      files[i] = file;
      const { name, ext, save, review, office, sheet } = fileActions(file, state.conv);
      const p = file.preview || {};
      // Keep the readable filename in the conversation. Download names stay portable.
      const title = p.title || (/^[\p{L}\p{M}\d ._()-]{1,120}$/u.test(file.name) ? file.name : name);
      // Similar-looking files with distinct bytes stay editable. Identify them even when the titles match.
      const variants = files.filter(f => (f.preview?.title || f.name) === title);
      const variant = variants.length > 1 ? variants.indexOf(file) + 1 : 0;
      const en = state.prefs.lang === "en";
      const picker = indexes.length > 1 && h("select", {
        class: "deck-versions", title: file.name,
        "aria-label": (en ? "File version" : "Version du fichier") + " · " + title,
        onchange: e => {
          const next = indexes[e.target.selectedIndex];
          if (next == null || next === index) return;
          (turn.ui.deckPicks ||= new WeakMap()).set(turn.files[indexes.at(-1)], turn.files[next]);
          const replacement = renderCard({index: next, indexes}, i);
          const slide = card.querySelector(".deck")?.slideIndex;
          card.replaceWith(replacement);
          if (slide != null) replacement.querySelector(".deck")?.go(slide);
          replacement.querySelector(".deck-versions").focus({preventScroll:true});
          announce(t("cx.ver.shown", {at:indexes.indexOf(next)+1, n:indexes.length}));
        },
      }, indexes.map((id, j) => h("option", {
        selected: id === index, value: id, title: turn.files[id].name,
        text: t("cx.ver.label", {at:j+1, n:indexes.length}),
      })));
      const slideCount = p.v === 2 ? p.total || 0 : (p.slides || []).length;
      const sections = p.kind === "document" && (p.v === 2
        ? (p.blocks || []).filter(b => b?.k === "h" && b.l === 1).length : p.sections?.length || 0);
      const meta =
        p.pages?.length ? (p.total || p.pages.length) + ((p.total || p.pages.length) === 1 ? " page" : " pages") :
        p.kind === "slides"
          ? (slideCount===1 ? (en ? "1 slide" : "1 diapositive") : t("files.slides", { n:slideCount }))
          : p.kind === "document"
            ? (sections === 1 ? "1 section" : t("files.sections", { n: sections }))
            : p.kind === "sheet"
              ? [
                  t("files.rows", { n: p.total_rows || 0 }),
                  (p.columns || []).length > 1 && t("files.cols", { n: p.columns.length }),
                ]
                  .filter(Boolean)
                  .join(" · ")
              : "";
      const kind =
        {
          kpi: "dashboard",
          slides: "make_slides",
          document: "make_document",
          sheet: "make_sheet",
        }[p.kind] || "file";
      const edit = !office && p.v === 2 && p.plan ? () => lazy.load().then((m) => m.editor.openEditor(file, { onDone: () => handlers.onChange?.(turn) })) : null;
      const kpi = p.kind === "kpi" && ext === "PPTX";
      const preview = kpi ? h("div", {class:"kd-report"}) : filePreview(p, save, edit);
      if (kpi) import("./kpi.js").then(m => m.showReport(preview, p)).catch(() => preview.remove());
      const actions = (review || sheet) && h("div", { class: "file-actions" },
        sheet ? button("btn-primary btn-small", "make_sheet", t("att.sheet.open"),
          sheet,
          { "data-act": "open-workbook", "aria-label": t("att.sheet.label", { name: file.name }) }) : null,
        review && office ? button("btn-primary btn-small", save ? "edit" : "expand", t(save ? "att.docx.open" : "files.preview"),
          review, { "data-act": "open-office" }) :
        review ? button("btn-outline btn-small", "expand", p.kind === "slides"
          ? (en ? "Review by slide" : "Réviser par diapositive") : (en ? "Review by page" : "Réviser par page"),
          review) : null,
        review && h("span",{class:"file-status",text: en ? "Open in editor" : "Ouvert dans l’éditeur"}));
      const card = h(
        "section",
        { class: `card file-card${p.v === 2 ? ` file-${p.kind}` : ""}`, "data-file": name, "data-file-index": index },
        h(
          "header",
          { class: "card-head" },
          h("span", { class: "card-icon" }, icon(kind)),
          h(
            "div",
            { class: "card-title" },
            file.recoveredByRetry && file.data && !file.nativeEdit &&
              h("p", { class: "step-repairs", "data-recovered": "" }, icon("check"), t("retry.recovered")),
            h("p", { class: "card-name", text: title, title }),
            h("p", {
              class: "card-meta",
              text: [ext, variant && (en ? "File " : "Fichier ") + variant + "/" + variants.length,
                meta, file.size ? fmtBytes(file.size) : ""]
                .filter(Boolean)
                .join(" · "),
            }),
          ),
          picker,
          actions || null,
          save
            ? button((actions ? "btn-quiet btn-icon" : "btn-primary")+" btn-small card-dl", "download", t("files.download"), save, {
                "aria-label": t("files.download"), // the label is hidden on a phone, the name stays
              })
            : null,
        ),
        handlers.fileState?.has(file) ?
          h("p", { class: "card-note", role: "status", [file.data ? "data-local-only" : "data-restoring"]: "" },
            icon("info"), t(handlers.fileState.get(file))) :
        !file.data &&
          h(
            "p",
            { class: "card-note" },
            icon("info"),
            t(file.error === "too_large" ? "files.toolarge" : "files.lost"),
          ),
        kpi ? preview : preview &&
          details(
            "card-preview",
            turn.ui.fileOpen[i] ?? (!variant || variant === variants.length),
            (v) => (turn.ui.fileOpen[i] = v),
            [icon("chevron", "chev"), t("files.preview")],
            preview,
          ),
      );
      if (accountHistory && file.data?.length > KEEP_FILE_B64 && !handlers.fileState?.has(file)) {
        const id = state.conv.id;
        const note = h("p", { class: "card-note", role: "status", "data-local-only": "" }, icon("info"),
          en ? "This file isn’t saved in your history. Download it before closing this tab." :
            "Ce fichier n’est pas enregistré dans l’historique. Téléchargez-le avant de fermer cet onglet.");
        const refresh = () => {
          if (accountFile(turn, file) && !fileInTab(id, turn, index)) note.remove();
          else if (!note.parentNode) card.firstChild.after(note);
        };
        historyNotes.set(card, refresh);
        refresh();
      }
      cardFiles.set(card,file);
      if (file===openFile) card.classList.add("file-current");
      return card;
    }),
    scripts.length > 0 && details("card-preview edit-scripts", turn.ui.scriptsOpen ?? false,
      open => (turn.ui.scriptsOpen = open),
      [icon("chevron", "chev"), (state.prefs.lang === "en" ? "Edit scripts" : "Scripts de modification") + ` (${scripts.length})`],
      scripts.map(file => button("btn-quiet btn-small", "download", file.name,
        fileActions(file, state.conv).save, { title: file.name, "aria-label": t("files.download") + " · " + file.name }))),
  );
}

// « [Prénom] », « [date] »: the blanks the draft leaves to the user, marked so they are not sent as they are
function fillMarks(text) {
  return text
    .split(/(\[[^[\]\n]{1,40}\])/)
    .map((part, i) => (i % 2 ? h("mark", { class: "email-fill", title: t("email.fill"), text: part }) : part));
}

// a quiet dashed pill: what is still to add before the mail can leave
const missingPill = (key) => h("span", { class: "email-missing" }, icon("plus"), h("span", { text: t(key) }));

function renderEmail(turn) {
  const draft = turn.answer?.draft_email;
  if (!draft || typeof draft !== "object") return null;
  const to = Array.isArray(draft.to)
    ? draft.to.join(", ")
    : String(draft.to ?? "");
  const subject = String(draft.subject ?? "");
  const body = String(draft.body ?? "");
  // a bare name ("Marc Petit") is not an address: shown to complete, never put in the mailto: link
  const isAddress = (s) => /^[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+$/.test(s);
  // "Marc <marc@example.fr>" keeps only the address in angle brackets
  const parts = to
    .split(",")
    .map((s) => s.trim())
    .map((s) => (s.match(/<([^<>\s]+@[^<>\s]+)>$/) || [null, s])[1])
    .filter(Boolean);
  // a placeholder the model wrote in place of a recipient (« [destinataires] », « <nom> », « à compléter ») is not
  // a name: the card says plainly that a recipient is to add
  const isPlaceholder = (s) =>
    /^[[<{(].*[\]>})]$/.test(s) || /^(destinataires?|recipients?|à compléter|to complete|tbd|\?+|…|\.\.\.)$/i.test(s);
  const names = [String(draft.to_hint ?? ""), ...parts.filter((s) => !isAddress(s))]
    .flatMap((s) => s.split(","))
    .map((s) => s.trim())
    .filter((s) => s && !isPlaceholder(s));
  const addresses = parts.filter(isAddress);
  // no first name known (« Votre ton »): the draft ends at its closing line and the card asks for the signature; the
  // copy and the mailto: link carry what is typed there, never a « [Votre nom] » left in the text
  turn.ui = turn.ui || {};
  // the signature typed on an earlier version of this draft stays on the next ones (review 04/12/2026)
  if (draft.signature_missing && turn.ui.signature === undefined) {
    const before = (state.conv?.turns || []).slice(0, Math.max(0, (state.conv?.turns || []).indexOf(turn)));
    const typed = before
      .filter((x) => x?.answer?.draft_email && typeof x.ui?.signature === "string" && x.ui.signature.trim())
      .pop();
    if (typed) turn.ui.signature = typed.ui.signature;
  }
  const signed = () => {
    const sig = String(turn.ui.signature ?? "").trim();
    return draft.signature_missing && sig ? `${body.replace(/\s+$/, "")}\n${sig}` : body;
  };
  // A mailto: link the user chooses to click. It only opens their own mail app with the draft: nothing is sent.
  const mailtoOf = () =>
    `mailto:${addresses.map((s) => encodeURIComponent(s)).join(",")}?subject=${encodeURIComponent(subject)}` +
    `&body=${encodeURIComponent(signed())}`;
  const mailto = mailtoOf();
  let mailLink = null;
  const sigField =
    draft.signature_missing &&
    h(
      "label",
      { class: "email-sign" },
      h("span", { class: "email-sign-label", text: t("email.sign") }),
      h("input", {
        type: "text",
        class: "email-sign-input",
        autocomplete: "name",
        maxlength: "60",
        value: String(turn.ui.signature ?? ""),
        placeholder: t("email.sign.ph"),
        "aria-label": t("email.sign.aria"),
        oninput: (e) => {
          turn.ui.signature = e.target.value;
          if (mailLink) mailLink.href = mailtoOf();
        },
      }),
    );
  // continuity: each change to the draft is its next version; the earlier ones stay one tap away on the card
  const version = Math.max(1, Number(draft.version) || 1);
  const all = state.conv?.turns || [];
  const here = all.indexOf(turn);
  const earlier =
    version > 1 && here > 0
      ? all
          .slice(0, here)
          .filter((x) => x?.answer?.draft_email && typeof x.answer.draft_email === "object")
          .slice(-(version - 1))
          .map((x, i, arr) => ({ n: version - arr.length + i, d: x.answer.draft_email }))
      : [];
  return h(
    "section",
    { class: "card email-card", "aria-label": t("email.title"), "data-version": String(version) },
    h(
      "header",
      { class: "card-head" },
      h("span", { class: "card-icon" }, icon("draft_email")),
      h(
        "div",
        { class: "card-title" },
        h(
          "p",
          { class: "card-name" },
          h("span", { text: subject || t("email.title") }),
          version > 1 && h("span", { class: "email-version", text: t("email.version", { n: version }) }),
        ),
        h(
          "p",
          { class: "card-meta email-to", "data-email-to": addresses.length ? "set" : "missing" },
          h("span", { text: `${t("email.to")} ` }),
          // the addresses, then each name with its own « adresse à ajouter »: a name never reads as a real recipient
          // (it is not in the mailto: link); nobody at all reads « destinataire à ajouter »
          addresses.length || names.length
            ? [...addresses, ...names].flatMap((who, i, all) => {
                // the comma stays with the recipient before it: a line never starts with « , »
                const sep = i < all.length - 1 ? "," : "";
                return [
                  i ? " " : null,
                  i < addresses.length
                    ? h("span", { class: "email-addr" }, who + sep)
                    : h("span", { class: "email-name" }, who, " ", missingPill("email.to.noaddr"), sep),
                ];
              })
            : missingPill("email.to.missing"),
        ),
      ),
    ),
    h("div", { class: "email-body" }, fillMarks(body)),
    sigField,
    earlier.length > 0 &&
      details(
        "email-versions",
        Boolean(turn.ui.versionsOpen),
        (v) => (turn.ui.versionsOpen = v),
        [icon("chevron", "chev"), t("email.versions", { n: earlier.length })],
        ...earlier
          .slice()
          .reverse()
          .map(({ n, d }) =>
            h(
              "div",
              { class: "email-version-old", "data-version": String(n) },
              h("p", { class: "email-version-head", text: t("email.version", { n }) }),
              h("div", { class: "email-body" }, fillMarks(String(d.body ?? ""))),
            ),
          ),
      ),
    h(
      "div",
      { class: "card-actions" },
      button("btn-outline btn-small", "copy", t("email.copy.subject"), () =>
        copyText(subject),
      ),
      button("btn-outline btn-small", "copy", t("email.copy.body"), () =>
        copyText(signed()),
      ),
      mailto.length < 1900 &&
        (mailLink = h(
          "a",
          {
            class: "btn btn-outline btn-small",
            href: mailto,
            "data-mailto": "1",
          },
          icon("mail"),
          h("span", { class: "btn-label", text: t("email.open") }),
        )),
    ),
    h(
      "p",
      { class: "card-note" },
      icon("ban"),
      h("span", { text: t("email.notsent") }),
    ),
  );
}

// — the receipt (resource meter)
// Keep routing metadata out of the consumption UI and Markdown, including for saved turns.

export function meterRows(usage) {
  const demo = usage.tokens_kind === "scripted";
  const gi = usage.energy_basis?.grid_g_per_kwh ?? state.health?.grid_intensity_g_per_kwh;
  const energy = hasEnergy(usage);
  const tokenKind = demo
    ? "scripted"
    : usage.tokens_kind === "estimated"
      ? "estimated"
      : "counted";
  const tokenWhy = (key) =>
    demo
      ? "why.tokens.demo"
      : usage.tokens_kind === "estimated"
        ? "why.tokens.estimated"
        : key;
  return [
    [
      "row.prompt",
      fmtInt(usage.prompt_tokens),
      tokenKind,
      tokenWhy("why.prompt"),
    ],
    [
      "row.completion",
      fmtInt(usage.completion_tokens),
      tokenKind,
      tokenWhy("why.completion"),
    ],
    // of the tokens written, the reasoning's: the sum of the trace's « Réflexion · N jetons » (agent.think_tokens)
    reasoningTokens(usage) > 0 && [
      "row.reasoning",
      fmtInt(reasoningTokens(usage)),
      demo ? "scripted" : "estimated",
      demo ? "why.tokens.demo" : "why.reasoning",
    ],
    ["row.seconds", fmtSeconds(usage.seconds), "measured", "why.seconds"],
    typeof usage.first_token_seconds === "number" && [
      "row.first",
      fmtSeconds(usage.first_token_seconds),
      "measured",
      "why.first",
    ],
    ["row.tools", fmtInt(usage.tool_calls), "counted", "why.tools"],
    [
      "row.fetched",
      fmtBytes(usage.bytes_fetched),
      demo ? "scripted" : "counted",
      demo ? "why.fetched.demo" : "why.fetched",
    ],
    energy
      ? [
          "row.energy",
          fmtEnergy(usage.energy_wh, usage.energy_kind),
          usage.energy_kind,
          ...energyWhy(usage),
        ]
      : [
          "row.energy",
          t("meter.energy.none.long"),
          "unavailable",
          demo ? "why.energy.demo" : "why.energy.none",
        ],
    energy && typeof usage.co2_g === "number"
      ? [
          "row.co2",
          fmtCo2(usage.co2_g),
          "estimated",
          usage.energy_basis?.grid_reference === "fr-rte-2025" ? "why.co2.france" : "why.co2",
          { gi: gi ?? "?" },
        ]
      : [
          "row.co2",
          t("co2.none"),
          "unavailable",
          energy ? "why.co2.nogrid" : "why.co2.noenergy",
        ],
    [
      "row.thinking",
      usage.thinking ? t("yes") : t("no"),
      "configured",
      usage.thinking ? "why.thinking.on" : "why.thinking.off",
    ],
  ];
}

/** The sources of the figures a turn was priced with: those of the model named in its basis (a Bird 35B turn shows
 * Bird 35B's, never Bird S 4B's); the deployment's own figures only for a turn that names no model. */
export function energySources(model) {
  if (model) {
    const m = (state.health?.models || []).find((x) => x && x.id === model);
    return Array.isArray(m?.energy?.sources) ? m.energy.sources : [];
  }
  return state.health?.energy?.tokens?.sources || [];
}

/** The explanation of the energy row: [i18n key, vars, links]. */
function energyWhy(usage) {
  const b = usage.energy_basis || {};
  if (usage.energy_method === "power_time")
    return [
      "why.energy.power",
      { s: fmtSig(b.busy_seconds || 0), pue: fmtSig(b.pue || 1) },
    ];
  if (usage.energy_method === "tokens") {
    const range =
      typeof b.low_wh === "number" && typeof b.high_wh === "number"
        ? t("why.energy.tokens.range", { low: fmtEnergy(b.low_wh), high: fmtEnergy(b.high_wh) })
        : "";
    const scope = b.serving_overhead
      ? t("why.energy.tokens.scope", { k: fmtSig(b.serving_overhead) })
      : "";
    // a model whose GPU time per token was measured on its own server says so (its date)
    const own = b.model ? (state.health?.models || []).find((x) => x && x.id === b.model) : null;
    const measured = own?.energy?.measured;
    return [
      b.profile === "a100" ? "why.energy.tokens.scenario" :
        b.profile === "operator" ? "why.energy.tokens.operator" :
          measured ? "why.energy.tokens.measured" : "why.energy.tokens",
      {
        date: measured ? fmtDay(measured, state.prefs.lang) : "",
        out: fmtInt(b.output_tokens ?? usage.completion_tokens),
        in: fmtInt((b.input_tokens ?? usage.prompt_tokens) - (b.cached_tokens || 0)),
        whout: fmtSig(b.wh_per_1k_out ?? 0),
        whin: fmtSig(b.wh_per_1k_in ?? 0),
        cached: b.cached_tokens > 0 ? t("why.energy.tokens.cached", { n: fmtInt(b.cached_tokens) }) : "",
        scope,
        range,
      },
      b.profile ? [] : energySources(b.model).filter((s) => safeUrl(s.url)),
    ];
  }
  return [`why.energy.${usage.energy_kind}`, { source: usage.energy_source || "?" }];
}

export function meterTable(usage) {
  const model = receiptModel(usage);
  return h(
    "table",
    { class: "meter-table" },
    h(
      "tbody",
      null,
      model && h(
        "tr",
        null,
        h("th", { scope: "row", text: t("row.model") }),
        h("td", { class: "meter-value", colspan: 2 }, h("span", { class: "num", text: model })),
      ),
      meterRows(usage).filter(Boolean).map(([label, value, kind, why, vars, links]) =>
        h(
          "tr",
          { class: `kind-${kind}` },
          h("th", { scope: "row", text: t(label) }),
          h(
            "td",
            { class: "meter-value" },
            h("span", { class: "num", text: value }),
            h("span", { class: `tag tag-${kind}`, text: t(`kind.${kind}`) }),
          ),
          h(
            "td",
            { class: "meter-why" },
            t(why, vars),
            links?.length
              ? [
                  ` ${t("why.energy.sources")} `,
                  links.map((s, i) => [
                    i ? ", " : "",
                    h("a", { href: s.url, target: "_blank", rel: "noopener noreferrer", text: s.label }),
                  ]),
                  ".",
                ]
              : null,
          ),
        ),
      ),
    ),
  );
}

/** The latest answer shows its full receipt; earlier ones fold it into a one-line chip that expands in place. */
function renderReceipt(turn, isLast = true) {
  const u = turn.usage;
  if (!u) return null;
  // every answer, the latest included: one discreet line; the full receipt opens on demand
  const open = !!turn.ui.receipt;
  const energy = hasEnergy(u) ? `${fmtEnergy(u.energy_wh, u.energy_kind)} · ` : "";
  const id = `rc-${turn.id}`;
  const level = flightTag(turn); // a quick answer: its level here (« Rapide · »), not a header above the answer
  const chip = h(
    "button",
    {
      class: "receipt-chip",
      type: "button",
      ...(level ? { title: level.title } : {}),
      "aria-expanded": String(open),
      "aria-controls": id,
      onclick: () => {
        turn.ui.receipt = !turn.ui.receipt;
        updateTurn(turn);
        document.querySelector(`[data-turn="${turn.id}"] .receipt-chip`)?.focus();
      },
    },
    icon("leaf"),
    h("span", { class: "receipt-chip-text num" }, `${level ? `${level.text} · ` : ""}${energy}${u.tokens_kind === "estimated" ? "≈ " : ""}${fmtInt(u.prompt_tokens + u.completion_tokens)} ${t("meter.tokens")} · ${fmtSeconds(u.seconds)}${speed(u)}`),
    u.tokens_kind === "scripted" && h("span", { class: "tag tag-scripted", text: t("kind.scripted") }),
    icon("chevron", "chev"),
  );
  return h("div", { class: `receipt-fold${open ? " is-open" : ""}` }, chip, open && h("div", { id }, fullReceipt(turn)));
}

/** « · 84 jetons/s »: the answer's own writing speed, when the backend counted its tokens and timed its generations
 * (never for an estimate or a scripted demo answer). */
export function speed(u) {
  const out = Number(u?.completion_tokens) || 0;
  const s = Number(u?.generation_seconds) || 0;
  if (!out || s < 0.5 || u.tokens_kind === "estimated" || u.tokens_kind === "scripted") return "";
  return ` · ${t("meter.tps", { n: fmtInt(Math.round(out / s)) })}`;
}

/** Of the tokens written, those spent reasoning (usage.reasoning_tokens, birds/harness/meter.py), never more than
 * all the tokens written; 0 when the server did not say (an older turn, a turn without reasoning). */
export function reasoningTokens(u) {
  const n = Number(u?.reasoning_tokens);
  return Number.isInteger(n) && n > 0 ? Math.min(n, Number(u.completion_tokens) || 0) : 0;
}

function fullReceipt(turn) {
  const u = turn.usage;
  const energy = hasEnergy(u);
  const figure = (value, label, sub, cls = "", tag = null) => {
    const v = h("span", { class: "fig-value num", text: value });
    const l = h("span", { class: "fig-label", text: cls.includes("fig-none") ? `${label} :` : label });
    return h("div", { class: `fig ${cls}` }, cls.includes("fig-none") ? [l, v] : [v, l], tag, sub && h("span", { class: "fig-sub", text: sub }));
  };
  const chips = [
    u.tool_calls === 0
      ? t("meter.tools.zero")
      : u.tool_calls === 1
        ? t("meter.tools.one")
        : t("meter.tools.many", { n: u.tool_calls }),
    u.bytes_fetched > 0 && t("meter.fetched", { v: fmtBytes(u.bytes_fetched) }),
    t(u.thinking ? "meter.thinking.on" : "meter.thinking.off"),
  ].filter(Boolean);
  return h(
    "section",
    { class: "receipt", "aria-label": t("meter.label") },
    h(
      "div",
      { class: "receipt-main" },
      h("span", { class: "receipt-mark" }, icon("leaf")),
      h(
        "div",
        { class: "figs" },
        figure(
          `${u.tokens_kind === "estimated" ? "≈ " : ""}${fmtInt(u.prompt_tokens + u.completion_tokens)}`,
          t("meter.tokens"),
          t(reasoningTokens(u) > 0 ? "meter.tokens.split.think" : "meter.tokens.split", {
            in: fmtInt(u.prompt_tokens),
            out: fmtInt(u.completion_tokens),
            think: fmtInt(reasoningTokens(u)), // the total of the trace's « Réflexion · N jetons » lines
          }),
          "",
          u.tokens_kind === "scripted" && h("span", { class: "tag tag-scripted", text: t("kind.scripted") }),
        ),
        figure(fmtSeconds(u.seconds), t("meter.time"), turn.wake_s > 0 ? t("meter.wake", { s: fmtSeconds(turn.wake_s) }) : null),
        energy
          ? figure(
              fmtEnergy(u.energy_wh, u.energy_kind),
              t("meter.energy"),
              u.energy_method === "power_time"
                ? t("meter.energy.upper")
                : u.energy_method === "tokens"
                  ? t("meter.energy.tokens")
                  : t(`kind.${u.energy_kind}`),
              "fig-energy",
            )
          : figure(t("meter.energy.none"), t("meter.energy"), null, "fig-none"),
        energy &&
          typeof u.co2_g === "number" &&
          figure(fmtCo2(u.co2_g), t("row.co2"), t("kind.estimated")),
      ),
    ),
    h(
      "p",
      { class: "receipt-chips" },
      chips.map((c) => h("span", { text: c })),
    ),
    // ---- footprint.js mount hook: the answer's emissions, water, graphics-card time and equivalents
    footprintAnswer(u, state.conv, { ui: turn.ui, onOpenPage: () => handlers.onOpenFootprint() }),
    details(
      "receipt-detail",
      turn.ui.meter ?? false,
      (value) => (turn.ui.meter = value),
      [icon("chevron", "chev"), t("meter.detail")],
      meterTable(u),
      // the memo of repeated questions (docs/CACHES.md): this answer reused a generation of today, 0 Wh of GPU
      u.memo_reuse &&
        h("p", {
          class: "receipt-memo",
          text:
            typeof u.memo_reuse.saved_wh === "number"
              ? t("meter.memo.saved", { wh: fmtEnergy(u.memo_reuse.saved_wh, "estimated") })
              : t("meter.memo"),
        }),
      h(
        "p",
        { class: "receipt-more" },
        h("button", {
          class: "link",
          type: "button",
          onclick: () => handlers.onOpenFootprint(),
          text: t("meter.open"),
        }),
      ),
    ),
  );
}

// — answer (streaming-stable Markdown)

function paintMarkdown(turn, entry) {
  const streaming = turn.status === "running" && !turn.answer;
  // a stopped or cut answer keeps its raw words (« Continuer » sends them as they are) but is shown as the stream
  // showed it: no half-open « **gras », and a [n] with no source stays a plain superscript (UX audit 03/12/2026)
  const cut = isCut(turn.answer);
  const source = turn.answer ? (cut ? stabilize(turn.answer.content || "") : turn.answer.content) : stabilize(turn.text || "");
  const cites = (turn.answer?.sources || []).map((s) => Number(s.n));
  // Long code blocks already on screen keep their open/folded state across re-renders (streaming, final answer)
  entry.expanded ||= new Set();
  for (const fig of entry.md.querySelectorAll("figure.code-block[data-i]")) {
    const i = Number(fig.dataset.i);
    if (fig.hasAttribute("data-collapsed")) entry.expanded.delete(i);
    else entry.expanded.add(i);
  }
  // Safe by construction: renderBlocks escapes all model text before emitting its own tags.
  const blocks = renderBlocks(source, {
    cites,
    citesPending: streaming || (cut && !cites.length), // the sources come with the answer event: [n] is a plain superscript until then
    anchor: `src-${turn.id}`,
    citeLabel: `${t("sources.title")} {n}`,
    copyCode: t("code.copy.label"),
    copyText: t("code.copy"),
    rich: true, // answer mode: typography, pseudo-headings, callouts, steps, highlighted code
    final: Boolean(turn.answer), // key numbers, pros/cons, folding and syntax badges wait for the whole answer
    lang: state.conv?.lang || state.prefs.lang,
    wrap: wrapPref(),
    codeChecks: turn.answer?.code_checks,
    suppress: turn.answer?.widgets?.length ? ["kpis"] : [], // a structured widget owns the key numbers
    expanded: entry.expanded,
    labels: mdLabels(),
  });
  const md = entry.md;
  let first = 0;
  while (
    first < blocks.length &&
    first < entry.blocks.length &&
    blocks[first] === entry.blocks[first]
  )
    first += 1;
  while (md.children.length > first) md.lastChild.remove();
  if (first < blocks.length)
    md.insertAdjacentHTML("beforeend", blocks.slice(first).join(""));
  entry.blocks = blocks;
  md.classList.toggle("streaming", streaming);
  // a draft Bird is checking (delta_reset « check »): it stays readable, dimmed, until the new text replaces it
  // it is labelled « Premier jet » and stays fully readable (it was dimmed: it read as a finished answer going grey)
  const redraft = streaming && !!turn.redraft;
  if (redraft) md.setAttribute("data-redraft", t("live.draft"));
  else md.removeAttribute("data-redraft");
  if (md.querySelector(".md-math")) typeset(md); // self-hosted KaTeX, loaded the first time a formula shows
  if (turn.answer) enhanceAnswer(md, turn); // task boxes, sortable tables, glossary (modules.js)
  if (turn.answer?.figures && !cut) {
    markFigures(md, turn); // « Zéro chiffre inventé »: each figure underlined with where Bird found it (figures.js)
    wireFigures(md, turn);
  }
}

function mdLabels() {
  return {
    text: t("md.lang.text"),
    wrap: t("code.wrap"),
    download: t("code.download"),
    downloadLabel: t("code.download.label"),
    more: t("code.more"),
    less: t("code.less"),
    checkOk: t("code.check.ok"),
    checkJson: t("code.check.json"),
    checkTitle: t("code.check.title"),
    checkErr: t("code.check.err"),
    checkExcerpt: t("code.check.excerpt"),
    copyFormula: t("code.copy.formula"),
    copyTex: t("md.math.copy"),
    copied: t("code.copied.formula"),
    listMore: t("md.more"),
    table: t("md.table"),
    callout: { note: t("md.callout.note"), tip: t("md.callout.tip"), important: t("md.callout.important"), warn: t("md.callout.warn") },
  };
}

/** The answer as the clipboard takes it: HTML (real headings, lists, tables) and plain text (answers.js). */
export function richCopy(turn) {
  const md = cache.get(turn.id)?.md;
  const out = md
    ? serialize(treeOf(md))
    : { text: String(turn.answer?.content || ""), html: `<meta charset="utf-8"><p>${escapeText(turn.answer?.content || "")}</p>` };
  const extra = lazy.mods.widgets?.widgetsText(turn) || "";
  if (extra) {
    out.text = `${out.text}\n\n${extra}`;
    out.html += extra.split("\n").filter(Boolean).map((line) => `<p>${escapeText(line)}</p>`).join("");
  }
  return out;
}

const escapeText = (v) => String(v).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

function renderActions(turn, isLast) {
  if (turn.status === "running" || turn.status === "confirm" || !turn.answer)
    return null;
  const vote = (value) => () => {
    turn.feedback = turn.feedback === value ? null : value;
    // a thumbs down opens the reasons panel (answers.js); taking it back drops what was said
    turn.ui.fbOpen = turn.feedback === "down";
    turn.ui.fbThanks = false;
    if (turn.feedback !== "down") delete turn.feedbackDetail;
    handlers.onChange(turn);
    if (turn.feedback === "up") toast(t("toast.feedback"), "ok");
    if (turn.ui.fbOpen) requestAnimationFrame(() => document.querySelector(`#fb-${CSS.escape(turn.id)}-t`)?.closest(".fb-panel")?.querySelector(".fb-chip")?.focus());
  };
  const turns = state.conv?.turns || [];
  const at = turns.indexOf(turn);
  // the answers to this question (regenerated): « ‹ 1/2 › »
  const pager = at >= 0 && pagerFor(turns, at, (j) => handlers.onVersion(at, j));
  return h(
    "div",
    { class: "actions-row", role: "group", "aria-label": t("turn.bird") },
    pager,
    pager && h("span", { class: "actions-sep", "aria-hidden": "true" }),
    button(
      "btn-quiet btn-icon btn-small",
      "copy",
      t("act.copy"),
      (e) => copyAnswer(e.currentTarget, richCopy(turn)), // text/html + text/plain; the icon says « Copié »
      { "data-act": "copy" },
    ),
    speakButton(turn), // « Lire à voix haute »: an on-device voice only, else no button (personal.js)
    (isLast || turn.ui?.whyOpen) && personalBadge(turn), // « Personnalisé · Pourquoi ? »: the last answer only (calm)
    (isLast || turn.ui?.ctxOpen) && contextBadge(turn), // « Contexte résumé »: the last answer only, counts from the server
    // every answer can be drawn again (a new version from there, the pager keeps the others); an earlier answer does
    // not read the busy state, so a send redraws only the last turn: the CSS hides its button while one is written
    // « Refaire autrement »: Réessayer, Plus court, Plus détaillé, Avec recherche web, Avec réflexion, Plus sobre;
    // each makes a new version of this answer (the pager keeps the others), never a new turn (docs/UX.md)
    // a split control: one click retries as before; the chevron opens the other intents
    (!isLast || !busyNow()) &&
      h(
        "span",
        { class: "am-redo-split", ...(isLast ? {} : { "data-idle-only": "" }) },
        button("btn-quiet btn-icon btn-small", "retry", t("am.redo.retry"), () => handlers.onRedo(turn, "retry"), { "data-act": "regenerate" }),
        moreMenu(
          redoChoices({ reflexion: state.reflexion, search: searchAvailable() }).map((r) => [r.icon, t(`am.redo.${r.key}`), `redo-${r.key}`, () => handlers.onRedo(turn, r.key), null, t(`am.redo.${r.key}.p`)]),
          { iconName: "chevron", label: t("am.redo"), act: "redo-menu" },
        ),
      ),
    h("span", { class: "actions-sep", "aria-hidden": "true" }),
    button(
      `btn-quiet btn-icon btn-small${turn.feedback === "up" ? " is-on" : ""}`,
      "up",
      t("act.up"),
      vote("up"),
      {
        "aria-pressed": String(turn.feedback === "up"),
        "data-act": "up",
        title: `${t("act.up")} — ${t("act.feedback.note")}`,
      },
    ),
    button(
      `btn-quiet btn-icon btn-small${turn.feedback === "down" ? " is-on" : ""}`,
      "thumbdown",
      t("act.down"),
      vote("down"),
      {
        "aria-pressed": String(turn.feedback === "down"),
        "data-act": "down",
        title: `${t("act.down")} — ${t("act.feedback.note")}`,
      },
    ),
    moreMenu([
      ["markdown", t("act.copy.md"), "copy-md", () => copyText(turn.answer.content, t("toast.copied.md"))],
      ["word", t("act.export.docx.item"), "export-docx", () => handlers.onExport(turn, "docx")],
      ["download", t("act.export.md.item"), "export-md", () => handlers.onExport(turn, "md")],
      // « Ramifier ici »: a new conversation with the history up to this answer, the original untouched (0 Wh)
      ...(handlers.onBranch && handlers.canBranch?.() ? [["branch", t("am.branch"), "branch", () => handlers.onBranch(turn)]] : []),
      // one-click transforms of the last answer (followups.js): a new request, as if typed, grouped behind
      // « Réécrire » with a drawing each (shorter, longer, formal, translate, table, list)
      ...(isLast && !busyNow() && handlers.onSuggest
        ? [[
            "edit",
            t("act.rewrite"),
            "rewrite",
            null,
            transforms().map(([label, prompt], i) => [glyph(REWRITE_GLYPHS[i] || "edit"), label, `tf-${i}`, () => {
              noteHabit(`transform.${REWRITE_GLYPHS[i]}`); // a click counted (never a word): « Vos habitudes »
              handlers.onSuggest(prompt);
            }]),
          ]]
        : []),
    ]),
  );
}

/** « Plus court · 412 → 128 mots »: the intent of a version made with « Refaire autrement », measured. */
function redoTag(turn) {
  const n = redoNote(turn);
  if (!n) return null;
  const words = n.from && n.to !== null;
  const missed = n.kept === false;
  return h(
    "p",
    { class: `am-redo-tag${missed ? " is-missed" : ""}`, "data-redo": n.key },
    h("span", { text: t(`am.redo.tag.${n.key}`) }),
    words && h("span", { class: "am-redo-words num", "aria-hidden": "true", text: ` · ${t("am.redo.words", { from: n.from, to: n.to })}` }),
    words && h("span", { class: "sr-only", text: `, ${t("am.redo.words.sr", { from: n.from, to: n.to })}` }),
    missed && h("span", { class: "am-redo-missed", text: ` · ${t(n.key === "longer" ? "am.redo.missed.longer" : "am.redo.missed")}` }),
  );
}

let bannerKey = "";
let bannerEl = null;
/** The branch banner, kept while its words are the same (a redraw never moves the focus out of it). */
function bannerFor(conv) {
  const from = conv?.branchFrom;
  if (!from?.id) return null;
  const key = `${conv.id}|${from.id}|${from.title}|${handlers.convExists(from.id)}|${state.prefs.lang}`;
  if (key !== bannerKey || !bannerEl) {
    bannerKey = key;
    bannerEl = branchBanner(conv, { onOpen: handlers.onOpenConv, exists: handlers.convExists });
  }
  return bannerEl;
}

/** The versions of a turn that has no actions row (failed, stopped before any word), or null. */
function pagerRow(turn) {
  const turns = state.conv?.turns || [];
  const at = turns.indexOf(turn);
  const pager = at >= 0 && pagerFor(turns, at, (j) => handlers.onVersion(at, j));
  return pager ? h("div", { class: "actions-row" }, pager) : null;
}

/** Can « Avec recherche web » search here? The deployment lists its tools (health): false only when it says no. */
const searchAvailable = () => (Array.isArray(state.health?.tools) ? state.health.tools.includes("web_search") : true);

/** "Plus": a menu button (arrow keys, Home/End, Escape back to the button, closes on outside click). */
function moreMenu(items, { iconName = "more", label = t("act.more"), act = "more", extra = {} } = {}) {
  let menu = null;
  const trigger = button("btn-quiet btn-icon btn-small", iconName, label, () => (menu.hidden ? openMenu(0) : closeMenu(false)), {
    "aria-haspopup": "menu",
    "aria-expanded": "false",
    "data-act": act,
    ...extra,
  });
  // [icon, label, act, run, sub?]: an entry with sub opens its list in place (« Réécrire » and its rewrites), with
  // « Retour » first: the menu stays short and every rewrite has its own drawing (answers.js glyph)
  const make = (list, back) => {
    const out = list.map(([ico, label, act, run, sub, hint]) =>
      h(
        "button",
        {
          class: `menu-item${sub ? " menu-parent" : ""}${hint ? " menu-two" : ""}`,
          type: "button",
          role: "menuitem",
          tabindex: "-1",
          "data-act": act,
          ...(sub ? { "aria-haspopup": "menu" } : {}),
          onclick: () => (sub ? show(make(sub, act), 0) : (closeMenu(true), run())),
        },
        typeof ico === "string" ? icon(ico) : ico,
        hint ? h("span", { class: "menu-text" }, h("span", { text: label }), h("span", { class: "menu-hint", text: hint })) : h("span", { text: label }),
        sub && icon("chevron", "menu-sub-chev"),
      ),
    );
    if (back)
      out.unshift(
        h(
          "button",
          { class: "menu-item menu-back", type: "button", role: "menuitem", tabindex: "-1", "data-act": "menu-back", onclick: () => show(top, top.findIndex((e) => e.dataset.act === back)) },
          icon("back"),
          h("span", { text: t("act.back") }),
        ),
      );
    return out;
  };
  const top = make(items);
  let entries = top;
  const show = (list, index) => {
    entries = list;
    menu.replaceChildren(...list);
    list.at(index)?.focus();
  };
  const onOutside = (e) => !wrap.contains(e.target) && closeMenu(false);
  function openMenu(index) {
    if (entries !== top) show(top, 0);
    menu.hidden = false;
    trigger.setAttribute("aria-expanded", "true");
    // opens upward when the conversation area has no room below the button (the composer sits there)
    const area = $("scroll").getBoundingClientRect();
    const below = area.bottom - trigger.getBoundingClientRect().bottom;
    menu.classList.toggle("menu-up", below < menu.offsetHeight + 8);
    entries.at(index)?.focus();
    document.addEventListener("pointerdown", onOutside, true);
  }
  function closeMenu(refocus) {
    if (menu.hidden) return;
    menu.hidden = true;
    trigger.setAttribute("aria-expanded", "false");
    document.removeEventListener("pointerdown", onOutside, true);
    if (refocus) trigger.focus();
  }
  menu = h(
    "div",
    {
      class: "menu",
      role: "menu",
      hidden: true,
      "aria-label": label,
      onkeydown: (e) => {
        const i = entries.indexOf(document.activeElement);
        const go = { ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: entries.length - 1 }[e.key];
        if (go !== undefined) {
          e.preventDefault();
          entries[(go + entries.length) % entries.length].focus();
        } else if (e.key === "ArrowRight" && document.activeElement?.classList.contains("menu-parent")) {
          e.preventDefault();
          document.activeElement.click();
        } else if ((e.key === "ArrowLeft" || e.key === "Escape") && entries !== top) {
          e.preventDefault();
          e.stopPropagation();
          entries[0].click(); // « Retour »
        } else if (e.key === "Escape") {
          e.preventDefault();
          e.stopPropagation();
          closeMenu(true);
        } else if (e.key === "Tab") closeMenu(false);
      },
    },
    entries,
  );
  trigger.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      openMenu(e.key === "ArrowDown" ? 0 : -1);
    }
  });
  const wrap = h("span", { class: "menu-wrap" }, trigger, menu);
  return wrap;
}

function renderError(turn, isLast) {
  if (!turn.error) return null;
  const code = turn.error.code;
  if (code === "local_unreachable")
    // Bird local did not answer: the three steps to start it, never a raw network error
    return unreachableCard({
      compact: true,
      onRetry: isLast && !busyNow() ? () => handlers.onRetry() : null,
      onOff: isLast && handlers.onLocalOff ? () => handlers.onLocalOff() : null,
    });
  if (turn.mode === "local" && MODEL_DOWN.has(code))
    // Bird local answered, its model server (vLLM) did not: the command to start it, not a hosted-endpoint sentence
    return modelDownCard({
      onRetry: isLast && !busyNow() ? () => handlers.onRetry() : null,
      onOff: isLast && handlers.onLocalOff ? () => handlers.onLocalOff() : null,
    });
  // Only an explicit request to send when ready can arm a retry after a pause.
  const down = code === "endpoint_down";
  const hosted = turn.mode === "server";
  const ownDown = down && turn.mode === "user";
  const calm = code === "waking" || down;
  const config = CONFIG_ERRORS.has(code);
  const http = /^http_(\d+)$/.exec(code);
  const gone = code === "turn_gone" || (code === "dropped" && turn.resume?.gone);
  const received = gone && turn.answer?.stop_reason === "answer";
  const text = gone ? t("rs.gone") : code === "dropped" && !state.online ? t("toast.offline") : down
    ? t(ownDown ? "error.pause.own" : "error.pause")
    : http
      ? Number(http[1]) >= 502 && Number(http[1]) <= 504
        ? t("error.unavailable")
        : Number(http[1]) >= 500
          ? t("error.internal")
          : t("error.generic")
      : code === "rate_limited" && turn.error.cause === "concurrency_limit"
        ? t("error.concurrency_limit") // answers already running from this network: not « too many requests »
        : errorText(code, t, turn.mode, turn.error.feature);
  // Keep the diagnostic folded.
  const raw =
    gone || code === "plan_restricted" || (down && turn.mode !== "user") // only one's own server's administrator can act on its sentence
      ? ""
      : [turn.error.detail, turn.error.message !== text ? turn.error.message : ""].filter(Boolean).join("\n");
  const done = turn.steps.filter((s) => s.status === "done").length;
  const before =
    !calm && done
      ? h("p", { class: "notice-steps", text: t(done === 1 ? "error.steps.one" : "error.steps.many", { n: done }) })
      : null;
  const waiting = state.waitTurn === turn.id;
  // Resume reads the saved stream. Continue generates a new suffix.
  const live = isLast && !busyNow() && state.online !== false && !!handlers.canResume?.(turn);
  const handoff = live && turn.error.handoff;
  const resume = isLast && !busyNow() && !calm && !config && state.online !== false && continuable(turn) && !live;
  const until = turn.error.retryAt && turn.error.retryAt > Date.now() ? turn.error.retryAt : 0;
  // never « Essayer en mode démo » where a real model is deployed (the owner's rule): pauses offer retry and « Me prévenir »
  const demoWay =
    isLast && calm && hosted && !!state.health?.modes?.demo && !state.health?.modes?.server && activeMode() !== "demo";
  // the hosted model paused, unreachable or the limit reached: Bird on the person's own computer can take over
  // (offered where this deployment offers Bird local; one click when it runs, else its install card)
  const localWay =
    isLast &&
    hosted &&
    !!state.health?.local_bird &&
    activeMode() !== "local" &&
    (calm || ["rate_limited", "quota_reached", "unreachable", "timeout", "server"].includes(code));
  // Send when ready checks every 30 s after explicit consent.
  const notifyWay =
    isLast &&
    calm &&
    hosted &&
    !busyNow() &&
    (waiting
      ? button("btn-ghost btn-small", "cross", t("error.notify.cancel"), () => handlers.onStopWait?.(), {
          "data-act": "stop-wait",
        })
      : button(down ? "btn-primary btn-small" : "btn-outline btn-small", "moon", t("error.notify"), () => handlers.onWaitModel?.(turn), {
          "data-act": "notify",
        }));
  return h(
    "div",
    {
      class: `notice ${calm || received || live ? "notice-calm" : "notice-error"}`,
      role: calm || received || live ? "status" : "alert",
      "data-error": code,
    },
    icon(handoff ? "play" : live ? "retry" : received ? "check" : calm ? "moon" : "alert"),
    h(
      "div",
      { class: "notice-text" },
      h("strong", {
        text: handoff ? t("rs.next") : live ? t("rs.lost") : received ? t("rs.received") : down
            ? t(ownDown ? "error.pause.own.title" : "error.pause.title")
            : calm
              ? t("error.waking.title")
              : t("turn.error"),
      }),
      h("p", { text: handoff ? t(done === 1 ? "rs.step" : "rs.steps", { n: done }) : live ? t("rs.resume.hint") : text }),
      !live && before,
      waiting && h("p", { class: "notice-wait", text: t("error.notify.on") }),
      until > 0 &&
        h("p", {
          class: "notice-wait num",
          "data-until": String(until),
          text: t("error.rate.wait", { s: Math.ceil((until - Date.now()) / 1000) }),
        }),
      raw &&
        h(
          "details",
          { class: "notice-details" },
          h("summary", {}, icon("chevron", "chev"), t("error.details")),
          h("pre", { text: raw.slice(0, 400) }),
        ),
    ),
    h(
      "div",
      { class: "notice-actions" },
      isLast && hosted && ["plan_restricted", "monthly_limit_reached"].includes(code) &&
        handlers.upgradeButton?.("btn btn-outline btn-small"),
      down && notifyWay,
      demoWay &&
        button(down ? "btn-outline btn-small" : "btn-primary btn-small", "spark", t("error.trydemo"), () => handlers.onTryDemo?.(turn), {
          "data-act": "try-demo",
        }),
      localWay &&
        button(code === "rate_limited" || code === "quota_reached" ? "btn-primary btn-small" : "btn-outline btn-small", "monitor",
          t("error.uselocal"), () => handlers.onUseLocal?.(turn), { "data-act": "use-local" }),  // prettier-ignore
      !down && notifyWay,
      config &&
        button("btn-outline btn-small", "gear", t("error.settings"), () =>
          handlers.onOpenSettings(),
        ),
      live &&
        button("btn-outline btn-small", "play", t("rs.resume"), () => handlers.onResumeTurn(turn), {
          "data-act": "resume-turn",
        }),
      resume &&
        button("btn-outline btn-small", "send", t("cx.continue"), () => handlers.onContinue(turn), {
          "data-act": "continue",
        }),
      // Retry starts over.
      !handoff && !busyNow() && code !== "plan_restricted" &&
        !config &&
        button(
          calm || resume || live ? "btn-ghost btn-small" : "btn-outline btn-small",
          "retry",
          t("turn.retry"),
          () => handlers.onRetry(turn),
          { "data-act": "retry", disabled: !!until || (isLast && !state.online) },
        ),
    ),
  );
}

/** "D'après : facture.pdf" — the attachments this answer actually read, linked to their card in the message. */
function renderCharts(turn) {
  const charts = (turn.answer?.charts?.length ? turn.answer.charts : turn.charts || [])
    .filter((c) => c && typeof c === "object")
    .slice(0, 3);
  if (!charts.length || !heavy()) return null;
  turn.ui.charts = turn.ui.charts || {};
  return h(
    "div",
    { class: "cards chart-cards" },
    charts.map((spec, i) => {
      // charts are drawn once per turn and kept: a re-render (streaming, a toggle) must not reset hover or focus
      const key = `${spec.id || i}:${state.prefs.lang}`;
      if (!turn.ui.charts[key])
        turn.ui.charts[key] = lazy.mods.chart.renderChart(spec, {
          lang: state.prefs.lang,
          onXlsx: (s) => handlers.onChartXlsx?.(turn, s),
        });
      return turn.ui.charts[key];
    }),
  );
}

const IMG_OK = /^\/(?:api\/img\?|static\/demo\/)/;

function webImageTile(turn, img) {
  const page = safeUrl(img.page);
  const domain = String(img.domain || hostOf(img.page) || "");
  const title = String(img.title || domain);
  const frame = h("span", { class: "web-image-frame" });
  const el = h("img", {
    src: img.src,
    alt: String(img.alt || title),
    width: "168",
    height: "126",
    loading: "lazy",
    decoding: "async",
    referrerpolicy: "no-referrer",
  });
  // Signed thumbnails expire. Keep a credited source usable even when its preview is no longer available.
  el.addEventListener(
    "error",
    () => {
      if (page && img.free) {
        frame.replaceChildren(h("span", { class: "web-image-missing", text: t("webimg.source") }));
        return;
      }
      const li = el.closest("li");
      const list = li?.parentElement;
      li?.remove();
      if (list && !list.children.length) list.closest("section")?.remove();
    },
    { once: true },
  );
  frame.append(el);
  if (img.demo)
    frame.append(
      h("span", { class: "tag web-image-badge", text: t("webimg.demo") }),
    );
  const n = Number(img.n) || 0;
  // a free-licence picture (Openverse, Commons): its author and licence, the credit its licence asks for
  const credit = img.free ? String(img.credit || "").slice(0, 200) : "";
  const cap = h(
    "span",
    { class: "web-image-cap" },
    h("span", { class: "web-image-title", text: title }),
    h(
      "span",
      { class: "web-image-host" },
      n ? h("span", { class: "web-image-n num", text: `[${n}]` }) : null,
      h("span", { text: domain }),
    ),
  );
  const tile = page
    ? h(
        "a",
        {
          class: "web-image",
          href: page,
          target: "_blank",
          rel: "noopener noreferrer",
          "aria-label": t("webimg.open", { title, domain }),
        },
        frame,
        cap,
      )
    : h("span", { class: "web-image" }, frame, cap);
  // the credit its licence asks for, outside the picture's link, the licence itself linked to its terms
  return credit ? [tile, imageCredit(credit, String(img.licence || ""))] : tile;
}

/** The page of a free licence's terms (Creative Commons, public domain mark), or "" when it is not one we know. */
export function licenceUrl(licence) {
  const s = String(licence || "").trim();
  const cc = /^CC[\s-]*(BY(?:[\s-]*(?:NC|SA|ND))*)[\s-]*(\d\.\d)$/i.exec(s);
  if (cc) return `https://creativecommons.org/licenses/${cc[1].toLowerCase().replace(/[\s-]+/g, "-")}/${cc[2]}/`;
  if (/^CC0\b/i.test(s)) return "https://creativecommons.org/publicdomain/zero/1.0/";
  if (/^(?:domaine public|public domain|PDM)\b/i.test(s)) return "https://creativecommons.org/publicdomain/mark/1.0/";
  return "";
}

function imageCredit(credit, licence) {
  const url = licenceUrl(licence);
  const at = licence ? credit.indexOf(licence) : -1;
  if (!url || at < 0) return h("p", { class: "web-image-credit", text: credit });
  return h(
    "p",
    { class: "web-image-credit" },
    credit.slice(0, at),
    h("a", { href: url, target: "_blank", rel: "noopener noreferrer license", referrerpolicy: "no-referrer",
      text: licence }),
    credit.slice(at + licence.length),
  );
}

function renderWebImages(turn) {
  const images = (turn.answer?.web_images || [])
    .filter((x) => x && typeof x === "object" && typeof x.src === "string" && IMG_OK.test(x.src))
    .slice(0, 4); // 3 beside a web answer, up to 4 when pictures were asked (backends.pick_web_images)
  if (!images.length) return null;
  // kept between re-renders: an image that already loaded (or failed) is not fetched or laid out again
  if (turn.ui.webImagesLang !== state.prefs.lang) {
    turn.ui.webImages = webImagesSection(turn, images);
    turn.ui.webImagesLang = state.prefs.lang;
  }
  return turn.ui.webImages.querySelector("li") ? turn.ui.webImages : null;
}

function webImagesSection(turn, images) {
  const free = images.every((img) => img.free);
  return h(
    "section",
    { class: free ? "web-images free-photos" : "web-images", "aria-label": t("webimg.aria") },
    h("h3", { class: "eyebrow", text: t(free ? "webimg.free_title" : "webimg.title") }),
    h(
      "ul",
      { class: "web-image-list" },
      images.map((img) => h("li", null, webImageTile(turn, img))),
    ),
    h("p", { class: "web-image-note", text: t(free ? "webimg.free_note" : "webimg.note") }),
  );
}

function basedOn(turn) {
  if (!turn.answer) return null;
  const names = [
    ...new Set(
      turn.steps
        .filter((s) => (s.tool === "read_file" || s.tool === "read_image") && s.status === "done")
        .map((s) => String(s.arguments?.path || s.arguments?.name || "").split("/").pop())
        .filter(Boolean),
    ),
  ];
  if (!names.length) return null;
  return h(
    "p",
    { class: "based-on" },
    h("span", { class: "based-label", text: t("att.basedon") }),
    names.map((name) =>
      h(
        "button",
        {
          class: `based-chip ${kindOf(name).cls}`,
          type: "button",
          title: name,
          onclick: () => {
            const card = [...document.querySelectorAll("[data-att]")].find((x) => x.dataset.att === name);
            if (card) {
              card.scrollIntoView({ block: "center" });
              card.focus();
            }
          },
        },
        icon(/\.(jpe?g|png|webp)$/i.test(name) ? "image" : "file"),
        middle(name, 28),
      ),
    ),
  );
}

function quoteFirst(turn) {
  const list = turn.answer?.widgets?.length ? turn.answer.widgets : turn.widgets || [];
  return list.some((w) => w && w.type === "quote");
}

const captured = w => w?.type === "pagecheck" && Array.isArray(w.previews) && w.previews.length;

// Show the latest check once, in the activity. Intermediate steps do not certify the final revision.
function captureActivity(turn, entry) {
  const cards = turn.answer?.widgets?.length ? turn.answer.widgets : turn.widgets || [];
  const check = cards.findLast(captured);
  if (!check || !heavy()) return null;
  if (entry.capture !== check) {
    entry.capture = check;
    entry.captureView = lazy.mods.widgets.renderWidgets(turn, [check]);
  }
  return entry.captureView;
}

function widgetsFor(turn, entry, { held = false } = {}) {
  const cards = turnCards(turn, state.conv);
  // Runner stays in the activity. Its pictures can appear below the answer.
  const selected = held ? cards.filter((w) => !w || w.type !== "terminal") : threadCards(cards);
  const list = resultCards(state.conv?.turns || [], turn, selected).filter(w => !captured(w));
  if (!list.length || !heavy()) return null;
  // a page found older than its server (state.stale) draws them again: a card it cannot draw says so
  // A slow local restore can outlast the image card's initial lookup.
  const pending = turn.files?.some(f => handlers.fileState?.has(f));
  if (entry.widgetsOf !== cards || entry.widgetsHeld !== held || entry.widgetsStale !== state.stale || entry.pending !== pending) {
    entry.pending = pending;
    entry.widgetsOf = cards;
    entry.widgetsHeld = held;
    entry.widgetsStale = state.stale;
    // the answer's cards are most often the early ones again: the same cards keep their DOM (and its state: an
    // open full screen, an expanded list); others are drawn again and take over a full screen left open
    const key = JSON.stringify(list) + state.stale + pending;
    if (key !== entry.widgetsKey) {
      entry.widgetsKey = key;
      const old = entry.widgets;
      entry.widgets = lazy.mods.widgets.renderWidgets(turn, list);
      lazy.mods.widgets.moveFull(old, entry.widgets);
    }
  }
  return entry.widgets;
}

/** The focused control of a turn, as a selector and its rank among the matches, so a redraw can give it back. */
function focusKey(el) {
  const a = document.activeElement;
  if (!a || a === el || !el.contains(a)) return null;
  // a map open in full screen keeps its node across redraws: the focused control itself is given back
  if (a.closest(".widget-places.is-full")) return { node: a };
  const sel = a.hasAttribute("data-crew-summary")
    ? "[data-crew-summary]"
    : a.dataset.act
      ? `[data-act="${CSS.escape(a.dataset.act)}"]`
      : null;
  if (!sel) return null;
  return { sel, rank: [...el.querySelectorAll(sel)].indexOf(a), crew: !!a.closest(".crew") };
}

function restoreFocus(el, key) {
  if (key?.node) {
    if (key.node.isConnected && document.activeElement !== key.node) key.node.focus({ preventScroll: true });
    return;
  }
  if (!key || el.contains(document.activeElement)) return;
  const all = el.querySelectorAll(key.sel);
  // the way out of a team that just finished is gone: its folded line takes the focus, never <body>
  // the activity line of a turn that kept nothing to open (no step, no reasoning): the answer's first action
  const next =
    all[key.rank] ||
    all[0] ||
    (key.crew ? el.querySelector("[data-crew-summary]") : null) ||
    (key.sel === '[data-act="work"]' ? el.querySelector("details > summary, .actions-row button") : null);
  next?.focus({ preventScroll: true });
}

/**
 * The plan, the steps and the flight of a finished answer as ONE folded line (« 2 étapes · Fiche encyclopédique ·
 * Recherche web · Hirondelle · 1,3 s »); open, it shows the plan's items, the steps' timeline and the flight's
 * summary and checks, unchanged. Not merged: while it runs, when something needs the reader (a plan done in part,
 * a suspicious page, an approval) or when there is only one of them.
 */
/**
 * What a running turn already holds for its answer (a pre-called tool's card, a chart, pictures): kept INSIDE the
 * working area until the answer lands (owner, 11/12/2026: « parfois Bird affiche des éléments intermédiaires comme
 * les fiches alors qu'il n'a pas terminé »). Measured before on the recorded answers (docs/measures/
 * chat-ux-2026-12-11.md): the weather card was drawn 2.5 s before the first word, then pushed 19 px down when the
 * text arrived above it. `{ n, nodes() }`; null when the turn holds nothing yet.
 */
function heldResults(turn, entry) {
  // a run's console is a step of the turn (its row, its timeline), not a result waiting for the answer
  const cards = resultCards(state.conv?.turns || [], turn, turn.widgets || [])
    .filter((w) => w?.type !== "terminal" && !captured(w));
  const charts = (turn.charts || []).length;
  const n = cards.length + charts;
  if (!n) return null;
  return {
    n,
    nodes: () =>
      [
        ...heldHead(),
        h("div", { class: "act-held" }, widgetsFor(turn, entry, { held: true }), renderCharts(turn)),
      ],
  };
}

/** The body of the working area (and of a finished turn's folded line) for a work turn: the to-do list with its
 * ticks, then the steps one line each; a row opens on the step's own details (arguments, diff, console). */
function workBody(turn, { tail = 0 } = {}) {
  turn.ui.stepOpen = turn.ui.stepOpen || {};
  turn.ui.workOpen = turn.ui.workOpen || {};
  const asking = turn.status === "confirm";
  return [
    todoList(turn),
    workRowsEl(turn, {
      tail,
      open: turn.ui.workOpen,
      remember: (key, value) => (turn.ui.workOpen[key] = value),
      label: (step) => toolLabel(stepTool(step)),
      detail: (steps) => runConsoles(turn, steps) || h("ol", { class: "timeline wk-detail" }, steps.map((s) => stepRow(turn, s, asking))),
    }),
  ].filter(Boolean);
}

/** A work row of runs on Bird Runner opens straight on their console (command, output, status; live while it runs),
 *  never on a second fold; null when a step is not a run or the console module is not here yet. */
function runConsoles(turn, steps) {
  if (!steps.length || !steps.every(isRunStep) || !heavy()) return null;
  const els = steps.map((s) => lazy.mods.widgets.stepConsole(turn, s.index));
  return els.every(Boolean) ? h("div", { class: "step-console wk-console" }, els) : null;
}

function workLine(turn, plan, steps, flight) {
  const parts = [plan, steps, flight].filter(Boolean);
  if (parts.length < 2 || turn.status !== "done" || turn.crew) return null;
  if (plan?.querySelector(".tplan-partial") || steps?.querySelector(".badge-warn, .badge-await")) return null;
  const level = flight?.dataset.level;
  const own = turn.steps.filter((s) => !s.agent);
  const total = own.reduce((sum, s) => sum + (s.seconds || 0), 0);
  const badge = flight?.querySelector(".rf-badge")?.cloneNode(true);
  if (badge && level) {
    badge.title = t("rf.badge.tip", { label: t(`rf.level.${level}.label`) });
    badge.addEventListener("click", (e) => {
      // one click on the bird opens the line on its reasoning (TURN-11)
      e.preventDefault();
      const box = badge.closest("details");
      if (!box) return;
      box.open = true;
      turn.ui.work = true;
      box.querySelector(".work-h-rf")?.scrollIntoView({ block: "nearest", behavior: smooth() });
    });
  }
  const planCount = plan?.querySelector(".tplan-count-sr")?.textContent || "";
  const flightHead = [flight?.querySelector(".rf-line")?.textContent, flight?.querySelector(".rf-meta")?.textContent]
    .filter(Boolean)
    .join(" · ");
  return details(
    "steps worklog",
    turn.ui.work ?? turn.ui.steps ?? false, // opened while Bird worked: still open once the answer is here
    (value) => (turn.ui.work = value),
    [
      badge,
      // the same words as the line folded while the answer wrote: nothing changes under the reader's eyes at the end
      h(
        "span",
        { class: "steps-count" },
        summaryNodes(answerSummary(turn, { fallback: flight?.querySelector(".rf-line")?.textContent || planCount || t("steps.title"), seconds: total })),
      ),
      icon("chevron", "chev"),
    ],
    h(
      "div",
      { class: "work-body" },
      plan && [h("p", { class: "work-h", text: [t("plan.title"), planCount].join(" · ") }), plan.querySelector(".tplan-list")],
      steps && [
        h("p", { class: "work-h", text: t("steps.title") }),
        steps.querySelector(":scope > ol.timeline") || [...steps.querySelectorAll(":scope > .wk-todos, :scope > .wk-rows")],
      ],
      // Mode Réflexion's flight gives its summary and checks; a plain reasoning keeps its own fold
      flight &&
        (level
          ? [h("p", { class: "work-h work-h-rf", text: flightHead }), flight.querySelector(".rf-body")]
          : flight.classList.contains("reasoning") ? reasoningSection(turn) : flight),
    ),
  );
}

/** A plain reasoning inside the turn's one work disclosure (its steps or its folded line): a heading and the text,
 *  never a second « Réflexion » fold beside or inside it (audit 03/12/2026 #21). */
export function reasoningSection(turn) {
  return [
    h(
      "p",
      { class: "work-h work-h-reasoning" },
      icon("spark"),
      h("span", { text: t(turnThinkMeta(turn) ? "trace.thought" : "reasoning.title") }),
      turnThinkMeta(turn) && h("span", { class: "num thought-meta", text: ` · ${turnThinkMeta(turn)}` }),
    ),
    h("div", { class: "reasoning-body", text: turn.reasoning }),
  ];
}

/** The full reasoning differs from the summary shown above it (spaces, bullets and case aside). */
function saysMore(turn) {
  const flat = (s) => String(s || "").toLowerCase().replace(/[\s•·\-–—*]+/g, " ").trim();
  const full = flat(turn.reasoning);
  if (!full) return false;
  const summary = flat((turn.answer?.reflexion?.summary || []).join(" "));
  return full !== summary && !summary.includes(full);
}

function fillAssistant(el, turn, isLast) {
  // Keep keyboard focus through streaming redraws. Escape on <body> stops the answer.
  const focus = focusKey(el);
  // Late suggestions and receipts must not close an open action menu.
  const keptRow =
    turn.status !== "running"
      ? [...el.children].find((c) => c.classList.contains("actions-row") && c.querySelector('[aria-haspopup="menu"][aria-expanded="true"]'))
      : null;
  let entry = cache.get(turn.id);
  if (!entry) {
    entry = { md: h("div", { class: "md" }), blocks: [] };
    cache.set(turn.id, entry);
  }
  // declined under the usage policy (birds/web/policy_turn.py): the card is the whole answer, nothing under it (no
  // retry, no next steps, no actions: the request is not to be sent again)
  const declined = turn.answer?.policy &&
    policyCard(turn.answer.policy, { h, icon, t, lang: state.prefs.lang, terms: legalLinks(state.health?.site_url, state.prefs.lang)?.terms });
  if (declined) {
    el.replaceChildren(byline(entry, turn, turn.mode || activeMode()), declined);
    el.setAttribute("aria-busy", "false");
    return;
  }
  const hasText = !!(turn.answer || turn.text);
  if (hasText) paintMarkdown(turn, entry);
  const mode = turn.mode || activeMode();
  const planEl = renderPlan(turn);
  const pending = unresolvedFiles(turn);
  const missing = pending.filter(s => s.status === "error");
  const left = turn.plan?.items?.filter(i => i.status !== "done");
  const warning = planEl?.querySelector(".tplan-missing");
  if (warning && left?.length === 1) {
    const sameKind = pending.filter(s => s.tool === "make_" + left[0].kind);
    const drafts = sameKind.filter(s => s.status === "empty");
    // Retry cards already name their own file.
    if (drafts.length === 1 && fileTitle(drafts[0]))
      warning.querySelector("span").textContent = t("plan.draft.empty", { title: fileTitle(drafts[0]).slice(0, 140) });
    else if (!drafts.length && sameKind.length) warning.remove();
  }
  // A failed answer has one alert. Keep its checklist folded.
  const planBox = turn.status === "error" ? planEl?.querySelector("details.tplan") : null;
  if (planBox) {
    planBox.classList.add("tplan-failed");
    if (turn.ui.planOpen === undefined) planBox.open = false;
  }
  // Fold progress into one summary at completion. Teams and wake-ups have their own activity.
  const compacting = turn.live?.state === "compacting";
  const calm = turn.status === "running" && (compacting || !turn.crew) && turn.live?.state !== "waking";
  const pend = calm && !compacting ? pendingNow(turn) : null; // a tool call being written: said as its step, with its size
  if (!pend && turn.pending && turn.status !== "running") delete turn.pending; // never kept with a finished turn
  // intermediate results stay in the working area until the answer is here (heldResults)
  const held = calm && !turn.answer ? heldResults(turn, entry) : null;
  const imageStage = calm && !compacting && !turn.answer && (pend || turn.steps.at(-1))?.tool === "generate_image" && heavy()
    ? lazy.mods.widgets.imageProgress(turn, pend, entry) : null;
  if (!imageStage) delete entry.imageStage;
  const worky = isWorkTurn(turn); // files read, changed, run, checked: the work view, not a plain list of tools
  const actEl = calm
    ? activityEl(
        pend ? pendingView(turn, pend) : turn,
        entry,
        () =>
          [
            turn.steps.length > 0 && (worky ? workBody(turn, { tail: 6 }) : timeline(turn)),
            !traced(turn) && turn.reasoning?.trim() && reasoningSection(turn),
            held && held.nodes(),
          ]
            .flat()
            .filter(Boolean),
        { held: held ? held.n : 0, work: worky, image: !!imageStage },
      )
    : ((entry.act = null), null);
  if (pend && entry.act) {
    const size = pendingText(pend);
    if (entry.act.ctx.textContent !== size) entry.act.ctx.textContent = size;
    if (!turn.steps.length && !turn.reasoning?.trim()) {
      entry.act.box.classList.add("act-flat"); // nothing ran yet: nothing to open
      entry.act.summary.tabIndex = -1;
    }
    // said once per call, politely (the size is not read out: it changes four times a second)
    const said = `${pend.index}:${pend.tool}`;
    if (turn.ui && turn.ui.saidPending !== said) {
      turn.ui.saidPending = said;
      turn.ui.saidTool = stepTool({ tool: pend.tool }); // the step that follows is not read out a second time
      announce(entry.act.now.textContent);
    }
  }
  const stepsEl = calm ? null : renderSteps(turn.crew ? { ...turn, steps: turn.steps.filter((s) => !s.agent) } : turn); // crew steps sit in their lane
  // Do not repeat reasoning already in the trace.
  const inTrace = traced(turn);
  const flightEl = calm
    ? null // while Bird works, the reasoning is read from the activity line (its short summary, the whole when open)
    : renderFlight(
      turn,
      details,
      !inTrace &&
        saysMore(turn) &&
        details(
          "reasoning rf-full",
          turn.ui.reasoning ?? false,
          (value) => (turn.ui.reasoning = value),
          [icon("chevron", "chev"), t("rf.full")],
          h("div", { class: "reasoning-body", text: turn.reasoning }),
        ),
      turnThinkMeta(turn),
    ) ||
      (!inTrace &&
        turn.reasoning?.trim() &&
        details(
          "reasoning",
          turn.ui.reasoning ?? false,
          (value) => (turn.ui.reasoning = value),
          // the same summary line as every other kind (C3): « A réfléchi 6 s › », else « Réflexion › »; the tokens
          // after it when counted (« · 310 jetons »: the Consumption panel's « dont réflexion »)
          [
            h("span", { class: "steps-count" }, summaryNodes(answerSummary(turn, { fallback: thoughtLine(turn) }))),
            thinkingTokens(turn) > 0 && h("span", { class: "num thought-meta", text: ` · ${thinkMeta(0, thinkingTokens(turn))}` }),
            icon("chevron", "chev"),
          ],
          h("div", { class: "reasoning-body", text: turn.reasoning }),
        )) ||
    null; // never "" (an empty reasoning): workLine reads the flight's dataset
  // Share one disclosure for plan, steps and reasoning, including while running.
  const work = workLine(turn, planEl, stepsEl, flightEl);
  let lone = flightEl;
  if (!work && stepsEl && flightEl && flightEl.classList?.contains("reasoning")) {
    stepsEl.append(...reasoningSection(turn));
    lone = null;
  }
  const vm = turn.status === "running" && turn.ui.vm;
  const children = [
    byline(entry, turn, mode),
    vm && h("span", { class:"badge vm " + vm },
      icon(vm === "ready" ? "shield" : ["unavailable", "offline"].includes(vm) ? "alert" : "monitor"), t(`vm.${vm}`)),
    renderAgents(turn, handlers),
    actEl,
    imageStage,
    ...(work ? [work] : [stepsEl, planEl, lone]),
    captureActivity(turn, entry),
    hasText && entry.md,
    turn.answer?.fallback && h("p", { class: "answer-note", "data-notice": "fallback", text: turn.answer.fallback }),
    turn.status === "error" &&
      !turn.answer &&
      (threadCards(resultCards(state.conv?.turns || [], turn, turn.widgets || [])).length || turn.charts?.length) &&
      h("p", { class: "answer-note", "data-notice": "partial", text: t("error.partial") }),
    worky && turn.status !== "running" && workEnd(turn),
    !held && quoteFirst(turn) && widgetsFor(turn, entry),
    !held && renderCharts(turn),
    !held && renderWebImages(turn),
    !held && !quoteFirst(turn) && widgetsFor(turn, entry),
    turn.crew?.done && renderChecks(turn), // « Vérifications faites »: the team's checks, figure by figure
    !turn.crew && renderFigures(turn, isLast && !busyNow() && handlers.onSuggest), // the same card for one answer: its figures
    (turn.canvasLive || turn.answer?.canvas) && (heavy() ? lazy.mods.canvas.canvasCard(turn) : savedCode(turn)),
    basedOn(turn),
    !calm && (!turn.crew || turn.crew.done || turn.live?.state === "waking") && liveLine(turn),
    renderConfirm(turn),
    renderSources(turn),
    ...missing.map(s => renderFailedFile(turn, s)),
    renderFiles(turn),
    renderEmail(turn),
    renderError(turn, isLast),
    isLast && turn.status === "done" && turn.resume?.project && !busyNow() && handlers.canResume?.(turn) &&
      button("btn-outline btn-small", "play", t("rs.resume"), () => handlers.onResumeTurn(turn), { "data-act": "resume-turn" }),
    turn.status !== "stopped" &&
      turn.answer?.stop_reason === "repetition" &&
      h(
        "div",
        { class: "stopped", "data-notice": "looped" },
        icon("pause"),
        h("span", { text: t("turn.looped") }),
        isLast &&
          !busyNow() &&
          button("btn-outline btn-small", "retry", t("turn.restart"), () => handlers.onRetry(turn), { "data-act": "restart" }),
      ),
    // cut by the time budget or the length limit, the turn otherwise done: « Continuer » goes on from there
    turn.status === "done" &&
      isLast &&
      continuable(turn) &&
      h(
        "div",
        { class: "stopped", "data-notice": "cut" },
        icon("pause"),
        h("span", { text: t("turn.cut") }),
        !busyNow() &&
          button("btn-outline btn-small", "send", t("cx.continue"), () => handlers.onContinue(turn), { "data-act": "continue" }),
      ),
    turn.status === "stopped" &&
      h(
        "div",
        { class: "stopped" },
        icon("pause"),
        h("span", { text: turn.stoppedAt ? t("turn.stopped.at", { step: toolLabel(turn.stoppedAt) }) : t("turn.stopped") }),
        // words already written: « Continuer » picks up from there (Régénérer stays in the actions row); none: Relancer
        isLast &&
          !busyNow() &&
          (turn.answer?.content
            ? button("btn-outline btn-small", "send", t("cx.continue"), () => handlers.onContinue(turn), { "data-act": "continue" })
            : button("btn-outline btn-small", "retry", t("turn.restart"), () => handlers.onRetry(turn), { "data-act": "restart" })),
      ),
    turn.answer && turn.status !== "running" && redoTag(turn), // « Plus court · 412 → 128 mots », above the actions
    isLast && sheetChoices.has(turn.answer) && renderChips(turn, handlers.onSuggest, busyNow()),
    keptRow || renderActions(turn, isLast),
    turn.answer && handlers.onOpenConv && branchNotes(turn, { onOpen: handlers.onOpenConv, exists: handlers.convExists }),
    turn.ui?.fbOpen &&
      turn.answer &&
      feedbackPanel(turn, {
        onSave: (detail) => {
          turn.feedbackDetail = detail; // kept with the conversation, in this browser only
          turn.ui.fbOpen = false;
          turn.ui.fbThanks = true;
          handlers.onChange(turn);
          setTimeout(() => {
            turn.ui.fbThanks = false; // the thank-you is a moment, not a fixture under the answer
            handlers.onChange(turn);
          }, 6000);
        },
        onClose: () => {
          turn.ui.fbOpen = false;
          handlers.onChange(turn);
          document.querySelector(`[data-turn="${CSS.escape(turn.id)}"] [data-act="down"]`)?.focus();
        },
      }),
    turn.ui?.fbThanks && turn.feedback === "down" && feedbackThanks(),
    // a failed or stopped turn without text still shows its versions (it was a retry)
    !turn.answer && turn.status !== "running" && pagerRow(turn),
    // the energy line first, the next steps under it (C5): chips that land late never push the receipt down
    renderReceipt(turn, isLast),
    isLast && handlers.onSuggest && !sheetChoices.has(turn.answer) && renderChips(turn, handlers.onSuggest, busyNow()),
    isLast && !busyNow() && prefChip(turn, handlers.onSuggest), // a proposal the model kept (one row, rare)
  ];
  const kids = children.filter(Boolean);
  if (kids[0] === entry.byline && el.firstChild === entry.byline) {
    // the header stays attached (its wing animation keeps running), and so does the activity line under it (its
    // dot keeps turning, a reader's focus on it stays); only what follows them is replaced
    const keepAct = entry.act?.el && kids[1] === entry.act.el && el.children[1] === kids[1];
    // Keep the animation alive across streamed events, without taking it into the saved conversation.
    const count = keepAct ? (imageStage && el.children[2] === imageStage ? 3 : 2) : 1;
    const keep = kids[count - 1];
    while (el.lastChild !== keep) el.lastChild.remove();
    el.append(...kids.slice(count));
  } else {
    el.replaceChildren(...kids);
  }
  if (turn.files?.length && entry.widgets) {
    el.addEventListener("load", imageDownloadReady, true);
    for (const target of el.querySelectorAll(".image-picture")) imageDownloadReady({ target });
  }
  restoreFocus(el, focus);
  el.querySelector(".widget-places.is-full")?._reinert?.();
  el.setAttribute("aria-busy", String(turn.status === "running"));
}

// The bird mark next to « Bird »: body and two wings as separate paths, so the wings can beat while an answer is
// being prepared (CSS .byline.is-flying). A constant drawn here, never model output.
const SVG_NS = "http://www.w3.org/2000/svg";
const MARK_PATHS = [
  ["body", "M5 49C15 45.5 26 40.5 36 34.5c3-1.8 5.2-5.1 8.4-7.1 3.9-2.4 8.6-1.5 10.8 1.9L61.5 30.4l-5.6 2.3c-1 3.1-3.4 5.7-6.9 7.4C38 45.2 22 49.5 5 49z"],
  ["wing-back", "M40.5 31.5C38.5 21 30 10.5 14.5 5.5c4.2 6.8 6.2 14.2 8.2 20.9 1.3 4.3 3.3 8.2 6.8 11.3z"],
  ["wing-front", "M43.5 28.5c.5-7.8 3.8-15.8 10.8-22.3-1 5.9-.3 10.7-.8 15.3-.3 3.2-1.7 5.8-4.6 7.6z"],
];
// Kept across re-renders of the turn (one per streamed chunk): a new header would restart the wing animation.
function byline(entry, turn, mode) {
  const agent = turn.studio?.name ? turn.studio : null; // Bird AI Studio: the agent that answered (studio-pick.js)
  const key = `${mode}|${agent ? `${agent.name}|${agent.color}` : ""}`;
  if (!entry.byline || entry.bylineMode !== key) {
    entry.bylineMode = key;
    // no « [logo] Bird » above every answer (C9): the heading stays for screen readers and the outline only; an
    // AI Studio agent keeps its tile and name (it says who answers)
    entry.byline = h(
      "header",
      { class: agent ? "byline" : "byline byline-quiet" },
      agent
        ? h("span", { class: `sd-tile sd-tile-s sd-byline-tile sd-c-${agent.color || "cobalt"}`, "aria-hidden": "true", text: agent.initial || "A" })
        : birdMark(),
      // the demo is said once, by the pill and the welcome note (TURN-15), not by a badge on every answer
      h("h2", { class: "byline-name", text: agent ? agent.name : t("turn.bird") }),
      agent && h("span", { class: "sd-byline-by", text: t("studio.byline.by") }),
    );
  }
  entry.byline.classList.toggle("is-flying", turn.status === "running");
  return entry.byline;
}

function birdMark() {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("class", "byline-mark");
  svg.setAttribute("viewBox", "0 0 64 56");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("focusable", "false");
  for (const [part, d] of MARK_PATHS) {
    const p = document.createElementNS(SVG_NS, "path");
    p.setAttribute("class", `mark-${part}`);
    p.setAttribute("d", d);
    svg.appendChild(p);
  }
  return svg;
}

let editingTurn = null; // the question being edited in place, if any

export function endEdit(turn) {
  if (editingTurn === turn) editingTurn = null;
}

/** Edit the question turns[i] in place (the last one by default): the bubble becomes an editor. */
export function editUser(turn) {
  if (state.busy || !turn || turn.role !== "user") return;
  editingTurn = turn;
  renderConversation();
}

function photoSourceLabel(name) {
  const version = /^bird-image-[0-9a-f]{8}-v(\d{1,3})\.jpg$/.exec(name)?.[1];
  return version ? "birdimage · v" + version : state.prefs.lang === "en" ? "Attached photo" : "Photo jointe";
}

const officeUploads = new WeakMap();
function renderUser(turn, i) {
  const turns = state.conv?.turns || [];
  const files = (turn.attachments || []).length > 0 || (turn.images || []).length > 0;
  if (editingTurn === turn && !busyNow()) {
    const done = () => {
      editingTurn = null;
      renderConversation();
      document.querySelectorAll("#conversation > .turn")[i]?.querySelector('[data-act="edit"]')?.focus({ preventScroll: true });
    };
    return h(
      "article",
      { class: "turn turn-user is-editing" },
      h("h2", { class: "sr-only", text: t("turn.you") }),
      inlineEditor(turn.content, {
        note: handlers.missingPhoto?.(turn) ? t("cx.edit.photo") : files && t("cx.edit.keeps"),
        onCancel: done,
        onSend: (text) => {
          editingTurn = null;
          if (handlers.onEditSend(i, text) === false) editingTurn = turn;
        },
      }),
    );
  }
  if (editingTurn === turn) editingTurn = null;
  const pager = pagerFor(turns, i, (j) => handlers.onVersion(i, j));
  return h(
    "article",
    { class: "turn turn-user cx-has-acts" },
    h("h2", { class: "sr-only", text: t("turn.you") }),
    h(
      "div",
      {
        class: "bubble-wrap",
        // a touch screen: a tap on an earlier question shows its Copier / Modifier (conversation.css)
        onclick: (e) => {
          if (!globalThis.matchMedia?.("(hover: none)").matches || e.target.closest("a, button, [role=listitem]")) return;
          e.currentTarget.closest(".turn-user")?.classList.toggle("cx-show");
        },
      },
      h(
        "div",
        { class: "bubble" },
        (turn.images || []).length > 0 &&
          h(
            "div",
            { class: "bubble-gallery", role: "list", "aria-label": t("att.gallery") },
            turn.images.map((img, k) =>
              h(
                "div",
                { role: "listitem", "data-att": img.name },
                imageCard(img, {
                  compact: true,
                  onOpen: () => handlers.onLightbox(turn.images, k),
                }),
                !turn.shared && state.health?.tools?.includes("generate_image") &&
                  button("btn-ghost btn-small", "edit", state.prefs.lang === "en" ? "Edit" : "Retoucher",
                    () => handlers.onPhoto?.({ turn, index: k }), { "data-act": "photo-edit", "aria-haspopup": "dialog" }),
              ),
            ),
          ),
        quotedBlocks(turn.quotes), // « Citer un passage »: what the person quoted, apart from their words
        turn.scope?.kind === "photo" &&
          h("p", { class: "bubble-scope", title: turn.scope.name }, icon("image"),
            h("span", { text: photoSourceLabel(turn.scope.name) })),
        // asked from a workbook's Bird panel: the range it was about (app.css « bubble-scope »)
        turn.scope?.kind === "workbook" &&
          h("p", { class: "bubble-scope" }, icon("make_sheet"),
            h("span", { text: `${turn.scope.range ? `${turn.scope.range} · ` : ""}${turn.scope.sheet || ""} — ${turn.scope.name || ""}` })), // prettier-ignore
        h("p", { class: "bubble-text", text: turn.content }),
        (turn.attachments || []).length > 0 &&
          h(
            "div",
            { class: "bubble-files" },
            turn.attachments.map((a) => {
              const doc = typeof a === "string" ? { name: a } : a;
              const full = (state.conv?.attachments || []).find((x) => x.name === doc.name);
              const excerpt = full && full.encoding !== "base64" && full.content ? full.content : "";
              if (full?.content && !full.lost && /\.(xlsx|xlsm|xls|csv|tsv)$/i.test(doc.name)) {
                const open = () => import("./workbook.js").then((m) =>
                  state.conv?.attachments?.includes(full) && m.openViewer(doc.name));
                const sheet = docCard(doc, { compact: true, onOpen: open });
                const label = t("att.sheet.label", { name: doc.name });
                sheet.setAttribute("role", "button");
                sheet.setAttribute("aria-description", label);
                return h("div", { class: "att-docx" }, sheet,
                  button("btn-quiet btn-small att-docx-open", "make_sheet", t("att.sheet.open"), open,
                    { "data-act": "open-sheet", "aria-label": label }));
              }
              if (!full?.content || full.lost || full.encoding !== "base64" || !/\.(docx|pptx)$/i.test(doc.name))
                return docCard(doc, { compact: true, excerpt });
              const open = () => {
                const conv = state.conv;
                if (!conv?.attachments?.includes(full) || !conv.turns.includes(turn)) return;
                let file = officeUploads.get(full);
                if (file?.data !== full.content) {
                  file = {name:full.name, data:full.content, size:full.size, originalUpload:full.name};
                  officeUploads.set(full,file);
                }
                fileActions(file,conv,{att:full, user:turn}).review?.();
              };
              const card = docCard(doc, {compact:true,onOpen:open});
              card.setAttribute("role","button");
              card.setAttribute("aria-description",t("att.docx.open.label",{name:doc.name}));
              return h(
                "div",
                { class: "att-docx" },
                card,
                button("btn-quiet btn-small att-docx-open", "edit", t("att.docx.open"),
                  open, { "data-act": /\.pptx$/i.test(doc.name) ? "open-pptx" : "open-docx",
                    "aria-label": t("att.docx.open.label", { name: doc.name }) }),
              );
            }),
          ),
      ),
    ),
    // every question can be copied, edited in place (a new version from there) and shows its versions
    h(
      "div",
      { class: "cx-user-acts", role: "group", "aria-label": t("turn.you") },
      pager,
      button("btn-quiet btn-icon btn-small", "copy", t("cx.copy.user"), () => copyText(turn.content, t("cx.copied.user")), {
        "data-act": "copy-user",
      }),
      button("btn-quiet btn-icon btn-small", "edit", t("cx.edit"), () => editUser(turn), {
        "data-act": "edit",
        "data-idle-only": "", // hidden while an answer is written (#conversation.is-busy, app.css)
      }),
      // « ☆ Garder cette demande »: kept for « / » and « + Outils » (answer-menu.js), never sent on its own
      handlers.onKeep &&
        button("btn-quiet btn-icon btn-small", "star", t("am.keep"), () => handlers.onKeep(turn), { "data-act": "keep" }),
    ),
  );
}

/** The lazy modules, or null: the conversation is drawn again once they arrive (lazy.js). */
function heavy() {
  if (lazy.ready()) return true;
  if (deps) deps.heavy = true; // drawn again (that turn alone) once they are here
  lazy.whenReady(redraw);
  return false;
}
const redraw = () => state.conv && renderConversation();

// Show saved code before the editor bundle arrives. The real card handles version selection.
function savedCode(turn) {
  const conv = state.conv, ref = turn.answer?.canvas;
  const a = conv?.canvas?.list?.[ref?.aid];
  if (a?.kind !== "code" || turn.status !== "done") return null;
  const v = a.versions?.find(x => x.n === ref.version) || a.versions?.[a.cur];
  if (!v?.doc) return null;
  const kind = t("cx.deliv.kind.code");
  const meta = h("span", { class: "card-meta cv-card-meta", role: "status", text: kind });
  const act = "cv-open-" + a.aid;
  const open = button("btn-outline btn-small cv-card-open", "expand", t("cx.deliv.open"), async () => {
    if (open.ariaBusy === "true") return;
    open.focus({ preventScroll: true });
    open.ariaBusy = "true";
    meta.textContent = t("files.opening");
    if (!await lazy.load().catch(() => null)) {
      open.ariaBusy = "false";
      meta.textContent = kind;
      return;
    }
    // fillAssistant restores focus by data-act. Switching chats or moving away cancels the request.
    const ready = rendered.get(turn)?.el.querySelector(".cv-card-code .cv-card-open");
    if (conv === state.conv && ready?.dataset.act === act && ready === document.activeElement) ready.click();
  }, { "data-act": act });
  return h("div", { class: "card card-head cv-card" },
    h("span", { class: "card-icon cv-card-icon" }, icon("spark")),
    h("div", { class: "card-title cv-card-text" }, h("strong", { class: "card-name", text: v.doc.title || kind }), " ", meta),
    h("span", { class: "cv-card-actions" }, open));
}

/** « ‹ 1/2 › » for turns[i], or null: only a turn with versions reads the busy state. */
function pagerFor(turns, i, onSwitch) {
  return versionInfo(turns, i) ? versionPager(turns, i, onSwitch, busyNow()) : null;
}

// turn -> { el, sig, busy, heavy }: the article drawn for it and what it was drawn from. A send or the end of an
// answer used to rebuild every turn (1.3 s in a 160-turn chat on a mid phone): now only the turns whose data, place
// or read state changed are drawn again (docs/measures/chat-mobile-perf-a11y-2026-12-02.md).
let rendered = new WeakMap();
let renderedFor = "";

// Keep the editor. Redraw the focused answer in place so fillAssistant restores the same action.
function resetRendered() {
  const edit = rendered.get(editingTurn);
  const el = document.activeElement?.closest?.(".turn-bird");
  const turn = el && state.conv?.turns.find(t => rendered.get(t)?.el === el);
  rendered = new WeakMap();
  if (edit?.el.isConnected) rendered.set(editingTurn, edit);
  if (turn) rendered.set(turn, { el });
}

/** Everything outside the turns a drawing reads: when it changes, every turn is drawn again. */
function globalKey() {
  let prefs = "";
  try {
    prefs = JSON.stringify(state.prefs || {});
  } catch {
    prefs = String(Date.now()); // unreadable: never reuse
  }
  // Language and health affect the drawing, including after a late health response.
  return [
    state.conv?.id,
    state.conv?.lang || "",
    activeMode(),
    state.online,
    (state.conv?.attachments || []).length,
    prefs,
    healthStamp(state.health),
    state.waitTurn || "",
    state.stale, // a newer deployment seen: a new tool's step and card say so (update.js)
  ].join("|");
}

const healthIds = new WeakMap();
let healthSeq = 0;
/** One number per health object received (and its model state, which a poll updates in place). */
function healthStamp(health) {
  if (!health || typeof health !== "object") return "-";
  if (!healthIds.has(health)) healthIds.set(health, ++healthSeq);
  return `${healthIds.get(health)}:${health.model_state || ""}`;
}

const altsKey = (key, value) =>
  key === "alts" ? (value && Array.isArray(value.list) ? `${value.list.length}:${value.at}` : null) : value;

/** The data a turn is drawn from, as a string; null when it cannot be reused (live, in the canvas, or unreadable). */
export function turnKey(turn, i, isLast, editing = false) {
  // A restored thumbnail changes the bubble, not the live draft in its place.
  if (editing && !turn.hidden) return `edit:${i}`;
  if (turn.files?.some(f => handlers.fileState?.has(f))) return null;
  if (turn.role === "assistant" && (turn.status !== "done" || turn.canvasLive || turn.answer?.canvas)) return null;
  try {
    return `${i}|${isLast ? 1 : 0}|${JSON.stringify(turn, altsKey)}`;
  } catch {
    return null;
  }
}

function drawTurn(turn, i, isLast, prev) {
  deps = { busy: false, heavy: false };
  let el;
  try {
    if (turn.role === "user")
      el = turn.hidden ? h("div", { class: "turn turn-hidden", hidden: true }) : renderUser(turn, i);
    else {
      turn.ui = turn.ui || {};
      el = prev?.el?.classList.contains("turn-bird") ? prev.el : h("article", { class: "turn turn-bird", "data-turn": turn.id });
      fillAssistant(el, turn, isLast);
    }
    return { el, ...deps };
  } finally {
    deps = null;
  }
}

/** The children of `root` become `nodes`, moving only what changed (a focused control stays focused). */
function reconcile(root, nodes) {
  const keep = new Set(nodes);
  for (const child of [...root.children]) if (!keep.has(child)) child.remove();
  nodes.forEach((node, k) => {
    if (root.children[k] !== node) root.insertBefore(node, root.children[k] || null);
  });
}

// A long conversation opened or reloaded: its last exchanges are drawn at once, the older ones while the page is
// idle, a few at a time, the view kept where it is (audit 4: 36 exchanges were one 476 ms task at 4x CPU).
const FIRST = 12; // entries drawn at once (6 exchanges)
const STEP = 6; // entries added per idle slice (3 exchanges: a slice stays under ~100 ms at 4x CPU)
let drawn = { conv: null, id: null, from: 0 };
let growing = 0;

/** The first entry drawn for this conversation: 0 once everything is, or when it is short or already on screen. */
function windowStart(turns) {
  const conv = state.conv;
  if (drawn.conv === conv) return Math.min(drawn.from, turns.length);
  // Keep the entire visible history across a sync.
  if (conv?.id && drawn.id === conv.id && !drawn.from) {
    drawn = { conv, id: conv.id, from: 0 };
    return 0;
  }
  let fresh = 0;
  for (const turn of turns) if (!rendered.get(turn)) fresh += 1;
  let from = turns.length > FIRST * 2 && fresh > FIRST * 2 ? turns.length - FIRST : 0;
  if (from && turns[from]?.role === "assistant") from -= 1; // an exchange is never cut from its question
  drawn = { conv, id: conv?.id || null, from };
  if (from) growSoon();
  return from;
}

function growSoon() {
  if (growing) return;
  const idle = globalThis.requestIdleCallback || ((fn) => setTimeout(fn, 16));
  growing = idle(grow, { timeout: 400 });
}

/** One idle slice: STEP older entries, the scroll position kept on what the person is reading. */
function grow() {
  growing = 0;
  if (drawn.conv !== state.conv || !drawn.from) return;
  const scroller = $("scroll");
  const before = scroller ? scroller.scrollHeight - scroller.scrollTop : 0;
  const turns = state.conv?.turns || [];
  let from = Math.max(0, drawn.from - STEP);
  if (from && turns[from]?.role === "assistant") from -= 1;
  drawn.from = from;
  renderConversation();
  if (scroller) scroller.scrollTop = scroller.scrollHeight - before;
  if (from) growSoon();
}

/** Draw every entry now (a search hit, an export, a print reach an old exchange). */
export function drawAll() {
  if (!drawn.from) return;
  drawn.from = 0;
  renderConversation();
}

export function renderConversation() {
  const root = $("conversation");
  const turns = state.conv?.turns || [];
  // Thumbnails and health may replace a question between focus and Enter.
  const user = document.activeElement?.closest?.(".turn-user");
  const key = user && focusKey(user);
  const focused = key && turns.find(t => rendered.get(t)?.el === user);
  const keep = new Set(
    turns.filter((x) => x.role === "assistant").map((x) => x.id),
  );
  for (const id of cache.keys()) if (!keep.has(id)) cache.delete(id);
  const g = globalKey();
  if (g !== renderedFor) {
    resetRendered();
    renderedFor = g;
  }
  const busy = !!state.busy;
  const from = windowStart(turns);
  const nodes = turns.slice(from).map((turn, j) => {
    const i = from + j;
    if (turn.role === "assistant") turn.ui = turn.ui || {}; // before the key: drawing would add it
    const isLast = i === turns.length - 1;
    const sig = turnKey(turn, i, isLast, editingTurn === turn);
    const prev = rendered.get(turn);
    if (prev && sig !== null && prev.sig === sig && !prev.heavy && (!prev.busy || prev.busyWas === busy)) return prev.el;
    const out = drawTurn(turn, i, isLast, prev);
    rendered.set(turn, { ...out, sig, busyWas: busy });
    return out.el;
  });
  markNew(turns, from, nodes, busy);
  // a branch says where it comes from, with the way back (« Ramifiée depuis … · Revenir à l'original »)
  const banner = handlers.onOpenConv && bannerFor(state.conv);
  reconcile(root, banner ? [banner, ...nodes] : nodes);
  root.classList.toggle("is-busy", busy);
  const replacement = focused && rendered.get(focused)?.el;
  if (replacement?.isConnected && document.activeElement === document.body) restoreFocus(replacement, key);
  handlers.onEditing?.(!!editingTurn && !busyNow() && turns.includes(editingTurn));
  handlers.onDrawn?.(); // every path that draws (an idle slice of a long conversation too): the messages' language
}

// N9b: only a turn added in this page settles in (CSS .turn-new); a conversation opened or reloaded shows its stored
// turns still. The turns of the conversation as first drawn are « known »; a send that opens a new chat keeps its
// question and the answer being written as new.
let knownFor = null;
const known = new WeakSet();
function markNew(turns, from, nodes, busy) {
  if (knownFor !== state.conv) {
    knownFor = state.conv;
    // a chat started by this send: its last question and the answer under way are the page's own
    const live = busy ? turns.findLastIndex((x) => x.role === "user") : -1;
    turns.forEach((x, i) => (live < 0 || i < live) && known.add(x));
  }
  turns.slice(from).forEach((turn, j) => {
    if (known.has(turn)) return;
    known.add(turn);
    const el = nodes[j];
    if (!el || el.hidden) return;
    el.classList.add("turn-new");
    const done = (e) => {
      if (e.target !== el) return; // a child's own animation (the activity line's words) bubbles here too
      el.classList.remove("turn-new");
      el.removeEventListener("animationend", done);
    };
    el.addEventListener("animationend", done);
  });
}

export function updateTurn(turn) {
  const el = document.querySelector(`[data-turn="${turn.id}"]`);
  const turns = state.conv?.turns || [];
  if (!el) return;
  const i = turns.indexOf(turn);
  const isLast = turns[turns.length - 1] === turn;
  const out = drawTurn(turn, i, isLast, { el });
  if (i >= 0) rendered.set(turn, { ...out, sig: turnKey(turn, i, isLast), busyWas: !!state.busy });
  handlers.onDrawn?.(turn);
}

/** Cheap path while tokens stream in: only the Markdown blocks that changed are touched. */
export function updateStream(turn) {
  const entry = cache.get(turn.id);
  if (!entry || !entry.md.isConnected) return updateTurn(turn);
  // the answer starts to write (again, after a draft was re-read): the activity line folds into its summary once
  if (entry.act && entry.act.el.dataset.state !== "writing" && !turn.redraft) return updateTurn(turn);
  paintMarkdown(turn, entry);
}

export function forgetRendered() {
  cache.clear();
  resetRendered();
}

// — export as Markdown

export function exportMarkdown(conv) {
  const lines = [`# ${conv.title || t("export.title")}`, ""];
  for (const turn of conv.turns) {
    if (turn.role === "user") {
      lines.push(`## ${t("turn.you")}`, "", turn.content, "");
      if ((turn.attachments || []).length)
        lines.push(turn.attachments.map((n) => `- ${n}`).join("\n"), "");
      continue;
    }
    lines.push(`## ${t("turn.bird")}`, "");
    for (const s of turn.steps || []) {
      if (s.status === "error" && s.info?.internal) continue; // a call Bird's harness turned down: not a step of the answer
      lines.push(
        `- ${toolLabel(s.tool)}${target(s.tool, s.arguments) ? ` : ${target(s.tool, s.arguments)}` : ""} (${t(`status.${s.status}`)})`,
      );
    }
    if ((turn.steps || []).length) lines.push("");
    if (turn.answer) lines.push(turn.answer.content, "");
    for (const chart of turn.answer?.charts || turn.charts || [])
      lines.push(
        `**${t("chart.export")} : ${chart.title}**`,
        "",
        lazy.mods.chart?.chartMarkdown(chart, state.prefs.lang) || "",
        "",
      );
    for (const img of turn.answer?.web_images || [])
      lines.push(`- ${t("webimg.export")} : ${img.title} — ${img.page}`);
    if ((turn.answer?.web_images || []).length) lines.push("");
    const extra = turn.answer ? lazy.mods.widgets?.widgetsText(turn, true) || "" : "";
    if (extra) lines.push(extra, "");
    const draft = turn.answer?.draft_email;
    if (draft)
      lines.push(
        `> **${t("email.title")}** — ${t("email.to")} ${Array.isArray(draft.to) ? draft.to.join(", ") : draft.to}`,
        `> **${draft.subject}**`,
        ">",
        ...String(draft.body)
          .split("\n")
          .map((l) => `> ${l}`),
        "",
      );
    for (const s of turn.answer?.sources || [])
      lines.push(`${s.n}. ${s.title} — ${s.url}`);
    if ((turn.answer?.sources || []).length) lines.push("");
    if (turn.usage) {
      const u = turn.usage;
      const energy = hasEnergy(u)
        ? `${fmtEnergy(u.energy_wh, u.energy_kind)} (${t(`kind.${u.energy_kind}`)})`
        : t("meter.energy.none.long");
      lines.push(
        `*${t("export.footprint")} : ${t("meter.tokens.split", { in: fmtInt(u.prompt_tokens), out: fmtInt(u.completion_tokens) })} · ${fmtSeconds(u.seconds)} · ${energy}*`,
        "",
      );
    }
  }
  return lines.join("\n");
}
