// Bird AI Studio « Déroulé » editor (docs/STUDIO_WORKFLOWS.md § 4), loaded on demand by studio.js: a list of step
// cards (never a node canvas), inputs at the head, the deliverable at the foot, reorder by drag (pointer and touch)
// and by keyboard (Space, ↑/↓, Space, Escape, announced), Alt+↑/↓ from a card, a ⋯ menu (Duplicate, Up, Down,
// Delete with Undo 5 s), checks on the spot with the server's codes (studio-workflow-data.js), « Décrire le déroulé
// avec Bird » (POST /api/studio/workflow/draft, validated by schema on the server). Also the Tester's launch card.

import { button, h, icon, t, toast, toolLabel } from "./core.js";
import * as W from "./studio-workflow-data.js";
import * as L from "./studio-lib.js";

const styled = new Promise((done) => {
  for (const name of ["./studio-workflow.css", "./workflow-card.css"]) {
    const href = new URL(name, import.meta.url).href;
    if (document.querySelector(`link[href="${href}"]`)) continue;
    document.head.append(Object.assign(document.createElement("link"), { rel: "stylesheet", href }));
  }
  done();
});

const KIND_ICON = { text: "markdown", table: "tools", json: "info", document: "word", deck: "monitor", sheet: "tools", chart: "summarize", email: "mail" };

/** The editor, mounted in ``host``. ``ctx``: {draft: () => agent, tools: () => [agent's tools], hasSources: () =>
 *  bool, changed: () => void (the agent changed), lang: () => "fr"|"en", narrow: () => bool}. Returns {el, paint,
 *  problems: () => [{path, code}], focusFirst}. */
export function mountWorkflow(ctx) {
  const st = { open: null, grab: { grabbed: null, origin: null }, describe: false, busy: false, removed: null };
  const live = h("p", { class: "sr-only", "aria-live": "assertive", id: "sd-wf-live" });
  const body = h("div", { class: "wf-body" });
  const el = h("div", { class: "wf", id: "sd-wf" }, body, live);
  const flow = () => ctx.draft().workflow;
  const notes = () => W.checkWorkflow(flow(), ctx.tools());
  const say = (text) => {
    live.textContent = "";
    requestAnimationFrame(() => (live.textContent = text));
  };
  const set = (next, focusSel = null) => {
    ctx.draft().workflow = next && next.steps.length ? next : null;
    ctx.changed();
    paint();
    if (focusSel) requestAnimationFrame(() => el.querySelector(focusSel)?.focus({ preventScroll: false }));
  };

  function paint() {
    const f = flow();
    const n = notes();
    if (!f) {
      body.replaceChildren(
        h("p", { class: "sd-hint", text: t("studio.wf.hint") }),
        h("div", { class: "wf-start" },
          button("btn-quiet sd-btn", "plus", t("studio.wf.add"), () => set(W.addStep(W.emptyFlow(), ""), ".wf-step:last-child .wf-title")),
          button("btn-quiet sd-btn", "spark", t("studio.wf.describe"), () => ((st.describe = true), paint(), el.querySelector("#sd-wf-say")?.focus()))),
        st.describe ? describeBox() : "");
      return;
    }
    const probs = n.problems;
    body.replaceChildren(
      inputsBlock(f, probs),
      h("ol", { class: "wf-steps", role: "list", "aria-label": t("studio.wf.title") }, ...f.steps.map((s, i) => stepCard(f, s, i, W.stepProblems(probs, i)))),
      h("div", { class: "wf-foot" },
        f.steps.length < W.MAX_STEPS && button("btn-quiet sd-btn", "plus", t("studio.wf.add"), () => set(W.addStep(f, ""), ".wf-step:last-child .wf-title")),
        button("btn-quiet sd-btn", "spark", t("studio.wf.describe"), () => ((st.describe = !st.describe), paint(), el.querySelector("#sd-wf-say")?.focus()))),
      st.describe ? describeBox() : "",
      deliverableBlock(f),
      n.warnings.length ? h("p", { class: "sd-hint wf-warn", text: t("studio.wf.warn.many_checks", { n: n.warnings[0].n }) }) : "",
      n.forced_tools.length ? h("p", { class: "sd-hint", text: t("studio.wf.forced", { list: n.forced_tools.map(toolLabel).join(", ") }) }) : "");
  }

  // ---------------------------------------------------------------- inputs (head)
  function inputsBlock(f, probs) {
    const rows = f.inputs.map((x, i) => {
      const bad = probs.find((p) => p.path.startsWith(`inputs[${i}]`));
      const kind = x.kind === "file" ? (x.multiple ? "files" : "file") : "text";
      return h("li", { class: "wf-input" },
        h("input", { class: "sd-input wf-input-label", type: "text", value: x.label || "", maxlength: String(W.MAX_LABEL), "aria-label": t("studio.wf.input.label"), "aria-invalid": bad ? "true" : "false",
          oninput: (e) => ((x.label = e.target.value), ctx.changed()), onchange: () => paint() }),
        h("select", { class: "sd-input wf-select", "aria-label": `${t("studio.wf.input.label")} : ${x.label}`, onchange: (e) => {
          const v = e.target.value;
          Object.assign(x, v === "text" ? { kind: "text", multiple: undefined } : { kind: "file", multiple: v === "files" });
          if (x.kind === "text") delete x.multiple;
          set(f);
        } }, ...["file", "files", "text"].map((k) => h("option", { value: k, selected: k === kind || null, text: t(`studio.wf.input.${k}`) }))),
        h("button", { class: "sd-chip-x", type: "button", "aria-label": t("studio.wf.input.remove", { name: x.label }), title: t("studio.wf.input.remove", { name: x.label }), onclick: () => {
          const ref = `input:${x.id}`;
          set({ ...f, inputs: f.inputs.filter((y) => y !== x), steps: f.steps.map((s) => ({ ...s, uses: (s.uses || []).filter((u) => u !== ref) })) });
        } }, icon("cross")),
        bad && h("p", { class: "sd-field-msg wf-msg", text: errText(bad.code) }));
    });
    const add = f.inputs.length < W.MAX_INPUTS && h("button", { class: "sd-chip sd-chip-add sd-add", type: "button", onclick: () => {
      let k = 1;
      while (f.inputs.some((x) => x.id === `entree${k}`)) k += 1;
      set({ ...f, inputs: [...f.inputs, { id: `entree${k}`, kind: "file", label: `${t("studio.wf.input.file")} ${k}`, required: true, accept: [], multiple: false }] }, ".wf-input:last-child .wf-input-label");
    } }, icon("plus"), h("span", { text: t("studio.wf.input.add") }));
    return h("div", { class: "wf-inputs" }, h("h4", { class: "wf-sub", text: t("studio.wf.inputs") }),
      f.inputs.length ? h("ul", { class: "wf-input-list", role: "list" }, ...rows) : h("p", { class: "sd-hint", text: t("studio.wf.inputs.none") }), add || "");
  }

  // ---------------------------------------------------------------- one step
  function refLabel(f, ref) {
    if (ref.startsWith("input:")) return f.inputs.find((x) => `input:${x.id}` === ref)?.label || ref.slice(6);
    if (ref === "sources" || ref.startsWith("sources:")) return t("studio.wf.src.sources");
    const k = f.steps.findIndex((s) => `step:${s.id}` === ref.split(".")[0]);
    return k >= 0 ? t("studio.wf.src.step", { n: k + 1 }) : ref;
  }

  function outputLabel(s) {
    const kind = t(`studio.wf.kind.${s.output?.kind || "text"}`);
    if (s.output?.kind === "table") return t("studio.wf.kind.columns", { kind, n: (s.output.columns || []).length });
    if (s.output?.kind === "json") return t("studio.wf.kind.fields", { kind, n: Object.keys(s.output.schema?.properties || {}).length });
    return kind;
  }

  function stepCard(f, s, i, probs) {
    const open = st.open === s.id;
    const grabbed = st.grab.grabbed === i;
    const sumId = `sd-wf-sum-${s.id}`;
    const handle = h("button", { class: "wf-handle", type: "button", "aria-label": t("studio.wf.step.handle", { n: i + 1 }), "aria-pressed": grabbed ? "true" : "false", "aria-describedby": sumId, "data-esc-own": grabbed ? "" : null,
      onkeydown: (e) => onHandleKey(e, i), onpointerdown: (e) => startDrag(e, i) }, h("span", { class: "wf-grip", "aria-hidden": "true" }));
    const summary = h("p", { class: "wf-sum", id: sumId },
      ...(s.uses || []).map((u) => h("span", { class: "wf-chip", text: refLabel(f, u) })),
      h("span", { class: "wf-out" }, icon(KIND_ICON[s.output?.kind] || "markdown"), h("span", { text: outputLabel(s) })),
      s.check?.kind === "human" && h("span", { class: "wf-badge", text: t("studio.wf.badge.check") }),
      s.each && h("span", { class: "wf-badge", text: t("studio.wf.badge.each") }),
      s.when?.ref && h("span", { class: "wf-when", text: `${t("studio.wf.step.when")} : ${W.whenWords(s.when, ctx.lang())}` }));
    const title = h("input", { class: "wf-title", type: "text", value: s.title || "", placeholder: t("studio.wf.step.untitled"), maxlength: String(W.MAX_TITLE),
      "aria-label": `${t("studio.wf.step", { n: i + 1 })} : ${t("studio.wf.step.title")}`, "aria-invalid": probs.some((p) => p.field === "title") ? "true" : "false",
      oninput: (e) => ((s.title = e.target.value), ctx.changed()), onkeydown: (e) => onCardKey(e, i) });
    const menu = h("details", { class: "wf-menu", "data-esc-own": "" },
      h("summary", { class: "btn btn-icon btn-quiet wf-menu-btn", "aria-label": t("studio.wf.step.menu", { n: i + 1 }), title: t("studio.wf.step.menu", { n: i + 1 }) }, icon("more")),
      h("div", { class: "wf-menu-pop", role: "menu" },
        f.steps.length < W.MAX_STEPS && h("button", { type: "button", role: "menuitem", text: t("studio.wf.step.dup"), onclick: () => set(W.duplicateStep(f, i), `.wf-step:nth-child(${i + 2}) .wf-title`) }),
        i > 0 && h("button", { type: "button", role: "menuitem", text: t("studio.wf.step.up"), onclick: () => move(i, i - 1, true) }),
        i < f.steps.length - 1 && h("button", { type: "button", role: "menuitem", text: t("studio.wf.step.down"), onclick: () => move(i, i + 1, true) }),
        h("button", { type: "button", role: "menuitem", class: "wf-danger", text: t("studio.wf.step.remove"), onclick: () => remove(i) })));
    const toggle = h("button", { class: "btn btn-icon btn-quiet wf-open", type: "button", "aria-expanded": open ? "true" : "false", "aria-controls": `sd-wf-body-${s.id}`,
      "aria-label": open ? t("studio.wf.step.close") : t("studio.wf.step.open", { n: i + 1 }), onclick: () => ((st.open = open ? null : s.id), paint(), el.querySelector(`[data-step="${s.id}"] .wf-open`)?.focus()) }, icon("chevron"));
    const msgs = probs.length ? h("ul", { class: "wf-errs", role: "list" }, ...[...new Map(probs.map((p) => [`${p.field}:${p.code}`, p])).values()].map((p) => h("li", { text: errText(p.code) }))) : "";
    return h("li", { class: `wf-step${open ? " is-open" : ""}${grabbed ? " is-grabbed" : ""}${probs.length ? " is-bad" : ""}`, "data-step": s.id, "aria-describedby": sumId },
      h("div", { class: "wf-head" }, handle, h("span", { class: "wf-n num", "aria-hidden": "true", text: String(i + 1) }), title, toggle, menu),
      summary, msgs, open ? stepBody(f, s, i, probs) : "");
  }

  function stepBody(f, s, i, probs) {
    const bad = (field) => (probs.some((p) => p.field === field) ? "true" : "false");
    const tools = [...new Set([...(ctx.tools() || []), ...(ctx.hasSources() ? ["search_knowledge"] : [])])].filter((x) => !Object.values(W.FORCED_TOOL).includes(x));
    const uses = W.useOptions(f, i, ctx.hasSources());
    const kinds = W.OUTPUT_KINDS;
    const instr = h("textarea", { class: "sd-input sd-auto wf-instr", rows: "4", maxlength: String(W.MAX_INSTRUCTION), placeholder: t("studio.wf.step.instruction.ph"), "aria-label": t("studio.wf.step.instruction"),
      "aria-invalid": bad("instruction"), oninput: (e) => ((s.instruction = e.target.value), ctx.changed()) });
    instr.value = s.instruction || "";
    const field = (label, ...kids) => h("div", { class: "wf-field" }, h("span", { class: "wf-label", text: label }), ...kids);
    const sheet = ctx.narrow() ? h("div", { class: "wf-sheet-head" }, button("btn-quiet btn-small", "back", t("studio.wf.step.back"), () => ((st.open = null), paint())),
      h("span", { class: "wf-sheet-title", text: `${t("studio.wf.step", { n: i + 1 })} · ${s.title || t("studio.wf.step.untitled")}` })) : "";
    return h("div", { class: `wf-step-body${ctx.narrow() ? " wf-sheet" : ""}`, id: `sd-wf-body-${s.id}`, role: ctx.narrow() ? "dialog" : null, "aria-label": ctx.narrow() ? t("studio.wf.step", { n: i + 1 }) : null },
      sheet,
      field(t("studio.wf.step.instruction"), instr),
      field(t("studio.wf.step.uses"), h("div", { class: "wf-checks" }, ...uses.map((u) => check(u.kind === "step" ? t("studio.wf.src.step", { n: u.n }) + (u.label ? ` · ${u.label}` : "") : u.kind === "sources" ? t("studio.wf.src.sources") : u.label, (s.uses || []).includes(u.ref),
        (on) => ((s.uses = on ? [...new Set([...(s.uses || []), u.ref])].slice(0, W.MAX_USES) : (s.uses || []).filter((x) => x !== u.ref)), set(f)))))),
      field(t("studio.wf.step.tools"), tools.length ? h("div", { class: "wf-checks" }, ...tools.map((tool) => check(toolLabel(tool), (s.tools || []).includes(tool),
        (on) => ((s.tools = on ? [...new Set([...(s.tools || []), tool])] : (s.tools || []).filter((x) => x !== tool)), set(f))))) : h("p", { class: "sd-hint", text: t("studio.wf.step.tools.none") })),
      field(t("studio.wf.step.output"), h("div", { class: "wf-seg", role: "radiogroup", "aria-label": t("studio.wf.step.output") }, ...kinds.map((k) => h("button", { type: "button", role: "radio", "aria-checked": s.output?.kind === k ? "true" : "false", class: "wf-seg-btn", text: t(`studio.wf.kind.${k}`),
        onclick: () => {
          const prev = s.output || {};
          s.output = k === "table" ? { kind: k, columns: prev.columns || [{ key: "element", label: "Élément", type: "string" }, { key: "detail", label: "Détail", type: "string" }] }
            : k === "json" ? { kind: k, schema: prev.schema || { type: "object", properties: { resume: { type: "string" } }, required: ["resume"] } }
              : k === "chart" ? { kind: k, from: prev.from || `step:${f.steps.slice(0, i).reverse().find((x) => ["table", "json"].includes(x.output?.kind))?.id || ""}` } : { kind: k };
          set(f);
        } }))), outputDetail(f, s, i, bad)),
      field(t("studio.wf.step.each"), h("select", { class: "sd-input wf-select", "aria-label": t("studio.wf.step.each"), "aria-invalid": bad("each"), onchange: (e) => ((s.each = e.target.value || null), set(f)) },
        h("option", { value: "", text: t("studio.wf.step.each.none") }),
        ...f.inputs.filter((x) => x.kind === "file" && x.multiple).map((x) => h("option", { value: `input:${x.id}`, selected: s.each === `input:${x.id}` || null, text: t("studio.wf.step.each.file", { name: x.label }) })),
        ...f.steps.slice(0, i).flatMap((p) => W.listFields(p).map((fl) => h("option", { value: `step:${p.id}.${fl}`, selected: s.each === `step:${p.id}.${fl}` || null, text: t("studio.wf.step.each.item", { name: p.title || p.id }) }))))),
      checkBlock(f, s),
      whenBlock(f, s, i, bad));
  }

  function outputDetail(f, s, i, bad) {
    const out = s.output || {};
    if (out.kind === "table") {
      const cols = out.columns || [];
      return h("div", { class: "wf-cols" }, h("span", { class: "wf-label", text: t("studio.wf.step.columns") }),
        ...cols.map((c, j) => h("div", { class: "wf-col" },
          h("input", { class: "sd-input", type: "text", value: c.label || "", maxlength: "40", "aria-label": `${t("studio.wf.step.column.label")} ${j + 1}`, oninput: (e) => {
            c.label = e.target.value;
            if (!c._keyed) c.key = slug(e.target.value) || c.key;
            ctx.changed();
          }, onchange: () => paint() }),
          h("select", { class: "sd-input wf-select", "aria-label": `${t("studio.wf.step.column.label")} ${j + 1} : type`, onchange: (e) => ((c.type = e.target.value), c.type === "enum" ? (c.values ||= ["oui", "non"]) : delete c.values, set(f)) },
            ...W.COLUMN_TYPES.map((ty) => h("option", { value: ty, selected: (c.type || "string") === ty || null, text: ty }))),
          h("button", { class: "sd-chip-x", type: "button", "aria-label": t("studio.wf.step.column.remove", { name: c.label }), onclick: () => ((out.columns = cols.filter((x) => x !== c)), set(f)) }, icon("cross")))),
        cols.length < 10 && h("button", { class: "sd-chip sd-chip-add sd-add", type: "button", onclick: () => ((out.columns = [...cols, { key: `colonne${cols.length + 1}`, label: `Colonne ${cols.length + 1}`, type: "string" }]), set(f)) }, icon("plus"), h("span", { text: t("studio.wf.step.column.add") })));
    }
    if (out.kind === "json") {
      const props = out.schema?.properties || {};
      return h("div", { class: "wf-cols" }, h("span", { class: "wf-label", text: t("studio.wf.step.fields") }), h("p", { class: "sd-hint", text: t("studio.wf.step.fields.hint") }),
        ...Object.entries(props).map(([k, p]) => h("div", { class: "wf-col" },
          h("input", { class: "sd-input", type: "text", value: k, maxlength: "32", "aria-label": t("studio.wf.step.column.key"), onchange: (e) => {
            const nk = slug(e.target.value);
            if (!nk || nk === k || nk in props) return paint();
            out.schema.properties = Object.fromEntries(Object.entries(props).map(([a, b]) => [a === k ? nk : a, b]));
            out.schema.required = (out.schema.required || []).map((r) => (r === k ? nk : r));
            set(f);
          } }),
          h("select", { class: "sd-input wf-select", "aria-label": `${k} : type`, onchange: (e) => ((props[k] = e.target.value === "array" ? { type: "array", items: { type: "string" } } : { type: e.target.value }), set(f)) },
            ...["string", "integer", "number", "boolean", "array"].map((ty) => h("option", { value: ty, selected: (p.type || "string") === ty || null, text: ty }))),
          h("button", { class: "sd-chip-x", type: "button", "aria-label": t("studio.wf.step.column.remove", { name: k }), onclick: () => {
            delete props[k];
            out.schema.required = (out.schema.required || []).filter((r) => r !== k);
            set(f);
          } }, icon("cross")))),
        h("button", { class: "sd-chip sd-chip-add sd-add", type: "button", onclick: () => {
          let n = Object.keys(props).length + 1;
          while (`champ${n}` in props) n += 1;
          out.schema = { type: "object", ...(out.schema || {}), properties: { ...props, [`champ${n}`]: { type: "string" } } };
          set(f);
        } }, icon("plus"), h("span", { text: t("studio.wf.step.column.add") })));
    }
    if (out.kind === "chart") {
      const srcs = f.steps.slice(0, i).filter((x) => ["table", "json"].includes(x.output?.kind));
      return h("label", { class: "wf-field" }, h("span", { class: "wf-label", text: t("studio.wf.step.chart.from") }),
        h("select", { class: "sd-input wf-select", "aria-invalid": bad("output"), onchange: (e) => ((out.from = e.target.value), set(f)) },
          h("option", { value: "", text: "—" }), ...srcs.map((x) => h("option", { value: `step:${x.id}`, selected: out.from === `step:${x.id}` || null, text: `${t("studio.wf.src.step", { n: f.steps.indexOf(x) + 1 })} · ${x.title}` }))));
    }
    return "";
  }

  function checkBlock(f, s) {
    const forced = (s.tools || []).some((x) => x.startsWith("mcp:"));
    const on = forced || s.check?.kind === "human";
    const ask = on && h("input", { class: "sd-input", type: "text", maxlength: String(W.MAX_ASK), value: s.check?.ask || "", "aria-label": t("studio.wf.step.check.ask"), placeholder: t("studio.wf.step.check.ask"),
      oninput: (e) => ((s.check = { ...(s.check || {}), kind: "human", ask: e.target.value }), ctx.changed()) });
    return h("div", { class: "wf-field" },
      h("label", { class: "wf-switch" }, h("input", { type: "checkbox", role: "switch", checked: on || null, disabled: forced || null, onchange: (e) => ((s.check = e.target.checked ? { kind: "human", ask: s.check?.ask || "" } : { kind: "none" }), set(f)) }),
        h("span", { text: t("studio.wf.step.check") })),
      h("p", { class: "sd-hint", text: forced ? t("studio.wf.step.check.forced") : t("studio.wf.step.check.hint") }), ask || "");
  }

  function whenBlock(f, s, i, bad) {
    const refs = f.steps.slice(0, i).flatMap((p) => W.fields(p).map((fl) => ({ ref: `step:${p.id}.${fl}`, label: `${t("studio.wf.src.step", { n: f.steps.indexOf(p) + 1 })} · ${fl}` })));
    const w = s.when;
    const later = f.steps.slice(i + 1);
    const value = w && !["empty", "not_empty", "any"].includes(w.op) && h("input", { class: "sd-input wf-value", type: "text", value: w.value === true ? "true" : w.value === false ? "false" : w.value ?? "", "aria-label": t("studio.wf.step.when.value"),
      onchange: (e) => ((w.value = parseValue(e.target.value)), set(f)) });
    return h("div", { class: "wf-field" }, h("span", { class: "wf-label", text: t("studio.wf.step.when") }),
      h("div", { class: "wf-when-row" },
        h("select", { class: "sd-input wf-select", "aria-label": t("studio.wf.step.when"), "aria-invalid": bad("when"), onchange: (e) => ((s.when = e.target.value ? { ref: e.target.value, op: w?.op && w.op !== "any" ? w.op : "eq", value: w?.value ?? true, else: w?.else || "skip" } : null), set(f)) },
          h("option", { value: "", text: t("studio.wf.step.when.none") }), ...refs.map((r) => h("option", { value: r.ref, selected: w?.ref === r.ref || null, text: r.label }))),
        w && h("select", { class: "sd-input wf-select wf-op", "aria-label": "op", onchange: (e) => ((w.op = e.target.value), ["empty", "not_empty"].includes(w.op) && delete w.value, set(f)) },
          ...W.OPS.filter((o) => o !== "any").map((o) => h("option", { value: o, selected: w.op === o || null, text: { eq: "=", ne: "≠", in: "∈", gt: ">", gte: "≥", lt: "<", lte: "≤", empty: "∅", not_empty: "≠ ∅" }[o] }))),
        value || "",
        w && h("select", { class: "sd-input wf-select", "aria-label": t("studio.wf.step.when.else"), onchange: (e) => ((w.else = e.target.value), set(f)) },
          h("option", { value: "skip", selected: w.else === "skip" || null, text: `${t("studio.wf.step.when.else")} : ${t("studio.wf.step.when.skip")}` }),
          h("option", { value: "stop", selected: w.else === "stop" || null, text: `${t("studio.wf.step.when.else")} : ${t("studio.wf.step.when.stop")}` }),
          ...later.map((x) => h("option", { value: `goto:${x.id}`, selected: w.else === `goto:${x.id}` || null, text: `${t("studio.wf.step.when.else")} : ${t("studio.wf.step.when.goto", { n: f.steps.indexOf(x) + 1 })}` })))));
  }

  // ---------------------------------------------------------------- deliverable (foot)
  function deliverableBlock(f) {
    const chosen = f.deliverable?.length ? f.deliverable : [f.steps.at(-1).id];
    return h("div", { class: "wf-deliv" }, h("h4", { class: "wf-sub", text: t("studio.wf.deliverable") }), h("p", { class: "sd-hint", text: t("studio.wf.deliverable.hint") }),
      h("div", { class: "wf-checks" }, ...f.steps.map((s, i) => check(`${t("studio.wf.src.step", { n: i + 1 })} · ${s.title || t("studio.wf.step.untitled")} (${t(`studio.wf.kind.${s.output?.kind || "text"}`)})`, chosen.includes(s.id),
        (on) => set({ ...f, deliverable: (on ? [...chosen, s.id] : chosen.filter((d) => d !== s.id)).filter((d, k, a) => a.indexOf(d) === k).slice(0, W.MAX_DELIVERABLE) }), !chosen.includes(s.id) && chosen.length >= W.MAX_DELIVERABLE))));
  }

  // ---------------------------------------------------------------- moving, removing
  function move(from, to, focusMenu = false) {
    const f = flow();
    const next = W.moveStep(f, from, to);
    if (next === f) return;
    const s = f.steps[from];
    set(next);
    say(t("studio.wf.move.to", { name: s.title || s.id, to: Math.max(0, Math.min(f.steps.length - 1, to)) + 1, n: f.steps.length }));
    el.querySelector(`[data-step="${s.id}"] ${focusMenu ? ".wf-menu-btn" : ".wf-handle"}`)?.focus();
  }

  function remove(i) {
    const f = flow();
    const s = f.steps[i];
    const before = JSON.parse(JSON.stringify(f));
    set(W.removeStep(f, i));
    toast(t("studio.wf.step.removed", { name: s.title || t("studio.wf.step.untitled") }), "info", { ms: 5000, action: { label: t("studio.wf.step.undo"), run: () => set(before, `[data-step="${s.id}"] .wf-title`) } });
  }

  function onHandleKey(e, i) {
    const f = flow();
    const r = W.reorderKey(st.grab, e.key, i, f.steps.length);
    if (!r.op && st.grab.grabbed === null) return;
    e.preventDefault();
    e.stopPropagation();
    st.grab = r.st;
    const s = f.steps[r.from ?? i];
    if (r.op === "grab") (paint(), say(t("studio.wf.move.grab", { n: i + 1 })));
    else if (r.op === "move") move(r.from, r.to);
    else if (r.op === "drop") (paint(), say(t("studio.wf.move.drop", { name: f.steps[r.to].title || f.steps[r.to].id, to: r.to + 1, n: f.steps.length })));
    else if (r.op === "cancel") {
      set(W.moveStep(f, r.from, r.to));
      say(t("studio.wf.move.cancel", { name: s.title || s.id, to: r.to + 1 }));
    }
    const id = f.steps[r.from ?? i]?.id;
    el.querySelector(`[data-step="${id}"] .wf-handle`)?.focus(); // at once: the next key lands on the new handle
  }

  function onCardKey(e, i) {
    if (!e.altKey || !["ArrowUp", "ArrowDown"].includes(e.key)) return;
    e.preventDefault();
    const s = flow().steps[i];
    move(i, i + (e.key === "ArrowUp" ? -1 : 1));
    requestAnimationFrame(() => el.querySelector(`[data-step="${s.id}"] .wf-title`)?.focus());
  }

  /** Drag by the handle (mouse, pen, touch): the card follows the pointer, the others make room on drop. */
  function startDrag(e, i) {
    if (e.button !== 0) return;
    const list = el.querySelector(".wf-steps");
    const card = e.currentTarget.closest(".wf-step");
    if (!list || !card) return;
    e.preventDefault();
    card.setPointerCapture?.(e.pointerId);
    const y0 = e.clientY;
    let to = i;
    card.classList.add("wf-dragging");
    const cards = [...list.children];
    const mids = cards.map((c) => c.getBoundingClientRect()).map((r) => r.top + r.height / 2);
    const onMove = (ev) => {
      const dy = ev.clientY - y0;
      card.style.transform = `translateY(${dy}px)`;
      const y = mids[i] + dy;
      to = mids.filter((m, k) => k !== i && m < y).length;
    };
    const onUp = () => {
      card.removeEventListener("pointermove", onMove);
      card.style.transform = "";
      card.classList.remove("wf-dragging");
      if (to !== i) move(i, to);
    };
    card.addEventListener("pointermove", onMove);
    card.addEventListener("pointerup", onUp, { once: true });
    card.addEventListener("pointercancel", onUp, { once: true });
  }

  // ---------------------------------------------------------------- « Décrire le déroulé avec Bird »
  function describeBox() {
    const input = h("textarea", { class: "sd-input sd-auto", id: "sd-wf-say", rows: "3", maxlength: "4000", placeholder: t("studio.wf.describe.ph"), "aria-label": t("studio.wf.describe") });
    const msg = h("p", { class: "sd-field-msg wf-msg", role: "status" });
    const go = button("btn-primary btn-small", "spark", t("studio.wf.describe.go"), async () => {
      const text = input.value.trim();
      if (!text || st.busy) return;
      st.busy = true;
      go.disabled = true;
      msg.textContent = t("studio.wf.describe.busy");
      try {
        const got = await L.draftWorkflow(text, ctx.draft(), ctx.lang());
        if (got.shape === "agent" || !got.workflow) {
          msg.textContent = t("studio.wf.describe.agent");
          return;
        }
        const a = ctx.draft();
        a.tools = [...new Set([...(a.tools || []), ...(got.add_tools || [])])];
        st.describe = false;
        set(got.workflow);
        toast(t("studio.wf.describe.done", { n: got.workflow.steps.length }), "ok");
        el.querySelector(".wf-step .wf-title")?.focus();
      } catch (err) {
        msg.textContent = err?.code === "workflow_unchanged" ? t("studio.wf.describe.same", { ideas: "" }) : err?.code === "draft_flagged" ? String(err.message || t("studio.wf.describe.failed")) : t("studio.wf.describe.failed");
      } finally {
        st.busy = false;
        go.disabled = false;
      }
    });
    input.addEventListener("keydown", (e) => (e.key === "Enter" && (e.metaKey || e.ctrlKey) ? (e.preventDefault(), go.click()) : null));
    return h("div", { class: "wf-describe" }, input, h("div", { class: "wf-describe-row" }, go), msg);
  }

  paint();
  return {
    el,
    paint,
    problems: () => notes().problems,
    focusFirst() {
      const p = notes().problems[0];
      const m = /^steps\[(\d+)\]/.exec(p?.path || "");
      const s = m ? flow()?.steps[Number(m[1])] : null;
      if (s) {
        st.open = s.id;
        paint();
      }
      (el.querySelector("[aria-invalid=true]") || el.querySelector(".wf-step.is-bad .wf-title") || el.querySelector(".wf-title"))?.focus();
    },
  };
}

function check(label, on, onChange, disabled = false) {
  return h("label", { class: "wf-check" }, h("input", { type: "checkbox", checked: on || null, disabled: disabled || null, onchange: (e) => onChange(e.target.checked) }), h("span", { text: label }));
}

export const errText = (code) => {
  const key = `studio.wf.err.${code}`;
  const got = t(key);
  return got === key ? (String(code).startsWith("schema") ? t("studio.wf.err.schema") : t("studio.wf.err.other")) : got;
};

const slug = (s) => String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^[^a-z]+/, "").slice(0, 32).replace(/_+$/, "");

function parseValue(v) {
  const s = String(v).trim();
  if (/^(true|oui|yes)$/i.test(s)) return true;
  if (/^(false|non|no)$/i.test(s)) return false;
  if (s && !Number.isNaN(Number(s.replace(",", ".")))) return Number(s.replace(",", "."));
  return s;
}

// ------------------------------------------------------------------ the Tester's launch card

/** « Lancer le déroulé » above an empty Tester: the agent's inputs (files dropped or text pasted, or a template's
 *  sample), then ``start(workflowField, attachments)``. ``demo``: the template's sample sets [{label, inputs}]. */
export function launchCard(agent, { demo = [], start }) {
  const f = agent.workflow;
  const given = {};
  const files = {};
  const msg = h("p", { class: "sd-field-msg wf-msg", role: "status" });
  const rows = f.inputs.map((x) => {
    if (x.kind === "text") {
      const ta = h("textarea", { class: "sd-input sd-auto", rows: "3", maxlength: "20000", placeholder: t("studio.wf.run.paste", { name: x.label }), "aria-label": x.label, oninput: (e) => (given[x.id] = e.target.value) });
      return h("label", { class: "wf-field" }, h("span", { class: "wf-label", text: x.label }), ta);
    }
    const accept = (x.accept || []).map((e) => `.${e}`).join(",") || null;
    const pick = h("input", { type: "file", multiple: x.multiple || null, accept, "aria-label": t("studio.wf.run.file", { name: x.label }), onchange: async (e) => {
      const list = [...(e.target.files || [])].slice(0, 10);
      msg.textContent = "";
      try {
        files[x.id] = await Promise.all(list.map(readFile));
        given[x.id] = files[x.id].map((a) => a.name);
      } catch {
        delete files[x.id]; // a file over 8 MB: said on the field, never sent half
        delete given[x.id];
        e.target.value = "";
        msg.textContent = t("studio.wf.run.too_large", { name: x.label });
      }
    } });
    return h("label", { class: "wf-field" }, h("span", { class: "wf-label", text: x.label }), pick);
  });
  const go = (inputs, atts) => {
    const missing = f.inputs.filter((x) => x.required !== false && !(Array.isArray(inputs[x.id]) ? inputs[x.id].length : inputs[x.id]));
    if (missing.length) return void (msg.textContent = t("studio.wf.run.missing", { list: missing.map((x) => x.label).join(", ") }));
    start({ start: { inputs } }, atts);
  };
  const s = W.summary(f);
  return h("section", { class: "wf-launch", "aria-labelledby": "sd-wf-launch-title" },
    h("h3", { class: "wf-launch-title", id: "sd-wf-launch-title" }, icon("branch"), h("span", { text: t("studio.wf.run") })),
    h("p", { class: "sd-hint", text: t("studio.wf.run.hint", { n: s.steps }) }),
    ...rows,
    h("div", { class: "wf-launch-row" },
      button("btn-primary btn-small", "play", t("studio.wf.run"), () => go(given, Object.values(files).flat())),
      ...demo.slice(0, 3).map((d) => button("btn-quiet btn-small wf-example", "file", t("studio.wf.run.example", { label: d.label }), () => go(d.inputs, [])))),
    msg);
}

async function readFile(file) {
  if (file.size > 8_000_000) throw new Error("too_large");
  const textual = /\.(txt|md|csv)$/i.test(file.name);
  if (textual) return { name: file.name, content: await file.text(), encoding: "text" };
  const buf = new Uint8Array(await file.arrayBuffer());
  let bin = "";
  for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode(...buf.subarray(i, i + 0x8000));
  return { name: file.name, content: btoa(bin), encoding: "base64" };
}

export { styled };
