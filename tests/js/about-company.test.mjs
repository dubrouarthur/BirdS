// « À propos » › « Bird dans mon entreprise » (company.js, company-i18n.js, views.js renderAbout, app.js
// #a-propos-entreprise): the section that makes a decision-maker want a small model, FR/EN parity, only claims the
// site and the press kit already make, and nothing to install (Bird local is by invitation). Run: node --test tests/js/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { sitePage } from "../../birds/web/static/account-data.js";
import { COMPANY_STRINGS } from "../../birds/web/static/company-i18n.js";

const read = (name) => readFileSync(new URL(`../../birds/web/static/${name}`, import.meta.url), "utf8");
const SRC = read("company.js");
const list = (name) => [...SRC.match(new RegExp(`export const ${name} = \\[([\\s\\S]*?)\\];`))[1].matchAll(/"([\w]+)"/g)].map((m) => m[1]);

test("French and English say the same things, and nothing is left empty", () => {
  const fr = Object.keys(COMPANY_STRINGS.fr);
  assert.deepEqual(fr, Object.keys(COMPANY_STRINGS.en));
  assert.ok(fr.every((k) => k.startsWith("biz.")));
  for (const lang of ["fr", "en"]) for (const k of fr) assert.ok(COMPANY_STRINGS[lang][k].trim(), `${lang} ${k}`);
  assert.equal(COMPANY_STRINGS.fr["biz.title"], "Bird dans mon entreprise");
  assert.equal(COMPANY_STRINGS.en["biz.title"], "Bird in my company");
});

test("every benefit, step and case drawn has its strings and an icon of the app's set", () => {
  const icons = read("core.js");
  const benefits = list("BENEFITS");
  const cases = list("CASES");
  assert.equal(benefits.length, 12); // six [key, icon] pairs: four to six benefits, never a wall
  assert.equal(cases.length, 6);
  for (let i = 0; i < benefits.length; i += 2) {
    for (const lang of ["fr", "en"]) assert.ok(COMPANY_STRINGS[lang][`biz.${benefits[i]}`] && COMPANY_STRINGS[lang][`biz.${benefits[i]}.p`], benefits[i]);
    assert.match(icons, new RegExp(`\\n  ${benefits[i + 1]}:`), benefits[i + 1]);
    // a title of two to four words
    const words = COMPANY_STRINGS.fr[`biz.${benefits[i]}`].replace(/[,?!]/g, "").split(/\s+/).length;
    assert.ok(words >= 2 && words <= 4, COMPANY_STRINGS.fr[`biz.${benefits[i]}`]);
  }
  for (const s of list("STEPS")) for (const lang of ["fr", "en"]) assert.ok(COMPANY_STRINGS[lang][`biz.${s}`] && COMPANY_STRINGS[lang][`biz.${s}.p`], s);
  for (let i = 0; i < cases.length; i += 2) {
    for (const suffix of ["", ".p", ".prompt"]) for (const lang of ["fr", "en"]) assert.ok(COMPANY_STRINGS[lang][`biz.case.${cases[i]}${suffix}`], cases[i] + suffix);
    assert.match(icons, new RegExp(`\\n  ${cases[i + 1]}:`), cases[i + 1]);
  }
});

test("the words: the brand's own claims, and never hardware, a figure, a price, a customer or an install", () => {
  const fr = Object.values(COMPANY_STRINGS.fr).join(" ");
  const en = Object.values(COMPANY_STRINGS.en).join(" ");
  for (const w of ["petit modèle", "conçu en France", "où vous voulez", "énergie disponible", "coût bien inférieur", "reste chez vous", "sources", "équipe Bird"])
    assert.ok(fr.includes(w), w);
  for (const w of ["small model", "designed in France", "where you want", "available energy", "much lower cost", "stays with you", "sources", "Bird team"])
    assert.ok(en.includes(w), w);
  for (const s of [fr, en]) {
    assert.doesNotMatch(s, /GPU|carte graphique|graphics card|qwen|serveur|server\b|\bkWh\b|€|\$|%|\d{2,}\s*(fois|times|x)\b/i);
    // Bird local is in closed beta, by invitation: nothing to download or install from here
    assert.doesNotMatch(s, /télécharg|download|install\.sh|curl |Bird local|certifi|ISO ?\d|SOC ?2|HDS|SecNumCloud|RGPD|GDPR/i);
    assert.doesNotMatch(s, /@|mailto:|https?:/);
  }
});

test("the one call to action is the site's « Entraîner Bird » page, same origin, and nothing without the site", () => {
  assert.equal(sitePage("/a-propos/", "fr", "training"), "/a-propos/entrainer");
  assert.equal(sitePage("/a-propos", "en", "training"), "/a-propos/en/training");
  for (const bad of [null, "", "https://evil.example/", "//evil.example/"]) assert.equal(sitePage(bad, "fr", "training"), null);
  for (const page of ["entrainer.html", "en/training.html"]) assert.ok(readFileSync(new URL(`../../site/${page}`, import.meta.url), "utf8").length > 1000, page);
  assert.match(SRC, /href && h\("a", \{ class: "btn btn-primary", href, target: "_blank", rel: "noopener"/);
  assert.equal((SRC.match(/btn-primary/g) || []).length, 1); // one primary button, no other link out
  assert.doesNotMatch(SRC.replace(/^\s*\/\/.*$/gm, ""), /mailto:|https?:\/\/|install/);
});

test("renderAbout draws the section after « Énergie », with its entry at the top; the app gives it an address", () => {
  const views = read("views.js");
  const about = views.slice(views.indexOf("export function renderAbout"), views.indexOf("// The bird mark"));
  assert.ok(about.indexOf("energyBlock(),") < about.indexOf("companyBlock({") && about.indexOf("companyBlock({") < about.indexOf('block(t("about.built")'));
  assert.match(about, /companyEntry\(\(\) => showCompany\(\$\("scroll"\)\)\)/);
  assert.match(about, /onTry: \(text\) => hooks\.onGuardDemo\?\.\(text\)/); // a fresh conversation, never appended
  // headings in order: the page's h2, the panel's h3, then h4 (benefits, sub-sections) and h5 (steps)
  assert.match(SRC, /h\("h3", \{ id: "biz-title"/);
  assert.doesNotMatch(SRC, /h\("h[126]"/);
  const app = read("app.js");
  assert.match(app, /const COMPANY_HASH = "#a-propos-entreprise";/);
  assert.match(app, /hash === COMPANY_HASH\s*\? "company"/);
  assert.match(app, /addEventListener\("bird:open-footprint", \(\) => showView\("footprint"\)\)/);
});

test("the rules: one column on a phone, more when the card is wide, no animation, one stylesheet", () => {
  const css = read("app.css");
  const part = css.slice(css.indexOf("/* « Bird dans mon entreprise »"), css.indexOf("/* ============================================================ attachments"));
  assert.match(part, /\.biz \{\s*container-type: inline-size;/);
  assert.match(part, /@container \(min-width: 34rem\) \{\s*\.biz-grid \{\s*grid-template-columns: repeat\(2, minmax\(0, 1fr\)\);/);
  assert.doesNotMatch(part.replace(/\/\*[\s\S]*?\*\//g, ""), /animation|transition|#[0-9a-f]{3,6}\b/i); // tokens only: light and dark follow
  assert.match(part, /@media \(pointer: coarse\)[\s\S]*min-block-size: 44px;/);
});
