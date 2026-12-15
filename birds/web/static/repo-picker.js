// Choose a code project for this conversation. GitHub credentials stay sealed.
import { activeMode, announce, h, icon, savePrefs, state, store, t, toast } from "./core.js";
import { STRINGS } from "./i18n.js";
import { sheet } from "./lazy.js";
import * as D from "./repo-picker-data.js";
import { accountHistory, sessionChats } from "./chat-memory.js";
import { accountEmail } from "./account.js";

for (const [lang, strings] of Object.entries(D.RP_STRINGS)) Object.assign(STRINGS[lang], strings);

sheet("repo-picker.css");

const GH_ICON =
  '<path d="M10 2.8a7.2 7.2 0 0 0-2.3 14c.400.1.500-.2.500-.4v-1.3c-2 .400-2.4-.9-2.4-.9-.3-.8-.8-1.1-.8-1.1-.7-.4 0-.4 0-.4.700.1 1.1.700 1.1.700.6 1.1 1.7.800 2.1.600.1-.5.300-.8.500-1-1.6-.2-3.3-.8-3.3-3.5 0-.8.300-1.4.700-1.9-.1-.2-.3-.9.100-1.9 0 0 .600-.2 2 .700a6.9 6.9 0 0 1 3.6 0c1.4-.9 2-.7 2-.7.400 1 .200 1.7.100 1.9.500.5.700 1.1.700 1.9 0 2.7-1.7 3.3-3.3 3.5.300.2.500.7.500 1.3v2c0 .200.1.500.5.400A7.2 7.2 0 0 0 10 2.8z"/>';
function git() {
  const logo = icon("branch", "rp-gh");
  logo.innerHTML = GH_ICON;
  return logo;
}

let ui;
const checked = new Set(); // projects asked about once per page (« is it still on the server? »)
const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
// Keep hosted account projects in this tab, separate from local and demo projects.
const where = () => (activeMode() === "local" ? "local" : "web");
const scoped = () => where() === "web" && activeMode() !== "demo" && (!state.health || accountHistory || !!state.health.accounts);
const registry = () => scoped() ? sessionChats.get(D.REG_KEY) || [] : D.cleanRegistry(store.json(D.REG_KEY, []));
const saveRegistry = list => scoped() ? sessionChats.set(D.REG_KEY,list) : store.set(D.REG_KEY,JSON.stringify(list));
const mine = () => {
  if (!scoped()) return D.visibleRepos(registry(),where());
  const removed=sessionChats.get("repo-removed");
  return D.cleanRegistry([sessionChats.get("cloud-project")?.project, ...registry(), ...D.ownedRepos(state,store.get,removed)]);
};
let accountVersion = 0;
document.addEventListener("bird:account", ({detail}) => {
  if (!detail || !scoped()) return;
  accountVersion++;
  checked.clear();
  sessionChats.delete(D.REG_KEY);
  sessionChats.delete("repo-choice");
  sessionChats.delete("repo-removed");
  close(false);
  ui?.menu.replaceChildren();
  if (state.conv?.repo && state.conv.repo.where !== "local") {
    state.conv.repo = null;
    updateRepoPicker();
  }
});
const github = () => ui.connection;

export function rememberRepo(st) {
  const e = D.fromState(st, where());
  if (e && !sessionChats.get("repo-removed")?.has(e.id)) saveRegistry(D.registryAdd(registry(), e));
}

async function api(path, body) {
  const r = await fetch(path, {
    method: "POST",
    headers: { ...(ui?.hooks.headers?.() || {}), "Content-Type": "application/json" },
    body: JSON.stringify({ lang: lang(), ...body }),
  });
  let data = null;
  try {
    data = await r.json();
  } catch {
    /* not JSON */
  }
  if (!r.ok) {
    const err = new Error(data?.detail?.message || `HTTP ${r.status}`);
    err.status = r.status;
    err.code = data?.detail?.code || `http_${r.status}`;
    throw err;
  }
  return data;
}

function setRepo(entry, { quiet = false } = {}) {
  const conv = state.conv;
  if (!conv) return;
  const clean = entry ? D.cleanRepo(entry) : null;
  conv.repo = clean;
  if (scoped()) sessionChats.set("repo-choice",clean);
  else { state.prefs.repo = clean ? { id: clean.id } : ""; savePrefs(); }
  if (clean) saveRegistry(D.registryAdd(registry(), clean));
  ui.unlocked = false;
  ui.hooks.onChange?.(conv);
  if (!quiet) announce(clean ? t("rp.chosen", { name: D.chipName(clean) }) : t("rp.cleared"));
  updateRepoPicker();
}

// Expire missing projects, keep transient failures.
async function verify(entry) {
  if (!entry || checked.has(entry.id) || !state.online) return;
  checked.add(entry.id);
  const version = accountVersion;
  try {
    await api("/api/code/project/state", { project: entry.id });
  } catch (e) {
    if (e.status !== 404) return; // the server busy or offline: kept, asked again on the next page
    if (version !== accountVersion) return;
    if (sessionChats.get("cloud-project")?.project.id === entry.id) sessionChats.delete("cloud-project");
    if (sessionChats.get("repo-choice")?.id === entry.id) sessionChats.delete("repo-choice");
    saveRegistry(D.registryDrop(registry(), entry.id));
    if (state.prefs.repo?.id === entry.id) {
      state.prefs.repo = "";
      savePrefs();
    }
    if (state.conv?.repo?.id === entry.id && !D.locked(state.conv)) {
      state.conv.repo = null;
      ui.hooks.onChange?.(state.conv);
    }
    toast(t("rp.gone", { name: entry.name }));
    updateRepoPicker();
  }
}

function close(focusButton = true) {
  if (!ui || ui.menu.hidden) return;
  clearTimeout(ui.timer);
  ui.access = ui.connection = null;
  ui.config = null;
  ui.gh = {};
  ui.menu.hidden = true;
  ui.scrim.hidden = true;
  ui.button.setAttribute("aria-expanded", "false");
  document.removeEventListener("pointerdown", outside, true);
  if (focusButton) ui.button.focus();
}

function outside(e) {
  if (!ui.menu.contains(e.target) && !ui.button.contains(e.target)) close(false);
}

function place() {
  const phone = window.matchMedia("(max-width: 640px)").matches;
  const box = ui.button.getBoundingClientRect();
  ui.menu.style.insetInlineStart = phone ? "" : `${Math.max(12, Math.min(box.left, window.innerWidth - 372))}px`;
  ui.menu.style.insetBlockEnd = phone ? "" : `${Math.max(12, window.innerHeight - box.top + 8)}px`;
  ui.menu.style.maxBlockSize = phone ? "" : `min(31rem, ${Math.max(120, box.top - 20)}px)`;
  ui.scrim.hidden = !phone;
}

function open(byKeyboard = true) {
  ui.view = "list";
  ui.unlocked = false;
  ui.expanded = true;
  ui.query = "";
  ui.conv = state.conv;
  ui.gh = {};
  ui.connection = null;
  render();
  place();
  ui.menu.hidden = false;
  ui.menu.scrollTop = 0;
  ui.button.setAttribute("aria-expanded", "true");
  document.addEventListener("pointerdown", outside, true);
  focusFirst(byKeyboard);
  if (state.online && ui.menu.querySelector(".rp-hub")) checkGithub();
}

function focusFirst(byKeyboard) {
  const first = ui.menu.querySelector("button:not(:disabled), .rp-input:not(:disabled), a");
  (byKeyboard && first || ui.menu).focus({ preventScroll: true });
}

function row(name, hint, logo, attrs, onclick, extra) {
  return h("button", { class: "rf-opt rp-opt", type: "button", title: hint ? name + " · " + hint : name, onclick, ...attrs },
    h("span", { class: "rf-opt-icon" }, logo),
    h("b", { class: "rp-name", text: name }),
    extra,
    hint && h("span", { class: "rp-hint", text: hint }),
    attrs["aria-checked"] === "true" && icon("check"));
}

function render() {
  const conv = state.conv;
  const now = D.cleanRepo(conv?.repo);
  const list = ui.view === "list";
  const env = now && list && ["1", "owner"].includes(state.health?.session_panel);
  ui.live = h("p", { class: "sr-only", "aria-live": "polite" });
  const head = h("div", { class: "rp-head" },
    h("p", { class: "rpk-title", id: "rp-menu-title", text: t("rp.title") }),
    env && h("button", { type: "button", class: "btn btn-quiet rp-env", "data-act": "rp-environment",
      onclick: () => {
        close();
        document.dispatchEvent(new CustomEvent("bird:project-environment"));
      } }, icon("monitor"), t("rp.env")));
  const body = list ? (now && D.locked(conv) && !ui.unlocked ? lockedView(now) : listView(now))
    : branchView();
  if(list && activeMode()==="server" && accountEmail()){
    const manage=row(lang()==="en"?"Manage Bird repositories":"Gérer mes dépôts Bird","",icon("branch"),
      {"data-act":"rp-manage",disabled:ui.busy},()=>{ close(); manageRepos(); },icon("chevron"));
    body.splice(1,0,manage);
  }
  ui.menu.replaceChildren(head, ...body, ui.live);
  ui.menu.scrollTop = 0;
  ui.lang = lang();
}

export async function manageRepos(extra={}) {
  const owner=accountEmail(), conv=state.conv;
  const valid=()=>owner && owner===accountEmail() && activeMode()==="server" &&
    (extra.visible?extra.visible():conv===state.conv && state.view==="chat");
  try {
    const tools=await import("./repo-manager.js");
    if(valid()) await tools.manage({...extra,headers:extra.headers||ui.hooks.headers,valid,mine,
      choose:setRepo,change:(id,r)=>{
        checked.delete(id);
        if(!r) sessionChats.set("repo-removed",(sessionChats.get("repo-removed")||new Set()).add(id));
        saveRegistry(r?D.registryAdd(registry(),r):D.registryDrop(registry(),id));
        if(sessionChats.get("repo-choice")?.id===id) sessionChats.set("repo-choice",r);
        if(sessionChats.get("cloud-project")?.project.id===id) sessionChats.delete("cloud-project");
        if(state.conv?.repo?.id===id) setRepo(r,{quiet:true});
        extra.changed?.(id,r);
      }});
  } catch { if(valid()) toast(lang()==="en"?"Could not open repositories.":"Impossible d’ouvrir les dépôts.","error"); }
}

function lockedView(now) {
  const card = h("div", { class: "rp-card" },
    h("span", { class: "rf-opt-icon" }, now.full ? git() : icon("folder")),
    h("span", { class: "rf-opt-text" },
      now.full ? h("a", { class: "rp-name rp-link", href: `https://github.com/${now.full}/tree/${encodeURIComponent(now.branch)}`,
        target: "_blank", rel: "noopener noreferrer", text: now.full }) : h("b", { class: "rp-name", text: now.name }),
      h("span", { class: "rf-opt-hint", text: `${t("rp.branch")} · ${now.branch}` })));
  return [
    card,
    h("p", { class: "rpk-note", text: t("rp.locked.note") }),
    h("div", { class: "rpk-actions" },
      h("button", {
        class: "btn btn-quiet rp-change",
        type: "button",
        "data-act": "rp-change",
        onclick: () => {
          ui.unlocked = true;
          render();
          if (ui.live) ui.live.textContent = t("rp.change.note");
          focusFirst(true);
        },
        text: t("rp.change"),
      })),
  ];
}

function listView(now) {
  const gh = github(), disabled = ui.busy || !state.online;
  const toggle = () => {
    ui.expanded = !ui.expanded;
    render();
    ui.menu.querySelector(".rp-hub").focus();
  };
  const top = h("div", { class: "rpk-create" },
    h("button", { class: "btn btn-primary rp-hub", type: "button", disabled,
      "data-act": gh ? "rp-gh-list" : "rp-gh-connect", "aria-expanded": gh && String(ui.expanded),
      "aria-label": gh && (gh.login ? t("rp.gh.as", gh) : "GitHub"), onclick: gh ? toggle : connectGithub },
      git(), h("span", { class: "rp-name", text: !gh ? t("rp.gh.connect")
        : gh.login ? "@" + gh.login : "GitHub" }), gh && icon("chevron")),
    h("button", { class: "btn btn-outline", type: "button", disabled, "data-act": "rp-new",
      onclick: newProject }, icon("plus"), t("rp.new")));
  const choice = r => {
    const on = (r?.id || "") === (now?.id || "");
    return row(r ? r.full || r.name : t("rp.none"), r?.branch,
      r?.full ? git() : icon(r ? "folder" : "ban"),
      { "data-repo": r?.id || "", "aria-checked": String(on), role: "menuitemradio" },
      () => { setRepo(r); close(); });
  };
  const group = list => h("div", { role: "menu", "aria-labelledby": "rp-menu-title" }, list.map(choice));
  const recent = mine().filter(r => r.id !== now?.id).slice(0, 6);
  const items = [top, group(now ? [now, null] : [null])];
  if (!state.online) items.push(h("p", { class: "rpk-note", text: t("rp.gh.offline") }));
  else if (gh && ui.expanded) items.push(...githubList());
  else if (!gh && ui.gh.error) items.push(h("p", { class: "rpk-note rp-err", role: "alert", text: ui.gh.error }));
  if (recent.length) items.push(h("p", { class: "rp-section", text: t("rp.recent") }), group(recent));
  return items;
}

function githubList() {
  const search = h("input", {
    class: "rp-search rp-input",
    type: "search",
    value: ui.query || "",
    maxlength: "100",
    "aria-label": t("rp.gh.search"),
    placeholder: t("rp.gh.search"),
    "data-k": "rp-search",
  });
  search.addEventListener("input", () => {
    ui.query = search.value;
    clearTimeout(ui.timer);
    ui.timer = setTimeout(() => {
      const query = search.value.includes("/") ? search.value : "";
      if (ui.gh.query !== query) loadRepos(query);
      else drawRepos();
    }, 250);
  });
  queueMicrotask(() => ui.gh.key ? drawRepos() : loadRepos());
  return [h("div", { class: "rp-search-row" }, icon("search"), search), h("div", { id: "rp-gh-rows" })];
}

function drawRepos() {
  const box = ui?.menu.querySelector("#rp-gh-rows");
  if (!box) return;
  const g = ui.gh;
  if (g.loading && !g.repos) return box.replaceChildren(h("p", { class: "rpk-note", role: "status", text: t("rp.gh.loading") }));
  if (g.error) return box.replaceChildren(h("p", { class: "rpk-note rp-err", role: "alert", text: g.error }));
  const list = D.filterRepos(g.repos, ui.query).slice(0, 8);
  if (!list.length) return box.replaceChildren(h("p", { class: "rpk-note", text: t("rp.gh.empty") }));
  box.replaceChildren(...list.map(r => row(r.full_name, r.default_branch, git(),
    { "data-gh": r.full_name }, () => pickBranch(r),
    r.private && h("span", { class: "rp-badge", text: t("rp.private") }))));
}

async function loadRepos(query = "") {
  const gh = github();
  if (!gh) return;
  const request = ui.gh = { key: gh.sealed, query, loading: true };
  drawRepos();
  try {
    const got = await api("/api/code/github/repos", { sealed: gh.sealed, query });
    if (ui.gh !== request || gh.sealed !== github()?.sealed) return;
    request.repos = got.repos || [];
    request.loading = false;
    if (got.login && got.login !== gh.login) {
      gh.login = got.login;
      const button = ui.menu.querySelector(".rp-hub");
      if (button) {
        button.setAttribute("aria-label", t("rp.gh.as", got));
        button.querySelector(".rp-name").textContent = "@" + got.login;
      }
    }
  } catch (e) {
    if (ui.gh !== request || gh.sealed !== github()?.sealed) return;
    const lost = githubLost(e);
    if (lost) ui.connection = null;
    ui.gh = { lost, repos: null, loading: false, error: lost ? t("rp.gh.lost") : t("rp.error", { why: e.message }) };
  }
  if (ui.view === "list" && !ui.menu.hidden) {
    if (!github()) { render(); focusFirst(true); }
    else drawRepos();
  }
}

const githubLost = e => e.status === 401 || e.code === "github_credentials";

async function checkGithub(explicit = false) {
  const button = ui.menu.querySelector(".rp-hub");
  if (!button) return;
  if (explicit) button.disabled = true;
  const access = ui.access = {};
  const current = () => ui.access === access && !ui.menu.hidden && button.isConnected;
  try {
    const { githubAccess, startGithub } = await import("./github-access.js");
    if (!current()) return;
    const pending = ui.config ||= githubAccess(ui.hooks.headers?.());
    const { connection, oauth } = await pending.finally(() => {
      if (ui.config === pending) ui.config = null;
    });
    if (!current()) return;
    if (connection && !(explicit && ui.gh.lost)) {
      ui.connection = connection;
      ui.expanded = true;
      ui.gh = {};
    } else if (!explicit) return;
    else if (oauth) return startGithub("project");
    else ui.gh.error = t("rp.gh.unavailable");
  } catch {
    if (!explicit || !current()) return;
    ui.gh.error = t("rp.gh.retry");
  }
  const focused = document.activeElement;
  const index = [...ui.menu.querySelectorAll("button")].indexOf(focused);
  render();
  if (explicit) focusFirst(true);
  else if (index >= 0) ui.menu.querySelectorAll("button")[index]?.focus({ preventScroll: true });
}

function connectGithub() {
  checkGithub(true);
}

async function pickBranch(repo) {
  ui.view = "branch";
  ui.pick = { repo, rows: [repo.default_branch || "main"], selected: repo.default_branch || "main", loading: true };
  render();
  focusFirst(true);
  try {
    const got = await api("/api/code/github/branches", { sealed: github()?.sealed || "", repo: repo.full_name });
    const b = D.branchRows(got.branches, repo.default_branch);
    if (ui.pick?.repo === repo) ui.pick = { repo, rows: b.rows, selected: b.selected, loading: false };
  } catch {
    if (ui.pick?.repo === repo) ui.pick = { ...ui.pick, loading: false }; // the default branch alone
  }
  if (ui.view === "branch" && !ui.menu.hidden) {
    const had = ui.menu.contains(document.activeElement);
    render();
    if (had) ui.menu.querySelector("#rp-branch")?.focus();
  }
}

function branchView() {
  const p = ui.pick;
  const sel = h(
    "select",
    { class: "rp-input", id: "rp-branch", "data-k": "rp-branch", disabled: p.loading || ui.busy || null },
    ...p.rows.map((b) => h("option", { value: b, selected: b === p.selected || null, text: b })),
  );
  sel.addEventListener("change", () => (p.selected = sel.value));
  const go = h("button", {
    class: "btn btn-primary",
    type: "submit",
    "data-act": "rp-attach",
    disabled: p.loading || ui.busy,
    text: ui.busy ? t("rp.attaching") : t("rp.attach"),
  });
  return [
    h(
      "form",
      {
        class: "rp-form",
        onsubmit: (e) => {
          e.preventDefault();
          attach(p.repo, sel.value || p.selected);
        },
      },
      h("p", { class: "rp-card" },
        h("span", { class: "rf-opt-icon", "aria-hidden": "true" }, git()),
        h("span", { class: "rf-opt-text" }, h("b", { class: "rp-name", text: p.repo.full_name }),
          p.repo.description && h("span", { class: "rf-opt-hint", text: p.repo.description }))),
      h("label", { class: "rp-label", for: "rp-branch" }, icon("branch"), h("span", { text: t("rp.branch") })),
      sel,
      p.loading && h("p", { class: "rpk-note", role: "status", text: t("rp.branch.loading") }),
      ui.busy && h("p", { class: "rpk-note", role: "status", text: t("rp.attaching") }),
      h("div", { class: "rpk-actions" },
        h("button", { class: "btn btn-quiet", type: "button", text: t("rp.back"), disabled: ui.busy || null, onclick: () => ((ui.view = "list"), render(), focusFirst(true)) }),
        go),
    ),
  ];
}

function attach(repo, branch) {
  selectProject("/api/code/github/attach", { sealed: github()?.sealed || "", repo: repo.full_name, branch });
}

function newProject() {
  const n = D.nextProjectNumber(mine());
  selectProject("/api/code/project/new", { name: lang() === "en" ? `New project ${n}` : `Nouveau projet ${n}`, files: D.newProjectFiles(lang(), n) });
}

async function selectProject(path, data) {
  if (ui.busy || (ui.view === "branch" && ui.pick?.loading)) return;
  const conv = state.conv, mode = where(), version = accountVersion;
  ui.busy = true;
  render();
  const view = ui.menu.firstElementChild;
  try {
    const st = await api(path, data);
    ui.busy = false;
    if (version !== accountVersion || mode !== where()) return;
    const project = D.fromState(st, mode);
    if (conv === state.conv && view.isConnected && !ui.menu.hidden) {
      setRepo(project);
      close();
    } else {
      if (project) saveRegistry(D.registryAdd(registry(), project));
      if (!ui.menu.hidden) render();
    }
  } catch (e) {
    ui.busy = false;
    if (version !== accountVersion || mode !== where()) return;
    if (githubLost(e) && data.sealed && data.sealed === github()?.sealed) {
      ui.connection = null;
      ui.gh = { lost: true, error: t("rp.gh.lost") };
      ui.view = "list";
    }
    if (!ui.menu.hidden) render();
    toast(t("rp.error", { why: e.message }), "error");
  }
}

function onKey(e) {
  const items = [...ui.menu.querySelectorAll("button:enabled, .rp-input:enabled, a")];
  const i = items.indexOf(document.activeElement);
  if (e.key === "Escape") {
    e.preventDefault();
    e.stopPropagation();
    if (ui.view !== "list" && !ui.busy) {
      ui.view = "list";
      render();
      return focusFirst(true);
    }
    close();
  } else if ((e.key === "ArrowDown" || e.key === "ArrowUp") && !(document.activeElement?.tagName === "SELECT")) {
    e.preventDefault();
    const j = i < 0 ? 0 : (i + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
    items[j]?.focus();
  }
}

// hooks: {headers(), onChange(conv)}
export function mountRepoPicker(slot, hooks = {}) {
  if (!slot) return;
  const button = h("button", {
    id: "rp-button",
    class: "rf-pill rp-pill",
    type: "button",
    "aria-haspopup": "dialog",
    "aria-expanded": "false",
    "aria-controls": "rp-menu",
    hidden: true,
  });
  const menu = h("div", { id: "rp-menu", class: "rf-menu rp-menu", role: "dialog", "aria-labelledby": "rp-menu-title", tabindex: "-1", hidden: true });
  const scrim = h("div", { class: "rf-scrim", hidden: true, onclick: () => close(false) });
  menu.addEventListener("keydown", onKey);
  button.addEventListener("mousedown", (e) => e.preventDefault());
  button.addEventListener("click", (e) => (menu.hidden ? open(e.detail === 0) : close()));
  slot.replaceWith(button);
  button.after(scrim, menu);
  ui = { button, menu, scrim, live: null, hooks, view: "list", gh: { repos: null, loading: false, error: "" }, pick: null, busy: false, unlocked: false, query: "" };
  updateRepoPicker();
  const reset = () => { if (!menu.hidden && !ui.busy && (ui.connection || ui.access)) close(); };
  document.addEventListener("bird:connectors", reset);
  window.addEventListener("storage", e => {
    if (["bird.connectors", "bird.github.connected"].includes(e.key)) reset();
  });
  try {
    if (sessionStorage.getItem("bird.repo.reopen") === "1") {
      sessionStorage.removeItem("bird.repo.reopen");
      setTimeout(() => !button.hidden && open(false), 300);
    }
  } catch {
    /* storage off */
  }
}

export function updateRepoPicker() {
  if (!ui) return;
  const shown = D.pickerShown(state.health);
  ui.button.hidden = !shown;
  if (!shown) return close(false);
  const conv = state.conv;
  if (conv && conv.repo === undefined && !D.locked(conv)) {
    const prefs = scoped() ? {repo:sessionChats.get("repo-choice")} : state.prefs;
    conv.repo = prefs.repo ? D.initialRepo(conv, prefs, mine()) : null;
    if (conv.repo) verify(conv.repo);
  }
  const r = D.cleanRepo(conv?.repo);
  const name = D.chipName(r);
  const sig = `${r?.id || ""}|${name}|${r?.branch || ""}|${lang()}|${D.locked(conv)}`;
  ui.button.classList.toggle("is-on", !!r);
  ui.button.classList.toggle("is-locked", D.locked(conv));
  if (ui.sig !== sig) {
    ui.sig = sig;
    const label = !r
      ? t("rp.button.none")
      : t(D.locked(conv) ? "rp.button.locked" : "rp.button.on", { name: r.full || r.name, branch: r.branch });
    ui.button.setAttribute("aria-label", label);
    ui.button.title = label;
    ui.button.replaceChildren(icon("branch", "rp-icon"), name && h("span", { class: "rp-pill-name", text: name }));
  }
  if (!ui.menu.hidden && ui.conv !== conv) close(false);
  if (!ui.menu.hidden && ui.lang !== lang()) render();
}
