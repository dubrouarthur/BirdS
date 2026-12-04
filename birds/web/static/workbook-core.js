// The workbook module's pure code (« Classeur », birds/harness/workbook): A1 references up to XFD1048576, the
// virtual window of the grid, the patch log kept with the file, the diff model, TSV copy, the selection's status
// line and the FR / EN strings. No DOM here: tests/js/workbook-core.test.mjs.

export const MAX_ROW = 1048576;
export const MAX_COL = 16384;

/** 1 → « A », 16384 → « XFD ». */
export function colLetter(n) {
  let s = "";
  let x = Math.floor(n);
  if (!(x >= 1 && x <= MAX_COL)) return "";
  while (x > 0) {
    const r = (x - 1) % 26;
    s = String.fromCharCode(65 + r) + s;
    x = Math.floor((x - 1) / 26);
  }
  return s;
}

/** « A » → 1, « XFD » → 16384, anything else → 0. */
export function colIndex(letters) {
  const s = String(letters || "").toUpperCase().replace(/\$/g, "");
  if (!/^[A-Z]{1,3}$/.test(s)) return 0;
  let n = 0;
  for (const ch of s) n = n * 26 + ch.charCodeAt(0) - 64;
  return n <= MAX_COL ? n : 0;
}

/** « $B$12 » → {r: 12, c: 2}, or null. */
export function parseRef(ref) {
  const m = /^\$?([A-Za-z]{1,3})\$?(\d{1,7})$/.exec(String(ref || "").trim());
  if (!m) return null;
  const c = colIndex(m[1]);
  const r = Number(m[2]);
  return c && r >= 1 && r <= MAX_ROW ? { r, c } : null;
}

export const refName = (r, c) => `${colLetter(c)}${r}`;

/** « Ventes!E4:E15 » or « E4 » for a selection {r0, c0, r1, c1} of a sheet (quoted when needed). */
export function rangeName(sheet, sel) {
  const a = refName(Math.min(sel.r0, sel.r1), Math.min(sel.c0, sel.c1));
  const b = refName(Math.max(sel.r0, sel.r1), Math.max(sel.c0, sel.c1));
  const ref = a === b ? a : `${a}:${b}`;
  if (!sheet) return ref;
  const plain = /^[A-Za-zÀ-ÿ_][\wÀ-ÿ.]*$/.test(sheet) && !/^[A-Za-z]{1,3}\d+$/.test(sheet);
  return `${plain ? sheet : `'${sheet.replace(/'/g, "''")}'`}!${ref}`;
}

// ------------------------------------------------------------------ the grid's geometry

/** Excel column width (characters) → pixels. */
export const widthPx = (w) => (w > 0 ? Math.round(Math.min(80, w) * 7.6 + 18) : 96);

/** Rows to render for a scroll position: [first, last] (1-based) with overscan, and the offset of the first. */
export function virtualRows(scrollTop, viewport, rowH, total, overscan = 10) {
  const visible = Math.ceil(viewport / rowH) + 1;
  const top = Math.min(Math.max(0, Math.floor(scrollTop / rowH)), Math.max(0, total - visible));
  const first = Math.max(1, top + 1 - overscan);
  const last = Math.min(total, top + visible + overscan);
  return { first, last: Math.max(first, last), offset: (first - 1) * rowH };
}

/** Columns to render for a horizontal scroll: [first, last] (1-based) given each column's width. */
export function virtualCols(scrollLeft, viewport, widths, overscan = 2) {
  let x = 0;
  let first = 1;
  for (let i = 0; i < widths.length; i++) {
    if (x + widths[i] > scrollLeft) {
      first = i + 1;
      break;
    }
    x += widths[i];
    first = i + 2;
  }
  let last = first;
  let w = 0;
  for (let i = first - 1; i < widths.length && w < viewport; i++) {
    w += widths[i];
    last = i + 1;
  }
  return {
    first: Math.max(1, first - overscan),
    last: Math.min(widths.length, last + overscan),
  };
}

/** Left edge (px) of each column, 1-based: lefts[c]. */
export function lefts(widths) {
  const out = [0, 0];
  for (let i = 0; i < widths.length; i++) out.push(out[out.length - 1] + widths[i]);
  return out;
}

/** The window of rows to fetch around [first, last] that is not loaded yet (chunks of `chunk` rows), or null. */
export function missingWindow(loaded, first, last, total, chunk = 200) {
  for (let r = first; r <= last; r++) {
    if (!loaded(r)) {
      const r0 = Math.max(1, Math.floor((r - 1) / chunk) * chunk + 1);
      return { r0, r1: Math.min(total, r0 + chunk * 2 - 1) };
    }
  }
  return null;
}

/** Move the active cell: the key's new {r, c}, kept inside the sheet. `edge(r, c, dr, dc)`: Ctrl+arrow's target. */
export function moveCell(at, key, { rows, cols, page = 20, ctrl = false, edge = null } = {}) {
  let { r, c } = at;
  const clamp = () => ({ r: Math.min(Math.max(1, r), rows), c: Math.min(Math.max(1, c), cols) });
  const step = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] }[key];
  if (step) {
    if (ctrl && edge) return edge(r, c, step[0], step[1]);
    r += step[0];
    c += step[1];
    return clamp();
  }
  if (key === "PageDown") r += page;
  else if (key === "PageUp") r -= page;
  else if (key === "Home") {
    c = 1;
    if (ctrl) r = 1;
  } else if (key === "End") {
    c = cols;
    if (ctrl) r = rows;
  } else if (key === "Tab") c += 1;
  else if (key === "ShiftTab") c -= 1;
  return clamp();
}

/** Ctrl+arrow (Excel): from a filled cell, the last filled one before a gap; from a gap, the next filled one. */
export function dataEdge(filled, at, dr, dc, rows, cols) {
  let { r, c } = at;
  const inside = (rr, cc) => rr >= 1 && cc >= 1 && rr <= rows && cc <= cols;
  if (!inside(r + dr, c + dc)) return { r, c };
  if (filled(r, c) && filled(r + dr, c + dc)) {
    while (inside(r + dr, c + dc) && filled(r + dr, c + dc)) {
      r += dr;
      c += dc;
    }
    return { r, c };
  }
  r += dr;
  c += dc;
  while (inside(r, c) && !filled(r, c) && inside(r + dr, c + dc)) {
    r += dr;
    c += dc;
  }
  return { r, c };
}

// ------------------------------------------------------------------ the patch log (kept with the file)

/** The log of an attachment: [{id, title, ops, origin}], never shared across files. */
export const logOf = (att) => (Array.isArray(att?.wb?.patches) ? att.wb.patches : []);

/** The ids of the patches the person undid (« Annuler », a version restored): kept with the file, so drawing a card
 * of the conversation again never puts its version back (only « Rétablir » does). */
export const undoneOf = (att) => (Array.isArray(att?.wb?.undone) ? att.wb.undone : []);
const MAX_UNDONE = 200;

/** Append a patch once (by id); the log only grows from its end (version N+1 follows version N). A patch the person
 * undid stays out unless `redo` (the « Rétablir » button). */
export function appendPatch(att, patch, version, { redo = false } = {}) {
  if (!att || !patch) return false;
  const log = logOf(att);
  if (log.some((p) => p.id && p.id === patch.id)) return false;
  const undone = undoneOf(att);
  if (patch.id && undone.includes(patch.id) && !redo) return false;
  if (version && version !== log.length + 2) return false; // an older card, or a regenerated turn: not the next one
  att.wb = { ...(att.wb || {}), patches: [...log, patch], undone: undone.filter((x) => x !== patch.id) };
  return true;
}

const dropped = (att, gone) => {
  const ids = gone.map((p) => p?.id).filter(Boolean);
  return [...undoneOf(att).filter((x) => !ids.includes(x)), ...ids].slice(-MAX_UNDONE);
};

/** Undo: the last patch goes (it must be this one when an id is given). */
export function undoPatch(att, id = null) {
  const log = logOf(att);
  if (!log.length) return null;
  const last = log[log.length - 1];
  if (id && last.id !== id) return null;
  att.wb = { ...(att.wb || {}), patches: log.slice(0, -1), undone: dropped(att, [last]) };
  return last;
}

/** Restore version n (1 = the original file): the log cut to its first n − 1 patches. */
export function restoreVersion(att, n) {
  const log = logOf(att);
  const k = Math.max(0, Math.min(log.length, n - 1));
  att.wb = { ...(att.wb || {}), patches: log.slice(0, k), undone: dropped(att, log.slice(k)) };
  return k;
}

/** What a card's patch is now in the file's log: "last" (« Annuler » possible), "in" (an older version), "undone"
 * (« Rétablir » possible when it would be the next version again), or "out" (another branch, a file attached again). */
export function patchState(att, id, version) {
  const log = logOf(att);
  const i = log.findIndex((p) => p.id === id);
  if (i >= 0) return i === log.length - 1 ? "last" : "in";
  return undoneOf(att).includes(id) && version === log.length + 2 ? "undone" : "out";
}

// ------------------------------------------------------------------ diff, copy, status

/** The diff rows a card shows: the first `max`, and how many more. */
export function diffView(diff, max = 12) {
  const cells = Array.isArray(diff?.cells) ? diff.cells : [];
  const total = Number(diff?.total) || cells.length;
  return { rows: cells.slice(0, max), more: Math.max(0, total - Math.min(max, cells.length)) };
}

/** Rows of cell texts → TSV (Ctrl+C): tabs and new lines inside a cell are quoted like Excel does. */
export function toTsv(rows) {
  return rows
    .map((row) =>
      row
        .map((v) => {
          const s = v == null ? "" : String(v);
          return /[\t\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
        })
        .join("\t"),
    )
    .join("\n");
}

/** A number written for the reader (status line): « 4 812,30 » / « 4,812.30 ». */
export function fmtNumber(x, lang = "fr", max = 2) {
  if (typeof x !== "number" || !Number.isFinite(x)) return "";
  const neg = x < 0;
  // Only trailing zeros of the decimals go: with max = 0, « 10 » stays « 10 » (never « 1 »).
  const fixed = Math.abs(x).toFixed(max).replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, "");
  const [ip, dp] = fixed.split(".");
  const sep = lang === "en" ? "," : " ";
  const grouped = ip.replace(/\B(?=(\d{3})+(?!\d))/g, sep);
  return (neg ? "-" : "") + grouped + (dp ? (lang === "en" ? "." : ",") + dp : "");
}

/** Sum, mean and count of the numbers of a selection (the user's own cells: allowed in the browser). */
export function selectionStats(values) {
  const nums = values.filter((v) => typeof v === "number" && Number.isFinite(v));
  const filled = values.filter((v) => v !== null && v !== undefined && v !== "").length;
  if (!nums.length) return { count: filled, sum: null, mean: null };
  const sum = nums.reduce((a, b) => a + b, 0);
  return { count: filled, sum, mean: sum / nums.length };
}

/** The number a displayed cell holds (« 1 204,50 € » → 1204.5), or null. */
export function cellNumber(text, lang = "fr") {
  let s = String(text ?? "").trim();
  if (!s || s.startsWith("#")) return null;
  s = s.replace(/[\s  €$£%]/g, "");
  if (lang === "en") s = s.replace(/,/g, "");
  else s = s.replace(/\./g, "").replace(",", ".");
  if (!/^[-+]?\d+(\.\d+)?$/.test(s)) return null;
  const x = Number(s);
  return Number.isFinite(x) ? x : null;
}

/** What the user typed in a cell → the op of a patch: a formula, a value (never a formula injection). */
export function editOp(sheet, r, c, typed) {
  const text = String(typed ?? "");
  const range = rangeName(sheet, { r0: r, c0: c, r1: r, c1: c });
  if (/^\s*=/.test(text) && text.trim().length > 1) return { op: "set_formula", range, formula: text.trim(), fill: "none" };
  if (text === "") return { op: "clear", range };
  return { op: "set_values", range, values: [[text]] };
}

// ------------------------------------------------------------------ the Bird panel (sheet-assist.js)

/** The selection's context chip: « B2:D14 · Ventes » and the A1 range sent with the turn (never the cells). */
export function selectionChip(sheet, sel) {
  if (!sheet || !sel) return null;
  const range = rangeName(null, sel);
  return { label: `${range} · ${sheet}`, range, sheet, full: rangeName(sheet, sel) };
}

const SUGG_ORDER = ["explain", "errors", "chart", "analyse", "clean", "addColumn"];

/** The panel's suggestions for a selection: keys of WORDS.sugg, from the sheet's metadata and loaded cells only.
 * Hints for the person, never a decision: the planner (the model) reads the request and the selection.
 * `headers`: {letter: [name, type]} of the main region; `cell(r, c)`: [c, text, flags] or null; `findings`: the
 * audit's points [{id, range}]. */
export function selectionHints({ sheet, sel, headers = {}, cell = () => null, findings = [] } = {}) {
  if (!sel) return [];
  const r0 = Math.min(sel.r0, sel.r1), r1 = Math.max(sel.r0, sel.r1);
  const c0 = Math.min(sel.c0, sel.c1), c1 = Math.max(sel.c0, sel.c1);
  const out = new Set();
  const n = (r1 - r0 + 1) * (c1 - c0 + 1);
  let formulas = 0;
  let messy = false;
  for (let r = r0; r <= Math.min(r1, r0 + 400); r++)
    for (let c = c0; c <= c1; c++) {
      const x = cell(r, c);
      if (!x) continue;
      const flags = String(x[2] || "");
      if (flags.includes("f")) formulas += 1;
      const text = String(x[1] ?? "");
      const type = headers[colLetter(c)]?.[1];
      if (/^\s|\s$|\s{2,}/.test(text) || (type === "number" && text && !flags.includes("n") && !flags.includes("e")))
        messy = true;
    }
  if (formulas && n <= 6) out.add("explain");
  const inside = (ref) => {
    const m = /^(?:(?:'((?:[^']|'')+)'|([^!]+))!)?\$?([A-Za-z]{1,3})\$?(\d+)/.exec(String(ref || ""));
    if (!m) return false;
    const sh = (m[1] || m[2] || "").replace(/''/g, "'");
    const at = parseRef(`${m[3]}${m[4]}`);
    return at && (!sh || sh === sheet) && at.r >= r0 && at.r <= r1 && at.c >= c0 && at.c <= c1;
  };
  if ((findings || []).some((f) => String(f.range || "").split(",").some(inside))) out.add("errors");
  const types = [];
  for (let c = c0; c <= c1; c++) types.push(headers[colLetter(c)]?.[1] || "");
  let k = types.length;
  while (k > 0 && types[k - 1] === "number") k -= 1;
  if (k > 0 && k < types.length && types[k - 1] && types[k - 1] !== "number" && r1 - r0 >= 1) out.add("chart");
  if (types.includes("number") && r1 - r0 >= 1) out.add("analyse");
  if (messy) out.add("clean");
  if (types.some(Boolean)) out.add("addColumn");
  return SUGG_ORDER.filter((x) => out.has(x)).slice(0, 4);
}

/** The sheet a patch works on (its first op's range, region or sheet), so a preview shows the cells it changes. */
export function opSheet(patch, fallback = null) {
  for (const op of patch?.ops || []) {
    const ref = op.range || op.region || op.data || op.to || "";
    const m = /^(?:'((?:[^']|'')+)'|([^!]+))!/.exec(String(ref));
    if (m) return (m[1] || m[2]).replace(/''/g, "'");
    if (typeof op.sheet === "string") return op.sheet;
  }
  return fallback;
}

/** The box around the cells a version changed on one sheet ([[sheet, r, c]] of the diff), or null: after a change
 * from the Bird panel it becomes the selection, so the chip names what was just changed and the next request
 * applies to it. */
export function changedBox(changed, sheet) {
  let box = null;
  for (const x of Array.isArray(changed) ? changed : []) {
    if (!Array.isArray(x) || x[0] !== sheet) continue;
    const r = Number(x[1]);
    const c = Number(x[2]);
    if (!(r >= 1 && c >= 1)) continue;
    box = box ? { r0: Math.min(box.r0, r), c0: Math.min(box.c0, c), r1: Math.max(box.r1, r), c1: Math.max(box.c1, c) }
      : { r0: r, c0: c, r1: r, c1: c }; // prettier-ignore
  }
  return box;
}

/** How many cells a version changed (the diff the server computed). */
export function diffCount(diff) {
  const total = Number(diff?.total);
  if (Number.isFinite(total) && total > 0) return total;
  return Math.max((diff?.changed || []).length, (diff?.cells || []).length);
}

/** The panel's exchanges: [user, answer] pairs of the conversation asked from this workbook's panel. */
export function panelTurns(turns, name) {
  const out = [];
  const list = Array.isArray(turns) ? turns : [];
  for (let i = 0; i < list.length; i++) {
    const u = list[i];
    if (u?.role === "user" && u.scope?.kind === "workbook" && u.scope.name === name)
      out.push([u, list[i + 1]?.role === "assistant" ? list[i + 1] : null]);
  }
  return out;
}

/** The workbook card an answer holds (the harness's result: the source of every change the panel shows). */
export function cardOf(turn) {
  const all = [...(turn?.answer?.widgets || []), ...(turn?.widgets || []).flatMap((w) => w?.widgets || [w])];
  return all.find((w) => w && w.type === "workbook") || null;
}

// ------------------------------------------------------------------ words (FR first, EN parity)

export const WORDS = {
  fr: {
    sheets: "{n} feuilles", sheet1: "1 feuille", tables: "{n} tableaux Excel", table1: "1 tableau Excel",
    formulas: "{n} formules", formula1: "1 formule", open: "Ouvrir", download: "Télécharger", xlsx: "Classeur Excel",
    csv: "Feuille active en CSV", version: "v{n}", versionLong: "Version {n}", undo: "Annuler", undone: "Version {n} annulée : le classeur revient à la version {m}.",
    redo: "Rétablir", showIn: "Voir dans le classeur", apply: "Appliquer", cancel: "Annuler", fixAll: "Tout corriger",
    fixAllAsk: "Tout corriger", more: "+ {n} autres", moreRows: "Voir les {n} lignes", auditTitle: "Points à revoir",
    cite: "Calculé par Bird sur {range} ({n} lignes) · source : {name}", addToWb: "Ajouter au classeur",
    added: "Ajouté au classeur : version {n}", unchecked: "Formule non vérifiable par Bird : Excel la calculera à l'ouverture",
    privacy: "Votre fichier reste sur votre appareil ; Bird le lit le temps de la réponse et n'en garde aucune copie.",
    keeps: "Bird conserve les feuilles, formules, formats, tableaux, noms, mises en forme conditionnelles, validations et graphiques.",
    notKept: "Non conservé à l'enregistrement : {list}. Le fichier d'origine reste intact sur votre appareil.",
    macros: "Les macros (VBA) sont conservées telles quelles ; Bird ne les exécute ni ne les modifie.",
    signed: "Leur signature numérique sera retirée.", pivots: "Les tableaux croisés sont conservés et seront actualisés à l'ouverture dans Excel.",
    links: "Les liaisons externes sont conservées, sans être recalculées.",
    lost: { shapes: "{n} forme(s)", slicers: "{n} segment(s)", timelines: "{n} chronologie(s)", sparklines: "{n} graphique(s) sparkline",
      form_controls: "{n} contrôle(s) de formulaire", x14_rules: "{n} règle(s) avancée(s)", threaded_comments: "{n} fil(s) de commentaires",
      chart_styles: "{n} style(s) de graphique", custom_xml: "{n} partie(s) XML personnalisée(s)" },
    confirmQ: "Appliquer ?", refused: "Modification refusée : {why}", unchanged: "Rien à changer : {where} est déjà comme demandé.", nofix: "Aucun point corrigeable dans {where} : rien n'a été modifié.", rowsHead: "Numéros de ligne", fileGone: "Joignez à nouveau le fichier pour l'ouvrir ou le télécharger.",
    before: "avant", after: "après", changed: "Changements", explain: "Formule de {ref}", value: "Valeur", precedents: "Antécédents",
    englishNames: "Noms anglais", nameBox: "Cellule", formulaBar: "Formule ou valeur", close: "Fermer", sheetsTabs: "Feuilles",
    sum: "Somme", mean: "Moyenne", count: "Nb", askBird: "Demander à Bird", askPrefix: "Sur {range} : ", loading: "Ouverture du classeur…",
    saved: "Version {n} : {title}", rejected: "Formule refusée", sortAsc: "Trier de A à Z", sortDesc: "Trier de Z à A",
    autoWidth: "Largeur automatique", format: "Format", fmtMoney: "Monétaire (€)", fmtPercent: "Pourcentage", fmtDate: "Date",
    fmtInt: "Entier", colMenu: "Options de la colonne {col}", versions: "Versions", restore: "Revenir à cette version",
    original: "Fichier d'origine", grid: "Feuille {sheet}", textToNum: "texte → nombre", kind: { s: "texte", n: "nombre", d: "date", b: "booléen", e: "erreur" },
    error: "Erreur", edited: "modifiée", download_ok: "{name} téléchargé", next: "Pour continuer", report: "Rapport de conservation",
    cells: "cellules", noChange: "Aucun changement de cellule", openWb: "Ouvrir comme classeur",
    fullscreen: "Plein écran", dock: "Afficher à côté du chat", tools: "Autres outils du classeur",
    dockNoRoom: "La fenêtre est trop étroite pour afficher le classeur à côté du chat", synced: "Classeur à jour : version {n}",
    chartsOn: "Graphiques de la feuille", chartCite: "Valeurs lues par Bird dans {range}",
    assist: {
      panel: "Bird dans le classeur", title: "Bird", sub: "agit dans votre classeur", close: "Fermer le panneau Bird",
      placeholder: "Demandez à Bird d'agir sur la sélection…", placeholderAll: "Demandez à Bird d'agir sur le classeur…",
      send: "Envoyer", stop: "Arrêter", chip: "Sélection {range}", chipRemove: "Retirer la sélection {range} du contexte",
      chipAll: "Tout le classeur", chipBack: "Utiliser la sélection", suggestions: "Suggestions pour la sélection",
      empty: "Sélectionnez des cellules, puis demandez. Bird agit directement dans la feuille : chaque changement est une nouvelle version, annulable.",
      working: "Bird travaille sur le classeur…", nCells: "{n} cellules modifiées", nCell1: "1 cellule modifiée",
      noCells: "Aucune cellule modifiée", applied: "Version {n} appliquée : {what}", preview: "Aperçu", previewing: "Aperçu — non appliqué",
      previewExit: "Quitter l'aperçu", apply: "Appliquer", undo: "Annuler", undone: "Version {n} annulée : le classeur revient à la version {m}.",
      show: "Voir", restore: "Revenir à la v{n}", confirm: "Cette modification demande votre accord avant d'être appliquée.",
      busy: "Bird répond déjà : un instant, puis réessayez.", offline: "Hors ligne : réessayez quand la connexion revient.",
      confirmWait: "Une confirmation attend dans la conversation.", refused: "Message non envoyé.",
      editing: "Un message est en cours de modification dans la conversation : terminez-le d'abord.",
      lost: "Un fichier de la conversation est à joindre à nouveau : faites-le dans le chat, puis réessayez.",
      quota: "Limite de messages atteinte : la conversation indique comment continuer.",
      error: "Bird n'a pas pu répondre.", retry: "Réessayer", stopped: "Réponse arrêtée.", chart: "Graphique ajouté sur la feuille {sheet}",
      inChat: "Cet échange est aussi dans la conversation.", resize: "Largeur du panneau Bird", grab: "Agrandir ou réduire le panneau",
      energy: "Énergie de cette réponse", sources: "Calculé par Bird sur {range}", more: "Voir tout dans la conversation",
      findings: "{n} point(s) à revoir dans la sélection", noFindings: "Aucun point à revoir dans la sélection",
      skip: "Ignorer", skipped: "Modification ignorée.", next: "Pour continuer",
    },
    sugg: { explain: "Expliquer cette formule", errors: "Trouver les erreurs", chart: "Créer un graphique", analyse: "Analyser",
      clean: "Nettoyer", addColumn: "Ajouter une colonne calculée" },
    suggAsk: { explain: "Explique cette formule", errors: "Trouve les erreurs dans cette sélection",
      chart: "Crée un graphique de cette sélection", analyse: "Analyse cette sélection", clean: "Nettoie cette sélection",
      addColumn: "Ajoute une colonne " },
  },
  en: {
    sheets: "{n} sheets", sheet1: "1 sheet", tables: "{n} Excel tables", table1: "1 Excel table", formulas: "{n} formulas",
    formula1: "1 formula", open: "Open", download: "Download", xlsx: "Excel workbook", csv: "Active sheet as CSV",
    version: "v{n}", versionLong: "Version {n}", undo: "Undo", undone: "Version {n} undone: the workbook is back to version {m}.",
    redo: "Redo", showIn: "Show in workbook", apply: "Apply", cancel: "Cancel", fixAll: "Fix all", fixAllAsk: "Fix all",
    more: "+ {n} more", moreRows: "Show all {n} rows", auditTitle: "Things to check",
    cite: "Computed by Bird on {range} ({n} rows) · source: {name}", addToWb: "Add to workbook",
    added: "Added to the workbook: version {n}", unchecked: "Formula Bird cannot check: Excel will compute it on opening",
    privacy: "Your file stays on your device; Bird reads it for the answer and keeps no copy.",
    keeps: "Bird keeps sheets, formulas, formats, tables, names, conditional formats, validations and charts.",
    notKept: "Not kept when saving: {list}. Your original file stays untouched on your device.",
    macros: "Macros (VBA) are kept as they are; Bird never runs or edits them.", signed: "Their digital signature will be removed.",
    pivots: "Pivot tables are kept and will refresh when opened in Excel.", links: "External links are kept, not recalculated.",
    lost: { shapes: "{n} shape(s)", slicers: "{n} slicer(s)", timelines: "{n} timeline(s)", sparklines: "{n} sparkline group(s)",
      form_controls: "{n} form control(s)", x14_rules: "{n} advanced rule(s)", threaded_comments: "{n} comment thread(s)",
      chart_styles: "{n} chart style(s)", custom_xml: "{n} custom XML part(s)" },
    confirmQ: "Apply?", refused: "Change refused: {why}", unchanged: "Nothing to change: {where} is already as asked.", nofix: "Nothing to fix in {where}: nothing was changed.", rowsHead: "Row numbers", fileGone: "Attach the file again to open or download it.",
    before: "before", after: "after", changed: "Changes", explain: "Formula of {ref}", value: "Value", precedents: "Precedents",
    englishNames: "English names", nameBox: "Cell", formulaBar: "Formula or value", close: "Close", sheetsTabs: "Sheets",
    sum: "Sum", mean: "Average", count: "Count", askBird: "Ask Bird", askPrefix: "On {range}: ", loading: "Opening the workbook…",
    saved: "Version {n}: {title}", rejected: "Formula rejected", sortAsc: "Sort A to Z", sortDesc: "Sort Z to A",
    autoWidth: "Auto width", format: "Format", fmtMoney: "Currency (€)", fmtPercent: "Percent", fmtDate: "Date",
    fmtInt: "Integer", colMenu: "Column {col} options", versions: "Versions", restore: "Restore this version",
    original: "Original file", grid: "Sheet {sheet}", textToNum: "text → number", kind: { s: "text", n: "number", d: "date", b: "boolean", e: "error" },
    error: "Error", edited: "edited", download_ok: "{name} downloaded", next: "Next steps", report: "Preservation report",
    cells: "cells", noChange: "No cell changed", openWb: "Open as workbook",
    fullscreen: "Full screen", dock: "Show beside the chat", tools: "More workbook tools",
    dockNoRoom: "The window is too narrow to show the workbook beside the chat", synced: "Workbook up to date: version {n}",
    chartsOn: "Charts of the sheet", chartCite: "Values read by Bird in {range}",
    assist: {
      panel: "Bird in the workbook", title: "Bird", sub: "works in your workbook", close: "Close the Bird panel",
      placeholder: "Ask Bird to act on the selection…", placeholderAll: "Ask Bird to act on the workbook…",
      send: "Send", stop: "Stop", chip: "Selection {range}", chipRemove: "Remove the selection {range} from the context",
      chipAll: "Whole workbook", chipBack: "Use the selection", suggestions: "Suggestions for the selection",
      empty: "Select cells, then ask. Bird acts right in the sheet: every change is a new version you can undo.",
      working: "Bird is working on the workbook…", nCells: "{n} cells changed", nCell1: "1 cell changed",
      noCells: "No cell changed", applied: "Version {n} applied: {what}", preview: "Preview", previewing: "Preview — not applied",
      previewExit: "Leave the preview", apply: "Apply", undo: "Undo", undone: "Version {n} undone: the workbook is back to version {m}.",
      show: "Show", restore: "Back to v{n}", confirm: "This change needs your approval before it is applied.",
      busy: "Bird is already answering: wait a moment, then try again.", offline: "Offline: try again when the connection is back.",
      confirmWait: "A confirmation is waiting in the conversation.", refused: "Message not sent.",
      editing: "A message is being edited in the conversation: finish it first.",
      lost: "A file of the conversation must be attached again: do it in the chat, then try again.",
      quota: "Message limit reached: the conversation says how to continue.",
      error: "Bird could not answer.", retry: "Try again", stopped: "Answer stopped.", chart: "Chart added on the sheet {sheet}",
      inChat: "This exchange is also in the conversation.", resize: "Width of the Bird panel", grab: "Expand or collapse the panel",
      energy: "Energy of this answer", sources: "Computed by Bird on {range}", more: "See it all in the conversation",
      findings: "{n} point(s) to check in the selection", noFindings: "Nothing to check in the selection",
      skip: "Skip", skipped: "Change skipped.", next: "Next steps",
    },
    sugg: { explain: "Explain this formula", errors: "Find errors", chart: "Create a chart", analyse: "Analyze",
      clean: "Clean up", addColumn: "Add a calculated column" },
    suggAsk: { explain: "Explain this formula", errors: "Find the errors in this selection",
      chart: "Create a chart of this selection", analyse: "Analyze this selection", clean: "Clean up this selection",
      addColumn: "Add a column " },
  },
}; // prettier-ignore

export const L = (lang) => WORDS[lang === "en" ? "en" : "fr"];

export const fill = (s, vars = {}) =>
  String(s).replace(/\{(\w+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m));

/** « 2 feuilles · 1 tableau Excel · 36 formules ». */
export function statsLine(stats, lang = "fr") {
  const w = L(lang);
  const n = (k1, kn, v) => (v === 1 ? w[k1] : fill(w[kn], { n: fmtNumber(v, lang, 0) }));
  const parts = [n("sheet1", "sheets", stats?.sheets || 1)];
  if (stats?.tables) parts.push(n("table1", "tables", stats.tables));
  if (stats?.formulas) parts.push(n("formula1", "formulas", stats.formulas));
  return parts.join(" · ");
}

/** The preservation notice, or [] when everything is kept (never hidden when something is not). */
export function preservationLines(p, lang = "fr") {
  const w = L(lang);
  const out = [];
  const lost = Object.entries(p?.lost || {}).filter(([, n]) => n > 0);
  if (lost.length)
    out.push(`${w.keeps} ${fill(w.notKept, { list: lost.map(([k, n]) => fill(w.lost[k] || k, { n })).join(", ") })}`);
  if (p?.macros) out.push(w.macros + (p.signed ? ` ${w.signed}` : ""));
  if (p?.pivots) out.push(w.pivots);
  if (p?.links) out.push(w.links);
  return out;
}
