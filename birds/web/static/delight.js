// Small delights, all decorative (aria-hidden) and quiet under prefers-reduced-motion (delight.css):
// - when an answer is metered (footprint.js « bird:answer-metered »), the bird next to « Bird » lands (one last beat of
//   the wings, then still) and the receipt's leaf sprouts, as does the one of the top bar's footprint chip;
// - an Easter egg: the Konami code (↑ ↑ ↓ ↓ ← → ← → B A) sends the five birds of Mode Réflexion across the page in a
//   V, then names them. Drawings are the constants of reflexion-data.js, never model output.
import { state, t, toast } from "./core.js";
import { GREEN_STRINGS } from "./green-i18n.js";
import { STRINGS } from "./i18n.js";
import { KONAMI, konamiStep } from "./green-data.js";
import { BIRDS, LEVELS } from "./reflexion-data.js";

for (const [lang, strings] of Object.entries(GREEN_STRINGS)) Object.assign(STRINGS[lang], strings);

const still = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

/** Adds `cls` until its animation ends (or a short while, if no animation runs). */
function once(el, cls, ms = 1400) {
  if (!el) return;
  el.classList.remove(cls);
  void el.getBoundingClientRect(); // restart when it was already there
  el.classList.add(cls);
  const done = () => el.classList.remove(cls);
  window.setTimeout(done, ms);
}

/** The answer's own element, once it is drawn (the receipt arrives with the answer's last event). */
function landing(usage, tries = 0) {
  const turn = (state.conv?.turns || []).find((x) => x.usage === usage);
  if (!turn) return; // another conversation is open: nothing to show
  const el = document.querySelector(`[data-turn="${turn.id}"]`);
  const chip = el?.querySelector(".receipt-chip");
  if (!chip) {
    if (tries < 8) window.setTimeout(() => landing(usage, tries + 1), 120);
    return;
  }
  // our own classes on the parts we move (the sheets of turns.js and app.js stay theirs)
  const byline = el.querySelector(".byline");
  const mark = byline?.querySelector("svg");
  mark?.classList.add("dl-mark");
  mark?.querySelectorAll("path").forEach((p, i) => i && p.classList.add(i === 1 ? "dl-wing-b" : "dl-wing-f"));
  once(byline, "dl-landing");
  chip.querySelector("svg")?.classList.add("dl-leaf");
  chip.querySelector("span")?.classList.add("dl-figs");
  once(chip, "dl-fresh");
  const top = document.getElementById("btn-footprint");
  top?.querySelector("svg")?.classList.add("dl-leaf");
  once(top, "dl-fresh");
}

document.addEventListener("bird:answer-metered", (e) => {
  if (e.detail) window.requestAnimationFrame(() => landing(e.detail));
});

// ------------------------------------------------------------------ the Easter egg

const SVG_NS = "http://www.w3.org/2000/svg";
function flock() {
  document.querySelector(".dl-flock")?.remove();
  const wrap = document.createElement("div");
  wrap.className = "dl-flock";
  wrap.setAttribute("aria-hidden", "true");
  // a V: the albatross leads, the others trail on each side
  const places = { albatros: [0, 0], faucon: [-1, -1], chouette: [-1, 1], hirondelle: [-2, -2], colibri: [-2, 2] };
  for (const key of LEVELS) {
    const [x, y] = places[key];
    const bird = document.createElement("span");
    bird.className = "dl-bird";
    bird.dataset.level = key;
    bird.style.setProperty("--x", String(x)); // CSSOM, allowed by the CSP
    bird.style.setProperty("--y", String(y));
    const svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("class", "rf-bird");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.innerHTML = BIRDS[key];
    svg.querySelectorAll(".rf-wing").forEach((w) => w.classList.add("dl-wing"));
    svg.querySelectorAll(".rf-eye").forEach((w) => w.classList.add("dl-eye"));
    bird.append(svg);
    wrap.append(bird);
  }
  document.body.append(wrap);
  const names = LEVELS.map((k) => t(`rf.level.${k}`)).join(", ");
  const say = () => toast(`${names}${state.prefs.lang === "en" ? ":" : " :"} ${t("delight.flock")}`, "info");
  if (still()) {
    wrap.remove();
    say();
    return;
  }
  window.setTimeout(say, 1600);
  window.setTimeout(() => wrap.remove(), 3400);
}

let progress = 0;
document.addEventListener("keydown", (e) => {
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || "") || document.activeElement?.isContentEditable;
  if (typing) return void (progress = 0);
  progress = konamiStep(progress, e.key);
  if (progress === KONAMI.length) {
    progress = 0;
    flock();
  }
});

// A result card or a widget fades up as it lands in the answer being written, once: the answer is redrawn around it
// at each step (the same element moved: a CSS animation would start over), so this is a Web Animation, played on the
// first card of a running answer only. An answer reopened from the history stays still.
const CARDS = ".card, .widget";
const landed = new WeakSet();
function landCard(node) {
  const turn = node.closest?.(".turn-bird");
  if (!turn || landed.has(turn) || turn.getAttribute("aria-busy") !== "true" || still()) return;
  const card = node.matches(CARDS) ? node : node.querySelector(CARDS);
  if (!card) return;
  landed.add(turn);
  card.animate?.(
    [
      { opacity: 0, transform: "translateY(10px) scale(0.99)" },
      { opacity: 1, transform: "none" },
    ],
    { duration: 420, easing: "cubic-bezier(0.2, 0.8, 0.2, 1)" },
  );
}
const conversation = document.getElementById("conversation");
if (conversation && typeof MutationObserver === "function") {
  new MutationObserver((records) => {
    for (const r of records) for (const n of r.addedNodes) if (n.nodeType === 1) landCard(n);
  }).observe(conversation, { childList: true, subtree: true });
}
