import { h, icon, t } from "./core.js";
import { planProgress } from "./activity-data.js";
import { changedFiles } from "./work-data.js";
import { fileCount } from "./work-view.js";

const MARK = {
  done: "check",
  failed: "cross",
  unavailable: "minus",
  running: null,
  todo: null,
};

export function cleanPlan(raw, previous) {
  // Some project answers have no final snapshot. Keep the last acknowledged list.
  if (raw === null && previous?.source === "model") return previous;
  if (!Array.isArray(raw?.items)) return null;
  const model = raw.source === "model";
  const limit = model ? 20 : 8;
  const items = raw.items
    .slice(0, limit)
    .filter((i) => i && typeof i.label === "string")
    .map((i) => ({
      kind: String(i.kind || ""),
      label: i.label.slice(0, 60),
      status: Object.hasOwn(MARK, i.status) ? i.status : "todo",
      note: typeof i.note === "string" ? i.note.slice(0, 60) : "",
    }));
  if (items.length < 2) return null;
  return {
    items,
    ...(model && {source: "model"}),
    final: !!raw.final,
    partial: !!raw.partial,
    missing: Array.isArray(raw.missing)
      ? raw.missing.map((m) => String(m).slice(0, 60)).slice(0, limit)
      : [],
  };
}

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

function missingText(plan, files) {
  const left = plan.missing.length
    ? plan.missing
    : plan.items.filter((i) => i.status !== "done").map((i) => i.label);
  if (files) return t("wk.pending", { items:left.join(", ") });
  return left.length === 1
    ? t("plan.partial.one", { item: left[0] })
    : t("plan.partial.many", { items: left.join(", ") });
}

// Only a complete plan earns a check. Stopping never implies failure.
export function planHead(plan, status) {
  const total = plan.items.length;
  const done = plan.items.filter((i) => i.status === "done").length;
  const running = (status === "running" || status === "confirm") && !plan.final;
  const ended = plan.final || status === "error" || status === "done";
  const partial = ended && !running && (plan.partial || done < total) && status !== "stopped";
  const icon = done === total && !plan.partial ? "check" : partial ? "alert" : null;
  return { done, total, running, partial, icon };
}

// Count paths with a real diff, never guessed task completions.
export function planFiles(turn) {
  if (turn.plan?.source !== "model" || !["running","done"].includes(turn.status) ||
      turn.plan.items.every(i => i.status === "done")) return "";
  const n = changedFiles(turn).filter(f => f.plus || f.minus).length;
  return n ? fileCount(n) : "";
}

export function renderPlan(turn) {
  const plan = turn.plan;
  if (!plan || !Array.isArray(plan.items) || plan.items.length < 2) return null;
  const { done, running, partial, icon: head } = planHead(plan, turn.status);
  turn.ui = turn.ui || {};
  const open = turn.ui.planOpen ?? partial;
  const { current, busy } = planProgress(plan, running);
  const files = planFiles(turn);
  const counts = { done, total: plan.items.length };
  const items = partial ? plan.items.map(i => i.status === "running" ? {...i,status:"todo"} : i) : plan.items;
  const box = h(
    "details",
    {
      class: `tplan${partial ? " tplan-partial" : ""}${plan.final && !partial ? " tplan-done" : ""}`,
      open,
    },
    h(
      "summary",
      { "data-act": "plan", class: !!files && "tplan-files" },
      icon("chevron", "chev"),
      head && icon(head, "tplan-head-icon"),
      h("span", { class: "tplan-title", text: files || t("plan.title") }),
      !files && busy && plan.items[current] && h("span", { class: "tplan-now", text: plan.items[current].label }),
      h(
        "span",
        { class: "tplan-bar", "aria-hidden": "true" },
        items.map((item, i) =>
          h("span", { class: `tplan-seg is-${item.status}${i === current ? " is-current" : ""}` }),
        ),
      ),
      h(
        "span",
        { class: "tplan-count num" },
        h("span", { "aria-hidden": "true", text: t(files ? "wk.steps" : "plan.count.short", counts) }),
        h("span", { class: "sr-only tplan-count-sr", text: (files ? t("plan.title") + " · " : "") + t("plan.count", counts) }),
      ),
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
  let byUser = false;
  box.firstChild.addEventListener("click", () => (byUser = true));
  box.addEventListener("toggle", () => byUser && (turn.ui.planOpen = box.open));
  return h(
    "div",
    { class: "tplan-wrap" },
    box,
    partial &&
      plan.final &&
      h(
        "p",
        { class: "tplan-missing", role: "status" },
        icon("alert"),
        h("span", { text: missingText(plan, files) }),
      ),
  );
}
