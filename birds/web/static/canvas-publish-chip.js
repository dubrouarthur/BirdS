// The « Publier » button of the code canvas (docs/PUBLISH.md), and what it becomes once the app is online: « En
// ligne », « 2 modifications à publier ». Loaded with the canvas; it stays an empty slot, and loads nothing else,
// until the server says publishing is set up (/api/code/project/config: « publish »). The dialog, its sentences and
// its styles are fetched on the first need.

import { h, icon, state } from "./core.js";

let on = null; // null: not asked yet; a promise, then true / false
let data = null; // canvas-publish-data.js, once publishing is on
const seen = new Map(); // project id → {head, status}
const asking = new Map(); // project id → head being asked
let ctxOf = null;
let hooked = false;

const lang = () => (state.prefs?.lang === "en" ? "en" : "fr");
const say = (key, vars = {}) => String(data.PUB_STRINGS[lang()][key] || key).replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? "");

function enabled(headers) {
  on ??= fetch("/api/code/project/config", { method: "POST", headers: { ...headers(), "Content-Type": "application/json" }, body: "{}" })
    .then((r) => (r.ok ? r.json() : null))
    .then(async (c) => {
      if (c?.publish !== true) return (on = false);
      const [d, lazy] = await Promise.all([import("./canvas-publish-data.js"), import("./lazy.js")]);
      data = d;
      lazy.sheet("canvas-publish.css");
      return (on = true);
    })
    .catch(() => (on = false));
  return on;
}

const dialog = () => import("./canvas-publish.js");

function draw(slot) {
  const id = slot.dataset.project;
  const chip = data.chipOf(seen.get(id)?.status);
  const label = say(chip.key, { n: chip.n });
  const act = chip.kind !== "live";
  const btn = h("button", {
    type: "button",
    class: `cv-pubchip is-${chip.kind} btn btn-small ${chip.kind === "publish" ? "btn-primary" : "btn-outline"}`,
    "data-k": "publish",
    title: chip.kind === "publish" ? say("pub.chip.tip") : label,
    "aria-label": chip.kind === "publish" ? `${label}. ${say("pub.chip.tip")}` : label,
    "aria-haspopup": "dialog",
    onclick: async () => {
      const m = await dialog();
      if (!hooked) {
        hooked = true;
        m.onPublished((project, status) => {
          const at = seen.get(project);
          seen.set(project, { head: status.head || at?.head, status: { ...at?.status, ...status } });
          redraw(project);
        });
      }
      const ctx = { project: id, name: slot.dataset.name || "", headers: () => ctxOf() };
      if (act || !m.openManage) m.openPublish(ctx, { card: chip.kind !== "publish" });
      else m.openManage(ctx);
    },
  }, chip.kind === "publish" ? icon("upload") : h("span", { class: "cv-publed", "aria-hidden": "true" }), h("span", { class: "cv-pubchip-text", text: label }));
  slot.replaceChildren(btn);
}

function redraw(project) {
  for (const slot of document.querySelectorAll(".cv-pubslot")) if (slot.dataset.project === project) draw(slot);
}

function ask(project, head) {
  if (asking.get(project) === head) return;
  asking.set(project, head);
  fetch("/api/publish/status", { method: "POST", headers: { ...ctxOf(), "Content-Type": "application/json" }, body: JSON.stringify({ project, lang: lang() }) })
    .then((r) => (r.ok ? r.json() : null))
    .then((status) => {
      if (!status) return;
      seen.set(project, { head, status });
      redraw(project);
    })
    .catch(() => {})
    .finally(() => asking.get(project) === head && asking.delete(project));
}

/** The slot for a code page's tab row: empty without a project or while publishing is not set up. */
export function publishChip(a, headers) {
  const p = a.project;
  if (!p?.id) return null;
  ctxOf = headers;
  const slot = h("span", { class: "cv-pubslot", "data-project": p.id, "data-name": String(p.name || "").slice(0, 80) });
  const fill = () => {
    draw(slot);
    if (seen.get(p.id)?.head !== (p.head || "")) ask(p.id, p.head || "");
  };
  if (on === true) fill();
  else if (on !== false) Promise.resolve(enabled(headers)).then((ok) => ok && fill());
  return slot;
}

/** The project's status as last read (the chat card and the Session panel reuse it), or null. */
export const publishedStatus = (project) => seen.get(project)?.status || null;
