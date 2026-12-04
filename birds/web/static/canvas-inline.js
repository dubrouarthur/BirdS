// Inline Markdown of a canvas field (a list item, a callout, a bullet of a slide, a table cell…), drawn the way
// the exported file draws it: the same rule as office.inline_runs (bold, `code`, a link's label, italic markers
// dropped). A small model writes « **Habitants** : jardiniers… » in its bullets (live, 28/11/2026): the preview
// showed the stars, the .docx / .pptx showed bold. Pure, no DOM: tests/js/canvas-inline.test.mjs and
// tests/test_canvas_inline.py run the same cases (tests/fixtures/canvas_inline.json).

const INLINE = /(\*\*[^*\n]+\*\*|__[^_\n]+__|`[^`\n]+`|\[[^\]\n]+\]\([^)\s]+\))/;
const ITALIC = /(?<![\w*])\*(?!\s)([^*\n]+?)\*(?![\w*])/g;

/** [[style, text]] with style in "", "b", "code" (office.inline_runs). */
export function inlineRuns(text) {
  const out = [];
  const whole = new RegExp(`^${INLINE.source}$`);
  for (const part of String(text ?? "").split(INLINE)) {
    if (!part) continue;
    const marked = whole.test(part); // a stray « ** » is text, never cut
    if (marked && (part.startsWith("**") || part.startsWith("__")))
      out.push(["b", part.slice(2, -2)]);
    else if (marked && part.startsWith("`"))
      out.push(["code", part.slice(1, -1)]);
    else if (marked && part.startsWith("["))
      out.push(["", part.slice(1, part.indexOf("]("))]);
    else out.push(["", part.replace(ITALIC, "$1")]);
  }
  return out;
}

/** True when the text has a marker the preview would otherwise print as is. */
export const hasInline = (text) => {
  const s = String(text ?? "");
  return INLINE.test(s) || new RegExp(ITALIC.source).test(s);
};

/** The text without its markers (what a reader sees). */
export const plainText = (text) =>
  inlineRuns(text)
    .map((r) => r[1])
    .join("");

// « [n] » after words (a deck's citation, citations.attach): the source's mark, never printed raw. A « [n] » that
// opens the text (« [1] Titre — https://… », the Sources slide) is the list itself, left as written.
const CITE = /\s?\[(\d{1,3})\]/g;

/** [[kind, text]] with kind "" (text) or "cite" (text = the number). */
export function citeSplit(text) {
  const s = String(text ?? "");
  const out = [];
  let pos = 0;
  for (const m of s.matchAll(CITE)) {
    if (!s.slice(0, m.index).trim()) continue;
    if (m.index > pos) out.push(["", s.slice(pos, m.index)]);
    out.push(["cite", m[1]]);
    pos = m.index + m[0].length;
  }
  if (pos < s.length) out.push(["", s.slice(pos)]);
  return out;
}

/** The letter a card's badge shows: the first letter or digit of its title (« <Entreprises> » → « E »), "" when
 * there is none (the badge is then a plain dot, never « < », « ? » or « [ »). */
export function initialOf(title) {
  const m = /[\p{L}\p{N}]/u.exec(plainText(String(title ?? "").replace(CITE, "")));
  return m ? m[0].toLocaleUpperCase() : "";
}
