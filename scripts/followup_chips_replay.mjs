// Replays the chip rows of a recorded live run (docs/measures/followups-2026-11-28-verify.json) through the current
// followups.js: Bird's own chips are the recorded ones (kind « next »), the element of each turn is rebuilt from the
// recorded request and answer (a weather card, a map card, a mail draft, a currency card). Deterministic, no model.
//   node scripts/followup_chips_replay.mjs [record.json]
// Prints, per turn, the recorded row (« before ») and the row the current client draws (« now »), then the counts of
// widget chips the record judged generic (G), badly aimed (W) or infeasible (F) that are still drawn, and of rows
// where a widget chip repeats one of Bird's own.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { state } from "../birds/web/static/core.js";
import { chipItems } from "../birds/web/static/followups.js";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const file = process.argv[2] || path.join(ROOT, "docs/measures/followups-2026-11-28-verify.json");
const rec = JSON.parse(fs.readFileSync(file, "utf8"));

// the element each recorded turn showed, rebuilt from its request and answer (28/11/2026 was a Saturday)
const ELEMENTS = {
  v_mail_pot: { draft_email: { to: "", subject: "Pot de départ vendredi 18 h",
    body: "Bonjour à tous, je vous invite à mon pot de départ vendredi à 18 h. Au plaisir de vous y voir !" } },
  v_thanks_en: { lang: "en", draft_email: { to: "customer@example.com", subject: "Thank you for your first order",
    body: "Dear customer, thank you for your first order with us. We hope you enjoy it. Best regards" } },
  v_linkedin: { draft_email: { to: "", subject: "Développeur Python à Nantes",
    body: "Nous recrutons un développeur Python à Nantes pour rejoindre notre équipe produit. " } },
  v_wx_mrs: { widgets: [{ type: "weather", day: "2026-11-28", day_kind: "today", place: { name: "Marseille" } }] },
  v_map_bak: { widgets: [{ type: "places", mode: "near", query: "boulangerie", near: "place Bellecour, Lyon",
    center: { name: "Place Bellecour" }, places: [{ name: "Boulangerie Maison MH", address: "Avenue Paul Cézanne" },
      { name: "La Panetière", address: "Lyon" }] }] },
  v_fx: { widgets: [{ type: "fx", amount: 250, from: "EUR", to: "USD" }] },
  v_table: { content: "| Forfait | Prix | Data |\n|---|---|---|\n| A | 10 € | 50 Go |\n| B | 15 € | 100 Go |\n| C | 20 € | 200 Go |" },
};

const bad = { before: 0, now: 0 };
const twins = { before: 0, now: 0 };
const widget = { before: 0, now: 0 };
const fold = (s) => String(s).toLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "");
const sameStep = (row) => {
  // a widget chip that repeats one of Bird's: the pairs the record judged « G » for redundancy
  const bird = row.filter((c) => c.kind === "next").map((c) => fold(`${c.label} ${c.prompt}`));
  return row.some((c) => c.kind !== "next" && (
    (/demain|dimanche/.test(fold(c.prompt)) && bird.some((b) => /dimanche|demain/.test(b) && /meteo/.test(b))) ||
    (/short|court/.test(fold(c.label)) && bird.some((b) => /short|court/.test(b))) ||
    (/anglais|english/.test(fold(c.prompt)) && bird.some((b) => /anglais|english/.test(b)))));
};
for (const r of rec.rows) {
  const el = ELEMENTS[r.id] || {};
  state.prefs.lang = el.lang || (r.id.endsWith("_en") ? "en" : "fr");
  const answer = { content: el.content || r.answer, ...el, suggestions: r.after.filter((c) => c.kind === "next") };
  const now = chipItems(answer, r.prompt);
  const before = r.after;
  const wb = before.filter((c) => c.kind !== "next");
  const wn = now.filter((c) => c.kind !== "next");
  widget.before += wb.length;
  widget.now += wn.length;
  bad.before += wb.filter((c) => /[GWF]/.test(c.judged || "")).length;
  // a widget chip still drawn now and judged G / W / F in the record (same label and prompt)
  bad.now += wn.filter((c) => wb.some((x) => x.label === c.label && x.prompt === c.prompt && /[GWF]/.test(x.judged || ""))).length;
  twins.before += sameStep(before) ? 1 : 0;
  twins.now += sameStep(now) ? 1 : 0;
  const show = (row) => row.map((c) => `${c.label}${c.kind === "next" ? "" : ` [${c.kind}]`}`).join(" · ") || "—";
  console.log(`${r.id}\n  before: ${show(before)}\n  now:    ${show(now)}`);
}
// chart chips (tools pass 02/12/2026): a series over time or a chart of a public source is never offered « En
// camembert » nor « Trie par valeur », nor the generic chart chips at all beside a card that has its own asks; a
// chart of the user's own categories keeps them
const CHART_CASES = [
  ["bitcoin (quote card + daily closes)", { widgets: [{ type: "quote", items: [{ name: "Bitcoin" }],
    asks: ["Bitcoin sur 1 an", "compare Bitcoin avec Ethereum"] }],
  charts: [{ type: "line", source: "data", rows: [["2026-06-02", 61000], ["2026-11-24", 88000], ["2026-11-25", 87000]] }] }, false],
  ["PIB France / Japon (World Bank, years)", { charts: [{ type: "line", source: "data", data_source: { label: "Banque mondiale" },
    rows: [["2010", 2645, 5759], ["2011", 2865, 6233], ["2025", 3211, 4186]] }] }, false],
  ["user's monthly figures (months)", { charts: [{ type: "bar", source: "request",
    rows: [["janvier", 120], ["février", 150], ["mars", 170]] }] }, false],
  ["user's categories (regions)", { charts: [{ type: "bar", source: "request",
    rows: [["Nord", 120], ["Sud", 90], ["Est", 70]] }] }, true],
]; // prettier-ignore
let chartBad = 0;
const GENERIC = /^(En camembert|Trie par valeur|Ajoute une série)$/;
for (const [name, answer, allowed] of CHART_CASES) {
  state.prefs.lang = "fr";
  const { mods } = await import("../birds/web/static/lazy.js");
  if (!mods.widgets) mods.widgets = await import("../birds/web/static/widgets.js").catch(() => null);
  const row = chipItems(answer, "");
  const generic = row.filter((c) => GENERIC.test(c.label)).length;
  const badHere = allowed ? 0 : row.filter((c) => /^(En camembert|Trie par valeur)$/.test(c.label) ||
    (answer.widgets && GENERIC.test(c.label)) || (answer.charts[0].source === "data" && GENERIC.test(c.label))).length;
  chartBad += badHere;
  console.log(`${name}\n  now:    ${row.map((c) => c.label).join(" · ") || "—"}${generic ? `  (${generic} generic)` : ""}`);
}
console.log(`\nchart chips that break a timeline or ignore the card's own asks: ${chartBad}`);

console.log(`\nwidget chips drawn: ${widget.before} -> ${widget.now}`);
console.log(`widget chips judged G/W/F in the record still drawn: ${bad.before} -> ${bad.now}`);
console.log(`rows where a widget chip repeats Bird's own step: ${twins.before} -> ${twins.now}`);
