// Bird AI Studio « Déroulé » (docs/STUDIO_WORKFLOWS.md § 2, § 4): the page's pure side, no DOM. The checks mirror
// birds/web/studio/workflow.clean_workflow (same problem codes, same paths) so the editor flags a mistake at once;
// the server stays the judge (POST /api/studio/workflow/check, the save). Also: step operations that keep ids stable
// (references never silently retarget), the keyboard reorder state machine, words for conditions.
// Tests: tests/js/studio-workflow.test.mjs (shared fixtures tests/data/studio_workflows/cases.json).

export const MAX_STEPS = 8;
export const MAX_INPUTS = 4;
export const MAX_USES = 4;
export const MAX_DELIVERABLE = 3;
export const HUMAN_ADVISED = 2;
export const MAX_TITLE = 60;
export const MAX_INSTRUCTION = 2000;
export const MAX_LABEL = 80;
export const MAX_ASK = 200;
export const MAX_ENUM = 12;
export const OUTPUT_KINDS = ["text", "table", "json", "document", "deck", "sheet", "chart", "email"];
export const FORCED_TOOL = { document: "make_document", deck: "make_slides", sheet: "make_sheet", chart: "make_chart", email: "draft_email" };
export const NEVER = ["run_python", "file_job"];
export const INPUT_KINDS = ["file", "text"];
export const FILE_TYPES = ["pdf", "docx", "xlsx", "csv", "txt", "md", "pptx", "odt"];
export const COLUMN_TYPES = ["string", "integer", "number", "boolean", "enum"];
export const OPS = ["eq", "ne", "in", "gt", "gte", "lt", "lte", "empty", "not_empty", "any"];
export const STEP_ID = /^s[1-9][0-9]?$/;
export const INPUT_ID = /^[a-z][a-z0-9_]{0,23}$/;
export const KEY = /^[a-z][a-z0-9_]{0,31}$/;
const BASE_ID = /^[A-Za-z0-9_-]{1,40}$/;
const MCP_TOOL = /^mcp:([A-Za-z0-9_-]{6,64}):(.{1,128})$/;
const TEMPLATE = /<\|[^|<>\n]{1,40}\|>|<\/?(?:tool_call|tool_response|think)>/i;
// eslint-disable-next-line no-control-regex
const CONTROL = /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/;

const isObj = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const refStep = (ref) => (/^step:(s[1-9][0-9]?)(?:\.[a-z][a-z0-9_]{0,31})?$/.exec(ref || "") || [])[1] || null;

function text(probs, v, limit, path, { required = false, multiline = false } = {}) {
  if (v === null || v === undefined) v = "";
  if (typeof v !== "string") return probs.push({ path, code: "type" }), "";
  v = v.normalize("NFC").trim();
  if (!multiline) v = v.split(/\s+/).filter(Boolean).join(" ");
  if (CONTROL.test(v)) return probs.push({ path, code: "control" }), "";
  if (TEMPLATE.test(v)) return probs.push({ path, code: "template" }), "";
  if (required && !v) return probs.push({ path, code: "required" }), "";
  if (v.length > limit) return probs.push({ path, code: "too_long" }), "";
  return v;
}

function list(raw, path, probs, most, least = 0) {
  if (raw === null || raw === undefined) raw = [];
  if (!Array.isArray(raw)) return probs.push({ path, code: "type" }), [];
  if (raw.length > most) probs.push({ path, code: "too_many" }), (raw = raw.slice(0, most));
  if (raw.length < least) probs.push({ path, code: "too_few" });
  return raw;
}

/** The list fields of a step's output a later « each » or « any » may walk. */
export function listFields(step) {
  const out = step?.output || {};
  if (out.kind === "table") return ["rows"];
  if (out.kind === "json" && step.each) return ["items"];
  if (out.kind === "json" && isObj(out.schema?.properties)) return Object.entries(out.schema.properties).filter(([, v]) => v?.type === "array").map(([k]) => k);
  return [];
}

/** The fields a condition may test. */
export function fields(step) {
  const out = step?.output || {};
  if (out.kind === "table") return ["rows"];
  if (out.kind === "json" && step.each) return ["items"];
  if (out.kind === "json" && isObj(out.schema?.properties)) return Object.keys(out.schema.properties);
  return [];
}

/** The page's check of a workflow: {problems: [{path, code}], warnings, forced_tools, forced_checks}. Same codes as
 *  the server for the structure; a JSON output's schema is the server's to judge (the check route). */
export function checkWorkflow(raw, tools = [], mcpTools = []) {
  const notes = { problems: [], warnings: [], forced_tools: [], forced_checks: [] };
  if (raw === null || raw === undefined) return notes;
  const probs = notes.problems;
  if (!isObj(raw)) return probs.push({ path: "", code: "type" }), notes;
  const inputs = {};
  list(raw.inputs, "inputs", probs, MAX_INPUTS).forEach((item, i) => {
    const p = `inputs[${i}]`;
    if (!isObj(item)) return probs.push({ path: p, code: "type" });
    if (typeof item.id !== "string" || !INPUT_ID.test(item.id) || item.id in inputs)
      return probs.push({ path: `${p}.id`, code: item.id in inputs ? "duplicate" : "bad_id" });
    if (!INPUT_KINDS.includes(item.kind)) return probs.push({ path: `${p}.kind`, code: "bad_kind" });
    text(probs, item.label, MAX_LABEL, `${p}.label`, { required: true });
    inputs[item.id] = item;
  });
  const stepsRaw = list(raw.steps, "steps", probs, MAX_STEPS, 1);
  const ids = stepsRaw.map((s) => (isObj(s) ? s.id : null));
  const known = new Set([...tools, ...mcpTools, "search_knowledge"]);
  const earlier = {};
  let humans = 0;
  stepsRaw.forEach((s, i) => {
    const p = `steps[${i}]`;
    if (!isObj(s)) return probs.push({ path: p, code: "type" });
    if (typeof s.id !== "string" || !STEP_ID.test(s.id) || s.id in earlier)
      return probs.push({ path: `${p}.id`, code: s.id in earlier ? "duplicate" : "bad_id" });
    const later = ids.slice(i + 1).filter((x) => typeof x === "string");
    text(probs, s.title, MAX_TITLE, `${p}.title`, { required: true });
    text(probs, s.instruction, MAX_INSTRUCTION, `${p}.instruction`, { required: true, multiline: true });
    const uses = [];
    list(s.uses, `${p}.uses`, probs, MAX_USES).forEach((u, j) => {
      const q = `${p}.uses[${j}]`;
      if (typeof u !== "string") probs.push({ path: q, code: "type" });
      else if (u.startsWith("input:") && u.slice(6) in inputs) uses.push(u);
      else if (u === "sources" || (u.startsWith("sources:") && BASE_ID.test(u.slice(8)))) uses.push(u);
      else if (u.startsWith("step:") && u.slice(5) in earlier) uses.push(u);
      else if (u.startsWith("step:") && later.includes(u.slice(5))) probs.push({ path: q, code: "ref_forward", step: u.slice(5) });
      else probs.push({ path: q, code: "bad_ref" });
    });
    const out = isObj(s.output) ? s.output : {};
    let kind = OUTPUT_KINDS.includes(out.kind) ? out.kind : null;
    if (!kind) probs.push({ path: `${p}.output.kind`, code: "bad_kind" }), (kind = "text");
    if (kind === "table") {
      const seen = new Set();
      list(out.columns, `${p}.output.columns`, probs, 10, 2).forEach((c, j) => {
        const q = `${p}.output.columns[${j}]`;
        if (!isObj(c) || typeof c.key !== "string" || !KEY.test(c.key) || seen.has(c.key)) return probs.push({ path: `${q}.key`, code: "bad_key" });
        seen.add(c.key);
        text(probs, c.label || c.key, 40, `${q}.label`, { required: true });
        if (c.type === "enum" && !(Array.isArray(c.values) && c.values.length >= 1 && c.values.length <= MAX_ENUM && c.values.every((v) => typeof v === "string" && v.trim() && v.trim().length <= 40)))
          probs.push({ path: `${q}.values`, code: "bad_enum" });
      });
    } else if (kind === "json") {
      const sch = out.schema;
      if (!isObj(sch) || sch.type !== "object" || !isObj(sch.properties) || !Object.keys(sch.properties).length) probs.push({ path: `${p}.output.schema`, code: "schema_root" });
    } else if (kind === "chart") {
      const from = refStep(typeof out.from === "string" ? out.from : "");
      if (!from || !(from in earlier) || !["table", "json"].includes(earlier[from].output?.kind)) probs.push({ path: `${p}.output.from`, code: "chart_source" });
    }
    const stTools = [];
    list(s.tools, `${p}.tools`, probs, 8).forEach((tool) => {
      if (typeof tool !== "string" || NEVER.includes(tool)) probs.push({ path: `${p}.tools`, code: "bad_tool" });
      else if (known.has(tool) || Object.values(FORCED_TOOL).includes(tool)) stTools.push(tool);
      else probs.push({ path: `${p}.tools`, code: "tool_not_in_agent", tool: tool.slice(0, 80) });
    });
    const forced = FORCED_TOOL[kind];
    if (forced && !stTools.includes(forced)) stTools.push(forced);
    for (const tool of stTools) if (Object.values(FORCED_TOOL).includes(tool) && !tools.includes(tool) && !notes.forced_tools.includes(tool)) notes.forced_tools.push(tool);
    if (s.each !== null && s.each !== undefined) {
      let ok = false;
      if (typeof s.each === "string" && s.each.startsWith("input:")) {
        const inp = inputs[s.each.slice(6)];
        ok = !!inp && inp.kind === "file" && inp.multiple === true;
      } else if (typeof s.each === "string" && s.each.startsWith("step:") && s.each.includes(".")) {
        const sid = refStep(s.each);
        ok = !!sid && sid in earlier && listFields(earlier[sid]).includes(s.each.split(".")[1]);
      }
      if (!ok) probs.push({ path: `${p}.each`, code: "bad_each" });
    }
    const chk = isObj(s.check) ? s.check : {};
    let human = chk.kind === "human";
    const writes = stTools.some((tool) => MCP_TOOL.test(tool));
    if (writes && !human) (human = true), notes.forced_checks.push(s.id);
    if (human) text(probs, chk.ask, MAX_ASK, `${p}.check.ask`);
    humans += human ? 1 : 0;
    if (s.when !== null && s.when !== undefined) checkWhen(s.when, `${p}.when`, earlier, later, probs);
    earlier[s.id] = { ...s, output: { ...out, kind } };
  });
  const deliverable = [];
  list(raw.deliverable, "deliverable", probs, MAX_DELIVERABLE).forEach((d, j) => {
    if (typeof d === "string" && d in earlier && !deliverable.includes(d)) deliverable.push(d);
    else probs.push({ path: `deliverable[${j}]`, code: "bad_ref" });
  });
  if (humans > HUMAN_ADVISED) notes.warnings.push({ path: "steps", code: "many_checks", n: humans });
  return notes;
}

function checkWhen(raw, p, earlier, later, probs) {
  if (!isObj(raw)) return probs.push({ path: p, code: "type" });
  const sid = typeof raw.ref === "string" ? refStep(raw.ref) : null;
  if (!sid || !(sid in earlier)) return probs.push({ path: `${p}.ref`, code: sid ? "ref_forward" : "bad_ref" });
  const field = raw.ref.includes(".") ? raw.ref.split(".")[1] : null;
  if (!field || !fields(earlier[sid]).includes(field)) return probs.push({ path: `${p}.ref`, code: "unknown_field" });
  if (!OPS.includes(raw.op)) return probs.push({ path: `${p}.op`, code: "bad_op" });
  if (raw.op === "any") {
    const sub = raw.value;
    if (!listFields(earlier[sid]).includes(field) || !isObj(sub) || !OPS.slice(0, 7).includes(sub.op) || typeof sub.field !== "string" || !KEY.test(sub.field))
      return probs.push({ path: `${p}.value`, code: "bad_any" });
  }
  const other = raw.else || "skip";
  if (other === "skip" || other === "stop") return;
  if (typeof other === "string" && other.startsWith("goto:") && later.includes(other.slice(5))) return;
  probs.push({ path: `${p}.else`, code: typeof other === "string" && other.startsWith("goto:") ? "goto_backward" : "bad_else" });
}

/** The problems of one step (index ``i``), for its card: [{field, code}] with ``field`` the path after the step. */
export function stepProblems(problems, i) {
  const head = `steps[${i}]`;
  return problems.filter((x) => x.path === head || x.path.startsWith(`${head}.`)).map((x) => ({ ...x, field: x.path.slice(head.length + 1).replace(/\[\d+\].*$/, "") || "step" }));
}

// ------------------------------------------------------------------ operations (immutable, ids stable)

/** The workflow as an agent keeps it (cleanAgent): a plain copy, or null. The server cleans it for real. */
export function copyFlow(raw) {
  if (!isObj(raw) || !Array.isArray(raw.steps) || !raw.steps.length) return null;
  try {
    const c = JSON.parse(JSON.stringify(raw));
    return { inputs: Array.isArray(c.inputs) ? c.inputs.slice(0, MAX_INPUTS) : [], steps: c.steps.slice(0, MAX_STEPS), deliverable: Array.isArray(c.deliverable) ? c.deliverable.slice(0, MAX_DELIVERABLE) : [] };
  } catch {
    return null;
  }
}

export const emptyFlow = () => ({ inputs: [], steps: [], deliverable: [] });

/** The first free step id (s1…s99): ids never change once given, so a reference keeps its step. */
export function nextId(flow) {
  const used = new Set((flow?.steps || []).map((s) => s.id));
  for (let i = 1; i < 100; i++) if (!used.has(`s${i}`)) return `s${i}`;
  return null;
}

export function newStep(flow, title = "") {
  const prev = flow?.steps?.at(-1);
  return { id: nextId(flow), title, instruction: "", uses: prev ? [`step:${prev.id}`] : (flow?.inputs || []).slice(0, 1).map((x) => `input:${x.id}`), tools: [], each: null, output: { kind: "text" }, check: { kind: "none" }, when: null };
}

export function addStep(flow, title = "") {
  const f = flow || emptyFlow();
  if (f.steps.length >= MAX_STEPS) return f;
  return { ...f, steps: [...f.steps, newStep(f, title)] };
}

/** Move step ``from`` to position ``to`` (clamped). The ids stay: a reference that now points forward is flagged. */
export function moveStep(flow, from, to) {
  const steps = [...flow.steps];
  to = Math.max(0, Math.min(steps.length - 1, to));
  if (from === to || from < 0 || from >= steps.length) return flow;
  const [s] = steps.splice(from, 1);
  steps.splice(to, 0, s);
  return { ...flow, steps };
}

export function duplicateStep(flow, i) {
  if (flow.steps.length >= MAX_STEPS) return flow;
  const copy = { ...JSON.parse(JSON.stringify(flow.steps[i])), id: nextId(flow) };
  const steps = [...flow.steps];
  steps.splice(i + 1, 0, copy);
  return { ...flow, steps };
}

/** Remove step ``i``: it leaves the deliverable too; the references to it are flagged, never rewired in silence. */
export function removeStep(flow, i) {
  const gone = flow.steps[i]?.id;
  return { ...flow, steps: flow.steps.filter((_, k) => k !== i), deliverable: (flow.deliverable || []).filter((d) => d !== gone) };
}

/** The steps that refer to step ``id`` (uses, each, chart source, condition): what a removal or a move breaks. */
export function referrers(flow, id) {
  const hit = (r) => typeof r === "string" && refStep(r) === id;
  return (flow?.steps || []).filter((s) => s.id !== id && ((s.uses || []).some(hit) || hit(s.each) || hit(s.output?.from) || hit(s.when?.ref) || s.when?.else === `goto:${id}`)).map((s) => s.id);
}

/** What step ``i`` may read: the inputs, the agent's sources, the steps before it. [{ref, kind, id?}] */
export function useOptions(flow, i, hasSources = false) {
  return [
    ...(flow.inputs || []).map((x) => ({ ref: `input:${x.id}`, kind: "input", label: x.label })),
    ...(hasSources ? [{ ref: "sources", kind: "sources" }] : []),
    ...flow.steps.slice(0, i).map((s, k) => ({ ref: `step:${s.id}`, kind: "step", n: k + 1, label: s.title })),
  ];
}

/** « 4 étapes · 1 validation · Word » for a card: {steps, checks, deliverable: [kinds]}. */
export function summary(flow) {
  if (!flow?.steps?.length) return { steps: 0, checks: 0, deliverable: [] };
  const by = Object.fromEntries(flow.steps.map((s) => [s.id, s]));
  const del = (flow.deliverable?.length ? flow.deliverable : [flow.steps.at(-1).id]).filter((d) => by[d]);
  return { steps: flow.steps.length, checks: flow.steps.filter((s) => s.check?.kind === "human").length, deliverable: del.map((d) => by[d].output?.kind || "text") };
}

// ------------------------------------------------------------------ keyboard reorder (§ 4)

/** One key on a step's handle: Space grabs or drops, ↑/↓ move the grabbed step, Escape puts it back.
 *  ``st``: {grabbed: index|null, origin}. Returns {st, op, from?, to?}: op ∈ grab | move | drop | cancel | null. */
export function reorderKey(st, key, index, n) {
  const g = st?.grabbed ?? null;
  if (key === " " || key === "Spacebar") {
    if (g === null) return { st: { grabbed: index, origin: index }, op: "grab", to: index };
    return { st: { grabbed: null, origin: null }, op: "drop", from: st.origin, to: g };
  }
  if (g === null) return { st, op: null };
  if (key === "ArrowUp" || key === "ArrowDown") {
    const to = Math.max(0, Math.min(n - 1, g + (key === "ArrowUp" ? -1 : 1)));
    if (to === g) return { st, op: null };
    return { st: { ...st, grabbed: to }, op: "move", from: g, to };
  }
  if (key === "Escape") return { st: { grabbed: null, origin: null }, op: "cancel", from: g, to: st.origin };
  return { st, op: null };
}

// ------------------------------------------------------------------ words

const SYM = { eq: "=", ne: "≠", gt: ">", gte: "≥", lt: "<", lte: "≤" };

/** A condition in words (« go = oui », « au moins un risque = élevé ») — the same as the server's when_words. */
export function whenWords(when, lang = "fr") {
  if (!when?.ref) return "";
  const fr = lang !== "en";
  const field = when.ref.includes(".") ? when.ref.split(".")[1] : when.ref;
  const show = (v) => (v === true ? (fr ? "oui" : "yes") : v === false ? (fr ? "non" : "no") : Array.isArray(v) ? v.join(", ") : String(v ?? ""));
  if (when.op === "empty") return `${field} ${fr ? "est vide" : "is empty"}`;
  if (when.op === "not_empty") return `${field} ${fr ? "n'est pas vide" : "is not empty"}`;
  if (when.op === "in") return `${field} ${fr ? "parmi" : "in"} ${show(when.value)}`;
  if (when.op === "any") return `${fr ? "au moins un" : "at least one"} ${when.value?.field} ${SYM[when.value?.op] || when.value?.op} ${show(when.value?.value)}`;
  return `${field} ${SYM[when.op] || when.op} ${show(when.value)}`;
}
