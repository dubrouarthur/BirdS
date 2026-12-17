// « Publier » end to end in a real browser, against scripts/publish_demo.py (the real app, a FAKE Vercel):
//   python scripts/publish_demo.py --port 9591 --github &
//   BIRD_URL=http://127.0.0.1:9591/ [SHOTS=dir] [SIZES=1280,360] [SCHEMES=light,dark] node scripts/publish_e2e.js
// It walks: the button on a code canvas, the dialog, « Connecter Vercel » in another tab (the demo's fake consent page), the landing page, the signed card, the real steps, « Votre app est en ligne », then an
// update, « Gérer », a rollback, « Retirer du web » and « Déconnecter ». It asserts along the way (exit code 1 on
// a failure) and, with SHOTS, saves a screenshot of every screen (look at them).
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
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
  // no third party is ever reached: the consent screen is the demo's own page, and a link to vercel.com is not followed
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
  await p.goto(URL0);
  await p.waitForTimeout(900);
  const seed = await p.evaluate(async () => { await fetch("/__fake/reset"); return (await fetch("/__fake/seed")).json(); });
  // open the seeded project as a code canvas, the way « Connecter un dépôt » does (canvas.js openRepo)
  await p.evaluate(async (project) => {
    const base = [...document.querySelectorAll("script[type=module]")].map((s) => s.src).find((s) => s.includes("/static/")).replace(/[^/]+$/, "");
    const st = await (await fetch("/api/code/project/state", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ project }) })).json();
    const lazy = await import(base + "lazy.js");
    await lazy.load();
    await lazy.mods.canvas.openRepo(st, () => true);
  }, seed.project);
  await p.waitForSelector(".cv-tabs");
  await p.locator("#cv-tab-preview").click().catch(() => {});
  const chip = p.locator('[data-k="publish"]');
  await chip.waitFor({ timeout: 8000 });
  check(/Publier|Publish/.test(await chip.getAttribute("aria-label")), "the button is named « Publier »");
  await p.waitForTimeout(600);
  await shot(p, "f1-bouton", w, scheme);

  // --- the dialog, nothing connected
  await chip.click();
  const dlg = p.locator("dialog.pb-dialog");
  await dlg.waitFor();
  await p.locator('[data-k="pub-vercel"]').waitFor();
  check(await dlg.evaluate((d) => d.matches(":modal")), "the dialog is modal (focus stays inside)");
  check(await p.evaluate(() => document.activeElement?.dataset.k === "pub-vercel"), "focus lands on « Connecter Vercel »");
  check((await p.locator(".pb-line").count()) === 2, "two lines: mettre en ligne, garder le code");
  await shot(p, "f2-dialogue", w, scheme);
  await p.locator('[data-k="pub-facts"]').click();
  await shot(p, "f2-ce-que-bird-voit", w, scheme);
  await p.locator('[data-k="pub-facts"]').click();

  // --- « Connecter Vercel »: another tab; this one keeps the work and updates by itself
  const [tab] = await Promise.all([ctx.waitForEvent("page"), p.locator('[data-k="pub-vercel"]').click()]);
  await tab.waitForURL(/__fake\/vercel\/install/);
  await shot(p, "f2-attente", w, scheme);
  await tab.locator("#allow").click();
  await tab.waitForSelector(".pd.is-ok, .pd.is-failed");
  check(await tab.locator(".pd.is-ok").count() === 1, "the landing page says Vercel is connected");
  check(!(await tab.content()).includes("vca_"), "no token on the landing page");
  await shot(tab, "f2-retour", w, scheme);
  await tab.close();
  await p.locator('.pb-line.is-done[data-line="vercel"]').waitFor({ timeout: 8000 });
  check((await p.locator('[data-line="vercel"] .pb-state').innerText()).includes("ines-martin"), "the line shows the team");
  await shot(p, "f3-connecte", w, scheme);

  // --- the signed card
  await p.locator('[data-k="pub-continue"]').click();
  await p.locator(".pb-card").waitFor();
  const cardText = await p.locator(".pb-card").innerText();
  check(cardText.includes("invites-de-la-fete.vercel.app"), "the card shows the address");
  check(/3 (fichiers|files)/.test(cardText), "the card counts the files");
  check(cardText.includes("ines-martin"), "the card names the Vercel team it publishes to");
  check((await p.locator('[data-k="pub-route"]').count()) === 0, "no repository linked: no « Trajet » row on the card");
  await shot(p, "f4-carte", w, scheme);
  await p.locator('[data-k="pub-name-edit"]').click();
  await p.locator('[data-k="pub-name"]').fill("Invités Inès");
  check((await p.locator('[data-k="pub-name"]').inputValue()) === "invites-ines", "the name is tidied as it is typed");
  await shot(p, "f4-adresse", w, scheme);
  await p.locator('[data-k="pub-name-ok"]').click();
  await p.locator(".pb-card").waitFor();
  check((await p.locator(".pb-card").innerText()).includes("invites-ines.vercel.app"), "the new address is on a new card");

  // --- the publication: real steps, then Bird's own check
  await p.locator('[data-k="pub-go"]').click();
  await p.locator(".pb-steps").waitFor();
  await p.locator('.pb-steps li.is-run[data-step="deploy"]').waitFor({ timeout: 15000 });
  await shot(p, "f4-en-cours", w, scheme);
  await p.locator('[data-k="pub-open"]').waitFor({ timeout: 30000 });
  check((await p.locator(".pb-steps li.is-ok").count()) === 4, "four steps done");
  check((await p.locator('[data-k="pub-open"]').getAttribute("href")) === "https://invites-ines.vercel.app", "« Ouvrir » goes to the address Vercel gave");
  await shot(p, "f4-en-ligne", w, scheme);
  await p.locator('[data-k="pub-close"]').click();
  await p.locator('[data-k="publish"].is-live').waitFor({ timeout: 8000 });
  await shot(p, "f5-puce-en-ligne", w, scheme);

  // --- Réglages › Connecteurs: the « Publication » block, then « Déconnecter » behind a confirmation
  await p.evaluate(async () => {
    const base = [...document.querySelectorAll("script[type=module]")].map((s) => s.src).find((s) => s.includes("/static/")).replace(/[^/]+$/, "");
    const m = await import(base + "connectors.js");
    await m.openConnectorCatalog(document.body);
  });
  const set = p.locator('[data-k="pub-settings"]');
  await set.waitFor({ timeout: 8000 });
  await p.locator('[data-k="pub-set-off"]').waitFor();
  check((await set.innerText()).includes("invites-ines.vercel.app"), "Réglages lists what Bird created");
  check(!(await set.innerText()).includes("vca_"), "no token in Réglages");
  await shot(p, "f6-reglages", w, scheme);
  await p.locator('[data-k="pub-set-off"]').click();
  check(await p.evaluate(() => document.activeElement?.dataset.k === "pub-set-off-no"), "the confirmation focuses « Annuler »");
  await shot(p, "f6-deconnecter", w, scheme);
  if (!more) {
    await p.locator('[data-k="pub-set-off-yes"]').click();
    await p.locator('[data-k="pub-set-connect"]').waitFor();
    await shot(p, "f6-deconnecte", w, scheme);
  } else await p.locator('[data-k="pub-set-off-no"]').click();
  await p.locator(".cn-catalog").evaluate((d) => d.close());
  check(errs.length === 0, "no page error: " + errs.join(" | "));
  check(third.length === 0, "the page contacted no third party: " + third.join(" "));
  if (typeof more === "function") await more({ p, ctx, w, scheme, seed, shot, check });
  await ctx.close();
}

let more = null;
try { more = require("./publish_e2e_more.js"); } catch { /* lot 1 alone */ }

(async () => {
  const browser = await chromium.launch();
  try {
    for (const scheme of SCHEMES) for (const w of SIZES) await walk(browser, w, scheme);
  } catch (e) {
    failures.push(String(e && e.stack || e));
    console.log("FAIL", e && e.stack || e);
  }
  await browser.close();
  console.log(failures.length ? `${failures.length} failure(s)` : "ok");
  process.exit(failures.length ? 1 : 0);
})();
