// « Comparer les modèles » (the Arena): the same message sent to two of Bird's models, both answers written side by
// side as they come (one column each on a phone, two on a desktop), each with the server's own figures: time,
// tokens, speed, energy. Opened from the model selector (model-picker.js), loaded on first use. A temporary chat:
// nothing is kept, nothing goes to the conversation. Logic: arena-data.js (pure, tested).
import { button, fmtEnergy, fmtInt, fmtNum, fmtSeconds, h, icon, state, t } from "./core.js";
import { STRINGS } from "./i18n.js";
import { renderMarkdown, stabilize } from "./markdown.js";
import { typeset } from "./answers.js"; // formulas: the self-hosted KaTeX, as in the chat
import { catalogVersion, cloudUsage, explicitModel, pickerRows } from "./model-picker-data.js";
import { ARENA_MAX_CHARS, applyArena, arenaBody, arenaPair, arenaVerdict, cloudPair, newSide, noticeText, sideFigures, sseEvents } from "./arena-data.js";

export const ARENA_STRINGS = {
  fr: {
    "arena.open": "Comparer les modèles",
    "arena.open.hint": "La même question à deux modèles, côte à côte",
    "arena.sub": "Le même message, envoyé à deux modèles Bird côte à côte. Conversation temporaire : rien n'est gardé, hors incident de sécurité.",
    "arena.label": "Message à comparer",
    "arena.placeholder": "Posez la même question aux deux modèles…",
    "arena.go": "Comparer",
    "arena.stop": "Arrêter",
    "arena.close": "Fermer la comparaison",
    "arena.idle": "Prêt",
    "arena.queued": "Attend l'autre modèle…",
    "arena.thinking": "Réfléchit…",
    "arena.working": "Utilise ses outils…",
    "arena.writing": "Écrit…",
    "arena.done": "Terminé",
    "arena.stopped": "Arrêté",
    "arena.error": "Erreur",
    "arena.fig.time": "Temps",
    "arena.fig.tokens": "Jetons produits",
    "arena.fig.speed": "Vitesse",
    "arena.fig.speed.v": "{n} jetons/s",
    "arena.fig.energy": "Énergie",
    "arena.fig.estimated": "(estimés)",
    "arena.thought": "A réfléchi {time}",
    "arena.steps.one": "1 étape",
    "arena.steps.many": "{n} étapes",
    "arena.faster": "Plus rapide",
    "arena.lighter": "Moins d'énergie",
    "arena.foot": "Chiffres du serveur pour chaque réponse : temps total, jetons comptés, énergie mesurée ou estimée (≈).",
    "arena.empty": "Écrivez un message à comparer.",
    "arena.cloud": "Choisissez deux modèles. Les deux réponses comptent dans votre consommation du mois. La conversation reste temporaire.",
    "arena.pick": "Choisir le modèle {n}",
    "arena.choose": "Choisissez deux modèles différents.",
    "arena.changed": "Le choix de modèles a changé. Rouvrez la comparaison pour le vérifier.",
    "arena.announce.done": "Les deux réponses sont là.",
  },
  en: {
    "arena.open": "Compare models",
    "arena.open.hint": "The same question to two models, side by side",
    "arena.sub": "The same message, sent to two Bird models side by side. Temporary chat: nothing is kept, except a security incident.",
    "arena.label": "Message to compare",
    "arena.placeholder": "Ask both models the same question…",
    "arena.go": "Compare",
    "arena.stop": "Stop",
    "arena.close": "Close the comparison",
    "arena.idle": "Ready",
    "arena.queued": "Waiting for the other model…",
    "arena.thinking": "Thinking…",
    "arena.working": "Using its tools…",
    "arena.writing": "Writing…",
    "arena.done": "Done",
    "arena.stopped": "Stopped",
    "arena.error": "Error",
    "arena.fig.time": "Time",
    "arena.fig.tokens": "Tokens out",
    "arena.fig.speed": "Speed",
    "arena.fig.speed.v": "{n} tokens/s",
    "arena.fig.energy": "Energy",
    "arena.fig.estimated": "(estimated)",
    "arena.thought": "Thought for {time}",
    "arena.steps.one": "1 step",
    "arena.steps.many": "{n} steps",
    "arena.faster": "Faster",
    "arena.lighter": "Less energy",
    "arena.foot": "The server's figures for each answer: total time, counted tokens, measured or estimated (≈) energy.",
    "arena.empty": "Write a message to compare.",
    "arena.cloud": "Choose two models. Both answers count towards this month’s usage. The conversation stays temporary.",
    "arena.pick": "Choose model {n}",
    "arena.choose": "Choose two different models.",
    "arena.changed": "The available models changed. Reopen the comparison to review your choices.",
    "arena.announce.done": "Both answers are in.",
  },
};
for (const [lang, strings] of Object.entries(ARENA_STRINGS)) Object.assign(STRINGS[lang], strings);

let open = null; // {el, scrim, sides, cols, controller, back, ...}

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");

function stateText(side) {
  if (side.status === "off") return side.reason;
  if (side.status === "queued") return t("arena.queued");
  if (side.status === "error") return t("arena.error");
  if (side.status === "stopped") return t("arena.stopped");
  if (side.status === "done") return t("arena.done");
  if (side.status === "running") {
    if (side.text || side.answer) return t("arena.writing");
    if (side.thinking) return t("arena.thinking");
    return side.steps ? t("arena.working") : t("arena.thinking");
  }
  return t("arena.idle");
}

function figureNodes(side) {
  return sideFigures(side).map((f) => {
    const value =
      f.key === "time"
        ? fmtSeconds(f.value)
        : f.key === "tokens"
          ? `${fmtInt(f.value)}${f.estimated ? ` ${t("arena.fig.estimated")}` : ""}`
          : f.key === "speed"
            ? t("arena.fig.speed.v", { n: fmtNum(f.value, 1) })
            : fmtEnergy(f.value, f.kind);
    return h("div", { class: "arena-fig" }, h("dt", { text: t(`arena.fig.${f.key}`) }), h("dd", { class: "num", text: value }));
  });
}

function buildCol(side, i) {
  const id = `arena-h-${i}`;
  const status = h("span", { class: "arena-state" });
  const answer = h("div", { class: "arena-answer md" });
  const meta = h("p", { class: "arena-meta" });
  const notice = h("p", { class: "arena-notice", hidden: true });
  const figs = h("dl", { class: "arena-figs" });
  const badges = h("p", { class: "arena-badges" });
  const el = h(
    "article",
    { class: "arena-col", "aria-labelledby": id, "data-model": side.model },
    h("header", { class: "arena-col-head" }, h("h3", { id, class: "arena-name", text: side.label }), status),
    notice,
    answer,
    meta,
    figs,
    badges,
  );
  return { el, status, answer, meta, notice, figs, badges, drawn: "" };
}

function paintCol(col, side, verdict, i) {
  col.el.dataset.status = side.status;
  col.status.textContent = stateText(side);
  col.status.classList.toggle("arena-live", side.status === "running" || side.status === "queued");
  const text = side.answer || side.text;
  if (col.drawn !== text) {
    col.drawn = text;
    col.answer.innerHTML = text ? renderMarkdown(side.answer ? text : stabilize(text)) : "";
    if (side.answer && col.answer.querySelector(".md-math")) typeset(col.answer);
  }
  const notice = noticeText(side, lang());
  const error = side.error || (side.status === "error" ? t("error.dropped") : "");
  col.notice.hidden = !notice && !error;
  col.notice.textContent = error || notice;
  col.notice.classList.toggle("is-error", !!error);
  const meta = [
    side.thought_s > 0 ? t("arena.thought", { time: fmtSeconds(side.thought_s) }) : "",
    side.steps ? t(side.steps === 1 ? "arena.steps.one" : "arena.steps.many", { n: side.steps }) : "",
  ].filter(Boolean);
  col.meta.textContent = meta.join(" · ");
  col.meta.hidden = !meta.length;
  col.figs.replaceChildren(...figureNodes(side));
  col.figs.hidden = !col.figs.firstChild;
  const marks = [verdict.faster === i && t("arena.faster"), verdict.lighter === i && t("arena.lighter")].filter(Boolean);
  col.badges.replaceChildren(...marks.map((m) => h("span", { class: "badge badge-auto arena-badge", text: m })));
  col.badges.hidden = !marks.length;
}

let frame = 0;
function paint() {
  if (!open || frame) return;
  frame = requestAnimationFrame(() => {
    frame = 0;
    if (!open) return;
    const both = open.sides.length === 2 && open.sides.every((s) => s.status === "done");
    const verdict = both ? arenaVerdict(open.sides[0], open.sides[1]) : { faster: null, lighter: null };
    open.sides.forEach((s, i) => paintCol(open.cols[i], s, verdict, i));
    const busy = open.sides.some((s) => s.status === "running" || s.status === "queued");
    for (const select of open.choices) select.disabled = busy;
    open.go.replaceChildren(icon(busy ? "stop" : "send"), h("span", { class: "btn-label", text: t(busy ? "arena.stop" : "arena.go") }));
    open.go.dataset.busy = busy ? "1" : "";
    open.el.setAttribute("aria-busy", busy ? "true" : "false");
  });
}

/** One side's stream: its events into its state, the column redrawn at most once per frame. 429 « too many at
 *  once » (a deployment that serves one answer per person at a time): the side waits for the other, then goes. */
async function runSide(side, body, signal, session) {
  const headers = { ...session.headers(), Accept: "text/event-stream" };
  if (session.version) {
    if (open !== session || !session.currentAccount() || headers["X-Bird-Mode"] !== "server" ||
        !cloudPair(state.health, session.version, session.pair.map(m => m.id)).length) {
      side.status = "error";
      side.error = t("arena.changed");
      paint();
      return "error";
    }
    headers["X-Bird-Displayed-Model"] = side.model;
    if (state.health.cloud_usage || explicitModel(side.model))
      headers["X-Bird-Price-Version"] = String(session.version);
  }
  const response = await fetch("/api/chat", {
    method: "POST",
    headers,
    body: JSON.stringify(body),
    signal,
  });
  if (!response.ok || !response.body) {
    let detail = null;
    try {
      detail = (await response.json()).detail;
    } catch {
      /* not JSON */
    }
    if (response.status === 429 && detail?.code === "concurrency_limit") return "busy";
    side.status = "error";
    side.error = response.status === 409 && session.version ? t("arena.changed")
      : String(detail?.message || `HTTP ${response.status}`).slice(0, 300);
    paint();
    return "error";
  }
  for await (const ev of sseEvents(response.body.getReader())) {
    if (signal.aborted) break;
    if (session.version && ev.type === "usage" && (ev.model_switched || (ev.model_id && ev.model_id !== side.model))) {
      side.status = "error";
      side.error = t("arena.changed");
      side.answer = side.text = "";
      break;
    }
    if (applyArena(side, ev)) paint();
    if (ev.type === "done") break;
  }
  // Only final/done with an actual answer completes this side. Keep any partial words visible.
  if (side.status === "running") side.status = signal.aborted ? "stopped" : "error";
  paint();
  return side.status;
}

async function compare() {
  if (!open) return;
  const busy = open.sides.some((s) => s.status === "running" || s.status === "queued");
  if (busy) return stop();
  const text = open.input.value.trim().slice(0, ARENA_MAX_CHARS);
  if (!text) {
    open.hint.textContent = t("arena.empty");
    open.input.focus();
    return;
  }
  if (open.version) {
    const ids = open.choices.map(select => select.value);
    const pair = cloudPair(state.health, open.version, ids);
    if (!pair.length) {
      const missing = open.choices.find(select => !select.value);
      open.hint.textContent = t(missing || ids[0] === ids[1] ? "arena.choose" : "arena.changed");
      missing?.focus();
      return;
    }
    open.pair = pair;
    open.cols = pair.map((m, i) => buildCol(newSide(m), i));
    open.el.querySelector(".arena-cols").replaceChildren(...open.cols.map(c => c.el));
  }
  open.hint.textContent = "";
  open.live.textContent = "";
  const controller = new AbortController();
  open.controller = controller;
  open.sides = open.pair.map((m) => newSide(m));
  open.cols.forEach((c) => (c.drawn = null));
  const opts = { lang: lang(), reflexion: open.reflexion, thinking: open.reflexion !== "colibri", tz: open.tz };
  const live = open.sides.filter((s) => s.status !== "off");
  for (const s of live) {
    s.status = "running";
    s.started = Date.now();
  }
  paint();
  const session = open;
  const go = (s) =>
    runSide(s, arenaBody(text, s.model, opts), controller.signal, session).catch(() => {
      if (s.status === "running" || s.status === "queued") {
        s.status = controller.signal.aborted ? "stopped" : "error";
        if (!controller.signal.aborted) s.error = t("error.dropped");
      }
      paint();
      return "error";
    });
  const results = await Promise.all(live.map((s) => go(s)));
  // a side turned away because the other was running: its turn now, alone
  for (const [i, s] of live.entries()) {
    if (results[i] !== "busy" || controller.signal.aborted) continue;
    s.status = "running";
    s.started = Date.now();
    paint();
    if ((await go(s)) === "busy") {
      s.status = "error";
      s.error = t("arena.queued");
    }
  }
  if (open && open.controller === controller) {
    open.live.textContent = open.sides.every((s) => s.status === "done")
      ? t("arena.announce.done")
      : open.sides.map((s) => s.label + " · " + stateText(s)).join(". ");
    paint();
  }
}

function stop() {
  if (!open?.controller) return;
  open.controller.abort();
  for (const s of open.sides) if (s.status === "running" || s.status === "queued") s.status = "stopped";
  paint();
}

export function closeArena() {
  if (!open) return;
  open.controller?.abort();
  document.removeEventListener("keydown", open.onKey, true);
  open.el.remove();
  open.scrim.remove();
  document.body.classList.remove("arena-open");
  const back = open.back;
  open = null;
  back?.focus?.();
}

function trapKey(e) {
  if (!open) return;
  if (e.key === "Escape") {
    e.preventDefault();
    e.stopPropagation();
    closeArena();
    return;
  }
  if (e.key !== "Tab") return;
  const items = [...open.el.querySelectorAll("button, select, textarea, [href], [tabindex]:not([tabindex='-1'])")].filter(
    (x) => !x.disabled && !x.hidden && x.offsetParent !== null,
  );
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

let sheetReady = null;
/** arena.css, versioned like this file (birds/web/assets.py): resolves once it applies (or failed, or 4 s passed). */
function styleSheet() {
  sheetReady ||= new Promise((done) => {
    const href = new URL("./arena.css", import.meta.url).href;
    if (document.querySelector(`link[href="${href}"]`)) return done();
    const link = Object.assign(document.createElement("link"), { rel: "stylesheet", href, onload: done, onerror: done });
    document.head.append(link);
    setTimeout(done, 4000);
  });
  return sheetReady;
}

/**
 * Opens the comparison. ``headers()``: the request headers of the app (its mode, its access key); ``text``: what the
 * message box holds, as a start; ``current``: the model in use; ``reflexion``: the same reasoning choice for both.
 */
export async function openArena({ headers, text = "", current = "", reflexion = "auto", tz = "", back = null,
  currentAccount = () => false } = {}) {
  if (open) closeArena();
  await styleSheet(); // never drawn without its style sheet
  if (typeof headers !== "function") return null;
  const cloud = state.health?.cloud_usage || catalogVersion(state.health);
  const version = cloudUsage(state.health)?.version ?? catalogVersion(state.health);
  const options = cloud ? pickerRows(state.health, "server", lang()).filter(m => !m.disabled) : [];
  const pair = cloud ? [] : arenaPair(state.health, current, lang());
  if (cloud ? !version || !currentAccount() || cloud.percent >= 100 || options.length < 2 ||
    headers()["X-Bird-Mode"] !== "server" : pair.length < 2) return null;
  const choices = cloud ? [1, 2].map(n => {
    const label = t("arena.pick", { n });
    return h("select", { "aria-label": label, required: true },
      h("option", { value: "", text: label }),
      options.map(m => h("option", { value: m.id, text: m.label })));
  }) : [];
  const input = h("textarea", {
    id: "arena-q",
    class: "arena-input",
    rows: "2",
    maxlength: String(ARENA_MAX_CHARS),
    placeholder: t("arena.placeholder"),
    "aria-describedby": "arena-hint",
  });
  input.value = String(text || "").slice(0, ARENA_MAX_CHARS);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      compare();
    }
  });
  const go = button("btn-primary arena-go", "send", t("arena.go"), () => compare(), { type: "button", "data-act": "arena-go" });
  const hint = h("p", { id: "arena-hint", class: "arena-hint", "aria-live": "polite" });
  const sides = pair.map((m) => newSide(m));
  const cols = sides.map((s, i) => buildCol(s, i));
  const live = h("p", { class: "sr-only", "aria-live": "polite" });
  const el = h(
    "section",
    { class: "arena", role: "dialog", "aria-modal": "true", "aria-labelledby": "arena-title", "aria-describedby": "arena-sub" },
    h(
      "header",
      { class: "arena-head" },
      h("div", { class: "arena-titles" }, h("h2", { id: "arena-title", class: "arena-title" }, icon("split"), h("span", { text: t("arena.open") })),
        h("p", { id: "arena-sub", class: "arena-sub", text: t(cloud ? "arena.cloud" : "arena.sub") })),
      button("btn-quiet btn-icon arena-close", "cross", t("arena.close"), () => closeArena(), { "data-act": "arena-close" }),
    ),
    cloud && h("div", { class: "arena-choices" }, choices),
    h(
      "div",
      { class: "arena-ask" },
      h("label", { for: "arena-q", class: "sr-only", text: t("arena.label") }),
      input,
      go,
    ),
    hint,
    h("div", { class: "arena-cols" }, cols.map((c) => c.el)),
    h("p", { class: "arena-foot", text: t("arena.foot") }),
    live,
  );
  const scrim = h("div", { class: "arena-scrim", onclick: () => closeArena() });
  document.body.append(scrim, el);
  document.body.classList.add("arena-open");
  open = { el, scrim, pair, sides, cols, input, go, hint, live, headers, reflexion, tz, back, version,
    choices, currentAccount, controller: null, onKey: trapKey };
  document.addEventListener("keydown", trapKey, true);
  paint();
  (choices[0] || input).focus();
  return el;
}
