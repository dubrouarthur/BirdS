// Session (docs/ENVIRONMENTS.md).

import { $, activeMode, h, icon, prefsListeners, state, store, t, toast } from "./core.js";
import { effectiveModel } from "./model-picker-data.js";
import * as D from "./session-panel-data.js";
import { tr } from "./session-panel-i18n.js";
import { sheet } from "./lazy.js";

const OPEN_KEY = "bird.session.blocks"; // {block: true | false}: what the person folded, per device
const QUIET_KEY = "bird.session.quiet"; // "1": the person closed the panel once, it never opens by itself again
const WIDE = "(min-width: 1280px)";
const PHONE = "(max-width: 639.98px)";

const SYMBOL = {
  environment:"monitor", context:"info", connectors:"connect_mcp", outputs:"folder", changes:"branch",
  tasks:"terminal", caret:"chevron", close:"cross", github:"code", net:"read_page", nonet:"ban",
  tools:"gear", key:"shield", warn:"alert", doc:"read_file", mail:"draft_email", deck:"make_slides",
  sheet:"make_sheet", spin:"retry", external:"expand",
};
const ic = (name, cls) => icon(SYMBOL[name] || name, cls);
const KIND_ICON = { document: "doc", mail: "mail", deck: "deck", sheet: "sheet", code: "code", page: "code", file: "doc" };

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
function canvasBeside() {
  const cv = cvOpen() && $("canvas");
  return cv && !cv.hidden && getComputedStyle(cv).position !== "fixed" ? cv : null;
}
function mode() {
  const main = document.querySelector(".app > .main");
  const canvas = !!canvasBeside();
  const wide = matchMedia(WIDE).matches && (!ui.open || ui.byAuto || canvas);
  return D.panelMode({ phone: matchMedia(PHONE).matches, wide, canvas,
    room: main ? window.innerWidth - main.getBoundingClientRect().left : 0 }); // prettier-ignore
}
const offered = () => state.health?.session_panel === "1" || state.health?.session_panel === "owner";


// A repository chosen in the project menu can differ from an earlier code preview.
function project() {
  const c = state.conv;
  if (ui.repo && ui.repo === projectKey(c, c?.repo)) return D.projectOf({ repo: c.repo });
  ui.repo = null;
  return D.projectOf(c);
}
function page() {
  const p = D.pageOf(state.conv, { health: state.health, connectors: ui.connectors, now: Date.now(), lang: lang() });
  p.project = project();
  const turn = ui.activeTurn?.();
  if (turn?.status === "running" && !turn.copied && !turn.shared && state.conv?.turns.includes(turn) && turn.ui?.vm) {
    p.vm = turn.ui.vm;
    p.vmLabel = t(`vm.${p.vm}`);
    p.signal = turn.ui;
  }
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

// Automatic routing can omit model from the chat POST. Use the actual picker route.
const route = () => activeMode() === "server" && !state.health?.models_off
  ? effectiveModel(state.prefs.hostedModel, state.health, "server") : "";
const projectKey = (c, p) => `${c?.id || ""}|${p?.id || ""}`;
const snapshotKey = (c, p) => projectKey(c, p) + (p ? "|" + route() : "");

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
      body: JSON.stringify({ ...(p ? { project: p.id, model: route() } : {}), lang: lang(), have: D.haveOf(ui.snap) }) });
    if (mine !== ui.asked || ui.snapFor !== key) return;
    if (r.status === 404 && p) {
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
      if (!D.networkPolicy(ui.snap?.environment)) ui.webDialog?.close();
      ui.snapState = "ok";
    }
  } catch {
    if (mine === ui.asked) ui.snapState = "error";
  }
  draw();
}


const folded = () => store.json(OPEN_KEY, {});
function isOpen(id, v) {
  const saved = (mode() === "sheet" ? ui.sheetOpen : folded())?.[id];
  if (typeof saved === "boolean") return saved;
  return id === "outputs" || id === "tasks" || (id === "environment" &&
    !v.blocks.some(b => b.id === "outputs" || b.id === "sources"));
}

function toggle(id, v) {
  if (mode() === "sheet") ui.sheetOpen = { ...ui.sheetOpen, [id]:!isOpen(id,v) };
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

function sourceMark(host) {
  const name = host.replace(/^www\./,"") || host;
  let hue = 0;
  for (const ch of name) hue = (hue * 31 + ch.charCodeAt(0)) >>> 0;
  return h("span",{class:"source-mono mono-"+hue%8, "aria-hidden":"true",text:name[0].toUpperCase()});
}

const RENDER = {
  sources: ({rows}) => h("div", {},
    h("ul", {class:"sp-rows", id:"sp-sources"}, (ui.allSources ? rows : rows.slice(0,3)).map(({url,title,host},i) =>
      h("li", {}, h("a", {class:"sp-row sp-item", href:url, target:"_blank", rel:"noopener noreferrer",
        title:title+" · "+host, "aria-label":title+" · "+host, "data-key":"source-"+i},
        sourceMark(host), h("span",{class:"sp-name",text:title}))))),
    rows.length>3 && h("button",{type:"button",class:"btn btn-quiet sp-link","data-key":"sources-all",
      "aria-controls":"sp-sources","aria-expanded":String(!!ui.allSources),text:T(ui.allSources?"src.less":"src.all",{n:rows.length}),
      onclick:()=>{
        ui.allSources=!ui.allSources;
        draw();
        body.querySelector(ui.allSources?'[data-key="source-3"]':'[data-key="sources-all"]')?.focus();
      }})),
  agents: ({rows,summary}) => {
    const roles = {chercheur:"search", lecteur:"lookup_entity", analyste:"make_chart", planificateur:"summarize", redacteur:"edit", correcteur:"check"};
    const names = rows.map(r => r.name).join(" · ");
    return h("div",{class:"sp-row sp-agents",title:names},
      rows.length ? h("span",{class:"sp-roles"},rows.slice(0,4).map(r=>icon(Object.hasOwn(roles,r.role) ? roles[r.role] : "spark"))) : ic("check"),
      h("span",{text:summary}), h("span",{class:"sr-only",text:names}));
  },
  environment: (b) =>
    h("ul", { class: "sp-rows" }, b.rows.map((r) =>
      r.kind === "pair" ? pair(r)
        : r.kind === "web" ? h("li", {}, h("button", { class: "sp-web-link", type: "button", "data-key": "env-web", "aria-haspopup": "dialog",
            onclick: () => manageWeb(r) }, ic("gear"),
            h("span", { class: "sp-item-text" }, h("span", { text: T(r.policy.packages != null ? "web.manage" : "web.title") }), h("span", { class: "sp-meta", text: r.value }),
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
      b.rows.length && $("btn-deliverables") ? h("button", { class: "btn btn-quiet sp-link", type: "button", "data-key": "out-all", onclick: () => { if (mode() !== "rail") close(); $("btn-deliverables").click(); }, text: b.all }) : null);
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
  const empty = b.id === "outputs" && !b.rows.length;
  const create = b.id === "outputs" && !state.busy && $("btn-tools") && h("button", {
    class:"btn btn-quiet sp-create", type:"button", "aria-label":T("out.create"), title:T("out.create"), "data-key":"out-create",
    onclick:()=>{ close(); if ($("slash-menu")?.hidden !== false) $("btn-tools").click(); else $("composer-input")?.focus(); }
  }, icon("plus"), empty && T("out.create"));
  if (empty || b.id === "sources" || b.id === "agents")
    return h("section",{class:"sp-block sp-brief","data-block":b.id},h("h3",{class:"sp-head",text:b.title}),
      empty ? create : RENDER[b.id](b));
  const open = isOpen(b.id, v);
  return h("section", { class: `sp-block${open ? " is-open" : ""}`, "data-block": b.id },
    h("h3", { class: "sp-head" }, h("button", { class: "sp-head-btn", type: "button", "aria-expanded": String(open), "aria-controls": `sp-body-${b.id}`, "data-key": `head-${b.id}`, onclick: () => toggle(b.id, v) },
      ic(b.id, "sp-head-ic"), h("span", { class: "sp-head-title", text: b.title }),
      b.id === "changes" && b.stat ? statEl(b.stat) : h("span", { class: `sp-head-sum${b.tone ? ` sp-tone-${b.tone}` : ""}`, text: b.summary }),
      ic("caret", "sp-caret")),create),
    h("div", { class: "sp-body", id: `sp-body-${b.id}`, hidden: !open }, open ? RENDER[b.id](b) : null)); // prettier-ignore
}

function draw() {
  if (!ui.mounted) return;
  const p = page();
  const key = snapshotKey(state.conv, p.project);
  if (ui.snapFor !== key) resetSnapshot(key);
  else if (ui.liveVM && !p.vm) {
    ++ui.asked;
    ui.snapState = "idle";
  }
  ui.liveVM = p.vm;
  const v = D.view(ui.snap, p);
  const config = panel.querySelector(".sp-settings");
  const environment = v.blocks.find(b => b.id === "environment");
  const settings = environment?.rows?.find(r => r.kind === "web");
  const cloud = settings?.policy?.packages != null;
  const label = cloud ? T("web.manage") : T("web.title");
  config.hidden = !settings;
  config.title = config.ariaLabel = label;
  config.querySelector("span").textContent = label;
  config.onclick = settings ? () => manageWeb(settings, config) : null;
  const show = offered() && v.show && state.view === "chat";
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
  if (v.machine && ui.snapState === "idle") loadSnapshot();
  const head = `${p.project?.id || ""}:${p.project?.head || ""}`;
  if (v.machine && ((ui.wasBusy && !state.busy) || (ui.head && ui.head !== head && ui.snapState === "ok"))) loadSnapshot(true);
  ui.wasBusy = !!state.busy;
  ui.head = head;
  if (state.busy) soon(1500);
  if (!ui.open && D.opensByItself({ run: p.run, mode: mode(), canvasOpen: cvOpen(), already: ui.autoFor === state.conv?.id, quiet: store.get(QUIET_KEY) === "1" })) {
    ui.autoFor = state.conv?.id || "";
    open({ auto: true });
    return;
  }
  if (!ui.open) return;
  const sig = JSON.stringify([v.blocks, ui.snapState, mode(), ui.earlier, ui.finished, ui.sheetOpen, ui.allSources, state.busy, folded(), lang()]);
  if (sig !== ui.drawn) {
    ui.drawn = sig;
    const key = document.activeElement?.closest?.("#session-panel") ? document.activeElement.dataset.key : null;
    const top = body.scrollTop;
    body.replaceChildren(
      !p.outputs.length && !state.busy && $("btn-tools") ? blockEl({id:"outputs",title:T("b.outputs"),rows:[]},v) : "",
      ...v.blocks.map((b) => blockEl(b, v)),
      ...(!v.machine || v.blocks.some((b) => b.id === "environment") ? [] : [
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
  if (v.chip.fact !== ui.lastFact) {
    if (ui.lastFact !== "" || v.chip.fact) live.textContent = v.chip.fact ? `${T("panel")} · ${v.chip.fact}` : "";
    ui.lastFact = v.chip.fact;
  }
  const ticking = p.tasks.some(D.isRunning);
  if (ticking && !ui.tick) ui.tick = setInterval(draw, 1000);
  if (!ticking && ui.tick) ui.tick = void clearInterval(ui.tick);
}

function soon(ms = 120) {
  clearTimeout(ui.timer);
  ui.timer = setTimeout(draw, ms);
}


async function manageWeb({ terminal }, trigger) {
  const selected = project();
  const key = snapshotKey(state.conv, selected);
  if (!selected || ui.snapFor !== key || ui.webDialog?.open || ui.loadingWeb === key) return;
  const current = () => ui.snapFor === key && key === snapshotKey(state.conv, project());
  ui.loadingWeb = key;
  const [settings] = await Promise.all([import("./env-settings.js"), sheet("env-settings.css", 1200)]).catch(() => []);
  const extra = settings && current() && ui.open && ui.snap?.environment?.package_access != null
    ? await settings.environment(selected.id, ui.headers) : null;
  if (ui.loadingWeb === key) ui.loadingWeb = null;
  const policy = D.networkPolicy(extra?.data || ui.snap?.environment);
  if (!current() || !ui.open || ui.webDialog?.open || !policy) return;
  if (!settings) return toast(T("offline"));
  const dialog = settings.openEnvSettings({ panel, project: selected, policy, terminal, T, extra, headers: ui.headers, current,
    saved(next) {
      if (!current() || !ui.snap?.environment) return;
      // Discard any state request started before the save. Only the server's acknowledgement updates the panel.
      ++ui.asked;
      ui.snap.environment = { ...ui.snap.environment, public_web: next.mode ? next : null,
        package_access: next.packages, etag: null };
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
    if (current() && ui.open) (trigger || body.querySelector('[data-key="env-web"]'))?.focus({ preventScroll: true });
  }, { once: true });
}

function stopWork() {
  document.dispatchEvent(new CustomEvent("bird:stop")); // app.js: the page's own « Arrêter » (the versions saved stay)
  soon(200);
}

// The original array index survives filtered-out cards and duplicate download names.
function outputCard(el, o) {
  if (o.type === "mail") return el.querySelector(".email-card");
  const name = state.conv.turns.find(t => t.id === o.turn)?.files?.[o.index]?.name;
  if (!name) return null;
  const matches = el.querySelectorAll('.file-card[data-file-index="'+CSS.escape(String(o.index))+'"],.widget-image[data-file="'+CSS.escape(name)+'"]');
  return matches.length === 1 ? matches[0] : null;
}

function openOutput(o) {
  if (mode() !== "rail") close();
  const card = o.aid && document.querySelector(`[data-act="cv-open-${CSS.escape(o.aid)}"]`);
  if (card) return void card.click(); // the canvas's own card opens it (canvas.js)
  const el = o.turn && document.querySelector(`[data-turn="${CSS.escape(String(o.turn))}"]`);
  if (el) {
    const file = outputCard(el, o);
    if (!file && $("btn-deliverables")) return $("btn-deliverables").click();
    const edit = file?.querySelector('[data-act="open-office"],[data-act="open-workbook"]');
    if (edit) return edit.click();
    const target = file || el;
    target.scrollIntoView({ block: "center", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    target.querySelector("button, a")?.focus({ preventScroll: true });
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
  ui.sheetOpen = {};
  ui.allSources = false;
  panel.hidden = false;
  applyMode();
  loadConnectors().then(draw);
  if (ui.snapState === "error") loadSnapshot(true);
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


export function mountSessionPanel({ headers, activeTurn } = {}) {
  if (ui.mounted || !document.querySelector("header.top") || !document.querySelector(".app")) return false;
  if (typeof headers === "function") ui.headers = () => {
    const h = new Headers(headers());
    for (const k of ["X-Bird-Token", "X-Bird-Endpoint", "X-Bird-Model"]) h.delete(k);
    return h;
  };
  sheet("session-panel.css");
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
      h("button", { class: "btn btn-quiet sp-settings", type:"button", hidden:true, "data-key":"env-settings",
        "aria-haspopup":"dialog" }, ic("gear"), h("span", {})),
      h("button", { class: "btn btn-quiet btn-icon sp-close", type: "button", "aria-label": T("close"), onclick: () => close({ byPerson: true }) }, ic("close"))),
    body, live); // prettier-ignore
  backdrop = h("div", { class: "sp-backdrop", hidden: true, onclick: () => close({ byPerson: true }) });
  document.querySelector(".app").append(backdrop, panel);
  ui.mounted = true;
  ui.activeTurn = activeTurn;
  document.addEventListener("bird:workspace", draw);

  document.addEventListener("bird:project-environment", () => {
    if (!offered() || state.view !== "chat" || !D.projectOf({ repo: state.conv?.repo })) return;
    ui.repo = projectKey(state.conv, state.conv.repo);
    open();
    ui.sheetOpen = {environment:true};
    store.set(OPEN_KEY, JSON.stringify({ ...folded(), environment: true }));
    draw();
    panel.querySelector('[data-key="head-environment"]')?.focus();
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
  document.addEventListener("pointerdown", (e) => {
    if (ui.open && mode() === "drawer" && !panel.contains(e.target) && !chip.contains(e.target)) close({ quiet: true });
  });
  for (const q of [WIDE, PHONE]) matchMedia(q).addEventListener("change", () => { applyMode(); ui.drawn = ""; draw(); });
  const conv = $("conversation");
  let seen = { id: state.conv?.id, cv: cvOpen() };
  const changed = () => {
    const switched = seen.id !== state.conv?.id;
    if (switched) Object.assign(ui, { earlier:false, finished:false, sheetOpen:{}, allSources:false, lastFact:"" });
    const cvNow = cvOpen();
    if (D.closesForCanvas({ open: ui.open, byAuto: ui.byAuto, canvasWas: seen.cv, canvasNow: cvNow })) close({ quiet: true });
    seen = { id: state.conv?.id, cv: cvNow };
    applyMode();
    if (switched || ui.liveVM && !state.busy) draw();
    else soon();
  };
  if (conv) new MutationObserver(changed).observe(conv, { childList: true });
  conv?.addEventListener("change", e => {
    if (ui.open && e.target.matches(".deck-versions")) draw();
  });
  new MutationObserver(changed).observe(document.documentElement, { attributes: true, attributeFilter: ["class", "lang"] });
  const modelChanged = () => { if (ui.snapFor !== snapshotKey(state.conv, project())) draw(); };
  prefsListeners.add(modelChanged);
  if ($("md-slot")) new MutationObserver(modelChanged).observe($("md-slot"),
    { subtree:true, attributes:true, attributeFilter:["data-model", "data-mode"] });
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
