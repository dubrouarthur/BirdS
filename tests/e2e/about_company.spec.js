// « À propos » › « Bird dans mon entreprise » in the browser, on the demo server:
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9493 &
//   BIRD_URL=http://127.0.0.1:9493 SHOTS=/tmp/shots node tests/e2e/about_company.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks at 360 and 1280 px, light and dark, French and English: #a-propos-entreprise opens « À propos » on the
// section (its title focused, at the top of the page's scroller); six benefits, three steps, three cases, one primary
// button to the site's own « Entraîner Bird » page (same origin, new tab); one column at 360 px and two at 1280 px;
// headings in order; no install or download link, no mail address; « Voir l'empreinte » opens Empreinte; the entry at
// the top of the page brings the section up; a case starts a fresh conversation; 44 px targets on a touch screen; no
// third-party request, no CSP or script error, no horizontal scroll, no layout shift while the section sits there.
// Screenshots of the section (look at them): about-company-<lang>-<width>-<theme>.png.
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const BASE = (process.env.BIRD_URL || "http://127.0.0.1:9493").replace(/\/$/, "");
const OUT = process.env.SHOTS || path.join(require("os").tmpdir(), "bird-about-company-shots");
fs.mkdirSync(OUT, { recursive: true });
let checks = 0;
const problems = [];
function check(ok, what) {
  checks++;
  if (!ok) problems.push(`FAIL ${what}`);
}

async function run(browser, lang, w, theme) {
  const tag = `${lang}-${w}-${theme}`;
  const ctx = await browser.newContext({
    viewport: { width: w, height: w < 500 ? 780 : 900 },
    colorScheme: theme,
    locale: lang === "fr" ? "fr-FR" : "en-GB",
    isMobile: w < 500,
    hasTouch: w < 500,
  });
  const page = await ctx.newPage();
  const third = [];
  const errors = [];
  page.on("request", (r) => {
    const u = new URL(r.url());
    if (u.protocol.startsWith("http") && !/^(127\.0\.0\.1|localhost)$/.test(u.hostname)) third.push(r.url());
  });
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.addInitScript(() => {
    window.__cls = 0;
    new PerformanceObserver((list) => {
      for (const e of list.getEntries()) if (!e.hadRecentInput) window.__cls += e.value;
    }).observe({ type: "layout-shift", buffered: true });
  });
  await page.goto(`${BASE}/#a-propos-entreprise`, { waitUntil: "networkidle" });
  const section = page.locator("#about-company");
  await section.waitFor({ state: "visible", timeout: 15000 });
  await page.waitForTimeout(400);

  // the address opens the page on the section
  const where = await page.evaluate(() => {
    const s = document.getElementById("about-company").getBoundingClientRect();
    const sc = document.getElementById("scroll").getBoundingClientRect();
    return { top: s.top - sc.top, focus: document.activeElement?.id, hash: location.hash, win: window.scrollY };
  });
  check(where.top >= 0 && where.top < 80, `${tag}: section at ${Math.round(where.top)} px of the scroller's top`);
  check(where.focus === "biz-title", `${tag}: focus on ${where.focus}`);
  check(where.hash === "#a-propos-entreprise" && where.win === 0, `${tag}: hash ${where.hash}, window scrolled ${where.win}`);

  // what it holds
  const title = lang === "fr" ? "Bird dans mon entreprise" : "Bird in my company";
  check((await section.locator("h3").innerText()) === title, `${tag}: title`);
  check((await section.locator(".biz-item").count()) === 6, `${tag}: six benefits`);
  check((await section.locator(".biz-step").count()) === 3, `${tag}: three steps`);
  check((await section.locator(".biz-cases .chip").count()) === 3, `${tag}: three cases`);
  const cta = section.locator("a.btn-primary");
  check((await cta.count()) === 1, `${tag}: one primary button`);
  const href = await cta.getAttribute("href");
  check(href === (lang === "fr" ? "/a-propos/entrainer" : "/a-propos/en/training"), `${tag}: button to ${href}`);
  check((await cta.getAttribute("target")) === "_blank" && (await cta.getAttribute("rel")) === "noopener", `${tag}: new tab`);
  const status = await page.evaluate((u) => fetch(u).then((r) => r.status), href);
  check(status === 200, `${tag}: ${href} answers ${status}`);
  const links = await section.locator("a").evaluateAll((as) => as.map((a) => a.getAttribute("href")));
  check(links.length === 1, `${tag}: ${links.length} links in the section`);
  const text = await section.innerText();
  check(!/install\.sh|curl |t[ée]l[ée]charg|download|@|GPU/i.test(text), `${tag}: an install, a download, an address or hardware in the text`);

  // headings: the page's h2, the section's h3, then h4 and h5, never a jump
  const levels = await page.evaluate(() =>
    [document.getElementById("about-title"), ...document.querySelectorAll("#about-company :is(h1,h2,h3,h4,h5,h6)")].map((x) => Number(x.tagName[1])),
  );
  check(levels[0] === 2 && levels[1] === 3 && levels.every((l, i) => i === 0 || l - levels[i - 1] <= 1), `${tag}: heading levels ${levels.join("")}`);

  // the grid: one column on a phone, two on a desktop; nothing overflows the card
  const cols = await section.locator(".biz-grid").evaluate((g) => getComputedStyle(g).gridTemplateColumns.split(" ").length);
  check(cols === (w < 500 ? 1 : 2), `${tag}: ${cols} column(s) of benefits`);
  const stepCols = await section.locator(".biz-steps").evaluate((g) => getComputedStyle(g).gridTemplateColumns.split(" ").length);
  check(stepCols === (w < 500 ? 1 : 3), `${tag}: ${stepCols} column(s) of steps`);
  const over = await section.evaluate((s) => {
    const box = s.getBoundingClientRect();
    return [...s.querySelectorAll("*")].filter((x) => {
      const r = x.getBoundingClientRect();
      return r.width && (r.left < box.left - 0.5 || r.right > box.right + 0.5 || x.scrollWidth > x.clientWidth + 1);
    }).length;
  });
  check(over === 0, `${tag}: ${over} element(s) overflow the section`);
  const [sw, cw] = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
  check(sw <= cw + 1, `${tag}: horizontal scroll ${sw} > ${cw}`);
  if (w < 500) {
    const small = await section.locator("button, a").evaluateAll((els) => els.filter((x) => x.getBoundingClientRect().height < 44).length);
    check(small === 0, `${tag}: ${small} target(s) under 44 px`);
  }

  // the screenshot: the whole section, drawn at its full height
  const size = page.viewportSize();
  const full = await section.evaluate((s) => s.getBoundingClientRect().height);
  await page.setViewportSize({ width: w, height: Math.ceil(full) + 240 });
  await page.evaluate(() => document.getElementById("about-company").scrollIntoView({ block: "center" }));
  await page.waitForTimeout(150);
  await section.screenshot({ path: path.join(OUT, `about-company-${tag}.png`) });
  await page.setViewportSize(size);

  // a visible focus on the button and on a case
  await cta.focus();
  await page.keyboard.press("Shift+Tab");
  const ring = await page.evaluate(() => {
    const cs = getComputedStyle(document.activeElement);
    return { cls: document.activeElement.className, on: cs.outlineStyle !== "none" || cs.boxShadow !== "none" };
  });
  check(/chip/.test(ring.cls) && ring.on, `${tag}: no visible focus on a case (${ring.cls})`);
  const cls = await page.evaluate(() => window.__cls);
  check(cls < 0.02, `${tag}: layout shift ${cls.toFixed(3)}`);

  // the entry at the top of the page brings the section up again
  await page.evaluate(() => (document.getElementById("scroll").scrollTop = 0));
  await page.locator("#about-company-go").click();
  await page.waitForTimeout(150);
  const again = await page.evaluate(() => document.getElementById("about-company").getBoundingClientRect().top - document.getElementById("scroll").getBoundingClientRect().top);
  check(again >= 0 && again < 80, `${tag}: the entry left the section at ${Math.round(again)} px`);

  // Back leaves the page for the chat, Forward opens it on the section again
  await page.goBack();
  await page.waitForTimeout(300);
  check(await page.locator("#view-chat").isVisible(), `${tag}: Back did not return to the chat`);
  await page.goForward();
  await page.waitForTimeout(500);
  const fwd = await page.evaluate(() => {
    const s = document.getElementById("about-company");
    const view = !document.getElementById("view-about").hidden;
    return { view, top: s ? s.getBoundingClientRect().top - document.getElementById("scroll").getBoundingClientRect().top : -1, hash: location.hash };
  });
  check(fwd.view && fwd.top >= 0 && fwd.top < 80 && fwd.hash === "#a-propos-entreprise", `${tag}: Forward gave ${JSON.stringify(fwd)}`);

  // « Voir l'empreinte »: the footprint page, in the app
  await section.locator('[data-act="biz-footprint"]').click();
  await page.waitForTimeout(300);
  check(await page.locator("#view-footprint").isVisible(), `${tag}: Empreinte not shown`);

  // a case: a fresh conversation with its request
  await page.goto("about:blank");
  await page.goto(`${BASE}/#a-propos-entreprise`, { waitUntil: "networkidle" });
  await page.locator('#about-company [data-case="sheet"]').click();
  await page.waitForTimeout(1500);
  check(await page.locator("#view-chat").isVisible(), `${tag}: the case did not open the chat`);
  const asked = await page.locator("#view-chat").innerText();
  check(/budget/i.test(asked), `${tag}: the case's request is not in the conversation`);

  check(third.length === 0, `${tag}: third-party requests ${third.join(", ")}`);
  check(errors.length === 0, `${tag}: errors ${errors.join(" | ")}`);
  await ctx.close();
}

(async () => {
  const browser = await chromium.launch();
  for (const [lang, w, theme] of [
    ["fr", 1280, "light"],
    ["fr", 1280, "dark"],
    ["fr", 360, "light"],
    ["fr", 360, "dark"],
    ["en", 1280, "light"],
    ["en", 360, "dark"],
  ])
    await run(browser, lang, w, theme);
  await browser.close();
  console.log(problems.length ? problems.join("\n") : `ok: ${checks} checks, 0 problems`);
  process.exit(problems.length ? 1 : 0);
})();
