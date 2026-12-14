// BIRD_URL=http://127.0.0.1:3952 CHROMIUM=/usr/bin/chromium node tests/e2e/about_site.spec.js
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");

const base = (process.env.BIRD_URL || "http://127.0.0.1:9493").replace(/\/$/, "");

async function checkFilm(page, lang, requests) {
  const play = page.locator(".brand-play");
  const dialog = page.locator("dialog.brand-film");
  const video = dialog.locator("video");
  const src = "/films/une-journee-avec-bird-v1.mp4";
  const poster = "/static/media/une-journee-avec-bird.jpg";
  const shots = process.env.SHOTS;
  assert.equal(await play.getAttribute("href"), src);
  assert.equal(await video.count(), 0);
  assert.deepEqual(requests, []);
  for (const width of [1440, 360]) {
    await page.setViewportSize({ width, height: 800 });
    await play.scrollIntoViewIfNeeded();
    assert.ok((await play.boundingBox()).height >= 44);
    if (shots) await page.screenshot({ path: path.join(shots, `about-${lang}-${width}.png`) });
    if (width === 360) await play.tap();
    else await play.press("Enter");
    await dialog.waitFor();
    assert.ok(await dialog.evaluate(el => el.matches(":modal")));
    assert.equal(await dialog.locator("h2").innerText(), lang === "en" ? "A day with Bird" : "Une journée avec Bird");
    assert.equal(await dialog.locator("time").getAttribute("datetime"), "PT1M44S");
    assert.equal(await video.getAttribute("poster"), poster);
    assert.equal(await video.getAttribute("src"), base + src);
    await page.waitForFunction(() => {
      const v = document.querySelector(".brand-film video");
      return v && (v.error || v.currentTime > .1);
    });
    const viewing = await video.evaluate(v => {
      const box = v.closest("dialog").getBoundingClientRect();
      return {
        height: v.videoHeight, width: v.videoWidth, duration: v.duration, error: v.error?.message,
        visible: box.left >= 0 && box.right <= innerWidth && box.top >= 0 && box.bottom <= innerHeight,
        playing: v.controls && v.playsInline && !v.autoplay && !v.paused && !v.muted,
      };
    });
    assert.ok(!viewing.error && viewing.visible && viewing.playing, JSON.stringify(viewing));
    assert.ok(viewing.width >= 960 && viewing.width * 9 === viewing.height * 16);
    assert.ok(Math.abs(viewing.duration - 104) < .1);
    const frame = await video.boundingBox();
    assert.ok(Math.abs(frame.width * 9 / 16 - frame.height) < 1 && (width < 1000 || frame.width >= 800));
    assert.ok(requests.includes(base + src) && requests.includes(base + poster));
    const handle = await video.elementHandle();
    await video.evaluate(v => { v.currentTime = 3; });
    await page.waitForFunction(v => !v.seeking && v.currentTime >= 3 && v.readyState >= 2, handle);
    if (shots) await page.screenshot({ path: path.join(shots, `film-${lang}-${width}.png`) });
    if (width === 360) {
      await page.setViewportSize({ width: 768, height: 360 });
      await video.evaluate(v => { v.currentTime = 80; });
      await page.waitForFunction(v => !v.seeking && v.currentTime >= 80 && v.readyState >= 2, handle);
      assert.ok(await dialog.evaluate(el => el.scrollHeight <= el.clientHeight && el.scrollWidth <= el.clientWidth));
      if (shots) await page.screenshot({ path: path.join(shots, `landscape-${lang}.png`) });
    }
    if (width === 360) await dialog.locator("button").tap();
    else await page.keyboard.press("Escape");
    await video.waitFor({ state: "detached" });
    assert.ok(await handle.evaluate(v => v.paused && !v.hasAttribute("src")));
    assert.ok(await play.evaluate(el => document.activeElement === el));
  }
  // A missing film still offers a direct link and leaves the rest of the site usable.
  await page.route("**" + src, route => route.fulfill({ status: 404 }));
  await play.click();
  await dialog.locator("[role=status]").waitFor();
  assert.equal(await dialog.locator("[role=status] a").getAttribute("href"), base + src);
  await dialog.locator("button").click();
  await video.waitFor({ state: "detached" });
  await page.setViewportSize({ width:768, height:360 });
}

async function check(browser, lang, colorScheme) {
  const page = await browser.newPage({
    viewport: { width: 768, height: 360 }, hasTouch: true, isMobile: true,
    reducedMotion: "reduce", colorScheme,
  });
  const errors = [];
  const media = [];
  page.on("request", r => { if (r.url().includes("une-journee-avec-bird")) media.push(r.url()); });
  page.on("pageerror", e => errors.push(e.message));
  const english = lang === "en";
  await page.route("**/api/contact", route => route.fulfill({ json: { open: true } }));
  await page.goto(base + (english ? "/a-propos/en/" : "/a-propos/"));
  await page.evaluate(() => document.fonts.ready);
  await checkFilm(page, lang, media);

  // The bottom of the sticky menu must remain reachable on a landscape phone.
  const menu = page.locator(".menu-btn");
  const nav = page.locator("#nav");
  const dest = english ? "/en/academy" : "/academie";
  const academy = nav.getByRole("link", { name: english ? "Academy" : "Académie", exact: true });
  await menu.click();
  assert.equal(await academy.getAttribute("href"), dest);
  assert.ok(await academy.evaluate(a => a.getBoundingClientRect().bottom <= innerHeight));
  const box = await nav.boundingBox();
  assert.ok(box.y + box.height <= 361);
  const last = nav.locator("a:visible").last();
  await last.focus();
  assert.ok(await last.evaluate(a => a.getBoundingClientRect().bottom <= innerHeight));
  await page.keyboard.press("Escape");
  assert.ok(await nav.isHidden());
  assert.ok(await menu.evaluate(b => b === document.activeElement));
  await menu.click();
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.waitForFunction(() => document.querySelector(".menu-btn").getAttribute("aria-expanded") === "false");
  assert.ok(await nav.isVisible());
  for (const width of [901, 960, 1099, 1100, 1280, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    const fits = await page.locator(".site-header").evaluate(el => {
      const parts = [".brand", ".about-links", "#nav", ".header-end"].map(s => el.querySelector(s).getBoundingClientRect());
      return parts[0].right <= parts[1].left && parts[1].right <= parts[2].left &&
        parts[2].right <= parts[3].left && parts[3].right <= innerWidth && parts[1].height <= 48;
    });
    assert(fits, `header overlaps at ${width}px in ${lang}`);
    assert.ok(await academy.isVisible());
    if (process.env.SHOTS && [901, 1440].includes(width)) {
      await page.locator(".site-header").screenshot({ path: path.join(process.env.SHOTS, `menu-${lang}-${width}.png`) });
    }
  }
  assert.ok(await page.locator(".feature-controls").isHidden());

  // The hero diagram and additional guidance work without a pointer.
  for (const width of [1440, 320, 360]) {
    await page.setViewportSize({ width, height: 780 });
    // The three product links remain visible without opening the mobile menu.
    const spacing = await page.locator(".about-links a:visible").evaluateAll(links => links.map(link => {
      const area = link.getBoundingClientRect();
      const range = document.createRange();
      range.selectNodeContents(link.lastChild);
      const text = range.getBoundingClientRect();
      return {width:area.width, height:area.height, left:text.left, right:text.right};
    }));
    assert.equal(spacing.length, 3);
    const topics = page.locator(".site-header .about-links a");
    assert.deepEqual(await topics.allInnerTexts(), [english ? "Models" : "Modèles", "BirdAgent", "BirdCloud"]);
    for (const index of [1, 2, 0]) {
      const item = topics.nth(index);
      if (width < 600) await item.tap();
      else await item.press("Enter");
      const target = await item.getAttribute("href");
      await page.waitForFunction(hash => {
        const nav = document.querySelector(".site-header");
        const section = document.querySelector(hash).getBoundingClientRect();
        return location.hash === hash && section.top >= nav.getBoundingClientRect().bottom - 1 &&
          section.top < innerHeight / 2 && nav.querySelector(".about-links [aria-current]")?.hash === hash;
      }, target, {timeout:3000});
    }
    assert.ok(spacing.every((a, i) => a.width >= 44 && a.height >= 44 &&
      (!i || a.left - spacing[i-1].right >= 4)), JSON.stringify(spacing));
    const island = page.locator(".horizon img");
    const filename = width < 600 ? "ile-energie-480.webp" : "ile-energie-1024.webp";
    await page.waitForFunction(url => document.querySelector(".horizon img").currentSrc === url,
      base + "/a-propos/assets/img/" + filename);
    await island.evaluate(img => img.decode());
    const sky = page.locator(".wool-scene > img");
    assert.equal(await sky.count(), 3);
    assert.ok(await sky.evaluateAll(images => images.every(img => img.naturalWidth && !img.getAnimations().length)));
    const toggle = page.locator(".energy-key summary");
    await toggle.focus();
    await page.keyboard.press("Enter");
    assert.ok(await page.locator(".energy-overview").isVisible());
    assert.ok(await page.locator(".horizon").isHidden());
    assert.match(await page.locator(".energy-overview p").last().innerText(),
      english ? /renewable energy sources/ : /sources d’énergie renouvelable/);
    assert.ok(await toggle.evaluate(el => document.activeElement === el));
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    await page.keyboard.press("Enter");
    assert.ok(await page.locator(".horizon").isVisible());
  }
  for (const summary of await page.locator(".home-fold summary").all()) {
    await summary.focus();
    await page.keyboard.press("Enter");
    assert.ok(await summary.evaluate(s => s.parentElement.open && s.nextElementSibling.offsetHeight > 0));
    await page.keyboard.press("Enter");
  }

  // Read every card with the buttons, then go back using native horizontal scrolling.
  await page.setViewportSize({ width: 360, height: 780 });
  await nav.waitFor({ state: "hidden" });
  const gallery = page.locator("#features");
  const buttons = page.locator(".feature-controls button");
  await buttons.first().waitFor();
  assert.equal(await gallery.getAttribute("tabindex"), "0");
  assert.equal(await buttons.first().getAttribute("aria-disabled"), "true");
  const names = await gallery.locator(".bt-tag").allTextContents();
  assert.equal(names[0], english ? "Presentations" : "Présentations");
  for (const [i, title] of names.entries()) {
    if (i) await buttons.last().click();
    await page.waitForFunction(
      t => document.querySelector(".feature-controls [role=status]").textContent === t,
      title + " · " + (i + 1) + " / " + names.length,
    );
    assert.ok(await gallery.locator(".bt").nth(i).evaluate(card => {
      const r = card.getBoundingClientRect();
      return r.left >= 0 && r.right <= innerWidth;
    }));
  }
  assert.equal(await buttons.last().getAttribute("aria-disabled"), "true");
  await gallery.evaluate(g => { g.scrollLeft = 0; });
  await page.waitForFunction(() => document.querySelector(".feature-controls button").getAttribute("aria-disabled") === "true");
  await buttons.last().focus();
  await page.keyboard.press("Enter");
  await page.waitForFunction(() => document.querySelector(".feature-controls [role=status]").textContent.includes(" 2 / "));
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  assert.equal(await page.locator(".theme-btn").getAttribute("aria-pressed"), String(colorScheme === "dark"));

  // Both lazy illustrations should load under /a-propos/ even when the static site is mounted.
  for (const selector of [".academy-link img", ".contact-bird"]) {
    const art = page.locator(selector);
    await art.scrollIntoViewIfNeeded();
    await art.evaluate(img => img.decode());
    assert.ok(await art.evaluate(img => img.complete && img.naturalWidth > 0 && img.getBoundingClientRect().right <= innerWidth));
  }

  // Never send a learner from a preview to production or to /a-propos/academie.
  assert.deepEqual(await page.locator("[data-academy]").evaluateAll(as => as.map(a => a.getAttribute("href"))), [dest, dest, dest]);
  for (const width of [360, 1366]) {
    await page.setViewportSize({width, height: 800});
    if (width === 360) {
      await menu.tap();
      if (process.env.SHOTS) await page.screenshot({path: path.join(process.env.SHOTS, `menu-${lang}-360.png`)});
      await academy.tap();
    } else await academy.press("Enter");
    await page.waitForURL(base + dest);
    await page.locator(".ac-nav").waitFor();
    assert.equal(await page.locator("html").getAttribute("lang"), lang);
    assert.equal(await page.locator('.ac-nav a[href*="a-propos"]').count(), 0);
    await page.goBack();
    await page.locator(".site-header").waitFor();
    assert.equal(await menu.getAttribute("aria-expanded"), "false");
  }
  await page.locator(".academy-link").click();
  await page.waitForURL(base + dest);
  // On narrow desktops the current secondary section joins the other links.
  await page.setViewportSize({width: 901, height: 800});
  for (const section of (english ? ["en/press", "en/safety"] : ["presse", "securite"])) {
    await page.goto(base + "/a-propos/" + section);
    await page.evaluate(() => document.fonts.ready);
    assert.equal(await academy.getAttribute("href"), dest);
    assert.ok(await academy.isVisible());
    assert.ok(await page.evaluate(() => {
      const rect = sel => document.querySelector(sel).getBoundingClientRect();
      return rect(".brand").right <= rect("#nav").left && rect("#nav").right <= rect(".header-end").left &&
        rect(".header-end").right <= innerWidth && rect(".header-end").height <= 48;
    }), section);
  }
  assert.deepEqual(errors, []);
  await page.close();
  console.log("OK", lang, colorScheme);
}

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined });
  try {
    await check(browser, "fr", "light");
    await check(browser, "en", "dark");
  } finally {
    await browser.close();
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
