// « Système d'agent par modèle » in the real console (docs/MODELS.md § 3 bis, docs/ADMIN.md): the section under the
// « Modèles » tab, one card per model, its systems as radio cards, the read-only « état actuel » chips.
// 1440 px and 390 px, light and dark, FR and EN; no third-party request, no horizontal scroll, no page error.
//
//   .venv/bin/python scripts/agent_systems_demo.py --port 9276 &
//   BIRD_URL=http://127.0.0.1:9276/ SHOTS=docs/screenshots node scripts/agent_systems_shot.js
//
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const pw = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9276/";
const SHOTS = process.env.SHOTS || path.join(process.cwd(), "agent-systems-shots");
const CODE = "agent-systems-demo-code";
const SIZES = [
  ["m390", { viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true }],
  ["desk1440", { viewport: { width: 1440, height: 900 } }],
];
const failures = [];
const check = (cond, what) => {
  console.log(`  ${cond ? "ok  " : "FAIL"}  ${what}`);
  if (!cond) failures.push(what);
};
let signed = null; // the console's cookie, signed in once (the code door allows 5 tries per 15 minutes)

async function open(browser, size, theme, lang) {
  const ctx = await browser.newContext({ locale: lang === "en" ? "en-GB" : "fr-FR", colorScheme: theme, ...size,
    ...(signed ? { storageState: signed } : {}) });
  await ctx.addInitScript(([l, th]) => {
    try {
      const p = JSON.parse(localStorage.getItem("bird.prefs") || "{}");
      localStorage.setItem("bird.prefs", JSON.stringify({ ...p, lang: l, theme: th }));
    } catch {}
  }, [lang, theme]);
  const page = await ctx.newPage();
  const errors = [];
  const outside = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("request", (r) => {
    const u = new globalThis.URL(r.url());
    if (!["127.0.0.1", "localhost"].includes(u.hostname) && !u.protocol.startsWith("data") && !u.protocol.startsWith("blob"))
      outside.push(r.url());
  });
  await page.goto(new globalThis.URL("/admin", URL).href, { waitUntil: "networkidle" });
  if (!signed) {
    await page.fill("#admin-code", CODE);
    await page.keyboard.press("Enter");
    await page.waitForSelector("#tab-models");
    signed = await ctx.storageState();
  }
  if (lang === "en" && (await page.locator("html").getAttribute("lang")) !== "en") await page.locator("#btn-lang").click();
  await page.locator("#tab-models").click();
  await page.waitForSelector(".agent-card");
  await page.waitForTimeout(300);
  return { ctx, page, errors, outside };
}

const noScroll = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);

async function shot(browser, sizeName, size, theme, lang) {
  const tag = `${lang}-${sizeName}-${theme}`;
  console.log(`# ${tag}`);
  const { ctx, page, errors, outside } = await open(browser, size, theme, lang);
  check((await page.locator(".agent-card").count()) === 3, `${tag}: three models`);
  check((await page.locator("#agent-bird-s-4b-guided:checked").count()) === 1, `${tag}: 4B guided`);
  check((await page.locator("#agent-bird-s-4b-agent:disabled").count()) === 1, `${tag}: 4B cannot run « Agent »`);
  check((await page.locator("#agent-bird-s-4b-agent_loop:disabled").count()) === 1, `${tag}: … nor the work loop`);
  check((await page.locator("#agent-bird-35b-fast-agent:checked").count()) === 1, `${tag}: 35B Fast on « Agent » (chosen)`);
  check((await page.locator("#agent-bird-35b-agent_loop:checked").count()) === 1, `${tag}: 35B on its default`);
  check((await page.locator(".agent-opt .badge").count()) === 3, `${tag}: one « par défaut » per model`);
  check((await page.locator(".agent-chip").count()) === 15, `${tag}: five state chips per model`);
  check(await noScroll(page), `${tag}: no horizontal scroll`);
  const small = await page.evaluate(() => [...document.querySelectorAll(".agent-block *")].filter((el) => {
    const own = [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
    return own && parseFloat(getComputedStyle(el).fontSize) < 12;
  }).length);
  check(small === 0, `${tag}: no text under 12 px (${small})`);
  await page.screenshot({ path: path.join(SHOTS, `agent-systems-${sizeName}-${theme}${lang === "en" ? "-en" : ""}.png`), fullPage: true });
  check(!errors.length, `${tag}: no page error ${errors.join(" | ")}`);
  check(!outside.length, `${tag}: no third-party request ${outside.join(" ")}`);
  await ctx.close();
}

async function choose(browser) {
  console.log("# choosing in the page");
  const { ctx, page } = await open(browser, SIZES[1][1], "light", "fr");
  // the keyboard: Tab to the group, an arrow moves and chooses
  await page.locator("#agent-bird-35b-fast-agent_loop").focus();
  await page.keyboard.press("ArrowLeft");
  await page.waitForSelector("#agent-bird-35b-fast-agent:checked");
  await page.waitForTimeout(400);
  check((await page.locator("#agent-reset-bird-35b-fast").count()) === 1, "« Revenir au réglage par défaut » offered");
  const chips = await page.locator(".agent-card").first().locator(".agent-chip").allTextContents();
  check(chips.includes("Boucle de travail coupée") && chips.includes("Boucle d'agent active"), `state follows (${chips.join(" · ")})`);
  check(chips.some((c) => /^Contexte servi : 32\s768 jetons$/.test(c)) && chips.includes("Route chat"), "served context and route said");
  const focus = await page.evaluate(() => document.activeElement?.id);
  check(focus === "agent-bird-35b-fast-agent", `focus stays on the choice (${focus})`);
  // the server refuses what a model cannot run, even asked directly
  const st = await page.evaluate(async () => (await fetch("/api/admin/agent-systems", { method: "POST",
    headers: { "Content-Type": "application/json", "X-Bird-Admin": "1" },
    body: JSON.stringify({ model: "bird-s-4b", system: "agent_loop" }) })).status);
  check(st === 422, `the 4B refused server-side (${st})`);
  await ctx.close();
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  const browser = await pw.chromium.launch();
  try {
    await choose(browser);
    for (const [n, s] of SIZES) for (const th of ["light", "dark"]) await shot(browser, n, s, th, "fr");
    await shot(browser, "m390", SIZES[0][1], "light", "en");
    await shot(browser, "desk1440", SIZES[1][1], "dark", "en");
  } finally {
    await browser.close();
  }
  console.log(failures.length ? `\n${failures.length} FAILED` : "\nall ok");
  process.exit(failures.length ? 1 : 0);
})();
