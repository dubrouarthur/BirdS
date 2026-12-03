// The one catalogue of quick actions: the starter cards of the empty chat, the « / » menu, the « + Outils » button
// and the welcome dialog all read it (before: three hand-kept lists that disagreed). An action never sends
// anything on its own: it fills the message box with one ready request and selects the part to make one's own
// (« Crée un mini-site vitrine pour [ma boulangerie à Lyon] »); the model asks for the rest if it needs it.
// With a document attached, the list is filtered to the actions that apply to it, sent as they are.
// Pure data and functions (no DOM): tests/js/quick-actions.test.mjs.

/**
 * key: i18n `qa.<key>` (title), `qa.<key>.p` (one line), `qa.<key>.tpl` and `qa.<key>.sel` (the request and its
 * part to personalise), `qa.<key>.doc` (the request sent as is when a document is attached).
 * icon: a name of the icon set (core.js). cmd: the « / » command, aliases: other words typed after « / ».
 * starter: shown as a card on the empty chat (in this order); the others are one tap away (« Plus », « / »).
 * featured: the three large cards that lead the home screen — the presentation first, then the site & mini-app,
 * then the morning brief (the owner's choices, 28/11 and 2/12/2026, kept by tests/js/quick-actions.test.mjs and
 * tests/e2e/home_quick.spec.js).
 */
export const ACTIONS = [
  {
    key: "deck",
    icon: "make_slides",
    cmd: "pres",
    aliases: ["slides", "diapo", "deck"],
    starter: true,
    doc: true,
    featured: true,
  },
  {
    key: "site",
    icon: "code",
    cmd: "site",
    aliases: ["app", "web", "page"],
    starter: true,
    featured: true,
  },
  {
    key: "brief",
    icon: "get_brief",
    cmd: "brief",
    aliases: ["matin", "morning", "jour"],
    starter: true,
    featured: true,
  },
  {
    key: "doc",
    icon: "make_document",
    cmd: "doc",
    aliases: ["word", "rapport", "report"],
    starter: true,
    doc: true,
  },
  {
    key: "search",
    icon: "lookup_entity", // the encyclopedia card (Wikipedia, Wikidata), since 02/12/2026: not a bare web search
    cmd: "search",
    aliases: ["recherche", "wiki", "wikipedia"],
    starter: true,
  },
  {
    key: "mail",
    icon: "draft_email",
    cmd: "mail",
    aliases: ["email"],
    starter: true,
    doc: true,
  },
  {
    key: "chart",
    icon: "make_chart",
    cmd: "chart",
    aliases: ["graph", "graphique"],
    starter: true,
  },
  { key: "code", icon: "terminal", cmd: "code", aliases: ["python", "script"] },
  {
    key: "cr",
    icon: "minutes",
    cmd: "cr",
    aliases: ["minutes", "compte"],
  },
  { key: "map", icon: "find_places", cmd: "map", aliases: ["carte"] },
  {
    key: "weather",
    icon: "get_weather",
    cmd: "weather",
    aliases: ["meteo", "météo"],
  },
  {
    // « Tableur »: the user's own workbook (birds/harness/workbook). In the welcome dialog and « / »; the request
    // waits in the message box while the file picker opens (pick); with a file attached it is sent as is
    key: "sheet",
    icon: "make_sheet",
    cmd: "tableur",
    aliases: ["excel", "classeur", "xlsx", "sheet", "spreadsheet", "csv"],
    doc: true,
    welcome: true,
    pick: true,
  },
  {
    key: "summary",
    icon: "read_file",
    cmd: "resume",
    aliases: ["summary", "résumé"],
    doc: true,
    docOnly: true,
  },
];

export const STARTERS = ACTIONS.filter((a) => a.starter);
/** The welcome dialog's « Commencer par »: the starters, then the actions made for it (« Tableur »). */
export const WELCOME = [...STARTERS, ...ACTIONS.filter((a) => a.welcome && !a.starter)];
export const byKey = (key) => ACTIONS.find((a) => a.key === key) || null;

const fold = (s) =>
  String(s || "")
    .toLowerCase()
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "");

/**
 * The actions of the « / » menu for what follows the slash (`query`, may be empty: everything), in catalogue
 * order. `withDoc`: a document is attached, only the actions that apply to it. `t`: the i18n function.
 */
export function slashList(query, t, { withDoc = false } = {}) {
  const q = fold(query).trim();
  const shown = ACTIONS.filter((a) => (withDoc ? a.doc : !a.docOnly));
  if (!q) return shown;
  // the command typed comes first (« /co » then Enter is /code, not a card whose hint has a word in « co »), then a
  // title that starts so, then any word; the catalogue's order within each
  const rank = (a) => {
    if ([a.cmd, ...a.aliases].map(fold).some((w) => w.startsWith(q))) return 0;
    const words = [t(`qa.${a.key}`), t(`qa.${a.key}.p`)].map(fold);
    if (words[0].startsWith(q)) return 1;
    return words.some((w) => w.startsWith(q) || w.split(/[\s,·&/-]+/).some((p) => p.startsWith(q))) ? 2 : 3;
  };
  return shown
    .map((a, i) => [rank(a), i, a])
    .filter(([r]) => r < 3)
    .sort((x, y) => x[0] - y[0] || x[1] - y[1])
    .map(([, , a]) => a);
}

/** The request an action puts in the message box, with the range to select (the part to make one's own). */
export function template(key, t, { withDoc = false, demo = false } = {}) {
  if (withDoc) {
    const text = t(`qa.${key}.doc`);
    return { text, from: text.length, to: text.length, send: true };
  }
  // the scripted demo offers a request its recording holds (`qa.<key>.tpl.demo`), never a dead end
  const has = (k) => t(k) !== k;
  const demoed = demo && has(`qa.${key}.tpl.demo`);
  const text = t(demoed ? `qa.${key}.tpl.demo` : `qa.${key}.tpl`);
  const sel = t(demoed ? `qa.${key}.sel.demo` : `qa.${key}.sel`);
  const at = sel && !sel.startsWith(`qa.${key}.sel`) ? text.lastIndexOf(sel) : -1;
  return at >= 0
    ? { text, from: at, to: at + sel.length }
    : { text, from: text.length, to: text.length };
}

/** Placeholder of an empty chat: three concrete examples in turn (one of them a site). */
export const PLACEHOLDERS = [
  "composer.ph.site",
  "composer.ph.chart",
  "composer.ph.deck",
];
