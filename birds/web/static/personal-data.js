// ChatGPT-level basics, pure logic (node tests: tests/js/personal.test.mjs); personal.js draws them.
//   - « Instructions personnalisées »: two fields kept in the browser prefs, sent with each message when on
//   - « Conversation temporaire »: never written to this browser (localStorage, IndexedDB), gone on reload
//   - « Épingler » / « Archiver »: flags on the sidebar index entries (bird.convs), pinned on top, archived apart
//   - « Lire à voix haute »: the answer as plain sentences, read by an ON-DEVICE voice only (localService)

export const MAX_CHARS = 1500; // per field: the form's maxlength, the API's cap (birds/web/server.py PersonalIn)

// ------------------------------------------------------------------ custom instructions

/** The prefs' instructions, always well formed: {on, about, style}, each text capped. */
export function readCustom(prefs) {
  const raw = prefs && typeof prefs.custom === "object" && prefs.custom ? prefs.custom : {};
  const text = (v) => String(typeof v === "string" ? v : "").slice(0, MAX_CHARS);
  return { on: raw.on !== false, about: text(raw.about), style: text(raw.style) };
}

/** What a request carries: {personal: {about, style, voice, hints}} with what is set, else {}. The free instructions
 * when they are on and say something; « Votre ton » (typed fields) whenever one is set, a temporary chat included;
 * the accepted defaults and one proposal candidate (personal-data.js « Vos habitudes ») never in a temporary chat. */
export function customPayload(prefs, { temp = false, candidate = "" } = {}) {
  const c = readCustom(prefs);
  const about = c.on ? c.about.trim() : "";
  const style = c.on ? c.style.trim() : "";
  const voice = voicePayload(prefs);
  const hints = temp ? null : hintsPayload(prefs, candidate);
  if (!about && !style && !voice && !hints) return {};
  return { personal: { about, style, ...(voice ? { voice } : {}), ...(hints ? { hints } : {}) } };
}

// ------------------------------------------------------------------ « Votre ton » (docs/PERSONALIZATION.md)

/** The typed fields; the first value of each list is the neutral one (no line in the prompt). Same lists as
 * birds/harness/personal.py VOICE_ENUMS and the server's VoiceIn. */
export const VOICE = {
  address: ["auto", "tu", "vous"],
  length: ["balanced", "short", "detailed"],
  layout: ["auto", "bullets", "prose"],
  emoji: ["auto", "none", "some"],
  warmth: ["neutral", "warm", "direct", "formal"],
};
export const VOICE_TEXT = ["name", "audience"];
export const MAX_NAME = 40;

const cleanName = (v) =>
  String(typeof v === "string" ? v : "")
    .replace(/[^\p{L}\p{N} '’.-]/gu, "")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, MAX_NAME);

/** The tone as stored (bird.prefs.voice), always well formed: every field, unknown values back to neutral. */
export function readVoice(prefs) {
  const raw = prefs && typeof prefs.voice === "object" && prefs.voice ? prefs.voice : {};
  const out = {};
  for (const [k, values] of Object.entries(VOICE)) out[k] = values.includes(raw[k]) ? raw[k] : values[0];
  for (const k of VOICE_TEXT) out[k] = cleanName(raw[k]);
  out.prov = raw.prov && typeof raw.prov === "object" ? { ...raw.prov } : {};
  return out;
}

/** Only the non-neutral fields (what a request carries), or null when the tone is untouched. */
export function voicePayload(prefs) {
  const v = readVoice(prefs);
  const out = {};
  for (const [k, values] of Object.entries(VOICE)) if (v[k] !== values[0]) out[k] = v[k];
  for (const k of VOICE_TEXT) if (v[k]) out[k] = v[k];
  return Object.keys(out).length ? out : null;
}

/** A new prefs object with one field of the tone set, and who set it (« you », or « confirmed »: a proposal accepted). */
export function setVoice(prefs, key, value, src = "you", now = Date.now(), origin = null) {
  const v = readVoice(prefs);
  if (VOICE[key] && !VOICE[key].includes(value)) return prefs;
  v[key] = VOICE_TEXT.includes(key) ? cleanName(value) : value;
  v.prov = { ...v.prov, [key]: { src, at: now, ...(origin ? { origin } : {}) } };
  return { ...prefs, voice: v };
}

/** The live preview of « Votre ton », drawn from the same templates as the prompt (no model call). */
export const PREVIEW = {
  fr: {
    hello: { auto: "Bonjour", tu: "Salut", vous: "Bonjour" },
    lead: {
      neutral: "Voici l'essentiel",
      warm: "Avec plaisir ! Voici l'essentiel",
      direct: "L'essentiel",
      formal: "Veuillez trouver ci-dessous l'essentiel",
    },
    you: { auto: "vous", tu: "tu", vous: "vous" },
    points: ["le contrat fixe la durée", "la période d'essai est plus courte", "la prime de précarité s'ajoute"],
    more: "Exemple : un remplacement de six mois.",
    emoji: "",
  },
  en: {
    hello: { auto: "Hello", tu: "Hello", vous: "Hello" },
    lead: { neutral: "Here is the gist", warm: "Happy to help! Here is the gist", direct: "The gist", formal: "Please find the gist below" },
    you: { auto: "you", tu: "you", vous: "you" },
    points: ["the contract sets the term", "the trial period is shorter", "an end-of-contract bonus is added"],
    more: "Example: a six-month replacement.",
    emoji: "",
  },
};

export function previewText(voice, lang = "fr") {
  const L = PREVIEW[lang === "en" ? "en" : "fr"];
  const v = { ...readVoice({ voice }) };
  const name = v.name ? ` ${v.name}` : "";
  const hello = `${L.hello[v.address]}${name}.`;
  const lead = `${L.lead[v.warmth]}${v.layout === "prose" ? "" : " :"}`;
  const pts = v.length === "short" ? L.points.slice(0, 2) : L.points;
  const body =
    v.layout === "prose"
      ? ` ${pts.join(", ")}.`
      : `\n${pts.map((p) => `• ${p}`).join("\n")}`;
  const more = v.length === "detailed" ? `\n${L.more}` : "";
  return `${hello} ${lead}${body}${more}${v.emoji === "some" ? L.emoji : ""}`;
}

// ------------------------------------------------------------------ accepted defaults (« Vos habitudes »)

const themes = {
  corporate: ["Entreprise", "Corporate"], forest: ["Forêt", "Forest"], warm: ["Chaleureux", "Warm"],
  night: ["Nuit", "Night"], modern: ["Moderne", "Modern"], atlas: ["Atlas", "Atlas"],
  iris: ["Iris", "Iris"], print: ["Presse", "Press"], rosewood: ["Palissandre", "Rosewood"],
  tide: ["Marée", "Tide"], citron: ["Citron", "Citron"], sienna: ["Sienne", "Sienna"],
  lagoon: ["Lagon", "Lagoon"], alpine: ["Alpin", "Alpine"], dune: ["Dune", "Dune"],
  prism: ["Prisme", "Prism"], signal: ["Signal", "Signal"], linen: ["Lin", "Linen"],
  orchid: ["Orchidée", "Orchid"], copper: ["Cuivre", "Copper"],
};
export const DECK_THEMES = Object.keys(themes);
export function themeNames(prefix, lang) {
  return Object.fromEntries(DECK_THEMES.map(id => [prefix + ".theme." + id, themes[id][lang === "fr" ? 0 : 1]]));
}

export const REFLEXION_DEFAULTS = ["hirondelle", "faucon", "chouette"];

export function readDefaults(prefs) {
  const raw = prefs && typeof prefs.defaults === "object" && prefs.defaults ? prefs.defaults : {};
  return {
    theme_deck: DECK_THEMES.includes(raw.theme_deck) ? raw.theme_deck : null,
    reflexion: REFLEXION_DEFAULTS.includes(raw.reflexion) ? raw.reflexion : null,
    prov: raw.prov && typeof raw.prov === "object" ? { ...raw.prov } : {},
  };
}

export function setDefault(prefs, key, value, src = "confirmed", now = Date.now()) {
  const d = readDefaults(prefs);
  d[key] = value;
  if (value === null) delete d.prov[key];
  else d.prov = { ...d.prov, [key]: { src, at: now } };
  return { ...prefs, defaults: d };
}

/** The accepted defaults a request carries ({theme_deck}) and the one proposal candidate, or null. */
export function hintsPayload(prefs, candidate = "") {
  const d = readDefaults(prefs);
  const out = {};
  if (d.theme_deck && d.theme_deck !== "corporate") out.theme_deck = d.theme_deck;
  if (candidate) out.candidate = candidate;
  return Object.keys(out).length ? out : null;
}

/** « 1 234 / 1 500 »: what the counter under a field says, and when it warns (the last 10 %). */
export function counter(text, lang = "fr") {
  const n = String(text || "").length;
  const fmt = (x) => new Intl.NumberFormat(lang === "en" ? "en-GB" : "fr-FR").format(x);
  return { text: `${fmt(n)} / ${fmt(MAX_CHARS)}`, near: n >= MAX_CHARS * 0.9, n };
}

// ------------------------------------------------------------------ temporary chat

/** A conversation that must never be written to this browser. */
export const isTemp = (conv) => !!conv?.temp;

/** The temporary switch: on an empty chat (to turn it on), and all along a temporary one (pressed: its way out). */
export const tempSwitchShown = (conv, view) =>
  view === "chat" && !!conv && (!(conv.turns || []).length || isTemp(conv));

// ------------------------------------------------------------------ pin and archive (the sidebar index)

/** The index entry kept by saveConv: the pin and the archive survive a save; a new message takes it out of the
 * archive (the person is using it again), as ChatGPT does. The synced workspace's marks survive too (workspace.js):
 * whose account it belongs to (own), the server's revision (rev), « this device only » (device) and the flags' clock;
 * dropping them would send a conversation the person kept on this device, or one of another account. */
export function keepFlags(prev, entry) {
  const out = { ...entry };
  for (const k of ["own", "rev", "device", "flagsAt"]) if (prev?.[k] !== undefined && prev[k] !== null) out[k] = prev[k];
  if (prev?.pin) out.pin = prev.pin;
  if (prev?.arch && !(entry.n > (prev.n || 0))) out.arch = prev.arch;
  return out;
}

/** A copy of the index with one entry's flag set (a timestamp) or removed. Archiving unpins. */
export function setFlag(convs, id, flag, on, now = Date.now()) {
  return (convs || []).map((c) => {
    if (c.id !== id) return c;
    const out = { ...c };
    if (on) out[flag] = now;
    else delete out[flag];
    if (flag === "arch" && on) delete out.pin;
    return out;
  });
}

/** The sidebar's sections: « Épinglées » first (last pinned on top), then by date; archived ones are not listed. */
export function sideGroups(items, startOfToday, day = 86_400_000) {
  const live = (items || []).filter((c) => !c.arch);
  const rest = live.filter((c) => !c.pin);
  return [
    ["pz.side.pinned", live.filter((c) => c.pin).sort((a, b) => b.pin - a.pin)],
    ["side.today", rest.filter((c) => c.updated >= startOfToday)],
    ["side.week", rest.filter((c) => c.updated < startOfToday && c.updated >= startOfToday - 7 * day)],
    ["side.older", rest.filter((c) => c.updated < startOfToday - 7 * day)],
  ].filter(([, g]) => g.length);
}

/** The archived conversations, last archived first. */
export const archived = (convs) => (convs || []).filter((c) => c.arch).sort((a, b) => b.arch - a.arch);

// ------------------------------------------------------------------ read aloud

/** The answer as a voice should read it: no code, no table pipes, no Markdown, no citation marks, no URL. */
export function speechText(md) {
  let s = String(md || "");
  s = s.replace(/```[\s\S]*?(?:```|$)/g, " ").replace(/~~~[\s\S]*?(?:~~~|$)/g, " "); // code blocks
  s = s.replace(/\$\$[\s\S]*?\$\$/g, " ").replace(/\\\[[\s\S]*?\\\]/g, " "); // display math
  s = s.replace(/`([^`\n]*)`/g, "$1"); // inline code: its words
  s = s.replace(/!\[([^\]]*)\]\([^)]*\)/g, "$1"); // images: their alt text
  s = s.replace(/\[([^\]]+)\]\((?:[^()]|\([^)]*\))*\)/g, "$1"); // links: their text
  s = s.replace(/https?:\/\/\S+/g, " "); // bare URLs
  s = s.replace(/\[\d+(?:\s*[,–-]\s*\d+)*\]/g, ""); // citation marks [1], [2, 3]
  s = s.replace(/<[^>]+>/g, " "); // stray HTML
  s = s
    .split("\n")
    .filter((line) => !/^\s*\|?\s*:?-{3,}/.test(line)) // table separators
    .map((line) =>
      line
        .replace(/^\s{0,3}#{1,6}\s+(.*)$/, "$1.") // headings: a sentence
        .replace(/^\s*>\s?/, "") // quotes
        .replace(/^\s*(?:[-*+•]|\d+[.)])\s+/, "") // list markers
        .replace(/\s*\|\s*/g, ", ") // table cells
        .replace(/^,\s*|,\s*$/g, ""),
    )
    .join("\n");
  s = s.replace(/(\*\*|__|\*|_|~~)(?=\S)([\s\S]*?\S)\1/g, "$2"); // emphasis
  s = s.replace(/^\s*[-*_]{3,}\s*$/gm, " "); // rules
  s = s.replace(/\.\.(?=\s|$)/g, ".");
  return s.replace(/[ \t]+/g, " ").replace(/\n{2,}/g, "\n").trim();
}

/** Short pieces a speech engine reads reliably (some stop after ~15 s on one long utterance): sentences, ≤ max. */
export function speechChunks(text, max = 220) {
  const out = [];
  for (const sentence of String(text || "").match(/[^.!?…\n]+[.!?…]*\s*|\n/g) || []) {
    const s = sentence.trim();
    if (!s) continue;
    if (s.length <= max) {
      const last = out[out.length - 1];
      if (last && last.length + s.length + 1 <= max && !/[.!?…]$/.test(last)) out[out.length - 1] = `${last} ${s}`;
      else out.push(s);
      continue;
    }
    let rest = s;
    while (rest.length > max) {
      let cut = Math.max(rest.lastIndexOf(", ", max), rest.lastIndexOf(" ", max));
      if (cut < max / 2) cut = max;
      out.push(rest.slice(0, cut).trim());
      rest = rest.slice(cut).replace(/^[,\s]+/, "");
    }
    if (rest) out.push(rest);
  }
  return out;
}

const FR_WORDS = /\b(?:le|la|les|des|une|est|et|pour|dans|vous|que|qui|sur|avec|pas|du|au|sont|cette|il|elle)\b/gi;
const EN_WORDS = /\b(?:the|and|is|are|of|to|in|for|with|you|that|this|it|on|not|be|was|your|can|from)\b/gi;

/** "fr" or "en" for the answer's words (common function words), `fallback` when it cannot tell. */
export function textLang(text, fallback = "fr") {
  const s = String(text || "").slice(0, 4000);
  const fr = (s.match(FR_WORDS) || []).length + (s.match(/[éèêàçù]/gi) || []).length / 4;
  const en = (s.match(EN_WORDS) || []).length;
  if (fr === en) return fallback === "en" ? "en" : "fr";
  return fr > en ? "fr" : "en";
}

/** An ON-DEVICE voice for `lang` (localService === true; never a network voice), the default one first; or null. */
export function pickVoice(voices, lang) {
  const local = (voices || []).filter((v) => v && v.localService === true && typeof v.lang === "string");
  const mine = local.filter((v) => v.lang.toLowerCase().replace("_", "-").split("-")[0] === lang);
  if (!mine.length) return null;
  const region = lang === "fr" ? "fr-fr" : "en-gb";
  return (
    mine.find((v) => v.default) ||
    mine.find((v) => v.lang.toLowerCase().replace("_", "-") === region) ||
    mine[0]
  );
}

// ------------------------------------------------------------------ « Vos habitudes » and « Découvertes »
// (docs/PERSONALIZATION.md § Habitudes; tests/js/habits.test.mjs). Here, not in a file of its own: no extra module on
// the first screen.
//
// Counters of CLICKS only, never a word typed: a rewrite chosen (« Plus court », « En liste »), a deck theme picked by
// hand, a reasoning level picked by hand. Kept in this browser (localStorage « bird.habits »), 60 days, 400 events at
// most, never in a temporary chat, never sent as such. From them comes at most ONE candidate key per turn
// (birds/harness/personal.py CANDIDATES); the model decides whether to offer it among its next steps (nextsteps
// « pref »), the chip's words are fixed strings. Calm rules: never in the first 3 messages of a conversation, at most
// one proposal per conversation and 3 per week, « Non merci » = 30 days of silence on that key and twice = never,
// « Pas cette fois » = 7 days, a value set by hand is never proposed again.

export const HABITS_KEY = "bird.habits";
export const SUGGEST_KEY = "bird.suggest";
export const MAX_EVENTS = 400;
export const WINDOW_DAYS = 60;
const DAY = 86_400_000;

export const EVENT = new RegExp(String.raw`^(?:transform\.(?:shorter|longer|formal|translate|table|list)|theme\.deck\.(?:${DECK_THEMES.join("|")})|reflexion\.(?:colibri|hirondelle|faucon|chouette|albatros)|chip\.[a-z_]{1,24}|recall\.used)$`);

/** The counters as stored, always well formed (and pruned: 60 days, 400 events). */
export function readHabits(raw, now = Date.now()) {
  let h = raw;
  if (typeof raw === "string") {
    try {
      h = JSON.parse(raw);
    } catch {
      h = null;
    }
  }
  const ev = Array.isArray(h?.ev) ? h.ev : [];
  return {
    v: 1,
    since: Number(h?.since) || now,
    ev: ev
      .filter((e) => e && EVENT.test(e.k) && typeof e.c === "string" && now - Number(e.t) <= WINDOW_DAYS * DAY && Number(e.t) <= now + DAY)
      .slice(-MAX_EVENTS),
  };
}

/** One click counted (a conversation id; never in a temporary chat: the caller passes temp). Returns the new counters. */
export function record(h, k, conv, { now = Date.now(), temp = false } = {}) {
  const cur = readHabits(h, now);
  if (temp || !EVENT.test(k) || !conv) return cur;
  return { ...cur, ev: [...cur.ev, { k, c: String(conv).slice(0, 80), t: now }].slice(-MAX_EVENTS) };
}

/** A deleted conversation, or one kept out of personalization: its clicks go. */
export function forgetConv(h, conv, now = Date.now()) {
  const cur = readHabits(h, now);
  return { ...cur, ev: cur.ev.filter((e) => e.c !== conv) };
}

const convsOf = (list) => new Set(list.map((e) => e.c)).size;

/** Every key the clicks make POSSIBLE now (each with its evidence), before the calm rules. */
export function evidence(h, now = Date.now()) {
  const ev = readHabits(h, now).ev;
  const out = [];
  const count = (pred) => ev.filter((e) => pred(e.k));
  const rule = (key, list, n, convs) => list.length >= n && convsOf(list) >= convs && out.push({ key, n: list.length });
  // ≥ 3 « Plus court » in ≥ 2 conversations (one long thread is not a habit)
  rule("voice.length=short", count((k) => k === "transform.shorter"), 3, 2);
  rule("voice.length=detailed", count((k) => k === "transform.longer"), 3, 2);
  rule("voice.layout=bullets", count((k) => k === "transform.list" || k === "transform.table"), 3, 2);
  // the same deck theme chosen by hand twice in a row (two different conversations or decks)
  const themes = ev.filter((e) => e.k.startsWith("theme.deck."));
  const last = themes.slice(-2);
  if (last.length === 2 && last[0].k === last[1].k && last[0].k !== "theme.deck.corporate")
    out.push({ key: `defaults.theme_deck=${last[0].k.slice(11)}`, n: 2 });
  // the same reasoning level chosen by hand 3 times in 2 conversations
  for (const lvl of ["hirondelle", "faucon", "chouette"])
    rule(`defaults.reflexion=${lvl}`, count((k) => k === `reflexion.${lvl}`), 3, 2);
  return out;
}

export function readLog(raw) {
  let l = raw;
  if (typeof raw === "string") {
    try {
      l = JSON.parse(raw);
    } catch {
      l = null;
    }
  }
  return l && typeof l === "object" && !Array.isArray(l) ? { ...l, keys: { ...(l.keys || {}) }, shown: Array.isArray(l.shown) ? l.shown.slice(-20) : [] } : { keys: {}, shown: [] };
}

/** Already the person's own choice (set by hand or accepted): never proposed. */
export function alreadySet(key, voice, defaults) {
  const [path, value] = key.split("=");
  const [layer, field] = path.split(".");
  if (layer === "voice") return !!voice && (voice[field] === value || voice.prov?.[field]?.src === "you");
  if (layer === "defaults") return !!defaults && (defaults[field] === value || defaults.prov?.[field]?.src === "you");
  return false;
}

/** May a key be offered now? (the log of answers: « no » 30 days then never at 2, « later » 7 days, one per
 * conversation, three a week). */
export function calm(log, key, conv, now = Date.now()) {
  const l = readLog(log);
  const k = l.keys[key];
  if (k?.never || (k?.no || 0) >= 2) return false;
  if (k?.answer === "no" && now - (k.at || 0) < 30 * DAY) return false;
  if (k?.answer === "later" && now - (k.at || 0) < 7 * DAY) return false;
  if (k?.answer === "yes") return false;
  const week = l.shown.filter((s) => now - s.t < 7 * DAY);
  if (week.length >= 3) return false;
  if (l.shown.some((s) => s.c === conv)) return false;
  return true;
}

/** The ONE candidate key this turn may carry, or "". ctx: {conv, userMessages, temp, nopers, secure, holdout, voice,
 * defaults, error, perso}. Never before the 3rd message of a conversation, never in a temporary chat. */
export function candidate(h, log, ctx, now = Date.now()) {
  if (!ctx?.perso || ctx.temp || ctx.nopers || ctx.secure || ctx.holdout || ctx.error) return "";
  if ((ctx.userMessages || 0) < 3 || !ctx.conv) return "";
  for (const { key } of evidence(h, now)) {
    if (key.startsWith("voice.address") && ctx.lang === "en") continue;
    if (alreadySet(key, ctx.voice, ctx.defaults)) continue;
    if (calm(log, key, ctx.conv, now)) return key;
  }
  return discovery(log, ctx, now);
}

/** A discovery (at most one a week, once per feature, refused = never): a feature the person has not tried, offered
 * after a successful turn; the model decides whether it fits this answer. */
export function discovery(log, ctx, now = Date.now()) {
  const l = readLog(log);
  const lastDisc = l.shown.filter((s) => String(s.k).startsWith("discover.")).at(-1);
  if (lastDisc && now - lastDisc.t < 7 * DAY) return "";
  const offer = [];
  if (ctx.recall && (ctx.convCount || 0) >= 5 && !ctx.usedRecall) offer.push("discover.recall");
  if (ctx.voiceNeutral && (ctx.convCount || 0) >= 3) offer.push("discover.voice");
  if (ctx.memoryOffered && (ctx.convCount || 0) >= 3) offer.push("discover.memory");
  for (const key of offer) {
    const k = l.keys[key];
    if (k) continue; // once per feature: shown, answered or refused, never again
    if (l.shown.some((s) => s.c === ctx.conv)) return "";
    return key;
  }
  return "";
}

/** The model kept the candidate: it is shown (counted for the calm rules). */
export function shown(log, key, conv, now = Date.now()) {
  const l = readLog(log);
  return { ...l, shown: [...l.shown, { k: key, c: conv, t: now }].slice(-20), keys: { ...l.keys, [key]: { ...(l.keys[key] || {}), shownAt: now } } };
}

/** The person answered the chip: "yes" | "no" | "later". */
export function answered(log, key, answer, now = Date.now()) {
  const l = readLog(log);
  const k = { ...(l.keys[key] || {}), answer, at: now };
  if (answer === "no") k.no = (k.no || 0) + 1;
  if (key.startsWith("discover.") && answer === "no") k.never = true;
  return { ...l, keys: { ...l.keys, [key]: k } };
}

/** What « Oui » does to the prefs: {layer, field, value}, or null for a discovery (its own action). */
export function effect(key) {
  const m = /^(voice|defaults)\.([a-z_]+)=([a-z0-9_-]+)$/.exec(String(key || ""));
  return m ? { layer: m[1], field: m[2], value: m[3] } : null;
}
