// The rich editor of a document's section (Word-like): ProseMirror (vendored, MIT: vendor/prosemirror/LICENSE) over
// the section's parts, in its A4 page, with Bird's own toolbar. Bold, italic, underline, code, links; text, heading
// and sub-heading; bullet and numbered lists (Tab: a sub-item); tables (rows, columns, merge, split); undo and redo;
// a paste from Word or a web page cleaned to the document's own blocks. Every pause in the typing is saved as a
// version (one per section and 30 s of typing, canvas-history.js), the history shared with the model's edits; the
// selection can be sent to Bird (« Demander à Bird » on these words). Loaded on first use only.
//
// Security: text reaches the page through ProseMirror's DOM serializer (text nodes, the schema's own tags); a pasted
// page's HTML is parsed by the schema (anything else dropped), a link is http(s) or mailto only.
import {
  EditorState,
  EditorView,
  TextSelection,
  history,
  undo,
  redo,
  undoDepth,
  redoDepth,
  keymap,
  baseKeymap,
  toggleMark,
  setBlockType,
  lift,
  chainCommands,
  exitCode,
  wrapInList,
  splitListItem,
  tableEditing,
  goToNextCell,
  addRowAfter,
  addColumnAfter,
  deleteRow,
  deleteColumn,
  mergeCells,
  splitCell,
  deleteTable,
  isInTable,
  gapCursor,
  dropCursor,
} from "./vendor/prosemirror/prosemirror.min.js";
import { docToParts, partsToDoc, schema } from "./canvas-pmdoc.js";
import { announce, h, state as appState, t } from "./core.js";
import { ariaKeys, isMac, withKeys } from "./canvas-shortcuts.js";

const KEY_OPTS = { mac: isMac(), get lang() { return appState.prefs?.lang; } };

const SAVE_MS = 1200;
const S = schema.nodes;
const M = schema.marks;

// the toolbar's own drawings (20 × 20, stroke = currentColor, as core.js's icons)
const SVG = {
  bold: '<path d="M6 4h5a3 3 0 0 1 0 6H6zM6 10h6a3 3 0 0 1 0 6H6z"/>',
  italic: '<path d="M12 4H8.500M11.500 16H8M11 4 9 16"/>',
  underline: '<path d="M6 4v5a4 4 0 0 0 8 0V4M5 17h10"/>',
  code: '<path d="m7.500 6-4 4 4 4M12.500 6l4 4-4 4"/>',
  link: '<path d="M8.500 11.500a3 3 0 0 0 4.200 0l2.500-2.500a3 3 0 0 0-4.200-4.200l-.800.800M11.500 8.500a3 3 0 0 0-4.200 0L4.800 11a3 3 0 0 0 4.200 4.200l.800-.800"/>',
  ul: '<circle cx="4.500" cy="6" r="1"/><circle cx="4.500" cy="10" r="1"/><circle cx="4.500" cy="14" r="1"/><path d="M8 6h8M8 10h8M8 14h8"/>',
  ol: '<path d="M3.500 4.500h1.500v4M3.500 8.500h3M3.500 12h2.500l-2.500 3.500h2.500M9 6h7M9 10h7M9 14h7"/>',
  callout: '<rect x="3.500" y="4.500" width="13" height="11" rx="2"/><path d="M7 8.500h6M7 11.500h4"/>',
  table: '<rect x="3.500" y="4.500" width="13" height="11" rx="1.500"/><path d="M3.500 8.500h13M8.500 4.500v11M12.500 4.500v11"/>',
  rowAdd: '<rect x="3.500" y="4" width="13" height="6" rx="1"/><path d="M10 12.500v5M7.500 15h5"/>',
  colAdd: '<rect x="4" y="3.500" width="6" height="13" rx="1"/><path d="M12.500 10h5M15 7.500v5"/>',
  rowDel: '<rect x="3.500" y="4" width="13" height="6" rx="1"/><path d="M7.500 15h5"/>',
  colDel: '<rect x="4" y="3.500" width="6" height="13" rx="1"/><path d="M12.500 10h5"/>',
  merge: '<rect x="3.500" y="5.500" width="13" height="9" rx="1.500"/><path d="M6.500 10h7M11.500 8l2 2-2 2M8.500 8l-2 2 2 2"/>',
  split: '<rect x="3.500" y="5.500" width="13" height="9" rx="1.500"/><path d="M10 5.500v9"/>',
  undo: '<path d="M7.500 7.500 4.500 10.500 7.500 13.500M4.500 10.500h7a4 4 0 0 0 0-8H9"/>',
  redo: '<path d="m12.500 7.500 3 3-3 3M15.500 10.500h-7a4 4 0 0 1 0-8H11"/>',
  spark: '<path d="M10 3.500 11.600 8.400 16.500 10 11.600 11.600 10 16.500 8.400 11.600 3.500 10 8.400 8.400z"/>',
  done: '<path d="m4.500 10.500 3.500 3.500 7.500-8"/>',
  caret: '<path d="m6.500 8.500 3.500 3.500 3.500-3.500"/>',
};
function glyph(name) {
  const wrap = document.createElement("span");
  // static drawings above: never text from a document or a model
  wrap.innerHTML = `<svg class="icon" viewBox="0 0 20 20" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="1.600" stroke-linecap="round" stroke-linejoin="round">${SVG[name]}</svg>`;
  return wrap.firstChild;
}

/** Word's and the web's HTML before the schema reads it: Word's conditional comments, its list bullets and its
 * « o:p » paragraphs out (the schema keeps only what a document is made of). Exported for the tests. */
export function cleanPasted(html) {
  return String(html || "")
    .replace(/<!--\[if[\s\S]*?<!\[endif\]-->/gi, "")
    .replace(/<!--[\s\S]*?-->/g, "")
    .replace(/<style[\s\S]*?<\/style>/gi, "")
    .replace(/<span[^>]*mso-list:\s*Ignore[^>]*>[\s\S]*?<\/span>/gi, "")
    .replace(/<\/?o:p[^>]*>/gi, "")
    // Word's list paragraphs: list items, one list for each run of them
    .replace(/<p[^>]*class="?MsoListParagraph[^"\s>]*"?[^>]*>([\s\S]*?)<\/p>/gi, "<li data-word><p>$1</p></li>")
    .replace(/(?:<li data-word>[\s\S]*?<\/li>\s*)+/gi, (m) => `<ul>${m.trim()}</ul>`)
    // the line breaks between block tags are no paragraphs (never an empty bullet); between words they stay
    .replace(/(<\/(?:p|li|ul|ol|div|h[1-6]|tr|td|th|table|tbody|thead)>)\s+/gi, "$1")
    .replace(/\s+(<(?:p|li|ul|ol|div|h[1-6]|tr|td|th|table|tbody|thead)\b)/gi, "$1")
    // an inline style is never applied (the page's CSP: style-src 'self'): kept as data, the schema reads bold,
    // italic and underline from it (canvas-pmdoc.js)
    .replace(/(<[a-z][^>]*?\s)style\s*=\s*("[^"]*"|'[^']*')/gi, "$1data-style=$2");
}

const markOn = (state, type) => {
  const { from, $from, to, empty } = state.selection;
  if (empty) return !!type.isInSet(state.storedMarks || $from.marks());
  return state.doc.rangeHasMark(from, to, type);
};
const blockIs = (state, type, attrs = {}) => {
  const { $from } = state.selection;
  const n = $from.parent;
  return n.type === type && Object.entries(attrs).every(([k, v]) => n.attrs[k] === v);
};
const inList = (state, type) => {
  const { $from } = state.selection;
  for (let d = $from.depth; d > 0; d--) if ($from.node(d).type === type) return true;
  return false;
};

/** Tab in a list: the item becomes a sub-item (Shift+Tab: back); the document holds two levels, as the .docx. */
function indent(on) {
  return (state, dispatch) => {
    const { $from } = state.selection;
    for (let d = $from.depth; d > 0; d--) {
      const n = $from.node(d);
      if (n.type !== S.list_item) continue;
      if (n.attrs.sub === on) return true;
      if (dispatch) dispatch(state.tr.setNodeMarkup($from.before(d), null, { ...n.attrs, sub: on }));
      return true;
    }
    return false;
  };
}

/** A list toggled: wrapped, or taken back to paragraphs, or switched between bullets and numbers. */
function listCmd(type) {
  return (state, dispatch) => {
    const other = type === S.bullet_list ? S.ordered_list : S.bullet_list;
    const { $from } = state.selection;
    for (let d = $from.depth; d > 0; d--) {
      const n = $from.node(d);
      if (n.type === type) return lift(state, dispatch) || liftAll(state, dispatch, d);
      if (n.type === other) {
        if (dispatch) dispatch(state.tr.setNodeMarkup($from.before(d), type, { pid: null }));
        return true;
      }
    }
    // a heading or a callout becomes a paragraph first (a list item holds a paragraph)
    if ($from.parent.type !== S.paragraph) {
      let tr = state.tr.setBlockType($from.pos, state.selection.to, S.paragraph);
      const next = state.apply(tr);
      return wrapInList(type)(next, (tr2) => {
        for (const st of tr2.steps) tr.step(st);
        dispatch?.(tr);
      });
    }
    return wrapInList(type)(state, dispatch);
  };
}
function liftAll(state, dispatch, depth) {
  const { $from } = state.selection;
  const range = $from.blockRange(state.doc.resolve($from.before(depth) + 1));
  if (!range) return false;
  if (dispatch) dispatch(state.tr.lift(range, range.depth - 1 >= 0 ? range.depth - 1 : 0));
  return true;
}

/** « Ajouter une ligne »: the row below, and the caret in its first cell (typing goes there, never in the old row). */
function addRowGo(state, dispatch) {
  if (!isInTable(state)) return false;
  if (!dispatch) return addRowAfter(state);
  const { $from } = state.selection;
  let d = $from.depth;
  while (d > 0 && $from.node(d).type !== S.table_row) d--;
  const rowEnd = d > 0 ? $from.after(d) : null;
  return addRowAfter(state, (tr) => {
    if (rowEnd !== null) tr.setSelection(TextSelection.create(tr.doc, rowEnd + 2));
    dispatch(tr.scrollIntoView());
  });
}

/** « Fusionner »: the cells become one, their texts kept apart by a space (never « eurosEn étude »). */
function mergeSpaced(state, dispatch) {
  if (!dispatch) return mergeCells(state);
  const parts = [];
  state.selection.forEachCell?.((cell) => {
    if (cell.textContent.trim()) parts.push(cell.content);
  });
  return mergeCells(state, (tr) => {
    const $cell = tr.selection.$anchorCell;
    if ($cell && parts.length > 1) {
      const cell = $cell.nodeAfter;
      const inlines = [];
      parts.forEach((p, i) => {
        if (i) inlines.push(schema.text(" "));
        p.forEach((n) => inlines.push(n));
      });
      tr.replaceWith($cell.pos + 1, $cell.pos + cell.nodeSize - 1, inlines);
    }
    dispatch(tr);
  });
}

function insertTable(state, dispatch) {
  if (isInTable(state)) return false;
  const cell = (head) => (head ? S.table_header : S.table_cell).create();
  const row = (head) => S.table_row.create(null, [cell(head), cell(head), cell(head)]);
  const table = S.table.create(null, [row(true), row(false), row(false)]);
  if (dispatch) {
    const tr = state.tr.replaceSelectionWith(table);
    dispatch(tr.scrollIntoView());
  }
  return true;
}

/**
 * Opens the editor on a section. ``host``: the element it is drawn in (its page). ``parts``: the section's parts.
 * ``figure(pid)``: the drawn element of an atom part (a picture, a chart), shown as it is, never edited.
 * ``save(parts)``: a pause in the typing (a version). ``ask(quote)``: « Demander à Bird » on the selection.
 * ``close()``: the editor is left. Returns {flush(), destroy(), view}.
 */
export function openEditor({ host, parts, figure, save, ask, close, labels }) {
  const orig = parts;
  let last = JSON.stringify(parts);
  let timer = 0;
  let closed = false;
  const L = labels || ((p) => p.caption || p.title || "");
  const doc = partsToDoc(parts, L);

  const flush = () => {
    clearTimeout(timer);
    timer = 0;
    if (!view) return;
    const out = docToParts(view.state.doc, orig);
    const s = JSON.stringify(out);
    if (s === last) return;
    last = s;
    save(out);
  };
  const later = () => {
    clearTimeout(timer);
    timer = setTimeout(flush, SAVE_MS);
  };
  const leave = () => {
    if (closed) return;
    closed = true;
    flush();
    view.destroy();
    document.removeEventListener("pointerdown", outside, true);
    close();
  };
  const leaveCmd = () => {
    leave();
    return true;
  };

  const keys = keymap({
    "Mod-z": undo,
    "Mod-y": redo,
    "Shift-Mod-z": redo,
    "Mod-b": toggleMark(M.strong),
    "Mod-i": toggleMark(M.em),
    "Mod-u": toggleMark(M.underline),
    "Mod-e": toggleMark(M.code),
    "Mod-k": (s, d) => linkCmd(s, d), // a link, as in every word processor
    "Mod-Alt-1": setBlockType(S.heading, { level: 2 }),
    "Mod-Alt-2": setBlockType(S.heading, { level: 3 }),
    "Mod-Alt-0": setBlockType(S.paragraph),
    "Shift-Enter": chainCommands(exitCode, (state, dispatch) => {
      if (dispatch) dispatch(state.tr.replaceSelectionWith(S.hard_break.create()).scrollIntoView());
      return true;
    }),
    Enter: splitListItem(S.list_item),
    Tab: chainCommands(goToNextCell(1), indent(true)),
    "Shift-Tab": chainCommands(goToNextCell(-1), indent(false)),
    Escape: leaveCmd,
  });

  // the toolbar: Bird's own buttons, one tab stop (arrows move inside it: the ARIA toolbar pattern)
  const btns = [];
  const btn = (key, name, label, cmd, { active = null, enabled = null, primary = false, keys = null } = {}) => {
    const b = h("button", {
      type: "button",
      class: `cv-pm-btn${primary ? " is-primary" : ""}`,
      "data-k": `pm-${key}`,
      "aria-label": label,
      // the tooltip names the shortcut people know from their word processor (« Gras (Ctrl+B) »)
      title: keys ? withKeys(label, keys, KEY_OPTS) : label,
      "aria-keyshortcuts": keys ? ariaKeys(keys, KEY_OPTS.mac) : null,
      tabindex: btns.length ? "-1" : "0",
    });
    b.append(glyph(name));
    if (primary) b.append(h("span", { class: "cv-pm-btn-label", text: label }));
    b.addEventListener("mousedown", (e) => e.preventDefault()); // the selection stays in the text
    b.addEventListener("click", () => {
      cmd(view.state, view.dispatch, view);
      if (!closed) view.focus();
    });
    btns.push({ b, active, enabled, cmd });
    return b;
  };
  const sep = () => h("span", { class: "cv-pm-sep", "aria-hidden": "true" });
  const blockSel = h("select", { class: "cv-pm-select", "data-k": "pm-block", "aria-label": t("cv.pm.style"), tabindex: "-1" },
    h("option", { value: "p", text: t("cv.pm.style.p") }),
    h("option", { value: "h2", text: t("cv.pm.style.h2") }),
    h("option", { value: "h3", text: t("cv.pm.style.h3") }),
    h("option", { value: "callout", text: t("cv.pm.style.callout") }),
  );
  blockSel.addEventListener("change", () => {
    const v = blockSel.value;
    const cmd =
      v === "h2"
        ? setBlockType(S.heading, { level: 2 })
        : v === "h3"
          ? setBlockType(S.heading, { level: 3 })
          : v === "callout"
            ? setBlockType(S.callout, { tone: "info" })
            : setBlockType(S.paragraph);
    cmd(view.state, view.dispatch);
    view.focus();
  });
  const linkForm = h(
    "form",
    { class: "cv-pm-link", hidden: true },
    h("label", { class: "sr-only", for: "cv-pm-href", text: t("cv.pm.link.url") }),
    h("input", { id: "cv-pm-href", type: "url", placeholder: "https://", autocomplete: "off", maxlength: "500" }),
    h("button", { type: "submit", class: "btn btn-primary btn-small", text: t("cv.pm.link.ok") }),
  );
  const linkCmd = (state, dispatch) => {
    const on = markOn(state, M.link);
    if (!dispatch) return on || !state.selection.empty;
    if (on) {
      toggleMark(M.link)(state, view.dispatch);
      return true;
    }
    if (state.selection.empty) {
      announce(t("cv.pm.link.select"));
      return false;
    }
    linkForm.hidden = false;
    linkForm.querySelector("input").value = "";
    linkForm.querySelector("input").focus();
    return true;
  };
  linkForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const href = linkForm.querySelector("input").value.trim();
    linkForm.hidden = true;
    if (/^(https?:\/\/[^\s]+|mailto:[^\s]+)$/i.test(href)) toggleMark(M.link, { href })(view.state, view.dispatch);
    else if (href) announce(t("cv.pm.link.bad"));
    view.focus();
  });
  linkForm.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      linkForm.hidden = true;
      view.focus();
    }
  });
  const quote = (state) => state.doc.textBetween(state.selection.from, state.selection.to, " ").replace(/\s+/g, " ").trim();
  // « Tableau »: one menu (insert a table; in a table, its rows, columns and cells): the bar stays on one row
  const items = [];
  const mitem = (key, name, label, cmd, enabled) => {
    const b = h("button", { type: "button", role: "menuitem", class: "cv-pm-mitem", "data-k": `pm-${key}`, tabindex: "-1" });
    b.append(glyph(name), h("span", { text: label }));
    b.addEventListener("mousedown", (e) => e.preventDefault());
    b.addEventListener("click", () => {
      closeMenu();
      cmd(view.state, view.dispatch, view);
      if (!closed) view.focus();
    });
    items.push({ b, enabled });
    return b;
  };
  const menu = h(
    "div",
    { class: "cv-pm-menu", role: "menu", "aria-label": t("cv.pm.table"), hidden: true },
    mitem("table", "table", t("cv.pm.table.add"), insertTable, (s) => !isInTable(s)),
    mitem("row", "rowAdd", t("cv.pm.row.add"), addRowGo, isInTable),
    mitem("col", "colAdd", t("cv.pm.col.add"), addColumnAfter, isInTable),
    mitem("merge", "merge", t("cv.pm.merge"), mergeSpaced, (s) => mergeCells(s)),
    mitem("split", "split", t("cv.pm.split"), splitCell, (s) => splitCell(s)),
    mitem("rowdel", "rowDel", t("cv.pm.row.del"), deleteRow, isInTable),
    mitem("coldel", "colDel", t("cv.pm.col.del"), deleteColumn, isInTable),
    mitem("tabledel", "rowDel", t("cv.pm.table.del"), deleteTable, isInTable),
  );
  const menuBtn = h("button", {
    type: "button",
    class: "cv-pm-btn cv-pm-menubtn",
    "data-k": "pm-tablemenu",
    "aria-label": t("cv.pm.table"),
    title: t("cv.pm.table"),
    "aria-haspopup": "menu",
    "aria-expanded": "false",
    tabindex: "-1",
  });
  menuBtn.append(glyph("table"));
  const live = () => items.filter((x) => !x.b.disabled).map((x) => x.b);
  const openMenu = () => {
    for (const x of items) {
      x.b.disabled = !x.enabled(view.state);
      x.b.hidden = x.b.disabled && x.b.dataset.k !== "pm-table" && !isInTable(view.state);
    }
    menu.hidden = false;
    menuBtn.setAttribute("aria-expanded", "true");
    live()[0]?.focus();
  };
  const closeMenu = () => {
    menu.hidden = true;
    menuBtn.setAttribute("aria-expanded", "false");
  };
  menuBtn.addEventListener("mousedown", (e) => e.preventDefault());
  menuBtn.addEventListener("click", () => (menu.hidden ? openMenu() : (closeMenu(), view.focus())));
  menu.addEventListener("keydown", (e) => {
    const list = live();
    const i = list.indexOf(document.activeElement);
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      closeMenu();
      menuBtn.focus();
    } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      list[(i + (e.key === "ArrowDown" ? 1 : -1) + list.length) % list.length]?.focus();
    }
  });
  const tableWrap = h("span", { class: "cv-pm-menuwrap" }, menuBtn, menu);
  const bar = h(
    "div",
    { class: "cv-pm-bar", role: "toolbar", "aria-label": t("cv.pm.bar"), "aria-controls": "cv-pm-text" },
    btn("undo", "undo", t("cv.pm.undo"), undo, { enabled: (s) => undoDepth(s) > 0, keys: "Mod+Z" }),
    btn("redo", "redo", t("cv.pm.redo"), redo, { enabled: (s) => redoDepth(s) > 0, keys: "Mod+Shift+Z" }),
    blockSel,
    btn("bold", "bold", t("cv.pm.bold"), toggleMark(M.strong), { active: (s) => markOn(s, M.strong), keys: "Mod+B" }),
    btn("italic", "italic", t("cv.pm.italic"), toggleMark(M.em), { active: (s) => markOn(s, M.em), keys: "Mod+I" }),
    btn("underline", "underline", t("cv.pm.underline"), toggleMark(M.underline), { active: (s) => markOn(s, M.underline), keys: "Mod+U" }),
    btn("link", "link", t("cv.pm.link"), linkCmd, { active: (s) => markOn(s, M.link), keys: "Mod+K" }),
    btn("ul", "ul", t("cv.pm.ul"), listCmd(S.bullet_list), { active: (s) => inList(s, S.bullet_list) }),
    btn("ol", "ol", t("cv.pm.ol"), listCmd(S.ordered_list), { active: (s) => inList(s, S.ordered_list) }),
    tableWrap,
    sep(),
    btn("ask", "spark", t("cv.pm.ask"), (s) => {
      const q = quote(s);
      if (!q) {
        announce(t("cv.pm.ask.select"));
        return false;
      }
      flush();
      ask(q.slice(0, 600));
      return true;
    }, { enabled: (s) => !s.selection.empty }),
    btn("done", "done", t("cv.pm.done"), leaveCmd, { primary: true, keys: "Escape" }),
    linkForm,
  );
  bar.addEventListener("keydown", (e) => {
    const items = [...bar.querySelectorAll(".cv-pm-btn:not([disabled]), .cv-pm-select")].filter((x) => x.offsetParent);
    const i = items.indexOf(document.activeElement);
    if (i < 0 || !["ArrowRight", "ArrowLeft", "Home", "End"].includes(e.key)) return;
    e.preventDefault();
    const j = e.key === "Home" ? 0 : e.key === "End" ? items.length - 1 : (i + (e.key === "ArrowRight" ? 1 : -1) + items.length) % items.length;
    items.forEach((x) => x.setAttribute("tabindex", "-1"));
    items[j].setAttribute("tabindex", "0");
    items[j].focus();
  });

  const sync = (state) => {
    for (const { b, active, enabled, cmd } of btns) {
      const on = active ? active(state) : null;
      if (on !== null) b.setAttribute("aria-pressed", String(!!on));
      const ok = enabled ? !!enabled(state) : cmd === leaveCmd || cmd(state) !== false || !!active;
      b.disabled = !ok;
    }
    menuBtn.setAttribute("aria-pressed", String(isInTable(state)));
    const p = state.selection.$from.parent;
    blockSel.value = p.type === S.heading ? `h${p.attrs.level}` : p.type === S.callout ? "callout" : "p";
    blockSel.disabled = isInTable(state);
  };

  const text = h("div", { class: "cv-pm-text", id: "cv-pm-text" });
  host.replaceChildren(bar, text);
  const view = new EditorView(text, {
    state: EditorState.create({
      doc,
      plugins: [history(), keys, keymap(baseKeymap), tableEditing(), gapCursor(), dropCursor()],
    }),
    attributes: {
      class: "cv-pm",
      role: "textbox",
      "aria-multiline": "true",
      "aria-label": t("cv.pm.text"),
      spellcheck: "true",
    },
    nodeViews: {
      part: (node) => {
        const el = figure(node.attrs.pid);
        const dom = h("div", { class: "cv-pm-part", contenteditable: "false", "data-kind": node.attrs.kind });
        if (el) dom.append(el);
        else dom.textContent = node.attrs.label;
        return { dom, ignoreMutation: () => true, stopEvent: () => false };
      },
    },
    transformPastedHTML: cleanPasted,
    dispatchTransaction(tr) {
      const state = view.state.apply(tr);
      view.updateState(state);
      sync(state);
      if (tr.docChanged) later();
    },
  });
  sync(view.state);
  // a click outside the section (the panel, the chat): the editor is left, its last words saved
  const outside = (e) => {
    if (!tableWrap.contains(e.target)) closeMenu();
    if (!host.contains(e.target) && !e.target.closest?.(".toast, .cv-pm-keep")) leave();
  };
  document.addEventListener("pointerdown", outside, true);
  view.focus();
  const end = TextSelection.atEnd(view.state.doc);
  view.dispatch(view.state.tr.setSelection(end));
  announce(t("cv.pm.open"));
  return { flush, destroy: leave, view };
}
