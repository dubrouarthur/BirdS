// « Connecter un dépôt »: a small git button in the composer row, always visible (outside the secure mode), with the
// repository's name once one is attached. Before the first message it opens a short menu: « Aucun dépôt », the
// recent repositories, « Nouveau projet », and the person's GitHub repositories (« Connecter GitHub » first when
// needed) with a branch picker. After the first message the repository stays as it is unless the person asks for
// « Changer de dépôt ». The menu reuses the Mode Réflexion menu's look (reflexion.css .rf-menu / .rf-opt); a phone
// gets a bottom sheet. Everything listed comes from this browser's own list or the server's answers, set as text.
// Logic: repo-picker-data.js.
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
const BRANCH_ICON =
  '<circle cx="6" cy="4.800" r="1.800"/><circle cx="6" cy="15.200" r="1.800"/><circle cx="14" cy="6.600" r="1.800"/><path d="M6 6.600v6.800M14 8.400c0 3.200-3.400 3.600-7 5.300"/>';
const GH_ICON =
  '<path d="M10 2.800a7.200 7.200 0 0 0-2.300 14c.400.100.500-.200.500-.400v-1.300c-2 .400-2.400-.900-2.400-.900-.300-.800-.800-1.100-.800-1.100-.700-.400 0-.400 0-.400.700.100 1.100.700 1.100.700.600 1.100 1.700.800 2.100.600.100-.500.300-.800.500-1-1.600-.200-3.300-.800-3.300-3.500 0-.800.300-1.400.700-1.900-.100-.200-.300-.900.100-1.900 0 0 .600-.200 2 .700a6.900 6.900 0 0 1 3.600 0c1.400-.900 2-.700 2-.700.400 1 .200 1.700.100 1.900.500.500.700 1.100.700 1.900 0 2.700-1.700 3.300-3.300 3.500.300.200.500.700.500 1.300v2c0 .200.100.500.500.400A7.200 7.200 0 0 0 10 2.800z"/>';
const svg = (paths, cls = "") => {
  const wrap = document.createElement("span");
  wrap.innerHTML = `<svg class="icon ${cls}" viewBox="0 0 20 20" aria-hidden="true" focusable="false">${paths}</svg>`;
  return wrap.firstChild;
};

let ui = null; // {button, menu, scrim, live, hooks, view, gh, pick, busy, unlocked, query, timer}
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
  ui.scrim.hidden = !phone;
}

function open(byKeyboard = true) {
  ui.view = "list";
  ui.unlocked = false;
  render();
  place();
  ui.menu.hidden = false;
  ui.button.setAttribute("aria-expanded", "true");
  document.addEventListener("pointerdown", outside, true);
  focusFirst(byKeyboard);
  if (github() && state.online && !ui.gh.repos && !ui.gh.loading) loadRepos();
}

function focusFirst(byKeyboard) {
  const on =
    ui.menu.querySelector('.rf-opt[aria-checked="true"]') ||
    ui.menu.querySelector(".rp-search, .rf-opt, .rp-input, .btn");
  if (byKeyboard) on?.focus();
  else ui.menu.focus({ preventScroll: true });
}

function row({ id, name, hint, on = false, iconEl, onclick, extra, attrs = {} }) {
  return h(
    "button",
    {
      class: `rf-opt rp-opt${on ? " is-on" : ""}`,
      type: "button",
      role: "menuitemradio",
      tabindex: "-1",
      "aria-checked": String(on),
      "aria-describedby": hint ? `rp-h-${id}` : null,
      onclick,
      ...attrs,
    },
    h("span", { class: "rf-opt-icon", "aria-hidden": "true" }, iconEl),
    h(
      "span",
      { class: "rf-opt-text" },
      h("span", { class: "rf-opt-name" }, h("b", { class: "rp-name", text: name }), extra),
      hint && h("span", { class: "rf-opt-hint rp-hint", id: `rp-h-${id}`, text: hint }),
    ),
    h("span", { class: "rf-opt-check", "aria-hidden": "true" }, icon("check")),
  );
}

const section = (label, id) => h("p", { class: "rp-section", id, text: label });

function render() {
  const conv = state.conv;
  const now = D.cleanRepo(conv?.repo);
  const lockedNow = D.locked(conv) && !ui.unlocked;
  ui.live = h("p", { class: "sr-only", "aria-live": "polite" });
  const head = [
    h("p", { class: "rf-menu-title rp-title", id: "rp-menu-title", text: t("rp.title") }),
  ];
  let body;
  if (lockedNow) body = lockedView(now);
  else if (ui.view === "branch") body = branchView();
  else if (ui.view === "token") body = tokenView();
  else body = listView(now);
  ui.menu.replaceChildren(...head, ...body, ui.live);
  ui.lang = lang();
}

function lockedView(now) {
  const card = now
    ? h(
        "div",
        { class: "rp-card" },
        h("span", { class: "rf-opt-icon", "aria-hidden": "true" }, now.full ? svg(GH_ICON, "rp-gh") : svg(BRANCH_ICON)),
        h(
          "span",
          { class: "rf-opt-text" },
          h("b", { class: "rp-name", text: now.full || now.name }),
          h("span", { class: "rf-opt-hint", text: `${now.full ? "GitHub" : t("rp.bird")} · ${t("rp.branch").toLowerCase()} ${now.branch}` }),
          now.full &&
            h("a", { class: "rp-link", href: `https://github.com/${now.full}/tree/${encodeURIComponent(now.branch)}`, target: "_blank", rel: "noopener noreferrer", text: `github.com/${now.full}` }),
        ),
      )
    : h("p", { class: "rpk-note", text: t("rp.none.hint") });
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
  const recent = mine();
  if (now && !recent.some((r) => r.id === now.id)) recent.unshift(now);
  const rows = [
    row({
      id: "none",
      name: t("rp.none"),
      hint: t("rp.none.hint"),
      on: !now,
      iconEl: icon("ban"),
      attrs: { "data-repo": "" },
      onclick: () => {
        setRepo(null);
        close();
      },
    }),
  ];
  if (recent.length) {
    rows.push(section(t("rp.recent"), "rp-recent"));
    for (const r of recent.slice(0, 6)) {
      rows.push(
        row({
          id: r.id.slice(3, 11),
          name: r.full ? r.full.split("/")[1] : r.name,
          hint: D.repoLine(r, t),
          on: now?.id === r.id,
          iconEl: r.full ? svg(GH_ICON, "rp-gh") : svg(BRANCH_ICON),
          attrs: { "data-repo": r.id },
          onclick: () => {
            setRepo(r);
            close();
          },
        }),
      );
    }
  }
  rows.push(
    h("div", { class: "rf-sep", role: "separator" }),
    row({
      id: "new",
      name: t("rp.new"),
      hint: t("rp.new.hint"),
      iconEl: icon("plus"),
      attrs: { "data-act": "rp-new", role: "menuitem", "aria-checked": null, disabled: ui.busy || !state.online || null },
      onclick: newProject,
    }),
  );
  const gh = github();
  const ghPart = [h("div", { class: "rf-sep", role: "separator" }), section(t("rp.github"), "rp-gh-title")];
  if (!state.online) ghPart.push(h("p", { class: "rpk-note", text: t("rp.gh.offline") }));
  else if (!gh)
    ghPart.push(
      row({
        id: "ghc",
        name: t("rp.gh.connect"),
        hint: t("rp.gh.connect.hint"),
        iconEl: svg(GH_ICON, "rp-gh"),
        attrs: { "data-act": "rp-gh-connect", role: "menuitem", "aria-checked": null },
        onclick: connectGithub,
      }),
    );
  else ghPart.push(...githubList(gh));
  return [
    h("p", { class: "rp-lead", text: t("rp.lead") }),
    h("div", { class: "rf-list rp-list", role: "menu", "aria-labelledby": "rp-menu-title" }, ...rows, ...ghPart),
  ];
}

function githubList(gh) {
  const out = [];
  if (gh.login) out.push(h("p", { class: "rpk-note", text: t("rp.gh.as", { login: gh.login }) }));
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
      // what is typed narrows the list here; « owner/name » of someone else's repository asks GitHub
      if (search.value.includes("/")) loadRepos(search.value);
      else drawRepos();
    }, 250);
  });
  out.push(h("div", { class: "rp-search-row" }, icon("search"), search));
  out.push(h("div", { class: "rp-gh-rows", id: "rp-gh-rows" }));
  queueMicrotask(drawRepos);
  return out;
}

function drawRepos() {
  const box = ui?.menu.querySelector("#rp-gh-rows");
  if (!box) return;
  const g = ui.gh;
  if (g.loading && !g.repos) return box.replaceChildren(h("p", { class: "rpk-note", role: "status", text: t("rp.gh.loading") }));
  if (g.error) return box.replaceChildren(h("p", { class: "rpk-note rp-err", role: "alert", text: g.error }));
  const list = D.filterRepos(g.repos, ui.query).slice(0, 8);
  if (!list.length) return box.replaceChildren(h("p", { class: "rpk-note", text: t("rp.gh.empty") }));
  box.replaceChildren(
    ...list.map((r) =>
      row({
        id: `g${r.full_name.replace(/[^A-Za-z0-9]/g, "").slice(0, 20)}`,
        name: r.full_name,
        hint: r.description || r.default_branch,
        iconEl: svg(GH_ICON, "rp-gh"),
        extra: r.private && h("span", { class: "rp-badge", text: t("rp.private") }),
        attrs: { "data-gh": r.full_name, role: "menuitem", "aria-checked": null },
        onclick: () => pickBranch(r),
      }),
    ),
  );
}

async function loadRepos(query = "") {
  const gh = github();
  if (!gh) return;
  ui.gh = { ...ui.gh, loading: true, error: "" };
  drawRepos();
  try {
    const got = await api("/api/code/github/repos", { sealed: gh.sealed, query });
    ui.gh = { repos: got.repos || [], loading: false, error: "" };
    if (got.login && got.login !== gh.login) store.set(GH_KEY, JSON.stringify({ sealed: gh.sealed, login: got.login }));
  } catch (e) {
    // the sealed value no longer opens on this server: connect again (Bird local cannot open the hosted one: kept)
    if (e.status === 401 && where() === "web") store.set(GH_KEY, null);
    ui.gh = { repos: null, loading: false, error: e.status === 401 ? t("rp.gh.lost") : t("rp.error", { why: e.message }) };
  }
  if (ui.view === "list" && !ui.menu.hidden) {
    if (!github()) render();
    else drawRepos();
  }
}

async function connectGithub() {
  let oauth = false;
  try {
    oauth = !!(await (await fetch("/api/code/github/config", { headers: ui.hooks.headers?.() || {} })).json()).oauth;
  } catch {
    /* no OAuth app here: the token */
  }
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
    if (!input.value.trim()) return input.focus();
    ui.busy = true;
    try {
      const me = await api("/api/code/github/connect", { token: input.value.trim() });
      store.set(GH_KEY, JSON.stringify({ sealed: me.sealed, login: me.login }));
      ui.view = "list";
      ui.gh = { repos: null, loading: false, error: "" };
      render();
      loadRepos();
    } catch (err) {
      if (ui.live) ui.live.textContent = t("rp.error", { why: err.message });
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
    disabled: ui.busy || null,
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
        h("span", { class: "rf-opt-icon", "aria-hidden": "true" }, svg(GH_ICON, "rp-gh")),
        h("span", { class: "rf-opt-text" }, h("b", { class: "rp-name", text: p.repo.full_name }),
          p.repo.description && h("span", { class: "rf-opt-hint", text: p.repo.description }))),
      h("label", { class: "rp-label", for: "rp-branch" }, svg(BRANCH_ICON), h("span", { text: t("rp.branch") })),
      sel,
      p.loading && h("p", { class: "rpk-note", role: "status", text: t("rp.branch.loading") }),
      ui.busy && h("p", { class: "rpk-note", role: "status", text: t("rp.attaching") }),
      h("div", { class: "rpk-actions" },
        h("button", { class: "btn btn-quiet", type: "button", text: t("rp.back"), disabled: ui.busy || null, onclick: () => ((ui.view = "list"), render(), focusFirst(true)) }),
        go),
    ),
  ];
}

async function attach(repo, branch) {
  if (ui.busy) return;
  ui.busy = true;
  render();
  try {
    const st = await api("/api/code/github/attach", { sealed: github()?.sealed || "", repo: repo.full_name, branch });
    ui.busy = false;
    setRepo(D.fromState(st, where()));
    close();
  } catch (e) {
    ui.busy = false;
    if (e.status === 401 && where() === "web") store.set(GH_KEY, null);
    render();
    if (ui.live) ui.live.textContent = t("rp.error", { why: e.message });
    toast(t("rp.error", { why: e.message }), "error");
  }
}

async function newProject() {
  if (ui.busy) return;
  ui.busy = true;
  const n = D.nextProjectNumber(mine());
  try {
    const st = await api("/api/code/project/new", { name: lang() === "en" ? `New project ${n}` : `Nouveau projet ${n}`, files: D.newProjectFiles(lang(), n) });
    ui.busy = false;
    setRepo(D.fromState(st, where()));
    close();
  } catch (e) {
    ui.busy = false;
    toast(t("rp.error", { why: e.message }), "error");
  }
}

function onKey(e) {
  const items = [...ui.menu.querySelectorAll(".rf-opt:not([disabled]), .rp-input, .rpk-actions .btn, .rp-link")];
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
    ui.button.replaceChildren(svg(BRANCH_ICON, "rp-icon"), name && h("span", { class: "rp-pill-name", text: name }));
  }
  if (!ui.menu.hidden && ui.lang !== lang()) render();
}
