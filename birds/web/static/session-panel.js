// Session (docs/ENVIRONMENTS.md). The server supplies the environment and changes for one project.

import { $, h, state, store, toast } from "./core.js";
import { openEnvSettings } from "./env-settings.js";
import * as D from "./session-panel-data.js";
import { tr } from "./session-panel-i18n.js";

const OPEN_KEY = "bird.session.blocks"; // {block: true | false}: what the person folded, per device
const QUIET_KEY = "bird.session.quiet"; // "1": the person closed the panel once, it never opens by itself again
const WIDE = "(min-width: 1280px)";
const PHONE = "(max-width: 639.98px)";

const ICONS = {
  environment: '<rect x="3" y="4" width="14" height="9.500" rx="1.600"/><path d="M7.500 16.500h5M10 13.500v3"/>',
  context: '<circle cx="10" cy="10" r="6.500"/><path d="M10 10V3.500A6.500 6.500 0 0 1 16.500 10z" class="fill"/>',
  connectors: '<path d="M7.500 3.500v3M12.500 3.500v3M5.500 6.500h9v3a4.500 4.500 0 0 1-9 0zM10 14v2.500"/>',
  outputs: '<path d="M3.500 6.500h5l1.500 1.500h6.500v8h-13z"/><path d="M3.500 6.500V4.500h5l1.500 2"/>',
  changes: '<circle cx="6" cy="5" r="1.800"/><circle cx="6" cy="15" r="1.800"/><circle cx="14" cy="8" r="1.800"/><path d="M6 6.800v6.400M14 9.800c0 2.500-3 2.700-8 3.400"/>',
  tasks: '<rect x="3" y="4" width="14" height="12" rx="1.800"/><path d="M6 8.500l2.200 2L6 12.500M10.500 12.500h3.500"/>',
  caret: '<path d="M7.500 5.500l4.500 4.500-4.500 4.500"/>',
  close: '<path d="M5.500 5.500l9 9M14.500 5.500l-9 9"/>',
  folder: '<path d="M3.500 6.500h5l1.500 1.500h6.500v8h-13z"/>',
  github: '<path d="M7.500 6L3.500 10l4 4M12.500 6l4 4-4 4"/>',
  branch: '<circle cx="6" cy="5" r="1.800"/><circle cx="6" cy="15" r="1.800"/><circle cx="14" cy="8" r="1.800"/><path d="M6 6.800v6.400M14 9.800c0 2.500-3 2.700-8 3.400"/>',
  net: '<circle cx="10" cy="10" r="6.500"/><path d="M3.500 10h13M10 3.500c2 2 2.800 4.200 2.800 6.500S12 14.500 10 16.500C8 14.500 7.200 12.300 7.200 10S8 5.500 10 3.500z"/>',
  nonet: '<circle cx="10" cy="10" r="6.500"/><path d="M5.400 5.400l9.200 9.200"/>',
  tools: '<path d="M12.500 3.800a3.600 3.600 0 0 0-4.300 4.600L3.500 13.100l3.400 3.400 4.700-4.700a3.600 3.600 0 0 0 4.600-4.300l-2.300 2.300-2.600-.700-.700-2.600z"/>',
  key: '<circle cx="7" cy="12.500" r="3"/><path d="M9.200 10.300l6.300-6.300M13 6.500l2 2"/>',
  warn: '<path d="M10 3.500l7 12.500H3z"/><path d="M10 8.500v3.500M10 14.200v.300"/>',
  check: '<path d="M4.500 10.500l3.500 3.500 7.500-8"/>',
  stop: '<rect x="5.500" y="5.500" width="9" height="9" rx="1.500" class="fill"/>',
  doc: '<path d="M5.500 3h6l3.500 3.500V17h-9.500z"/><path d="M8 10h4.500M8 13h4.500"/>',
  mail: '<rect x="3" y="5" width="14" height="10.500" rx="1.500"/><path d="M3.500 6.500l6.500 5 6.500-5"/>',
  deck: '<rect x="3" y="4" width="14" height="9" rx="1.200"/><path d="M10 13v3.500M7 16.500h6"/>',
  sheet: '<rect x="3.500" y="4" width="13" height="12" rx="1.200"/><path d="M3.500 8h13M3.500 12h13M8 4v12"/>',
  code: '<path d="M7.500 6L3.500 10l4 4M12.500 6l4 4-4 4"/>',
  spin: '<path d="M10 3.500a6.500 6.500 0 1 1-6.500 6.500"/>',
  external: '<path d="M8 5H5v10h10v-3M11 4.500h4.500V9M15 5l-6 6"/>',
};
const KIND_ICON = { document: "doc", mail: "mail", deck: "deck", sheet: "sheet", code: "code", page: "code", file: "doc" };

function ic(name, cls = "") {
  const wrap = document.createElement("span");
  wrap.innerHTML = `<svg class="icon ${cls}" viewBox="0 0 20 20" aria-hidden="true" focusable="false">${ICONS[name] || ICONS.doc}</svg>`;
  return wrap.firstChild;
}

const ui = {
  mounted: false,
  open: false,
  headers: () => ({ "Content-Type": "application/json" }),
  snap: null, // the server's blocks held for ``snapFor``
  snapFor: "", // conversation id + project id the snapshot belongs to
  snapState: "idle", // idle | loading | ok | error
  webDialog: null,
  asked: 0,
  connectors: [], // [{id, name, state}]
  connectorsAt: 0,
  earlier: false, // « Afficher les fichiers précédents » was pressed
  finished: false, // the finished tasks are unfolded
  drawn: "", // signature of what is on screen
  lastFact: "",
  timer: null,
  tick: null,
  autoFor: "", // the conversation the panel opened by itself for
  byAuto: false, // the panel on screen opened by itself (not by the person)
  returnFocus: null,
};
let chip, panel, body, live, backdrop;

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const T = (key, vars) => tr(lang(), key, vars);
const cvOpen = () => document.documentElement.classList.contains("cv-open");
/** The canvas standing beside the chat (not the full-screen sheet of a phone, not « Plein écran »), or null. */
function canvasBeside() {
  const cv = cvOpen() && $("canvas");
  return cv && !cv.hidden && getComputedStyle(cv).position !== "fixed" ? cv : null;
}
// The panel never covers the canvas (seen in production on 11/12/2026: a 340 px drawer over a 662 px preview).
// Wide enough for three columns, the rail shares the width with it (the canvas refits itself: canvas.js fitWidth
// watches the chat); otherwise the drawer stands over the chat, against the canvas's left edge (D.panelMode).
function mode() {
  const main = document.querySelector(".app > .main");
  return D.panelMode({ phone: matchMedia(PHONE).matches, wide: matchMedia(WIDE).matches, canvas: !!canvasBeside(),
    room: main ? window.innerWidth - main.getBoundingClientRect().left : 0 }); // prettier-ignore
}
const offered = () => state.health?.session_panel === "1" || state.health?.session_panel === "owner";

// ------------------------------------------------------------------ data

// A repository chosen in the project menu can differ from an earlier code preview.
function project() {
  const c = state.conv;
  if (ui.repo && ui.repo === snapshotKey(c, c?.repo)) return D.projectOf({ repo: c.repo });
  ui.repo = null;
  return D.projectOf(c);
}
function page() {
  const p = D.pageOf(state.conv, { health: state.health, connectors: ui.connectors, now: Date.now(), lang: lang() });
  p.project = project();
  return p;
}

function localConnectors() {
  try {
    const list = JSON.parse(localStorage.getItem("bird.connectors") || "[]");
    return (Array.isArray(list) ? list : []).map((c) => ({ id: c?.id, name: c?.label, state: c?.sealed || c?.auth === "none" ? "connected" : "signin" }));
  } catch {
    return [];
  }
}

/** The person's connectors: this browser's records, or the account's (one read when the panel opens, kept a minute). */
async function loadConnectors() {
  const local = localConnectors();
  const account = store.json("bird.connectors.account", null);
  if (!(Number(account?.n) > 0)) return void (ui.connectors = local);
  if (Date.now() - ui.connectorsAt < 60_000) return;
  const started = ui.connectorsAt = Date.now();
  try {
    const r = await fetch("/api/connectors", { headers: ui.headers() });
    const got = r.ok ? await r.json() : null;
    if (ui.connectorsAt !== started) return;
    if (got?.storage === "account" && Array.isArray(got.connectors))
      ui.connectors = got.connectors.map((c) => ({ id: c?.id, name: c?.label || c?.name, state: c?.needs_auth || c?.expired ? "signin" : "connected" }));
    else ui.connectors = local;
  } catch {
    if (ui.connectorsAt === started) ui.connectors = local;
  }
}

/** The server's blocks for this conversation: asked when there is something to show, again when a turn ends, with
 *  the etags held (a block that did not change comes back as « same »). Never asked in a plain chat. */
const snapshotKey = (conv, project) => `${conv?.id || ""}|${project?.id || ""}`;

function resetSnapshot(key) {
  ui.webDialog?.close();
  ++ui.asked;
  Object.assign(ui, { snap: null, snapFor: key, snapState: "idle" });
}

async function loadSnapshot(force = false) {
  const conv = state.conv;
  const p = project();
  const key = snapshotKey(conv, p);
  if (ui.snapFor !== key) resetSnapshot(key);
  if (ui.snapState === "loading" || (!force && ui.snapState === "ok")) return;
  const mine = ++ui.asked;
  ui.snapState = "loading";
  try {
    const r = await fetch("/api/session/state", { method: "POST", headers: ui.headers(),
      body: JSON.stringify({ ...(p ? { project: p.id } : {}), lang: lang(), have: D.haveOf(ui.snap) }) }); // prettier-ignore
    if (mine !== ui.asked || ui.snapFor !== key) return;
    if (r.status === 404 && p) {
      // the project is gone (or is another person's): the environment alone, said without it
      const again = await fetch("/api/session/state", { method: "POST", headers: ui.headers(), body: JSON.stringify({ lang: lang() }) });
      const snap = again.ok ? D.mergeSnapshot(null, await again.json()) : null;
      if (mine !== ui.asked) return;
      ui.snap = snap;
      ui.snapState = again.ok ? "ok" : "error";
    } else if (!r.ok) ui.snapState = "error";
    else {
      const next = await r.json();
      if (mine !== ui.asked) return;
      ui.snap = D.mergeSnapshot(ui.snap, next);
      if (!D.webPolicy(ui.snap?.environment?.public_web)) ui.webDialog?.close();
      ui.snapState = "ok";
    }
  } catch {
    if (mine === ui.asked) ui.snapState = "error";
  }
  draw();
}

// ------------------------------------------------------------------ drawing

const folded = () => store.json(OPEN_KEY, {});
function isOpen(id, v) {
  const saved = folded()[id];
  if (mode() === "sheet") return ui.sheetOpen ? ui.sheetOpen === id : id === firstOpen(v); // one block at a time
  return typeof saved === "boolean" ? saved : true;
}
const firstOpen = (v) => (v.blocks.find((b) => b.id === "tasks" && b.live) || v.blocks[0])?.id;

function toggle(id, v) {
  if (mode() === "sheet") ui.sheetOpen = isOpen(id, v) ? "none" : id;
  else store.set(OPEN_KEY, JSON.stringify({ ...folded(), [id]: !isOpen(id, v) }));
  ui.drawn = "";
  draw();
  panel.querySelector(`[data-key="head-${id}"]`)?.focus({ preventScroll: true });
}

const pair = (r) =>
  h("li", { class: "sp-row sp-pair" }, ic(r.icon || "doc", "sp-row-ic"), h("span", { class: "sp-pair-label", text: r.label }),
    h("span", { class: `sp-pair-value${r.mono ? " sp-mono" : ""}${r.wrap ? " sp-wrap" : ""}`, title: r.wrap ? null : r.value, text: r.wrap ? r.value : D.midTruncate(r.value, 40) }),
    r.extra && h("span", { class: "sp-pair-extra", text: r.extra }),
    r.hosts?.length ? h("ul", { class: "sp-hosts" }, r.hosts.map((x) => h("li", { class: "sp-mono", text: x }))) : null); // prettier-ignore

function statEl(stat) {
  if (!stat) return null;
  return h("span", { class: "sp-stat num", "aria-label": stat.said }, h("span", { class: "sp-add", "aria-hidden": "true", text: `+${stat.add}` }),
    h("span", { class: "sp-del", "aria-hidden": "true", text: `−${stat.del}` })); // prettier-ignore
}

const RENDER = {
  environment: (b) =>
    h("ul", { class: "sp-rows" }, b.rows.map((r) =>
      r.kind === "pair" ? pair(r)
        : r.kind === "web" ? h("li", {}, h("button", { class: "sp-web-link", type: "button", "data-key": "env-web", "aria-haspopup": "dialog",
            "aria-label": [T("web.manage"), r.value, r.pending].filter(Boolean).join(" · "), onclick: () => manageWeb(r.policy) }, ic("net"),
            h("span", { class: "sp-item-text" }, h("span", { text: T("web.title") }), h("span", { class: "sp-meta", text: r.value }),
              r.pending && h("span", { class: "sp-meta", text: r.pending })), ic("caret")))
        : r.icon === "key" && $("nav-connectors") && b.rows.some(x => x.kind === "web") ?
          h("li", {}, h("button", { class: "sp-web-link", type: "button", "data-key": "env-access",
            onclick: () => { close(); $("nav-connectors").click(); } }, ic("key"),
            h("span", { class: "sp-item-text" }, h("span", { text: T("env.access") }),
              h("span", { class: "sp-meta", text: T("env.access.note") })), ic("caret")))
        : h("li", { class: `sp-row sp-${r.kind}` }, r.kind === "warn" ? ic("warn", "sp-row-ic") : r.icon ? ic(r.icon, "sp-row-ic") : null,
            h("span", { text: r.text }),
            r.retry && h("button", { class: "btn btn-quiet sp-link", type: "button", "data-key": "env-retry", onclick: () => loadSnapshot(true), text: T("retry") })))), // prettier-ignore
  context: (b) => {
    const list = (title, items, row) =>
      items.length ? h("div", { class: "sp-sub" }, h("h4", { class: "sp-sub-title", text: title }), h("ul", { class: "sp-rows" }, items.slice(0, 8).map(row),
        items.length > 8 && h("li", { class: "sp-row sp-note", text: T("ctx.more", { n: items.length - 8 }) }))) : null; // prettier-ignore
    const bar = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    bar.setAttribute("class", "sp-bar");
    bar.setAttribute("viewBox", "0 0 100 6");
    bar.setAttribute("preserveAspectRatio", "none");
    bar.setAttribute("role", "img");
    bar.setAttribute("aria-label", b.bar);
    bar.innerHTML = `<rect class="sp-bar-track" width="100" height="6" rx="3"/><rect class="sp-bar-fill" width="${Math.max(b.pct ? 2 : 0, Number(b.pct) || 0)}" height="6" rx="3"/>`;
    return h("div", {}, h("p", { class: "sp-lead", text: b.head }), b.pct === null ? null : bar,
      b.summarised && h("p", { class: "sp-row sp-note", text: b.summarised }),
      list(T("ctx.docs", { n: b.documents.length }), b.documents, (name) => h("li", { class: "sp-row" }, ic("doc", "sp-row-ic"), h("span", { class: "sp-name", title: name, text: D.midTruncate(name, 38) }))),
      list(T("ctx.reads", { n: b.reads.length }), b.reads, (r) => h("li", { class: "sp-row" }, ic("code", "sp-row-ic"),
        h("span", { class: "sp-name sp-mono", title: r.path, text: D.midTruncate(r.path, r.count > 1 ? 24 : 34) }), r.count > 1 && h("span", { class: "sp-meta", text: T("ctx.read.n", { n: r.count }) })))); // prettier-ignore
  },
  connectors: (b) =>
    h("div", {}, h("ul", { class: "sp-rows" }, b.rows.map((c) => h("li", { class: "sp-row" }, ic("connectors", "sp-row-ic"), h("span", { class: "sp-name", text: c.name }),
      h("span", { class: `sp-state sp-state-${c.state}` }, ic(c.state === "signin" ? "warn" : "check"), h("span", { text: c.word }))))),
      h("p", { class: "sp-row sp-note", text: b.foot })), // prettier-ignore
  outputs: (b) => {
    const row = (o) =>
      h("li", {}, h("button", { class: "sp-row sp-item", type: "button", "data-key": `out-${o.id}`, "aria-label": `${o.goto}${o.meta ? ` · ${o.meta}` : ""}`, onclick: () => openOutput(o) },
        ic(KIND_ICON[o.kind] || "doc", "sp-row-ic"), h("span", { class: "sp-item-text" }, h("span", { class: "sp-name", title: o.name, text: D.midTruncate(o.name, 44) }),
          h("span", { class: "sp-meta", text: [o.label, o.meta].filter(Boolean).join(" · ") })))); // prettier-ignore
    return h("div", {}, h("ul", { class: "sp-rows" }, b.rows.map(row), ui.earlier ? b.earlier.map(row) : null),
      b.earlier.length && !ui.earlier ? h("button", { class: "btn btn-quiet sp-link", type: "button", "data-key": "out-earlier", onclick: () => { ui.earlier = true; ui.drawn = ""; draw(); }, text: b.earlierLabel }) : null,
      $("btn-deliverables") && h("button", { class: "btn btn-quiet sp-link", type: "button", "data-key": "out-all", onclick: () => { if (mode() !== "rail") close(); $("btn-deliverables").click(); }, text: b.all })); // prettier-ignore
  },
  changes: (b) =>
    h("div", {}, h("ul", { class: "sp-rows" }, b.rows.map((r) => h("li", { class: `sp-row sp-change${r.tone ? ` sp-${r.tone}` : ""}` },
      h("span", { class: "sp-item-text" }, h("span", { class: "sp-name", text: r.title }), r.meta && h("span", { class: "sp-meta", title: r.meta, text: r.meta })), statEl(r.stat)))),
      b.published
        ? h("p", { class: "sp-row sp-pub" }, ic(b.published.in_sync ? "check" : "warn", "sp-row-ic"),
            h("span", { class: "sp-item-text" }, h("span", { class: "sp-name", text: `${b.published.title} · ${b.published.word}` }),
              h("span", { class: "sp-meta sp-mono", title: b.published.repo, text: b.published.repo }),
              h("span", { class: "sp-meta sp-mono", title: b.published.branch, text: b.published.branch })),
            b.published.url && h("a", { class: "sp-link sp-ext", href: b.published.url, target: "_blank", rel: "noopener noreferrer", "data-key": "ch-github" }, h("span", { text: b.published.link }), ic("external")))
        : h("p", { class: "sp-row sp-note", text: b.local })), // prettier-ignore
  tasks: (b) => {
    const task = (t) =>
      h("li", { class: `sp-row sp-task sp-task-${t.status}` }, t.running ? ic("spin", "sp-spin sp-row-ic") : ic(t.status === "failed" ? "warn" : t.status === "done" ? "check" : "stop", "sp-row-ic"),
        h("span", { class: "sp-item-text" }, h("span", { class: "sp-name", title: t.name, text: D.midTruncate(t.name, 40) }),
          t.command && t.command !== t.name ? h("span", { class: "sp-meta sp-mono", title: t.command, text: D.midTruncate(t.command, 46) }) : null),
        h("span", { class: "sp-task-state" }, h("span", { class: "sp-meta", text: t.word }), t.elapsed && h("span", { class: "sp-meta num", text: t.elapsed })),
        t.running && h("button", { class: "btn btn-quiet btn-icon sp-stop", type: "button", "data-key": `stop-${t.id}`, "aria-label": t.stopLabel, title: t.stopLabel, onclick: stopWork }, ic("stop"))); // prettier-ignore
    return h("div", {},
      b.run && h("p", { class: "sp-row sp-run" }, ic("spin", "sp-spin sp-row-ic"), h("span", { class: "sp-name", text: b.run.text }),
        h("button", { class: "btn btn-quiet sp-link", type: "button", "data-key": "stop-run", "aria-label": b.run.stopLabel, onclick: stopWork, text: b.run.stop })),
      b.running.length ? h("ul", { class: "sp-rows" }, b.running.map(task)) : null,
      b.note && h("p", { class: "sp-row sp-note", text: b.note }),
      b.finished.length
        ? h("div", { class: "sp-sub" }, h("button", { class: "btn btn-quiet sp-link", type: "button", "data-key": "tk-finished", "aria-expanded": String(ui.finished || !b.live),
            onclick: () => { ui.finished = !ui.finished; ui.drawn = ""; draw(); }, text: b.finishedLabel }),
            ui.finished || !b.live ? h("ul", { class: "sp-rows" }, b.finished.map(task)) : null)
        : null); // prettier-ignore
  },
};

function blockEl(b, v) {
  const open = isOpen(b.id, v);
  return h("section", { class: `sp-block${open ? " is-open" : ""}`, "data-block": b.id },
    h("h3", { class: "sp-head" }, h("button", { class: "sp-head-btn", type: "button", "aria-expanded": String(open), "aria-controls": `sp-body-${b.id}`, "data-key": `head-${b.id}`, onclick: () => toggle(b.id, v) },
      ic(b.id, "sp-head-ic"), h("span", { class: "sp-head-title", text: b.title }),
      b.id === "changes" && b.stat ? statEl(b.stat) : h("span", { class: `sp-head-sum${b.tone ? ` sp-tone-${b.tone}` : ""}`, text: b.summary }),
      ic("caret", "sp-caret"))),
    h("div", { class: "sp-body", id: `sp-body-${b.id}`, hidden: !open }, open ? RENDER[b.id](b) : null)); // prettier-ignore
}

function draw() {
  if (!ui.mounted) return;
  const p = page();
  const key = snapshotKey(state.conv, p.project);
  if (ui.snapFor !== key) resetSnapshot(key); // never display a previous project's domains during a switch
  const v = D.view(ui.snap, p);
  const show = offered() && v.show && state.view === "chat";
  // ---- the chip
  chip.hidden = !show;
  chip.dataset.dot = v.chip.dot;
  chip.setAttribute("aria-label", v.chip.name);
  chip.title = v.chip.name;
  chip.setAttribute("aria-expanded", String(ui.open));
  chip.querySelector(".sp-chip-fact").textContent = v.chip.fact;
  chip.querySelector(".sp-chip-short").textContent = v.chip.short;
  if (!show) {
    if (ui.open) close({ quiet: true });
    return;
  }
  if (ui.snapState === "idle") loadSnapshot();
  // a turn ended, or Bird saved a version while it works: the project's changes are read again (etags: a block
  // that did not move comes back as « same »). While a turn runs the panel looks again by itself.
  const head = `${p.project?.id || ""}:${p.project?.head || ""}`;
  if ((ui.wasBusy && !state.busy) || (ui.head && ui.head !== head && ui.snapState === "ok")) loadSnapshot(true);
  ui.wasBusy = !!state.busy;
  ui.head = head;
  if (state.busy) soon(1500);
  // opens by itself once per conversation on a wide screen, the first time Bird works on a project; never again
  // once the person has closed it
  // (live turn of 11/12/2026: a new page gets its project after its first version, so the run alone decides)
  // … and never beside an open canvas: the preview is what the person looks at, the chip stays one click away
  if (!ui.open && D.opensByItself({ run: p.run, mode: mode(), canvasOpen: cvOpen(), already: ui.autoFor === state.conv?.id, quiet: store.get(QUIET_KEY) === "1" })) {
    ui.autoFor = state.conv?.id || "";
    open({ auto: true });
    return;
  }
  if (!ui.open) return;
  // ---- the panel (redrawn only when what it says changed; the focus stays on the same control)
  const sig = JSON.stringify([v.blocks, ui.snapState, mode(), ui.earlier, ui.finished, ui.sheetOpen, folded(), lang()]);
  if (sig !== ui.drawn) {
    ui.drawn = sig;
    const key = document.activeElement?.closest?.("#session-panel") ? document.activeElement.dataset.key : null;
    const top = body.scrollTop;
    body.replaceChildren(
      ...v.blocks.map((b) => blockEl(b, v)),
      ...(v.blocks.some((b) => b.id === "environment") ? [] : [
        h("p", { class: "sp-row sp-note sp-status" }, ui.snapState === "error" ? ic("warn", "sp-row-ic") : null,
          h("span", { text: T(ui.snapState === "error" ? "offline" : "loading") }),
          ui.snapState === "error" && h("button", { class: "btn btn-quiet sp-link", type: "button", "data-key": "env-retry", onclick: () => loadSnapshot(true), text: T("retry") })),
      ]),
    ); // prettier-ignore
    panel.querySelector(".sp-title").textContent = T("panel");
    panel.querySelector(".sp-close").setAttribute("aria-label", T("close"));
    panel.setAttribute("aria-label", T("panel"));
    body.scrollTop = top;
    if (key) panel.querySelector(`[data-key="${CSS.escape(key)}"]`)?.focus({ preventScroll: true });
  }
  // one polite live region for the whole panel: the chip's fact, when it changes
  if (v.chip.fact !== ui.lastFact) {
    if (ui.lastFact !== "" || v.chip.fact) live.textContent = v.chip.fact ? `${T("panel")} · ${v.chip.fact}` : "";
    ui.lastFact = v.chip.fact;
  }
  // a running task's elapsed time ticks once a second, only while the panel shows it
  const ticking = p.tasks.some(D.isRunning);
  if (ticking && !ui.tick) ui.tick = setInterval(draw, 1000);
  if (!ticking && ui.tick) ui.tick = void clearInterval(ui.tick);
}

function soon(ms = 120) {
  clearTimeout(ui.timer);
  ui.timer = setTimeout(draw, ms);
}

// ------------------------------------------------------------------ actions

function manageWeb(policy) {
  const selected = project();
  const key = snapshotKey(state.conv, selected);
  if (!selected || ui.snapFor !== key || ui.webDialog?.open) return;
  const current = () => ui.snapFor === key && key === snapshotKey(state.conv, project());
  const dialog = openEnvSettings({ panel, project: selected, policy, T, headers: ui.headers, current,
    saved(next) {
      if (!current() || !ui.snap?.environment) return;
      // Discard any state request started before the save. Only the server's acknowledgement updates the panel.
      ++ui.asked;
      ui.snap.environment = { ...ui.snap.environment, public_web: next, etag: null };
      ui.snapState = "ok";
      draw();
      toast(T("web.saved"), "ok");
    },
  });
  ui.webDialog = dialog;
  dialog.addEventListener("close", () => {
    dialog.remove();
    if (ui.webDialog !== dialog) return;
    ui.webDialog = null;
    if (current() && ui.open) body.querySelector('[data-key="env-web"]')?.focus({ preventScroll: true });
  }, { once: true });
}

function stopWork() {
  document.dispatchEvent(new CustomEvent("bird:stop")); // app.js: the page's own « Arrêter » (the versions saved stay)
  soon(200);
}

function openOutput(o) {
  if (mode() !== "rail") close();
  const card = o.aid && document.querySelector(`[data-act="cv-open-${CSS.escape(o.aid)}"]`);
  if (card) return void card.click(); // the canvas's own card opens it (canvas.js)
  const el = o.turn && document.querySelector(`[data-turn="${CSS.escape(String(o.turn))}"]`);
  if (el) {
    el.scrollIntoView({ block: "center", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    el.querySelector("button, a")?.focus({ preventScroll: true });
  } else $("btn-deliverables")?.click(); // an old exchange not drawn yet: the list that knows how to reach it
}

function applyMode() {
  const m = mode();
  panel.dataset.mode = m;
  const modal = m === "sheet" && ui.open;
  if (modal) {
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-modal", "true");
  } else {
    panel.removeAttribute("role");
    panel.removeAttribute("aria-modal");
  }
  backdrop.hidden = !modal;
  // a drawer beside the canvas stands over the chat, against the canvas's left edge (session-panel.css « data-cv »)
  panel.toggleAttribute("data-cv", m === "drawer" && !!canvasBeside());
  document.documentElement.classList.toggle("sp-rail-open", ui.open && m === "rail");
  document.documentElement.classList.toggle("sp-rail-cv", ui.open && m === "rail" && cvOpen()); // chat, canvas, panel
}

function open({ auto = false } = {}) {
  if (ui.open) return;
  ui.open = true;
  ui.byAuto = auto;
  ui.returnFocus = auto ? null : document.activeElement;
  ui.drawn = "";
  ui.sheetOpen = "";
  panel.hidden = false;
  applyMode();
  loadConnectors().then(draw);
  loadSnapshot(ui.snapState === "error");
  draw();
  if (!auto) panel.querySelector(".sp-close").focus({ preventScroll: true });
}

function close({ quiet = false, byPerson = false } = {}) {
  if (!ui.open) return;
  ui.webDialog?.close();
  ui.open = false;
  ui.repo = null;
  panel.hidden = true;
  if (byPerson) store.set(QUIET_KEY, "1");
  applyMode();
  if (ui.tick) ui.tick = void clearInterval(ui.tick);
  chip.setAttribute("aria-expanded", "false");
  if (!quiet && ui.returnFocus?.isConnected) ui.returnFocus.focus({ preventScroll: true });
  else if (!quiet && !chip.hidden) chip.focus({ preventScroll: true });
  ui.returnFocus = null;
}

function onKey(e) {
  if (!ui.open || ui.webDialog?.open) return;
  if (e.key === "Escape" && mode() !== "rail" && !e.defaultPrevented) {
    if (document.querySelector("dialog[open]")) return; // a dialog above closes first
    e.preventDefault();
    return close({ byPerson: true });
  }
  if (e.key === "Tab" && mode() === "sheet") {
    // the bottom sheet is modal on a phone: the focus stays inside
    const items = [...panel.querySelectorAll("button, a[href]")].filter((x) => !x.disabled && x.offsetParent !== null);
    if (!items.length) return;
    const [first, last] = [items[0], items.at(-1)];
    if (!panel.contains(document.activeElement)) { e.preventDefault(); first.focus(); }
    else if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  }
}

// ------------------------------------------------------------------ mounting

/** Called once by app.js after the first screen. ``headers()``: the page's request headers (access code, mode). */
export function mountSessionPanel({ headers } = {}) {
  if (ui.mounted || !document.querySelector("header.top") || !document.querySelector(".app")) return false;
  if (typeof headers === "function") ui.headers = headers;
  const sheet = new URL("./session-panel.css", import.meta.url).href;
  if (!document.querySelector(`link[href="${sheet}"]`)) document.head.append(h("link", { rel: "stylesheet", href: sheet }));
  chip = h("button", { id: "btn-session", class: "btn btn-chip sp-chip", type: "button", hidden: true, "aria-haspopup": "true", "aria-expanded": "false", "aria-controls": "session-panel",
    onclick: () => (ui.open ? close({ byPerson: true }) : open()) },
    ic("environment"), h("span", { class: "sp-dot", "aria-hidden": "true" }), h("span", { class: "sp-chip-label", text: T("chip") }), h("span", { class: "sp-chip-fact num" }), h("span", { class: "sp-chip-short num", "aria-hidden": "true" })); // prettier-ignore
  const before = $("btn-deliverables") || $("btn-footprint") || $("btn-new-top");
  before ? before.before(chip) : document.querySelector("header.top").append(chip);
  body = h("div", { class: "sp-scroll" });
  live = h("p", { class: "sr-only", "aria-live": "polite" });
  panel = h("aside", { id: "session-panel", class: "sp", hidden: true, "aria-label": T("panel") },
    h("div", { class: "sp-grab", "aria-hidden": "true" }),
    h("header", { class: "sp-top" }, h("h2", { class: "sp-title", text: T("panel") }),
      h("button", { class: "btn btn-quiet btn-icon sp-close", type: "button", "aria-label": T("close"), onclick: () => close({ byPerson: true }) }, ic("close"))),
    body, live); // prettier-ignore
  backdrop = h("div", { class: "sp-backdrop", hidden: true, onclick: () => close({ byPerson: true }) });
  document.querySelector(".app").append(backdrop, panel);
  ui.mounted = true;

  document.addEventListener("bird:project-environment", () => {
    if (!offered() || state.view !== "chat" || !D.projectOf({ repo: state.conv?.repo })) return;
    ui.repo = snapshotKey(state.conv, state.conv.repo);
    open();
    ui.sheetOpen = "environment";
    store.set(OPEN_KEY, JSON.stringify({ ...folded(), environment: true }));
    draw();
    body.scrollTop = 0;
    panel.querySelector('[data-key="head-environment"]')?.focus({ preventScroll: true });
  });
  document.addEventListener("bird:account", ({ detail }) => {
    if (!detail) return;
    ui.connectors = [];
    ui.connectorsAt = 0;
    resetSnapshot("");
    if (ui.open) loadConnectors().then(draw);
    soon();
  });
  document.addEventListener("bird:turn", () => soon(60));
  document.addEventListener("keydown", onKey);
  // a drawer (not the rail, not the modal sheet) closes on a click outside it
  document.addEventListener("pointerdown", (e) => {
    if (ui.open && mode() === "drawer" && !panel.contains(e.target) && !chip.contains(e.target)) close({ quiet: true });
  });
  for (const q of [WIDE, PHONE]) matchMedia(q).addEventListener("change", () => { applyMode(); ui.drawn = ""; draw(); });
  // the conversation shown changed (another one opened, a turn ended and was redrawn, the canvas opened): the page
  // has no event for it, its own DOM says it
  const conv = $("conversation");
  let seen = { id: state.conv?.id, cv: cvOpen() };
  const changed = () => {
    if (seen.id !== state.conv?.id) Object.assign(ui, { earlier: false, finished: false, sheetOpen: "", lastFact: "" });
    // the canvas has just opened: a panel that opened by itself steps aside (closed by default beside the canvas;
    // one the person opened stays and shares the width)
    const cvNow = cvOpen();
    if (D.closesForCanvas({ open: ui.open, byAuto: ui.byAuto, canvasWas: seen.cv, canvasNow: cvNow })) close({ quiet: true });
    seen = { id: state.conv?.id, cv: cvNow };
    applyMode();
    soon();
  };
  if (conv) new MutationObserver(changed).observe(conv, { childList: true });
  new MutationObserver(changed).observe(document.documentElement, { attributes: true, attributeFilter: ["class", "lang"] });
  // the sidebar opened or closed, the window resized: the room for three columns changed
  const main = document.querySelector(".app > .main");
  if (main && typeof ResizeObserver === "function") new ResizeObserver(() => ui.open && panel.dataset.mode !== mode() && changed()).observe(main);
  const top = $("top-title");
  if (top) new MutationObserver(changed).observe(top, { childList: true, characterData: true, subtree: true });
  window.addEventListener("hashchange", changed);
  // /api/health says whether the panel is offered: it may arrive after this module
  let waits = 0;
  const wait = setInterval(() => {
    if (state.health || ++waits > 40) clearInterval(wait);
    if (state.health) draw();
  }, 500);
  draw();
  return true;
}

// for the tests and for a later owner of the chip: what is on screen now
export const sessionPanelState = () => ({ open: ui.open, mode: ui.mounted ? mode() : "", snapshot: ui.snapState });
