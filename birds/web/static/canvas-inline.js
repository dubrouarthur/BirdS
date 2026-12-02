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
