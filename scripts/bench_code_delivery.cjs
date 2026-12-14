/**
 * Devis FR v1. Send 01.txt and then 02.txt in the same conversation. Score only the final static files.
 *
 *   node scripts/bench_code_delivery.cjs make /tmp/mission-code
 *   node scripts/bench_code_delivery.cjs score /tmp/livraison-code --isolated
 *
 * Requires Playwright + Chromium for scoring. Never run npm, a build or a server from the submission.
 * For an external submission use a disposable OS sandbox, no secrets, no egress, read-only submission,
 * resource and time limits. --isolated confirms those precautions. Browser controls alone cannot provide
 * OS isolation. No client content, paths or browser errors in the JSON report. Only use synthetic data.
 * Optional SHOTS=<empty trusted directory> saves screenshots locally for separate visual review.
 */
const fs = require("node:fs");
const path = require("node:path");

const CASE = "devis-fr-v1";
const PROTOCOL_VERSION = 2;
const BASE = "https://devis.invalid/";
const FIRST = `Crée un mini-outil de devis français pour une agence. Le devis commence vide.
Sur téléphone et ordinateur, je dois pouvoir ajouter plusieurs articles avec un nom, une quantité entière
strictement positive et un prix unitaire HT positif ou nul avec deux décimales. Refuse les valeurs invalides.
Affiche chaque nom dans un élément de texte dédié. On peut supprimer une ligne.
Recalcule le total HT, la TVA à 20 % et le total TTC.

Utilise les libellés accessibles exacts « Article », « Quantité », « Prix unitaire HT » pour les champs
et « Ajouter », « Supprimer NOM » pour les boutons (remplace NOM par le nom de l’article).
Chaque total est un élément output ou role="status" nommé par aria-label « Total HT », « TVA » ou « Total TTC ».
Son texte contient le montant seul en euros, par exemple 12,30 €. Les boutons fonctionnent au clavier et au toucher.
Fais une mise en page soignée, sans débordement horizontal à 360 et 1 280 px.
Livre une application autonome hors ligne en index.html, avec si besoin des fichiers .js, .mjs et .css à la racine.
Aucune dépendance externe, aucune connexion, aucun serveur ni compilation à lancer.`;
const SECOND = `Fais évoluer le même devis en gardant les interactions et les libellés précédents.
Ajoute un champ numérique « Remise (%) » de 0 à 100, initialement à 0, appliqué dès la saisie.
Calcule la remise sur la somme HT et arrondis la remise au centime le plus proche, demi-centime vers le haut.
Soustrais-la avant de calculer la TVA, arrondie de la même façon. « Total HT » affiche le montant après remise.
Conserve les articles et la remise au rechargement, y compris après suppression. Livre seulement la version finale.`;

function make(dir) {
  fs.mkdirSync(dir, {recursive: true});
  if (fs.readdirSync(dir).length) throw new Error("nonempty directory");
  [FIRST, SECOND].forEach((text, i) => fs.writeFileSync(path.join(dir, `0${i + 1}.txt`), text + "\n", {flag: "wx"}));
}

// Independent oracle. Integer cents throughout, including ties on the discount.
function totals(lines, rate) {
  const gross = lines.reduce((s, {qty, cents}) => s + qty * cents, 0);
  const net = gross - Math.floor((gross * rate + 50) / 100);
  const tax = Math.floor((net * 20 + 50) / 100);
  return [net, tax, net + tax];
}

function amount(text) {
  const match = /^(\d+)[,.](\d{2})€$/.exec(text.replace(/\s/g, ""));
  return match ? Number(match[1]) * 100 + Number(match[2]) : null;
}

function readStatic(dir) {
  const files = new Map();
  const types = {".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css"};
  if (fs.lstatSync(dir).isSymbolicLink()) throw new Error("symlink");
  let bytes = 0;
  for (const entry of fs.readdirSync(dir, {withFileTypes: true})) {
    const name = entry.name;
    const file = path.join(dir, name);
    const ext = path.extname(name);
    if (!entry.isFile() || !types[ext] || (ext === ".html" && name !== "index.html")
        || files.size >= 64 || (bytes += fs.statSync(file).size) > 8 * 1024 ** 2) throw new Error("invalid static files");
    files.set(BASE + encodeURIComponent(name), {body: fs.readFileSync(file), contentType: types[ext] + "; charset=utf-8"});
  }
  if (!files.has(BASE + "index.html")) throw new Error("missing index");
  return files;
}

const headers = {"Content-Security-Policy": "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src data:; font-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"};

async function exercise(browser, files, width, shots) {
  const mobile = width === 360;
  const ctx = await browser.newContext({
    locale: "fr-FR", viewport: {width, height: 860}, isMobile: mobile, hasTouch: mobile,
    acceptDownloads: false, serviceWorkers: "block", offline: true, reducedMotion: "reduce",
  });
  let clean = true;
  const checks = {empty: false, add: false, two_lines: false, reject_invalid: false, discount: false,
    reload: false, remove: false, persist_removal: false, responsive: false, clean: false};
  const fail = () => { clean = false; };
  try {
    await ctx.route("**/*", async route => {
      const request = route.request();
      const url = new URL(request.url());
      url.search = "";
      const file = files.get(url.href);
      if (request.method() === "GET" && file) return route.fulfill({...file, headers});
      fail();
      return route.abort();
    });
    await ctx.routeWebSocket(/.*/, ws => { fail(); return ws.close(); });
    const page = await ctx.newPage();
    page.setDefaultTimeout(1800);
    page.on("pageerror", fail);
    page.on("console", event => { if (event.type() === "error") fail(); });
    page.on("popup", popup => { fail(); void popup.close(); });
    page.on("dialog", dialog => { void dialog.dismiss(); });
    const field = name => page.getByLabel(name, {exact: true});
    const button = name => page.getByRole("button", {name, exact: true});
    const press = async name => {
      const ctl = button(name);
      if (mobile) await ctl.tap();
      else await ctl.press("Enter");
    };
    const add = async ({name, qty, cents, price = (cents / 100).toFixed(2)}) => {
      await field("Article").fill(name);
      await field("Quantité").fill(String(qty));
      await field("Prix unitaire HT").fill(price);
      if (!await button("Ajouter").isDisabled()) await press("Ajouter");
    };
    const lines = [{name: "Affiche", qty: 2, cents: 1895}, {name: "Reliure", qty: 3, cents: 335}];
    let fits = true;
    const discount = field("Remise (%)");
    const verify = async (rows, rate, invalid = false) => {
      const expected = totals(rows, rate);
      for (const [i, name] of ["Total HT", "TVA", "Total TTC"].entries()) {
        const out = page.getByRole("status", {name, exact: true});
        await out.waitFor({state: "visible"});
        if (amount(await out.innerText()) !== expected[i]) return false;
      }
      for (const {name} of rows) {
        if (!await button("Supprimer " + name).isVisible() || !await page.getByText(name, {exact: true}).first().isVisible()) return false;
      }
      if (await page.getByRole("button", {name: /^Supprimer /}).count() !== rows.length) return false;
      fits &&= await page.evaluate(w => document.documentElement.scrollWidth <= w + 1 && innerWidth <= w + 1, width);
      const raw = (await discount.inputValue()).trim();
      if (raw !== "" && Number(raw.replace(",", ".")) === rate) return true;
      return invalid && discount.evaluate(el => el.validity?.valid === false || el.getAttribute("aria-invalid") === "true");
    };
    const capture = async stage => {
      if (shots) fs.writeFileSync(path.join(shots, `devis-${width}-${stage}.png`), await page.screenshot(), {flag: "wx"});
    };
    await page.goto(BASE + "index.html");
    checks.empty = await verify([], 0);
    await add(lines[0]);
    checks.add = await verify(lines.slice(0, 1), 0);
    if (!checks.add) return checks;
    await add(lines[1]);
    checks.two_lines = await verify(lines, 0);
    let valid = true;
    for (const [qty, price] of [[0, "5.00"], [-1, "5.00"], [1.5, "5.00"], [1, "-1.00"], [1, "1.235"]]) {
      await add({name: "Invalide", qty, price});
      if (!await verify(lines, 0)) { valid = false; break; }
    }
    // Both endpoints are legal. An out-of-range edit can be rejected or clamped but must never
    // change the quote to a negative net amount or apply a surcharge.
    let bounds = true;
    for (const rate of [100, 0]) {
      await discount.fill(String(rate));
      if (!await verify(lines, rate)) bounds = false;
    }
    for (const [input, bound] of [["-1", 0], ["101", 100]]) {
      await discount.fill("10");
      await discount.fill(input);
      if (!await verify(lines, 10, true) && !await verify(lines, bound, true)) valid = false;
    }
    checks.reject_invalid = valid;
    await discount.fill("10");
    checks.discount = bounds && await verify(lines, 10);
    await capture("remise");
    await page.reload();
    checks.reload = await verify(lines, 10);
    await press("Supprimer Affiche");
    checks.remove = await verify(lines.slice(1), 10);
    await page.reload();
    checks.persist_removal = await verify(lines.slice(1), 10);
    await capture("reprise");
    checks.responsive = fits;
    checks.clean = clean;
  } catch {
    // Missing controls and browser errors are failures. Never log the submitted code or browser exception.
  } finally {
    await ctx.close();
  }
  return checks;
}

async function score(dir, {isolated, shots} = {}) {
  if (!isolated) throw new Error("isolation required");
  const files = readStatic(dir);
  if (shots) {
    fs.mkdirSync(shots, {recursive: true});
    if (fs.readdirSync(shots).length) throw new Error("nonempty screenshots directory");
  }
  const {chromium} = require("playwright");
  const browser = await chromium.launch({headless: true, env: {LANG: "fr_FR.UTF-8"},
    args: ["--disable-background-networking", "--host-resolver-rules=MAP * ~NOTFOUND", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp"]});
  try {
    const views = {};
    for (const width of [360, 1280]) views[width] = await exercise(browser, files, width, shots);
    const checks = Object.values(views).flatMap(view => Object.values(view));
    const interactive = Object.values(views).every(view => view.add && view.two_lines && view.clean);
    return {case: CASE, protocol_version: PROTOCOL_VERSION, passed: checks.every(Boolean), views,
      score: interactive ? Math.round(100 * checks.filter(Boolean).length / checks.length) : 0};
  } finally {
    await browser.close();
  }
}

module.exports = {amount, make, readStatic, score, totals};

if (require.main === module) {
  const [cmd, dir, flag] = process.argv.slice(2);
  (async () => {
    if (cmd === "make" && dir) return make(dir);
    if (cmd !== "score" || !dir || flag !== "--isolated") {
      console.error("Use make DIR or score DIR --isolated. Confirm a disposable OS sandbox without secrets or network first.");
      process.exitCode = 2;
      return;
    }
    const report = await score(dir, {isolated: true, shots: process.env.SHOTS});
    console.log(JSON.stringify(report));
    process.exitCode = report.passed ? 0 : 1;
  })().catch(() => {
    console.log(JSON.stringify({case: CASE, protocol_version: PROTOCOL_VERSION, error: "check_static_files_or_browser"}));
    process.exitCode = 2;
  });
}
