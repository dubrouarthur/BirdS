// Project UI and optional sync. See docs/PROJECTS.md and projects-data.js.

import { $, announce, button, fmtDate, h, icon, state, store, t, toast } from "./core.js";
import { STRINGS } from "./i18n.js";
import { docCard, readDocument } from "./attach.js";
import { confirmDialog } from "./conversation.js";
import * as kept from "./keep.js";
import * as D from "./projects-data.js";
import { PROJECT_STRINGS } from "./projects-i18n.js";
import * as wsp from "./workspace.js";
import { accountHistory } from "./chat-memory.js";

for (const [lang, strings] of Object.entries(PROJECT_STRINGS)) Object.assign(STRINGS[lang], strings);

let hooks = {};
export const setProjectHooks = (value) => (hooks = value || {});

let list = D.readProjects(store.get(D.KEY));
let openId = ""; // the project whose page is shown
const drafts = new Map(); // in memory only, never shared with a chat or the account
const contents = new Map(); // project id -> Map(file name -> {content, encoding}): what this device holds
const sync = { timer: 0, pushing: false, pulling: null, again: false, told: new Set() };
const OPEN_KEY = "bird.projects.open";
const KEEP = (id) => `project:${id}`;

const owner = () => state.wsOwner || "";
const mine = p => !!p && (p.own ? p.own === owner() && (!accountHistory || p.device || wsp.syncing()) : !accountHistory || !owner());
export const liveProjects = () => D.live(list, owner()).filter(mine);
export const projectById = (id) => {
  const p = D.find(list, id);
  return mine(p) ? p : null;
};
export const knownIds = () => new Set(liveProjects().map((p) => p.id));
export const pageId = () => openId;

function save(next = list, quiet = false) {
  if (!store.set(D.KEY, JSON.stringify(next))) {
    if (!quiet) toast(t("prj.write.failed"), "error");
    return false;
  }
  list = next;
  return true;
}
/** After an import (backup.js wrote the list): read it again; its text files move to IndexedDB; while syncing, the
 * imported projects join the account only after the person's yes. */
export function reload() {
  drafts.clear();
  list = D.readProjects(store.get(D.KEY));
  contents.clear();
  changed(false);
  moveLegacy().then(() => wsp.askAdoption());
}

/** Redraw after saving. A remote refresh needs no push. */
function changed(write = true) {
  hooks.renderSidebar?.();
  if (state.view === "project") renderPage();
  syncTop();
  if (write && wsp.syncing()) schedulePush(1500);
}

// a conversation and its project

export function reconcile(conv) {
  if (!conv?.id) return conv;
  const entry = state.convs.find((c) => c.id === conv.id);
  if (entry) {
    if (D.isId(entry.project)) conv.project = entry.project;
    else delete conv.project;
  }
  return conv;
}

export function moveConv(convId, projectId) {
  const entry = state.convs.find((c) => c.id === convId);
  const title = entry?.title || state.conv?.title || t("side.untitled");
  const p = projectId ? projectById(projectId) : null;
  if (entry) state.convs = D.moveConv(state.convs, convId, p ? p.id : "");
  if (state.conv?.id === convId) {
    if (p) state.conv.project = p.id;
    else delete state.conv.project;
  }
  const raw = store.json(`bird.conv.${convId}`, null);
  if (raw && typeof raw === "object") {
    if (p) raw.project = p.id;
    else delete raw.project;
    store.set(`bird.conv.${convId}`, JSON.stringify(raw));
  }
  hooks.saveIndex?.();
  wsp.flagged(convId); // the move follows on the other devices (sealed with the title)
  syncTop();
  if (state.view === "project") renderPage();
  const said = p ? t("prj.move.done", { title, name: p.name }) : t("prj.move.out", { title });
  toast(said, "ok");
  announce(said);
}

// files

// File contents live in IndexedDB under project:<id>.
const keepText = (id, name, content) =>
  kept.keep(KEEP(id), "doc", name, { content, encoding: "text", size: content.length }).catch(() => false);

/** An earlier version (and an imported file, backup.js) left text files' words in localStorage: they move to
 * IndexedDB, and the room is freed. */
async function moveLegacy() {
  for (const key of store.keys("bird.pfile.")) {
    const m = /^bird\.pfile\.(p[A-Za-z0-9_-]{4,40})\/(.+)$/.exec(key);
    const v = store.get(key);
    if (!m || typeof v !== "string" || !D.find(list, m[1])) {
      store.set(key, null);
      continue;
    }
    if (await keepText(m[1], m[2], v)) store.set(key, null);
    contents.delete(m[1]);
  }
}
moveLegacy();

async function loadContents(p) {
  const got = await kept.load(KEEP(p.id)).catch(() => new Map());
  const map = new Map();
  for (const f of p.files) {
    if (f.unavailable) continue;
    const v = got.get(`doc/${f.name}`);
    if (typeof v?.content === "string" && v.content && f.encoding === v.encoding &&
        (f.encoding === "text" || !f.size || f.size === v.size)) map.set(f.name, v);
    else if (f.encoding === "text") {
      const old = store.get(D.textKey(p.id, f.name));
      if (typeof old === "string") map.set(f.name, { content: old, encoding: "text" });
    }
  }
  if (projectById(p.id) === p) contents.set(p.id, map);
  return map;
}

export async function exportTexts() {
  const out = new Map();
  for (const p of liveProjects())
    if (p.files.some((f) => f.encoding === "text")) {
      const have = contents.get(p.id) || (await loadContents(p));
      for (const f of p.files) if (f.encoding === "text" && have.has(f.name)) out.set(`${p.id}/${f.name}`, have.get(f.name).content);
    }
  return out;
}

function dropFiles(id) {
  drafts.delete(id);
  for (const k of store.keys(`bird.pfile.${id}/`)) store.set(k, null);
  kept.drop(KEEP(id));
  contents.delete(id);
}

// A second picker may finish before the first. Reserve names and slots in selection order.
let importing = Promise.resolve();
async function addFiles(p, files, who) {
  const limits = state.health?.limits || {};
  const maxChars = limits.max_attachment_chars || 60_000;
  const max = Math.min(D.MAX_FILES, limits.max_attachments || D.MAX_FILES);
  for (const file of files) {
    const doc = await readDocument(file);
    const cur = owner() === who && projectById(p.id);
    if (!cur) return;
    if (cur.files.length >= max) {
      toast(t("prj.page.files.full", { max }), "error");
      break;
    }
    if (doc.error) {
      toast(t(doc.error, { name: doc.name, limit: doc.limit }), "error");
      continue;
    }
    if (doc.encoding === "text" && doc.content.length > maxChars) {
      toast(t("composer.attach.toolarge", { name: doc.name, n: doc.content.length.toLocaleString(), max: maxChars.toLocaleString() }), "error");
      continue;
    }
    let name = doc.name;
    const stem = name.replace(/(\.[^.]+)$/, "");
    const ext = name.slice(stem.length);
    for (let n = 2; cur.files.some((f) => f.name === name); n++) name = `${stem}-${n}${ext}`;
    const encoding = doc.encoding;
    const ok = await kept.keep(KEEP(p.id), "doc", name, { content: doc.content, encoding, size: doc.size }).catch(() => false);
    if (!ok) {
      toast(t("prj.page.files.nokeep"), "error");
      continue;
    }
    const current = owner() === who && projectById(p.id);
    if (!current || current.files.some(f => f.name === name)) return;
    if (current.files.length >= max || !save(D.update(list, p.id, { files: [...current.files, { name, size: doc.size || doc.content.length, encoding }] }))) {
      await kept.remove(KEEP(p.id), "doc", name);
      break;
    }
    contents.delete(p.id);
    announce(t("prj.page.files.added", { name }));
  }
  changed();
}

function removeFile(p, name) {
  p = projectById(p.id);
  if (!p) return;
  const f = p.files.find((x) => x.name === name);
  if (!f) return;
  if (!save(D.update(list, p.id, { files: p.files.filter((x) => x.name !== name) }))) return;
  store.set(D.textKey(p.id, name), null);
  kept.remove(KEEP(p.id), "doc", name);
  contents.delete(p.id);
  changed();
  toast(t("prj.page.files.removed", { name }), "ok");
}

// the turn

export async function ready(conv) {
  const p = conv?.project && !conv.temp ? projectById(conv.project) : null;
  if (p && !contents.has(p.id)) await loadContents(p);
}

const toldSkipped = new Set(); // one toast per conversation when the limits leave project files out
export function turnExtras(conv, docs, target, text) {
  const p = conv?.project && !conv.temp ? projectById(conv.project) : null;
  if (!p) return { attachments: [], payload: {} };
  const have = contents.get(p.id) || new Map(); // ready() read them before the turn
  const got = D.turnFiles(p, docs, have, state.health?.limits || {}, { turns: conv.turns, target, text });
  const limited = got.skipped.filter((n) => have.has(n));
  if (limited.length && !toldSkipped.has(conv.id)) {
    toldSkipped.add(conv.id);
    toast(t("prj.skipped", { n: limited.length }), "info");
  }
  return { attachments: got.attachments, payload: D.turnPayload(p, got.attachments.map((a) => a.name)) };
}

// the sidebar

const badge = (p, cls = "") =>
  p.emoji
    ? h("span", { class: `prj-badge prj-emoji ${cls}`, "aria-hidden": "true", text: p.emoji })
    : h("span", { class: `prj-badge prj-dot ${cls}`, "data-color": p.color || "none", "aria-hidden": "true" }, icon("folder"));

const countText = (n) => (n === 0 ? t("prj.count.zero") : n === 1 ? t("prj.count.one") : t("prj.count", { n }));

export function sideSection() {
  const items = liveProjects();
  if (!items.length && !state.convs.length) return null; // a first visit: fewer controls (HOME-06), back with a chat
  const pref = store.get(OPEN_KEY);
  const expanded = items.length > 0 && pref !== "0";
  const counts = D.counts(state.convs);
  const currentId = state.view === "project" ? openId : state.view === "chat" ? state.conv?.project : "";
  const head = h(
    "div",
    { class: "prj-side-head" },
    items.length
      ? h(
          "button",
          {
            class: "prj-side-toggle",
            type: "button",
            id: "prj-side-title",
            "aria-expanded": String(expanded),
            "aria-controls": "prj-side-list",
            title: t("prj.side.toggle"),
            onclick: () => {
              store.set(OPEN_KEY, expanded ? "0" : "1");
              hooks.renderSidebar?.();
              requestAnimationFrame(() => $("prj-side-title")?.focus({ preventScroll: true }));
            },
          },
          h("span", { class: "eyebrow prj-eyebrow", text: t("prj.side") }),
          icon("chevron", "prj-chev"),
        )
      : null,
    button(items.length ? "btn-quiet btn-icon btn-small prj-side-add" : "btn-nav prj-side-label",
      items.length ? "plus" : "folder", t("prj.new"), () => openForm(),
      { "data-act": "prj-new", id: items.length ? null : "prj-side-title" }),
  );
  const row = (p) => {
    const n = counts.get(p.id) || 0;
    return h(
      "li",
      { class: `conv prj-row${currentId === p.id ? " is-current" : ""}`, "data-project": p.id },
      h(
        "button",
        {
          class: "conv-open prj-open",
          type: "button",
          title: `${p.name} — ${countText(n)}`,
          "aria-label": `${p.name}, ${countText(n)}`,
          "aria-current": currentId === p.id && state.view === "project" ? "page" : null,
          onclick: () => openPage(p.id),
        },
        badge(p),
        h("span", { class: "conv-title prj-name", text: p.name }),
        n > 0 && h("span", { class: "prj-n num", "aria-hidden": "true", text: String(n) }),
      ),
    );
  };
  // a group, not a <section>: the sidebar's date sections stay what « #conv-list section » finds
  return h(
    "div",
    { class: "prj-side", role: "group", "aria-labelledby": "prj-side-title" },
    head,
    expanded && h("ul", { id: "prj-side-list", class: "prj-side-list" }, items.map(row)),
  );
}

export function decorate(listEl) {
  if (!window.matchMedia?.("(pointer: fine)").matches) return;
  const MIME = "application/x-bird-conv";
  for (const li of listEl.querySelectorAll("li[data-conv]")) {
    li.draggable = true;
    li.addEventListener("dragstart", (e) => {
      e.dataTransfer.setData(MIME, li.dataset.conv);
      e.dataTransfer.effectAllowed = "move";
      li.classList.add("prj-drag");
      listEl.classList.add("prj-dragging");
    });
    li.addEventListener("dragend", () => {
      li.classList.remove("prj-drag");
      listEl.classList.remove("prj-dragging");
      for (const x of listEl.querySelectorAll(".prj-drop")) x.classList.remove("prj-drop");
    });
  }
  for (const li of listEl.querySelectorAll("li[data-project]")) {
    const has = (e) => [...(e.dataTransfer?.types || [])].includes(MIME);
    li.addEventListener("dragover", (e) => {
      if (!has(e)) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = "move";
      li.classList.add("prj-drop");
    });
    li.addEventListener("dragleave", () => li.classList.remove("prj-drop"));
    li.addEventListener("drop", (e) => {
      if (!has(e)) return;
      e.preventDefault();
      li.classList.remove("prj-drop");
      const id = e.dataTransfer.getData(MIME);
      if (id) moveConv(id, li.dataset.project);
    });
  }
}

export function menuItem(c) {
  return button(
    "btn-quiet btn-small",
    "folder",
    t("prj.move"),
    () => {
      hooks.closeMenu?.();
      openMove(c);
    },
    { "data-conv-act": "move", role: "menuitem", tabindex: "-1" },
  );
}

export function syncTop() {
  const top = $("top-title");
  if (!top) return;
  let chip = $("top-project");
  const p = state.view === "chat" && state.conv?.project && !state.conv.temp ? projectById(state.conv.project) : null;
  if (!p) return chip?.remove();
  if (!chip) {
    chip = h("button", { id: "top-project", class: "btn btn-chip prj-chip", type: "button", onclick: () => openPage(state.conv?.project) });
    top.before(chip);
  }
  const label = t("prj.top", { name: p.name });
  chip.replaceChildren(badge(p), h("span", { class: "prj-chip-name", text: p.name }));
  chip.setAttribute("aria-label", label);
  chip.title = label;
}

// dialogs

function shell(cls, label) {
  const dialog = h("dialog", { class: `cx-dialog prj-dialog ${cls}`, "aria-label": label });
  dialog.addEventListener("close", () => {
    const back = dialog.returnTo;
    dialog.remove();
    if (back?.isConnected) back.focus();
  });
  dialog.addEventListener("click", (e) => e.target === dialog && dialog.close());
  dialog.returnTo = document.activeElement;
  return dialog;
}

export function openForm(project = null, then = null) {
  const editing = !!project;
  const title = t(editing ? "prj.form.title.edit" : "prj.form.title.new");
  const dialog = shell("prj-form", title);
  const err = h("p", { class: "prj-err", id: "prj-name-err", role: "alert", hidden: true });
  const name = h("input", {
    id: "prj-name",
    type: "text",
    maxlength: String(D.MAX_NAME),
    autocomplete: "off",
    placeholder: t("prj.form.name.ph"),
    "aria-describedby": "prj-name-err",
    value: project?.name || "",
  });
  name.addEventListener("input", () => {
    if (err.hidden || !D.cleanName(name.value)) return;
    err.hidden = true;
    name.removeAttribute("aria-invalid");
  });
  const radios = (group, values, current, label) =>
    h(
      "fieldset",
      { class: `prj-pick prj-pick-${group}` },
      h("legend", { text: t(`prj.form.${group}`) }),
      h(
        "div",
        { class: "prj-pick-row" },
        values.map((v) =>
          h(
            "label",
            { class: "prj-opt", title: label(v) },
            h("input", { type: "radio", name: `prj-${group}`, value: v, checked: v === current, class: "sr-only-input" }),
            group === "emoji"
              ? h("span", { class: "prj-opt-face", "aria-hidden": "true", text: v || "—" })
              : h("span", { class: "prj-opt-face prj-swatch", "data-color": v || "none", "aria-hidden": "true" }),
            h("span", { class: "sr-only", text: label(v) }),
          ),
        ),
      ),
    );
  const emoji = radios("emoji", D.EMOJIS, project?.emoji || "", (v) => v || t("prj.form.emoji.none"));
  const color = radios("color", D.COLORS, project?.color || "", (v) => (v ? t(`prj.color.${v}`) : t("prj.form.color.none")));
  const submit = (e) => {
    e?.preventDefault();
    const n = D.cleanName(name.value);
    if (!n) {
      err.hidden = false;
      err.textContent = t("prj.form.name.missing");
      name.setAttribute("aria-invalid", "true");
      name.focus();
      return;
    }
    const pick = (g) => dialog.querySelector(`input[name="prj-${g}"]:checked`)?.value || "";
    const persist = next => {
      if (save(next, true)) return true;
      err.hidden = false;
      err.textContent = t("prj.write.failed");
      return false;
    };
    if (editing) {
      if (!projectById(project.id) || !persist(D.update(list, project.id, { name: n, emoji: pick("emoji"), color: pick("color") }))) return;
      dialog.close();
      changed();
      toast(t("prj.saved"), "ok");
      return;
    }
    const got = D.create(list, { name: n, emoji: pick("emoji"), color: pick("color") });
    if (got.error) {
      err.hidden = false;
      err.textContent = t(got.error === "full" ? "prj.full" : "prj.form.name.missing");
      return;
    }
    if (wsp.syncing() || (accountHistory && owner())) {
      got.project.own = owner();
      if (!wsp.syncing()) got.project.device = true;
    }
    if (!persist(got.list)) return;
    store.set(OPEN_KEY, "1");
    dialog.returnTo = null;
    dialog.close();
    changed();
    announce(t("prj.created", { name: got.project.name })); // the page (or the move's own message) shows it
    if (then) then(got.project);
    else openPage(got.project.id, { fresh: true });
  };
  dialog.append(
    h(
      "form",
      { class: "prj-form-body", onsubmit: submit, novalidate: true },
      h("h2", { class: "cx-dialog-title", text: title }),
      !editing && h("p", { class: "cx-dialog-text prj-form-lead", text: t("prj.form.lead") }),
      h("div", { class: "field prj-field" }, h("label", { for: "prj-name", text: t("prj.form.name") }), name, err),
      emoji,
      color,
      h(
        "div",
        { class: "cx-dialog-acts prj-form-acts" },
        h("button", { class: "btn btn-outline", type: "button", text: t("prj.cancel"), onclick: () => dialog.close() }),
        h("button", { class: "btn btn-primary", type: "submit", "data-act": "prj-save", text: t(editing ? "prj.form.save" : "prj.form.create") }),
      ),
    ),
  );
  document.body.append(dialog);
  dialog.showModal();
  name.focus();
  if (editing) name.select();
  return dialog;
}

export function openMove(c) {
  const title = c.title || t("side.untitled");
  const label = t("prj.move.title", { title });
  const dialog = shell("prj-move", label);
  const current = state.convs.find((x) => x.id === c.id)?.project || "";
  const opt = (value, text, p = null) =>
    h(
      "label",
      { class: "prj-move-opt" },
      h("input", { type: "radio", name: "prj-move", value, checked: (current || "") === value }),
      p ? badge(p) : h("span", { class: "prj-badge prj-dot", "data-color": "none", "aria-hidden": "true" }, icon("cross")),
      h("span", { class: "prj-move-name", text }),
    );
  const go = () => {
    const v = dialog.querySelector('input[name="prj-move"]:checked')?.value || "";
    dialog.close();
    if (v !== current) moveConv(c.id, v);
  };
  dialog.append(
    h("h2", { class: "cx-dialog-title", text: label }),
    h(
      "fieldset",
      { class: "prj-move-list" },
      h("legend", { class: "sr-only", text: label }),
      liveProjects().map((p) => opt(p.id, p.name, p)),
      opt("", t("prj.move.none")),
    ),
    h("button", {
      class: "link prj-move-new",
      type: "button",
      "data-act": "prj-move-new",
      text: t("prj.move.new"),
      onclick: () => {
        dialog.returnTo = null;
        dialog.close();
        openForm(null, (p) => moveConv(c.id, p.id));
      },
    }),
    h(
      "div",
      { class: "cx-dialog-acts prj-form-acts" },
      h("button", { class: "btn btn-outline", type: "button", text: t("prj.cancel"), onclick: () => dialog.close() }),
      h("button", { class: "btn btn-primary", type: "button", "data-act": "prj-move-go", text: t("prj.move.go"), onclick: go }),
    ),
  );
  document.body.append(dialog);
  dialog.showModal();
  (dialog.querySelector('input[name="prj-move"]:checked') || dialog.querySelector('input[name="prj-move"]'))?.focus();
}

async function deleteProject(p) {
  const ok = await confirmDialog({
    title: t("prj.delete.title", { name: p.name }),
    text: t("prj.delete.text"),
    ok: t("prj.delete.ok"),
    cancel: t("prj.cancel"),
  });
  if (!ok) return;
  if (!save(D.remove(list, p.id))) return;
  dropFiles(p.id);
  const ids = state.convs.filter((c) => c.project === p.id).map((c) => c.id);
  for (const id of ids) {
    state.convs = D.moveConv(state.convs, id, "");
    const raw = store.json(`bird.conv.${id}`, null);
    if (raw?.project) {
      delete raw.project;
      store.set(`bird.conv.${id}`, JSON.stringify(raw));
    }
    if (state.conv?.id === id) delete state.conv.project;
  }
  hooks.saveIndex?.();
  for (const id of ids) wsp.flagged(id);
  openId = "";
  if (state.view === "project") hooks.showView?.("chat");
  changed();
  toast(t("prj.deleted", { name: p.name }), "ok");
}

// the project page

export function openPage(id, { fresh = false } = {}) {
  if (!projectById(id)) return;
  openId = id;
  freshPage = fresh;
  hooks.showView?.("project");
}
let freshPage = false;

export const pageTitle = () => projectById(openId)?.name || t("prj.side");

export function renderPage() {
  const body = $("view-project-body");
  const title = $("prj-title");
  if (!body || !title) return;
  const p = projectById(openId);
  if (!p) {
    title.textContent = t("prj.page.unknown");
    body.replaceChildren();
    return;
  }
  const convs = D.convsOf(state.convs, p.id);
  title.replaceChildren(badge(p, "prj-badge-l"), h("span", { class: "prj-title-text", text: p.name }));
  const nf = p.files.length;
  const lead = [countText(convs.length), nf === 0 ? t("prj.files.zero") : nf === 1 ? t("prj.files.one") : t("prj.files", { n: nf })];
  const start = () => hooks.newChat?.(p.id);
  const acts = h(
    "div",
    { class: "prj-acts" },
    button("btn-primary prj-start", "edit", t("prj.page.new"), start, { "data-act": "prj-chat" }),
    button("btn-outline btn-small", "", t("prj.page.edit"), () => openForm(p), { "data-act": "prj-edit" }),
    button("btn-quiet btn-small btn-danger", "trash", t("prj.page.delete"), () => deleteProject(p), { "data-act": "prj-delete" }),
  );
  // « Pour bien démarrer »: a new project's two next steps, beside the primary button (gone once one is done)
  const steps = [
    !p.instructions && ["instr", () => $("prj-instr")?.focus()],
    !p.files.length && ["file", () => $("prj-file-input")?.click()],
  ].filter(Boolean);
  const startRow =
    steps.length === 2 &&
    !convs.length &&
    h(
      "nav",
      { class: "prj-steps", "aria-label": t("prj.page.start") },
      h("span", { class: "prj-steps-label", text: t("prj.page.start") }),
      steps.map(([k, run]) => h("button", { class: "btn btn-chip prj-step", type: "button", "data-step": k, text: t(`prj.page.start.${k}`), onclick: run })),
    );
  const prev = $("prj-instr");
  const focused = prev && document.activeElement === prev;
  body.replaceChildren(
    h("p", { class: "page-lead prj-lead" }, lead.join(" · ")),
    acts,
    startRow || "",
    instructionsPanel(p),
    filesPanel(p),
    convsPanel(p, convs),
    h("p", { class: "prj-where hint" }, icon("shield"), h("span", { text: whereText(p) })),
  );
  if (prev?.dataset.project === p.id) {
    const area = $("prj-instr");
    if (focused) area.focus({ preventScroll: true });
    area.setSelectionRange(prev.selectionStart, prev.selectionEnd, prev.selectionDirection);
    area.scrollTop = prev.scrollTop;
  }
  if (freshPage) {
    freshPage = false;
    // a phone: the page first (its title), not a keyboard over a page not yet seen
    const touch = window.matchMedia?.("(pointer: coarse)").matches;
    requestAnimationFrame(() => (touch ? $("prj-title") : $("prj-instr"))?.focus({ preventScroll: true }));
  }
  if (p.files.length && !contents.has(p.id))
    loadContents(p).then(() => state.view === "project" && openId === p.id && renderPage());
}

function whereText(p) {
  if (!wsp.syncing()) return t("prj.page.where.local");
  if (p.held) return t(`prj.page.where.${p.held === "quota" ? "quota" : "large"}`);
  if (!p.device && p.own === owner()) return t("prj.page.where.sync");
  return t("prj.page.where.device");
}

function instructionsPanel(p) {
  if (drafts.get(p.id)?.text === p.instructions) drafts.delete(p.id);
  const draft = drafts.get(p.id);
  const count = h("p", { class: "pz-count num", "aria-hidden": "true" });
  const said = h("span", { class: "prj-said hint", id: "prj-instr-said", role: "status" }); // one message, beside the button
  const area = h("textarea", {
    id: "prj-instr",
    "data-project": p.id,
    rows: "5",
    maxlength: String(D.MAX_INSTRUCTIONS),
    placeholder: t("prj.page.instr.ph"),
    spellcheck: "true",
    "aria-describedby": "prj-instr-hint",
  });
  area.value = draft?.text ?? p.instructions;
  const saveBtn = button("btn-primary btn-small", "check", t("prj.page.instr.save"), () => commit(), { "data-act": "prj-instr-save", disabled: true });
  const sync = () => {
    const n = area.value.length;
    count.textContent = `${n.toLocaleString()} / ${D.MAX_INSTRUCTIONS.toLocaleString()}`;
    count.classList.toggle("is-low", n > D.MAX_INSTRUCTIONS - 200);
    saveBtn.disabled = area.value === (projectById(p.id)?.instructions ?? "");
    const failed = drafts.get(p.id)?.failed;
    said.classList.toggle("is-error", !!failed);
    said.textContent = saveBtn.disabled ? "" : t(failed ? "prj.write.failed" : "prj.page.instr.draft");
  };
  const commit = async () => {
    const current = projectById(p.id);
    const pending = drafts.get(p.id);
    if (!current || !pending) return;
    if (pending.base !== current.instructions) {
      const ok = await confirmDialog({ title: t("prj.page.instr.conflict"), text: current.instructions,
        ok: t("prj.page.instr.replace"), cancel: t("prj.cancel") });
      if (!ok || !area.isConnected || pending !== drafts.get(p.id) || current.instructions !== projectById(p.id)?.instructions) return;
    }
    if (!save(D.update(list, p.id, { instructions: area.value }), true)) {
      pending.failed = true;
      sync();
      return;
    }
    drafts.delete(p.id);
    changed(); // the page is drawn again: the message goes on the new line, read once
    const line = $("prj-instr-said");
    if (line) line.textContent = t("prj.page.instr.saved");
  };
  area.addEventListener("input", () => {
    if (area.value === p.instructions) drafts.delete(p.id);
    else drafts.set(p.id, { text: area.value, base: drafts.get(p.id)?.base ?? p.instructions });
    sync();
  });
  area.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && !saveBtn.disabled) {
      e.preventDefault();
      commit();
    }
  });
  sync();
  return h(
    "section",
    { class: "panel prj-panel", "aria-labelledby": "prj-instr-title" },
    h("h3", { id: "prj-instr-title" }, h("label", { for: "prj-instr", text: t("prj.page.instr") })),
    h("p", { class: "hint", id: "prj-instr-hint", text: t("prj.page.instr.hint") }),
    h("div", { class: "field pz-field prj-instr-field" }, area, h("div", { class: "prj-under" }, count, said, saveBtn)),
  );
}

function filesPanel(p) {
  const limits = state.health?.limits || {};
  const max = Math.min(D.MAX_FILES, limits.max_attachments || D.MAX_FILES);
  const have = contents.get(p.id);
  const input = h("input", {
    id: "prj-file-input",
    type: "file",
    class: "sr-only",
    tabindex: "-1",
    "aria-hidden": "true",
    multiple: true,
    accept: ".txt,.md,.markdown,.csv,.tsv,.json,.log,.rst,.yaml,.yml,.xml,.html,.pdf,.docx,.xlsx,.xlsm,.pptx,text/*",
  });
  input.addEventListener("change", () => {
    const files = [...(input.files || [])];
    input.value = "";
    const who = owner();
    if (files.length) importing = importing.then(() => addFiles(p, files, who)).catch(() => toast(t("prj.page.files.nokeep"), "error"));
  });
  const status = (f) => {
    if (!have) return null;
    if (!have.has(f.name)) return { kind: "err", text: t("prj.page.files.lost") };
    return f.encoding === "base64" ? { kind: "ok", text: t("prj.page.files.local") } : null;
  };
  return h(
    "section",
    { class: "panel prj-panel", "aria-labelledby": "prj-files-title" },
    h("h3", { id: "prj-files-title", text: t("prj.page.files") }),
    h("p", { class: "hint", text: t("prj.page.files.hint", { max }) }),
    p.files.length
      ? h(
          "ul",
          { class: "prj-files", "aria-labelledby": "prj-files-title" },
          p.files.map((f) =>
            h(
              "li",
              { class: "prj-file" },
              docCard(
                { name: f.name, size: f.size, encoding: f.encoding },
                {
                  status: status(f),
                  onRemove: () => removeFile(p, f.name),
                  onOpen:
                    f.encoding === "text" && have?.has(f.name)
                      ? () => import("./conversation.js").then((m) => m.previewDialog({ name: f.name, encoding: "text", content: have.get(f.name)?.content || "" }))
                      : null,
                },
              ),
            ),
          ),
        )
      : h("p", { class: "prj-empty", text: t("prj.page.files.empty") }),
    h(
      "div",
      { class: "prj-files-acts" },
      button("btn-outline btn-small", "clip", t("prj.page.files.add"), () => input.click(), {
        "data-act": "prj-file-add",
        disabled: p.files.length >= max,
      }),
      p.files.length >= max && h("span", { class: "hint", text: t("prj.page.files.full", { max }) }),
      input,
    ),
  );
}

function convsPanel(p, convs) {
  return h(
    "section",
    { class: "panel prj-panel prj-convs", "aria-labelledby": "prj-convs-title" },
    h("h3", { id: "prj-convs-title", text: t("prj.page.convs") }),
    convs.length
      ? h(
          "ul",
          { class: "prj-conv-list" },
          convs.map((c) =>
            h(
              "li",
              null,
              h(
                "button",
                { class: "prj-conv", type: "button", "data-conv-open": c.id, onclick: () => hooks.openConv?.(c.id) },
                icon("chat"),
                h("span", { class: "prj-conv-title", text: c.title || t("side.untitled") }),
                h("span", { class: "prj-conv-date", text: fmtDate(c.updated) }),
              ),
            ),
          ),
        )
      : h("p", { class: "prj-empty", text: t("prj.page.convs.empty") }),
  );
}

// the synced workspace

async function api(path, method = "GET", body) {
  try {
    const r = await fetch(path, {
      method,
      cache: "no-store",
      headers: { ...wsp.ownerHeaders(), ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    let data = null;
    try {
      data = await r.json();
    } catch {
      /* empty */
    }
    return { ok: r.ok, status: r.status, data };
  } catch {
    return { ok: false, status: 0, data: null };
  }
}

/** The account's projects merged into this device's (after each sync pull of the conversations). The projects made
 * here before (signed out, before the sync, imported) are not sent: the person is asked first (adoptProviders). */
export function pull() {
  if (!wsp.syncing()) return Promise.resolve();
  if (!sync.pulling) sync.pulling = pullNow().finally(() => (sync.pulling = null));
  return sync.pulling;
}

async function pullNow() {
  const who = owner();
  const r = await api("/api/workspace/projects");
  if (!r.ok || !Array.isArray(r.data?.items) || !wsp.syncing() || who !== owner()) return;
  const got = D.mergeRemote(list, r.data.items, who, accountHistory);
  // Until IndexedDB accepts each replacement, never reuse an older file with the same name.
  for (const p of got.list) if (!p.deleted && D.find(list, p.id)?.files !== p.files) {
    contents.delete(p.id);
    for (const f of p.files) if (f.encoding === "text") f.unavailable = true;
  }
  list = got.list;
  let lost = 0;
  for (const [id, name, content] of got.files) {
    if (!wsp.syncing() || who !== owner()) return;
    const file = projectById(id)?.files.find(f => f.name === name && f.unavailable);
    if (!file) continue;
    store.set(D.textKey(id, name), null);
    if (await keepText(id, name, content)) delete file.unavailable;
    else lost += 1;
    contents.delete(id);
  }
  if (!wsp.syncing() || who !== owner()) return;
  if (lost && !sync.told.has("storage")) toast(t("prj.sync.nokeep", { n: lost }), "error");
  if (lost) sync.told.add("storage");
  else sync.told.delete("storage");
  for (const id of got.drop) dropFiles(id);
  if (got.changed) changed(false);
  save();
  if (D.toSend(list, owner()).length) schedulePush(400);
}

function schedulePush(ms) {
  clearTimeout(sync.timer);
  sync.timer = setTimeout(push, ms);
}

/** The server refused a project (too large, the 100 reached, invalid): it stays on this device, the person is told
 * once, and it is sent again at its next change. */
function hold(id, code) {
  const cur = list.find((x) => x.id === id);
  if (!cur) return;
  cur.held = code === "quota" ? "quota" : code === "too_large" ? "too_large" : "invalid";
  delete cur.dirty;
  if (!sync.told.has(`${id}:${cur.held}`)) {
    sync.told.add(`${id}:${cur.held}`);
    toast(t(cur.held === "quota" ? "prj.held.quota" : "prj.held.large", { name: cur.name }), "error", { ms: 9000 });
  }
  if (state.view === "project" && openId === id) renderPage();
}

async function push() {
  if (!wsp.syncing()) return;
  if (sync.pushing) return void (sync.again = true);
  const who = owner();
  const active = () => wsp.syncing() && owner() === who;
  sync.pushing = true;
  let pullAfter = false;
  try {
    for (const p of D.toSend(list, who)) {
      if (!active()) break;
      const sent = p.updated;
      const current = () => list.find(x => x.id === p.id && x.own === who && x.updated === sent && x.dirty);
      if (!current()) continue;
      let r;
      if (p.deleted) r = await api(`/api/workspace/projects/${encodeURIComponent(p.id)}`, "DELETE", { updated: p.updated });
      else {
        // a text file whose words this device lacks goes without them: the server keeps its own (api.py keep_words)
        const body = D.forSync(p, contents.get(p.id) || (await loadContents(p)));
        if (!active() || !current()) continue;
        r = D.bytesOf(body) > D.MAX_SYNC_BYTES
          ? { ok: false, status: 413, data: { detail: { code: "too_large" } } }
          : await api(`/api/workspace/projects/${encodeURIComponent(p.id)}`, "PUT", body); // prettier-ignore
      }
      const cur = current();
      if (!active() || !cur) continue;
      if (r.ok && Number.isSafeInteger(r.data?.rev) && r.data.rev > 0) {
        if (p.deleted) list = list.filter(x => x !== cur);
        else {
          cur.rev = r.data.rev;
          delete cur.held;
          delete cur.dirty;
        }
      } else if (r.status === 409) pullAfter = true; // the server's copy is newer: it wins
      else if (r.ok || r.status === 0 || r.status >= 429) {
        schedulePush(30_000);
        break;
      } else hold(p.id, r.status === 413 ? r.data?.detail?.code : "invalid");
    }
  } finally {
    save();
    sync.pushing = false;
  }
  if (pullAfter) pull();
  if (sync.again) {
    sync.again = false;
    schedulePush(500);
  }
}

wsp.beforeSignOut.add(async () => {
  clearTimeout(sync.timer);
  while (sync.pushing && wsp.syncing()) await new Promise(resolve => setTimeout(resolve, 50));
  if (D.toSend(list, owner()).length) await push();
  return !list.some(p => p.own === owner() && (p.dirty || p.held || p.device));
});

if (!accountHistory) wsp.adoptProviders.add({
  owned: who => list.some(p => p.own === who),
  ready: () => pull(),
  count: () => D.adoptable(list).length,
  note: (nConvs) => {
    const k = D.adoptable(list).length;
    return t(`prj.adopt.${nConvs ? "with" : "alone"}${k === 1 ? ".one" : ""}`, { k });
  },
  add: () => {
    const k = D.adoptable(list).length;
    return t(k === 1 ? "prj.adopt.add.one" : "prj.adopt.add", { k });
  },
  settle: (yes) => {
    list = D.adopt(list, yes, owner());
    changed(false);
    save();
    if (yes) schedulePush(300);
  },
});
// « Effacer mes conversations synchronisées » (here or elsewhere) or the sync turned off: unlinked, kept here
wsp.keepListeners.add(({ owner: who }) => {
  if (accountHistory) return; // Never turn this account's private work into an unowned browser project.
  const got = D.unlink(list, who);
  if (!got.changed) return;
  list = got.list;
  changed(false);
  save();
});
wsp.pullListeners.add(() => pull());
wsp.signOutListeners.add(({ remove, owner: who }) => {
  drafts.clear();
  if (!remove || !who) return;
  const gone = list.filter((p) => p.own === who).map((p) => p.id);
  if (!gone.length) return;
  for (const id of gone) dropFiles(id);
  list = list.filter((p) => p.own !== who); // a shared computer: the account's projects leave with it
  if (gone.includes(openId) && state.view === "project") hooks.showView?.("chat");
  save();
  changed(false);
});
