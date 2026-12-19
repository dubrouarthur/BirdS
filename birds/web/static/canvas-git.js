// Project files, history and GitHub publishing. Treat repository strings as untrusted text.
import { announce, b64ToBytes, button, download, h, icon, state, t, toast } from "./core.js";
import { dialogShell } from "./conversation.js";
import { githubAccess, startGithub } from "./github-access.js";
import * as gd from "./canvas-git-data.js";
import { missingWebFiles, nameLang } from "./canvas-code.js";
import { STRINGS } from "./i18n.js";
import { sheet } from "./lazy.js";

for (const [lang, strings] of Object.entries(gd.GIT_STRINGS)) Object.assign(STRINGS[lang], strings);

sheet("canvas-git.css");

const MAX_UPLOAD = 3 * 1024 * 1024;
const lang = () => (state.prefs?.lang === "en" ? "en" : "fr");
const empty = a => ({ aid: a?.aid, ref: a?.project, sub: "files", diff: null, st: null, loading: false, lost: false, error: "" });
let ui = empty();

async function api(ctx, path, body, { raw = false } = {}) {
  const r = await fetch(path, {
    method: "POST",
    headers: { ...ctx.headers(), "Content-Type": "application/json" },
    body: JSON.stringify({ lang: lang(), ...body }),
  });
  if (!r.ok) {
    let detail = {};
    try {
      detail = (await r.json()).detail || {};
    } catch {
      /* not JSON */
    }
    const err = new Error(detail.message || `HTTP ${r.status}`);
    err.code = detail.code || `http_${r.status}`;
    err.status = r.status;
    err.detail = detail;
    throw err;
  }
  return raw ? r : r.json();
}

function remember(ctx, st, auto = false) {
  const top = st.log?.[0];
  ctx.a.project = {
    id: st.project,
    head: st.head,
    branch: st.branch,
    name: st.name,
    ...(top?.sha === st.head ? { last: { sha: top.sha, subject: String(top.subject || "").slice(0, 160) } } : {}),
    ...(auto || (ctx.a.project?.auto && ctx.a.project.id === st.project) ? { auto: true } : {}),
  };
  ui = { ...empty(ctx.a), st, ...(ui.aid === ctx.a.aid ? {sub:ui.sub, diff:ui.diff} : {}) };
  ctx.save();
  import("./repo-picker.js").then((m) => m.rememberRepo(st)).catch(() => {});
}

// Automatic first commits fail silently.
export async function create(ctx, { auto = false } = {}) {
  const files = ctx.files().map((f) => ({ path: f.name, text: f.text }));
  try {
    const st = await api(ctx, "/api/code/project/new", { name: ctx.doc().title || "", files });
    remember(ctx, st, auto);
    if (auto) announce(t("git.auto.made", { branch: st.branch || "main" }));
    else toast(t("git.created"));
    ctx.render();
    return st;
  } catch (e) {
    if (!auto) toast(t("git.error", { why: e.message }), "error");
    return null;
  }
}

// Restore as a new commit. The canvas already has the files.
export async function restoreTo(ctx, sha) {
  const p = ctx.a.project;
  if (!p?.id || !/^[0-9a-f]{40}$/.test(String(sha || ""))) return null;
  try {
    const got = await api(ctx, "/api/code/project/restore", { project: p.id, rev: sha });
    if (ctx.a.project !== p) return got;
    remember(ctx, got.state);
    announce(t("git.restored", { sha: sha.slice(0, 7) }));
    if (ui.aid === ctx.a.aid) ctx.render();
    return got;
  } catch (e) {
    if (e.status === 404 && ctx.a.project === p) ui = { ...empty(ctx.a), lost: true };
    else toast(t("git.commit.failed", { why: e.message }), "error");
    return null;
  }
}

// Commit the current version if changed.
export async function sync(ctx, words = "", source = "bird", only = null) {
  const p = ctx.a.project;
  if (!p?.id) return null;
  const want = only ? new Set(only) : null;
  const files = ctx.files().filter((f) => !want || want.has(f.name)).map((f) => ({ path: f.name, text: f.text }));
  if (!files.length) return null;
  try {
    const got = await api(ctx, "/api/code/project/commit", { project: p.id, files, words, source });
    if (got.state && ctx.a.project === p && got.state.project === p.id) {
      remember(ctx, got.state);
      if (got.commit) announce(t("git.committed", { subject: got.commit.subject }));
      ctx.saved();
    }
    return got;
  } catch (e) {
    if (e.status === 404 && ctx.a.project === p) ui = { ...empty(ctx.a), lost: true };
    else toast(t("git.commit.failed", { why: e.message }), "error");
    return null;
  }
}

// Refresh open files after tool edits.
export async function refresh(ctx) {
  const p = ctx.a.project;
  const current = gd.refreshGuard(ctx);
  if (!p?.id || !current()) return;
  try {
    const st = await api(ctx, "/api/code/project/state", { project: p.id });
    if (!current() || st.project !== p.id) return;
    if (st.head !== p.head || needsAssets(ctx, st)) await reloadOpen(ctx, st, "git.committed", current);
    else remember(ctx, st);
    ctx.render();
  } catch (e) {
    if (current() && e.status === 404) ui = { ...empty(ctx.a), lost: true };
  }
}

// A checkout always uses the same revision for the source and its raster assets.
async function readFiles(ctx, st, paths) {
  const media = paths.some(p => /\.(?:html?|css|js|mjs)$/i.test(p));
  const got = await api(ctx, "/api/code/project/files", { project: st.project, paths, rev: st.head, media });
  if (got.mediaWarnings?.length) toast(t("git.images.omitted"));
  return { ...got, files: got.files.filter(f => paths.includes(f.path)) };
}

const sources = got => got.files.filter(f => typeof f.text === "string").map(f => ({ name: f.path, text: f.text }));

// Never fetch arbitrary siblings. Only CSS and scripts linked by the HTML, present as regular files
// in this revision of the project and within the canvas limits (birds/canvas/code.py).
function linkedAssets(files, st, open) {
  const missing = missingWebFiles(files);
  if (!missing.length || open.length >= 16) return [];
  const known = new Map(st.files.map(f => [f.path.toLowerCase(), f]));
  const paths = [];
  let left = 160000 - files.reduce((total, f) => total + f.text.length, 0);
  for (const name of missing) {
    const f = known.get(name);
    if (!f || f.kind !== "file" || open.includes(f.path) || f.path.length > 160 ||
        /(^|\/)\.|^(?:node_modules|tests?|__tests__|dist|build)\//.test(name) ||
        !Number.isInteger(f.size) || f.size < 0 || f.size > Math.min(60000, left)) continue;
    paths.push(f.path);
    left -= f.size;
    if (open.length + paths.length === 16) break;
  }
  return paths;
}

function needsAssets(ctx, st) {
  if (!st.head || !ctx.a.versions.at(-1)?.bird) return false;
  const files = ctx.files();
  return linkedAssets(files, st, files.map(f => f.name)).length > 0;
}

export async function recoverMedia(ctx, rev) {
  const doc = ctx.doc();
  const project = ctx.a.project.id;
  const got = await readFiles(ctx, { project, head: rev }, ctx.files().map(f => f.name));
  if (ctx.doc() === doc && ctx.a.project?.id === project && got.media?.length)
    ctx.setFiles([], "", { media: got.media, repair: true });
}

async function reloadOpen(ctx, st, label, current) {
  const doc = ctx.doc();
  const sameCommit = current && st.head && st.head === ctx.a.project.head;
  const open = ctx.files().map((f) => f.name);
  const known = new Set(st.files.map((f) => f.path));
  const paths = open.filter((p) => known.has(p));
  let got = paths.length && await readFiles(ctx, st, paths);
  if (got && current?.()) {
    // Resolve links from the newly read HTML, never from a previous version where a file may still exist.
    const incoming = sources(got).map(f => ({ ...f, lang: nameLang(f.name) }));
    const linked = linkedAssets(incoming, st, open);
    if (linked.length) got = await readFiles(ctx, st, [...paths, ...linked]);
  }
  if (current) {
    if (!current()) return;
    remember(ctx, st);
  } else if (ctx.doc() !== doc || ctx.a.project?.head !== st.head) return;
  if (!got) return;
  const files = sources(got);
  // An old stylesheet left in a page would still be inlined by the preview, even after its removal in Git.
  const removed = current && ctx.a.versions.at(-1)?.bird && files.some(f => nameLang(f.name) === "html")
    ? open.filter(p => !known.has(p) && /\.(?:css|m?js)$/i.test(p)) : [];
  const same = !removed.length && files.every((f) => ctx.files().find((x) => x.name === f.name)?.text === f.text);
  const complete = !!sameCommit && ctx.a.versions.at(-1)?.bird && files.length > open.length &&
    ctx.files().every(f => files.some(x => x.name === f.name && x.text === f.text));
  if (files.length && (!same || got.media))
    ctx.setFiles(files, t(label, { subject: st.log?.[0]?.subject || "" }).slice(0, 80), { media: got.media, same, removed, complete });
}

// Project tab.
export function pane(ctx) {
  const a = ctx.a;
  if (!a.project?.id) return emptyState(ctx);
  if (ui.aid !== a.aid || ui.ref !== a.project) ui = empty(a);
  if (ui.lost) return lostState(ctx);
  if (ui.error) return h("div", { class:"cg cg-empty" },
    h("p", { class:"cg-empty-text", role:"status", text:t("git.read.failed") }),
    h("button", {type:"button", class:"btn btn-outline", text:t("git.read.retry"),
      onclick:() => { ui.error = ""; ctx.render(); }}));
  if (!ui.st && !ui.loading) load(ctx);
  if (!ui.st) return h("div", { class: "cg cg-loading", role: "status" }, h("span", { class: "cg-spin", "aria-hidden": "true" }), t("git.loading"));
  return projectView(ctx, ui.st);
}

async function load(ctx) {
  const slot = ui, p = slot.ref, valid = gd.refreshGuard(ctx);
  const active = () => ui === slot && ctx.a.project === p && ctx.inProject();
  slot.loading = true;
  try {
    const st = await api(ctx, "/api/code/project/state", { project:p.id });
    if (!active()) return;
    if (st?.project !== p.id) slot.error = true;
    else if (st.head === p.head && !needsAssets(ctx, st)) slot.st = st;
    else if (valid()) await reloadOpen(ctx, st, "git.committed", () => active() && valid());
  } catch (e) {
    if (active() && e.status === 404 && valid()) slot.lost = true;
  } finally {
    slot.loading = false;
    if (active() && !slot.st && !slot.lost) slot.error = true;
    if (ctx.inProject()) ctx.render();
  }
}

function emptyState(ctx) {
  return h(
    "div",
    { class: "cg cg-empty" },
    h("span", { class: "cg-empty-icon", "aria-hidden": "true" }, icon("code")),
    h("h3", { class: "cg-empty-title", text: t("git.empty.title") }),
    h("p", { class: "cg-empty-text", text: t("git.empty.text") }),
    h(
      "div",
      { class: "cg-empty-acts" },
      h("button", { type: "button", class: "btn btn-primary", "data-k": "git-create", text: t("git.empty.create"), onclick: () => create(ctx) }),
      h("button", { type: "button", class: "btn btn-outline", "data-k": "git-import", text: t("git.import"), onclick: () => openImport(ctx) }),
    ),
  );
}

function lostState(ctx) {
  return h(
    "div",
    { class: "cg cg-empty" },
    h("p", { class: "cg-empty-text", role: "status", text: t("git.lost") }),
    h(
      "div",
      { class: "cg-empty-acts" },
      h("button", {
        type: "button",
        class: "btn btn-primary",
        "data-k": "git-recreate",
        text: t("git.lost.recreate"),
        onclick: () => {
          ctx.a.project = null;
          ui.lost = false;
          create(ctx);
        },
      }),
      h("button", { type: "button", class: "btn btn-outline", text: t("git.import"), onclick: () => openImport(ctx) }),
    ),
  );
}

function projectView(ctx, st) {
  const nFiles = st.files.length;
  const nLog = st.log.length;
  const seg = (id, label, n) =>
    h(
      "button",
      {
        type: "button",
        role: "tab",
        id: `cg-tab-${id}`,
        class: "cg-seg-btn",
        "aria-selected": String(ui.sub === id && !ui.diff),
        "aria-controls": "cg-body",
        "data-k": `git-${id}`,
        tabindex: ui.sub === id ? "0" : "-1",
        onclick: () => {
          ui.sub = id;
          ui.diff = null;
          ctx.render();
          ctx.focus(`[data-k="git-${id}"]`);
        },
        onkeydown: (e) => {
          if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
          ui.sub = ui.sub === "files" ? "history" : "files";
          ui.diff = null;
          ctx.render();
          ctx.focus(`[data-k="git-${ui.sub}"]`);
        },
      },
      h("span", { text: label }),
      h("span", { class: "cg-count", text: String(n) }),
    );
  const notes = [];
  if (st.github?.url)
    notes.push(h("p", { class: "cg-note cg-note-gh" }, icon("check"), h("span", { text: `${t("git.gh.published")} · ` }), h("a", { href: st.github.url, target: "_blank", rel: "noopener noreferrer", text: `${st.github.full_name} (${st.github.branch})` })));
  if (!st.persistent) notes.push(h("p", { class: "cg-note", text: t("git.temp") }));
  return h(
    "div",
    { class: "cg" },
    bar(ctx, st),
    h("div", { class: "cg-seg", role: "tablist", "aria-label": t("git.tab") }, seg("files", t("git.files"), nFiles), seg("history", t("git.history"), nLog)),
    ...notes,
    h(
      "div",
      { class: "cg-body", id: "cg-body", role: "tabpanel", "aria-labelledby": `cg-tab-${ui.sub}` },
      ui.diff ? diffView(ctx, st, ui.diff) : ui.sub === "history" ? historyView(ctx, st) : treeView(ctx, st),
    ),
  );
}

function bar(ctx, st) {
  const select = h(
    "select",
    {
      class: "cg-branch",
      "aria-label": t("git.branch.label"),
      "data-k": "git-branch",
      onchange: async (e) => {
        try {
          const got = await api(ctx, "/api/code/project/branch", { project: st.project, name: e.target.value, switch: true });
          remember(ctx, got);
          await reloadOpen(ctx, got, "git.branch.switched");
          announce(t("git.branch.switched", { name: got.branch }));
          ctx.render();
        } catch (err) {
          toast(t("git.error", { why: err.message }), "error");
        }
      },
    },
    st.branches.map((b) => h("option", { value: b.name, selected: b.current, text: b.name })),
  );
  const pop = h(
    "div",
    { class: "cv-pop cv-menu cg-menu", role: "menu", "aria-label": t("git.more"), hidden: true },
    menuItem("git-new-branch", "plus", t("git.branch.new"), () => newBranch(ctx, st)),
    menuItem("git-zip", "download", t("git.export.zip"), () => exportAs(ctx, st, "zip")),
    menuItem("git-bundle", "download", t("git.export.bundle"), () => exportAs(ctx, st, "bundle")),
    menuItem("git-import-2", "upload", t("git.import"), () => openImport(ctx)),
  );
  const more = button(
    "btn-quiet btn-icon",
    "more",
    t("git.more"),
    (e) => {
      const on = pop.hidden;
      pop.hidden = !on;
      e.currentTarget.setAttribute("aria-expanded", String(on));
      if (on) pop.querySelector("button")?.focus();
    },
    { "aria-haspopup": "menu", "aria-expanded": "false", "data-k": "git-more" },
  );
  pop.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      e.stopPropagation();
      pop.hidden = true;
      more.setAttribute("aria-expanded", "false");
      more.focus();
    }
  });
  return h(
    "div",
    { class: "cg-bar" },
    h("span", { class: "cg-branch-wrap" }, icon("branch"), select),
    h("span", { class: "cg-spacer" }),
    h("button", { type: "button", class: "btn btn-small btn-primary cg-publish", "data-k": "git-publish", onclick: () => openPublish(ctx) }, icon("upload"), h("span", { text: t("git.publish") })),
    h("span", { class: "cv-menu-wrap" }, more, pop),
  );
}

function menuItem(k, ic, label, fn) {
  return h(
    "button",
    {
      type: "button",
      role: "menuitem",
      class: "cv-menu-item",
      "data-k": k,
      onclick: (e) => {
        e.currentTarget.closest(".cv-pop").hidden = true;
        fn();
      },
    },
    icon(ic),
    h("span", { text: label }),
  );
}

async function newBranch(ctx, st) {
  const dialog = dialogShell("cg-dialog", t("git.branch.new"));
  const input = h("input", { class: "cg-input", type: "text", maxlength: "100", value: gd.branchFor(st.log?.[0]?.subject || ""), "aria-label": t("git.branch.name"), autocomplete: "off", spellcheck: "false" });
  const go = h("button", { type: "submit", class: "btn btn-primary", text: t("git.branch.new") });
  const form = h(
    "form",
    {
      onsubmit: async (e) => {
        e.preventDefault();
        try {
          const got = await api(ctx, "/api/code/project/branch", { project: st.project, name: input.value.trim(), switch: true });
          remember(ctx, got);
          dialog.close();
          toast(t("git.branch.made", { name: got.branch }));
          ctx.render();
        } catch (err) {
          errorLine(form, err.message);
        }
      },
    },
    h("label", { class: "cg-label" }, h("span", { text: t("git.branch.name") }), input),
    h("div", { class: "cx-dialog-acts" }, h("button", { type: "button", class: "btn btn-outline", text: t("git.imp.cancel"), onclick: () => dialog.close() }), go),
  );
  dialog.append(h("h2", { class: "cx-dialog-title", text: t("git.branch.new") }), form);
  show(dialog, input);
}

async function exportAs(ctx, st, format) {
  try {
    const r = await api(ctx, "/api/code/project/export", { project: st.project, format }, { raw: true });
    const blob = await r.blob();
    const name = /filename="([^"]+)"/.exec(r.headers.get("content-disposition") || "")?.[1] || `project.${format}`;
    download(name, blob.type, blob);
  } catch (e) {
    toast(t("git.error", { why: e.message }), "error");
  }
}

// ---- files

function treeView(ctx, st) {
  const tree = gd.buildTree(st.files);
  const inEditor = new Set(ctx.files().map((f) => f.name));
  const fileRow = (f) =>
    h(
      "li",
      { class: "cg-file" },
      f.kind === "file"
        ? h(
            "button",
            {
              type: "button",
              class: `cg-file-btn${inEditor.has(f.path) ? " is-open" : ""}`,
              "data-k": `git-file-${f.path}`,
              "aria-label": t("git.open", { path: f.path }),
              onclick: () => openFile(ctx, st, f.path),
            },
            h("span", { class: `cv-file-dot lang-${langOf(f.path)}`, "aria-hidden": "true" }),
            h("span", { class: "cg-file-name", text: f.name }),
            inEditor.has(f.path) && h("span", { class: "cg-tag", text: t("git.in.editor") }),
            h("span", { class: "cg-size", text: size(f.size) }),
          )
        : h("span", { class: "cg-file-btn is-static" }, h("span", { class: "cg-file-name", text: f.name }), h("span", { class: "cg-tag", text: t(f.kind === "submodule" ? "git.submodule" : "git.link") })),
    );
  const dirNode = (d, depth) =>
    h(
      "li",
      { class: "cg-dir" },
      h(
        "details",
        { open: depth < 1 },
        h("summary", { class: "cg-dir-name" }, icon("folder"), h("span", { text: d.name }), h("span", { class: "cg-size", text: String(gd.countFiles(d)) })),
        list(d, depth + 1),
      ),
    );
  const list = (node, depth) => h("ul", { class: "cg-tree", role: depth ? null : "list" }, node.dirs.map((d) => dirNode(d, depth)), node.files.map(fileRow));
  return h(
    "div",
    { class: "cg-files" },
    st.shallow && h("p", { class: "cg-note", text: t("git.shallow") }),
    list(tree, 0),
  );
}

const langOf = (path) => {
  const ext = String(path).split(".").pop().toLowerCase();
  return { html: "html", css: "css", js: "js", mjs: "js", ts: "ts", py: "python", json: "json", md: "markdown", svg: "svg", sh: "bash", yml: "yaml", yaml: "yaml", sql: "sql" }[ext] || "text";
};

function size(n) {
  if (n == null) return "";
  if (n < 1024) return `${n} o`.replace(" o", lang() === "en" ? " B" : " o");
  return `${(n / 1024).toFixed(n < 10240 ? 1 : 0)} ${lang() === "en" ? "kB" : "ko"}`;
}

async function openFile(ctx, st, path) {
  const open = ctx.files();
  if (open.some((f) => f.name === path)) return ctx.showFile(path);
  if (open.length >= 8) return toast(t("git.open.full"));
  try {
    const doc = ctx.doc();
    const got = await readFiles(ctx, st, [path]);
    if (ctx.doc() !== doc || ctx.a.project?.head !== st.head) return;
    const f = got.files[0];
    if (typeof f?.text !== "string") return toast(t(f?.why === "large" ? "git.open.large" : "git.open.binary", { path }));
    ctx.setFiles([{ name: path, text: f.text }], t("git.opened", { path }).slice(0, 80), { show: path, media: got.media });
    announce(t("git.opened", { path }));
  } catch (e) {
    toast(t("git.error", { why: e.message }), "error");
  }
}

// ---- history

function historyView(ctx, st) {
  return h(
    "ol",
    { class: "cg-log", "aria-label": t("git.history") },
    st.log.map((c, i) =>
      h(
        "li",
        { class: "cg-commit" },
        h(
          "button",
          {
            type: "button",
            class: "cg-commit-btn",
            "data-k": `git-commit-${c.short}`,
            onclick: () => {
              ui.diff = c.sha;
              ctx.render();
              ctx.focus(".cg-diff-head h3");
            },
          },
          h("span", { class: `cg-avatar cg-src-${gd.sourceOf(c)}`, "aria-hidden": "true", text: gd.sourceOf(c) === "you" ? "V" : gd.sourceOf(c) === "import" ? "↓" : "B" }),
          h(
            "span",
            { class: "cg-commit-main" },
            h("span", { class: "cg-commit-subject", text: c.subject }),
            h(
              "span",
              { class: "cg-commit-meta" },
              h("span", { text: t(`git.src.${gd.sourceOf(c)}`) }),
              h("span", { "aria-hidden": "true", text: " · " }),
              h("code", { text: c.short }),
              h("span", { "aria-hidden": "true", text: " · " }),
              h("time", { datetime: new Date(c.time * 1000).toISOString(), text: gd.ago(c.time, Date.now() / 1000, lang()) }),
            ),
          ),
          i === 0 && h("span", { class: "cg-tag cg-tag-head", text: t("git.current") }),
        ),
      ),
    ),
  );
}

let diffCache = new Map();

function diffView(ctx, st, sha) {
  const box = h("div", { class: "cg-diff" });
  const c = st.log.find((x) => x.sha === sha);
  const isHead = st.head === sha;
  const head = h(
    "div",
    { class: "cg-diff-head" },
    button("btn-quiet btn-icon btn-small", "back", t("git.diff.back"), () => {
      ui.diff = null;
      ctx.render();
      ctx.focus(`[data-k="git-commit-${c?.short || ""}"]`);
    }, { "data-k": "git-back" }),
    h("div", { class: "cg-diff-title" }, h("h3", { tabindex: "-1", text: c?.subject || sha.slice(0, 7) }), h("p", { class: "cg-commit-meta" }, h("span", { text: t(`git.src.${gd.sourceOf(c)}`) }), h("span", { text: " · " }), h("code", { text: sha.slice(0, 7) }), c?.source === "model" ? h("span", { text: ` · ${t("git.msg.model")}` }) : c?.source === "fallback" ? h("span", { text: ` · ${t("git.msg.fallback")}` }) : null)),
    !isHead &&
      h("button", {
        type: "button",
        class: "btn btn-small btn-outline",
        "data-k": "git-restore",
        text: t("git.restore"),
        onclick: () => restore(ctx, st, sha),
      }),
  );
  box.append(head);
  if (c?.body) box.append(h("p", { class: "cg-body-text", text: c.body }));
  const body = h("div", { class: "cg-diff-files", "aria-live": "polite" });
  box.append(body);
  const paint = (d) => {
    body.replaceChildren();
    if (!d.changes.length) return body.append(h("p", { class: "cg-note", text: t("git.diff.none") }));
    const sum = gd.sums(d.changes);
    body.append(h("p", { class: "cg-sum" }, h("span", { text: t(d.changes.length === 1 ? "git.n.files.one" : "git.n.files", { n: d.changes.length }) }), h("span", { class: "cg-plus", text: ` +${sum.plus}` }), h("span", { class: "cg-minus", text: ` −${sum.minus}` })));
    const parsed = new Map(gd.parseDiff(d.patch).map((f) => [f.path, f]));
    for (const ch of d.changes) {
      const f = parsed.get(ch.path);
      body.append(
        h(
          "details",
          { class: "cg-diff-file", open: d.changes.length <= 4 },
          h("summary", null, h("span", { class: `cg-status cg-status-${ch.status}`, text: ch.status === "added" ? "A" : ch.status === "removed" ? "D" : "M", "aria-hidden": "true" }), h("span", { class: "cg-diff-path", text: ch.path }), h("span", { class: "cg-plus", text: `+${ch.plus}` }), h("span", { class: "cg-minus", text: `−${ch.minus}` })),
          ch.binary || f?.binary
            ? h("p", { class: "cg-note", text: t("git.diff.binary") })
            : h(
                "div",
                { class: "cg-lines", tabindex: "0", role: "group", "aria-label": ch.path },
                (f?.lines || []).map((ln) =>
                  h(
                    "div",
                    { class: `cg-line cg-${ln.kind}` },
                    h("span", { class: "cg-ln", "aria-hidden": "true", text: ln.kind === "hunk" || ln.kind === "note" ? "" : String(ln.kind === "add" ? ln.b : ln.a) }),
                    h("span", { class: "cg-mark", "aria-hidden": "true", text: ln.kind === "add" ? "+" : ln.kind === "del" ? "−" : "" }),
                    ln.kind === "add" || ln.kind === "del" ? h("span", { class: "sr-only", text: `${t(ln.kind === "add" ? "git.diff.add" : "git.diff.del")} : ` }) : null,
                    h("code", { text: ln.text || " " }),
                  ),
                ),
              ),
        ),
      );
    }
    if (d.cut) body.append(h("p", { class: "cg-note", text: t("git.diff.cut") }));
  };
  const key = `${st.project}:${sha}`;
  if (diffCache.has(key)) paint(diffCache.get(key));
  else {
    body.append(h("p", { class: "cg-note", role: "status", text: t("git.loading") }));
    api(ctx, "/api/code/project/diff", { project: st.project, rev: sha })
      .then((d) => {
        if (diffCache.size > 30) diffCache = new Map();
        diffCache.set(key, d);
        paint(d);
      })
      .catch((e) => body.replaceChildren(h("p", { class: "cg-note", role: "alert", text: t("git.error", { why: e.message }) })));
  }
  return box;
}

async function restore(ctx, st, sha) {
  try {
    const got = await api(ctx, "/api/code/project/restore", { project: st.project, rev: sha });
    remember(ctx, got.state);
    await reloadOpen(ctx, got.state, "git.restored");
    ui.diff = null;
    ui.sub = "history";
    toast(t("git.restored", { sha: sha.slice(0, 7) }));
    ctx.render();
    ctx.focus('[data-k="git-history"]');
  } catch (e) {
    toast(t("git.error", { why: e.message }), "error");
  }
}

function show(dialog, focus) {
  dialog.returnTo = document.activeElement;
  document.body.append(dialog);
  dialog.showModal();
  focus?.focus();
}

function errorLine(form, text) {
  let p = form.querySelector(".cg-error");
  if (!p) {
    p = h("p", { class: "cg-error", role: "alert" });
    form.querySelector(".cx-dialog-acts")?.before(p);
  }
  p.textContent = text;
}

// Import a URL or archive into a new canvas.
export function openImport(ctx) {
  const dialog = dialogShell("cg-dialog", t("git.imp.title"));
  const url = h("input", { class: "cg-input", type: "url", inputmode: "url", placeholder: t("git.imp.url.ph"), autocomplete: "off", spellcheck: "false", "data-k": "imp-url", "aria-describedby": "cg-imp-note" });
  const branch = h("input", { class: "cg-input", type: "text", autocomplete: "off", spellcheck: "false", maxlength: "100", "data-k": "imp-branch" });
  const file = h("input", { type: "file", accept: ".zip,.bundle,application/zip", class: "sr-only", id: "cg-imp-file", "data-k": "imp-file" });
  const fileName = h("span", { class: "cg-file-chosen" });
  file.addEventListener("change", () => {
    fileName.textContent = file.files?.[0]?.name || "";
    if (file.files?.[0]) url.value = "";
  });
  const go = h("button", { type: "submit", class: "btn btn-primary", "data-k": "imp-go", text: t("git.imp.go") });
  const form = h(
    "form",
    {
      class: "cg-form",
      onsubmit: async (e) => {
        e.preventDefault();
        const f = file.files?.[0];
        const u = url.value.trim();
        if (!f && !u) return errorLine(form, t("git.imp.need"));
        if (f && f.size > MAX_UPLOAD) return errorLine(form, t("git.imp.toolarge"));
        go.disabled = true;
        go.textContent = t("git.imp.working");
        try {
          let body;
          if (f) {
            const bytes = new Uint8Array(await f.arrayBuffer());
            let bin = "";
            for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
            body = { kind: f.name.toLowerCase().endsWith(".bundle") ? "bundle" : "zip", name: f.name.replace(/\.(zip|bundle)$/i, ""), content: btoa(bin) };
          } else body = { kind: "url", url: u, branch: branch.value.trim() || null };
          const st = await api(ctx, "/api/code/project/import", body);
          await opened(ctx, st);
          dialog.close();
        } catch (err) {
          errorLine(form, err.message);
          go.disabled = false;
          go.textContent = t("git.imp.go");
        }
      },
    },
    h("label", { class: "cg-label" }, h("span", { text: t("git.imp.url") }), url),
    h("label", { class: "cg-label" }, h("span", { text: t("git.imp.branch") }), branch),
    h("div", { class: "cg-label" }, h("span", { text: t("git.imp.file") }), h("span", { class: "cg-file-row" }, h("label", { class: "btn btn-outline btn-small", for: "cg-imp-file", text: t("git.imp.file.btn") }), file, fileName)),
    h("p", { class: "cg-note", id: "cg-imp-note", text: t("git.imp.note") }),
    h("div", { class: "cx-dialog-acts" }, h("button", { type: "button", class: "btn btn-outline", text: t("git.imp.cancel"), onclick: () => dialog.close() }), go),
  );
  dialog.append(h("header", { class: "cx-dialog-head" }, h("h2", { class: "cx-dialog-title", text: t("git.imp.title") })), form);
  show(dialog, url);
}

export async function opened(ctx, st, current) {
  const paths = gd.firstFiles(st.files);
  const got = paths.length ? await readFiles(ctx, st, paths) : { files: [] };
  if (current && !current()) return;
  let files = sources(got);
  if (current && !files.length) return false;
  if (!files.length) files = [{ name: "README.md", text: `# ${st.name}\n` }];
  ui = empty();
  ctx.newProject(st, files, got.media);
  if (current) return;
  const bits = [t("git.imp.done", { name: st.name, n: st.files.length })];
  if (st.skipped?.length) bits.push(t("git.imp.skipped", { n: st.skipped.length }));
  if (st.submodules?.length) bits.push(t("git.imp.submodules", { list: st.submodules.slice(0, 3).join(", ") }));
  if (st.lfs?.length) bits.push(t("git.imp.lfs", { list: st.lfs.slice(0, 3).join(", ") }));
  toast(bits.join(" "));
}

// ---- « Publier sur GitHub »

export async function openPublish(ctx) {
  const st = ui.st;
  if (!st) return;
  const dialog = dialogShell("cg-dialog cg-pub", t("git.pub.title"));
  const content = h("div", { class: "cg-pub-body" });
  dialog.append(
    h("header", { class: "cx-dialog-head" }, h("h2", { class: "cx-dialog-title cg-pub-title" }, icon("upload"), h("span", { text: t("git.pub.title") })), button("btn-quiet btn-icon btn-small cx-dialog-x", "cross", t("git.imp.cancel"), () => dialog.close())),
    content,
  );
  show(dialog, null);
  // Authorization opens in another tab. The signal only triggers a fresh identity check.
  // Never reuse a previous confirmation or publish on return, even after an expired session.
  function connected(e) {
    if (e.key === "bird.github.connected" && e.newValue && dialog.open) check();
  }
  const stop = () => window.removeEventListener("storage", connected);
  dialog.addEventListener("close", stop, { once: true });
  function prompt(reason) {
    if (!dialog.open) return;
    const signIn = reason === "help" || reason === "lost" || reason === "waiting";
    const go = h("button", {
      type: "button", class: "btn btn-primary cg-oauth", "data-k": "gh-oauth", text: t("git.pub.connect.oauth"),
      onclick: () => {
        window.addEventListener("storage", connected);
        try {
          startGithub("publish");
          prompt("waiting");
        } catch {
          prompt("failed");
        }
      },
    });
    const retry = h("button", {
      type: "button", class: signIn ? "btn btn-outline" : "btn btn-primary", "data-k": "gh-retry",
      text: t("git.pub.retry"), onclick: check,
    });
    content.replaceChildren(h("div", { class: "cg-form" },
      h("p", { class: "cg-note", role: reason === "help" || reason === "waiting" ? "status" : "alert", text: t(`git.pub.connect.${reason}`) }),
      signIn && go, reason !== "help" && retry,
    ));
    (signIn && reason !== "waiting" ? go : retry).focus();
  }
  async function check() {
    stop();
    content.replaceChildren(h("p", { class: "cg-note", role: "status", text: t("git.pub.connect.checking") }));
    let oauth = false;
    try {
      const access = await githubAccess(ctx.headers());
      if (!dialog.open) return;
      oauth = access.oauth;
      if (!access.connection) return prompt(oauth ? "help" : "off");
      const { sealed } = access.connection;
      const { login } = await api(ctx, "/api/code/github/connect", { sealed });
      if (!login) return prompt("failed");
      if (dialog.open) targetStep(ctx, st, content, { login, sealed, reconnect: () => prompt(oauth ? "lost" : "off") });
    } catch (e) {
      prompt(oauth && e.status === 401 ? "lost" : "failed");
    }
  }
  await check();
}

function targetStep(ctx, st, content, me) {
  const en = lang() === "en";
  const label = (text, control, cls = "cg-label") => h("label", { class: cls }, text, control);
  const input = (key, value, type = "text") => h("input", {
    class: "cg-input", type, value, required: type !== "search", "data-k": "gh-" + key, maxlength: 100, autocomplete: "off", spellcheck: "false",
  });
  const radio = v => label(h("input", { type: "radio", name: "cg-mode", checked: existing === (v === "existing"),
    "data-k": "gh-mode-" + v, onchange: () => showMode(v === "existing") }), v === "new" ? t("git.pub.new") : t("git.pub.existing"), "cg-radio");
  let existing = !!st.github, timer, request = 0, review = 0, focusResults;
  let selected = st.github?.full_name || "";
  const name = input("name", gd.repoName(st.name));
  name.maxLength = 90;
  const priv = h("input", { type: "checkbox", checked: true, "data-k": "gh-private" });
  const search = input("search", selected.slice(0, 100), "search");
  const repos = h("select", { class: "cg-input", "data-k": "gh-repo" });
  const branch = input("branch", st.github?.branch || gd.branchFor(st.log?.[0]?.subject || ""));
  const pr = h("input", { type: "checkbox", checked: true, "data-k": "gh-pr" });
  const base = input("base", "");
  const status = h("p", { class: "cg-note", role: "status" });
  const retry = h("button", { type: "button", class: "btn btn-outline", text: t("git.pub.retry"), onclick: () => { load(); search.focus(); } });
  const go = h("button", { type: "submit", class: "btn btn-primary", "data-k": "gh-check", text: t("git.pub.check") });
  const fields = h("div", { class: "cg-form" });
  const form = h("form", { onsubmit: prepare, oninput: sync },
    h("p", { class: "cg-gh-who", text: t("git.pub.as", { login: me.login }) }),
    h("fieldset", { class: "cg-modes" }, h("legend", { class: "sr-only", text: t("git.pub.title") }), radio("new"), radio("existing")),
    fields, h("div", { class: "cx-dialog-acts" }, go));
  const open = () => form.closest("dialog")?.open;
  function sync() {
    review++;
    form.querySelector(".cg-error")?.remove();
    base.disabled = !repos.value;
    go.disabled = existing && !repos.value;
  }
  function showMode(value) {
    existing = value;
    fields.replaceChildren(...(existing ? [
      label(en ? "Search by name or owner/repository" : "Rechercher par nom ou propriétaire/dépôt", search),
      label(t("git.pub.repo"), repos), status, retry,
      label(en ? "Branch to publish" : "Branche à publier", branch),
      label(pr, en ? "Open a pull request" : "Ouvrir une pull request", "cg-check"),
      label(en ? "Base branch" : "Branche cible", base),
    ] : [label(t("git.pub.name"), name), label(priv, t("git.pub.private"), "cg-check")]));
    if (existing && !repos.value) load();
    sync();
  }
  // A custom base belongs only to the repository where it was entered.
  function choose() {
    const repo = repos.value;
    if (repo && (repo !== selected || !base.value)) base.value = repos.selectedOptions[0].dataset.base;
    if (repo) selected = repo;
    sync();
  }
  repos.onchange = choose;
  search.oninput = () => load(300);
  search.onkeydown = e => {
    if (e.key !== "Enter" || e.isComposing) return;
    e.preventDefault();
    if (!repos.disabled) return repos.focus();
    if (timer) load();
    focusResults = request;
  };
  function load(delay = 0) {
    clearTimeout(timer);
    const id = ++request;
    const current = () => existing && open() && id === request;
    repos.replaceChildren();
    repos.disabled = retry.hidden = true;
    status.textContent = t("git.pub.repo.loading");
    sync();
    timer = setTimeout(async () => {
      timer = null;
      if (!current()) return;
      const query = search.value.trim();
      try {
        const got = await api(ctx, "/api/code/github/repos", { sealed: me.sealed, query });
        if (!current()) return;
        if (got.login && got.login !== me.login) return me.reconnect();
        const list = got.repos;
        const exact = query.includes("/");
        const want = exact ? query : selected;
        repos.replaceChildren(...list.map(r => h("option", { value: r.full_name, "data-base": r.default_branch,
          selected: r.full_name.toLowerCase() === want.toLowerCase(), text: r.full_name + (r.private ? " 🔒" : "") })));
        if (list.length && (exact || (selected && list.length > 1)) && !repos.querySelector("[selected]"))
          repos.prepend(h("option", { value: "", selected: true, text: en ? "Choose a repository" : "Choisir un dépôt" }));
        repos.disabled = !list.length;
        status.textContent = list.length === 30 ? (en ? "First 30 results" : "30 premiers résultats")
          : list.length ? (en ? "Repositories found" : "Dépôts trouvés") + " · " + list.length
          : en ? "No repositories found." : "Aucun dépôt trouvé.";
        if (focusResults === id && document.activeElement === search) repos.focus();
        choose();
      } catch (e) {
        if (!current()) return;
        if (e.status === 401) return me.reconnect();
        status.textContent = t("git.pub.connect.failed");
        retry.hidden = false;
      }
    }, delay);
  }
  function edit() {
    content.replaceChildren(form);
    sync();
    (existing ? search : name).focus();
  }
  async function prepare(e) {
    e.preventDefault();
    if (go.disabled) return;
    const want = existing ? { mode: "existing", repo: repos.value, branch: branch.value.trim(), base: base.value.trim(), pr: pr.checked }
      : { mode: "new", repo: name.value.trim(), private: priv.checked };
    if (want.pr && want.branch === want.base) {
      errorLine(form, en ? "Choose different branches for the pull request." : "Choisissez deux branches différentes pour la pull request.");
      return base.focus();
    }
    const id = ++review;
    go.disabled = true;
    try {
      const card = await api(ctx, "/api/code/github/prepare", { project: st.project, sealed: me.sealed, ...want });
      if (!open() || id !== review) return;
      if (card.login && card.login !== me.login) return me.reconnect();
      cardStep(ctx, st, content, me, want, card, edit);
    } catch (err) {
      if (!open() || id !== review) return;
      if (err.status === 401) return me.reconnect();
      errorLine(form, err.detail?.message || t("git.pub.connect.failed"));
      go.disabled = false;
    }
  }
  showMode(existing);
  edit();
}

function cardStep(ctx, st, content, me, want, card, edit) {
  const tg = card.target;
  const ticks = [];
  const tickBox = (kind, label) => {
    const box = h("input", { type: "checkbox", "data-k": `gh-ack-${kind}`, onchange: () => (publish.disabled = !ticks.every((b) => b.checked)) });
    ticks.push(box);
    return h("label", { class: "cg-check cg-ack" }, box, h("span", { text: label }));
  };
  const warnList = (items) => h("ul", { class: "cg-warn-list" }, items.slice(0, 8).map((x) => h("li", null, h("code", { text: x.path }), h("span", { text: ` — ${t(`git.pub.why.${x.why}`)}` }))));
  const rows = [
    [t("git.pub.card.repo"), `${card.full_name}${tg.mode === "new" ? ` (${t("git.pub.card.new", { vis: t(tg.private ? "git.pub.vis.private" : "git.pub.vis.public") })})` : ""}`],
    [t("git.pub.card.branch"), tg.branch + (card.refs ? " · " + (card.refs.branch?.slice(0,7) || t("git.branch.new")) : "")],
    [t("git.pub.card.msg"), card.message],
    [t("git.pub.card.files"), `${t(card.count === 1 ? "git.n.files.one" : "git.n.files", { n: card.count })} · ${size(card.bytes)}`],
  ];
  if (tg.pr) rows.push([t("git.pub.card.pr"), t("git.pub.card.pr.to", { base: tg.base })]);
  else if (tg.mode === "existing") rows.push([lang() === "en" ? "Base branch" : "Branche de base", tg.base]);
  const sum = gd.sums(card.last_changes);
  const publish = h("button", { type: "button", class: "btn btn-primary", "data-k": "gh-publish", text: t("git.pub.go"), disabled: card.ack.length > 0 });
  const status = h("p", { class: "cg-note", role: "status" });
  const back = h("button", { type: "button", class: "btn btn-outline", "data-k": "gh-back", text: t("git.pub.back"), onclick: edit });
  publish.addEventListener("click", async () => {
    if (publish.disabled || ticks.some((box) => !box.checked)) return;
    for (const control of [publish, back, ...ticks]) control.disabled = true;
    status.textContent = t("git.pub.working");
    const ack = [];
    if (card.ack.includes("secrets")) ack.push("secrets");
    if (card.ack.includes("executables")) ack.push("executables");
    try {
      const got = await api(ctx, "/api/code/github/publish", { project: st.project, sealed: me.sealed, ...want, confirm: card.confirm, ack });
      doneStep(ctx, content, got);
      load(ctx);
    } catch (err) {
      if (err.status === 401) return me.reconnect();
      const expired = err.code === "confirm_stale" || err.code === "confirm_invalid";
      status.textContent = expired ? t("git.pub.expired") : err.detail?.message || t("git.pub.connect.failed");
      status.setAttribute("role", "alert");
      back.disabled = false;
      if (!expired) for (const control of [publish, ...ticks]) control.disabled = false;
    }
  });
  content.replaceChildren(
    h(
      "section",
      { class: "cg-card", "aria-labelledby": "cg-card-title" },
      h("h3", { id: "cg-card-title", class: "cg-card-title", text: t("git.pub.card") }),
      h("dl", { class: "cg-kv" }, rows.flatMap(([k, v]) => [h("dt", { text: k }), h("dd", { text: v })])),
      h("p", { class: "cg-sum", text: t("git.pub.card.changes", { n: card.last_changes.length, plus: sum.plus, minus: sum.minus }) }),
      h("details", { class: "cg-card-files" }, h("summary", { text: t("git.pub.card.files") }), h("ul", null, card.files.map((p) => h("li", null, h("code", { text: p }))))),
      card.report.secrets.length > 0 && h("div", { class: "cg-warn", role: "group", "aria-label": t("git.pub.secrets") }, h("p", { class: "cg-warn-title" }, icon("alert"), h("span", { text: t("git.pub.secrets") })), warnList(card.report.secrets), tickBox("secrets", t("git.pub.secrets.ack"))),
      card.report.executables.length > 0 && h("div", { class: "cg-warn", role: "group", "aria-label": t("git.pub.execs") }, h("p", { class: "cg-warn-title" }, icon("alert"), h("span", { text: t("git.pub.execs") })), warnList(card.report.executables), tickBox("executables", t("git.pub.execs.ack"))),
      card.report.binary.length > 0 && h("p", { class: "cg-note", text: t("git.pub.binary", { list: card.report.binary.slice(0, 4).join(", ") }) }),
      h("p", { class: "cg-note", text: t("git.pub.removed") }),
      h("p", { class: "cg-source" }, icon("shield"), h("span", { text: t("git.pub.source") })),
    ),
    status,
    h("div", { class: "cx-dialog-acts" }, back, publish),
  );
  (ticks[0] || publish).focus();
}

function doneStep(ctx, content, got) {
  const links = [h("a", { class: "btn btn-primary", href: got.url, target: "_blank", rel: "noopener noreferrer", "data-k": "gh-open", text: t("git.pub.open") })];
  if (got.pr?.url) links.push(h("a", { class: "btn btn-outline", href: got.pr.url, target: "_blank", rel: "noopener noreferrer", "data-k": "gh-pr-open", text: t("git.pub.pr.open") }));
  const parts = [h("p", { class: "cg-done", role: "status" }, icon("check"), h("span", { text: t("git.pub.done", { repo: got.full_name, branch: got.branch }) }))];
  if (got.pr_unconfirmed) {
    parts.push(h("p", { class: "cg-note", role: "alert", text: t("git.pub.pr.uncertain") }));
    links.push(h("a", { class: "btn btn-outline", href: got.compare, target: "_blank", rel: "noopener noreferrer", text: t("git.pub.compare") }));
  }
  if (got.skipped_binary?.length)
    parts.push(h("p", { class: "cg-note", text: t("git.pub.binary", { list: got.skipped_binary.slice(0, 4).join(", ") }) }));
  parts.push(h("div", { class: "cx-dialog-acts" }, ...links));
  content.replaceChildren(...parts); // (replaceChildren writes a null as the word « null »)
  announce(t("git.pub.done", { repo: got.full_name, branch: got.branch }));
  links[0].focus();
}

// Reset for another conversation.
export function reset() {
  ui = empty();
  diffCache = new Map();
}

export const _bytes = b64ToBytes; // kept for symmetry with canvas-code (download of a project's file)
