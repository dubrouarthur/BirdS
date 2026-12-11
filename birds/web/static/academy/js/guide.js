// The bird guide (docs/ACADEMY.md § 5): a tip (neutral), a right answer (happy), an answer to review (surprised), an
// open question (thinking). The image is decorative; the text carries the meaning.

import { art } from "./art.js";
import { h } from "./dom.js";

export const MOODS = { neutral: "oiseau-academie", thinking: "oiseau-pensif", happy: "oiseau-content", surprised: "oiseau-surpris" };

export function guide(mood, text, { lang = "fr", label = "" } = {}) {
  const img = art(MOODS[mood] || MOODS.neutral, { lang });
  return h("aside", { class: `ac-guide is-${mood in MOODS ? mood : "neutral"}` },
    img ? h("div", { class: "ac-guide-bird" }, img) : null,
    h("div", { class: "ac-guide-text" }, label ? h("p", { class: "ac-guide-label", text: label }) : null, h("p", { text })));
}
