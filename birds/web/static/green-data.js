// « Votre empreinte avec Bird » and the « carte sobriété »: pure arithmetic and the card's SVG text (no DOM, no storage).
// Every figure comes from the meter (the answers' energy_wh, summed by footprint-data.js) or from a sourced constant of
// footprint-data.js (water ratio, the large assistants' per-prompt figures, the smartphone charge). green.js draws it;
// tests/js/green.test.mjs checks it.
import * as F from "./footprint-data.js";

/** The smartphone charge (US EPA), the one everyday unit counted in energy, whatever the grid. */
export const PHONE = F.EQUIVALENTS.find((e) => e.key === "phone");

/**
 * « More than N times less », rounded against Bird: the largest whole N strictly below the ratio (3.4 -> 3, 3.0 -> 2),
 * so the sentence is always true. Below 2 there is no « times » to claim: null.
 */
export function timesLess(ratio) {
  if (!(ratio > 0) || !Number.isFinite(ratio)) return null;
  const n = Math.ceil(ratio) - 1;
  return n >= 2 ? n : null;
}

const clamp01 = (v) => Math.max(0, Math.min(1, v));
/** What an illustration shows: the true share, with a thin visible floor when it is above zero (drawn larger, never smaller). */
export const visibleShare = (share, floor = 0.02) => (share > 0 ? Math.max(floor, clamp01(share)) : 0);

/**
 * The figures of the panel and the card, from a sum (footprint-data sumUsages or the device totals) and the large
 * assistants' references (footprint.js references(): wh, ml, url). The comparison uses the same number of answers at
 * the reference's per-prompt figure; `base` is the lowest reference (the comparison least favourable to Bird).
 */
export function sobriety(sum, refs = []) {
  const n = Number(sum?.energyN) || 0;
  const wh = n ? Number(sum.wh) || 0 : 0;
  const ml = F.water(wh);
  const perAnswer = n ? wh / n : 0;
  const vs = refs
    .filter((r) => r && r.wh > 0)
    .map((r) => {
      const refWh = n * r.wh;
      const refMl = n * (r.ml > 0 ? r.ml : F.water(r.wh));
      const ratio = wh > 0 ? refWh / wh : null;
      return { ...r, refWh, refMl, saved: refWh - wh, savedMl: refMl - ml, ratio, times: timesLess(ratio) };
    })
    .sort((a, b) => a.wh - b.wh);
  const base = vs[0] || null;
  const phoneShare = PHONE ? wh / PHONE.value : 0;
  return {
    n,
    wh,
    ml,
    perAnswer,
    vs,
    base,
    drop: base && base.refMl > 0 ? clamp01(ml / base.refMl) : 0,
    phoneShare,
    phoneFull: Math.floor(phoneShare),
    answersPerCharge: PHONE && perAnswer > 0 ? PHONE.value / perAnswer : null,
  };
}

// ------------------------------------------------------------------ the carte sobriété (SVG text, drawn here)

export const CARD = { width: 1200, height: 630 };
// The card is a picture people share: one fixed light palette (it is read outside the app), the brand's cobalt.
const C = {
  canvas: "#FAFAFC",
  surface: "#FFFFFF",
  ink: "#0D0D10",
  muted: "#52525B",
  line: "#E4E4E7",
  accent: "#1D4ED8",
  accentSoft: "#DBE5FB",
};
const FONT = "Inter, 'Segoe UI', system-ui, -apple-system, Roboto, Helvetica, Arial, sans-serif";
const SERIF = "Fraunces, Georgia, 'Times New Roman', serif";

/** Lines of at most `max` characters, cut between words (an SVG <text> never wraps on its own). */
export function wrap(s, max) {
  const lines = [];
  let line = "";
  for (const word of String(s || "").split(/\s+/).filter(Boolean)) {
    if (line && line.length + 1 + word.length > max) {
      lines.push(line);
      line = word;
    } else line = line ? `${line} ${word}` : word;
  }
  if (line) lines.push(line);
  return lines;
}

export const esc = (s) =>
  String(s ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");

/** The water drop, 100 × 132, its outline dashed (the large assistant) and filled from the bottom (Bird). */
export const DROP_PATH = "M50 4C50 4 10 54 10 86a40 40 0 0 0 80 0C90 54 50 4 50 4z";
export const DROP_BOX = { top: 4, bottom: 126 };
/** The y of the fill line for a share of the drop's height (the drop is read by its level, like a glass). */
export const dropLevel = (share) => DROP_BOX.bottom - (DROP_BOX.bottom - DROP_BOX.top) * share;

// The Bird mark (index.html), a constant.
const MARK =
  '<path d="M5 49C15 45.5 26 40.5 36 34.5c3-1.8 5.2-5.1 8.4-7.1 3.9-2.4 8.6-1.5 10.8 1.9L61.5 30.4l-5.6 2.3c-1 3.1-3.4 5.7-6.9 7.4C38 45.2 22 49.5 5 49z"/><path d="M40.5 31.5C38.5 21 30 10.5 14.5 5.5c4.2 6.8 6.2 14.2 8.2 20.9 1.3 4.3 3.3 8.2 6.8 11.3z"/><path d="M43.5 28.5c.5-7.8 3.8-15.8 10.8-22.3-1 5.9-.3 10.7-.8 15.3-.3 3.2-1.7 5.8-4.6 7.6z"/>';

/**
 * The card as an SVG document. `m` holds already-formatted strings (green.js formats with the app's units):
 * { lang, kicker, title, big, bigLabel, stats: [{label, value}] (3), headline, notes: [string], demo, drop (0..1),
 *   tagline, url }. Nothing in it is fetched: no image, no font file, no link: a file that opens anywhere.
 */
export function cardSvg(m) {
  const { width: W, height: H } = CARD;
  const stats = (m.stats || []).slice(0, 3);
  const level = dropLevel(visibleShare(m.drop));
  const text = (x, y, size, weight, fill, s, extra = "") =>
    `<text x="${x}" y="${y}" font-family="${esc(FONT)}" font-size="${size}" font-weight="${weight}" fill="${fill}"${extra}>${esc(s)}</text>`;
  const statCells = stats
    .map((s, i) => {
      const x = 72 + i * 250;
      return (
        `<line x1="${x}" y1="372" x2="${x + 226}" y2="372" stroke="${C.line}" stroke-width="2"/>` +
        text(x, 402, 18, 500, C.muted, s.label) +
        text(x, 440, 30, 600, C.ink, s.value, ' style="font-variant-numeric:tabular-nums"')
      );
    })
    .join("");
  const notes = (m.notes || [])
    .flatMap((n) => wrap(n, 136))
    .slice(0, 4)
    .map((n, i) => text(72, 530 + i * 19, 15, 400, C.muted, n))
    .join("");
  return [
    `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" lang="${esc(m.lang || "fr")}" role="img" aria-label="${esc(`${m.title} · ${m.big} ${m.bigLabel}`)}">`,
    `<title>${esc(m.title)}</title>`,
    `<rect width="${W}" height="${H}" fill="${C.canvas}"/>`,
    `<rect x="24.5" y="24.5" width="${W - 49}" height="${H - 49}" rx="12" fill="${C.surface}" stroke="${C.line}"/>`,
    // brand line
    `<g transform="translate(72 66) scale(0.5)" fill="${C.ink}">${MARK}</g>`,
    text(112, 90, 26, 700, C.ink, "Bird", ' letter-spacing="-0.5"'),
    text(W - 72, 90, 18, 500, C.muted, m.tagline || "", ' text-anchor="end"'),
    // kicker, title, the big number
    text(72, 160, 16, 600, C.muted, (m.kicker || "").toUpperCase(), ' letter-spacing="1.6"'),
    `<text x="72" y="214" font-family="${esc(SERIF)}" font-size="44" font-weight="500" fill="${C.ink}" letter-spacing="-0.8">${esc(m.title)}</text>`,
    text(72, 300, 76, 600, C.accent, m.big, ' letter-spacing="-2" style="font-variant-numeric:tabular-nums"'),
    text(72, 334, 20, 400, C.muted, m.bigLabel),
    statCells,
    m.headline ? text(72, 500, 22, 600, C.ink, m.headline) : "",
    notes,
    // the drop: the dashed outline is the large assistant's water for the same answers, the fill Bird's
    `<g transform="translate(870 172) scale(2.2)">`,
    `<clipPath id="card-drop"><path d="${DROP_PATH}"/></clipPath>`,
    `<path d="${DROP_PATH}" fill="${C.canvas}"/>`,
    `<rect x="0" y="${level.toFixed(2)}" width="100" height="${(DROP_BOX.bottom - level + 6).toFixed(2)}" fill="${C.accent}" clip-path="url(#card-drop)"/>`,
    `<path d="${DROP_PATH}" fill="none" stroke="${C.ink}" stroke-width="1.6" stroke-dasharray="4 3.2" stroke-linecap="round"/>`,
    `</g>`,
    text(980, 480, 15, 500, C.muted, m.dropLabel || "", ' text-anchor="middle"'),
    // top right, under the tagline: the address, then the demo flag
    [m.url && text(W - 72, 116, 16, 600, C.ink, m.url, ' text-anchor="end"'), m.demo && text(W - 72, m.url ? 140 : 116, 16, 600, C.muted, m.demo, ' text-anchor="end"')].filter(Boolean).join(""),
    `</svg>`,
  ].join("");
}

/** A file name for the card: carte-sobriete-bird-2026-12-02.png */
export const cardName = (lang, date, ext) =>
  `${lang === "en" ? "bird-frugality-card" : "carte-sobriete-bird"}-${date.toISOString().slice(0, 10)}.${ext}`;

// ------------------------------------------------------------------ the Easter egg's key sequence (delight.js)

export const KONAMI = ["arrowup", "arrowup", "arrowdown", "arrowdown", "arrowleft", "arrowright", "arrowleft", "arrowright", "b", "a"];

/** Feeds one key; returns the new progress (KONAMI.length when the code is complete). */
export function konamiStep(progress, key) {
  const k = String(key || "").toLowerCase();
  if (k === KONAMI[progress]) return progress + 1;
  return k === KONAMI[0] ? (progress === 2 ? 2 : 1) : 0; // ↑ ↑ ↑ keeps two ↑
}
