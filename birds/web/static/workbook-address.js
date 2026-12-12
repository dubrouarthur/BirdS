// The name box and Bird's references use the same coordinate system as the visible grid.
import { MAX_RANGES, colIndex, parseRef, refName, normRange } from "./workbook-core.js";

function rectangle(part, sheet) {
  const cols = /^\$?([A-Z]{1,3}):\$?([A-Z]{1,3})$/i.exec(part);
  if (cols) {
    const c0 = colIndex(cols[1]), c1 = colIndex(cols[2]);
    return c0 && c1 && { r0: 1, r1: sheet.rows, c0, c1 };
  }
  const rows = /^\$?(\d{1,7}):\$?(\d{1,7})$/.exec(part);
  if (rows) {
    const r0 = Number(rows[1]), r1 = Number(rows[2]);
    return r0 && r1 && { r0, r1, c0: 1, c1: sheet.cols };
  }
  const pair = part.split(":");
  if (pair.length > 2) return null;
  const start = parseRef(pair[0]), end = pair.length === 2 ? parseRef(pair[1]) : start;
  return start && end && { r0: start.r, c0: start.c, r1: end.r, c1: end.c };
}

/** Validate every range before switching sheets. Never clamp a typo to a different cell. */
export function address(text, sheets, current) {
  const raw = String(text || "").trim();
  if (!raw || raw.length > 256) return { error: "syntax" };
  const m = /^(?:'((?:[^']|'')+)'|([^!]+))!(.+)$/.exec(raw);
  const name = m && (m[1] ? m[1].replace(/''/g, "'") : m[2].trim());
  const sheet = m ? sheets.find(s => s.name.toLowerCase() === name.toLowerCase()) : current;
  if (!sheet) return { error: "sheet" };
  const parts = (m ? m[3] : raw).split(/[,;]/);
  if (parts.length > MAX_RANGES) return { error: "many" };
  const ranges = [];
  for (const part of parts) {
    const box = rectangle(part.trim().replace(/\s*:\s*/g, ":"), sheet);
    if (!box) return { error: "syntax" };
    const r = normRange(box);
    if (r.r1 > sheet.rows || r.c1 > sheet.cols) return { error: "bounds", last: refName(sheet.rows, sheet.cols) };
    ranges.push(r);
  }
  return { sheet, ranges };
}

export async function jump(v, text, input) {
  if (!v.root?.isConnected || !v.sheet ||
      (input && (input !== document.activeElement || input.value !== text))) return;
  const result = address(text, v.sheets, v.sheet);
  const en = v.lang === "en";
  if (result.error || v.staleRead) {
    const msg = v.staleRead ? v.w.refreshFirst
      : result.error === "many" ? v.w.selMax
      : result.error === "sheet" ? (en ? "Sheet not found." : "Feuille introuvable.")
      : result.error === "bounds" ? (en ? "Choose a range within A1:" : "Choisissez une plage entre A1 et ") + result.last + "."
      : en ? "Enter a cell or range such as B4 or B4:F10." : "Saisissez une cellule ou une plage, par exemple B4 ou B4:F10.";
    input?.setAttribute("aria-invalid", "true");
    input?.select();
    if (input) v.addressError.textContent = msg;
    else v.live.textContent = msg;
    return;
  }
  const { sheet, ranges } = result;
  if (v.sheet !== sheet) await v.switchSheet(sheet.name, true);
  if (!v.root?.isConnected || v.sheet !== sheet) return;
  const sel = ranges.pop();
  v.extra = ranges;
  v.sel = sel;
  v.cur = { r: sel.r0 === 1 && sel.r1 === sheet.rows ? v.firstData().r : sel.r0, c: sel.c0 };
  v.picks = (v.picks || 1) + 1;
  v.grid.focus({ preventScroll: true });
  v.selected();
  v.live.textContent = sheet.name + " · " + v.selName();
}
