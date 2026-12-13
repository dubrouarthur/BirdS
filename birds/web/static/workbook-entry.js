// One desktop or touch action, one replayable patch. The server checks formulas and
// translates all relative references from the upper-left cell of a rectangle.
import { editOp, normRange, parseRef, rangeName, refName } from "./workbook-core.js";

export function rangeEntry(sheet, sel, value, drafts, key) {
  const box = normRange(sel);
  const { r0, c0, r1, c1 } = box;
  const rows = r1 - r0 + 1, cols = c1 - c0 + 1;
  const count = rows * cols;
  if (count > 50000) return { error: "size" }; // MAX_CHANGED in workbook/ops.py
  for (const id of drafts.keys()) {
    if (id === key || !id.startsWith(sheet + "!")) continue;
    const at = parseRef(id.slice(sheet.length + 1));
    if (at && at.r >= r0 && at.r <= r1 && at.c >= c0 && at.c <= c1)
      return { error: "draft", cell: refName(at.r, at.c) };
  }
  const op = editOp(sheet, r0, c0, value);
  op.range = rangeName(sheet, box);
  if (op.op === "set_formula" && count > 1) op.fill = rows > 1 ? "down" : "right";
  if (op.op === "set_values") {
    // Don't expand a very long string into a request larger than the transport can carry.
    const text = op.values[0][0];
    if (count * new TextEncoder().encode(JSON.stringify(text)).length > 4500000) return { error: "size" };
    op.values = Array.from({length:rows}, () => Array(cols).fill(text));
  }
  return { op };
}

export function entryBar(v, h, icon) {
  const en = v.lang === "en";
  const shortcut = /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘" : "Ctrl";
  const hint = shortcut + (en ? "+Enter" : "+Entrée");
  const cancel = h("button", {type:"button", class:"btn btn-quiet wb-entry-cancel",
    "aria-label":v.w.cancel, title:v.w.cancel + " (Esc)", onclick:discard}, icon("cross"));
  const label = h("span");
  const save = h("button", {type:"button", class:"btn btn-outline wb-entry-save",
    onclick:() => apply(false)}, icon("check"), label);
  const fill = h("button", {type:"button", class:"btn btn-primary wb-entry-fill",
    "aria-keyshortcuts":"Control+Enter Meta+Enter", onclick:() => apply(true)});
  const note = h("span", {class:"wb-entry-note"});
  const bar = h("div", {class:"wb-entry", hidden:true}, note, cancel, save, fill);

  function sync(on) {
    bar.hidden = !on || v.locked || v.previewing;
    v.fbar.ariaDescription = on ? v.w.draft : "";
    if (bar.hidden) return;
    const ref = refName(v.cur.r, v.cur.c);
    const range = rangeName("", v.sel);
    label.textContent = ref;
    save.title = (en ? "Save " : "Valider ") + ref;
    save.setAttribute("aria-label", save.title);
    fill.hidden = !!v.extra.length || range === ref;
    fill.textContent = (en ? "Fill " : "Remplir ") + range;
    fill.title = fill.textContent + " (" + hint + ")";
    note.textContent = fill.hidden ? (en ? "Draft" : "Brouillon")
      : (en ? "From " : "Depuis ") + range.split(":")[0] + " · " + hint;
    if (!fill.hidden) v.fbar.ariaDescription += " " + fill.title;
    for (const button of [fill, cancel, save]) button.disabled = !!v.writing;
  }

  function discard() {
    if (v.writing) return;
    v.drafts.delete(v.draftKey());
    v.syncFormula();
    v.grid.focus({preventScroll:true});
  }

  async function apply(all) {
    if (v.writing || v.readOnly()) return;
    const key = v.draftKey(), value = v.fbar.value;
    let op = editOp(v.sheet.name, v.cur.r, v.cur.c, value);
    if (all) {
      // Only a new entry can be propagated. A displayed value may be rounded or not yet loaded.
      if (!v.drafts.has(key) || v.previewing) return;
      const result = v.extra.length ? {error:"multi"} : rangeEntry(v.sheet.name, v.sel, value, v.drafts, key);
      if (result.error) {
        const text = result.error === "draft"
          ? (en ? "Save or cancel the draft in " : "Validez ou annulez le brouillon en ") + result.cell + "."
          : result.error === "multi" ? (en ? "Select one range." : "Sélectionnez une seule plage.")
          : (en ? "Fill a smaller range." : "Remplissez une plage plus petite.");
        v.draftAlert?.remove();
        v.draftAlert = h("p", {class:"wb-delivered", role:"alert", text});
        v.fwrap.append(v.draftAlert);
        return;
      }
      op = result.op;
    }
    v.writing = true;
    sync(v.drafts.has(key));
    try {
      const retry = all && (en
        ? "Draft kept. To retry, choose “" + fill.textContent + "”."
        : "Brouillon conservé. Pour réessayer, choisissez « " + fill.textContent + " ».");
      await v.commit(op, "", false, {draft:{key, value, retry}});
    } finally {
      v.writing = false;
      if (v.root?.isConnected) v.markDraft();
    }
  }

  v.fbar.addEventListener("keydown", e => {
    if (e.isComposing || !["Enter", "Escape"].includes(e.key)) return;
    e.preventDefault();
    e.stopPropagation();
    if (e.key === "Escape") discard();
    else if (!(e.ctrlKey || e.metaKey)) apply(false);
    else if (v.drafts.has(v.draftKey())) apply(v.extra.length || !fill.hidden);
  });
  bar.addEventListener("keydown", e => {
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); discard(); }
  });
  return { bar, sync };
}
