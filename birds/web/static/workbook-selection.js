import { cellNumber, fmtNumber, L, MAX_COL, refName } from "./workbook-core.js";

// Yield between batches. No partial totals, and no new workbook request to compute them.
export function* selectionSummary(rows, ranges, lang) {
  const en = lang === "en";
  const size = ranges.reduce((n, x) => n + (x.r1 - x.r0 + 1) * (x.c1 - x.c0 + 1), 0);
  if (size <= 1) return "";
  if (size > 50000) return en ? "Selection too large for totals" : "Sélection trop grande pour les totaux";
  const missing = en ? "Some rows are not loaded" : "Certaines lignes ne sont pas chargées";
  const invalid = en ? "Check the selected values" : "Valeurs à vérifier dans la sélection";
  if (ranges.some(x => x.r1 - x.r0 + 1 > rows.size)) return missing;
  const seen = ranges.length > 1 ? new Set() : null;
  let count = 0, numbers = 0, sum = 0, correction = 0, visited = 0, percent = true;
  if (size > 1500) yield;
  for (const x of ranges) {
    for (let r = x.r0; r <= x.r1; r++) {
      const row = rows.get(r);
      if (!row) return missing;
      for (let c = x.c0; c <= x.c1; c++) {
        if (++visited % 1500 === 0 && visited < size) yield;
        if (seen) {
          const key = r * (MAX_COL + 1) + c;
          if (seen.has(key)) continue;
          seen.add(key);
        }
        const cell = row.get(c);
        if (!cell) continue;
        const [, shown, flags, edit] = cell;
        if (flags.includes("e")) return (en ? "Error in " : "Erreur en ") + refName(r, c);
        if (flags.includes("u")) return (en ? "Check formula in " : "Formule à vérifier en ") + refName(r, c);
        if (!flags.includes("n")) {
          if (shown !== "") count++;
          continue;
        }
        // Prefer the editable value. For formulas only the rendered result is available.
        const raw = !flags.includes("f") && edit != null;
        const pct = shown.includes("%");
        const value = cellNumber(raw ? edit : shown, lang);
        if (value === null) return invalid;
        const n = pct && !raw ? value / 100 : value;
        percent &&= pct;
        const next = sum + n;
        correction += Math.abs(sum) >= Math.abs(n) ? sum - next + n : n - next + sum;
        sum = next;
        numbers++;
        count++;
      }
    }
  }
  if (!count) return "";
  const w = L(lang);
  const result = [[w.count, fmtNumber(count, lang, 0)]];
  if (numbers) {
    sum = (sum + correction) * (percent ? 100 : 1);
    if (!Number.isFinite(sum)) return invalid;
    const format = n => (n && Math.abs(n) < 1e-6 ? n.toExponential(4).replace(".", en ? "." : ",")
      : fmtNumber(n, lang, 6)) + (percent ? (en ? "%" : " %") : "");
    result.unshift([w.sum, format(sum)], [w.mean, format(sum / numbers)]);
  }
  return result;
}

export function showSelection(el, rows, ranges, lang) {
  clearTimeout(el._batch);
  const job = selectionSummary(rows, ranges, lang);
  function run(first = false) {
    const { done, value } = job.next();
    if (!done) {
      if (first) el.textContent = lang === "en" ? "Calculating…" : "Calcul…";
      el._batch = setTimeout(run, 0);
      return;
    }
    if (typeof value === "string") {
      el.textContent = value;
      return;
    }
    el.replaceChildren(...value.map(([label, amount]) => {
      const pair = document.createElement("span");
      const strong = document.createElement("strong");
      strong.textContent = amount;
      pair.append(label + " ", strong);
      return pair;
    }));
  }
  run(true);
}
