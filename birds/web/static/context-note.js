// « Contexte résumé · Pourquoi ? »: a quiet badge under the last answer of a long conversation whose earliest turns
// the server summarised (birds/harness/history.py, birds/harness/compaction.py), and its small panel: how many
// exchanges, how many facts Bird kept and checked, the estimated net reduction for this reply. Counts from the usage event only.

import { fmtNum, h, t } from "./core.js";
import { STRINGS } from "./i18n.js";
import { CONTEXT_STRINGS, contextInfo, contextLines, contextMeter, meterText } from "./context-note-data.js";

for (const [lang, strings] of Object.entries(CONTEXT_STRINGS)) Object.assign(STRINGS[lang], strings);

// a constant drawing, never model output (core.js rules: 20×20, stroke 1.6): three lines folding into one
const ICON =
  '<path d="M4 4.500h12M4 8h12"/><path d="M4 11.500h7" stroke-dasharray="1.6 1.8"/><path d="M13.500 12.500l2 2 2-2M15.500 10v4.500"/>';

function icon() {
  const wrap = document.createElement("span");
  wrap.innerHTML = `<svg class="icon" viewBox="0 0 20 20" aria-hidden="true" focusable="false">${ICON}</svg>`;
  return wrap.firstChild;
}

// A short answer can sit at the top of the screen. Prefer the side with enough
// room and stay inside the visible chat column, including with a split editor.
function placeSummary(pop) {
  const wrap = pop.parentElement;
  if (!wrap?.isConnected) return;
  const anchor = wrap.getBoundingClientRect();
  const chat = wrap.closest("#conversation")?.getBoundingClientRect();
  const left = Math.max(0, chat?.left ?? 0) + 8;
  const right = Math.min(document.documentElement.clientWidth, chat?.right ?? innerWidth) - 8;
  const above = anchor.top - Math.max(0, document.querySelector(".top")?.getBoundingClientRect().bottom || 0) - 12;
  const below = Math.min(innerHeight, document.querySelector(".composer")?.getBoundingClientRect().top || innerHeight) - anchor.bottom - 12;
  pop.style.maxInlineSize = Math.max(0, right - left) + "px";
  pop.style.insetInlineStart = Math.min(Math.max(left, anchor.left), right - pop.offsetWidth) - anchor.left + "px";
  const down = above < pop.scrollHeight + 2 && below > above;
  pop.style.insetBlockStart = down ? "calc(100% + 6px)" : "auto";
  pop.style.insetBlockEnd = down ? "auto" : "calc(100% + 6px)";
  pop.style.maxBlockSize = Math.max(80, down ? below : above) + "px";
}

window.addEventListener("resize", () => document.querySelectorAll(".cn-wrap .cn-pop").forEach(placeSummary));

/** The badge and, when open, its panel; null when nothing was summarised or while the answer is written. */
export function contextBadge(turn) {
  const info = contextInfo(turn?.usage);
  if (!info || turn.status === "running") return null;
  const id = `cn-${turn.id}`;
  const open = !!turn.ui?.ctxOpen;
  const wrap = h("span", { class: "pz-why-wrap cn-wrap" });
  const button = h(
    "button",
    {
      class: `btn btn-quiet btn-small pz-why cn-badge${open ? " is-on" : ""}`,
      type: "button",
      "data-act": "context-note",
      "aria-expanded": String(open),
      "aria-controls": id,
      "aria-label": t("cn.aria"),
      title: t("cn.aria"),
    },
    icon(),
    h("span", { class: "btn-label", text: t("cn.badge") }),
  );
  const panel = () =>
    h(
      "div",
      { class: "pz-why-pop cn-pop", id, role: "region", "aria-label": t("cn.badge") },
      h("p", { class: "pz-why-title", text: t("cn.badge") }),
      h("ul", { class: "pz-why-list ctxn-list" }, contextLines(info, t, (n) => fmtNum(n, 0)).map((l) => h("li", { text: l }))),
    );
  const set = (on) => {
    turn.ui = { ...(turn.ui || {}), ctxOpen: on };
    button.classList.toggle("is-on", on);
    button.setAttribute("aria-expanded", String(on));
    wrap.querySelector(".cn-pop")?.remove();
    if (on) {
      const pop = panel();
      pop.style.overflow = "auto";
      pop.tabIndex = 0;
      wrap.append(pop);
      if (wrap.isConnected) placeSummary(pop);
      else requestAnimationFrame(() => placeSummary(pop));
    }
  };
  button.addEventListener("click", () => set(!turn.ui?.ctxOpen));
  wrap.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && turn.ui?.ctxOpen) {
      e.stopPropagation();
      set(false);
      button.focus();
    }
  });
  wrap.addEventListener("focusout", (e) => {
    if (turn.ui?.ctxOpen && e.relatedTarget && !wrap.contains(e.relatedTarget)) set(false);
  });
  wrap.append(button);
  if (open) set(true);
  return wrap;
}

// ------------------------------------------------------------ the composer's context meter (« Conversation longue »)
// A small ring beside the send button, shown only once the conversation uses 60 % of its history budget or more (the
// last answer's usage event: history_tokens_est / budget). Its value is a role="meter" for screen readers; a
// transparent button over it opens the same note as the « Contexte résumé » badge. Nothing below 60 %.

let meterOpen = false;
const R = 7.25; // the ring's radius in its 20×20 box (stroke 2.5, inside the box)
const RING = 2 * Math.PI * R;

/** The meter for ``usage`` (the last answer's), or null below the threshold: mounted by app.js in #cm-slot.
 *  ``keepOpen``: the note stays open across a redraw of the same conversation, never into another one. */
export function contextMeterEl(usage, keepOpen = true) {
  const m = contextMeter(usage);
  if (!keepOpen) meterOpen = false;
  if (!m) {
    meterOpen = false;
    return null;
  }
  const num = (n) => fmtNum(n, 0);
  const text = meterText(m, t, contextInfo(usage), num);
  const wrap = h("span", { class: `cm-wrap${m.pct >= 90 ? " cm-high" : ""}` });
  const ring = h("span", {
    class: "cm-meter",
    role: "meter",
    "aria-valuemin": "0",
    "aria-valuemax": "100",
    "aria-valuenow": String(m.pct),
    "aria-valuetext": text.value,
    "aria-label": text.name,
  });
  const done = ((RING * m.pct) / 100).toFixed(2);
  ring.innerHTML =
    `<svg class="cm-ring" viewBox="0 0 20 20" aria-hidden="true" focusable="false">` +
    `<circle class="cm-track" cx="10" cy="10" r="${R}"/>` +
    `<circle class="cm-fill" cx="10" cy="10" r="${R}" stroke-dasharray="${done} ${RING.toFixed(2)}" transform="rotate(-90 10 10)"/></svg>`;
  const button = h("button", {
    class: `cm-btn${meterOpen ? " is-on" : ""}`,
    type: "button",
    "aria-expanded": String(meterOpen),
    "aria-controls": "cm-pop",
    "aria-label": text.label,
    title: `${text.label} · ${text.value}`,
  });
  const panel = () =>
    h(
      "div",
      { class: "pz-why-pop cn-pop cm-pop", id: "cm-pop", role: "region", "aria-label": text.label },
      h("p", { class: "pz-why-title", text: text.label }),
      h("p", { class: "cm-value num", text: text.value }),
      h("ul", { class: "pz-why-list ctxn-list" }, text.lines.map((l) => h("li", { text: l }))),
    );
  // fixed, never absolute: the dock scrolls and would clip a popover (reflexion.js, the photo menu's lesson); placed
  // above the composer, its end edge on the composer's, inside the screen from 360 px
  const place = () => {
    const pop = wrap.querySelector(".cm-pop");
    const box = (wrap.closest(".composer") || wrap).getBoundingClientRect();
    if (!pop || !box.width) return;
    pop.style.insetInlineEnd = `${Math.max(8, window.innerWidth - box.right + 8)}px`;
    pop.style.insetBlockEnd = `${Math.max(8, window.innerHeight - box.top + 8)}px`;
  };
  const outside = (e) => {
    if (!wrap.isConnected) document.removeEventListener("pointerdown", outside, true);
    else if (meterOpen && !wrap.contains(e.target)) set(false);
  };
  const set = (on) => {
    meterOpen = on;
    button.classList.toggle("is-on", on);
    button.setAttribute("aria-expanded", String(on));
    wrap.querySelector(".cm-pop")?.remove();
    document.removeEventListener("pointerdown", outside, true);
    if (on) {
      wrap.append(panel());
      requestAnimationFrame(place);
      document.addEventListener("pointerdown", outside, true);
    }
  };
  button.addEventListener("click", () => set(!meterOpen));
  wrap.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && meterOpen) {
      e.stopPropagation();
      set(false);
      button.focus();
    }
  });
  wrap.addEventListener("focusout", (e) => {
    if (meterOpen && e.relatedTarget && !wrap.contains(e.relatedTarget)) set(false);
  });
  // the share in figures beside the ring (a ring alone next to Send reads as « loading »); hidden on a phone, where
  // the meter's value and the note say it
  const pct = h("span", { class: "cm-pct num", "aria-hidden": "true", text: `${num(m.pct)}${t("cn.meter.pct")}` });
  wrap.append(h("span", { class: "cm-box" }, ring, pct, button));
  if (meterOpen) set(true);
  return wrap;
}
