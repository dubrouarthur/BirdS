// The chat's MCP connectors, page side, without the DOM (tests/js/connectors.test.mjs): the records this browser keeps
// (signed out: each with its SEALED secret only, made by the server; never a token in clear), what a chat request
// sends, the server's ``connectors`` event, and the « Connecteur » card's facts. The server checks everything again
// (birds/web/studio/chat_connectors.py): this only keeps the page tidy.

export const KEY = "bird.connectors"; // signed out: [{id, label, url, auth, about, tools, sealed?}]
export const ACCOUNT_KEY = "bird.connectors.account"; // signed in: {owner, n}, how many the account had last time
export const DONE_KEY = "bird.connectors.done"; // the authorization tab tells this one: {id, label, at}
export const MAX = 20;
const AUTH = new Set(["none", "bearer", "header", "oauth"]);
const SOURCES = new Set(["bird", "registry", "address"]);
const ID = /^c-[0-9a-f]{16}$/;
const SEALED = /^[A-Za-z0-9_.~-]{20,24000}$/;

/** Set by app.js: the request headers (access code, mode) and who is signed in (an e-mail, or null). */
export const hooks = { headers: () => ({ "Content-Type": "application/json" }), owner: () => null };

const str = (v, n) => (typeof v === "string" ? v.replace(/[\u0000-\u001f\u007f]/g, " ").trim().slice(0, n) : "");

/** The host of an address, or "" (never throws). */
export function hostOf(url) {
  try {
    const u = new URL(String(url || ""));
    return u.protocol === "https:" ? u.hostname : "";
  } catch {
    return "";
  }
}

/** A record as this browser may keep it, or null. */
export function cleanRecord(r) {
  if (!r || typeof r !== "object" || !ID.test(String(r.id || ""))) return null;
  const url = str(r.url, 300);
  if (!hostOf(url)) return null;
  const kind = AUTH.has(r.auth?.kind) ? r.auth.kind : "none";
  const header = kind === "header" ? str(r.auth?.header, 40) : "";
  if (kind === "header" && !/^[A-Za-z0-9][A-Za-z0-9-]{0,39}$/.test(header)) return null;
  const about = r.about && typeof r.about === "object" ? r.about : {};
  const tools = Array.isArray(r.tools)
    ? r.tools.filter((x) => x && typeof x === "object" && typeof x.name === "string").slice(0, 64)
    : [];
  const out = {
    id: r.id,
    label: str(r.label, 40) || hostOf(url),
    url,
    auth: { kind, ...(header ? { header } : {}) },
    about: {
      publisher: str(about.publisher, 60),
      source: SOURCES.has(about.source) ? about.source : "address",
      registry: str(about.registry, 120),
    },
    tools,
  };
  if (typeof r.sealed === "string" && SEALED.test(r.sealed)) out.sealed = r.sealed;
  return out;
}

/** The records kept in this browser (``storage``: localStorage or a stand-in with getItem / setItem). */
export function readLocal(storage) {
  try {
    const raw = JSON.parse(storage.getItem(KEY) || "[]");
    return Array.isArray(raw) ? raw.map(cleanRecord).filter(Boolean).slice(0, MAX) : [];
  } catch {
    return [];
  }
}

export function writeLocal(storage, list) {
  try {
    const clean = list.map(cleanRecord).filter(Boolean).slice(0, MAX);
    if (clean.length) storage.setItem(KEY, JSON.stringify(clean));
    else storage.removeItem(KEY);
    return clean;
  } catch {
    return list; // a private window: the connector lasts as long as the page
  }
}

/** ``list`` with ``rec`` in it: the same id replaced, else first. */
export function upsert(list, rec) {
  const r = cleanRecord(rec);
  if (!r) return list;
  return [r, ...list.filter((x) => x.id !== r.id)].slice(0, MAX);
}

export const without = (list, id) => list.filter((x) => x.id !== id);

/** The signed-in count, for this owner only (another person on a shared computer reads 0). */
export function accountCount(storage, owner) {
  try {
    const v = JSON.parse(storage.getItem(ACCOUNT_KEY) || "null");
    return v && owner && v.owner === owner ? Math.max(0, Number(v.n) || 0) : 0;
  } catch {
    return 0;
  }
}

export function setAccountCount(storage, owner, n) {
  try {
    if (owner) storage.setItem(ACCOUNT_KEY, JSON.stringify({ owner, n: Math.max(0, Math.min(MAX, Number(n) || 0)) }));
  } catch {
    /* storage off */
  }
}

/** What a chat request carries: the account's (the server reads them) or this browser's records, or nothing. */
export function payload({ owner, local, count }) {
  if (owner) return count > 0 ? { connectors: { account: true } } : {};
  return local.length ? { connectors: { items: local } } : {};
}

/** The server's ``connectors`` event: tool labels for the steps, refreshed sealed values to keep, and what to say. */
export function applyEvent(list, event) {
  const labels = {};
  for (const [name, label] of Object.entries(event?.tools || {}))
    if (typeof label === "string" && /^[A-Za-z0-9_-]{1,64}$/.test(name)) labels[name] = label.slice(0, 120);
  let changed = false;
  const sealed = event?.sealed && typeof event.sealed === "object" ? event.sealed : {};
  const next = list.map((r) => {
    const s = sealed[r.id];
    if (typeof s === "string" && SEALED.test(s) && s !== r.sealed) {
      changed = true;
      return { ...r, sealed: s };
    }
    return r;
  });
  const names = (v) => (Array.isArray(v) ? v.map((x) => str(x, 40)).filter(Boolean).slice(0, 8) : []);
  return { list: next, changed, labels, unavailable: names(event?.unavailable), expired: names(event?.expired) };
}

// ------------------------------------------------------------------ the card

// a logo of Bird's own directory (static/connectors/icons, connector-tile.js draws it): a file name, never an address
const ICON_FILE = /^(si|logos|lobe|tsvg|site)-[a-z0-9][a-z0-9-]{0,56}\.(svg|png|webp)$/;

/** A candidate's logo as the card may draw it, or null (the monogram is drawn). */
export function iconOf(icon) {
  if (!icon || typeof icon !== "object" || !ICON_FILE.test(String(icon.file || ""))) return null;
  const kind = icon.kind === "glyph" && icon.file.endsWith(".svg") ? "glyph" : icon.kind === "image" ? "image" : "";
  return kind ? { file: icon.file, kind, ...(kind === "glyph" && /^[0-9A-Fa-f]{6}$/.test(String(icon.color || "")) ? { color: icon.color } : {}) } : null;
}

/** The card's candidates as the page draws them (a stored conversation, an older server: checked again). */
export function candidates(w) {
  return (Array.isArray(w?.candidates) ? w.candidates : [])
    .filter((c) => c && typeof c === "object")
    .slice(0, 4)
    .map((c) => ({
      name: str(c.name, 40) || str(c.host, 40) || "MCP",
      publisher: str(c.publisher, 60),
      monogram: (str(c.monogram, 2) || str(c.name, 1) || "M").toUpperCase(),
      icon: iconOf(c.icon),
      host: str(c.host, 80) || hostOf(c.url),
      url: str(c.url, 300),
      auth: ["none", "bearer", "header", "oauth", "unknown"].includes(c.auth) ? c.auth : "unknown",
      header: str(c.header, 40),
      optional: !!c.optional_token,
      description: str(c.description, 240),
      sends: str(c.sends, 300),
      source: SOURCES.has(c.source) ? c.source : "address",
      verified: /^\d{4}-\d{2}-\d{2}$/.test(String(c.verified || "")) ? c.verified : "",
      tools: Number.isInteger(c.tools) ? c.tools : null,
      readOnly: Number.isInteger(c.read_only) ? c.read_only : null,
      docs: /^https:\/\/[^\s"<>]+$/.test(String(c.docs || "")) ? String(c.docs).slice(0, 200) : "",
      repo: /^https:\/\/[^\s"<>]+$/.test(String(c.repo || "")) ? String(c.repo).slice(0, 200) : "",
      tokenUrl: /^https:\/\/[^\s"<>]+$/.test(String(c.token_url || "")) ? String(c.token_url).slice(0, 300) : "",
      tokenNote: str(c.token_note, 300),
      token: typeof c.token === "string" ? c.token : "",
      state: c.refused ? "refused" : c.linked ? "linked" : c.token ? "ready" : "shown",
      why: str(c.why, 300),
    }));
}

/** The person's connectors the card knows (``mine``, never a secret). */
export function mineOf(w) {
  return (Array.isArray(w?.mine) ? w.mine : [])
    .filter((c) => c && ID.test(String(c.id || "")))
    .slice(0, MAX)
    .map((c) => ({ id: c.id, label: str(c.label, 40), host: str(c.host, 80), auth: AUTH.has(c.auth) ? c.auth : "none" }));
}

/** The card's mode: add | suggest | remove | list. */
export function modeOf(w) {
  if (w?.mode === "remove" || w?.mode === "list") return w.mode;
  return w?.suggest ? "suggest" : "add";
}

/** The access line's key (i18n) for a candidate or a record. */
export function authKey(c) {
  if (c.auth === "none" && c.optional) return "cn.auth.optional";
  return `cn.auth.${c.auth}`;
}

/** The tools line: [key, vars] — known only for Bird's checked catalogue, else after connecting. */
export function toolsKey(c) {
  if (c.tools === null || c.tools <= 0) return ["cn.tools.later", {}];
  if (c.readOnly !== null && c.readOnly === c.tools) return ["cn.tools.ro", { n: c.tools }];
  return [c.tools === 1 ? "cn.tools.one" : "cn.tools.n", { n: c.tools }];
}

/** A catalogue date (YYYY-MM-DD) as the person reads it (« 9 décembre 2026 », "9 December 2026"); the ISO text when
 *  no language is given or the date cannot be read. */
export function dateText(iso, lang) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || ""));
  if (!m || !lang) return String(iso || "");
  const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
  if (d.getUTCMonth() !== +m[2] - 1 || d.getUTCDate() !== +m[3]) return String(iso); // « 2026-13-45 » does not roll over
  return new Intl.DateTimeFormat(lang === "en" ? "en-GB" : "fr-FR", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }).format(d);
}

/** The source line: [key, vars]; with ``lang`` the date is written out (the card is read, not parsed). */
export function sourceKey(c, lang) {
  if (c.source === "bird") return ["cn.source.bird", { date: dateText(c.verified, lang) }];
  return [`cn.source.${c.source}`, {}];
}

/** The card as text (copy, export): names, addresses and what each needs; never a token. */
export function connectorText(w, tr, markdown = false) {
  const mode = modeOf(w);
  const head = tr(mode === "remove" ? "cn.title.remove" : mode === "list" ? "cn.title.list" : "cn.title.many");
  const lines = [markdown ? `**${head}**` : head];
  if (mode === "remove" || mode === "list") {
    const mine = mode === "remove" ? mineOf({ mine: w.match }) : mineOf(w);
    for (const c of mine) lines.push(`- ${c.label} (${c.host})`);
    if (!mine.length) lines.push(tr(mode === "remove" ? "cn.remove.none" : "cn.mine.none", { q: str(w.query, 60) }));
    return lines.join("\n");
  }
  for (const c of candidates(w)) {
    if (c.state === "refused") {
      lines.push(`- ${c.host} : ${tr("cn.refused")}${c.why ? ` (${c.why})` : ""}`);
      continue;
    }
    lines.push(`- ${c.name}${c.publisher ? ` · ${c.publisher}` : ""} · ${c.host} · ${tr(authKey(c))}`);
  }
  return lines.join("\n");
}

/** The callback page's record (meta content), or null. */
export function doneRecord(content) {
  try {
    const raw = JSON.parse(String(content || ""));
    if (raw && raw.account === true && ID.test(String(raw.id || ""))) return { id: raw.id, account: true };
    return cleanRecord(raw);
  } catch {
    return null;
  }
}
