// « Demander à Bird » inside the workbook (« Classeur », workbook.js): a compact chat docked beside the grid (a bottom
// sheet under it when the viewer is narrow: a phone, a narrow pane beside the chat), where Bird acts, in both of the
// viewer's places (beside the chat, full screen): the panel moves with the grid. Loaded by the viewer on first open,
// never on the first screen.
//
// The panel is a second view of the SAME conversation, not a second chat: what it sends is an ordinary turn of
// state.conv (app.js `bird:send-scoped`, streamed by runTurn, saved in the history and shown in the main chat too),
// marked with its scope {kind: "workbook", name, sheet, range}. The server reads the selection as the default range
// (planner.scope_of); the model still decides what the turn does. The panel only DRAWS the harness's results: the
// workbook card of each answer (birds/harness/workbook/hooks.py): the version, how many cells changed, « Annuler »;
// a change that needs consent is previewed on the grid first (/api/workbook/apply is stateless: every answer is a
// free preview until the browser adds the patch to its log); a formula explained inline; a query's grid capped.
// Nothing is computed or invented here: numbers come from the engine.
import { announce, fmtEnergy, h, hasEnergy, icon, state, toast } from "./core.js";
import { renderMarkdown, stabilize } from "./markdown.js";
import * as K from "./workbook-core.js";

const { L, fill } = K;
const SHOW_LINES = 3;
const QUERY_ROWS = 8;
const PRECEDENTS = 4;
const STORE_W = "bird.wb.assistW";

const readW = () => {
  try {
    const v = Number(localStorage.getItem(STORE_W));
    return v >= 300 && v <= 560 ? v : 0;
  } catch {
    return 0;
  }
};
const writeW = (v) => {
  try {
    localStorage.setItem(STORE_W, String(Math.round(v)));
  } catch {
    /* private window: the default width */
  }
};

const opSheet = K.opSheet;
// what became of a confirmation asked in the panel (turn id → the card once applied, or "skipped"): a redraw of the
// panel shows the outcome, never the question again (for the page's life; the file's log keeps the version itself)
const settled = new Map();

export class SheetAssist {
  /** `viewer`: the workbook viewer (workbook.js Viewer): its file, grid, calls and versions. */
  constructor(viewer) {
    this.v = viewer;
    this.lang = viewer.lang;
    this.w = L(viewer.lang);
    this.a = this.w.assist;
    this.name = viewer.att.name;
    // true: the request is about the selection (its chip); false: about the whole workbook. The viewer sets it when
    // the panel opens (workbook.js togglePanel): the bar's button means the workbook, the selection's own button the range
    this.useSel = false;
    this.live = new Set(); // the answers asked from this panel while it is open: their changes reach the grid
    this.adopted = new Set();
    this.drawn = new Map(); // turn id -> its article (redrawn in place while it streams)
    this.onTurn = (e) => this.turnChanged(e.detail?.turn);
    this.unpeek = () => this.root.classList.remove("is-peek"); // the person works again: the sheet grows back
    // a press or a key on the grid (the viewer's root listens, wherever it is: workbook.js mount): the sheet grows back
    this.onGrid = (e) => e.target?.closest?.(".wb-grid") && this.unpeek(); // the grid is drawn again on each version
    this.build();
  }

  // ---------------------------------------------------------------- layout
  build() {
    const a = this.a;
    // a log, never a live region: the answer grows frame by frame and a redraw rebuilds the history; what a screen
    // reader hears is said once, through `tell` (the end of a turn, a change applied or undone)
    this.log = h("div", { class: "wb-as-log", role: "log", "aria-live": "off", "aria-label": a.panel, tabindex: "-1" });
    this.empty = h("div", { class: "wb-as-empty" },
      h("span", { class: "wb-as-mark", "aria-hidden": "true" }, icon("spark")),
      h("p", { text: a.empty }),
      h("p", { class: "wb-as-small", text: a.inChat })); // prettier-ignore
    this.chipRow = h("div", { class: "wb-as-ctx" });
    this.sugg = h("div", { class: "wb-as-sugg", role: "group", "aria-label": a.suggestions });
    this.input = h("textarea", { class: "wb-as-input", rows: "1", "aria-label": a.placeholder, placeholder: a.placeholder,
      maxlength: "2000", spellcheck: "true" }); // prettier-ignore
    this.input.addEventListener("input", () => this.autosize());
    this.input.addEventListener("focus", () => this.unpeek());
    this.input.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
        e.preventDefault();
        this.submit();
      }
    });
    this.sendBtn = h("button", { type: "submit", class: "btn btn-primary btn-icon wb-as-send", "aria-label": a.send, title: a.send },
      icon("send")); // prettier-ignore
    this.stopBtn = h("button", { type: "button", class: "btn btn-quiet btn-icon wb-as-stop", "aria-label": a.stop, title: a.stop,
      hidden: true, onclick: () => document.dispatchEvent(new CustomEvent("bird:stop")) }, icon("stop")); // prettier-ignore
    this.form = h("form", { class: "wb-as-form", onsubmit: (e) => (e.preventDefault(), this.submit()) },
      this.input, this.stopBtn, this.sendBtn); // prettier-ignore
    this.note = h("p", { class: "wb-as-note", "aria-live": "polite" });
    this.say = h("p", { class: "wb-live", "aria-live": "polite" });
    this.grab = h("button", { type: "button", class: "wb-as-grab", "aria-label": a.grab, "aria-expanded": "true",
      onclick: () => this.setCollapsed(!this.root.classList.contains("is-collapsed")) }, h("span", { "aria-hidden": "true" })); // prettier-ignore
    const head = h("header", { class: "wb-as-head" },
      h("span", { class: "wb-as-badge", "aria-hidden": "true" }, icon("spark")),
      h("div", { class: "wb-as-titles" },
        h("h3", { class: "wb-as-title", id: "wb-as-title", text: a.title }),
        h("p", { class: "wb-as-sub", text: a.sub })),
      h("button", { type: "button", class: "btn btn-quiet btn-icon wb-as-close", "aria-label": a.close, title: `${a.close} (Ctrl+I)`,
        onclick: () => this.v.togglePanel(false) }, icon("cross"))); // prettier-ignore
    this.resizer = h("div", { class: "wb-as-resize", role: "separator", tabindex: "0", "aria-orientation": "vertical",
      "aria-label": a.resize, "aria-valuemin": "300", "aria-valuemax": "560", "aria-valuenow": "380" }); // prettier-ignore
    this.resizer.addEventListener("pointerdown", (e) => this.dragStart(e));
    this.resizer.addEventListener("keydown", (e) => {
      const d = e.key === "ArrowLeft" ? 24 : e.key === "ArrowRight" ? -24 : 0;
      if (!d) return;
      e.preventDefault();
      this.setWidth(this.width() + d);
    });
    this.root = h("aside", { class: "wb-assist", id: "wb-assist", "aria-labelledby": "wb-as-title", lang: this.lang },
      this.resizer, this.grab, head, this.log,
      h("div", { class: "wb-as-foot" }, this.chipRow, this.sugg, this.form, this.note), this.say); // prettier-ignore
    this.root.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation(); // the panel closes, never the workbook
        this.v.togglePanel(false);
      }
    });
    const saved = readW();
    if (saved) this.setWidth(saved, false);
  }

  width() {
    return this.root.getBoundingClientRect().width || 360;
  }

  setWidth(px, keep = true) {
    const v = Math.max(300, Math.min(560, Math.round(px)));
    this.root.style.setProperty("--wb-asw", `${v}px`); // its own width: the viewer's column is « auto »
    this.resizer.setAttribute("aria-valuenow", String(v));
    if (keep) writeW(v);
  }

  dragStart(e) {
    if (e.button !== 0) return;
    e.preventDefault();
    const x0 = e.clientX;
    const w0 = this.width();
    const move = (ev) => this.setWidth(w0 + (x0 - ev.clientX), false);
    const up = (ev) => {
      this.setWidth(w0 + (x0 - ev.clientX));
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  }

  setCollapsed(on) {
    this.unpeek();
    this.root.classList.toggle("is-collapsed", on);
    this.grab.setAttribute("aria-expanded", String(!on));
  }

  mount() {
    document.addEventListener("bird:turn", this.onTurn);
    requestAnimationFrame(() => this.resizer.setAttribute("aria-valuenow", String(Math.round(this.width()))));
    this.redraw();
    this.selectionChanged();
    this.syncBusy();
  }

  unmount() {
    document.removeEventListener("bird:turn", this.onTurn);
  }

  focus() {
    this.input.focus({ preventScroll: true });
  }

  autosize() {
    this.input.style.height = "auto";
    this.input.style.height = `${Math.min(this.input.scrollHeight, 140)}px`;
  }

  // ---------------------------------------------------------------- the selection: chip and suggestions
  selectionChanged() {
    const ctx = this.v.selectionContext();
    this.ctx = ctx;
    const a = this.a;
    const chip = ctx && K.selectionChip(ctx.sheet, ctx.sel);
    this.chip = chip;
    if (chip && this.useSel) {
      this.chipRow.replaceChildren(h("span", { class: "wb-as-chip", title: chip.full },
        icon("make_sheet"), h("span", { class: "wb-as-chiptext", text: chip.label }),
        h("button", { type: "button", class: "wb-as-chipx", "aria-label": fill(a.chipRemove, { range: chip.label }),
          onclick: () => { this.useSel = false; this.selectionChanged(); this.focus(); } }, icon("cross"))), // prettier-ignore
        // a turn carries every range of a Ctrl + click selection (the active one, and « ranges »): the chip says
        // so in plain words — nothing is sent as the request's range that the chip does not show
        ctx.extra > 0 ? h("span", { class: "wb-as-chipnote", role: "note", text: ctx.extra === 1 ? a.chipOnlyOne : fill(a.chipOnly, { n: ctx.extra }) }) : null);
      this.input.placeholder = a.placeholder;
    } else {
      this.chipRow.replaceChildren(h("span", { class: "wb-as-chip is-all" }, icon("make_sheet"), h("span", { text: a.chipAll })),
        chip ? h("button", { type: "button", class: "wb-as-chipback", text: a.chipBack,
          onclick: () => { this.useSel = true; this.selectionChanged(); this.focus(); } }) : null); // prettier-ignore
      this.input.placeholder = a.placeholderAll;
    }
    const keys = chip && this.useSel ? K.selectionHints(ctx) : [];
    this.sugg.replaceChildren(...keys.map((k) => h("button", { type: "button", class: "wb-as-sug", "data-sugg": k,
      text: this.w.sugg[k], onclick: () => this.suggest(k) }))); // prettier-ignore
    this.sugg.hidden = !keys.length;
  }

  /** What the next request is about: the selection (the button at its corner, « Utiliser la sélection ») or the
   * whole workbook (the bar's « Demander à Bird », the chip's ×). */
  scopeTo(sel) {
    this.useSel = !!sel;
    this.selectionChanged();
  }

  suggest(key) {
    const text = this.w.suggAsk[key];
    if (key === "addColumn") {
      // a calculated column needs its name and formula: the request is started, the person finishes it
      this.input.value = text;
      this.autosize();
      this.focus();
      this.input.setSelectionRange(text.length, text.length);
      return;
    }
    this.send(text);
  }

  // ---------------------------------------------------------------- sending (app.js `bird:send-scoped`)
  submit() {
    const text = this.input.value.trim();
    if (!text) return;
    if (this.send(text)) {
      this.input.value = "";
      this.autosize();
    }
  }

  /** `scoped`: false for a next step of the harness (« Corriger les 11 points restants »: the workbook, never cut to the
   * selection); `scope`: the scope a turn was first asked with (« Réessayer »). */
  send(text, { scoped = true, scope = null } = {}) {
    const chip = scoped && this.useSel ? this.chip : null;
    const sheet = scope?.sheet || this.ctx?.sheet || this.v.sheet?.name;
    const range = scope ? scope.range : chip?.range;
    // a selection in several parts (Ctrl + click): every range goes with the turn, the active one last
    const many = !scope && chip && this.v.extra?.length ? this.v.ranges().map((x) => K.rangeName("", x)) : scope?.ranges || [];
    const detail = { text, scope: { kind: "workbook", name: this.name, sheet, ...(range ? { range } : {}),
      ...(range && many.length > 1 ? { ranges: many } : {}) } }; // prettier-ignore
    document.dispatchEvent(new CustomEvent("bird:send-scoped", { detail }));
    const a = this.a;
    if (detail.status === "sent" || detail.status === "queued") {
      const last = state.conv?.turns?.[state.conv.turns.length - 1];
      if (last?.role === "assistant") this.live.add(last.id);
      this.note.textContent = "";
      this.redraw();
      this.syncBusy(true);
      return true;
    }
    const why = { busy: a.busy, offline: a.offline, confirm: a.confirmWait, editing: a.editing, lost: a.lost, quota: a.quota }[detail.status] || a.refused;
    this.note.textContent = why;
    return false;
  }

  syncBusy(force = null) {
    const busy = force ?? !!state.busy;
    this.root.classList.toggle("is-busy", busy);
    this.stopBtn.hidden = !busy;
    this.sendBtn.hidden = busy;
  }

  // ---------------------------------------------------------------- drawing the panel's exchanges
  redraw() {
    const pairs = K.panelTurns(state.conv?.turns, this.name);
    if (!pairs.length) {
      this.log.replaceChildren(this.empty);
      this.drawn.clear();
      return;
    }
    const nodes = [];
    this.drawn.clear();
    for (const [u, t] of pairs) {
      nodes.push(this.userNode(u));
      if (t) {
        const el = this.turnNode(t);
        this.drawn.set(t.id, el);
        nodes.push(el);
      }
    }
    this.log.replaceChildren(...nodes);
    this.scrollEnd();
  }

  scrollEnd() {
    requestAnimationFrame(() => (this.log.scrollTop = this.log.scrollHeight));
  }

  turnChanged(turn) {
    if (!turn || turn.role !== "assistant") return;
    const turns = state.conv?.turns || [];
    const i = turns.indexOf(turn);
    const u = turns[i - 1];
    if (!(u?.scope?.kind === "workbook" && u.scope.name === this.name)) return;
    const old = this.drawn.get(turn.id);
    if (!old) return this.redraw();
    const near = this.log.scrollHeight - this.log.scrollTop - this.log.clientHeight < 120;
    const was = old.getAttribute("aria-busy") === "true";
    const el = this.turnNode(turn);
    // the same article, its content renewed (never a new node in the log while it streams)
    old.className = el.className;
    old.setAttribute("aria-busy", el.getAttribute("aria-busy"));
    old.replaceChildren(...el.childNodes);
    const done = turn.status !== "running";
    if (done) this.syncBusy(false);
    if (near || this.live.has(turn.id)) this.scrollEnd(); // an answer asked here stays in view as it grows
    if (done && was && this.live.has(turn.id) && !K.cardOf(turn)?.patch?.applied) {
      const said = old.querySelector(".wb-as-md")?.textContent?.trim() || "";
      if (said) this.tell(said.slice(0, 300)); // the answer read once, when it is complete
    }
    this.adopt(turn);
  }

  userNode(u) {
    const sc = u.scope || {};
    return h("div", { class: "wb-as-msg is-wbuser" },
      sc.range ? h("span", { class: "wb-as-mchip" }, `${sc.range} · ${sc.sheet}`) : null,
      h("p", { class: "wb-as-bubble", text: u.content })); // prettier-ignore
  }

  turnNode(t) {
    const a = this.a;
    const card = K.cardOf(t);
    const kids = [];
    const running = t.status === "running";
    const text = t.answer?.content || t.text || "";
    if (running && !text && !card) {
      const step = [...(t.steps || [])].reverse().find((s) => s.label || s.summary);
      kids.push(h("p", { class: "wb-as-working" }, h("span", { class: "wb-as-dots", "aria-hidden": "true" }, h("i"), h("i"), h("i")),
        h("span", { text: step?.summary || step?.label || a.working }))); // prettier-ignore
    }
    if (text) {
      const md = h("div", { class: "wb-as-md" });
      md.innerHTML = renderMarkdown(running ? stabilize(text) : text); // escaped by the renderer (markdown.js)
      kids.push(md);
    }
    const turns = state.conv?.turns || [];
    const u = turns[turns.indexOf(t) - 1];
    if (card) kids.push(this.cardNode(card, u?.scope || null, t.id, text));
    if (t.status === "error") {
      // the same question again, on the range it was asked about (not the selection as it is now)
      const asked = u?.content || "";
      kids.push(h("p", { class: "wb-as-error" }, icon("alert"), h("span", { text: a.error }),
        asked ? h("button", { type: "button", class: "btn btn-quiet wb-btn wb-as-retry", onclick: () => this.send(asked, { scope: u.scope }) },
          icon("retry"), h("span", { text: a.retry })) : null)); // prettier-ignore
    }
    if (t.status === "stopped") kids.push(h("p", { class: "wb-as-small", text: a.stopped }));
    if (!running) {
      const next = (card?.next || []).slice(0, 3);
      if (next.length)
        kids.push(h("div", { class: "wb-as-next", role: "group", "aria-label": a.next },
          next.map((n) => h("button", { type: "button", class: "wb-as-sug", text: n.label, onclick: () => this.send(n.ask || n.label, { scoped: false }) })))); // prettier-ignore
      if (hasEnergy(t.usage))
        kids.push(h("p", { class: "wb-as-energy", title: a.energy }, icon("leaf"),
          h("span", { text: fmtEnergy(t.usage.energy_wh, t.usage.energy_kind) }))); // prettier-ignore
    }
    return h("article", { class: `wb-as-msg is-bird${running ? " is-running" : ""}`, "data-turn": t.id,
      "aria-busy": running ? "true" : "false" }, kids); // prettier-ignore
  }

  // ---------------------------------------------------------------- the harness's card, compact
  cardNode(card, scope, tid = "", said = "") {
    const parts = [];
    if (card.error)
      parts.push(h("p", { class: "wb-as-error" }, icon("alert"), h("span", { text: fill(this.w.refused, { why: card.error }) })));
    // « Rien à changer », « Aucun point corrigeable »: once, when the answer does not already say it
    const same = card.unchanged ? fill(this.w.unchanged, { where: card.unchanged }) : card.nofix ? fill(this.w.nofix, { where: card.nofix }) : "";
    if (same && !said.includes(card.unchanged || card.nofix))
      parts.push(h("p", { class: "wb-as-small wb-as-same" }, icon("check"), h("span", { text: same })));
    if (card.patch?.applied) parts.push(this.appliedNode(card));
    else if (card.patch?.confirm) {
      const done = settled.get(tid);
      if (done === "skipped") parts.push(h("p", { class: "wb-as-small", text: this.a.skipped }));
      else parts.push(done ? this.appliedNode(done) : this.confirmNode(card, tid));
    }
    if (card.explain) parts.push(this.explainNode(card));
    if (card.query) parts.push(this.queryNode(card));
    if (card.calc) parts.push(this.calcNode(card));
    if (card.intent === "audit" && !card.nofix) parts.push(this.auditNode(card, scope));
    return h("div", { class: "wb-as-card" }, parts);
  }

  countText(diff) {
    const n = K.diffCount(diff);
    const a = this.a;
    return n === 0 ? a.noCells : n === 1 ? a.nCell1 : fill(a.nCells, { n: K.fmtNumber(n, this.lang, 0) });
  }

  appliedNode(card) {
    const a = this.a;
    const p = card.patch;
    const chart = (p.ops?.ops || []).find((o) => o.op === "add_chart");
    const lines = (p.lines || []).slice(0, SHOW_LINES);
    const box = h("div", { class: "wb-as-change", "data-patch": p.id });
    const draw = () => {
      // read from the file's log (kept with the file): « Annuler » for its last version only, « Rétablir » for one
      // undone that would be the next version again; an older version goes back through the versions menu
      const now = K.patchState(this.v.att, p.id, card.version);
      const undone = now === "undone";
      const head = h("p", { class: "wb-as-ver" },
        h("span", { class: `wb-chip wb-ver${undone ? " is-wboff" : ""}`, text: fill(this.w.version, { n: card.version }) }),
        h("strong", { text: chart && !K.diffCount(p.diff) ? fill(a.chart, { sheet: opSheet(p.ops, this.v.sheet?.name) }) : this.countText(p.diff) })); // prettier-ignore
      const list = h("ul", { class: "wb-as-lines" }, lines.map((x) => h("li", null, icon("check"), h("span", { text: x }))));
      const show = h("button", { type: "button", class: "btn btn-quiet wb-btn", onclick: () => this.v.showChange(p.diff, chart && opSheet(p.ops)) },
        icon("eye"), h("span", { text: a.show })); // prettier-ignore
      const undo = now === "last" || undone
        ? h("button", { type: "button", class: "btn btn-quiet wb-btn", "data-act": "undo", onclick: () => this.undo(card) },
          icon(undone ? "retry" : "back"), h("span", { text: undone ? this.w.redo : a.undo }))
        : null; // prettier-ignore
      box.replaceChildren(head, list, h("div", { class: "wb-row" }, undone || now === "out" ? null : show, undo));
    };
    draw();
    box._redraw = draw;
    return box;
  }

  confirmNode(card, tid = "") {
    const a = this.a;
    const p = card.patch;
    const box = h("div", { class: "wb-as-change is-confirm" });
    const preview = h("button", { type: "button", class: "btn btn-quiet wb-btn", text: a.preview });
    const apply = h("button", { type: "button", class: "btn btn-primary wb-btn", text: a.apply });
    const skip = h("button", { type: "button", class: "btn btn-quiet wb-btn", text: a.skip });
    const lock = (on) => (preview.disabled = apply.disabled = skip.disabled = on);
    preview.addEventListener("click", async () => {
      lock(true);
      try {
        this.previewRes = await this.v.previewPatch(p.ops);
        this.previewRes._for = p.id;
        box.querySelector(".wb-as-count")?.remove();
        preview.after(h("span", { class: "wb-as-count", text: this.countText(this.previewRes.diff) }));
        this.collapsePeek(box);
      } catch (err) {
        toast(fill(this.w.refused, { why: err.message }), "error");
      } finally {
        lock(false);
      }
    });
    apply.addEventListener("click", async () => {
      lock(true);
      try {
        // the dry run of « Aperçu » when it still follows the file's log (no edit, undo or change since), else again
        const fresh = this.previewRes?._for === p.id && this.previewRes.version === K.logOf(this.v.att).length + 2;
        const res = fresh ? this.previewRes : await this.v.previewPatch(p.ops, { show: false });
        this.previewRes = null;
        if (!K.appendPatch(this.v.att, res.patch, res.version)) throw new Error(this.w.fileGone);
        this.v.saveLog();
        await this.v.after(res, { scrollTo: true });
        const applied = { ...card, version: res.version, patch: { ...p, applied: true, confirm: null, id: res.patch.id,
          ops: res.patch, lines: res.lines, diff: res.diff, steps: res.steps }, next: res.next }; // prettier-ignore
        // the change consented to, replayed step by step like any other (« voir Bird agir »)
        if (res.steps?.length) this.v.replay({ steps: res.steps, onUndo: () => this.undoTurn(applied) }, res.diff?.changed);
        if (tid) settled.set(tid, applied);
        const node = this.appliedNode(applied);
        box.replaceWith(node);
        this.collapsePeek(node);
        this.refocus(node); // the focus stays in the card, on its new « Annuler »
        this.tell(fill(a.applied, { n: res.version, what: this.countText(res.diff) }));
      } catch (err) {
        lock(false);
        toast(fill(this.w.refused, { why: err.message }), "error");
      }
    });
    skip.addEventListener("click", () => {
      if (this.previewRes?._for === p.id) {
        this.previewRes = null;
        this.v.endPreview();
      }
      if (tid) settled.set(tid, "skipped");
      box.replaceChildren(h("p", { class: "wb-as-small", text: a.skipped }));
      this.focus(); // the pressed button is gone: the message box
    });
    box.append(
      h("p", { class: "wb-as-ver" }, icon("alert"), h("strong", { text: a.confirm })),
      h("ul", { class: "wb-as-lines" }, (p.lines || []).slice(0, SHOW_LINES).map((x) => h("li", null, h("span", { text: x })))),
      h("div", { class: "wb-row" }, preview, apply, skip),
    );
    return box;
  }

  /** One figure of the selected cells: the value, and the range as a button that shows it in the grid. */
  calcNode(card) {
    const c = card.calc;
    const first = String(c.range).split(",")[0].trim();
    return h("div", { class: "wb-as-calc" },
      h("p", { class: "wb-as-calc-head" }, h("span", { text: c.label }),
        h("button", { type: "button", class: "wb-as-ref", text: c.range, title: this.w.showIn, onclick: () => this.v.goTo(first) })),
      h("p", { class: "wb-calc-value" }, h("strong", { text: c.text ?? K.fmtNumber(c.value, this.lang) })),
      h("p", { class: "wb-as-small", text: fill(this.w.calcCount, { numbers: K.fmtNumber(c.numbers, this.lang, 0), cells: K.fmtNumber(c.cells, this.lang, 0) }) })); // prettier-ignore
  }

  explainNode(card) {
    const w = this.w;
    return h("div", { class: "wb-as-explain" }, (card.explain.cells || []).slice(0, 3).map((c) =>
      h("div", { class: "wb-as-cell" },
        h("button", { type: "button", class: "wb-as-ref", text: c.ref, title: w.showIn, onclick: () => this.v.goTo(c.ref) }),
        c.formula ? h("code", { class: "wb-f", text: c.formula }) : null,
        h("p", { class: `wb-as-val${c.error ? " is-error" : ""}` }, h("span", { class: "wb-muted", text: `${w.value} : ` }), h("strong", { text: c.text })),
        c.precedents?.length ? h("ul", { class: "wb-as-prec" }, c.precedents.slice(0, PRECEDENTS).map((p) =>
          h("li", null, h("span", { class: "wb-ref", text: p.ref }), h("span", { text: p.text })))) : null))); // prettier-ignore
  }

  queryNode(card) {
    const q = card.query;
    const lang = this.lang;
    const fmt = (v) => (typeof v === "number" ? K.fmtNumber(v, lang) : v == null ? "" : String(v));
    const rows = (q.rows || []).slice(0, QUERY_ROWS);
    return h("div", { class: "wb-as-query" },
      h("p", { class: "wb-as-qtitle", text: q.title }),
      h("div", { class: "wb-qwrap", tabindex: "0", role: "region", "aria-label": q.title },
        h("table", { class: "wb-qtable" },
          h("thead", null, h("tr", null, (q.columns || []).map((c) => h("th", { scope: "col", text: c })))),
          h("tbody", null, rows.map((r) => h("tr", null, r.map((v) => h("td", { class: typeof v === "number" ? "is-wbnum" : "", text: fmt(v) }))))))),
      (q.rows || []).length > QUERY_ROWS ? h("p", { class: "wb-as-small", text: fill(this.w.more, { n: q.rows.length - QUERY_ROWS }) }) : null,
      h("p", { class: "wb-cite" }, icon("shield"), h("span", { text: fill(this.a.sources, { range: q.source }) }))); // prettier-ignore
  }

  auditNode(card, scope) {
    const a = this.a;
    const items = card.audit?.items || [];
    // the points inside the selection the turn was about (all of them when it named none)
    const [p0, p1] = String(scope?.range || "").split(":");
    const r0 = K.parseRef(p0);
    const r1 = K.parseRef(p1 || p0);
    const sel = r0 && r1 ? { r0: r0.r, c0: r0.c, r1: r1.r, c1: r1.c } : null;
    const inside = (f) => !sel || K.selectionHints({ sheet: scope.sheet, sel, findings: [f] }).includes("errors");
    const mine = items.filter(inside);
    const list = mine.length ? mine : items;
    return h("div", { class: "wb-as-audit" },
      h("p", { class: "wb-as-ver" }, icon("alert"),
        h("strong", { text: mine.length ? fill(a.findings, { n: mine.length }) : sel ? a.noFindings : card.audit?.line || "" })),
      h("ul", { class: "wb-as-findings" }, list.slice(0, 6).map((f) => h("li", null,
        h("button", { type: "button", class: "wb-as-ref", text: f.id, title: f.range, onclick: () => this.v.goTo(f.range) }),
        h("span", { text: f.text }))))); // prettier-ignore
  }

  // ---------------------------------------------------------------- acting on the grid
  /** A change the harness applied in a turn asked from this panel: into the file's log (once), then onto the grid,
   * Bird's steps replayed there (« voir Bird agir »). `given`: the card of the stream's ``act`` event (workbook.js),
   * which comes before the answer is written; the turn's own card later finds it adopted. */
  async adopt(turn, given = null) {
    if (!this.live.has(turn.id)) return;
    const card = given || K.cardOf(turn);
    const p = card?.patch;
    if (!p?.applied || !p.ops) return;
    const key = `${p.id}:${card.version}`;
    if (this.adopted.has(key)) return;
    this.adopted.add(key);
    if (K.appendPatch(this.v.att, { ...p.ops, id: p.id }, card.version)) this.v.saveLog();
    const chart = (p.ops.ops || []).some((o) => o.op === "add_chart");
    const steps = Array.isArray(p.steps) && p.steps.length ? p.steps : null;
    const act = steps ? { steps, onUndo: () => this.undoTurn(card) } : null;
    await this.v.reload({ changed: p.diff?.changed, at: chart ? null : p.diff?.cells?.[0], chartSheet: chart ? opSheet(p.ops) : null, act });
    const box = this.drawn.get(turn.id)?.querySelector(`[data-patch="${p.id}"]`);
    box?._redraw?.(); // its « Annuler » follows the log
    this.collapsePeek(box); // the card (count, Voir, Annuler) in view once the grid is drawn again
    this.tell(fill(this.a.applied, { n: card.version, what: chart && !K.diffCount(p.diff) ? fill(this.a.chart, { sheet: opSheet(p.ops) }) : this.countText(p.diff) }));
  }

  /** « Annuler ce tour » of the replay's summary card: the same undo as the card's « Annuler »; true once undone. */
  async undoTurn(card) {
    if (K.patchState(this.v.att, card.patch.id, card.version) !== "last") return false;
    await this.undo(card);
    return K.patchState(this.v.att, card.patch.id, card.version) === "undone";
  }

  async undo(card) {
    const p = card.patch;
    const a = this.a;
    const att = this.v.att;
    if (K.patchState(att, p.id, card.version) === "undone") {
      if (!K.appendPatch(att, { ...p.ops, id: p.id }, card.version, { redo: true })) return toast(this.w.fileGone, "info");
      this.v.saveLog();
      await this.v.reload({ changed: p.diff?.changed });
      this.tell(fill(a.applied, { n: card.version, what: this.countText(p.diff) }));
    } else {
      // only the last version can be undone from here; an older one goes back through the versions menu
      if (!K.undoPatch(att, p.id)) return toast(fill(a.restore, { n: card.version - 1 }), "info");
      this.v.saveLog();
      await this.v.reload();
      this.tell(fill(a.undone, { n: card.version, m: card.version - 1 }));
    }
    this.redraw();
    this.refocus(this.log.querySelector(`[data-patch="${p.id}"]`));
  }

  /** The cards' « Annuler » / « Rétablir » again from the log (after Ctrl+Z on the grid, a version restored). */
  syncCards() {
    for (const box of this.log.querySelectorAll("[data-patch]")) box._redraw?.();
  }

  /** The focus after a button it was on is drawn again: the same action in `box`, else the message box. */
  refocus(box) {
    const btn = box?.querySelector('[data-act="undo"]');
    if (btn) btn.focus({ preventScroll: false });
    else this.focus();
  }

  /** A phone: after a change or a preview, the bottom sheet goes down to a low height (its last card still in view,
   * workbook.css « is-peek ») so the grid shows what changed; it grows back when the person types or drags it. */
  collapsePeek(box = null) {
    this.root.classList.add("is-peek");
    if (box) this.reveal(box);
    else this.scrollEnd();
  }

  /** The log scrolled to a card: its top, or its actions (the bottom: « Appliquer », « Annuler ») when the card is
   * taller than the log. */
  reveal(box) {
    requestAnimationFrame(() => {
      if (!box.isConnected) return;
      const b = box.getBoundingClientRect();
      const l = this.log.getBoundingClientRect();
      this.log.scrollTop += b.height + 16 > l.height ? b.bottom - l.bottom + 8 : b.top - l.top - 8;
    });
  }

  tell(msg) {
    this.say.textContent = msg;
    announce(msg);
  }
}
