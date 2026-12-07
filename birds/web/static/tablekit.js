// A table in an answer, taken out of it: tab-separated text and an HTML table for the clipboard (a paste into Sheets,
// Excel or a mail keeps the columns), and a CSV file. Pure functions on a matrix of cell texts (the first row is the
// header), tested in tests/js/tablekit.test.mjs; modules.js reads the matrix from the rendered <table>.

/** The cell texts of a rendered table: header row first, then the body rows, each cell's visible text, one line. */
export function tableMatrix(table) {
  const rows = [];
  for (const tr of table.querySelectorAll("tr")) {
    rows.push([...tr.cells].map((c) => cellText(c.textContent)));
  }
  return rows;
}

/** A cell's text on one line, its spaces as one (a <br> in a cell becomes a space). */
export function cellText(s) {
  return String(s ?? "")
    .replace(/[  ]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

/** Tab-separated values: what a spreadsheet splits into columns on paste. A tab or a line break in a cell is a space. */
export function toTsv(rows) {
  return rows.map((r) => r.map((c) => cellText(c).replace(/\t/g, " ")).join("\t")).join("\n");
}

/** A cell that a spreadsheet would run as a formula (=, @, or + / - not followed by a number) is quoted with « ' ». */
function safeCell(c) {
  const s = cellText(c);
  return /^(?:[=@\t\r]|[+-](?![\d.,\s]*$))/.test(s) ? `'${s}` : s;
}

/** CSV (RFC 4180, comma, CRLF), formula-looking cells defused. `sep` lets a French Excel get « ; ». */
export function toCsv(rows, sep = ",", { defuse = true } = {}) {
  const quote = (s) => (/[",;\r\n]/.test(s) || s.includes(sep) ? `"${s.replace(/"/g, '""')}"` : s);
  // defuse: false for Bird's own reader, which never runs a CSV cell (« @handle » stays « @handle », no apostrophe kept)
  return rows.map((r) => r.map((c) => quote(defuse ? safeCell(c) : cellText(c))).join(sep)).join("\r\n") + "\r\n";
}

const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

/** A plain HTML table (header in <th>), for the rich side of the clipboard. Text only, escaped. */
export function toHtml(rows) {
  if (!rows.length) return "<table></table>";
  const [head, ...body] = rows;
  const tr = (r, tag) => `<tr>${r.map((c) => `<${tag}>${esc(cellText(c))}</${tag}>`).join("")}</tr>`;
  return `<table><thead>${tr(head, "th")}</thead><tbody>${body.map((r) => tr(r, "td")).join("")}</tbody></table>`;
}

/** A file name from a title (letters, digits and dashes), « tableau » / « table » when nothing is left. */
export function fileBase(title, fallback = "tableau") {
  return (
    String(title ?? "")
      .normalize("NFKD")
      .replace(/[̀-ͯ]/g, "")
      .replace(/[^A-Za-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, 50) || fallback
  );
}

/** A table of an answer as a file the spreadsheet opens (« Ouvrir dans le tableur »): {name, content}, a CSV with « ; »
 * (so « 1 234,5 » and « 12,5 % » keep their comma; the server's reader types the columns: numbers stay numbers, « 12 % »
 * keeps its number and its sign, dates are dates) and the header row first. Cells are text as shown; the server stores a
 * formula-looking one as text, never run. null when the table has no body row. */
export function workbookFile(title, rows, fallback = "tableau") {
  const clean = (rows || []).filter((r) => Array.isArray(r) && r.length);
  if (clean.length < 2) return null;
  const width = Math.max(...clean.map((r) => r.length));
  const head = clean[0].map((c, j) => cellText(c) || `${fallback === "table" ? "Column" : "Colonne"} ${j + 1}`);
  while (head.length < width) head.push(`${fallback === "table" ? "Column" : "Colonne"} ${head.length + 1}`);
  const body = clean.slice(1).map((r) => {
    const out = r.map((c) => (typeof c === "number" && Number.isFinite(c) ? String(c).replace(".", ",") : c));
    while (out.length < width) out.push("");
    return out;
  });
  return { name: `${fileBase(title, fallback)}.csv`, content: toCsv([head, ...body], ";", { defuse: false }) };
}
