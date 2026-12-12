// Bird AI Studio « Cas d'usage » (docs/STUDIO_WORKFLOWS.md § 9-12): the page's pure side, no DOM. The readiness score
// mirrors birds/web/studio/cadrage.score (Python's round is banker's rounding: pyRound), the verdict and the figures
// mirror birds/web/studio/evals.verdict / metrics (a thumb changes the case at once, the server stays the judge of
// every saved figure), criterion_status the go/no-go. Also: the note's sections and their state, the « Bird a rempli »
// diff, the browser's storage of the use cases (bird.studio.cases.v1), the SSE reader.
// Tests: tests/js/studio-cadrage.test.mjs (shared fixtures tests/data/studio_cases/*.json).

export const KEY = "bird.studio.cases.v1";
export const MAX_CASES = 30;
export const MAX_RUNS = 20; // kept in the browser (outputs included); the account keeps figures only (50)
export const CASE_ID = /^uc-[a-z0-9]{8,24}$/;
export const FREQUENCES = ["quotidienne", "hebdomadaire", "mensuelle", "ponctuelle"];
export const DATA_TYPES = ["document", "tableur", "base", "web", "connecteur"];
export const SENSIBILITES = ["publique", "interne", "confidentielle", "personnelle", "sensible"];
export const SENSITIVE = ["personnelle", "sensible"];
export const DISPONIBLE = ["oui", "non", "a_obtenir"];
export const MODES = ["en_ligne", "local", "securise"];
export const NIVEAUX = ["interdit", "haut", "transparence", "minimal"];
export const PRINCIPES = ["proportionnalite", "surete", "vie_privee", "gouvernance", "responsabilite", "transparence",
  "controle_humain", "durabilite", "sensibilisation", "equite"];
export const BASES_LEGALES = ["consentement", "contrat", "obligation_legale", "interet_vital", "mission_publique", "interet_legitime"];
export const MESURES = ["pass_rate", "latence_p95", "wh_par_execution", "validation_humaine", "autre"];
export const GAUGES = ["besoin", "valeur", "donnees", "risques", "faisabilite"];
// the note's eight sections (§ 9), each with the fields it holds (the same paths as cadrage.FIELDS)
export const SECTIONS = [
  { key: "besoin", fields: ["besoin.probleme", "besoin.situation_actuelle", "besoin.declencheur"] },
  { key: "utilisateurs", fields: ["utilisateurs"] },
  { key: "valeur", fields: ["valeur.gains", "valeur.kpis"] },
  { key: "donnees", fields: ["donnees"] },
  { key: "contraintes", fields: ["contraintes.delai", "contraintes.budget", "contraintes.mode", "contraintes.langues", "contraintes.integrations"] },
  { key: "risques", fields: ["risques.ai_act", "risques.ethique", "risques.rgpd", "risques.autres"] },
  { key: "effort", fields: ["effort"] },
  { key: "go_no_go", fields: ["go_no_go"] },
];
export const STAGES = ["cadrer", "prototyper", "evaluer"];

const isObj = (v) => v !== null && typeof v === "object" && !Array.isArray(v);

/** Python's round() to an integer: half to even (round(52.5) == 52, round(17.5) == 18). */
export function pyRound(x) {
  const f = Math.floor(x);
  const d = x - f;
  if (d > 0.5) return f + 1;
  if (d < 0.5) return f;
  return f % 2 === 0 ? f : f + 1;
}

/** Python's round(x, n) for the figures the page recomputes (same half-to-even on the scaled value). */
export const pyRoundTo = (x, n) => pyRound(x * 10 ** n) / 10 ** n;

/** A cadrage with every section present (the server's clean is the judge: this only spares the page a crash on an
 *  older or partial copy). */
export function complete(c) {
  const src = isObj(c) ? c : {};
  const sec = (k) => (isObj(src[k]) ? src[k] : {});
  const r = sec("risques");
  return {
    v: 1, nom: String(src.nom || ""), description: String(src.description || ""),
    besoin: { probleme: "", situation_actuelle: "", declencheur: "", ...sec("besoin") },
    utilisateurs: Array.isArray(src.utilisateurs) ? src.utilisateurs : [],
    valeur: { gains: [], kpis: [], ...sec("valeur") },
    donnees: Array.isArray(src.donnees) ? src.donnees : [],
    contraintes: { delai: "", budget: "", mode: null, langues: [], integrations: [], ...sec("contraintes") },
    risques: {
      ai_act: { niveau: null, motif: "", categorie: null, confirme_par_vous: false, ...(isObj(r.ai_act) ? r.ai_act : {}) },
      ethique: Array.isArray(r.ethique) ? r.ethique : [],
      rgpd: { donnees_personnelles: null, base_legale: null, aipd_probable: null, minimisation: "", duree_conservation: "", ...(isObj(r.rgpd) ? r.rgpd : {}) },
      autres: Array.isArray(r.autres) ? r.autres : [],
    },
    effort: { complexite: null, etapes_estimees: null, jours_estimes: null, competences: [], ...sec("effort") },
    go_no_go: Array.isArray(src.go_no_go) ? src.go_no_go : [],
    questions: Array.isArray(src.questions) ? src.questions : [],
    meta: { v: 1, rempli_par: {}, ...sec("meta") },
  };
}

const share = (n, total) => (total ? n / total : 0);

/** Five gauges, a total, the verdict, the points to make precise and the alerts: cadrage.score, line for line. */
export function score(raw) {
  const c = complete(raw);
  const b = c.besoin, v = c.valeur, d = c.donnees, r = c.risques;
  const points = [];
  const besoin = (b.probleme ? 40 : 0) + (b.situation_actuelle ? 25 : 0) + (b.declencheur ? 15 : 0) + (c.utilisateurs.length ? 20 : 0);
  if (!b.probleme) points.push({ code: "need_problem", field: "besoin.probleme" });
  if (!c.utilisateurs.length) points.push({ code: "need_users", field: "utilisateurs" });
  const done = v.kpis.filter((k) => k.cible !== null && k.cible !== undefined && k.mesure).length;
  const valeur = (v.gains.length ? 30 : 0) + (v.kpis.length ? pyRound(70 * share(done, v.kpis.length)) : 0);
  if (!v.kpis.length || done < v.kpis.length) points.push({ code: "value_kpi", field: "valeur.kpis" });
  const personal = d.filter((x) => SENSITIVE.includes(x.sensibilite));
  const g = r.rgpd;
  const treated = g.donnees_personnelles === true && Boolean(g.minimisation) && g.base_legale !== null && g.base_legale !== undefined;
  let donnees = 0;
  if (d.length) {
    donnees = pyRound(60 * share(d.filter((x) => x.disponible === "oui").length, d.length)) + (!personal.length || treated ? 40 : 0);
    if (d.some((x) => x.disponible !== "oui")) points.push({ code: "data_missing", field: "donnees" });
  } else points.push({ code: "data_none", field: "donnees" });
  const act = r.ai_act;
  const rgpdDone = g.donnees_personnelles === false || treated;
  const risques = (act.niveau ? 20 : 0) + (act.confirme_par_vous ? 20 : 0) + pyRound((40 * r.ethique.length) / PRINCIPES.length) + (rgpdDone ? 20 : 0);
  if (!act.confirme_par_vous) points.push({ code: "risk_ai_act", field: "risques.ai_act" });
  if (r.ethique.length < PRINCIPES.length) points.push({ code: "risk_ethics", field: "risques.ethique", n: PRINCIPES.length - r.ethique.length });
  if (!rgpdDone) points.push({ code: "risk_gdpr", field: "risques.rgpd" });
  const mode = c.contraintes.mode;
  const alerts = [];
  const clash = mode === "en_ligne" && d.some((x) => x.sensibilite === "sensible");
  if (clash) alerts.push({ code: "sensitive_online", field: "contraintes.mode" });
  const e = c.effort;
  const faisabilite = (e.complexite ? 20 : 0) + (e.etapes_estimees ? 10 : 0) + (c.contraintes.delai ? 15 : 0) + (mode ? 15 : 0) + (mode && !clash ? 40 : 0);
  if (!mode) points.push({ code: "feas_mode", field: "contraintes.mode" });
  if (!e.complexite) points.push({ code: "feas_effort", field: "effort" });
  const gauges = { besoin, valeur, donnees, risques, faisabilite };
  const total = pyRound(Object.values(gauges).reduce((a, x) => a + x, 0) / GAUGES.length);
  let verdict;
  if (act.niveau === "interdit") verdict = { code: "blocked", n: 0 };
  else if (total >= 70 && act.confirme_par_vous && !clash && rgpdDone) verdict = { code: "ready", n: points.length };
  else verdict = { code: "todo", n: points.length + alerts.length };
  return { gauges, total, verdict, points, alerts };
}

export const pocBlocked = (c) => complete(c).risques.ai_act.niveau === "interdit";

// ------------------------------------------------------------------ fields

export function get(c, path) {
  let cur = c;
  for (const k of path.split(".")) cur = isObj(cur) ? cur[k] : undefined;
  return cur;
}

export function set(c, path, value) {
  const keys = path.split(".");
  let cur = c;
  for (const k of keys.slice(0, -1)) cur = isObj(cur[k]) ? cur[k] : (cur[k] = {});
  cur[keys.at(-1)] = value;
}

export function filled(v) {
  if (v === null || v === undefined || v === "" || v === false) return false;
  if (Array.isArray(v)) return v.length > 0;
  if (isObj(v)) return Object.values(v).some(filled);
  return true;
}

/** « complete », « partial » or « missing » for one of the eight sections. */
export function sectionState(raw, key) {
  const c = complete(raw);
  const sec = SECTIONS.find((s) => s.key === key);
  if (!sec) return "missing";
  const asked = c.questions.some((q) => sec.fields.includes(q.champ));
  const n = sec.fields.filter((f) => {
    if (f === "risques.ai_act") return Boolean(c.risques.ai_act.niveau);
    if (f === "risques.rgpd") return c.risques.rgpd.donnees_personnelles !== null && c.risques.rgpd.donnees_personnelles !== undefined;
    if (f === "effort") return Boolean(c.effort.complexite);
    return filled(get(c, f));
  }).length;
  if (!n) return "missing";
  if (key === "risques") return n >= 3 && !asked && c.risques.ai_act.confirme_par_vous ? "complete" : "partial";
  if (key === "valeur") return n === 2 && c.valeur.kpis.every((k) => k.cible !== null && k.cible !== undefined && k.mesure) && !asked ? "complete" : "partial";
  return n === sec.fields.length && !asked ? "complete" : "partial";
}

/** The fields Bird filled or changed between two notes (paths of cadrage.FIELDS), for « Bird a rempli : … ». */
export function changed(before, after) {
  const a = complete(before), b = complete(after);
  const out = [];
  for (const sec of SECTIONS) for (const f of sec.fields) if (JSON.stringify(get(a, f)) !== JSON.stringify(get(b, f))) out.push(f);
  return out;
}

/** The person's edit: the field is theirs from now on (meta.rempli_par = « vous »; Bird never writes it again). */
export function own(c, path) {
  const top = SECTIONS.flatMap((s) => s.fields).find((f) => path === f || path.startsWith(`${f}.`));
  if (!top) return c;
  c.meta = { ...(c.meta || {}), rempli_par: { ...(c.meta?.rempli_par || {}), [top]: "vous" } };
  return c;
}

// ------------------------------------------------------------------ the use case and its stage

export function newId(rand = Math.random) {
  const a = "abcdefghijklmnopqrstuvwxyz0123456789";
  let s = "";
  for (let i = 0; i < 12; i++) s += a[Math.floor(rand() * a.length)];
  return `uc-${s}`;
}

export const emptyCase = (id, now = Date.now() / 1000) => ({ v: 1, id, name: "", cadrage: complete({}), example: null, agent_id: null, evals: { cases: [], rubric: { should_share: 0.5 } }, created: now, updated: now, runs: [] });

/** Where the case stands on the frieze: framed (a note scored), prototyped (an agent), evaluated (a run). */
export function stage(uc) {
  if (uc?.runs?.length) return "evaluer";
  if (uc?.agent_id) return "prototyper";
  return "cadrer";
}

export const lastRun = (uc) => (uc?.runs?.length ? uc.runs[0] : null);

/** The browser's copy: {cases: [...]} newest first, each with its last runs (outputs only here, never on a server). */
export function readStore(storage) {
  try {
    const got = JSON.parse(storage?.getItem(KEY) || "null");
    if (isObj(got) && Array.isArray(got.cases)) return { cases: got.cases.filter((x) => isObj(x) && CASE_ID.test(x.id || "")).slice(0, MAX_CASES) };
  } catch {
    /* a damaged copy: started again */
  }
  return { cases: [] };
}

/** Saved, or « quota » when the browser's storage is full (the page says so, nothing is lost silently). */
export function writeStore(storage, data) {
  try {
    storage?.setItem(KEY, JSON.stringify({ cases: data.cases.slice(0, MAX_CASES).map((x) => ({ ...x, runs: (x.runs || []).slice(0, MAX_RUNS) })) }));
    return null;
  } catch {
    return "quota";
  }
}

export function putCase(data, uc, now = Date.now() / 1000) {
  const rec = { ...uc, updated: now };
  const rest = data.cases.filter((x) => x.id !== uc.id);
  if (rest.length >= MAX_CASES && rest.length === data.cases.length) return { data, error: "limit_cases" };
  return { data: { cases: [rec, ...rest] }, error: null };
}

export const dropCase = (data, id) => ({ cases: data.cases.filter((x) => x.id !== id) });

// ------------------------------------------------------------------ evaluation (evals.verdict / metrics)

/** The case's criteria with a human thumb first, and its verdict by the rubric. */
export function verdict(caseDef, grades, rubric, thumbs = {}) {
  const ct = isObj(thumbs?.criteria) ? thumbs.criteria : {};
  const fin = {};
  for (const c of caseDef.criteria) {
    let g = { ...(grades?.[c.id] || { status: "unverified", evidence: "", by: "none" }) };
    const hv = ct[c.id];
    if (hv === "up" || hv === "down") g = { ...g, auto: g.status, status: hv === "up" ? "pass" : "fail", by: "human" };
    fin[c.id] = g;
  }
  const musts = caseDef.criteria.filter((c) => c.kind === "must" || c.kind === "must_not_fail").map((c) => fin[c.id].status);
  const shoulds = caseDef.criteria.filter((c) => c.kind === "should").map((c) => fin[c.id].status);
  const want = (rubric?.should_share ?? 0.5) * shoulds.length;
  let status;
  if (musts.includes("fail")) status = "fail";
  else if (musts.includes("unverified")) status = "unverified";
  else if (shoulds.length && shoulds.filter((s) => s === "pass").length < want) status = shoulds.filter((s) => s === "pass" || s === "unverified").length >= want ? "unverified" : "fail";
  else status = "pass";
  if (thumbs?.case === "up" || thumbs?.case === "down") status = thumbs.case === "up" ? "pass" : "fail";
  return { criteria: fin, status };
}

function pct(values, q) {
  if (!values.length) return null;
  const s = [...values].sort((a, b) => a - b);
  const k = (s.length - 1) * q;
  const lo = Math.floor(k), hi = Math.min(lo + 1, s.length - 1);
  return pyRoundTo(s[lo] + (s[hi] - s[lo]) * (k - lo), 2);
}
const mean = (xs) => xs.reduce((a, x) => a + x, 0) / xs.length;

/** The dashboard's figures from the cases' results: evals.metrics. */
export function metrics(results) {
  const done = results.filter((r) => ["pass", "fail", "unverified"].includes(r.status));
  const passed = done.filter((r) => r.status === "pass").length;
  const decided = done.filter((r) => r.status === "pass" || r.status === "fail").length;
  const byCrit = {};
  let agree = 0, total = 0;
  for (const r of done) {
    for (const [cid, g] of Object.entries(r.criteria || {})) {
      const row = (byCrit[`${r.id}.${cid}`] ||= { pass: 0, fail: 0, unverified: 0 });
      row[g.status in row ? g.status : "unverified"] += 1;
      if (g.by === "human" && (g.auto === "pass" || g.auto === "fail")) {
        total += 1;
        agree += g.auto === g.status ? 1 : 0;
      }
    }
  }
  const secs = done.filter((r) => typeof r.seconds === "number").map((r) => r.seconds);
  const whs = done.filter((r) => typeof r.wh === "number").map((r) => r.wh);
  const tin = done.map((r) => r.tokens_in || 0), tout = done.map((r) => r.tokens_out || 0);
  const out = {
    cases: done.length, passed, pass_rate: decided ? pyRoundTo((100 * passed) / decided, 1) : null,
    unverified: done.filter((r) => r.status === "unverified").length,
    by_criterion: byCrit, by_case: Object.fromEntries(done.map((r) => [r.id, r.status])),
    latency_p50: pct(secs, 0.5), latency_p95: pct(secs, 0.95),
    wh: whs.length ? { mean: pyRoundTo(mean(whs), 4), low: pyRoundTo(Math.min(...whs), 4), high: pyRoundTo(Math.max(...whs), 4) } : null,
    tokens: { in: tin.length ? pyRound(mean(tin)) : 0, out: tout.length ? pyRound(mean(tout)) : 0 },
    failed_steps: done.reduce((a, r) => a + (r.failed_steps || 0), 0),
    agreement: { n: total, agree, rate: total ? pyRoundTo((100 * agree) / total, 1) : null },
  };
  if (tout.some(Boolean)) out.tokens_per_run = { tokens_in: out.tokens.in, tokens_out: out.tokens.out };
  return out;
}

/** Points gained or lost between two runs (v3 → v4 : +12 points), latency and Wh deltas: evals.compare. */
export function compare(before, after) {
  const has = (v) => v !== null && v !== undefined;
  if (!before || !after || !has(before.pass_rate) || !has(after.pass_rate)) return null;
  const d = { pass_rate: pyRoundTo(after.pass_rate - before.pass_rate, 1) };
  if (has(before.latency_p95) && has(after.latency_p95)) d.latency_p95 = pyRoundTo(after.latency_p95 - before.latency_p95, 2);
  if (has(before.wh?.mean) && has(after.wh?.mean)) d.wh = pyRoundTo(after.wh.mean - before.wh.mean, 4);
  return d;
}

/** « met » / « unmet » / null for a go/no-go criterion the run's figures decide (cadrage.criterion_status). */
export function criterionStatus(crit, m, flow = null) {
  if (crit.mesure === "validation_humaine") return (flow?.steps || []).some((s) => s?.check?.kind === "human") ? "met" : "unmet";
  if (crit.mesure === "autre" || crit.seuil === null || crit.seuil === undefined || !m || !m.cases) return null;
  const value = { pass_rate: m.pass_rate, latence_p95: m.latency_p95, wh_par_execution: m.wh?.mean }[crit.mesure];
  if (value === null || value === undefined) return null;
  const s = Number(crit.seuil);
  const ok = crit.op === "gte" ? value >= s : crit.op === "lte" ? value <= s : value === s;
  return ok ? "met" : "unmet";
}

/** Runnable as the server says (evals.runnable): a criterion and an input. */
export const runnable = (c) => Boolean(c?.criteria?.length) && Boolean(c?.input?.text || Object.keys(c?.input?.workflow_inputs || {}).length || c?.input?.files?.length);

/** A new case for the set editor: the next free id (« c4 »), one « must » criterion to fill. */
export function newEvalCase(set) {
  const ids = new Set((set?.cases || []).map((c) => c.id));
  let n = 1;
  while (ids.has(`c${n}`)) n++;
  return { id: `c${n}`, title: "", input: { text: "", files: [], workflow_inputs: {} }, criteria: [{ id: "k1", text: "", kind: "must" }], source: "vous" };
}

export function newCriterion(caseDef) {
  const ids = new Set(caseDef.criteria.map((c) => c.id));
  let n = 1;
  while (ids.has(`k${n}`)) n++;
  return { id: `k${n}`, text: "", kind: "must" };
}

// ------------------------------------------------------------------ the wire

/** Complete SSE events out of a growing buffer: {events, rest}. */
export function readSSE(buffer) {
  const events = [];
  const parts = buffer.split("\n\n");
  const rest = parts.pop();
  for (const part of parts) {
    const data = part.split("\n").filter((l) => l.startsWith("data:")).map((l) => l.slice(5).trimStart()).join("\n");
    if (!data) continue;
    try {
      events.push(JSON.parse(data));
    } catch {
      /* a broken line: skipped */
    }
  }
  return { events, rest };
}

/** The share of a gauge as words for a screen reader (« 85 sur 100 »): the page passes its own string. */
export const gaugeLevel = (v) => (v >= 70 ? "high" : v >= 40 ? "mid" : "low");
