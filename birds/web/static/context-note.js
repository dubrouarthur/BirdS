// « Contexte résumé · Pourquoi ? »: a quiet badge under the last answer of a long conversation whose earliest turns
// the server summarised (birds/harness/history.py, birds/harness/compaction.py), and its small panel: how many
// exchanges, how many facts Bird kept and checked, the tokens saved per message. Counts from the usage event only.

import { fmtNum, h, t } from "./core.js";
import { STRINGS } from "./i18n.js";
import { CONTEXT_STRINGS, contextInfo, contextLines } from "./context-note-data.js";

for (const [lang, strings] of Object.entries(CONTEXT_STRINGS)) Object.assign(STRINGS[lang], strings);

// a constant drawing, never model output (core.js rules: 20×20, stroke 1.6): three lines folding into one
const ICON =
  '<path d="M4 4.500h12M4 8h12"/><path d="M4 11.500h7" stroke-dasharray="1.6 1.8"/><path d="M13.500 12.500l2 2 2-2M15.500 10v4.500"/>';

function icon() {
  const wrap = document.createElement("span");
  wrap.innerHTML = `<svg class="icon" viewBox="0 0 20 20" aria-hidden="true" focusable="false">${ICON}</svg>`;
  return wrap.firstChild;
}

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
      { class: "pz-why-pop cn-pop", id, role: "region", "aria-label": t("cn.title") },
      h("p", { class: "pz-why-title", text: t("cn.title") }),
      h("ul", { class: "pz-why-list cn-list" }, contextLines(info, t, (n) => fmtNum(n, 0)).map((l) => h("li", { text: l }))),
    );
  const set = (on) => {
    turn.ui = { ...(turn.ui || {}), ctxOpen: on };
    button.classList.toggle("is-on", on);
    button.setAttribute("aria-expanded", String(on));
    wrap.querySelector(".cn-pop")?.remove();
    if (on) wrap.append(panel());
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
  if (open) wrap.append(panel());
  return wrap;
}
