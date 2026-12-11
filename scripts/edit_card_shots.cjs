// The card of a failed change to the code project and its folded row (owner's report, 11/12/2026): the real page in
// Chromium on scripts/chat_ux_rig.py (« rig edit-fail »: real refusals, real step events), at 360 and 1440, light
// and dark, French and English. Captures and checks (no MCP wording, one folded row, the reason, no page overflow,
// no console error, no request to another origin). Usage:
//   BIRD_RATE_LIMIT=0 .venv/bin/python -I scripts/chat_ux_rig.py --port 9745 --speed 0.05
//   node scripts/edit_card_shots.cjs http://127.0.0.1:9745/ docs/screenshots/edit-card-2026-12-11
const { chromium } = require("playwright");
const fs = require("fs");

const [URL_, OUT] = process.argv.slice(2);
const results = { checks: [], errors: [] };
const check = (name, ok, detail = "") => { results.checks.push({ name, ok: !!ok, detail: String(detail) }); console.log(ok ? "ok  " : "FAIL", name, detail); };

async function shot(browser, { width, height, theme, lang }) {
  const tag = `${width}-${theme}${lang === "en" ? "-en" : ""}`;
  const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 2, colorScheme: theme, isMobile: width < 640, hasTouch: width < 640 });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => results.errors.push(`${tag} pageerror ${String(e).slice(0, 200)}`));
  page.on("console", (m) => m.type() === "error" && results.errors.push(`${tag} console ${m.text().slice(0, 200)}`));
  page.on("request", (r) => { if (!r.url().startsWith(URL_) && !r.url().startsWith("data:") && !r.url().startsWith("blob:")) results.errors.push(`${tag} third-party ${r.url().slice(0, 120)}`); });
  await page.addInitScript(([lang, theme]) => {
    if (window.top !== window) return;
    localStorage.setItem("bird.prefs", JSON.stringify({ lang, theme, welcomed: true }));
  }, [lang, theme]);
  await page.goto(URL_);
  await page.waitForSelector("#composer-input");
  await page.fill("#composer-input", "rig edit-fail");
  await page.click("#btn-send");
  await page.waitForSelector(".wk-rows", { timeout: 15000 });
  // while Bird works: the rows as they come
  await page.waitForFunction(() => document.querySelectorAll(".wk-row.wk-edit.is-bad").length >= 1, null, { timeout: 15000 });
  await page.screenshot({ path: `${OUT}/working-${tag}.png` });
  await page.waitForFunction(() => !!document.querySelector(".turn .answer, [data-turn] .md") && !document.querySelector(".wk-spin"), null, { timeout: 30000 });
  await page.waitForTimeout(600);
  // the finished turn: its folded line opened, as a person opens it
  const line = page.locator(".turn-bird details.steps > summary").first();
  if (await line.count()) await line.click();
  await page.waitForSelector(".wk-rows");
  const rows = await page.$$eval(".wk-rows > .wk-row", (els) => els.map((el) => [el.querySelector(".wk-text")?.textContent || el.textContent, el.querySelector(".wk-tries")?.textContent || ""].join(" ").trim()));
  check(`${tag}: the four refusals are ONE row with its count`, rows.filter((r) => /non appliquée|not applied/.test(r)).length === 2 && rows.some((r) => /4 essais|4 tries/.test(r)), JSON.stringify(rows));
  const why = await page.$$eval(".wk-why", (els) => els.map((el) => el.textContent));
  check(`${tag}: the reason is under the row`, why.length === 2 && /n'a pas été trouvé|was not found/.test(why[0]) && /apparaît 2 fois|appears 2 times/.test(why[1]), JSON.stringify(why));
  const seen = await page.$eval(".wk-tries", (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.right <= innerWidth; });
  check(`${tag}: the count is whole on screen`, seen);
  await page.locator(".wk-rows").scrollIntoViewIfNeeded();
  await page.screenshot({ path: `${OUT}/row-${tag}.png` });
  // the folded row opened, then its last try's card
  await page.locator(".wk-row.wk-edit.is-bad summary").first().click();
  const tries = page.locator(".wk-row.wk-edit.is-bad").first().locator(".wk-detail > li");
  await tries.first().waitFor();
  check(`${tag}: opened, every try and re-reading is there`, (await tries.count()) === 7, await tries.count());
  await tries.last().locator("summary").first().click();
  const card = tries.last().locator(".mcp-card.mcp-project");
  await card.waitFor();
  const said = (await card.innerText()).replace(/[  ]/g, " ");
  check(`${tag}: no MCP / external wording on Bird's own tool`, !/MCP|Service externe|External service|rien d'autre n'a été fait|nothing else was done|avec votre accord|with your go-ahead/.test(said), said.slice(0, 200));
  check(`${tag}: the card says why`, /n'a pas été trouvé dans index\.html|was not found in index\.html/.test(said));
  check(`${tag}: the edit is a diff, not JSON`, (await card.locator(".mcp-diff-del").count()) === 1 && (await card.locator(".mcp-diff-add").count()) === 1 && !said.includes('"old"'));
  const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check(`${tag}: the page does not scroll sideways`, over <= 0, `overflow=${over}`);
  const box = await card.boundingBox();
  check(`${tag}: the card fits its column`, box.x >= 0 && box.x + box.width <= width + 0.5, `${Math.round(box.x)}..${Math.round(box.x + box.width)}`);
  const spill = await card.evaluate((el) => { const r = el.getBoundingClientRect().right; return Math.max(0, ...[...el.querySelectorAll(":scope > *")].map((c) => Math.round(c.getBoundingClientRect().right - r))); });
  check(`${tag}: nothing passes the card's edge`, spill <= 0, `spill=${spill}`);
  await card.evaluate((el) => el.scrollIntoView({ block: "center" })); // the whole card, above the jump-down button
  await page.screenshot({ path: `${OUT}/card-${tag}.png` });
  await card.screenshot({ path: `${OUT}/card-only-${tag}.png` });
  // the second failed row (the text appears twice: the lines are named) and the change that went through
  const second = page.locator(".wk-row.wk-edit.is-bad").nth(1);
  await second.locator("summary").first().click();
  await second.locator(".wk-detail > li summary").first().click();
  const many = second.locator(".mcp-card.mcp-project");
  await many.waitFor();
  check(`${tag}: an ambiguous replacement names its lines`, /Lignes concernées : 4, 9|Lines concerned: 4, 9/.test((await many.innerText()).replace(/[  ]/g, " ")));
  await many.screenshot({ path: `${OUT}/card-many-${tag}.png` });
  const ok = page.locator(".wk-row.wk-edit:not(.is-bad)").first();
  await ok.locator("summary").first().click();
  await ok.locator(".wk-detail > li summary").first().click();
  const done = ok.locator(".mcp-card.mcp-project");
  await done.waitFor();
  await done.locator(".mcp-diff-box > summary").click();
  await done.screenshot({ path: `${OUT}/card-done-${tag}.png` });
  await ctx.close();
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch();
  for (const theme of ["light", "dark"]) {
    await shot(browser, { width: 1440, height: 900, theme, lang: "fr" });
    await shot(browser, { width: 360, height: 780, theme, lang: "fr" });
  }
  await shot(browser, { width: 360, height: 780, theme: "light", lang: "en" });
  await browser.close();
  for (const e of results.errors) console.log("ERROR", e);
  fs.writeFileSync(`${OUT}/checks.json`, JSON.stringify(results, null, 2));
  process.exit(results.errors.length || results.checks.some((c) => !c.ok) ? 1 : 0);
})();
