// Run with: node --test tests/js/followups.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { siteMore } from "../../birds/web/static/followups-data.js";

test("a page whose hint chips are spent still gets two next steps (audit 4)", () => {
  const got = siteMore({ sections: ["portrait", "vie", "chiffres", "faq"], accent: "#3047c9" }, "fr");
  assert.ok(got.length >= 2);
  assert.deepEqual(got.map((c) => c.label), ["Ajouter une frise", "Présenter l'équipe", "Couleur verte"]);
  assert.ok(got.every((c) => /\.$/.test(c.prompt) && c.prompt.includes("page")));
});

test("a section the page has, or the colour it already wears, is never offered again", () => {
  const got = siteMore({ sections: ["timeline", "team", "faq"], accent: "#0D9488" }, "en");
  assert.deepEqual(got, [{ label: "Blue accent", prompt: "Make the page's main colour blue." }]);
  assert.deepEqual(siteMore({ sections: [] }, "en").map((c) => c.label),
    ["Add a timeline", "Introduce the team", "Add an FAQ"]);
  assert.deepEqual(siteMore(null), siteMore({}));
});
