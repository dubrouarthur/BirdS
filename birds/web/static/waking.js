// The wait while the hosted model's machine starts (/api/health « model_state: waking »). Never a modal on arrival:
// a calm card above the message box (wakeCard: title, bar, « Votre message partira dès que Bird est prêt », « Jouer
// en attendant ») keeps the message box free, and asks the health every 5 s (watchWaking). « Jouer en attendant »
// opens the waiting sheet: a calm modal sheet that says why, honestly (the machines switch off when idle to save energy,
// one is starting for them), shows a loading bar (elapsed time against a typical start, never full before the model
// answers) and, under it, offers a small, quiet game in thin line (waking-game.js, loaded when the sheet opens). Not to
// everyone's taste: « Masquer le jeu » hides it for good in this browser (Bird's prefs), « Jouer en attendant » brings
// it back (waking-data.js gameShown / withGame). The
// person can close it at any time: the message stays kept and goes on its own once the model answers (app.js).
// While it is open the health is asked after 1 s, then every 5 s (the only poller then: app.js's « Me prévenir »
// waits on it); « Prêt » then closes it, a model gone « down » closes it for the page's paused or opening card. Logic: waking-data.js; strings:
// waking-i18n.js; styles: waking.css (loaded with the sheet). Never shown in the demo, Bird local or « Mon endpoint ».

import { announce, button, h, icon, savePrefs, state, t } from "./core.js";
import { STRINGS } from "./i18n.js";
import {
  READY_CLOSE_MS,
  WAKE_FIRST_POLL_MS,
  WAKE_POLL_MS,
  WAKE_TYPICAL_S,
  bestKeeper,
  gameShown,
  remindState,
  wakeBar,
  wakeClock,
  wakeEpisode,
  wakeHealth,
  wakeLeftMin,
  wakeReduce,
  wakeSince,
  withGame,
} from "./waking-data.js";
import { WAKING_STRINGS } from "./waking-i18n.js";

for (const [lang, strings] of Object.entries(WAKING_STRINGS)) Object.assign(STRINGS[lang], strings);

const BEST_KEY = "bird.wake.best";
let hooks = {}; // { onHealth(health), onReady(), onClosed() }
let S = wakeReduce(null, {});
let firstSeen = 0; // when this visit first saw the machine starting: the bar goes on across a close and a reopen
let dialog = null;
let ui = null; // the sheet's live parts
let game = null;
let tick = 0;
let poll = 0;
let shutTimer = 0;
let autoClosing = false;
let opening = null;
let gen = 0; // each opening's number: a slower, older one never builds a second sheet
let finalScore = null; // the run's score when « Prêt » came mid-game, said beside it
let keeper = null; // the record (waking-data.js bestKeeper), saved the moment a run beats it

export function setWakingHooks(next) {
  hooks = next || {};
}

/** The sheet is on screen (open or saying « Prêt »). */
export const wakingShown = () => S.phase !== "closed";
/** The health is being asked for this start: the sheet is open or the card above the message box is shown. */
export const wakingWatched = () => S.phase !== "closed" || watching;

const reduced = () => !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
const coarse = () => !!window.matchMedia?.("(pointer: coarse)").matches; // a phone or a tablet: « Touchez »
const hintKey = () => (reduced() ? "wake.game.reduced" : coarse() ? "wake.game.hint.touch" : "wake.game.hint");

function readBest() {
  try {
    return Math.max(0, Number(localStorage.getItem(BEST_KEY)) || 0);
  } catch {
    return 0;
  }
}
function writeBest(n) {
  try {
    localStorage.setItem(BEST_KEY, String(n));
  } catch {
    /* private window: the record lives for this visit only */
  }
}

function sheet() {
  const href = new URL("./waking.css", import.meta.url).href; // versioned like this file (birds/web/assets.py)
  const there = document.querySelector(`link[href="${href}"]`);
  if (there) return Promise.resolve();
  const link = Object.assign(document.createElement("link"), { rel: "stylesheet", href });
  const done = new Promise((resolve) => {
    link.addEventListener("load", resolve, { once: true });
    link.addEventListener("error", resolve, { once: true });
    setTimeout(resolve, 1500);
  });
  document.head.append(link);
  return done;
}

function mark() {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 64 56");
  svg.setAttribute("class", "wk-mark");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("focusable", "false");
  for (const d of [
    "M5 49C15 45.5 26 40.5 36 34.5c3-1.8 5.2-5.1 8.4-7.1 3.9-2.4 8.6-1.5 10.8 1.9L61.5 30.4l-5.6 2.3c-1 3.1-3.4 5.7-6.9 7.4C38 45.2 22 49.5 5 49z",
    "M40.5 31.5C38.5 21 30 10.5 14.5 5.5c4.2 6.8 6.2 14.2 8.2 20.9 1.3 4.3 3.3 8.2 6.8 11.3z",
    "M43.5 28.5c.5-7.8 3.8-15.8 10.8-22.3-1 5.9-.3 10.7-.8 15.3-.3 3.2-1.7 5.8-4.6 7.6z",
  ]) {
    const path = document.createElementNS(ns, "path");
    path.setAttribute("d", d);
    path.setAttribute("fill", "currentColor");
    svg.append(path);
  }
  return svg;
}

function scoreText(score = 0) {
  return `${t("wake.game.score", { n: score })} · ${t("wake.game.best", { n: keeper ? keeper.best : readBest() })}`;
}

/** The game's part of the sheet: a quiet label and « Masquer le jeu » above the scene, the hint and score under it. */
function gamePart() {
  const canvas = h("canvas", {
    class: "wk-canvas",
    tabindex: "0",
    role: "application",
    "aria-label": t("wake.game.aria"),
    "aria-describedby": "wk-hint",
  });
  const score = h("span", { class: "wk-score num", text: scoreText(0) });
  const hint = h("p", { id: "wk-hint", class: "wk-hint", text: t(hintKey()) });
  const start = reduced()
    ? button("btn-outline btn-small", "play", t("wake.game.start"), () => play(), { "data-act": "wake-play" })
    : null;
  const hide = h("button", {
    class: "wk-link",
    type: "button",
    text: t("wake.game.hide"),
    "aria-label": t("wake.game.hide.aria"),
    "data-act": "wake-game-hide",
    onclick: () => setGame(false),
  });
  const section = h("section", { class: "wk-game", "aria-labelledby": "wk-game-title" },
    h("div", { class: "wk-game-top" }, h("h3", { id: "wk-game-title", class: "wk-game-title", text: t("wake.game") }), hide),
    canvas,
    h("div", { class: "wk-game-foot" }, hint, start, score)); // prettier-ignore
  canvas.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    canvas.focus({ preventScroll: true });
    play();
  });
  return { section, canvas, score, hint, hide };
}

/** The game hidden: one discreet line to bring it back. */
function offPart() {
  const show = h("button", {
    class: "wk-link wk-show",
    type: "button",
    "data-act": "wake-game-show",
    onclick: () => setGame(true),
  }, icon("play"), h("span", { text: t("wake.game.show") })); // prettier-ignore
  return { section: h("div", { class: "wk-game-off" }, show), show };
}

function build() {
  const fill = h("span", { class: "wk-fill" });
  const bar = h("div", {
    class: "wk-bar",
    role: "progressbar",
    "aria-valuemin": "0",
    "aria-valuemax": "100",
    "aria-valuenow": "0",
    "aria-labelledby": "wk-bar-label",
  }, fill); // prettier-ignore
  const secs = h("span", { class: "wk-secs num", "aria-hidden": "true" });
  const note = h("p", { class: "wk-note", text: t("wake.usual") });
  const label = h("span", { id: "wk-bar-label", class: "wk-bar-label", text: t("wake.bar") });
  const live = h("p", { class: "sr-only", "aria-live": "polite" });
  const queued = h("p", { class: "wk-queued" });
  const close = h("button", {
    class: "btn btn-outline",
    type: "button",
    text: t("wake.close"),
    "aria-label": t("wake.close.aria"),
    "data-act": "wake-close",
  });
  const remind = h("button", { class: "btn btn-primary wk-remind", type: "button", "data-act": "wake-remind" });
  const remindNote = h("p", { class: "wk-remind-note", role: "status" });
  remind.addEventListener("click", askRemind);
  const title = h("h2", { id: "wk-title", class: "wk-title", text: t("wake.title") });
  const shown = gameShown(state.prefs);
  const part = shown ? gamePart() : offPart();
  const acts = h("div", { class: "wk-acts" }, !shown && part.section, remind, close); // hidden: « Jouer en attendant » beside « Fermer »
  const d = h("dialog", { class: "wk-sheet", "aria-labelledby": "wk-title", "aria-describedby": "wk-lead" },
    h("div", { class: "wk-head" }, h("span", { class: "wk-badge" }, mark()), title),
    h("p", { id: "wk-lead", class: "wk-lead", text: t("wake.lead") }),
    h("div", { class: "wk-progress" },
      h("div", { class: "wk-bar-top" }, label, secs), bar, note),
    queued,
    remindNote,
    shown && part.section,
    live,
    acts);  // prettier-ignore
  close.addEventListener("click", () => d.close()); // its own sheet, never a newer one
  d.addEventListener("keydown", (e) => {
    if (!game || !ui?.canvas) return; // the game hidden: every key is the page's
    const k = e.key;
    if (k !== " " && k !== "ArrowUp" && !(k === "Enter" && e.target === ui.canvas)) return;
    if (e.target.closest?.("button, a, input, textarea, select")) return; // a focused button keeps its keys
    if (reduced() && game.game.state === "idle" && e.target !== ui.canvas) return;
    e.preventDefault();
    play();
  });
  d.addEventListener("close", () => onClose(d));
  ui = { fill, bar, secs, note, label, live, queued, title, close, acts, remind, remindNote, part, ...part };
  return d;
}

/** « Masquer le jeu » / « Jouer en attendant »: remembered in this browser (Bird's prefs), the focus kept in place. */
function setGame(on) {
  if (!ui) return;
  state.prefs = withGame(state.prefs, on);
  savePrefs();
  game?.destroy(); // the record is already kept (bestKeeper)
  game = null;
  const next = on ? gamePart() : offPart();
  const prev = ui.part;
  ui.canvas = ui.score = ui.hint = ui.hide = ui.show = null;
  Object.assign(ui, { part: next }, next);
  prev.section.remove();
  if (on) ui.live.before(next.section);
  else ui.acts.prepend(next.section);
  ui.live.textContent = t(on ? "wake.game.shown" : "wake.game.hidden");
  if (on) {
    ui.canvas.focus({ preventScroll: true });
    loadGame();
  } else next.show.focus({ preventScroll: true });
}

// « Me rappeler quand Bird est prêt »: a start takes about ten minutes, nobody should have to watch it. The
// browser's own notification (asked on the click, never before), fired once when the model answers and the page is
// not in front; armed for this start only. Without the permission the tab title still says it (app.js).
let remindArmed = false;

function paintRemind() {
  if (!ui?.remind) return;
  const st = remindState(window.Notification?.permission, remindArmed);
  ui.remind.hidden = st === "off" || S.phase === "ready";
  ui.remind.textContent = t(st === "on" ? "wake.remind.on" : "wake.remind");
  ui.remind.setAttribute("aria-pressed", String(st === "on"));
  ui.remind.disabled = st === "denied";
  const note = st === "on" ? t("wake.remind.note") : st === "denied" ? t("wake.remind.denied") : "";
  if (ui.remindNote.textContent !== note) ui.remindNote.textContent = note;
  ui.remindNote.hidden = !note || S.phase === "ready";
}

async function askRemind() {
  if (remindArmed) {
    remindArmed = false; // a second press takes the reminder back
    return paintRemind();
  }
  try {
    const got = window.Notification.permission === "default" ? await window.Notification.requestPermission() : window.Notification.permission;
    remindArmed = got === "granted";
  } catch {
    remindArmed = false;
  }
  paintRemind();
}

/** The model answers: the armed reminder is shown once, only when the page is not the one being looked at. */
function fireRemind(queued) {
  if (!remindArmed) return;
  remindArmed = false;
  try {
    if (document.hidden && window.Notification?.permission === "granted")
      new Notification(t("wake.remind.title"), { body: t(queued ? "wake.remind.body" : "wake.remind.body.idle"), tag: "bird-wake" });
  } catch {
    /* notifications blocked meanwhile: the tab title says it */
  }
}

function paint() {
  if (!ui) return;
  const ready = S.phase === "ready";
  const elapsed = (Date.now() - (S.since || Date.now())) / 1000;
  const b = wakeBar(elapsed, WAKE_TYPICAL_S, ready);
  ui.fill.style.transform = `scaleX(${b.pct / 100})`;
  ui.bar.setAttribute("aria-valuenow", String(b.pct));
  ui.bar.setAttribute("aria-valuetext", ready ? t("wake.ready") : `${b.pct} %`);
  ui.secs.textContent = ready
    ? finalScore != null
      ? t("wake.ready.score", { n: finalScore })
      : ""
    : wakeClock(b.seconds);
  ui.label.textContent = ready ? t("wake.ready") : t("wake.bar");
  const left = wakeLeftMin(elapsed);
  const usual = left > 0 && left < WAKE_TYPICAL_S / 60 ? t("wake.left", { n: left }) : t("wake.usual");
  ui.note.textContent = ready ? t("wake.ready.long") : b.over ? t("wake.over") : usual;
  paintRemind();
  ui.queued.textContent = ready ? (S.queued ? t("wake.sent") : "") : t(S.queued ? "wake.queued" : "wake.write");
  dialog?.classList.toggle("wk-is-ready", ready);
}

async function loadGame() {
  if (game || !ui?.canvas) return;
  const mine = ui.canvas;
  try {
    const { mountGame } = await import("./waking-game.js");
    if (ui?.canvas !== mine || game) return; // closed, hidden (or another sheet) meanwhile
    keeper = keeper || bestKeeper(readBest, writeBest);
    game = mountGame(mine, {
      reduced: reduced(),
      label: t("wake.game.hit"),
      onScore: (n) => {
        keeper.score(n); // the record is kept at once: closing mid-run never loses it
        if (ui?.score) ui.score.textContent = scoreText(n);
      },
      onOver: (n) => {
        const record = keeper.over(n);
        if (!ui?.hint) return;
        ui.score.textContent = scoreText(n);
        const said = record ? t("wake.game.record", { n }) : t(coarse() ? "wake.game.over.touch" : "wake.game.over", { n });
        ui.live.textContent = said;
        ui.hint.textContent = said; // seen too, under the scene
        ui.hint.classList.add("wk-is-over");
      },
    });
  } catch {
    mine.closest(".wk-game")?.setAttribute("hidden", ""); // the bar and the words still say it all
  }
}

/** Space, ↑, a click, a tap or « Jouer »: flap (start, or start again after a fall). */
function play() {
  if (!game || !ui?.hint || S.phase !== "open") return;
  const before = game.game.state;
  if (!game.flap()) return; // a press just after a fall: the same press, not « play again »
  if (before === "run") return;
  keeper?.start();
  if (before === "over") {
    ui.hint.textContent = t(hintKey());
    ui.hint.classList.remove("wk-is-over");
  }
}

const asking = () => S.phase === "open" || (watching && S.phase === "closed");

async function askHealth() {
  clearTimeout(poll);
  if (!asking()) return;
  try {
    const r = await fetch("/api/health", { cache: "no-store" });
    const health = await r.json();
    if (!asking()) return;
    const act = wakeHealth(health);
    if (act === "ready") {
      watching = false;
      hooks.onHealth?.(health);
      if (S.phase === "open") return wakingReady();
      firstSeen = 0;
      S = { ...S, dismissed: null }; // this start is over: a next one may show the sheet again
      announce(t("wake.ready.long"));
      return hooks.onReady?.();
    }
    if (act === "close") {
      // paused or in error, not starting: the page's paused or opening card says it, the sheet goes
      watching = false;
      hooks.onHealth?.(health);
      return S.phase === "open" ? closeWaking() : undefined;
    }
    const since = wakeSince(health);
    if (since && since < (S.since || firstSeen || Date.now())) {
      firstSeen = since; // the server saw this start earlier (a reload, another tab): the bar counts from there
      if (S.phase !== "closed") S = { ...S, since };
      paint();
      paintCard();
    }
  } catch {
    /* the next check */
  }
  if (asking()) poll = setTimeout(askHealth, WAKE_POLL_MS);
}

// ------------------------------------------------------------------ the card above the message box

let watching = false; // the card is shown: the health is asked every 5 s (the sheet, when open, does it instead)
let card = null; // { root, fill, bar, secs, note, play }
let cardTick = 0;

/** When this start began for the page (ms): the server's sighting when it says it, else the page's first one. */
function startedAt() {
  const server = wakeSince(state.health);
  firstSeen = Math.min(firstSeen || Date.now(), server || Date.now());
  return firstSeen;
}

function paintCard() {
  if (!card) return;
  if (!card.root.isConnected) {
    clearInterval(cardTick);
    return;
  }
  const b = wakeBar((Date.now() - startedAt()) / 1000, WAKE_TYPICAL_S, false);
  card.fill.style.transform = `scaleX(${b.pct / 100})`;
  card.bar.setAttribute("aria-valuenow", String(b.pct));
  card.bar.setAttribute("aria-valuetext", `${b.pct} %`);
  card.secs.textContent = wakeClock(b.seconds);
  const note = t(card.queued ? "wake.queued" : "wake.write");
  const over = b.over ? ` ${t("wake.over")}` : "";
  if (card.note.textContent !== note + over) card.note.textContent = note + over;
}

/**
 * The card above the message box while the machine starts (app.js puts it in #model-status): the same element from
 * one refresh to the next (its bar keeps moving, a screen reader hears it once). `queued`: a message waits.
 * `compact`: the answer being written already shows its own waking line and bar in the conversation, so the card
 * keeps one line (title and « Jouer en attendant »), never a second bar with another clock.
 */
export function wakeCard({ queued = false, compact = false } = {}) {
  if (!card || card.lang !== state.prefs.lang) {
    const fill = h("span", { class: "wake-card-fill" });
    const bar = h("div", {
      class: "wake-card-bar",
      role: "progressbar",
      "aria-valuemin": "0",
      "aria-valuemax": "100",
      "aria-valuenow": "0",
      "aria-labelledby": "wake-card-title",
    }, fill); // prettier-ignore
    const secs = h("span", { class: "wake-card-secs num", "aria-hidden": "true" });
    const note = h("p", { class: "wake-card-note" });
    const play = h("button", {
      class: "link wake-card-play",
      type: "button",
      "data-act": "wake-play-open",
      onclick: () => {
        // « Jouer en attendant » is asked for: the game is shown in the sheet, even if it was hidden before
        if (!gameShown(state.prefs)) {
          state.prefs = withGame(state.prefs, true);
          savePrefs();
        }
        openWaking({ key: wakeEpisode(state.health), queued: card?.queued, asked: true });
      },
    }, icon("play"), h("span", { text: t("wake.game.show") })); // prettier-ignore
    const root = h("div", { class: "wake-card" },
      h("div", { class: "wake-card-top" },
        h("span", { class: "model-status-dot", "aria-hidden": "true" }),
        h("strong", { id: "wake-card-title", class: "wake-card-title", text: t("wake.title") }),
        secs),
      bar,
      h("div", { class: "wake-card-foot" }, note, play)); // prettier-ignore
    card = { root, fill, bar, secs, note, play, lang: state.prefs.lang, queued };
  }
  card.queued = !!queued;
  card.root.classList.toggle("is-compact", !!compact);
  paintCard();
  clearInterval(cardTick);
  cardTick = setInterval(paintCard, 1000);
  return card.root;
}

/** The card is shown (on) or gone (off): the health is asked every 5 s while it shows and the sheet is closed. */
export function watchWaking(on) {
  if (!on) {
    watching = false;
    clearInterval(cardTick);
    if (S.phase === "closed") clearTimeout(poll);
    return;
  }
  if (watching) return;
  watching = true;
  if (S.phase === "closed") {
    clearTimeout(poll);
    poll = setTimeout(askHealth, WAKE_POLL_MS);
  }
}

/**
 * Open the sheet (or update it): `key` names the wait (one start of the machine, wakeEpisode), `queued` says a
 * message waits. A sheet the person closed stays closed for that same start, unless they ask for it again
 * (`asked`: « Jouer en attendant »).
 */
export async function openWaking({ key = wakeEpisode(state.health), queued = false, asked = false } = {}) {
  startedAt(); // the server's first sighting of this start, when it says it
  if (asked && S.phase === "closed") S = { ...S, dismissed: null };
  const before = S;
  S = wakeReduce(S, { type: "open", key, queued, since: firstSeen, at: Date.now() });
  if (S === before && S.phase === "closed") return; // closed by the person for this wait
  if (before.phase !== "closed") return paint();
  clearTimeout(shutTimer);
  finalScore = null;
  const mine = ++gen;
  opening = (async () => {
    await sheet();
    // a newer opening, a close meanwhile, or a sheet already there: this one builds nothing
    if (mine !== gen || S.phase === "closed" || dialog) return;
    dialog = build();
    dialog.returnTo = document.activeElement;
    document.body.append(dialog);
    paint();
    dialog.showModal();
    // the scene takes the focus (Space plays at once) without a ring: the ring is for a keyboard that comes back to it;
    // the game hidden, « Fermer » has it (never the « Jouer en attendant » line)
    const scene = ui.canvas;
    if (scene) {
      scene.classList.add("wk-quiet");
      scene.addEventListener("blur", () => scene.classList.remove("wk-quiet"), { once: true });
      scene.focus({ preventScroll: true });
    } else ui.close.focus({ preventScroll: true });
    clearInterval(tick);
    tick = setInterval(paint, 500);
    clearTimeout(poll);
    poll = setTimeout(askHealth, WAKE_FIRST_POLL_MS);
    await loadGame();
  })();
  return opening;
}

/** The model answers: « Prêt », the queued message goes (app.js), and the sheet closes on its own. */
export function wakingReady() {
  firstSeen = 0;
  fireRemind(S.queued);
  if (S.phase !== "open") {
    if (S.phase === "closed") S = { ...S, dismissed: null };
    return;
  }
  S = wakeReduce(S, { type: "ready", at: Date.now() });
  clearTimeout(poll);
  // « Prêt » mid-run: the run stops here, its score is kept (record included) and said beside « Prêt »
  const g = game?.game;
  if (g && g.state !== "idle") {
    finalScore = g.score;
    keeper?.score(g.score);
  }
  paint();
  announce(t(S.queued ? "wake.sent" : "wake.ready.long"));
  game?.pause();
  hooks.onReady?.();
  clearTimeout(shutTimer);
  shutTimer = setTimeout(() => closeWaking(), READY_CLOSE_MS + (finalScore != null ? 1200 : 0)); // time to read it
}

/** Close without counting it as the person's choice (the model answered, or the wait ended another way). */
export function closeWaking() {
  if (!dialog) {
    gen += 1; // an opening still loading its styles builds nothing
    S = wakeReduce(S, { type: "close", user: false });
    return;
  }
  autoClosing = true;
  dialog.close();
}

function onClose(d) {
  if (d !== dialog) return d.remove(); // an older sheet: nothing of the current one changes
  S = wakeReduce(S, { type: "close", user: !autoClosing });
  autoClosing = false;
  clearInterval(tick);
  clearTimeout(poll);
  clearTimeout(shutTimer);
  game?.destroy(); // its record is already kept (bestKeeper)
  game = null;
  finalScore = null;
  ui = null;
  dialog = null;
  if (watching && S.phase === "closed") poll = setTimeout(askHealth, WAKE_POLL_MS); // the card asks again
  const back = d?.returnTo;
  d?.remove();
  if (back?.isConnected && back !== document.body) back.focus({ preventScroll: true });
  else hooks.onClosed?.();
}
