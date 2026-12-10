// The canvas's keyboard shortcuts, one list for the « ? » sheet, the tooltips and the key handler, and the outline
// of a document or a deck (« Plan »). Pure, no DOM: tests/js/canvas-shortcuts.test.mjs.
//
// The shortcuts are the ones people already know from word processors, slide and spreadsheet editors (Ctrl+S, Ctrl+F,
// Ctrl+Z, Ctrl+B…, Ctrl+P; the version comparison is Google Docs' version history, Ctrl+Alt+Maj+H), with Cmd on a
// Mac. « Mod » stands for Ctrl, or Cmd on a Mac. None takes a browser's own (Ctrl+Maj+C opens the inspector).

/** True on a Mac, an iPhone or an iPad (Cmd, not Ctrl, is the command key there). */
export const isMac = (platform = globalThis.navigator?.platform || globalThis.navigator?.userAgent || "") =>
  /Mac|iPhone|iPad|iPod/i.test(String(platform));

const NAMES = {
  fr: { Shift: "Maj", Alt: "Alt", Escape: "Échap", Enter: "Entrée", Tab: "Tab", ArrowUp: "↑", ArrowDown: "↓", Home: "Origine", End: "Fin" },
  en: { Shift: "Shift", Alt: "Alt", Escape: "Esc", Enter: "Enter", Tab: "Tab", ArrowUp: "↑", ArrowDown: "↓", Home: "Home", End: "End" },
};
const MAC = { Mod: "⌘", Shift: "⇧", Alt: "⌥", Escape: "Esc", Enter: "↩" };

/** The keys of a combination as a person reads them: « Ctrl+Maj+Z » (French), « Ctrl+Shift+Z », « ⌘⇧Z » (Mac). */
export function keyLabel(combo, { mac = false, lang = "fr" } = {}) {
  const names = NAMES[lang === "en" ? "en" : "fr"];
  const bits = String(combo).split("+");
  if (mac) return bits.map((k) => MAC[k] || names[k] || (k.length === 1 ? k.toUpperCase() : k)).join("");
  return bits.map((k) => (k === "Mod" ? "Ctrl" : names[k] || (k.length === 1 ? k.toUpperCase() : k))).join("+");
}

/** The ``aria-keyshortcuts`` value of a combination (« Control+S », « Meta+S » on a Mac). */
export const ariaKeys = (combo, mac = false) => String(combo).replace(/\bMod\b/g, mac ? "Meta" : "Control");

/** A label with its shortcut, for a tooltip: « Rechercher et remplacer (Ctrl+F) ». */
export const withKeys = (label, combo, opts = {}) => `${label} (${keyLabel(combo, opts)})`;

// [combo, string key]: the « ? » sheet's groups; ``kinds`` limits a row to some kinds of deliverable
const GROUPS = [
  {
    key: "cv.keys.g.panel",
    rows: [
      ["Mod+S", "cv.keys.save"],
      ["Mod+F", "cv.keys.find", ["doc", "deck"]],
      ["Mod+P", "cv.keys.print", ["doc", "deck"]],
      ["Mod+Alt+Shift+H", "cv.keys.compare"],
      ["?", "cv.keys.help"],
      ["Escape", "cv.keys.escape"],
    ],
  },
  {
    key: "cv.keys.g.text",
    kinds: ["doc", "deck"],
    rows: [
      ["Enter", "cv.keys.edit"],
      ["Mod+B", "cv.keys.bold"],
      ["Mod+I", "cv.keys.italic", ["doc"]],
      ["Mod+U", "cv.keys.underline", ["doc"]],
      ["Mod+K", "cv.keys.link", ["doc"]],
      ["Mod+E", "cv.keys.code"],
      ["Mod+Z", "cv.keys.undo"],
      ["Mod+Shift+Z", "cv.keys.redo"],
      ["Mod+Enter", "cv.keys.done"],
    ],
  },
  {
    key: "cv.keys.g.sheet",
    kinds: ["sheet"],
    rows: [
      ["ArrowDown", "cv.keys.cells"],
      ["Shift+ArrowDown", "cv.keys.range"],
      ["Enter", "cv.keys.cell"],
      ["Escape", "cv.keys.cellcancel"],
    ],
  },
  {
    key: "cv.keys.g.chat",
    rows: [["Mod+Enter", "cv.keys.send"]],
  },
];

/** The shortcut groups for one kind of deliverable: [{key, rows: [{combo, key}]}], empty groups left out. */
export function shortcutGroups(kind) {
  return GROUPS.filter((g) => !g.kinds || g.kinds.includes(kind))
    .map((g) => ({
      key: g.key,
      rows: g.rows.filter(([, , kinds]) => !kinds || kinds.includes(kind)).map(([combo, key]) => ({ combo, key })),
    }))
    .filter((g) => g.rows.length);
}

/** Which panel command a key press is, or null: "save", "print", "compare", "help". ``editing``: a text field or an
 * editor has the focus (« ? » is then a character, never the sheet). */
export function panelCommand(e, { editing = false } = {}) {
  const cmd = e.ctrlKey || e.metaKey;
  const mod = cmd && !e.altKey;
  const k = String(e.key || "").toLowerCase();
  // e.code too: with Alt held, a Mac gives « ˙ » for H (the key's place is what was pressed)
  if (cmd && e.altKey && e.shiftKey && (k === "h" || e.code === "KeyH")) return "compare";
  if (mod && !e.shiftKey && k === "s") return "save";
  if (mod && !e.shiftKey && k === "p") return "print";
  if (!editing && !mod && !e.altKey && e.key === "?") return "help";
  return null;
}

/** The outline of a document or a deck for « Plan »: [{id, n, label}]; a deck's cover is slide 1, its blocks 2…;
 * a document's sections are numbered as its pages number them when ``heads`` (bid → « 2. ») is given. */
export function outline(doc, heads = null) {
  const blocks = doc?.blocks || [];
  if (doc?.kind === "deck")
    return [{ id: "cover", n: "1", label: doc.title || "" }, ...blocks.map((b, i) => ({ id: b.id, n: String(i + 2), label: b.title || "" }))];
  return blocks
    .filter((b) => b.title)
    .map((b) => ({ id: b.id, n: (heads?.[b.id] || "").replace(/\.$/, ""), label: b.title }));
}
