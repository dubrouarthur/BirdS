// Bird AI Studio, an agent's « Sources » (docs/STUDIO.md « Sources »): documents the agent searches when the model
// decides (search_knowledge), citing the document and its page — as a GPT's « Knowledge » or a Claude Project's files.
// No second index: an agent holds references ({id, name}) to the knowledge bases of this device (docs/KNOWLEDGE.md);
// its own files go to a base « Sources · <agent> » made here through knowledge.js (the same reading by
// POST /api/knowledge/index, the same IndexedDB), an existing base is attached as it is. The documents never leave the
// device but as the passages a turn carries (preselected here by the same BM25 as the chat), and the server reads
// them as data, never as instructions. An account agent opened on another device says its sources are not there.

import { announce, button, h, icon, state, store, t } from "./core.js";
import * as D from "./studio-data.js";
import * as K from "./knowledge-data.js";

const OWN = "bird.studio.sources.v1"; // {baseId: agentId}: the bases Studio made for an agent's own files (this device)
const kb = () => import("./knowledge.js");
const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const fmt = (n) => new Intl.NumberFormat(lang() === "en" ? "en-GB" : "fr-FR").format(Number(n) || 0);

const owners = () => store.json?.(OWN, {}) || {};
const ownedBy = (baseId) => owners()[baseId] || "";
function markOwn(baseId, agentId) {
  const all = owners();
  all[baseId] = agentId;
  store.set(OWN, JSON.stringify(all));
}

/** The ``knowledge`` field of a turn for this agent's sources: the passages that best match ``words``, read on this
 *  device (null when the agent has none here). The Tester and the chat both use it. */
export async function agentKnowledge(agent, words, previous = "") {
  const refs = D.cleanSources(agent?.knowledge);
  if (!refs.length) return null;
  const m = await kb();
  const bases = m.deviceBases().filter((b) => refs.some((r) => r.id === b.id) && b.docs.length);
  if (!bases.length) return null;
  const passages = await m.basePassages(bases).catch(() => []);
  return K.turnPayload(bases, passages, String(words || ""), { previous: String(previous || "").slice(0, 400) }).knowledge || null;
}

const kindLabel = (kind) => ({ pdf: "PDF", docx: "Word", xlsx: "Excel", csv: "CSV", md: "MD", txt: "TXT" })[kind] || "DOC";

/** The « Sources » section of the editor. ``ctx``: {draft(), touch(), note(text, kind), busy(btn, work),
 *  popover(trigger, build, opts)}. Returns {el, redraw, paint}. */
export function sourcesSection(ctx) {
  const run = { busy: null, report: null, drag: 0 };
  const title = h("h3", { class: "sd-sec-title", id: "sd-s-sources" });
  const rows = h("div", { class: "sd-src-list", id: "sd-sources" });
  const live = h("p", { class: "sd-src-progress", id: "sd-src-progress", role: "status", "aria-live": "polite" });
  const reportBox = h("div", { class: "sd-src-report", id: "sd-src-report" });
  const file = h("input", { type: "file", multiple: true, accept: K.ACCEPT, class: "sr-only", tabindex: "-1", "aria-hidden": "true", id: "sd-src-file" });
  const addBtn = button("btn-outline btn-small", "upload", t("studio.src.add"), () => file.click(), { id: "sd-src-add" });
  const attachBtn = button("btn-quiet btn-small", "plus", t("studio.src.attach"), (e) => attachMenu(e.currentTarget), { id: "sd-src-attach", "aria-haspopup": "menu" });
  const limits = h("p", { class: "sd-hint sd-src-limits", id: "sd-src-limits", text: t("studio.src.limits", { docs: K.LIMITS.docs, bases: D.LIMITS.sources }) });
  const el = h("section", { class: "sd-sec sd-sources", "aria-labelledby": "sd-s-sources", "aria-describedby": "sd-src-limits" },
    h("div", { class: "sd-sec-head" }, title, h("p", { class: "sd-hint", text: t("studio.src.hint") })),
    rows, live, reportBox,
    h("div", { class: "sd-src-acts" }, addBtn, attachBtn), limits, file);
  file.addEventListener("change", () => {
    const files = [...(file.files || [])];
    file.value = "";
    if (files.length) addFiles(files);
  });
  // a file dropped on the section joins the agent's sources (the page's own drop is not this one)
  el.addEventListener("dragenter", (e) => e.dataTransfer?.types?.includes("Files") && (e.preventDefault(), (run.drag += 1), el.classList.add("is-drop")));
  el.addEventListener("dragover", (e) => e.dataTransfer?.types?.includes("Files") && e.preventDefault());
  el.addEventListener("dragleave", () => (run.drag = Math.max(0, run.drag - 1)) || el.classList.remove("is-drop"));
  el.addEventListener("drop", (e) => {
    if (!e.dataTransfer?.files?.length) return;
    e.preventDefault();
    e.stopPropagation();
    run.drag = 0;
    el.classList.remove("is-drop");
    addFiles([...e.dataTransfer.files]);
  });

  let bases = [];
  async function redraw() {
    bases = (await kb()).deviceBases();
    paint();
  }

  function paint() {
    const a = ctx.draft();
    if (!a) return;
    const list = D.sourceRows(a.knowledge, bases);
    const docs = list.reduce((n, r) => n + r.docs.length, 0);
    title.textContent = docs ? t(docs === 1 ? "studio.src.title.one" : "studio.src.title.n", { n: fmt(docs) }) : t("studio.src.title");
    rows.replaceChildren(...list.map(row));
    const full = list.length >= D.LIMITS.sources && !list.some((r) => r.present && ownedBy(r.id) === a.id);
    addBtn.setAttribute("aria-disabled", String(!!run.busy));
    attachBtn.hidden = list.length >= D.LIMITS.sources;
    addBtn.title = full ? t("studio.src.full", { n: D.LIMITS.sources }) : "";
    paintReport();
  }

  function row(r) {
    const a = ctx.draft();
    const own = r.present && ownedBy(r.id) === a.id;
    const remove = button("btn-quiet btn-small sd-src-x", "cross", t("studio.src.remove"), () => detach(r), { "data-src-remove": r.id, "aria-label": t("studio.src.remove.aria", { name: r.name }) });
    if (!r.present)
      return h("div", { class: "sd-src is-missing", "data-base": r.id },
        h("div", { class: "sd-src-head" }, h("span", { class: "sd-row-icon", "aria-hidden": "true" }, icon("alert")),
          h("span", { class: "sd-row-text" }, h("span", { class: "sd-row-name", text: r.name }), h("span", { class: "sd-row-desc", text: t("studio.src.missing") })), remove),
        h("p", { class: "sd-hint sd-src-why", text: t("studio.src.missing.why") }));
    const meta = [t(r.docs.length === 1 ? "studio.src.docs.one" : "studio.src.docs", { n: fmt(r.docs.length) }), t("studio.src.passages", { n: fmt(r.passages) }), !own && t("studio.src.shared")].filter(Boolean).join(" · ");
    const shown = own ? r.docs : r.docs.slice(0, 4);
    return h("div", { class: `sd-src${own ? " is-own" : ""}`, "data-base": r.id },
      h("div", { class: "sd-src-head" }, h("span", { class: "sd-row-icon", "aria-hidden": "true" }, icon(own ? "folder" : "read_file")),
        h("span", { class: "sd-row-text" }, h("span", { class: "sd-row-name", text: r.name }), h("span", { class: "sd-row-desc num", text: meta })), remove),
      shown.length > 0 && h("ul", { class: "sd-src-docs", "aria-label": t("studio.src.docs.label", { name: r.name }) },
        shown.map((d) => h("li", { class: "sd-src-doc", "data-doc": d.id },
          h("span", { class: "sd-src-kind", "aria-hidden": "true", text: kindLabel(d.kind) }),
          h("span", { class: "sd-src-name", text: d.name, title: d.name }),
          h("span", { class: "sd-src-size num", text: d.parts ? t(d.kind === "pdf" ? "studio.src.pages" : "studio.src.parts", { n: fmt(d.parts) }) : "" }),
          own && button("btn-quiet btn-icon btn-small sd-src-docx", "cross", t("studio.src.doc.remove", { name: d.name }), () => dropDoc(r, d), { "data-doc-remove": d.id })))),
      r.docs.length > shown.length && h("p", { class: "sd-hint", text: t("studio.src.more", { n: fmt(r.docs.length - shown.length) }) }));
  }

  function paintReport() {
    const rep = run.report;
    if (!rep) return reportBox.replaceChildren();
    const ok = rep.ok ? t(rep.ok === 1 ? "studio.src.report.ok.one" : "studio.src.report.ok", { n: rep.ok, p: fmt(rep.passages) }) : "";
    const bad = rep.bad.length ? t(rep.bad.length === 1 ? "studio.src.report.bad.one" : "studio.src.report.bad", { n: rep.bad.length }) : "";
    // all refused: an error; some read, some refused: the count in ink, the reasons below; all read: done
    const tone = !rep.bad.length ? "is-ok" : rep.ok ? "is-mixed" : "is-bad";
    reportBox.replaceChildren(h("div", { class: `sd-check-line ${tone} sd-src-sum`, role: rep.bad.length ? "alert" : "status" },
      icon(rep.bad.length ? "alert" : "check"), h("span", { text: [ok, bad].filter(Boolean).join(" · ") }),
      button("btn-quiet btn-icon btn-small", "cross", t("studio.src.report.close"), () => ((run.report = null), paintReport(), addBtn.focus()), { id: "sd-src-report-x" })),
    rep.bad.length > 0 && h("ul", { class: "sd-src-bad" }, rep.bad.map((why) => h("li", { text: why }))));
  }

  /** The agent's own base: one made by Studio for it and still on this device. */
  function ownBase(a) {
    return D.cleanSources(a.knowledge).map((r) => bases.find((b) => b.id === r.id)).find((b) => b && ownedBy(b.id) === a.id) || null;
  }

  async function addFiles(files) {
    if (run.busy) return;
    const a = ctx.draft();
    const m = await kb();
    bases = m.deviceBases();
    let base = ownBase(a);
    // refused here before anything is read or made (format, size, same name, room): each one says why
    const room = { docs: [...(base?.docs || [])] };
    const early = [];
    const take = [];
    for (const f of files) {
      const why = K.refuse(room, f);
      if (why) early.push(t(`kb.why.${why}`, { name: f.name, n: K.LIMITS.docs }));
      else (take.push(f), room.docs.push({ name: f.name, chars: 0 }));
    }
    if (!take.length) {
      run.report = { ok: 0, bad: early, passages: 0 };
      return paint();
    }
    if (!base) {
      if (D.cleanSources(a.knowledge).length >= D.LIMITS.sources) return ctx.note(t("studio.src.full", { n: D.LIMITS.sources }), "error");
      base = m.newBase(D.sourcesBaseName(a.name, lang()));
      if (!base) return; // this device holds the most bases: knowledge.js said it
      markOwn(base.id, a.id);
      a.knowledge = [...D.cleanSources(a.knowledge), { id: base.id, name: base.name }];
      ctx.touch();
    }
    run.busy = { i: 0, n: take.length };
    run.report = null;
    el.setAttribute("aria-busy", "true");
    addBtn.classList.add("is-busy");
    paint();
    const got = await ctx.busy(addBtn, () => m.indexFiles(base.id, take, (rep) => {
      live.textContent = t("studio.src.reading", { name: rep.current, i: rep.i, n: rep.n });
    }));
    run.busy = null;
    el.removeAttribute("aria-busy");
    addBtn.classList.remove("is-busy");
    live.textContent = "";
    run.report = { ok: got?.ok || 0, passages: got?.passages || 0, bad: [...early, ...(got?.bad || [])] };
    bases = m.deviceBases();
    paint();
    announce(run.report.bad.length ? t("studio.src.report.bad", { n: run.report.bad.length }) : t("studio.src.report.ok", { n: run.report.ok, p: fmt(run.report.passages) }));
  }

  function detach(r) {
    const a = ctx.draft();
    a.knowledge = D.cleanSources(a.knowledge).filter((x) => x.id !== r.id);
    ctx.touch();
    paint();
    if (r.present) ctx.note(t("studio.src.removed", { name: r.name }), "ok");
    (rows.querySelector("[data-src-remove]") || addBtn).focus({ preventScroll: true });
  }

  async function dropDoc(r, d) {
    await (await kb()).dropDocument(r.id, d.id);
    bases = (await kb()).deviceBases();
    paint();
    announce(t("studio.src.doc.removed", { name: d.name }));
    (rows.querySelector(`[data-base="${r.id}"] [data-doc-remove]`) || rows.querySelector(`[data-base="${r.id}"] [data-src-remove]`) || addBtn).focus({ preventScroll: true });
  }

  async function attachMenu(trigger) {
    const a = ctx.draft();
    bases = (await kb()).deviceBases();
    const taken = new Set(D.cleanSources(a.knowledge).map((r) => r.id));
    const free = bases.filter((b) => !taken.has(b.id) && b.docs.length); // an empty base would answer nothing
    const pick = (b, close) => () => {
      close(false);
      a.knowledge = [...D.cleanSources(a.knowledge), { id: b.id, name: b.name }];
      ctx.touch();
      paint();
      announce(t("studio.src.attached", { name: b.name }));
      (rows.querySelector(`[data-base="${b.id}"] [data-src-remove]`) || attachBtn)?.focus({ preventScroll: true });
    };
    ctx.popover(trigger, (close) => h("div", { class: "sd-src-menu" },
      free.length
        ? free.map((b) => h("button", { class: "sd-pop-item sd-src-opt", type: "button", role: "menuitem", tabindex: "-1", "data-attach-base": b.id, onclick: pick(b, close) },
            icon("read_file"), h("span", { class: "sd-src-opt-name", text: b.name }),
            h("span", { class: "sd-src-opt-meta num", text: t(b.docs.length === 1 ? "studio.src.docs.one" : "studio.src.docs", { n: fmt(b.docs.length) }) })))
        : h("p", { class: "sd-pop-hint", role: "none", text: t("studio.src.attach.none") })), { cls: "sd-pop-src", label: t("studio.src.attach") });
  }

  redraw();
  return { el, redraw, paint };
}
