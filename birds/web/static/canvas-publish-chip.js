// The « Publier » button of the code canvas (docs/PUBLISH.md), and what it becomes once the app is online: « En
// ligne », « 2 versions à publier ». Loaded with the canvas; it stays an empty slot, and loads nothing else,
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

function hook(m) {
  if (hooked) return;
  hooked = true;
  m.onPublished((project, status) => {
    const at = seen.get(project);
    seen.set(project, { head: status.head || at?.head, status: { ...at?.status, ...status } });
    redraw(project);
    document.dispatchEvent(new CustomEvent("bird:published", { detail: { project } }));
  });
}

function draw(slot) {
  const id = slot.dataset.project;
  const chip = data.chipOf(seen.get(id)?.status);
  const label = say(chip.key, { n: chip.n });
  const act = chip.kind !== "live";
  const btn = h("button", {
    type: "button",
    class: `cv-pubchip ${chip.kind === "unverified" ? "pb-unsure" : `is-${chip.kind}`} btn btn-small ${chip.kind === "publish" ? "btn-primary" : "btn-outline"}`,
    "data-k": "publish",
    title: chip.kind === "publish" ? say("pub.chip.tip") : label,
    "aria-label": chip.kind === "publish" ? `${label}. ${say("pub.chip.tip")}` : label,
    "aria-haspopup": "dialog",
    onclick: async () => {
      const m = await dialog();
      hook(m);
      const ctx = { project: id, name: slot.dataset.name || "", headers: () => ctxOf() };
      if (act || !m.openManage) m.openPublish(ctx, { card: chip.kind !== "publish" });
      else m.openManage(ctx);
    },
  }, chip.kind === "live" ? h("span", { class: "cv-publed", "aria-hidden": "true" }) : icon(chip.kind === "unverified" ? "alert" : "upload"),
    chip.kind === "behind" && h("span", { class: "cv-pubchip-n num", "aria-hidden": "true", text: String(chip.n) }), // the count, when the row is narrow
    h("span", { class: "cv-pubchip-text", text: label }));
  const held = slot.contains(document.activeElement); // a redraw never drops the keyboard focus
  slot.replaceChildren(btn);
  if (held) btn.focus();
}

async function act(slot, what) {
  const m = await dialog();
  hook(m);
  const ctx = { project: slot.dataset.project, name: slot.dataset.name || "", headers: () => ctxOf() };
  if (what === "manage") m.openManage(ctx);
  else m.openPublish(ctx, { card: true });
}

/** The « En ligne » card under the app's card in the chat: the address, how far behind, and what to do next. */
function drawStrip(slot) {
  const status = seen.get(slot.dataset.project)?.status, pub = status?.publication;
  if (!pub || pub.state === "offline" || !pub.url) return slot.replaceChildren();
  const chip = data.chipOf(status);
  const next = (k, label, onclick, primary) =>
    h("button", { type: "button", class: `btn btn-small ${primary ? "btn-primary" : "btn-outline"}`, "data-k": k, text: say(label), onclick });
  slot.replaceChildren(
    h("span", { class: `cv-publed${chip.kind === "live" ? "" : " pb-late"}`, "aria-hidden": "true" }),
    h("span", { class: "cv-pubstrip-text" },
      h("strong", { text: chip.kind === "live" ? say("pub.c.live") : chip.kind === "behind" ? say(chip.n === 1 ? "pub.c.behind.one" : "pub.c.behind", { n: chip.n }) : say("pub.chip.unverified") }),
      h("a", { class: "cv-pubstrip-url", href: pub.url, target: "_blank", rel: "noopener noreferrer", text: pub.host })),
    h("span", { class: "cv-pubstrip-next" },
      chip.kind !== "live" && next("pubcard-new", chip.kind === "behind" ? "pub.c.new" : "pub.retry", () => act(slot, "publish"), true),
      h("a", { class: "btn btn-small btn-outline", "data-k": "pubcard-open", href: pub.url, target: "_blank", rel: "noopener noreferrer", text: say("pub.c.open") }),
      next("pubcard-manage", "pub.c.manage", () => act(slot, "manage"))));
}

function redraw(project) {
  for (const slot of document.querySelectorAll(".cv-pubslot")) if (slot.dataset.project === project) draw(slot);
  for (const slot of document.querySelectorAll(".cv-pubstrip")) if (slot.dataset.project === project) drawStrip(slot);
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

/** For the app's card in the chat: once publishing is known to be on, the strip is placed right after ``card``
 *  (nothing is added otherwise, so a conversation is drawn exactly as before while the feature is off). It stays
 *  empty and hidden until the project is online, and is re-drawn whenever the status changes. */
export function publishStrip(a, headers, card) {
  const p = a.project;
  if (on === false || !p?.id) return;
  ctxOf = headers;
  Promise.resolve(on === true || enabled(headers)).then((ok) => {
    if (!ok || !card.parentNode || card.nextElementSibling?.classList.contains("cv-pubstrip")) return;
    const slot = h("div", { class: "cv-pubstrip", role: "group", "data-project": p.id, "data-name": String(p.name || "").slice(0, 80),
      "aria-label": say("pub.c.label", { name: String(p.name || "").slice(0, 80) }) });
    card.after(slot);
    drawStrip(slot);
    if (seen.get(p.id)?.head !== (p.head || "")) ask(p.id, p.head || "");
  });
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
