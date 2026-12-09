// The one catalogue of quick actions: the starter cards of the empty chat, the « / » menu, the « + Outils » button
// all read it (before: three hand-kept lists that disagreed). An action never sends
// anything on its own: it fills the message box with one ready request and selects the part to make one's own
// (« Crée un mini-site vitrine pour [ma boulangerie à Lyon] »); the model asks for the rest if it needs it.
// With a document attached, the list is filtered to the actions that apply to it (a starter card sends its
// request about the document at once; the « / » menu fills the box like any other action).
// Pure data and functions (no DOM): tests/js/quick-actions.test.mjs.

/**
 * key: i18n `qa.<key>` (title), `qa.<key>.p` (one line), `qa.<key>.tpl` and `qa.<key>.sel` (the request and its
 * part to personalise), `qa.<key>.doc` (the request sent as is when a document is attached).
 * icon: a name of the icon set (core.js). cmd: the « / » command, `cmdFr` / `cmdEn` its word in that language when it
 * differs (the menu shows « /graphique » in French, "/chart" in English: cmdOf); aliases: other words typed after « / »
 * (every command word works in both languages).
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
    cmdFr: "recherche",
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
    cmdFr: "graphique",
    aliases: ["graph", "graphique"],
    starter: true,
  },
  { key: "code", icon: "terminal", cmd: "code", aliases: ["python", "script"] },
  {
    key: "cr",
    icon: "minutes",
    cmd: "cr",
    cmdEn: "minutes",
    aliases: ["minutes", "compte"],
  },
  { key: "map", icon: "find_places", cmd: "map", cmdFr: "carte", aliases: ["carte"] },
  {
    key: "weather",
    icon: "get_weather",
    cmd: "weather",
    cmdFr: "meteo",
    aliases: ["meteo", "météo"],
  },
  {
    // « Tableur »: the user's own workbook (birds/harness/workbook). In « / » and « + Outils »; the request
    // waits in the message box while the file picker opens (pick); with a file attached it is sent as is
    key: "sheet",
    icon: "make_sheet",
    cmd: "tableur",
    cmdEn: "sheet",
    aliases: ["excel", "classeur", "xlsx", "sheet", "spreadsheet", "csv"],
    doc: true,
    pick: true,
  },
  {
    key: "summary",
    icon: "summarize",
    cmd: "resume",
    cmdEn: "summary",
    aliases: ["summary", "résumé"],
    doc: true,
    docOnly: true,
  },
];

export const STARTERS = ACTIONS.filter((a) => a.starter);
/** The « / » command shown for an action in the interface's language (« /meteo » in French, "/weather" in English). */
export const cmdOf = (a, lang) => (lang === "en" ? a.cmdEn || a.cmd : a.cmdFr || a.cmd);
export const byKey = (key) => ACTIONS.find((a) => a.key === key) || null;

/** A spreadsheet the workbook reader opens (« Tableur » only applies to one of these). */
export const SHEET_FILE = /\.(xlsx|xlsm|xls|ods|csv|tsv)$/i;

/** Files only Bird's remote computer opens (birds/harness/runner.py COMPUTER_FILES; tests keep the two in step). */
export const COMPUTER_FILE = /\.(zip|tar|gz|tgz|odt|ods|odp|rtf|doc|xls|ppt|db|sqlite|epub)$/i;
const ARCHIVE_FILE = /\.(zip|tar|gz|tgz|epub)$/i;
const DATABASE_FILE = /\.(db|sqlite)$/i;
const OLD_OFFICE_FILE = /\.(odt|ods|odp|rtf|doc|xls|ppt)$/i;
const COMPUTER_ACTIONS = {
  unpack: { key: "unpack", icon: "run_command" },
  tables: { key: "tables", icon: "run_command" },
  topdf: { key: "topdf", icon: "file_job" },
  inspect: { key: "inspect", icon: "run_command" },
};

/**
 * When every attached file is one only Bird's computer opens (an archive, a database, an old Office file), the
 * actions are the ones that computer does: « Résumer » or « Mail » would promise a reading Bird cannot make of a
 * zip. null otherwise (the ordinary actions apply).
 */
export function computerActions(names = []) {
  const list = names.map((n) => String(n || ""));
  if (!list.length || !list.every((n) => COMPUTER_FILE.test(n))) return null;
  const out = [];
  if (list.some((n) => ARCHIVE_FILE.test(n))) out.push(COMPUTER_ACTIONS.unpack);
  if (list.some((n) => DATABASE_FILE.test(n))) out.push(COMPUTER_ACTIONS.tables);
  if (list.some((n) => OLD_OFFICE_FILE.test(n))) out.push(COMPUTER_ACTIONS.topdf);
  out.push(COMPUTER_ACTIONS.inspect);
  return out.slice(0, 4);
}

/**
 * The actions offered under « Avec votre document » for the files attached (their names): the ones that apply to
 * them, « Tableur » only for a spreadsheet (and first then), four at most so they sit as a 2 × 2 grid.
 */
export function docActions(names = []) {
  const computer = computerActions(names);
  if (computer) return computer;
  const sheet = names.some((n) => SHEET_FILE.test(String(n || "")));
  const list = ACTIONS.filter((a) => a.doc && (a.key !== "sheet" || sheet));
  if (sheet) list.sort((a, b) => (b.key === "sheet") - (a.key === "sheet"));
  return list.slice(0, 4);
}

const fold = (s) =>
  String(s || "")
    .toLowerCase()
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "");

/**
 * The actions of the « / » menu for what follows the slash (`query`, may be empty: everything), in catalogue
 * order. `withDoc`: a document is attached, only the actions that apply to it. `t`: the i18n function.
 */
export function slashList(query, t, { withDoc = false, sheet = true } = {}) {
  const q = fold(query).trim();
  // with a document: the actions that apply to it, « Tableur » only for a spreadsheet (`sheet`)
  const shown = ACTIONS.filter((a) => (withDoc ? a.doc && (sheet || a.key !== "sheet") : !a.docOnly));
  if (!q) return shown;
  // the command typed comes first (« /co » then Enter is /code, not a card whose hint has a word in « co »), then a
  // title that starts so, then any word; the catalogue's order within each
  const rank = (a) => {
    if ([a.cmd, a.cmdFr, a.cmdEn, ...a.aliases].filter(Boolean).map(fold).some((w) => w.startsWith(q))) return 0;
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

/**
 * The request an action puts in the message box, with the range to select (the part to make one's own). With a
 * document attached too: the request about it waits for Enter like any other (« 5 diapositives » selected), so a
 * slash command behaves the same with or without a file (UX audit 03/12/2026).
 */
export function template(key, t, { withDoc = false, demo = false } = {}) {
  if (withDoc) {
    const text = t(`qa.${key}.doc`);
    const sel = t(`qa.${key}.doc.sel`);
    const at = sel !== `qa.${key}.doc.sel` ? text.indexOf(sel) : -1;
    return at >= 0 ? { text, from: at, to: at + sel.length } : { text, from: text.length, to: text.length };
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
