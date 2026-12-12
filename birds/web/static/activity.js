// While Bird is still working on a turn: ONE activity line, at one place (right under « Bird »), that always says in
// plain words what Bird is doing now, and that folds into one quiet summary line when the answer starts to write
// (docs/UX.md « Pendant que Bird travaille »). The rules are in activity-data.js (pure, tested with node); here is
// the element. It is built once per turn and then updated in place: the dot keeps turning, the reader's focus and the
// open state stay, and only a text that really changed fades in. Every word comes from the stream's events.
import { elapsed, fmtSeconds, h, icon, state, stepTool, t, toolLabel } from "./core.js";
import * as A from "./activity-data.js";
import { flyingSub, flyingText } from "./reflexion.js";
import { isWorkTurn } from "./work-data.js";
import { workNowText, workSummaryText } from "./work-view.js";

const say = (part) => {
  const text = t(part.key, part.vars);
  return text === part.key && part.fallback ? t(part.fallback) : text;
};

/** « 12 s », « 1 min 05 »: a whole number of seconds, as the running timer writes it. */
export function duration(seconds) {
  const s = Math.max(0, Math.round(Number(seconds) || 0));
  return s < 60
    ? `${s} ${t("unit.s")}`
    : `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")}`;
}

/** The folded line: « A réfléchi 12 s · 5 recherches · 1 page lue · 2 sources ». */
export function summaryText(turn) {
  const parts = A.activitySummary(turn);
  // a work turn: what changed and how it was checked (« 2 fichiers modifiés · +14 −3 · tests réussis »), never the
  // tools' names in a row (« Outil · Outil », chat audit 11/12/2026 defect 6)
  const work = isWorkTurn(turn) ? workSummaryText(turn) : "";
  return (work ? parts.filter((p) => p.key === "act.sum.thought" || p.key === "act.sum.worked" || /^act\.sum\.failed/.test(p.key)) : parts)
    .map((p) =>
      p.key === "act.sum.thought" || p.key === "act.sum.worked"
        ? t(p.key, { time: duration(p.vars.s) })
        : p.key === "act.sum.tool"
          ? toolLabel(p.vars.tool)
          : t(p.key, p.vars),
    )
    .concat(work || [])
    .join(" · ");
}

/** A duration in the summary line: blank under half a second (never « 0,0 s »), « 1,3 s » under 10 s, then whole
 * seconds (« 12 s », « 1 min 05 »). */
export function sumDuration(seconds) {
  const s = Number(seconds) || 0;
  if (!(s >= 0.5)) return "";
  return s < 9.95 ? fmtSeconds(s) : duration(s);
}

/**
 * The one summary of an answer's work (C3), the same grammar for every kind: `action · n sources · durée` (the
 * chevron is the caller's). The parts of the folded line (« 1 recherche · Fiche encyclopédique · 1 source »), else
 * `fallback` (« Réflexion », « 2 étapes »); then the time the steps took when no part already says a time.
 */
export function answerSummary(turn, { fallback = "", seconds = 0 } = {}) {
  const parts = A.activitySummary(turn);
  const timed = parts.some((p) => p.key === "act.sum.thought" || p.key === "act.sum.worked");
  return [summaryText(turn) || fallback, timed ? "" : sumDuration(seconds)].filter(Boolean).join(" · ");
}

/** The folded line as nodes: each part on one piece (« 2 sources » never split), the « · » kept with the part before
 * it (`.sum-part` does not wrap), so a line wrapped at 360 px breaks only between parts and never starts with a
 * separator. The same text as summaryText. */
export function summaryNodes(text) {
  const parts = String(text || "").split(" · ");
  const last = parts.length - 1;
  // the last part ends in a word joiner (U+2060): the chevron after it never goes alone to a new line
  return parts.flatMap((part, i) => [
    h("span", { class: "sum-part", text: i < last ? `${part} ·` : `${part}\u2060` }),
    i < last ? " " : null,
  ]);
}

/** What Bird is doing now, in words: `{ state, tool, text, ctx }` (ctx: the quiet line under it). */
export function activityText(turn) {
  const now = A.activityNow(turn);
  let text;
  const working = now.state === "tool" ? workNowText(turn) : ""; // « Modifie script.js », « Lance les tests »
  if (working) text = working;
  else if (now.key === "rf.flying") text = flyingText(turn) || t("act.thinking");
  else if (now.state === "tool" && !now.key) {
    const key = `live.${stepTool(now.step)}`;
    const label = t(key) === key ? t("live.tool") : t(key);
    text = now.vars.what ? `${label} : ${now.vars.what}` : label;
  } else text = t(now.key, now.vars);
  if (!/[…]$/.test(text)) text += "…";
  // a Bird AI Studio agent answers: its name, not Bird's (« Assistant réunions complète sa réponse… »)
  if (turn.studio?.name) text = text.replace(/^Bird\b/, turn.studio.name);
  const ctx = now.ctx.map(say);
  // while Bird reasons, the level and the bird are the quiet line under « Réflexion… » (C2), never the line itself
  if (now.key === "rf.flying" && flyingSub(turn)) ctx.push(flyingSub(turn));
  if (
    now.tool === "web_search" &&
    !ctx.length &&
    state.health?.tools_info?.web_label
  )
    ctx.push(
      t("live.search.via", { label: state.health.tools_info.web_label }),
    );
  if (now.tool === "read_image") ctx.push(t("live.read_image.sub"));
  return { state: now.state, tool: now.tool, text, ctx: ctx.join(" · ") };
}

/** The line of a long wait at this instant (blank before 20 s). */
export function slowText(started, kind) {
  const key = A.slowKey((Date.now() - Number(started)) / 1000, kind);
  return key ? t(key) : "";
}

/** The elapsed time of a wait, shown once it is felt (8 s); a wake-up shows it from the start. */
export function timeText(since, after) {
  const s = (Date.now() - Number(since)) / 1000;
  return s >= Number(after || 0) ? elapsed(since) : "";
}

/** A step that failed for a real reason, in one calm line: « lesechos.fr — La page n'a pas répondu à temps ». */
function failureNote(turn) {
  const failed = (turn.steps || []).filter((s) => !s.agent && A.isFailure(s));
  const last = failed[failed.length - 1];
  if (!last) return "";
  const what = A.stepTarget(last) || toolLabel(stepTool(last));
  // only the server's calm sentence (it comes with a code); a raw error text stays inside the opened step
  return last.summary && last.info && last.info.code
    ? `${what} — ${last.summary}`
    : `${what} — ${t("status.error")}`;
}

function build(turn) {
  const dot = h("span", { class: "act-dot", "aria-hidden": "true" });
  const now = h("span", { class: "act-now" });
  const time = h("span", {
    class: "live-time act-time num",
    "aria-hidden": "true",
  });
  const badge = h(
    "span",
    { class: "badge badge-warn", hidden: true },
    icon("alert"),
    t("steps.flagged"),
  );
  const chev = icon("chevron", "chev");
  const summary = h(
    "summary",
    { "data-act": "work" },
    dot,
    now,
    time,
    badge,
    chev,
  );
  const body = h("div", { class: "act-body" });
  const box = h("details", { class: "steps act" }, summary, body);
  const ctx = h("span", { class: "act-ctx wk-sub-ctx" });
  const auto = h("span", {
    class: "act-slow wk-sub-slow",
    "data-auto-sub": "",
    hidden: true,
  });
  // what the turn already holds for its answer (a card, a chart): a quiet link on the line kept under the activity
  // (its place is reserved: nothing moves when a card arrives), opened on demand, never drawn in the answer's
  // place before the answer exists
  const heldText = h("span", { class: "act-held-n" });
  const held = h("button", { class: "act-held-pill", type: "button", hidden: true, "data-act": "held" }, heldText, icon("chevron", "chev"));
  const sub = h("p", { class: "live-sub act-sub wk-sub" }, ctx, auto, held);
  // the reasoning's summary; while it is being written, its last lines (never read out word by word: the one
  // polite « Réflexion… » announcement is enough, so the live text is hidden from assistive technology)
  const peekText = h("span", { class: "act-peek-text" });
  const peek = h("p", { class: "act-peek wk-peek", hidden: true }, peekText);
  const note = h("p", { class: "act-note", hidden: true });
  const el = h("div", { class: "act-wrap" }, box, sub, peek, note);
  const a = {
    el,
    box,
    summary,
    dot,
    now,
    time,
    badge,
    chev,
    body,
    sub,
    ctx,
    auto,
    peek,
    peekText,
    note,
    held,
    heldText,
    text: null,
    fill: null,
    turn,
  };
  summary.addEventListener("click", (e) => {
    if (box.classList.contains("act-flat")) return e.preventDefault(); // nothing to open yet
    // remembered at once (the « toggle » event comes later, as a task): a redraw that lands in between, on the next
    // event of the stream, would read the old state and snap the details shut
    if (!e.defaultPrevented) a.turn.ui.steps = !box.open;
  });
  box.addEventListener("toggle", () => {
    if (box.open && a.fill) body.replaceChildren(...a.fill());
  });
  held.addEventListener("click", () => {
    a.turn.ui.steps = true;
    box.open = true;
    if (a.fill) body.replaceChildren(...a.fill());
    body.querySelector(".act-held-h")?.scrollIntoView({ block: "nearest" });
  });
  return a;
}

/**
 * The activity of a running turn, kept in `entry` (the turn's render cache) and updated in place. `body()` gives the
 * details shown when the reader opens the line (the steps' timeline, the reasoning). Null when there is nothing to
 * say: the answer writes and the turn did nothing else (a quick answer keeps no line).
 */
export function activityEl(turn, entry, body, { held = 0, work: worky = false, image = false } = {}) {
  const view = activityText(turn);
  const writing = view.state === "writing";
  const work = A.hasWork(turn) || held > 0;
  if (writing && !work) {
    entry.act = null;
    return null;
  }
  const a = entry.act || (entry.act = build(turn));
  a.turn = turn;
  a.fill = body;
  // opened on the reasoning while it was written: folded again once the answer streams (reopened, it stays open)
  if (A.foldsOnAnswer(a.el.dataset.state, view.state) && turn.ui.steps === true) turn.ui.steps = undefined;
  a.el.dataset.state = view.state;
  a.box.className = `steps act${writing ? " act-folded" : " act-live"}${work ? "" : " act-flat"}`;
  a.summary.tabIndex = work ? 0 : -1;
  const text = writing ? summaryText(turn) || t("steps.title") : image ? "Bird Image" : view.text;
  if (a.text !== text) {
    if (writing) a.now.replaceChildren(...summaryNodes(text).filter(Boolean)); // (a null child would read « null »)
    else a.now.textContent = text;
    a.now.title = text;
    if (a.text !== null) {
      // the new words fade in over the old ones' place (no jump: the line keeps its height)
      a.now.classList.remove("act-swap");
      void a.now.offsetWidth;
      a.now.classList.add("act-swap");
    }
    a.text = text;
  }
  const since = String(turn.started || Date.now());
  a.time.dataset.since = since;
  a.time.dataset.after = String(A.TIME_AFTER_S);
  a.time.hidden = writing;
  a.time.textContent = writing ? "" : timeText(since, A.TIME_AFTER_S);
  const flagged = (turn.steps || []).some((s) =>
    (s.flags || []).includes("possible_injection"),
  );
  a.badge.hidden = !flagged;
  // a work turn (files read, changed, run) shows its to-do list and steps while it runs: the live view is the point
  const open = work && (turn.ui.steps ?? (flagged || (worky && !writing)));
  a.el.classList.toggle("act-worky", worky);
  const heldSay = held ? t(held === 1 ? "wk.results.one" : "wk.results.many", { n: held }) : "";
  if (a.heldText.textContent !== heldSay) a.heldText.textContent = heldSay;
  a.held.hidden = !held || open;
  if (a.box.open !== open) a.box.open = open;
  if (open) a.body.replaceChildren(...body());
  else if (a.body.firstChild) a.body.replaceChildren();
  // the quiet line under it: its place is kept while Bird works, so that nothing moves when it fills
  a.sub.hidden = writing || (image && !held);
  if (a.ctx.textContent !== view.ctx) a.ctx.textContent = view.ctx;
  a.auto.dataset.started = since;
  a.auto.dataset.kind = view.state;
  const slow = writing ? "" : slowText(since, view.state);
  if (a.auto.textContent !== slow) a.auto.textContent = slow;
  a.auto.hidden = !slow;
  // while the reasoning is written (« reasoning_live »), its freshest lines; then the summary of the whole one
  const live = !writing && typeof turn.thinkingLive === "string";
  const peek = writing ? "" : live ? A.thinkingTail(turn.thinkingLive, 200) : A.reasoningPeek(turn.reasoning);
  if (a.peekText.textContent !== peek) a.peekText.textContent = peek;
  a.peek.classList.toggle("act-peek-live", live);
  if (live) a.peek.setAttribute("aria-hidden", "true");
  else a.peek.removeAttribute("aria-hidden");
  a.peek.hidden = !peek && !live; // a live reasoning keeps its two lines from its first word: nothing jumps
  // … and a turn that may reason keeps that room from its first frame to its answer (work-view.css « wk-reserve »;
  // measured live on 11/12/2026: 57 → 102 → 80 px as the reasoning came and went)
  a.el.classList.toggle("wk-reserve", !writing && (!!turn.thinking || live || !!peek));
  const note = writing ? "" : failureNote(turn); // hidden while the list is open (CSS): the step's row says it
  if (a.note.textContent !== note) a.note.textContent = note;
  a.note.hidden = !note;
  return a.el;
}
