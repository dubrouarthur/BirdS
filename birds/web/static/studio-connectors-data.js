// The connector library of Bird AI Studio, its logic without the page (tests/js/studio-connectors.test.mjs): search
// and categories, a card's badges, what a listing allows, the tools pre-checked for an agent, the size the tools add
// to a prompt. The catalogue comes from the server (birds/web/studio/connectors.json, reviewed); an entry is only a
// suggested address: connecting it is the pasted-URL flow, with the same rules.

import { LIMITS, findServerByUrl } from "./studio-data.js";

const fold = (s) => String(s ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const pick = (both, lang) => (both ? both[lang === "en" ? "en" : "fr"] || both.fr || "" : "");

/** A text of the catalogue in the person's language (French first). */
export const text = pick;

export const categoryLabel = (catalogue, id, lang) => pick((catalogue?.categories || []).find((c) => c.id === id), lang);

const matcher = (catalogue, query, lang) => {
  const words = fold(query).split(/\s+/).filter(Boolean);
  if (!words.length) return () => true;
  return (c) => {
    const hay = fold([c.name, c.publisher, pick(c.description, lang), categoryLabel(catalogue, c.category, lang)].join(" "));
    return words.every((w) => hay.includes(w));
  };
};

/** What the status filter keeps: every entry, those Bird connects today, or those coming soon. */
export const STATUSES = ["all", "available", "soon"];
const statusOk = (c, status) => status === "available" ? !isSoon(c) : status === "soon" ? isSoon(c) : true;

/** The entries a search, a category and a status keep, in catalogue order: every word must be found in the name, the
 *  publisher, the description or the category (accents and case ignored). */
export function filterConnectors(catalogue, { query = "", category = "", status = "all", lang = "fr" } = {}) {
  const hit = matcher(catalogue, query, lang);
  return (catalogue?.connectors || []).filter((c) => (!category || c.category === category) && statusOk(c, status) && hit(c));
}

/** The categories to offer as chips: those of the catalogue that have at least one entry. */
export const categoriesOf = (catalogue) => (catalogue?.categories || []).filter((c) => (catalogue.connectors || []).some((x) => x.category === c.id));

/** The counts beside each filter, faceted: a category's count follows the search and the status (not the category
 *  chosen), a status's count follows the search and the category. {all, categories: {id: n}, status: {all, available,
 *  soon}}. */
export function facets(catalogue, { query = "", category = "", status = "all", lang = "fr" } = {}) {
  const hit = matcher(catalogue, query, lang);
  const found = (catalogue?.connectors || []).filter(hit);
  const categories = {};
  let all = 0;
  for (const c of found)
    if (statusOk(c, status)) {
      all++;
      categories[c.category] = (categories[c.category] || 0) + 1;
    }
  const inCat = found.filter((c) => !category || c.category === category);
  const available = inCat.filter((c) => !isSoon(c)).length;
  return { all, categories, status: { all: inCat.length, available, soon: inCat.length - available } };
}

/** The orders the library offers: the catalogue's (what connects first, then what answered, then the rest), by name,
 *  by publisher. Names compare as the person reads them (accents, case and numbers). */
export const SORTS = ["recommended", "name", "publisher"];
export function sortConnectors(list, sort = "recommended", lang = "fr") {
  if (sort !== "name" && sort !== "publisher") return [...(list || [])];
  const coll = new Intl.Collator(lang === "en" ? "en" : "fr", { sensitivity: "base", numeric: true });
  const key = sort === "publisher" ? (c) => [c.publisher, c.name] : (c) => [c.name, c.publisher];
  return [...(list || [])].sort((a, b) => {
    const [x, y] = [key(a), key(b)];
    return coll.compare(x[0], y[0]) || coll.compare(x[1], y[1]);
  });
}

/** How many cards a page draws at first, then at each « Voir plus » (hundreds of entries, a phone included). */
export const PAGE = 24;
/** The cards drawn and how many wait behind « Voir plus ». */
export function pageOf(list, limit = PAGE) {
  const n = Math.max(PAGE, Number(limit) || PAGE);
  return { shown: (list || []).slice(0, n), rest: Math.max(0, (list || []).length - n) };
}

/** The entries shown first (« À la une »), in the catalogue's chosen order: an editorial choice, never a measure. */
export const featuredOf = (catalogue) => (catalogue?.featured || []).map((id) => (catalogue.connectors || []).find((c) => c.id === id)).filter(Boolean);

/** Is the library at rest (no search, no filter, the default order)? Then « À la une » is shown above the grid. */
export const atRest = ({ query = "", category = "", status = "all", sort = "recommended" } = {}) => !String(query).trim() && !category && status === "all" && sort === "recommended";

/** The places logos may come from (docs/MCP.md « Logos de la bibliothèque »), in the order the credits name them. */
export const LOGO_SOURCES = ["simple-icons", "svg-logos", "lobe-icons", "thesvg", "site"];

/** The sources the catalogue's logos actually come from, in that order: the footer credits these, and only these
 *  (no « sites des éditeurs » while no logo was taken from one). */
export const logoSources = (catalogue) => LOGO_SOURCES.filter((s) => (catalogue?.connectors || []).some((c) => c?.icon?.source === s));

/** Where a logo comes from, as codes the page words: [source, licence] (licence "" when none is recorded), or null
 *  when the publisher has no logo yet (its monogram is drawn). Simple Icons' « custom » (a brand's own terms) is
 *  worded like a trademark: never a bare code on the sheet. */
export function logoCredit(c) {
  const i = c?.icon;
  if (!i || !i.source) return null;
  return [i.source, i.source === "site" ? hostOf(i.url) : i.license === "custom" ? "trademark" : i.license || ""];
}

/** Does connecting need a token typed by the person? (a token may also be optional: ``optionalToken``) */
export const needsToken = (c) => c?.auth?.kind === "bearer" || c?.auth?.kind === "header";
export const optionalToken = (c) => c?.auth?.kind === "none" && c?.auth?.optional_token === true;
export const isSoon = (c) => c?.status !== "available";
/** An address harvested (registry or vendor docs) that no handshake has reached yet. */
export const isUnverified = (c) => c?.verified?.result === "unverified";

/** Why a « soon » entry waits, as a code the page words: the address is not checked yet, the server only speaks the
 *  older SSE transport, it asks for OAuth, or its listing is open but its calls act on a private account. */
export function soonReason(c) {
  if (!isSoon(c)) return "";
  if (isUnverified(c)) return "unverified";
  if (c?.transport === "sse") return "sse";
  return c?.auth?.kind === "oauth" ? "oauth" : "account";
}

/** The key of the verification line: « Vérifié le … » once a handshake was made, else « Relevé le … ». */
export const verifiedKey = (c) => (isUnverified(c) ? "studio.lib.unverified" : "studio.lib.verified");

/** A card's badges, as codes the page words: « bientôt », « sans compte », « jeton », « lecture seule ».
 *  « lecture seule » only when the verified listing had every tool declared read-only by the server. */
export function badgesOf(c) {
  if (isSoon(c)) return ["soon"];
  const out = [needsToken(c) ? "token" : "free"];
  const v = c.verified || {};
  if (v.tools > 0 && v.read_only === v.tools) out.push("readonly");
  return out;
}

/** The server of the person's library this entry is already connected as (same address), or null. */
export const connectedAs = (servers, c) => (c?.url ? findServerByUrl(servers || [], c.url) : null) || null;

/** The server record a connector is saved as: the pasted-URL shape, nothing more. A typed token goes in
 *  « Authorization: Bearer » unless the entry names a header of its own. */
export function serverFor(c, id, hasToken = false) {
  const kind = needsToken(c) ? c.auth.kind : hasToken ? "bearer" : "none";
  return { id, label: String(c.name || "").slice(0, 40), url: c.url, auth: { kind, ...(kind === "header" ? { header: c.auth.header } : {}) }, tools: [] };
}

/** What a live listing allows: {total, read, write, unsupported, kind} with kind « all_read », « mixed » or
 *  « no_read » (no tool declares itself read-only: Bird asks before every call). */
export function permissionsOf(tools) {
  const list = tools || [];
  const read = list.filter((x) => x.read_only).length;
  const total = list.length;
  return { total, read, write: total - read, unsupported: list.filter((x) => !x.supported).length, kind: !total ? "none" : read === total ? "all_read" : read ? "mixed" : "no_read" };
}

/** The room an agent has left for MCP tools, this server's own picks not counted (8 per agent). */
export const roomFor = (agent, serverId) => Math.max(0, LIMITS.mcpTools - (agent?.mcp || []).filter((m) => m.server !== serverId).reduce((n, m) => n + (m.tools?.length || 0), 0));

/** The tools checked when a connector is opened from an agent: the read-only ones the model can use, in the
 *  server's order, up to the room left. Tools that write stay unchecked (the person's choice). */
export function defaultPicks(tools, room = LIMITS.mcpTools) {
  const out = [];
  for (const x of tools || []) if (x.supported && x.read_only && out.length < room) out.push(x.name);
  return out;
}

const cut = (s, n) => String(s ?? "").replace(/\s+/g, " ").trim().slice(0, n);
const compact = (node, depth = 0) => {
  if (Array.isArray(node)) return node.slice(0, 32).map((v) => compact(v, depth + 1));
  if (!node || typeof node !== "object") return node;
  const out = {};
  for (const [k, v] of Object.entries(node)) {
    if (depth > 0 && (k === "examples" || k === "$comment" || k === "title")) continue;
    out[k] = k === "description" && typeof v === "string" ? cut(v, 120) : compact(v, depth + 1);
  }
  return out;
};

/** Tokens one tool adds to every turn's prompt, estimated the way scripts/studio_prompt_size.py does (characters
 *  of its entry in the tool block / 3.5): the name, 240 characters of description, its argument schema with
 *  descriptions cut at 120 (birds/web/studio/mcp.py model_schema). An estimate, said as such in the page. */
export function toolTokens(tool) {
  const entry = { type: "function", function: { name: tool.name, description: cut(tool.description || tool.title || tool.name, 240), parameters: compact(tool.input_schema || { type: "object", properties: {} }) } };
  return Math.round(JSON.stringify(entry).length / 3.5);
}

/** Estimated tokens for the tools named (rounded to the ten: it is an estimate). */
export function tokensFor(tools, names) {
  const want = new Set(names || []);
  const sum = (tools || []).filter((x) => want.has(x.name)).reduce((n, x) => n + toolTokens(x), 0);
  return Math.round(sum / 10) * 10;
}

/** The verification date in the person's language (« 9 décembre 2026 »), or "" when it cannot be read. */
export function verifiedDate(c, lang = "fr") {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(c?.verified?.date || "");
  if (!m) return "";
  const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
  return new Intl.DateTimeFormat(lang === "en" ? "en-GB" : "fr-FR", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }).format(d);
}

/** A link of the catalogue the page may open: https only (the server validated it too), else "". */
export function safeLink(url) {
  try {
    const u = new URL(url);
    return u.protocol === "https:" && !u.username && !u.password ? u.href : "";
  } catch {
    return "";
  }
}

export const hostOf = (url) => {
  try {
    return new URL(url).host;
  } catch {
    return "";
  }
};
