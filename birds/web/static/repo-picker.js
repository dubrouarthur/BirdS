// Choose a code project for this conversation. GitHub credentials stay sealed.
import { activeMode, announce, h, icon, savePrefs, state, store, t, toast } from "./core.js";
import { STRINGS } from "./i18n.js";
import * as D from "./repo-picker-data.js";

for (const [lang, strings] of Object.entries(D.RP_STRINGS)) Object.assign(STRINGS[lang], strings);

(function sheet() {
  if (typeof document === "undefined") return;
  const href = new URL("./repo-picker.css", import.meta.url).href;
  if (!document.querySelector(`link[href="${href}"]`))
    document.head.append(Object.assign(document.createElement("link"), { rel: "stylesheet", href }));
})();

const GH_KEY = "bird.github"; // shared with the code canvas (canvas-git.js): the sealed value only
const GH_ICON =
  '<path d="M10 2.800a7.200 7.200 0 0 0-2.300 14c.400.100.500-.200.500-.400v-1.300c-2 .400-2.400-.900-2.400-.900-.300-.800-.800-1.100-.800-1.100-.700-.400 0-.400 0-.400.700.100 1.100.700 1.100.700.600 1.100 1.700.800 2.100.600.100-.500.300-.800.500-1-1.600-.200-3.300-.800-3.300-3.500 0-.800.300-1.400.700-1.900-.100-.200-.300-.900.100-1.900 0 0 .600-.200 2 .700a6.900 6.900 0 0 1 3.600 0c1.400-.900 2-.700 2-.700.400 1 .200 1.700.100 1.900.500.500.700 1.100.700 1.900 0 2.700-1.700 3.300-3.300 3.500.300.200.500.700.500 1.300v2c0 .200.100.500.500.400A7.200 7.200 0 0 0 10 2.800z"/>';
function git() {
  const logo = icon("branch", "rp-gh");
  logo.innerHTML = GH_ICON;
  return logo;
}

let ui;
const checked = new Set(); // projects asked about once per page (« is it still on the server? »)
const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const registry = () => D.cleanRegistry(store.json(D.REG_KEY, []));
// Bird local mode sends /api/* to the person's computer (local.js): its projects are its own, listed apart
const where = () => (activeMode() === "local" ? "local" : "web");
const mine = () => D.visibleRepos(registry(), where());
const saveRegistry = (list) => store.set(D.REG_KEY, JSON.stringify(list));
const github = () => D.githubOf(store.get(GH_KEY));

/** A project the code canvas made or imported joins the recent list (canvas-git.js calls it). */
export function rememberRepo(st) {
  const e = D.fromState(st, where());
  if (e) saveRegistry(D.registryAdd(registry(), e));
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

// ------------------------------------------------------------------ the conversation's choice

function setRepo(entry, { quiet = false } = {}) {
  const conv = state.conv;
  if (!conv) return;
  const clean = entry ? D.cleanRepo(entry) : null;
  conv.repo = clean;
  // the next new conversation starts with the same choice (« Aucun dépôt » included)
  state.prefs.repo = clean ? { id: clean.id } : "";
  savePrefs();
  if (clean) saveRegistry(D.registryAdd(registry(), clean));
  ui.unlocked = false;
  ui.hooks.onChange?.(conv);
  if (!quiet) announce(clean ? t("rp.chosen", { name: D.chipName(clean) }) : t("rp.cleared"));
  updateRepoPicker();
}

/** A remembered project the server no longer has (temporary storage, 30 days unused): out of every list. */
async function verify(entry) {
  if (!entry || checked.has(entry.id) || !state.online) return;
  checked.add(entry.id);
  try {
    await api("/api/code/project/state", { project: entry.id });
  } catch (e) {
    if (e.status !== 404) return; // the server busy or offline: kept, asked again on the next page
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

// ------------------------------------------------------------------ menu

function close(focusButton = true) {
  if (!ui || ui.menu.hidden) return;
  clearTimeout(ui.timer);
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
  if (ui.gh.key !== github()?.sealed || ui.gh.query) ui.gh = {};
  render();
  place();
  ui.menu.hidden = false;
  ui.menu.scrollTop = 0;
  ui.button.setAttribute("aria-expanded", "true");
  document.addEventListener("pointerdown", outside, true);
  focusFirst(byKeyboard);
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
    : ui.view === "branch" ? branchView() : tokenView();
  ui.menu.replaceChildren(head, ...body, ui.live);
  ui.menu.scrollTop = 0;
  ui.lang = lang();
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
      store.set(GH_KEY, JSON.stringify({ sealed: gh.sealed, login: got.login }));
      const button = ui.menu.querySelector(".rp-hub");
      if (button) {
        button.setAttribute("aria-label", t("rp.gh.as", got));
        button.querySelector(".rp-name").textContent = "@" + got.login;
      }
    }
  } catch (e) {
    if (ui.gh !== request || gh.sealed !== github()?.sealed) return;
    if (e.status === 401 && where() === "web") store.set(GH_KEY, null);
    ui.gh = { repos: null, loading: false, error: e.status === 401 ? t("rp.gh.lost") : t("rp.error", { why: e.message }) };
  }
  if (ui.view === "list" && !ui.menu.hidden) {
    if (!github()) { render(); focusFirst(true); }
    else drawRepos();
  }
}

async function connectGithub(e) {
  const button = e.currentTarget;
  let oauth = false;
  try {
    oauth = !!(await (await fetch("/api/code/github/config", { headers: ui.hooks.headers?.() || {} })).json()).oauth;
  } catch {
    /* no OAuth app here: the token */
  }
  if (!button.isConnected || ui.menu.hidden) return;
  if (oauth) {
    try {
      sessionStorage.setItem("bird.github.back", location.href);
      sessionStorage.setItem("bird.repo.reopen", "1"); // the menu opens again on the way back
    } catch {
      /* storage off: back to the home page */
    }
    location.assign("/api/code/github/oauth/start");
    return;
  }
  ui.view = "token";
  render();
  focusFirst(true);
}

function tokenView() {
  const input = h("input", {
    class: "rp-input",
    type: "password",
    autocomplete: "off",
    spellcheck: "false",
    id: "rp-token",
    "aria-describedby": "rp-token-help",
    "data-k": "rp-token",
  });
  const go = async (e) => {
    e.preventDefault();
    if (ui.busy) return;
    if (!input.value.trim()) return input.focus();
    ui.busy = true;
    try {
      const me = await api("/api/code/github/connect", { token: input.value.trim() });
      store.set(GH_KEY, JSON.stringify({ sealed: me.sealed, login: me.login }));
      ui.view = "list";
      ui.gh = {};
      ui.busy = false;
      render();
      focusFirst(true);
    } catch (err) {
      toast(t("rp.error", { why: err.message }), "error");
      input.setAttribute("aria-invalid", "true");
    } finally {
      ui.busy = false;
      input.value = "";
    }
  };
  return [
    h(
      "form",
      { class: "rp-form", onsubmit: go },
      h("label", { class: "rp-label", for: "rp-token", text: t("rp.gh.token") }),
      input,
      h("p", { class: "rpk-note", id: "rp-token-help" }, `${t("rp.gh.token.help")} `,
        h("a", { href: "https://github.com/settings/personal-access-tokens/new", target: "_blank", rel: "noopener noreferrer", text: t("rp.gh.token.link") })),
      h("div", { class: "rpk-actions" },
        h("button", { class: "btn btn-quiet", type: "button", text: t("rp.back"), onclick: () => ((ui.view = "list"), render(), focusFirst(true)) }),
        h("button", { class: "btn btn-primary", type: "submit", text: t("rp.gh.token.go") })),
    ),
  ];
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
  const conv = state.conv, mode = where();
  ui.busy = true;
  render();
  const view = ui.menu.firstElementChild;
  try {
    const st = await api(path, data);
    ui.busy = false;
    const project = D.fromState(st, mode);
    if (conv === state.conv && mode === where() && view.isConnected && !ui.menu.hidden) {
      setRepo(project);
      close();
    } else {
      if (project) saveRegistry(D.registryAdd(registry(), project));
      if (!ui.menu.hidden) render();
    }
  } catch (e) {
    ui.busy = false;
    if (e.status === 401 && data.sealed && data.sealed === github()?.sealed && mode === "web") store.set(GH_KEY, null);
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

// ------------------------------------------------------------------ the button

/** Wires the git button into the composer row in place of ``slot``. hooks: {headers(), onChange(conv)}. */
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
  // back from GitHub's sign-in, started from this menu: it opens again, the repositories listed
  try {
    if (sessionStorage.getItem("bird.repo.reopen") === "1" && github()) {
      sessionStorage.removeItem("bird.repo.reopen");
      setTimeout(() => !button.hidden && open(false), 300);
    }
  } catch {
    /* storage off */
  }
}

/** The button shows the conversation's repository; a new conversation starts with the last choice. */
export function updateRepoPicker() {
  if (!ui) return;
  const shown = D.pickerShown(state.health);
  ui.button.hidden = !shown;
  if (!shown) return close(false);
  const conv = state.conv;
  if (conv && conv.repo === undefined && !D.locked(conv)) {
    conv.repo = D.initialRepo(conv, state.prefs, mine());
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
