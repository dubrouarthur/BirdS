// The official opening card (docs/LAUNCH.md): on the empty chat, before the opening, when the hosted model is down
// (paused, in error, unreachable). Never on the corporate site, never when the endpoint runs. launch-data.js holds the
// pure logic (tests/js/launch.test.mjs), launch-i18n.js the strings. The countdown ticks once a second while the
// card is visible; the health is asked again every minute and at zero, so the card goes as soon as the model runs.

import { $, activeMode, announce, button, download, h, modelState, state, t, toast } from "./core.js";
import { STRINGS } from "./i18n.js";
import { countdown, launchAt, launchEnd, launchIcs, launchShown, launchWhen } from "./launch-data.js";
import { LAUNCH_STRINGS } from "./launch-i18n.js";

for (const [lang, strings] of Object.entries(LAUNCH_STRINGS)) Object.assign(STRINGS[lang], strings);

let hooks = {}; // { onHealth(health), onUseLocal(), localOffered() }
let tick = 0;
let poll = 0;
let wasShown = false;

export function setLaunchHooks(next) {
  hooks = next || {};
}

/** Whether the opening card stands in for the pause right now (the status line and error card ask too). */
export const launchNow = () =>
  launchShown({ health: state.health, mode: activeMode(), modelState: modelState() });

/** « mardi 15 décembre à 19 h », or "" when no opening is ahead. */
export function launchWhenText() {
  const at = launchAt(state.health);
  return at ? launchWhen(at, state.prefs.lang === "en" ? "en" : "fr") : "";
}

// the official mark (design system): currentColor, ink on light, white on obsidian
const MARK =
  "M2 4Q10 8 15 16Q18 9 25 4Q23 12 24 15L29 14L24 18Q21 27 8 28Q12 23 11 20Q5 16 2 4Z";
function mark() {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 32 32");
  svg.setAttribute("class", "launch-mark");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("focusable", "false");
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", MARK);
  path.setAttribute("fill", "currentColor");
  svg.append(path);
  return svg;
}

const two = (n) => String(n).padStart(2, "0");

function cell(key, value, label) {
  return h(
    "div",
    { class: "launch-cell", "data-unit": key },
    h("span", { class: "launch-num num", text: value }),
    h("span", { class: "launch-unit", text: label }),
  );
}

function paint(root, at) {
  const c = countdown(at);
  const cells = root.querySelector(".launch-count");
  if (!cells) return;
  const set = (key, value) => {
    const el = cells.querySelector(`[data-unit="${key}"] .launch-num`);
    if (el && el.textContent !== value) el.textContent = value;
  };
  set("d", String(c.days));
  set("h", two(c.hours));
  set("m", two(c.minutes));
  set("s", two(c.seconds));
  const dl = cells.querySelector('[data-unit="d"] .launch-unit');
  if (dl) dl.textContent = t(c.days === 1 ? "launch.day" : "launch.days");
  // read out by minute, never every second
  cells.setAttribute("aria-label", t("launch.aria", { d: c.days, h: c.hours, m: c.minutes }));
}

function addToCalendar(at) {
  const site = state.health?.site_url;
  const url = site ? new URL(site, location.origin).href : location.origin;
  download(
    "bird-ouverture.ics",
    "text/calendar;charset=utf-8",
    launchIcs(at, { title: t("launch.ics.title"), description: t("launch.ics.desc"), url }),
  );
  toast(t("launch.ics.done"), "ok");
}

function card(at) {
  const when = launchWhen(at, state.prefs.lang === "en" ? "en" : "fr");
  const c = countdown(at);
  const site = state.health?.site_url;
  return h(
    "div",
    { class: "launch-card", role: "region", "aria-labelledby": "launch-title" },
    mark(),
    h("p", { class: "launch-eyebrow", text: t("launch.eyebrow") }),
    h("h2", { id: "launch-title", class: "launch-title", text: t("launch.title", { when }) }),
    h("p", { class: "launch-slogan", text: t("launch.slogan") }),
    h("p", { class: "launch-lead", text: t("launch.lead") }),
    h(
      "div",
      { class: "launch-count", role: "timer", "aria-live": "off" },
      cell("d", String(c.days), t(c.days === 1 ? "launch.day" : "launch.days")),
      cell("h", two(c.hours), t("launch.hours")),
      cell("m", two(c.minutes), t("launch.minutes")),
      cell("s", two(c.seconds), t("launch.seconds")),
    ),
    h(
      "div",
      { class: "launch-actions" },
      button("btn-primary btn-small", "calendar", t("launch.ics"), () => addToCalendar(at), {
        "data-act": "launch-ics",
      }),
      hooks.localOffered?.() &&
        button("btn-outline btn-small", "monitor", t("launch.local"), () => hooks.onUseLocal?.(), {
          "data-act": "launch-local",
        }),
      site && h("a", { class: "btn btn-outline btn-small", href: site, text: t("launch.more") }),
    ),
    h("p", { class: "launch-pillars", text: t("launch.pillars") }),
  );
}

async function refreshHealth() {
  try {
    const response = await fetch("/api/health", { cache: "no-store" });
    if (!response.ok) return;
    hooks.onHealth?.(await response.json());
  } catch {
    /* the next minute */
  }
}

function stop() {
  clearInterval(tick);
  clearInterval(poll);
  tick = poll = 0;
}

/** Show or hide the card on the empty chat; called by renderEmpty() and after every health refresh. */
export function renderLaunch() {
  const empty = $("empty");
  let slot = $("launch");
  const shown = launchNow() && !(state.conv?.turns || []).length && state.view === "chat";
  if (!empty) return;
  empty.classList.toggle("is-launch", shown);
  if (!shown) {
    stop();
    slot?.remove();
    if (wasShown && state.health?.model_state === "ready") announce(t("launch.open"));
    wasShown = false;
    return;
  }
  const at = launchAt(state.health);
  if (!slot) {
    slot = h("div", { id: "launch", class: "launch" });
    empty.prepend(slot);
  }
  if (!wasShown || slot.dataset.lang !== state.prefs.lang) {
    slot.dataset.lang = state.prefs.lang;
    slot.replaceChildren(card(at));
  }
  wasShown = true;
  if (!tick) {
    tick = setInterval(() => {
      if (document.hidden) return;
      if (Date.now() >= launchEnd(state.health)) {
        stop();
        refreshHealth(); // the opening: the health says whether the model runs; the card goes either way
        return;
      }
      paint(slot, at);
    }, 1000);
  }
  if (!poll) poll = setInterval(() => !document.hidden && refreshHealth(), 60_000);
}
