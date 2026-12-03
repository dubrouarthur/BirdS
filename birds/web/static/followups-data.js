// Pure data for the follow-up chips (followups.js), testable without a page (tests/js/followups.test.mjs).

// The sections a page can gain in one step (the code kit's own components: components.py "site", the demo's
// canvas_demo.pattern_step), in the order Bird offers them; a section the page has is never offered (hints.sections)
const SECTIONS = [
  ["timeline", ["Ajouter une frise", "Add a timeline"],
    ["Ajoute une section frise chronologique à la page.", "Add a timeline section to the page."]],
  ["team", ["Présenter l'équipe", "Introduce the team"],
    ["Ajoute une section équipe à la page.", "Add a team section to the page."]],
  ["faq", ["Ajouter une FAQ", "Add an FAQ"], ["Ajoute une section FAQ à la page.", "Add an FAQ section to the page."]],
];
/** Is an accent (#rgb or #rrggbb) already a green one? Then Bird offers blue instead of green. */
function greenish(hex) {
  let x = String(hex || "").replace("#", "");
  if (x.length === 3) x = [...x].map((c) => c + c).join("");
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(x.slice(i, i + 2), 16));
  return g > r && g > b;
}

/** More next steps for a web page once its hint chips are spent (audit 4: a mini-site's chips ran out after two
 * edits): a section it lacks, then another accent colour. Each one an edit the canvas makes, live and in the demo.
 * ``code`` is the canvas hints (code.hints): {sections: [ids], accent: "#rrggbb"}; returns [{label, prompt}]. */
export function siteMore(code, lg = "fr") {
  const i = lg === "en" ? 1 : 0;
  const have = new Set((code?.sections || []).map((s) => String(s).toLowerCase()));
  const out = SECTIONS.filter(([name]) => !have.has(name)).map(([, label, prompt]) => ({
    label: label[i], prompt: prompt[i] }));
  if (code?.accent) {
    const green = greenish(code.accent);
    out.push(green
      ? { label: ["Couleur bleue", "Blue accent"][i], prompt: ["Passe la couleur principale de la page en bleu.",
          "Make the page's main colour blue."][i] }
      : { label: ["Couleur verte", "Green accent"][i], prompt: ["Passe la couleur principale de la page en vert.",
          "Make the page's main colour green."][i] });
  }
  return out;
}
