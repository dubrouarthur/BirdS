// Bird AI Studio « Cas d'usage » (docs/STUDIO_WORKFLOWS.md § 9-15): the list of use cases and a use case's page, a
// frieze Cadrer → Prototyper → Évaluer et partager. Cadrer: « Décrivez votre projet » → the server fills the note
// under a schema (the person's fields never touched), Bird's questions at the head of their section, every field
// editable in place, « Bird a rempli : … » with Annuler, the readiness view computed by the mirror of cadrage.score
// (cases-data.js), the energy estimate from Bird's measured figures, the note exported to Word. Prototyper: the
// mini-version (an agent saved in the library, linked by its id) and its evaluation set. Évaluer et partager:
// evals.js and share.js. Loaded with the tab (studio.js), never with the chat. Everything the person typed is shown
// with textContent; the server validates every save.

import { $, button, download, h, icon, state, t } from "../core.js";
import { STRINGS } from "../i18n.js";
import * as L from "../studio-lib.js";
import * as C from "./cases-data.js";
import { CASES_STRINGS } from "./cases-i18n.js";

for (const [l, strings] of Object.entries(CASES_STRINGS)) Object.assign(STRINGS[l], strings);

// the tab's own style sheet, versioned like this module (birds/web/assets.py): in before the first paint, never with
// the chat; a sheet that fails to load never blocks the tab (4 s at most)
await new Promise((done) => {
  if (typeof document === "undefined") return done();
  const href = new URL("./cases.css", import.meta.url).href;
  if (document.querySelector(`link[href="${href}"]`)) return done();
  const link = Object.assign(document.createElement("link"), { rel: "stylesheet", href });
  link.onload = link.onerror = () => done();
  setTimeout(done, 4000);
  document.head.append(link);
});

const ctx = { note: () => null, busy: (_b, w) => (typeof w === "function" ? w() : w), openAgent: () => {}, backToList: () => {}, layer: () => {} };
const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
export const locale = () => (lang() === "en" ? "en-GB" : "fr-FR");
const num = (n, d = 0) => (typeof n === "number" ? n.toLocaleString(locale(), { maximumFractionDigits: d }) : "—");
const errText = (e) => {
  const s = t(`case.err.${e?.code}`);
  return s === `case.err.${e?.code}` ? t("case.err.generic") : s;
};
const store = () => (typeof localStorage !== "undefined" ? localStorage : null);
export const model = { cases: [], loaded: false, open: null, undo: null, timer: null, dirty: false, saving: false, examples: null };

/** studio.js hands its helpers once: {note, busy, openAgent(id), backToList(), layer(id)}. */
export function init(helpers) {
  Object.assign(ctx, helpers);
}
export const helpers = () => ctx;

export class CaseError extends Error {
  constructor(code, message = "") {
    super(message || code);
    this.code = code;
  }
}

/** The JSON API of the Studio (the access code and account headers of the app: studio-lib hooks). */
export async function api(path, { method = "GET", body } = {}) {
  let res;
  try {
    res = await fetch(path, { method, headers: { ...L.hooks.headers(), "Content-Type": "application/json" }, ...(body !== undefined ? { body: JSON.stringify(body) } : {}) });
  } catch {
    throw new CaseError(navigator.onLine === false ? "offline" : "unreachable");
  }
  let data = null;
  try {
    data = await res.json();
  } catch {
    /* empty */
  }
  if (!res.ok) throw new CaseError(data?.detail?.code || (res.status === 429 ? "rate_limited" : `http_${res.status}`), data?.detail?.message);
  return data;
}

// ------------------------------------------------------------------ storage (browser or account)

export const storage = () => L.lib.info?.cases_storage || "browser";
export const shareOn = () => Boolean(L.lib.info?.poc_share);

export async function load({ force = false } = {}) {
  if (model.loaded && !force) return model.cases;
  if (storage() === "account") {
    try {
      const got = await api("/api/studio/cases");
      const runs = new Map(model.cases.map((x) => [x.id, x.runs || []]));
      model.cases = (got.items || []).map((x) => ({ ...x, runs: runs.get(x.id) || [] })).sort((a, b) => (b.updated || 0) - (a.updated || 0));
    } catch (e) {
      ctx.note(errText(e), "error");
    }
  } else model.cases = C.readStore(store()).cases;
  model.loaded = true;
  return model.cases;
}

export const count = () => (model.loaded ? model.cases.length : C.readStore(store()).cases.length);
export const find = (id) => model.cases.find((x) => x.id === id) || null;

/** Saved now (browser) or with the account's version check; the frieze and the list follow. */
export async function save(uc) {
  uc.updated = Date.now() / 1000;
  if (storage() === "account") {
    const { runs, version, ...rec } = uc;
    const got = await api(`/api/studio/cases/${uc.id}`, { method: "PUT", body: { case: rec, ...(version ? { expected_version: version } : {}) } });
    uc.version = got.case.version;
    uc.cadrage = C.complete(got.case.cadrage);
    model.cases = [uc, ...model.cases.filter((x) => x.id !== uc.id)];
    void runs;
    return uc;
  }
  const got = C.putCase({ cases: model.cases }, uc);
  if (got.error) throw new CaseError(got.error === "limit_cases" ? "limit_cases" : got.error);
  const err = C.writeStore(store(), got.data);
  if (err) throw new CaseError("quota");
  model.cases = got.data.cases;
  return uc;
}

/** One run's figures and grades: in the account, never an output; in the browser, the outputs too (20 last). */
export async function saveRun(uc, run) {
  uc.runs = [run, ...(uc.runs || []).filter((x) => x.run_id !== run.run_id)].slice(0, C.MAX_RUNS); // a thumb: the same run again
  if (storage() === "account") {
    const { outputs, ...rest } = run;
    void outputs;
    await api(`/api/studio/cases/${uc.id}/runs`, { method: "PUT", body: { run: { run_id: rest.run_id, agent_id: rest.agent_id, agent_version: rest.agent_version, label: rest.label, metrics: rest.metrics, grades: rest.grades, at: rest.at } } }).catch((e) => ctx.note(errText(e), "error"));
    return;
  }
  const err = C.writeStore(store(), { cases: model.cases });
  if (err) ctx.note(t("case.quota"), "error");
}

async function remove(uc) {
  if (storage() === "account") await api(`/api/studio/cases/${uc.id}`, { method: "DELETE" });
  model.cases = model.cases.filter((x) => x.id !== uc.id);
  if (storage() !== "account") C.writeStore(store(), { cases: model.cases });
}

async function runsOf(uc) {
  if (storage() !== "account" || uc.runsLoaded) return uc.runs || [];
  try {
    const got = await api(`/api/studio/cases/${uc.id}/runs`);
    const local = new Map((uc.runs || []).map((r) => [r.run_id, r]));
    uc.runs = (got.items || []).map((r) => ({ ...r, outputs: local.get(r.run_id)?.outputs || null })).sort((a, b) => (b.at || 0) - (a.at || 0));
    uc.runsLoaded = true;
  } catch {
    /* figures come back with the next opening */
  }
  return uc.runs;
}

// ------------------------------------------------------------------ the list (the tab's panel)

/** The tab's panel: the new-case card, the cases, the examples. Drawn by studio.js's drawList. */
export function listPanel() {
  if (!model.loaded) {
    load().then(() => ctx.redrawList?.());
    return [h("ul", { class: "sd-grid sd-skeleton", "aria-hidden": "true" }, h("li", { class: "sd-card is-ghost" }, h("span", { class: "sd-ghost-line" })))];
  }
  const where = h("p", { class: "uc-where" }, icon(storage() === "account" ? "shield" : "folder"), h("span", { text: t(storage() === "account" ? "case.where.account" : "case.where.browser") }));
  const add = h("li", { class: "uc-card uc-card-new" },
    h("button", { class: "uc-card-btn", type: "button", id: "uc-new", onclick: (e) => create(null, e.currentTarget) },
      h("span", { class: "uc-tile", "aria-hidden": "true" }, icon("plus")),
      h("span", { class: "uc-card-text" }, h("span", { class: "uc-card-name", text: t("case.new") }), h("span", { class: "uc-card-desc", text: t("case.new.desc") }))));
  const cards = model.cases.map(caseCard);
  const examples = h("div", { class: "uc-examples", id: "uc-examples" });
  fillExamples(examples);
  return [h("p", { class: "uc-lead", text: t("case.list.lead") }), h("ul", { class: "uc-grid", id: "uc-list", "aria-label": t("case.list.title") }, add, ...cards), examples, where];
}

function frieze(uc, compact = false) {
  const now = C.stage(uc);
  const at = C.STAGES.indexOf(now);
  return h("ol", { class: `uc-frieze${compact ? " is-compact" : ""}`, "aria-label": t("case.stage.aria") },
    ...C.STAGES.map((s, i) => h("li", { class: `uc-fz${i < at ? " is-done" : ""}${i === at ? " is-now" : ""}`, "aria-current": i === at ? "step" : null },
      h("span", { class: "uc-fz-dot", "aria-hidden": "true" }, i < at ? icon("check") : String(i + 1)),
      h("span", { class: "uc-fz-name", text: t(`case.stage.${s}`) }),
      h("span", { class: "sr-only", text: i < at ? ` (${t("case.stage.done")})` : i === at ? ` (${t("case.stage.now")})` : "" }))));
}

function caseCard(uc) {
  const sc = C.score(uc.cadrage);
  const run = C.lastRun(uc);
  const name = uc.name || uc.cadrage?.nom || t("case.untitled");
  const del = button("btn-quiet btn-icon btn-small uc-card-del", "trash", `${t("case.delete")} · ${name}`, async (e) => {
    e.stopPropagation();
    if (!window.confirm(t("case.delete.ask", { name }))) return;
    await ctx.busy(e.currentTarget, async () => {
      try {
        await remove(uc);
        ctx.note(t("case.deleted"), "ok");
        ctx.redrawList?.();
      } catch (err) {
        ctx.note(errText(err), "error");
      }
    });
  });
  return h("li", { class: "uc-card", "data-case": uc.id },
    h("button", { class: "uc-card-btn", type: "button", "aria-label": t("case.open", { name }), onclick: () => ctx.openCase(uc.id) },
      h("span", { class: `uc-ring uc-lv-${C.gaugeLevel(sc.total)}`, "aria-hidden": "true" }, h("span", { class: "num", text: String(sc.total) })),
      h("span", { class: "uc-card-text" },
        h("span", { class: "uc-card-name", text: name }),
        frieze(uc, true),
        h("span", { class: "uc-card-meta" },
          h("span", { text: t("case.score", { n: sc.total }) }),
          h("span", { text: run && run.metrics?.pass_rate !== null && run.metrics?.pass_rate !== undefined ? t("case.rate", { n: num(run.metrics.pass_rate, 1) }) : t("case.rate.none") }),
          uc.shared && h("span", { class: "uc-badge", text: t("case.shared") })))),
    del);
}

async function fillExamples(box) {
  if (!model.examples) {
    try {
      model.examples = (await api("/api/studio/cadrage/examples")).examples || [];
    } catch {
      model.examples = [];
    }
  }
  if (!model.examples.length) return;
  box.replaceChildren(h("p", { class: "uc-examples-title", text: t("case.examples") }),
    h("ul", { class: "uc-chips" }, ...model.examples.map((ex) => h("li", {}, h("button", { class: "uc-chip", type: "button", "data-example": ex.key, onclick: (e) => create(ex, e.currentTarget) }, icon("spark"), h("span", { text: ex[lang()].name }))))));
}

/** A new case: empty (the describe box opens), or an example's (its note filled at once). */
async function create(example, btn) {
  await load();
  if (model.cases.length >= C.MAX_CASES) return ctx.note(t("case.limit"), "error");
  const uc = C.emptyCase(C.newId());
  if (example) {
    uc.name = example[lang()].name;
    uc.draftText = example[lang()].description;
  }
  await ctx.busy(btn, async () => {
    try {
      await save(uc);
      ctx.openCase(uc.id, { describe: example ? example[lang()].description : "", run: Boolean(example) });
    } catch (e) {
      ctx.note(e.code === "limit_cases" ? t("case.limit") : e.code === "quota" ? t("case.quota") : errText(e), "error");
    }
  });
}

// ------------------------------------------------------------------ the case's page

const ui = {};

/** Draw a case's page in the Studio's body. ``opts``: {describe: text to prefill, run: fill the note at once}. */
export async function openCase(id, opts = {}) {
  await load();
  const uc = find(id);
  const body = $("view-studio-body");
  if (!uc || !body) return ctx.backToList();
  model.open = uc;
  model.undo = null;
  runsOf(uc).then(() => model.open === uc && ui.evals?.refresh?.());
  const back = h("button", { class: "btn btn-quiet btn-small uc-back", type: "button", onclick: () => ctx.backToList() }, icon("back"), h("span", { text: t("case.back") }));
  ui.saved = h("span", { class: "uc-saved", role: "status", "aria-live": "polite" });
  ui.name = h("input", { class: "uc-name", id: "uc-name", type: "text", maxlength: "80", value: uc.name || uc.cadrage.nom || "", placeholder: t("case.untitled"), "aria-label": t("case.f.nom"),
    oninput: (e) => ((uc.name = e.target.value), (uc.cadrage.nom = e.target.value.slice(0, 80)), touch()) });
  ui.frieze = frieze(uc);
  ui.frieze.addEventListener("click", (e) => {
    const li = e.target.closest(".uc-fz");
    if (!li) return;
    const i = [...ui.frieze.children].indexOf(li);
    $(`uc-step-${C.STAGES[i]}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
  });
  const steps = h("div", { class: "uc-steps" }, cadrerStep(uc, opts), prototyperStep(uc), evaluerStep(uc));
  body.replaceChildren(h("article", { class: "uc-page", "aria-labelledby": "uc-name" },
    h("header", { class: "uc-head" }, back, h("div", { class: "uc-title-row" }, ui.name, ui.saved), ui.frieze), steps));
  $("view-studio")?.classList.add("sd-editing");
  paint();
  if (opts.run && opts.describe) fill(ui.fillBtn, opts.describe);
  else if (!C.filled(C.get(uc.cadrage, "besoin")) && !uc.agent_id) ui.describe?.focus();
  else ui.name.focus({ preventScroll: true });
}

/** A change from the person: saved after a short pause, the readiness view repainted at once. */
function touch() {
  const uc = model.open;
  if (!uc) return;
  model.dirty = true;
  ui.saved.textContent = t("case.saving");
  clearTimeout(model.timer);
  model.timer = setTimeout(flush, 700);
  paint();
}

export async function flush() {
  const uc = model.open;
  clearTimeout(model.timer);
  if (!uc || !model.dirty) return;
  model.dirty = false;
  try {
    await save(uc);
    if (ui.saved) ui.saved.textContent = t("case.saved");
  } catch (e) {
    if (ui.saved) ui.saved.textContent = "";
    ctx.note(e.code === "quota" ? t("case.quota") : errText(e), "error");
  }
}

/** Leaving the page (the list, another page): a pending change saved first. */
export async function leave() {
  await flush();
  model.open = null;
}

function step(key, title, ...children) {
  return h("section", { class: `uc-step uc-step-${key}`, id: `uc-step-${key}`, "aria-labelledby": `uc-step-h-${key}` },
    h("h2", { class: "uc-step-title", id: `uc-step-h-${key}` }, h("span", { class: "uc-step-n num", "aria-hidden": "true", text: String(C.STAGES.indexOf(key) + 1) }), h("span", { text: title })),
    ...children);
}

// ------------------------------------------------------------------ Cadrer

function cadrerStep(uc, opts) {
  ui.describe = h("textarea", { class: "uc-describe", id: "uc-describe", rows: "4", maxlength: "4000", "aria-describedby": "uc-describe-hint", placeholder: t("case.describe") });
  ui.describe.value = opts.describe || uc.cadrage.description || uc.draftText || "";
  ui.fillBtn = button("btn-primary uc-fill", "spark", t(C.filled(uc.cadrage.besoin) ? "case.describe.again" : "case.describe.go"), (e) => fill(e.currentTarget, ui.describe.value), { id: "uc-fill" });
  ui.fillLive = h("p", { class: "uc-live", role: "status", "aria-live": "polite" });
  ui.diff = h("div", { class: "uc-diff", id: "uc-diff" });
  ui.sections = h("div", { class: "uc-note", id: "uc-note" });
  ui.ready = h("aside", { class: "uc-ready", id: "uc-ready", "aria-labelledby": "uc-ready-h" });
  const describe = h("div", { class: "uc-describe-box" },
    h("label", { class: "uc-label", for: "uc-describe", text: t("case.describe") }),
    h("p", { class: "uc-hint", id: "uc-describe-hint", text: t("case.describe.hint") }),
    ui.describe, h("div", { class: "uc-row" }, ui.fillBtn, ui.fillLive));
  drawSections(uc);
  return step("cadrer", t("case.stage.cadrer"), h("div", { class: "uc-cadrage" }, h("div", { class: "uc-main" }, describe, ui.diff, ui.sections), ui.ready));
}

async function fill(btn, text, answers = null) {
  const uc = model.open;
  if (!uc || !String(text || "").trim()) return ui.describe?.focus();
  const before = structuredClone(uc.cadrage);
  ui.fillLive.textContent = t("case.describe.busy");
  await ctx.busy(btn, async () => {
    try {
      const got = await api("/api/studio/cadrage/draft", { method: "POST", body: { description: String(text).slice(0, 4000), current: C.filled(uc.cadrage.besoin) || C.filled(uc.cadrage.utilisateurs) ? uc.cadrage : null, ...(answers ? { answers } : {}), lang: lang() } });
      uc.cadrage = C.complete({ ...got.cadrage, description: String(text).slice(0, 4000) });
      if (!uc.name && got.cadrage.nom) uc.name = got.cadrage.nom;
      if (got.example) uc.example = got.example;
      if (ui.name && !ui.name.value) ui.name.value = uc.name || "";
      model.undo = { before, fields: C.changed(before, uc.cadrage) };
      ui.fillLive.textContent = "";
      drawSections(uc);
      drawDiff();
      model.dirty = true;
      await flush();
      paint();
      ui.fillBtn.querySelector("span:last-child").textContent = t("case.describe.again");
    } catch (e) {
      ui.fillLive.textContent = "";
      ctx.note(errText(e), "error");
    }
  });
}

const fieldLabel = (f) => t(`case.sec.${C.SECTIONS.find((s) => s.fields.includes(f))?.key || "besoin"}`);

function drawDiff() {
  const u = model.undo;
  if (!u) return ui.diff.replaceChildren();
  const names = [...new Set(u.fields.map(fieldLabel))];
  ui.diff.replaceChildren(h("div", { class: "uc-diff-box", role: "status" }, icon("spark"),
    h("p", { text: names.length ? t("case.filled", { fields: names.join(", ") }) : t("case.filled.none") }),
    names.length ? button("btn-quiet btn-small", "retry", t("case.undo"), () => {
      model.open.cadrage = u.before;
      model.undo = null;
      drawSections(model.open);
      drawDiff();
      touch();
      ctx.note(t("case.undone"), "ok");
    }, { id: "uc-undo" }) : null));
}

/** The note's eight sections as accordions; a section with a question of Bird opens with it at its head. */
function drawSections(uc) {
  const open = new Set([...ui.sections.querySelectorAll("details[open]")].map((d) => d.dataset.sec));
  const c = uc.cadrage;
  const first = !ui.sections.children.length;
  ui.secs = {};
  ui.sections.replaceChildren(...C.SECTIONS.map((s) => {
    const st = h("span", { class: "uc-st" });
    const qs = c.questions.filter((q) => s.fields.includes(q.champ));
    const d = h("details", { class: "uc-sec", "data-sec": s.key, open: open.has(s.key) || qs.length > 0 || (first && C.sectionState(c, s.key) !== "complete" && C.filled(c.besoin)) ? true : null },
      h("summary", { class: "uc-sec-sum" }, h("span", { class: "uc-sec-name", text: t(`case.sec.${s.key}`) }), st),
      qs.length ? questionsBox(uc, qs) : null,
      h("div", { class: "uc-sec-body" }, ...EDITORS[s.key](c)));
    ui.secs[s.key] = st;
    return d;
  }));
}

function questionsBox(uc, qs) {
  const inputs = qs.map((q, i) => {
    const id = `uc-q-${q.champ.replace(/\W/g, "-")}-${i}`;
    return { q, el: h("input", { type: "text", id, class: "uc-input", maxlength: "600", "aria-label": `${q.question} ${t("case.answer")}` }), id };
  });
  const send = button("btn-outline btn-small", "send", t("case.answers.send"), (e) => {
    const answers = inputs.filter((x) => x.el.value.trim()).map((x) => ({ champ: x.q.champ, reponse: x.el.value.trim() }));
    if (!answers.length) return inputs[0]?.el.focus();
    fill(e.currentTarget, ui.describe.value || uc.cadrage.description || uc.name, answers);
  });
  return h("div", { class: "uc-questions", role: "group", "aria-label": t("case.questions") },
    h("p", { class: "uc-q-title" }, icon("spark"), h("span", { text: t("case.questions") })),
    ...inputs.map((x) => h("div", { class: "uc-q" }, h("label", { for: x.id, class: "uc-q-text", text: x.q.question }), x.el)),
    send);
}

// one field: the value written into the note, the field owned by the person (Bird never writes it again)
function bind(path, read) {
  return (e) => {
    const c = model.open.cadrage;
    C.set(c, path, read(e.target));
    C.own(c, path);
    touch();
  };
}
const asText = (el) => el.value;
const asNum = (el) => (el.value === "" ? null : Number(el.value));
const asList = (sep) => (el) => el.value.split(sep).map((x) => x.trim()).filter(Boolean);
let seq = 0;
const fid = () => `uc-f-${++seq}`;

function textField(label, path, value, { area = false, max = 600, list = null } = {}) {
  const id = fid();
  const v = list ? (value || []).join(list === "\n" ? "\n" : ", ") : value ?? "";
  const el = area || list === "\n"
    ? h("textarea", { id, class: "uc-input", rows: "2", maxlength: String(max * (list ? 6 : 1)), oninput: bind(path, list ? asList(list === "\n" ? /\n/ : /,/) : asText) })
    : h("input", { id, class: "uc-input", type: "text", maxlength: String(list ? max * 6 : max), oninput: bind(path, list ? asList(/,/) : asText) });
  el.value = v;
  return h("div", { class: "uc-field" }, h("label", { for: id, class: "uc-flabel", text: label }), el);
}

function numField(label, path, value, { min = 0, max = 1e9, step = "any" } = {}) {
  const id = fid();
  const el = h("input", { id, class: "uc-input uc-num", type: "number", inputmode: "decimal", min: String(min), max: String(max), step, oninput: bind(path, asNum) });
  el.value = value ?? "";
  return h("div", { class: "uc-field is-num" }, h("label", { for: id, class: "uc-flabel", text: label }), el);
}

function selectField(label, path, value, options, { empty = true, read = asText } = {}) {
  const id = fid();
  const el = h("select", { id, class: "uc-input", onchange: bind(path, read) },
    empty ? h("option", { value: "", text: t("case.unknown") }) : null,
    ...options.map(([v, text]) => h("option", { value: v, text, selected: String(value) === v ? true : null })));
  if (value === null || value === undefined) el.value = "";
  return h("div", { class: "uc-field" }, h("label", { for: id, class: "uc-flabel", text: label }), el);
}
const enumOpts = (values) => values.map((v) => [v, t(`case.enum.${v}`)]);
const orNull = (el) => el.value || null;
const triState = (el) => (el.value === "" ? null : el.value === "1");

/** A list of rows (users, KPIs, data, criteria): each row its fields, « Ajouter » and « Retirer ». */
function rows(path, items, blank, draw, max) {
  const box = h("div", { class: "uc-rows" });
  const redraw = () => {
    const list = C.get(model.open.cadrage, path) || [];
    box.replaceChildren(...list.map((item, i) => h("div", { class: "uc-rowbox", role: "group", "aria-label": `${i + 1}` },
      ...draw(item, `${path}.${i}`),
      button("btn-quiet btn-icon btn-small uc-rm", "cross", t("case.remove"), () => {
        C.set(model.open.cadrage, path, list.filter((_, j) => j !== i));
        C.own(model.open.cadrage, path);
        redraw();
        touch();
      }))),
    list.length < max ? button("btn-quiet btn-small uc-add", "plus", t("case.add"), (e) => {
      C.set(model.open.cadrage, path, [...list, blank()]);
      C.own(model.open.cadrage, path);
      redraw();
      touch();
      void e;
      box.querySelector(".uc-rowbox:last-of-type input, .uc-rowbox:last-of-type select")?.focus();
    }) : null);
  };
  void items;
  redraw();
  return box;
}

const EDITORS = {
  besoin: (c) => [
    textField(t("case.f.probleme"), "besoin.probleme", c.besoin.probleme, { area: true }),
    textField(t("case.f.situation"), "besoin.situation_actuelle", c.besoin.situation_actuelle, { area: true }),
    textField(t("case.f.declencheur"), "besoin.declencheur", c.besoin.declencheur, { max: 300 }),
  ],
  utilisateurs: (c) => [rows("utilisateurs", c.utilisateurs, () => ({ profil: "", nombre: null, frequence: "ponctuelle" }), (u, p) => [
    textField(t("case.f.profil"), `${p}.profil`, u.profil, { max: 80 }),
    numField(t("case.f.nombre"), `${p}.nombre`, u.nombre, { min: 1, max: 10_000_000, step: "1" }),
    selectField(t("case.f.frequence"), `${p}.frequence`, u.frequence, enumOpts(C.FREQUENCES), { empty: false }),
  ], 6)],
  valeur: (c) => [
    textField(t("case.f.gains"), "valeur.gains", c.valeur.gains, { list: "\n", max: 200 }),
    rows("valeur.kpis", c.valeur.kpis, () => ({ nom: "", unite: "", actuel: null, cible: null, mesure: "" }), (k, p) => [
      textField(t("case.f.kpi"), `${p}.nom`, k.nom, { max: 80 }),
      textField(t("case.f.unite"), `${p}.unite`, k.unite, { max: 24 }),
      numField(t("case.f.actuel"), `${p}.actuel`, k.actuel, { min: -1e12, max: 1e12 }),
      numField(t("case.f.cible"), `${p}.cible`, k.cible, { min: -1e12, max: 1e12 }),
      textField(t("case.f.mesure"), `${p}.mesure`, k.mesure, { max: 200 }),
    ], 6),
  ],
  donnees: (c) => [rows("donnees", c.donnees, () => ({ nom: "", type: "document", volume: "", sensibilite: "interne", disponible: "a_obtenir", source: "" }), (d, p) => [
    textField(t("case.f.donnee"), `${p}.nom`, d.nom, { max: 80 }),
    selectField(t("case.f.type"), `${p}.type`, d.type, enumOpts(C.DATA_TYPES), { empty: false }),
    textField(t("case.f.volume"), `${p}.volume`, d.volume, { max: 60 }),
    selectField(t("case.f.sensibilite"), `${p}.sensibilite`, d.sensibilite, enumOpts(C.SENSIBILITES), { empty: false }),
    selectField(t("case.f.disponible"), `${p}.disponible`, d.disponible, enumOpts(C.DISPONIBLE), { empty: false }),
  ], 10)],
  contraintes: (c) => [
    textField(t("case.f.delai"), "contraintes.delai", c.contraintes.delai, { max: 80 }),
    textField(t("case.f.budget"), "contraintes.budget", c.contraintes.budget, { max: 80 }),
    selectField(t("case.f.mode"), "contraintes.mode", c.contraintes.mode, enumOpts(C.MODES), { read: orNull }),
    textField(t("case.f.langues"), "contraintes.langues", c.contraintes.langues, { list: ",", max: 24 }),
    textField(t("case.f.integrations"), "contraintes.integrations", c.contraintes.integrations, { list: ",", max: 60 }),
  ],
  risques: (c) => risquesEditor(c),
  effort: (c) => [
    selectField(t("case.f.complexite"), "effort.complexite", c.effort.complexite, [1, 2, 3, 4, 5].map((n) => [String(n), String(n)]), { read: asNum }),
    numField(t("case.f.etapes"), "effort.etapes_estimees", c.effort.etapes_estimees, { min: 1, max: 8, step: "1" }),
    numField(t("case.f.jours"), "effort.jours_estimes", c.effort.jours_estimes, { min: 0, max: 365 }),
    textField(t("case.f.competences"), "effort.competences", c.effort.competences, { list: ",", max: 60 }),
  ],
  go_no_go: (c) => [rows("go_no_go", c.go_no_go, () => ({ critere: "", mesure: "pass_rate", op: "gte", seuil: null, unite: "" }), (x, p) => [
    textField(t("case.f.critere"), `${p}.critere`, x.critere, { max: 120 }),
    selectField(t("case.f.mesure"), `${p}.mesure`, x.mesure, enumOpts(C.MESURES), { empty: false }),
    selectField(t("case.f.op"), `${p}.op`, x.op, ["gte", "lte", "eq"].map((o) => [o, t(`case.op.${o}`)]), { empty: false }),
    numField(t("case.f.seuil"), `${p}.seuil`, x.seuil, { min: -1e9, max: 1e9 }),
    x.auto ? h("p", { class: "uc-hint", text: t("case.f.auto") }) : null,
  ].filter(Boolean), 6)],
};

function risquesEditor(c) {
  const act = c.risques.ai_act;
  const confirmId = fid();
  const confirm = h("input", { type: "checkbox", id: confirmId, checked: act.confirme_par_vous ? true : null,
    onchange: (e) => ((c.risques.ai_act.confirme_par_vous = e.target.checked && Boolean(c.risques.ai_act.niveau)), C.own(c, "risques.ai_act"), touch()) });
  const ethTitle = h("p", { class: "uc-flabel" });
  const paintEth = () => (ethTitle.textContent = t("case.f.ethique", { n: model.open.cadrage.risques.ethique.length }));
  const eth = h("ul", { class: "uc-eth" }, ...C.PRINCIPES.map((p) => {
    const cur = () => model.open.cadrage.risques.ethique;
    const has = cur().find((x) => x.principe === p);
    const id = fid();
    const detail = h("div", { class: "uc-eth-detail", hidden: has ? null : true });
    const write = (key) => (e) => {
      const list = cur().map((x) => (x.principe === p ? { ...x, [key]: e.target.value } : x));
      model.open.cadrage.risques.ethique = list;
      C.own(model.open.cadrage, "risques.ethique");
      touch();
    };
    const f1 = h("input", { class: "uc-input", type: "text", maxlength: "300", "aria-label": `${t(`case.p.${p}`)} · ${t("case.f.constat")}`, placeholder: t("case.f.constat"), oninput: write("constat") });
    const f2 = h("input", { class: "uc-input", type: "text", maxlength: "300", "aria-label": `${t(`case.p.${p}`)} · ${t("case.f.mesure_eth")}`, placeholder: t("case.f.mesure_eth"), oninput: write("mesure") });
    f1.value = has?.constat || "";
    f2.value = has?.mesure || "";
    detail.append(f1, f2);
    const box = h("input", { type: "checkbox", id, checked: has ? true : null, onchange: (e) => {
      const list = cur().filter((x) => x.principe !== p);
      model.open.cadrage.risques.ethique = e.target.checked ? [...list, { principe: p, constat: f1.value, mesure: f2.value }].sort((a, b) => C.PRINCIPES.indexOf(a.principe) - C.PRINCIPES.indexOf(b.principe)) : list;
      detail.hidden = !e.target.checked;
      C.own(model.open.cadrage, "risques.ethique");
      paintEth();
      touch();
    } });
    return h("li", { class: "uc-eth-item" }, h("div", { class: "uc-check" }, box, h("label", { for: id, text: t(`case.p.${p}`) })), detail);
  }));
  paintEth();
  const g = c.risques.rgpd;
  const yesNo = [["1", t("case.yes")], ["0", t("case.no")]];
  return [
    h("div", { class: "uc-grid2" },
      selectField(t("case.f.niveau"), "risques.ai_act.niveau", act.niveau, enumOpts(C.NIVEAUX), { read: orNull }),
      textField(t("case.f.motif"), "risques.ai_act.motif", act.motif, { max: 400 })),
    h("div", { class: "uc-check uc-confirm" }, confirm, h("label", { for: confirmId, text: t("case.f.confirme") })),
    h("p", { class: "uc-src", text: t("case.src.risks") }),
    ethTitle, eth,
    h("div", { class: "uc-grid2" },
      selectField(t("case.f.rgpd.perso"), "risques.rgpd.donnees_personnelles", g.donnees_personnelles === null ? null : g.donnees_personnelles ? "1" : "0", yesNo, { read: triState }),
      selectField(t("case.f.rgpd.base"), "risques.rgpd.base_legale", g.base_legale, enumOpts(C.BASES_LEGALES), { read: orNull }),
      textField(t("case.f.rgpd.min"), "risques.rgpd.minimisation", g.minimisation, { max: 300 }),
      textField(t("case.f.rgpd.duree"), "risques.rgpd.duree_conservation", g.duree_conservation, { max: 80 }),
      selectField(t("case.f.rgpd.aipd"), "risques.rgpd.aipd_probable", g.aipd_probable === null ? null : g.aipd_probable ? "1" : "0", yesNo, { read: triState })),
    textField(t("case.f.autres"), "risques.autres", c.risques.autres, { list: "\n", max: 200 }),
  ];
}

// ------------------------------------------------------------------ the readiness view (mirror of cadrage.score)

let energyTimer = null;
function paint() {
  const uc = model.open;
  if (!uc || !ui.ready) return;
  const sc = C.score(uc.cadrage);
  for (const s of C.SECTIONS) {
    const st = C.sectionState(uc.cadrage, s.key);
    const el = ui.secs?.[s.key];
    if (el) (el.className = `uc-st is-${st}`), (el.textContent = t(`case.state.${st}`));
  }
  const verdict = sc.verdict.code === "ready" ? t("case.v.ready") : sc.verdict.code === "blocked" ? t("case.v.blocked") : sc.verdict.n === 1 ? t("case.v.todo1") : t("case.v.todo", { n: sc.verdict.n });
  const bars = h("ul", { class: "uc-gauges", role: "list" }, ...C.GAUGES.map((g) => {
    const v = sc.gauges[g];
    const fillEl = h("span", { class: `uc-bar-fill uc-lv-${C.gaugeLevel(v)}` });
    fillEl.style.width = `${v}%`; // the CSSOM: the page's CSP refuses a style attribute, not a property
    return h("li", { class: "uc-gauge" },
      h("span", { class: "uc-gauge-name", id: `uc-g-${g}`, text: t(`case.g.${g}`) }),
      h("span", { class: "uc-bar", role: "meter", "aria-labelledby": `uc-g-${g}`, "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": String(v), "aria-valuetext": t("case.ready.total", { n: v }) }, fillEl),
      h("span", { class: "uc-gauge-v num", "aria-hidden": "true", text: String(v) }));
  }));
  const pts = [...sc.alerts.map((a) => ({ ...a, alert: true })), ...sc.points];
  const list = pts.length ? h("ul", { class: "uc-points" }, ...pts.map((p) => h("li", { class: p.alert ? "is-alert" : "" },
    icon(p.alert ? "alert" : "chevron"),
    h("button", { class: "link uc-pt", type: "button", onclick: () => goField(p.field), text: t(p.alert ? `case.al.${p.code}` : `case.pt.${p.code}`, { n: p.n || 0 }) })))) : null;
  const big = h("div", { class: "uc-total" },
    h("span", { class: `uc-ring is-big uc-lv-${C.gaugeLevel(sc.total)}`, "aria-hidden": "true" }, h("span", { class: "num", text: String(sc.total) })),
    h("div", {}, h("p", { class: "uc-total-n", text: t("case.ready.total", { n: sc.total }) }), h("p", { class: `uc-verdict is-${sc.verdict.code}`, text: verdict })));
  ui.energy = ui.energy || h("div", { class: "uc-energy", id: "uc-energy" });
  const exportBtn = button("btn-outline btn-small", "download", t("case.export"), (e) => exportNote(e.currentTarget), { id: "uc-export" });
  const printBtn = button("btn-quiet btn-small", "file", t("case.print"), (e) => printNote(e.currentTarget), { id: "uc-print" });
  const inner = [h("h3", { class: "uc-ready-title", id: "uc-ready-h", text: t("case.ready.title") }), big, bars, list, ui.energy, h("div", { class: "uc-row uc-exports" }, exportBtn, printBtn)];
  // at 360 px the view is a band above the note, folded: its summary says the total and the verdict
  const summary = h("summary", { class: "uc-ready-sum" }, h("span", { text: t("case.ready.summary", { n: sc.total, verdict }) }));
  const was = ui.ready.querySelector("details.uc-ready-fold");
  ui.ready.replaceChildren(h("details", { class: "uc-ready-fold", open: was ? (was.open ? true : null) : true }, summary, h("div", { class: "uc-ready-in" }, ...inner)));
  ui.frieze?.replaceWith((ui.frieze = frieze(uc)));
  paintPoc();
  clearTimeout(energyTimer);
  energyTimer = setTimeout(paintEnergy, 400);
}

function goField(field) {
  const sec = C.SECTIONS.find((s) => s.fields.includes(field) || field.startsWith(s.key));
  const d = ui.sections.querySelector(`details[data-sec="${sec?.key}"]`);
  if (!d) return;
  d.open = true;
  d.scrollIntoView({ behavior: "smooth", block: "start" });
  d.querySelector("input, textarea, select")?.focus({ preventScroll: true });
}

async function paintEnergy() {
  const uc = model.open;
  if (!uc || !ui.energy) return;
  const agent = uc.agent_id ? L.findAgent(uc.agent_id) : null;
  const run = C.lastRun(uc);
  try {
    const got = await api("/api/studio/cadrage/score", { method: "POST", body: { case: { cadrage: uc.cadrage }, metrics: run?.metrics || null, flow: agent?.workflow || null, lang: lang() } });
    const e = got.energy;
    const wh = (x) => num(x, x < 1 ? 2 : 1);
    ui.energy.replaceChildren(...[
      h("p", { class: "uc-energy-title" }, icon("leaf"), h("span", { text: t("case.energy.title") })),
      h("p", { class: "uc-energy-v" }, h("span", { class: "num", text: t("case.energy.run", { c: wh(e.wh_per_run.central), lo: wh(e.wh_per_run.low), hi: wh(e.wh_per_run.high) }) })),
      e.wh_per_month ? h("p", { class: "uc-energy-v" }, h("span", { class: "num", text: t("case.energy.month", { c: num(e.wh_per_month.central, 1), runs: num(e.runs_per_month, 1) }) })) : null,
      typeof e.credits_per_month === "number" ? h("p", { class: "uc-energy-v num", text: t("case.energy.credits", { n: num(e.credits_per_month) }) }) : null,
      h("p", { class: "uc-hint", text: t(e.tokens_kind === "measured" ? "case.energy.measured" : "case.energy.estimated") }),
      h("p", { class: "uc-src", text: t("case.energy.source", { src: e.source }) })].filter(Boolean)); // replaceChildren writes « null » for a null child
  } catch {
    ui.energy.replaceChildren();
  }
}

async function noteDoc() {
  const uc = model.open;
  const agent = uc.agent_id ? L.findAgent(uc.agent_id) : null;
  return api("/api/studio/cadrage/note", { method: "POST", body: { case: { name: uc.name, cadrage: uc.cadrage }, metrics: C.lastRun(uc)?.metrics || null, flow: agent?.workflow || null, lang: lang() } });
}

async function exportNote(btn) {
  await flush();
  await ctx.busy(btn, async () => {
    try {
      const { doc } = await noteDoc();
      const res = await fetch("/api/canvas/export", { method: "POST", headers: { ...L.hooks.headers(), "Content-Type": "application/json" }, body: JSON.stringify({ doc, format: "docx" }) });
      if (!res.ok) throw new CaseError(`http_${res.status}`);
      const cd = res.headers.get("Content-Disposition") || "";
      const name = (/filename\*=UTF-8''([^;]+)/i.exec(cd) || /filename="?([^";]+)/i.exec(cd))?.[1]; // the UTF-8 name first (accents kept)
      download(name ? decodeURIComponent(name) : `${model.open.name || "cadrage"}.docx`, res.headers.get("Content-Type") || "application/octet-stream", await res.blob());
      ctx.note(t("case.export.done"), "ok");
    } catch (e) {
      ctx.note(errText(e), "error");
    }
  });
}

/** « Imprimer ou PDF »: the note's Markdown rendered by the app's own renderer in a print-only layer. */
async function printNote(btn) {
  await flush();
  await ctx.busy(btn, async () => {
    try {
      const { markdown } = await noteDoc();
      const { renderMarkdown } = await import("../markdown.js");
      const layer = h("div", { class: "uc-print", id: "uc-print-layer" });
      layer.append(renderMarkdown(markdown));
      document.body.append(layer);
      document.documentElement.classList.add("uc-printing");
      const done = () => (document.documentElement.classList.remove("uc-printing"), layer.remove(), window.removeEventListener("afterprint", done));
      window.addEventListener("afterprint", done);
      window.print();
      setTimeout(done, 60_000);
    } catch (e) {
      ctx.note(errText(e), "error");
    }
  });
}

// ------------------------------------------------------------------ Prototyper

function prototyperStep(uc) {
  ui.poc = h("div", { class: "uc-poc", id: "uc-poc" });
  void uc;
  return step("prototyper", t("case.stage.prototyper"), h("p", { class: "uc-lead", text: t("case.poc.lead") }), ui.poc);
}

function paintPoc() {
  const uc = model.open;
  if (!uc || !ui.poc) return;
  const blocked = C.pocBlocked(uc.cadrage);
  const agent = uc.agent_id ? L.findAgent(uc.agent_id) : null;
  const key = JSON.stringify([blocked, uc.agent_id, agent?.version, agent?.name, Boolean(uc.cadrage.besoin.probleme), ui.pocNotes?.length]);
  if (ui.poc.dataset.key === key) return;
  ui.poc.dataset.key = key;
  const go = button(agent ? "btn-outline" : "btn-primary", "spark", t(agent ? "case.poc.again" : "case.poc.go"), (e) => makePoc(e.currentTarget), { id: "uc-poc-go", "aria-disabled": blocked ? "true" : null });
  const live = h("p", { class: "uc-live", id: "uc-poc-live", role: "status", "aria-live": "polite" });
  ui.pocLive = live;
  ui.poc.replaceChildren(...[
    blocked ? h("p", { class: "uc-banner is-bad", role: "alert" }, icon("alert"), h("span", { text: t("case.poc.blocked") })) : null,
    agent ? h("div", { class: "uc-agent" },
      h("span", { class: `sd-tile sd-c-${agent.color || "sky"}`, "aria-hidden": "true" }, icon(agent.workflow ? "branch" : "spark")),
      h("div", { class: "uc-agent-text" }, h("p", { class: "uc-agent-name", text: t("case.poc.agent", { name: agent.name }) }), h("p", { class: "uc-hint", text: agent.description || "" })),
      button("btn-outline btn-small", "edit", t("case.poc.open"), () => ctx.openAgent(agent.id), { id: "uc-open-agent" })) : uc.agent_id ? h("p", { class: "uc-hint", text: t("case.poc.missing") }) : null,
    ...(ui.pocNotes || []).map((n) => h("p", { class: "uc-hint" }, icon("info"), h("span", { text: n }))),
    blocked ? null : h("div", { class: "uc-row" }, go, live)].filter(Boolean));
}

async function makePoc(btn) {
  const uc = model.open;
  if (C.pocBlocked(uc.cadrage)) return ctx.note(t("case.poc.blocked"), "error");
  if (!uc.cadrage.besoin.probleme) return ctx.note(t("case.poc.need"), "error");
  await flush();
  ui.pocLive.textContent = t("case.poc.busy");
  await ctx.busy(btn, async () => {
    try {
      const got = await api("/api/studio/poc/draft", { method: "POST", body: { case: { cadrage: uc.cadrage, example: uc.example, agent_id: uc.agent_id }, lang: lang() } });
      const saved = await L.saveAgent(got.agent);
      uc.agent_id = saved.id;
      // the person's own cases (written or imported) stay; Bird's are replaced by the new version's
      const mine = (uc.evals?.cases || []).filter((c) => c.source === "vous" || c.source === "import");
      uc.evals = mine.length ? uc.evals : got.evals;
      ui.pocNotes = (got.notes || []).map((n) => n.message).filter(Boolean);
      model.dirty = true;
      await flush();
      ui.pocLive.textContent = "";
      ctx.note(t("case.poc.made", { name: saved.name, n: uc.evals.cases.length }), "ok");
      paint();
      ui.evals?.refresh?.();
      ui.share?.refresh?.(); // « Partager » needs the agent: it can be offered now
    } catch (e) {
      ui.pocLive.textContent = "";
      ctx.note(errText(e), "error");
    }
  });
}

// ------------------------------------------------------------------ Évaluer et partager

function evaluerStep(uc) {
  const evBox = h("div", { class: "uc-eval", id: "uc-eval" });
  const shareBox = h("div", { class: "uc-share", id: "uc-share" });
  import("./evals.js").then((m) => model.open === uc && (ui.evals = m.mount(evBox, uc, { api, ctx, save: () => ((model.dirty = true), flush()), saveRun, paint, locale, errText })));
  import("./share.js").then((m) => model.open === uc && (ui.share = m.mount(shareBox, uc, { api, ctx, locale, errText, shareOn, storage, flush })));
  return step("evaluer", t("case.stage.evaluer"), evBox, shareBox);
}
