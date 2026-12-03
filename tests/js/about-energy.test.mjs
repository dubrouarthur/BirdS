// « À propos » › « Énergie » (views.js renderAbout, account-data.js energyLink, i18n.js): Bird's energy philosophy in
// the app, FR/EN parity, and the link to the site's energy page (same origin only). Run: node --test tests/js/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { energyLink } from "../../birds/web/static/account-data.js";
import { STRINGS } from "../../birds/web/static/i18n.js";

const KEYS = ["about.energy", "about.energy.lead", "about.energy.scale", "about.energy.ambition", "about.energy.more"];

test("the energy page of the site, in the page's language, under the site's own address", () => {
  assert.equal(energyLink("/a-propos/", "fr"), "/a-propos/energie");
  assert.equal(energyLink("/a-propos", "en"), "/a-propos/en/energy");
  assert.equal(energyLink("/a-propos/", "de"), "/a-propos/energie");
  // no site on this deployment, or anything but a same-origin path: no link
  for (const bad of [null, undefined, "", "https://evil.example/", "//evil.example/", 3]) assert.equal(energyLink(bad, "fr"), null);
});

test("the « Énergie » section says the philosophy, the ambition and renewable energy, in both languages", () => {
  for (const lang of ["fr", "en"]) for (const k of KEYS) assert.ok(STRINGS[lang][k], `${lang} ${k}`);
  const fr = KEYS.map((k) => STRINGS.fr[k]).join(" ");
  const en = KEYS.map((k) => STRINGS.en[k]).join(" ");
  for (const w of ["rapprocher les besoins de l'énergie disponible", "adaptée aux ressources", "non-sens", "objectifs carbone",
    "utile à tous", "pragmatique", "l'ambition d'investir", "infrastructure énergétique", "renouvelable", "pas seulement décarbonée"])
    assert.ok(fr.includes(w), w);
  for (const w of ["bringing needs closer to available energy", "fit its resources", "makes no sense", "carbon targets",
    "useful to everyone", "pragmatic", "ambition to invest", "energy infrastructure", "renewable", "not only low-carbon"])
    assert.ok(en.includes(w), w);
  // an ambition, never an investment already made; never hardware, a base model or where the model runs
  for (const s of [fr, en]) assert.doesNotMatch(s, /GPU|carte graphique|graphics card|qwen|\bMW\b|investi\b|invested|a investi/i);
});

test("renderAbout shows the « Énergie » panel right after « Installez-le où vous voulez », with its page link", () => {
  const src = readFileSync(new URL("../../birds/web/static/views.js", import.meta.url), "utf8");
  const about = src.slice(src.indexOf("export function renderAbout"), src.indexOf("// The bird mark"));
  assert.ok(about.indexOf('block(t("about.where")') < about.indexOf("energyBlock(),"));
  assert.match(about, /id: "about-energy"/);
  assert.match(about, /energyLink\(state\.health\?\.site_url, state\.prefs\.lang\)/);
  assert.match(about, /target: "_blank", rel: "noopener", text: t\("about\.energy\.more"\)/);
});
