// BIRD_URL=http://127.0.0.1:9847/ node tests/e2e/pagecheck.spec.js against scripts/serve.py --demo.
// Real Chromium screenshots of a local example. The agent SSE is simulated. No remote images or model.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const base = new URL(process.env.BIRD_URL || "http://127.0.0.1:9847/");

assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const spaces = s => s.replace(/[\u00a0\u202f]/g, " ");

async function preview(browser, width, scheme, after = false) {
  const page = await browser.newPage({ viewport: { width: Math.min(width, 640), height: width === 360 ? 800 : 420 }, colorScheme: scheme });
  await page.setContent(`<style>
body{font:18px system-ui;margin:22px;background:#fff9ed;color:#153a34}
header{display:flex;justify-content:space-between;font-weight:bold} h1{font:54px/.96 Georgia;margin:38px 0 24px}
article:has(details[open]){background:#963a29}
article{background:#215c4a;color:white;padding:2rem;border-radius:1.6rem;line-height:1.6}
@media(min-width:500px){main{display:flex;align-items:center;gap:25px}article{width:250px;flex-shrink:0}}
@media(prefers-color-scheme:dark){body{background:#0d2321;color:#f7ecd9} article{background:#efb458;color:#0d2321}}
</style><header>Jardin commun<span>Menu</span></header>
<main><div><h1>Un jardin en ville.</h1><p>Venez planter, récolter et apprendre avec vos voisins.</p></div>
<article><b>Le prochain atelier</b><p>Créer un potager sur son balcon</p><details><summary>En savoir plus</summary>Samedi à 10 h, place des Lilas.</details></article></main>`);
  if (after) await page.locator("summary").click();
  const jpeg = (await page.screenshot({ type: "jpeg" })).toString("base64");
  await page.close();
  return after ? { width, scheme, jpeg, phase: "after" } : { width, scheme, jpeg };
}

async function check(browser, previews, lang, width) {
  const mobile = width < 720, fr = lang === "fr";
  const page = await browser.newPage({
    viewport: { width, height: 820 }, isMobile: mobile, hasTouch: mobile, colorScheme: fr ? "light" : "dark",
  });
  page.setDefaultTimeout(30000);
  const errors = [], external = [];
  page.on("pageerror", e => errors.push(e.message));
  // Exercise the longest toolbar on phones even when headless Chromium has no local voices.
  if (mobile) await page.addInitScript(() => Object.defineProperty(window, "speechSynthesis", { value: {
    getVoices: () => ["fr-FR", "en-GB"].map(lang => ({ localService: true, lang })), cancel() {},
  }}));
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true })), lang);
  await page.route("**/*", route => {
    const url = new URL(route.request().url());
    if (url.origin === base.origin || ["blob:", "data:"].includes(url.protocol)) return route.continue();
    if (route.request().resourceType() === "image") external.push(url.origin);
    return route.abort();
  });
  const w = {
    type: "pagecheck", v: 1, lang, rendered: true, status: "verified", errors: 0, fits_360: true, seconds: 1.2,
    widths: [360, 1280], previews, looked: ["360", "1280", "1280-after", "360-dark"], review_state: "complete", review: [],
  };
  let n = 0;
  await page.route("**/api/chat", route => {
    const widget = [
      { ...w, scenarios: { passed: 2, total: 2, pending: 0 } },
      { ...w, widths:[360], timed_out:true, looked: [], previews:previews.slice(0, 3), review_state: "unavailable" },
      { ...w, looked: ["360", "360", "1280"], previews: previews.slice(0, 1), review: ["contrast"], scenarios: { passed: 1, total: 2, pending: 0 } },
      { ...w, status:"issues", looked:[], review_state:"skipped", layout:[
        {width:360, kind:"overlap", tag:"h2", other:"p", px:9},
        {width:1280, kind:"clipped", tag:"button", px:14},
        {width:360, kind:"contrast", tag:"label", ratio:3.19, x:25, y:70},
      ] },
    ][n++];
    const widgets = [widget], content = fr ? "La page du jardin est prête." : "The garden page is ready.";
    const events = [
      { type: "widget", index: 0, widgets },
      { type: "answer", content, widgets, stop_reason: "answer" }, { type: "done" },
    ];
    return route.fulfill({ contentType: "text/event-stream", body: events.map(e => "data: " + JSON.stringify(e) + "\n\n").join("") });
  });
  await page.goto(base.href);
  await page.waitForSelector("#starters .starter");
  const input = page.locator("#composer-input");
  const send = async text => {
    const expected = n + 1;
    await input.fill(text);
    await input.press("Control+Enter");
    await page.waitForFunction(count => document.querySelectorAll(".turn-bird .pc-activity").length === count &&
      !document.querySelector('.turn-bird[aria-busy="true"]'), expected);
  };
  const shot = async name => {
    if (process.env.SHOTS) await page.screenshot({ path: path.join(process.env.SHOTS, name + "-" + lang + "-" + width + ".png") });
  };
  const press = async target => mobile ? target.tap() : target.press("Enter");
  await send(fr ? "Crée la page du jardin partagé et vérifie son rendu." : "Create and check our garden website.");
  const card = page.locator(".pc-activity").first(), wides = card.locator(".pc-wide");
  const button = wides.nth(1);
  const label = fr ? "Après action · 1 280 px" : "After action · 1,280 px";
  const toggle = card.locator(":scope > summary");
  await card.locator("img").evaluateAll(images => Promise.all(images.map(i => i.decode())));
  await shot("previews");
  assert.equal(await toggle.innerText(), fr ? "4 images vues" : "4 images viewed");
  assert.equal(await wides.count(), 2);
  assert.equal(await wides.first().getAttribute("title"), "1280 px");
  assert.equal(spaces(await button.innerText()), label);
  assert.equal(spaces(await button.getAttribute("title")), label);
  assert.ok(spaces(await button.getAttribute("aria-label")).includes(label));
  assert.equal(spaces(await button.locator("img").getAttribute("alt")), label);
  assert.ok(await button.evaluate(el => el.scrollWidth <= el.clientWidth + 1 && el.scrollHeight <= el.clientHeight + 1));
  const fits = async strip => assert.ok(await strip.locator(".pc-thumb").evaluateAll(els => els.every(el => {
    const { left, right, width } = el.getBoundingClientRect();
    return width >= 44 && left >= 0 && right <= innerWidth;
  })), "all thumbnails must fit the viewport");
  await fits(card);
  // Sample the JPEG itself. A shared key must not replace the first desktop image with the action result.
  const colours = await wides.locator("img").evaluateAll(images => images.map(img => {
    const canvas = document.createElement("canvas");
    const ctx = canvas.getContext("2d");
    ctx.drawImage(img, 0, 0, 300, 150);
    return [...ctx.getImageData(240, 40, 1, 1).data];
  }));
  assert.notDeepEqual(colours[0], colours[1]);
  assert.equal(await page.locator(".mod-pagecheck").count(), 0);
  assert.equal(await card.locator('img[src^="blob:"]').count(), 4);
  assert.ok(await card.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
  // During the entrance translation a 44px button can measure 43.99997px across
  // a subpixel boundary. Check the final hit area without rounding or relaxing it.
  await card.evaluate(el => Promise.allSettled(el.closest(".turn-bird").getAnimations()
    .filter(a => a.animationName === "fx-turn").map(a => a.finished)));
  await shot("activity");
  if (mobile) {
    assert.ok(await page.locator("#conversation, .turn-bird, .turn-bird .actions-row")
      .evaluateAll(rows => rows.every(el => el.scrollWidth <= el.clientWidth + 1)),
      `The toolbar must fit the answer and thread at ${width}px`);
    const boxes = await page.locator(".turn-bird .actions-row button:visible").evaluateAll(buttons =>
      buttons.map(button => {
        const { x, y, width, height } = button.getBoundingClientRect();
        return { x, y, width, height };
      }));
    assert.equal(boxes.length, 7);
    assert.ok(boxes.every(b => b.width >= 44 && b.height >= 44 && b.x >= 0 && b.x + b.width <= width),
      `Touch targets at ${width}px: ${JSON.stringify(boxes)}`);
    assert.ok(boxes.every(b => Math.abs(b.y - boxes[0].y) < 1), JSON.stringify(boxes));
  }
  const more = page.locator('.turn-bird .actions-row [data-act="more"]').first();
  await press(more);
  const menu = page.locator(".turn-bird .actions-row [role=menu]:visible");
  const bounds = await menu.boundingBox();
  assert.ok(bounds && bounds.x >= 0 && bounds.x + bounds.width <= width);
  await shot("menu");
  await page.keyboard.press("Escape");
  await page.waitForFunction(() => document.activeElement?.dataset.act === "more");
  assert.equal(await menu.count(), 0);
  await press(toggle);
  assert.ok(!(await button.isVisible()));
  await press(toggle);
  await press(button);
  const dialog = page.locator(".pc-zoom[open]"), img = dialog.locator("img");
  await img.evaluate(i => i.decode());
  assert.equal(spaces(await dialog.getAttribute("aria-label")), label);
  assert.equal(spaces(await dialog.locator(".pc-bar span").innerText()), label);
  assert.equal(spaces(await img.getAttribute("alt")), label);
  assert.ok(await dialog.locator(".pc-bar button").evaluateAll(els => els.every(el => el.offsetWidth >= 44)));
  const before = (await img.boundingBox()).width;
  if (mobile) await dialog.locator(".pc-bar button").nth(1).tap();
  else await page.keyboard.press("=");
  assert.ok((await img.boundingBox()).width > before);
  await shot("zoom");
  if (mobile) await dialog.locator(".pc-bar button").last().tap();
  else await page.keyboard.press("Escape");
  await page.waitForFunction(() => document.activeElement?.classList.contains("pc-wide"));
  // Focus can move between native focus restoration and the queued dialog close event.
  // The late handler must not take the next Enter key back to the thumbnail.
  await page.locator(".pc-zoom").waitFor({state:"detached"});
  await press(button);
  await dialog.waitFor();
  await card.locator(".pc-info summary").evaluate(summary => {
    document.querySelector(".pc-zoom[open]").close();
    summary.focus();
  });
  await page.locator(".pc-zoom").waitFor({state:"detached"});
  assert.ok(await card.locator(".pc-info summary").evaluate(el=>el===document.activeElement));
  await press(card.locator(".pc-info summary"));
  assert.match(await card.innerText(), /Playwright/);
  assert.ok(spaces(await card.locator(".pc-info").innerText()).includes(label));
  assert.match(await card.innerText(), fr ? /Aucun défaut visuel/ : /No visual issues/);
  assert.ok(spaces(await card.innerText()).includes(fr ? "Parcours réussis 2/2" : "User flows passed 2/2"));
  await send(fr ? "Vérifie une deuxième fois" : "Check again");
  const last = page.locator(".pc-activity").last();
  assert.equal(await last.locator(":scope > summary").innerText(), fr ? "3 captures" : "3 screenshots");
  await fits(last);
  assert.equal(await last.locator(".pc-wide").count(), 2);
  assert.equal(spaces(await last.locator(".pc-wide").last().innerText()), label);
  await press(last.locator(".pc-info summary"));
  assert.match(await last.innerText(), fr ? /Analyse visuelle indisponible/ : /Visual review unavailable/);
  assert.equal(await last.locator(".pc-info summary").innerText(), fr ? "Vérification incomplète" : "Incomplete check");
  assert.match(await last.innerText(), fr ? /Mesure manquante à 1280 px/ : /Missing measurement at 1280 px/);
  assert.match(await last.innerText(), fr ? /délai/ : /timed out/);
  assert.doesNotMatch(await last.innerText(), /S'affiche|Shows at|0 erreur|0 JavaScript/);
  await shot("partial");
  await send(fr ? "Vérifie le contraste" : "Check the contrast");
  assert.equal(await last.locator("img").count(), 1);
  assert.equal(await last.locator(":scope > summary").innerText(), fr ? "2 images vues" : "2 images viewed");
  await press(last.locator(".pc-info summary"));
  assert.match(await last.innerText(), fr ? /Contraste insuffisant/ : /Low contrast/);
  assert.equal(await last.locator(".pc-info summary").innerText(), fr ? "Parcours à revoir" : "User flows need review");
  assert.ok(spaces(await last.innerText()).includes(fr ? "Parcours réussis 1/2" : "User flows passed 1/2"));
  await last.locator(".pc-info").evaluate(el => el.scrollIntoView({ block: "center", behavior: "instant" }));
  await last.locator(".pc-row").last().waitFor({ state: "visible" });
  await shot("scenarios");
  await send(fr ? "Vérifie les positions" : "Check the layout");
  await press(last.locator(".pc-info summary"));
  const measured = spaces(await last.innerText());
  assert.match(measured, fr ? /Chevauchement · 360 px · h2 \/ p/ : /Overlap · 360 px · h2 \/ p/);
  assert.match(measured, fr ? /Contenu coupé · 1280 px · button/ : /Clipped content · 1280 px · button/);
  assert.ok(measured.includes((fr ? "Contraste insuffisant · 360 px · label · 3,19" : "Low contrast · 360 px · label · 3.19") + ":1 (x 25, y 70)"));
  assert.doesNotMatch(measured, /images vues|images viewed|Aucun défaut|No visual issues/);
  await fits(last);
  await last.locator(".pc-info").evaluate(el => el.scrollIntoView({ block: "center", behavior: "instant" }));
  await shot("layout");
  assert.equal(await page.locator(".turn-bird .pc-activity").count(), 4);
  assert.deepEqual(errors, []);
  assert.deepEqual(external, []);
  await page.close();
  console.log("OK", lang, width);
}

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined, args: ["--disable-gpu"] });
  try {
    const previews = [];
    for (const [width, scheme, after] of [[360, "light"], [1280, "light"], [1280, "light", true], [360, "dark"]])
      previews.push(await preview(browser, width, scheme, after));
    for (const [lang, width] of [["fr", 360], ["en", 1366], ["en", 320], ["fr", 1280]])
      await check(browser, previews, lang, width);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
