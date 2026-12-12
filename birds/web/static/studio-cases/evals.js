// Bird AI Studio « Cas d'usage », the evaluation (docs/STUDIO_WORKFLOWS.md § 11.2-11.3): the set editor (cases,
// criteria and their importance, the code checks said in words, import CSV/Excel), the run (SSE of
// /api/studio/eval/run: every case through the chat's own path, the progress said aloud), and the results: pass rate,
// p50/p95, Wh per run (mean and range), tokens, failed steps, the go/no-go of the note, the comparison with the previous
// run, a table of the cases (cards at 360 px) whose rows open on the output and the evidence of each criterion, the
// thumbs that override the grade (and measure the grader's agreement), CSV export. The outputs are drawn with
// textContent, never as HTML: they are the agent's and may hold anything.

import { button, download, h, icon, state, t } from "../core.js";
import * as L from "../studio-lib.js";
import { agentKnowledge } from "../studio-sources.js";
import * as C from "./cases-data.js";

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const CASES_PER_MISSION = 5;

/** Mount the evaluation in ``box`` for the use case ``uc``. ``deps``: {api, ctx, save, saveRun, paint, locale, errText}.
 *  Returns {refresh}. */
export function mount(box, uc, deps) {
  const { ctx } = deps;
  const st = { run: null, view: null, picked: new Set(), open: new Set(), abort: null, live: null };
  const num = (n, d = 0) => (typeof n === "number" ? n.toLocaleString(deps.locale(), { maximumFractionDigits: d }) : "—");
  const setBox = h("div", { class: "uc-set" });
  const runBox = h("div", { class: "uc-run" });
  const resBox = h("div", { class: "uc-results", id: "uc-results" });
  const live = h("p", { class: "uc-live", role: "status", "aria-live": "polite" });
  box.replaceChildren(h("p", { class: "uc-lead", text: t("case.eval.lead") }), setBox, runBox, live, resBox);

  const agent = () => (uc.agent_id ? L.findAgent(uc.agent_id) : null);
  const cases = () => (uc.evals ||= { cases: [], rubric: { should_share: 0.5 } }).cases;
  const changed = () => deps.save();

  // ---------------------------------------------------------------- the set editor

  function drawSet() {
    const n = cases().length;
    const open = setBox.querySelector("details")?.open ?? n < 1;
    const list = h("ol", { class: "uc-cases" }, ...cases().map(caseEditor));
    const file = h("input", { type: "file", accept: ".csv,.xlsx,text/csv", class: "sr-only", tabindex: "-1", "aria-hidden": "true" });
    file.addEventListener("change", () => importFile(file));
    const add = button("btn-quiet btn-small", "plus", t("case.eval.add"), () => {
      if (cases().length >= 30) return;
      cases().push(C.newEvalCase(uc.evals));
      changed();
      drawSet();
      setBox.querySelector(".uc-case:last-of-type textarea")?.focus();
    }, { id: "uc-eval-add" });
    const imp = button("btn-quiet btn-small", "upload", t("case.eval.import"), () => file.click(), { id: "uc-eval-import" });
    setBox.replaceChildren(h("details", { class: "uc-set-fold", open: open ? true : null },
      h("summary", { class: "uc-set-sum" }, h("span", { text: t("case.eval.set", { n }) }), n < 3 ? h("span", { class: "uc-hint", text: t("case.eval.advise") }) : null),
      list, h("div", { class: "uc-row" }, add, imp, file)));
  }

  function checkWords(chk) {
    if (!chk) return "";
    const what = t(`case.eval.chk.${chk.kind}`, { v: chk.value ?? "" });
    return t("case.eval.check", { what });
  }

  function caseEditor(c, i) {
    const tid = `uc-ec-${c.id}-t`, iid = `uc-ec-${c.id}-i`, pid = `uc-ec-${c.id}-p`;
    const title = h("input", { id: tid, class: "uc-input", type: "text", maxlength: "120", value: c.title || "", placeholder: `${t("case.r.case")} ${i + 1}`, oninput: (e) => ((c.title = e.target.value), (c.source = c.source === "bird" ? "vous" : c.source), changed()) });
    const input = h("textarea", { id: iid, class: "uc-input", rows: "3", maxlength: "4000", oninput: (e) => ((c.input.text = e.target.value), changed(), paintRunnable()) });
    input.value = c.input?.text || "";
    const pick = h("input", { type: "checkbox", id: pid, checked: st.picked.has(c.id) ? true : null, onchange: (e) => (e.target.checked ? st.picked.add(c.id) : st.picked.delete(c.id), drawRun()) });
    const crits = h("ul", { class: "uc-crits" }, ...c.criteria.map((k) => critEditor(c, k)));
    const incomplete = h("span", { class: "uc-hint uc-incomplete", hidden: C.runnable(c) ? true : null, text: t("case.eval.case.incomplete") });
    function paintRunnable() {
      incomplete.hidden = C.runnable(c);
    }
    const files = (c.input?.files || []).length ? h("p", { class: "uc-hint", text: t("case.eval.files", { names: c.input.files.map((f) => f.replace(/^demo:/, "")).join(", ") }) }) : null;
    return h("li", { class: "uc-case", "data-case": c.id },
      h("div", { class: "uc-case-head" },
        h("div", { class: "uc-check" }, pick, h("label", { for: pid, class: "sr-only", text: t("case.eval.select", { name: c.title || c.id }) })),
        h("label", { for: tid, class: "sr-only", text: t("case.eval.case.title") }), title,
        button("btn-quiet btn-icon btn-small", "trash", t("case.eval.case.remove"), () => {
          uc.evals.cases = cases().filter((x) => x.id !== c.id);
          st.picked.delete(c.id);
          changed();
          drawSet();
          drawRun();
        })),
      h("label", { for: iid, class: "uc-flabel", text: t("case.eval.case.input") }), input, files,
      h("p", { class: "uc-flabel", text: t("case.eval.case.criteria") }), crits,
      h("div", { class: "uc-row" },
        c.criteria.length < 10 ? button("btn-quiet btn-small", "plus", t("case.add"), () => {
          c.criteria.push(C.newCriterion(c));
          changed();
          crits.append(critEditor(c, c.criteria.at(-1)));
          crits.lastElementChild?.querySelector("input")?.focus();
          paintRunnable();
        }) : null, incomplete));
  }

  function critEditor(c, k) {
    const id = `uc-ec-${c.id}-${k.id}`;
    const text = h("input", { id, class: "uc-input", type: "text", maxlength: "300", value: k.text || "", placeholder: t("case.eval.crit.text"), oninput: (e) => ((k.text = e.target.value), changed()) });
    const kind = h("select", { class: "uc-input uc-kind", "aria-label": `${t("case.eval.crit.kind")} · ${k.text || k.id}`, onchange: (e) => ((k.kind = e.target.value), changed()) },
      ...["must", "should", "must_not_fail"].map((v) => h("option", { value: v, text: t(`case.eval.kind.${v}`), selected: k.kind === v ? true : null })));
    const li = h("li", { class: "uc-crit" },
      h("label", { for: id, class: "sr-only", text: t("case.eval.crit.text") }), text, kind,
      button("btn-quiet btn-icon btn-small", "cross", t("case.remove"), () => {
        c.criteria = c.criteria.filter((x) => x.id !== k.id);
        changed();
        li.remove();
      }),
      k.check ? h("p", { class: "uc-hint uc-code", text: checkWords(k.check) }) : null);
    return li;
  }

  async function importFile(input) {
    const f = input.files?.[0];
    input.value = "";
    if (!f || f.size > 400_000) return ctx.note(t("case.eval.import.bad"), "error");
    const bytes = new Uint8Array(await f.arrayBuffer());
    let bin = "";
    for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    try {
      const got = await deps.api("/api/studio/eval/import", { method: "POST", body: { name: f.name.slice(0, 160), data: btoa(bin) } });
      const room = 30 - cases().length;
      const ids = new Set(cases().map((x) => x.id));
      let n = 1;
      for (const c of got.cases.slice(0, room)) {
        while (ids.has(`c${n}`)) n++;
        ids.add(`c${n}`);
        cases().push({ ...c, id: `c${n}`, source: "import" });
      }
      changed();
      drawSet();
      ctx.note(t("case.eval.import.done", { n: Math.min(got.cases.length, room) }), "ok");
    } catch (e) {
      ctx.note(e.code === "import_invalid" ? t("case.eval.import.bad") : deps.errText(e), "error");
    }
  }

  // ---------------------------------------------------------------- the run

  function drawRun() {
    const a = agent();
    const ready = cases().filter(C.runnable);
    const chosen = st.picked.size ? ready.filter((c) => st.picked.has(c.id)) : ready;
    const go = button("btn-primary", "play", st.picked.size ? t("case.eval.run.some", { n: chosen.length }) : t("case.eval.run"), (e) => run(e.currentTarget, chosen), { id: "uc-eval-run", "aria-disabled": !a || !chosen.length ? "true" : null });
    const stop = st.abort ? button("btn-quiet", "stop", t("case.eval.stop"), () => st.abort?.abort(), { id: "uc-eval-stop" }) : null;
    runBox.replaceChildren(h("div", { class: "uc-row" }, go, stop,
      h("span", { class: "uc-hint", text: !a ? t("case.eval.need_agent") : !chosen.length ? t("case.eval.empty") : t("case.eval.quota", { n: Math.ceil(chosen.length / CASES_PER_MISSION) }) })));
  }

  async function run(btn, chosen) {
    const a = agent();
    if (!a) return ctx.note(t("case.eval.need_agent"), "error");
    if (!chosen.length) return ctx.note(t("case.eval.empty"), "error");
    const knowledge = {};
    for (const c of chosen) {
      const k = await agentKnowledge(a, c.input.text || c.title).catch(() => null);
      if (k) knowledge[c.id] = k;
    }
    st.abort = new AbortController();
    st.view = { run_id: null, agent_id: a.id, agent_version: a.version || 0, label: `v${a.version || 1}`, at: Date.now() / 1000, status: Object.fromEntries(chosen.map((c) => [c.id, "pending"])), results: [], outputs: {}, metrics: null, grades: {}, n: chosen.length, live: true };
    drawRun();
    drawResults();
    await ctx.busy(btn, async () => {
      let res;
      try {
        res = await fetch("/api/studio/eval/run", { method: "POST", signal: st.abort.signal, headers: { ...L.hooks.headers(), "Content-Type": "application/json" },
          body: JSON.stringify({ evals: { cases: chosen, rubric: uc.evals.rubric }, studio: L.payload(a), case_id: uc.id, knowledge, lang: lang(), label: st.view.label }) });
        if (!res.ok) {
          let code = `http_${res.status}`;
          try {
            code = (await res.json())?.detail?.code || code;
          } catch {
            /* empty */
          }
          throw Object.assign(new Error(code), { code: res.status === 429 && code.startsWith("http") ? "rate_limited" : code });
        }
        const reader = res.body.getReader();
        const dec = new TextDecoder();
        let buf = "";
        for (;;) {
          const { value, done } = await reader.read();
          if (done) break;
          const got = C.readSSE(buf + dec.decode(value, { stream: true }));
          buf = got.rest;
          for (const ev of got.events) onEvent(ev);
        }
      } catch (e) {
        if (e?.name !== "AbortError") ctx.note(deps.errText(e), "error");
      } finally {
        st.abort = null;
        if (st.view?.live) finish();
        drawRun();
      }
    });
  }

  function onEvent(ev) {
    const v = st.view;
    if (!v) return;
    if (ev.type === "eval_start") v.run_id = ev.run;
    else if (ev.type === "eval_case") {
      v.status[ev.id] = ev.status === "running" ? "running" : ev.result?.status || "fail";
      if (ev.status === "done" && ev.result) {
        v.results = [...v.results.filter((r) => r.id !== ev.id), ev.result];
        v.grades[ev.id] = { status: ev.result.status, criteria: ev.result.criteria, thumbs: { case: null, criteria: {} }, seconds: ev.result.seconds, wh: ev.result.wh };
        if (ev.output) v.outputs[ev.id] = ev.output;
      }
    } else if (ev.type === "eval_done") {
      v.metrics = ev.metrics;
      v.results = ev.results;
    }
    const done = Object.values(v.status).filter((s) => !["pending", "running"].includes(s)).length;
    live.textContent = t("case.eval.running", { done, n: v.n });
    drawResults();
  }

  async function finish() {
    const v = st.view;
    v.live = false;
    if (!v.results.length) return drawResults();
    v.metrics ||= C.metrics(v.results);
    v.run_id ||= `r-${Math.random().toString(36).slice(2, 14).padEnd(10, "0")}`;
    const rate = v.metrics.pass_rate === null ? t("case.r.rate.none") : `${num(v.metrics.pass_rate, 1)} %`;
    live.textContent = t("case.eval.done", { rate });
    const { live: _l, status: _s, n: _n, ...run } = v;
    void _l, void _s, void _n;
    st.run = run;
    await deps.saveRun(uc, run);
    st.view = null;
    deps.paint();
    drawResults();
  }

  // ---------------------------------------------------------------- the results

  function shown() {
    return st.view || st.run || C.lastRun(uc);
  }

  /** A thumb on a criterion or a case: the verdict and the figures recomputed (the page's mirror), the run saved. */
  function thumb(cid, kid, value) {
    const r = shown();
    if (!r || r === st.view) return;
    const g = (r.grades[cid] ||= { status: "unverified", criteria: {}, thumbs: { case: null, criteria: {} } });
    g.thumbs ||= { case: null, criteria: {} };
    if (kid) g.thumbs.criteria[kid] = g.thumbs.criteria[kid] === value ? undefined : value;
    else g.thumbs.case = g.thumbs.case === value ? null : value;
    const def = uc.evals.cases.find((c) => c.id === cid);
    if (def) {
      const raw = Object.fromEntries(Object.entries(g.criteria).map(([k, x]) => [k, x.by === "human" && x.auto ? { ...x, status: x.auto, by: "model" } : x]));
      g.criteria = raw;
      const v = C.verdict(def, raw, uc.evals.rubric, g.thumbs);
      g.status = v.status;
      g.final = v.criteria;
    }
    const results = Object.entries(r.grades).map(([id, x]) => ({ ...(r.results?.find((y) => y.id === id) || {}), id, status: x.status, criteria: x.final || x.criteria, seconds: x.seconds, wh: x.wh }));
    const m = C.metrics(results);
    r.metrics = { ...r.metrics, ...m, tokens: r.metrics?.tokens || m.tokens, failed_steps: r.metrics?.failed_steps ?? m.failed_steps, ...(r.metrics?.tokens_per_run ? { tokens_per_run: r.metrics.tokens_per_run } : {}) };
    deps.saveRun(uc, r).then(() => (uc.runs = [r, ...uc.runs.filter((x) => x.run_id !== r.run_id)]));
    deps.paint();
    drawResults();
  }

  function drawResults() {
    const r = shown();
    if (!r) return resBox.replaceChildren();
    const m = r.metrics;
    const prev = (uc.runs || []).find((x) => x.run_id !== r.run_id && x.at < (r.at || Infinity));
    const cmp = m && prev ? C.compare(prev.metrics, m) : null;
    const a = agent();
    const tile = (label, value, sub = null) => h("div", { class: "uc-kpi" }, h("p", { class: "uc-kpi-l", text: label }), h("p", { class: "uc-kpi-v num", text: value }), sub ? h("p", { class: "uc-kpi-s", text: sub }) : null);
    const kpis = m ? h("div", { class: "uc-kpis" },
      tile(t("case.r.rate"), m.pass_rate === null ? t("case.r.rate.none") : `${num(m.pass_rate, 1)} %`, [t("case.r.passed", { passed: m.passed, n: m.cases }), m.unverified ? t("case.r.unverified", { n: m.unverified }) : ""].filter(Boolean).join(" · ")),
      tile(t("case.r.p50"), m.latency_p50 === null ? "—" : `${num(m.latency_p50, 1)} s`, m.latency_p95 === null ? null : `${t("case.r.p95")} : ${num(m.latency_p95, 1)} s`),
      tile(t("case.r.wh"), m.wh ? `${num(m.wh.mean, 3)} Wh` : "—", m.wh ? t("case.r.wh.range", { lo: num(m.wh.low, 3), hi: num(m.wh.high, 3) }) : null),
      tile(t("case.r.tokens"), m.tokens ? num(m.tokens.in + m.tokens.out) : "—", m.tokens ? t("case.r.tokens.v", { i: num(m.tokens.in), o: num(m.tokens.out) }) : null),
      tile(t("case.r.failed_steps"), num(m.failed_steps || 0))) : null;
    const agree = m ? h("p", { class: "uc-hint", text: m.agreement?.n ? t("case.r.agree", { rate: num(m.agreement.rate, 1), n: m.agreement.n }) : t("case.r.agree.none") }) : null;
    const cmpLine = cmp ? h("p", { class: `uc-cmp ${cmp.pass_rate > 0 ? "is-up" : cmp.pass_rate < 0 ? "is-down" : ""}`, text: t("case.r.compare", { d: `${cmp.pass_rate > 0 ? "+" : ""}${num(cmp.pass_rate, 1)}` }) }) : null;
    const gng = uc.cadrage.go_no_go.length && m ? h("div", { class: "uc-gng" }, h("h4", { class: "uc-sub", text: t("case.r.gonogo") }),
      h("ul", { class: "uc-gng-list" }, ...uc.cadrage.go_no_go.map((x) => {
        const s = C.criterionStatus(x, m, a?.workflow || null);
        return h("li", { class: `is-${s || "open"}` }, icon(s === "met" ? "check" : s === "unmet" ? "cross" : "minus"),
          h("span", { text: x.critere }), h("span", { class: "uc-pill", text: t(s === "met" ? "case.r.met" : s === "unmet" ? "case.r.unmet" : "case.r.open") }));
      }))) : null;
    const ids = st.view ? Object.keys(st.view.status) : Object.keys(r.grades || {});
    const head = h("div", { class: "uc-res-head", "aria-hidden": "true" }, ...["case", "status", "criteria", "time"].map((k) => h("span", { text: t(`case.r.${k}`) })));
    const rowsEl = h("ul", { class: "uc-res-rows" }, ...ids.map((cid) => resultRow(r, cid)));
    const csv = !st.view ? button("btn-quiet btn-small", "download", t("case.r.csv"), (e) => exportCsv(e.currentTarget, r), { id: "uc-eval-csv" }) : null;
    const runs = (uc.runs || []).filter((x) => x.metrics);
    const hist = runs.length > 1 && !st.view ? h("div", { class: "uc-field uc-hist" }, h("label", { for: "uc-hist", class: "uc-flabel", text: t("case.r.history") }),
      h("select", { id: "uc-hist", class: "uc-input", onchange: (e) => ((st.run = runs.find((x) => x.run_id === e.target.value) || null), drawResults(), resBox.querySelector("#uc-hist")?.focus()) },
        ...runs.map((x) => h("option", { value: x.run_id, selected: x.run_id === r.run_id ? true : null, text: t("case.r.run.label", { date: new Date((x.at || 0) * 1000).toLocaleString(deps.locale(), { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }), rate: x.metrics.pass_rate === null ? t("case.r.rate.none") : `${num(x.metrics.pass_rate, 1)} %` }) })))) : null;
    resBox.replaceChildren(h("h3", { class: "uc-sub", text: t("case.r.title") }), hist, kpis, cmpLine, agree, gng, h("div", { class: "uc-res" }, head, rowsEl), h("div", { class: "uc-row" }, csv));
  }

  function pill(status) {
    return h("span", { class: `uc-pill is-${status}` }, icon(status === "pass" ? "check" : status === "fail" ? "cross" : status === "running" ? "more" : "minus"), h("span", { text: t(`case.r.st.${status}`) }));
  }

  function resultRow(r, cid) {
    const def = uc.evals.cases.find((c) => c.id === cid);
    const live = st.view?.status?.[cid];
    const g = r.grades?.[cid];
    const status = live && ["pending", "running"].includes(live) ? live : g?.status || live || "unverified";
    const crit = g ? (g.final || C.verdict(def || { criteria: [] }, g.criteria, uc.evals.rubric, g.thumbs).criteria) : {};
    const pills = h("span", { class: "uc-dots" }, ...Object.entries(crit).map(([k, x]) => h("span", { class: `uc-dot is-${x.status}`, title: `${k} · ${t(`case.r.st.${x.status}`)}` }, h("span", { class: "sr-only", text: `${k} ${t(`case.r.st.${x.status}`)}` }))));
    const secs = typeof g?.seconds === "number" ? `${num(g.seconds, 1)} s${typeof g.wh === "number" ? ` · ${num(g.wh, 3)} Wh` : ""}` : "";
    const det = h("details", { class: "uc-res-row", open: st.open.has(cid) ? true : null, ontoggle: (e) => (e.target.open ? st.open.add(cid) : st.open.delete(cid)) },
      h("summary", { class: "uc-res-sum" },
        h("span", { class: "uc-res-name", text: def?.title || cid }), pill(status), pills, h("span", { class: "uc-res-time num", text: secs })),
      g && !st.view ? detail(r, cid, def, g, crit) : null);
    return h("li", {}, det);
  }

  function detail(r, cid, def, g, crit) {
    const out = r.outputs?.[cid];
    const text = out ? [out.answer, ...Object.entries(out.outputs || {}).map(([k, v]) => `— ${k}\n${typeof v === "string" ? v : JSON.stringify(v, null, 2)}`)].filter(Boolean).join("\n\n") : "";
    const thumbs = (kid, cur) => h("span", { class: "uc-thumbs", role: "group" },
      h("button", { class: `btn btn-quiet btn-icon btn-small${cur === "up" ? " is-on" : ""}`, type: "button", "aria-pressed": String(cur === "up"), "aria-label": t("case.r.up"), title: t("case.r.up"), onclick: () => thumb(cid, kid, "up") }, icon("up")),
      h("button", { class: `btn btn-quiet btn-icon btn-small${cur === "down" ? " is-on" : ""}`, type: "button", "aria-pressed": String(cur === "down"), "aria-label": t("case.r.down"), title: t("case.r.down"), onclick: () => thumb(cid, kid, "down") }, icon("thumbdown")));
    return h("div", { class: "uc-res-detail" },
      h("ul", { class: "uc-res-crits" }, ...(def?.criteria || []).map((k) => {
        const x = crit[k.id] || { status: "unverified", by: "none" };
        return h("li", { class: "uc-res-crit" },
          pill(x.status),
          h("div", { class: "uc-res-ctext" }, h("p", { text: k.text }),
            h("p", { class: "uc-hint", text: [t(`case.r.by.${x.by || "none"}`), t(`case.eval.kind.${k.kind}`)].join(" · ") }),
            x.evidence ? h("blockquote", { class: "uc-evidence", text: t("case.r.evidence", { q: String(x.evidence).slice(0, 200) }) }) : null),
          thumbs(k.id, g.thumbs?.criteria?.[k.id]));
      })),
      h("div", { class: "uc-row" }, h("span", { class: "uc-hint", text: t("case.r.case") }), thumbs(null, g.thumbs?.case)),
      h("details", { class: "uc-output" }, h("summary", { text: t("case.r.output") }), text ? h("pre", { class: "uc-out", text: text.slice(0, 20_000) }) : h("p", { class: "uc-hint", text: t("case.r.output.none") })));
  }

  async function exportCsv(btn, r) {
    const results = Object.entries(r.grades || {}).map(([id, g]) => ({ id, status: g.status, criteria: g.final || g.criteria, seconds: g.seconds, wh: g.wh }));
    await ctx.busy(btn, async () => {
      try {
        const res = await fetch("/api/studio/eval/csv", { method: "POST", headers: { ...L.hooks.headers(), "Content-Type": "application/json" }, body: JSON.stringify({ evals: uc.evals, results, lang: lang() }) });
        if (!res.ok) throw Object.assign(new Error("csv"), { code: `http_${res.status}` });
        download(`${(uc.name || "evaluation").slice(0, 60)}.csv`, "text/csv;charset=utf-8", await res.blob());
      } catch (e) {
        ctx.note(deps.errText(e), "error");
      }
    });
  }

  function refresh() {
    drawSet();
    drawRun();
    drawResults();
  }
  refresh();
  return { refresh };
}
