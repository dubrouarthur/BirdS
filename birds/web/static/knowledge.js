// « Bases de connaissances » and « Bird sur mesure » in the page (docs/KNOWLEDGE.md): the « Connaissances » page (bases,
// their documents, the indexing with its counters, the projects a base follows), the « # » of the message box and the
// chips of the attached bases, the viewer that opens a document at the cited passage, what a turn carries, and the
// dataset builder (examples proposed from the passages, reviewed, checked, exported with their manifest).
// Pure logic in knowledge-data.js, strings in knowledge-i18n.js, the card in knowledge-card.js, styles in knowledge.css.
// Everything stays on this device: the list in localStorage (« bird.kb »), passages, originals and examples in IndexedDB
// (« bird-knowledge »); a document goes to the server only to be read (never kept there), a passage only with the
// message it answers.

import { $, announce, button, download, h, icon, state, store, t, toast } from "./core.js";
import { STRINGS } from "./i18n.js";
import { confirmDialog, dialogShell } from "./conversation.js";
import * as D from "./knowledge-data.js";
import { KB_STRINGS } from "./knowledge-i18n.js";

for (const [lang, strings] of Object.entries(KB_STRINGS)) Object.assign(STRINGS[lang], strings);

// what app.js gives: conv(), showView(view), saveConv(), updateTop(), input()
let hooks = {};
export const setKnowledgeHooks = (value) => {
  hooks = value || {};
  wireComposer();
  document.addEventListener("bird:kb-open", (e) => openViewer(e.detail || {}));
};

let list = D.readBases(store.get(D.KEY));
const save = () => store.set(D.KEY, JSON.stringify(list));
const ui = { tab: "bases", busy: new Map(), report: new Map(), ds: null };

/** The page's own style sheet (the card's too), versioned like this module (birds/web/assets.py). */
const styled = new Promise((done) => {
  const href = new URL("./knowledge.css", import.meta.url).href;
  if (document.querySelector(`link[href="${href}"]`)) return done();
  const link = Object.assign(document.createElement("link"), { rel: "stylesheet", href });
  link.onload = link.onerror = () => done();
  document.head.append(link);
});

// ------------------------------------------------------------------ IndexedDB: passages, originals, examples

let dbAsk = null;
function db() {
  dbAsk ||= new Promise((resolve, reject) => {
    const req = indexedDB.open("bird-knowledge", 1);
    req.onupgradeneeded = () => {
      for (const name of ["passages", "files", "datasets"]) if (!req.result.objectStoreNames.contains(name)) req.result.createObjectStore(name);
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
  return dbAsk;
}
async function idb(storeName, mode, fn) {
  const d = await db();
  return new Promise((resolve, reject) => {
    const tx = d.transaction(storeName, mode);
    const out = fn(tx.objectStore(storeName));
    tx.oncomplete = () => resolve(out?.result);
    tx.onerror = () => reject(tx.error);
    tx.onabort = () => reject(tx.error);
  });
}
const put = (s, key, value) => idb(s, "readwrite", (os) => os.put(value, key));
const get = (s, key) => idb(s, "readonly", (os) => os.get(key));
const del = (s, key) => idb(s, "readwrite", (os) => os.delete(key));

/** Every passage of these bases, each with its base, document and the document's name. */
async function passagesOf(bases) {
  const out = [];
  for (const b of bases)
    for (const d of b.docs) {
      const ps = (await get("passages", `${b.id}/${d.id}`).catch(() => null)) || [];
      for (const p of ps) out.push({ ...p, base: b.id, doc: d.id, doc_name: d.name });
    }
  return out;
}

// ------------------------------------------------------------------ server calls

function headers() {
  const out = { "Content-Type": "application/json", "X-Bird-Lang": state.prefs.lang };
  if (state.prefs.access) out["X-Bird-Access"] = state.prefs.access;
  return out;
}
async function post(path, body, raw = false) {
  const r = await fetch(path, { method: "POST", headers: headers(), body: JSON.stringify(body) });
  if (!r.ok) {
    const j = await r.json().catch(() => ({}));
    const err = new Error(j?.detail?.code || j?.error?.code || `http_${r.status}`);
    err.code = j?.detail?.code || j?.error?.code || "net";
    throw err;
  }
  return raw ? r.blob() : r.json();
}

function toB64(buf) {
  const bytes = new Uint8Array(buf);
  let s = "";
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(s);
}

// ------------------------------------------------------------------ bases and documents

function createBase(name) {
  if (list.length >= D.LIMITS.bases) return toast(t("kb.full", { n: D.LIMITS.bases }), "error"), null;
  const now = Date.now();
  const b = D.cleanBase({ id: D.newId(), name: D.uniqueName(list, name), docs: [], projects: [], created: now, updated: now });
  list.unshift(b);
  save();
  announce(t("kb.created", { name: b.name }));
  return b;
}

async function removeBase(b) {
  const ok = await confirmDialog({ title: t("kb.delete.title", { name: b.name }), text: t("kb.delete.text", { n: b.docs.length }), ok: t("kb.delete.ok"), cancel: t("kb.cancel") });
  if (!ok) return;
  for (const d of b.docs) {
    await del("passages", `${b.id}/${d.id}`).catch(() => null);
    await del("files", `${b.id}/${d.id}`).catch(() => null);
  }
  await del("datasets", b.id).catch(() => null);
  list = list.filter((x) => x.id !== b.id);
  save();
  toast(t("kb.deleted"));
  renderPage();
}

async function removeDoc(b, d) {
  b.docs = b.docs.filter((x) => x.id !== d.id);
  b.updated = Date.now();
  save();
  await del("passages", `${b.id}/${d.id}`).catch(() => null);
  await del("files", `${b.id}/${d.id}`).catch(() => null);
  announce(t("kb.doc.deleted", { name: d.name }));
  renderPage();
}

/** Read each file into passages (the server reads, keeps nothing), with a counter per file; refused files say why. */
async function addFiles(b, files) {
  const report = { i: 0, n: files.length, ok: 0, bad: [], passages: 0, current: "" };
  ui.busy.set(b.id, report);
  renderPage();
  await readFiles(b, files, report, () => renderProgress(b));
  ui.busy.delete(b.id);
  ui.report.set(b.id, report);
  renderPage();
  announce(report.bad.length ? t("kb.progress.some", { ok: report.ok, bad: report.bad.length }) : t("kb.progress.done", { ok: report.ok, passages: report.passages }));
}

/** The reading itself, shared with Bird AI Studio's « Sources » (indexFiles): ``step()`` before each file. */
async function readFiles(b, files, report, step) {
  for (const file of files) {
    report.i += 1;
    report.current = file.name;
    step();
    const why = D.refuse(b, file);
    if (why) {
      report.bad.push(t(`kb.why.${why}`, { name: file.name, n: D.LIMITS.docs }));
      continue;
    }
    try {
      const buf = await file.arrayBuffer();
      const data = toB64(buf);
      if (data.length > D.LIMITS.fileB64) {
        report.bad.push(t("kb.why.size", { name: file.name }));
        continue;
      }
      const got = await post("/api/knowledge/index", { name: file.name, data, lang: state.prefs.lang === "en" ? "en" : "fr" });
      const d = { id: D.newId(), name: file.name, kind: got.kind, size: file.size, chars: got.chars, parts: got.parts.length, passages: got.passages.length, scanned: got.scanned.length, truncated: got.truncated, added: Date.now() };
      await put("passages", `${b.id}/${d.id}`, got.passages);
      await put("files", `${b.id}/${d.id}`, { name: file.name, type: file.type || "", blob: new Blob([buf], { type: file.type || "application/octet-stream" }), parts: got.parts });
      b.docs.push(D.cleanBase({ id: "x", name: "x", docs: [d] }).docs[0]);
      b.updated = Date.now();
      if (!list.includes(b)) list = list.map((x) => (x.id === b.id ? b : x)); // the list was read again meanwhile
      save();
      report.ok += 1;
      report.passages += d.passages;
    } catch (e) {
      report.bad.push(t(`kb.why.${String(e.code || "net").startsWith("kb_") ? e.code : "net"}`, { name: file.name }));
    }
  }
}

// ------------------------------------------------------------------ for Bird AI Studio (« Sources » of an agent)
// The same bases, documents and reading as this page (docs/STUDIO.md « Sources »): an agent holds references to bases
// of this device; Studio adds files through here, never a second index. The page's own list is read again first, so
// a base made from Studio is never written over by this module's older copy.

/** The bases of this device, as stored now. */
export function deviceBases() {
  list = D.readBases(store.get(D.KEY));
  return list;
}

/** A new base named ``name`` (made unique), or null when this device holds the most bases (a toast says it). */
export function newBase(name) {
  deviceBases();
  return createBase(name);
}

/** Read ``files`` into base ``baseId``: {ok, bad: [reason in words], passages}; ``onStep(report)`` before each. */
export async function indexFiles(baseId, files, onStep = () => {}) {
  const b = deviceBases().find((x) => x.id === baseId);
  const report = { i: 0, n: files.length, ok: 0, bad: [], passages: 0, current: "" };
  if (!b) return { ...report, bad: files.map((f) => t("kb.why.net", { name: f.name })) };
  await readFiles(b, files, report, () => onStep(report));
  return report;
}

/** Every passage of these bases (each with its base, document and the document's name). */
export const basePassages = (bases) => passagesOf(bases);

/** Take one document out of a base (its passages and original go too). */
export async function dropDocument(baseId, docId) {
  const b = deviceBases().find((x) => x.id === baseId);
  const d = b?.docs.find((x) => x.id === docId);
  if (d) await removeDoc(b, d);
}

// ------------------------------------------------------------------ the page

const plural = (n, one, many) => (Number(n) === 1 ? t(one) : t(many, { n: Number(n) || 0 }));
const fmtN = (n) => new Intl.NumberFormat(state.prefs.lang === "en" ? "en-GB" : "fr-FR").format(n || 0);

export function pageTitle() {
  return t("kb.title");
}

export async function renderPage() {
  await styled;
  const body = $("view-knowledge-body");
  if (!body) return;
  if (!ui.busy.size) list = D.readBases(store.get(D.KEY)); // a base Studio added since (« Sources · … ») shows here
  const tabs = h(
    "div",
    { class: "kb-tabs", role: "tablist", "aria-label": t("kb.title") },
    ["bases", "dataset"].map((k) =>
      h("button", {
        type: "button",
        role: "tab",
        id: `kb-tab-${k}`,
        class: `kb-tab${ui.tab === k ? " is-on" : ""}`,
        "aria-selected": String(ui.tab === k),
        "aria-controls": "kb-panel",
        tabindex: ui.tab === k ? "0" : "-1",
        text: t(k === "bases" ? "kb.tab.bases" : "kb.tab.dataset"),
        onclick: () => ((ui.tab = k), renderPage()),
        onkeydown: (e) => {
          if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
            ui.tab = ui.tab === "bases" ? "dataset" : "bases";
            renderPage().then(() => $(`kb-tab-${ui.tab}`)?.focus());
          }
        },
      }),
    ),
  );
  const panel = h("div", { id: "kb-panel", class: "kb-panel", role: "tabpanel", "aria-labelledby": `kb-tab-${ui.tab}` });
  body.replaceChildren(h("p", { class: "page-lead kb-lead", text: ui.tab === "bases" ? t("kb.lead") : t("kb.ds.lead") }), tabs, panel);
  if (ui.tab === "bases") panel.append(...basesPanel());
  else panel.append(...(await datasetPanel()));
}

function newBaseForm() {
  const field = h("input", { id: "kb-new-name", class: "kb-input", type: "text", maxlength: "60", placeholder: t("kb.new.ph"), autocomplete: "off" });
  const err = h("p", { class: "kb-err", role: "alert", hidden: true });
  const submit = (e) => {
    e.preventDefault();
    const name = field.value.trim();
    if (!name) return (err.hidden = false), (err.textContent = t("kb.new.missing")), field.focus();
    if (createBase(name)) renderPage().then(() => document.querySelector(".kb-base .kb-add-btn")?.focus());
  };
  return h(
    "form",
    { class: "kb-new", onsubmit: submit },
    h("label", { class: "kb-label", for: "kb-new-name", text: t("kb.new.name") }),
    h("div", { class: "kb-new-row" }, field, h("button", { class: "btn btn-primary", type: "submit", text: t("kb.new.create") })),
    err,
  );
}

function basesPanel() {
  const out = [newBaseForm()];
  if (!list.length)
    out.push(
      h(
        "section",
        { class: "kb-empty" },
        h("span", { class: "kb-empty-ic", "aria-hidden": "true" }, icon("read_file")),
        h("h3", { class: "kb-empty-title", text: t("kb.empty.title") }),
        h("p", { text: t("kb.empty.text") }),
        h("p", { class: "kb-kinds", text: t("kb.empty.kinds") }),
      ),
    );
  for (const b of list) out.push(baseCard(b));
  out.push(h("p", { class: "kb-limits", text: t("kb.limits", { docs: D.LIMITS.docs, chars: fmtN(D.LIMITS.baseChars) }) }));
  out.push(h("p", { class: "kb-store" }, h("strong", { text: `${t("kb.store")} · ` }), t("kb.store.text")));
  return out;
}

function partsLabel(d) {
  return d.kind === "pdf" ? plural(d.parts, "kb.parts.one.pdf", "kb.parts.pdf") : plural(d.parts, "kb.parts.one", "kb.parts");
}

function docRow(b, d) {
  const notes = [d.scanned ? t("kb.scanned", { n: d.scanned }) : "", d.truncated ? t("kb.truncated", { n: fmtN(D.LIMITS.docChars) }) : ""].filter(Boolean);
  return h(
    "li",
    { class: "kb-doc" },
    h("span", { class: `kb-kind kb-kind-${d.kind}`, "aria-hidden": "true", text: d.kind.toUpperCase() }),
    h(
      "div",
      { class: "kb-doc-text" },
      h("button", { type: "button", class: "kb-doc-name", text: d.name, "aria-label": t("kb.doc.open", { name: d.name }), onclick: () => openViewer({ base: b.id, doc: d.id, passage: "" }) }),
      h("p", { class: "kb-doc-meta", text: t("kb.doc.meta", { kind: d.kind.toUpperCase(), parts: partsLabel(d), passages: plural(d.passages, "kb.passages.one", "kb.passages") }) }),
      notes.length ? h("p", { class: "kb-doc-note", text: notes.join(" · ") }) : null,
    ),
    button("btn-quiet btn-icon btn-small kb-doc-del", "trash", t("kb.doc.delete", { name: d.name }), () => removeDoc(b, d)),
  );
}

function projectsOf() {
  try {
    const raw = JSON.parse(store.get("bird.projects") || "[]");
    return (Array.isArray(raw) ? raw : []).filter((p) => p && p.id && p.name && !p.deleted).slice(0, 100);
  } catch {
    return [];
  }
}

function projectPicker(b) {
  const projects = projectsOf();
  return h(
    "details",
    { class: "kb-projects" },
    h("summary", { text: `${t("kb.projects")}${b.projects.length ? ` · ${b.projects.length}` : ""}` }),
    projects.length
      ? h(
          "fieldset",
          { class: "kb-proj-list" },
          h("legend", { class: "kb-label", text: t("kb.projects.lead") }),
          projects.map((p) => {
            const id = `kb-p-${b.id}-${p.id}`;
            return h(
              "label",
              { class: "kb-proj", for: id },
              h("input", {
                id,
                type: "checkbox",
                checked: b.projects.includes(p.id),
                onchange: (e) => {
                  b.projects = e.target.checked ? [...new Set([...b.projects, p.id])] : b.projects.filter((x) => x !== p.id);
                  save();
                },
              }),
              h("span", { text: `${p.emoji ? `${p.emoji} ` : ""}${p.name}` }),
            );
          }),
        )
      : h("p", { class: "kb-doc-meta", text: t("kb.projects.none") }),
  );
}

function renderProgress(b) {
  const el = document.querySelector(`[data-kb-progress="${b.id}"]`);
  const r = ui.busy.get(b.id);
  if (!el || !r) return;
  el.hidden = false;
  el.querySelector(".kb-progress-text").textContent = t("kb.progress", { name: r.current, i: r.i, n: r.n });
  el.querySelector("progress").value = Math.max(0, r.i - 1);
  el.querySelector("progress").max = r.n;
}

function baseCard(b) {
  const input = h("input", { class: "sr-only", type: "file", multiple: true, accept: D.ACCEPT, tabindex: "-1", "aria-hidden": "true" });
  input.addEventListener("change", () => {
    const files = [...(input.files || [])];
    input.value = "";
    if (files.length) addFiles(b, files);
  });
  const busy = ui.busy.get(b.id);
  const report = ui.report.get(b.id);
  const meta = [plural(b.docs.length, "kb.docs.one", "kb.docs"), plural(D.basePassages(b), "kb.passages.one", "kb.passages"), t("kb.chars", { n: fmtN(D.baseChars(b)) })];
  const card = h(
    "section",
    { class: "kb-base", "data-kb-base": b.id, "aria-labelledby": `kb-h-${b.id}` },
    h(
      "header",
      { class: "kb-base-head" },
      h("span", { class: "kb-base-ic", "aria-hidden": "true", text: "#" }),
      h("div", { class: "kb-base-title" }, h("h3", { id: `kb-h-${b.id}`, class: "kb-base-name", text: b.name }), h("p", { class: "kb-base-meta", text: b.docs.length ? meta.join(" · ") : t("kb.docs.zero") })),
      button("btn-quiet btn-icon btn-small", "trash", t("kb.delete"), () => removeBase(b), { "data-act": "kb-delete" }),
    ),
    b.docs.length ? h("ul", { class: "kb-docs" }, b.docs.map((d) => docRow(b, d))) : null,
    h(
      "div",
      { class: "kb-progress", "data-kb-progress": b.id, hidden: !busy, role: "status" },
      h("progress", { max: String(busy?.n || 1), value: String(Math.max(0, (busy?.i || 1) - 1)) }),
      h("span", { class: "kb-progress-text", text: busy ? t("kb.progress", { name: busy.current, i: busy.i, n: busy.n }) : "" }),
    ),
    report
      ? h(
          "div",
          { class: "kb-report", role: "status" },
          h("p", { text: report.bad.length ? t("kb.progress.some", { ok: report.ok, bad: report.bad.length }) : t("kb.progress.done", { ok: report.ok, passages: report.passages }) }),
          report.bad.length ? h("ul", { class: "kb-bad" }, report.bad.map((x) => h("li", { text: x }))) : null,
        )
      : null,
    h(
      "div",
      { class: "kb-base-acts" },
      button("btn-outline btn-small kb-add-btn", "upload", t("kb.add"), () => input.click(), { disabled: !!busy, "data-act": "kb-add" }),
      b.docs.length ? button("btn-quiet btn-small", "chat", t("kb.use"), () => useInChat(b), { "data-act": "kb-use" }) : null,
      input,
    ),
    projectPicker(b),
  );
  return card;
}

function useInChat(b) {
  hooks.showView?.("chat");
  attach(b, true);
  hooks.input?.()?.focus({ preventScroll: true });
}

// ------------------------------------------------------------------ the « # » of the message box and the chips

let menu = null;
let pending = new Set(); // bases picked with « # » for the next message: sent as explicit
let active = 0;
let matches = [];
let hashAt = null;

function attach(b, explicit) {
  const conv = hooks.conv?.();
  if (!conv) return;
  conv.kb = [...new Set([...(conv.kb || []), b.id])].slice(0, D.LIMITS.turnBases);
  if (explicit) pending.add(b.id);
  hooks.saveConv?.();
  syncChips();
  announce(t("kb.attached", { name: b.name }));
}

function detach(id) {
  const conv = hooks.conv?.();
  if (!conv) return;
  conv.kb = (conv.kb || []).filter((x) => x !== id);
  pending.delete(id);
  hooks.saveConv?.();
  syncChips();
}

/** The chips of the bases the open conversation carries (its own, and its project's), above the message box. */
export function syncChips() {
  const form = $("composer");
  if (!form) return;
  let row = $("kb-chips");
  if (!row) {
    row = h("div", { id: "kb-chips", class: "kb-chips", hidden: true });
    form.insertBefore(row, $("attachments"));
  }
  list = D.readBases(store.get(D.KEY));
  const conv = hooks.conv?.();
  const bases = conv ? D.turnBases(list, conv) : [];
  const own = new Set(conv?.kb || []);
  row.hidden = !bases.length;
  row.replaceChildren(
    ...bases.map((b) =>
      h(
        "span",
        { class: `kb-chip${pending.has(b.id) ? " is-new" : ""}`, title: t("kb.chip", { name: b.name }) },
        h("span", { class: "kb-chip-hash", "aria-hidden": "true", text: "#" }),
        h("span", { class: "kb-chip-name", text: b.name }),
        own.has(b.id)
          ? h("button", { type: "button", class: "kb-chip-x", "aria-label": t("kb.chip.remove", { name: b.name }), title: t("kb.chip.remove", { name: b.name }), onclick: () => detach(b.id) }, icon("cross"))
          : h("span", { class: "kb-chip-proj", text: t("kb.chip.project") }),
      ),
    ),
  );
}

function closeMenu() {
  if (!menu) return;
  menu.hidden = true;
  hashAt = null;
  const el = hooks.input?.();
  el?.removeAttribute("aria-activedescendant");
  if (el && $("slash-menu")?.hidden) {
    el.setAttribute("aria-expanded", "false");
    el.removeAttribute("aria-controls");
  }
}

function drawMenu() {
  const el = hooks.input?.();
  if (!menu) {
    menu = h("div", { id: "kb-menu", class: "slash kb-menu", hidden: true });
    $("slash-menu")?.before(menu);
  }
  const rows = matches.map((b, i) =>
    h(
      "li",
      { role: "option", id: `kb-opt-${i}`, class: i === active ? "is-active" : "", "aria-selected": String(i === active), onmousedown: (e) => (e.preventDefault(), pick(i)) },
      h("span", { class: "chip-icon kb-menu-hash", "aria-hidden": "true", text: "#" }),
      h("span", { class: "slash-title kb-menu-name", text: b.name }),
      h("span", { class: "slash-hint", text: t("kb.hash.meta", { docs: plural(b.docs.length, "kb.docs.one", "kb.docs"), passages: plural(D.basePassages(b), "kb.passages.one", "kb.passages") }) }),
    ),
  );
  const create = h(
    "li",
    { role: "option", id: `kb-opt-${matches.length}`, class: `slash-more${active === matches.length ? " is-active" : ""}`, "aria-selected": String(active === matches.length), onmousedown: (e) => (e.preventDefault(), pick(matches.length)) },
    h("span", { class: "chip-icon" }, icon("chevron")),
    h("span", { class: "slash-title", text: t("kb.hash.create") }),
  );
  menu.replaceChildren(
    h("p", { class: "eyebrow", text: matches.length ? t("kb.hash.title") : t("kb.hash.none") }),
    h("ul", { role: "listbox", id: "kb-list", "aria-label": t("kb.hash.title") }, rows, create),
  );
  menu.hidden = false;
  el.setAttribute("aria-expanded", "true");
  el.setAttribute("aria-controls", "kb-list");
  el.setAttribute("aria-activedescendant", `kb-opt-${active}`);
}

function pick(i) {
  const el = hooks.input?.();
  const at = hashAt;
  closeMenu();
  if (!el || !at) return;
  const b = matches[i];
  el.value = (el.value.slice(0, at.start) + el.value.slice(at.end)).replace(/^\s+/, "");
  el.dispatchEvent(new Event("input", { bubbles: true }));
  if (!b) {
    hooks.showView?.("knowledge");
    return;
  }
  attach(b, true);
  el.focus();
}

function onInput() {
  const el = hooks.input?.();
  if (!el) return;
  list = D.readBases(store.get(D.KEY));
  const q = D.hashQuery(el.value, el.selectionStart ?? el.value.length);
  if (!q || el.value.trimStart().startsWith("/")) return closeMenu();
  hashAt = q;
  matches = D.matchBases(list, q.q);
  active = 0;
  drawMenu();
}

function onKey(e) {
  if (!menu || menu.hidden || !hashAt) return;
  const n = matches.length + 1;
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    e.stopImmediatePropagation();
    active = (active + (e.key === "ArrowDown" ? 1 : n - 1)) % n;
    drawMenu();
  } else if (e.key === "Enter" || e.key === "Tab") {
    e.preventDefault();
    e.stopImmediatePropagation();
    pick(active);
  } else if (e.key === "Escape") {
    e.preventDefault();
    e.stopImmediatePropagation();
    closeMenu();
  }
}

let wired = false;
function wireComposer() {
  const el = hooks.input?.();
  if (wired || !el) return;
  wired = true;
  el.addEventListener("keydown", onKey, true); // before the message box's own keys (send, the « / » menu)
  el.addEventListener("input", onInput);
  el.addEventListener("blur", () => setTimeout(closeMenu, 120));
}

/** What the turn carries: the bases attached and the passages preselected here for the message's words. */
export async function turnPayload(conv, resend = false) {
  list = D.readBases(store.get(D.KEY));
  const bases = D.turnBases(list, conv);
  if (!bases.length) return {};
  const users = (conv.turns || []).filter((x) => x.role === "user");
  const words = String(users[users.length - 1]?.content || "");
  const previous = String(users[users.length - 2]?.content || "").slice(0, 400);
  const explicit = !resend && bases.some((b) => pending.has(b.id));
  pending = new Set();
  syncChips();
  const passages = await passagesOf(bases).catch(() => []);
  return D.turnPayload(bases, passages, words, { explicit, previous });
}

// ------------------------------------------------------------------ the viewer

export async function openViewer({ base, doc, passage }) {
  await styled;
  list = D.readBases(store.get(D.KEY));
  const b = list.find((x) => x.id === base);
  const d = b?.docs.find((x) => x.id === doc);
  const dialog = dialogShell("kb-viewer", d ? d.name : t("kb.title"));
  dialog.returnTo = document.activeElement;
  const close = h("button", { class: "btn btn-quiet btn-icon btn-small cx-dialog-x", type: "button", "aria-label": t("kb.viewer.close"), title: t("kb.viewer.close"), onclick: () => dialog.close() }, icon("cross"));
  if (!d) {
    dialog.append(h("header", { class: "cx-dialog-head" }, h("h2", { class: "cx-dialog-title", text: t("kb.title") }), close), h("p", { class: "cx-dialog-text", text: t("kb.viewer.missing") }));
    document.body.append(dialog);
    dialog.showModal();
    return dialog;
  }
  const passages = ((await get("passages", `${b.id}/${d.id}`).catch(() => null)) || []).slice();
  const file = await get("files", `${b.id}/${d.id}`).catch(() => null);
  const parts = [...new Set(passages.map((p) => p.part))].sort((x, y) => x - y);
  const cited = passages.find((p) => p.id === passage);
  let at = Math.max(0, parts.indexOf(cited ? cited.part : parts[0]));
  const head = h("p", { class: "kb-viewer-where", "aria-live": "polite" });
  const textBox = h("div", { class: "kb-viewer-text", tabindex: "0" });
  const prev = button("btn-outline btn-small btn-icon kb-up", "down", t("kb.viewer.prev"), () => show(at - 1));
  const next = button("btn-outline btn-small btn-icon", "down", t("kb.viewer.next"), () => show(at + 1));
  // the original file, kept on this device: downloaded (a page of Bird embeds no document viewer, CSP), the section
  // shown here says where to look in it (« p. 4 »)
  const original = file?.blob
    ? button("btn-quiet btn-small kb-original", "download", t("kb.viewer.original"), () => download(d.name, file.type || "application/octet-stream", file.blob))
    : null;
  function show(i) {
    at = Math.max(0, Math.min(parts.length - 1, i));
    const own = passages.filter((p) => p.part === parts[at]).sort((x, y) => (x.at || 0) - (y.at || 0));
    head.textContent = own[0]?.label || "";
    textBox.replaceChildren(
      ...own.map((p) =>
        p.id === passage
          ? h("mark", { class: "kb-cited", id: "kb-cited" }, h("span", { class: "sr-only", text: `${t("kb.viewer.cited")} : ` }), p.text)
          : h("p", { class: "kb-pass", text: p.text }),
      ),
    );
    prev.disabled = at <= 0;
    next.disabled = at >= parts.length - 1;
    requestAnimationFrame(() => {
      const m = textBox.querySelector("#kb-cited");
      textBox.scrollTop = m ? Math.max(0, m.offsetTop - 8) : 0; // .kb-viewer-text is the marks' offset parent
    });
  }
  dialog.append(
    h("header", { class: "cx-dialog-head" }, h("h2", { class: "cx-dialog-title", text: d.name }), close),
    head,
    textBox,
    h("div", { class: "kb-viewer-acts" }, prev, next, original),
  );
  document.body.append(dialog);
  dialog.showModal();
  show(at);
  return dialog;
}

// ------------------------------------------------------------------ « Bird sur mesure »

async function dsLoad(baseId) {
  if (ui.ds?.base === baseId) return ui.ds;
  const kept = (await get("datasets", baseId).catch(() => null)) || {};
  ui.ds = { base: baseId, kind: kept.kind || "qa", per: kept.per || 2, pairs: Array.isArray(kept.pairs) ? kept.pairs : [], done: kept.done || 0, generator: kept.generator || "", running: null, failed: false };
  return ui.ds;
}
const dsSave = () => put("datasets", ui.ds.base, { kind: ui.ds.kind, per: ui.ds.per, pairs: ui.ds.pairs, done: ui.ds.done, generator: ui.ds.generator }).catch(() => null);

async function dsSources(b) {
  return (await passagesOf([b])).map((p) => ({ ...p, base_name: b.name }));
}

async function propose(b, extract = false) {
  const ds = ui.ds;
  const all = await dsSources(b);
  const batches = [];
  for (let i = ds.done; i < all.length && batches.length < 10; i += 6) batches.push(all.slice(i, i + 6));
  ds.running = { i: 0, n: batches.length, stop: false };
  ds.failed = false;
  renderPage();
  for (const batch of batches) {
    if (ds.running.stop) break;
    ds.running.i += 1;
    const el = document.querySelector(".kb-ds-run-text");
    if (el) el.textContent = t("kb.ds.running", { i: ds.running.i, n: ds.running.n });
    try {
      const got = await post("/api/knowledge/dataset/propose", {
        passages: batch.map((p) => ({ base: p.base, doc: p.doc, id: p.id, part: p.part || 0, label: p.label || "", head: p.head || "", at: p.at || 0, text: p.text.slice(0, 2000), base_name: b.name, doc_name: p.doc_name })),
        per: ds.per,
        kind: ds.kind,
        lang: state.prefs.lang === "en" ? "en" : "fr",
        extract,
      });
      ds.generator = got.generator?.mode || "model";
      for (const p of got.pairs) ds.pairs.push({ q: p.q, a: p.a, source: p.source, issues: p.issues || [], by: ds.generator });
      ds.done += batch.length;
      await dsSave();
    } catch {
      ds.failed = true;
      break;
    }
  }
  ds.running = null;
  renderPage();
}

async function check(b) {
  const ds = ui.ds;
  if (!ds.pairs.length) return;
  const sources = (await dsSources(b)).filter((p) => ds.pairs.some((x) => x.source === D.sourceKey(p)));
  try {
    const got = await post("/api/knowledge/dataset/check", { pairs: ds.pairs.map(({ q, a, source }) => ({ q, a, source })), sources: sources.map(srcOut), lang: state.prefs.lang === "en" ? "en" : "fr" });
    got.issues.forEach((x, i) => (ds.pairs[i].issues = x));
    await dsSave();
    renderPage();
    announce(t("kb.ds.checked", { ready: got.readiness.ready, n: ds.pairs.length }));
  } catch {
    toast(t("kb.ds.model.failed"), "error");
  }
}

const srcOut = (p) => ({ base: p.base, doc: p.doc, id: p.id, part: p.part || 0, label: p.label || "", head: p.head || "", at: p.at || 0, text: p.text.slice(0, 2000), base_name: p.base_name || "", doc_name: p.doc_name || "" });

async function exportSet(b, form) {
  const ds = ui.ds;
  const f = new FormData(form);
  const holder = String(f.get("holder") || "").trim();
  if (!f.get("owns") || !holder) return toast(t("kb.ds.export.need"), "error");
  const sources = (await dsSources(b)).filter((p) => ds.pairs.some((x) => x.source === D.sourceKey(p)));
  try {
    const blob = await post(
      "/api/knowledge/dataset/export",
      {
        pairs: ds.pairs.map(({ q, a, source }) => ({ q, a, source })),
        sources: sources.map(srcOut),
        lang: state.prefs.lang === "en" ? "en" : "fr",
        name: String(f.get("name") || b.name).trim() || b.name,
        holder,
        licence: String(f.get("licence") || "own"),
        owns: true,
        system: String(f.get("system") || ""),
        generator: ds.pairs.some((x) => x.by === "model") ? "model" : ds.pairs.some((x) => x.by === "extraction") ? "extraction" : "person",
      },
      true,
    );
    download(`${(String(f.get("name") || b.name).trim() || "bird-dataset").replace(/[^A-Za-z0-9._ -]+/g, "").replace(/\s+/g, "-") || "bird-dataset"}.zip`, "application/zip", blob);
    toast(t("kb.ds.export.done", { n: ds.pairs.filter((x) => !(x.issues || []).length).length }));
  } catch (e) {
    toast(t(e.code === "kb_nothing_ready" ? "kb.ds.export.nothing" : "kb.ds.export.need"), "error");
  }
}

function pairCard(b, p, i, docs) {
  const ds = ui.ds;
  const [, docId, pid] = p.source.split("/");
  const doc = docs.get(docId);
  const issues = p.issues || [];
  const edit = (key) => (e) => {
    p[key] = e.target.value;
    p.by = p.by === "person" ? "person" : p.by;
    p.issues = null;
    dsSave();
  };
  const qId = `kb-q-${i}`;
  const aId = `kb-a-${i}`;
  return h(
    "li",
    { class: `kb-pair${issues.length ? " has-issue" : p.issues ? " is-ok" : ""}` },
    h("div", { class: "kb-pair-head" }, h("span", { class: "kb-pair-n num", text: String(i + 1) }), h("span", { class: `kb-pair-state${issues.length ? " is-bad" : p.issues ? " is-ok" : ""}`, text: issues.length ? `${issues.length} !` : p.issues ? t("kb.ds.ok") : "" }), button("btn-quiet btn-icon btn-small", "trash", t("kb.ds.remove"), () => (ds.pairs.splice(i, 1), dsSave(), renderPage()))),
    h("label", { class: "kb-label", for: qId, text: ds.kind === "instruction" ? t("kb.ds.q.instruction") : t("kb.ds.q") }),
    h("textarea", { id: qId, class: "kb-input kb-q", rows: "2", maxlength: "600", oninput: edit("q") }, p.q),
    h("label", { class: "kb-label", for: aId, text: t("kb.ds.a") }),
    h("textarea", { id: aId, class: "kb-input kb-a", rows: "3", maxlength: "3000", oninput: edit("a") }, p.a),
    issues.length ? h("ul", { class: "kb-issues" }, issues.map((x) => h("li", { text: t(`kb.ds.issue.${x.code}`, { detail: x.detail || "" }) }))) : null,
    h(
      "p",
      { class: "kb-pair-src" },
      h("button", { type: "button", class: "kb-link", text: t("kb.ds.source", { doc: doc?.name || "?", label: pid }), onclick: () => openViewer({ base: b.id, doc: docId, passage: pid }) }),
      h("span", { class: "kb-pair-by", text: t(`kb.ds.gen.${p.by || "model"}`) }),
    ),
  );
}

async function datasetPanel() {
  list = D.readBases(store.get(D.KEY));
  const usable = list.filter((b) => b.docs.length);
  if (!usable.length) return [h("p", { class: "kb-empty-line", text: t("kb.ds.nobase") })];
  const chosen = usable.find((b) => b.id === ui.ds?.base) || usable[0];
  const ds = await dsLoad(chosen.id);
  const docs = new Map(chosen.docs.map((d) => [d.id, d]));
  const select = (id, label, value, options, onchange) =>
    h("div", { class: "kb-field" }, h("label", { class: "kb-label", for: id, text: label }), h("select", { id, class: "kb-input", onchange }, options.map(([v, text]) => h("option", { value: v, selected: v === value, text }))));
  const total = D.basePassages(chosen);
  const ready = ds.pairs.filter((x) => Array.isArray(x.issues) && !x.issues.length).length;
  const r = D.readiness(ready);
  const pct = Math.min(100, Math.round((ready / D.READY.solid) * 100));
  const controls = h(
    "div",
    { class: "kb-ds-controls" },
    select("kb-ds-base", t("kb.ds.base"), chosen.id, usable.map((b) => [b.id, b.name]), (e) => ((ui.ds = null), dsLoad(e.target.value).then(renderPage))),
    select("kb-ds-kind", t("kb.ds.kind"), ds.kind, [["qa", t("kb.ds.kind.qa")], ["instruction", t("kb.ds.kind.instruction")]], (e) => ((ds.kind = e.target.value), dsSave())),
    select("kb-ds-per", t("kb.ds.per"), String(ds.per), [["1", "1"], ["2", "2"], ["3", "3"]], (e) => ((ds.per = Number(e.target.value)), dsSave())),
  );
  const run = ds.running
    ? h("div", { class: "kb-ds-run", role: "status" }, h("span", { class: "kb-ds-run-text", text: t("kb.ds.running", { i: ds.running.i, n: ds.running.n }) }), button("btn-quiet btn-small", "", t("kb.ds.stop"), () => (ds.running.stop = true)))
    : h(
        "div",
        { class: "kb-ds-acts" },
        ds.done < total ? button("btn-primary btn-small", "spark", ds.done ? t("kb.ds.more") : t("kb.ds.propose"), () => propose(chosen), { "data-act": "kb-propose" }) : null,
        ds.pairs.length ? button("btn-outline btn-small", "", t("kb.ds.check"), () => check(chosen), { "data-act": "kb-check" }) : null,
        button("btn-quiet btn-small", "", t("kb.ds.add"), () => {
          const first = (ds.pairs[ds.pairs.length - 1] || {}).source;
          ds.pairs.push({ q: "", a: "", source: first || "", issues: null, by: "person" });
          dsSave();
          renderPage();
        }),
        ds.pairs.length
          ? button("btn-quiet btn-small", "trash", t("kb.ds.clear"), async () => {
              if (!(await confirmDialog({ title: t("kb.ds.clear.title", { n: ds.pairs.length }), text: t("kb.ds.clear.text"), ok: t("kb.ds.clear"), cancel: t("kb.cancel") }))) return;
              Object.assign(ds, { pairs: [], done: 0 });
              dsSave();
              renderPage();
            })
          : null,
      );
  const meter = h(
    "section",
    { class: "kb-ready", "aria-labelledby": "kb-ready-h" },
    h("h3", { id: "kb-ready-h", class: "kb-ready-h", text: t("kb.ds.ready.title") }),
    h("p", { class: "kb-ready-count num", text: t("kb.ds.count", { ready, n: ds.pairs.length }) }),
    h(
      "div",
      { class: "kb-meter", role: "meter", "aria-valuemin": "0", "aria-valuemax": String(D.READY.solid), "aria-valuenow": String(ready), "aria-label": t("kb.ds.ready.title") },
      h("span", { class: "kb-meter-fill", style: null, "data-pct": String(pct) }),
      ["try", "good"].map((k) => h("span", { class: `kb-meter-tick kb-tick-${k}`, "aria-hidden": "true" })),
    ),
    h("p", { text: t(`kb.ds.ready.${r.level}`, { need: r.next ? r.next - ready : 0 }) }),
    h("p", { class: "kb-doc-meta", text: t("kb.ds.ready.steps", { try: D.READY.try, good: D.READY.good, solid: D.READY.solid }) }),
    h("p", { class: "kb-doc-meta", text: t("kb.ds.ready.next") }),
  );
  meter.querySelector(".kb-meter-fill").style.width = `${pct}%`;
  const notes = [];
  if (ds.generator === "extraction") notes.push(h("p", { class: "kb-note", text: t("kb.ds.extract") }));
  if (ds.failed)
    notes.push(h("p", { class: "kb-note is-bad", role: "alert" }, t("kb.ds.model.failed"), " ", button("btn-outline btn-small", "", t("kb.ds.use.extract"), () => propose(chosen, true))));
  const form = h(
    "form",
    { class: "kb-export", onsubmit: (e) => (e.preventDefault(), exportSet(chosen, e.currentTarget)) },
    h("h3", { class: "kb-ready-h", text: t("kb.ds.export") }),
    h("div", { class: "kb-field" }, h("label", { class: "kb-label", for: "kb-x-name", text: t("kb.ds.export.name") }), h("input", { id: "kb-x-name", name: "name", class: "kb-input", maxlength: "80", value: chosen.name })),
    h("div", { class: "kb-field" }, h("label", { class: "kb-label", for: "kb-x-holder", text: t("kb.ds.export.holder") }), h("input", { id: "kb-x-holder", name: "holder", class: "kb-input", maxlength: "120", placeholder: t("kb.ds.export.holder.ph") })),
    h(
      "div",
      { class: "kb-field" },
      h("label", { class: "kb-label", for: "kb-x-licence", text: t("kb.ds.export.licence") }),
      h("select", { id: "kb-x-licence", name: "licence", class: "kb-input" }, ["own", "employer", "cc-by", "cc-by-sa", "cc0", "other"].map((v) => h("option", { value: v, text: t(`kb.ds.licence.${v}`) }))),
    ),
    h("div", { class: "kb-field" }, h("label", { class: "kb-label", for: "kb-x-system", text: t("kb.ds.export.system") }), h("input", { id: "kb-x-system", name: "system", class: "kb-input", maxlength: "1000", placeholder: t("kb.ds.export.system.ph") })),
    h("label", { class: "kb-owns", for: "kb-x-owns" }, h("input", { id: "kb-x-owns", name: "owns", type: "checkbox", value: "1" }), h("span", { text: t("kb.ds.export.owns") })),
    h("p", { class: "kb-doc-meta", text: t("kb.ds.format") }),
    h("button", { class: "btn btn-primary", type: "submit", disabled: !ready, "data-act": "kb-export", text: t("kb.ds.export.go") }),
  );
  return [
    controls,
    run,
    ...notes,
    meter,
    ds.pairs.length ? h("ol", { class: "kb-pairs" }, ds.pairs.map((p, i) => pairCard(chosen, p, i, docs))) : h("p", { class: "kb-empty-line", text: t("kb.ds.empty") }),
    ds.pairs.length ? form : null,
  ];
}
