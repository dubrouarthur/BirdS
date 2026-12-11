// The notepad's panel (owner, 11/12/2026: « comme Claude un petit outil genre bloc-notes »): the notes Bird keeps
// for this conversation (or its project), for the PERSON to read, edit, add and delete. The model writes them with
// its `notes` tool (birds/harness/tools/notes.py); each change comes back as a `notes` event and lands here. Kept
// in this browser with the conversation, never sent to a third party, absent in a temporary chat. Built with h()
// (text nodes only, no style attribute: CSP). Rules and limits: notes-data.js.
import { announce, h, icon, store, t } from "./core.js";
import { STRINGS } from "./i18n.js";
import * as D from "./notes-data.js";

const FR = {
  "nt.title": "Bloc-notes",
  "nt.open": "Ouvrir le bloc-notes de Bird",
  "nt.lead.conversation": "Ce que Bird a noté pour cette conversation. Il s'en sert pour reprendre un travail long ; vous pouvez tout lire, corriger et supprimer.",
  "nt.lead.project": "Ce que Bird a noté pour ce projet, partagé entre ses conversations. Vous pouvez tout lire, corriger et supprimer.",
  "nt.where": "Gardé dans ce navigateur avec la conversation · jamais transmis à un tiers · absent des conversations temporaires",
  "nt.empty": "Aucune note pour l'instant.",
  "nt.empty.hint": "Bird en prend pendant un travail en plusieurs étapes, ou quand vous lui dites « note que… ».",
  "nt.add": "Ajouter une note",
  "nt.name": "Nom de la note",
  "nt.name.ph": "decisions",
  "nt.text": "Contenu de la note",
  "nt.save": "Enregistrer",
  "nt.cancel": "Annuler",
  "nt.edit": "Modifier",
  "nt.delete": "Supprimer",
  "nt.delete.sure": "Supprimer la note « {name} » ?",
  "nt.delete.yes": "Supprimer",
  "nt.count": "{n} caractères",
  "nt.saved": "Note « {name} » enregistrée.",
  "nt.deleted": "Note « {name} » supprimée.",
  "nt.err.name": "Donnez un nom court : lettres, chiffres, tirets.",
  "nt.err.taken": "Une note porte déjà ce nom.",
  "nt.err.empty": "La note est vide.",
  "nt.err.long": "La note dépasse 8 000 caractères.",
  "nt.err.many": "Le bloc-notes contient déjà 8 notes.",
  "nt.err.full": "Le bloc-notes est plein : raccourcissez ou supprimez une note.",
  "nt.chip": "Notes",
  "nt.menu.open": "Ouvrir le bloc-notes",
  "nt.menu.hint": "Vos notes et celles de Bird pour cette conversation.",
  "tool.notes": "Bloc-notes",
  "live.notes": "Bird consulte son bloc-notes",
  "nt.step.write": "Note « {name} » enregistrée",
  "nt.step.append": "Note « {name} » complétée",
  "nt.step.replace": "Note « {name} » corrigée",
  "nt.step.delete": "Note « {name} » supprimée",
  "nt.step.view": "Note « {name} » relue",
  "nt.step.list": "Bloc-notes consulté",
};
const EN = {
  "nt.title": "Notepad",
  "nt.open": "Open Bird's notepad",
  "nt.lead.conversation": "What Bird noted for this conversation. It uses them to pick up long work; you can read, fix and delete everything.",
  "nt.lead.project": "What Bird noted for this project, shared by its conversations. You can read, fix and delete everything.",
  "nt.where": "Kept in this browser with the conversation · never sent to a third party · absent from temporary chats",
  "nt.empty": "No notes yet.",
  "nt.empty.hint": "Bird takes some during work in several steps, or when you say “note that…”.",
  "nt.add": "Add a note",
  "nt.name": "Note name",
  "nt.name.ph": "decisions",
  "nt.text": "Note text",
  "nt.save": "Save",
  "nt.cancel": "Cancel",
  "nt.edit": "Edit",
  "nt.delete": "Delete",
  "nt.delete.sure": "Delete the note “{name}”?",
  "nt.delete.yes": "Delete",
  "nt.count": "{n} characters",
  "nt.saved": "Note “{name}” saved.",
  "nt.deleted": "Note “{name}” deleted.",
  "nt.err.name": "Give a short name: letters, digits, hyphens.",
  "nt.err.taken": "A note already has this name.",
  "nt.err.empty": "The note is empty.",
  "nt.err.long": "The note is over 8,000 characters.",
  "nt.err.many": "The notepad already holds 8 notes.",
  "nt.err.full": "The notepad is full: shorten or delete a note.",
  "nt.chip": "Notes",
  "nt.menu.open": "Open the notepad",
  "nt.menu.hint": "Your notes and Bird's for this conversation.",
  "tool.notes": "Notepad",
  "live.notes": "Bird is checking its notepad",
  "nt.step.write": "Note “{name}” saved",
  "nt.step.append": "Note “{name}” extended",
  "nt.step.replace": "Note “{name}” fixed",
  "nt.step.delete": "Note “{name}” deleted",
  "nt.step.view": "Note “{name}” read",
  "nt.step.list": "Notepad checked",
};
for (const [k, v] of Object.entries(FR)) STRINGS.fr[k] ??= v;
for (const [k, v] of Object.entries(EN)) STRINGS.en[k] ??= v;
export const NOTES_STRINGS = { fr: FR, en: EN };

let hooks = { conv: () => null, temporary: () => false, save: () => {} };
/** `conv()`: the open conversation; `temporary()`: whether it is a temporary chat; `save(conv)`: store it. */
export const setNotesHooks = (value) => (hooks = { ...hooks, ...value });

export const notesOf = (conv = hooks.conv()) => (hooks.temporary(conv) ? {} : D.readNotes(conv, store));
export const payload = (conv) => D.notesPayload(conv, store, hooks.temporary(conv));

/** A `notes` event of the stream: kept with the conversation, the top bar and an open panel follow. */
export function onEvent(conv, event) {
  if (hooks.temporary(conv) || !D.applyNotesEvent(conv, store, event)) return false;
  hooks.save(conv);
  if (conv === hooks.conv()) {
    syncTop();
    if (dialog?.open) draw();
  }
  return true;
}

/** The top bar's « Notes · 2 » chip: there only when the conversation has notes. */
export function syncTop() {
  const btn = document.getElementById("btn-notes");
  if (!btn) return;
  const n = Object.keys(notesOf()).length;
  btn.hidden = !n;
  const count = document.getElementById("notes-n");
  if (count) count.textContent = n ? String(n) : "";
  // (the page's data-i18n pass ran before this module registered its words: the chip's word is set here)
  const word = btn.querySelector(".nt-chip-word");
  if (word) word.textContent = t("nt.chip");
  btn.setAttribute("aria-label", `${t("nt.open")}${n ? ` (${n})` : ""}`);
  btn.title = t("nt.title");
}

/** What a `notes` step did, in the person's words (« Note « plan » enregistrée »); "" for another step. */
export function stepLine(step) {
  const n = step?.info?.notes;
  if (step?.tool !== "notes" || !n || typeof n !== "object") return "";
  const key = `nt.step.${n.op}`;
  const text = t(key, { name: D.safeName(n.name) || "notes" });
  return text === key ? "" : text;
}

// ------------------------------------------------------------------ the panel

let dialog = null;
let editing = null; // "" : a new note; a name: that note; null: none
let confirming = "";
let returnTo = null;

function commit(notes, say) {
  const conv = hooks.conv();
  if (!conv) return;
  D.writeNotes(conv, store, notes);
  hooks.save(conv);
  syncTop();
  if (say) announce(say);
  draw();
}

function editor(notes, was) {
  const name = h("input", { class: "input nt-name", type: "text", id: "nt-name", maxlength: "40", autocomplete: "off", spellcheck: "false", placeholder: t("nt.name.ph"), value: was || "" });
  const text = h("textarea", { class: "input nt-text", id: "nt-text", rows: "8", maxlength: String(D.MAX_NOTE_CHARS) });
  text.value = was ? notes[was] || "" : "";
  const count = h("span", { class: "nt-count num", "aria-live": "off" });
  const error = h("p", { class: "nt-error", role: "alert", hidden: true });
  const tally = () => (count.textContent = t("nt.count", { n: text.value.length }));
  text.addEventListener("input", tally);
  tally();
  const form = h(
    "form",
    { class: "nt-form", novalidate: true },
    h("label", { class: "nt-label", for: "nt-name", text: t("nt.name") }),
    name,
    h("label", { class: "nt-label", for: "nt-text", text: t("nt.text") }),
    text,
    error,
    h(
      "div",
      { class: "nt-form-foot" },
      count,
      h("button", { class: "btn btn-quiet btn-small", type: "button", "data-act": "nt-cancel", onclick: () => ((editing = null), draw()) }, t("nt.cancel")),
      h("button", { class: "btn btn-primary btn-small", type: "submit", "data-act": "nt-save" }, t("nt.save")),
    ),
  );
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const problem = D.noteProblem(notes, name.value, text.value, was || "");
    if (problem) {
      error.textContent = t(`nt.err.${problem}`);
      error.hidden = false;
      (problem === "name" || problem === "taken" ? name : text).focus();
      return;
    }
    const key = D.safeName(name.value);
    // the order of the notes is kept: an edited note stays where it was, a renamed one too
    const next = {};
    for (const [k, v] of Object.entries(notes)) next[k === was ? key : k] = k === was ? text.value : v;
    if (!was) next[key] = text.value;
    editing = null;
    commit(next, t("nt.saved", { name: key }));
  });
  queueMicrotask(() => (was ? text : name).focus());
  return form;
}

function noteCard(notes, name) {
  if (editing === name) return h("li", { class: "nt-note nt-editing" }, editor(notes, name));
  const asking = confirming === name;
  return h(
    "li",
    { class: "nt-note", "data-note": name },
    h(
      "div",
      { class: "nt-note-head" },
      h("h3", { class: "nt-note-name", text: name }),
      h("span", { class: "nt-count num", text: t("nt.count", { n: notes[name].length }) }),
      h("button", { class: "btn btn-quiet btn-icon btn-small", type: "button", "aria-label": `${t("nt.edit")} : ${name}`, title: t("nt.edit"), "data-act": "nt-edit", onclick: () => ((editing = name), (confirming = ""), draw()) }, icon("edit")),
      h("button", { class: "btn btn-quiet btn-icon btn-small", type: "button", "aria-label": `${t("nt.delete")} : ${name}`, title: t("nt.delete"), "data-act": "nt-delete", onclick: () => ((confirming = name), (editing = null), draw()) }, icon("trash")),
    ),
    h("pre", { class: "nt-note-text", tabindex: "0", text: notes[name] }),
    asking
      ? h(
          "div",
          { class: "nt-confirm", role: "alertdialog", "aria-label": t("nt.delete.sure", { name }) },
          h("span", { text: t("nt.delete.sure", { name }) }),
          h("button", { class: "btn btn-quiet btn-small", type: "button", onclick: () => ((confirming = ""), draw()) }, t("nt.cancel")),
          h(
            "button",
            {
              class: "btn btn-danger btn-small",
              type: "button",
              "data-act": "nt-delete-yes",
              onclick: () => {
                const next = { ...notes };
                delete next[name];
                confirming = "";
                commit(next, t("nt.deleted", { name }));
              },
            },
            t("nt.delete.yes"),
          ),
        )
      : null,
  );
}

function draw() {
  if (!dialog) return;
  const conv = hooks.conv();
  const notes = notesOf(conv);
  const names = Object.keys(notes);
  const body = dialog.querySelector(".nt-body");
  const full = names.length >= D.MAX_NOTES;
  body.replaceChildren(
    h("p", { class: "nt-lead", id: "nt-lead", text: t(`nt.lead.${D.scopeOf(conv)}`) }),
    ...(names.length
      ? [h("ul", { class: "nt-list" }, names.map((n) => noteCard(notes, n)))]
      : editing === ""
        ? []
        : [h("div", { class: "nt-empty" }, icon("edit"), h("p", { class: "nt-empty-title", text: t("nt.empty") }), h("p", { class: "muted", text: t("nt.empty.hint") }))]),
    ...(editing === ""
      ? [h("div", { class: "nt-note nt-editing" }, editor(notes, ""))]
      : full
        ? []
        : [h("button", { class: "btn btn-outline btn-small nt-add", type: "button", "data-act": "nt-add", onclick: () => ((editing = ""), (confirming = ""), draw()) }, icon("plus"), h("span", { text: t("nt.add") }))]),
    h("p", { class: "nt-where" }, icon("shield"), h("span", { text: t("nt.where") })),
  );
  if (confirming) body.querySelector('[data-act="nt-delete-yes"]')?.focus();
}

function build() {
  const close = h("button", { class: "btn btn-quiet btn-icon", type: "button", "aria-label": t("close"), "data-act": "nt-close" }, icon("cross"));
  dialog = h(
    "dialog",
    { id: "notes-panel", class: "modal notes-panel", "aria-labelledby": "nt-title", "aria-describedby": "nt-lead" },
    h("div", { class: "modal-body nt-shell" }, h("div", { class: "modal-head" }, h("h2", { id: "nt-title", text: t("nt.title") }), close), h("div", { class: "nt-body" })),
  );
  close.addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (e) => e.target === dialog && dialog.close()); // a click on the backdrop
  dialog.addEventListener("close", () => {
    editing = null;
    confirming = "";
    returnTo?.focus?.();
    returnTo = null;
  });
  document.body.append(dialog);
}

/** Open the panel (from the top bar's chip, a note's step, « + Outils »). No notepad in a temporary chat. */
export function openNotes(from = document.activeElement) {
  const conv = hooks.conv();
  if (!conv || hooks.temporary(conv)) return;
  if (dialog) dialog.remove(); // drawn in the current language
  build();
  returnTo = from;
  draw();
  dialog.showModal();
}

// ------------------------------------------------------------------ the entry in « + Outils »

/** The « Bloc-notes » row at the foot of « + Outils »: the way to open the notepad while it is still EMPTY (the
 * top bar's chip is there only with at least one note). Null in a temporary chat: no notepad there. */
export function menuRow() {
  const conv = hooks.conv();
  if (!conv || hooks.temporary(conv)) return null;
  const n = Object.keys(notesOf(conv)).length;
  const open = h(
    "button",
    { class: "btn btn-outline btn-small nt-menu-open", type: "button", "data-act": "nt-menu-open", "aria-describedby": "nt-menu-hint" },
    icon("edit"),
    h("span", { text: t("nt.menu.open") }),
    n ? h("span", { class: "num nt-menu-n", text: String(n) }) : null,
  );
  open.addEventListener("mousedown", (e) => e.preventDefault()); // the message box keeps the focus until the click
  open.addEventListener("click", () => openNotes(document.getElementById("btn-tools") || undefined));
  open.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    e.preventDefault();
    e.stopPropagation();
    document.getElementById("composer-input")?.focus();
  });
  return h(
    "div",
    { class: "nt-menu", role: "group", "aria-labelledby": "nt-menu-title" },
    h("p", { class: "eyebrow ss-title", id: "nt-menu-title", text: t("nt.title") }),
    h("div", { class: "nt-menu-row" }, h("span", { class: "nt-menu-hint", id: "nt-menu-hint", text: t("nt.menu.hint") }), open),
  );
}

/** « + Outils » is redrawn by the page at each change: the row joins its foot (the « Recherche » box, which only
 * the browse menu has, never the list a typed « / » filters) each time it is drawn without it. */
function followToolsMenu() {
  const menu = document.getElementById("slash-menu");
  if (!menu || typeof MutationObserver === "undefined") return;
  const place = () => {
    const foot = menu.querySelector(".ss-box");
    if (!foot || foot.querySelector(".nt-menu")) return;
    const row = menuRow();
    if (!row) return;
    foot.classList.add("nt-menu-foot"); // a phone: the taller foot scrolls with the list (notes.css)
    foot.append(row);
  };
  new MutationObserver(place).observe(menu, { childList: true });
  place();
}
if (typeof document !== "undefined") followToolsMenu();
