// The task plan of a turn: a compact checklist of what the request asked for (« tableau », « totaux », « mail »),
// ticked from what the harness saw really happen (birds/harness/plan.py), never from the model's text.
// Shown only for a request that asked for two things or more. While the turn runs it is ONE compact line: the
// progress (« 2 sur 3 », a small bar) and the item in hand, the list one click away (never a wall of « à faire »:
// owner, 07/12/2026). Once the turn has ended it is ONE quiet line, folded: « Étapes demandées · 1 sur 2 · Reste à
// faire : tableau »: calm information (what was done, what is still missing), never an alert above the answer.
import { h, icon, t } from "./core.js";
import { planProgress } from "./activity-data.js";

const MARK = {
  done: "check",
  failed: "cross",
  unavailable: "minus",
  running: null, // a step under way (the research before a deck): the item says so, with its note
  todo: null,
};

/** A plan event from the server, kept only when it is well formed (labels are plain text, at most 8 items). */
export function cleanPlan(raw) {
  if (!raw || !Array.isArray(raw.items)) return null;
  const items = raw.items
    .slice(0, 8)
    .filter((i) => i && typeof i.label === "string")
    .map((i) => ({
      kind: String(i.kind || ""),
      label: i.label.slice(0, 60),
      status: MARK[i.status] !== undefined ? i.status : "todo",
      // one plain line under the step (« Wikipédia · Wikidata — 2 sources », « aucune source trouvée »)
      note: typeof i.note === "string" ? i.note.slice(0, 60) : "",
    }));
  if (items.length < 2) return null;
  return {
    items,
    final: !!raw.final,
    partial: !!raw.partial,
    missing: Array.isArray(raw.missing)
      ? raw.missing.map((m) => String(m).slice(0, 60)).slice(0, 8)
      : [],
  };
}

/** What a screen reader hears when an item gets ticked: « Fait : présentation ». */
export function planNews(before, after) {
  if (!after) return "";
  const was = new Map((before?.items || []).map((i) => [i.label, i.status]));
  const now = after.items.filter(
    (i) => i.status === "done" && was.get(i.label) !== "done",
  );
  return now.length
    ? t("plan.ticked", { items: now.map((i) => i.label).join(", ") })
    : "";
}

/** « Reste à faire : tableau, mail »: what the harness saw left undone when the turn ended (never guessed). */
export function leftText(plan) {
  const left = plan.missing.length
    ? plan.missing
    : plan.items.filter((i) => i.status !== "done").map((i) => i.label);
  return left.length ? t("plan.left", { items: left.join(", ") }) : "";
}

/** « 1 sur 2 faites »: the count in whole words (the work line's heading). */
export const planCount = (plan) =>
  t("plan.count", { done: plan.items.filter((i) => i.status === "done").length, total: plan.items.length });

/**
 * The head of the checklist: the check only when every item is done, the alert when the turn ended short (a final
 * partial plan, or an answer that failed before the plan's last word: « 0 sur 2 faites » is never ticked), nothing
 * while it runs or once stopped by the reader.
 */
export function planHead(plan, status) {
  const total = plan.items.length;
  const done = plan.items.filter((i) => i.status === "done").length;
  const running = (status === "running" || status === "confirm") && !plan.final;
  const ended = plan.final || status === "error" || status === "done";
  const partial = ended && !running && (plan.partial || done < total) && status !== "stopped";
  const icon = done === total && !plan.partial ? "check" : partial ? "alert" : null;
  return { done, total, running, partial, icon };
}

export function renderPlan(turn) {
  const plan = turn.plan;
  if (!plan || !Array.isArray(plan.items) || plan.items.length < 2) return null;
  const { done, running, partial, icon: head } = planHead(plan, turn.status);
  turn.ui = turn.ui || {};
  // folded unless the reader opened it: the line itself says what is left, the answer is what matters
  const open = turn.ui.planOpen ?? false;
  const { current, busy } = planProgress(plan, running);
  // once the turn is over nothing is « en cours »: an item the harness left running (Stop, a failure) is to do
  const items = running ? plan.items : plan.items.map((i) => (i.status === "running" ? { ...i, status: "todo" } : i));
  // what is still missing, said by the harness's last word only (an answer that failed has its own notice)
  const left = !running && partial && plan.final ? leftText(plan) : "";
  const title = h("span", { class: "tplan-title", text: t("plan.title") });
  // ONE count, the same words for the eye and for a screen reader (never « 1 / 2 » beside « 1 sur 2 faites »)
  const count = h("span", { class: "tplan-count num", text: t("plan.count.short", { done, total: plan.items.length }) });
  const box = h(
    "details",
    {
      class: `tplan${running ? "" : " tplan-quiet"}${partial ? " tplan-partial" : ""}${plan.final && !partial ? " tplan-done" : ""}`,
      open,
    },
    running
      ? h(
          "summary",
          { "data-act": "plan" },
          icon("chevron", "chev"),
          title,
          // the item Bird is on, said only when the harness saw it start (never guessed)
          busy && h("span", { class: "tplan-now", text: plan.items[current].label }),
          h(
            "span",
            { class: "tplan-bar", "aria-hidden": "true" },
            plan.items.map((item, i) =>
              h("span", { class: `tplan-seg is-${item.status}${i === current ? " is-current" : ""}` }),
            ),
          ),
          count,
        )
      : h(
          "summary",
          { "data-act": "plan" },
          head === "check" && icon(head, "tplan-head-icon"),
          // one sentence that wraps as text (« · » never starts a line: a no-break space holds it)
          h("span", { class: "tplan-line" }, title, " · ", count, left && [" · ", h("span", { class: "tplan-left", text: left })]),
          icon("chevron", "chev"),
        ),
    h(
      "ol",
      { class: "tplan-list" },
      items.map((item, i) =>
        h(
          "li",
          {
            class: `tplan-item is-${item.status}${i === current ? " is-current" : ""}`,
            "aria-busy": item.status === "running" ? "true" : null,
          },
          h(
            "span",
            { class: "tplan-mark", "aria-hidden": "true" },
            MARK[item.status] ? icon(MARK[item.status]) : null,
          ),
          h("span", { class: "tplan-label", text: item.label }),
          item.note &&
            h("span", { class: "tplan-note", text: ` · ${item.note}` }),
          h("span", {
            class: "sr-only",
            text: ` — ${t(`plan.status.${item.status}`)}`,
          }),
        ),
      ),
    ),
  );
  // remembered at the click (the « toggle » event comes later: a redraw landing in between would fold it again)
  box.firstChild.addEventListener("click", (e) => !e.defaultPrevented && (turn.ui.planOpen = !box.open));
  return h("div", { class: "tplan-wrap" }, box);
}
