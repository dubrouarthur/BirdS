// BIRD_URL=http://127.0.0.1:9624/ SHOTS=/tmp/shots node tests/e2e/model_picker.spec.js
// Run against the local demo. The selector receives a synthetic local health response.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const root = new URL(process.env.BIRD_URL || "http://127.0.0.1:9624/");
const fast = "bird-35b-fast";
const caps = { images: "native", context_tokens: 163840, effort: true, thinking: true, tools: true };

async function checkLevel(menu, expected) {
  // A health refresh can replace all rows between Playwright calls. Inspect
  // the current label and geometry together, starting from the stable dialog.
  const geometry = await menu.evaluate(dialog => {
    const labels = dialog.querySelectorAll('[data-act="reasoning"] .md-level');
    if (labels.length !== 1) throw new Error("Expected one reasoning label");
    const el = labels[0];
    const text = document.createRange();
    text.selectNodeContents(el.firstChild);
    const label = text.getBoundingClientRect();
    const arrow = el.querySelector(".icon").getBoundingClientRect();
    const row = el.closest("button").getBoundingClientRect();
    return {
      label: el.innerText.trim(),
      visible: label.width > 0 && label.height > 0 && arrow.width > 0 && arrow.height > 0,
      lines: text.getClientRects().length,
      fits: label.left >= row.left && label.right <= arrow.left + 1 && arrow.right <= row.right,
      aligned: Math.abs((label.top + label.bottom - arrow.top - arrow.bottom) / 2) < 3,
    };
  });
  assert.deepEqual(geometry, { label: expected, visible: true, lines: 1, fits: true, aligned: true }, expected);
}

async function check(browser, width, lang, paused, choice) {
  const height = width < 600 ? 640 : width === 1024 ? 720 : 850;
  const mobile = width < 600;
  const page = await browser.newPage({ viewport: { width, height }, isMobile: mobile, hasTouch: mobile, colorScheme: paused ? "dark" : "light" });
  page.setDefaultTimeout(4500);
  const errors = [];
  let releaseStyles;
  const stylesReady = new Promise(resolve => { releaseStyles = resolve; });
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ lang, mode: "server", welcomed: true })), lang);
  await page.route("**/*", async r => {
    const url = new URL(r.request().url());
    if (url.origin !== root.origin) return r.abort();
    // On a slow connection the picker must work before the full conversation styles arrive.
    if (mobile && !choice && url.pathname.endsWith("/all.css")) await stylesReady;
    if (url.pathname !== "/api/health") return r.continue();
    const res = await r.fetch();
    const body = await res.json();
    const disabled = { available: false, reason: "disabled", reason_text: { fr: "En réserve", en: "On standby" } };
    body.models = [
      { id: "bird-s-4b", label: "Bird S 4B", ...disabled },
      { id: "bird-35b", label: "Bird 35B", capabilities: caps, ...(choice ? { available: true } : disabled) },
      { id: fast, label: "Bird 35B Fast", default: true, capabilities: caps,
        description: { fr: "Le modèle rapide de Bird.", en: "Bird’s fast model." },
        available: !paused, reason: paused ? "down" : null,
        reason_text: paused ? { fr: "Momentanément indisponible", en: "Temporarily unavailable" } : null },
    ];
    Object.assign(body, { modes: { server: true, user: true }, default_mode: "server", model_choice: choice, models_off: false,
      model_state: paused ? "down" : "ready", model_label: paused ? "Bird S 4B" : "Bird 35B Fast" });
    await r.fulfill({ response: res, json: body });
  });
  const tag = [width, lang, choice ? "manual" : paused ? "paused" : "auto"].join("-");
  const shot = async name => {
    if (process.env.SHOTS) await page.screenshot({ path: path.join(process.env.SHOTS, tag + name + ".png") });
  };
  await page.goto(root.href, { waitUntil: "domcontentloaded" });
  const menu = page.locator("#model-menu"), pill = page.locator("#md-button");
  const settleMenu = () => menu.evaluate(el => Promise.all(el.getAnimations().map(anim => anim.finished)));
  await pill.waitFor();
  if (paused && !choice) {
    const sheet = page.locator("dialog.bp-sheet[open]");
    await page.locator("#model-status [data-check-model]").waitFor();
    assert.equal(await sheet.count(), 0, "an unavailable provider must not interrupt the picker");
  }
  await pill.press("ArrowDown");
  await menu.waitFor();
  await settleMenu();
  assert.equal(await menu.locator("#md-month").count(), 0);
  assert.deepEqual(await menu.evaluate(el => [...el.childNodes]
    .filter(node => node.nodeType === Node.TEXT_NODE).map(node => node.textContent.trim()).filter(Boolean)), []);
  const dims = await menu.evaluate(el => {
    const b = el.getBoundingClientRect();
    return [b.x, b.y, b.width, b.height, el.scrollHeight - el.clientHeight, el.scrollWidth - el.clientWidth];
  });
  console.log(tag, dims, errors);
  await shot("");
  const [x,y,w,h,sy,sx] = dims;
  assert.ok(x >= 0 && y >= 0 && x+w <= width+1 && y+h <= height+1 && !sx && !sy);
  assert.equal(await pill.getAttribute("data-model"), fast);
  const text = await menu.innerText();
  assert.ok(!text.includes("Bird S 4B"));
  const fold = menu.locator('[data-act="details"]');
  assert.equal(await fold.getAttribute("aria-expanded"), "false");
  assert.ok(await menu.locator('[data-act="reasoning"]').isVisible());
  await checkLevel(menu, "Auto");
  if (!choice) {
    assert.equal(await menu.locator("[data-model]").count(), 0);
    assert.equal(await menu.locator('[data-act="arena"]').count(), 0);
    if (paused) assert.ok(text.includes(lang === "fr" ? "Indisponible" : "Unavailable"));
    else assert.match(text, /Choix automatique|Automatic selection/);
    assert.ok(await fold.evaluate(el => el === document.activeElement));
    await page.keyboard.press("ArrowDown");
    assert.equal(await page.evaluate(() => document.activeElement.dataset.act), "reasoning");
    await page.keyboard.press("Home");
    await page.keyboard.press("Enter");
  } else await fold.click();
  assert.equal(await fold.getAttribute("aria-expanded"), "true");
  assert.match(await menu.innerText(), lang === "en" ? /On standby/ : /En réserve/);
  assert.match(await menu.innerText(), /160 ?k/);
  const expanded = await menu.boundingBox();
  assert.ok(expanded.y >= 0 && expanded.y + expanded.height <= height + 1);
  await shot("-details");
  await page.keyboard.press("Space");
  assert.equal(await fold.getAttribute("aria-expanded"), "false");
  await page.keyboard.press("Escape");
  assert.ok(await pill.evaluate(el => el === document.activeElement));
  await pill.click();
  if (choice) {
    await menu.locator('[data-model="bird-35b"]').click();
    assert.equal(await pill.getAttribute("data-model"), "bird-35b");
  } else {
    await menu.locator('[data-act="reasoning"]').click();
    assert.ok(await menu.isHidden());
    assert.equal(await page.locator("#rf-button").getAttribute("aria-expanded"), "true");
    if (mobile) {
      const deep = lang === "fr";
      const slider = page.locator('#rf-menu input[type="range"]');
      await slider.press("End");
      if (deep) await slider.press("ArrowLeft");
      assert.equal(await slider.inputValue(), deep ? "4" : "5");
      await slider.press("Enter");
      assert.ok(await slider.isHidden());
      await pill.click();
      await menu.waitFor();
      await settleMenu();
      await checkLevel(menu, deep ? "Approfondi" : "Endurance");
      await shot("-level");
    }
  }
  releaseStyles();
  await page.unrouteAll({behavior:"wait"}); // allow a pending health refresh to finish before closing the tab
  assert.deepEqual(errors, []);
  await page.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const config of [[1280, "fr", true, false], [360, "en", false, false], [320, "fr", true, false],
      [320, "en", false, false], [360, "fr", false, false], [1280, "en", false, true], [360, "fr", false, true], [1024, "fr", true, false]]) await check(browser, ...config);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
