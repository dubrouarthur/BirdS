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

/** Append a patch once (by id); the log only grows from its end (version N+1 follows version N). */
export function appendPatch(att, patch, version) {
  if (!att || !patch) return false;
  const log = logOf(att);
  if (log.some((p) => p.id && p.id === patch.id)) return false;
  if (version && version !== log.length + 2) return false; // an older card, or a regenerated turn: not the next one
  att.wb = { ...(att.wb || {}), patches: [...log, patch] };
  return true;
}

/** Undo: the last patch goes (it must be this one when an id is given). */
export function undoPatch(att, id = null) {
  const log = logOf(att);
  if (!log.length) return null;
  const last = log[log.length - 1];
  if (id && last.id !== id) return null;
  att.wb = { ...(att.wb || {}), patches: log.slice(0, -1) };
  return last;
}

/** Restore version n (1 = the original file): the log cut to its first n − 1 patches. */
export function restoreVersion(att, n) {
  const log = logOf(att);
  const k = Math.max(0, Math.min(log.length, n - 1));
  att.wb = { ...(att.wb || {}), patches: log.slice(0, k) };
  return k;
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
  const fixed = Math.abs(x).toFixed(max).replace(/\.?0+$/, "");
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
    confirmQ: "Appliquer ?", refused: "Modification refusée : {why}", fileGone: "Joignez à nouveau le fichier pour l'ouvrir ou le télécharger.",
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
    confirmQ: "Apply?", refused: "Change refused: {why}", fileGone: "Attach the file again to open or download it.",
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
