// The public page of a shared trial version (/p/<id>, birds/web/studio/poc_share.py page_html; docs/STUDIO_WORKFLOWS.md
// § 12): the reduced Bird chat of the author's agent. The visitor asks (or starts the workflow with its inputs and
// up to two text files), the answer streams through the chat's own path (POST /api/p/<id>/chat, a temporary
// conversation: nothing kept), drawn by the chat's renderers: the Markdown escaped by construction (markdown.js), the
// workflow card from the run's events only (workflow-card.js), never text of the model as HTML. Optional thumbs with a
// comment (the author sees them), « Signaler ». The snapshot embedded by the server (JSON, never executed) holds no
// instructions, no skill body, no server address. Same CSP as the shared conversations' pages, no frame.

import { download, h, icon, state, t } from "../core.js";
import { STRINGS } from "../i18n.js";
import { renderBlocks, stabilize } from "../markdown.js";
import { STUDIO_STRINGS } from "../studio-i18n.js";
import * as WC from "../workflow-card.js";
import { CASES_STRINGS } from "./cases-i18n.js";
import * as P from "./poc-data.js";

// only the strings this page uses: its own (poc.*) and the workflow card's (studio.wf.*)
for (const [l, strings] of Object.entries(CASES_STRINGS)) Object.assign(STRINGS[l], Object.fromEntries(Object.entries(strings).filter(([k]) => k.startsWith("poc."))));
for (const [l, strings] of Object.entries(STUDIO_STRINGS)) Object.assign(STRINGS[l], Object.fromEntries(Object.entries(strings).filter(([k]) => k.startsWith("studio.wf."))));

let data = {};
try {
  data = JSON.parse(document.getElementById("poc-data")?.textContent || "{}");
} catch {
  data = {};
}
const ui = data.ui === "en" ? "en" : "fr";
state.prefs.lang = ui; // the controls in the visitor's language; the agent's words keep theirs (lang on the zone)
document.documentElement.lang = ui;
const locale = ui === "en" ? "en-GB" : "fr-FR";
const contentLang = data.lang === "en" || data.lang === "fr" ? data.lang : ui;
const flow = data.workflow && Array.isArray(data.workflow.steps) ? data.workflow : null;
const linkId = /^[A-Za-z0-9_-]{22}$/.test(String(data.id || "")) ? data.id : "";
const api = (path) => `/api/p/${encodeURIComponent(linkId)}${path}`;
const WCUI = { h, icon, t, locale };

const st = { messages: [], turns: [], conversation: P.newConversation(), busy: false, abort: null, files: [], over: false, wfFiles: {}, wfValues: {} };
const el = {};

// the Markdown's own words (turns.js mdLabels, share-page.js), in the visitor's language
const mdLabels = () => ({
  text: t("md.lang.text"),
  wrap: t("code.wrap"),
  download: t("code.download"),
  downloadLabel: t("code.download.label"),
  more: t("code.more"),
  less: t("code.less"),
  copyFormula: t("code.copy.formula"),
  copyTex: t("md.math.copy"),
  copied: t("code.copied.formula"),
  listMore: t("md.more"),
  table: t("md.table"),
  callout: { note: t("md.callout.note"), tip: t("md.callout.tip"), important: t("md.callout.important"), warn: t("md.callout.warn") },
});
const mdOptions = (final, widgets) => ({ rich: true, final, lang: contentLang, expanded: new Set(), copyCode: t("code.copy"), copyText: t("code.copy"),
  suppress: widgets?.length ? ["kpis"] : [], labels: mdLabels() });
// the tools' cards (widgets.js, as on a shared conversation's page): loaded on first need; a failure leaves the words
let widgetsMod = null;
const loadWidgets = () => (widgetsMod ||= import("../widgets.js").catch(() => null));

function status(text) {
  if (el.status) el.status.textContent = text || "";
}

// ------------------------------------------------------------------ the zone

function draw() {
  const zone = document.getElementById("poc-try");
  if (!zone || !linkId) return;
  el.thread = h("ol", { class: "poc-thread", "aria-label": t("poc.try.title") });
  el.status = h("p", { class: "poc-status", role: "status", "aria-live": "polite" });
  el.starters = h("div", { class: "poc-starters" });
  el.input = h("textarea", { id: "poc-input", class: "poc-input", rows: "2", maxlength: String(P.MAX_MESSAGE), placeholder: t("poc.try.placeholder"), "aria-label": t("poc.try.placeholder"),
    onkeydown: (e) => {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
        e.preventDefault();
        send();
      }
    } });
  el.fileList = h("ul", { class: "poc-files", "aria-label": t("poc.try.attach") });
  el.picker = h("input", { type: "file", class: "sr-only", tabindex: "-1", "aria-hidden": "true", multiple: true, accept: ".txt,.md,.markdown,.csv,.tsv,.json,text/plain,text/markdown,text/csv", onchange: (e) => pick(e.target, st.files, paintFiles) });
  el.attach = h("button", { class: "btn btn-quiet btn-icon poc-attach", type: "button", "aria-label": t("poc.try.attach"), title: t("poc.try.attach"), onclick: () => el.picker.click() }, icon("clip"));
  el.send = h("button", { class: "btn btn-primary poc-send", type: "submit", id: "poc-send" }, icon("send"), h("span", { text: t("poc.try.send") }));
  el.stop = h("button", { class: "btn btn-outline poc-stop", type: "button", hidden: true, onclick: () => st.abort?.abort() }, icon("stop"), h("span", { text: t("poc.try.stop") }));
  el.form = h("form", { class: "poc-composer", id: "poc-composer", onsubmit: (e) => (e.preventDefault(), send()) },
    h("div", { class: "poc-box" }, el.input, h("div", { class: "poc-box-row" }, el.attach, el.picker, h("span", { class: "poc-files-hint", text: t("poc.try.files.hint") }), el.stop, el.send)),
    el.fileList);
  zone.replaceChildren(...[h("h2", { class: "poc-try-title", id: "poc-try-h", lang: ui, text: t("poc.try.title") }), flow ? launchBox() : null, el.thread, el.starters, flow ? h("p", { class: "poc-or", lang: ui, text: t("poc.try.ask") }) : null, el.form, el.status].filter(Boolean));
  paintStarters();
  paintFiles();
}

function paintStarters() {
  const list = (Array.isArray(data.starters) ? data.starters : []).filter((s) => typeof s === "string" && s.trim()).slice(0, 4);
  if (!list.length || st.turns.length) return el.starters.replaceChildren();
  el.starters.replaceChildren(h("p", { class: "poc-label", lang: ui, text: t("poc.try.starters") }),
    h("ul", { class: "poc-chips" }, ...list.map((s) => h("li", {}, h("button", { class: "poc-chip", type: "button", onclick: () => send(s) }, h("span", { text: s }))))));
}

/** The workflow's launch: its inputs (words, or text files read for this turn), then « Lancer le déroulé ». */
function launchBox() {
  const fields = (flow.inputs || []).map((i) => {
    const id = `poc-wf-${i.id}`;
    const words = [h("span", { text: i.label || i.id }), i.required ? h("span", { class: "poc-req", text: ` · ${t("poc.try.required")}` }) : null];
    if (i.kind === "file") {
      // the browser's own picker writes « Choose File » in its language: a button of the page's, the input hidden
      st.wfFiles[i.id] ||= [];
      const list = h("ul", { class: "poc-files" });
      const input = h("input", { type: "file", class: "sr-only", tabindex: "-1", "aria-hidden": "true", multiple: i.multiple ? true : null, accept: ".txt,.md,.markdown,.csv,.tsv,.json,text/plain,text/markdown,text/csv",
        onchange: (e) => pick(e.target, st.wfFiles[i.id], paint, i.multiple ? P.MAX_FILES : 1) });
      const btn = h("button", { id, class: "btn btn-outline btn-small poc-file-pick", type: "button", "aria-labelledby": `${id}-l ${id}-b`, "aria-describedby": `${id}-hint`, onclick: () => input.click() },
        icon("clip"), h("span", { id: `${id}-b`, text: t("poc.try.file.pick") }));
      const paint = () => {
        paintFileList(list, st.wfFiles[i.id], paint);
        btn.disabled = st.wfFiles[i.id].length >= (i.multiple ? P.MAX_FILES : 1);
      };
      return h("div", { class: "poc-field" }, h("p", { class: "poc-label", id: `${id}-l` }, ...words), h("div", { class: "poc-row" }, btn, input), h("p", { class: "poc-hint", id: `${id}-hint`, text: t("poc.try.wf.file") }), list);
    }
    const label = h("label", { for: id, class: "poc-label" }, ...words);
    const input = h("textarea", { id, class: "poc-input", rows: "2", maxlength: "20000", oninput: (e) => (st.wfValues[i.id] = e.target.value) });
    return h("div", { class: "poc-field" }, label, input);
  });
  el.launch = h("button", { class: "btn btn-primary", type: "button", id: "poc-wf-go", onclick: () => startWorkflow() }, icon("play"), h("span", { text: t("poc.try.start") }));
  const steps = h("ol", { class: "poc-wf-steps" }, ...flow.steps.map((s) => h("li", { text: s.title })));
  return h("section", { class: "poc-wf", "aria-labelledby": "poc-wf-h", lang: contentLang },
    h("h3", { class: "poc-wf-title", id: "poc-wf-h", lang: ui }, icon("branch"), h("span", { text: t("poc.try.wf.title") })),
    steps, h("p", { class: "poc-hint", lang: ui, text: t("poc.try.wf.lead") }), ...fields, h("div", { class: "poc-row" }, el.launch));
}

/** Text files picked by the visitor: read here, sent with this turn only, never kept (2 per turn at most: the
 *  composer's, or the workflow's inputs together). */
async function pick(input, into, paint, most = P.MAX_FILES) {
  const files = [...(input.files || [])];
  input.value = "";
  const pool = () => (into === st.files ? st.files.length : Object.values(st.wfFiles).flat().length);
  for (const f of files) {
    if (into.length >= most || pool() >= P.MAX_FILES) break;
    if (P.fileCheck(f.name, f.size) !== "ok") {
      status(t("poc.try.file.bad"));
      continue;
    }
    const text = await f.text().catch(() => null);
    if (text === null || text.length > P.MAX_FILE_CHARS) {
      status(t("poc.try.file.bad"));
      continue;
    }
    into.push({ name: f.name.slice(0, 160), content: text });
  }
  paint();
}

function paintFileList(list, items, paint) {
  list.replaceChildren(...items.map((f, i) => h("li", { class: "poc-file" }, icon("file"), h("span", { class: "poc-file-name", text: f.name }),
    h("button", { class: "btn btn-quiet btn-icon btn-small", type: "button", "aria-label": t("poc.try.file.remove", { name: f.name }), title: t("poc.try.file.remove", { name: f.name }), onclick: () => (items.splice(i, 1), paint()) }, icon("cross")))));
}

function paintFiles() {
  paintFileList(el.fileList, st.files, paintFiles);
  el.attach.disabled = st.files.length >= P.MAX_FILES;
}

function setBusy(on) {
  st.busy = on;
  el.send.hidden = on;
  el.stop.hidden = !on;
  if (el.launch) el.launch.disabled = on || st.over;
  el.form.setAttribute("aria-busy", on ? "true" : "false");
  if (on) status(t("poc.try.busy"));
}

function over(key) {
  st.over = true;
  el.input.disabled = true;
  el.send.disabled = true;
  el.attach.disabled = true;
  if (el.launch) el.launch.disabled = true;
  status(t(key));
}

// ------------------------------------------------------------------ a turn

async function send(text) {
  if (st.busy || st.over) return;
  const words = String(text ?? el.input.value).trim().slice(0, P.MAX_MESSAGE);
  if (!words) return el.input.focus();
  if (text === undefined) el.input.value = "";
  const files = st.files.splice(0);
  paintFiles();
  await turn(words, { files });
}

async function startWorkflow() {
  if (st.busy || st.over) return;
  const got = P.workflowStart(flow.inputs, st.wfValues, st.wfFiles);
  if (got.missing.length) {
    status(t("poc.try.wf.missing"));
    document.getElementById(`poc-wf-${got.missing[0]}`)?.focus();
    return;
  }
  const files = Object.values(st.wfFiles).flat().slice(0, P.MAX_FILES);
  await turn(t("poc.try.start"), { files, workflow: { start: got.start } });
}

function userItem(words, files) {
  return h("li", { class: "poc-turn is-user" },
    h("p", { class: "sr-only", text: t("poc.you") }),
    h("div", { class: "poc-bubble", lang: contentLang, text: words }),
    files.length ? h("p", { class: "poc-hint" }, icon("file"), h("span", { text: files.map((f) => f.name).join(", ") })) : null);
}

async function turn(words, { files = [], workflow = null } = {}, resumeOf = null) {
  const tr = resumeOf || { text: "", final: false, wf: null, wfLocal: {}, next: [], fb: null, error: null, el: {} };
  if (!resumeOf) {
    st.messages.push({ role: "user", content: words });
    st.turns.push(tr);
    tr.el.md = h("div", { class: "md poc-md", lang: contentLang });
    tr.el.wf = h("div", { class: "poc-wfc" });
    tr.el.tail = h("div", { class: "poc-tail" });
    tr.el.root = h("li", { class: "poc-turn is-bird" },
      h("p", { class: "poc-who", lang: ui }, h("span", { class: "poc-who-mark", "aria-hidden": "true" }, icon("spark")), h("span", { text: data.name || t("poc.agent") })),
      tr.el.wf, tr.el.md, tr.el.tail);
    el.thread.append(userItem(words, files), tr.el.root);
    paintStarters();
  }
  tr.error = null;
  tr.final = false;
  setBusy(true);
  const ctrl = new AbortController();
  st.abort = ctrl;
  let stopped = false;
  try {
    // a resume carries the very messages and files of the turn that paused: the pause's token is bound to them
    if (!resumeOf) tr.files = files;
    const body = P.chatBody({ messages: resumeOf ? st.messages.slice(0, tr.userAt) : st.messages, conversation: st.conversation, lang: contentLang, workflow, files: tr.files || [] });
    tr.userAt ??= st.messages.length;
    const res = await fetch(api("/chat"), { method: "POST", headers: { "Content-Type": "application/json", Accept: "text/event-stream" }, body: JSON.stringify(body), signal: ctrl.signal });
    if (!res.ok || !res.body) {
      let code = "";
      try {
        code = (await res.json())?.detail?.code || "";
      } catch {
        /* not JSON */
      }
      tr.error = P.errorKey(res.status, code);
    } else {
      const reader = res.body.getReader();
      const dec = new TextDecoder();
      let buf = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        const got = P.readFrames(buf + dec.decode(value, { stream: true }));
        buf = got.rest;
        for (const ev of got.events) apply(tr, ev);
        paintSoon(tr);
      }
      for (const ev of P.readFrames(`${buf}${dec.decode()}\n\n`).events) apply(tr, ev);
    }
  } catch {
    if (ctrl.signal.aborted) stopped = true;
    else tr.error = "poc.try.error";
  } finally {
    st.abort = null;
    tr.final = true;
    if (tr.text && !tr.error) {
      // a resumed workflow's answer replaces its own line of the history, never a second one
      if (tr.answerAt === undefined) tr.answerAt = st.messages.push({ role: "assistant", content: "" }) - 1;
      st.messages[tr.answerAt].content = tr.text.slice(0, P.MAX_ANSWER);
    }
    setBusy(false);
    paint(tr);
    if (tr.error && P.isFinal(tr.error)) over(tr.error);
    else status(tr.error ? t(tr.error) : stopped ? t("poc.try.stopped") : t("poc.try.done"));
  }
}

function apply(tr, ev) {
  switch (ev?.type) {
    case "delta":
      tr.text += String(ev.content ?? "");
      break;
    case "delta_reset":
      tr.text = "";
      break;
    case "answer":
      tr.text = String(ev.content ?? "");
      tr.widgets = Array.isArray(ev.widgets) ? ev.widgets.slice(0, 8) : [];
      if (tr.widgets.length) loadWidgets().then(() => tr.final && paint(tr));
      break;
    case "workflow":
    case "workflow_step":
    case "workflow_pause":
    case "workflow_done":
      tr.wf = WC.reduce(tr.wf || WC.newCard(), ev);
      if (ev.type !== "workflow_step") tr.wfLocal = {};
      break;
    case "suggestions":
      tr.next = P.nextSteps(ev, Boolean(tr.wf));
      break;
    case "confirm": // a trial version never writes outside Bird: an accord asked is refused here, never given
    case "error":
      tr.error = P.errorKey(200, ev.code);
      break;
    default:
  }
}

function paintSoon(tr) {
  if (tr.raf) return;
  tr.raf = requestAnimationFrame(() => {
    tr.raf = 0;
    paint(tr);
  });
}

function paint(tr) {
  const html = tr.text ? renderBlocks(tr.final ? tr.text : stabilize(tr.text), mdOptions(tr.final, tr.widgets)).join("") : "";
  tr.el.md.replaceChildren();
  if (html) tr.el.md.insertAdjacentHTML("beforeend", html); // safe by construction: renderBlocks escapes all text first
  else if (!tr.final && !tr.wf) tr.el.md.append(h("span", { class: "poc-dots", "aria-hidden": "true" }, h("span", {}), h("span", {}), h("span", {})));
  widgetsMod?.then((m) => {
    if (!m || !tr.final || !tr.widgets?.length || tr.el.cards) return;
    try {
      tr.el.cards = m.renderWidgets({ id: `poc-${st.turns.indexOf(tr)}`, answer: { content: tr.text, widgets: tr.widgets }, ui: {}, status: "done" }, tr.widgets);
      if (tr.el.cards) tr.el.md.after(tr.el.cards);
    } catch {
      tr.el.cards = null; // the words stay
    }
  });
  tr.el.wf.replaceChildren(tr.wf ? WC.renderCard({ ...tr.wf, sent: tr.wf.sent || (st.busy ? "busy" : null) }, WCUI, wfActions(tr), tr.wfLocal) : "");
  tr.el.tail.replaceChildren(...(tr.final ? tail(tr) : []));
}

function wfActions(tr) {
  return {
    decide: (decision, edited) => {
      if (st.busy || !tr.wf?.pause?.token) return;
      tr.wf.sent = decision;
      tr.wfLocal = {};
      turn("", { workflow: WC.resumeBody(tr.wf, decision, edited) }, tr);
    },
    edit: () => {
      tr.wfLocal = { editing: true, edits: {}, text: undefined };
      paint(tr);
    },
    exportStep: async (step, format, btn) => {
      const x = WC.exportDoc(step.kind, tr.wf.outputs[step.id], format, contentLang);
      if (!x) return status(t("studio.wf.export.failed"));
      btn.disabled = true;
      try {
        const res = await fetch("/api/canvas/export", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(x) });
        if (!res.ok) throw new Error(String(res.status));
        const cd = res.headers.get("Content-Disposition") || "";
        const name = (/filename\*=UTF-8''([^;]+)/i.exec(cd) || /filename="?([^";]+)/i.exec(cd))?.[1]; // the UTF-8 name first (accents kept)
        download(name ? decodeURIComponent(name) : `${step.title || "Bird"}.${x.format}`, res.headers.get("Content-Type") || "application/octet-stream", await res.blob());
      } catch {
        status(t("studio.wf.export.failed"));
      } finally {
        btn.disabled = false;
      }
    },
  };
}

/** Under a finished answer: the harness's next steps (2-3 chips), the visitor's thumbs and comment, or the error. */
function tail(tr) {
  const parts = [];
  if (tr.error && !P.isFinal(tr.error)) parts.push(h("p", { class: "poc-error", role: "alert" }, icon("alert"), h("span", { text: t(tr.error) })));
  if (tr.next.length && !st.over)
    parts.push(h("div", { class: "poc-next" }, h("p", { class: "poc-label", text: t("poc.try.next") }),
      h("ul", { class: "poc-chips" }, ...tr.next.map((x) => h("li", {}, h("button", { class: "poc-chip", type: "button", onclick: () => send(x.prompt) }, icon("spark"), h("span", { text: x.label })))))));
  if ((tr.text || tr.wf?.done) && !tr.error) parts.push(feedback(tr));
  return parts;
}

function feedback(tr) {
  tr.fb ||= { thumb: null, sent: false, comment: "" };
  const fb = tr.fb;
  if (fb.sent) return h("p", { class: "poc-fb-done" }, icon("check"), h("span", { text: t("poc.fb.thanks") }));
  const thumb = (v, name, label) => h("button", { class: `btn btn-quiet btn-small poc-thumb${fb.thumb === v ? " is-on" : ""}`, type: "button", "aria-pressed": String(fb.thumb === v),
    onclick: () => ((fb.thumb = fb.thumb === v ? null : v), paint(tr), tr.el.tail.querySelector(`.poc-thumb[data-v="${v}"]`)?.focus()), "data-v": v }, icon(name), h("span", { text: label }));
  const box = h("div", { class: "poc-fb", role: "group", "aria-label": t("poc.fb.ask") },
    h("p", { class: "poc-label", text: t("poc.fb.ask") }),
    h("div", { class: "poc-row" }, thumb("up", "up", t("poc.fb.up")), thumb("down", "thumbdown", t("poc.fb.down"))));
  if (fb.thumb) {
    const id = `poc-fb-${st.turns.indexOf(tr)}`;
    const area = h("textarea", { id, class: "poc-input", rows: "2", maxlength: String(P.MAX_COMMENT), oninput: (e) => (fb.comment = e.target.value) });
    area.value = fb.comment;
    const go = h("button", { class: "btn btn-outline btn-small", type: "button", onclick: async (e) => {
      e.currentTarget.disabled = true;
      try {
        const res = await fetch(api("/feedback"), { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ thumb: fb.thumb, comment: fb.comment.slice(0, P.MAX_COMMENT) }) });
        if (!res.ok) throw new Error(String(res.status));
        fb.sent = true;
        paint(tr);
        status(t("poc.fb.thanks"));
      } catch {
        status(t("poc.fb.fail"));
        e.currentTarget.disabled = false;
      }
    } }, h("span", { text: t("poc.fb.send") }));
    box.append(h("label", { for: id, class: "poc-hint", text: t("poc.fb.comment") }), area, h("div", { class: "poc-row" }, go));
  }
  return box;
}

// ------------------------------------------------------------------ « Signaler »: asked once in place, then one POST

function wireReport() {
  const btn = document.getElementById("poc-report");
  if (!btn || !linkId) return;
  btn.addEventListener("click", async () => {
    if (btn.dataset.state !== "ask") {
      btn.dataset.state = "ask";
      btn.before(h("span", { class: "poc-report-ask", text: `${t("poc.report.ask")} ` }));
      btn.textContent = t("poc.report.ok");
      btn.focus();
      return;
    }
    btn.disabled = true;
    let ok = false;
    try {
      ok = (await fetch(api("/report"), { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}", cache: "no-store" })).ok;
    } catch {
      ok = false;
    }
    const line = btn.parentElement;
    line.replaceChildren(document.createTextNode(t(ok ? "poc.report.done" : "poc.report.fail")));
    line.setAttribute("role", "status");
  });
}

draw();
wireReport();
// the code blocks' « Copier »: the chat wires them in turns.js; here, the same button copies its block
document.getElementById("poc-try")?.addEventListener("click", (e) => {
  const btn = e.target.closest?.("[data-copy-code]");
  if (!btn) return;
  const code = btn.closest("figure")?.querySelector("code")?.textContent || "";
  navigator.clipboard?.writeText(code).then(() => (btn.textContent = t("code.copied")), () => {});
});
