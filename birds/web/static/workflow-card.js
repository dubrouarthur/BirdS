// The « Déroulé » card of a turn (docs/STUDIO_WORKFLOWS.md § 1, § 3.3): one line per step, its status, its
// output shown from the validated event value (never from the model's prose), the pause with « Valider et
// continuer / Corriger puis valider / Arrêter », the deliverable with its exports. The reducer and the helpers are
// pure (tests/js/workflow-card.test.mjs); the drawing takes the page's own helpers ({h, icon, t, locale}) so this
// module loads without a DOM. Used by the Studio's « Tester »; the chat can mount the same card.

export const SMALL = 4000; // outputs the resume token carries itself (workflow_web.SMALL); the page sends the others back
export const STATUSES = ["pending", "running", "done", "skipped", "waiting", "failed", "not_run"];
const EXPORT = { document: [["docx", "Word"]], deck: [["pptx", "PowerPoint"], ["docx", "Word"]], sheet: [["xlsx", "Excel"]], table: [["xlsx", "Excel"]] };

// ------------------------------------------------------------------ state

export const newCard = () => ({ run: null, steps: [], deliverable: [], outputs: {}, pause: null, done: null, sent: null });

/** One SSE event into the card (a new object; ``card`` may be null). Unknown events change nothing. */
export function reduce(card, ev) {
  const c = card ? { ...card, steps: card.steps.map((s) => ({ ...s })), outputs: { ...card.outputs } } : newCard();
  switch (ev?.type) {
    case "workflow": {
      const same = c.run === ev.run;
      const before = Object.fromEntries(c.steps.map((s) => [s.id, s]));
      c.run = String(ev.run || "");
      c.steps = (Array.isArray(ev.steps) ? ev.steps : []).map((s) => ({
        ...(same ? before[s.id] || {} : {}),
        id: String(s.id), title: String(s.title || ""), kind: String(s.kind || "text"), check: s.check === "human" ? "human" : "none",
        status: STATUSES.includes(s.status) ? s.status : "pending", ...(s.reason ? { reason: String(s.reason) } : {}),
      }));
      if (!same) c.outputs = {};
      c.deliverable = (Array.isArray(ev.deliverable) ? ev.deliverable : []).map(String);
      c.pause = null;
      c.done = null;
      c.sent = null;
      return c;
    }
    case "workflow_step": {
      const s = c.steps.find((x) => x.id === ev.id);
      if (!s || (ev.run && ev.run !== c.run)) return c;
      if (STATUSES.includes(ev.status)) s.status = ev.status;
      for (const k of ["ms", "wh", "tokens"]) if (typeof ev[k] === "number") s[k] = ev[k];
      if (ev.reason) s.reason = String(ev.reason);
      if (ev.code) s.code = String(ev.code);
      s.flagged = !!(s.flagged || ev.flagged);
      s.item = ev.item && ev.status === "running" ? { i: Number(ev.item.i) || 0, n: Number(ev.item.n) || 0 } : null;
      if (ev.output && "value" in ev.output) c.outputs[s.id] = ev.output.value;
      return c;
    }
    case "workflow_pause":
      if (ev.run && ev.run !== c.run) return c;
      c.pause = { id: ev.id ? String(ev.id) : null, ask: String(ev.ask || ""), token: String(ev.token || ""), expires: Number(ev.expires) || 0, reason: ev.reason || null };
      if (ev.id && ev.output && "value" in ev.output) c.outputs[ev.id] = ev.output.value;
      return c;
    case "workflow_done":
      if (ev.run && ev.run !== c.run) return c;
      c.done = { end: String(ev.end || "done"), ms: Number(ev.ms) || 0, wh: Number(ev.wh) || 0, deliverable: (ev.deliverable || []).map(String) };
      c.pause = null;
      return c;
    default:
      return card;
  }
}

export const isWorkflowEvent = (ev) => ["workflow", "workflow_step", "workflow_pause", "workflow_done"].includes(ev?.type);

export function progress(card) {
  const n = card?.steps.length || 0;
  const done = (card?.steps || []).filter((s) => ["done", "skipped"].includes(s.status)).length;
  return { done, n };
}

/** The request's ``workflow`` field to answer a pause: the token, the decision, the corrected output, and the
 *  outputs the token does not carry (larger than SMALL), checked against their hash by the server. */
export function resumeBody(card, decision, edited = undefined) {
  const outputs = {};
  for (const [sid, v] of Object.entries(card?.outputs || {})) if (v !== null && v !== undefined && JSON.stringify(v).length > SMALL) outputs[sid] = v;
  return { resume: card.pause.token, decision, ...(decision === "edit" ? { edited } : {}), ...(Object.keys(outputs).length ? { outputs } : {}) };
}

/** The canvas document a step's value exports as ({doc, format} for POST /api/canvas/export), or null. ``title``: the
 *  step's (the file's name; a table's value has none). */
export function exportDoc(kind, value, format, lang = "fr", title = "") {
  if (!value || typeof value !== "object") return null;
  const name = (fallback) => value.title || title || fallback[lang === "en" ? 1 : 0];
  if ((kind === "document" || kind === "deck") && value.doc?.blocks) return { doc: value.doc, format };
  if (kind === "sheet" && Array.isArray(value.columns)) return { doc: { v: 1, kind: "sheet", title: name(["Classeur", "Workbook"]), lang, blocks: [], sheet: { columns: value.columns, rows: value.rows || [] } }, format: "xlsx" };
  if (kind === "table" && Array.isArray(value.rows) && value.rows.length) {
    const keys = Object.keys(value.rows[0]);
    return { doc: { v: 1, kind: "sheet", title: name(["Tableau", "Table"]), lang, blocks: [], sheet: { columns: keys, rows: value.rows.map((r) => keys.map((k) => (r[k] === null || r[k] === undefined ? "" : String(r[k])))) } }, format: "xlsx" };
  }
  return null;
}

export const exportsFor = (kind) => EXPORT[kind] || [];

/** A table's rows after the person's corrections (cell edits as {row, key, text}): numbers stay numbers. */
export function editTable(value, edits) {
  const rows = (value?.rows || []).map((r) => ({ ...r }));
  for (const e of edits || []) {
    const r = rows[e.row];
    if (!r || !(e.key in r)) continue;
    const was = r[e.key];
    const txt = String(e.text ?? "");
    r[e.key] = typeof was === "number" && txt.trim() && !Number.isNaN(Number(txt.replace(",", "."))) ? Number(txt.replace(",", ".")) : typeof was === "boolean" ? /^(oui|yes|true|1)$/i.test(txt.trim()) : txt;
  }
  return { ...value, rows };
}

/** The bars of a chart built by the server ({type, labels, series}): honest axis from zero, the first series. */
export function chartBars(value, width = 320, height = 160) {
  const labels = (value?.labels || []).slice(0, 30).map(String);
  const values = (value?.series?.[0]?.values || []).slice(0, labels.length).map((v) => (typeof v === "number" && Number.isFinite(v) ? v : 0));
  const max = Math.max(0, ...values);
  const min = Math.min(0, ...values);
  const span = max - min || 1;
  const bw = labels.length ? width / labels.length : width;
  const zero = height - ((0 - min) / span) * height;
  return { zero, bars: values.map((v, i) => ({ x: i * bw + bw * 0.15, w: bw * 0.7, y: Math.min(zero, height - ((v - min) / span) * height), h: Math.abs((v / span) * height), label: labels[i], value: v })) };
}

// ------------------------------------------------------------------ drawing

const fmtMs = (ms, locale) => (ms >= 1000 ? `${(ms / 1000).toLocaleString(locale, { maximumFractionDigits: 1 })} s` : `${Math.max(1, Math.round(ms))} ms`);
const fmtWh = (wh, locale) => `${wh.toLocaleString(locale, { maximumFractionDigits: wh < 0.1 ? 3 : 2 })} Wh`;
const STATUS_ICON = { done: "check", skipped: "minus", failed: "alert", waiting: "pause", not_run: "minus", pending: null, running: null };

/** The card. ``ui``: {h, icon, t, locale}; ``act``: {decide(decision, edited), exportStep(step, format, btn), retry()}.
 *  ``local``: the card's own UI state kept by the caller between paints ({editing, edits, text}). */
export function renderCard(card, ui, act = {}, local = {}) {
  const { h, icon, t } = ui;
  const { done, n } = progress(card);
  const running = card.steps.find((s) => s.status === "running");
  const head = h("div", { class: "wfc-head" },
    h("span", { class: "wfc-icon", "aria-hidden": "true" }, icon("branch")),
    h("span", { class: "wfc-title", text: t("studio.wf.card.title") }),
    h("span", { class: "wfc-count num", text: t("studio.wf.card.progress", { done, n }) }));
  // the width through the CSSOM: the page's CSP (style-src 'self') refuses a style attribute
  const fill = h("span", { class: "wfc-bar-fill" });
  if (fill.style) fill.style.width = `${n ? Math.round((done / n) * 100) : 0}%`;
  const bar = h("div", { class: "wfc-bar", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": String(n), "aria-valuenow": String(done), "aria-label": t("studio.wf.card.progress", { done, n }) },
    fill);
  const list = h("ol", { class: "wfc-steps", role: "list" }, ...card.steps.map((s, i) => stepItem(card, s, i, ui, act, local)));
  const tail = card.done && h("div", { class: `wfc-done wfc-end-${card.done.end}`, role: "status" },
    h("p", { class: "wfc-done-line", text: card.done.end === "done" ? t("studio.wf.done.done", { secs: fmtMs(card.done.ms, ui.locale) }) : t(`studio.wf.done.${["stopped", "failed", "budget"].includes(card.done.end) ? card.done.end : "failed"}`) }),
    deliverables(card, ui, act));
  // the turn's budget reached (no step waits): « Continuer » resumes from the step that did not run
  const more = card.pause && !card.pause.id && card.pause.reason === "budget" && budgetBox(card, ui, act);
  return h("section", { class: "wfc", "aria-label": t("studio.wf.card.title"), "aria-busy": running ? "true" : "false" }, head, bar, list, tail || null, more || null);
}

function budgetBox(card, ui, act) {
  const { h, t } = ui;
  const disabled = card.sent ? "true" : null;
  return h("div", { class: "wfc-pause wfc-budget", role: "group", "aria-label": card.pause.ask },
    h("p", { class: "wfc-ask", text: card.pause.ask }),
    h("div", { class: "wfc-actions" },
      h("button", { class: "btn btn-primary btn-small", type: "button", disabled, onclick: () => act.decide?.("ok"), text: t("studio.wf.pause.continue") }),
      h("button", { class: "btn btn-quiet btn-small wfc-stop", type: "button", disabled, onclick: () => act.decide?.("stop"), text: t("studio.wf.pause.stop") })));
}

function stepItem(card, s, i, ui, act, local) {
  const { h, icon, t } = ui;
  const status = h("span", { class: `wfc-st wfc-s-${s.status}` },
    s.status === "running" ? h("span", { class: "wfc-spin", "aria-hidden": "true" }) : STATUS_ICON[s.status] ? icon(STATUS_ICON[s.status]) : h("span", { class: "wfc-dot", "aria-hidden": "true" }),
    h("span", { text: s.status === "running" && s.item?.n ? `${t("studio.wf.st.running")} · ${t("studio.wf.st.item", { i: s.item.i, n: s.item.n })}` : t(`studio.wf.st.${s.status}`) }));
  const meta = s.status === "done" || s.status === "waiting" ? [s.ms ? fmtMs(s.ms, ui.locale) : "", typeof s.wh === "number" && s.wh > 0 ? fmtWh(s.wh, ui.locale) : ""].filter(Boolean).join(" · ") : "";
  const value = card.outputs[s.id];
  const waiting = card.pause && card.pause.id === s.id && s.status === "waiting";
  const out = value !== undefined && (s.status === "done" || waiting) && (waiting
    ? h("div", { class: "wfc-out is-open" }, outputView(s.kind, value, ui, local.editing ? local : null))
    : h("details", { class: "wfc-out" }, h("summary", { text: t("studio.wf.out.show") }), outputView(s.kind, value, ui, null), h("p", { class: "wfc-src" }, icon("shield"), h("span", { text: t("studio.wf.out.source") }))));
  return h("li", { class: `wfc-step wfc-s-${s.status}${card.deliverable.includes(s.id) ? " wfc-deliv-step" : ""}`, "data-step": s.id },
    h("div", { class: "wfc-row" },
      h("span", { class: "wfc-n num", "aria-hidden": "true", text: String(i + 1) }),
      h("span", { class: "wfc-name" }, h("span", { class: "sr-only", text: `${t("studio.wf.step", { n: i + 1 })} : ` }), h("span", { text: s.title || t("studio.wf.step.untitled") })),
      status),
    (meta || s.flagged || (s.reason && s.status === "skipped")) && h("p", { class: "wfc-meta" },
      meta && h("span", { class: "num", text: meta }),
      s.flagged && h("span", { class: "wfc-flag", text: t("studio.wf.st.flagged") }),
      s.reason && s.status === "skipped" && h("span", { text: s.reason })),
    s.status === "failed" && act.retry && h("p", { class: "wfc-meta" }, h("button", { class: "btn btn-quiet btn-small", type: "button", onclick: () => act.retry() }, icon("retry"), h("span", { text: t("studio.wf.retry") }))),
    out || null,
    waiting && pauseBox(card, s, ui, act, local));
}

function pauseBox(card, s, ui, act, local) {
  const { h, t } = ui;
  const editable = ["table", "json", "text"].includes(s.kind);
  const exp = card.pause.expires ? new Date(card.pause.expires * 1000).toLocaleDateString(ui.locale, { day: "numeric", month: "long" }) : "";
  const disabled = card.sent ? "true" : null;
  return h("div", { class: "wfc-pause", role: "group", "aria-label": card.pause.ask },
    h("p", { class: "wfc-ask", text: card.pause.ask }),
    h("div", { class: "wfc-actions" },
      local.editing
        ? h("button", { class: "btn btn-primary btn-small", type: "button", disabled, onclick: () => act.decide?.("edit", editedOf(s.kind, card.outputs[s.id], local)) , text: t("studio.wf.pause.save") })
        : h("button", { class: "btn btn-primary btn-small", type: "button", disabled, onclick: () => act.decide?.("ok"), text: t("studio.wf.pause.ok") }),
      editable && !local.editing && card.pause.reason !== "budget" && h("button", { class: "btn btn-quiet btn-small", type: "button", disabled, onclick: () => act.edit?.(), text: t("studio.wf.pause.edit") }),
      h("button", { class: "btn btn-quiet btn-small wfc-stop", type: "button", disabled, onclick: () => act.decide?.("stop"), text: t("studio.wf.pause.stop") })),
    exp && h("p", { class: "wfc-exp", text: t("studio.wf.pause.expires", { date: exp }) }));
}

/** The corrected value from the editing state: table cell edits, json fields, or the text. */
export function editedOf(kind, value, local) {
  if (kind === "table") return editTable(value, Object.values(local.edits || {}));
  if (kind === "json") {
    const out = { ...(value || {}) };
    for (const [k, txt] of Object.entries(local.edits || {})) {
      const was = out[k];
      out[k] = typeof was === "number" && !Number.isNaN(Number(String(txt).replace(",", "."))) ? Number(String(txt).replace(",", ".")) : typeof was === "boolean" ? /^(oui|yes|true|1)$/i.test(String(txt).trim()) : String(txt);
    }
    return out;
  }
  return local.text ?? value;
}

const show = (v, t) => (v === true ? t("studio.wf.yes") : v === false ? t("studio.wf.no") : v === null || v === undefined ? "—" : Array.isArray(v) ? v.map((x) => (typeof x === "object" ? JSON.stringify(x) : String(x))).join(" · ") : typeof v === "object" ? JSON.stringify(v) : String(v));

/** A step's value drawn by kind. ``edit``: the editing state (cells and fields become inputs). */
export function outputView(kind, value, ui, edit = null) {
  const { h, t } = ui;
  if (value === null || value === undefined || value === "") return h("p", { class: "wfc-empty", text: t("studio.wf.out.empty") });
  if (kind === "table" && Array.isArray(value.rows)) {
    const keys = Object.keys(value.rows[0] || {});
    return h("div", { class: "wfc-table-wrap", tabindex: "0", role: "region", "aria-label": t("studio.wf.out.rows", { n: value.rows.length }) },
      h("table", { class: "wfc-table" },
        h("caption", { class: "sr-only", text: t("studio.wf.out.rows", { n: value.rows.length }) }),
        h("thead", null, h("tr", null, ...keys.map((k) => h("th", { scope: "col", text: k })))),
        h("tbody", null, ...value.rows.slice(0, 60).map((r, i) => h("tr", null, ...keys.map((k) => h("td", null, edit
          ? h("input", { class: "wfc-cell", value: edit.edits?.[`${i}:${k}`]?.text ?? show(r[k], t), "aria-label": `${k} ${i + 1}`, oninput: (e) => ((edit.edits ||= {})[`${i}:${k}`] = { row: i, key: k, text: e.target.value }) })
          : show(r[k], t))))))));
  }
  if (kind === "json" && typeof value === "object" && !Array.isArray(value)) {
    if (Array.isArray(value.items) && Object.keys(value).length === 1) return h("div", { class: "wfc-items" }, ...value.items.map((x) => outputView("json", x, ui)));
    return h("dl", { class: "wfc-fields" }, ...Object.entries(value).flatMap(([k, v]) => [h("dt", { text: k }), h("dd", null, edit && (typeof v !== "object" || v === null)
      ? h("input", { class: "wfc-cell", value: edit.edits?.[k] ?? show(v, t), "aria-label": k, oninput: (e) => ((edit.edits ||= {})[k] = e.target.value) })
      : Array.isArray(v) && v.length && typeof v[0] === "object" ? outputView("table", { rows: v }, ui) : show(v, t))]));
  }
  if ((kind === "document" || kind === "deck") && value.doc) {
    return h("div", { class: "wfc-doc" }, h("p", { class: "wfc-doc-title", text: value.title || value.doc.title || "" }),
      h("ol", { class: "wfc-outline" }, ...(value.doc.blocks || []).slice(0, 20).map((b) => h("li", { text: b.title || "…" }))));
  }
  if (kind === "sheet" && Array.isArray(value.columns))
    return outputView("table", { rows: (value.rows || []).map((r) => Object.fromEntries(value.columns.map((c, i) => [c, r[i]]))) }, ui);
  if (kind === "chart" && Array.isArray(value.labels)) {
    const W = 320;
    const H = 160;
    const g = chartBars(value, W, H);
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", `0 0 ${W} ${H + 2}`);
    svg.setAttribute("class", "wfc-chart");
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", t("studio.wf.out.chart", { type: value.type || "bar", x: value.labels.slice(0, 6).join(", ") }));
    for (const b of g.bars) {
      const r = document.createElementNS("http://www.w3.org/2000/svg", "rect");
      for (const [k, v] of Object.entries({ x: b.x, y: b.y, width: b.w, height: Math.max(1, b.h), rx: 2 })) r.setAttribute(k, String(v));
      const tip = document.createElementNS("http://www.w3.org/2000/svg", "title");
      tip.textContent = `${b.label} : ${b.value.toLocaleString(ui.locale)}`;
      r.append(tip);
      svg.append(r);
    }
    const axis = document.createElementNS("http://www.w3.org/2000/svg", "line");
    for (const [k, v] of Object.entries({ x1: 0, x2: W, y1: g.zero, y2: g.zero })) axis.setAttribute(k, String(v));
    axis.setAttribute("class", "wfc-axis");
    svg.append(axis);
    const rows = value.labels.map((l, i) => Object.fromEntries([["", l], ...(value.series || []).map((s) => [s.name || "", s.values?.[i] ?? ""])]));
    return h("figure", { class: "wfc-fig" }, svg, h("details", { class: "wfc-data" }, h("summary", { text: t("studio.wf.out.data") }), outputView("table", { rows }, ui)));
  }
  if (kind === "email" && typeof value === "object") {
    return h("div", { class: "wfc-mail" },
      value.to && h("p", null, h("b", { text: `${t("studio.wf.out.to")} ` }), h("span", { text: show(value.to, t) })),
      h("p", null, h("b", { text: `${t("studio.wf.out.subject")} ` }), h("span", { text: String(value.subject || "") })),
      h("p", { class: "wfc-text", text: String(value.body || "") }));
  }
  const text = typeof value === "string" ? value : JSON.stringify(value, null, 2);
  if (edit && kind === "text") return h("textarea", { class: "wfc-edit", rows: "8", "aria-label": t("studio.wf.pause.edit"), oninput: (e) => (edit.text = e.target.value), text: edit.text ?? text });
  return h("p", { class: "wfc-text", text });
}

function deliverables(card, ui, act) {
  const { h, icon, t } = ui;
  const ids = card.done?.deliverable?.length ? card.done.deliverable : [];
  const items = ids.map((id) => card.steps.find((s) => s.id === id)).filter(Boolean);
  if (!items.length) return null;
  return h("div", { class: "wfc-deliv" },
    ...items.map((s) => h("div", { class: "wfc-deliv-item" },
      h("span", { class: "wfc-deliv-label" }, icon(s.kind === "deck" ? "monitor" : s.kind === "sheet" || s.kind === "table" ? "tools" : "file"), h("span", { text: `${t("studio.wf.deliv")} · ${s.title}` })),
      h("span", { class: "wfc-deliv-btns" }, ...exportsFor(s.kind).map(([fmt, name]) => h("button", { class: "btn btn-quiet btn-small", type: "button", "data-format": fmt, onclick: (e) => act.exportStep?.(s, fmt, e.currentTarget) }, icon("download"), h("span", { text: t("studio.wf.export", { format: name }) })))))));
}
