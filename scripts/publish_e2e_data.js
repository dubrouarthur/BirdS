// « Garder les données » in a real browser, against scripts/publish_demo.py (the real app, a FAKE Vercel and a FAKE
// Supabase: docs/PUBLISH.md § Garder les données):
//   python scripts/publish_demo.py --port 9591 --github --data &
//   BIRD_URL=http://127.0.0.1:9591/ [SHOTS=dir] [SIZES=1280,360] [SCHEMES=light,dark] node scripts/publish_e2e_data.js
// It walks: an app with a data plan (bird.data.json), line 2 « Garder les données » and its connection in another
// tab, the choice of the person's project, the card's « Données » row (the tables, who reads them), the data step
// first, « Données : 2 tables prêtes »; then a table of the person's in the way (the card blocks, nothing is
// touched), a new project created by Bird in a region Supabase offers, a table the database refuses (what was made
// and what was not, nothing online), and Réglages (Supabase next to Vercel, « Déconnecter »). With SHOTS, a
// screenshot of each.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
const URL0 = process.env.BIRD_URL || "http://127.0.0.1:9591/";
const OUT = process.env.SHOTS || "";
const SIZES = (process.env.SIZES || "1280").split(",").map(Number);
const SCHEMES = (process.env.SCHEMES || "light").split(",");
const LANG = process.env.BIRD_LANG || "fr";
if (OUT) fs.mkdirSync(OUT, { recursive: true });
const failures = [];
const check = (ok, what) => { if (!ok) { failures.push(what); console.log("FAIL", what); } };

async function shot(p, name, w, scheme) {
  if (!OUT) return;
  await p.waitForTimeout(250);
  await p.screenshot({ path: path.join(OUT, `${name}-${w}-${scheme === "dark" ? "sombre" : "clair"}.png`) });
}

async function walk(browser, w, scheme) {
  const phone = w < 600;
  const ctx = await browser.newContext({ viewport: { width: w, height: phone ? 760 : 860 }, colorScheme: scheme, isMobile: phone, hasTouch: phone, deviceScaleFactor: 2, locale: LANG === "en" ? "en-US" : "fr-FR" });
  // no third party is ever reached: both consent screens are the demo's own pages, a link to supabase.com is not followed
  await ctx.route((u) => u.origin !== new URL(URL0).origin, (r) => r.abort());
  const third = [];
  ctx.on("request", (r) => { const u = new URL(r.url()); if (u.origin !== new URL(URL0).origin) third.push(r.url()); });
  const p = await ctx.newPage();
  const errs = [];
  p.on("pageerror", (e) => errs.push(String(e)));
  await p.addInitScript((lang) => {
    try {
      if (!sessionStorage.getItem("seen")) { localStorage.clear(); localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true })); }
      sessionStorage.setItem("seen", "1");
    } catch {}
  }, LANG);
  const get = (url) => p.evaluate(async (u) => (await fetch(u)).json(), url);
  await p.goto(URL0);
  await p.waitForTimeout(900);
  await get("/__fake/reset");
  const open = async (name) => {
    const seed = await get(`/__fake/seed?data=1&name=${encodeURIComponent(name)}`);
    await p.evaluate(async (project) => {
      const base = [...document.querySelectorAll("script[type=module]")].map((s) => s.src).find((s) => s.includes("/static/")).replace(/[^/]+$/, "");
      const st = await (await fetch("/api/code/project/state", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ project }) })).json();
      const lazy = await import(base + "lazy.js");
      await lazy.load();
      await lazy.mods.canvas.openRepo(st, () => true);
    }, seed.project);
    await p.waitForSelector(".cv-tabs");
    await p.locator("#cv-tab-preview").click().catch(() => {});
    await p.locator('[data-k="publish"]').waitFor({ timeout: 8000 });
    return seed;
  };
  const allow = async (button, url) => {
    const [tab] = await Promise.all([ctx.waitForEvent("page"), p.locator(`[data-k="${button}"]`).click()]);
    await tab.waitForURL(url);
    await tab.locator("#allow").click();
    await tab.waitForSelector(".pd.is-ok, .pd.is-failed");
    check((await tab.locator(".pd.is-ok").count()) === 1, `the landing page says the connection worked (${button})`);
    check(!/sbp_oauth_|sbr_|vca_/.test(await tab.content()), "no token on the landing page");
    return tab;
  };
  await open("Invités de la fête");

  // --- the checklist: three lines, the data one between Vercel and GitHub, the tables named from the plan
  await p.locator('[data-k="publish"]').click();
  await p.locator('[data-k="pub-supabase"]').waitFor();
  check((await p.locator(".pb-line").count()) === 3, "three lines: mettre en ligne, garder les données, garder le code");
  const line2 = p.locator('.pb-line[data-line="supabase"]');
  const l2 = await line2.innerText();
  check(/2 tables\s?: guests, notes/.test(l2), "line 2 names the plan's tables: " + l2);
  await shot(p, "d1-lignes", w, scheme);
  let tab = await allow("pub-vercel", /__fake\/vercel\/install/);
  await tab.close();
  await p.locator('.pb-line.is-done[data-line="vercel"]').waitFor({ timeout: 8000 });
  tab = await allow("pub-supabase", /__fake\/supabase\/authorize/);
  check(/Supabase est connecté|Supabase is connected/.test(await tab.locator(".pd-title").innerText()), "the landing page names Supabase");
  await shot(tab, "d2-retour-supabase", w, scheme);
  await tab.close();
  await p.locator('[data-k="pub-data-project"]').waitFor({ timeout: 8000 });
  check(await p.evaluate(() => document.activeElement?.dataset.k === "pub-data-project"), "focus lands on the project chooser");
  check((await p.locator('[data-k="pub-continue"]').count()) === 0, "nothing to continue to before a project is chosen");
  await shot(p, "d2-choisir", w, scheme);

  // --- the person's project « Fête »: the card lists exactly the tables, who reads them, the file the app gets
  const fete = await p.locator('[data-k="pub-data-project"] option').evaluateAll((os) => os.find((o) => o.textContent.startsWith("Fête"))?.value);
  await p.locator('[data-k="pub-data-project"]').selectOption(fete);
  await p.locator('.pb-line.is-done[data-line="supabase"]').waitFor();
  await shot(p, "d2-choisi", w, scheme);
  await p.locator('[data-k="pub-continue"]').click();
  await p.locator(".pb-card").waitFor();
  const data = p.locator('[data-k="pub-card-data"]');
  const dataText = await data.innerText();
  check(/Votre projet Supabase «\sFête\s»|Your Supabase project “Fête”/.test(dataText), "the card names the project: " + dataText);
  check(/guests · (à créer|to create) · (lecture par tous|read by anyone)/.test(dataText), "guests: to create, read by anyone");
  check(/notes · (à créer|to create) · (lecture et écriture par son auteur|read and written by its signed-in author)/.test(dataText), "notes: its author only");
  check(dataText.includes("bird.supabase.json"), "the card names the file the app receives");
  check(!/sb_secret_|service_role|sbp_/.test(await p.locator("dialog.pb-dialog").innerHTML()), "no secret on the card");
  await data.scrollIntoViewIfNeeded();
  await shot(p, "d3-carte-donnees", w, scheme);

  // --- the publication: the data first, then the app; Bird's own check of the tables
  await p.locator('[data-k="pub-go"]').click();
  await p.locator(".pb-steps").waitFor();
  check((await p.locator(".pb-steps li").first().getAttribute("data-step")) === "data", "the data step comes first");
  await p.locator('[data-k="pub-open"]').waitFor({ timeout: 30000 });
  check((await p.locator(".pb-steps li.is-ok").count()) === 5, "five steps done");
  check(/2 tables prêtes dans votre projet Supabase «\sFête\s»|2 tables ready in your Supabase project “Fête”/.test(await p.locator('[data-k="pub-done-data"]').innerText()), "« Données : 2 tables prêtes »");
  let sb = await get("/__fake/supabase");
  check(JSON.stringify(sb.projects.abcdefghijklmnopqrst.tables) === JSON.stringify(["guests", "notes"]), "the two tables exist in the person's project");
  await shot(p, "d4-en-ligne", w, scheme);
  await p.locator('[data-k="pub-close"]').click();
  await p.locator('[data-k="publish"].is-live').waitFor({ timeout: 8000 });

  // --- another app, a table of the person's named « guests » in « Fête »: the card blocks, nothing is touched
  await get("/__fake/supabase?foreign=guests&empty=1&project=Fête");
  await open("Liste de courses");
  await p.locator('[data-k="publish"]').click();
  await p.locator('[data-k="pub-data-project"]').waitFor({ timeout: 8000 });
  const only = await p.locator('[data-k="pub-data-project"] option').evaluateAll((os) => os.find((o) => o.textContent.startsWith("Fête"))?.value);
  await p.locator('[data-k="pub-data-project"]').selectOption(only);
  await p.locator('[data-k="pub-continue"]').click();
  await p.locator('[data-k="pub-data-blocked"]').waitFor();
  check(await p.locator('[data-k="pub-go"]').isDisabled(), "« Publier » stays greyed while a table blocks");
  check(/n'a pas été créée par Bird|was not created by Bird/.test(await p.locator('[data-k="pub-data-blocked"]').innerText()), "the card says why");
  await p.locator('[data-k="pub-data-blocked"]').scrollIntoViewIfNeeded();
  await shot(p, "d5-conflit", w, scheme);

  // --- « Choisir un autre projet » → a new project, created by Bird in a region Supabase offers
  await p.locator('[data-k="pub-data-blocked"] [data-k="pub-data-other"]').click();
  await p.locator('[data-k="pub-data-project"]').waitFor();
  // Supabase does not answer the regions: said on line 2 with « Réessayer », and the next try asks again
  await get("/__fake/supabase?fail=regions");
  await p.locator('[data-k="pub-data-project"]').selectOption("new");
  await p.locator('[data-k="pub-data-region-retry"]').waitFor({ timeout: 8000 });
  check((await p.locator('[data-k="pub-data-note"]').innerText()).length > 0, "the regions that could not be read are said");
  await shot(p, "d6-regions-echec", w, scheme);
  await get("/__fake/supabase?fail=");
  await p.locator('[data-k="pub-data-region-retry"]').click();
  await p.locator('[data-k="pub-data-region"]').waitFor();
  check((await p.locator('[data-k="pub-data-note"]').count()) === 0, "once read, the note is gone");
  check((await p.locator('[data-k="pub-data-region"]').inputValue()) === "emea", "the region Supabase suggests is chosen first");
  await shot(p, "d6-nouveau-projet", w, scheme);
  await p.locator('[data-k="pub-continue"]').click();
  await p.locator('[data-k="pub-card-data"]').waitFor();
  check(/Nouveau projet Supabase «\sliste-de-courses\s» · Inès Martin · région Europe|New Supabase project “liste-de-courses” · Inès Martin · region Europe/.test(await p.locator('[data-k="pub-card-data"]').innerText()), "the card says the new project, its organization and region");
  await p.locator('[data-k="pub-card-data"]').scrollIntoViewIfNeeded();
  await shot(p, "d6-carte-nouveau", w, scheme);

  // --- the database refuses the second table: what was made, what was not, nothing online
  await get("/__fake/supabase?fail=sql:notes");
  await p.locator('[data-k="pub-go"]').click();
  await p.locator('.pb-steps li.is-failed[data-step="data"]').waitFor({ timeout: 30000 });
  const said = await p.locator(".pb-note.is-bad").innerText();
  check(/Tables prêtes\s: guests\. Non créées\s: notes\.|Tables ready: guests\. Not created: notes\./.test(said), "the failure says which tables exist and which do not");
  check(/n'a pas été mise en ligne|was not put online/.test(said), "the failure says the app is not online");
  check(/créé dans votre compte|created in your account/.test(said), "the failure says the project was created");
  check((await p.locator('.pb-steps li.is-ok').count()) === 0, "no step after the data one went green");
  await shot(p, "d7-echec", w, scheme);
  // the retry reuses the project Bird created, never a second one
  await get("/__fake/supabase?fail=");
  await p.locator('[data-k="pub-retry"]').click();
  await p.locator(".pb-card").waitFor({ timeout: 8000 });
  await p.locator('[data-k="pub-go"]').click();
  await p.locator('[data-k="pub-open"]').waitFor({ timeout: 30000 });
  sb = await get("/__fake/supabase");
  check(sb.created === 1, "one project created for this app, after a retry too");
  await p.locator('[data-k="pub-close"]').click();

  // --- Réglages › Connecteurs: Supabase next to Vercel, « Déconnecter » behind a confirmation
  await p.evaluate(async () => {
    const base = [...document.querySelectorAll("script[type=module]")].map((s) => s.src).find((s) => s.includes("/static/")).replace(/[^/]+$/, "");
    const m = await import(base + "connectors.js");
    await m.openConnectorCatalog(document.body);
  });
  const set = p.locator('[data-k="pub-set-supabase"]');
  await p.locator('[data-k="pub-set-sb-off"]').waitFor({ timeout: 8000 });
  check((await set.innerText()).includes("Supabase"), "Réglages shows the Supabase connection");
  check(!/sbp_oauth_|sbr_/.test(await set.innerHTML()), "no token in Réglages");
  await set.scrollIntoViewIfNeeded();
  await shot(p, "d8-reglages", w, scheme);
  await p.locator('[data-k="pub-set-sb-off"]').click();
  check(await p.evaluate(() => document.activeElement?.dataset.k === "pub-set-sb-off-no"), "the confirmation focuses « Annuler »");
  await shot(p, "d8-deconnecter", w, scheme);
  await p.locator('[data-k="pub-set-sb-off-yes"]').click();
  await p.locator('[data-k="pub-set-sb-connect"]').waitFor();
  check(await p.locator('[data-k="pub-set-off"]').count() === 1, "Vercel stays connected");
  await shot(p, "d8-deconnecte", w, scheme);
  // then Vercel: the Supabase block keeps saying « non connecté » (never a stale « Connecté »)
  await p.locator('[data-k="pub-set-off"]').click();
  await p.locator('[data-k="pub-set-off-yes"]').click();
  await p.locator('[data-k="pub-set-connect"]').waitFor({ timeout: 8000 });
  check(await p.locator('[data-k="pub-set-sb-connect"]').count() === 1 && await p.locator('[data-k="pub-set-sb-off"]').count() === 0, "Supabase still disconnected after Vercel's « Déconnecter »");
  await p.locator(".cn-catalog").evaluate((d) => d.close());
  check(errs.length === 0, "no page error: " + errs.join(" | "));
  check(third.length === 0, "the page contacted no third party: " + third.join(" "));
  await ctx.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const scheme of SCHEMES) for (const w of SIZES) await walk(browser, w, scheme);
  } finally {
    await browser.close();
  }
  if (failures.length) { console.log(failures.length + " failure(s)"); process.exit(1); }
  console.log("ok");
})().catch((e) => { console.error(e); process.exit(1); });
