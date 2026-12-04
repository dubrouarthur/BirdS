// « Zéro chiffre inventé », the pure part: the report the answer event carries (birds/harness/figures.py check),
// cleaned; where each figure sits in the painted answer; the counts of the « Vérifications faites » card; the next
// steps it offers. No DOM here (tests/js/figures.test.mjs).

export const STATUSES = ["found", "computed", "known", "unverified"];
/** green only for a figure Bird found or computed itself; a known date is neutral; never green for the rest */
export const GREEN = new Set(["found", "computed"]);
const KINDS = new Set(["number", "percent", "amount", "points", "quantity", "date", "month", "year", "time"]);
const ORIGINS = new Set(["calc", "table", "file", "tool", "request", "conversation", "answer"]);

const str = (v, n = 200) => (typeof v === "string" ? v.slice(0, n) : "");
const int = (v) => (Number.isInteger(v) && v >= 0 && v < 1e7 ? v : null);

function ref(v) {
  if (!v || typeof v !== "object" || typeof v.label !== "string" || !v.label.trim()) return null;
  return { label: str(v.label, 80), ...(typeof v.url === "string" && v.url ? { url: str(v.url, 400) } : {}) };
}

/** The server's report, checked field by field (it is saved with the conversation and read back later): null when
 * there is nothing to show. */
export function cleanFigures(raw) {
  if (!raw || typeof raw !== "object" || !Array.isArray(raw.items)) return null;
  const items = [];
  for (const it of raw.items.slice(0, 80)) {
    if (!it || typeof it !== "object" || !STATUSES.includes(it.status)) continue;
    const text = str(it.raw, 60);
    if (!text.trim()) continue;
    items.push({
      raw: text,
      status: it.status,
      kind: KINDS.has(it.kind) ? it.kind : "number",
      start: int(it.start),
      end: int(it.end),
      note: it.note === "arith" ? "arith" : "",
      origin: ORIGINS.has(it.origin) ? it.origin : "",
      label: str(it.label, 80),
      tool: str(it.tool, 40),
      line: str(it.line, 240),
      formula: str(it.formula, 160),
      page: int(it.page),
      n: int(it.n),
      url: str(it.url, 400),
      source: ref(it.source),
      license: ref(it.license),
    });
  }
  if (!items.some((i) => i.status !== "known")) return null;
  return { v: 1, items, omitted: int(raw.omitted) || 0 };
}

/** The counts of the card: ``ok`` of ``n`` figures checked (found or computed), and each status. */
export function figureCounts(fig) {
  const c = { found: 0, computed: 0, known: 0, unverified: 0 };
  for (const i of fig?.items || []) c[i.status] += 1;
  return { ...c, ok: c.found + c.computed, n: c.found + c.computed + c.unverified };
}

/** The card's groups, the figures to look at first: not verified, computed, found, known. A figure written twice
 * (in a sentence and again in a table) is listed once. */
export function figureGroups(fig) {
  const seen = new Set();
  const once = (fig?.items || []).filter((i) => {
    const key = [i.raw, i.status, i.label, i.page, i.formula].join("|");
    return !seen.has(key) && seen.add(key);
  });
  return ["unverified", "computed", "found", "known"]
    .map((s) => [s, once.filter((i) => i.status === s)])
    .filter(([, l]) => l.length);
}

const SPACE = /[\s    ]/g;
/** One space for every kind of space (« 3 412 € » in the report, « 3 412 € » once typeset): same length. */
export const flat = (s) => String(s).replace(SPACE, " ").replace(/[’]/g, "'");

/** Every place ``needle`` stands on its own in ``hay`` (never inside a longer number: « 12 » in « 2 412 »). */
function standalone(hay, needle, upto = Infinity) {
  const out = [];
  for (let at = hay.indexOf(needle); at >= 0 && at < upto; at = hay.indexOf(needle, at + 1))
    if (!/[\p{L}\p{N}]/u.test(hay[at - 1] || "") && !/\p{N}/u.test(hay[at + needle.length] || "")) out.push(at);
  return out;
}

/** The markdown source as the page marks its words: links and code blanked, as the page never marks a figure in
 * them (same length, so the server's positions hold). */
const visibleSource = (src) =>
  flat(src).replace(/```[\s\S]*?(?:```|$)|`[^`\n]*`|\[[^\]\n]*\]\([^)]*\)/g, (m) => " ".repeat(m.length));

/** Where each figure of the report sits in the answer's visible text, in order: [{i, start, end}]. ``source`` is
 * the answer's markdown, where the server read each figure (``start``): a figure is placed on the same occurrence of
 * its digits as there (« l'article 1500 », then « un loyer de 1500 € »: the second one). A figure the typesetting
 * changed beyond spaces (or that is gone) is skipped; the next ones are still placed. */
export function locate(text, items, source = "") {
  const hay = flat(text);
  const src = source ? visibleSource(source) : "";
  const out = [];
  let from = 0;
  items.forEach((it, i) => {
    const needle = flat(it.raw);
    if (!needle.trim()) return;
    const spots = standalone(hay, needle);
    // the n-th occurrence of these digits in the source is the n-th one on the page
    const nth = src && Number.isInteger(it.start) ? standalone(src, needle, it.start).length : -1;
    let at = nth >= 0 && spots[nth] !== undefined && spots[nth] >= from ? spots[nth] : -1;
    if (at < 0) at = spots.find((x) => x >= from) ?? -1;
    if (at < 0) return;
    out.push({ i, start: at, end: at + needle.length });
    from = at + needle.length;
  });
  return out;
}

/** Underlined in the answer: every figure but the years Bird found or did not count (« en 2025 » underlined in
 * every sentence is clutter); the card still lists them. */
export const underlined = (item) => !(item.kind === "year" && item.status !== "unverified");

/** Where a figure comes from, in words: « Calculatrice Bird · page 2 » (the label is the server's, never the model's). */
export function whereOf(item, t) {
  return [item.label, item.page ? t("fig.page", { n: item.page }) : ""].filter(Boolean).join(" · ");
}

/** What a screen reader hears on a marked figure. */
export function ariaOf(item, t) {
  const where = whereOf(item, t);
  return t("fig.aria", { raw: item.raw, status: t(`fig.status.${item.status}`), where: where || "—" });
}

/** The figures left out of the card's list (a long answer: the first 80 are listed). */
export const omittedOf = (fig) => (Number.isInteger(fig?.omitted) && fig.omitted > 0 ? fig.omitted : 0);

/** The next steps the card offers when figures were not found: source them, compute them with a tool, or take them
 * out. The figures named are the answer's own (the report quotes them as written). */
export function figureChips(fig, t) {
  const loose = [...new Set((fig?.items || []).filter((i) => i.status === "unverified").map((i) => i.raw))].slice(0, 4);
  if (!loose.length) return [];
  const figs = loose.join(", ");
  return [
    { kind: "source", label: t("fig.chip.source"), prompt: t("fig.chip.source.prompt", { figs }) },
    { kind: "compute", label: t("fig.chip.compute"), prompt: t("fig.chip.compute.prompt", { figs }) },
    { kind: "drop", label: t("fig.chip.drop"), prompt: t("fig.chip.drop.prompt", { figs }) },
  ];
}
