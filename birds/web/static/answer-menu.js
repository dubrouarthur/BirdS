// The answers' menu (docs/UX.md § Menu des réponses), the drawn part: « Mes demandes » (keep a request, fill its
// zones, the Settings list), « Citer un passage » (the bubble on a selection in an answer, the quote chips above the
// message box), « Ramifier ici » (the banner of a branch). « Refaire autrement » is drawn by turns.js from REDO
// (answer-menu-data.js). Everything here fills the message box or opens a conversation: nothing is ever sent on its
// own, and nothing shown comes from the model's text but the passage the person selected themselves.

import { ANSWER_MENU_STRINGS } from "./answer-menu-i18n.js";
import { STRINGS } from "./i18n.js";
import { $, announce, button, h, icon, state, store, t, toast } from "./core.js";
import { confirmDialog, dialogShell } from "./conversation.js";
import * as R from "./answer-menu-data.js";

for (const [lang, strings] of Object.entries(ANSWER_MENU_STRINGS)) Object.assign(STRINGS[lang], strings);

const hooks = {
  changed: () => {}, // the synced settings follow (workspace.js prefsChanged)
  taken: () => [], // the « / » words of Bird's own actions (a kept request never hides one)
  use: () => {}, // fill the message box with a kept request
  agent: () => {}, // « Transformer en agent »: Bird AI Studio, prefilled
};
export const setRequestHooks = (h2) => Object.assign(hooks, h2);

// ------------------------------------------------------------------ « Mes demandes »: the list kept

const KEY = "bird.requests";
export const loadRequests = () => R.cleanList(store.json(KEY, []));
export function saveRequests(list, { sync = true } = {}) {
  const ok = store.set(KEY, JSON.stringify(R.cleanList(list)));
  if (sync) hooks.changed();
  document.dispatchEvent(new CustomEvent("bird:requests"));
  return ok;
}
/** The synced settings brought a list (workspace.js applySettings). The account's copy is the one that counts once this
 * browser has synced it (the settings are last-writer-wins, so a request deleted on another device stays deleted);
 * only the first time are the two merged, so requests kept here before signing in are not lost (then sent). */
const SYNCED = "bird.requests.synced";
export function syncRequests(incoming) {
  if (!Array.isArray(incoming)) return;
  const first = store.get(SYNCED) !== "1";
  const next = first ? R.merge(loadRequests(), incoming) : R.cleanList(incoming);
  store.set(SYNCED, "1");
  saveRequests(next, { sync: false });
  // requests only this browser had: sent once the settings are applied (workspace.js ignores changes while applying)
  if (first && next.length !== R.cleanList(incoming).length) queueMicrotask(() => hooks.changed());
}

const fieldsLine = (text) => {
  const f = R.fieldsOf(text);
  return f.length ? t("am.keep.fields", { list: f.map((x) => x.name).join(", ") }) : t("am.keep.nofields");
};

/** « ☆ Garder cette demande » (from a question sent) or « Modifier » (from Settings): name, « / » word, text. */
export function keepDialog({ text = "", request = null } = {}) {
  const editing = !!request;
  const dialog = dialogShell("cx-confirm am-keep", t(editing ? "am.edit.title" : "am.keep.title"));
  const src = request?.text ?? String(text).trim();
  const name = h("input", { id: "am-keep-name", type: "text", maxlength: String(R.LIMITS.name), value: request?.name || R.nameFrom(src), autocomplete: "off" });
  const cmdIn = h("input", { id: "am-keep-cmd", class: "am-cmd-input", type: "text", maxlength: String(R.LIMITS.cmd), value: request?.cmd || R.slugCmd(R.nameFrom(src)), autocomplete: "off", spellcheck: "false", "aria-describedby": "am-keep-cmd-hint", });
  const body = h("textarea", { id: "am-keep-text", class: "am-text", rows: "5", maxlength: String(R.LIMITS.text), "aria-describedby": "am-keep-text-hint am-keep-fields" });
  body.value = src;
  const cmdHint = h("p", { class: "hint am-hint", id: "am-keep-cmd-hint" });
  const fields = h("p", { class: "hint am-keep-fields", id: "am-keep-fields", "aria-live": "polite" });
  const err = h("p", { class: "am-keep-err", role: "alert", hidden: true });
  let cmdTouched = editing;
  const sync = () => {
    if (!cmdTouched) cmdIn.value = R.slugCmd(name.value);
    const c = R.freeCmd(cmdIn.value || name.value, loadRequests(), hooks.taken(), request?.id);
    cmdHint.textContent = t("am.keep.cmd.hint", { cmd: c });
    fields.textContent = fieldsLine(body.value);
  };
  name.addEventListener("input", sync);
  cmdIn.addEventListener("input", () => ((cmdTouched = true), sync()));
  body.addEventListener("input", sync);
  sync();
  const save = h("button", { class: "btn btn-primary", type: "submit", "data-act": "keep-save", text: t(editing ? "am.keep.update" : "am.keep.save") });
  const cancel = h("button", { class: "btn btn-outline", type: "button", "data-act": "keep-cancel", text: t("am.keep.cancel"), onclick: () => dialog.close() });
  const form = h(
    "form",
    {
      class: "am-form",
      onsubmit: (e) => {
        e.preventDefault();
        const got = R.upsert(loadRequests(), { id: request?.id, name: name.value, cmd: cmdIn.value || name.value, text: body.value, at: Date.now() }, hooks.taken());
        if (got.error) {
          err.hidden = false;
          err.textContent = t(got.error === "full" ? "am.keep.full" : "am.keep.empty");
          (got.error === "full" ? save : body).focus();
          return;
        }
        saveRequests(got.list);
        dialog.close();
        const msg = editing ? t("am.keep.updated") : t("am.keep.saved", { cmd: got.request.cmd });
        toast(msg, "ok");
        announce(msg);
      },
    },
    h("header", { class: "cx-dialog-head am-head" }, icon("star", "am-keep-star"), h("h2", { class: "cx-dialog-title", text: t(editing ? "am.edit.title" : "am.keep.title") })),
    !editing && h("p", { class: "cx-dialog-text", text: t("am.keep.lead") }),
    h(
      "div",
      { class: "am-fields" },
      h("div", { class: "field" }, h("label", { for: "am-keep-name", text: t("am.keep.name") }), name),
      h("div", { class: "field am-cmd-field" }, h("label", { for: "am-keep-cmd", text: t("am.keep.cmd") }), h("div", { class: "am-cmd-wrap" }, h("span", { class: "am-cmd-slash", "aria-hidden": "true", text: "/" }), cmdIn), cmdHint),
      h("div", { class: "field" }, h("label", { for: "am-keep-text", text: t("am.keep.text") }), body, h("p", { class: "hint am-hint", id: "am-keep-text-hint", text: t("am.keep.text.hint") }), fields),
    ),
    err,
    h("div", { class: "cx-dialog-acts" }, cancel, save),
  );
  dialog.append(form);
  dialog.returnTo = document.activeElement;
  document.body.append(dialog);
  dialog.showModal();
  name.focus();
  name.select();
  return dialog;
}

/** A kept request with zones: one field per zone (a date prefilled with today's), then the message box is filled. */
export function fillDialog(req, onFill) {
  const fields = R.fieldsOf(req.text);
  if (!fields.length) return onFill(req.text);
  const dialog = dialogShell("cx-confirm am-fill", req.name);
  const inputs = fields.map((f, i) =>
    h("input", { id: `am-fill-${i}`, type: "text", maxlength: String(R.LIMITS.value), value: R.defaultFor(f.name, state.prefs.lang), autocomplete: "off", "data-field": f.name }),
  );
  const form = h(
    "form",
    {
      class: "am-form",
      onsubmit: (e) => {
        e.preventDefault();
        const values = Object.fromEntries(inputs.map((x) => [x.dataset.field, x.value]));
        dialog.returnTo = null; // the message box takes the focus
        dialog.close();
        onFill(R.fill(req.text, values));
      },
    },
    h("header", { class: "cx-dialog-head am-head" }, icon("star", "am-keep-star"), h("h2", { class: "cx-dialog-title", text: req.name })),
    h("p", { class: "cx-dialog-text", text: t("am.fill.lead") }),
    h("div", { class: "am-fields" }, ...fields.map((f, i) => h("div", { class: "field" }, h("label", { class: "am-fill-label", for: `am-fill-${i}`, text: f.name }), inputs[i]))),
    h(
      "div",
      { class: "cx-dialog-acts" },
      h("button", { class: "btn btn-outline", type: "button", text: t("am.keep.cancel"), onclick: () => dialog.close() }),
      h("button", { class: "btn btn-primary", type: "submit", "data-act": "fill-go", text: t("am.fill.go") }),
    ),
  );
  dialog.append(form);
  dialog.returnTo = document.activeElement;
  document.body.append(dialog);
  dialog.showModal();
  inputs[0].focus();
  inputs[0].select();
  return dialog;
}

/** Réglages → « Mes demandes »: each request, its « / » word, Utiliser · Modifier · Transformer en agent · Supprimer. */
export function requestsPanel() {
  const list = loadRequests();
  const rows = list.map((r) =>
    h(
      "li",
      { class: "am-req", "data-req": r.id },
      h(
        "div",
        { class: "am-req-main" },
        h("p", { class: "am-req-name" }, h("span", { text: r.name }), h("code", { class: "am-req-cmd", text: `/${r.cmd}` })),
        h("p", { class: "am-req-text", text: r.text }),
      ),
      h(
        "div",
        { class: "am-req-acts", role: "group", "aria-label": t("am.panel.actions", { name: r.name }) },
        button("btn-outline btn-small", "send", t("am.panel.use"), () => hooks.use(r), { "data-act": "req-use" }),
        button("btn-quiet btn-small", "edit", t("am.panel.edit"), () => keepDialog({ request: r }), { "data-act": "req-edit" }),
        button("btn-quiet btn-small", "spark", t("am.panel.agent"), () => hooks.agent(r), { "data-act": "req-agent" }),
        button("btn-quiet btn-icon btn-small", "trash", t("am.panel.delete.named", { name: r.name }), async () => {
          const ok = await confirmDialog({
            title: t("am.panel.delete.title"),
            text: t("am.panel.delete.text", { name: r.name }),
            ok: t("am.panel.delete"),
            cancel: t("am.keep.cancel"),
          });
          if (!ok) return;
          saveRequests(R.remove(loadRequests(), r.id));
          toast(t("am.panel.deleted", { name: r.name }), "ok");
        }, { "data-act": "req-delete" }),
      ),
    ),
  );
  const section = h(
    "section",
    { class: "panel am-panel", id: "settings-requests", "aria-labelledby": "am-panel-title" },
    h("div", { class: "am-panel-head" }, h("h3", { id: "am-panel-title", text: t("am.panel.title") }), list.length > 0 && h("span", { class: "eyebrow num", text: t("am.panel.count", { n: list.length }) })),
    h("p", { class: "hint", text: t("am.panel.lead") }),
    list.length ? h("ul", { class: "am-reqs" }, ...rows) : h("p", { class: "am-empty" }, icon("star"), h("span", { text: t("am.panel.empty") })),
  );
  return section;
}
// the list changed (a request kept, edited, deleted, synced): the Settings panel redraws in place
document.addEventListener("bird:requests", () => {
  const old = $("settings-requests");
  if (!old) return;
  const inside = old.contains(document.activeElement) ? document.activeElement.dataset?.act : null;
  const next = requestsPanel();
  old.replaceWith(next);
  if (inside) (next.querySelector(`[data-act="${inside}"]`) || next.querySelector("h3"))?.focus?.();
});

// ------------------------------------------------------------------ « Citer un passage »

let bubble = null;
let bubbleFor = "";
const quoteHooks = { onQuote: () => {}, busy: () => false };

/** The selection, when it lies inside one answer's text (never a control, a code editor or the message box). */
export function selectionInAnswer(sel = globalThis.getSelection?.()) {
  if (!sel || sel.isCollapsed || !sel.rangeCount) return null;
  const text = sel.toString().trim();
  if (!text) return null;
  const el = (n) => (n?.nodeType === 1 ? n : n?.parentElement);
  const a = el(sel.anchorNode);
  const b = el(sel.focusNode);
  const turn = a?.closest?.(".turn-bird");
  if (!turn || turn !== b?.closest?.(".turn-bird")) return null;
  if (a.closest("button, input, textarea, .actions-row, .receipt-fold, [contenteditable]")) return null;
  if (!a.closest(".md, .widget, .answer") && !b.closest(".md, .widget, .answer")) return null;
  return { text, range: sel.getRangeAt(0), turn };
}

function hideBubble() {
  if (!bubble) return;
  bubble.hidden = true;
}

function placeBubble(found) {
  if (!bubble) {
    bubble = h(
      "div",
      { class: "am-bubble", role: "toolbar", "aria-label": t("am.quote.bubble"), hidden: true, onmousedown: (e) => e.preventDefault() },
      button("btn-small am-bubble-btn", "quote", t("am.quote.ask"), () => quoteNow(), { "data-act": "quote-ask" }),
      h("span", { class: "am-bubble-sep", "aria-hidden": "true" }),
      button("btn-small am-bubble-btn", "spark", t("am.quote.explain"), () => quoteNow(t("am.quote.explain.prompt")), { "data-act": "quote-explain" }),
    );
    bubble.addEventListener("keydown", (e) => {
      if (e.key === "Escape") hideBubble();
      if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
        const btns = [...bubble.querySelectorAll("button")];
        const i = btns.indexOf(document.activeElement);
        btns[(i + (e.key === "ArrowRight" ? 1 : -1) + btns.length) % btns.length]?.focus();
      }
    });
    document.body.append(bubble);
  }
  // the labels follow the language
  const [ask, explain] = bubble.querySelectorAll("button");
  ask.querySelector(".btn-label").textContent = t("am.quote.ask");
  explain.querySelector(".btn-label").textContent = t("am.quote.explain");
  bubble.setAttribute("aria-label", t("am.quote.bubble"));
  bubble.hidden = false;
  const rects = found.range.getClientRects();
  const r = rects.length ? rects[0] : found.range.getBoundingClientRect();
  const last = rects.length ? rects[rects.length - 1] : r;
  // the passage scrolled out of sight: no bubble floating over something else (it comes back with the passage)
  if (last.bottom < 0 || r.top > innerHeight) return hideBubble();
  const bw = bubble.offsetWidth;
  const bh = bubble.offsetHeight;
  const touch = globalThis.matchMedia?.("(pointer: coarse)").matches;
  // a phone shows its own menu above the selection: the bubble goes below it, never on top of it
  let top = touch ? last.bottom + 10 : r.top - bh - 8;
  if (top < 8) top = last.bottom + 8;
  if (top + bh > innerHeight - 8) top = Math.max(8, r.top - bh - 8);
  const mid = touch ? (last.left + last.right) / 2 : (r.left + r.right) / 2;
  const left = Math.min(Math.max(8, mid - bw / 2), document.documentElement.clientWidth - bw - 8);
  bubble.style.top = `${Math.round(top)}px`;
  bubble.style.left = `${Math.round(left)}px`;
}

function quoteNow(prompt = "") {
  const found = selectionInAnswer();
  const text = found?.text || bubbleFor;
  if (!text) return;
  hideBubble();
  globalThis.getSelection?.()?.removeAllRanges();
  quoteHooks.onQuote(text, prompt);
}

let selTimer = 0;
function onSelection() {
  cancelAnimationFrame(selTimer);
  selTimer = requestAnimationFrame(() => {
    const found = quoteHooks.busy() ? null : selectionInAnswer();
    if (!found) {
      if (!bubble?.contains(document.activeElement)) hideBubble();
      return;
    }
    bubbleFor = found.text;
    placeBubble(found);
  });
}

/** The bubble on a selection in an answer, and Alt+Maj+C: `onQuote(text, prompt)` adds the chip (app.js). */
export function initQuotes({ onQuote, busy }) {
  quoteHooks.onQuote = onQuote;
  if (busy) quoteHooks.busy = busy;
  document.addEventListener("selectionchange", onSelection);
  document.addEventListener("keydown", (e) => {
    if (e.altKey && e.shiftKey && !e.ctrlKey && !e.metaKey && e.code === "KeyC" && selectionInAnswer()) {
      e.preventDefault();
      if (quoteHooks.busy()) return quoteHooks.onQuote(selectionInAnswer().text, ""); // app.js says why it waits
      quoteNow();
    } else if (e.key === "Escape" && bubble && !bubble.hidden) hideBubble();
  });
  $("scroll")?.addEventListener("scroll", () => bubble && !bubble.hidden && onSelection(), { passive: true });
  addEventListener("resize", () => bubble && !bubble.hidden && onSelection());
}

/** The quotes waiting above the message box: one removable chip each (the text as the screen showed it). */
export function quoteChips(quotes, onRemove) {
  const list = Array.isArray(quotes) ? quotes : [];
  if (!list.length) return null;
  return h(
    "ul",
    { class: "am-quotes", "aria-label": t("am.quote.list") },
    ...list.map((q, i) =>
      h(
        "li",
        { class: "am-quote", "data-quote": String(i) },
        icon("quote", "am-quote-mark"),
        h("span", { class: "sr-only", text: `${t("am.quote.label")} : ` }),
        h("span", { class: "am-quote-text", text: q }),
        button("btn-quiet btn-icon btn-small am-quote-x", "cross", t("am.quote.remove"), () => onRemove(i), { "data-act": "quote-remove" }),
      ),
    ),
  );
}
export const pushQuote = (list, text) => {
  const next = R.addQuote(list, text);
  if ((list || []).length >= R.MAX_QUOTES && next.length === R.MAX_QUOTES && next[0] !== list[0]) announce(t("am.quote.max"));
  return next;
};

/** A sent question's quotes, shown above its text in the bubble. */
export function quotedBlocks(quotes) {
  const list = Array.isArray(quotes) ? quotes.filter(Boolean) : [];
  if (!list.length) return null;
  return h(
    "div",
    { class: "am-quoted-list" },
    ...list.map((q) => h("blockquote", { class: "am-quoted" }, h("span", { class: "sr-only", text: `${t("am.quote.label")} : ` }), h("span", { text: q }))),
  );
}

// ------------------------------------------------------------------ « Ramifier ici »

/** The line on top of a branch: « Ramifiée depuis « titre » · Revenir à l'original ». */
export function branchBanner(conv, { onOpen, exists }) {
  const from = conv?.branchFrom;
  if (!from?.id) return null;
  const here = exists(from.id);
  return h(
    "aside",
    { class: "am-branch-banner", "aria-label": t("am.branch.from") },
    icon("branch", "am-branch-ico"),
    h("span", { class: "am-branch-text" }, h("span", { class: "am-branch-lead", text: `${t("am.branch.from")} ` }), h("strong", { text: `« ${from.title || "…"} »` })),
    here
      ? button("btn-quiet btn-small am-branch-back", "back", t("am.branch.back"), () => onOpen(from.id), { "data-act": "branch-back" })
      : h("span", { class: "hint", text: t("am.branch.gone") }),
  );
}

/** Under an answer that was branched: « Ramifiée vers « titre » · Ouvrir » (each branch once). */
export function branchNotes(turn, { onOpen, exists }) {
  const list = (Array.isArray(turn?.branches) ? turn.branches : []).filter((b) => b?.id && exists(b.id));
  if (!list.length) return null;
  return h(
    "ul",
    { class: "am-branch-notes" },
    ...list.slice(-3).map((b) =>
      h(
        "li",
        { class: "am-branch-note" },
        icon("branch", "am-branch-ico"),
        h("span", { text: `${t("am.branch.to")} « ${b.title || "…"} »` }),
        button("btn-quiet btn-small am-branch-open", null, t("am.branch.open"), () => onOpen(b.id), { "data-act": "branch-open", "aria-label": `${t("am.branch.open")} « ${b.title || ""} »` }),
      ),
    ),
  );
}
