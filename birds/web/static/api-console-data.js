// The « Bird API » console as the page sees it (api-console.js): pure functions, tested in tests/js/api-console.test.mjs.
// The server decides everything (beta, balance, keys, usage, calls); the page shows it. Credits only, never a price.
// The call log is metadata only (route, status, credits, duration, level, counts): the page never asks for more.

export const ROUTES = ["chat.completions", "run", "documents.extract", "documents.ask", "documents.summarize",
  "documents.ocr", "console.try"];  // prettier-ignore
export const TABS = ["overview", "keys", "calls", "credits", "start"];
export const EXAMPLES = ["chat", "extract", "ask", "ocr"];
export const LANGS = ["curl", "python", "javascript"];
export const PERIODS = [7, 30, 90];

const int = (v) => (Number.isFinite(Number(v)) ? Math.max(0, Math.floor(Number(v))) : 0);
const isUuid = (v) => typeof v === "string" && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(v);

/** Before any call, from /api/health: the API open without accounts (BIRD_API_ENABLED, no Supabase) has no console to
 *  show, but its keys work. A true line and the way on (the documentation, the OpenAPI spec when the site is served),
 *  never « not open » (audit 4); null: ask the server (GET /api/account/api). */
export function healthView(health) {
  if (!health?.api?.enabled || health.accounts) return null;
  const site = typeof health.site_url === "string" && health.site_url.startsWith("/");
  return { view: "no_accounts", docs: site ? "/a-propos/documents" : null, openapi: site ? "/a-propos/assets/bird-api-openapi.json" : null };
}

/** The menu's « API » entry: only where the console can be used (the API open, and accounts to hold its keys). */
export const navShown = (health) => !!(health?.api?.enabled && health?.accounts);

/** The console's view from GET /api/account/api: hidden, signed_out, none, requested, enabled, down. */
export function consoleView(status, body) {
  if (status === 404) return { view: "hidden" };
  if (status === 401) return { view: "signed_out" };
  if (status !== 200 || !body || typeof body !== "object") return { view: "down" };
  const same = (u) => (typeof u === "string" && u.startsWith("/") && !u.startsWith("//") ? u : null);
  const base = typeof body.base_url === "string" && /^https?:\/\/[^\s"'`\\]+\/api\/v1$/.test(body.base_url)
    ? body.base_url : "https://<app>/api/v1";  // prettier-ignore
  const examples = {};
  for (const k of EXAMPLES) examples[k] = int(body.examples?.[k]) || null;
  const common = {
    docs: same(body.docs_url),
    openapi: same(body.openapi_url),
    base,
    examples,
    // « Tester »: the samples the server can run, each with its hold (the most it can cost)
    samples: Object.fromEntries(["chat", "extract", "ask"].filter((s) => int(body.samples?.[s]) > 0).map((s) => [s, int(body.samples[s])])),
  };
  if (body.beta === "enabled") {
    return {
      view: "enabled",
      ...common,
      balance: int(body.balance),
      keys: Array.isArray(body.keys) ? body.keys.filter((k) => k && typeof k.prefix === "string") : [],
    };
  }
  return { view: body.beta === "requested" ? "requested" : "none", ...common };
}

/** The query string of a filter: only a key id (uuid), a known route and a known period ever leave the page. */
export function query({ key = "", route = "", days = null, before = null, limit = null } = {}) {
  const q = new URLSearchParams();
  if (PERIODS.includes(days)) q.set("days", String(days));
  if (isUuid(key)) q.set("key", key);
  if (ROUTES.includes(route)) q.set("route", route);
  if (Number.isInteger(before) && before > 0) q.set("before", String(before));
  if (Number.isInteger(limit) && limit > 0) q.set("limit", String(Math.min(limit, 100)));
  const s = q.toString();
  return s ? `?${s}` : "";
}

/** The overview's figures from GET /api/account/api/usage: credits by window, calls, error rate, p50. */
export function overview(usage) {
  const w = usage?.windows || {};
  const win = (n) => ({ calls: int(w[n]?.calls), errors: int(w[n]?.errors), credits: int(w[n]?.credits) });
  const d30 = win("d30");
  return {
    today: win("today"),
    d7: win("d7"),
    d30,
    errorRate: d30.calls ? d30.errors / d30.calls : null,
    p50: Number.isFinite(usage?.p50_ms) && usage.p50_ms >= 0 ? Math.round(usage.p50_ms) : null,
    days: (Array.isArray(usage?.days) ? usage.days : [])
      .filter((d) => d && /^\d{4}-\d{2}-\d{2}$/.test(String(d.day)))
      .map((d) => ({ day: String(d.day), calls: int(d.calls), errors: int(d.errors), credits: int(d.credits) })),
    routes: (Array.isArray(usage?.routes) ? usage.routes : []).filter((r) => ROUTES.includes(r)),
  };
}

/** "1,2 s" / "840 ms" in the page's language. */
export function fmtMs(ms, lang = "fr") {
  if (!Number.isFinite(ms)) return "—";
  const nf = (o) => new Intl.NumberFormat(lang === "en" ? "en-GB" : "fr-FR", o);
  if (ms < 1000) return `${nf({ maximumFractionDigits: 0 }).format(ms)} ms`;
  return `${nf({ maximumFractionDigits: ms < 10_000 ? 1 : 0 }).format(ms / 1000)} s`;
}

/** "2,5 %" (or "—" with no call). */
export function fmtRate(rate, lang = "fr") {
  if (rate === null || !Number.isFinite(rate)) return "—";
  return new Intl.NumberFormat(lang === "en" ? "en-GB" : "fr-FR", { style: "percent", maximumFractionDigits: 1 }).format(rate);
}

/** Bars of the usage chart: one per day, its height in [0, 1] of the busiest day (credits, or calls when no credit). */
export function bars(days, metric = "credits") {
  const max = Math.max(0, ...days.map((d) => d[metric]));
  return { max, items: days.map((d) => ({ ...d, ratio: max ? d[metric] / max : 0 })) };
}

/** ok | client | server: the colour family of an HTTP status in the call log. */
export function statusKind(status) {
  const s = int(status);
  return s >= 500 ? "server" : s >= 400 ? "client" : "ok";
}

/** The counts of a call, for its row: [["pages", 3], ["ocr", 1], ["images", 0]] without the zeros. */
export function units(call) {
  return [["pages", int(call?.pages)], ["ocr", int(call?.ocr_pages)], ["images", int(call?.images)]].filter((u) => u[1] > 0);
}

/** One page of calls, only the metadata fields (whatever the answer carries). */
export function callRows(body) {
  const rows = Array.isArray(body?.rows) ? body.rows : [];
  return {
    rows: rows
      .filter((r) => r && ROUTES.includes(r.route))
      .map((r) => ({
        id: int(r.id), at: String(r.at || ""), ref: String(r.ref || "").slice(0, 80), route: r.route,
        status: int(r.status), credits: int(r.credits), ms: int(r.ms),
        level: typeof r.level === "string" ? r.level : null, key_prefix: typeof r.key_prefix === "string" ? r.key_prefix : null,
        mode: r.mode === "test" ? "test" : "live", pages: int(r.pages), ocr_pages: int(r.ocr_pages), images: int(r.images),
      })),  // prettier-ignore
    next: Number.isInteger(body?.next) && body.next > 0 ? body.next : null,
  };
}

/** The ledger made readable: a call's hold and settle lines become one « call » row with its net cost. */
export function readableLedger(lines) {
  const list = Array.isArray(lines) ? lines.filter((x) => x && typeof x.reason === "string") : [];
  const byRef = new Map();
  const out = [];
  for (const x of list) {
    if ((x.reason === "hold" || x.reason === "settle_refund") && x.ref) {
      let row = byRef.get(x.ref);
      if (!row) {
        row = { kind: "call", ref: String(x.ref), at: x.at, held: 0, back: 0, settled: false, key_prefix: null, stale: false };
        byRef.set(x.ref, row);
        out.push(row);
      }
      if (x.reason === "hold") {
        row.held = -Math.trunc(Number(x.delta) || 0);
        row.at = x.at || row.at;
        row.key_prefix = x.key_prefix || row.key_prefix;
      } else {
        row.back = Math.trunc(Number(x.delta) || 0);
        row.settled = true;
        row.stale = x.note === "stale";
      }
      continue;
    }
    out.push({ kind: x.reason === "grant" ? "grant" : x.reason === "admin_debit" ? "debit" : "other", ref: String(x.ref || ""),
      at: x.at, delta: Math.trunc(Number(x.delta) || 0), note: typeof x.note === "string" ? x.note : null });  // prettier-ignore
  }
  for (const r of out) if (r.kind === "call") r.net = r.settled ? r.held - r.back : r.held;
  return out;
}

/** The daily cap of a key: {cap, spent, ratio} or null without a cap. */
export function capOf(key) {
  if (key?.daily_cap === null || key?.daily_cap === undefined) return null;
  const cap = int(key.daily_cap);
  const spent = int(key.spent_today);
  return { cap, spent, ratio: cap ? Math.min(1, spent / cap) : 1 };
}

// ------------------------------------------------------------------ « Appels types »

const ROUTE_OF = { chat: "chat/completions", extract: "documents/extract", ask: "documents/ask", ocr: "documents/ocr" };
export const exampleRoute = (ex) => `/api/v1/${ROUTE_OF[ex]}`;

const TEXT = {
  fr: { hello: "Explique la TVA en trois phrases.", q: "Quel est le total TTC ?" },
  en: { hello: "Explain VAT in three sentences.", q: "What is the total including VAT?" },
};
const SCHEMA = { type: "object", properties: { numero: { type: "string" }, date: { type: "string", format: "date" },
  total_ttc: { type: "number" } }, required: ["numero", "total_ttc"] };  // prettier-ignore

function bodyOf(ex, lang, file) {
  const tx = TEXT[lang === "en" ? "en" : "fr"];
  if (ex === "chat")
    return { model: "bird-s-4b", messages: [{ role: "user", content: tx.hello }], bird: { reasoning: "hirondelle" } };
  const files = [{ name: file, data: "<BASE64>" }];
  if (ex === "extract") return { files, schema: SCHEMA };
  if (ex === "ask") return { files, question: tx.q };
  return { files };
}
const FILE = { chat: null, extract: "facture.pdf", ask: "contrat.pdf", ocr: "scan.pdf" };

/** A ready-to-copy call: curl, Python (requests or the OpenAI SDK) or JavaScript (Node 18+, fetch). The key is the
 * BIRD_API_KEY environment variable: never a real key in a snippet. */
export function snippet(ex, lang, base, uiLang = "fr") {
  const url = `${base}/${ROUTE_OF[ex]}`;
  const file = FILE[ex];
  const body = bodyOf(ex, uiLang, file);
  if (lang === "curl") {
    // one top-level field per line; the file goes in as base64 from the shell
    const fields = Object.entries(body).map(([k, v]) => `    ${JSON.stringify(k)}: ${JSON.stringify(v)}`).join(",\n");
    const json = `{\n${fields}\n  }`.replace('"<BASE64>"', `"'"$(base64 < ${file} | tr -d '\\n')"'"`);
    return [`curl ${url} \\`, '  -H "Authorization: Bearer $BIRD_API_KEY" \\', '  -H "Content-Type: application/json" \\',
      `  -d '${json}'`].join("\n");  // prettier-ignore
  }
  if (lang === "python") {
    if (ex === "chat")
      return [
        "import os",
        "from openai import OpenAI",
        "",
        `client = OpenAI(base_url="${base}", api_key=os.environ["BIRD_API_KEY"])`,
        "r = client.chat.completions.create(",
        '    model="bird-s-4b",',
        `    messages=[{"role": "user", "content": ${JSON.stringify(body.messages[0].content)}}],`,
        '    extra_body={"bird": {"reasoning": "hirondelle"}},',
        ")",
        'print(r.choices[0].message.content, r.model_extra["bird"]["credits"])',
      ].join("\n");
    const { files: _files, ...more } = body;
    const inner = JSON.stringify(more).slice(1, -1); // plain strings and objects: valid Python as well as JSON
    return [
      "import base64, os, requests",
      "",
      `with open("${file}", "rb") as f:`,
      '    data = base64.b64encode(f.read()).decode()',
      "",
      "r = requests.post(",
      `    "${url}",`,
      '    headers={"Authorization": f"Bearer {os.environ[\'BIRD_API_KEY\']}"},',
      `    json={"files": [{"name": "${file}", "data": data}]${inner ? `, ${inner}` : ""}},`,
      "    timeout=300,",
      ")",
      "r.raise_for_status()",
      "print(r.json())",
    ].join("\n");
  }
  const head = ex === "chat" ? [] : ['import { readFileSync } from "node:fs";', "", `const data = readFileSync("${file}").toString("base64");`];
  // one top-level field per line, each value compact
  const js = `{\n${Object.entries(body).map(([k, v]) => `    ${k}: ${JSON.stringify(v).replace('"<BASE64>"', "data")},`).join("\n")}\n  }`;
  return [
    ...head,
    `const r = await fetch("${url}", {`,
    '  method: "POST",',
    '  headers: { Authorization: `Bearer ${process.env.BIRD_API_KEY}`, "Content-Type": "application/json" },',
    `  body: JSON.stringify(${js}),`,
    "});",
    "if (!r.ok) throw new Error(`Bird API ${r.status}`);",
    "console.log(await r.json());",
  ].join("\n");
}

/** What the answer looks like (an excerpt of the real shape, docs/API.md § 4-7). */
export function excerpt(ex) {
  const credits = '"credits": {"charged": 2, "balance": 998}';
  if (ex === "chat")
    return `{\n  "object": "chat.completion",\n  "model": "bird-s-4b",\n  "choices": [{"message": {"role": "assistant", "content": "…"}, "finish_reason": "stop"}],\n  "bird": {"reasoning": {"level": "hirondelle"}, ${credits}}\n}`;
  if (ex === "extract")
    return `{\n  "object": "document.extract",\n  "data": {"numero": "F-2026-042", "total_ttc": 1240.0},\n  "citations": {\n    "/total_ttc": [{"file": "facture.pdf", "page": 2, "quote": "Total TTC 1 240,00 EUR", "verified": true}]\n  },\n  "missing": [], "unverified": [],\n  ${credits}\n}`;
  if (ex === "ask")
    return `{\n  "object": "document.answer",\n  "answer": "…", "found": true,\n  "citations": [{"n": 1, "file": "contrat.pdf", "page": 4, "quote": "…", "verified": true}],\n  ${credits}\n}`;
  return `{\n  "object": "document.ocr",\n  "pages": [{"file": "scan.pdf", "page": 1, "kind": "ocr", "text": "…"}],\n  ${credits}\n}`;
}

/** The playground's answer, short: the text or the data, and the credits charged (chat completion or document). */
export function tryResult(body) {
  if (!body || typeof body !== "object") return null;
  const credits = body.bird?.credits || body.credits || {};
  let text = "";
  if (Array.isArray(body.choices)) text = String(body.choices[0]?.message?.content || "");
  else if (body.object === "document.extract") text = JSON.stringify(body.data ?? null, null, 2);
  else if (body.object === "document.answer") text = String(body.answer || "");
  return {
    id: String(body.bird?.id || body.id || ""),
    text: text.slice(0, 4000),
    charged: Number.isFinite(credits.charged) ? credits.charged : null,
    balance: Number.isFinite(credits.balance) ? credits.balance : null,
    raw: JSON.stringify(body, null, 2).slice(0, 12_000),
  };
}

/** The error code of a refused request (an account route's detail, or the API envelope's error). */
export function errorCode(body) {
  const code = body?.detail?.code || body?.error?.code || "";
  return ["beta_required", "too_many_keys", "rate_limited", "insufficient_credits", "no_confirm", "daily_cap",
    "model_unavailable", "unavailable", "billing_unavailable", "api_disabled"].includes(code) ? code : "";  // prettier-ignore
}

/** How many calls a balance pays for at least, each at its hold (its most): null when nothing to say. */
export function atLeastCalls(balance, hold) {
  const b = int(balance);
  const c = int(hold);
  return c > 0 && b >= c ? Math.floor(b / c) : null;
}
