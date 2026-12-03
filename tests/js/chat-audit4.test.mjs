// Chat audit 4 (2026-12-03): English strings read as English, the « / » menu speaks the page's language, the
// site's pages open in the page's language, and a thrifty connection downloads nothing ahead of need.
import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const STATIC = join(dirname(fileURLToPath(import.meta.url)), "../../birds/web/static");

/** Every {fr, en} dictionary exported by the i18n modules. */
async function dictionaries() {
  const out = [];
  for (const f of readdirSync(STATIC).filter((n) => n === "i18n.js" || n.endsWith("-i18n.js"))) {
    const mod = await import(join(STATIC, f));
    for (const [name, v] of Object.entries(mod))
      if (v && typeof v === "object" && v.en && v.fr) out.push([`${f}:${name}`, v.en]);
  }
  return out;
}

test("English strings use English quotes and no French spacing before : ; ? !", async () => {
  const bad = [];
  for (const [where, en] of await dictionaries())
    for (const [k, v] of Object.entries(en)) {
      if (typeof v !== "string") continue;
      // « Langue / Language »-style bilingual labels name both languages on purpose: none carries guillemets
      if (/[«»]/.test(v)) bad.push(`${where} ${k}: guillemets`);
      // a French space before : ; ? ! (a URL scheme or « 9 : 00 » aside)
      else if (/[A-Za-z)”"'] [;?!](\s|$)/.test(v) || /[A-Za-z)”] :(\s|$)/.test(v)) bad.push(`${where} ${k}: « ${v.slice(0, 60)} »`);
    }
  assert.deepEqual(bad, []);
});

test("the « / » menu shows each command in the page's language, both words work", async () => {
  const { ACTIONS, cmdOf, slashList } = await import(join(STATIC, "quick-actions.js"));
  const by = (k) => ACTIONS.find((a) => a.key === k);
  assert.equal(cmdOf(by("weather"), "fr"), "meteo");
  assert.equal(cmdOf(by("weather"), "en"), "weather");
  assert.equal(cmdOf(by("chart"), "fr"), "graphique");
  assert.equal(cmdOf(by("sheet"), "en"), "sheet");
  assert.equal(cmdOf(by("sheet"), "fr"), "tableur");
  assert.equal(cmdOf(by("summary"), "en"), "summary");
  const t = (k) => k;
  for (const q of ["weather", "meteo", "chart", "graphique", "map", "carte"])
    assert.ok(slashList(q, t).length, `/${q} finds its action`);
});

test("the site's pages follow the page's language", async () => {
  const { sitePage, legalLinks } = await import(join(STATIC, "account-data.js"));
  assert.equal(sitePage("/a-propos/", "en"), "/a-propos/en/");
  assert.equal(sitePage("/a-propos", "fr"), "/a-propos/");
  assert.equal(sitePage("/a-propos/", "en", "footprint"), "/a-propos/en/footprint");
  assert.equal(sitePage("/a-propos/", "fr", "footprint"), "/a-propos/empreinte");
  assert.equal(sitePage("https://evil.example/", "en"), null);
  assert.equal(sitePage(null, "fr"), null);
  const en = legalLinks("/a-propos/", "en");
  assert.match(en.privacy, /en\/privacy$/);
  assert.match(en.terms, /en\/terms$/);
});

test("Save-Data or a 2G link: nothing is preloaded", async () => {
  const { thrifty } = await import(join(STATIC, "lazy.js"));
  assert.equal(thrifty({ connection: { saveData: true } }), true);
  assert.equal(thrifty({ connection: { effectiveType: "slow-2g" } }), true);
  assert.equal(thrifty({ connection: { effectiveType: "2g" } }), true);
  assert.equal(thrifty({ connection: { effectiveType: "4g", saveData: false } }), false);
  assert.equal(thrifty({}), false);
});
