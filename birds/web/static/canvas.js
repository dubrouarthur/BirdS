// Versioned canvas for decks, documents, code and sheets (birds/canvas/dsl.py).
// Security: model and user text only ever reaches the page as text nodes (textContent), or through the chat's
// Markdown renderer (markdown.js, escaped). Code runs only in the sandboxed /canvas/frame (no network, opaque
// origin). Pictures are blob: URLs made from bytes the server re-encoded.
import {
  announce,
  b64ToBytes,
  button,
  copyText,
  download,
  h,
  icon,
  smooth,
  state,
  t,
  toast,
} from "./core.js";
import { STRINGS } from "./i18n.js";
import { CANVAS_STRINGS } from "./canvas-i18n.js";
import { GIT_STRINGS, projectMedia } from "./canvas-git-data.js";
import { DECK_THEMES } from "./personal-data.js";
import { noteHabit } from "./personal.js"; // a deck theme chosen by hand: a click counted, never a word
import { renderMarkdown } from "./markdown.js";
import { chartSvg } from "./previews.js";
import { renderChart } from "./chart.js";
import { flowSvg, parseFlow } from "./canvas-flow.js";
import { cleanQuery, missingPictures } from "./canvas-pictures.js";
import * as sheet from "./canvas-sheet.js";
import * as cc from "./canvas-code.js";
import { previewResources, resourcePicker } from "./canvas-resources.js";
import { GLOBAL_SPEC, VENDOR_BASE } from "./canvas-vendor.js";
import { THREE_FILES } from "./vendor/three/manifest.js";
import * as cm from "./canvas-media.js";
import { mediaWithin } from "./made-data.js"; // the open deliverable's pictures, sent with a message that names a format
import * as kept from "./keep.js";
import { highlight } from "./richcode.js";
import { hasInline, inlineSpans } from "./canvas-inline.js";
import { hasRichMarks, markRuns } from "./canvas-marks.js"; // a document's italic, underline, links
import { branchMoves } from "./canvas-branch.js";
import { autoCanvas, excelTwin, interruptedCode } from "./conversation-data.js";
import { popShift, roveIndex } from "./canvas-keys.js";
import { addVersion, canUndo } from "./canvas-history.js";
import { autoGit, chipOf, sameFiles } from "./canvas-autogit.js"; // every page Bird writes becomes a project by itself
import { publishChip, publishStrip } from "./canvas-publish-chip.js"; // « Publier » (empty until set up)
import { diffBlocks } from "./canvas-docdiff.js";
import { ariaKeys, isMac, keyLabel, outline, panelCommand, shortcutGroups, withKeys } from "./canvas-shortcuts.js";
import { countMatches, docStats, matcher, replaceAll, toggleMark } from "./canvas-find.js";
import * as pages from "./canvas-doc.js";
import {
  CATALOGUE,
  columnsOf,
  compatible,
  itemsOf,
  mainPart,
  pick as pickLayout,
  sizeKey,
} from "./canvas-layouts.js";
import * as gridjs from "./canvas-grid.js";

Object.assign(STRINGS.fr, CANVAS_STRINGS.fr);
Object.assign(STRINGS.en, CANVAS_STRINGS.en);
Object.assign(STRINGS.fr, GIT_STRINGS.fr);
Object.assign(STRINGS.en, GIT_STRINGS.en);

const REF_TEXT_CHARS = 16000; // the text sent with a reference, panel closed (canvas_web.REF_TEXT_CHARS)
const HELD_DOC_CHARS = 300000; // the deliverable a phone sends whole, sheet closed (canvas_web.MAX_DOC_CHARS: 400 000)
const PALETTES = {
  corporate: ["1E5BD8", "0B1B3F", "0F9E7A", "C27A2C", "7C83F2", "586078"],
  modern: ["0D9488", "6366F1", "111827", "B3611F", "A58418", "64748B"],
  warm: ["C2410C", "3B1F14", "A58418", "9A6B4F", "4E8F57", "7C6A5E"],
  forest: ["2E7D52", "12301F", "5B7BB8", "A58418", "B3611F", "5C6B61"],
  night: ["5B8DEF", "A78BFA", "5BD69B", "F2B25C", "7FA4EE", "9AA4BC"],
  atlas: ["006962", "DE671C", "3457A4", "883859", "66873E", "455459"],
  iris: ["5D42BD", "00766F", "BD543D", "31497E", "AD497F", "645D74"],
  print: ["B6321E", "272724", "326477", "9E7429", "50644C", "785A8D"],
  rosewood: ["982753", "176D6D", "B06D36", "4A5798", "684A65", "756257"],
  tide: ["154FC0", "008272", "AD483A", "6E4BA4", "B47B1A", "465669"],
  citron: ["4C6417", "275B98", "B74D29", "723866", "0E7573", "8C621C"],
  sienna: ["A04124", "1A6895", "697732", "693D79", "167266", "99601C"],
  lagoon: ["006C72", "B94916", "4D4BAC", "926421", "994977", "30794B"],
  alpine: ["146243", "2368A0", "B4552C", "69559F", "907015", "9C406A"],
  dune: ["925110", "1B7577", "7A4177", "A93627", "507328", "2F5593"],
  prism: ["4332C1", "A72866", "05796A", "A2580D", "0761A7", "7D438E"],
  signal: ["C03016", "1E4685", "0F766F", "88387C", "936218", "5A6924"],
  linen: ["475F3E", "974C32", "225D7C", "895980", "95670E", "066F66"],
  orchid: ["8E2868", "1A7874", "5848A1", "A3541B", "587223", "226590"],
  copper: ["974525", "146374", "5650A1", "8C670B", "9C4167", "33733D"],
};

let handlers = {
  send: () => {},
  headers: () => ({}),
  save: () => {},
  busy: () => false,
  mode: () => "demo",
};
let conv = null; // the conversation shown
let panel = null; // the <aside> element
let view = {
  aid: null,
  tab: null,
  sel: null,
  chart: null,
  console: [],
  drafts: {},
};
let target = null; // « Demander à Bird » on one block: sent with the next message only
let returnFocus = null;

export function setup(h_) {
  handlers = { ...handlers, ...h_ };
  cm.reset(kept, lighten);
  window.addEventListener("message", onFrameMessage);
  watchCiteTips();
  window.addEventListener("keydown", (e) => {
    if (!panel || panel.hidden || e.defaultPrevented) return;
    // Ctrl+F with the focus in a document or a deck: Bird's own find and replace (the browser's cannot replace)
    if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "f" && findable() &&
        panel.contains(document.activeElement)) {
      e.preventDefault();
      return toggleFind(true);
    }
    // Ctrl+S, Ctrl+P, Ctrl+Alt+Maj+H, « ? » with the focus in the panel: its own commands (canvas-shortcuts.js)
    if (panel.contains(document.activeElement)) {
      const el = document.activeElement;
      const typing = !!el?.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el?.tagName || "");
      const cmd = panelCommand(e, { editing: typing });
      if (cmd && panelKey(cmd, el)) return e.preventDefault();
    }
    if (e.key !== "Escape") return rove(e);
    if (selBar && !selBar.hidden) {
      // the bar over selected words goes first (the words stay selected: Escape again closes the panel)
      e.preventDefault();
      return hideSelBar();
    }
    const el = document.activeElement;
    const inside = panel.contains(el);
    if (!inside && !isModal()) return; // on a laptop, Escape in the composer is the chat's (stop an answer)
    // the « Demander à Bird » field is a popover: Escape closes it (and gives focus back to its button)
    const inPop = inside && !!el?.closest?.(".cv-pop:not([hidden])");
    if (inside && !inPop && (el?.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el?.tagName || "")))
      return; // something is being edited: its own Escape (cancel, leave the field) comes first
    if (panel.querySelector(".cv-pop:not([hidden]), .is-more")) {
      e.preventDefault();
      return closePops(null, true);
    }
    const more = panel.querySelector(".cv-sheet-tools.is-open");
    if (more) {
      e.preventDefault();
      return sheetMoreSet(more, false, true);
    }
    if (sheetFull) {
      e.preventDefault();
      return setSheetFull(false);
    }
    close();
  });
  document.addEventListener("selectionchange", selectionAsk);
  // the bar follows nothing on a scroll: it goes (a new selection brings it back)
  document.addEventListener("scroll", (e) => selBar && !selBar.hidden && !selBar.contains(e.target) && hideSelBar(), true);
  narrowMq()?.addEventListener?.("change", () => {
    if (isModal()) sheetFull = false; // a phone or a tablet: the sheet is full screen anyway
    panel?.classList.toggle("is-full", sheetFull);
    setModal(isOpen() && (isModal() || sheetFull));
    fitWidth(); // the divider shows beside the chat only, never over the full-screen sheet
  });
  // a menu of the panel (versions, themes, download, a block's) closes on a press anywhere else
  document.addEventListener(
    "pointerdown",
    (e) => {
      const more = panel?.querySelector(".cv-sheet-tools.is-open");
      if (more && !more.contains(e.target)) sheetMoreSet(more, false);
      if (!panel || panel.hidden || !panel.querySelector(".cv-pop:not([hidden]):not(.is-inline)")) return;
      if (e.target?.closest?.(".cv-menu-wrap, .cv-pop")) return;
      closePops(e.target);
    },
    true,
  );
}

// — words selected → « Demander à Bird »

// Keep the fixed selection bar outside the panel's size container. The server verifies target + quote.
let selBar = null;
let selAt = null; // {aid, block, quote}
let selTimer = 0;

/** The block a node belongs to (a section of a document, a slide), or null (the document's own title, the cover). */
function blockOfNode(node) {
  const el = node?.nodeType === 1 ? node : node?.parentElement;
  if (!el || !panel?.contains(el)) return null;
  const slide = el.closest(".cv-slide-wrap[data-block]");
  if (slide) return slide.dataset.block;
  const part = el.closest("[data-part]");
  if (part) return part.dataset.part.split(":")[0];
  const path = el.closest("[data-path]")?.dataset.path || "";
  const id = path.split(":")[0];
  return path.includes(":") && id ? id : el.closest(".cv-sec-head[data-bid]")?.dataset.bid || null;
}

function hideSelBar() {
  if (selBar) selBar.hidden = true;
  selAt = null;
}

function selectionAsk() {
  clearTimeout(selTimer);
  selTimer = setTimeout(placeSelBar, 120);
}

function placeSelBar() {
  if (selBar && selBar.contains(document.activeElement)) return; // the person is typing in the bar
  const a = art(view.aid);
  const doc = current(a);
  const sel = window.getSelection?.();
  if (!panel || panel.hidden || !a || a.draft || viewingOld(a) || view.diff || !doc || !["doc", "deck"].includes(doc.kind) ||
      !sel?.rangeCount || sel.isCollapsed)
    return hideSelBar();
  const range = sel.getRangeAt(0);
  const host = range.commonAncestorContainer;
  const el = host.nodeType === 1 ? host : host.parentElement;
  if (!el?.closest(".cv-body") || el.closest(".cv-pm-host, input, textarea, .cv-pop, .cv-block-tools")) return hideSelBar();
  const block = blockOfNode(range.startContainer);
  const quote = sel.toString().replace(/\s+/g, " ").trim().slice(0, 600);
  if (!block || block !== blockOfNode(range.endContainer) || quote.length < 2) return hideSelBar();
  selAt = { aid: a.aid, block, quote };
  const bar = selBarEl();
  bar.hidden = false;
  bar.classList.remove("is-asking");
  bar.querySelector("form").hidden = true;
  const r = range.getBoundingClientRect();
  const p = panel.getBoundingClientRect();
  const w = bar.offsetWidth;
  const hgt = bar.offsetHeight;
  const touch = !finePointer(); // a phone's own selection menu sits above the words: the bar goes under them
  let top = touch ? r.bottom + 10 : r.top - hgt - 8;
  if (top < p.top + 4) top = r.bottom + 8;
  if (top + hgt > window.innerHeight - 4) top = Math.max(4, r.top - hgt - 8);
  const left = Math.min(Math.max(r.left + r.width / 2 - w / 2, p.left + 8), p.right - w - 8);
  bar.style.top = `${Math.round(top)}px`;
  bar.style.left = `${Math.round(Math.max(4, left))}px`;
}

function selBarEl() {
  if (selBar?.isConnected) return selBar;
  const keep = (e) => e.preventDefault(); // a press on the bar keeps the words selected
  const form = h(
    "form",
    {
      class: "cv-selbar-form",
      hidden: true,
      onsubmit: (e) => {
        e.preventDefault();
        const text = form.querySelector("input").value.trim();
        if (!text || !selAt) return;
        if (handlers.busy()) return toast(t("cv.ask.busy"), "error");
        target = { ...selAt };
        form.querySelector("input").value = "";
        hideSelBar();
        window.getSelection()?.removeAllRanges();
        handlers.send(text);
      },
    },
    h("p", { class: "cv-selbar-quote", "aria-hidden": "true" }),
    h("label", { class: "sr-only", for: "cv-selbar-input", text: t("cv.sel.placeholder") }),
    h("input", { id: "cv-selbar-input", type: "text", maxlength: "600", placeholder: t("cv.sel.placeholder"), autocomplete: "off" }),
    button("btn-primary btn-small btn-icon", "send", t("cv.ask.send"), null, { type: "submit" }),
  );
  form.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      hideSelBar();
    }
  });
  const ask = button("btn-quiet btn-small cv-selbar-ask", "spark", t("cv.ask"), () => {
    selBar.classList.add("is-asking");
    // the words the request is about, shown above the field (as a reply quotes a message)
    form.querySelector(".cv-selbar-quote").textContent = selAt ? `« ${selAt.quote.length > 80 ? `${selAt.quote.slice(0, 78)}…` : selAt.quote} »` : "";
    form.hidden = false;
    form.querySelector("input").focus();
  }, { "data-k": "sel-ask" });
  const copy = button("btn-quiet btn-small btn-icon cv-selbar-copy", "copy", t("cv.sel.copy"), () => {
    if (selAt) copyText(selAt.quote, t("cv.copied"));
    hideSelBar();
  }, { "data-k": "sel-copy" });
  for (const b of [ask, copy]) b.addEventListener("mousedown", keep);
  selBar = h("div", { class: "cv-selbar", role: "toolbar", "aria-label": t("cv.sel.bar"), hidden: true }, ask, copy, form);
  document.body.append(selBar);
  return selBar;
}

/** A panel command from the keyboard; true when it was the panel's (the browser's own is then prevented). */
function panelKey(cmd, el) {
  const a = art(view.aid);
  const doc = current(a);
  if (!a || !doc) return false;
  if (cmd === "help") {
    showKeys(doc.kind);
    return true;
  }
  if (cmd === "compare") {
    toggleDiff(!view.diff);
    return true;
  }
  if (cmd === "print") {
    if (doc.kind !== "doc" && doc.kind !== "deck") return false; // a sheet, code: the browser's own
    exportAs(doc, "pdf");
    return true;
  }
  // « save »: every change is already a version; Ctrl+S ends the typing in progress (it becomes its version) and
  // says so, instead of the browser saving this page as a file
  if (editing?.ed) editing.ed.flush();
  else if (el?.isContentEditable && el.closest(".cv-body")) {
    const k = focusPath(el);
    el.blur(); // the field's own « leave »: its text becomes a version
    if (k) restorePath(k);
  } else if (el?.matches?.(".cv-title-input")) el.blur();
  else if (doc.kind === "code") {
    // code typed in the editor: Ctrl+S is « Appliquer » (the preview runs it, a version keeps it)
    const apply = panel.querySelector('[data-k="apply"]:not(:disabled)');
    if (apply) {
      apply.click();
      restorePath("code");
    }
  }
  const now = art(view.aid);
  if (!now?.versions.length) return true;
  const msg = t("cv.saved", { n: now.versions.at(-1).n });
  toast(msg, "info", { ms: 2500 });
  announce(msg);
  return true;
}

// On phones and tablets the panel is a full-screen sheet over the chat: a modal. What is behind it is inert (no
// focus, no screen-reader reach), focus moves into it, and Escape closes it wherever focus is.
const narrowMq = () => globalThis.matchMedia?.("(max-width: 1000px)");
const isModal = () => !!narrowMq()?.matches;
let modalOn = false;

function setModal(on) {
  if (on === modalOn) return;
  modalOn = on;
  // full screen over the chat: a modal dialog for assistive tech; beside the chat, the <aside> it is
  if (panel) {
    if (on) {
      panel.setAttribute("role", "dialog");
      panel.setAttribute("aria-modal", "true");
    } else {
      panel.removeAttribute("role");
      panel.removeAttribute("aria-modal");
    }
  }
  for (const el of document.querySelectorAll(".app > :not(#canvas, .cv-resizer), body > .skip")) {
    if (on) {
      el.dataset.cvInert = el.inert ? "1" : "0"; // the drawer may already have made it inert (app.js)
      el.inert = true;
    } else if (el.dataset.cvInert !== undefined) {
      el.inert = el.dataset.cvInert === "1";
      delete el.dataset.cvInert;
    }
  }
}

// — store (on the conversation)

function store(c = conv) {
  if (!c) return { list: {}, active: null };
  if (!c.canvas || typeof c.canvas !== "object")
    c.canvas = { list: {}, active: null };
  c.canvas.list ||= {};
  return c.canvas;
}
const art = (aid, c = conv) => store(c).list[aid] || null;
const current = (a) => (a ? a.draft || a.versions[a.cur]?.doc || null : null);

// Pictures belong to one deliverable of one conversation and stay across a reload (canvas-media.js, IndexedDB).
function keepMedia(c, aid, entries) {
  cm.keepMedia(c, aid, entries).then((changed) => changed && handlers.save(c));
}
const mediaUrl = (id, doc = null, aid = view.aid) => cm.mediaUrl(conv, aid, id, doc?.media);
const mediaMeta = (doc, id, aid = view.aid) =>
  doc?.media?.[id] || cm.entryOf(conv, aid, id) || null;
/** The deliverable a document (one of its versions, or its draft) belongs to. */
const aidOf = (doc) =>
  Object.values(store().list).find((a) => a.draft === doc || a.versions.some((v) => v.doc === doc))?.aid ||
  view.aid;

/** Without IndexedDB (private window, storage full): a copy light enough to stay with the conversation. */
async function lighten(m) {
  const type = m.fmt === "png" ? "image/png" : "image/jpeg";
  const bmp = await createImageBitmap(new Blob([b64ToBytes(m.data)], { type }));
  for (const [side, q] of [[960, 0.72], [720, 0.66], [560, 0.6]]) {
    const out = await toJpeg(bmp, side, q);
    if (out.data.length <= cm.KEEP_INLINE_B64) return { ...m, ...out, fmt: "jpeg" };
  }
  return null;
}

async function toJpeg(bmp, side, quality) {
  const k = Math.min(1, side / Math.max(bmp.width, bmp.height));
  const w = Math.max(1, Math.round(bmp.width * k));
  const hh = Math.max(1, Math.round(bmp.height * k));
  const c = document.createElement("canvas");
  c.width = w;
  c.height = hh;
  c.getContext("2d").drawImage(bmp, 0, 0, w, hh);
  const blob = await new Promise((res) => c.toBlob(res, "image/jpeg", quality));
  const buf = new Uint8Array(await blob.arrayBuffer());
  let bin = "";
  for (let i = 0; i < buf.length; i += 0x8000)
    bin += String.fromCharCode(...buf.subarray(i, i + 0x8000));
  return { data: btoa(bin), w, h: hh };
}

function pushVersion(a, doc, label, changes = null, { owner = conv, ...opts } = {}) {
  const prev = a.versions.at(-1)?.doc;
  if (!changes && prev && doc.kind === "code") changes = cc.diffFiles(prev, doc);
  const out = addVersion(a, doc, label, { changes, ...opts });
  // Commit each code version, creating its repository on first use (docs/CODE_PROJECTS.md).
  if (doc.kind === "code" && !gitQuiet) {
    if (a.project?.id) gitSync(a, owner, opts.manual ? "manual" : "bird", prev, doc);
    else if (out?.v) {
      gitOwners.set(a, owner);
      autoProject.onVersion(a, out.v, lastWords(owner));
    }
  }
  return out;
}

// — code projects (git), canvas-git.js

let git = null;
let gitQuiet = false; // Already committed.
const gitTimers = new Map();
const gitWriting = new WeakSet();
const gitOwners = new WeakMap(); // artifact → originating chat
const gitPending = new Map(); // Only send changed files to preserve remote edits.
const loadGit = () => (git ? Promise.resolve(git) : import("./canvas-git.js").then((m) => (git = m)));
const lastWords = (c = conv) =>
  String((c?.turns || []).filter((x) => x.role === "user").at(-1)?.content || "").slice(0, 2000);
const gitFlushes = new Map(); // Undo flushes pending commits.

const autoProject = autoGit({
  config: () =>
    fetch("/api/code/project/config", {
      method: "POST",
      headers: { ...handlers.headers(), "Content-Type": "application/json" },
      body: "{}",
    }).then((r) => (r.ok ? r.json() : null)),
  loadGit,
  ctxFor: (a, files) => gitCtx(a, gitOwners.get(a), files),
  filesOf: (doc) => cc.filesOf(doc),
  save: a => handlers.save(gitOwners.get(a)),
});

function gitSync(a, c, source, prev, doc) {
  const before = new Map(prev ? cc.filesOf(prev).map((f) => [f.name, f.text]) : []);
  const names = gitPending.get(a.aid) || new Set();
  for (const f of cc.filesOf(doc)) if (before.get(f.name) !== f.text) names.add(f.name);
  gitPending.set(a.aid, names);
  if (!names.size) return;
  clearTimeout(gitTimers.get(a.aid));
  const v = a.versions.at(-1);
  const send = () => {
    clearTimeout(gitTimers.get(a.aid));
    gitTimers.delete(a.aid);
    gitFlushes.delete(a.aid);
    const only = [...(gitPending.get(a.aid) || [])];
    gitPending.delete(a.aid);
    // History navigation during the debounce never changes the approved files.
    const files = cc.filesOf(doc);
    return autoProject.queue(a.aid, async () => {
      gitWriting.add(a);
      try {
        const got = await (await loadGit()).sync(gitCtx(a, c, files), lastWords(c), source, only);
        if (got?.state?.head && v) v.sha = got.state.head;
        return got;
      } finally { gitWriting.delete(a); }
    });
  };
  gitFlushes.set(a.aid, send);
  gitTimers.set(a.aid, setTimeout(send, 1500)); // a run of typing is one commit
}

/** The commit waiting for its timer, sent now. */
function gitFlush(a) {
  const send = gitFlushes.get(a.aid);
  return send ? send() : null;
}

/** Commit the captured files when provided, otherwise the page's files at send time. */
function gitCtx(a, c = conv, files = null) {
  const shown = () => !!panel && !panel.hidden && c === conv && view.aid === a.aid;
  const pictures = (aid, doc, entries, repair) => {
    if (!entries) return false;
    const { media, add, changed } = projectMedia(doc.media, entries, id => cm.entryOf(c, aid, id), repair);
    if (Object.keys(media).length === 24 && entries.some(m => !Object.values(media).some(p => p.file === m.file)))
      toast(t("git.images.omitted"));
    if (add.length) keepMedia(c, aid, add);
    doc.media = media;
    return changed;
  };
  return {
    a,
    doc: () => current(a),
    inProject: () => shown() && view.tab === "project",
    saved: () => {
      if (!shown()) return;
      if (view.tab === "project") return render();
      // Keep the live preview, focus and unsaved editor text in place.
      const chip = panel.querySelector(".cv-gitchip"), next = gitChip(a);
      if (!chip || !next) return;
      for (const k of ["title", "aria-label"]) chip.setAttribute(k, next.getAttribute(k) || "");
      chip.querySelector(".cv-gitchip-text").textContent = next.textContent;
    },
    committing: () => gitWriting.has(a) || gitFlushes.has(a.aid) || (shown() && !!view.drafts &&
      cc.filesOf(current(a)).some(f => view.drafts[f.name] != null && view.drafts[f.name] !== f.text)),
    files: () => files || cc.filesOf(current(a)),
    headers: () => handlers.headers(),
    save: () => handlers.save(c),
    render: () => shown() && render(),
    focus: (sel) => panel?.querySelector(sel)?.focus(),
    showFile: (name) => {
      Object.assign(view, { file: name, userFile: true, tab: "code", userTab: true });
      render();
    },
    /** A new version with these files (the others kept); from the repository, so not committed again. */
    setFiles: (files, label, { show = null, media, same, repair, removed = [], complete } = {}) => {
      if (repair) {
        pictures(a.aid, current(a), media, true);
        handlers.save(c);
        return;
      }
      const doc = clone(current(a));
      if (!pictures(a.aid, doc, media) && same) return;
      if (removed.length) doc.code.files = cc.filesOf(doc).filter(f => !removed.includes(f.name));
      for (const f of files) cc.setFile(doc, f.name, f.text);
      if (complete) {
        // Only missing dependencies were read from this exact commit. No file was edited.
        a.versions[a.cur].doc = doc;
      } else {
        gitQuiet = true;
        try {
          pushVersion(a, doc, label).v.sha = a.project.head;
        } finally {
          gitQuiet = false;
        }
        a.fresh = true;
      }
      if (show) Object.assign(view, { file: show, userFile: true, tab: "code", userTab: true });
      handlers.save(c);
      if (shown()) render();
      handlers.changed?.(a.aid);
    },
    /** An imported project: a new code artifact bound to its repository, its first files open. */
    newProject: (st, files, media) => {
      const aid = `l${Date.now().toString(16)}${Math.random().toString(16).slice(2, 6)}`;
      const list = files.map((f) => ({ name: f.name, lang: cc.nameLang(f.name), text: f.text }));
      const e = list[cc.entryIndex(list)];
      const doc = {
        v: 1,
        kind: "code",
        title: st.name,
        lang: (c?.lang || state.prefs.lang) === "en" ? "en" : "fr",
        code: { lang: e.lang, text: e.text, entry: e.name, files: list },
        media: {},
      };
      const s = store(c);
      const made = { aid, kind: "code", versions: [], cur: 0, draft: null };
      pictures(aid, doc, media);
      made.project = { id: st.project, head: st.head, branch: st.branch, name: st.name };
      s.list[aid] = made;
      gitQuiet = true;
      try {
        pushVersion(made, doc, t("git.imp.label")).v.sha = st.head;
      } finally {
        gitQuiet = false;
      }
      made.fresh = true;
      s.active = aid;
      handlers.save(c);
      open(aid, { focus: true });
      Object.assign(view, { tab: "project", userTab: true });
      render();
    },
  };
}

/** « Importer un projet » (the « Projet » tab, the quick action): a Git URL or a .zip, opened in a new code canvas. */
export function openImport(c = conv) {
  return loadGit().then((m) => m.openImport(gitCtx({ aid: "", project: null }, c)));
}

export async function openRepo(st, current) {
  const git = await loadGit();
  if (!current()) return;
  const c = state.conv;
  const a = Object.values(store(c).list).find(x => x.project?.id === st.project);
  if (!a) return git.opened(gitCtx({aid:"",project:null},c),st,current);
  open(a.aid);
  Object.assign(view, { tab: "project", userTab: true });
  render();
}

const clone = (x) => JSON.parse(JSON.stringify(x));

/** A local edit (inline text, reorder, theme…): a new version, the conversation saved, the panel redrawn. */
/** An older version is shown: it is read only (restore it first), so no tool silently drops the versions after it. */
const viewingOld = (a) => !!a && !a.draft && a.cur < a.versions.length - 1;

function commit(mutate, label, { kind = null, undo = false } = {}) {
  const a = art(view.aid);
  if (!a) return null;
  if (viewingOld(a)) {
    toast(t("cv.readonly"));
    return null;
  }
  const doc = clone(current(a));
  if (mutate(doc) === false) return null;
  // a run of the same small gesture (a theme tried, a slide moved again, a title typed again) stays one version
  const { v } = pushVersion(a, doc, label, null, { kind, manual: true });
  handlers.save(conv);
  render();
  handlers.changed?.(a.aid);
  announce(t("cv.live.version", { n: v.n }));
  if (undo) offerUndo(a, v, undo);
  return v;
}

/** After a delete or a move: « Supprimé · Annuler » for 6 s; « Annuler » brings back the version it started from
 * (a new version: the history keeps every step), only while nothing else was changed since. */
function offerUndo(a, v, text) {
  const at = v.at;
  toast(text, "info", {
    ms: 6000,
    action: {
      label: t("cv.undo"),
      run: () => {
        if (!canUndo(a, v, at)) return toast(t("cv.undo.late"));
        restoreVersion(a, v.prev);
        a.versions.at(-1).you = true;
        handlers.save(conv);
        if (view.aid === a.aid) render();
        handlers.changed?.(a.aid);
        announce(t("cv.undo.done"));
      },
    },
  });
}

// — events from the chat stream

export function setConversation(c) {
  const prev = conv;
  conv = c;
  // the pictures this browser kept for it (IndexedDB) come back: the panel and the chat cards follow
  cm.restore(c).then((n) => {
    if (!n || c !== conv) return;
    if (panel && !panel.hidden && view.aid) render();
    for (const aid of Object.keys(store(c).list)) handlers.changed?.(aid);
  });
  closePops();
  const s = store(c);
  if (s.deliver) setTimeout(() => pendingDeliver(c), 0); // a file asked while this conversation was not shown
  if (!panel || panel.hidden) return;
  if (hosted) {
    // a workbook shown beside the chat belongs to the conversation it came from; the same one loaded again keeps it
    // (its view reads the fresh record: hosted.onConversation)
    if (c?.id !== prev?.id || !c?.id) close(false);
    else hosted.onConversation?.(c);
    return;
  }
  if (!s.active || !autoCanvas(c, c === prev && view.aid)) close(false);
  else open(s.active, { focus: false });
}

/** Bird saved a version of the open code project during its work loop (birds/canvas/work.py): the Projet tab and
 *  the files open in the editor follow, at most every 2 s (the canvas gets the page's new version at the turn's end). */
let projectTimer = 0;
export function onProject(c, ev) {
  const held = store(c).list[store(c).active];
  if (!held?.project?.id || held.kind !== "code" || held.project.id !== ev.id || c !== conv || projectTimer) return;
  projectTimer = setTimeout(() => {
    projectTimer = 0;
    loadGit().then((m) => m.refresh(gitCtx(held, c)));
  }, 2000);
}

/** The project a canvas event binds its page to ({id, head, branch, name}), or null: only a project id of the
 *  store's shape (codegit_web.TOKEN), the rest as short plain strings. */
export function projectOf(ev) {
  const p = ev?.project;
  if (!p || typeof p.id !== "string" || !/^cp_[0-9a-f]{32}$/.test(p.id)) return null;
  const str = (v, n) => (typeof v === "string" ? v.slice(0, n) : null);
  return { id: p.id, head: str(p.head, 64), branch: str(p.branch, 100), name: str(p.name, 80) || "Projet" };
}

/** Restore missing versions from the event. Defer export until its own conversation is visible. */
function deliver(c, ev) {
  const fmt = /^(docx|pptx|xlsx|pdf|md|html|csv)$/.test(ev.format || "") ? ev.format : "";
  if (!fmt) return false;
  const s = store(c);
  let a = s.list[ev.aid];
  if (!a?.versions?.length && ev.doc && typeof ev.doc === "object") {
    a = s.list[ev.aid] ||= { aid: ev.aid, kind: ev.kind || ev.doc.kind, versions: [], cur: 0, draft: null };
    pushVersion(a, ev.doc, t("cv.label.created"), null, { owner: c });
  }
  if (!a?.versions?.length) {
    if (c === conv) toast(t("cv.deliver.missing"), "error");
    return false;
  }
  if (c !== conv) {
    s.deliver = { aid: ev.aid, format: fmt };
    return false;
  }
  delete s.deliver;
  const doc = a.versions[a.cur]?.doc || a.versions.at(-1)?.doc;
  s.active = ev.aid;
  if (!panel || panel.hidden || view.aid !== ev.aid) open(ev.aid, { focus: false });
  exportAs(doc, fmt);
  return false;
}

/** A file asked while another conversation was shown (deliver): made now that its conversation is back. */
export function pendingDeliver(c) {
  const s = store(c);
  const d = s.deliver;
  if (!d || c !== conv) return null;
  delete s.deliver;
  if (!s.list[d.aid]?.versions?.length) return null;
  deliver(c, { type: "canvas", phase: "deliver", aid: d.aid, format: d.format });
  return d;
}

const codeDrafts = new WeakMap(); // draft document → its turn's live marker (never persisted)
const commits = new WeakMap();
const sentSelection = new WeakMap();

// Retain the background project for follow-ups unless the selection changed since Send.
function rememberBackgroundCode(c, turn, a) {
  if (a.kind !== "code" || turn.hidden || turn.shared || c.turns?.at(-1) !== turn ||
      (c.repo && c.repo.id !== a.project?.id)) return;
  const s = store(c), before = sentSelection.get(turn), selected = s.list[s.active];
  if (s.active && (s.active !== before?.aid || selected?.draft || selected?.versions[selected.cur]?.n !== before.n)) return;
  s.active = a.aid;
}

/** ``canvas`` and ``canvas_media`` events. Returns true when the turn's card should be redrawn. */
export function onEvent(c, turn, ev) {
  if (ev.type === "project") {
    onProject(c, ev);
    return false;
  }
  if (ev.type === "canvas_media") {
    keepMedia(c, ev.aid, ev.media);
    const a = art(ev.aid, c);
    if (a && c === conv && view.aid === ev.aid) render();
    return false;
  }
  if (ev.type !== "canvas" || typeof ev.aid !== "string") return false;
  if (ev.phase === "deliver") return deliver(c, ev);
  const s = store(c);
  let a = s.list[ev.aid];
  // A replayed final event belongs to the original turn, even after another version was saved.
  if (ev.phase === "final" && ev.doc?.kind === "code" && turn.canvasMade?.aid === ev.aid &&
      a?.versions.some(v => v.n === turn.canvasMade.n)) return false;
  if (ev.phase === "stream" && ev.doc?.kind === "code") {
    const project = projectOf(ev);
    if (turn.canvasMade?.aid === ev.aid || (project && a?.project?.id && project.id !== a.project.id)) return false;
    if (Number.isInteger(ev.base) && a?.versions.length && ev.base !== a.versions[a.cur]?.n) return false;
  }
  if (ev.doc && turn.canvasLive?.aid !== ev.aid) finishCode(c, turn);
  // a version from Bird while a section is open in the rich editor: the typing is saved first, the new one on top
  if (editing?.aid === ev.aid && c === conv) leaveEditor(false);
  if (!a) {
    if (!ev.doc) return false;
    a = s.list[ev.aid] = {
      aid: ev.aid,
      kind: ev.kind || ev.doc.kind,
      versions: [],
      cur: 0,
      draft: null,
    };
  }
  if (ev.phase === "variants") {
    // ✦ on a section: two rewrites to choose from, shown in place of the section (no version until one is chosen)
    if (!a.versions.length || !Array.isArray(ev.blocks) || !ev.target) return false;
    a.pending = { target: ev.target, blocks: ev.blocks.slice(0, 2) };
    turn.canvasLive = { aid: ev.aid, phase: "variants" };
    if (c === conv) {
      s.active = ev.aid;
      if (!panel || panel.hidden || view.aid !== ev.aid) open(ev.aid, { focus: false });
      else render();
      panel
        ?.querySelector(".cv-variants")
        ?.scrollIntoView({ behavior: smooth(), block: "center" });
    }
    return true;
  }
  if (ev.phase === "restore") {
    // « annule », « reviens à la v2 »: that version becomes the newest one (as the « Restaurer » button does)
    const old = restoreVersion(a, ev.to, c);
    if (old && c === conv) {
      s.active = ev.aid;
      if (!panel || panel.hidden || view.aid !== ev.aid) open(ev.aid, { focus: false });
      else render();
    }
    return !!old;
  }
  if (ev.phase === "reopen") {
    // an edit asked while the panel was closed: it opens again, and the next message carries the document
    if (c === conv && a.versions.length) {
      s.active = ev.aid;
      open(ev.aid, { focus: false });
    }
    return false;
  }
  turn.canvasLive = { aid: ev.aid, phase: ev.phase };
  a.draftWhole = false;
  if (ev.phase === "abort") {
    a.draft = null;
    if (!a.versions.length) {
      delete s.list[ev.aid];
      if (s.active === ev.aid) s.active = null;
    }
  } else if (ev.phase === "stream" && ev.doc) {
    a.draft = ev.doc;
    if (a.draft.kind === "code") codeDrafts.set(a.draft, turn.canvasLive);
    const ref = projectOf(ev);
    a.draftWhole = !!ref;
    if (a.draft.kind === "code" && /^[0-9a-f]{40}$/.test(ref?.head)) commits.set(a.draft, ref);
    if (a.draftWhole && a.versions.length) {
      if (cc.missingWebFiles(cc.filesOf(a.draft)).length) a.draftWhole = false;
    }
  } else if (ev.phase === "final" && ev.doc) {
    const prev = a.versions.at(-1)?.doc;
    a.changed = prev ? changedBlock(prev, ev.doc) : null; // the block to show and flash (scroll + .is-changed)
    // a page: where its new version added lines (the preview scrolls there, the Code tab opens on them)
    a.changedCode = prev && ev.doc.kind === "code" ? cc.firstAdded(prev, ev.doc) : null;
    // Bind the existing project for follow-ups without committing its files again.
    const bind = projectOf(ev);
    const linked = bind && (!a.project || a.project.id === bind.id);
    if (bind) {
      if (linked) a.project = a.project?.auto ? { ...bind, auto: true } : bind;
      gitQuiet = true; // the project already holds this version, including a recovered commit
    }
    try {
      const { v } = pushVersion(
        a,
        ev.doc,
        ev.label || (ev.base ? t("cv.edited") : t("cv.label.created")),
        Array.isArray(ev.changes) ? ev.changes : null,
        { owner: c },
      );
      // A revision belongs to the final snapshot, never to its draft or a later project refresh.
      // Refuse conflicting file contents for a previously seen revision.
      if (linked && a.kind === "code" && ev.doc.kind === "code" && /^[0-9a-f]{40}$/.test(bind.head)) {
        const files = cc.filesOf(v.doc);
        if (a.versions.every(old => old.sha !== bind.head || sameFiles(cc.filesOf(old.doc), files)))
          v.sha = bind.head;
      }
    } finally {
      if (bind) gitQuiet = false;
    }
    turn.canvasLive = {
      aid: ev.aid,
      phase: "final",
      version: a.versions.at(-1).n,
    };
    madeBy(turn, a, Number.isInteger(ev.base) ? ev.base : null);
    // « voir Bird agir »: the steps of a document's change (the harness's diff, docsteps.steps), replayed on its pages
    // (kept beside the artifact, never saved with it)
    if (ev.doc.kind === "doc" && Array.isArray(ev.steps) && ev.steps.length && a.versions.length > 1)
      acting.set(a, { steps: ev.steps.slice(0, 12), n: a.versions.at(-1).n, prev: a.versions.at(-2).n });
    else acting.delete(a);
    if (c !== conv && ev.open !== false) rememberBackgroundCode(c, turn, a);
  }
  if (c !== conv) return true;
  if (ev.open !== false && ev.phase !== "abort") {
    s.active = ev.aid;
    const shown = panel && !panel.hidden && view.aid === ev.aid;
    if (isModal() && !shown) {
      // a phone or a tablet: the full-screen sheet never covers the answer and its next steps by itself; the card in
      // the chat shows the new version, a toast opens the sheet on the block that changed
      if (ev.phase === "final") offer(a);
    } else if (!shown)
      open(ev.aid, { focus: false, quiet: ev.phase === "stream" });
    else render();
    if (ev.phase === "final" && panel && !panel.hidden && view.aid === ev.aid) {
      if (acting.has(a)) actOn(a);
      else showChanged(a);
    }
  } else if (view.aid === ev.aid) render();
  return true;
}

/** Version ``n`` of an artifact made the newest one again (a copy: the history keeps every step); the version
 * restored, or null when it is not held or already the newest. */
export function restoreVersion(a, n, c = conv) {
  const old = a?.versions?.find((x) => x.n === n);
  if (!old || old === a.versions.at(-1)) return null;
  a.changed = changedBlock(a.versions.at(-1).doc, old.doc);
  if (a.kind === "code" && a.project?.id && old.sha) {
    // a page in a project: its commit restored (« Restaure la version … », a new commit: the history keeps all),
    // after the change waiting to be committed, so « Annuler » is a revert, never a lost edit
    gitFlush(a);
    gitQuiet = true;
    try {
      pushVersion(a, clone(old.doc), t("cv.doc.restored", { n }));
    } finally {
      gitQuiet = false;
    }
    const v = a.versions.at(-1), projectId = a.project.id;
    autoProject.queue(a.aid, () =>
      loadGit()
        .then((m) => a.project?.id === projectId && m.restoreTo(gitCtx(a, c), old.sha))
        .then((got) => {
          if (got?.state?.project === projectId && a.project?.id === projectId && /^[0-9a-f]{40}$/.test(got.state.head))
            v.sha = got.state.head;
          handlers.save(c);
        }),
    );
    return old;
  }
  pushVersion(a, clone(old.doc), t("cv.doc.restored", { n }), null, { owner: c });
  return old;
}

/** The first block a new version added or changed (deck, document), « cover » when only a deck's cover changed
 *  (its picture searched again: the panel goes back to slide 1), or null. */
export function changedBlock(prev, doc) {
  if (doc?.kind === "sheet" && Array.isArray(doc.sheet?.rows)) {
    // a sheet: the first row added or changed (« ajoute une ligne Total »: the new last row), as « row:N »
    const old = (prev?.sheet?.rows || []).map((r) => JSON.stringify(r));
    const r = doc.sheet.rows.findIndex((row, i) => old[i] !== JSON.stringify(row));
    return r >= 0 ? `row:${r}` : null;
  }
  if (!Array.isArray(prev?.blocks) || !Array.isArray(doc?.blocks)) return null;
  const before = new Map(prev.blocks.map((b) => [b.id, JSON.stringify(b)]));
  // an added block first (« ajoute une diapo » also renumbers the ones after it), then the first edited one
  const added = doc.blocks.find((b) => !before.has(b.id));
  if (added) return added.id || null;
  const edited = doc.blocks.find((b) => before.get(b.id) !== JSON.stringify(b))?.id;
  if (edited) return edited;
  const cover = (d) => JSON.stringify([d.title, d.subtitle, d.cover || null]);
  return doc.kind === "deck" && cover(prev) !== cover(doc) ? "cover" : null;
}

/** Bring the changed block into view and flash it for 1.5 s (.is-changed: no animation with reduced motion). */
function showChanged(a) {
  const id = a?.changed;
  if (!id || !panel) return;
  a.changed = null;
  requestAnimationFrame(() => {
    const key = CSS.escape(id);
    const el = id.startsWith("row:")
      ? panel.querySelector(`#cv-c-${Number(id.slice(4))}-0`)?.closest("tr")
      : id === "cover"
        ? panel.querySelector(".cv-cover")?.closest(".cv-slide-wrap")
        : panel.querySelector(`.cv-slide-wrap[data-block="${key}"], .cv-sec-head[data-bid="${key}"]`);
    if (!el) return;
    const still = window.matchMedia?.(
      "(prefers-reduced-motion: reduce)",
    ).matches;
    // a sheet's row: brought into its grid's view, not to the top of the panel
    el.scrollIntoView({
      behavior: still ? "auto" : "smooth",
      block: el.tagName === "TR" ? "nearest" : "start",
    });
    el.classList.add("is-changed");
    setTimeout(() => el.classList.remove("is-changed"), 1500);
  });
}

let actor = null; // Bird's cursor on the document shown (bird-cursor.js, loaded on first use)
const acting = new WeakMap(); // artifact -> the steps of its newest version, until they are replayed
/** « Voir Bird agir » on a document: Bird's cursor goes to each section its change touched, selects the first new
 * words, the section appears, then the next one; a live line with Stop, then a summary with « Annuler ce tour » (the
 * version before it made the newest again, as « Annuler »). The steps are the harness's (docsteps.steps). */
function actOn(a) {
  const job = acting.get(a);
  if (!job || !panel || panel.hidden || view.aid !== a.aid) return; // kept until the panel shows it (open)
  acting.delete(a);
  if (a.versions.at(-1)?.n !== job.n || viewingOld(a)) return; // a newer version, or an older one shown
  a.changed = null; // the cursor shows where: no second scroll and flash
  requestAnimationFrame(async () => {
    let M;
    try {
      M = await import("./bird-cursor.js");
    } catch {
      return;
    }
    const doc = panel?.querySelector(".cv-doc");
    const body = doc?.closest(".cv-body");
    if (!doc || !body?.parentElement || view.aid !== a.aid) return;
    actor?.dispose();
    actor = M.playOnDoc(doc, body.parentElement, job.steps, {
      lang: state.prefs?.lang === "en" ? "en" : "fr",
      onUndo: async () => {
        if (a.versions.at(-1)?.n !== job.n || !restoreVersion(a, job.prev)) return false;
        a.versions.at(-1).you = true;
        handlers.save(conv);
        if (view.aid === a.aid) render();
        handlers.changed?.(a.aid);
        announce(t("cv.undo.done"));
        return true;
      },
    });
  });
}

let offers = 0;
let offered = null; // the last « prête » toast: a newer version replaces it
/** On a phone: « Présentation prête · Ouvrir » for a new artifact, « Version 2 prête · Voir la v2 » for a change. */
function offer(a) {
  offered?.remove();
  offered = null;
  const seq = ++offers, owner = conv;
  // The trace collapses when the chat finishes. Give it a moment before measuring the card.
  let retries = 6;
  const check = () => {
    if (seq !== offers || owner !== conv || (panel && !panel.hidden && view.aid === a.aid)) return;
    if (handlers.busy() && retries-- > 0) return setTimeout(check, 250);
    if (!cardInView(a.aid)) showOffer(a);
  };
  setTimeout(check, 600);
}

/** The newest card of deliverable ``aid`` is on screen, whole, in the chat's scroll area. */
export function cardInView(aid, root = document) {
  const esc = globalThis.CSS?.escape ? CSS.escape(aid) : aid;
  const opens = root.querySelectorAll(`[data-act="cv-open-${esc}"]`);
  const card = opens[opens.length - 1]?.closest(".cv-card");
  if (!card) return false;
  const r = card.getBoundingClientRect();
  const box = root.getElementById?.("scroll")?.getBoundingClientRect();
  const top = box ? box.top : 0;
  const bottom = box ? box.bottom : globalThis.innerHeight || 0;
  return r.height > 0 && r.top >= top - 2 && r.bottom <= bottom + 2;
}

function showOffer(a) {
  const n = a.versions.at(-1)?.n || 1;
  const ready = t(`cv.toast.ready.${a.kind}`);
  offered = toast(
    n > 1
      ? t("cv.toast.version", { n })
      : ready.startsWith("cv.")
        ? t("cv.toast.ready.doc")
        : ready,
    "ok",
    {
      ms: 8000,
      action: {
        label: n > 1 ? t("cv.toast.see", { n }) : t("cv.open"),
        run: () => {
          open(a.aid);
          showChanged(a);
        },
      },
    },
  );
}

/** The version this turn made: kept on the turn (a regenerate or another branch brings the canvas back, see
 * canvas-branch.js) and marked as Bird's on the version (a version made by hand is never moved). */
function madeBy(turn, a, base) {
  const v = a.versions.at(-1);
  v.bird = true;
  turn.canvasMade = { aid: a.aid, n: v.n, base };
}

/** The canvas follows the branch shown (a regenerate, an edited question, another answer version): each
 * deliverable goes back to the version this branch ended on, every version staying in its history; the next
 * message carries that version. ``dropped``: the answer being regenerated (its edit starts again from its base). */
export function followBranch(c, dropped = null) {
  const s = store(c);
  let moved = false;
  for (const m of branchMoves(s.list, c?.turns, dropped)) {
    const a = s.list[m.aid];
    if (m.hide) {
      if (s.active !== m.aid) continue;
      s.active = null; // made in a branch now hidden: the next message is not an edit of it
      if (c === conv && view.aid === m.aid && isOpen()) close(false);
      continue;
    }
    a.cur = m.cur;
    a.draft = null;
    a.fresh = true;
    moved = true;
    if (c === conv && view.aid === m.aid && isOpen()) render();
    handlers.changed?.(m.aid);
  }
  return moved;
}

// No diff, Stop or a lost stream can end a turn without canvas/final. Only retire its own draft.
export function finishCode(c, turn) {
  const live = turn.canvasLive;
  if (live?.phase !== "stream" || codeDrafts.get(art(live.aid, c)?.draft) !== live) return;
  const a = art(live.aid, c), doc = a.draft, project = commits.get(doc);
  // A commit can reach the preview before the final answer. Preserve its context, never publish a draft.
  if (turn.id && turn.status === "error" && !a.versions.length && project &&
      !cc.missingWebFiles(cc.filesOf(doc)).length) {
    store(c).interrupted = { turn: turn.id, aid: live.aid, kind: "code", project, cur: 0, versions: [{ n: 1, doc }] };
  }
  onEvent(c, turn, { type: "canvas", aid: live.aid, phase: "abort" });
  turn.canvasLive = null;
}

export function onAnswer(c, turn, ref) {
  const live = turn.canvasLive;
  finishCode(c, turn);
  // a code project in hand: the model may have read, edited and committed it with its tools this turn
  const held = store(c).list[store(c).active];
  if (held?.project?.id && held.kind === "code" && c === conv)
    setTimeout(() => loadGit().then((m) => m.refresh(gitCtx(held, c))), ref?.doc ? 1800 : 0);
  if (!ref || typeof ref.aid !== "string") return;
  // the card says the version the canvas numbered (after a regenerate the server's own count can lag behind)
  if (turn.canvasMade?.aid === ref.aid && turn.answer?.canvas?.aid === ref.aid)
    turn.answer.canvas.version = turn.canvasMade.n;
  turn.canvasLive = live?.phase === "variants" ? live : null;
  if (ref.doc) {
    const s = store(c);
    const had = s.list[ref.aid];
    let edited = false;
    if (!had) {
      s.list[ref.aid] = {
        aid: ref.aid,
        kind: ref.kind || ref.doc.kind,
        versions: [],
        cur: 0,
        draft: null,
      };
      pushVersion(s.list[ref.aid], ref.doc, t("cv.label.created"), null, { owner: c });
      madeBy(turn, s.list[ref.aid], null);
    } else if (Number.isInteger(ref.base) && turn.canvasMade?.aid !== ref.aid) {
      // the file tool remade the deliverable open in the canvas (« ajoute une ligne Total »): its next version, in
      // the same history, never a second deliverable of the same name
      had.changed = had.versions.length ? changedBlock(had.versions.at(-1).doc, ref.doc) : null;
      pushVersion(had, ref.doc, t("cv.edited"), null, { owner: c });
      madeBy(turn, had, ref.base);
      if (turn.answer?.canvas?.aid === ref.aid) turn.answer.canvas.version = had.versions.at(-1).n;
      edited = true;
    }
    // a Word-like document made by the trained tool: the canvas opens on it at once (one deliverable, one card)
    if (ref.open && c !== conv && (!had || edited)) rememberBackgroundCode(c, turn, s.list[ref.aid]);
    if (ref.open && c === conv && !excelTwin(turn, s.list[ref.aid])) {
      s.active = ref.aid;
      const shown = panel && !panel.hidden && view.aid === ref.aid;
      if (isModal() && !shown) offer(s.list[ref.aid]);
      else if (!shown) open(ref.aid, { focus: false });
      else render();
      if (edited && panel && !panel.hidden && view.aid === ref.aid) showChanged(s.list[ref.aid]);
    }
  }
}

// Send the open or freshly changed document. Otherwise prefer a compact reference.
export function payload(c) {
  const s = store(c);
  const shown = !!panel && !panel.hidden && c === conv && view.aid;
  const aid = shown || s.active;
  const tgt = target;
  const saved = interruptedCode(c)?.a;
  const a = shown ? s.list[aid] : autoCanvas(c, tgt?.aid) || saved;
  target = null;
  if (!a || !a.versions.length) return {};
  const v = a.versions[a.cur];
  const turn = c.turns?.at(-1);
  if (turn?.role === "assistant" && turn.status === "running") sentSelection.set(turn, { aid: a.aid, n: v.n });
  // Keep the deck while Bird waits for the user's figures.
  const waiting = (v.doc.blocks || []).some((b) =>
    (b.parts || []).some(
      (p) =>
        p.need === "figures" ||
        (p.t === "table" && (p.rows || []).some((r) => r.some((x) => /^(à compléter|to be completed)$/.test(x)))),
    ),
  );
  const fresh = !!a.fresh || waiting || a === saved;
  a.fresh = false;
  // On mobile the sheet has to close for the user to type.
  const held =
    !shown && !fresh && isModal() && s.active === a.aid && JSON.stringify(v.doc).length <= HELD_DOC_CHARS;
  if (!shown && !fresh && !held) {
    const ref = { aid: a.aid, version: v.n, kind: a.kind, open: false };
    if (a.kind === "deck" || a.kind === "doc") ref.text = docText(v.doc).slice(0, REF_TEXT_CHARS);
    // a code project: its tools stay offered with the panel closed (codegit_tools)
    if (a.kind === "code" && a.project?.id) ref.project = projectRef(a);
    return { canvas: ref };
  }
  const asked = !!tgt?.quote && tgt.aid === a.aid;
  const out = { aid: a.aid, version: v.n, doc: clone(v.doc), open: !!shown || asked };
  if (fresh) out.fresh = true;
  if (a.kind === "code" && a.project?.id) out.project = projectRef(a);
  out.versions = a.versions.slice(-30).map((x) => ({ n: x.n, label: x.label }));
  if (a.kind === "doc" || a.kind === "deck") {
    const charts = shownCharts(c);
    if (charts.length) out.charts = charts;
  }
  if ((shown || asked) && tgt && tgt.aid === a.aid) {
    out.target = tgt.block;
    if (tgt.quote) out.quote = tgt.quote; // the words selected in the editor (the server checks the section has them)
    if (tgt.variants) out.variants = 2; // ✦ on a section of a document: two variants to choose from
  }
  return { canvas: out };
}

/** The pictures of the deliverable the canvas shows, as the export sends them ({media id: base64}), within
 *  `budget` characters: they go with a message that names a file format, so the file the server builds from the
 *  document (« exporte en PDF ») holds them. */
export function mediaFor(c, budget) {
  const s = store(c);
  const shown = !!panel && !panel.hidden && c === conv && view.aid;
  const a = (shown || s.active) && s.list[shown || s.active];
  const doc = a?.versions?.[a.cur]?.doc;
  if (!doc || (a.kind !== "doc" && a.kind !== "deck")) return {};
  const ids = (doc.blocks || []).flatMap((b) =>
    (b.parts || []).filter((p) => p.t === "image" && p.media).map((p) => p.media),
  );
  if (doc.cover?.media && !doc.cover.off) ids.push(doc.cover.media);
  const entries = [...new Set(ids)].map((id) => ({ id, data: cm.entryOf(c, a.aid, id, doc.media)?.data }));
  return mediaWithin(entries, budget);
}

/** A file card of an earlier answer that no longer stands for its deliverable: the canvas sends that deliverable
 *  whole with this message (`sentAid`: the server builds its current version), or it was edited since. */
export function fileStale(c, turn, name, sentAid = null) {
  const ref = turn?.answer?.canvas;
  if (!ref?.aid || !(ref.files || []).includes(name)) return false;
  if (ref.aid === sentAid) return true;
  const a = store(c).list[ref.aid];
  return !!a && a.versions.length > 1;
}

/** The last two charts shown in the conversation's answers (their data only), oldest first. */
export function shownCharts(c) {
  const out = [];
  for (const [at, tn] of (c?.turns || []).entries()) {
    if (tn.role !== "assistant") continue;
    const list = tn.answer?.charts?.length ? tn.answer.charts : tn.charts;
    for (const s of Array.isArray(list) ? list : []) {
      if (!s || !Array.isArray(s.columns) || !Array.isArray(s.rows) || s.rows.length > 40) continue;
      out.push({
        type: s.type,
        title: String(s.title || "").slice(0, 120),
        unit: String(s.unit || "").slice(0, 8),
        columns: s.columns,
        rows: s.rows,
        turn: at, // where it was shown: « ce graphique » is this chart or a later figure of a run (the newest)
        // an open-data series carries its source and licence (get_statistics, quotes): they go into the document
        // with it; the person's own figures say so (« Source : vos chiffres »), the model's own never get a source
        ...(s.data_source?.label
          ? {
              source: String(s.data_source.label).slice(0, 200),
              data_source: Object.fromEntries(
                ["label", "dataset", "url", "license"].map((k) => [k, String(s.data_source[k] || "").slice(0, 300)]),
              ),
            }
          : s.source === "request" || s.source === "file"
            ? { source: s.source }
            : {}),
      });
    }
  }
  return out.slice(-2);
}

// — the chat card

export function canvasCard(turn) {
  const ref = turn.answer?.canvas || turn.canvasLive;
  if (!ref?.aid) return null;
  const a = art(ref.aid);
  if (!a || excelTwin(turn, a)) return null;
  // The last code card follows saved edits, even while the user is browsing history.
  const liveCode = a.kind === "code" && turn.answer?.canvas && (ref.version || 0) >= newestRef(a.aid);
  const v = liveCode ? a.versions.at(-1) : ref.version ? a.versions.find((x) => x.n === ref.version) : null;
  const doc = v?.doc || current(a);
  if (!doc) return null;
  const writing =
    turn.status === "running" && turn.canvasLive?.phase === "stream";
  const kind = doc.kind || a.kind;
  if (kind === "doc") return docCard(turn, a, v, doc, writing);
  const thumb = kind === "deck" ? deckThumb(doc, a.aid) : null;
  const openIt = () => openCard(a, v);
  // A tap on the cover opens the deck. Keyboard users have one Open button.
  thumb?.addEventListener("click", openIt);
  // an app that is online: its « En ligne » card follows every turn that changes it (docs/PUBLISH.md)
  const card = h(
    "div",
    { class: `cv-card cv-card-${kind}${thumb ? " has-thumb" : ""}` },
    thumb ||
    h(
      "span",
      { class: "cv-card-icon" },
      icon(
        kind === "deck"
          ? "make_slides"
          : kind === "sheet"
            ? "make_sheet"
            : kind === "code"
              ? "spark"
              : "make_document",
      ),
    ),
    h(
      "span",
      { class: "cv-card-text" },
      h("strong", { text: doc.title || t(`cv.kind.${kind}`) }),
      h("span", {
        class: "cv-card-meta",
        text: [
          t(`cv.kind.${kind}`),
          writing
            ? t("cv.card.writing")
            : v
              ? t("cv.card.version", { n: v.n })
              : "",
          sizeText(doc, isPhone()),
          newer(a, v),
        ]
          .filter(Boolean)
          .join(" · "),
      }),
    ),
    h(
      "span",
      { class: "cv-card-actions" },
      button(
        "btn-outline btn-small cv-card-open",
        "expand",
        shownHere(a, v) ? t("cv.card.shown") : t("cv.open"),
        openIt,
        { "data-act": `cv-open-${a.aid}` },
      ),
      // the native format, one click away (the same file as the canvas' download menu)
      !writing && nativeButton(a, doc, kind),
    ),
  );
  if (liveCode && !writing) publishStrip(a, () => handlers.headers(), card);
  return card;
}

/** Open the card's revision and highlight the newest change. */
function openCard(a, v) {
  if (v) a.cur = a.versions.indexOf(v);
  store().active = a.aid;
  open(a.aid, { focus: true });
  if (!v || v === a.versions.at(-1)) showChanged(a);
}

/** « · à jour : v3 » on a card whose version is no longer the newest one. */
function newer(a, v) {
  const last = a.versions.at(-1)?.n || 0;
  // « à jour : v5 » never breaks between its words (non-breaking spaces)
  return v && v.n < last ? t("cv.card.newer", { n: last }).replace(/ /g, "\u00a0") : "";
}

/** The panel shows this very version: the card says « Affiché » instead of « Ouvrir ». */
function shownHere(a, v) {
  return isOpen() && view.aid === a.aid && (!v || a.versions[a.cur] === v);
}

function nativeButton(a, doc, kind) {
  const files = kind === "code" ? cc.filesOf(doc) : [];
  const fmt =
    kind === "deck"
      ? "pptx"
      : kind === "sheet"
        ? "xlsx"
        : kind === "code"
          ? files.length > 1 || cc.WEB.has(files[0]?.lang)
            ? "zip"
            : "file"
          : null;
  if (!fmt) return null;
  const label = fmt === "file" ? files[0]?.name || t("cv.download") : `.${fmt}`;
  return button(
    "btn-quiet btn-small",
    "download",
    label,
    () => exportAs(doc, fmt),
    {
      "data-act": `cv-${fmt}-${a.aid}`,
      "aria-label":
        fmt === "file"
          ? t("cv.download.this", { name: label })
          : t(`cv.download.${fmt}`, { n: files.length }),
    },
  );
}

/** The highest version of an artifact that an answer of the conversation points to. */
function newestRef(aid) {
  let n = 0;
  for (const tn of conv?.turns || [])
    if (tn.answer?.canvas?.aid === aid) n = Math.max(n, tn.answer.canvas.version || 0);
  return n;
}

/** The card of a document: its first page, its template and version, and the downloads right there. */
function docCard(turn, a, v, doc, writing) {
  const choosing =
    turn.canvasLive?.phase === "variants" && !!a.pending && !writing;
  // the newest card of the document follows it (edits made in the canvas since, a restore): its downloads are
  // the document as it is now; an older card keeps the version of its turn
  const latest = !v || v.n >= newestRef(a.aid);
  const shown = choosing || latest ? current(a) : doc;
  const ver = choosing ? null : latest ? a.versions[a.cur] : v;
  const now = () => (latest ? current(a) : doc); // read at the click: edits made since are in the file
  const lk = pages.look(shown);
  const openIt = () => openCard(a, choosing ? null : v);
  return h(
    "div",
    { class: "cv-card cv-card-doc" },
    h(
      "button",
      {
        type: "button",
        class: "cv-card-thumb",
        "aria-label": `${t("cv.open")} : ${shown.title || t("cv.kind.doc")}`,
        tabindex: "-1",
        onclick: openIt,
      },
      pages.thumb(shown),
    ),
    h(
      "span",
      { class: "cv-card-text" },
      h("strong", { text: shown.title || t("cv.kind.doc") }),
      h("span", {
        class: "cv-card-meta",
        text: [
          lk.name,
          writing
            ? t("cv.card.writing")
            : choosing
              ? t("cv.doc.variants.waiting")
              : ver
                ? t("cv.card.version.of", { n: ver.n })
                : "",
          lk.letter ? "" : sizeText(shown),
          latest ? "" : newer(a, v),
        ]
          .filter(Boolean)
          .join(" · "),
      }),
      h(
        "span",
        { class: "cv-card-actions" },
        button(
          "btn-outline btn-small cv-card-open",
          "expand",
          shownHere(a, latest ? a.versions[a.cur] : v) ? t("cv.card.shown") : t("cv.open"),
          openIt,
          { "data-act": `cv-open-${a.aid}` },
        ),
        button(
          "btn-quiet btn-small",
          "download",
          ".docx",
          () => exportAs(now(), "docx"),
          {
            disabled: writing,
            "data-act": `cv-docx-${a.aid}`,
            "aria-label": t("cv.download.docx"),
          },
        ),
        button("btn-quiet btn-small", "file", "PDF", () => printDoc(now(), a), {
          disabled: writing,
          "data-act": `cv-pdf-${a.aid}`,
          "aria-label": t("cv.download.pdf"),
        }),
      ),
    ),
  );
}

/** The deck's cover, small: the chat card shows what was made, not an icon. */
function deckThumb(doc, aid) {
  const cv = doc.cover || {};
  const url = cv.media && !cv.off ? mediaUrl(cv.media, doc, aid) : null;
  return withTokens(
    h(
      "span",
      { class: `cv-dthumb cvt-${doc.theme || "corporate"}${url ? " has-img" : ""}`, "aria-hidden": "true" },
      url && h("img", { src: url, alt: "", decoding: "async" }),
      url && h("span", { class: "cv-dthumb-veil" }),
      url && h("span", { class: "cv-dthumb-bar" }),
      h("span", { class: "cv-dthumb-title", text: doc.title || "" }),
    ),
    doc,
  );
}

/** The 2-3 next steps of a deck the chat just showed (followups.js): concrete, from what the deck lacks. */
export function canvasSuggestions(ref) {
  if (!ref?.aid) return [];
  const a = art(ref.aid);
  const v = a && (ref.version ? a.versions.find((x) => x.n === ref.version) : a.versions.at(-1));
  const doc = v?.doc;
  if (!doc || (doc.kind !== "deck" && doc.kind !== "doc")) return [];
  const out = [];
  const add = (k, vars = {}, kind = "follow") =>
    out.push({ label: t(k, vars), prompt: t(`${k}.p`, vars), kind });
  // pictures searched and not found: one chip completes them all (a direct edit, patch.direct_ops « image »)
  const miss = missingPictures(doc);
  if (miss.length) {
    const list = miss.length > 1 ? `${miss.slice(0, -1).join(", ")} ${t("cv.and")} ${miss.at(-1)}` : `${miss[0]}`;
    add(miss.length > 1 ? "cv.chip.missing" : "cv.chip.missing1", {
      n: miss.length,
      list,
      unit: t(doc.kind === "deck" ? (miss.length > 1 ? "cv.unit.slides" : "cv.unit.slide") : miss.length > 1 ? "cv.unit.sections" : "cv.unit.section"),
    });
  }
  if (doc.kind !== "deck") return out;
  const parts = (doc.blocks || []).flatMap((b) => b.parts || []);
  // a chart waiting for figures (birds/canvas/figures.py): the chip writes the start of the message, the user
  // gives the numbers (a chip that sent « ajoute des chiffres » would only get made-up ones)
  const waiting = (doc.blocks || []).find((b) => (b.parts || []).some((p) => p.need === "figures"));
  if (waiting) add("cv.chip.give", { title: waiting.title || "" }, "fill");
  if (!parts.some((p) => p.t === "image") && !miss.length) add("cv.chip.images");
  // pictures just placed (« ajoute des images »): the next steps are about them — another one, or none
  const shown = (doc.blocks || []).findIndex((b) => (b.parts || []).some((p) => p.t === "image" && p.media));
  if (shown >= 0 && !miss.length) {
    add("cv.chip.another", { n: slideNo(shown) }); // the number on the slide footer (the cover is 1)
    if ((doc.blocks || []).filter((b) => (b.parts || []).some((p) => p.t === "image" && p.media)).length > 1)
      add("cv.chip.bare");
  }
  if (!waiting && !parts.some((p) => p.t === "kpi" || p.t === "chart")) add("cv.chip.chart", {}, "fill");
  const n = (doc.blocks || []).length;
  const last = doc.blocks?.[n - 1];
  if (last && pickLayout(last, n - 1, n) !== "closing") add("cv.chip.closing");
  if (n >= 8) add("cv.chip.shorter");
  const next = DECK_THEMES[(DECK_THEMES.indexOf(doc.theme || "corporate") + 1) % DECK_THEMES.length];
  add("cv.chip.theme", { name: t(`cv.theme.${next}`).toLowerCase() });
  return out.slice(0, 3);
}

function sizeText(doc, compact = false) {
  if (doc.kind === "deck") {
    const n = (doc.blocks || []).length;
    if (compact) return `${n + 1} ${t(n ? "cv.unit.slides" : "cv.unit.slide")}`;
    const kinds = new Set((doc.blocks || []).map((b, i) => pickLayout(b, i, n)));
    kinds.add("cover");
    // the slides as they are drawn and numbered (« 2 / 7 »), the cover included, as in the exported .pptx: the card
    // said « 6 slides » over a 7-slide deck (mobile audit 2026-12-02)
    return t(sizeKey(n + 1, kinds.size), { n: n + 1, layouts: kinds.size });
  }
  if (doc.kind === "doc")
    return t("cv.sections", { n: (doc.blocks || []).length });
  if (doc.kind === "code") {
    const files = cc.filesOf(doc);
    const n = files.reduce((s, f) => s + f.text.split("\n").length, 0);
    return files.length > 1
      ? t("cv.files.lines", { f: files.length, n })
      : t("cv.lines", { n });
  }
  if (doc.kind === "sheet")
    return t("cv.rows", {
      n: doc.sheet?.rows?.length || 0,
      cols: t("cv.cols", { n: doc.sheet?.columns?.length || 0 }),
    });
  return "";
}

/** Open a piece of code from the chat (« Aperçu » on an HTML, SVG or diagram block) as a new artifact. */
export function openCode(c, lang, code, title = "") {
  const aid = `l${Date.now().toString(16)}${Math.random().toString(16).slice(2, 6)}`;
  const doc = {
    v: 1,
    kind: "code",
    title,
    lang: (state.conv?.lang || state.prefs.lang) === "en" ? "en" : "fr", // the conversation's language
    code: { lang, text: code },
    media: {},
  };
  const s = store(c);
  s.list[aid] = { aid, kind: "code", versions: [], cur: 0, draft: null };
  pushVersion(s.list[aid], doc, t("cv.label.created"), null, { owner: c });
  s.active = aid;
  handlers.save(c);
  open(aid, { focus: true });
}

/** The Word files opened here, by their SHA-256 (base64): the .docx downloaded later is that file with the changes
 * written in (docx_round.patch). Kept for a reload too (IndexedDB, keep.js), in this browser only. */
const originals = new Map();
const ORIGINAL = "docx-src";

// Imported Word files from older conversations still use their original bytes for export.
/** The Word file a document was opened from (base64), or "" when this browser no longer holds it. */
async function originalOf(doc) {
  const sha = doc?.source?.kind === "docx" ? doc.source.sha : "";
  if (!sha) return "";
  if (originals.has(sha)) return originals.get(sha);
  const rows = conv?.id ? await kept.load(conv.id) : new Map();
  const got = rows.get(`${ORIGINAL}/${sha}`)?.content || "";
  if (got) originals.set(sha, got);
  return got;
}

// — the panel

function ensurePanel() {
  if (panel) return panel;
  panel = h("aside", {
    id: "canvas",
    class: "cv",
    hidden: true,
    "aria-labelledby": "cv-title",
    tabindex: "-1",
  });
  document.querySelector(".app")?.append(panel);
  panel.before(divider());
  return panel;
}

const recovering = new WeakMap(); // an immediate ZIP download must await the same pictures as the preview
function recoverPictures(a, c) {
  const doc = current(a);
  const rev = a.versions[a.cur]?.sha || (!viewingOld(a) && a.project.head);
  if (!rev || a.draft || !doc || recovering.has(doc)) return;
  const photos = cc.assetNames(doc);
  const missing = path => {
    const entry = cm.entryOf(c, a.aid, photos.get(path), doc.media);
    return !entry?.data || entry.lite;
  };
  if (!cc.filesOf(doc).some(f => f.text.match(/images\/[a-z0-9][a-z0-9-]{0,47}\.(?:jpg|png)/g)?.some(missing))) return;
  const ctx = gitCtx(a, c);
  recovering.set(doc, loadGit().then(g => current(a) === doc && g.recoverMedia(ctx, rev))
    .catch(() => {}).finally(() => {
      recovering.delete(doc);
      if (current(a) === doc) ctx.render();
    }));
}

export function open(aid, { focus = true, quiet = false } = {}) {
  // On a cold start the deliveries dialog can open before renderChat binds the conversation.
  if (!conv && state.conv?.canvas?.list?.[aid]) setConversation(state.conv);
  const a = art(aid);
  if (!a) return;
  ensurePanel();
  offered?.remove(); // the « prête » toast has done its job
  offers += 1; // and one still to come is not shown
  if (hosted) dropHosted(); // one thing at a time beside the chat: the workbook gives way
  const was = view.aid;
  if (was !== aid && sheetFull) leaveSheetFull();
  if (was !== aid)
    view = {
      aid,
      tab: null,
      sel: null,
      chart: null,
      console: [],
      drafts: {},
      toFirst: true,
    };
  const first = panel.hidden;
  if ((first || was !== aid) && a.kind === "code" && a.project?.id) recoverPictures(a, conv);
  // what opened it: also a card's « Ouvrir » pressed while the panel was already open (a streamed deck opens it)
  if (first || (focus && !panel.contains(document.activeElement))) {
    returnFocus = document.activeElement;
    returnAt = whereIs(returnFocus);
  }
  // where the chat stood before the panel takes its room (app.js glides it there: no layout jump)
  const before = first ? handlers.beforeOpen?.() : null;
  panel.hidden = false;
  document.documentElement.classList.add("cv-open");
  if (first) handlers.onOpen?.(before);
  store().active = aid;
  render();
  // a phone: the change made while the sheet was closed is replayed once it opens on it (« voir Bird agir »)
  if (acting.has(a)) actOn(a);
  const modal = isModal();
  setModal(modal || sheetFull);
  if (first && !quiet)
    announce(
      t("cv.live.opened", {
        title: current(a)?.title || t(`cv.kind.${a.kind}`),
      }),
    );
  // a full-screen sheet takes the focus even when it opens by itself (a streamed creation): what is under it is inert
  if (focus || (modal && first))
    panel.querySelector("#cv-title")?.focus({ preventScroll: true });
  if (first || was !== aid) {
    handlers.changed?.(aid); // its cards in the chat say « Affiché »
    if (was && was !== aid) handlers.changed?.(was);
  }
}

export function close(refocus = true) {
  if (!panel || panel.hidden) return;
  if (sizing) sizeEnd({}); // closed mid-drag: no overlay, no pointer capture left behind
  view.stage?.querySelector(".cv-coding")?.remove();
  if (view.webReads) {
    for (const request of view.webReads.pending.values()) request.abort();
    view.webReads = null;
    view.stageHtml = null;
  }
  panel.hidden = true;
  hideSelBar();
  if (sheetFull) leaveSheetFull();
  setModal(false);
  document.documentElement.classList.remove("cv-open");
  fitWidth(); // hides the divider
  dropHosted();
  handlers.onClose?.();
  if (view.aid) handlers.changed?.(view.aid); // its cards say « Ouvrir » again
  closePops();
  if (refocus) giveFocusBack();
}

let returnAt = null; // how to find the opener again once its turn is drawn again (its card says « Affiché »)

/** A way back to `el` that survives a redraw of its turn: the turn's id and the control's data-act or id. */
export function whereIs(el) {
  if (!el || el === document.body) return null;
  return {
    turn: el.closest?.("[data-turn]")?.getAttribute("data-turn") || null,
    act: el.getAttribute?.("data-act") || null,
    id: el.id || null,
  };
}

/** The control found again from whereIs(), or null. */
export function findAgain(at, root = document) {
  if (!at) return null;
  const esc = (v) => (globalThis.CSS?.escape ? CSS.escape(v) : String(v).replace(/["\\]/g, "\\$&"));
  if (at.act) {
    const scope = at.turn ? root.querySelector(`[data-turn="${esc(at.turn)}"]`) : root;
    const el = scope?.querySelector(`[data-act="${esc(at.act)}"]`);
    if (el) return el;
  }
  return at.id ? root.querySelector(`#${esc(at.id)}`) : null;
}

/** Closing gives the focus back to what opened the panel, found again if it was drawn anew; else the message box,
 *  never <body> (a keyboard or screen-reader user would be sent to the top of the page). */
function giveFocusBack() {
  const back =
    (returnFocus?.isConnected && returnFocus !== document.body ? returnFocus : null) ||
    findAgain(returnAt) ||
    document.getElementById("composer-input");
  returnFocus = null;
  returnAt = null;
  back?.focus({ preventScroll: true });
}

export const isOpen = () => !!panel && !panel.hidden;

function closePops(keep = null, refocus = false) {
  // Escape: focus goes back to what opened the menu (never to <body>); a menu inside the phone sheet or a slide's
  // ⋯ row closes alone, the sheet or the row on the next Escape
  let back = null;
  if (refocus && panel) {
    const pop = panel.querySelector(".cv-pop:not([hidden]):not(.is-inline)");
    if (pop) {
      back = pop.parentElement?.querySelector(":scope > [aria-expanded='true']") || null;
      keep = keep || back;
    } else {
      back = panel.querySelector(".cv-head.is-more [data-k='more'], .cv-block-tools.is-more > .cv-btools-more");
      panel.querySelectorAll(".cv-block-tools.is-more").forEach((x) => {
        x.classList.remove("is-more");
        x.querySelector(".cv-btools-more")?.setAttribute("aria-expanded", "false");
      });
    }
  }
  panel?.querySelectorAll(".cv-pop").forEach((p) => (p.hidden = true));
  panel
    ?.querySelectorAll(".cv-head.is-more") // a slide's own ⋯ row stays open while one of its menus is used
    .forEach((x) => !x.contains(keep) && x.classList.remove("is-more"));
  panel
    ?.querySelectorAll("[aria-expanded='true']:not(.cv-btools-more)")
    .forEach((b) => b.setAttribute("aria-expanded", "false"));
  panel?.querySelectorAll(".cv-head").forEach(sheetRows);
  panel?.querySelector(".cv-head.is-more [data-k='more']")?.setAttribute("aria-expanded", "true");
  back?.focus({ preventScroll: true });
}

/** Keep the downloads visible until the user expands the palette in the phone sheet. */
function sheetRows(head) {
  const on = head.classList.contains("is-more");
  head.querySelectorAll(".cv-dl-pop").forEach((p) => {
    p.classList.toggle("is-inline", on);
    p.hidden = !on;
  });
}

/** Arrow keys in a menu (Up, Down, Home, End) and in the theme radiogroup (the four arrows also select). */
function rove(e) {
  if (!/^(Arrow(Up|Down|Left|Right)|Home|End)$/.test(e.key)) return;
  const el = document.activeElement;
  if (!el || !panel.contains(el)) return;
  const menu = el.matches("[role^='menuitem']") && el.closest("[role='menu']");
  const group = el.matches("[role='radio']") && el.closest("[role='radiogroup']");
  if (!menu && !group) return;
  const items = [...(menu || group).querySelectorAll(menu ? "[role^='menuitem']" : "[role='radio']")].filter(
    (x) => !x.disabled && x.offsetParent !== null,
  );
  let k = roveIndex(items.length, items.indexOf(el), e.key, menu ? "vertical" : "both");
  if (k < 0) return;
  if (group && group.classList.contains("cv-themes") && /^(ArrowUp|ArrowDown)$/.test(e.key)) {
    const columns = items.filter((x) => x.offsetTop === items[0].offsetTop).length;
    k = (items.indexOf(el) + (e.key === "ArrowUp" ? -columns : columns) + items.length) % items.length;
  }
  e.preventDefault();
  const next = items[k];
  if (menu) return next.focus();
  const key = next.dataset.k;
  const inSheet = !!next.closest(".cv-head.is-more");
  next.click(); // a radio is chosen as it gets focus; the panel may be drawn again
  if (inSheet) reopenSheet();
  else if (next.closest(".cv-theme-pop")) reopenThemes();
  (key && panel.querySelector(`[data-k="${CSS.escape(key)}"]`))?.focus({ preventScroll: true });
}

/** The phone's tools sheet open again after the panel was drawn again (a theme or a version chosen in it). */
function reopenSheet() {
  const hd = panel?.querySelector(".cv-head");
  hd?.classList.add("is-more");
  hd?.querySelector("[data-k='more']")?.setAttribute("aria-expanded", "true");
  if (hd) sheetRows(hd);
}

/** A popover just shown, kept inside the panel and the viewport (the phone sheet's menus, « Demander à Bird »). */
function fitPop(pop) {
  if (!pop || pop.hidden) return;
  pop.style.translate = "";
  const vw = document.documentElement.clientWidth || window.innerWidth;
  const box = panel?.getBoundingClientRect();
  const lo = Math.max(8, (box?.left ?? 0) + 8);
  const hi = Math.min(vw - 8, (box?.right ?? vw) - 8);
  pop.style.maxInlineSize = `${Math.max(160, Math.round(hi - lo))}px`;
  const r = pop.getBoundingClientRect();
  const dx = popShift(r.left, r.right, lo, hi);
  if (dx) pop.style.translate = `${Math.round(dx)}px 0`;
}

function render() {
  if (editing) leaveEditor(false); // a redraw (another version, a theme…) closes the editor, its typing saved
  if (!selBar?.contains(document.activeElement)) hideSelBar(); // its words may be gone
  if (!panel || panel.hidden || hosted) return;
  const a = art(view.aid);
  if (!a) return close(false);
  const doc = current(a);
  if (!doc) return;
  const body = panel.querySelector(".cv-body");
  const scroll = body ? body.scrollTop : 0;
  const keep =
    document.activeElement && panel.contains(document.activeElement)
      ? focusPath(document.activeElement)
      : null;
  panel.classList.toggle("is-old", viewingOld(a)); // read only: canvas.css hides every tool
  panel.classList.toggle("is-large", wide());
  const nbody = bodyOf(a, doc);
  const slot = nbody.querySelector?.(".cv-stage-slot");
  if (!(slot && inPlace(a, doc, nbody, slot))) {
    panel.replaceChildren(head(a, doc), status(a, doc), nbody);
    if (slot) {
      const st = stage();
      if (!st.isConnected) {
        // a stage put back (another tab was shown): its frames reload, so they start afresh
        st.querySelector(".cv-viewport").replaceChildren();
        view.frames.clear();
        view.stageHtml = null;
      }
      slot.replaceWith(st);
    }
  }
  if (slot) syncStage();
  mountFind(a, doc);
  for (const r of panel.querySelectorAll(".cv-doc")) {
    pages.paginate(r); // the pages are laid out once the paper has its width
    pages.watch(r);
  }
  const nb = panel.querySelector(".cv-body");
  if (nb) nb.scrollTop = scroll;
  if (keep) restorePath(keep);
  fitWidth();
  // a document opened for the first time: straight to section 1 (its cover is one scroll above, never 600 px of
  // white before the first line)
  if (view.toFirst && doc.kind === "doc" && !a.draft && nb)
    requestAnimationFrame(() => {
      const first = panel.querySelector(".cv-doc .cv-sec-head");
      if (!first || !view.toFirst) return;
      view.toFirst = false;
      nb.scrollTop +=
        first.getBoundingClientRect().top - nb.getBoundingClientRect().top - 16;
    });
}

/** Redraw around the preview stage without moving it (an iframe moved in the page reloads). False: not possible. */
function inPlace(a, doc, nbody, slot) {
  const st = view.stage;
  if (!st || !panel.contains(st)) return false;
  const obody = st.closest(".cv-body");
  const opane = st.closest(".cv-pane");
  const npane = slot.closest(".cv-pane");
  const ok = [...obody.children];
  const nk = [...nbody.children];
  const op = [...opane.children];
  const np = [...npane.children];
  if (ok.length !== nk.length || op.length !== np.length || op.indexOf(st) !== np.indexOf(slot)) return false;
  panel.querySelector(".cv-head")?.replaceWith(head(a, doc));
  panel.querySelector(".cv-status")?.replaceWith(status(a, doc));
  op.forEach((c, i) => c !== st && c.replaceWith(np[i]));
  ok.forEach((c, i) => c !== opane && c.replaceWith(nk[i]));
  for (const k of ["data-aid", "data-tab"]) obody.setAttribute(k, nbody.getAttribute(k) || "");
  return true;
}

function focusPath(el) {
  const k = el.closest("[data-k]");
  return k ? k.dataset.k : null;
}
function restorePath(k) {
  const el = panel.querySelector(`[data-k="${CSS.escape(k)}"]`);
  el?.focus({ preventScroll: true });
}

function head(a, doc) {
  const kind = doc.kind || a.kind;
  const versions = versionMenu(a);
  const themes = kind === "deck" || kind === "doc" ? themeMenu(a, doc, kind) : null;
  // a phone (< 640 px): one row « × | title | ⋯ »; the ⋯ opens the tools as a sheet at the bottom (canvas.css)
  const more = button(
    "btn-quiet btn-icon cv-more",
    "more",
    t("cv.more"),
    (e) => {
      const head = e.currentTarget.closest(".cv-head");
      const on = !head.classList.contains("is-more");
      closePops();
      head.classList.toggle("is-more", on);
      sheetRows(head);
      e.currentTarget.setAttribute("aria-expanded", String(on));
      if (on) head.querySelector(".cv-tools button:not(:disabled)")?.focus();
    },
    { "aria-expanded": "false", "aria-controls": "cv-tools", "data-k": "more" },
  );
  return h(
    "header",
    { class: "cv-head" },
    h(
      "div",
      { class: "cv-heading" },
      h(
        "span",
        { class: "cv-kind" },
        t(`cv.kind.${kind}`),
        // the size line joins the subtitle on a phone (the status row is gone there)
        h("span", { class: "cv-sub", text: ` · ${sizeText(doc, true)}` }),
      ),
      titleOf(a, doc, kind),
    ),
    h(
      "div",
      {
        class: "cv-tools",
        id: "cv-tools",
        role: "group",
        "aria-label": t("cv.more"),
      },
      versions,
      themes,
      kind === "deck" || kind === "doc"
        ? sheetLabelled(
            button("btn-quiet btn-icon cv-find-btn", "search", t("cv.find"), () => toggleFind(), {
              "aria-pressed": String(!!view.find),
              "aria-keyshortcuts": ariaKeys("Mod+F", MAC),
              title: tipKeys(t("cv.find"), "Mod+F"),
              "data-k": "find",
            }),
          )
        : null,
      // in the phone sheet, a labelled row « Copier le texte » (its visible words are its name)
      sheetLabelled(
        button("btn-quiet btn-icon cv-copy", "copy", t("cv.copy.text"), () => copyDoc(doc), {
          "data-k": "copy",
        }),
      ),
      downloadMenu(doc),
      button(
        "btn-quiet btn-icon cv-wide",
        "expand",
        t(wide() ? "cv.narrow" : "cv.wide"),
        () => setWide(!wide()),
        {
          "aria-pressed": String(wide()),
          "data-k": "wide",
        },
      ),
    ),
    h("div", {
      class: "cv-scrim",
      "aria-hidden": "true",
      onclick: () => closePops(),
    }),
    more,
    button(
      "btn-quiet btn-icon cv-close",
      "cross",
      t("cv.close"),
      () => close(),
      { "data-k": "close", title: tipKeys(t("cv.close"), "Escape"), "aria-keyshortcuts": "Escape" },
    ),
  );
}

const MAC = isMac();
/** A tooltip with its shortcut in the person's language: « Rechercher et remplacer (Ctrl+F) », « (⌘F) » on a Mac. */
const tipKeys = (label, combo) => withKeys(label, combo, { mac: MAC, lang: state.prefs.lang });
const keysText = (combo) => keyLabel(combo, { mac: MAC, lang: state.prefs.lang });

/** The panel's title. Click (or Entrée, F2) to rename it, as in a word processor: Entrée or leaving the field keeps
 * the new name as a version (« Titre modifié »), Échap gives the old one back. Read only while Bird writes or an
 * older version is shown. The <h2> stays the panel's name and the focus target when it opens. */
function titleOf(a, doc, kind) {
  const name = doc.title || t(`cv.kind.${kind}`);
  const h2 = h("h2", { id: "cv-title", class: "cv-title", tabindex: "-1" });
  if (a.draft || viewingOld(a)) {
    h2.textContent = name;
    return h2;
  }
  const btn = h("button", {
    type: "button",
    class: "cv-title-btn",
    "data-k": "rename",
    title: tipKeys(t("cv.rename"), "F2"),
    "aria-describedby": renameHintId(),
    text: name,
  });
  const start = () => {
    const input = h("input", {
      type: "text",
      class: "cv-title-input",
      value: doc.title || "",
      maxlength: "200",
      "aria-label": t("cv.rename.label"),
      "data-k": "rename-input",
      autocomplete: "off",
      spellcheck: "true",
    });
    let done = false;
    const finish = (save) => {
      if (done) return;
      done = true;
      const value = input.value.replace(/\s+/g, " ").trim();
      if (save && value && value !== (doc.title || "")) {
        commit((d) => setPath(d, "title", value), t("cv.label.rename"), { kind: "title" });
        announce(t("cv.renamed", { title: value }));
        restorePath("rename");
      } else {
        h2.replaceChildren(btn);
        btn.focus({ preventScroll: true });
      }
    };
    input.addEventListener("keydown", (e) => {
      e.stopPropagation(); // « ? », « / » are letters of the title here
      if (e.key === "Enter") {
        e.preventDefault();
        finish(true);
      } else if (e.key === "Escape") {
        e.preventDefault();
        finish(false);
      }
    });
    input.addEventListener("blur", () => finish(true));
    h2.replaceChildren(input);
    input.focus();
    input.select();
  };
  btn.addEventListener("click", start);
  btn.addEventListener("keydown", (e) => {
    if (e.key === "F2") {
      e.preventDefault();
      start();
    }
  });
  h2.append(btn);
  return h2;
}

/** « Renommer (F2) », said after the title's own words (outside the <h2>: the panel's name stays its title). */
function renameHintId() {
  let hint = document.getElementById("cv-rename-hint");
  if (!hint) {
    hint = h("p", { id: "cv-rename-hint", class: "sr-only" });
    document.body.append(hint);
  }
  hint.textContent = t("cv.rename.hint");
  return "cv-rename-hint";
}

// — find and replace (documents and decks)

const findable = () => {
  const a = art(view.aid);
  const k = a && current(a)?.kind;
  return !!a && !a.draft && (k === "doc" || k === "deck");
};

function toggleFind(open = !view.find) {
  if (!findable()) return;
  if (open) {
    view.find = view.find || { q: "", by: "", word: false, cs: false, at: 0 };
    render();
    const q = panel.querySelector(".cv-find [data-k='find-q']");
    q?.focus();
    q?.select();
  } else {
    view.find = null;
    render();
    panel.querySelector("[data-k='find']")?.focus();
  }
}

const findOpts = () => ({ word: !!view.find?.word, caseSensitive: !!view.find?.cs });

function clearFindMarks() {
  globalThis.CSS?.highlights?.delete("cv-find");
  globalThis.CSS?.highlights?.delete("cv-find-at");
}

/** The matches as they are drawn on the page (the words a reader sees), painted with the CSS highlight API: no
 * element is added to the page, so nothing of the layout nor of the in-place editing changes. */
function findRanges() {
  const rx = view.find && matcher(view.find.q, findOpts());
  const root = panel?.querySelector(".cv-body");
  if (!rx || !root) return [];
  const out = [];
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode: (n) =>
      n.parentElement?.closest(".cv-block-tools, .cv-pop, pre, code, button, [hidden], .cv-toc")
        ? NodeFilter.FILTER_REJECT
        : NodeFilter.FILTER_ACCEPT,
  });
  for (let n = walk.nextNode(); n; n = walk.nextNode())
    for (const m of n.nodeValue.matchAll(rx)) {
      const r = document.createRange();
      r.setStart(n, m.index);
      r.setEnd(n, m.index + m[0].length);
      out.push(r);
    }
  return out;
}

function paintFind(scroll = false) {
  clearFindMarks();
  const f = view.find;
  if (!f) return;
  const ranges = findRanges();
  if (ranges.length && globalThis.Highlight && CSS.highlights) {
    f.at = ((f.at % ranges.length) + ranges.length) % ranges.length;
    CSS.highlights.set("cv-find", new Highlight(...ranges));
    CSS.highlights.set("cv-find-at", new Highlight(ranges[f.at]));
  }
  if (scroll && ranges.length) {
    const body = panel.querySelector(".cv-body");
    const box = ranges[f.at].getBoundingClientRect();
    const frame = body.getBoundingClientRect();
    if (box.top < frame.top + 40 || box.bottom > frame.bottom - 40)
      body.scrollTop += box.top - frame.top - frame.height / 3;
  }
}

function mountFind(a, doc) {
  panel.querySelector(".cv-find")?.remove();
  if (!view.find || !findable() || viewingOld(a)) return clearFindMarks();
  const f = view.find;
  const count = h("span", { class: "cv-find-count", role: "status", "aria-live": "polite" });
  const all = button("btn-outline btn-small", null, t("cv.find.all"), () => {
    const n = countMatches(current(art(view.aid)), f.q, findOpts());
    if (!n) return;
    const { q, by } = f;
    if (commit((d) => (replaceAll(d, q, by, findOpts()) ? undefined : false), t("cv.label.replaced"), { kind: "replace" }))
      toast(t("cv.find.done", { n }));
  }, { "data-k": "find-all" });
  const step = (d) => {
    f.at += d;
    paintFind(true);
    sync();
  };
  const prev = button("btn-quiet btn-icon", "chevron", t("cv.find.prev"), () => step(-1), { "data-k": "find-prev", class: "btn btn-quiet btn-icon cv-find-prev" });
  const next = button("btn-quiet btn-icon", "chevron", t("cv.find.next"), () => step(1), { "data-k": "find-next", class: "btn btn-quiet btn-icon cv-find-next" });
  const sync = () => {
    const n = f.q.trim() ? countMatches(current(art(view.aid)), f.q, findOpts()) : 0;
    const shown = findRanges().length;
    count.textContent = !f.q.trim() ? "" : n ? (shown ? t("cv.find.at", { i: Math.min(f.at + 1, shown), n: shown }) : t("cv.find.count", { n })) : t("cv.find.none");
    count.classList.toggle("cv-find-none", !!f.q.trim() && !n);
    all.disabled = !n;
    prev.disabled = next.disabled = shown < 2;
  };
  const field = (key, k, label) => {
    const el = h("input", { class: "cv-find-in", type: "text", value: f[key], placeholder: label, "aria-label": label, "data-k": k, autocomplete: "off", spellcheck: "false", maxlength: "200" });
    el.addEventListener("input", () => {
      f[key] = el.value;
      if (key === "q") {
        f.at = 0;
        paintFind(true);
      }
      sync();
    });
    el.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        if (key === "q") step(e.shiftKey ? -1 : 1);
        else all.click();
      } else if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        toggleFind(false);
      } else if (e.key.length === 1 && !e.ctrlKey && !e.metaKey) e.stopPropagation(); // text, never a shortcut
    });
    return el;
  };
  const opt = (key, label) => {
    const b = button("btn-quiet btn-small cv-find-opt", null, label, () => {
      f[key] = !f[key];
      b.setAttribute("aria-pressed", String(f[key]));
      f.at = 0;
      paintFind();
      sync();
    }, { "aria-pressed": String(!!f[key]), "data-k": `find-${key}` });
    return b;
  };
  const bar = h(
    "div",
    { class: "cv-find", role: "search", "aria-label": t("cv.find") },
    h("div", { class: "cv-find-row" }, icon("search"), field("q", "find-q", t("cv.find.q")), count, prev, next,
      button("btn-quiet btn-icon", "cross", t("cv.find.close"), () => toggleFind(false), { "data-k": "find-close" })),
    h("div", { class: "cv-find-row" }, icon("edit"), field("by", "find-by", t("cv.find.by")), opt("word", t("cv.find.word")), opt("cs", t("cv.find.case")), all),
  );
  panel.querySelector(".cv-head")?.after(bar);
  // the pages are painted after this call (pagination): the marks follow them
  requestAnimationFrame(() => {
    paintFind();
    sync();
  });
  sync();
}

/** Ctrl+B / Ctrl+E while a text is edited in place: the marks around the selection, or taken away. */
function markSelection(el, mark) {
  const sel = window.getSelection();
  if (!sel?.rangeCount || !el.contains(sel.anchorNode) || !el.contains(sel.focusNode)) return;
  const picked = sel.toString();
  if (picked.includes("\n")) return; // a mark never spans two paragraphs
  const out = toggleMark(picked, 0, picked.length, mark);
  if (out.text === picked) return;
  document.execCommand("insertText", false, out.text);
  if (!picked) for (let i = 0; i < mark.length; i++) sel.modify("move", "backward", "character");
}

/** An icon button that shows its name as text in the phone sheet (canvas.css .cv-sheet-label). */
function sheetLabelled(btn) {
  btn.append(h("span", { class: "cv-sheet-label", "aria-hidden": "true", text: btn.getAttribute("aria-label") }));
  return btn;
}

/** « Thème »: one button (the current theme's disc) opening the themes as a radio group of labelled rows; in the
 * phone sheet the rows are shown in place, under a « Thème » label. A theme tried keeps the list open. */
function themeMenu(a, doc, kind) {
  const now = doc.theme || "corporate";
  const pop = h(
    "div",
    { class: "cv-pop cv-theme-pop", hidden: true },
    h("span", { class: "cv-pop-title", id: "cv-theme-title", text: t("cv.theme") }),
    h(
      "div",
      { class: "cv-themes", role: "radiogroup", "aria-labelledby": "cv-theme-title" },
      DECK_THEMES.map((name) =>
        h(
          "button",
          {
            type: "button",
            role: "radio",
            class: "cv-theme-opt",
            "aria-checked": String(now === name),
            tabindex: now === name ? "0" : "-1", // the group is one Tab stop
            "data-k": `theme-${name}`,
            disabled: !!a.draft,
            onclick: () => {
              const inSheet = !!panel?.querySelector(".cv-head.is-more");
              const scroller = inSheet ? ".cv-head .cv-tools" : ".cv-theme-pop";
              const scroll = panel?.querySelector(scroller)?.scrollTop || 0;
              if (kind === "deck" && now !== name) noteHabit(`theme.deck.${name}`); // « Vos habitudes »
              commit(
                (d) => {
                  if (d.theme === name) return false;
                  d.theme = name;
                  // a theme picked by hand is that theme: the colours and fonts of an earlier restyle go with it
                  delete d.tokens;
                  delete d.look;
                },
                t("cv.label.theme.n", { name: t(`cv.theme.${name}`) }),
                { kind: "theme" },
              );
              if (inSheet) reopenSheet();
              reopenThemes();
              const viewport = panel?.querySelector(scroller);
              if (viewport) viewport.scrollTop = scroll;
              const choice = panel?.querySelector(`[data-k="theme-${name}"]`);
              choice?.focus({ preventScroll: true });
              choice?.scrollIntoView({ block: "nearest", inline: "nearest" });
            },
          },
          h("span", { class: `cv-theme-sample cvt-${name}`, "aria-hidden": "true", text: "Aa" }),
          h("span", { class: "cv-theme-name", text: t(`cv.theme.${name}`) }),
        ),
      ),
    ),
  );
  const label = t("cv.theme.now", { name: t(`cv.theme.${now}`) });
  const btn = h(
    "button",
    {
      type: "button",
      class: "btn btn-quiet btn-small cv-theme-btn",
      "aria-haspopup": "true",
      "aria-expanded": "false",
      "aria-label": label,
      title: label,
      "data-k": "themes",
      disabled: !!a.draft,
      onclick: (e) => {
        const openNow = pop.hidden;
        closePops(e.currentTarget);
        pop.hidden = !openNow;
        if (openNow && !pop.closest(".cv-head.is-more")) fitPop(pop);
        e.currentTarget.setAttribute("aria-expanded", String(openNow));
        if (openNow) pop.querySelector("[aria-checked='true']")?.focus();
      },
    },
    h("span", { class: `cv-swatch cvt-${now}`, "aria-hidden": "true" }),
    h("span", { class: "cv-sheet-label", text: label }),
    icon("chevron", "cv-ver-chev"),
  );
  return h("div", { class: "cv-menu-wrap cv-theme-wrap" }, btn, pop);
}

/** The themes list open again after the panel was drawn again (a theme tried on a laptop). */
function reopenThemes() {
  const pop = panel?.querySelector(".cv-theme-pop");
  if (!pop) return;
  pop.hidden = false;
  if (!pop.closest(".cv-head.is-more")) fitPop(pop);
  panel.querySelector("[data-k='themes']")?.setAttribute("aria-expanded", "true");
}

/** The history: one button (« v5 ») opening the list, newest first, each version with its number, its label on two
 * lines, its time and who made it (Bird or you); an older version shown gets « Restaurer » at the list's foot. */
function versionMenu(a) {
  const shown = a.versions[a.cur];
  const old = !a.draft && a.cur < a.versions.length - 1 ? shown : null;
  const pick = (i, e) => {
    const inSheet = !!e.currentTarget.closest(".cv-head.is-more");
    closePops();
    a.cur = i;
    a.draft = null;
    if (a.kind === "code" && a.project?.id) recoverPictures(a, conv);
    handlers.save(conv);
    render();
    handlers.changed?.(a.aid); // its cards in the chat: « Affiché » moves to the version shown
    if (inSheet) reopenSheet(); // the panel is drawn again: the phone sheet stays open
    restorePath("versions");
    announce(t("cv.version.shown", { n: a.versions[a.cur]?.n }));
  };
  const pop = h(
    "div",
    { class: "cv-pop cv-menu cv-versions", role: "menu", "aria-label": t("cv.versions"), hidden: true },
    a.versions
      .map((v, i) => [v, i])
      .reverse()
      .map(([v, i]) =>
        h(
          "button",
          {
            type: "button",
            role: "menuitemradio",
            class: "cv-menu-item cv-ver",
            "aria-checked": String(i === a.cur),
            "data-k": `ver-${v.n}`,
            onclick: (e) => pick(i, e),
          },
          h("span", { class: "cv-ver-n", text: t("cv.version.n", { n: v.n }) }),
          h(
            "span",
            { class: "cv-ver-text" },
            h("span", { class: "cv-ver-label", text: v.label || t("cv.version.n", { n: v.n }) }),
            h("span", { class: "cv-ver-meta", text: hhmm(v.at).replace(/^ · /, "") }),
          ),
          h("span", {
            class: `cv-ver-by${byYou(v) ? " is-you" : ""}`,
            text: t(byYou(v) ? "cv.version.you" : "cv.version.bird"),
          }),
        ),
      ),
    // « Afficher les modifications »: the version shown against the one before it (a word processor's comparison)
    canCompare(a) &&
      h(
        "button",
        {
          type: "button",
          role: "menuitemcheckbox",
          class: "cv-menu-item cv-ver-cmp",
          "aria-checked": String(!!view.diff),
          "data-k": "ver-compare",
          onclick: () => toggleDiff(!view.diff),
        },
        icon("eye"),
        h("span", { text: t("cv.cmp.show") }),
        h("kbd", { class: "cv-menu-keys", "aria-hidden": "true", text: keysText("Mod+Alt+Shift+H") }),
      ),
    old &&
      h(
        "div",
        { class: "cv-ver-foot" },
        button(
          "btn-outline btn-small",
          "retry",
          t("cv.doc.restore"),
          () => {
            closePops();
            restoreOld(a, old);
          },
          { "data-k": "ver-restore" },
        ),
      ),
  );
  const label = !a.versions.length && a.draft ? t("cv.version.writing") : t("cv.version.n", { n: shown?.n || 1 });
  const btn = button(
    "btn-quiet btn-small cv-ver-btn",
    null,
    label,
    (e) => {
      const openNow = pop.hidden;
      closePops(e.currentTarget); // the phone sheet it sits in stays open
      pop.hidden = !openNow;
      if (openNow) fitPop(pop);
      e.currentTarget.setAttribute("aria-expanded", String(openNow));
      if (openNow) (pop.querySelector("[aria-checked='true']") || pop.querySelector("button"))?.focus();
    },
    {
      "aria-haspopup": "menu",
      "aria-expanded": "false",
      "aria-label": t("cv.versions.of", { v: label }),
      "data-k": "versions",
      disabled: !!a.draft || a.versions.length < 2,
    },
  );
  btn.append(icon("chevron", "cv-ver-chev"));
  return h("div", { class: "cv-menu-wrap cv-ver-wrap" }, btn, pop);
}

/** A version made by hand in the panel (it keeps the version it started from), not by Bird. */
const byYou = (v) => !v.bird && (Number.isInteger(v.prev) || !!v.you);

/** « Restaurer »: the older version shown becomes the newest one, a step of yours. */
function restoreOld(a, old) {
  restoreVersion(a, old.n);
  a.versions.at(-1).you = true;
  handlers.save(conv);
  render();
  handlers.changed?.(a.aid);
  announce(t("cv.live.version", { n: a.versions.at(-1).n }));
}

const hhmm = (at) =>
  at
    ? ` · ${new Date(at).toLocaleTimeString(state.prefs.lang === "en" ? "en-GB" : "fr-FR", { hour: "2-digit", minute: "2-digit" })}`
    : "";

function status(a, doc) {
  let what = sizeText(doc);
  if (doc.kind === "doc" && !a.draft) {
    // a document's size as a writer counts it: words, and the time to read them
    const { words, minutes } = docStats(doc);
    if (words) what += ` · ${t("cv.words", { n: words })} · ${t("cv.readtime", { n: minutes })}`;
  }
  const old = !a.draft && a.cur < a.versions.length - 1 ? a.versions[a.cur] : null;
  return h(
    "div",
    { class: `cv-status${a.draft ? " is-writing" : ""}${old ? " is-old" : ""}` },
    h(
      "span",
      {
        role: "status",
        "aria-live": "polite",
        // an older version: « Version 1 sur 2 » is never cut (on a phone its size, already in the header, is left out)
        text: a.draft ? t("cv.writing", { what }) : old ? "" : t("cv.ready", { what }),
      },
      old && [
        h("span", {
          class: "cv-old-n",
          text: t("cv.doc.viewing", { n: old.n, of: a.versions.at(-1).n }),
        }),
        what ? h("span", { class: "cv-old-what", text: ` · ${what}` }) : null,
      ],
    ),
    // « Plan »: the sections or slides, one click away (a word processor's outline, a slide editor's rail)
    !a.draft && !old && !view.diff && (doc.kind === "doc" || doc.kind === "deck") ? outlineMenu(doc) : null,
    // « Modifications »: what this version changed from the one before, highlighted (Ctrl+Alt+Maj+H)
    canCompare(a) && !view.diff
      ? button("btn-quiet btn-small cv-compare-btn", "eye", t("cv.cmp.show.short"), () => toggleDiff(true), {
          "data-k": "compare",
          "aria-label": t("cv.cmp.show"),
          title: tipKeys(t("cv.cmp.show"), "Mod+Alt+Shift+H"),
          "aria-keyshortcuts": ariaKeys("Mod+Alt+Shift+H", MAC),
        })
      : null,
    // a deck: « Présenter » shows it one slide at a time over the whole screen
    doc.kind === "deck" &&
      !view.diff &&
      !a.draft &&
      !old &&
      button(
        "btn-quiet btn-small cv-present-btn",
        "monitor",
        t("cv.present"),
        () => present(0),
        {
          "data-k": "present",
        },
      ),
    // an older version is shown: « Restaurer » makes it the newest one (the history keeps every step)
    old &&
      button(
        "btn-outline btn-small cv-restore",
        "retry",
        t("cv.doc.restore.short"),
        () => restoreOld(a, old),
        { "data-k": "restore", title: t("cv.doc.restore") },
      ),
    old &&
      button(
        "btn-quiet btn-small cv-latest",
        "down",
        t("cv.back.latest"),
        () => {
          a.cur = a.versions.length - 1;
          handlers.save(conv);
          render();
          handlers.changed?.(a.aid);
        },
        { "data-k": "latest" },
      ),
    // « ? »: the keyboard shortcuts of this kind of deliverable (a mouse and a keyboard only: a phone has neither)
    finePointer() &&
      button("btn-quiet btn-icon cv-keys-btn", "keyboard", t("cv.keys.title"), () => showKeys(doc.kind), {
        "data-k": "keys",
        title: tipKeys(t("cv.keys.title"), "?"),
        "aria-keyshortcuts": "?",
        "aria-haspopup": "dialog",
      }),
  );
}

/** « Plan »: a menu of the document's sections (numbered as its pages number them) or the deck's slides; a pick
 * brings it to the top of the pane. */
function outlineMenu(doc) {
  const rows = outline(doc, doc.kind === "doc" ? pages.numbering(doc).heads : null);
  if (rows.length < 2) return null;
  const go = (id) => {
    closePops();
    const root = panel?.querySelector(".cv-body");
    if (!root) return;
    const el =
      id === "cover"
        ? root.querySelector(".cv-slide-wrap")
        : root.querySelector(`.cv-sec-head[data-bid="${CSS.escape(id)}"], .cv-slide-wrap[data-block="${CSS.escape(id)}"]`);
    if (!el) return;
    const strip = root.querySelector(".cv-doc-changes");
    const top = el.getBoundingClientRect().top - root.getBoundingClientRect().top + root.scrollTop;
    root.scrollTo({ top: Math.max(0, top - (strip?.offsetHeight || 0) - 12), behavior: smooth() });
    el.classList.add("is-changed");
    setTimeout(() => el.classList.remove("is-changed"), 1200);
    // the keyboard follows: the heading (or the slide) takes the focus, so Tab continues from there
    const target = el.querySelector(".cv-ed, [tabindex]") || el;
    target.focus?.({ preventScroll: true });
  };
  const pop = h(
    "div",
    { class: "cv-pop cv-menu cv-outline", role: "menu", "aria-label": t("cv.outline"), hidden: true },
    rows.map((r) =>
      h(
        "button",
        { type: "button", role: "menuitem", class: "cv-menu-item cv-outline-item", "data-k": `toc-${r.id}`, onclick: () => go(r.id) },
        r.n ? h("span", { class: "cv-outline-n", text: r.n }) : null,
        h("span", { class: "cv-outline-label", text: r.label || t("cv.slide.n", { n: r.n }) }),
      ),
    ),
  );
  const btn = button(
    "btn-quiet btn-small cv-outline-btn",
    "menu",
    t("cv.outline"),
    (e) => {
      const openNow = pop.hidden;
      closePops(e.currentTarget);
      pop.hidden = !openNow;
      if (openNow) fitPop(pop);
      e.currentTarget.setAttribute("aria-expanded", String(openNow));
      if (openNow) pop.querySelector("button")?.focus();
    },
    { "aria-haspopup": "menu", "aria-expanded": "false", "data-k": "outline" },
  );
  return h("div", { class: "cv-menu-wrap cv-outline-wrap" }, btn, pop);
}

/** The « ? » sheet: the shortcuts of this kind of deliverable, grouped, in a dialog over the panel (Échap or ×
 * closes it, the focus goes back to what opened it). */
function showKeys(kind) {
  if (!panel || panel.hidden) return;
  document.querySelector("body > .cv-keys")?.remove();
  const back = document.activeElement;
  const shut = () => {
    dlg.remove();
    (back?.isConnected ? back : panel.querySelector('[data-k="keys"]') || panel)?.focus?.({ preventScroll: true });
  };
  const closeBtn = button("btn-quiet btn-icon cv-keys-close", "cross", t("cv.keys.close"), shut, { "data-k": "keys-close" });
  const dlg = h(
    "div",
    { class: "cv-keys", role: "dialog", "aria-modal": "true", "aria-labelledby": "cv-keys-title" },
    h(
      "div",
      { class: "cv-keys-box" },
      h("div", { class: "cv-keys-head" }, h("h3", { id: "cv-keys-title", text: t("cv.keys.title") }), closeBtn),
      shortcutGroups(kind).map((g) =>
        h(
          "section",
          { class: "cv-keys-group" },
          h("h4", { text: t(g.key) }),
          h(
            "dl",
            {},
            g.rows.map((r) => [
              h("dt", {}, h("kbd", { text: keysText(r.combo) })),
              h("dd", { text: t(r.key) }),
            ]),
          ),
        ),
      ),
    ),
  );
  dlg.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      shut();
    } else if (e.key === "Tab") {
      e.preventDefault(); // one control inside: the focus stays on it (a modal dialog)
      closeBtn.focus();
    }
  });
  dlg.addEventListener("click", (e) => {
    if (e.target === dlg) shut();
  });
  document.body.append(dlg); // over everything, as a modal dialog (the panel is a size container)
  closeBtn.focus();
}

function downloadMenu(doc) {
  const items = [];
  if (doc.kind === "deck")
    items.push(
      ["pptx", t("cv.download.pptx")],
      ["docx", t("cv.download.docx")],
      ["pdf", t("cv.download.pdf")],
      ["md", t("cv.download.md")],
      ["html", t("cv.download.html")],
    );
  else if (doc.kind === "doc")
    items.push(
      ["docx", t("cv.download.docx")],
      ["pdf", t("cv.download.pdf")],
      ["md", t("cv.download.md")],
      ["html", t("cv.download.html")],
    );
  else if (doc.kind === "sheet")
    items.push(["xlsx", t("cv.download.xlsx")], ["csv", t("cv.download.csv")]);
  else {
    const files = cc.filesOf(doc);
    const f = files.find((x) => x.name === view.file) || files[cc.entryIndex(files)];
    items.push(["file", t("cv.download.this", { name: f.name })]);
    if (files.length > 1 || cc.WEB.has(f.lang))
      items.push(["zip", t("cv.download.zip", { n: files.length })]);
  }
  const pop = h(
    "div",
    { class: "cv-pop cv-menu cv-dl-pop", role: "menu", "aria-label": t("cv.download.as"), hidden: true },
    h("span", { class: "cv-pop-title cv-sheet-only", "aria-hidden": "true", text: t("cv.download.as") }),
    items.map(([fmt, label]) =>
      h(
        "button",
        {
          type: "button",
          role: "menuitem",
          class: "cv-menu-item",
          "data-k": `dl-${fmt}`,
          onclick: () => {
            closePops();
            exportAs(doc, fmt);
          },
        },
        icon(fmt === "pdf" ? "file" : fmt === "md" ? "markdown" : fmt === "html" ? "code" : "download"),
        h("span", { text: label }),
        fmt === "pdf" && (doc.kind === "doc" || doc.kind === "deck")
          ? h("kbd", { class: "cv-menu-keys", "aria-hidden": "true", text: keysText("Mod+P") })
          : null,
      ),
    ),
  );
  const btn = button(
    "btn-quiet btn-icon cv-dl-btn",
    "download",
    t("cv.download"),
    (e) => {
      const openNow = pop.hidden;
      closePops(e.currentTarget); // the phone sheet it sits in stays open
      pop.hidden = !openNow;
      if (openNow) fitPop(pop);
      e.currentTarget.setAttribute("aria-expanded", String(openNow));
      if (openNow) pop.querySelector("button")?.focus();
    },
    { "aria-haspopup": "menu", "aria-expanded": "false", "data-k": "download" },
  );
  return h("div", { class: "cv-menu-wrap cv-dl-wrap" }, btn, pop);
}

/** The picture files of a code page as ``data:`` addresses for the preview (the bytes this browser keeps). */
function codeAssets(doc, aid) {
  const out = new Map();
  for (const [name, id] of cc.assetNames(doc)) {
    const m = cm.entryOf(conv, aid, id, doc.media);
    if (m?.data) out.set(name, `data:image/${m.fmt === "png" ? "png" : "jpeg"};base64,${m.data}`);
  }
  return out;
}

async function codeZip(doc) {
  const files = cc.filesOf(doc);
  const aid = aidOf(doc);
  for (const [name, id] of cc.assetNames(doc)) {
    const m = cm.entryOf(conv, aid, id, doc.media);
    if (m?.data) files.push({ name, bytes: cc.b64Bytes(m.data) });
  }
  const credits = cc.creditsFile(doc, (doc.lang || state.prefs.lang) === "en");
  if (credits && !files.some((f) => f.name === credits.name)) files.push(credits);
  // a script written with import / export behind a classic tag: the downloaded page loads it as the preview does
  const offline = await cc.classicZipFiles(cc.moduleZipFiles(files), vendorTexts);
  if (!offline) toast(state.prefs.lang === "en"
    ? "Source ZIP saved without Three.js. Retry to include it."
    : "Archive source sans Three.js. Réessayez pour inclure la bibliothèque.", "error");
  return cc.zip(offline || cc.moduleZipFiles(files));
}

async function exportAs(doc, fmt) {
  if (fmt === "pdf") return printDoc(doc);
  // Markdown and a web page are written here, from the document itself: nothing is sent
  if (fmt === "md") return download(`${slug(doc.title)}.md`, "text/markdown;charset=utf-8", docText(doc) + "\n");
  if (fmt === "html") {
    const { docHtml } = await import("./canvas-export.js"); // loaded at the first web page asked for
    return download(`${slug(doc.title)}.html`, "text/html;charset=utf-8", pageOf(doc, docHtml));
  }
  if (fmt === "file") {
    const files = cc.filesOf(doc);
    const f = files.find((x) => x.name === view.file) || files[cc.entryIndex(files)];
    return download(f.name, `${cc.MIME[f.lang] || "text/plain"};charset=utf-8`, f.text);
  }
  if (fmt === "zip" && recovering.has(doc)) await recovering.get(doc);
  if (fmt === "zip")
    return download(
      `${slug(doc.title)}.zip`,
      "application/zip",
      new Blob([await codeZip(doc)], { type: "application/zip" }),
    );
  if (fmt === "csv") {
    const values = sheet.compute(doc.sheet.rows);
    return download(
      `${slug(doc.title)}.csv`,
      "text/csv;charset=utf-8",
      "﻿" + sheet.toCsv(doc.sheet.columns, values),
    );
  }
  const used = {};
  const ids = (doc.blocks || []).flatMap((b) =>
    (b.parts || []).filter((p) => p.t === "image" && p.media).map((p) => p.media),
  );
  if (doc.cover?.media && !doc.cover.off) ids.push(doc.cover.media); // a deck's cover photo, a document's header
  const aid = aidOf(doc);
  for (const id of ids) {
    const m = cm.entryOf(conv, aid, id, doc.media);
    if (m?.data) used[id] = m.data;
  }
  // a Word file opened here: the download is that file with the changes written in (its pictures are already in it)
  const original = fmt === "docx" ? await originalOf(doc) : "";
  if (original) for (const id of Object.keys(used)) if (/^d\d/.test(id)) delete used[id];
  toast(t("cv.downloading"));
  try {
    const r = await fetch("/api/canvas/export", {
      method: "POST",
      headers: { ...handlers.headers(), "Content-Type": "application/json" },
      body: JSON.stringify({ doc, format: fmt, media: used, ...(original ? { original } : {}) }),
    });
    if (!r.ok) {
      let why = `HTTP ${r.status}`;
      try {
        why = (await r.json()).detail?.message || why;
      } catch {
        /* not JSON */
      }
      return toast(t("cv.download.failed", { why }), "error");
    }
    const blob = await r.blob();
    const patched = /^patched/.test(r.headers.get("X-Bird-Docx") || "");
    // the person's own file, under its own name; a new file when the original is no longer here
    if (doc.source?.kind === "docx" && fmt === "docx" && !patched) toast(t("cv.docx.rebuilt"));
    download(patched ? doc.source.name || `${slug(doc.title)}.docx` : `${slug(doc.title)}.${fmt}`, blob.type, blob);
  } catch (e) {
    toast(t("cv.download.failed", { why: String(e?.message || e) }), "error");
  }
}

// ASCII only (« La mobilité douce » -> La-mobilite-douce): a Blob download with an accented name arrives as
// « download » in some browsers, as the server's own Content-Disposition fallback already knew
export const slug = (s) =>
  String(s || "bird")
    .normalize("NFD")
    .replace(/\p{M}+/gu, "")
    .replace(/œ/g, "oe")
    .replace(/Œ/g, "OE")
    .replace(/æ/g, "ae")
    .replace(/[^A-Za-z0-9 _-]+/g, "")
    .trim()
    .replace(/\s+/g, "-")
    .slice(0, 60) || "bird";

function copyDoc(doc) {
  if (doc.kind === "code") {
    const files = cc.filesOf(doc);
    const f = files.find((x) => x.name === view.file) || files[cc.entryIndex(files)];
    return copyText(f.text, t("cv.copied.file", { name: f.name }));
  }
  if (doc.kind === "sheet")
    return copyText(
      sheet.toCsv(doc.sheet.columns, sheet.compute(doc.sheet.rows), "\t"),
      t("cv.copied"),
    );
  return copyText(docText(doc), t("cv.copied"));
}

/** The document or the deck as one web page (canvas-export.js): its pictures embedded from the bytes this browser
 * keeps, each with its credit; its notes and sources at the end. */
function pageOf(doc, docHtml) {
  const aid = aidOf(doc);
  const en = (doc.lang || state.prefs.lang) === "en";
  const word = (k) => CANVAS_STRINGS[en ? "en" : "fr"][k] || t(k);
  return docHtml(doc, {
    lang: en ? "en" : "fr",
    notes: doc.kind === "doc" ? pages.footnotes(doc) : [],
    image: (id) => {
      const m = id && cm.entryOf(conv, aid, id, doc.media);
      if (!m?.data) return null;
      const fmt = m.fmt === "png" ? "png" : m.fmt === "webp" ? "webp" : "jpeg";
      return { src: `data:image/${fmt};base64,${m.data}`, credit: mediaMeta(doc, id, aid)?.credit || "" };
    },
    words: {
      credit: word("cv.credit"),
      source: word("cv.html.source"),
      notes: word("cv.html.notes"),
      sources: word("cv.html.sources"),
      speaker: word("cv.html.speaker"),
      made: word("cv.html.made"),
    },
  });
}

/** The document as Markdown (copy, and what « Copier » puts in an e-mail or a note). */
export function docText(doc) {
  const out = [`# ${doc.title || ""}`];
  if (doc.subtitle) out.push(`_${doc.subtitle}_`);
  for (const b of doc.blocks || []) {
    out.push("", `## ${b.title || ""}`);
    for (const p of b.parts || []) {
      if (p.t === "text" || p.t === "callout") out.push(p.text);
      else if (p.t === "heading") out.push(`### ${p.text}`);
      else if (p.t === "list")
        out.push(
          ...p.items.map((i) =>
            i.startsWith("  ") ? `  - ${i.trim()}` : `- ${i}`,
          ),
        );
      else if (p.t === "kpi")
        out.push(
          ...p.items.map(
            (k) =>
              `- **${k.value}** ${k.label}${k.delta ? ` (${k.delta})` : ""}`,
          ),
        );
      else if (p.t === "timeline")
        out.push(...p.items.map((x) => `- **${x.when}** ${x.what}`));
      else if (p.t === "quote")
        out.push(`> ${p.text}${p.by ? ` — ${p.by}` : ""}`);
      else if (p.t === "table")
        out.push(
          ...p.rows.map(
            (r, i) =>
              `| ${r.join(" | ")} |${i === 0 ? `\n|${r.map(() => "---").join("|")}|` : ""}`,
          ),
        );
      else if (p.t === "chart")
        out.push(
          `| ${p.columns.join(" | ")} |`,
          `|${p.columns.map(() => "---").join("|")}|`,
          ...p.rows.map((r) => `| ${r.join(" | ")} |`),
        );
      else if (p.t === "code") out.push("```" + (p.lang || ""), p.text, "```");
      else if (p.t === "image") {
        const m = mediaMeta(doc, p.media);
        if (m?.credit) out.push(`_${t("cv.credit")} : ${m.credit}_`);
      }
    }
    if (b.notes) out.push("", `> ${b.notes}`);
  }
  return out.join("\n");
}

function bodyOf(a, doc) {
  const kind = doc.kind || a.kind;
  if (view.diff && cmp && canCompare(a)) return compareView(a);
  if (kind === "code") return codeView(a, doc);
  if (kind === "sheet") return sheetView(a, doc);
  citeSources = doc.sources || []; // every view names its own sources in its chips, never another artifact's
  return withTokens(
    h(
      "div",
      { class: `cv-body cv-kind-${kind} cvt-${doc.theme || "corporate"}` },
      kind === "doc" ? docChangeStrip(a) : null,
      kind === "deck" ? deckView(a, doc) : pages.docView(a, doc, docApi),
    ),
    doc,
  );
}

// The document's design tokens (a restyle: « violet #6D28D9 et police Poppins »), set by canvas-tokens.js, loaded
// on first need: a document without tokens never loads it.
let tokensMod = null;
function withTokens(el, doc) {
  if (!doc?.look) return el;
  if (tokensMod) tokensMod.apply(el, doc);
  else
    import("./canvas-tokens.js")
      .then((m) => {
        tokensMod = m;
        m.apply(el, doc);
      })
      .catch(() => {});
  return el;
}

// — inline editing

const finePointer = () => !!window.matchMedia?.("(pointer: fine)").matches;
/** The one « Entrée pour modifier » every editable block points to (aria-describedby), made once in the page. */
function editHintId() {
  let hint = document.getElementById("cv-edit-hint");
  if (!hint) {
    hint = h("p", { id: "cv-edit-hint", class: "sr-only" });
    document.body.append(hint);
  }
  hint.textContent = t("cv.edit.key");
  return "cv-edit-hint";
}

// the controls inside a slide that act by themselves (a source chip, a link, a credit's ⓘ): neither the editing of
// the text around them nor a phone's « touch the slide to present » may swallow them
const OWN_CONTROLS = "a, summary, details, .cv-cite, .cv-slide-src, button";

/** Words of ``el`` selected by a drag (a click after it must not turn them into a caret). */
function dragged(el) {
  const sel = window.getSelection?.();
  return !!sel && !sel.isCollapsed && sel.toString().trim().length > 0 && el.contains(sel.anchorNode);
}

function editable(
  tag,
  cls,
  text,
  path,
  { multiline = false, label = "", unchanged = null } = {},
) {
  const el = h(tag, {
    class: `${cls} cv-ed`,
    tabindex: "0",
    "data-k": `ed-${path}`,
    "data-path": path,
    // the text itself is the name (a slide's title is read, not « Titre — Cliquez pour modifier » eight times);
    // the shared hint is the description, the tooltip only where there is a mouse (UX audit 03/12/2026). Only on a
    // heading: a list item or a paragraph takes no name from its text, so a title would BE its name (« Click to
    // edit » read for every bullet: audit 03/12/2026)
    title:
      finePointer() && /^h[1-6]$/i.test(tag)
        ? label
          ? `${label} — ${t("cv.edit.hint")}`
          : t("cv.edit.hint")
        : null,
    "aria-describedby": editHintId(),
  });
  paintInline(el, text);
  const start = (e) => {
    const a = art(view.aid);
    // a phone: a touch on a slide opens it full screen (present), the text is changed with « Demander à Bird »
    if (
      !a ||
      a.draft ||
      el.isContentEditable ||
      viewingOld(a) ||
      (isPhone() && el.closest(".cv-slide"))
    )
      return;
    const before = String(text ?? "");
    // the raw text, markers included, is what one edits; a footnote call stays the page's superscript: one atom that
    // Backspace removes whole and that names its note (never a « [^1] » in the middle of the line, owner 04/12/2026)
    const notes = noteMarks();
    el.replaceChildren(
      ...pages.refRuns(before, notes.marks).map((r) => (r[0] === "fn" ? refChip(r[1], notes) : r[1])),
    );
    el.contentEditable = "plaintext-only";
    if (el.contentEditable !== "plaintext-only") el.contentEditable = "true";
    el.classList.add("is-editing");
    el.focus();
    // a title or a bullet: all of it selected, retyped at once; a paragraph or a callout: the caret where the person
    // clicked (the first key never replaces a whole paragraph, its calls with it). The keyboard (Entrée, F2): all.
    const range = caretAt(el, multiline ? e : null);
    const sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(range);
    const aid = view.aid;
    const finish = (save) => {
      el.removeEventListener("blur", onBlur);
      el.removeEventListener("keydown", onKey);
      for (const ev of ["copy", "cut"]) el.removeEventListener(ev, onCopy);
      el.removeEventListener("paste", onPaste);
      el.contentEditable = "false";
      el.removeAttribute("contenteditable");
      el.classList.remove("is-editing");
      const value = pages
        .sourceOf(el) // each superscript back to its « [^key] »: the stored Markdown keeps its notes
        .replace(/ /g, " ")
        .replace(/\s+\n/g, "\n")
        .trim();
      if (!save || value === before.trim()) {
        paintField(el, before, notes.marks);
        unchanged?.();
        return;
      }
      // the last call to a note removed: the note goes too, in the same version (never a note nothing points to)
      const gone = pages.refKeys(before).filter((k) => !pages.refKeys(value).includes(k));
      commit(
        (d) => {
          setPath(d, path, value);
          if (d.kind !== "doc" || !gone.length) return;
          const drop = pages.orphanNotes(d, gone);
          if (drop.length) d.footnotes = d.footnotes.filter((x) => !drop.includes(String(x.n)));
        },
        t(
          /(^|:)title$/.test(String(path)) ? "cv.label.title" : "cv.label.text",
        ),
        { kind: `text:${String(path).split(":")[0]}` }, // retyping the same block within 30 s: one version
      );
    };
    const onBlur = () => finish(true);
    const onKey = (e) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        finish(false);
        el.focus();
      } else if (e.key === "Enter" && (!multiline || e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        finish(true);
      } else if ((e.ctrlKey || e.metaKey) && !e.altKey && ["b", "e"].includes(e.key.toLowerCase())) {
        // Ctrl+B: bold, Ctrl+E: code; the marks are typed around the selection (again: taken away), through the
        // editing command, so Ctrl+Z undoes them
        e.preventDefault();
        e.stopPropagation();
        markSelection(el, e.key.toLowerCase() === "b" ? "**" : "`");
      } else if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
        e.stopPropagation(); // « / », « ? » are text here, never the page's shortcuts
      }
    };
    // a copy keeps its calls as « [^1] » (the superscript alone would paste a bare « 1 ») and says, in Bird's own
    // clipboard type, which document they belong to: pasted in this document they stay, pasted in another one they
    // are dropped (keys are per document: « [^1] » there is another source here). Text from anywhere else is pasted
    // as it is, as typing it would be. Both go through the editing commands: Ctrl+Z still undoes them
    const onCopy = (e) => {
      const sel = window.getSelection();
      if (!sel?.rangeCount || sel.isCollapsed || !e.clipboardData) return;
      e.preventDefault();
      const part = sel.getRangeAt(0).cloneContents();
      e.clipboardData.setData("text/plain", pages.sourceOf(part));
      const keys = [...part.querySelectorAll("[data-fn]")].map((x) => x.getAttribute("data-fn"));
      if (keys.length) e.clipboardData.setData(FN_CLIP, JSON.stringify({ aid, keys }));
      if (e.type === "cut") document.execCommand("delete");
    };
    const onPaste = (e) => {
      const s = e.clipboardData?.getData("text/plain");
      if (!s || !/\[\^/.test(s)) return;
      let from = null;
      try {
        from = JSON.parse(e.clipboardData.getData(FN_CLIP) || "null");
      } catch {
        from = null;
      }
      if (!from || from.aid === aid || !Array.isArray(from.keys)) return;
      e.preventDefault();
      document.execCommand("insertText", false, pages.pastedRefs(s, from.keys.map(String)));
    };
    el.addEventListener("blur", onBlur);
    el.addEventListener("keydown", onKey);
    for (const ev of ["copy", "cut"]) el.addEventListener(ev, onCopy);
    el.addEventListener("paste", onPaste);
  };
  // a source chip, a link or a credit inside the text is its own control: it opens, it never starts the editing
  el.addEventListener("click", (e) => {
    // words selected by a drag stay selected (to read, copy or « Demander à Bird »), as in a document viewer: a
    // click, not a drag, starts the editing
    if (!el.isContentEditable && dragged(el)) return;
    if (!el.isContentEditable && e.target.closest?.(OWN_CONTROLS)) return;
    start(e); // the caret where the person clicked (never all of the text selected)
  });
  el.addEventListener("keydown", (e) => {
    if (!el.isContentEditable && e.target !== el && e.target.closest?.(OWN_CONTROLS)) return;
    if (!el.isContentEditable && (e.key === "Enter" || e.key === "F2")) {
      e.preventDefault();
      start();
    }
  });
  return el;
}

/** The footnotes of the document shown, as its pages number them (a Word-like document only: a deck's « [1] »
 * sources are not footnotes): {marks: key → number, texts: key → its note}. */
function noteMarks() {
  const doc = current(art(view.aid));
  const notes = doc?.kind === "doc" ? pages.footnotes(doc) : [];
  return { marks: new Map(notes.map((x) => [x.key, x.n])), texts: new Map(notes.map((x) => [x.key, x.text])) };
}

/** Bird's own clipboard type: the document a copied passage's footnote calls belong to ({aid, keys}). */
const FN_CLIP = "application/x-bird-fn";

/** Where an edit starts: the caret at the point clicked (a paragraph, a callout) or all the text selected (a title,
 * a bullet, the keyboard). */
function caretAt(el, e) {
  const range = document.createRange();
  const x = e?.clientX;
  const y = e?.clientY;
  if (e && (x || y)) {
    let r = null;
    if (document.caretPositionFromPoint) {
      const p = document.caretPositionFromPoint(x, y);
      if (p) {
        r = document.createRange();
        r.setStart(p.offsetNode, p.offset);
      }
    } else r = document.caretRangeFromPoint?.(x, y) || null;
    if (r && el.contains(r.startContainer) && !r.startContainer.parentElement?.closest("[data-fn]")) {
      r.collapse(true);
      return r;
    }
  }
  range.selectNodeContents(el);
  return range;
}

/** A footnote call in a field being edited: the page's own superscript (pages.withMarks), not editable. Its note is
 * its tooltip and, for a screen reader, its text (« Note 1 : … » in a hidden span, the visible « 1 » hidden from it:
 * an aria-label on a <sup> is not read). sourceOf never looks inside it: the stored text stays « [^key] ». */
function refChip(key, { marks, texts }) {
  const chip = pages.withMarks(`[^${key}]`, marks)[0];
  const name = t("cv.doc.fn", { n: marks.get(key), text: texts.get(key) || "" });
  chip.contentEditable = "false";
  chip.title = name;
  chip.replaceChildren(
    h("span", { "aria-hidden": "true", text: String(marks.get(key)) }),
    h("span", { class: "sr-only", text: name }),
  );
  return chip;
}

/** A field drawn again after an edit that changed nothing (Échap, a blur): its inline Markdown and, in a document,
 * its footnote calls as superscripts, as the page first drew it. */
function paintField(el, text, marks) {
  paintInline(el, text);
  if (marks?.size) pages.markTextNodes(el, marks);
}

/** A field's text with its inline Markdown drawn as the exported file draws it (bold, code, a link's label),
 * never the stars themselves (canvas-inline.js). Built from text nodes: nothing is parsed as HTML. */
function paintInline(el, text) {
  const s = String(text ?? "");
  // a document's italic, underline and links (the rich editor's marks, drawn in the .docx too: docx_out); a deck
  // keeps the painter below, as its .pptx
  if (art(view.aid)?.kind === "doc" && hasRichMarks(s)) {
    el.replaceChildren(...richRuns(s));
    return;
  }
  const runs = inlineSpans(s); // the Markdown first, then the citations in its runs (« **52 % [1]** » stays bold)
  if (!hasInline(s) && !runs.some((r) => r[0] === "cite")) {
    el.textContent = s;
    return;
  }
  el.replaceChildren(
    ...runs.map(([style, chunk]) =>
      style === "cite"
        ? citeChip(chunk)
        : style === "b"
          ? h("strong", { text: chunk })
          : style === "code"
            ? h("code", { text: chunk })
            : document.createTextNode(chunk),
    ),
  );
}

/** The runs of a text with its marks as elements (text nodes inside; a link http(s) or mailto only, canvas-marks.js);
 * a footnote call stays « [^key] » text, turned into its superscript by markTextNodes. */
function richRuns(s) {
  const TAG = { b: "strong", u: "u", i: "em", code: "code" };
  return markRuns(s).map((r) => {
    let node = document.createTextNode(r.fn ? `[^${r.fn}]` : r.text);
    for (const k of [...r.marks].reverse()) {
      const el = h(TAG[k]);
      el.append(node);
      node = el;
    }
    if (r.href) node = h("a", { href: r.href, target: "_blank", rel: "noopener noreferrer" }, node);
    return node;
  });
}

// the cited sources of the deck being drawn (doc.sources, birds/canvas/citations.py): a chip names its source
let citeSources = [];

/** « [2] » in a slide: a small numbered chip, its source named for a screen reader and on hover, a link to it.
 * Built from text nodes: nothing is parsed as HTML. */
function citeChip(n) {
  const src = citeSources.find((x) => String(x.n) === String(n));
  const name = src ? [src.title, src.site].filter(Boolean).join(", ") : "";
  const label = name ? t("cv.cite.label", { n, name }) : t("cv.cite.n", { n });
  const tip = src ? [src.title, [src.site, src.licence].filter(Boolean).join(" · ")].filter(Boolean).join(" — ") : "";
  const url = src && /^https:\/\//.test(src.url || "") ? src.url : null;
  return h(
    "sup",
    { class: "cv-cite" },
    url
      ? h("a", { href: url, target: "_blank", rel: "noopener noreferrer", "aria-label": label, "data-tip": tip, text: String(n) })
      : h("span", { "data-tip": tip || null, tabindex: tip ? "0" : null }, h("span", { "aria-hidden": "true", text: String(n) }), h("span", { class: "sr-only", text: label })),
  );
}

/** Where a chip's tooltip goes: centred above the chip, below it when there is no room above, always inside the
 * viewport (8 px margin). Pure, for tests/js/canvas-cite.test.mjs. */
export function citeTipPlace(r, w, ht, vw, vh, m = 8) {
  const x = Math.min(Math.max(m, r.left + r.width / 2 - w / 2), Math.max(m, vw - w - m));
  const above = r.top - ht - 6;
  const y = above >= m ? above : Math.min(r.bottom + 6, Math.max(m, vh - ht - m));
  return { x: Math.round(x), y: Math.round(y) };
}

// a chip's tooltip: one tip drawn over the page, never inside the slide (the slide body clips what overflows it: a
// tip at the slide's right edge was cut, review 04/12/2026); aria-hidden, the chip's own label names its source
let citeTip = null;
let citeTipOf = null; // the chip the tip names
function showCiteTip(chip) {
  const text = chip?.getAttribute?.("data-tip");
  if (!text) return;
  citeTipOf = chip;
  const host = document.fullscreenElement || document.body;
  citeTip ??= h("div", { class: "cv-cite-tip", "aria-hidden": "true" });
  if (citeTip.parentNode !== host) host.append(citeTip);
  citeTip.textContent = text;
  citeTip.hidden = false;
  const de = document.documentElement;
  const { x, y } = citeTipPlace(chip.getBoundingClientRect(), citeTip.offsetWidth, citeTip.offsetHeight, de.clientWidth, de.clientHeight);
  citeTip.style.left = `${x}px`;
  citeTip.style.top = `${y}px`;
}
function hideCiteTip() {
  citeTipOf = null;
  if (citeTip) citeTip.hidden = true;
}
/** A scroll (the focus bringing a chip into view, the panel scrolled under the pointer): the tip follows its chip,
 * and goes when the chip leaves the screen. */
function followCiteTip() {
  const chip = citeTipOf;
  if (!chip || citeTip?.hidden) return;
  const r = chip.isConnected ? chip.getBoundingClientRect() : null;
  if (!r || r.bottom < 0 || r.top > document.documentElement.clientHeight) return hideCiteTip();
  showCiteTip(chip);
}
const TIP_CHIP = ".cv-cite > [data-tip]";
function watchCiteTips() {
  document.addEventListener("pointerover", (e) => {
    const chip = e.target?.closest?.(TIP_CHIP);
    if (chip && e.pointerType !== "touch") showCiteTip(chip);
  });
  document.addEventListener("pointerout", (e) => {
    const chip = e.target?.closest?.(TIP_CHIP);
    if (chip && !chip.contains(e.relatedTarget) && !chip.matches(":focus-visible")) hideCiteTip();
  });
  document.addEventListener("focusin", (e) => {
    const chip = e.target?.closest?.(TIP_CHIP);
    // the keyboard only (as :focus-visible): a touch on a chip opens its source, no tip left over the slide
    if (chip?.matches?.(":focus-visible")) showCiteTip(chip);
    else hideCiteTip();
  });
  document.addEventListener("focusout", (e) => {
    if (e.target?.closest?.(TIP_CHIP)) hideCiteTip();
  });
  // Escape dismisses a shown tip first (WCAG 1.4.13), the panel stays open
  document.addEventListener(
    "keydown",
    (e) => {
      if (e.key !== "Escape" || !citeTipOf) return;
      hideCiteTip();
      e.preventDefault();
    },
    true,
  );
  document.addEventListener("scroll", followCiteTip, { capture: true, passive: true });
  document.addEventListener("fullscreenchange", hideCiteTip);
}

/** « Photo : Pymouss, F. Lamiot · CC BY-SA 3.0 · Wikimedia Commons » from « author — licence — host ». */
export function creditText(credit) {
  const bits = String(credit || "").split(" — ").map((x) => x.trim()).filter(Boolean);
  return bits.length ? t("cv.photo", { credit: bits.join(" · ") }) : "";
}

/** A slide's one source, said once in its footer: « Source : Wikipédia · CC BY-SA 4.0 », linked. */
function slideSource(doc, b) {
  const n = (b.cite || [])[0];
  const src = n ? (doc.sources || []).find((x) => x.n === n) : null;
  if (!src) return null;
  const text = t("cv.cite.foot", { site: [src.site || src.domain, src.licence].filter(Boolean).join(" · ") });
  return /^https:\/\//.test(src.url || "")
    ? h("a", { class: "cv-slide-src", href: src.url, target: "_blank", rel: "noopener noreferrer", title: src.title || null, text })
    : h("span", { class: "cv-slide-src", text });
}

/** « fr.wikipedia.org/wiki/Boulogne_(rivière) »: decoded, no scheme, cut in the middle (citations.short_link). */
export function shortLink(url, limit = 48) {
  let s = "";
  try {
    const u = new URL(url);
    s = (u.hostname + decodeURIComponent(u.pathname)).replace(/\/$/, "");
  } catch {
    return "";
  }
  s = s.replace(/^www\./, "");
  return [...s].length <= limit ? s : `${[...s].slice(0, limit - 12).join("")}…${[...s].slice(-11).join("")}`;
}

/** The last slide: the cited sources (title, site · licence, a short readable link) and the pictures' credits. */
function sourcesSlide(doc, b, foot) {
  // a « Sources (suite) » slide shows its own rows (b.range, citations.sources_blocks); the credits close the last one
  const all = doc.sources || [];
  const [lo, hi] = Array.isArray(b.range) ? b.range : [1, Infinity];
  const mine = all.filter((x) => x.n >= lo && x.n <= hi);
  const last = !all.length || hi >= Math.max(...all.map((x) => x.n));
  const rows = all.length
    ? mine.map((src) =>
        h(
          "li",
          { value: String(src.n) },
          h("span", { class: "cv-src-n", text: String(src.n) }), // read aloud: the list's own markers are hidden
          h(
            "div",
            { class: "cv-src-body" },
            h("strong", { class: "cv-src-t", text: src.title || src.site || "" }),
            h("span", { class: "cv-src-m", text: [src.site, src.licence].filter(Boolean).join(" · ") }),
            /^https:\/\//.test(src.url || "")
              ? h("a", { class: "cv-src-u", href: src.url, target: "_blank", rel: "noopener noreferrer", text: shortLink(src.url) })
              : null,
          ),
        ),
      )
    : (b.parts?.[0]?.items || []).map((x, i) =>
        h("li", null, h("span", { class: "cv-src-n", "aria-hidden": "true", text: String(i + 1) }), h("div", { class: "cv-src-body" }, h("strong", { class: "cv-src-t", text: x }))),
      );
  const used = new Set();
  for (const x of doc.blocks || []) for (const p of x.parts || []) if (p.t === "image" && p.media) used.add(p.media);
  if (doc.cover?.media && !doc.cover.off) used.add(doc.cover.media);
  const pics = last
    ? [...used].map((id) => ({ id, meta: mediaMeta(doc, id) })).filter((x) => x.meta && x.meta.kind !== "user" && (x.meta.credit || x.meta.kind === "gen"))
    : [];
  return h(
    "div",
    { class: `cv-slide cv-L-sources${rows.length > 3 ? " cv-src-2col" : ""}`, "data-layout": "sources" },
    editable("h3", "cv-slide-title", b.title, `${b.id}:title`, { label: t("cv.edit.title") }),
    h("div", { class: "cv-slide-rule", "aria-hidden": "true" }),
    h(
      "div",
      { class: "cv-slide-body cv-sources" },
      h("ol", { class: "cv-src-list", start: String(Number.isFinite(lo) ? lo : 1), "aria-label": t("cv.sources.list") }, rows),
      pics.length
        ? h(
            "div",
            { class: "cv-src-pics" },
            h("h4", { class: "cv-src-h", text: t("cv.sources.photos") }),
            h(
              "ul",
              { class: "cv-src-pics-list" },
              pics.map(({ id, meta }) => {
                const url = mediaUrl(id, doc);
                return h(
                  "li",
                  null,
                  url ? h("img", { src: url, alt: "", loading: "lazy", decoding: "async" }) : null,
                  h(
                    "span",
                    null,
                    meta.kind === "gen" ? t("cv.image.gen") : String(meta.credit || "").split(" — ").join(" · "),
                    /^https:\/\//.test(meta.source || "")
                      ? [" · ", h("a", { href: meta.source, target: "_blank", rel: "noopener noreferrer", text: t("cv.source") })]
                      : null,
                  ),
                );
              }),
            ),
          )
        : null,
    ),
    foot(),
  );
}

/** A text the reader cannot edit in place, drawn as an editable one is (inline Markdown, its citations as
 * the same named chip, citeChip). */
const painted = (tag, cls, text) => {
  const el = h(tag, cls ? { class: cls } : null);
  paintInline(el, text);
  return el;
};

/** Write ``value`` at ``path`` ("title", "subtitle", "b3:title", "b3:p0:text", "b3:p1:i2", "b3:p0:k1:value",
 * "b3:p0:t1:what", "b3:p0:r1:c2", "b3:p0:by") in the document. Returns false when the path does not exist. */
export function setPath(doc, path, value) {
  const col = /^col:(\d+)$/.exec(String(path)); // a sheet's column name
  if (col) {
    if (doc.sheet?.columns?.[Number(col[1])] === undefined) return false;
    doc.sheet.columns[Number(col[1])] = value.slice(0, 120);
    return true;
  }
  const bits = String(path).split(":");
  if (bits.length === 1) {
    if (!["title", "subtitle"].includes(bits[0])) return false;
    doc[bits[0]] = value.slice(0, 200);
    return true;
  }
  const b = (doc.blocks || []).find((x) => x.id === bits[0]);
  if (!b) return false;
  if (bits[1] === "title" || bits[1] === "notes") {
    b[bits[1]] = value.slice(0, bits[1] === "title" ? 200 : 4000);
    return true;
  }
  const p = b.parts?.[Number(bits[1].slice(1))];
  if (!p) return false;
  const leaf = bits[2];
  if (leaf === "text" || leaf === "by") p[leaf] = value.slice(0, 4000);
  // a sidebar's or an exercise's title and an exercise's answer (free canvas, dsl.FREE_PARTS)
  else if ((leaf === "title" || leaf === "answer") && ["aside", "exercise"].includes(p.t))
    p[leaf] = value.slice(0, leaf === "title" ? 200 : 4000);
  else if (/^i\d+$/.test(leaf) && p.items) {
    const i = Number(leaf.slice(1));
    if (!value) p.items.splice(i, 1);
    else
      p.items[i] =
        (String(p.items[i] || "").startsWith("  ") ? "  " : "") +
        value.slice(0, 600);
  } else if (/^k\d+$/.test(leaf) && p.items?.[Number(leaf.slice(1))])
    p.items[Number(leaf.slice(1))][bits[3]] = value.slice(0, 120);
  else if (/^s\d+$/.test(leaf) && p.items?.[Number(leaf.slice(1))] && ["title", "text"].includes(bits[3]))
    p.items[Number(leaf.slice(1))][bits[3]] = value.slice(0, bits[3] === "title" ? 80 : 300);
  else if (/^c\d+$/.test(leaf) && p.columns?.[Number(leaf.slice(1))]) {
    const c = p.columns[Number(leaf.slice(1))];
    if (bits[3] === "title") c.title = value.slice(0, 80);
    else if (/^i\d+$/.test(bits[3] || "")) {
      const i = Number(bits[3].slice(1));
      if (!value) c.items.splice(i, 1);
      else c.items[i] = value.slice(0, 300);
    } else return false;
  } else if (/^t\d+$/.test(leaf) && p.items?.[Number(leaf.slice(1))])
    p.items[Number(leaf.slice(1))][bits[3]] = value.slice(0, 300);
  else if (/^r\d+$/.test(leaf) && p.rows?.[Number(leaf.slice(1))])
    p.rows[Number(leaf.slice(1))][Number(bits[3].slice(1))] = value.slice(
      0,
      300,
    );
  else return false;
  return true;
}

// — block tools (move, duplicate, delete, image, ask)

function moveBlock(id, delta) {
  commit((d) => {
    const i = d.blocks.findIndex((b) => b.id === id);
    const j = i + delta;
    if (i < 0 || j < 0 || j >= d.blocks.length) return false;
    [d.blocks[i], d.blocks[j]] = [d.blocks[j], d.blocks[i]];
  }, t("cv.label.moved"), { kind: "move", undo: t(movedKey()) });
  panel
    ?.querySelector(`[data-k="${delta < 0 ? "up" : "down"}-${id}"]`)
    ?.focus();
}

/** A deck's slides are counted as the slide footer, the presenter and Bird's own edits count them (patch.refs): the
 * cover is slide 1, so the block at ``index`` is slide ``index + 2`` (« supprime la diapo 3 » means what is shown). */
export const slideNo = (index) => index + 2;
/** The footer of the block at ``index`` in a deck of ``total`` blocks: « 3 / 8 » (the cover counted). */
export const slideFoot = (index, total) => `${slideNo(index)} / ${total + 1}`;

const isDeck = () => current(art(view.aid))?.kind === "deck";
const movedKey = () => (isDeck() ? "cv.undo.moved.slide" : "cv.undo.moved.section");
const deletedKey = () => (isDeck() ? "cv.undo.deleted.slide" : "cv.undo.deleted.section");

function nextId(d) {
  const used = d.blocks.map((b) => Number(String(b.id).slice(1)) || 0);
  const n = Math.max(Number(d._next) || 1, ...used.map((u) => u + 1));
  d._next = n + 1;
  return `b${n}`;
}

/** A touch screen: one ⋯ per slide or section; it opens the block's tools as a row of labelled buttons. */
function blockMore(b) {
  return h(
    "button",
    {
      type: "button",
      class: "btn btn-quiet btn-icon cv-btools-more",
      "aria-label": t("cv.block.tools"),
      title: t("cv.block.tools"),
      "aria-expanded": "false",
      "data-k": `tools-${b.id}`,
      onclick: (e) => {
        const bar = e.currentTarget.parentElement;
        const on = !bar.classList.contains("is-more");
        closePops();
        panel.querySelectorAll(".cv-block-tools.is-more").forEach((x) => x !== bar && x.classList.remove("is-more"));
        bar.classList.toggle("is-more", on);
        e.currentTarget.setAttribute("aria-expanded", String(on));
      },
    },
    icon("more"),
  );
}

function blockTools(a, doc, b, index, layout = null) {
  const busy = !!a.draft;
  const n = doc.blocks.length;
  const imgPart = b.parts.findIndex((p) => p.t === "image");
  const ask = h(
    "form",
    {
      class: "cv-pop cv-ask",
      hidden: true,
      onsubmit: (e) => {
        e.preventDefault();
        const text = e.currentTarget.querySelector("input").value.trim();
        if (!text) return;
        if (handlers.busy()) return toast(t("cv.ask.busy"), "error");
        closePops();
        target = { aid: a.aid, block: b.id };
        handlers.send(text);
      },
    },
    h("label", {
      class: "sr-only",
      for: `cv-ask-${b.id}`,
      text: t("cv.ask.placeholder"),
    }),
    h("input", {
      id: `cv-ask-${b.id}`,
      type: "text",
      maxlength: "600",
      placeholder: t("cv.ask.placeholder"),
      autocomplete: "off",
    }),
    button("btn-primary btn-small", "send", t("cv.ask.send"), null, {
      type: "submit",
    }),
  );
  const imgMenu = h(
    "div",
    { class: "cv-pop cv-menu", role: "menu", hidden: true },
    h(
      "button",
      {
        type: "button",
        role: "menuitem",
        class: "cv-menu-item",
        onclick: () => {
          closePops();
          searchImage(b, imgPart, { ask: true });
        },
      },
      icon("search"),
      h("span", { text: t("cv.image.search") }),
    ),
    imgPart >= 0 &&
      h(
        "button",
        {
          type: "button",
          role: "menuitem",
          class: "cv-menu-item",
          onclick: () => {
            closePops();
            searchImage(b, imgPart, { again: true });
          },
        },
        icon("retry"),
        h("span", { text: t("cv.image.replace") }),
      ),
    h(
      "button",
      {
        type: "button",
        role: "menuitem",
        class: "cv-menu-item",
        onclick: () => {
          closePops();
          uploadImage(b, imgPart);
        },
      },
      icon("image"),
      h("span", { text: t("cv.image.upload") }),
    ),
    imgPart >= 0 &&
      h(
        "button",
        {
          type: "button",
          role: "menuitem",
          class: "cv-menu-item",
          onclick: () => {
            closePops();
            commit((d) => {
              d.blocks.find((x) => x.id === b.id).parts.splice(imgPart, 1);
            }, t("cv.label.image"));
          },
        },
        icon("trash"),
        h("span", { text: t("cv.image.none.short") }),
      ),
  );
  const toggle = (pop) => (e) => {
    const openNow = pop.hidden;
    closePops();
    pop.hidden = !openNow;
      if (openNow) fitPop(pop);
    e.currentTarget.setAttribute("aria-expanded", String(openNow));
    if (openNow)
      (pop.querySelector("input") || pop.querySelector("button"))?.focus();
  };
  const moreBtn = blockMore(b);
  return h(
    "div",
    {
      class: "cv-block-tools",
      role: "toolbar",
      "aria-label":
        doc.kind === "deck"
          ? t("cv.slide.n", { n: slideNo(index) })
          : t("cv.section.n", { n: index + 1 }),
    },
    doc.kind === "deck"
      ? h(
          "span",
          {
            class: "cv-grip",
            draggable: busy ? "false" : "true",
            role: "img",
            title: t("cv.drag"),
            "aria-label": t("cv.drag"),
            "data-k": `grip-${b.id}`,
            ondragstart: (e) => dragStart(e, b.id),
            ondragend: dragEnd,
          },
          h("span", { class: "cv-block-n", text: String(slideNo(index)) }),
        )
      : h("span", { class: "cv-block-n", text: String(index + 1) }),
    moreBtn,
    button(
      "btn-quiet btn-icon btn-small cv-up",
      "down",
      t("cv.up"),
      () => moveBlock(b.id, -1),
      { disabled: busy || index === 0, "data-k": `up-${b.id}` },
    ),
    button(
      "btn-quiet btn-icon btn-small",
      "down",
      t("cv.down"),
      () => moveBlock(b.id, 1),
      { disabled: busy || index === n - 1, "data-k": `down-${b.id}` },
    ),
    button(
      "btn-quiet btn-icon btn-small",
      "copy",
      t("cv.duplicate"),
      () =>
        commit((d) => {
          const i = d.blocks.findIndex((x) => x.id === b.id);
          d.blocks.splice(i + 1, 0, { ...clone(d.blocks[i]), id: nextId(d) });
        }, t("cv.label.dup")),
      { disabled: busy || n >= 40, "data-k": `dup-${b.id}` },
    ),
    button(
      "btn-quiet btn-icon btn-small",
      "trash",
      t("cv.delete"),
      () =>
        commit((d) => {
          if (d.blocks.length <= 1) return false;
          d.blocks = d.blocks.filter((x) => x.id !== b.id);
        }, t("cv.label.deleted"), { undo: t(deletedKey()) }),
      { disabled: busy || n <= 1, "data-k": `del-${b.id}` },
    ),
    h(
      "span",
      { class: "cv-menu-wrap" },
      button(
        "btn-quiet btn-icon btn-small",
        "image",
        t("cv.image"),
        toggle(imgMenu),
        {
          disabled: busy,
          "aria-haspopup": "menu",
          "aria-expanded": "false",
          "data-k": `img-${b.id}`,
        },
      ),
      imgMenu,
    ),
    // the « Sources » slide is a record drawn from doc.sources: no layout to pick, no text to ask Bird to rewrite
    layout && b.role !== "sources" && layoutMenu(a, b, layout, toggle),
    b.role !== "sources" && h(
      "span",
      { class: "cv-menu-wrap cv-ask-wrap" },
      button(
        "btn-quiet btn-small cv-ask-btn",
        "spark",
        t("cv.ask"),
        toggle(ask),
        { disabled: busy, "aria-expanded": "false", "aria-label": t("cv.ask"), "data-k": `ask-${b.id}` },
      ),
      ask,
    ),
  );
}

/** « Mise en page »: the layouts this slide's content can take (canvas-layouts.js), the current one checked. */
function layoutMenu(a, b, layout, toggle) {
  const lang = state.prefs.lang === "en" ? 1 : 0;
  const menu = h(
    "div",
    { class: "cv-pop cv-menu cv-layouts", role: "menu", hidden: true },
    compatible(b).map((name) =>
      h(
        "button",
        {
          type: "button",
          role: "menuitemradio",
          class: "cv-menu-item",
          "aria-checked": String(name === layout),
          "data-k": `layout-${b.id}-${name}`,
          onclick: () => {
            closePops();
            if (name === layout) return;
            commit((d) => {
              d.blocks.find((x) => x.id === b.id).layout = name;
            }, CATALOGUE[name][lang]);
          },
        },
        h("span", { class: `cv-lay-ico cv-lay-${name}`, "aria-hidden": "true" }),
        h("span", { text: CATALOGUE[name][lang] }),
      ),
    ),
  );
  return h(
    "span",
    { class: "cv-menu-wrap" },
    button(
      "btn-quiet btn-small cv-layout-btn",
      "make_slides",
      CATALOGUE[layout]?.[lang] || t("cv.layout"),
      toggle(menu),
      {
        disabled: !!a.draft,
        "aria-haspopup": "menu",
        "aria-expanded": "false",
        "aria-label": t("cv.layout.now", { name: CATALOGUE[layout]?.[lang] || layout }),
        "data-k": `layout-${b.id}`,
      },
    ),
    menu,
  );
}

async function fetchImage(query, exclude, theme) {
  const r = await fetch("/api/canvas/image", {
    method: "POST",
    headers: { ...handlers.headers(), "Content-Type": "application/json" },
    body: JSON.stringify({
      query: query.slice(0, 120),
      exclude: exclude.slice(0, 8),
      theme: theme || null,
      lang: (state.conv?.lang || state.prefs.lang) === "en" ? "en" : "fr",
      mid: freeMediaId(handlers.mode() === "demo" ? "g" : "w"),
    }),
  });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json();
}

function freeMediaId(prefix) {
  const used = new Set(cm.idsOf(conv, view.aid));
  const a = art(view.aid);
  for (const v of a?.versions || [])
    for (const k of Object.keys(v.doc.media || {})) used.add(k);
  let n = 1;
  while (used.has(`${prefix}${n}`)) n++;
  return `${prefix}${n}`;
}

async function searchImage(
  b,
  partIndex,
  { ask = false, again = false, append = false } = {},
) {
  const a = art(view.aid);
  const doc = current(a);
  const part = partIndex >= 0 ? b.parts[partIndex] : null;
  let query = part?.query || b.title || doc.title || "";
  if (ask) {
    const q = window.prompt(t("cv.image.query"), query);
    if (q === null) return;
    query = q.trim();
    if (!query) return;
  }
  const exclude =
    again && part?.media
      ? [mediaMeta(doc, part.media)?.source || part.media]
      : [];
  toast(t("cv.image.searching"));
  try {
    const res = await fetchImage(query, exclude, doc.theme);
    if (!res.ok)
      return toast(t(res.reason === "busy" ? "cv.image.busy" : "cv.image.none", { q: query }), "error");
    const m = res.media;
    keepMedia(conv, view.aid, [m]);
    commit((d) => {
      d.media ||= {};
      d.media[m.id] = {
        kind: m.kind,
        alt: m.alt,
        credit: m.credit,
        licence: m.licence,
        source: m.source,
        w: m.w,
        h: m.h,
        query,
      };
      const blk = d.blocks.find((x) => x.id === b.id);
      const p = {
        t: "image",
        query,
        alt: m.alt || query,
        caption: "",
        media: m.id,
      };
      const i = blk.parts.findIndex((x) => x.t === "image");
      if (i >= 0 && !append) blk.parts[i] = p;
      else blk.parts.push(p);
    }, t("cv.label.image"));
  } catch (e) {
    toast(t("cv.download.failed", { why: String(e?.message || e) }), "error");
  }
}

function uploadImage(b) {
  const input = h("input", {
    type: "file",
    accept: "image/png,image/jpeg,image/webp",
    class: "sr-only",
  });
  input.addEventListener("change", async () => {
    const file = input.files?.[0];
    input.remove();
    if (!file) return;
    try {
      const m = await shrink(file, freeMediaId("u"));
      keepMedia(conv, view.aid, [m]);
      commit((d) => {
        d.media ||= {};
        d.media[m.id] = {
          kind: "user",
          alt: m.alt,
          credit: "",
          licence: "",
          source: "",
          w: m.w,
          h: m.h,
          query: "",
        };
        const blk = d.blocks.find((x) => x.id === b.id);
        const p = {
          t: "image",
          query: m.alt,
          alt: m.alt,
          caption: "",
          media: m.id,
        };
        const i = blk.parts.findIndex((x) => x.t === "image");
        if (i >= 0) blk.parts[i] = p;
        else blk.parts.push(p);
      }, t("cv.label.image"));
    } catch {
      toast(t("cv.image.none", { q: file.name }), "error");
    }
  });
  document.body.append(input);
  input.click();
}

/** The user's picture, re-encoded here (JPEG, long side 1600 px): what is kept and sent for the exports. */
async function shrink(file, id) {
  const { data, w, h: hh } = await toJpeg(await createImageBitmap(file), 1600, 0.85);
  return {
    id,
    kind: "user",
    data,
    fmt: "jpeg",
    w,
    h: hh,
    alt: file.name.replace(/\.[a-z]+$/i, "").slice(0, 120),
    credit: "",
    licence: "",
    source: "",
  };
}

// — pictures


function picture(doc, b, part, { cls = "", eager = false } = {}) {
  const url = part.media ? mediaUrl(part.media, doc) : null;
  const meta = mediaMeta(doc, part.media);
  if (!url) {
    return h(
      "figure",
      { class: `cv-img cv-img-empty ${cls}` },
      h(
        "div",
        { class: "cv-img-ph" },
        icon("image"),
        h("strong", {
          class: "cv-img-ph-title",
          text: part.media
            ? t("cv.image.lost")
            : t(part.missing ? "cv.image.missing" : "cv.image.pending"),
        }),
        cleanQuery(part.query) &&
          h("span", { class: "cv-img-ph-q", text: cleanQuery(part.query) }),
        h(
          "div",
          { class: "cv-img-ph-actions" },
          button(
            "btn-outline btn-small",
            "search",
            t("cv.image.search"),
            () => searchImage(b, b.parts.indexOf(part)),
            { "data-k": `ph-${b.id}` },
          ),
          button("btn-ghost btn-small", "image", t("cv.image.upload"), () =>
            uploadImage(b),
          ),
        ),
      ),
    );
  }
  const credit = meta?.credit ? creditText(meta.credit) : "";
  return h(
    "figure",
    { class: `cv-img ${cls}` },
    h("img", {
      src: url,
      alt: part.alt || meta?.alt || "",
      // the ratio is reserved from the first layout (an A4 page is measured before the picture arrives)
      width: meta?.w > 0 ? meta.w : null,
      height: meta?.h > 0 ? meta.h : null,
      loading: eager ? "eager" : "lazy",
      decoding: "async",
    }),
    (credit || meta?.kind === "gen") && creditBox(meta, meta?.kind === "gen" ? t("cv.image.gen") : credit, "figcaption", "cv-credit"),
  );
}

// — the deck

// The layout of each slide comes from canvas-layouts.js (the same choice as the exported .pptx: deck_pptx.py).
const slideCount = (doc) => (doc.blocks || []).length + 1;

// — « Présenter »: one slide at a time, full screen

const WIDE_KEY = "bird.cv.wide";
/** « Agrandir » on a laptop: the panel takes ~70 % of the width (remembered in this browser only). */
function wide() {
  try {
    return localStorage.getItem(WIDE_KEY) === "1";
  } catch {
    return false;
  }
}
function setWide(on) {
  try {
    localStorage.setItem(WIDE_KEY, on ? "1" : "0");
  } catch {
    /* private mode: for this page only */
  }
  panel?.classList.toggle("is-large", on);
  render();
}

/** « Agrandir » never crushes the chat: the wide panel stops where the chat column keeps CHAT_MIN px (its composer,
 * its title), the sidebar open or not; where that leaves no real gain over the normal width, the button is hidden. */
const CHAT_MIN = 420;
export function wideWidth(vw, room) {
  const normal = Math.min(860, Math.max(380, 0.46 * vw));
  const cap = Math.floor(Math.min(0.7 * vw, 1400, room - CHAT_MIN));
  return { width: Math.max(normal, cap), useful: cap > normal + 40 };
}

// — the divider between the chat and the canvas
// Beside the chat (> 1000 px) the panel's width follows the divider: dragged (mouse, touch, pen), moved with the
// arrow keys, reset with a double click or Enter. Its share of the room (chat + panel) is remembered in this browser
// only, so the sidebar opening or the window resizing keeps the same balance. The chat never goes under CHAT_MIN px,
// the canvas never under CV_MIN px.
export const CV_MIN = 360;
const RATIO_KEY = "bird.cv.ratio";
const SNAP = 24; // px: a drag that ends this close to the default width takes it (and follows the window again)
const STEP = 16; // px per arrow key (Shift: STEP_BIG)
const STEP_BIG = 64;

/** The panel's default width at this window width (the CSS clamp: 380-860 px, 46 % of the window). */
export const defaultWidth = (vw) => Math.min(860, Math.max(380, 0.46 * vw));

/** `px` kept between the canvas minimum and what leaves the chat CHAT_MIN px of `room` (chat + panel). */
export function clampWidth(px, room, { min = CV_MIN, chatMin = CHAT_MIN } = {}) {
  const hi = Math.max(min, Math.floor(room - chatMin));
  return Math.round(Math.min(hi, Math.max(min, px)));
}

/** A dragged width, clamped, and snapped to the default when it is within SNAP px of it. */
export function snapWidth(px, room, vw) {
  const width = clampWidth(px, room);
  const normal = clampWidth(defaultWidth(vw), room);
  return Math.abs(width - normal) <= SNAP ? { width: normal, normal: true } : { width, normal: false };
}

/** The width after a key on the divider (it stands at the panel's left edge: ← widens the canvas), or null. */
export function keyWidth(key, width, room, shift = false) {
  const step = shift ? STEP_BIG : STEP;
  if (key === "ArrowLeft") return clampWidth(width + step, room);
  if (key === "ArrowRight") return clampWidth(width - step, room);
  if (key === "Home") return clampWidth(0, room);
  if (key === "End") return clampWidth(Infinity, room);
  return null;
}

/** The divider's ARIA value: the canvas's share of the room, in percent. */
export function sharePercent(width, room) {
  return room > 0 ? Math.round((100 * width) / room) : 0;
}

let ratioMem = null; // private mode (no storage): for this page only
function ratio() {
  try {
    const v = Number(localStorage.getItem(RATIO_KEY));
    return v > 0 && v < 1 ? v : null;
  } catch {
    return ratioMem;
  }
}
function setRatio(v) {
  ratioMem = v;
  try {
    if (v === null) localStorage.removeItem(RATIO_KEY);
    else localStorage.setItem(RATIO_KEY, v.toFixed(4));
  } catch {
    /* private mode: ratioMem */
  }
}

let resizer = null;
let sizing = null; // { id, x0, w0, x, w, room, vw, raf }
let widthWatch = null;
let widthFrame = 0;

function divider() {
  if (resizer) return resizer;
  resizer = h("div", {
    class: "cv-resizer",
    role: "separator",
    "aria-orientation": "vertical",
    "aria-controls": "canvas",
    tabindex: "0",
    hidden: true,
  });
  resizer.addEventListener("pointerdown", sizeStart);
  resizer.addEventListener("pointermove", sizeMove);
  resizer.addEventListener("pointerup", sizeEnd);
  resizer.addEventListener("pointercancel", sizeEnd);
  resizer.addEventListener("lostpointercapture", sizeEnd);
  resizer.addEventListener("dblclick", () => resetWidth(true));
  resizer.addEventListener("keydown", dividerKey);
  return resizer;
}

/** The room the chat and the panel share (the sidebar excluded), or 0 when the panel is not beside the chat. */
function roomNow() {
  const main = document.querySelector(".app > .main");
  if (!panel || panel.hidden || !main || isModal() || sheetFull) return 0;
  return main.getBoundingClientRect().width + panel.getBoundingClientRect().width;
}

function setVar(name, px) {
  const v = `${Math.round(px)}px`;
  if (panel.style.getPropertyValue(name) !== v) panel.style.setProperty(name, v); // CSSOM: allowed by the CSP
}

/** The panel's width from the remembered share (or « Agrandir », or the default), and the divider in step. */
function fitWidth() {
  if (!panel || sizing) return; // during a drag, the drag writes the width itself, once a frame
  const room = roomNow();
  if (!room) {
    panel.style.removeProperty("--cv-w");
    syncDivider(0, 0);
    return;
  }
  const vw = window.innerWidth;
  const { width: large, useful } = wideWidth(vw, room);
  const r = ratio();
  const width = clampWidth(r ? r * room : defaultWidth(vw), room);
  const big = wide() && !hosted;
  // « Agrandir » never narrows a panel dragged wider than its width; off, it is offered only when it adds room
  panel.classList.toggle("no-wide", !useful || (!big && width + 40 >= large));
  setVar("--cv-large", Math.max(large, big ? width : 0));
  setVar("--cv-w", width);
  syncDivider(big ? Math.max(width, large) : width, room);
  if (!widthWatch && typeof ResizeObserver === "function") {
    // the sidebar opened or closed, the window resized: the room changes, the share stays
    widthWatch = new ResizeObserver(() => {
      cancelAnimationFrame(widthFrame);
      widthFrame = requestAnimationFrame(fitWidth);
    });
    widthWatch.observe(document.querySelector(".app > .main"));
  }
}

function syncDivider(width, room) {
  if (!resizer) return;
  const on = room > 0;
  resizer.hidden = !on;
  if (!on) return;
  const now = sharePercent(width, room);
  resizer.setAttribute("aria-label", t("cv.resize"));
  resizer.setAttribute("title", t("cv.resize.hint"));
  resizer.setAttribute("aria-valuemin", String(sharePercent(clampWidth(0, room), room)));
  resizer.setAttribute("aria-valuemax", String(sharePercent(clampWidth(Infinity, room), room)));
  resizer.setAttribute("aria-valuenow", String(now));
  resizer.setAttribute("aria-valuetext", t("cv.resize.value", { n: now }));
}

/** « Agrandir » gives way to a width chosen by hand: its button says « Agrandir » again (no redraw). */
function leaveWide() {
  if (!wide()) return;
  try {
    localStorage.setItem(WIDE_KEY, "0");
  } catch {
    /* private mode */
  }
  panel.classList.remove("is-large");
  const b = panel.querySelector('[data-k="wide"]');
  if (b) {
    b.setAttribute("aria-pressed", "false");
    b.setAttribute("aria-label", t("cv.wide"));
    b.setAttribute("title", t("cv.wide"));
  }
}

// — the table's « ⋯ » and « Plein écran »
/** The « ⋯ » of a narrow table: its tools in a popover (Escape, a press outside or one of its actions closes it). */
function sheetMoreSet(row, on, refocus = false) {
  if (!row) return;
  row.classList.toggle("is-open", on);
  const b = row.querySelector(".cv-sheet-morebtn");
  b?.setAttribute("aria-expanded", String(on));
  if (on) row.querySelector(".cv-sheet-extra button:not(:disabled)")?.focus();
  else if (refocus) b?.focus();
}

let sheetFull = false; // the table over the whole window on a laptop (Escape or « Afficher à côté du chat » to come back)
function setSheetFull(on) {
  if (!panel || panel.hidden) return;
  sheetFull = !!on && !isModal();
  panel.classList.toggle("is-full", sheetFull);
  setModal(isModal() || sheetFull);
  fitWidth();
  render();
  panel.querySelector('[data-k="sheet-full"]')?.focus({ preventScroll: true });
  announce(t(sheetFull ? "cv.sheet.full.on" : "cv.sheet.full.off"));
}
function leaveSheetFull() {
  sheetFull = false;
  panel?.classList.remove("is-full");
}

function sizeStart(e) {
  if (sizing || !e.isPrimary || (e.pointerType === "mouse" && e.button !== 0)) return;
  const room = roomNow();
  if (!room) return;
  e.preventDefault(); // no text selection, no native drag
  const w0 = panel.getBoundingClientRect().width;
  // « Agrandir » gives way only once the pointer really moves (a click, a tap or a double click keeps it)
  sizing = { id: e.pointerId, x0: e.clientX, x: e.clientX, w0, w: w0, room, vw: window.innerWidth, raf: 0, moved: false };
  try {
    resizer.setPointerCapture(e.pointerId);
  } catch {
    /* no capture: the overlay (html.cv-resizing) still keeps the moves from the frames */
  }
  document.documentElement.classList.add("cv-resizing");
  resizer.focus({ preventScroll: true });
}

function sizeMove(e) {
  if (!sizing || e.pointerId !== sizing.id) return;
  sizing.x = e.clientX;
  if (!sizing.raf) sizing.raf = requestAnimationFrame(sizeFrame);
}

function sizeFrame() {
  if (!sizing) return;
  sizing.raf = 0;
  if (!sizing.moved) {
    if (Math.abs(sizing.x - sizing.x0) < 2) return;
    sizing.moved = true;
    leaveWide();
  }
  const { width } = snapWidth(sizing.w0 - (sizing.x - sizing.x0), sizing.room, sizing.vw); // left to right only (FR/EN)
  if (width === sizing.w) return;
  sizing.w = width;
  panel.style.setProperty("--cv-w", `${width}px`);
  syncDivider(width, sizing.room);
}

function sizeEnd(e) {
  if (!sizing || (e.pointerId !== undefined && e.pointerId !== sizing.id)) return;
  if (sizing.raf) cancelAnimationFrame(sizing.raf);
  sizeFrame();
  const d = sizing;
  sizing = null;
  document.documentElement.classList.remove("cv-resizing");
  try {
    if (resizer.hasPointerCapture?.(d.id)) resizer.releasePointerCapture(d.id);
  } catch {
    /* already released */
  }
  if (d.moved) {
    const { normal } = snapWidth(d.w, d.room, d.vw);
    setRatio(normal ? null : d.w / d.room);
  }
  fitWidth();
}

function dividerKey(e) {
  if (e.key === "Enter") {
    e.preventDefault();
    return resetWidth(true);
  }
  const room = roomNow();
  if (!room) return;
  const next = keyWidth(e.key, panel.getBoundingClientRect().width, room, e.shiftKey);
  if (next === null) return;
  e.preventDefault();
  leaveWide();
  setRatio(next / room);
  fitWidth();
}

/** Back to the default width (double click, Enter): the share is forgotten. */
function resetWidth(say = false) {
  leaveWide();
  setRatio(null);
  fitWidth();
  if (say) announce(t("cv.resize.reset"));
}

// — a view the canvas hosts (the workbook)
// The workbook (« Classeur », workbook.js) draws itself; the canvas lends it its place beside the chat, the divider,
// the full-screen sheet on phones and tablets, Escape, the focus given back and the sidebar folded while it is open.
let hosted = null; // { node, onClose }

/** Shows `node` in the panel, labelled `label`. `onClose` runs once when it leaves (closed, or replaced by a
 * deliverable or another hosted view). Returns { close(refocus), here() }. */
export function host({ node, label, opener = null, onClose = () => {}, onConversation = null }) {
  ensurePanel();
  offered?.remove();
  const first = panel.hidden;
  if (first || !panel.contains(document.activeElement)) {
    returnFocus = opener?.isConnected ? opener : document.activeElement;
    returnAt = whereIs(returnFocus);
  }
  const before = first ? handlers.beforeOpen?.() : null;
  const was = view.aid;
  closePops();
  if (sheetFull) leaveSheetFull();
  dropHosted();
  hosted = { node, onClose, onConversation };
  view = { aid: null, tab: null, sel: null, chart: null, console: [], drafts: {} };
  clearFindMarks();
  panel.classList.remove("is-old", "is-large");
  panel.classList.add("is-hosted");
  panel.removeAttribute("aria-labelledby");
  panel.setAttribute("aria-label", label);
  panel.replaceChildren(node);
  panel.hidden = false;
  document.documentElement.classList.add("cv-open");
  if (first) handlers.onOpen?.(before);
  setModal(isModal());
  fitWidth();
  if (was) handlers.changed?.(was); // its cards say « Ouvrir » again
  const here = () => hosted?.node === node;
  return { close: (refocus = true) => here() && close(refocus), here };
}

function dropHosted() {
  if (!hosted) return;
  const { node, onClose } = hosted;
  hosted = null;
  panel.classList.remove("is-hosted");
  panel.removeAttribute("aria-label");
  panel.setAttribute("aria-labelledby", "cv-title");
  if (node.parentNode === panel) node.remove();
  onClose();
}

/** The deck as shown in the panel, one slide at a time over the whole screen (Fullscreen API when allowed):
 * arrows, space, swipe, Escape to leave. Read only: the slides are copies of the panel's, without their tools. */
export function present(start = 0) {
  const src = [...(panel?.querySelectorAll(".cv-slide") || [])];
  if (!src.length) return;
  const theme =
    [...(panel.querySelector(".cv-body")?.classList || [])].find((c) =>
      c.startsWith("cvt-"),
    ) || "cvt-corporate";
  let i = Math.max(0, Math.min(start, src.length - 1));
  const back = document.activeElement;
  const stage = h("div", { class: `cv-present-stage ${theme}` });
  tokensMod?.copy(panel.querySelector(".cv-body"), stage); // a restyled deck is presented in its own colours
  const count = h("span", { class: "cv-present-count", "aria-live": "polite" });
  const prev = button(
    "btn-quiet btn-icon cv-present-prev",
    "chevron",
    t("cv.present.prev"),
    () => go(-1),
  );
  const next = button(
    "btn-quiet btn-icon cv-present-next",
    "chevron",
    t("cv.present.next"),
    () => go(1),
  );
  const quit = button(
    "btn-quiet btn-icon cv-present-quit",
    "cross",
    t("cv.present.quit"),
    () => leave(),
  );
  const root = h(
    "div",
    {
      class: "cv-present",
      role: "dialog",
      "aria-modal": "true",
      "aria-label": t("cv.present"),
      tabindex: "-1",
    },
    stage,
    h("div", { class: "cv-present-bar" }, prev, count, next, quit),
  );
  const show = () => {
    const slide = src[i].cloneNode(true);
    slide
      .querySelectorAll(".is-editing, .is-sel")
      .forEach((x) => x.classList.remove("is-editing", "is-sel"));
    slide.querySelectorAll("[contenteditable], [tabindex]").forEach((x) => {
      x.removeAttribute("contenteditable");
      x.removeAttribute("tabindex");
    });
    stage.replaceChildren(h("div", { class: "cv-present-slide" }, slide));
    count.textContent = `${i + 1} / ${src.length}`;
    prev.disabled = i === 0;
    next.disabled = i === src.length - 1;
  };
  const go = (d) => {
    const n = Math.max(0, Math.min(i + d, src.length - 1));
    if (n !== i) {
      i = n;
      show();
    }
  };
  const onKey = (e) => {
    e.stopPropagation(); // the presenter has the keyboard: neither the canvas nor the chat react under it
    if (e.key === "Escape") {
      e.preventDefault();
      return leave();
    }
    const d = {
      ArrowRight: 1,
      ArrowDown: 1,
      PageDown: 1,
      " ": 1,
      ArrowLeft: -1,
      ArrowUp: -1,
      PageUp: -1,
    }[e.key];
    if (d) {
      e.preventDefault();
      go(d);
    } else if (e.key === "Home" || e.key === "End") {
      e.preventDefault();
      i = e.key === "Home" ? 0 : src.length - 1;
      show();
    }
  };
  let x0 = null;
  let y0 = null;
  stage.addEventListener("pointerdown", (e) => {
    x0 = e.clientX;
    y0 = e.clientY;
  });
  stage.addEventListener("pointerup", (e) => {
    if (x0 === null) return;
    // a phone held upright shows the slide turned a quarter (canvas.css): a swipe along either axis turns the page
    const dx = e.clientX - x0;
    const dy = e.clientY - y0;
    x0 = null;
    const d = Math.abs(dx) >= Math.abs(dy) ? dx : -dy;
    if (Math.abs(d) > 40) go(d < 0 ? 1 : -1);
    else go(e.clientX > window.innerWidth / 2 ? 1 : -1); // a tap: right half forward, left half back
  });
  const onFull = () => {
    if (!document.fullscreenElement && root.isConnected && root.dataset.full)
      leave();
  };
  function leave() {
    document.removeEventListener("keydown", onKey, true);
    document.removeEventListener("fullscreenchange", onFull);
    if (document.fullscreenElement) document.exitFullscreen?.().catch(() => {});
    root.remove();
    back?.focus?.({ preventScroll: true });
  }
  document.addEventListener("keydown", onKey, true);
  document.addEventListener("fullscreenchange", onFull);
  document.body.append(root);
  show();
  root.focus({ preventScroll: true });
  // the Fullscreen API when the browser allows it (else the overlay already covers the window)
  root
    .requestFullscreen?.()
    .then(() => {
      root.dataset.full = "1";
      screen.orientation?.lock?.("landscape").catch(() => {}); // where the browser allows it (Android)
    })
    .catch(() => {});
}

const isPhone = () => !!window.matchMedia?.("(max-width: 640px)").matches;

const presentOnTap = (index) => (e) => {
  if (!isPhone() || e.target.closest(`.cv-block-tools, .cv-pop, ${OWN_CONTROLS}`)) return;
  present(index);
};

function deckView(a, doc) {
  citeSources = doc.sources || [];
  const slides = [coverSlide(a, doc)];
  const total = doc.blocks.length;
  let sections = 0;
  doc.blocks.forEach((b, i) => {
    const layout = layoutOf(b, i, total);
    if (layout === "section") sections += 1;
    slides.push(
      h(
        "section",
        {
          class: `cv-slide-wrap${a.draft && i === total - 1 ? " is-new" : ""}`,
          "data-block": b.id,
          "aria-label": b.title ? `${t("cv.slide.n", { n: slideNo(i) })} · ${b.title}` : t("cv.slide.n", { n: slideNo(i) }),
          ondragover: (e) => dragOver(e, b.id),
          onclick: presentOnTap(i + 1),
          ondragleave: (e) => e.currentTarget.classList.remove("is-drop-before", "is-drop-after"),
          ondrop: (e) => dropOn(e, b.id),
        },
        blockTools(a, doc, b, i, layout),
        slide(doc, b, i, layout, sections),
        slideData(b),
      ),
    );
  });
  const deck = h("div", { class: "cv-deck" }, slides);
  requestAnimationFrame(() => fitSlides(deck));
  document.fonts?.ready?.then(() => fitSlides(deck)).catch(() => {});
  if (typeof ResizeObserver === "function") {
    // the pane resized, the phone turned: fitted again (the slide's width sets its text size)
    let width = 0;
    let queued = false;
    new ResizeObserver(([entry]) => {
      const w = Math.round(entry.contentRect.width);
      if (w === width || queued) return;
      width = w;
      queued = true;
      requestAnimationFrame(() => {
        queued = false;
        fitSlides(deck);
      });
    }).observe(deck);
  }
  return deck;
}

/** A slide whose body is taller than its room (a long comparison under a three-line title, live 04/12/2026): its
 * content is drawn a little smaller, step by step (canvas.css .cv-fit-n), never spilled over the title. */
const FIT_STEPS = 4;
export function fitSlides(root) {
  // Match deck_pptx's text boxes. Relative units travel with the slide into presentation mode and PDF.
  for (const el of root.querySelectorAll(".cv-cover:not(.has-img) > .cv-ed, .cv-L-kpis .cv-kpis")) {
    const w = el.closest(".cv-slide").clientWidth;
    if (!w || !el.textContent) continue;
    // Fit a row of numbers together to keep them on the same baseline at the same size.
    const row = el.matches(".cv-kpis");
    const boxes = row ? [...el.querySelectorAll(".cv-kpi-value")] : [el];
    const prop = row ? "--figure-size" : "font-size";
    const [max, height] = el.matches(".cv-kpis-dense") ? [el.nextElementSibling ? 3.75 : 4.7, 0.053] :
      row ? [7, 0.0825] :
      el.matches(".cv-cover-title") ? [8.3, 0.315] : [2.7, 0.116];
    el.style.removeProperty(prop);
    for (let size = max; size > 1.5 && boxes.some(box => box.scrollHeight > w * height + 1); ) {
      size *= 0.9;
      el.style.setProperty(prop, size + "cqi");
    }
  }
  for (const body of root.querySelectorAll(".cv-slide-body")) {
    for (let k = 1; k <= FIT_STEPS; k++) body.classList.remove(`cv-fit-${k}`);
    body.classList.remove("cv-fit-over");
    if (!body.clientHeight) continue; // not laid out (hidden, detached)
    for (let k = 1; k <= FIT_STEPS && body.scrollHeight > body.clientHeight + 1; k++) {
      if (k > 1) body.classList.remove(`cv-fit-${k - 1}`);
      body.classList.add(`cv-fit-${k}`);
    }
    // still taller at the smallest step: its foot fades out (canvas.css), never cut as if it ended there
    body.classList.toggle("cv-fit-over", body.scrollHeight > body.clientHeight + 1);
  }
}

// — drag to reorder (the arrows do the same by keyboard)

let dragging = null;
function dragStart(e, id) {
  dragging = id;
  e.dataTransfer.effectAllowed = "move";
  e.dataTransfer.setData("text/plain", id);
  e.currentTarget.closest(".cv-slide-wrap")?.classList.add("is-dragging");
}
function dragOver(e, id) {
  if (!dragging || dragging === id) return;
  e.preventDefault();
  const r = e.currentTarget.getBoundingClientRect();
  const after = e.clientY > r.top + r.height / 2;
  e.currentTarget.classList.toggle("is-drop-after", after);
  e.currentTarget.classList.toggle("is-drop-before", !after);
}
function dropOn(e, id) {
  if (!dragging) return;
  e.preventDefault();
  const after = e.currentTarget.classList.contains("is-drop-after");
  e.currentTarget.classList.remove("is-drop-before", "is-drop-after");
  const from = dragging;
  dragging = null;
  if (from === id) return;
  commit((d) => {
    const i = d.blocks.findIndex((x) => x.id === from);
    if (i < 0) return false;
    const [blk] = d.blocks.splice(i, 1);
    let j = d.blocks.findIndex((x) => x.id === id);
    if (after) j += 1;
    d.blocks.splice(j, 0, blk);
  }, t("cv.label.moved"), { kind: "move", undo: t(movedKey()) });
}
function dragEnd(e) {
  dragging = null;
  panel?.querySelectorAll(".is-dragging, .is-drop-before, .is-drop-after").forEach((el) =>
    el.classList.remove("is-dragging", "is-drop-before", "is-drop-after"),
  );
}

// — the cover

const coverName = () => `${t("cv.slide.n", { n: 1 })} · ${t("cv.cover")}`;

function coverSlide(a, doc) {
  const cv = doc.cover || {};
  const url = cv.media && !cv.off ? mediaUrl(cv.media, doc, a.aid) : null;
  const meta = url ? mediaMeta(doc, cv.media, a.aid) : null;
  // Match convert.cover_subtitle on legacy decks where an ellipsis was saved as actual text.
  const subtitle = /^[\s.…_–—-]+$/.test(doc.subtitle) ? "" : doc.subtitle || "";
  const sub = editable("p", "cv-cover-sub", subtitle, "subtitle");
  if (!subtitle) sub.dataset.hint = t("cv.edit.subtitle");
  const tools = h(
    "div",
    { class: "cv-block-tools cv-block-tools-cover", role: "toolbar", "aria-label": coverName() },
    h("span", { class: "cv-block-n", text: `1 · ${t("cv.cover")}` }),
    url &&
      button("btn-quiet btn-small", "retry", t("cv.image.again"), () => coverImage(a, "again"), {
        disabled: !!a.draft,
        "data-k": "cover-again",
      }),
    url &&
      button("btn-quiet btn-small", "trash", t("cv.image.none.short"), () => coverImage(a, "off"), {
        disabled: !!a.draft,
        "data-k": "cover-off",
      }),
    !url &&
      button("btn-quiet btn-small", "image", t("cv.image.cover"), () => coverImage(a, "search"), {
        disabled: !!a.draft,
        "data-k": "cover-search",
      }),
  );
  return h(
    "section",
    { class: "cv-slide-wrap", "aria-label": coverName(), onclick: presentOnTap(0) },
    tools,
    h(
      "div",
      { class: `cv-slide cv-cover${url ? " has-img" : ""}`, "data-layout": "cover" },
      url && h("img", { class: "cv-bleed", src: url, alt: meta?.alt || cv.query || "", decoding: "async" }),
      url && h("span", { class: "cv-veil", "aria-hidden": "true" }),
      url && creditLine(meta, "cv-credit-top"),
      url && h("div", { class: "cv-cover-accent", "aria-hidden": "true" }),
      editable("h3", "cv-cover-title", doc.title, "title", { label: t("cv.edit.title") }),
      sub,
      url && h("p", {
        class: "cv-cover-date",
        text: new Date().toLocaleDateString(state.prefs.lang === "en" ? "en-GB" : "fr-FR", {
          day: "numeric",
          month: "long",
          year: "numeric",
        }),
      }),
    ),
  );
}

/** A document's header picture (doc.cover): a banner above the title with its credit; its tools while it can change. */
function docHeader(a, doc) {
  const cv = doc.cover;
  if (!cv || !(cv.query || cv.media)) return null;
  const url = cv.media && !cv.off ? mediaUrl(cv.media, doc, a?.aid) : null;
  const meta = url ? mediaMeta(doc, cv.media, a?.aid) : null;
  const live = !!a && !a.draft && art(a.aid) === a && !viewingOld(a);
  if (!url && !live) return null;
  const tool = (icon_, key, how, k) =>
    button("btn-quiet btn-small", icon_, t(key), () => coverImage(a, how), { "data-k": k });
  return h(
    "figure",
    { class: `cv-doc-hero${url ? "" : " cv-hero-off"}`, "data-keep": "1" },
    url && h("img", { src: url, alt: meta?.alt || cv.query || "", decoding: "async" }),
    url && creditLine(meta),
    live &&
      h(
        "div",
        { class: "cv-hero-tools", role: "toolbar", "aria-label": t("cv.doc.header") },
        url
          ? [tool("retry", "cv.image.again", "again", "cover-again"), tool("trash", "cv.image.none.short", "off", "cover-off")]
          : tool("image", "cv.doc.header", "search", "cover-search"),
      ),
  );
}

function creditLine(meta, cls = "") {
  if (!meta) return null;
  const text = meta.kind === "gen" ? t("cv.image.gen") : creditText(meta.credit);
  if (!text) return null;
  return creditBox(meta, text, "span", `cv-credit ${cls}`);
}

/** A picture's credit: the line itself, and on a narrow slide a small ⓘ that opens it (never a band over a third
 * of the picture on a phone: audit 04/12/2026). */
function creditBox(meta, text, tag, cls) {
  const link = meta?.source && /^https:\/\//.test(meta.source)
    ? () => [" · ", h("a", { href: meta.source, target: "_blank", rel: "noopener noreferrer", text: t("cv.source") })]
    : () => null;
  return h(
    tag,
    { class: cls },
    h("span", { class: "cv-credit-line" }, text, link()),
    h(
      "details",
      { class: "cv-credit-i" },
      h("summary", { "aria-label": t("cv.photo.credit"), title: t("cv.photo.credit") }, h("span", { "aria-hidden": "true", text: "i" })),
      h("span", { class: "cv-credit-pop" }, text, link()),
    ),
  );
}

async function coverImage(a, how) {
  const doc = current(a);
  const cv = doc.cover || {};
  if (how === "off") return commit((d) => { d.cover = { ...(d.cover || {}), off: true }; }, t("cv.label.image"));
  let query = cv.query || doc.title || "";
  if (how === "search") {
    if (cv.off && cv.media && mediaUrl(cv.media, doc))
      return commit((d) => { delete d.cover.off; }, t("cv.label.image"));
    const q = window.prompt(t("cv.image.query"), query);
    if (q === null || !q.trim()) return;
    query = q.trim();
  }
  const exclude = how === "again" && cv.media ? [mediaMeta(doc, cv.media)?.source || cv.media] : [];
  toast(t("cv.image.searching"));
  try {
    const res = await fetchImage(query, exclude, doc.theme);
    if (!res.ok)
      return toast(t(res.reason === "busy" ? "cv.image.busy" : "cv.image.none", { q: query }), "error");
    keepMedia(conv, a.aid, [res.media]);
    commit((d) => {
      storeMedia(d, res.media, query);
      d.cover = { query, media: res.media.id };
    }, t("cv.label.image"));
  } catch (e) {
    toast(t("cv.download.failed", { why: String(e?.message || e) }), "error");
  }
}

function storeMedia(d, m, query) {
  d.media ||= {};
  d.media[m.id] = {
    kind: m.kind,
    alt: m.alt,
    credit: m.credit,
    licence: m.licence,
    source: m.source,
    w: m.w,
    h: m.h,
    query,
  };
}

// — one slide

const layoutOf = (b, i, total) => pickLayout(b, i, total);
const isDark = (layout) => ["section", "closing", "image-full"].includes(layout);
const OWN_FOOT = new Set(["section", "closing", "image-full"]);

function slide(doc, b, index, layout, sections) {
  const total = doc.blocks.length;
  const parts = b.parts || [];
  const main = mainPart(b);
  const imgs = parts.filter((p) => p.t === "image");
  const text = parts.filter((p) => ["list", "text", "callout", "heading"].includes(p.t));
  const title = (cls = "cv-slide-title") =>
    editable("h3", cls, b.title, `${b.id}:title`, { label: t("cv.edit.title") });
  const rule = () => h("div", { class: "cv-slide-rule", "aria-hidden": "true" });
  const foot = () =>
    h(
      "footer",
      { class: "cv-slide-foot" },
      h("span", { text: doc.title || "" }),
      slideSource(doc, b),
      h("span", { text: slideFoot(index, total) }),
    );
  if (b.role === "sources") return sourcesSlide(doc, b, foot);
  const k = main ? b.parts.indexOf(main) : -1;
  const shell = (body, extra = {}) =>
    h(
      "div",
      { class: `cv-slide cv-L-${layout}${extra.cls || ""}`, "data-layout": layout },
      extra.before || null,
      extra.noTitle ? null : title(extra.titleCls),
      extra.noTitle ? null : rule(),
      h("div", { class: "cv-slide-body" }, body),
      foot(),
    );
  const img0 = imgs[0];
  const sideImg = img0 && mediaUrl(img0.media || "", doc) ? img0 : null;

  switch (layout) {
    case "grid":
      return gridSlide(doc, b, title, rule, foot);
    case "section":
      return h(
        "div",
        { class: `cv-slide cv-L-section${sideImg ? " has-img" : ""}`, "data-layout": layout },
        sideImg ? picture(doc, b, sideImg, { cls: "cv-half" }) : h("span", { class: "cv-disc cv-disc-1", "aria-hidden": "true" }),
        h("div", { class: "cv-divider-num", "aria-hidden": "true", text: String(sections).padStart(2, "0") }),
        h("div", { class: "cv-cover-accent", "aria-hidden": "true" }),
        title("cv-slide-title cv-divider-title"),
        text.length ? h("div", { class: "cv-divider-sub" }, textParts(b, text)) : null,
        foot(),
      );
    case "closing": {
      const url = img0 && mediaUrl(img0.media || "", doc);
      return h(
        "div",
        { class: `cv-slide cv-L-closing${url ? " has-img" : ""}`, "data-layout": layout },
        url
          ? [h("img", { class: "cv-bleed", src: url, alt: img0.alt || "", decoding: "async" }), h("span", { class: "cv-veil", "aria-hidden": "true" }), creditLine(mediaMeta(doc, img0.media), "cv-credit-top")]
          : h("span", { class: "cv-disc cv-disc-3", "aria-hidden": "true" }),
        h("div", { class: "cv-cover-accent", "aria-hidden": "true" }),
        title("cv-slide-title cv-close-title"),
        text.length ? h("div", { class: "cv-close-body" }, textParts(b, text)) : null,
        foot(),
      );
    }
    case "image-full": {
      const meta = img0 ? mediaMeta(doc, img0.media) : null;
      const url = img0?.media ? mediaUrl(img0.media, doc) : null;
      return h(
        "div",
        { class: "cv-slide cv-L-image-full", "data-layout": layout },
        url ? h("img", { class: "cv-bleed", src: url, alt: img0.alt || meta?.alt || "", decoding: "async" }) : picture(doc, b, img0, { cls: "cv-bleed-ph" }),
        h("span", { class: "cv-veil cv-veil-foot", "aria-hidden": "true" }),
        url && creditLine(meta, "cv-credit-top"),
        h("div", { class: "cv-cover-accent", "aria-hidden": "true" }),
        title("cv-slide-title cv-full-title"),
        text.length ? h("div", { class: "cv-full-sub" }, textParts(b, text)) : null,
        foot(),
      );
    }
    case "image-left":
    case "image-right":
      return h(
        "div",
        { class: `cv-slide cv-L-side cv-L-${layout}`, "data-layout": layout },
        picture(doc, b, img0, { cls: "cv-side-img" }),
        h(
          "div",
          { class: "cv-side-text" },
          title(),
          rule(),
          h("div", { class: "cv-slide-body" }, textParts(b, text)),
          foot(),
        ),
      );
    case "statement":
      return shell(h("div", { class: "cv-statement" }, textParts(b, text)), { titleCls: "cv-slide-title cv-eyebrow" });
    case "bullets":
      return shell(h("div", { class: `cv-bullets n${text.reduce((n, p) => n + (p.items?.length || 1), 0)}` }, textParts(b, text)));
    case "columns":
      return shell(h("div", { class: "cv-columns" }, textParts(b, text)));
    case "agenda": {
      const lp = parts.find((p) => p.t === "list");
      const kk = parts.indexOf(lp);
      return shell(
        h(
          "ol",
          { class: `cv-agenda n${lp.items.length}` },
          lp.items.map((it, i) =>
            it.startsWith("  ")
              ? null
              : h(
                  "li",
                  null,
                  h("span", { class: "cv-agenda-n", "aria-hidden": "true", text: String(i + 1).padStart(2, "0") }),
                  editable("span", "cv-agenda-t", it.trim(), `${b.id}:p${kk}:i${i}`),
                ),
          ),
        ),
      );
    }
    case "figure": {
      const it = main.items[0] || {};
      return h(
        "div",
        { class: `cv-slide cv-L-figure${sideImg ? " has-img" : ""}`, "data-layout": layout },
        title(),
        rule(),
        h(
          "div",
          { class: "cv-slide-body cv-figure" },
          editable("strong", "cv-fig-value", it.value, `${b.id}:p${k}:k0:value`),
          editable("span", "cv-fig-label", it.label, `${b.id}:p${k}:k0:label`),
          it.delta && h("span", { class: `cv-delta ${/^[-−]/.test(it.delta) ? "is-down" : "is-up"}`, text: it.delta }),
          !sideImg && text.length ? h("div", { class: "cv-fig-rest" }, textParts(b, text)) : null,
        ),
        sideImg ? picture(doc, b, sideImg, { cls: "cv-half" }) : null,
        foot(),
      );
    }
    case "kpis":
      return shell([
        h(
          "div",
          { class: `cv-kpis n${main.items.length}${main.items.length > 4 ? " cv-kpis-dense" : ""}` },
          main.items.slice(0, 6).map((it, i) =>
            h(
              "div",
              { class: "cv-kpi" },
              editable("strong", "cv-kpi-value", it.value, `${b.id}:p${k}:k${i}:value`),
              editable("span", "cv-kpi-label", it.label, `${b.id}:p${k}:k${i}:label`),
              it.delta && h("span", { class: `cv-delta ${/^[-−]/.test(it.delta) ? "is-down" : "is-up"}`, text: it.delta }),
            ),
          ),
        ),
        textParts(b, text),
      ]);
    case "versus":
    case "compare": {
      const cols = columnsOf(b).slice(0, layout === "versus" ? 2 : 3);
      const own = main && main.t === "compare";
      return shell(
        h(
          "div",
          { class: `cv-cols cv-${layout} n${cols.length}` },
          cols.map((c, j) =>
            h(
              "div",
              { class: "cv-col" },
              own
                ? editable("h4", "cv-col-title", c.title, `${b.id}:p${k}:c${j}:title`)
                : painted("h4", "cv-col-title", c.title),
              h(
                "ul",
                { class: "cv-list" },
                (c.items || []).map((x, i) =>
                  own ? editable("li", "", x, `${b.id}:p${k}:c${j}:i${i}`) : painted("li", "", x),
                ),
              ),
            ),
          ),
          layout === "versus" && cols.length === 2 ? h("span", { class: "cv-vs", "aria-hidden": "true", text: "VS" }) : null,
        ),
      );
    }
    case "steps":
    case "cards": {
      const items = itemsOf(b).slice(0, 6);
      const own = main && (main.t === "steps" || main.t === "cards");
      return shell(
        h(
          "ol",
          { class: `cv-${layout} n${items.length}` },
          items.map((it, i) => {
            // a step is numbered; a card carries no badge (no meaningless initial in a circle): its title leads under
            // an accent edge, as the exported .pptx draws it (deck_pptx.draw_cards)
            return h(
              "li",
              null,
              layout === "steps" ? h("span", { class: "cv-step-n", "aria-hidden": "true", text: String(i + 1) }) : null,
              it.title
                ? own
                  ? editable("strong", "cv-step-t", it.title, `${b.id}:p${k}:s${i}:title`)
                  : painted("strong", "cv-step-t", it.title)
                : null,
              it.text
                ? own
                  ? editable("span", "cv-step-d", it.text, `${b.id}:p${k}:s${i}:text`)
                  : painted("span", "cv-step-d", it.text)
                : null,
            );
          }),
        ),
      );
    }
    case "timeline":
      return shell(
        h(
          "ol",
          { class: `cv-timeline n${main.items.length}` },
          main.items.map((it, i) =>
            h(
              "li",
              null,
              h("span", { class: "cv-dot", "aria-hidden": "true" }),
              editable("strong", "cv-when", it.when, `${b.id}:p${k}:t${i}:when`),
              editable("span", "cv-what", it.what, `${b.id}:p${k}:t${i}:what`),
            ),
          ),
        ),
      );
    case "quote":
      return h(
        "div",
        { class: `cv-slide cv-L-quote${sideImg ? " has-img" : ""}`, "data-layout": layout },
        title("cv-slide-title cv-eyebrow"),
        h(
          "div",
          { class: "cv-slide-body" },
          h(
            "blockquote",
            { class: "cv-quote" },
            editable("p", "", main.text, `${b.id}:p${k}:text`, { multiline: true }),
            main.by ? editable("cite", "", main.by, `${b.id}:p${k}:by`) : null,
          ),
        ),
        sideImg ? picture(doc, b, sideImg, { cls: "cv-half" }) : null,
        foot(),
      );
    case "image-grid":
      return shell(h("div", { class: `cv-imggrid n${imgs.length}` }, imgs.slice(0, 4).map((p) => picture(doc, b, p))));
    case "chart":
      return shell(
        h(
          "div",
          { class: `cv-chart-slide${text.length ? " has-msg" : ""}` },
          chartBox(main, doc.theme, true),
          text.length ? h("div", { class: "cv-takeaway" }, textParts(b, text)) : null,
        ),
      );
    case "table":
      // a reading note beside the table (« Lecture : … [1] ») is shown above it, as in the .pptx and the .docx
      return shell([text.length ? h("div", { class: "cv-table-msg" }, textParts(b, text)) : null, tableOf(b, main, k)]);
    case "code":
      return shell(h("pre", { class: "cv-code-slide" }, h("code", { text: main.text })));
  }
  return shell(textParts(b, text));
}

/** A slide the model composed on the 12 x 6 grid (canvas-grid.js, the mirror of birds/canvas/grid.py): each cell at
 *  its rectangle, its fill, its text colour and its text size from the same plan the .pptx draws (deck_pptx.draw_grid),
 *  1 in = 7.5 cqi and 1 pt = 7.5 / 72 cqi. The palette is the exporter's (doc.gridpal, sent by the server). */
const PT = 7.5 / 72;
function gridSlide(doc, b, title, rule, foot) {
  const pal = doc.gridpal && doc.gridpal.theme === (doc.theme || "corporate") ? doc.gridpal.p : null;
  const cells = gridjs.cells(b);
  const plan = gridjs.plan(b, pal || {});
  const put = (el, name, v) => {
    el.style.setProperty(name, v);
    return el;
  };
  const cellsEl = cells.map((cell, i) => {
    const spec = plan[i];
    const [x, y, w, hh] = spec.rect;
    const fill = spec.fill;
    const ink = fill && pal ? spec.ink || gridjs.on(pal[fill]) : null;
    const part = cell.parts[0];
    const k0 = b.parts.indexOf(part);
    let body;
    if (part.t === "image") body = picture(doc, b, part, { cls: "cv-gimg" });
    else if (part.t === "chart") body = chartBox(part, doc.theme, true);
    else if (part.t === "table") body = put(h("div", { class: "cv-gtable" }, tableOf(b, part, k0)), "font-size", `${spec.size * PT}cqi`);
    else if (part.t === "kpi") {
      const [vs, ls] = spec.sizes;
      body = h(
        "div",
        { class: `cv-gkpis n${Math.min(4, part.items.length)}` },
        part.items.slice(0, 4).map((it, j) =>
          h(
            "div",
            { class: "cv-gkpi" },
            put(editable("strong", "cv-gkpi-v", it.value, `${b.id}:p${k0}:k${j}:value`), "font-size", `${vs * PT}cqi`),
            put(
              h(
                "span",
                { class: "cv-gkpi-l" },
                editable("span", "", it.label, `${b.id}:p${k0}:k${j}:label`),
                it.delta ? h("span", { class: "cv-gkpi-d", text: ` ${it.delta}` }) : null,
              ),
              "font-size",
              `${ls * PT}cqi`,
            ),
          ),
        ),
      );
    } else body = put(h("div", { class: "cv-grows" }, gridRows(b, cell.parts)), "font-size", `${spec.size * PT}cqi`);
    const el = h("div", { class: `cv-gcell cv-g-${part.t}${fill ? ` cv-gfill cv-gfill-${fill}` : ""}`, "data-box": spec.box.join(",") }, body);
    put(el, "left", `${x * 7.5}cqi`);
    put(el, "top", `${y * 7.5}cqi`);
    put(el, "width", `${w * 7.5}cqi`);
    put(el, "height", `${hh * 7.5}cqi`);
    if (fill && pal) {
      put(el, "background", `#${pal[fill]}`);
      put(el, "color", `#${ink}`);
      put(el, "--g-ink", `#${ink}`);
    }
    return el;
  });
  return h(
    "div",
    { class: "cv-slide cv-L-grid", "data-layout": "grid" },
    title(),
    rule(),
    h("div", { class: "cv-slide-body cv-grid-room", "aria-hidden": "true" }),
    h("div", { class: "cv-grid" }, cellsEl),
    foot(),
  );
}

/** A text cell's rows, drawn as deck_pptx.draw_grid draws them (heading 1.2 x, sub-items and signatures 0.85 x). */
function gridRows(b, parts) {
  return parts.map((p) => {
    const k = b.parts.indexOf(p);
    if (p.t === "list")
      return h(
        p.ordered ? "ol" : "ul",
        { class: "cv-glist" },
        p.items.map((it, i) =>
          String(it).trim() ? editable("li", String(it).startsWith("  ") ? "cv-gsub" : "cv-gitem", String(it).trim(), `${b.id}:p${k}:i${i}`) : null,
        ),
      );
    if (p.t === "heading") return editable("h4", "cv-ghead", p.text, `${b.id}:p${k}:text`);
    if (p.t === "callout")
      return h("div", { class: "cv-gcallout" }, editable("p", "", p.text, `${b.id}:p${k}:text`, { multiline: true }));
    if (p.t === "quote")
      return h(
        "blockquote",
        { class: "cv-gquote" },
        editable("p", "", p.text, `${b.id}:p${k}:text`, { multiline: true }),
        p.by ? editable("cite", "", p.by, `${b.id}:p${k}:by`) : null,
      );
    return editable("p", "cv-gtext", p.text, `${b.id}:p${k}:text`, { multiline: true });
  });
}

function textParts(b, parts) {
  return parts.map((p) => {
    const k = b.parts.indexOf(p);
    if (p.t === "list")
      return h(
        p.ordered ? "ol" : "ul",
        { class: "cv-list" },
        p.items.map((it, i) =>
          editable(
            "li",
            it.startsWith("  ") ? "cv-sub" : "",
            it.trim(),
            `${b.id}:p${k}:i${i}`,
          ),
        ),
      );
    if (p.t === "callout")
      return h(
        "div",
        { class: `cv-callout cv-tone-${p.tone || "info"}` },
        editable("p", "", p.text, `${b.id}:p${k}:text`, { multiline: true }),
      );
    if (p.t === "heading")
      return editable("h4", "cv-subhead", p.text, `${b.id}:p${k}:text`);
    return editable("p", "cv-para", p.text, `${b.id}:p${k}:text`, {
      multiline: true,
    });
  });
}

let chartSeq = 0;
function chartBox(p, theme, withSource = false) {
  const pal = PALETTES[theme] || PALETTES.corporate;
  const look = p.look && typeof p.look === "object" ? p.look : {};
  const ch = {
    // the layout the server decided for the preview, the .pptx and the .docx alike (chartsense.look)
    t: p.type === "bar" && look.orient === "h" ? "barh" : p.type,
    u: p.unit || "",
    cats: p.rows.map((r) => String(r[0])),
    ser: p.columns.slice(1).map((n, j) => ({
      n,
      v: p.rows.map((r) => (typeof r[j + 1] === "number" ? r[j + 1] : null)), // a gap stays a gap
    })),
    pal,
    lk: look,
  };
  const id = `cv-chart-d${(chartSeq += 1)}`;
  // a document is read on a phone too: a narrower drawing (larger text) shown under ~560 px of column
  // text sizes chosen for the size the drawing is shown at (a slide's chart zone, an A4 column, a phone column)
  const sizes = withSource ? [[960, 420, "", 24]] : [[960, 420, "cv-chart-wide", 20], [520, 400, "cv-chart-narrow", 20]];
  const svgs = sizes.map(
    ([w, hh, cls, fs]) => {
      const svg = chartSvg({ ...ch, fs }, w, hh);
      svg.setAttribute("role", "img");
      svg.removeAttribute("aria-hidden");
      svg.setAttribute("aria-labelledby", id);
      if (cls) svg.classList.add(cls);
      return svg;
    },
  );
  // the full text alternative (chartsense.describe: type, points, range, takeaway, source), never cut short
  const alt =
    p.alt ||
    `${p.title || ""}. ${p.rows.map((r) => `${r[0]} ${r.slice(1).join(" ")}`).join(", ")}`;
  // on a slide the source is shown under the chart (CLAUDE.md), as on the .pptx; a document puts it in its caption
  const src = !withSource ? "" : typeof p.source === "string" ? p.source : p.source?.label || "";
  return h(
    "div",
    { class: "cv-chart" },
    p.headline ? h("p", { class: "cv-chart-head", text: p.headline }) : null,
    ...svgs,
    h("p", { class: "sr-only", id, text: alt }),
    src ? h("p", { class: "cv-chart-src", text: t("cv.chart.source", { s: src }) }) : null,
    // a slide is a scaled picture: its « Voir les données » is under it, at the panel's size (slideData)
    withSource ? null : dataTable(p),
  );
}

/** Under a slide with a chart: « Voir les données » at the size of the panel's controls (inside the scaled slide
 *  it was 5 px tall on a phone: audit 03/12/2026), its table in the page's flow. The .pptx keeps the source line. */
function slideData(b) {
  const charts = (b.parts || []).filter((p) => p.t === "chart" && Array.isArray(p.rows) && p.rows.length);
  return charts.length
    ? h("div", { class: "cv-slide-data" }, charts.map((p) => dataTable(p)))
    : null;
}

/** « Voir les données »: every figure of the chart as a table (a native disclosure, keyboard and reader ready). */
function dataTable(p) {
  const unit = p.unit ? ` (${p.unit})` : "";
  const fmt = (v) =>
    typeof v === "number"
      ? new Intl.NumberFormat(document.documentElement.lang === "en" ? "en-GB" : "fr-FR", {
          maximumFractionDigits: 2,
        }).format(v)
      : "—";
  return h(
    "details",
    { class: "cv-chart-data" },
    // its own click: never the slide's (which opens the presentation on a phone) nor an edit of the block
    h("summary", { text: t("cv.chart.data"), onclick: (e) => e.stopPropagation() }),
    h(
      "table",
      { class: "cv-table" },
      h(
        "thead",
        {},
        h("tr", {}, ...p.columns.map((c, j) => h("th", { scope: "col", text: `${c || ""}${j ? unit : ""}` }))),
      ),
      h(
        "tbody",
        {},
        ...p.rows.map((r) =>
          h(
            "tr",
            {},
            h("th", { scope: "row", text: String(r[0]) }),
            ...r.slice(1).map((v) => h("td", { text: fmt(v) })),
          ),
        ),
      ),
    ),
  );
}

const NUM_CELL = /^[-+−]?[\d\s  ,.]+\s?(?:%|€|k€|M€|\$|euros?|EUR)?$/i;

/** The merged areas of a table (dsl: [[row, col, rowspan, colspan]]): the spans by top-left cell, the cells covered. */
function spansOf(p) {
  const spans = new Map();
  const covered = new Set();
  for (const [r, c, rs, cs] of Array.isArray(p.merge) ? p.merge : []) {
    spans.set(`${r}:${c}`, [rs, cs]);
    for (let i = r; i < r + rs; i++) for (let j = c; j < c + cs; j++) if (i !== r || j !== c) covered.add(`${i}:${j}`);
  }
  return { spans, covered };
}

function tableOf(b, p, k) {
  const rows = p.rows || [];
  const { spans, covered } = spansOf(p);
  const heads = (rows[0] || []).map((c) => String(c ?? "").replace(/[*_`+]/g, "").trim());
  // each cell of the grid that is not inside another's merged area, with its colspan / rowspan
  const cells = (r, i, tag) =>
    r.flatMap((c, j) => {
      if (covered.has(`${i}:${j}`)) return [];
      const el = editable(
        tag,
        tag === "td" && NUM_CELL.test(String(c).trim()) && /\d/.test(c) ? "is-num" : "",
        c,
        `${b.id}:p${k}:r${i}:c${j}`,
      );
      const [rs, cs] = spans.get(`${i}:${j}`) || [1, 1];
      if (rs > 1) el.rowSpan = rs;
      if (cs > 1) el.colSpan = cs;
      // a narrow page reads each row as « column: value » (canvas.css), its first cell as the row's name
      if (tag === "td" && heads[j]) el.setAttribute("data-label", heads[j]);
      return [el];
    });
  return h(
    "div",
    { class: "cv-table-wrap" },
    h(
      "table",
      { class: "cv-table", "data-cols": String(heads.length) },
      rows.length ? h("thead", null, h("tr", null, cells(rows[0], 0, "th"))) : null,
      h(
        "tbody",
        null,
        rows.slice(1).map((r, i) => h("tr", null, cells(r, i + 1, "td"))),
      ),
    ),
  );
}

// — the document

/** Each body cell of a text's table names its column (data-label): a narrow page reads every row as « label :
 * value » pairs instead of cramped columns (canvas.css, review 10/12/2026). */
function underlines(root) {
  // « ++souligné++ » (the editor's underline) in a rendered text: an <u> around text nodes; the chat's Markdown
  // (markdown.js) has no underline, a document's page and its .docx do
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const hits = [];
  while (walker.nextNode()) if (walker.currentNode.nodeValue.includes("++")) hits.push(walker.currentNode);
  for (const node of hits) {
    const runs = markRuns(node.nodeValue);
    if (!runs.some((r) => r.marks.includes("u"))) continue;
    node.replaceWith(...runs.map((r) => (r.marks.includes("u") ? h("u", { text: r.text }) : document.createTextNode(r.fn ? `[^${r.fn}]` : r.text))));
  }
}

function labelCells(root) {
  for (const table of root.querySelectorAll("table")) {
    const heads = [...table.querySelectorAll("thead th")].map((th) => th.textContent.trim());
    for (const tr of table.querySelectorAll("tbody tr"))
      [...tr.children].forEach((td, j) => heads[j] && td.setAttribute("data-label", heads[j]));
  }
}

function mdBlock(text, path) {
  // rendered Markdown (escaped by markdown.js); a click swaps it for the raw text, edited in place
  const box = h("div", {
    class: "cv-md cv-ed",
    tabindex: "0",
    "data-path": path,
    "data-k": `ed-${path}`,
    title: finePointer() ? t("cv.edit.hint") : null,
    "aria-describedby": editHintId(),
  });
  box.innerHTML = renderMarkdown(text);
  labelCells(box);
  underlines(box);
  const start = (e) => {
    if (box.isContentEditable || art(view.aid)?.draft) return;
    const raw = h("p", { class: "cv-para" });
    raw.textContent = text;
    box.replaceChildren(raw);
    box.classList.add("is-raw");
    const ed = editable("p", "cv-para", text, path, {
      multiline: true,
      // nothing changed (Échap, a blur): the rendered Markdown comes back, footnote calls as superscripts
      unchanged: () => {
        const had = ed === document.activeElement;
        box.innerHTML = renderMarkdown(text);
        labelCells(box);
        underlines(box);
        const { marks } = noteMarks();
        if (marks.size) pages.markTextNodes(box, marks);
        box.classList.remove("is-raw");
        if (had) box.focus({ preventScroll: true });
      },
    });
    box.replaceChildren(ed);
    // the point clicked goes with it: the caret lands there in the raw text (the keyboard: all of it selected)
    ed.dispatchEvent(new MouseEvent("click", { clientX: e?.clientX || 0, clientY: e?.clientY || 0 }));
  };
  box.addEventListener("click", (e) => {
    // a click inside the text being edited places the caret, it never starts the edit over
    if (e.target.closest("a") || box.classList.contains("is-raw")) return;
    if (dragged(box)) return; // words selected by a drag stay selected (editable() does the same)
    start(e);
  });
  box.addEventListener("keydown", (e) => {
    if (e.target === box && (e.key === "Enter" || e.key === "F2")) {
      e.preventDefault();
      start();
    }
  });
  return box;
}

/** The exercise's number across the whole document (docx_out.outline numbers them the same way). */
function exerciseNo(doc, part) {
  let n = 0;
  for (const b of doc.blocks || [])
    for (const p of b.parts || []) {
      if (p.t === "exercise") n += 1;
      if (p === part) return n;
    }
  return n;
}

/** A sidebar (« encadré ») or an exercise with its answer (free canvas): a shaded box with an accent bar, as the
 *  .docx draws it (docx_out._box); the answer folds under a native disclosure in the preview, printed in the file. */
// in the document's own language, as the .docx writes them (docx_out.LABELS), whatever the interface's
const FREE_LABELS = {
  fr: { exercise: "Exercice", answer: "Corrigé", aside: "Encadré" },
  en: { exercise: "Exercise", answer: "Answer", aside: "Sidebar" },
};
function freePart(doc, b, p, k) {
  const path = `${b.id}:p${k}`;
  const ex = p.t === "exercise";
  const L = FREE_LABELS[doc.lang === "en" ? "en" : "fr"];
  const label = ex ? `${L.exercise} ${exerciseNo(doc, p)}` : "";
  const items = (p.items || []).filter((x) => String(x).trim());
  return h(
    "section",
    { class: ex ? "cv-exercise" : "cv-aside", "aria-label": ex ? label : p.title || L.aside },
    ex || p.title
      ? h(
          "p",
          { class: ex ? "cv-exercise-title" : "cv-aside-title" },
          ex ? h("span", { text: p.title ? `${label} — ` : label }) : null,
          p.title ? editable("span", "", p.title, `${path}:title`) : null,
        )
      : null,
    p.text ? mdBlock(p.text, `${path}:text`) : null,
    items.length
      ? h(
          ex ? "ol" : "ul",
          null,
          (p.items || []).map((it, i) => (String(it).trim() ? editable("li", "", String(it).trim(), `${path}:i${i}`) : null)),
        )
      : null,
    ex && p.answer
      ? h(
          "details",
          { class: "cv-answer" },
          h("summary", { text: L.answer }),
          editable("p", "", p.answer, `${path}:answer`, { multiline: true }),
        )
      : null,
  );
}

function docPart(doc, b, p, k) {
  const path = `${b.id}:p${k}`;
  if (p.t === "text") return mdBlock(p.text, `${path}:text`);
  if (p.t === "heading")
    return editable("h5", "cv-subhead", p.text, `${path}:text`);
  if (p.t === "list") return textParts(b, [p]);
  if (p.t === "callout") return textParts(b, [p]);
  if (p.t === "quote")
    return h(
      "blockquote",
      { class: "cv-quote cv-quote-doc" },
      editable("p", "", p.text, `${path}:text`, { multiline: true }),
      p.by ? editable("cite", "", p.by, `${path}:by`) : null,
    );
  if (p.t === "kpi")
    return h(
      "div",
      { class: "cv-kpis cv-kpis-doc" },
      p.items.map((it, i) =>
        h(
          "div",
          { class: "cv-kpi" },
          editable("strong", "cv-kpi-value", it.value, `${path}:k${i}:value`),
          editable("span", "cv-kpi-label", it.label, `${path}:k${i}:label`),
          it.delta &&
            h("span", {
              class: `cv-delta ${/^[-−]/.test(it.delta) ? "is-down" : "is-up"}`,
              text: it.delta,
            }),
        ),
      ),
    );
  if (p.t === "table") return tableOf(b, p, k);
  if (p.t === "aside" || p.t === "exercise") return freePart(doc, b, p, k);
  if (p.t === "timeline")
    return h(
      "ol",
      { class: "cv-steps" },
      p.items.map((it, i) =>
        h(
          "li",
          null,
          editable("strong", "", it.when, `${path}:t${i}:when`),
          " ",
          editable("span", "", it.what, `${path}:t${i}:what`),
        ),
      ),
    );
  if (p.t === "chart")
    return h(
      "figure",
      { class: "cv-figure" },
      chartBox(p, doc.theme, true),
      p.title ? h("figcaption", { text: p.title }) : null,
    );
  if (p.t === "image") return picture(doc, b, p, { cls: "cv-figure" });
  if (p.t === "code")
    return h("pre", { class: "cv-pre" }, h("code", { text: p.text }));
  // a document draws every part the model may write (audit 04/12/2026: steps, comparisons and cards were lost
  // in the preview and in the .docx): steps a numbered list, a comparison a table, cards a definition list
  if (p.t === "steps")
    return h(
      "ol",
      { class: "cv-doc-steps" },
      (p.items || []).map((it, i) =>
        h(
          "li",
          null,
          editable("strong", "", it.title, `${path}:s${i}:title`),
          it.text ? [" : ", editable("span", "", it.text, `${path}:s${i}:text`)] : null,
        ),
      ),
    );
  if (p.t === "cards")
    return h(
      "dl",
      { class: "cv-doc-cards" },
      (p.items || []).map((it, i) =>
        h(
          "div",
          null,
          editable("dt", "", it.title, `${path}:s${i}:title`),
          it.text ? editable("dd", "", it.text, `${path}:s${i}:text`) : null,
        ),
      ),
    );
  if (p.t === "compare") {
    const cols = p.columns || [];
    const rows = Math.max(0, ...cols.map((c) => (c.items || []).length));
    return h(
      "div",
      { class: "cv-table-wrap" },
      h(
        "table",
        { class: "cv-table cv-doc-compare" },
        h("thead", null, h("tr", null, cols.map((c, j) => editable("th", "", c.title, `${path}:c${j}:title`)))),
        h(
          "tbody",
          null,
          Array.from({ length: rows }, (_, r) =>
            h(
              "tr",
              null,
              cols.map((c, j) =>
                c.items?.[r] !== undefined ? editable("td", "", c.items[r], `${path}:c${j}:i${r}`) : h("td", null),
              ),
            ),
          ),
        ),
      ),
    );
  }
  return null;
}

// — Word-like documents (canvas-doc.js lays out)

const docApi = {
  editable,
  mdBlock,
  textParts,
  tableOf,
  picture,
  chartBox,
  docPart,
  mediaMeta,
  headerPicture: (a, doc) => docHeader(a, doc),
  sectionTools: (a, doc, b, i) => docTools(a, doc, b, i),
  pendingFor: (a, bid) =>
    a?.pending && a.pending.target === bid && !a.draft ? a.pending : null,
  variantsBox: (a, doc, b, pending) => variantsBox(a, doc, b, pending),
};

// — the rich editor (canvas-editor.js, ProseMirror)

let editing = null; // {aid, bid, ed}: the section open in the rich editor

/** A pause in the typing: the section's new parts as a version, saved, the chat's cards told, nothing redrawn (the
 * editor stays where the person types). Typing on within 30 s stays one version (canvas-history.js, its kind). */
function quietCommit(a, bid, parts) {
  if (viewingOld(a)) return null;
  const doc = clone(current(a));
  const b = doc.blocks.find((x) => x.id === bid);
  if (!b) return null;
  b.parts = parts;
  const { v } = pushVersion(a, doc, t("cv.label.text"), null, { kind: `rich:${bid}`, manual: true });
  handlers.save(conv);
  handlers.changed?.(a.aid);
  return v;
}

/** Leaves the rich editor (its last words saved). ``redraw``: the page is drawn again from the new version. */
function leaveEditor(redraw = true) {
  const e = editing;
  if (!e) return;
  editing = null;
  e.ed?.destroy();
  if (redraw && panel && !panel.hidden) render();
}

/** « Modifier » on a section of a document: its parts in the rich editor, in place in the page. */
async function editSection(a, bid) {
  if (editing) leaveEditor(false);
  if (viewingOld(a)) return toast(t("cv.readonly"));
  const doc = current(a);
  const b = doc.blocks.find((x) => x.id === bid);
  const root = panel?.querySelector(".cv-doc");
  if (!b || !root) return;
  let mod;
  try {
    mod = await import("./canvas-editor.js");
  } catch {
    return toast(t("cv.pm.failed"), "error");
  }
  const els = [...root.querySelectorAll(`[data-part^="${bid}:"]`)].filter((x) => x.dataset.part.split(":")[0] === bid);
  const head = root.querySelector(`.cv-sec-head[data-bid="${bid}"]`);
  if (!head) return;
  closePops(); // the section's « ⋯ » tools fold away: the editor's toolbar is the one in use
  for (const x of panel.querySelectorAll(".cv-block-tools.is-more")) x.classList.remove("is-more");
  const host = h("div", { class: "cv-pm-host", "data-bid": bid });
  head.after(host);
  // in the page flow: a new layout (the panel resized, a phone turned) keeps the editor where it is
  const flow = root._layout?.flow;
  if (flow) flow.splice(flow.indexOf(head) + 1, 0, host);
  for (const x of els) x.hidden = true;
  for (const c of root.querySelectorAll(".cv-cols")) if (![...c.children].some((x) => !x.hidden)) c.hidden = true;
  editing = { aid: a.aid, bid, ed: null };
  const byPart = new Map(els.map((x) => [Number(x.dataset.part.split(":")[1]), x]));
  editing.ed = mod.openEditor({
    host,
    parts: b.parts,
    labels: (p) => p.caption || p.title || t(`cv.pm.part.${p.t}`),
    // a picture or a chart as the page draws it (a copy: no control inside it acts while it is edited)
    figure: (pid) => {
      const el = byPart.get(pid)?.cloneNode(true);
      if (!el) return null;
      el.hidden = false;
      el.removeAttribute("data-part");
      for (const x of el.querySelectorAll("button, a, summary, [tabindex], [contenteditable]")) {
        x.setAttribute("tabindex", "-1");
        x.removeAttribute("contenteditable");
      }
      el.setAttribute("inert", "");
      return el;
    },
    save: (parts) => {
      const v = quietCommit(a, bid, parts);
      if (v) announce(t("cv.pm.saved", { n: v.n }));
    },
    ask: (quote) => {
      target = { aid: a.aid, block: bid, quote };
      toast(t("cv.pm.ask.on", { q: quote.length > 60 ? `${quote.slice(0, 58)}…` : quote }), "info", { ms: 5000 });
      handlers.compose?.("");
    },
    close: () => {
      if (editing?.bid === bid) {
        editing = null;
        render();
      }
    },
  });
}

/** A new part for « Insérer » (placeholder text the person writes over: nothing is said for them). */
function newPart(kind) {
  if (kind === "table")
    return {
      t: "table",
      rows: [
        [1, 2, 3].map((n) => t("cv.doc.new.col", { n })),
        ["", "", ""],
        ["", "", ""],
      ],
    };
  if (kind === "heading")
    return { t: "heading", level: 2, text: t("cv.doc.new.heading") };
  return { t: "callout", tone: kind, text: t("cv.doc.new.text") };
}

function docTools(a, doc, b, index) {
  const busy = !!a.draft || !!a.pending;
  const n = doc.blocks.length;
  const imgPart = b.parts.findIndex((p) => p.t === "image");
  const toggle = (pop) => (e) => {
    const openNow = pop.hidden;
    closePops();
    pop.hidden = !openNow;
      if (openNow) fitPop(pop);
    e.currentTarget.setAttribute("aria-expanded", String(openNow));
    if (openNow)
      (pop.querySelector("input") || pop.querySelector("button"))?.focus();
  };
  const item = (ic, label, fn, k) =>
    h(
      "button",
      {
        type: "button",
        role: "menuitem",
        class: "cv-menu-item",
        "data-k": k,
        onclick: () => {
          closePops();
          fn();
        },
      },
      icon(ic),
      h("span", { text: label }),
    );
  const add = (kind) => () =>
    commit((d) => {
      d.blocks.find((x) => x.id === b.id).parts.push(newPart(kind));
    }, t("cv.doc.insert"));
  const insert = h(
    "div",
    { class: "cv-pop cv-menu", role: "menu", hidden: true },
    item(
      "image",
      t("cv.doc.insert.image"),
      () => searchImage(b, -1, { ask: true, append: true }),
      `ins-image-${b.id}`,
    ),
    item(
      "make_sheet",
      t("cv.doc.insert.table"),
      add("table"),
      `ins-table-${b.id}`,
    ),
    item("check", t("cv.doc.insert.key"), add("key"), `ins-key-${b.id}`),
    item("alert", t("cv.doc.insert.warn"), add("warn"), `ins-warn-${b.id}`),
    item("info", t("cv.doc.insert.info"), add("info"), `ins-info-${b.id}`),
    item(
      "edit",
      t("cv.doc.insert.heading"),
      add("heading"),
      `ins-heading-${b.id}`,
    ),
    imgPart >= 0 &&
      item(
        "retry",
        t("cv.image.again"),
        () => searchImage(b, imgPart, { again: true }),
        `img-again-${b.id}`,
      ),
    imgPart >= 0 &&
      item(
        "trash",
        t("cv.image.remove"),
        () =>
          commit((d) => {
            d.blocks.find((x) => x.id === b.id).parts.splice(imgPart, 1);
          }, t("cv.label.image")),
        `img-remove-${b.id}`,
      ),
  );
  const ask = (text) => {
    if (!text) return;
    if (handlers.busy()) return toast(t("cv.ask.busy"), "error");
    closePops();
    target = { aid: a.aid, block: b.id, variants: true };
    handlers.send(text);
  };
  const presets = [
    ["shorter", "Rends cette section plus concise", "Make this section more concise"],
    ["clearer", "Rends cette section plus claire", "Make this section clearer"],
    ["formal", "Rends cette section plus formelle", "Make this section more formal"],
    ["expand", "Développe cette section", "Expand this section"],
  ];
  const rework = h(
    "form",
    {
      class: "cv-pop cv-ask cv-rework",
      hidden: true,
      "aria-label": t("cv.doc.rework.title"),
      onsubmit: (e) => {
        e.preventDefault();
        ask(e.currentTarget.querySelector("input").value.trim());
      },
    },
    h("p", { class: "cv-rework-hint", text: t("cv.doc.rework.hint") }),
    h(
      "div",
      { class: "cv-rework-presets" },
      presets.map(([k, fr, en]) =>
        h("button", {
          type: "button",
          class: "mchip",
          "data-k": `rw-${k}-${b.id}`,
          text: t(`cv.doc.rework.${k}`),
          onclick: () => ask(state.prefs.lang === "en" ? en : fr),
        }),
      ),
    ),
    h("label", {
      class: "sr-only",
      for: `cv-rw-${b.id}`,
      text: t("cv.doc.rework.placeholder"),
    }),
    h(
      "div",
      { class: "cv-rework-row" },
      h("input", {
        id: `cv-rw-${b.id}`,
        type: "text",
        maxlength: "600",
        placeholder: t("cv.doc.rework.placeholder"),
        autocomplete: "off",
      }),
      button("btn-primary btn-small", "send", t("cv.ask.send"), null, {
        type: "submit",
      }),
    ),
  );
  return h(
    "div",
    {
      class: "cv-block-tools cv-doc-tools",
      role: "toolbar",
      "aria-label": t("cv.section.n", { n: index + 1 }),
    },
    blockMore(b),
    button("btn-quiet btn-icon btn-small cv-edit-sec", "edit", t("cv.pm.edit"), () => editSection(a, b.id), {
      disabled: busy || viewingOld(a),
      "data-k": `edit-${b.id}`,
    }),
    button(
      "btn-quiet btn-icon btn-small cv-up",
      "down",
      t("cv.up"),
      () => moveBlock(b.id, -1),
      { disabled: busy || index === 0, "data-k": `up-${b.id}` },
    ),
    button(
      "btn-quiet btn-icon btn-small",
      "down",
      t("cv.down"),
      () => moveBlock(b.id, 1),
      { disabled: busy || index === n - 1, "data-k": `down-${b.id}` },
    ),
    button(
      "btn-quiet btn-icon btn-small",
      "copy",
      t("cv.duplicate"),
      () =>
        commit((d) => {
          const i = d.blocks.findIndex((x) => x.id === b.id);
          d.blocks.splice(i + 1, 0, { ...clone(d.blocks[i]), id: nextId(d) });
        }, t("cv.label.dup")),
      { disabled: busy || n >= 40, "data-k": `dup-${b.id}` },
    ),
    button(
      "btn-quiet btn-icon btn-small",
      "trash",
      t("cv.delete"),
      () =>
        commit((d) => {
          if (d.blocks.length <= 1) return false;
          d.blocks = d.blocks.filter((x) => x.id !== b.id);
        }, t("cv.label.deleted"), { undo: t(deletedKey()) }),
      { disabled: busy || n <= 1, "data-k": `del-${b.id}` },
    ),
    h(
      "span",
      { class: "cv-menu-wrap" },
      button(
        "btn-quiet btn-icon btn-small",
        "plus",
        t("cv.doc.insert"),
        toggle(insert),
        {
          disabled: busy,
          "aria-haspopup": "menu",
          "aria-expanded": "false",
          "data-k": `ins-${b.id}`,
        },
      ),
      insert,
    ),
    h(
      "span",
      { class: "cv-menu-wrap cv-ask-wrap" },
      button(
        "btn-quiet btn-small cv-ask-btn cv-rework-btn",
        "spark",
        t("cv.doc.rework"),
        toggle(rework),
        { disabled: busy, "aria-expanded": "false", "aria-label": t("cv.doc.rework"), "data-k": `ask-${b.id}` },
      ),
      rework,
    ),
  );
}

/** Two variants of a section, side by side (stacked on a phone): pick one (a new version) or keep the current. */
function variantsBox(a, doc, b, pending) {
  const choose = (i) => {
    const blk = pending.blocks[i];
    a.pending = null;
    commit((d) => {
      const j = d.blocks.findIndex((x) => x.id === b.id);
      if (j < 0) return false;
      d.blocks[j] = { ...clone(blk), id: b.id };
    }, t("cv.doc.variant.label", { n: i + 1 }));
    panel?.querySelector(`[data-k="ask-${b.id}"]`)?.focus();
  };
  const marks = new Map(pages.footnotes(doc).map((x) => [x.key, x.n]));
  const preview = (blk) => {
    const fake = { ...blk, id: b.id };
    return h(
      "div",
      { class: "cv-variant-body", inert: "" },
      (fake.parts || []).map((p, k) => {
        if (p.t === "text")
          return h("p", { class: "cv-para" }, pages.withMarks(p.text, marks));
        if (p.t === "callout")
          return h(
            "aside",
            { class: `cv-callout cv-tone-${p.tone === "ok" ? "key" : p.tone || "info"}` },
            h("p", null, pages.withMarks(p.text, marks)),
          );
        const el = p.t === "list" ? textParts(fake, [p])[0] : docPart(doc, fake, p, k);
        if (el) pages.markTextNodes(el, marks);
        return el;
      }),
    );
  };
  return h(
    "div",
    {
      class: "cv-variants",
      role: "group",
      "aria-label": t("cv.doc.variants", { title: b.title || "" }),
    },
    h("p", {
      class: "cv-variants-title",
      text: t("cv.doc.variants", { title: b.title || "" }),
    }),
    h(
      "div",
      { class: "cv-variants-grid" },
      pending.blocks.map((blk, i) =>
        h(
          "div",
          { class: "cv-variant" },
          h("p", {
            class: "cv-variant-n",
            text: t("cv.doc.variant", { n: i + 1 }),
          }),
          blk.title && blk.title !== b.title
            ? h("p", { class: "cv-variant-head", text: blk.title })
            : null,
          preview(blk),
          button(
            "btn-primary btn-small cv-variant-pick",
            "check",
            t("cv.doc.variant.pick", { n: i + 1 }),
            () => choose(i),
            { "data-k": `pick-${i + 1}-${b.id}` },
          ),
        ),
      ),
    ),
    button(
      "btn-quiet btn-small",
      "cross",
      t("cv.doc.variant.keep"),
      () => {
        a.pending = null;
        handlers.save(conv);
        render();
      },
      { "data-k": `keep-${b.id}` },
    ),
  );
}

// — code

const PREVIEW = new Set(["html", "svg", "js", "css", "mermaid", "markdown"]);
const DEVICES = [
  ["mobile", "phone", 390],
  ["tablet", "tablet", 768],
  ["desktop", "monitor", 1280],
];
const SANDBOX = "allow-scripts allow-forms"; // = canvas_web.FRAME_SANDBOX (no same-origin, popups, top navigation)

function codeView(a, doc) {
  const files = cc.filesOf(doc);
  const entry = files[cc.entryIndex(files)];
  const lang = entry?.lang || "text";
  const open = a.draft ? a.draft.code?.open || null : null;
  const entryDone = !!entry && entry.name !== open && !!entry.text.trim();
  if (!view.userTab)
    view.tab =
      PREVIEW.has(lang) && (!a.draft || entryDone || (a.versions.length && WEB_PREVIEW.has(lang))) ? "preview" : "code";
  if (a.draft && open && !view.userFile) {
    view.file = open; // the file being written is followed
    view.followed = true;
  } else if (!a.draft && view.followed && !view.userFile) {
    view.file = entry?.name; // once written, the page itself
    view.followed = false;
  }
  const jump = a.changedCode;
  if (
    jump?.line &&
    !jump.codeShown &&
    !a.draft &&
    view.tab === "code" &&
    files.some((f) => f.name === jump.file)
  )
    view.file = jump.file;
  if (!view.file || !files.some((f) => f.name === view.file))
    view.file = entry?.name || files[0]?.name;
  const tabs = h(
    "div",
    { class: "cv-tabs", role: "tablist", "aria-label": t("cv.kind.code") },
    [
      ["preview", t("cv.tab.preview")],
      ["code", t("cv.tab.code")],
      ["project", t("git.tab")],
    ].map(([id, label]) =>
      h(
        "button",
        {
          type: "button",
          role: "tab",
          id: `cv-tab-${id}`,
          class: "cv-tab",
          "aria-selected": String(view.tab === id),
          "aria-controls": `cv-pane-${id}`,
          tabindex: view.tab === id ? "0" : "-1",
          "data-k": `tab-${id}`,
          disabled: id === "preview" && !PREVIEW.has(lang),
          onclick: () => {
            view.tab = id;
            view.userTab = true;
            render();
            panel.querySelector(`#cv-tab-${id}`)?.focus();
          },
          onkeydown: (e) => {
            if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
            const ids = (PREVIEW.has(lang) ? ["preview"] : []).concat("code", "project");
            const i = ids.indexOf(view.tab);
            view.userTab = true;
            view.tab = ids[(i + (e.key === "ArrowRight" ? 1 : ids.length - 1)) % ids.length];
            render();
            panel.querySelector(`#cv-tab-${view.tab}`)?.focus();
          },
        },
        label,
      ),
    ),
    gitChip(a),
    publishChip(a, () => handlers.headers()),
    view.tab === "preview" && WEB_PREVIEW.has(lang)
      ? deviceBar()
      : h("span", {
          class: "cv-lang",
          text:
            files.length > 1
              ? t("cv.files", { n: files.length })
              : lang.toUpperCase(),
        }),
  );
  const pane =
    view.tab === "project"
      ? projectPane(a)
      : view.tab === "preview"
        ? previewPane(a, doc, lang, files, open)
        : codePane(a, doc, files, open);
  return h(
    "div",
    { class: "cv-body cv-codebody", "data-aid": a.aid, "data-tab": view.tab },
    tabs,
    changeStrip(a),
    pane,
  );
}

const WEB_PREVIEW = new Set(["html", "svg", "js", "css"]);

/** The project behind a page, as the server reads it (codegit_tools.ref_in): ``auto`` when Bird made it by itself. */
function projectRef(a) {
  return { id: a.project.id, head: a.project.head || null, ...(a.project.auto ? { auto: true } : {}) };
}

function gitChip(a) {
  const c = chipOf(a.project);
  if (!c) return null;
  return h(
    "button",
    {
      type: "button",
      class: "cv-gitchip",
      "data-k": "git-chip",
      title: c.subject ? `${c.text} · ${c.subject}` : c.text,
      "aria-label": t("git.chip", { branch: c.branch, sha: c.sha, subject: c.subject || "-" }),
      onclick: () => {
        Object.assign(view, { tab: "project", userTab: true });
        render();
        panel?.querySelector("#cv-tab-project")?.focus();
      },
    },
    icon("branch"),
    h("span", { class: "cv-gitchip-text num", text: c.short }),
  );
}

function projectPane(a) {
  const box = h("div", {
    class: "cv-pane cv-project",
    id: "cv-pane-project",
    role: "tabpanel",
    "aria-labelledby": "cv-tab-project",
  });
  if (git) box.append(git.pane(gitCtx(a)));
  else {
    box.append(h("p", { class: "cg-note", role: "status", text: t("git.loading") }));
    loadGit().then(() => view.aid === a.aid && view.tab === "project" && render());
  }
  return box;
}

function deviceBar() {
  view.device ||= "fit"; // the page at the panel's width; a device button shows it at that device's width
  return h(
    "div",
    { class: "cv-devices", role: "group", "aria-label": t("cv.device") },
    DEVICES.map(([id, ic, w]) =>
      h(
        "button",
        {
          type: "button",
          class: "cv-device",
          "aria-pressed": String(view.device === id),
          "aria-label": t(`cv.device.${id}`, { w }),
          title: t(`cv.device.${id}`, { w }),
          "data-k": `device-${id}`,
          onclick: () => {
            view.device = view.device === id ? "fit" : id;
            render();
            panel.querySelector(`[data-k="device-${id}"]`)?.focus();
            announce(
              view.device === "fit"
                ? t("cv.device.fit")
                : t(`cv.device.${id}`, { w }),
            );
          },
        },
        icon(ic),
      ),
    ),
    button(
      "btn-quiet btn-icon cv-reload",
      "retry",
      t("cv.reload"),
      () => {
        view.stageHtml = null; // the same page, run again from the start
        render();
      },
      { "data-k": "reload" },
    ),
    button("btn-quiet btn-icon cv-full", "expand", t("cv.full"), fullScreen, {
      "data-k": "fullscreen",
    }),
  );
}

function changeStrip(a) {
  const el = h("p", { class: "cv-changes", "data-k": "changes" });
  if (a.draft) return el;
  const v = a.versions[a.cur];
  const prev = a.versions[a.cur - 1];
  const changes = v?.changes || (prev ? cc.diffFiles(prev.doc, v.doc) : null);
  if (!v || !prev || !changes) return el;
  el.append(
    h("strong", { text: t("cv.version.n", { n: v.n }) }),
    ...[changes.length
      ? changes
          .slice(0, 6)
          .map((c) =>
            h(
              "span",
              { class: `cv-change is-${c.status}` },
              h("span", { class: "cv-change-name", text: c.name }),
              h("span", { class: "cv-plus", text: `+${c.plus}` }),
              h("span", { class: "cv-minus", text: `−${c.minus}` }),
            ),
          )
      : h("span", { class: "cv-muted", text: t("cv.changes.none") })].flat(),
  );
  return el;
}

/** A document's version strip: « v3 · Budget +12 −0 · Risques ajoutée » — each section a button that brings it
 * into view. The server's list for a model edit (birds/canvas/docops.diff), diffBlocks for a change made by hand. */
function docChangeStrip(a) {
  const el = h("div", { class: "cv-changes cv-doc-changes", "data-k": "changes", role: "group",
    "aria-label": t("cv.changes.label") });
  if (a.draft) return el;
  const v = a.versions[a.cur];
  const prev = a.versions[a.cur - 1];
  if (!v || !prev) return el;
  const changes = Array.isArray(v.changes) && v.changes.every((c) => "plus" in c) ? v.changes : diffBlocks(prev.doc, v.doc);
  const word = (n) => t(n === 1 ? "cv.changes.word" : "cv.changes.words", { n });
  const renamed =
    (prev.doc.title || "") !== (v.doc.title || "") &&
    h(
      "button",
      {
        type: "button",
        class: "cv-change cv-st-changed",
        "data-k": "change-title",
        onclick: (e) => (e.currentTarget.closest(".cv-body") || panel)?.scrollTo({ top: 0, behavior: smooth() }),
      },
      h("span", { class: "cv-change-what", text: t("cv.cmp.doctitle") }),
      h("span", { class: "cv-change-name", text: v.doc.title || "" }),
    );
  el.append(
    h("strong", { text: t("cv.version.n", { n: v.n }) }),
    renamed || "",
    ...(changes.length || renamed
      ? changes.slice(0, 6).map((c) =>
          h(
            "button",
            {
              type: "button",
              class: `cv-change cv-st-${c.status}`,
              "aria-label": `${c.name} : ${t(`cv.changes.${c.status}`)}, ${word(c.plus)} +, ${word(c.minus)} −`,
              "data-bid": c.id || null,
              onclick: (e) => {
                if (!c.id || c.status === "removed") return;
                // the pages beside this strip (a phone's sheet is its own copy of the panel: never a stale one)
                const root = e.currentTarget.closest(".cv-body") || panel;
                const head = root?.querySelector(`.cv-sec-head[data-bid="${CSS.escape(c.id)}"]`);
                if (!head) return;
                // the pages scroll themselves, under the strip (a phone cut scrollIntoView short: live 10/12/2026)
                const top = head.getBoundingClientRect().top - root.getBoundingClientRect().top + root.scrollTop;
                root.scrollTo({ top: Math.max(0, top - e.currentTarget.parentElement.offsetHeight - 16), behavior: smooth() });
                head?.classList.add("is-changed");
                setTimeout(() => head?.classList.remove("is-changed"), 1500);
              },
            },
            h("span", { class: "cv-change-name", text: c.name }),
            c.status !== "changed"
              ? h("span", { class: `cv-change-what cv-st-${c.status}`, text: t(`cv.changes.${c.status}`) })
              : null,
            c.plus ? h("span", { class: "cv-plus", text: `+${c.plus}` }) : null,
            c.minus ? h("span", { class: "cv-minus", text: `−${c.minus}` }) : null,
          ),
        )
      : [h("span", { class: "cv-muted", text: t("cv.changes.none") })]),
  );
  return el;
}

// — « Afficher les modifications »

const canCompare = (a) => !!a && !a.draft && a.cur > 0 && a.kind !== "sheet" && current(a)?.kind !== "sheet";

// the comparison's word and line diffs (canvas-compare.js), loaded the first time changes are shown
let cmp = null;

async function toggleDiff(on = !view.diff) {
  const a = art(view.aid);
  if (on && !canCompare(a)) return announce(t("cv.cmp.none.first"));
  if (on && !cmp) {
    try {
      cmp = await import("./canvas-compare.js");
    } catch {
      return toast(t("cv.cmp.failed"), "error");
    }
  }
  view.diff = on;
  if (on && view.find) view.find = null; // one view at a time: the comparison is read only
  closePops();
  render();
  announce(t(on ? "cv.cmp.on" : "cv.cmp.off"));
  restorePath(on ? "compare-off" : "compare");
}

/** One text with its changes: kept words as they are, removed ones struck through, added ones underlined (a word
 * processor's « track changes »); the change is said to a screen reader, not only shown in colour. */
function diffText(tag, cls, d) {
  return h(
    tag,
    { class: cls },
    d.map(([op, x]) =>
      op === "=" || !x.trim()
        ? x
        : h(
            op === "+" ? "ins" : "del",
            {},
            h("span", { class: "sr-only", text: `${t(op === "+" ? "cv.cmp.ins" : "cv.cmp.del")} ` }),
            x,
          ),
    ),
  );
}

/** The comparison view: what the version shown changed from the one before, section by section (a document, a
 * deck: word by word) or file by file (code: line by line), with « Revenir à la vN » and « Masquer ». */
function compareView(a) {
  const v = a.versions[a.cur];
  const prev = a.versions[a.cur - 1];
  const kind = v.doc.kind || a.kind;
  const items = [];
  let plus = 0;
  let minus = 0;
  if (kind === "code") {
    for (const f of cmp.compareFiles(cc.filesOf(prev.doc), cc.filesOf(v.doc))) {
      const add = f.lines.filter((r) => r.op === "+").length;
      const del = f.lines.filter((r) => r.op === "-").length;
      plus += add;
      minus += del;
      items.push(
        h(
          "article",
          { class: "cv-cmp-item", "data-file": f.name },
          h(
            "h3",
            { class: "cv-cmp-name" },
            h("span", { class: "cv-cmp-title", text: f.name }),
            h("span", { class: `cv-change-what cv-st-${f.status}`, text: t(`cv.cmp.f.${f.status}`) }),
            add ? h("span", { class: "cv-plus", text: `+${add}` }) : null,
            del ? h("span", { class: "cv-minus", text: `−${del}` }) : null,
          ),
          h(
            "pre",
            { class: "cv-cmp-code", tabindex: "0", "aria-label": t("cv.cmp.file", { name: f.name }) },
            f.lines.map((r) =>
              r.op === "…"
                ? h("span", { class: "cv-cmp-line is-fold", text: t("cv.cmp.fold", { n: r.n }) })
                : h(
                    "span",
                    { class: `cv-cmp-line${r.op === "+" ? " cv-cmp-plus" : r.op === "-" ? " cv-cmp-minus" : ""}` },
                    h("span", { class: "cv-cmp-ln", "aria-hidden": "true", text: String(r.b ?? r.a ?? "") }),
                    h("span", { class: "cv-cmp-sign", "aria-hidden": "true", text: r.op === "=" ? " " : r.op === "+" ? "+" : "−" }),
                    r.op !== "=" ? h("span", { class: "sr-only", text: `${t(r.op === "+" ? "cv.cmp.ins" : "cv.cmp.del")} ` }) : null,
                    h("span", { class: "cv-cmp-text", text: r.text || " " }),
                  ),
            ),
          ),
        ),
      );
    }
  } else {
    for (const c of cmp.compareDocs(prev.doc, v.doc)) {
      const n = cmp.diffCounts(c.body);
      const nt = cmp.diffCounts(c.title);
      plus += n.plus + nt.plus;
      minus += n.minus + nt.minus;
      items.push(
        h(
          "article",
          { class: `cv-cmp-item cv-st-${c.status}`, "data-bid": c.id },
          h(
            "h3",
            { class: "cv-cmp-name" },
            diffText("span", "cv-cmp-title", c.title.length ? c.title : [["=", c.name || ""]]),
            c.id === "title"
              ? h("span", { class: "cv-change-what", text: t("cv.cmp.doctitle") })
              : h("span", { class: `cv-change-what cv-st-${c.status}`, text: t(`cv.changes.${c.status}`) }),
          ),
          c.body.length ? diffText("p", "cv-cmp-body", c.body) : null,
        ),
      );
    }
  }
  const word = (k) => (kind === "code" ? t("cv.cmp.lines", { n: k }) : t(k === 1 ? "cv.changes.word" : "cv.changes.words", { n: k }));
  const summary = items.length
    ? [plus ? `+${word(plus)}` : "", minus ? `−${word(minus)}` : ""].filter(Boolean).join(" · ")
    : "";
  return h(
    "div",
    { class: `cv-body cv-compare cv-kind-${kind}`, "data-k": "compare-view" },
    h(
      "div",
      { class: "cv-cmp-bar", role: "group", "aria-label": t("cv.cmp.title", { n: v.n, p: prev.n }) },
      h(
        "p",
        { class: "cv-cmp-head" },
        h("strong", { text: t("cv.cmp.title", { n: v.n, p: prev.n }) }),
        summary ? h("span", { class: "cv-cmp-sum", text: summary }) : null,
      ),
      h(
        "div",
        { class: "cv-cmp-actions" },
        button("btn-outline btn-small", "retry", t("cv.cmp.restore", { n: prev.n }), () => {
          view.diff = false;
          restoreOld(a, prev);
        }, { "data-k": "compare-restore" }),
        button("btn-quiet btn-small", "eye", t("cv.cmp.hide"), () => toggleDiff(false), {
          "data-k": "compare-off",
          title: tipKeys(t("cv.cmp.hide"), "Mod+Alt+Shift+H"),
          "aria-keyshortcuts": ariaKeys("Mod+Alt+Shift+H", MAC),
        }),
      ),
    ),
    items.length
      ? h("div", { class: "cv-cmp-list" }, items)
      : h("p", { class: "cv-cmp-empty", text: t("cv.cmp.empty", { n: v.n, p: prev.n }) }),
  );
}

function fileTabs(files, open) {
  if (files.length < 2 && !open) return null;
  return h(
    "div",
    { class: "cv-files", role: "group", "aria-label": t("cv.files.label") },
    files.map((f) =>
      h(
        "button",
        {
          type: "button",
          class: `cv-file${f.name === open ? " is-writing" : ""}`,
          "aria-pressed": String(view.file === f.name),
          "data-k": `file-${f.name}`,
          onclick: () => {
            view.file = f.name;
            view.userFile = true;
            render();
            panel
              .querySelector(`[data-k="file-${CSS.escape(f.name)}"]`)
              ?.focus();
          },
        },
        h("span", {
          class: `cv-file-dot lang-${f.lang}`,
          "aria-hidden": "true",
        }),
        h("span", { text: f.name }),
        f.name === open &&
          h("span", { class: "sr-only", text: t("cv.file.writing") }),
        view.drafts?.[f.name] != null &&
          view.drafts[f.name] !== f.text &&
          h("span", {
            class: "cv-file-dirty",
            title: t("cv.code.changed"),
            text: "•",
          }),
      ),
    ),
  );
}

function codePane(a, doc, files, open) {
  const f = files.find((x) => x.name === view.file) || files[0];
  view.drafts ||= {};
  const draft = view.drafts[f.name];
  const value = draft ?? f.text;
  const jump = a.changedCode; // where the newest version added lines (the caret goes there once)
  const key = cc.HL[f.lang] || null;
  const hl = h("pre", { class: "cv-hl", "aria-hidden": "true" });
  const paint = (text) => {
    hl.innerHTML = highlight(text + "\n", key).join("\n"); // escaped by the highlighter, spans only
  };
  paint(value);
  const streaming = !!a.draft && f.name === open;
  const area = h("textarea", {
    class: "cv-code",
    spellcheck: "false",
    autocapitalize: "off",
    autocomplete: "off",
    "aria-label": t("cv.code.label.file", { name: f.name }),
    "aria-description": t("cv.code.tabhint"),
    "data-k": "code",
    readonly: !!a.draft,
    wrap: "off",
  });
  area.value = value;
  const sync = () => {
    hl.scrollTop = area.scrollTop;
    hl.scrollLeft = area.scrollLeft;
  };
  area.addEventListener("scroll", sync);
  if (
    jump?.line &&
    draft == null &&
    !jump.codeShown &&
    !a.draft &&
    view.tab === "code" &&
    jump.file === f.name
  ) {
    jump.codeShown = true;
    requestAnimationFrame(() => {
      const lh = parseFloat(getComputedStyle(area).lineHeight) || 20;
      area.scrollTop = Math.max(0, (jump.line - 4) * lh);
      sync();
      const start = value
        .split("\n")
        .slice(0, jump.line - 1)
        .reduce((n, l) => n + l.length + 1, 0);
      area.setSelectionRange(start, start); // the caret on the first added line, the focus left where it is
      area.dataset.line = String(jump.line);
    });
  }
  const apply = button(
    "btn-primary btn-small",
    "check",
    t("cv.code.apply"),
    () => {
      const text = area.value;
      delete view.drafts[f.name];
      commit((d) => {
        if (cc.filesOf(d).find((x) => x.name === f.name)?.text === text)
          return false;
        cc.setFile(d, f.name, text.slice(0, 60000));
      }, t("cv.label.code"));
    },
    { disabled: true, "data-k": "apply" },
  );
  const note = h("span", { class: "cv-muted", "aria-live": "polite" });
  const dirty = (text) => {
    apply.disabled = text === f.text;
    note.textContent = text === f.text ? "" : t("cv.code.changed");
  };
  area.addEventListener("input", () => {
    view.drafts[f.name] = area.value;
    paint(area.value);
    sync();
    dirty(area.value);
    const chip = panel.querySelector(`[data-k="file-${CSS.escape(f.name)}"]`);
    const mark = chip?.querySelector(".cv-file-dirty");
    if (chip && area.value !== f.text && !mark)
      chip.append(h("span", { class: "cv-file-dirty", title: t("cv.code.changed"), text: "•" }));
    else if (mark && area.value === f.text) mark.remove();
  });
  // Tab indents, as in a code editor; Escape releases it (the next Tab leaves the field), as in most editors
  let tabFree = false;
  area.addEventListener("focus", () => (tabFree = false));
  area.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      e.preventDefault();
      tabFree = true;
      announce(t("cv.code.tabfree"));
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && !apply.disabled) {
      e.preventDefault();
      apply.click();
      return;
    }
    if (e.key !== "Tab") tabFree = false;
    if (
      !tabFree &&
      e.key === "Tab" &&
      !e.shiftKey &&
      !e.ctrlKey &&
      !e.altKey &&
      !e.metaKey
    ) {
      e.preventDefault();
      area.setRangeText("  ", area.selectionStart, area.selectionEnd, "end");
      area.dispatchEvent(new Event("input"));
    }
  });
  dirty(value);
  const copy = button(
    "btn-quiet btn-small",
    "copy",
    t("cv.copy.file"),
    () => copyText(area.value, t("cv.copied.file", { name: f.name })),
    { "data-k": "copy-file" },
  );
  const check = ["python", "json"].includes(f.lang)
    ? h("p", { class: "cv-check", role: "status" })
    : null;
  if (check && !a.draft) runCheck(f.lang, f.text, check);
  const editor = h(
    "div",
    { class: `cv-editor${streaming ? " is-streaming" : ""}` },
    hl,
    area,
  );
  if (streaming)
    requestAnimationFrame(() => {
      area.scrollTop = area.scrollHeight; // follow the file as it is written
      sync();
    });
  return h(
    "div",
    {
      class: "cv-pane",
      id: "cv-pane-code",
      role: "tabpanel",
      "aria-labelledby": "cv-tab-code",
    },
    fileTabs(files, open),
    editor,
    h("div", { class: "cv-code-bar" }, apply, note, copy),
    check,
    !PREVIEW.has(f.lang) &&
      !WEB_PREVIEW.has(f.lang) &&
      h("p", { class: "cv-muted", text: t("cv.noexec") }),
  );
}

async function runCheck(lang, code, out) {
  try {
    const r = await fetch("/api/canvas/check", {
      method: "POST",
      headers: { ...handlers.headers(), "Content-Type": "application/json" },
      body: JSON.stringify({ lang, code: code.slice(0, 60000) }),
    });
    const v = await r.json();
    if (v.ok) {
      out.textContent = t("cv.check.ok");
      out.className = "cv-check is-ok";
    } else if (v.kind === "error") {
      out.replaceChildren(
        h("span", { text: t("cv.check.bad", { line: v.line, msg: v.msg }) }),
        button(
          "btn-outline btn-small",
          "spark",
          t("cv.fix"),
          () => handlers.send(t("cv.check.fix", { line: v.line, msg: v.msg })),
          { "data-k": "fix-check" },
        ),
      );
      out.className = "cv-check is-bad";
    }
  } catch {
    /* offline: no verdict */
  }
}

function previewPane(a, doc, lang, files, open) {
  const pane = h("div", {
    class: "cv-pane cv-preview",
    id: "cv-pane-preview",
    role: "tabpanel",
    "aria-labelledby": "cv-tab-preview",
  });
  if (recovering.has(doc)) {
    // Starting the frame too early logs a spurious missing-file warning for every photo.
    pane.append(h("p", { class: "cv-muted", role: "status", text: t("git.loading") }));
    return pane;
  }
  const entry = files[cc.entryIndex(files)];
  const code = entry?.text || "";
  if (lang === "mermaid") {
    const svg = flowSvg(parseFlow(code), { title: doc.title });
    pane.append(
      svg
        ? h("div", { class: "cv-flow" }, svg)
        : h(
            "div",
            { class: "cv-flow-bad" },
            h("p", { text: t("cv.flow.bad") }),
            button(
              "btn-outline btn-small",
              "spark",
              t("cv.fix"),
              () => handlers.send(t("cv.flow.fix")),
              { "data-k": "fix-flow" },
            ),
          ),
    );
    return pane;
  }
  if (lang === "markdown") {
    const md = h("div", { class: "cv-page cv-md-preview" });
    md.innerHTML = renderMarkdown(code);
    pane.append(md);
    return pane;
  }
  // Keep the last complete page visible while its replacement is streaming.
  const done = a.draft && !a.draftWhole ? a.versions[a.cur]?.doc || null : doc;
  const reads = previewResources(view, a.draft ? null : done, files);
  const b = done?.kind === "code" || done?.code
    ? cc.bundle(done, {
        assets: new Map([...codeAssets(done, a.aid), ...reads.images]),
        page: view.page?.aid === a.aid ? view.page.name : null, // a page of the site a link led to
        missing: (name) => t("cv.missing", { name }),
        notes: {
          external: (lib, kind) => t(kind === "script" ? "cv.ext.script" : "cv.ext.style", { lib }),
          shadow: (handler, name, owner) =>
            t("cv.shadow", { handler, name, owner: t(`cv.shadow.${owner}`) }),
          notHtml: (name) => t("cv.nothtml", { name }),
        },
      })
    : { previewable: false, html: "" };
  view.pending = {
    html: b.previewable ? b.html : "",
    snapshots: reads.payload,
    files,
    writing: a.draft ? open || entry?.name || "" : "",
    building: !!a.draft,
    vendor: b.vendor || [], // three.js files the page imports: Bird's own copies (canvas-vendor.js)
    vendorGlobal: !!b.vendorGlobal,
  };
  pane.append(
    h("div", { class: "cv-stage-slot" }),
    // Show one offline warning. DOM append would print a literal false.
    b.external?.length > 0
      ? h("p", {
          class: "cv-offline",
          role: "note",
          "data-k": "offline-note",
          text: t("cv.ext.note", {
            libs: b.external.map((x) => x.name).join(", "),
            n: b.external.length,
          }),
        })
      : "",
    h("p", {
      class: "cv-muted cv-sandbox",
      text: reads.payload.length
        ? (state.prefs.lang === "en" ? "Isolated preview with your selected public data. No direct internet access."
          : "Aperçu isolé avec les données publiques choisies. Aucun accès direct à Internet.")
        : t("cv.sandbox"),
      "data-k": "sandbox-note",
    }),
    resourcePicker(reads, {
      h, en: state.prefs.lang === "en", headers: () => handlers.headers(),
      active: () => view.webReads === reads.ctx && view.aid === a.aid && !a.draft && current(a) === done,
      redraw: (index) => {
        view.stageHtml = null;
        render();
        panel.querySelector(`[data-k="resource-${index}"]`)?.focus({ preventScroll: true });
      },
    }),
    consoleBox(),
  );
  return pane;
}

/** The stage: a frame scaled to the chosen device width, kept across redraws (moving an iframe reloads it). */
function stage() {
  if (!view.stage) {
    view.stage = h(
      "div",
      { class: "cv-stage" },
      h("div", { class: "cv-viewport" }),
      h("div", { class: "cv-stage-empty", hidden: true }),
    );
    view.frames = new Map();
    view.stageHtml = null;
    try {
      view.resize = new ResizeObserver(() => fitStage());
      view.resize.observe(view.stage);
    } catch {
      /* old browser: the frame keeps its size */
    }
  }
  return view.stage;
}

function syncStage() {
  const st = stage();
  const p = view.pending || { html: "" };
  st.dataset.device = view.device || "fit";
  const veil = st.querySelector(".cv-coding");
  if (!p.building) veil?.remove();
  else if (!veil) st.append(h("div", { class:"cv-coding", "aria-hidden":"true" },
    h("span", null, icon("code"), t("cv.build.title"))));
  const empty = st.querySelector(".cv-stage-empty");
  empty.hidden = !!p.html;
  if (!p.html) {
    empty.classList.toggle("is-building", !!p.building);
    empty.replaceChildren(
      ...(p.building
        ? [
            h(
              "div",
              { class: "cv-build", "aria-hidden": "true" },
              h("span", { class: "cv-build-mark", text: "</>" }),
              h(
                "span",
                { class: "cv-build-lines" },
                h("i"),
                h("i"),
                h("i"),
                h("i"),
              ),
            ),
            h("strong", { class: "cv-build-title", text: t("cv.build.title") }),
            h("span", {
              class: "cv-build-sub",
              role: "status",
              text: p.writing ? t("cv.writing.file", { name: p.writing }) : t("cv.build.sub"),
            }),
          ]
        : [
            h("span", { class: "cv-build-dot", "aria-hidden": "true" }),
            h("span", { text: t("cv.preview.none") }),
          ]),
    );
  }
  if (p.html && p.html !== view.stageHtml) {
    // the new page loads behind the shown one, which is removed once the new one is ready: no blank flash
    view.stageHtml = p.html;
    view.bundleFiles = p.files;
    const frame = h("iframe", {
      class: "cv-frame cv-loading",
      src: "/canvas/frame",
      sandbox: SANDBOX,
      referrerpolicy: "no-referrer",
      title: t("cv.preview.title", {
        title: current(art(view.aid))?.title || "",
      }),
      loading: "eager",
    });
    st.querySelector(".cv-viewport").append(frame);
    view.frames.set(frame, {
      html: p.html,
      snapshots: p.snapshots,
      focus: takeFocus(art(view.aid)),
      vendor: p.vendor,
      vendorGlobal: p.vendorGlobal,
    });
    window.setTimeout(() => frame.isConnected && shown(frame), 2500); // a page that never says it is loaded
  }
  fitStage();
}

function takeFocus(a) {
  const c = a?.changedCode;
  if (!c?.anchor || c.frameShown || a.draft || a.cur !== a.versions.length - 1)
    return null;
  c.frameShown = true;
  return c.anchor;
}

function shown(frame) {
  if (!frame.classList.contains("cv-loading")) return;
  frame.classList.remove("cv-loading");
  // Remove only older frames after the fade. A newer revision may already be loading.
  const all = [...view.frames.keys()];
  const old = all.slice(0, all.indexOf(frame));
  window.setTimeout(() => {
    for (const f of old) {
      view.frames.delete(f);
      f.remove();
    }
  }, 220);
}

function fitStage() {
  const st = view.stage;
  if (!st?.isConnected) return;
  const vp = st.querySelector(".cv-viewport");
  const W = st.clientWidth;
  const H = st.clientHeight;
  if (!W || !H) return;
  const want = DEVICES.find(([id]) => id === view.device)?.[2] || W;
  const width = view.device === "desktop" ? Math.max(W, want) : want;
  const scale = Math.min(1, W / width);
  const veil = st.querySelector(".cv-coding");
  if (veil) veil.style.inlineSize = Math.min(W, width) + "px";
  vp.style.inlineSize = `${width}px`;
  vp.style.blockSize = `${Math.round(H / scale)}px`;
  vp.style.transform = scale < 1 ? `scale(${scale})` : "";
  st.dataset.scale = scale < 1 ? String(Math.round(scale * 100)) : "";
  st.setAttribute(
    "aria-label",
    t("cv.stage", { w: width, pct: Math.round(scale * 100) }),
  );
}

function consoleBox() {
  const list = (view.console || []).slice(-40);
  const errs = list.filter((m) => m.level === "error");
  const err = errs[0];
  return h(
    "details",
    {
      class: "cv-console",
      open: !!err || !!view.consoleOpen,
      "data-k": "console",
      ontoggle: (e) => (view.consoleOpen = e.currentTarget.open),
    },
    h(
      "summary",
      null,
      h("span", { text: t("cv.console") }),
      errs.length
        ? h("span", {
            class: "cv-badge is-error",
            text: t("cv.console.errors", { n: errs.length }),
          })
        : list.length
          ? h("span", { class: "cv-badge", text: String(list.length) })
          : null,
    ),
    list.length
      ? h(
          "ul",
          { role: "log", "aria-label": t("cv.console") },
          list.map((m) =>
            h(
              "li",
              { class: `is-${m.level}` },
              m.file &&
                h(
                  "button",
                  {
                    type: "button",
                    class: "cv-where",
                    title: t("cv.console.goto"),
                    onclick: () => gotoLine(m.file, m.line),
                  },
                  `${m.file}:${m.line}`,
                ),
              h("span", { text: m.text }),
            ),
          ),
        )
      : h("p", { class: "cv-muted", text: t("cv.console.empty") }),
    h(
      "div",
      { class: "cv-console-bar" },
      err &&
        button(
          "btn-primary btn-small",
          "spark",
          t("cv.fix"),
          () => {
            const text = err.text.replace(/[«»"]/g, "'").slice(0, 300);
            handlers.send(
              err.file
                ? t("cv.fix.msg.at", { file: err.file, line: err.line, err: text })
                : t("cv.fix.msg", { err: text }),
            );
          },
          { "data-k": "fix-console" },
        ),
      list.length > 0 &&
        button(
          "btn-quiet btn-small",
          "trash",
          t("cv.console.clear"),
          () => {
            view.console = [];
            redrawConsole();
          },
          { "data-k": "console-clear" },
        ),
    ),
  );
}

function redrawConsole() {
  const box = panel?.querySelector(".cv-console");
  if (box) box.replaceWith(consoleBox());
}

function gotoLine(file, line) {
  view.tab = "code";
  view.userTab = true;
  view.file = file;
  view.userFile = true;
  render();
  const area = panel.querySelector(".cv-code");
  if (!area) return;
  const lines = area.value.split("\n");
  const n = Math.max(1, Math.min(lines.length, line || 1));
  const start = lines.slice(0, n - 1).reduce((s, l) => s + l.length + 1, 0);
  area.focus();
  area.setSelectionRange(start, start + lines[n - 1].length);
  const lh = parseFloat(getComputedStyle(area).lineHeight) || 20;
  area.scrollTop = Math.max(0, (n - 4) * lh);
}

// three.js files fetched from Bird once per session (vendor/three/, canvas-vendor.js): spec -> text
const vendorCache = new Map();
async function vendorTexts(specs, global) {
  const want = [...(specs || []), ...(global ? [GLOBAL_SPEC] : [])];
  const out = {};
  await Promise.all(
    want.map(async (spec) => {
      const file = spec === "LICENSE" ? spec : THREE_FILES[spec]?.[0];
      if (!file) return;
      if (!vendorCache.has(spec))
        vendorCache.set(
          spec,
          fetch(VENDOR_BASE + file)
            .then((r) => (r.ok ? r.text() : null))
            .catch(() => null),
        );
      const text = await vendorCache.get(spec);
      if (text == null) vendorCache.delete(spec); // a failed fetch is tried again next time
      else out[spec] = text;
    }),
  );
  return out;
}

async function sendRender(frame, win, meta) {
  const libs =
    meta.vendor?.length || meta.vendorGlobal
      ? await vendorTexts(meta.vendor, meta.vendorGlobal)
      : null;
  // Switching tabs or versions can detach an iframe while its libraries load.
  if (!frame.isConnected || frame.contentWindow !== win || view.frames?.get(frame) !== meta) return;
  win.postMessage(
    { bird: "render", html: meta.html, focus: meta.focus || null, libs, snapshots: meta.snapshots },
    "*",
  );
}

function fullScreen() {
  const st = view.stage;
  if (!st) return;
  if (document.fullscreenElement) document.exitFullscreen?.().catch(() => {});
  else st.requestFullscreen?.().catch(() => toast(t("cv.full.blocked")));
}

function onFrameMessage(e) {
  if (!e.source) return;
  const frame =
    view.frames &&
    [...view.frames.keys()].find((f) => f.contentWindow === e.source);
  // only our own frames (the sandboxed preview has the opaque origin "null"); anything else is ignored
  if (!frame || !e.data || typeof e.data !== "object" || e.origin !== "null")
    return;
  if (e.data.bird === "frame") {
    const meta = view.frames.get(frame);
    if (!meta || meta.sent) return; // the page asking again: it gets nothing more
    meta.sent = true;
    if (frame.classList.contains("cv-loading")) view.console = [];
    sendRender(frame, e.source, meta);
  } else if (e.data.bird === "console") {
    if (e.data.level === "ready") {
      shown(frame);
      return;
    }
    const link = e.data.level === "info" && /^link: /.test(String(e.data.text || ""));
    const held = link && frame === [...view.frames.keys()].at(-1) ? art(view.aid) : null;
    const target = held ? cc.linkedPage(current(held), String(e.data.text).slice(6, 300),
      view.page?.aid === held.aid ? view.page.name : null) : null;
    if (target) {
      view.page = { aid: held.aid, name: target };
      render();
      return;
    }
    if (frame === [...view.frames.keys()].at(-1)) {
      const where = cc.whereIs(String(e.data.text || "").slice(0, 600));
      const known =
        where.file &&
        (view.bundleFiles || []).some((f) => f.name === where.file);
      view.console.push({
        level: ["error", "warn", "log", "info"].includes(e.data.level)
          ? e.data.level
          : "log",
        text: where.text,
        file: known ? where.file : null,
        line: known ? where.line : null,
      });
      if (view.console.length > 200)
        view.console.splice(0, view.console.length - 200);
      redrawConsole();
    }
  }
}

// — the mini-sheet

function sheetView(a, doc) {
  const sh = doc.sheet || { columns: [], rows: [] };
  const values = sheet.compute(sh.rows);
  const sel = view.sel || { r0: 0, c0: 0, r1: 0, c1: 0, r: 0, c: 0 };
  view.sel = sel;
  const inSel = (r, c) =>
    r >= Math.min(sel.r0, sel.r1) &&
    r <= Math.max(sel.r0, sel.r1) &&
    c >= Math.min(sel.c0, sel.c1) &&
    c <= Math.max(sel.c0, sel.c1);
  const norm = () => ({
    r0: Math.min(sel.r0, sel.r1),
    r1: Math.max(sel.r0, sel.r1),
    c0: Math.min(sel.c0, sel.c1),
    c1: Math.max(sel.c0, sel.c1),
  });
  const ref = sheet.cellName(sel.r, sel.c);
  const bar = h("input", {
    class: "cv-fx",
    type: "text",
    "aria-label": t("cv.sheet.formula"),
    "data-k": "fx",
    value: sh.rows[sel.r]?.[sel.c] ?? "",
    placeholder: t("cv.sheet.help"),
    readonly: !!a.draft,
  });
  const setCell = (r, c, value) =>
    commit((d) => {
      const rows = d.sheet.rows;
      while (rows.length <= r) rows.push(d.sheet.columns.map(() => ""));
      if ((rows[r][c] ?? "") === value) return false;
      rows[r][c] = value.slice(0, 1000);
    }, t("cv.label.sheet"), { kind: `cell:${r}:${c}` });
  bar.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      setCell(sel.r, sel.c, bar.value);
      move(1, 0);
    } else if (e.key === "Escape") {
      bar.value = sh.rows[sel.r]?.[sel.c] ?? "";
      panel.querySelector(".cv-grid")?.focus();
    }
  });
  const move = (dr, dc, extend = false) => {
    const r = Math.max(0, Math.min(sh.rows.length - 1, sel.r + dr));
    const c = Math.max(0, Math.min(sh.columns.length - 1, sel.c + dc));
    view.sel = extend
      ? { ...sel, r1: r, c1: c, r, c }
      : { r0: r, c0: c, r1: r, c1: c, r, c };
    render();
    panel.querySelector(".cv-grid")?.focus({ preventScroll: true });
    panel
      .querySelector(".cv-grid td.is-cur")
      ?.scrollIntoView({ block: "nearest", inline: "nearest" });
  };
  const grid = h(
    "table",
    {
      // a few columns fit the panel (no key column cut off at the right: audit 03/12/2026); more scroll
      class: `cv-grid${sh.columns.length <= 5 ? " is-fit" : ""}`,
      tabindex: "0",
      role: "grid",
      "aria-label": doc.title || t("cv.kind.sheet"),
      "aria-rowcount": String(sh.rows.length + 1),
      "aria-colcount": String(sh.columns.length),
      "data-k": "grid",
      "aria-activedescendant": `cv-c-${sel.r}-${sel.c}`,
      onkeydown: (e) => {
        const keys = {
          ArrowUp: [-1, 0],
          ArrowDown: [1, 0],
          ArrowLeft: [0, -1],
          ArrowRight: [0, 1],
        };
        if (keys[e.key]) {
          e.preventDefault();
          move(...keys[e.key], e.shiftKey);
        } else if (e.key === "Enter" || e.key === "F2") {
          e.preventDefault();
          panel.querySelector(".cv-fx")?.focus();
        } else if (e.key === "Delete" || e.key === "Backspace") {
          e.preventDefault();
          setCell(sel.r, sel.c, "");
        } else if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !a.draft) {
          const fx = panel.querySelector(".cv-fx");
          fx.value = "";
          fx.focus();
        }
      },
    },
    h(
      "thead",
      null,
      h(
        "tr",
        null,
        h("th", { class: "cv-corner", "aria-hidden": "true" }),
        sh.columns.map((c, j) =>
          h(
            "th",
            {
              scope: "col",
              "aria-sort":
                view.sort?.c === j
                  ? view.sort.dir > 0
                    ? "ascending"
                    : "descending"
                  : null,
            },
            h("span", { class: "cv-colletter", text: sheet.colName(j) }),
            editable("span", "cv-colname", c, `col:${j}`),
          ),
        ),
      ),
    ),
    h(
      "tbody",
      null,
      sh.rows.map((row, r) =>
        h(
          "tr",
          null,
          h("th", { scope: "row", class: "cv-rownum", text: String(r + 1) }),
          row.map((raw, c) => {
            const v = values[r]?.[c];
            const shown = typeof v === "number" ? fmtNum(v) : String(v ?? "");
            return h("td", {
              id: `cv-c-${r}-${c}`,
              role: "gridcell",
              class: [
                typeof v === "number" ? "is-num" : "",
                sheet.isError(v) ? "is-err" : "",
                String(raw).startsWith("=") ? "is-fx" : "",
                inSel(r, c) ? "is-sel" : "",
                r === sel.r && c === sel.c ? "is-cur" : "",
              ]
                .filter(Boolean)
                .join(" "),
              "aria-selected": String(inSel(r, c)),
              title: String(raw).startsWith("=") ? String(raw) : null,
              onmousedown: (e) => {
                e.preventDefault();
                view.sel = e.shiftKey
                  ? { ...sel, r1: r, c1: c, r, c }
                  : { r0: r, c0: c, r1: r, c1: c, r, c };
                render();
                panel.querySelector(".cv-grid")?.focus({ preventScroll: true });
              },
              ondblclick: () => panel.querySelector(".cv-fx")?.focus(),
              text: shown,
            });
          }),
        ),
      ),
    ),
  );
  // header names are edited in place (path "col:j")
  grid.querySelectorAll(".cv-colname").forEach((el) => {
    el.addEventListener("keydown", (e) => e.stopPropagation());
  });
  const tools = h(
    "div",
    {
      class: "cv-sheet-tools",
      role: "toolbar",
      "aria-label": t("cv.kind.sheet"),
    },
    h("span", {
      class: "cv-ref",
      text: ref,
      "aria-label": t("cv.sheet.cell", { ref }),
    }),
    bar,
    // a narrow panel: the formula bar keeps the row, the other tools wait behind « ⋯ » (canvas.css cvpanel)
    button(
      "btn-quiet btn-icon btn-small cv-sheet-morebtn",
      "more",
      t("cv.sheet.more"),
      (e) => {
        const row = e.currentTarget.closest(".cv-sheet-tools");
        sheetMoreSet(row, !row.classList.contains("is-open"));
      },
      { "aria-expanded": "false", "aria-controls": "cv-sheet-extra", "data-k": "sheet-more" },
    ),
    // « Plein écran » ⇄ « Afficher à côté du chat » (a laptop: the phone sheet is full screen already)
    button(
      "btn-quiet btn-icon btn-small cv-sheet-full",
      sheetFull ? "split" : "expand",
      t(sheetFull ? "cv.sheet.dock" : "cv.sheet.full"),
      () => setSheetFull(!sheetFull),
      { "aria-pressed": String(sheetFull), "data-k": "sheet-full" },
    ),
    h(
      "div",
      {
        class: "cv-sheet-extra",
        id: "cv-sheet-extra",
        // the popover closes once one of its actions is used
        onclick: (e) => {
          const row = e.currentTarget.closest(".cv-sheet-tools");
          if (row?.classList.contains("is-open") && e.target.closest?.("button")) sheetMoreSet(row, false);
        },
      },
    button(
      "btn-quiet btn-icon btn-small cv-up",
      "down",
      t("cv.sheet.sort.asc"),
      () => sortBy(sel.c, 1),
      { disabled: !!a.draft, "data-k": "sort-asc" },
    ),
    button(
      "btn-quiet btn-icon btn-small",
      "down",
      t("cv.sheet.sort.desc"),
      () => sortBy(sel.c, -1),
      { disabled: !!a.draft, "data-k": "sort-desc" },
    ),
    button(
      "btn-outline btn-small",
      "make_chart",
      t("cv.sheet.chart"),
      () => {
        const spec = sheet.chartFrom(
          sh.columns,
          values,
          norm(),
          doc.title || "",
        );
        if (!spec) return toast(t("cv.sheet.chart.none"), "error");
        view.chart = spec;
        render();
      },
      { "data-k": "chart" },
    ),
    button(
      "btn-outline btn-small",
      "spark",
      t("cv.ask"),
      () => {
        const table = sheet.selectionMarkdown(sh.columns, values, norm());
        handlers.compose?.(
          t("cv.sheet.ask", { title: doc.title || "", table }),
        );
      },
      { "data-k": "ask-sheet" },
    ),
    // « + Ligne », « + Colonne »: visible words, inside their accessible names (« Ajouter une ligne », WCAG 2.5.3)
    button(
      "btn-quiet btn-small cv-sheet-add",
      "plus",
      t("cv.sheet.row"),
      () =>
        commit((d) => {
          if (d.sheet.rows.length >= sheet.MAX_ROWS) return false;
          d.sheet.rows.push(d.sheet.columns.map(() => ""));
        }, t("cv.label.sheet")),
      {
        disabled: !!a.draft,
        "aria-label": t("cv.sheet.addrow"),
        title: t("cv.sheet.addrow"),
        "data-k": "addrow",
      },
    ),
    button(
      "btn-quiet btn-small cv-sheet-add",
      "plus",
      t("cv.sheet.col"),
      () =>
        commit((d) => {
          if (d.sheet.columns.length >= sheet.MAX_COLS) return false;
          d.sheet.columns.push(sheet.colName(d.sheet.columns.length));
          d.sheet.rows.forEach((r) => r.push(""));
        }, t("cv.label.sheet")),
      {
        disabled: !!a.draft,
        "aria-label": t("cv.sheet.addcol"),
        title: t("cv.sheet.addcol"),
        "data-k": "addcol",
      },
    ),
    ),
  );
  const chart = view.chart
    ? renderChart(view.chart, { lang: state.prefs.lang === "en" ? "en" : "fr" })
    : null;
  return h(
    "div",
    { class: "cv-body cv-sheetbody" },
    tools,
    h("div", { class: "cv-grid-wrap" }, grid),
    chart && h("div", { class: "cv-sheet-chart" }, chart),
  );
}

function sortBy(col, dir) {
  commit((d) => {
    const values = sheet.compute(d.sheet.rows);
    d.sheet.rows = sheet.sortRows(d.sheet.rows, values, col, dir);
  }, t("cv.label.sheet"));
  view.sort = { c: col, dir };
  if (
    art(view.aid) &&
    current(art(view.aid)).sheet.rows.some((r) =>
      r.some((x) => String(x).startsWith("=")),
    )
  )
    toast(t("cv.sheet.sorted"));
}

const fmtNum = (v) =>
  new Intl.NumberFormat(state.prefs.lang === "en" ? "en-GB" : "fr-FR", {
    maximumFractionDigits: 6,
  }).format(v);

// — print (PDF)

function printDoc(doc, a = art(view.aid)) {
  const kind = doc.kind;
  const old = document.getElementById("cv-print");
  old?.remove();
  const box = withTokens(
    h(
      "div",
      {
        id: "cv-print",
        class: `cv-print cv-print-${kind} cvt-${doc.theme || "corporate"}`,
      },
      ((citeSources = doc.sources || []), kind === "deck")
        ? deckView({ ...a, draft: null }, doc)
        : pages.docView({ ...a, draft: null, pending: null }, doc, docApi),
    ),
    doc,
  );
  box.querySelectorAll(".cv-block-tools").forEach((x) => x.remove());
  box
    .querySelectorAll("[tabindex]")
    .forEach((x) => x.removeAttribute("tabindex"));
  document.body.append(box);
  if (kind !== "deck") {
    // the pages are laid out at their paper width (210 mm), as in the preview: the same breaks, page numbers and
    // table of contents on paper (finish() measures pages: a box that is not displayed has none)
    box.classList.add("is-measuring");
    const paper = box.querySelector(".cv-doc");
    if (paper) pages.paginate(paper);
    box.classList.remove("is-measuring");
  }
  document.documentElement.classList.add("cv-printing");
  const done = () => {
    document.documentElement.classList.remove("cv-printing");
    box.remove();
    window.removeEventListener("afterprint", done);
  };
  window.addEventListener("afterprint", done);
  window.setTimeout(() => window.print(), 50);
}

// the citation pieces, for tests/js/canvas-cite.test.mjs (pure DOM builders: no state but the chips' sources)
export const citeParts = {
  citeChip,
  citeTipPlace,
  showCiteTip,
  hideCiteTip,
  slideSource,
  sourcesSlide,
  creditBox,
  blockTools,
  editable,
  OWN_CONTROLS,
  setSources: (s) => {
    citeSources = s || [];
  },
};
