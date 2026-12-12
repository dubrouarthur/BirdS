// Lazy workbook card and virtual grid. The browser keeps the file and its patch log with the attachment.
// Each request replays that log on a stateless server.
import { activeMode, announce, button, h, icon, state, toast } from "./core.js";
import { renderChart2 } from "./charts2.js";
import { retryAfter } from "./errors.js";
import * as lazy from "./lazy.js"; // the canvas, which hosts the grid beside the chat
import * as K from "./workbook-core.js";

const { L, fill } = K;
const ROW_H = 28;
const ROW_H_PHONE = 36;
const HEAD_W = 46; // the row numbers' column (wider past 9 999 rows: see headW)
const DIFF_MAX = 12;
const QUERY_ROWS = 50;

let cssReady = null;
function ensureCss() {
  if (cssReady || typeof document === "undefined") return cssReady;
  const href = new URL("./workbook.css", import.meta.url).href;
  if (document.querySelector(`link[href="${href}"]`)) return (cssReady = Promise.resolve());
  cssReady = new Promise((done) => {
    const link = Object.assign(document.createElement("link"), { rel: "stylesheet", href });
    link.onload = link.onerror = () => done();
    document.head.append(link);
  });
  return cssReady;
}

// ---- the look of a cell (« Mise en forme ») and of the selection, as classes: the grid draws what the file holds
const SEL_CLASSES = ["is-wbsel", "is-wbcur", "sel-t", "sel-b", "sel-l", "sel-r"];
/** `edges`: K.rangeEdges (null: not selected). */
function selClass(edges, cur) {
  if (edges === null) return cur ? " is-wbcur" : "";
  let out = " is-wbsel";
  for (const k of edges) out += ` sel-${k}`;
  return cur ? `${out} is-wbcur` : out;
}
function lookClass(look) {
  return `${look.i ? " is-ital" : ""}${look.u ? " is-under" : ""}${look.al ? ` al-${look.al}` : ""}`;
}
/** The file's fill and text colour on a cell (K.cellColors: readable on both themes). */
function paintLook(el, look) {
  const col = K.cellColors(look);
  if (col.bg) {
    el.classList.add("has-bg");
    el.style.setProperty("--wbbg", col.bg);
  }
  if (col.fg) {
    el.classList.add("has-fg");
    el.style.setProperty("--wbfg", col.fg);
    if (col.fgDark) el.style.setProperty("--wbfgd", col.fgDark);
  }
}
const GLYPHS = {
  left: '<path d="M3 5h14M3 9h9M3 13h14M3 17h9"/>',
  center: '<path d="M3 5h14M5.500 9h9M3 13h14M5.500 17h9"/>',
  right: '<path d="M3 5h14M8 9h9M3 13h14M8 17h9"/>',
  wrap: '<path d="M3 5h14M3 10h11.500a2.500 2.500 0 0 1 0 5H11M3 15h4.500"/><path d="M12.500 13l-2 2 2 2"/>',
  fill: '<path d="M9 3.500l6 6-5 5a1.800 1.800 0 0 1-2.500 0L4.500 11.500a1.800 1.800 0 0 1 0-2.500z"/><path d="M5 10.500h9.500M16.500 13.500s1.500 1.800 1.500 2.800a1.500 1.500 0 0 1-3 0c0-1 1.500-2.800 1.500-2.800z"/>',
  more: '<path d="M3 15.500h.010M6 15.500h.010"/><path d="M9.500 9h3.500v6.500H9.500zM15 9h3v6.500h-3z"/><path d="M3 6h7M7.500 3.500L10 6 7.500 8.500"/>',
  fewer: '<path d="M3 15.500h.010M6 15.500h.010"/><path d="M9.500 9h3.500v6.500H9.500z"/><path d="M10 6H3M5.500 3.500L3 6l2.500 2.500"/>',
  clear: '<path d="M8.500 4h7l-4.500 9M5 16h8"/><path d="M4 4l12 12" />',
  format: '<path d="M4 16l4.500-12h1L14 16M5.700 12h6.600"/><path d="M15 6.500l2 2M17 6.500l-2 2" />',
};
/** A small icon of the format bar (the same 20 × 20 stroke as core.js icons). */
function glyph(name) {
  const wrap = document.createElement("span");
  wrap.innerHTML = `<svg class="icon" viewBox="0 0 20 20" aria-hidden="true" focusable="false">${GLYPHS[name]}</svg>`;
  return wrap.firstChild;
}

const langOf = (card) => (card?.lang === "en" ? "en" : state.prefs?.lang === "en" ? "en" : "fr");
// The grid and cards share a log on the original delivery, scoped to this conversation.
function record(name) {
  const active = viewer?.att;
  if (active?.workbookSource && active.name === name && K.deliveredFile(state.conv, name, K.workbookFileOf(active))) return active;
  const attached = state.conv?.attachments?.find(a => a.name === name);
  if (attached) return attached;
  const file = K.deliveredFile(state.conv, name);
  return file ? K.workbookRecord(file) : null;
}
/** The record of a delivered version: the answer's file as the grid reads it. */
function deliveredRecord(got, family, source = null) {
  const file = K.deliveredFile(state.conv, got.name, source, got.data);
  return file ? K.workbookRecord(file, got.version, family)
    : { name: got.name, content: got.data, encoding: "base64", delivered: { version: got.version, family } };
}
const usable = (att) => att && att.content && !att.lost;
const save = () => document.dispatchEvent(new CustomEvent("bird:saveconv"));
const ask = (text) => document.dispatchEvent(new CustomEvent("bird:ask", { detail: text }));

function headers() {
  const out = { "Content-Type": "application/json" };
  if (activeMode() !== "demo" && state.prefs?.access) out["X-Bird-Access"] = state.prefs.access;
  return out;
}

// Reuse the encoded file across scroll requests. Sheet, row bounds and edits always travel afresh.
const files = new WeakMap();
function body(att, lang, extra = {}) {
  const { name, content, encoding = "text" } = att;
  const params = { name, encoding, lang, patches: K.logOf(att), ...extra };
  if (content.length < 250000) return JSON.stringify({ ...params, content });
  if (files.get(att)?.content !== content) {
    files.set(att, { content, blob: new Blob([JSON.stringify(content)]) });
  }
  return new Blob(['{"content":', files.get(att).blob, ",", JSON.stringify(params).slice(1)]);
}

// A 429 applies to all workbook routes. Honour the server's deadline without replaying
// the user's edits, repeating the upload or scheduling a background retry.
const waitUntil = new WeakMap();
function rateError(seconds, lang) {
  const err = new Error(fill(L(lang).rateWait, { n: seconds }));
  err.retryAfter = seconds;
  return err;
}

async function call(path, att, lang, extra, signal) {
  const key = state.conv || K.workbookFileOf(att) || att;
  const remaining = Math.ceil(((waitUntil.get(key) || 0) - Date.now()) / 1000);
  if (remaining > 0) throw rateError(remaining, lang);
  const res = await fetch(`/api/workbook/${path}`, {
    method: "POST",
    headers: headers(),
    signal,
    body: body(att, lang, extra),
  });
  if (!res.ok) {
    let msg = String(res.status);
    let wait;
    try {
      const data = await res.json();
      msg = data.detail?.message || data.error?.message || msg;
      wait = data.detail?.retry_after ?? data.retry_after;
    } catch {
      /* not JSON */
    }
    if (res.status === 429) {
      const seconds = retryAfter(res.headers.get("Retry-After") || wait);
      waitUntil.set(key, Math.max(waitUntil.get(key) || 0, Date.now() + seconds * 1000));
      throw rateError(seconds, lang);
    }
    throw new Error(msg);
  }
  return res;
}

async function applyEdit(att, lang, args) {
  const base = att.wb?.patches;
  const res = await (await call("apply", att, lang, args)).json();
  if (base !== att.wb?.patches || (res.ok && !args.dry_run && !K.appendPatch(att, res.patch, res.version)))
    throw new Error(L(lang).busyEdit);
  return res;
}

/** Chat and Livrables export the same edited version as the grid. */
export async function downloadWorkbook(file, lang = langOf({})) {
  if (!file?.data || !K.deliveredFile(state.conv, file.name, file)) return toast(L(lang).fileGone, "info");
  return download(K.workbookRecord(file), lang);
}

async function download(att, lang, fmt = "xlsx", sheet = null) {
  const w = L(lang);
  try {
    const res = await call("export", att, lang, { fmt, ...(sheet ? { sheet } : {}) });
    const blob = await res.blob();
    const name = decodeURIComponent(res.headers.get("X-Bird-Name") || `classeur.${fmt}`);
    const url = URL.createObjectURL(blob);
    const a = h("a", { href: url, download: name, hidden: true });
    (document.querySelector("dialog.wb-viewer[open]") || document.body).append(a); // never inert under the modal grid
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 4000);
    let report = {};
    try {
      report = JSON.parse(atob(res.headers.get("X-Bird-Report") || "") || "{}");
    } catch {
      report = {};
    }
    const lost = K.preservationLines({ lost: report.lost }, lang);
    toast(fill(w.download_ok, { name }) + (lost.length ? ` — ${lost[0]}` : ""), lost.length ? "info" : "ok");
  } catch (err) {
    toast(String(err.message || err), "error");
  }
}

// — the card

function chip(text, cls = "") {
  return h("span", { class: `wb-chip ${cls}`.trim(), text });
}

function downloadMenu(att, lang, sheet) {
  const w = L(lang);
  const menu = h("details", { class: "wb-dl" },
    h("summary", { class: "btn btn-quiet wb-btn", "aria-label": w.download, title: w.download }, icon("download"), h("span", { text: w.download })),
    h("div", { class: "wb-dl-menu", role: "menu" },
      h("button", { type: "button", role: "menuitem", class: "wb-dl-item", text: w.xlsx,
        onclick: () => { menu.open = false; download(att, lang, "xlsx"); } }),
      h("button", { type: "button", role: "menuitem", class: "wb-dl-item", text: w.csv,
        onclick: () => { menu.open = false; download(att, lang, "csv", sheet); } }))); // prettier-ignore
  return menu;
}

function header(card, lang, att) {
  const w = L(lang);
  const can = usable(att);
  const made = card.made?.file ? card.made : null; // a workbook Bird made (make_excel, make_sheet): the Classeur's
  return h("div", { class: "wb-head" },
    h("span", { class: "wb-badge", "aria-hidden": "true" }, icon("make_sheet")),
    h("div", { class: "wb-title" },
      h("p", { class: "card-name wb-name", text: made?.title || card.name, title: card.name }),
      h("p", { class: "card-meta wb-meta", text: made ? `${w.xlsx} · ${K.statsLine(card.stats, lang)}` : K.statsLine(card.stats, lang) }),
      // « Valeurs d'exemple »: the harness found no source for the figures (workbook/made.py sample), never the model
      card.sample ? h("p", { class: "wb-sample" }, icon("info"), h("span", { text: w.sample })) : null),
    card.version > 1 ? chip(fill(w.version, { n: card.version }), "wb-ver") : null,
    h("div", { class: "wb-actions" },
      can ? h("button", { type: "button", class: `btn ${made ? "btn-outline" : "btn-quiet"} wb-btn wb-open`,
        onclick: () => (made ? openDelivered(card.name, { lang, source: K.workbookFileOf(att) }) : openViewer(card.name, { lang })) },
        icon("expand"), h("span", { text: made ? w.openIn : w.open })) : null,
      can ? downloadMenu(att, lang, card.sheets?.[0]?.name) : null)); // prettier-ignore
}

// Match the exact answer even if another answer used the same file name.
function madeRecord(card, turn) {
  const f = (Array.isArray(turn?.files) ? turn.files : []).find((x) => x?.name === card.made.file && typeof x.data === "string" && x.data);
  if (!f) return null;
  const fam = K.officeFamily(f.name);
  return deliveredRecord({ name: f.name, data: f.data, version: card.made.version || fam.n }, fam.n > 1 ? `${fam.stem}${fam.ext}` : f.name, f);
}

function formulaText(f) {
  return h("code", { class: "wb-f", text: f });
}

function diffTable(diff, lang) {
  const w = L(lang);
  const phone = typeof matchMedia === "function" && matchMedia("(max-width: 640px)").matches;
  const view = K.diffView(diff, phone ? 5 : DIFF_MAX);
  if (!view.rows.length) return h("p", { class: "wb-muted", text: w.noChange });
  const side = (s, old) => {
    const kids = [];
    if (s.f) kids.push(formulaText(s.f));
    if (s.t !== undefined && s.t !== "") kids.push(h(old ? "s" : "span", { class: "wb-val", text: s.t }));
    else if (!s.f) kids.push(h("span", { class: "wb-muted", text: "—" }));
    return h("span", { class: `wb-side${old ? " is-wbold" : ""}` }, kids);
  };
  const rows = view.rows.map((r) =>
    h("li", { class: `wb-diff-row is-${r.kind}${r.error ? " is-error" : ""}` },
      h("span", { class: "wb-ref", text: r.ref }),
      side(r.before, true),
      h("span", { class: "wb-arrow", role: "img", "aria-label": w.after, text: "→" }),
      side(r.after, false),
      r.kind === "value" && r.before.k === "s" && ["n", "d"].includes(r.after.k)
        ? chip(`${w.kind[r.before.k] || r.before.k} → ${w.kind[r.after.k] || r.after.k}`, "wb-kind") : null)); // prettier-ignore
  return h("div", { class: "wb-diff" },
    h("ul", { class: "wb-diff-list", "aria-label": w.changed }, rows),
    view.more ? h("p", { class: "wb-muted wb-more", text: fill(w.more, { n: view.more }) }) : null); // prettier-ignore
}

function lines(list) {
  return h("ul", { class: "wb-lines" }, (list || []).map((x) => h("li", null, icon("check"), h("span", { text: x }))));
}

function nextChips(card, lang) {
  const w = L(lang);
  const items = (card.next || []).slice(0, 3);
  if (!items.length) return null;
  return h("div", { class: "wb-next", role: "group", "aria-label": w.next },
    items.map((n) => h("button", { type: "button", class: "wb-next-chip", text: n.label, onclick: () => ask(n.ask || n.label) }))); // prettier-ignore
}

function editSection(card, lang, att, live, root) {
  const w = L(lang);
  const p = card.patch;
  const sec = h("section", { class: "wb-sec" });
  const showApplied = (data) => {
    const undo = h("button", { type: "button", class: "btn btn-quiet wb-btn", onclick: () => doUndo() }, icon("back"), h("span", { text: w.undo }));
    const show = h("button", { type: "button", class: "btn btn-quiet wb-btn",
      onclick: () => openViewer(card.name, { lang, at: firstChanged(data.diff), changed: data.diff?.changed }) }, icon("eye"), h("span", { text: w.showIn })); // prettier-ignore
    sec.replaceChildren(...[
      h("h4", { class: "wb-h" }, h("span", { text: fill(w.versionLong, { n: data.version }) })),
      lines(data.lines),
      data.diff?.cells?.length || !data.query ? diffTable(data.diff, lang) : null,
      data.unchecked?.length ? h("p", { class: "wb-note" }, icon("info"), h("span", { text: w.unchecked })) : null,
      usable(att) ? h("div", { class: "wb-row" }, undo, show) : null,
    ].filter(Boolean));
    const drawUndone = () => {
      const msg = fill(w.undone, { n: data.version, m: data.version - 1 });
      sec.replaceChildren(
        h("h4", { class: "wb-h" }, h("span", { text: fill(w.versionLong, { n: data.version }) }), chip(w.undo, "wb-off")),
        h("p", { class: "wb-muted", text: msg }),
        h("div", { class: "wb-row" }, h("button", { type: "button", class: "btn btn-quiet wb-btn",
          onclick: () => { if (K.appendPatch(att, data.stored, data.version, { redo: true })) { save(); refreshViewer(card.name, data.diff?.changed); showApplied({ ...data, undone: false }); announce(fill(w.saved, { n: data.version, title: data.lines[0] || "" })); } } },
          icon("retry"), h("span", { text: w.redo })))); // prettier-ignore
      root.querySelector(".wb-ver")?.classList.add("is-wboff");
      return msg;
    };
    const doUndo = () => {
      if (!att || !K.undoPatch(att, data.patchId)) return;
      save();
      refreshViewer(card.name);
      live.textContent = drawUndone();
    };
    if (data.undone) drawUndone(); // undone earlier (kept with the file): drawn again as undone, never re-applied
  };
  if (p.applied) {
    showApplied({ version: card.version, lines: p.lines, diff: p.diff, unchecked: p.unchecked, patchId: p.id, query: !!card.query,
      stored: { ...p.ops, id: p.id }, undone: !!att && K.patchState(att, p.id, card.version) === "undone" }); // prettier-ignore
  } else if (p.confirm) {
    const apply = h("button", { type: "button", class: "btn btn-primary wb-btn", text: w.apply });
    const cancel = h("button", { type: "button", class: "btn btn-quiet wb-btn", text: w.cancel });
    apply.addEventListener("click", async () => {
      if (!usable(att)) return toast(w.fileGone, "info");
      apply.disabled = cancel.disabled = true;
      try {
        const res = await applyEdit(att, lang, { patch: p.ops, confirmed: true });
        if (!res.ok) throw new Error(res.error || "");
        save();
        refreshViewer(card.name, res.diff?.changed);
        showApplied({ version: res.version, lines: res.lines, diff: res.diff, unchecked: res.unchecked,
          patchId: res.patch.id, stored: res.patch }); // prettier-ignore
        root.querySelector(".wb-head .wb-ver")?.remove();
        root.querySelector(".wb-head .wb-title")?.after(chip(fill(w.version, { n: res.version }), "wb-ver"));
        const nx = nextChips({ next: res.next }, lang);
        if (nx) root.querySelector(".wb-next")?.replaceWith(nx);
        else root.querySelector(".wb-next")?.remove();
        live.textContent = fill(w.saved, { n: res.version, title: res.lines[0] || "" });
      } catch (err) {
        apply.disabled = cancel.disabled = false;
        toast(fill(w.refused, { why: err.message }), "error");
      }
    });
    cancel.addEventListener("click", () => {
      sec.replaceChildren(h("p", { class: "wb-muted", text: w.cancel }));
    });
    sec.append(
      h("h4", { class: "wb-h", text: w.confirmQ }),
      lines(p.lines),
      h("div", { class: "wb-row" }, apply, cancel),
    );
  }
  return sec;
}

function firstChanged(diff) {
  const c = diff?.cells?.[0];
  return c ? { sheet: c.sheet, ref: c.ref } : null;
}

function auditSection(card, lang, full) {
  const w = L(lang);
  const a = card.audit || {};
  if (!a.line) return null;
  const fix = a.fixable
    ? h("button", { type: "button", class: "btn btn-quiet wb-btn wb-fixall", onclick: () => ask(w.fixAllAsk) }, icon("check"), h("span", { text: w.fixAll }))
    : null; // prettier-ignore
  if (!full)
    return h("p", { class: "wb-audit" }, icon("alert"), h("span", { text: a.line }), fix);
  const items = (a.items || []).slice(0, 8);
  return h("section", { class: "wb-sec" },
    h("h4", { class: "wb-h", text: w.auditTitle }),
    h("p", { class: "wb-audit-line", text: a.line }),
    h("ul", { class: "wb-findings" }, items.map((f) =>
      h("li", { class: `wb-finding is-${f.code.toLowerCase()}` }, chip(f.id, "wb-fid"), h("span", { text: f.text })))),
    (a.items || []).length > 8 ? h("p", { class: "wb-muted", text: fill(w.more, { n: a.items.length - 8 }) }) : null,
    fix ? h("div", { class: "wb-row" }, fix) : null); // prettier-ignore
}

function explainSection(card, lang) {
  const w = L(lang);
  const ex = card.explain;
  if (!ex) return null;
  return h("section", { class: "wb-sec" }, (ex.cells || []).map((c) =>
    h("div", { class: "wb-explain" },
      h("h4", { class: "wb-h", text: fill(w.explain, { ref: c.ref }) }),
      c.formula ? h("p", { class: "wb-fline" }, formulaText(c.formula)) : null,
      h("p", { class: `wb-value${c.error ? " is-error" : ""}` }, h("span", { class: "wb-muted", text: `${w.value} : ` }), h("strong", { text: c.text })),
      c.unchecked ? h("p", { class: "wb-note" }, icon("info"), h("span", { text: w.unchecked })) : null,
      c.precedents?.length ? h("div", { class: "wb-prec" },
        h("p", { class: "wb-muted", text: w.precedents }),
        h("ul", { class: "wb-prec-list" }, c.precedents.slice(0, 12).map((p) =>
          h("li", null, h("span", { class: "wb-ref", text: p.ref }), h("span", { text: p.text }))))) : null))); // prettier-ignore
}

/** One figure of a range (« somme de la sélection »): the value Bird computed, the cells it read. */
function calcSection(card, lang) {
  const w = L(lang);
  const c = card.calc;
  if (!c) return null;
  return h("section", { class: "wb-sec wb-calc" },
    h("h4", { class: "wb-h" }, h("span", { text: c.label }), h("span", { class: "wb-ref wb-calc-range", text: c.range })),
    h("p", { class: "wb-calc-value" }, h("strong", { text: c.text ?? K.fmtNumber(c.value, lang) })),
    c.headers?.length ? h("p", { class: "wb-muted wb-calc-cols", text: c.headers.join(" · ") }) : null,
    h("p", { class: "wb-cite" }, icon("shield"), h("span", { text: fill(w.calcCite, { numbers: K.fmtNumber(c.numbers, lang, 0), cells: K.fmtNumber(c.cells, lang, 0), name: card.name }) }))); // prettier-ignore
}

function queryGrid(q, lang, limit) {
  const cols = q.columns || [];
  const rows = (q.rows || []).slice(0, limit);
  const num = (v) => typeof v === "number";
  const fmt = (v) => (num(v) ? K.fmtNumber(v, lang) : v == null ? "" : String(v));
  return h("div", { class: "wb-qwrap", tabindex: "0", role: "region", "aria-label": q.title },
    h("table", { class: "wb-qtable" },
      h("thead", null, h("tr", null, cols.map((c) => h("th", { scope: "col", text: c })))),
      h("tbody", null, rows.map((r, i) => h("tr", { title: q.cite?.[i] || "" },
        r.map((v) => h("td", { class: num(v) ? "is-wbnum" : "", text: fmt(v) }))))))); // prettier-ignore
}

function querySection(card, lang, att, live) {
  const w = L(lang);
  const q = card.query;
  if (!q) return null;
  const wrap = h("div", { class: "wb-qgrid" }, queryGrid(q, lang, QUERY_ROWS));
  const more = (q.rows || []).length > QUERY_ROWS
    ? h("button", { type: "button", class: "btn btn-quiet wb-btn", text: fill(w.moreRows, { n: K.fmtNumber(q.n_out, lang, 0) }),
      onclick: (e) => { wrap.replaceChildren(queryGrid(q, lang, 5000)); e.currentTarget.remove(); } })
    : null; // prettier-ignore
  let chart = null;
  if (q.chart) {
    try {
      chart = renderChart2(q.chart, { lang });
    } catch {
      chart = null;
    }
  }
  const add = usable(att) && !q.added
    ? h("button", { type: "button", class: "btn btn-quiet wb-btn", onclick: async (e) => {
        const btn = e.currentTarget;
        btn.disabled = true;
        try {
          const sheetName = lang === "en" ? "Summary" : "Synthèse";
          const res = await applyEdit(att, lang, { patch: { ops: [{ op: "write_query", query: q.query, to: `${sheetName}!A1`, as: "formulas" }] } });
          if (!res.ok) throw new Error(res.error || "");
          save();
          refreshViewer(card.name, res.diff?.changed);
          const msg = fill(w.added, { n: res.version });
          btn.replaceWith(h("p", { class: "wb-ok" }, icon("check"), h("span", { text: `${msg} — ${res.lines[0] || ""}` })));
          live.textContent = msg;
        } catch (err) {
          btn.disabled = false;
          toast(fill(w.refused, { why: err.message }), "error");
        }
      } }, icon("plus"), h("span", { text: w.addToWb }))
    : null; // prettier-ignore
  return h("section", { class: "wb-sec" },
    h("h4", { class: "wb-h", text: q.title }),
    chart ? h("div", { class: "wb-chart" }, chart) : null,
    wrap, more,
    h("p", { class: "wb-cite" }, icon("shield"), h("span", { text: fill(w.cite, { range: q.source, n: K.fmtNumber(q.n_used ?? q.n_in, lang, 0), name: card.name }) })),
    add ? h("div", { class: "wb-row" }, add) : null); // prettier-ignore
}

/** The workbook card (widgets.js « workbook »). */
export function renderWorkbookCard(card, turn) {
  ensureCss();
  const lang = langOf(card);
  const w = L(lang);
  const att = card.made?.file ? madeRecord(card, turn) : record(card.name);
  if (card.patch?.applied && card.patch.ops && att && K.appendPatch(att, { ...card.patch.ops, id: card.patch.id }, card.version)) {
    save(); // the version this turn made joins the file's log (the next turn, the grid and the download see it)
    // the grid beside the chat shows it at once, Bird's steps replayed on it (« voir Bird agir », bird-cursor.js)
    refreshViewer(card.name, card.patch.diff?.changed, turn, actOf(card, att));
  }
  const live = h("p", { class: "wb-live", "aria-live": "polite" });
  const root = h("article", { class: "card widget wb-card", "data-card": card.id, lang });
  const parts = [header(card, lang, att)];
  if (card.error) parts.push(h("p", { class: "wb-error" }, icon("alert"), h("span", { text: fill(w.refused, { why: card.error }) })));
  // what Bird's check still found in a workbook it made (a column left empty, all at 0, a formula in error): said
  // on the card, from the harness's facts, never hidden behind « prêt »
  if (card.missing?.length) parts.push(h("div", { class: "wb-missing", role: "note" },
    h("p", { class: "wb-missing-h" }, icon("alert"), h("span", { text: w.missing })),
    h("ul", null, card.missing.slice(0, 6).map((x) => h("li", { text: x }))))); // prettier-ignore
  if (card.unchanged) parts.push(h("p", { class: "wb-muted wb-same" }, icon("check"), h("span", { text: fill(w.unchanged, { where: card.unchanged }) })));
  if (card.nofix) parts.push(h("p", { class: "wb-muted wb-same" }, icon("check"), h("span", { text: fill(w.nofix, { where: card.nofix }) })));
  if (card.patch) parts.push(editSection(card, lang, att, live, root));
  if (card.intent === "audit") parts.push(auditSection(card, lang, true));
  if (card.explain) parts.push(explainSection(card, lang));
  if (card.query) parts.push(querySection(card, lang, att, live));
  if (card.calc) parts.push(calcSection(card, lang));
  if (card.intent !== "audit" && card.audit?.line && !card.patch?.confirm) parts.push(auditSection(card, lang, false));
  const keep = card.made ? [] : K.preservationLines(card.preservation, lang); // what is kept of the person's own file
  if (keep.length) parts.push(h("div", { class: "wb-keep" }, keep.map((x) => h("p", null, icon("info"), h("span", { text: x })))));
  parts.push(nextChips(card, lang));
  if (!card.made) parts.push(h("p", { class: "wb-foot" }, icon("shield"), h("span", { text: w.privacy })));
  parts.push(live);
  root.append(...parts.filter(Boolean));
  void turn;
  return root;
}

/** Plain text of the card (copy of the turn). */
export function workbookText(card) {
  const lang = langOf(card);
  const out = [`${card.name} — ${K.statsLine(card.stats, lang)}`];
  for (const x of card.patch?.lines || []) out.push(`- ${x}`);
  if (card.calc) out.push(`${card.calc.label} ${card.calc.range} : ${card.calc.text ?? card.calc.value}`);
  if (card.audit?.line) out.push(card.audit.line);
  return out.join("\n");
}

// — the viewer (beside the chat, or full screen)
// The grid docks beside the chat above 1000 px. Smaller screens use the full-screen dialog.

let viewer = null;

if (typeof document !== "undefined")
  document.addEventListener("bird:selection-request", (e) => {
    const scope = K.openSelection(viewer, { any: !!e.detail?.any });
    if (!scope || !e.detail || typeof e.detail !== "object" || viewer.owner !== state.conv) return;
    if (viewer.att.workbookSource && !viewer.locked) e.detail.workbookSource = true;
    e.detail.scope = scope;
  });
let seq = 0;
let openSeq = 0; // two quick clicks on two cards: only the last one opens

// The assistant adopts its own changes. Reload only changes made outside it.
function refreshViewer(name, changed = null, turn = null, act = null) {
  const v = viewer;
  if (!v?.root?.isConnected || v.att.name !== name || !v.sheet) return;
  if (turn && v.assistOpen && v.assist?.live.has(turn.id)) return;
  v.rebind();
  v.reload({ changed, focus: false, say: !act?.steps?.length, act }).catch(() => {});
}

// Replay the applied patch and offer undo until the next edit.
function actOf(card, att) {
  const p = card?.patch;
  const steps = Array.isArray(p?.steps) ? p.steps : [];
  if (!p?.applied || !steps.length) return null;
  return {
    steps,
    onUndo: async () => {
      const a = record(card.name) || att;
      if (!usable(a) || !K.undoPatch(a, p.id)) return false;
      save();
      const v = viewer;
      if (v?.root?.isConnected && v.att.name === card.name) {
        v.rebind();
        await v.reload({ focus: false });
      }
      return true;
    },
  };
}

// Apply the streamed patch immediately. The final card carries the same id and appendPatch deduplicates it.
if (typeof document !== "undefined")
  document.addEventListener("bird:act", (e) => {
    const { turn, act } = e.detail || {};
    const v = viewer;
    if (act?.kind !== "workbook" || !act.patch?.applied || !act.patch.ops || !v?.root?.isConnected || v.att.name !== act.name) return;
    const card = { type: "workbook", name: act.name, version: act.version, patch: act.patch };
    if (turn && v.assistOpen && v.assist?.live.has(turn.id)) return v.assist.adopt(turn, card);
    const att = record(act.name);
    if (!att || !K.appendPatch(att, { ...act.patch.ops, id: act.patch.id }, act.version)) return;
    save();
    refreshViewer(act.name, act.patch.diff?.changed, null, actOf(card, att));
  });
// a turn of the chat delivered a new version of the workbook open beside the chat (edit_office_file,
// run_office_script): continue on the new base while keeping the previous version’s changes.
if (typeof document !== "undefined")
  document.addEventListener("bird:turn", (e) => {
    const v = viewer;
    const turns = e.detail?.conv?.turns;
    if (!v?.root?.isConnected || !v.sheet || v.owner !== state.conv || e.detail?.conv !== state.conv ||
        !Array.isArray(turns) || turns[turns.length - 1] !== e.detail?.turn) return;
    const shown = v.att.delivered?.version || 1;
    const newer = K.newestDelivered([e.detail.turn], v.att.name);
    if (!newer || newer.version <= shown || newer.name === v.att.name) return;
    v.att = deliveredRecord(newer, v.att.delivered?.family || v.att.name);
    K.setOpenWorkbook(v.owner, v.att);
    v.redos = [];
    if (v.assist) {
      v.assist.name = v.att.name;
      v.assist.ctx = null;
      v.assist.redraw();
    }
    v.reload({ focus: false }).then((ok) => {
      if (ok === false) return;
      const msg = fill(v.w.deliveredShown, { n: newer.version });
      if (v.live) v.live.textContent = msg;
      announce(msg);
    }).catch(() => {});
  });

// Auto-open a new workbook once on desktop. On mobile the card opens it.
const madeShown = new Set();
function showMade(turn, turns) {
  if (!turn || turn.hidden || turn.shared || turn.status !== "done" || !Array.isArray(turns) ||
      turns !== state.conv?.turns || turns[turns.length - 1] !== turn) return;
  const card = K.madeCard(turn);
  const key = card && `${turn.id}|${card.made.file}`;
  if (!card || madeShown.has(key) || !splitFits()) return;
  madeShown.add(key);
  const v = viewer;
  const fam = K.officeFamily(card.made.file);
  if (v?.root?.isConnected && K.officeFamily(v.att.name).stem === fam.stem && K.officeFamily(v.att.name).ext === fam.ext) return;
  const source = turn.files?.find(f => f?.name === card.made.file);
  if (source) openDelivered(card.made.file, { lang: card.lang === "en" ? "en" : "fr", source }).catch(() => {});
}
if (typeof document !== "undefined") {
  document.addEventListener("bird:turn", (e) => showMade(e.detail?.turn, e.detail?.conv?.turns));
  // this module loads with the first card that needs it, which may come after its turn's last « bird:turn »: the
  // turn that just ended (sent in the last minutes, never a conversation reopened later) is read once here
  queueMicrotask(() => {
    const turns = state.conv?.turns;
    const last = Array.isArray(turns) ? turns[turns.length - 1] : null;
    if (last && Date.now() - (last.started || 0) < 10 * 60e3) showMade(last, turns);
  });
}

/** Open a version Bird delivered (the « Ouvrir dans le tableur » of its card, officeedit.js). */
export async function openDelivered(file, { lang = langOf({}), source = null } = {}) {
  const fam = K.officeFamily(file);
  const got = K.newestDelivered(state.conv?.turns, file);
  const exact = K.deliveredFile(state.conv, file, source);
  if (source && !exact) return toast(L(lang).fileGone, "info");
  if (!exact && !got) return toast(L(lang).fileGone, "info");
  const att = (state.conv?.attachments || []).find((a) => { const x = K.officeFamily(a.name); return x.stem === fam.stem && x.ext === fam.ext; });
  const exactFile = deliveredRecord(exact ? { name: file, data: exact.data, version: fam.n } : got, att?.name || `${fam.stem}${fam.ext}`, exact);
  return openViewer(exactFile.name, { lang, exactFile });
}

const FULL_KEY = "bird.wb.full";
const ASSIST_COLUMN = 760; // the viewer's width from which the Bird panel is a column (a bottom sheet below)
const narrow = (px) => typeof matchMedia === "function" && matchMedia(`(max-width: ${px}px)`).matches;
const splitFits = () => !narrow(1000);
function prefersFull() {
  try {
    return localStorage.getItem(FULL_KEY) === "1";
  } catch {
    return false;
  }
}
function setPrefersFull(on) {
  try {
    localStorage.setItem(FULL_KEY, on ? "1" : "0");
  } catch {
    /* private mode: this time only */
  }
}
/** The canvas module (it hosts the grid beside the chat), or null when it cannot load: the dialog then. */
async function canvasHost() {
  try {
    return (await lazy.load(true)).canvas || null;
  } catch {
    return null;
  }
}

/** Open the user's workbook, beside the chat on a large screen (full screen on a phone). `at`: {sheet, ref}. */
export async function openViewer(name, { lang = langOf({}), at = null, changed = null, exactFile = null } = {}) {
  const owner = state.conv;
  const my = ++openSeq;
  await ensureCss();
  if (my !== openSeq || state.conv !== owner) return;
  const w = L(lang);
  // the person's file that Bird has since edited: the grid opens the newest delivered version, never the old one
  const newer = K.newestDelivered(state.conv?.turns, name);
  if (!exactFile && newer && newer.name !== name && K.officeFamily(newer.name).n > K.officeFamily(name).n) {
    exactFile = deliveredRecord(newer, K.officeFamily(name).n === 1 ? name : record(name)?.delivered?.family || name);
  }
  const att = exactFile || record(name);
  if (!usable(att)) return toast(w.fileGone, "info");
  const opener = document.activeElement;
  const cv = splitFits() ? await canvasHost() : null;
  if (my !== openSeq || state.conv !== owner) return; // another card or conversation took over
  const mode = cv?.host && !prefersFull() ? "split" : "full";
  // another workbook beside the chat gives way to this one in place (the canvas replaces it, no closing glide)
  if (viewer && !(viewer.mode === "split" && mode === "split")) viewer.close(false);
  viewer = new Viewer(att, lang, at);
  viewer.cv = cv?.host ? cv : null;
  viewer.opener = opener;
  viewer.changedFrom = changed;
  return viewer.open(mode);
}

class Viewer {
  constructor(att, lang, at) {
    this.att = att;
    this.owner = state.conv;
    this.lang = lang;
    this.w = L(lang);
    this.at = at;
    this.rows = new Map(); // r -> Map(c -> cell)
    this.sel = { r0: 1, c0: 1, r1: 1, c1: 1 }; // the active range (its anchor r0, c0); `extra`: the other ones
    this.extra = []; // Ctrl + click: the disjoint ranges selected before the active one
    this.styles = new Map(); // "r:c" -> the cell's look read in the file ({b, i, u, fg, bg, al, w, nf})
    this.cur = { r: 1, c: 1 };
    this.english = false;
    this.fetching = null;
    this.rowH = this.rowHeight();
    this.mode = null;
    this.root = null;
    this.away = null;
  }

  /** 36 px rows on a phone (a finger), 28 px elsewhere: read again when the window changes. */
  rowHeight() {
    return narrow(640) ? ROW_H_PHONE : ROW_H;
  }

  async open(mode) {
    const w = this.w;
    const loading = h("p", { class: "wb-loading", text: w.loading });
    if (this.root?.isConnected) this.root.replaceChildren(loading);
    else this.mount(mode, [loading]);
    if (viewer === this) K.setOpenWorkbook(this.owner, this.att);
    try {
      this.openRead = new AbortController();
      const data = await (await call("open", this.att, this.lang, { quick: true, r0: 1, r1: 160 }, this.openRead.signal)).json();
      if (!this.root) return; // closed while it loaded
      if (data.replay_error) return this.recover(data);
      this.load(data);
      this.marks();
      this.build({ paint: false }); // select() paints the initial viewport, including a requested cell
      if (this.at?.sheet && this.at.sheet !== this.sheet.name) await this.switchSheet(this.at.sheet);
      const ref = this.at?.ref && K.parseRef(this.at.ref);
      // The first data cell is already visible. Focus the empty grid before the
      // virtual rows are inserted, so focus does not force a second row layout.
      this.grid.focus({ preventScroll: true });
      this.select(ref || this.firstData(), false, !!ref);
      if (data.quick) this.analyse();
    } catch (err) {
      this.root?.replaceChildren(h("p", { class: "wb-error", role: "alert" }, icon("alert"), h("span", { text: String(err.message || err) })),
        h("button", { type: "button", class: "btn btn-quiet", text: w.assist.retry, onclick: () => this.open(mode) }),
        h("button", { type: "button", class: "btn btn-quiet", text: w.close, onclick: () => this.close() })); // prettier-ignore
    }
  }

  // Both reads upload the original file. Give the first scroll and its missing rows priority over
  // the optional analysis, then resume after the grid settles. Abort also releases a pending wait.
  waitForGrid(signal) {
    return new Promise((resolve) => {
      let timer, frame;
      const finish = () => {
        cancelAnimationFrame(frame);
        clearTimeout(timer);
        this.deferAnalysis = null;
        signal.removeEventListener("abort", finish);
        resolve();
      };
      this.deferAnalysis = () => {
        cancelAnimationFrame(frame);
        clearTimeout(timer);
        // Start measuring inactivity at the next visible frame, not during the initial layout.
        frame = requestAnimationFrame(() => {
          timer = setTimeout(() => {
            if (!this.fetching) finish(); // fetch() restarts the timer when the rows arrive
          }, 400);
        });
      };
      signal.addEventListener("abort", finish, { once: true });
      this.deferAnalysis();
    });
  }

  // Complete the fast grid in place. Keep its rows, scroll, selection and formula draft.
  async analyse() {
    const { att, rows, sheet } = this;
    const { content, name } = att;
    const patches = att.wb?.patches;
    const { signal } = this.openRead = new AbortController();
    const current = () => !signal.aborted && this.root?.isConnected && rows === this.rows && !this.previewing &&
      att === this.att && content === att.content && name === att.name && patches === att.wb?.patches;
    try {
      if (this.fetching || sheet.rows > 2 * rows.size) await this.waitForGrid(signal);
      if (!current()) return;
      const d = await (await call("open", att, this.lang, { r0: 1, r1: 160 }, signal)).json();
      const s = d.sheets?.[0];
      if (!d.ok || d.quick || d.replay_error || d.version !== this.version || d.name !== this.data.name ||
          s?.name !== sheet.name || s.rows !== sheet.rows || s.cols !== sheet.cols) return;
      const apply = () => {
        if (!current()) return;
        this.describe(d);
        this.drawCharts();
        this.paint();
        this.tellPanel();
      };
      if (document.activeElement === this.fbar) this.fbar.addEventListener("blur", apply, { once: true, signal });
      else apply();
    } catch { /* The quick grid remains usable. */ }
  }

  // A clean copy of the last complete version. Keep the original file and its history untouched.
  recover(data) {
    this.resetRows();
    const patches = K.logOf(this.att).slice(0, data.version - 1);
    const copy = { ...this.att, wb: { patches } };
    const saveCopy = h("button", { type: "button", class: "btn btn-primary", text: this.w.download + " v" + data.version,
      onclick: () => download(copy, this.lang) });
    this.root.replaceChildren(h("div", { class: "wb-loading" },
      h("p", { role: "alert", text: data.replay_error }), saveCopy,
      h("button", { type: "button", class: "btn btn-quiet", text: this.w.close, onclick: () => this.close() })));
    saveCopy.focus();
  }

  /** Puts the viewer's nodes in a new root: the panel beside the chat (split) or a modal dialog (full). */
  mount(mode, kids = null) {
    const old = this.root;
    const oldMode = this.mode;
    const nodes = kids || (old ? [...old.childNodes] : []);
    const label = this.att.name;
    this.mode = mode;
    this.setMore(false);
    let root;
    if (mode === "full") {
      root = h("dialog", { class: "wb-viewer is-full", "aria-label": label, lang: this.lang });
      root.addEventListener("close", () => {
        root.remove();
        if (this.root !== root) return; // moved beside the chat: not a closing
        this.gone();
        // the dialog gives the focus back to what had it; when that was the grid beside the chat (gone), the opener
        setTimeout(() => {
          const a = document.activeElement;
          if (a && a !== document.body) return;
          (this.opener?.isConnected ? this.opener : document.getElementById("composer-input"))?.focus({ preventScroll: true });
        }, 0);
      });
    } else root = h("div", { class: "wb-viewer is-docked", lang: this.lang });
    root.addEventListener("keydown", (e) => this.rootKey(e));
    // Keep the panel and its draft when moving the grid.
    root.classList.toggle("has-assist", !!this.assistOpen);
    root.addEventListener("pointerdown", (e) => this.assistOpen && this.assist?.onGrid(e), true);
    root.addEventListener("keydown", (e) => this.assistOpen && this.assist?.onGrid(e), true);
    root.append(...nodes);
    this.root = root;
    if (mode === "full") {
      document.body.append(root);
      if (old && oldMode === "split") this.slot?.close(false);
      root.showModal();
    } else {
      if (old && oldMode === "full" && old.open) old.close();
      this.slot = this.cv.host({
        node: root,
        label,
        opener: this.opener,
        onClose: () => this.root === root && this.gone(),
        // the same conversation loaded again (a fresh object): the grid stays, reading the fresh record
        onConversation: () => {
          if (this.root !== root || !this.sheet) return;
          if (!this.rebind()) return this.close(false);
          this.reload({ focus: false }).catch(() => {});
          if (this.assistOpen) this.assist?.redraw(); // the panel reads the fresh conversation's turns
        },
      });
    }
    this.syncMode();
    this.fitAssist();
  }

  /** Size the assistant against the viewer, which may occupy only part of the window. */
  fitAssist() {
    const r = this.root;
    if (!r) return;
    const wide = (r.clientWidth || r.getBoundingClientRect().width) >= ASSIST_COLUMN;
    r.classList.toggle("is-wbsheet", !!this.assistOpen && !wide);
  }

  /** « Plein écran » ⇄ « Afficher à côté du chat »: the same grid, selection and scroll, another place. */
  toggleMode() {
    const next = this.mode === "full" ? "split" : "full";
    if (next === "split" && !(this.cv && splitFits())) return announce(this.w.dockNoRoom);
    setPrefersFull(next === "full");
    this.mount(next);
    requestAnimationFrame(() => {
      if (!this.grid?.isConnected) return;
      this.reveal(this.cur.r, this.cur.c);
      this.paint();
      this.modeBtn?.focus({ preventScroll: true });
    });
  }

  syncMode() {
    const b = this.modeBtn;
    if (!b) return;
    const full = this.mode === "full";
    const label = full ? this.w.dock : this.w.fullscreen;
    b.setAttribute("aria-label", label);
    b.title = label;
    b.replaceChildren(icon(full ? "split" : "expand"));
    b.hidden = !this.cv;
  }

  close(refocus = true) {
    if (this.mode === "full") this.root?.close();
    else if (this.slot?.here()) this.slot.close(refocus);
    else this.gone();
  }

  gone() {
    this.openRead?.abort();
    this.rowRequest?.abort();
    clearTimeout(this.rowTimer);
    this.actor?.dispose();
    this.actor = null;
    this.ro?.disconnect();
    this.endDrag?.();
    this.cancelChartDrag?.();
    if (this.fmtAway) document.removeEventListener("pointerdown", this.fmtAway, true);
    if (this.assistOpen) this.assist?.unmount();
    clearTimeout(this.selTimer);
    this.setMore(false);
    this.root = null;
    if (viewer === this) {
      K.setOpenWorkbook(this.owner, null);
      viewer = null;
    }
  }

  /** Viewer shortcuts. Escape dismisses the innermost open control first. */
  rootKey(e) {
    const k = e.key.toLowerCase();
    if (!this.grid?.isConnected && k !== "escape") return;
    const inPanel = !!this.assist?.root.contains(document.activeElement);
    if ((e.ctrlKey || e.metaKey) && !e.altKey && k === "i") {
      e.preventDefault();
      this.togglePanel();
      return;
    }
    // on a Mac, Option+I in a field is a letter being typed (the circumflex dead key): never taken there
    const typing = /Mac|iPhone|iPad/.test(navigator.platform || "") &&
      (/^(?:INPUT|TEXTAREA|SELECT)$/.test(e.target?.tagName || "") || !!e.target?.isContentEditable);
    if (e.altKey && !e.ctrlKey && !e.metaKey && e.code === "KeyI" && !typing) {
      e.preventDefault();
      this.askSelection();
      return;
    }
    if (e.key === "F6" && this.assistOpen) {
      // F6: between the grid and the Bird panel (like a spreadsheet's panes)
      e.preventDefault();
      if (inPanel) this.grid.focus({ preventScroll: true });
      else this.assist.focus();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && (k === "y" || (k === "z" && e.shiftKey)) && document.activeElement !== this.fbar && !inPanel) {
      e.preventDefault(); // Ctrl+Y, Ctrl+Maj+Z: the version just undone comes back
      this.redo();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && k === "z" && document.activeElement !== this.fbar && !inPanel) {
      e.preventDefault();
      this.undo();
      return;
    }
    if (e.key !== "Escape") return;
    const menu = this.root?.querySelector("details[open]");
    if (menu) {
      e.preventDefault();
      e.stopPropagation();
      menu.open = false;
      menu.querySelector("summary")?.focus();
    } else if (this.fmtOpen) {
      e.preventDefault();
      e.stopPropagation();
      this.setFmt(false, true);
    } else if (this.top?.classList.contains("is-wbmore")) {
      e.preventDefault();
      e.stopPropagation();
      this.setMore(false, true);
    }
  }

  // Narrow panes keep the assistant outside the overflow menu.
  setMore(on, refocus = false) {
    if (this.away) document.removeEventListener("pointerdown", this.away, true);
    this.away = null;
    if (!this.top) return;
    this.top.classList.toggle("is-wbmore", on);
    this.moreBtn?.setAttribute("aria-expanded", String(on));
    if (on) {
      this.away = (e) => !this.top?.contains(e.target) && this.setMore(false);
      document.addEventListener("pointerdown", this.away, true);
      this.tools.querySelector("select, button:not(:disabled), summary")?.focus();
    } else if (refocus) this.moreBtn?.focus();
  }

  marks() {
    const list = this.changedFrom || [];
    this.changed = new Set(list.filter((x) => x[0] === this.sheet?.name).map((x) => `${x[1]}:${x[2]}`));
  }

  describe(data) {
    this.data = data;
    if (data.import_notice) this.importNotice = data.import_notice;
    this.sheets = data.sheets;
    this.version = data.version;
    this.versions = data.versions || [];
    this.audit = data.audit || this.audit || null;
    this.sheet = this.sheets.find((s) => s.name === (data.window?.sheet || data.active)) || this.sheets[0];
  }

  load(data) {
    this.describe(data);
    this.resetRows();
    this.take(data.window);
  }

  // The row map identifies a single workbook version or preview.
  resetRows(switching = false) {
    if (!switching) this.sheetWindows = new Map();
    this.openRead?.abort();
    this.rowRequest?.abort();
    this.retryRows?.remove();
    clearTimeout(this.rowTimer);
    this.fetching = null;
    this.rows = new Map();
    this.styles.clear();
    this.enCache = false;
    this.failures = 0;
  }

  take(win) {
    if (!win || win.sheet !== this.sheet?.name) return;
    // Keep only the first window of the last three sheets in this version. Frequent
    // tab changes then need no new file upload. Any edit, preview or reload clears them.
    if (win.r0 === 1 && this.sheetWindows) {
      this.sheetWindows.delete(win.sheet);
      this.sheetWindows.set(win.sheet, win);
      if (this.sheetWindows.size > 3) this.sheetWindows.delete(this.sheetWindows.keys().next().value);
    }
    for (let r = win.r0; r <= win.r1; r++) if (!this.rows.has(r)) this.rows.set(r, new Map());
    for (const row of win.rows || []) {
      const m = new Map();
      for (const cell of row.cells) m.set(cell[0], cell);
      this.rows.set(row.r, m);
    }
    for (const [r, c, look] of win.styles || []) this.styles.set(`${r}:${c}`, look);
  }

  /** The look of a cell as the file holds it (workbook_api.styles), or null for a plain one. */
  look(r, c) {
    return this.styles.get(`${r}:${c}`) || null;
  }

  /** Every range of the selection, corners in order: the ones added with Ctrl + click, then the active one. */
  ranges() {
    return [...this.extra, this.sel].map(K.normRange);
  }

  cell(r, c) {
    return this.rows.get(r)?.get(c) || null;
  }

  firstData() {
    const fr = this.sheet.freeze;
    return { r: fr && fr.r ? fr.r + 1 : 1, c: 1 };
  }

  widths() {
    const out = [];
    for (let c = 1; c <= this.sheet.cols; c++) out.push(K.widthPx(this.sheet.widths?.[K.colLetter(c)]));
    return out;
  }

  // -- layout
  build({ paint = true } = {}) {
    const w = this.w;
    const versionSel = h("select", { class: "wb-vsel", "aria-label": w.versions, onchange: (e) => this.restore(Number(e.target.value)) },
      this.versions.map((v) => h("option", { value: String(v.n), selected: v.n === this.version, text: `v${v.n} — ${v.title}` }))); // prettier-ignore
    this.undoBtn = h("button", { type: "button", class: "btn btn-quiet wb-btn", title: w.undo, disabled: this.version <= 1, onclick: () => this.undo() },
      icon("back"), h("span", { text: w.undo })); // prettier-ignore
    const toolsId = `wb-vtools-${++seq}`;
    this.tools = h("div", { class: "wb-vtools", id: toolsId,
      // a narrow pane: the popover closes once one of its actions is used (not while the download list opens)
      onclick: (e) => e.target.closest?.(".wb-btn, .wb-dl-item") && !e.target.closest("summary") && this.setMore(false) },
      ...(this.locked ? [] : [versionSel, this.undoBtn]), downloadMenu(this.att, this.lang, this.sheet.name)); // prettier-ignore
    this.moreBtn = h("button", { type: "button", class: "btn btn-quiet btn-icon wb-more", "aria-label": w.tools, title: w.tools,
      "aria-expanded": "false", "aria-controls": toolsId, onclick: () => this.setMore(!this.top.classList.contains("is-wbmore")) },
      icon("more")); // prettier-ignore
    this.modeBtn = h("button", { type: "button", class: "btn btn-quiet btn-icon wb-mode", onclick: () => this.toggleMode() });
    this.top = h("header", { class: "wb-vtop" },
      h("span", { class: "wb-badge", "aria-hidden": "true" }, icon("make_sheet")),
      h("h2", { class: "wb-vtitle", text: this.att.name }),
      chip(fill(w.version, { n: this.locked ? this.att.delivered.version : this.version }), "wb-ver"),
      this.tools,
      (this.askBtn = h("button", { type: "button", class: `btn btn-quiet wb-btn wb-ask${this.assistOpen ? " is-on" : ""}`,
        "aria-expanded": String(!!this.assistOpen), "aria-controls": "wb-assist", "aria-keyshortcuts": "Control+I Meta+I",
        title: `${w.askAll} (Ctrl+I)`, onclick: () => this.togglePanel() }, icon("spark"), h("span", { text: w.askBird }))),
      this.moreBtn, this.modeBtn,
      h("button", { type: "button", class: "btn btn-quiet btn-icon wb-close", "aria-label": w.close, title: w.close, onclick: () => this.close() },
        icon("cross"))); // prettier-ignore
    this.syncMode();
    const hint = this.lang === "en" ? "Go to a cell or range" : "Atteindre une cellule ou une plage";
    this.addressError = h("span", { class: "wb-addr-error", role: "alert", id: "wb-addr-" + seq });
    this.address = h("input", { class: "wb-address", hidden: true, "aria-label": hint, maxlength: 256,
      "aria-errormessage": this.addressError.id,
      spellcheck: "false", autocomplete: "off", enterkeyhint: "go", placeholder: "A1:B5",
      onblur: () => { this.address.hidden = true; this.nameBox.hidden = false; },
      oninput: () => this.address.removeAttribute("aria-invalid"),
      onkeydown: e => {
        e.stopPropagation();
        if (e.isComposing) return;
        if (e.key === "Escape") { e.preventDefault(); this.grid.focus({ preventScroll: true }); }
        if (e.key === "Enter") { e.preventDefault(); this.goTo(this.address.value, this.address); }
      } });
    this.nameBox = h("button", { type: "button", class: "wb-namebox", "aria-keyshortcuts": "Control+G Meta+G",
      title: hint + " (Ctrl+G)", onclick: () => {
        this.address.value = this.ranges().map(x => K.selLabel(x, this.sheet.rows, this.sheet.cols)).join(", ");
        this.address.removeAttribute("aria-invalid");
        this.nameBox.hidden = true;
        this.address.hidden = false;
        this.address.focus({ preventScroll: true });
        this.address.select();
      } });
    this.fbar = h("input", { class: "wb-fbar", type: "text", "aria-label": w.formulaBar, spellcheck: "false", autocomplete: "off",
      onkeydown: (e) => this.fbarKey(e) }); // prettier-ignore
    const names = h("label", { class: "wb-en", title: w.englishNames },
      h("input", { type: "checkbox", "aria-label": w.englishNames, onchange: (e) => this.setEnglish(e.target.checked) }),
      h("span", { class: "wb-en-long", text: w.englishNames }), h("span", { class: "wb-en-short", "aria-hidden": "true", text: "EN" })); // prettier-ignore
    // « Mise en forme »: a toolbar over the formula line; in a narrow pane, a popover behind its own button
    const fmtId = `wb-fmt-${seq}`;
    this.fmtBar = this.formatBar(fmtId);
    this.fmtBtn = h("button", { type: "button", class: "btn btn-quiet btn-icon wb-fmt-toggle", "aria-label": w.fmt.bar, title: w.fmt.bar,
      "aria-expanded": String(!!this.fmtOpen), "aria-controls": fmtId, onclick: () => this.setFmt(!this.fmtOpen) }, glyph("format")); // prettier-ignore
    this.fbar.addEventListener("focus", () => this.placeFloat()); // typing in a cell: the selection's button steps aside
    this.fbar.addEventListener("blur", () => this.placeFloat());
    const note = this.locked
      ? h("p", { class: "wb-delivered", role: "note" }, icon("info"), h("span", { text: fill(w.delivered, { n: this.att.delivered.version }) }))
      : null;
    const fbar = h("div", { class: `wb-formula${this.fmtOpen ? " is-fmtopen" : ""}` },
      this.importNotice && h("p", { class: "wb-delivered", role: "note" }, icon("info"), h("span", { text: this.importNotice })),
      note || this.fmtBar,
      h("div", { class: "wb-fline" }, this.address, this.addressError, this.nameBox, h("span", { class: "wb-fx", "aria-hidden": "true", text: "fx" }), this.fbar, this.locked ? null : this.fmtBtn, names)); // prettier-ignore
    this.fwrap = fbar;
    this.grid = h("div", { class: "wb-grid", role: "grid", tabindex: "0", "aria-multiselectable": "true",
      onkeydown: (e) => this.key(e), onscroll: () => this.paint(true) }); // prettier-ignore
    this.canvas = h("div", { class: "wb-canvas", role: "presentation" });
    this.colHead = h("div", { class: "wb-colhead", role: "row", "aria-rowindex": "1" });
    // The selection action docks by the address on narrow grids.
    this.askSel = h("button", { type: "button", class: "wb-askfloat", "aria-keyshortcuts": "Alt+I",
      onpointerdown: (e) => e.stopPropagation(), onclick: () => this.askSelection() }, icon("spark")); // prettier-ignore
    this.grip = h("button", { type: "button", class: "wb-selgrip", tabindex: "-1", "aria-label": w.selGrip, title: w.selGrip,
      onpointerdown: (e) => this.gripDown(e) }); // prettier-ignore
    // the fill handle (a mouse; the keyboard has Ctrl+D / Ctrl+R): the range's last row or column recopied
    this.fillH = h("span", { class: "wb-fillh", title: w.fillHandle, "aria-hidden": "true", onpointerdown: (e) => this.fillFrom(e) });
    this.float = h("div", { class: "wb-selfloat", role: "presentation" }, this.grip, this.fillH, this.askSel);
    // Bird's cursor and selections (bird-cursor.js) scroll with the cells; its live line sits over the grid's bottom
    this.actLayer ||= h("div", { class: "wb-actlayer", "aria-hidden": "true" });
    this.actBar ||= h("div", { class: "wb-actbar" });
    this.grid.append(this.colHead, this.canvas, this.float, this.actLayer);
    this.grid.addEventListener("pointerdown", (e) => this.pointer(e));
    // paste a range copied from Excel, LibreOffice or Google Sheets at the active cell (the grid has the focus)
    this.grid.addEventListener("paste", (e) => {
      const text = e.clipboardData?.getData("text/plain");
      if (!text || document.activeElement === this.fbar) return;
      e.preventDefault();
      this.paste(text);
    });
    // a row's own actions: right click (or the menu key) on its number
    this.grid.addEventListener("contextmenu", (e) => {
      const rh = e.target.closest?.(".wb-rh");
      if (!rh) return;
      e.preventDefault();
      this.rowMenu(Number(rh.dataset.r), e.clientX, e.clientY);
    });
    this.grid.addEventListener("dblclick", (e) => this.pointer(e, true));
    this.tabs = h("div", { class: "wb-tabs", role: "tablist", "aria-label": w.sheetsTabs, onkeydown: (e) => this.tabKey(e) });
    this.tabSel = h("select", { class: "wb-tabsel", "aria-label": w.sheetsTabs, onchange: (e) => this.switchSheet(e.target.value) });
    this.status = h("p", { class: "wb-status", "aria-live": "polite" });
    this.live = h("p", { class: "wb-live", "aria-live": "polite" });
    const add = this.lang === "en" ? "Add sheet" : "Ajouter une feuille";
    const foot = h("footer", { class: "wb-vfoot" }, this.tabs, this.tabSel,
      !this.locked && !this.previewing && /\.xlsx$/i.test(this.att.name)
        ? button("btn-icon btn-quiet wb-add", "plus", add, e => this.addSheet(e.currentTarget)) : null, this.status);
    // Overlays stay outside the scrolling canvas.
    this.chartLayer = h("div", { class: "wb-charts", role: "region", "aria-label": w.chartsOn });
    this.banner = h("div", { class: "wb-preview", hidden: true, role: "status" });
    const wrap = h("div", { class: "wb-gridwrap" }, this.grid, this.chartLayer, this.banner, this.actBar);
    // the Bird panel stays where it is (never moved: the person may be typing in it)
    const panel = this.assistOpen ? this.assist?.root : null;
    for (const el of [...this.root.children]) if (el !== panel) el.remove();
    this.root.prepend(this.top, fbar, wrap, foot, this.live);
    // Resize the virtual window with the pane.
    this.ro?.disconnect();
    if (typeof ResizeObserver === "function") {
      this.ro = new ResizeObserver(() => {
        cancelAnimationFrame(this.roFrame);
        this.roFrame = requestAnimationFrame(() => this.resized());
      });
      this.ro.observe(this.grid);
    }
    this.layout(true, paint); // a newly created grid already starts at 0,0
  }

  resized() {
    if (!this.grid?.isConnected || !this.sheet) return;
    this.fitAssist();
    const rowH = this.rowHeight();
    if (rowH === this.rowH) return this.windowKey() !== this.painted ? this.paint() : this.placeFloat();
    this.rowH = rowH;
    this.layout(true);
  }

  // -- « Mise en forme »: every button is a patch on the selection (one version, undone by « Annuler »)
  formatBar(id) {
    const f = this.w.fmt;
    const tool = (key, label, kid, onclick, extra = {}) =>
      h("button", { type: "button", class: "wb-fbtn", "data-fmt": key, "aria-label": label, title: label, tabindex: "-1", onclick, ...extra }, kid);
    const letter = (cls, text) => h("span", { class: `wb-fletter ${cls}`, "aria-hidden": "true", text });
    const toggle = (key, label, kid, shortcut = "") =>
      tool(key, label, kid, () => this.toggleFormat(key), { "aria-pressed": "false", ...(shortcut ? { title: `${label} (${shortcut})`, "aria-keyshortcuts": shortcut.replace("Ctrl", "Control") } : {}) }); // prettier-ignore
    const picker = (key, label, kid, none, colors) => {
      const d = h("details", { class: "wb-fpick" },
        h("summary", { class: "wb-fbtn wb-fsum", "data-fmt": key, "aria-label": label, title: label, tabindex: "-1" }, kid, icon("chevron")),
        h("div", { class: "wb-fpop", role: "group", "aria-label": label },
          h("button", { type: "button", class: "wb-fnone", text: none, onclick: () => choose(key === "color" ? "auto" : "none") }),
          h("div", { class: "wb-swatches" }, colors.map(([hex, name]) => {
            const sw = h("button", { type: "button", class: "wb-swatch", "aria-label": f.colors[name], title: f.colors[name], "data-color": hex,
              onclick: () => choose(hex) }); // prettier-ignore
            sw.style.setProperty("--sw", hex); // through the CSSOM: the page's CSP allows no style attribute
            return sw;
          })))); // prettier-ignore
      const choose = (value) => {
        d.open = false;
        if (value.startsWith("#")) this[key === "color" ? "lastFg" : "lastBg"] = value;
        this.format({ style: { [key]: value } }, key);
      };
      return d;
    };
    const bar = (cls, color) => {
      const b = h("span", { class: `wb-fswatch ${cls}`, "aria-hidden": "true" });
      if (color) b.style.setProperty("--sw", color);
      return b;
    };
    this.numSel = h("select", { class: "wb-fnum", "data-fmt": "number", "aria-label": f.number, title: f.number, tabindex: "-1",
      onchange: (e) => e.target.value !== "custom" && this.format({ format: e.target.value }, "number") },
      K.NUMBER_FORMATS.map(([key]) => h("option", { value: key, text: f[key === "number" ? "num" : key] })),
      h("option", { value: "custom", text: f.custom, hidden: true, disabled: true })); // prettier-ignore
    const sep = () => h("span", { class: "wb-fsep", role: "separator", "aria-orientation": "vertical" });
    // groups: side by side in the bar, each kept whole when the bar is a popover (a narrow pane)
    const group = (...kids) => h("span", { class: "wb-fgroup", role: "presentation" }, kids);
    const el = h("div", { class: "wb-fmt", id, role: "toolbar", "aria-label": f.bar, "aria-orientation": "horizontal" },
      group(toggle("bold", f.bold, letter("is-b", f.boldKey), "Ctrl+B"),
        toggle("italic", f.italic, letter("is-i", f.italicKey)),
        toggle("underline", f.underline, letter("is-u", f.underlineKey), "Ctrl+U")),
      sep(),
      group(picker("color", f.color, h("span", { class: "wb-fstack" }, letter("is-a", "A"), bar("is-fg", this.lastFg)), f.auto, K.TEXT_COLORS),
        picker("fill", f.fill, h("span", { class: "wb-fstack" }, glyph("fill"), bar("is-bg", this.lastBg)), f.noFill, K.FILL_COLORS)),
      sep(),
      group(tool("left", f.left, glyph("left"), () => this.setAlign("left"), { "aria-pressed": "false" }),
        tool("center", f.center, glyph("center"), () => this.setAlign("center"), { "aria-pressed": "false" }),
        tool("right", f.right, glyph("right"), () => this.setAlign("right"), { "aria-pressed": "false" }),
        toggle("wrap", f.wrap, glyph("wrap"))),
      sep(),
      group(this.numSel,
        tool("fewer", f.fewer, glyph("fewer"), () => this.decimals(-1)),
        tool("more", f.more, glyph("more"), () => this.decimals(1))),
      sep(),
      group(tool("clear", f.clear, glyph("clear"), () => this.format({ clear: true }, "clear")))); // prettier-ignore
    // one tab stop, the arrows move inside (a toolbar); a colour list closes when the focus or a press leaves it
    const stops = () => [...el.querySelectorAll(".wb-fgroup > .wb-fbtn, .wb-fgroup > .wb-fpick > summary, .wb-fgroup > select")];
    stops()[0].tabIndex = 0;
    el.addEventListener("keydown", (e) => {
      const d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : e.key === "Home" ? -99 : e.key === "End" ? 99 : 0;
      if (!d || e.target.closest(".wb-fpop")) return;
      const list = stops();
      const i = list.indexOf(e.target);
      if (i < 0) return;
      e.preventDefault();
      const next = list[Math.max(0, Math.min(list.length - 1, Math.abs(d) === 99 ? (d > 0 ? list.length - 1 : 0) : i + d))];
      for (const x of list) x.tabIndex = x === next ? 0 : -1;
      next.focus();
    });
    el.addEventListener("toggle", (e) => {
      // one list at a time
      if (e.target.open) for (const x of el.querySelectorAll("details[open]")) if (x !== e.target) x.open = false;
    }, true); // prettier-ignore
    if (this.fmtAway) document.removeEventListener("pointerdown", this.fmtAway, true);
    this.fmtAway = (e) => {
      for (const x of el.querySelectorAll("details[open]")) if (!x.contains(e.target)) x.open = false;
      if (this.fmtOpen && !el.contains(e.target) && !this.fmtBtn?.contains(e.target)) this.setFmt(false);
    };
    document.addEventListener("pointerdown", this.fmtAway, true);
    return el;
  }

  /** A narrow pane: the format bar is a popover under its button. */
  setFmt(on, refocus = false) {
    this.fmtOpen = on;
    this.fwrap?.classList.toggle("is-fmtopen", on);
    this.fmtBtn?.setAttribute("aria-expanded", String(on));
    if (on) this.fmtBar.querySelector('[tabindex="0"]')?.focus();
    else if (refocus) this.fmtBtn?.focus();
  }

  /** The anchor cell of the active range: its look is what the buttons show and what a toggle inverts (Excel). */
  anchorLook() {
    // the active cell (a column or sheet selection puts it on the first data row), never the header at sel.r0
    const [r0, c0] = this.cur ? [this.cur.r, this.cur.c] : [this.sel.r0, this.sel.c0];
    const cell = this.cell(r0, c0);
    const look = this.look(r0, c0) || {};
    return { ...look, b: look.b || (cell && cell[2].includes("b") ? 1 : 0), cell };
  }

  /** The buttons of the format bar follow the selection: pressed when the anchor cell has the look. */
  syncFmt() {
    const bar = this.fmtBar;
    if (!bar || !this.sheet) return;
    const look = this.anchorLook();
    const on = { bold: !!look.b, italic: !!look.i, underline: !!look.u, wrap: !!look.w,
      left: look.al === "l", center: look.al === "c", right: look.al === "r" }; // prettier-ignore
    for (const [key, v] of Object.entries(on)) bar.querySelector(`[data-fmt="${key}"]`)?.setAttribute("aria-pressed", String(v));
    const key = K.formatKey(look.nf);
    const custom = this.numSel.querySelector('option[value="custom"]');
    custom.hidden = key !== "custom";
    this.numSel.value = key;
  }

  toggleFormat(key) {
    const look = this.anchorLook();
    const now = { bold: look.b, italic: look.i, underline: look.u, wrap: look.w }[key];
    return this.format({ style: { [key]: !now } }, key);
  }

  /** Left, centre, right; pressing the one that is on gives the default alignment back. */
  setAlign(side) {
    const now = { l: "left", c: "center", r: "right" }[this.anchorLook().al];
    return this.format({ style: { align: now === side ? "general" : side } }, side);
  }

  decimals(delta) {
    const look = this.anchorLook();
    const code = K.shiftDecimals(look.nf, delta, K.shownDecimals(look.cell?.[1], this.lang));
    if (!code) return announce(this.w.fmt.noDecimals);
    return this.format({ custom: code }, delta > 0 ? "more" : "fewer");
  }

  /** A formatting change on every range of the selection: the ops of one patch (K.formatOps), sent like any edit. */
  async format(change, key = null) {
    const got = K.formatOps(this.sheet.name, this.ranges(), change);
    if (got.error) return toast(this.w.fmt.tooMany, "info");
    this.fmtFocus = key && this.fmtBar.contains(document.activeElement) ? key : null;
    await this.commit(got.ops, "", false, { plain: true });
  }

  // -- the Bird panel (sheet-assist.js, loaded on first open)
  // Ctrl+I asks about the workbook. Alt+I targets the selection.
  async togglePanel(on = !this.assistOpen, { sel = false } = {}) {
    if (on === !!this.assistOpen) {
      if (on) {
        if (sel) this.assist?.scopeTo(true);
        this.assist?.focus();
      }
      return;
    }
    if (on && !this.assist) {
      const { SheetAssist } = await import("./sheet-assist.js");
      // closed, or opened by a second press, while it loaded
      if (!this.root?.isConnected || on === !!this.assistOpen) return;
      this.assist ||= new SheetAssist(this);
    }
    if (on) this.assist.useSel = !!sel;
    this.assistOpen = on;
    this.root.classList.toggle("has-assist", on);
    this.askBtn?.classList.toggle("is-on", on);
    this.askBtn?.setAttribute("aria-expanded", String(on));
    this.setMore(false);
    this.fitAssist(); // a column or a bottom sheet, by the viewer's width
    if (on) {
      this.root.append(this.assist.root);
      this.assist.mount();
      this.assist.focus();
    } else {
      this.assist.unmount();
      this.assist.root.remove();
      this.askBtn?.focus();
    }
    requestAnimationFrame(() => this.resized()); // the grid is narrower or wider now
  }

  askSelection() {
    return this.togglePanel(true, { sel: true });
  }

  // Hints only. The server reads the range again.
  selectionContext() {
    if (!this.sheet) return null;
    return { sheet: this.sheet.name, sel: { ...this.sel }, extra: this.extra.length, headers: this.sheet.headers || {},
      cell: (r, c) => this.cell(r, c), findings: this.audit?.items || [] }; // prettier-ignore
  }

  saveLog() {
    save();
  }

  // Preview without appending to the patch log.
  async previewPatch(ops, { show = true } = {}) {
    if (show) this.openRead?.abort();
    const base = this.att.wb?.patches;
    const sheet = K.opSheet(ops, this.sheet.name);
    const res = await applyEdit(this.att, this.lang, { patch: ops, confirmed: true, dry_run: true,
      sheet: this.sheets.some((s) => s.name === sheet) ? sheet : this.sheet.name, r0: 1, r1: 160 }); // prettier-ignore
    if (!res.ok) throw new Error(res.error || res.confirm || "");
    res._base = base;
    if (show) {
      this.previewing = { version: res.version, patches: [...K.logOf(this.att), res.patch] };
      this.render(res, { scrollTo: true });
      this.banner.hidden = false;
      this.banner.replaceChildren(icon("eye"), h("strong", { text: this.w.assist.previewing }),
        h("span", { text: K.diffCount(res.diff) === 1 ? this.w.assist.nCell1 : fill(this.w.assist.nCells, { n: K.fmtNumber(K.diffCount(res.diff), this.lang, 0) }) }),
        h("button", { type: "button", class: "btn btn-quiet wb-btn", text: this.w.assist.previewExit, onclick: () => this.endPreview() })); // prettier-ignore
      this.live.textContent = this.w.assist.previewing;
    }
    return res;
  }

  async endPreview() {
    if (!this.previewing) return;
    try {
      await this.reload(); // keep the banner and its log until the saved version is back
    } catch (error) {
      this.rowError(() => this.endPreview(), error);
    }
  }

  /** Scroll to and highlight what a version changed (« Voir »). */
  async showChange(diff, chartSheet = null) {
    const first = diff?.cells?.[0];
    const sheet = first?.sheet || chartSheet;
    if (sheet && sheet !== this.sheet.name) await this.switchSheet(sheet);
    this.changed = new Set((diff?.changed || []).filter((x) => x[0] === this.sheet.name).map((x) => `${x[1]}:${x[2]}`));
    if (first) this.select(K.parseRef(first.ref) || this.cur, false, true);
    else if (chartSheet) this.revealChart();
    this.paint();
  }

  async goTo(ref, input) {
    try {
      const { jump } = await import("./workbook-address.js");
      await jump(this, ref, input);
    } catch { toast(this.lang === "en" ? "Could not open this range." : "Impossible d’ouvrir cette plage.", "error"); }
  }

  layout(keepScroll = false, paint = true) {
    const s = this.sheet;
    this.ws = this.widths();
    this.left = K.lefts(this.ws);
    // the row numbers' column fits the last row number (« 50001 » would overflow 46 px)
    const digits = String(s.rows).length;
    this.headW = digits > 4 ? 12 + 9 * digits : HEAD_W;
    this.grid.style.setProperty("--wb-rhw", `${this.headW}px`);
    this.grid.style.setProperty("--wb-rowh", `${this.rowH}px`);
    const width = this.headW + this.left[this.ws.length + 1];
    this.grid.setAttribute("aria-rowcount", String(s.rows + 1));
    this.grid.setAttribute("aria-colcount", String(s.cols + 1));
    this.grid.setAttribute("aria-label", fill(this.w.grid, { sheet: s.name }));
    this.canvas.style.height = `${s.rows * this.rowH}px`;
    this.canvas.style.width = `${width}px`;
    this.colHead.style.width = `${width}px`;
    this.tabs.replaceChildren(...this.sheets.map((sh) =>
      h("button", { type: "button", role: "tab", class: "wb-tab", "aria-selected": String(sh.name === s.name),
        tabindex: sh.name === s.name ? "0" : "-1", text: sh.name, onclick: () => this.switchSheet(sh.name) }))); // prettier-ignore
    this.tabSel.replaceChildren(...this.sheets.map((sh) => h("option", { value: sh.name, selected: sh.name === s.name, text: sh.name })));
    if (!keepScroll) {
      this.grid.scrollTop = 0;
      this.grid.scrollLeft = 0;
    }
    this.drawCharts();
    if (paint) this.paint();
  }

  /** The frozen columns of the file (freeze panes), kept only while they leave the pane room to scroll. */
  frozenCols() {
    const s = this.sheet;
    const c = Math.min(s?.freeze?.c || 0, s?.cols || 0);
    if (!c) return 0;
    const room = this.grid.clientWidth - this.headW;
    return this.left[c + 1] <= room * 0.6 ? c : 0;
  }

  // Skip resizes that preserve the visible rows and columns.
  windowKey() {
    const s = this.sheet;
    const vr = K.virtualRows(Math.max(0, this.grid.scrollTop), this.grid.clientHeight - this.rowH, this.rowH, s.rows, 10);
    const vc = K.virtualCols(this.grid.scrollLeft, this.grid.clientWidth - this.headW, this.ws, 2);
    return `${vr.first}:${vr.last}:${vc.first}:${vc.last}:${this.frozenCols()}`;
  }

  // -- the sheet's charts: anchored where Excel puts them, their values read by the engine (workbook_api._charts)
  colLeft(c) {
    const n = this.ws.length;
    return c <= n + 1 ? this.left[c] : this.left[n + 1] + (c - n - 1) * 96;
  }

  drawCharts() {
    this.cancelChartDrag?.();
    const w = this.w;
    const list = (this.sheet?.charts || []).slice(0, 8);
    this.chartNodes = list.map((ch) => {
      let fig = null;
      try {
        fig = renderChart2(ch.spec, { lang: this.lang, compact: true });
      } catch {
        fig = null;
      }
      if (!fig) return null;
      const zoom = h("button", { type: "button", class: "btn btn-quiet btn-icon", title: w.fullscreen, "aria-label": w.fullscreen,
        onclick: () => {
          const box = h("dialog", { class: "modal wb-plot", "aria-label": ch.spec.title || w.chartsOn },
            h("button", { type: "button", class: "btn btn-quiet", text: w.close, onclick: () => box.close() }),
            renderChart2(ch.spec, { lang: this.lang }));
          box.onclose = () => box.remove();
          document.body.append(box);
          box.showModal();
        } }, icon("expand"));
      fig.querySelector(".c2-title-row")?.append(zoom);
      const local = this.locked || this.previewing || !Number.isInteger(ch.index);
      const handle = h("div", { class: "wb-chartmove", tabindex: "0", role: "group", title: w.moveChartHint,
        "aria-label": w.moveChartHint, "aria-keyshortcuts": "ArrowUp ArrowDown ArrowLeft ArrowRight" },
        local ? w.moveChartView : w.moveChart, h("span", { text: ch.at }));
      const node = h("figure", { class: "wb-chartbox", "data-at": ch.at },
        handle, fig, h("figcaption", { class: "wb-chartcap" }, icon("shield"), h("span", { text: fill(w.chartCite, { range: ch.data }) }))); // prettier-ignore
      node.style.inlineSize = `${Math.round(Math.min(narrow(640) ? 300 : 560, Math.max(280, (ch.w || 15) * 30)))}px`;
      node._at = ch;
      this.bindChartMove(node, handle, local);
      return node;
    }).filter(Boolean);
    this.chartLayer.replaceChildren(...this.chartNodes);
    this.chartLayer.hidden = !this.chartNodes.length;
    this.chartSpace();
    this.placeCharts();
  }

  bindChartMove(node, handle, local) {
    const position = handle.querySelector("span");
    const place = async ({ r, c }) => {
      const old = node._at;
      const at = K.refName(r, c);
      if (at === old.at || this.chartSaving) return this.placeCharts();
      node._at = { ...old, r, c, at };
      position.textContent = node.dataset.at = at;
      this.chartSpace();
      this.placeCharts();
      if (local) {
        this.live.textContent = this.w.moveChartView + " · " + at;
        return;
      }
      this.chartSaving = true;
      try {
        await this.commit({ op: "move_chart", sheet: this.sheet.name, index: old.index, from: old.at, at },
          "", false, { plain: true });
        if (node.isConnected) {
          // A refused edit leaves the old grid in place.
          node._at = old;
          position.textContent = node.dataset.at = old.at;
          this.chartSpace();
          this.placeCharts();
          return;
        }
        const moved = this.chartNodes.find(n => n._at.index === old.index && n._at.at === at);
        // A position-only edit should not reset the chosen chart view, legend or sort.
        if (moved && JSON.stringify(moved._at.spec) === JSON.stringify(old.spec))
          moved.querySelector(".c2-card")?.replaceWith(node.querySelector(".c2-card"));
        if (moved && document.activeElement === this.grid) moved.querySelector(".wb-chartmove").focus({ preventScroll: true });
      } finally {
        this.chartSaving = false;
      }
    };
    handle.addEventListener("keydown", e => {
      const delta = { ArrowLeft: [0, -1], ArrowRight: [0, 1], ArrowUp: [-1, 0], ArrowDown: [1, 0] }[e.key];
      if (!delta || this.cancelChartDrag || e.metaKey || e.ctrlKey || e.altKey) return;
      e.preventDefault();
      e.stopPropagation();
      const { r, c } = node._at;
      place({ r: Math.min(K.MAX_ROW, Math.max((this.sheet.freeze?.r || 0) + 1, r + delta[0])),
        c: Math.min(K.MAX_COL, Math.max(this.frozenCols() + 1, c + delta[1])) });
    });
    node.addEventListener("pointerdown", e => {
      if (e.button !== 0 || !e.isPrimary || this.chartSaving || this.cancelChartDrag ||
          e.target.closest("button,a,input,select,summary,details,[role=button]") ||
          !e.target.closest(".wb-chartmove,.c2-head,.wb-chartcap")) return;
      e.preventDefault();
      e.stopPropagation();
      handle.focus({ preventScroll: true });
      node.setPointerCapture(e.pointerId);
      const box = node.getBoundingClientRect();
      const pane = this.chartLayer.getBoundingClientRect();
      const freeze = this.frozenCols(), rows = this.sheet.freeze?.r || 0;
      const controller = new AbortController();
      const options = { signal: controller.signal, capture: true };
      let destination;
      const move = ev => {
        if (ev.pointerId !== e.pointerId) return;
        const dx = ev.clientX - e.clientX, dy = ev.clientY - e.clientY;
        if (!destination && Math.hypot(dx, dy) < 4) return;
        const x = Math.max(-this.grid.scrollLeft, Math.min(box.left - pane.left + dx, pane.width - 80));
        const y = Math.max(-this.grid.scrollTop, Math.min(box.top - pane.top + dy, pane.height - 44));
        destination = K.chartAnchor(this.left, this.rowH, x + this.grid.scrollLeft + this.left[freeze + 1],
          y + this.grid.scrollTop + rows * this.rowH, freeze, rows);
        node.style.transform = "translate(" + x + "px," + y + "px)";
        position.textContent = K.refName(destination.r, destination.c);
      };
      const finish = commit => {
        controller.abort();
        this.cancelChartDrag = null;
        if (node.hasPointerCapture(e.pointerId)) node.releasePointerCapture(e.pointerId);
        node.classList.remove("is-moving");
        this.root.classList.remove("is-wbdragging");
        position.textContent = node._at.at;
        if (commit && destination) place(destination);
        else this.placeCharts();
      };
      const stop = ev => {
        if (ev.pointerId !== e.pointerId) return;
        if (ev.type === "pointerup") move(ev);
        finish(ev.type === "pointerup");
      };
      this.cancelChartDrag = () => finish(false);
      this.root.classList.add("is-wbdragging");
      node.classList.add("is-moving");
      node.addEventListener("pointermove", move, options);
      for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) node.addEventListener(type, stop, options);
      window.addEventListener("blur", this.cancelChartDrag, options);
      window.addEventListener("keydown", ev => {
        if (ev.key !== "Escape") return;
        ev.preventDefault();
        ev.stopPropagation();
        finish(false);
      }, options);
    });
  }

  chartSpace() {
    // under the column heads and the frozen rows, as in Excel (a chart scrolls under them, never over them)
    this.chartLayer.style.insetBlockStart = `${this.rowH * (1 + (this.sheet.freeze?.r || 0))}px`;
    const right = Math.max(0, ...this.chartNodes.map((n) => this.colLeft(n._at.c) + 600));
    if (right > this.left[this.ws.length + 1]) {
      this.canvas.style.width = `${this.headW + right}px`;
      this.colHead.style.width = `${this.headW + right}px`;
    }
    const bottom = Math.max(this.sheet.rows * this.rowH, ...this.chartNodes.map(n => (n._at.r - 1) * this.rowH + 520));
    this.canvas.style.height = bottom + "px";
  }

  /** The charts where the grid is scrolled, under the frozen rows and columns too (the frozen columns change with
   * the pane's width: read at each paint). */
  placeCharts(freezeC = this.frozenCols()) {
    if (!this.chartNodes?.length) return;
    const g = this.grid;
    const frozen = this.sheet.freeze?.r || 0;
    const fw = this.left[freezeC + 1] || 0;
    this.chartLayer.style.insetInlineStart = `${this.headW + fw}px`;
    for (const n of this.chartNodes) {
      const ch = n._at;
      // A chart anchored inside a frozen heading starts just below it, with its controls reachable.
      const x = Math.max(6, this.colLeft(ch.c) - fw);
      const y = Math.max(6, (ch.r - 1 - frozen) * this.rowH);
      n.style.transform = `translate(${x - g.scrollLeft}px, ${y - g.scrollTop}px)`;
    }
  }

  /** The last chart of the sheet in view, marked as new (« Graphique ajouté »). */
  revealChart() {
    const n = this.chartNodes?.[this.chartNodes.length - 1];
    if (!n) return;
    const ch = n._at;
    this.grid.scrollTop = Math.max(0, (ch.r - 1 - (this.sheet.freeze?.r || 0)) * this.rowH - 6);
    this.grid.scrollLeft = Math.max(0, this.colLeft(ch.c) - (this.left[this.frozenCols() + 1] || 0) - 6);
    this.placeCharts();
    n.classList.add("is-new");
  }

  // -- painting (virtual rows and columns; the frozen rows and columns stay)
  paint(scrolling = false, rowsLoaded = false) {
    const s = this.sheet;
    if (!s || !this.grid) return;
    if (scrolling) this.deferAnalysis?.();
    const headH = this.rowH;
    // the pane is measured once, before the rows are rebuilt: reading it again afterwards would force a layout
    const g = this.grid;
    const view = { left: g.scrollLeft, top: Math.max(0, g.scrollTop), width: g.clientWidth, height: g.clientHeight };
    const vr = K.virtualRows(view.top, view.height - headH, this.rowH, s.rows, 10);
    const vc = K.virtualCols(view.left, view.width - this.headW, this.ws, 2);
    const freezeR = s.freeze?.r || 0;
    const freezeC = this.frozenCols();
    const key = `${vr.first}:${vr.last}:${vc.first}:${vc.last}:${freezeC}`;
    if (scrolling && this.painted === key) {
      this.placeCharts(freezeC);
      this.placeFloat(view, freezeC);
      return;
    }
    this.painted = key;
    this.grid.style.setProperty("--wb-fixw", `${this.headW + this.left[freezeC + 1]}px`);
    this.grid.classList.toggle("has-wbfc", freezeC > 0);
    const cols = [];
    for (let c = 1; c <= freezeC; c++) cols.push(c);
    for (let c = Math.max(vc.first, freezeC + 1); c <= vc.last; c++) cols.push(c);
    const rs = this.ranges();
    const columns = `${vc.first}:${vc.last}:${freezeC}`;
    const reuse = (scrolling || rowsLoaded) && this.headerKey === columns;
    if (!reuse) {
      this.headerKey = columns;
      this.paintHeader(cols, freezeC, rs);
    }
    this.paintRows(cols, freezeR, freezeC, rs, vr, reuse);
    this.placeCharts(freezeC);
    this.placeFloat(view, freezeC);
    const active = this.cur && `wbc-${this.cur.r}-${this.cur.c}`;
    if (active && this.canvas.querySelector(`#${active}`)) this.grid.setAttribute("aria-activedescendant", active);
    else this.grid.removeAttribute("aria-activedescendant");
    const need = K.missingWindow((r) => this.rows.has(r), vr.first, vr.last, s.rows, 200);
    // Each request carries the whole file. During a long drag only ask for the window where it ends.
    clearTimeout(this.rowTimer);
    if (need && !this.fetching) {
      if (scrolling) this.rowTimer = setTimeout(() => this.fetch(need.r0, need.r1), 160);
      else this.fetch(need.r0, need.r1);
    }
  }

  paintHeader(cols, freezeC, rs) {
    const s = this.sheet;
    const headers = s.headers || {};
    // column heads: letter, header name, type glyph; the corner and the frozen ones in the sticky block
    const fixHead = h("div", { class: "wb-fix" }, h("div", { class: "wb-corner", role: "columnheader", "aria-colindex": "1", title: this.w.selAll },
      h("span", { class: "sr-only", text: this.w.rowsHead }))); // prettier-ignore
    const heads = [fixHead];
    const colOn = (c) => rs.some((x) => c >= x.c0 && c <= x.c1);
    for (const c of cols) {
      const L_ = K.colLetter(c);
      const info = headers[L_];
      const el = h("div", { class: `wb-ch${colOn(c) ? " is-on" : ""}`, role: "columnheader", "aria-colindex": String(c + 1),
        "data-c": String(c), title: info ? info[0] : L_ },
        h("span", { class: "wb-letter", text: L_ }), info ? h("span", { class: "wb-hname", text: info[0] }) : null,
        h("button", { type: "button", class: "wb-cmenu", "aria-label": fill(this.w.colMenu, { col: L_ }), tabindex: "-1",
          onclick: (e) => { e.stopPropagation(); this.colMenu(c, e.currentTarget); } }, icon("chevron")),
        h("span", { class: "wb-rsz", title: fill(this.w.resize, { col: L_ }), "aria-hidden": "true",
          onpointerdown: (e) => this.resizeFrom(e, c, el),
          ondblclick: (e) => { e.stopPropagation(); this.commit({ op: "col_width", sheet: s.name, cols: `${L_}:${L_}`, width: "auto" }); } })); // prettier-ignore
      this.place(el, c);
      if (c <= freezeC) fixHead.append(el);
      else heads.push(el);
    }
    this.colHead.replaceChildren(...heads);
  }

  paintRows(cols, freezeR, freezeC, rs, vr, reuse) {
    const s = this.sheet;
    const rowOn = (r) => rs.some((x) => r >= x.r0 && r <= x.r1);
    // rows: the frozen ones first (sticky), then the window
    const rowsToDraw = [];
    for (let r = 1; r <= Math.min(freezeR, s.rows); r++) rowsToDraw.push([r, true]);
    for (let r = Math.max(vr.first, freezeR + 1); r <= vr.last; r++) rowsToDraw.push([r, false]);
    // Vertical scroll or a row response. take() gives each loaded row a distinct Map.
    const old = reuse ? [...this.canvas.children] : [];
    const loaded = new Map(old.map((line) => [line._row, line]));
    const frag = [];
    for (const [r, frozen] of rowsToDraw) {
      const row = this.rows.get(r);
      if (row && loaded.has(row)) {
        frag.push(loaded.get(row));
        continue;
      }
      // Recycle bare row numbers in place, never cells or frozen rows.
      const slot = old[frag.length];
      const placeholder = !row && !frozen && r !== this.cur.r;
      const head = placeholder && slot?._head;
      if (head) {
        head.dataset.r = head.firstChild.data = String(r);
        head.classList.toggle("is-on", rowOn(r));
        slot.setAttribute("aria-rowindex", String(r + 1));
        slot.style.transform = `translateY(${(r - 1) * this.rowH}px)`;
        frag.push(slot);
        continue;
      }
      const fix = h("div", { class: "wb-fix" }, h("div", { class: `wb-rh${rowOn(r) ? " is-on" : ""}`, role: "rowheader", "aria-colindex": "1",
        "data-r": String(r), text: String(r) })); // prettier-ignore
      const cells = [fix];
      // Keep the active cell even while loading.
      for (const c of row || r === this.cur.r ? cols : []) {
        const cell = row?.get(c);
        const flags = cell ? cell[2] : "";
        const id = `wbc-${r}-${c}`;
        const edges = K.rangeEdges(rs, r, c);
        const look = this.styles.get(`${r}:${c}`);
        const el = h("div", { id, class: `wb-c${flags.includes("n") ? " is-wbnum" : ""}${flags.includes("e") ? " is-wberr" : ""}${flags.includes("b") || look?.b ? " is-bold" : ""}${flags.includes("f") ? " is-f" : ""}${this.changed?.has(`${r}:${c}`) ? " is-wbchanged" : ""}${this.pending?.has(`${r}:${c}`) ? " is-bird-pending" : ""}${look ? lookClass(look) : ""}${selClass(edges, this.cur.r === r && this.cur.c === c)}`,
          role: "gridcell", "aria-colindex": String(c + 1), "aria-selected": String(edges !== null),
          "data-r": String(r), "data-c": String(c) },
          flags.includes("e") ? icon("alert", "wb-erricon") : null,
          cell ? h("span", { class: "wb-t", text: cell[1] }) : null); // prettier-ignore
        if (look && (look.bg || look.fg) && !flags.includes("e")) paintLook(el, look);
        this.place(el, c, r);
        // « Renvoyer à la ligne » shows when the text is longer than its cell (about 7 px a character)
        if (look?.w && cell && String(cell[1]).length * 7 > parseFloat(el.style.width) - 14) el.classList.add("is-wrap");
        if (c <= freezeC) fix.append(el);
        else cells.push(el);
      }
      const line = h("div", { class: `wb-r${frozen ? " is-frozen" : ""}${row ? "" : " is-wbloading"}`, role: "row", "aria-rowindex": String(r + 1) }, cells);
      if (row) line._row = row;
      if (placeholder) line._head = fix.firstElementChild;
      if (frozen) line.style.top = `${r * this.rowH}px`;
      else line.style.transform = `translateY(${(r - 1) * this.rowH}px)`;
      frag.push(line);
    }
    if (!reuse) return this.canvas.replaceChildren(...frag);
    const keep = new Set(frag);
    for (const line of old) if (!keep.has(line)) line.remove();
    let next = this.canvas.firstElementChild;
    for (const line of frag) {
      if (line === next) next = next.nextElementSibling;
      else this.canvas.insertBefore(line, next);
    }
  }

  place(el, c, r = 0) {
    el.style.left = `${this.headW + this.left[c]}px`;
    let width = this.ws[c - 1];
    const m = r && (this.sheet.merged || []).find((x) => x[0] === r && x[2] === r && x[1] === c && x[3] > c);
    if (m) {
      width = this.left[Math.min(m[3], this.ws.length) + 1] - this.left[c];
      el.classList.add("is-merged");
    }
    el.style.width = `${width}px`;
  }

  inSel(r, c) {
    return K.inRanges(this.ranges(), r, c);
  }

  /** The selection drawn again on the cells and heads already there (a drag: no node is rebuilt). */
  paintSel() {
    const rs = this.ranges();
    for (const el of this.canvas.querySelectorAll(".wb-c")) {
      const r = Number(el.dataset.r);
      const c = Number(el.dataset.c);
      const edges = K.rangeEdges(rs, r, c);
      el.classList.remove(...SEL_CLASSES);
      const cls = selClass(edges, this.cur.r === r && this.cur.c === c).trim();
      if (cls) el.classList.add(...cls.split(" "));
      el.setAttribute("aria-selected", String(edges !== null));
    }
    for (const el of this.colHead.querySelectorAll(".wb-ch")) {
      const c = Number(el.dataset.c);
      el.classList.toggle("is-on", rs.some((x) => c >= x.c0 && c <= x.c1));
    }
    for (const el of this.canvas.querySelectorAll(".wb-rh")) {
      const r = Number(el.dataset.r);
      el.classList.toggle("is-on", rs.some((x) => r >= x.r0 && r <= x.r1));
    }
    this.placeFloat();
  }

  // Only the handles always follow the selection corner.
  placeFloat(view, freezeC) {
    const f = this.float;
    const s = this.sheet;
    if (!f || !s || !this.left) return;
    const x = K.normRange(this.sel);
    const single = x.r0 === x.r1 && x.c0 === x.c1 && !this.extra.length;
    const typing = document.activeElement === this.fbar;
    const el = this.grid;
    const g = view
      ? { scrollLeft: view.left, scrollTop: view.top, clientWidth: view.width, clientHeight: view.height }
      : { scrollLeft: el.scrollLeft, scrollTop: el.scrollTop, clientWidth: el.clientWidth, clientHeight: el.clientHeight };
    const frR = Math.min(s.freeze?.r || 0, s.rows);
    const frC = freezeC ?? this.frozenCols();
    const headH = this.rowH;
    // the pane's free area (under the heads and the frozen rows, right of the frozen columns), in content pixels
    const X0 = g.scrollLeft + this.headW + this.left[frC + 1];
    const X1 = g.scrollLeft + g.clientWidth;
    const Y0 = g.scrollTop + headH * (1 + frR);
    const Y1 = g.scrollTop + g.clientHeight;
    const colX = (c, end) => (c <= frC ? g.scrollLeft : 0) + this.headW + this.left[Math.min(c, this.ws.length) + (end ? 1 : 0)];
    const rowY = (r, end) => (r <= frR ? g.scrollTop : 0) + headH + (r - (end ? 0 : 1)) * this.rowH;
    const xl = colX(x.c0, false), xr = colX(x.c1, true), yt = rowY(x.r0, false), yb = rowY(x.r1, true); // prettier-ignore
    const inView = xr >= (x.c1 <= frC ? g.scrollLeft : X0) && xl <= X1 && yb >= (x.r1 <= frR ? g.scrollTop : Y0) && yt <= Y1;
    const show = inView && !typing && !this.previewing && (!single || this.filled(x.r0, x.c0));
    f.hidden = !show;
    const dock = this.rowH === ROW_H_PHONE || g.clientWidth <= 560;
    const ask = this.askSel;
    if (dock && ask.parentNode === f) {
      ask.style.transform = "";
      this.nameBox.after(ask);
    } else if (!dock && ask.parentNode !== f) f.append(ask);
    // Keep the formula field still as the button hides during typing.
    ask.style.visibility = dock && !show ? "hidden" : "";
    if (!show) return;
    const label = fill(this.w.askSel, { range: K.selLabel(x, s.rows, s.cols) });
    if (ask.title !== label) {
      ask.title = label;
      ask.setAttribute("aria-label", label);
    }
    const touch = !!this.touch;
    const cornerIn = xr <= X1 && yb <= Y1 && xr >= X0 - 1 && yb >= Y0 - 1;
    this.grip.hidden = !(touch && cornerIn);
    if (!this.grip.hidden) this.grip.style.transform = `translate(${xr - 11}px, ${yb - 11}px)`;
    this.fillH.hidden = touch || !cornerIn || this.extra.length > 0;
    if (!this.fillH.hidden) this.fillH.style.transform = `translate(${xr - 6}px, ${yb - 6}px)`;
    if (dock) return;
    const size = touch ? 34 : 24;
    const gap = touch ? 16 : 2;
    const bx = Math.max(X0 + 2, Math.min(xr + gap, X1 - size - 6));
    const by = Math.max(Y0 + 2, Math.min(yb + gap, Y1 - size - 6));
    ask.style.transform = `translate(${bx}px, ${by}px)`;
  }

  async readRows(r0, r1, lang, signal) {
    const sheet = this.sheet.name;
    const version = this.previewing?.version ?? this.version;
    const patches = this.previewing?.patches ?? K.logOf(this.att);
    const res = await call("rows", this.att, lang, { sheet, r0, r1, patches }, signal);
    const d = await res.json(), w = d.window;
    if (!d.ok || d.version !== version || w?.sheet !== sheet || w.r0 !== r0 || w.r1 !== r1 || !Array.isArray(w.rows))
      throw new Error("Invalid workbook window");
    return w;
  }

  rowError(retry, error = null) {
    if (!this.root?.isConnected) return;
    this.retryRows?.remove();
    const box = this.retryRows = h("div", { class: "wb-preview", role: "alert" }, icon("alert"),
      h("span", { text: error?.retryAfter ? error.message :
        this.lang === "en" ? "Could not load these rows." : "Impossible de charger ces lignes." }),
      h("button", { type: "button", class: "btn btn-quiet wb-btn", text: this.w.assist.retry,
        onclick: () => { box.remove(); this.failures = 0; this.grid.focus(); retry(); } }));
    this.banner.after(box);
  }

  async fetch(r0, r1) {
    if (this.staleRead || this.fetching || this.failures >= 3) return;
    const rows = this.rows;
    this.rowRequest = new AbortController();
    for (let r = r0; r <= r1; r++) if (!this.rows.has(r)) this.rows.set(r, null); // placeholder: asked once
    this.fetching = this.readRows(r0, r1, this.lang, this.rowRequest.signal)
      .then((win) => {
        if (rows !== this.rows) return;
        for (let r = r0; r <= r1; r++) if (this.rows.get(r) === null) this.rows.delete(r);
        this.take(win);
        if (this.cur.r >= r0 && this.cur.r <= r1 && document.activeElement !== this.fbar) this.syncFormula();
        this.stats();
        this.failures = 0;
      })
      .catch((error) => {
        if (rows !== this.rows || this.staleRead) return;
        for (let r = r0; r <= r1; r++) if (this.rows.get(r) === null) this.rows.delete(r);
        this.failures = error?.retryAfter ? 3 : (this.failures || 0) + 1;
        if (this.failures === 3) this.rowError(() => this.paint(), error);
      })
      .finally(() => {
        if (rows !== this.rows) return;
        this.fetching = null; // then the next window the view needs (never more than one request in flight)
        if ((this.failures || 0) < 3 && this.root?.isConnected) this.paint(false, true);
        this.deferAnalysis?.();
      });
  }

  // -- selection and the formula bar
  // Shift extends the active range. Ctrl or ⌘ adds a range.
  select(at, extend = false, scroll = true, { add = false } = {}) {
    this.chartLayer?.querySelector(".is-new")?.classList.remove("is-new");
    const s = this.sheet;
    const r = Math.min(Math.max(1, at.r), s.rows);
    const c = Math.min(Math.max(1, at.c), s.cols);
    if (!extend && !this.keepRanges(add)) return false; // ten ranges already: the selection stays as it is
    this.picks = (this.picks || 0) + 1; // past the opening cell, the selection is the person's
    this.cur = { r, c };
    if (extend) {
      this.sel.r1 = r;
      this.sel.c1 = c;
    } else this.sel = { r0: r, c0: c, r1: r, c1: c };
    this.selected(scroll);
    return true;
  }

  keepRanges(add) {
    if (!add) return (this.extra = []), true;
    if (this.extra.length >= K.MAX_RANGES - 1) {
      // an eleventh range is refused in plain sight (a toast, read out too): the ten selected ones are kept, never
      // silently replaced by the new one
      if (!(Date.now() - (this.maxSaid || 0) < 1500)) toast(this.w.selMax, "info");
      this.maxSaid = Date.now();
      return false;
    }
    this.extra = [...this.extra, { ...this.sel }];
    return true;
  }

  /** A whole range at once (a column, a row, the sheet): `cur` is its active cell. */
  setRange(sel, cur, { add = false, scroll = false } = {}) {
    const s = this.sheet;
    if (!this.keepRanges(add)) return false;
    this.sel = { r0: Math.max(1, sel.r0), c0: Math.max(1, sel.c0), r1: Math.min(s.rows, sel.r1), c1: Math.min(s.cols, sel.c1) };
    this.cur = { r: Math.min(Math.max(1, cur.r), s.rows), c: Math.min(Math.max(1, cur.c), s.cols) };
    this.selected(scroll);
    return true;
  }

  // Shift extends a row or column selection from the first header clicked.
  selectCols(c0, c1, opts) {
    const top = this.firstData().r;
    return this.setRange({ r0: 1, c0, r1: this.sheet.rows, c1 }, { r: Math.min(top, this.sheet.rows), c: c0 }, opts);
  }

  selectRows(r0, r1, opts) {
    return this.setRange({ r0, c0: 1, r1, c1: this.sheet.cols }, { r: r0, c: 1 }, opts);
  }

  selectAll() {
    this.setRange({ r0: 1, c0: 1, r1: this.sheet.rows, c1: this.sheet.cols }, this.cur);
  }

  /** The name box's text: « B2:D14 », « B:B », and « +2 » when other ranges are selected too. */
  selName() {
    const s = this.sheet;
    const x = K.normRange(this.sel);
    const one = x.r0 === x.r1 && x.c0 === x.c1 ? K.refName(x.r0, x.c0) : K.selLabel(x, s.rows, s.cols);
    return this.extra.length ? `${one} +${this.extra.length}` : one;
  }

  syncFormula() {
    const { r, c } = this.cur;
    const cell = this.cell(r, c);
    this.fbar.value = this.editText(cell);
    this.fbar.classList.toggle("is-f", !!cell && cell[2].includes("f"));
  }

  // Sync the controls to the active selection.
  selected(scroll = true) {
    const { r, c } = this.cur;
    this.nameBox.textContent = this.selName();
    this.syncFormula();
    if (scroll) this.reveal(r, c);
    this.paint();
    this.stats();
    this.syncFmt();
    this.tellPanel();
  }

  tellPanel() {
    if (!this.assistOpen) return;
    // the panel's chip and suggestions follow the selection (not on every arrow key of a fast move)
    clearTimeout(this.selTimer);
    this.selTimer = setTimeout(() => this.assist?.selectionChanged(), 150);
  }

  editText(cell) {
    if (!cell) return "";
    const edit = cell[3] ?? cell[1];
    return this.english && cell[2].includes("f") && cell[4] ? cell[4] : edit;
  }

  reveal(r, c) {
    const g = this.grid;
    const freezeH = (this.sheet.freeze?.r || 0) * this.rowH;
    const top = (r - 1) * this.rowH;
    const viewTop = g.scrollTop + freezeH;
    const viewH = g.clientHeight - this.rowH - freezeH;
    if (r > (this.sheet.freeze?.r || 0)) {
      if (top < viewTop) g.scrollTop = Math.max(0, top - freezeH);
      else if (top + this.rowH > viewTop + viewH) g.scrollTop = top + this.rowH - viewH - freezeH;
    }
    const fc = this.frozenCols();
    if (c <= fc) return; // a frozen column is always in view
    const fw = this.left[fc + 1]; // the frozen columns cover the left of the pane
    const x = this.left[c];
    const wd = this.ws[c - 1];
    const viewW = g.clientWidth - this.headW;
    if (x - fw < g.scrollLeft) g.scrollLeft = x - fw;
    else if (x + wd > g.scrollLeft + viewW) g.scrollLeft = x + wd - viewW;
  }

  stats() {
    const w = this.w;
    const vals = [];
    const ranges = this.ranges();
    if (ranges.reduce((n, r) => n + (r.r1 - r.r0 + 1) * (r.c1 - r.c0 + 1), 0) > 50000) {
      this.status.textContent = this.lang === "en" ? "Selection too large for totals" : "Sélection trop grande pour les totaux";
      return;
    }
    if (!ranges.every(x => this.loaded(x))) {
      this.status.textContent = this.lang === "en" ? "Some rows are not loaded" : "Certaines lignes ne sont pas chargées";
      return;
    }
    K.eachCell(ranges, (r, c) => {
      const cell = this.cell(r, c);
      if (!cell) return;
      const x = cell[2].includes("n") ? K.cellNumber(cell[1], this.lang) : null;
      vals.push(x ?? cell[1]);
    });
    const st = K.selectionStats(vals);
    const parts = [];
    if (st.sum !== null && st.count > 1) {
      parts.push(`${w.sum} ${K.fmtNumber(st.sum, this.lang)}`, `${w.mean} ${K.fmtNumber(st.mean, this.lang)}`);
    }
    if (st.count > 1) parts.push(`${w.count} ${st.count}`);
    this.status.textContent = parts.join(" · ");
  }

  filled(r, c) {
    const cell = this.cell(r, c);
    return !!cell && cell[1] !== "";
  }

  key(e) {
    if (e.target !== this.grid) return;
    const s = this.sheet;
    const ctrl = e.ctrlKey || e.metaKey;
    if (ctrl && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "g") {
      e.preventDefault();
      e.stopPropagation();
      return this.nameBox.click();
    }
    const keyName = e.key === "Tab" && e.shiftKey ? "ShiftTab" : e.key;
    if (["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "PageUp", "PageDown", "Home", "End", "Tab", "ShiftTab"].includes(keyName)) {
      e.preventDefault();
      const page = Math.max(1, Math.floor(this.grid.clientHeight / this.rowH) - 2);
      const next = K.moveCell(this.cur, keyName, { rows: s.rows, cols: s.cols, page, ctrl,
        edge: (r, c, dr, dc) => K.dataEdge((rr, cc) => this.filled(rr, cc), { r, c }, dr, dc, s.rows, s.cols) }); // prettier-ignore
      this.select(next, e.shiftKey && keyName !== "ShiftTab");
      return;
    }
    if (e.key === "F2" || e.key === "Enter") {
      e.preventDefault();
      this.fbar.focus();
      this.fbar.setSelectionRange(this.fbar.value.length, this.fbar.value.length);
      return;
    }
    if (e.key === "Delete" || e.key === "Backspace") {
      e.preventDefault();
      this.commit(this.ranges().map((x) => ({ op: "clear", range: K.rangeName(this.sheet.name, x) })));
      return;
    }
    const low = e.key.toLowerCase();
    if (ctrl && !e.altKey && low === "c") {
      e.preventDefault();
      this.copy();
      return;
    }
    if (ctrl && !e.altKey && low === "a") {
      e.preventDefault();
      this.selectAll();
      return;
    }
    if (ctrl && !e.altKey && !e.shiftKey && (low === "d" || low === "r")) {
      e.preventDefault(); // Ctrl+D / Ctrl+R: the first row / column of the range recopied over the rest
      this.fill(low === "d" ? "down" : "right");
      return;
    }
    if (e.key === "ContextMenu" || (e.shiftKey && e.key === "F10")) {
      // the menu key: the row's actions (Maj+Espace selects it first), at its number
      const rh = this.grid.querySelector(`.wb-rh[data-r="${this.cur.r}"]`);
      if (rh) {
        e.preventDefault();
        const box = rh.getBoundingClientRect();
        this.rowMenu(this.cur.r, box.right, box.bottom);
      }
      return;
    }
    if (e.key === " " && (ctrl || e.shiftKey) && !e.altKey) {
      // Maj+Espace: the rows of the active range; Ctrl+Espace: its columns (both: the sheet)
      e.preventDefault();
      const x = K.normRange(this.sel);
      if (ctrl && e.shiftKey) this.selectAll();
      else if (ctrl) this.setRange({ r0: 1, c0: x.c0, r1: s.rows, c1: x.c1 }, this.cur);
      else this.setRange({ r0: x.r0, c0: 1, r1: x.r1, c1: s.cols }, this.cur);
      return;
    }
    if (ctrl && !e.altKey && !e.shiftKey && (low === "b" || low === "u")) {
      // Ctrl+B gras, Ctrl+U souligné (Ctrl+I stays « Demander à Bird »: the italic has its button)
      e.preventDefault();
      this.toggleFormat(low === "b" ? "bold" : "underline");
      return;
    }
    if (e.key === "Escape") return; // the viewer closes (the dialog, or the canvas panel beside the chat)
    if (e.key.length === 1 && !ctrl && !e.altKey) {
      e.preventDefault();
      this.fbar.value = e.key;
      this.fbar.focus();
    }
  }

  fbarKey(e) {
    if (e.key === "Enter") {
      e.preventDefault();
      const op = K.editOp(this.sheet.name, this.cur.r, this.cur.c, this.fbar.value);
      this.commit(op).then(() => this.grid.focus({ preventScroll: true }));
    } else if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      this.fbar.value = this.editText(this.cell(this.cur.r, this.cur.c));
      this.grid.focus({ preventScroll: true });
    }
  }

  loaded(s) {
    for (let r = s.r0; r <= s.r1; r++) if (!this.rows.get(r)) return false;
    return true;
  }

  copy() {
    if (this.extra.length) return toast(this.w.copyMulti, "info"); // as in Excel: one rectangle at a time
    const s = K.normRange(this.sel);
    if (s.r1 - s.r0 >= 5000 || !this.loaded(s))
      return toast(this.lang === "en" ? "Copy up to 5,000 loaded rows at a time." : "Copiez au maximum 5 000 lignes déjà chargées à la fois.", "info");
    const rows = [];
    for (let r = s.r0; r <= s.r1; r++) {
      const row = [];
      for (let c = s.c0; c <= s.c1; c++) row.push(this.cell(r, c)?.[1] ?? "");
      rows.push(row);
    }
    navigator.clipboard?.writeText(K.toTsv(rows)).catch(() => {});
  }

  // Touch scrolls the grid. Drag the grip to extend a touch selection.
  pointer(e, edit = false) {
    const t = e.target;
    if (t.closest?.(".wb-selfloat, .wb-cmenu, .wb-rsz")) return;
    const add = (e.ctrlKey || e.metaKey) && !edit;
    const touch = e.pointerType === "touch";
    if (e.type === "pointerdown") {
      if (e.button > 0) return;
      this.touch = touch || (e.pointerType !== "mouse" && this.touch);
    }
    const focus = () => setTimeout(() => this.grid.focus({ preventScroll: true }), 0);
    const el = t.closest?.(".wb-c");
    if (el) {
      const at = { r: Number(el.dataset.r), c: Number(el.dataset.c) };
      const taken = this.select(at, e.shiftKey && !edit, false, { add });
      if (edit) return this.fbar.focus();
      focus();
      if (taken && !touch && e.type === "pointerdown") this.dragFrom(e, "cell");
      return;
    }
    if (edit) return;
    const s = this.sheet;
    const ch = t.closest?.(".wb-ch");
    if (ch) {
      const c = Number(ch.dataset.c);
      // Maj: from the anchor column (sel.c0 stays the anchor, so the next Maj + click extends from it again)
      if (e.shiftKey) this.setRange({ r0: 1, c0: this.sel.c0, r1: s.rows, c1: c }, this.cur);
      else if (this.selectCols(c, c, { add }) === false) return focus();
      focus();
      if (!touch) this.dragFrom(e, "col");
      return;
    }
    const rh = t.closest?.(".wb-rh");
    if (rh) {
      const r = Number(rh.dataset.r);
      if (e.shiftKey) this.setRange({ r0: this.sel.r0, c0: 1, r1: r, c1: s.cols }, this.cur);
      else if (this.selectRows(r, r, { add }) === false) return focus();
      focus();
      if (!touch) this.dragFrom(e, "row");
      return;
    }
    if (t.closest?.(".wb-corner")) {
      this.selectAll();
      focus();
    }
  }

  /** The cell under a point of the screen (the frozen rows and columns stay where they are), kept inside the sheet. */
  cellAt(x, y) {
    const g = this.grid;
    const s = this.sheet;
    const box = g.getBoundingClientRect();
    const frR = Math.min(s.freeze?.r || 0, s.rows);
    const frC = this.frozenCols();
    const px = x - box.left - this.headW;
    const py = y - box.top - this.rowH;
    const c = px < this.left[frC + 1] ? K.colAt(this.left, Math.max(0, px)) : K.colAt(this.left, px + g.scrollLeft);
    const r = py < frR * this.rowH ? Math.floor(Math.max(0, py) / this.rowH) + 1 : Math.floor((py + g.scrollTop) / this.rowH) + 1;
    return { r: Math.min(Math.max(1, r), s.rows), c: Math.min(Math.max(1, c), s.cols) };
  }

  // Keep the anchor fixed and scroll as the pointer leaves the grid.
  dragFrom(e, kind) {
    this.endDrag?.();
    if (e.button !== 0) return;
    let last = { x: e.clientX, y: e.clientY };
    let moved = false;
    let timer = 0;
    const to = () => {
      const at = this.cellAt(last.x, last.y);
      const sel = this.sel;
      const r1 = kind === "col" ? sel.r1 : at.r;
      const c1 = kind === "row" ? sel.c1 : at.c;
      if (r1 === sel.r1 && c1 === sel.c1) return;
      moved = true;
      sel.r1 = r1;
      sel.c1 = c1;
      this.nameBox.textContent = this.selName();
      this.paintSel();
      this.stats();
    };
    const edge = () => {
      // outside the pane: it scrolls a row or a column at a time, the range follows
      const g = this.grid;
      const box = g.getBoundingClientRect();
      const dy = kind === "col" ? 0 : last.y > box.bottom - 6 ? 1 : last.y < box.top + this.rowH ? -1 : 0;
      const dx = kind === "row" ? 0 : last.x > box.right - 6 ? 1 : last.x < box.left + this.headW ? -1 : 0;
      if (dy) g.scrollTop += dy * this.rowH;
      if (dx) g.scrollLeft += dx * 48;
      if (dx || dy) to();
    };
    const move = (ev) => {
      last = { x: ev.clientX, y: ev.clientY };
      to();
    };
    const up = () => {
      this.endDrag?.();
      if (!moved) return;
      this.syncFmt();
      this.tellPanel();
    };
    this.endDrag = () => {
      clearInterval(timer);
      window.removeEventListener("pointermove", move, true);
      window.removeEventListener("pointerup", up, true);
      window.removeEventListener("pointercancel", up, true);
      this.endDrag = null;
    };
    timer = setInterval(edge, 60);
    window.addEventListener("pointermove", move, true);
    window.addEventListener("pointerup", up, true);
    window.addEventListener("pointercancel", up, true);
  }

  // Copy the last row or column in one patch on release.
  fillFrom(e) {
    if (e.button > 0) return;
    e.preventDefault();
    e.stopPropagation();
    const base = K.normRange(this.sel);
    let goal = null;
    this.root.classList.add("is-wbdragging"); // no text selected on the way (a chart, a menu under the pointer)
    const move = (ev) => {
      goal = K.fillTarget(base, this.cellAt(ev.clientX, ev.clientY));
      this.sel = { ...(goal ? goal.sel : base) };
      this.nameBox.textContent = this.selName();
      this.paintSel();
    };
    const up = (ev) => {
      window.removeEventListener("pointermove", move, true);
      window.removeEventListener("pointerup", up, true);
      window.removeEventListener("pointercancel", up, true);
      this.root.classList.remove("is-wbdragging");
      this.grid.focus({ preventScroll: true });
      if (!goal || ev.type === "pointercancel") return;
      const from = goal.dir === "down" ? { ...goal.sel, r0: base.r1 } : { ...goal.sel, c0: base.c1 };
      const made = K.fillOps(this.sheet.name, from, goal.dir, (r, c) => this.editText(this.cell(r, c)));
      if (made.error) return toast(made.error === "tooMany" ? this.w.pasteMany : this.w.fillOne, "info");
      return this.commit(made.ops, this.lang === "en" ? "Fill" : "Recopie");
    };
    window.addEventListener("pointermove", move, true);
    window.addEventListener("pointerup", up, true);
    window.addEventListener("pointercancel", up, true);
  }

  /** The grip at the selection's corner (a finger): dragging it extends the active range. */
  gripDown(e) {
    e.preventDefault();
    e.stopPropagation();
    this.dragFrom({ button: 0, clientX: e.clientX, clientY: e.clientY }, "cell");
  }

  tabKey(e) {
    const i = this.sheets.findIndex((s) => s.name === this.sheet.name);
    const d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!d) return;
    e.preventDefault();
    const next = this.sheets[(i + d + this.sheets.length) % this.sheets.length];
    this.switchSheet(next.name).then(() => this.tabs.querySelector('[aria-selected="true"]')?.focus());
  }

  addSheet(btn) {
    if (this.readOnly()) return;
    const foot = btn.parentNode, old = [...foot.children], en = this.lang === "en";
    const taken = n => this.sheets.some(s => s.name.toLowerCase() === n.toLowerCase());
    const base = en ? "Sheet " : "Feuille ";
    let i = 1;
    while (taken(base + i)) i++;
    const cancel = () => { foot.onkeydown = null; foot.replaceChildren(...old); btn.focus(); };
    const input = h("input", { class: "wb-sheet-name", "aria-label": en ? "Sheet name" : "Nom de la feuille",
      value: base + i, autocomplete: "off", oninput: () => input.setCustomValidity("") });
    const back = button("btn-quiet btn-icon", "cross", this.w.cancel, cancel);
    const ok = button("btn-primary btn-small", null, en ? "Add" : "Ajouter", async () => {
      const name = input.value.trim();
      const used = taken(name);
      if (used || name.length > 31 || !/[^\s\p{Cf}]/u.test(name) || /^'|'$|[\\/*?:\[\]\p{Cc}\p{Cs}]|^history$/iu.test(name)) {
        input.setCustomValidity(used ? (en ? "Sheet already exists." : "Cette feuille existe déjà.") :
          (en ? "Use 1–31 valid characters." : "Utilisez 1 à 31 caractères valides."));
        return input.reportValidity();
      }
      input.disabled = ok.disabled = back.disabled = true;
      const error = await this.commit({ op: "add_sheet", name });
      if (!foot.isConnected) return;
      input.disabled = ok.disabled = back.disabled = false;
      input.setCustomValidity(error || (en ? "Sheet not added." : "Feuille non ajoutée."));
      input.reportValidity();
    });
    foot.onkeydown = e => {
      e.stopPropagation();
      if (e.isComposing) return;
      if (e.key === "Escape") { e.preventDefault(); cancel(); }
      if (e.key === "Enter" && e.target === input) { e.preventDefault(); ok.click(); }
    };
    foot.replaceChildren(input, ok, back);
    input.focus();
    input.select();
  }

  async switchSheet(name, jumping = false) {
    if (this.staleRead) return toast(this.w.refreshFirst, "info");
    const sh = this.sheets.find((s) => s.name === name);
    if (!sh || sh === this.sheet) return;
    this.sheet = sh;
    this.resetRows(true);
    this.take(this.sheetWindows?.get(name));
    this.extra = [];
    this.changed = null;
    const rows = this.rows;
    this.layout(false, !jumping);
    if (jumping) return; // the address selects and paints the target window directly
    await this.fetching;
    if (rows !== this.rows || !this.root?.isConnected) return;
    this.select(this.firstData(), false);
  }

  setEnglish(on) {
    this.english = on;
    if (on && !this.enCache && this.lang !== "en") {
      const rows = this.rows;
      this.readRows(1, Math.min(this.sheet.rows, 500), "en")
        .then((win) => {
          if (rows !== this.rows) return;
          this.enCache = true;
          for (const row of win.rows)
            for (const cell of row.cells) {
              const mine = this.cell(row.r, cell[0]);
              if (mine && cell[2].includes("f")) mine[4] = cell[3];
            }
          this.select(this.cur, false, false);
        })
        .catch(error => { if (rows === this.rows && error?.retryAfter) toast(error.message, "info"); });
    } else this.select(this.cur, false, false);
  }

  // Detached cards must not edit another conversation.
  get locked() {
    return !!this.att?.delivered && (!this.att.workbookSource || this.owner !== state.conv ||
      !K.deliveredFile(this.owner, this.att.name, K.workbookFileOf(this.att)));
  }

  readOnly() {
    if (this.staleRead) {
      toast(this.w.refreshFirst, "info");
      return true;
    }
    if (!this.locked) return false;
    toast(this.w.deliveredOnly, "info");
    return true;
  }

  async commit(op, title = "", confirmed = false, { plain = false } = {}) {
    const w = this.w, adding = op.op === "add_sheet";
    if (this.readOnly()) return;
    if (this.previewing) await this.endPreview(); // an edit lands on the real cells, never on a preview's
    if (this.previewing) return;
    this.openRead?.abort();
    try {
      const res = await applyEdit(this.att, this.lang, { patch: { ops: Array.isArray(op) ? op : [op], origin: "user", ...(title ? { title } : {}) },
        sheet: adding ? op.name : this.sheet.name, r0: 1, r1: 160, confirmed }); // prettier-ignore
      if (!res.ok) {
        if (res.confirm && !confirmed) {
          // a deletion or a large overwrite: the person says yes first (never applied silently)
          if (!window.confirm(`${(res.lines || []).join("\n")}\n${w.confirmQ}`)) return;
          return this.commit(op, title, true, { plain });
        }
        if (adding) return res.error;
        toast(res.error ? `${w.rejected} : ${res.error.replace(/^formule refusée : |^formula rejected: /i, "")}` : w.rejected, "error");
        return;
      }
      this.redos = []; // a new edit: nothing left to redo
      save();
      this.after(res, { plain });
      if (adding) {
        this.select({r:1,c:1});
        this.tabs.lastChild?.scrollIntoView({block:"nearest"});
      }
    } catch (err) {
      if (adding) return err.message;
      toast(String(err.message || err), "error");
    }
  }

  after(res, opts = {}) {
    const w = this.w;
    this.previewing = false;
    this.render(res, opts);
    this.assist?.syncCards?.(); // a new version: the panel's older cards lose « Annuler »
    const msg = fill(w.saved, { n: res.version, title: res.lines?.[0] || res.patch?.title || "" });
    this.live.textContent = msg;
    announce(msg);
  }

  /** Draw an /apply response, including previews. */
  render(res, { scrollTo = false, plain = false } = {}) {
    const keep = { ...this.cur };
    const sel = { ...this.sel, extra: this.extra };
    const top = this.grid?.scrollTop || 0;
    const left = this.grid?.scrollLeft || 0;
    const was = this.sheet.name;
    const first = res.diff?.cells?.[0];
    this.data.sheets = res.sheets;
    this.sheets = res.sheets;
    const want = res.window?.sheet || this.sheet.name;
    this.sheet = this.sheets.find((s) => s.name === want) || this.sheets[0];
    if (!this.previewing) {
      this.banner.hidden = true; // the real state again: no « Aperçu » banner over it
      // a preview is drawn, never counted: the versions stay the applied ones
      this.version = res.version;
      this.versions = res.versions || this.versions;
      this.audit = res.audit || this.audit;
    }
    this.resetRows();
    this.take(res.window);
    this.changed = new Set(plain ? [] : (res.diff?.changed || []).filter((x) => x[0] === this.sheet.name).map((x) => `${x[1]}:${x[2]}`));
    this.build();
    if (plain && this.sheet.name === was) {
      // a change of look: the pane stays where the person is working
      this.grid.scrollTop = top;
      this.grid.scrollLeft = left;
    }
    const at = scrollTo && first && first.sheet === this.sheet.name ? K.parseRef(first.ref) : null;
    if (at) this.select(at, false, true);
    else this.keepSelection(sel, keep, was, !plain);
    if (plain && this.fmtFocus) {
      // the pressed format button is a new node: the focus goes back to it (keyboard), never lost to the grid
      const again = this.fmtBar.querySelector(`[data-fmt="${this.fmtFocus}"]`);
      this.fmtFocus = null;
      if (again) return again.focus({ preventScroll: true });
    }
    this.refocus();
  }

  /** Preserve the selected range on redraw. */
  keepSelection(sel, keep, sheetName, scroll = true) {
    this.select(keep, false, scroll);
    const s = this.sheet;
    const fits = (x) => Math.max(x.r0, x.r1) <= s.rows && Math.max(x.c0, x.c1) <= s.cols;
    const inside = sel && sheetName === s.name && fits(sel);
    const extra = inside ? (sel.extra || []).filter(fits) : [];
    if (!inside || (sel.r0 === sel.r1 && sel.c0 === sel.c1 && !extra.length)) return;
    this.sel = { r0: sel.r0, c0: sel.c0, r1: sel.r1, c1: sel.c1 };
    this.extra = extra;
    this.nameBox.textContent = this.selName();
    this.paint();
    this.stats();
    this.syncFmt();
  }

  /** The grid takes the focus back after a change, unless the person is typing in the Bird panel. */
  refocus() {
    if (this.assist?.root.contains(document.activeElement)) return;
    this.grid.focus({ preventScroll: true });
  }

  /** The record of the file read again (the conversation may have been loaded anew): false when it is gone. */
  rebind() {
    let att;
    if (this.att.workbookSource) {
      const source = this.owner === state.conv ? K.workbookFileOf(this.att) : null;
      const file = K.deliveredFile(state.conv, this.att.name, source, this.att.content);
      if (!file) return false;
      att = K.workbookRecord(file, this.att.delivered.version, this.att.delivered.family);
    } else att = record(this.att.name);
    if (!usable(att)) return false;
    if (this.owner !== state.conv) K.setOpenWorkbook(this.owner, null);
    this.owner = state.conv;
    this.att = att;
    if (viewer === this) K.setOpenWorkbook(this.owner, att);
    return true;
  }

  /** Rebuild from the log after undo, restore or an edit from either chat. Only the latest reload wins. */
  async reload({ changed = null, at = null, chartSheet = null, focus = true, say = false, act = null } = {}) {
    const my = (this.reloads = (this.reloads || 0) + 1);
    // Bird's steps to replay: the cursor module loads while the file is read (never before: no payload up front)
    const cursor = act?.steps?.length ? import("./bird-cursor.js").then(async (M) => (await M.ensureCss(), M)).catch(() => null) : null;
    const keep = { ...this.cur };
    const sel = { ...this.sel, extra: this.extra };
    const was = this.sheet?.name;
    const top = this.grid?.scrollTop || 0;
    const left = this.grid?.scrollLeft || 0;
    const had = !!this.root?.contains(document.activeElement);
    const sheet = at?.sheet || chartSheet || this.sheet.name;
    let d;
    try {
      d = await (await call("open", this.att, this.lang, { sheet, r0: 1, r1: 160 })).json();
    } catch (error) {
      if (my !== this.reloads || !this.root) return false;
      this.staleRead = true;
      this.rowRequest?.abort();
      this.rowError(() => this.reload({ changed, at, chartSheet, focus, say, act }), error);
      return false;
    }
    if (my !== this.reloads || !this.root) return; // a newer reload, or closed meanwhile
    this.staleRead = false;
    if (d.replay_error) return this.recover(d);
    const M = cursor ? await cursor : null;
    if (my !== this.reloads || !this.root) return;
    this.previewing = false;
    if (M || this.actor?.playing || chartSheet) {
      this.actor?.dispose(); // a newer state: an older replay ends where it is (its summary stays otherwise)
      this.actor = null;
    }
    this.load(d);
    // the cells Bird's steps will reach: drawn as they were until their step comes (bird-cursor.css)
    this.pending = M ? new Set((changed || []).filter((x) => x[0] === this.sheet.name).map((x) => `${x[1]}:${x[2]}`)) : null;
    this.changedFrom = changed;
    this.marks();
    this.build(); // a new frame: no « Aperçu » banner over the real state
    if (!focus && this.sheet.name === was) {
      this.grid.scrollTop = top;
      this.grid.scrollLeft = left;
    }
    const ref = at && at.sheet === this.sheet.name ? K.parseRef(at.ref) : null;
    const box = ref ? K.changedBox(changed, this.sheet.name) : null;
    // the changed cells become the selection: at once, or once Bird's replay is over (its own selection shows
    // each step meanwhile, the grid stays where the person was)
    const pick = (scroll) => {
      if (box) this.keepSelection(box, ref, this.sheet.name, scroll);
      else if (ref) this.select(ref, false, scroll);
    };
    if (ref && !M) pick(true);
    else this.keepSelection(sel, keep, was);
    if (chartSheet && chartSheet === this.sheet.name) this.revealChart();
    this.assist?.syncCards?.(); // the panel's « Annuler » / « Rétablir » follow the log
    if (focus || had) this.refocus();
    if (say) {
      const msg = fill(this.w.synced, { n: this.version });
      this.live.textContent = msg;
      announce(msg);
    }
    if (M) this.play(M, act, ref ? () => pick(false) : null);
  }

  /** Bird's steps replayed on what the grid already draws (a change applied after a preview, workbook.js render). */
  async replay(act, changed) {
    if (!act?.steps?.length) return;
    let M;
    try {
      M = await import("./bird-cursor.js");
      await M.ensureCss();
    } catch {
      return;
    }
    if (!this.root?.isConnected || !this.sheet) return;
    this.actor?.dispose();
    this.pending = new Set((changed || []).filter((x) => x[0] === this.sheet.name).map((x) => `${x[1]}:${x[2]}`));
    this.paint();
    return this.play(M, act);
  }

  /** The box of an A1 range of the shown sheet in the grid's own pixels ({x, y, w, h}), or null. */
  rangeBox(ref) {
    const [a, b] = String(ref || "").split(":");
    const p = K.parseRef(a);
    const q = K.parseRef(b || a);
    const s = this.sheet;
    if (!p || !q || !s || !this.left) return null;
    const c0 = Math.min(p.c, q.c, this.ws.length);
    const c1 = Math.min(Math.max(p.c, q.c), this.ws.length);
    const r0 = Math.min(p.r, q.r, s.rows);
    const r1 = Math.min(Math.max(p.r, q.r), s.rows);
    return { r0, c0, r1, c1, x: this.headW + this.left[c0], y: this.rowH * r0, w: this.left[c1 + 1] - this.left[c0], h: (r1 - r0 + 1) * this.rowH };
  }

  /** « Voir Bird agir »: Bird's cursor glides to each step's cells, selects them, the cells change, then the next
   * step (bird-cursor.js). Steps on another sheet are said, not shown. Every cell appears in the end, even stopped. */
  play(M, act, after = null) {
    const actor = (this.actor = new M.Actor({ layer: this.actLayer, bar: this.actBar, lang: this.lang, onUndo: act.onUndo || null }));
    const show = (keys) => {
      for (const k of keys) {
        if (!this.pending?.delete(k)) continue;
        const [r, c] = k.split(":");
        this.canvas?.querySelector(`#wbc-${r}-${c}`)?.classList.remove("is-bird-pending");
      }
    };
    return actor
      .play(act.steps, {
        locate: (st) => {
          if (this.actor !== actor || (st.sheet && st.sheet !== this.sheet.name)) return null;
          const box = this.rangeBox(st.ref);
          if (!box) return null;
          this.reveal(box.r0, box.c0);
          // the live line sits at the bottom of the grid, or at its top when Bird works in the lower half
          const g = this.grid;
          actor.box.classList.toggle("is-top", box.y - g.scrollTop + box.h / 2 > g.clientHeight / 2);
          return box;
        },
        reveal: (st) => {
          if (this.actor !== actor || !this.pending?.size) return;
          if (st.sheet && st.sheet !== this.sheet.name) return;
          const box = this.rangeBox(st.ref);
          if (!box) return;
          show([...this.pending].filter((k) => {
            const [r, c] = k.split(":").map(Number);
            return r >= box.r0 && r <= box.r1 && c >= box.c0 && c <= box.c1;
          }));
        },
      })
      .then(() => {
        if (this.actor !== actor) return;
        show([...(this.pending || [])]); // what no step named (a recalculated total)
        this.pending = null;
        after?.();
      });
  }

  /** Paste a range copied from a spreadsheet (or plain text) at the active cell: one validated patch, one version. */
  paste(text) {
    const { rows, cut } = K.parseTsv(text);
    const made = K.pasteOps(this.sheet.name, this.cur, rows);
    if (made.error) return toast(made.error === "tooMany" ? this.w.pasteMany : this.w.pasteEmpty, "info");
    if (cut) toast(this.w.pasteCut, "info");
    this.setRange({ r0: this.cur.r, c0: this.cur.c, r1: this.cur.r + rows.length - 1, c1: this.cur.c + rows[0].length - 1 }, this.cur);
    return this.commit(made.ops, this.lang === "en" ? "Paste" : "Collage");
  }

  fill(dir) {
    if (this.extra.length) return toast(this.w.copyMulti, "info");
    const made = K.fillOps(this.sheet.name, this.sel, dir, (r, c) => this.editText(this.cell(r, c)));
    if (made.error) return toast(made.error === "tooMany" ? this.w.pasteMany : this.w.fillOne, "info");
    return this.commit(made.ops, this.lang === "en" ? "Fill" : "Recopie");
  }

  /** A column's edge dragged in its header: the header follows the pointer, the width is one version on release
   * (the keyboard's way: the column menu, « Largeur automatique »). */
  resizeFrom(e, c, el) {
    if (e.button > 0) return;
    e.preventDefault();
    e.stopPropagation();
    const x0 = e.clientX;
    const w0 = el.getBoundingClientRect().width;
    const size = (ev) => Math.max(K.widthPx(4), Math.min(K.widthPx(80), w0 + ev.clientX - x0));
    const handle = e.currentTarget;
    handle.setPointerCapture?.(e.pointerId);
    el.classList.add("is-wbresizing");
    this.root.classList.add("is-wbdragging");
    const move = (ev) => (el.style.inlineSize = `${size(ev)}px`);
    const up = (ev) => {
      handle.removeEventListener("pointermove", move);
      handle.removeEventListener("pointerup", up);
      handle.removeEventListener("pointercancel", up);
      el.classList.remove("is-wbresizing");
      this.root.classList.remove("is-wbdragging");
      const px = size(ev);
      if (ev.type === "pointercancel" || Math.abs(px - w0) < 3) return this.paint();
      const L_ = K.colLetter(c);
      return this.commit({ op: "col_width", sheet: this.sheet.name, cols: `${L_}:${L_}`, width: K.widthChars(px) });
    };
    handle.addEventListener("pointermove", move);
    handle.addEventListener("pointerup", up);
    handle.addEventListener("pointercancel", up);
  }

  /** Whole rows or columns inserted or deleted at the selection (a deletion asks first: commit's confirmation). */
  lines(what, how, sel = this.sel) {
    return this.commit(K.lineOp(this.sheet.name, sel, what, how));
  }

  rowMenu(r, x, y) {
    const w = this.w;
    const sel = K.normRange(this.sel);
    const whole = sel.c0 === 1 && sel.c1 >= this.sheet.cols && sel.r0 <= r && r <= sel.r1;
    const at = whole ? sel : { r0: r, c0: 1, r1: r, c1: 1 }; // the whole rows selected, else this one
    this.menu([[w.rowAbove, () => this.lines("rows", "before", at)], [w.rowBelow, () => this.lines("rows", "after", at)],
      [w.deleteRow, () => this.lines("rows", "delete", at)]], x, y, fill(w.rowMenu, { n: r })); // prettier-ignore
  }

  /** A small menu at a point of the viewer (the row header's): Escape and a press elsewhere close it. */
  menu(items, x, y, label) {
    this.root.querySelector(".wb-menu")?.remove();
    const menu = h("div", { class: "wb-menu", role: "menu", "aria-label": label },
      items.map(([text, fn]) => h("button", { type: "button", role: "menuitem", class: "wb-menu-item", text,
        onclick: () => { menu.remove(); fn(); } }))); // prettier-ignore
    const box = this.root.getBoundingClientRect();
    menu.style.top = `${Math.max(8, y - box.top)}px`;
    menu.style.left = `${Math.max(8, Math.min(x - box.left, box.width - 236))}px`;
    const away = (e) => {
      if (!menu.contains(e.target)) {
        menu.remove();
        document.removeEventListener("pointerdown", away, true);
      }
    };
    document.addEventListener("pointerdown", away, true);
    menu.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        menu.remove();
        this.grid.focus();
      }
    });
    this.root.append(menu);
    menu.querySelector("button")?.focus();
  }

  async redo() {
    if (this.readOnly()) return;
    const back = (this.redos || []).pop();
    // only on the version it was undone from: a turn of the chat in between makes another history (nothing to redo)
    if (!back || back.at !== K.logOf(this.att).length) return (this.redos = []), undefined;
    if (!K.appendPatch(this.att, back.patch, back.at + 2, { redo: true })) return;
    save();
    if (await this.reload() === false) return;
    const msg = fill(this.w.redone, { n: this.version });
    this.live.textContent = msg;
    announce(msg);
  }

  async undo() {
    if (this.readOnly()) return;
    const gone = K.undoPatch(this.att);
    if (!gone) return;
    (this.redos ||= []).push({ patch: gone, at: K.logOf(this.att).length }); // Ctrl+Y brings it back, until something else is done
    save();
    if (await this.reload() === false) return;
    const msg = fill(this.w.undone, { n: this.version + 1, m: this.version });
    this.live.textContent = msg;
    announce(msg);
  }

  async restore(n) {
    if (!n || n === this.version || this.readOnly()) return;
    if (n > this.version) return;
    K.restoreVersion(this.att, n);
    save();
    await this.reload();
  }

  colMenu(c, anchor) {
    const w = this.w;
    const L_ = K.colLetter(c);
    const s = this.sheet;
    const heads = s.headers || {};
    const col = `${K.rangeName(s.name, { r0: 1, c0: c, r1: 1, c1: c }).split("!")[0]}!${L_}:${L_}`;
    const items = [];
    if (s.region && heads[L_]) {
      items.push([w.sortAsc, () => this.commit({ op: "sort_range", region: s.region, by: [{ col: heads[L_][0], dir: "asc" }] })]);
      items.push([w.sortDesc, () => this.commit({ op: "sort_range", region: s.region, by: [{ col: heads[L_][0], dir: "desc" }] })]);
    }
    items.push([w.autoWidth, () => this.commit({ op: "col_width", sheet: s.name, cols: `${L_}:${L_}`, width: "auto" })]);
    const one = { r0: 1, c0: c, r1: 1, c1: c };
    items.push([w.insertBefore, () => this.lines("cols", "before", one)], [w.insertAfter, () => this.lines("cols", "after", one)],
      [w.deleteCol, () => this.lines("cols", "delete", one)]); // prettier-ignore
    for (const [label, fmt] of [[w.fmtMoney, "currency_eur"], [w.fmtPercent, "percent_1"], [w.fmtDate, "date_fr"], [w.fmtInt, "integer"]])
      items.push([`${w.format} : ${label}`, () => this.commit({ op: "number_format", range: col, format: fmt })]);
    const r = anchor.getBoundingClientRect();
    this.menu(items, r.left - 160, r.bottom + 4, fill(w.colMenu, { col: L_ }));
  }
}

export const __test = { Viewer };
