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
    // the owner's choice (09/12/2026): a recipe among the buttons that open a conversation, in the document's place
    // (the document stays one tap away: « / », « + Outils », and with a file attached)
    key: "recipe",
    icon: "find_recipe",
    cmd: "recipe",
    cmdFr: "recette",
    aliases: ["recette", "cuisine"],
    starter: true,
  },
  {
    key: "doc",
    icon: "make_document",
    cmd: "doc",
    aliases: ["word", "rapport", "report"],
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
  { key: "kpi", icon: "dashboard", cmd: "kpi", aliases: ["dashboard", "indicateurs"] },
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

// The home screen varies a little from one visit to the next (owner, 09/12/2026): the three large cards stay, the
// four small ones slide two by two through this list, so every tool gets shown. Visit 0 is the STARTERS above.
const ROTATION = ["recipe", "search", "mail", "chart", "map", "weather", "doc", "code", "cr"];

/** The starter cards of visit number `n` (0, 1, 2…): the featured cards, then four of the rotation. */
export function startersFor(n = 0) {
  const k = Number.isFinite(n) && n > 0 ? Math.floor(n) : 0;
  const pool = ROTATION.map((key) => ACTIONS.find((a) => a.key === key)).filter(Boolean);
  const four = [0, 1, 2, 3].map((i) => pool[(k * 2 + i) % pool.length]);
  return [...ACTIONS.filter((a) => a.featured), ...four];
}
/** The « / » command shown for an action in the interface's language (« /meteo » in French, "/weather" in English). */
export const cmdOf = (a, lang) => (lang === "en" ? a.cmdEn || a.cmd : a.cmdFr || a.cmd);
export const byKey = (key) => ACTIONS.find((a) => a.key === key) || null;

/** A spreadsheet the workbook reader opens (« Tableur » only applies to one of these). */
export const SHEET_FILE = /\.(xlsx|xlsm|xls|ods|csv|tsv)$/i;

/** Files only Bird's remote computer opens (birds/harness/runner.py COMPUTER_FILES; tests keep the two in step). */
export const COMPUTER_FILE = /\.(zip|tar|gz|tgz|odt|ods|odp|rtf|doc|ppt|db|sqlite|epub)$/i;
const KINDS = [
  ["archive", /\.(zip|tar|gz|tgz|epub)$/i],
  ["database", /\.(db|sqlite)$/i],
  ["oldoffice", /\.(odt|ods|odp|rtf|doc|ppt)$/i],
  ["image", /\.(png|jpe?g|webp|heic|heif|gif|bmp|avif)$/i],
  ["pdf", /\.pdf$/i],
  ["table", /\.(csv|tsv)$/i],
  ["workbook", /\.(xlsx|xlsm|xls)$/i],
  ["office", /\.(docx|pptx)$/i],
];
/** The kind of a file by its name: what Bird can do with it follows (fileActions). "text" for anything else. */
export const kindOf = (name) => (KINDS.find(([, re]) => re.test(String(name || ""))) || ["text"])[0];

// What Bird does with a file of each kind, the likeliest first. `runner`: the action is a job or a command of
// Bird's remote computer (file_job, run_command), offered only where that computer is (/api/health). The others
// are a reading. Keys are i18n `qa.<key>` (title) and `qa.<key>.doc` (the request sent as it is, or put in the
// message box when the action has `fill`).
const A = (key, icon, runner = false) => ({ key, icon, runner });
// « Traduire »: a copy of the one PDF, Word or PowerPoint file in another language, its layout kept
// (birds/web/translate_turn.py; no remote computer needed). `fill`: the request waits in the message box with the
// language selected (`qa.translate.doc.sel`), since only the person knows the language they want. `single`: one
// file only, the request says « ce document ». Second in its row; the row keeps its four (the last one leaves).
const TRANSLATE = { ...A("translate", "translate"), fill: true, single: true };
const FILE_ACTIONS = {
  archive: [A("unpack", "run_command", true), A("inspect", "run_command", true)],
  database: [A("tables", "run_command", true), A("inspect", "run_command", true)],
  oldoffice: [A("topdf", "file_job", true), A("inspect", "run_command", true)],
  image: [A("describe", "read_image"), A("ocr", "file_job", true), A("shrink", "file_job", true), A("imgpdf", "file_job", true)],
  pdf: [A("summary", "summarize"), TRANSLATE, A("pdfimg", "file_job", true), A("pdfsmall", "file_job", true), A("mail", "draft_email")],
  table: [A("sheet", "make_sheet"), A("toxlsx", "file_job", true), A("summary", "summarize"), A("deck", "make_slides")],
  workbook: [A("sheet", "make_sheet"), A("tocsv", "file_job", true), A("summary", "summarize"), A("deck", "make_slides")],
  office: [A("summary", "summarize"), TRANSLATE, A("topdf", "file_job", true), A("deck", "make_slides"), A("mail", "draft_email")],
  // plain text next to a file of another kind (alone, the ordinary document actions apply: docActions)
  text: [A("summary", "summarize"), A("mail", "draft_email"), A("deck", "make_slides")],
};
const MERGE = A("merge", "file_job", true);
const ZIP = A("zip", "file_job", true);

/**
 * The actions for the files at hand (their names: documents and pictures), by what they are: a photo is described,
 * read (OCR), made lighter or put in a PDF; a PDF is summarised, turned into pictures or compressed; an archive is
 * opened… Several kinds: each kind's first action in turn, then the next ones. Several PDFs: « Fusionner » leads;
 * several files: « Zipper » closes. Four at most (a 2 × 2 grid). null when no file has actions of its own (plain
 * text: the ordinary document actions apply).
 */
export function fileActions(names = [], { runner = false } = {}) {
  const kinds = names.map(kindOf);
  const own = [...new Set(kinds)].sort((a, b) => (a === "text") - (b === "text")); // plain text last
  if (!own.some((k) => k !== "text")) return null;
  const fits = (a) => (runner || !a.runner) && !(a.single && names.length > 1);
  const lists = own.map((k) => FILE_ACTIONS[k].filter(fits));
  const out = [];
  const add = (a) => a && !out.some((x) => x.key === a.key) && out.push(a);
  if (runner && kinds.filter((k) => k === "pdf").length > 1) add(MERGE);
  for (let i = 0; i < 4; i++) for (const l of lists) add(l[i]);
  if (!out.length) return null;
  const top = out.slice(0, 4);
  if (runner && names.length > 1 && !top.includes(MERGE)) top.splice(Math.min(top.length, 3), 1, ZIP);
  return top;
}

/** What the files are, as one word for the title and the placeholder: "image", "files" or "doc". */
export function filesWord(names = []) {
  const kinds = [...new Set(names.map(kindOf))];
  if (kinds.length === 1 && kinds[0] === "image") return names.length > 1 ? "images" : "image";
  return names.length > 1 ? "files" : COMPUTER_FILE.test(names[0] || "") ? "file" : "doc";
}

/**
 * The actions offered under « Avec votre document » for the files attached (their names): the ones that apply to
 * them, « Tableur » only for a spreadsheet (and first then), four at most so they sit as a 2 × 2 grid.
 */
export function docActions(names = [], opts = {}) {
  // a file only the remote computer opens is attached only where that computer is: its actions are always offered
  const own = fileActions(names, { runner: opts.runner || names.some((n) => COMPUTER_FILE.test(String(n || ""))) });
  if (own) return own;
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
