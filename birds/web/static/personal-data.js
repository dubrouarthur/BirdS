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

/** What a request carries: {personal: {about, style}} when the instructions are on and say something, else {}. */
export function customPayload(prefs) {
  const c = readCustom(prefs);
  const about = c.about.trim();
  const style = c.style.trim();
  return c.on && (about || style) ? { personal: { about, style } } : {};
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
