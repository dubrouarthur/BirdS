// The title, subtitle and composer should stay in place from the styled shell to idle.
// Hold each module separately, so a warm machine can't hide a layout shift on a slow connection.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");

const base = process.env.BIRD_URL || "http://127.0.0.1:9311/";
const out = process.env.SHOTS;
if (out) fs.mkdirSync(out, { recursive: true });

async function hold(page, pattern) {
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  await page.route(pattern, async route => {
    await gate;
    await route.continue();
  });
  return release;
}

async function check(browser, width, lang, scheme) {
  const name = `${width}-${lang}-${scheme}`;
  const phone = width < 640;
  const page = await browser.newPage({
    viewport: { width, height: phone ? 844 : 820 }, isMobile: phone, hasTouch: phone,
    locale: lang === "fr" ? "fr-FR" : "en-US", colorScheme: scheme,
  });
  await page.addInitScript(lang => {
    localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true }));
    // Exercise the long « Compte rendu » label in a narrow desktop column.
    if (innerWidth === 901) localStorage.setItem("bird.home.visit", "4");
  }, lang);
  // Online home without the local demo's extra notice. No message is sent.
  await page.route("**/api/health*", async route => {
    const response = await route.fetch();
    const json = await response.json();
    await route.fulfill({ response, json: { ...json, local_bird: { offered: false }, model_state: "ready",
      modes: { demo: false, server: true, user: false }, default_mode: "server" } });
  });

  const boot = await hold(page, "**/app.js");
  const shortcuts = await hold(page, "**/views.js");
  try {
    await page.goto(base, { waitUntil: "commit" });
    await page.waitForSelector("#empty-title");
    await page.evaluate(async () => {
      await document.fonts.ready;
      const elements = ["#empty-title", ".empty-promise", "#composer"].map(s => document.querySelector(s));
      window.positions = [];
      function sample() {
        const y = elements.map(el => el.getBoundingClientRect().y);
        window.positions.push(y);
        requestAnimationFrame(sample);
      }
      sample();
    });
    const requested = page.waitForRequest("**/views.js");
    boot();
    await requested;
    await page.waitForTimeout(300);
    shortcuts();
    await page.waitForSelector("#starters [data-starter]");
    await page.evaluate(() => document.fonts.ready);
    const start = await page.evaluate(() => window.positions.length);
    // Include the idle rotation of the placeholder (4.5 s).
    await page.waitForTimeout(5200);
    if (out) await page.screenshot({ path: path.join(out, `stable-${name}.png`) });
    const { loading, idle, overflow } = await page.evaluate(start => {
      function drift(frames) {
        return frames[0].map((_, index) => {
          const values = frames.map(row => row[index]);
          return Math.max(...values) - Math.min(...values);
        });
      }
      const list = document.querySelector("#starters");
      return { loading: drift(window.positions), idle: drift(window.positions.slice(start)),
        overflow: list.scrollWidth - list.clientWidth };
    }, start);
    console.log(name, { loading, idle, overflow });
    assert.ok(loading.every(d => d <= 1), name + " moved while loading");
    assert.ok(idle.every(d => d < 0.1), name + " moved at rest");
    assert.ok(overflow <= 1, name + " shortcuts overflow");
  } finally {
    boot();
    shortcuts();
    await page.close();
  }
}

async function memberHome(browser, width, lang) {
  const page = await browser.newPage({ viewport: {width,height:820}, timezoneId:"Europe/Paris",
    locale:lang === "fr" ? "fr-FR" : "en-US", colorScheme:width < 640 ? "dark" : "light" });
  try {
    await page.clock.setFixedTime(new Date("2026-03-16T07:30:00Z"));
    await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({lang, welcomed:true})), lang);
    const account = {name:"Léa-Marie Martin",email:"member@example.org",tier:"free"};
    await page.route("**/api/auth/me", r => r.fulfill({ json:{enabled:true,account} }));
    await page.route("**/api/health*", async r => {
      const response = await r.fetch();
      await r.fulfill({ response, json:{...await response.json(), accounts:true, local_bird:false, model_state:"ready",
        modes:{server:true},default_mode:"server"} });
    });
    await page.goto(base,{waitUntil:"domcontentloaded"});
    for (const [hour, greeting] of [[7,lang==="fr"?"Bonjour":"Good morning,"],[19,lang==="fr"?"Bonsoir":"Good evening,"]]) {
      await page.clock.setFixedTime(new Date(Date.UTC(2026, 2, 16, hour, 15)));
      await page.evaluate(()=>document.dispatchEvent(new Event("visibilitychange")));
      const title=page.locator("#empty-title");
      await title.filter({ hasText:greeting + " Léa-Marie" }).waitFor({timeout:11500});
      assert.equal(await title.innerText(), greeting + " Léa-Marie");
      assert.ok(await title.evaluate(el=>el.scrollWidth <= el.clientWidth+1));
      assert.ok(!await page.locator("#empty").evaluate(el=>el.innerText.includes("@")));
    }
    if (out) await page.screenshot({path:path.join(out,'member-'+lang+'-'+width+'.png')});
    console.log("Account greeting",lang,width,"local morning and evening OK");
  } finally { await page.close(); }
}

(async () => {
  const browser = await chromium.launch();
  try {
    await memberHome(browser,320,"fr");
    await memberHome(browser,1280,"en");
    for (const scheme of ["light", "dark"]) {
      const cases = [[390, "fr"], [390, "en"], [1365, "fr"], [1365, "en"], [901, "fr"]];
      await Promise.all(cases.map(([width, lang]) => check(browser, width, lang, scheme)));
    }
  } finally {
    await browser.close();
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
