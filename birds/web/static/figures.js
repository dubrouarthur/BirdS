// « Zéro chiffre inventé »: every figure of an answer is underlined with its status (found, computed, known, not
// verified) and opens its origin (tool, source, licence, file page, the line it was read on, the calculation); the
// « Vérifications faites » card counts them (« 12/12 chiffres retrouvés »). Everything shown comes from the server's
// report (birds/harness/figures.py), never from the model's words. Built with h() (text nodes) and the CSSOM, no
// style attribute (CSP). Keyboard: one Tab stop for the answer's figures, arrows from one to the next, Enter or
// Space opens the origin, Escape closes it.
import { h, t } from "./core.js";
import { safeUrl } from "./markdown.js";
import { GREEN, ariaOf, cleanFigures, figureChips, figureCounts, figureGroups, locate, omittedOf, underlined, whereOf } from "./figures-data.js";

const SKIP = "pre, code, a, sup, .md-math, .katex, .fig-mark, .code-block, button, [data-no-figures]";
const ICON = {
  shield:
    '<path d="M10 3l6 2.2v4.3c0 3.6-2.4 6.3-6 7.5-3.6-1.2-6-3.9-6-7.5V5.2z"/><path d="M7.5 10l1.8 1.8 3.2-3.6"/>',
  chevron: '<path d="M6 8l4 4 4-4"/>',
};
const svg = (paths) => {
  const wrap = document.createElement("span");
  wrap.innerHTML = `<svg class="icon" viewBox="0 0 20 20" aria-hidden="true" focusable="false">${paths}</svg>`;
  return wrap.firstChild;
};
// the server's report is checked field by field the first time it is drawn (it is saved with the conversation)
const CHECKED = new WeakSet();
function figsOf(turn) {
  const a = turn?.answer;
  if (!a?.figures) return null;
  if (!CHECKED.has(a.figures)) {
    a.figures = cleanFigures(a.figures);
    if (a.figures) CHECKED.add(a.figures);
  }
  return a.figures;
}
const STATE = { found: "✓", computed: "=", known: "·", unverified: "?" };

// ------------------------------------------------------------------ the underlined figures

/** Wraps each figure of the report found in the painted answer in a mark (idempotent: a figure already marked is
 * left as it is). Returns the number of figures marked. */
export function markFigures(md, turn) {
  const fig = figsOf(turn);
  if (!md || !fig?.items?.length || md.querySelector(".fig-mark")) return 0;
  const nodes = [];
  let text = "";
  const walk = document.createTreeWalker(md, NodeFilter.SHOW_TEXT, {
    acceptNode: (n) => (n.parentElement?.closest(SKIP) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT),
  });
  for (let n = walk.nextNode(); n; n = walk.nextNode()) {
    nodes.push({ node: n, at: text.length });
    text += `${n.data}\n`; // a break between nodes: a table cell never runs into the next one (« Loire4 280 € »)
  }
  // every figure is placed on the occurrence the server read (« l'article 1500 » is not « un loyer de 1500 € »);
  // the years Bird found are not underlined (clutter), the card lists them
  const spots = locate(text, fig.items, turn.answer.content || "").filter((s) => underlined(fig.items[s.i]));
  let marked = 0;
  // from the last to the first: splitting a text node keeps the offsets of the figures before it right
  for (const spot of spots.reverse()) {
    const host = nodes.findLast((x) => x.at <= spot.start);
    if (!host || spot.end > host.at + host.node.data.length) continue; // across two text nodes: left unmarked
    const item = fig.items[spot.i];
    const mid = host.node.splitText(spot.start - host.at);
    mid.splitText(spot.end - spot.start);
    const mark = h("button", {
      type: "button",
      class: `fig-mark is-${item.status}`,
      "data-fig": String(spot.i),
      "data-status": item.status,
      "aria-label": ariaOf(item, t),
      "aria-haspopup": "dialog",
      "aria-expanded": "false",
      tabindex: "-1",
    });
    mid.replaceWith(mark);
    mark.append(mid);
    marked += 1;
  }
  const marks = md.querySelectorAll(".fig-mark");
  if (marks[0]) marks[0].tabIndex = 0;
  return marked;
}

// ------------------------------------------------------------------ the origin popover

let pop = null; // {el, mark}

function closePop(refocus = false) {
  if (!pop) return;
  const { el, mark } = pop;
  mark.setAttribute("aria-expanded", "false");
  mark.removeAttribute("aria-controls");
  mark.removeAttribute("aria-describedby");
  el.remove();
  pop = null;
  if (refocus) mark.focus();
}

function place(el, anchor) {
  const r = anchor.getBoundingClientRect();
  const w = Math.min(320, innerWidth - 24);
  el.style.width = `${w}px`;
  const left = Math.min(Math.max(12, r.left + r.width / 2 - w / 2), innerWidth - w - 12);
  const hgt = el.offsetHeight;
  const above = r.top - hgt - 8 >= 12;
  el.style.left = `${left}px`;
  el.style.top = `${above ? r.top - hgt - 8 : Math.min(r.bottom + 8, innerHeight - hgt - 12)}px`;
  el.dataset.side = above ? "above" : "below";
}

/** The origin of one figure, as a small card (also used in the « Vérifications faites » list). */
export function originBody(item) {
  const link = (ref, key) => {
    if (!ref?.label) return null;
    const url = ref.url && safeUrl(ref.url);
    return h(
      "p",
      { class: "fig-ref" },
      h("span", { class: "fig-ref-k", text: t(key) }),
      url
        ? h("a", { href: url, target: "_blank", rel: "noopener noreferrer", referrerpolicy: "no-referrer", text: ref.label })
        : h("span", { text: ref.label }),
    );
  };
  const where = whereOf(item, t);
  return [
    where && h("p", { class: "fig-where", text: where }),
    item.line && h("blockquote", { class: "vc-line fig-line" }, h("span", { text: item.line })),
    item.formula && h("p", { class: "fig-formula" }, h("span", { class: "fig-ref-k", text: t("fig.formula") }), h("code", { text: item.formula })),
    item.status === "unverified" && h("p", { class: "fig-why", text: t(item.note === "arith" ? "fig.why.arith" : "fig.why.unverified") }),
    item.status === "known" && h("p", { class: "fig-why", text: t("fig.why.known") }),
    link(item.source, "fig.source"),
    link(item.license, "fig.license"),
  ];
}

function openPop(mark, turn, byKeyboard = false) {
  const item = figsOf(turn)?.items?.[Number(mark.dataset.fig)];
  if (!item) return;
  if (pop?.mark === mark) return;
  closePop();
  const id = `figpop-${turn.id || "t"}-${mark.dataset.fig}`;
  // a dialog that takes the focus when opened from the keyboard (its origin is read out, its links reachable by Tab);
  // the mark is also described by it, for a reader that stays on the mark
  const el = h(
    "div",
    { class: `fig-pop is-${item.status}`, id, role: "dialog", "aria-label": ariaOf(item, t), tabindex: "-1" },
    h(
      "p",
      { class: "fig-pop-head" },
      h("span", { class: "fig-dot", "aria-hidden": "true", text: STATE[item.status] }),
      h("span", { class: "fig-pop-status", text: t(`fig.status.${item.status}`) }),
      h("span", { class: "fig-pop-raw num", text: item.raw }),
    ),
    originBody(item),
  );
  el.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      e.stopPropagation();
      closePop(true);
    }
  });
  document.body.append(el);
  place(el, mark);
  mark.setAttribute("aria-expanded", "true");
  mark.setAttribute("aria-controls", id);
  mark.setAttribute("aria-describedby", id);
  pop = { el, mark };
  if (byKeyboard) el.focus({ preventScroll: true });
}

/** Wires one answer's marks: click or Enter opens the origin, arrows move between figures (roving tabindex). */
export function wireFigures(md, turn) {
  if (!md) return;
  md.figTurn = turn; // the turn of this answer now (a reload or a new answer event replaces the object)
  if (md.dataset.figWired) return;
  md.dataset.figWired = "1";
  md.addEventListener("click", (e) => {
    const mark = e.target.closest?.(".fig-mark");
    if (!mark) return;
    e.preventDefault();
    if (pop?.mark === mark) closePop();
    else openPop(mark, md.figTurn, e.detail === 0); // detail 0: Enter or Space, not a pointer
  });
  md.addEventListener("keydown", (e) => {
    const mark = e.target.closest?.(".fig-mark");
    if (!mark) return;
    const marks = [...md.querySelectorAll(".fig-mark")];
    const i = marks.indexOf(mark);
    const go = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1, Home: -i, End: marks.length - 1 - i }[e.key];
    if (go === undefined) return;
    e.preventDefault();
    const next = marks[Math.max(0, Math.min(marks.length - 1, i + go))];
    for (const m of marks) m.tabIndex = m === next ? 0 : -1;
    closePop();
    next.focus();
  });
}

if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
  document.addEventListener("click", (e) => {
    if (pop && !pop.el.contains(e.target) && !e.target.closest?.(".fig-mark")) closePop();
  });
  document.addEventListener(
    "keydown",
    (e) => {
      if (e.key === "Escape" && pop) {
        e.stopPropagation();
        closePop(true);
      }
    },
    true,
  );
  addEventListener(
    "scroll",
    () => {
      if (!pop) return;
      const r = pop.mark.getBoundingClientRect();
      if (r.bottom < 0 || r.top > innerHeight) closePop();
      else place(pop.el, pop.mark);
    },
    true,
  );
  addEventListener("resize", () => pop && closePop());
}

// ------------------------------------------------------------------ « Vérifications faites »

function row(item) {
  return h(
    "li",
    { class: `vc-item fig-item is-${item.status}`, "data-fig-status": item.status },
    h("span", { class: "vc-value num", text: item.raw }),
    h("div", { class: "vc-body" }, originBody(item)),
    h(
      "span",
      { class: "vc-state" },
      h("span", { class: "sr-only", text: t(`fig.status.${item.status}`) }),
      h("span", { "aria-hidden": "true", text: STATE[item.status] }),
    ),
  );
}

/** The card under the answer: the badge (« 12/12 chiffres retrouvés »), the counts, each figure with its origin,
 * and, when figures were not found, the next steps (source them, compute them, take them out). */
export function renderFigures(turn, onSuggest) {
  const fig = figsOf(turn);
  if (!fig?.items?.length || turn.status === "running") return null;
  const c = figureCounts(fig);
  if (!c.n) return null;
  turn.ui ||= {};
  const all = c.ok === c.n;
  const counts = [
    c.computed > 0 && h("span", { class: "vc-count is-verified" }, h("b", { class: "num", text: String(c.computed) }), ` ${t("fig.count.computed", { n: c.computed })}`),
    c.unverified > 0 && h("span", { class: "vc-count is-review" }, h("b", { class: "num", text: String(c.unverified) }), ` ${t("fig.count.unverified", { n: c.unverified })}`),
    c.known > 0 && h("span", { class: "vc-count" }, h("b", { class: "num", text: String(c.known) }), ` ${t("fig.count.known", { n: c.known })}`),
  ];
  const chips = onSuggest ? figureChips(fig, t) : [];
  const omitted = omittedOf(fig);
  const box = h(
    "details",
    { class: `vc fig-card${all ? " is-all" : " is-some"}`, "data-figures": "", open: turn.ui.figOpen || null },
    h(
      "summary",
      { class: "vc-head" },
      h("span", { class: "vc-badge", "aria-hidden": "true" }, svg(ICON.shield)),
      h(
        "span",
        { class: "vc-title-wrap" },
        h("span", { class: "vc-title", text: t("fig.title") }),
        h(
          "span",
          { class: "vc-counts" },
          h("span", { class: `vc-count fig-badge${all ? " is-verified" : ""}` }, h("b", { class: "num", text: `${c.ok}/${c.n}` }), ` ${t("fig.badge", { n: c.n })}`),
          counts,
        ),
      ),
      h("span", { class: "vc-chev", "aria-hidden": "true" }, svg(ICON.chevron)),
    ),
    h(
      "div",
      { class: "vc-body-wrap" },
      figureGroups(fig).map(([s, list]) =>
        h(
          "section",
          { class: "vc-group" },
          h("h4", { class: "vc-group-title", text: t(`fig.group.${s}`) }),
          h("ol", { class: "vc-list" }, list.map(row)),
        ),
      ),
      omitted > 0 && h("p", { class: "vc-foot fig-omitted", "data-fig-omitted": String(omitted), text: t("fig.omitted", { n: omitted }) }),
      h("p", { class: "vc-foot", text: t("fig.foot") }),
    ),
  );
  box.addEventListener("toggle", () => {
    turn.ui.figOpen = box.open;
  });
  if (!chips.length) return box;
  // the next steps for the figures not verified show under the card, open or closed: no need to open it to act
  return h(
    "div",
    { class: "fig-wrap" },
    box,
    h(
      "div",
      { class: "chips-row fig-chips", role: "group", "aria-label": t("fig.chips") },
      chips.map((it) =>
        h(
          "button",
          { class: `mchip mchip-fig-${it.kind}`, type: "button", "data-act": `fig-${it.kind}`, title: it.prompt, onclick: () => onSuggest(it.prompt) },
          h("span", { class: "mchip-arrow", "aria-hidden": "true" }, "↳"),
          h("span", { class: "mchip-text" }, it.label),
        ),
      ),
    ),
  );
}

export { GREEN };
