// The chat's working comforts, DOM part, loaded after the first screen (app.js): the message queue above the message
// box while Bird answers (queue-data.js), the search sources and speed in « + Outils » (search-scope-data.js). Strings:
// chatux-i18n.js; styles: chatux.css. Pure logic is tested in tests/js/queue.test.mjs and search-scope.test.mjs, the
// whole in tests/e2e/chat_ux.spec.js.
import { announce, button, h, icon, store, t } from "./core.js";
import { STRINGS } from "./i18n.js";
import { CHATUX_STRINGS } from "./chatux-i18n.js";
import { sheet } from "./lazy.js";
import * as Q from "./queue-data.js";
import * as SS from "./search-scope-data.js";

for (const [lang, strings] of Object.entries(CHATUX_STRINGS)) Object.assign(STRINGS[lang], strings);

export function ensureStyles() {
  sheet("chatux.css");
}
ensureStyles();

export { Q };

// ------------------------------------------------------------------ the message queue

let editingId = null; // the queued message being edited in place, if any
let editDraft = ""; // its text as typed so far (a redraw while editing never loses it)

/** The id of the queued message being edited, or null: the queue waits while one is (app.js). */
export function editingQueued() {
  return editingId;
}

/** The queue's box (made once, right above the message box), or null outside the chat page. */
function queueBox() {
  let box = document.getElementById("queue");
  if (box) return box;
  const form = document.getElementById("composer");
  if (!form) return null;
  // above the message box, outside it: the phone's one-row box keeps its own layout
  box = h("div", { id: "queue", class: "qu-box", role: "region", "aria-label": t("qu.list"), hidden: true });
  form.parentNode.insertBefore(box, form);
  return box;
}

const btn = (cls, name, label, onclick, extra = {}) =>
  h(
    "button",
    { class: `btn btn-quiet btn-icon btn-small ${cls}`, type: "button", "aria-label": label, title: label, onclick, ...extra },
    icon(name),
  );

/**
 * Draw the queue of `conv`. `busy`: an answer is being written in this conversation. Hooks: `onChange()` after an
 * edit (save), `onSendNow(id)` (paused queue: send this one now), `onResume()` (send the next ones in order).
 */
export function renderQueue(conv, busy, hooks) {
  const box = queueBox();
  if (!box) return;
  const list = Q.queueOf(conv);
  const steers = busy && Array.isArray(hooks.steers) ? hooks.steers : [];
  if (!list.length && !steers.length) {
    editingId = null;
    box.hidden = true;
    box.replaceChildren();
    return;
  }
  const paused = !busy;
  box.hidden = false;
  box.setAttribute("aria-label", t("qu.list")); // the interface's language may have changed since
  box.classList.toggle("qu-paused", paused);
  const focusAfter = (sel) => requestAnimationFrame(() => (box.querySelector(sel) || document.getElementById("composer-input"))?.focus());
  const item = (q, i) => {
    const files = hooks.docsOf?.(q.id) || [];
    if (editingId === q.id) {
      const area = h("textarea", { class: "qu-edit-input", rows: "2", maxlength: String(Q.MAX_TEXT), "aria-label": t("qu.edit.label") });
      area.value = editDraft;
      area.addEventListener("input", () => (editDraft = area.value));
      const done = () => {
        editingId = null;
        renderQueue(conv, busy, hooks);
        focusAfter(`[data-qu="${q.id}"] [data-act="qu-edit"]`);
        hooks.onEditEnd?.(); // the queue waited for this edit: it goes on
      };
      const save = () => {
        if (Q.edit(conv, q.id, area.value)) hooks.onChange();
        done();
      };
      const cancel = done;
      area.addEventListener("keydown", (e) => {
        if (e.key === "Escape") {
          e.preventDefault();
          e.stopPropagation();
          cancel();
        } else if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
          e.preventDefault();
          save();
        }
      });
      requestAnimationFrame(() => {
        area.focus();
        area.setSelectionRange(area.value.length, area.value.length);
      });
      return h(
        "li",
        { class: "qu-item qu-editing", "data-qu": q.id },
        area,
        h(
          "div",
          { class: "qu-edit-acts" },
          h("button", { class: "btn btn-quiet btn-small", type: "button", text: t("qu.edit.cancel"), onclick: cancel }),
          h("button", { class: "btn btn-primary btn-small", type: "button", "data-act": "qu-save", text: t("qu.edit.save"), onclick: save }),
        ),
      );
    }
    return h(
      "li",
      { class: "qu-item", "data-qu": q.id, "aria-label": t("qu.item", { n: i + 1, total: list.length }) },
      h("span", { class: "qu-n num", "aria-hidden": "true", text: String(i + 1) }),
      h("span", { class: "qu-text", text: q.text, title: q.text }),
      // the files that leave with this message (app.js keeps them out of the composer meanwhile)
      files.length > 0 &&
        h("span", { class: "qu-files", title: files.join(", "), "aria-label": t(files.length > 1 ? "qu.files.many" : "qu.files.one", { n: files.length, name: files[0] }) },
          icon("clip"), h("span", { class: "num", "aria-hidden": "true", text: String(files.length) })),
      h(
        "span",
        { class: "qu-acts" },
        paused &&
          btn("qu-now", "send", t("qu.send.now"), () => hooks.onSendNow(q.id), { "data-act": "qu-now" }),
        // a code task runs: this message goes to the agent now, read between two of its steps (Kimi Code's steer)
        !paused &&
          hooks.onSteer &&
          btn("qu-steer", "send", t("qu.steer"), () => hooks.onSteer(q.id), { "data-act": "qu-steer" }),
        btn("qu-edit", "edit", t("qu.edit"), () => {
          editingId = q.id;
          editDraft = q.text;
          renderQueue(conv, busy, hooks);
        }, { "data-act": "qu-edit" }),
        btn("qu-remove", "cross", t("qu.remove"), () => {
          Q.remove(conv, q.id);
          hooks.onChange();
          announce(t("qu.removed"));
          renderQueue(conv, busy, hooks);
          const rest = Q.queueOf(conv);
          focusAfter(rest.length ? `[data-qu="${rest[Math.min(i, rest.length - 1)].id}"] [data-act="qu-remove"]` : "#composer-input");
        }, { "data-act": "qu-remove" }),
      ),
    );
  };
  // the messages already sent to the running agent: « Transmis » until it reads them, then « Lu par l'agent »
  const sent = steers.length
    ? h(
        "ul",
        { class: "qu-steers", "aria-label": t("qu.steer.list") },
        steers.map((s) =>
          h(
            "li",
            { class: `qu-steer-item qu-steer-${s.status === "seen" ? "seen" : "sent"}`, "data-steer": s.id },
            icon(s.status === "seen" ? "check" : "send"),
            h("span", { class: "qu-text", text: s.text, title: s.text }),
            h("span", { class: "qu-steer-state", text: t(s.status === "seen" ? "qu.steer.read" : "qu.steer.waiting") }),
          ),
        ),
      )
    : null;
  if (!list.length) {
    box.classList.remove("qu-paused");
    // (replaceChildren writes a null argument as the text « null »: audit 11/12/2026 defect 4)
    box.replaceChildren(...[h("div", { class: "qu-head" }, h("span", { class: "qu-title", text: t("qu.steer.title") })), sent].filter(Boolean));
    return;
  }
  const parts = [
    sent,
    h(
      "div",
      { class: "qu-head" },
      h("span", { class: "qu-title", text: `${t("qu.title")} · ${list.length}` }),
      h("span", {
        class: "qu-note",
        text: paused ? t("qu.paused") : hooks.onSteer ? t("qu.steer.hint") : t(list.length > 1 ? "qu.running.many" : "qu.running"),
      }),
      paused &&
        h("button", { class: "btn btn-quiet btn-small qu-resume", type: "button", "data-act": "qu-resume", onclick: hooks.onResume },
          icon("play"), h("span", { class: "btn-label", text: t("qu.resume") })), // prettier-ignore
    ),
    h("ol", { class: "qu-list" }, list.map(item)),
  ];
  box.replaceChildren(...parts.filter(Boolean));
}

/** Drop a stale in-place edit (another conversation opened). */
export function resetQueueEdit() {
  editingId = null;
}

// ------------------------------------------------------------------ search sources and speed (« + Outils »)

let scope = null; // the person's choice, read once from this browser

/** The search sources and speed chosen ({sources, depth}). */
export function searchScope() {
  return (scope ||= SS.load(store));
}

/** What /api/chat gets: nothing for the default (the server checks it again: birds/harness/tools/scope.py). */
export const scopePayload = () => SS.payload(searchScope());

/** « Recherche : Sources publiques · Rapide », or "" for the default. */
export const scopeMark = () => (SS.isDefault(searchScope()) ? "" : t("ss.mark", { what: SS.label(searchScope(), t) }));

// ------------------------------------------------------------------ Bird Runner: ask before each run (« + Outils »)

// Owner, 11/12/2026: « laisse Bird utiliser le Bird Runner par défaut, ne demande que si la personne a mis dans les
// paramètres de demander à chaque fois ». The person's choice lives in this browser (« bird.run_ask »: "1" ask,
// "0" do not ask, absent: never touched) and travels with each /api/chat request as the boolean `runner_ask` (the
// name birds/web/canvas_work.py asks_runs reads) and its alias `run_ask`; absent while never touched, so that the
// deployment's own default (BIRD_RUNNER_ASK) applies.
const RUN_ASK_KEY = "bird.run_ask";

/** true (ask before each run) | false (run without asking) | null (never chosen: the server's default, no). */
export function runAsk() {
  const v = store.get(RUN_ASK_KEY);
  return v === "1" ? true : v === "0" ? false : null;
}

export function setRunAsk(on) {
  store.set(RUN_ASK_KEY, on ? "1" : "0");
}

/** What /api/chat gets: nothing until the person chose, then `{runner_ask, run_ask}` (the same boolean). */
export const runAskPayload = () => (runAsk() === null ? {} : { runner_ask: runAsk(), run_ask: runAsk() });

/** The « Bird Runner » row at the foot of « + Outils »: one switch, off by default. */
export function runAskRow() {
  const sw = h(
    "button",
    { class: "switch", type: "button", role: "switch", id: "ra-switch", "aria-checked": String(runAsk() === true), "aria-labelledby": "ra-label", "aria-describedby": "ra-hint", "data-act": "run-ask" },
    h("span", { class: "switch-track", "aria-hidden": "true" }, h("span", { class: "switch-thumb" })),
  );
  sw.addEventListener("click", () => {
    const on = sw.getAttribute("aria-checked") !== "true";
    setRunAsk(on);
    sw.setAttribute("aria-checked", String(on));
    announce(t(on ? "ra.on" : "ra.off"));
  });
  const row = h(
    "div",
    { class: "ra-box", role: "group", "aria-labelledby": "ra-title" },
    h("p", { class: "eyebrow ss-title", id: "ra-title", text: t("ra.title") }),
    h("div", { class: "ra-row" }, h("span", { class: "ra-label", id: "ra-label", text: t("ra.label") }), sw),
    h("p", { class: "ss-note", id: "ra-hint", text: t("ra.hint") }),
  );
  return row;
}

/** Keep the catalogue separate from slash commands so opening it never changes the draft. */
// A compact visual order for the picker. Keep typed slash commands, attached files and
// the rotating home suggestions independent of this order. A new action stays discoverable.
const toolGroups = [
  ["deck", "doc", "sheet", "kpi", "site", "code", "chart"],
  ["mail", "cr", "brief"],
  ["search", "map", "weather", "recipe"],
];
export function browseTools(actions) {
  const left = new Map(actions.map(a => [a.key, a]));
  const rows = [];
  toolGroups.forEach((keys, i) => {
    for (const key of keys) {
      if (left.has(key)) rows.push({ ...left.get(key), section: `ss.group.${i}` });
      left.delete(key);
    }
  });
  return [...rows, ...left.values()];
}

export function toolsHeader(title, onOpen, onLeave) {
  const browse = button("btn-quiet ss-connect", "connect_mcp", t("nav.connectors"), onOpen, {
    "data-act": "cn-catalog", "aria-haspopup": "dialog",
    onmousedown: (e) => e.preventDefault(),
    onkeydown: (e) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopPropagation();
      onLeave();
    },
  });
  browse.append(h("span", { class: "ss-copy", text: t("ss.apps") }), icon("chevron"));
  return h("div", { class: "ss-head" }, browse, title && h("p", { class: "eyebrow", text: title }));
}

/** Follow the rendered rows, including saved requests and an incomplete last row. */
export function moveAction(list, index, key) {
  const cells = [...list.querySelectorAll("[role=option]")];
  if (key === "ArrowRight" || key === "ArrowLeft")
    return (index + (key === "ArrowRight" ? 1 : -1) + cells.length) % cells.length;
  const step = key === "ArrowDown" ? 1 : -1;
  const start = cells[index].getBoundingClientRect();
  let best = index, row;
  for (let n = 1; n < cells.length; n++) {
    const i = (index + step * n + cells.length) % cells.length;
    const r = cells[i].getBoundingClientRect();
    if (r.top === start.top) continue;
    if (row !== undefined && r.top !== row) break;
    row = r.top;
    best = i;
    if (step * (r.left - start.left) >= 0) break;
  }
  return best;
}

/** Search and execution retain their own radio/switch keyboard controls when expanded. */
export function scopeFooter({ onChange, onLeave, runner = false, notes } = {}) {
  const group = (key, values, field) => {
    const id = `ss-${key}`;
    const buttons = values.map((v) => {
      const b = h(
        "button",
        {
          type: "button",
          role: "radio",
          class: "ss-opt",
          "data-ss": `${field}:${v}`,
          title: t(`ss.${field === "sources" ? "src" : "depth"}.${v}.hint`),
        },
        t(`ss.${field === "sources" ? "src" : "depth"}.${v}`),
      );
      b.addEventListener("click", () => pick(field, v));
      b.addEventListener("keydown", (e) => {
        const i = values.indexOf(v);
        const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
        if (step) {
          e.preventDefault();
          const next = values[(i + step + values.length) % values.length];
          pick(field, next);
          box.querySelector(`[data-ss="${field}:${next}"]`)?.focus();
        }
      });
      return b;
    });
    return h(
      "div",
      { class: "ss-row" },
      h("span", { class: "ss-label", id, text: t(`ss.${key}`) }),
      h("div", { role: "radiogroup", class: "ss-seg", "aria-labelledby": id }, buttons),
    );
  };
  const sync = () => {
    const s = searchScope();
    for (const b of box.querySelectorAll("[data-ss]")) {
      const [field, v] = b.dataset.ss.split(":");
      const on = s[field] === v;
      b.setAttribute("aria-checked", String(on));
      b.tabIndex = on ? 0 : -1;
    }
  };
  const pick = (field, v) => {
    if (searchScope()[field] === v) return;
    scope = SS.save(store, { ...searchScope(), [field]: v });
    sync();
    announce(t("ss.changed", { what: SS.label(scope, t) }));
    onChange?.(scope);
  };
  const details = h(
    "details", null,
    h("summary", { class: "btn btn-quiet btn-small", id: "ss-toggle" },
      icon("gear"), t(runner ? "ss.settings" : "ss.title"), icon("chevron")),
    group("sources", SS.SOURCES, "sources"),
    group("speed", SS.DEPTHS, "depth"),
    h("p", { class: "ss-note", text: t("ss.note") }),
    runner ? runAskRow() : null,
  );
  const box = h("div", { class: "ss-box" }, details, notes);
  box.addEventListener("mousedown", (e) => e.preventDefault());
  box.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    e.preventDefault();
    e.stopPropagation();
    onLeave?.();
  });
  details.addEventListener("toggle", () => {
    const menu = box.parentElement;
    if (menu) menu.scrollTop = details.open ? box.offsetTop : 0;
  });
  sync();
  return box;
}
