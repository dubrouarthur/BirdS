// Narrow chat next to a real code canvas. The health fixture exposes the hosted
// controls. Inference is always the disposable local demo, including its stream.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const base = new URL(process.env.BIRD_URL || "http://127.0.0.1:9241/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const shots = process.env.SHOTS;
if (shots) fs.mkdirSync(shots, { recursive: true });

async function prepare(page, lang) {
  await page.addInitScript((lang) => {
    if (window !== window.top) return;
    localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true, mode: "server" }));
    localStorage.setItem("bird.reflexion", "albatros");
    localStorage.setItem("bird.studio.v1", JSON.stringify({
      v: 1, agents: [{ id: "fixture", name: "Exemple", instructions: "Test." }],
    }));
    localStorage.setItem("bird.cv.ratio", "0.5");
  }, lang);
  await page.route("**/*", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (url.origin !== base.origin) return route.abort();
    if (url.pathname === "/api/health") {
      const response = await route.fetch();
      const data = await response.json();
      const capabilities = { images: "native", context_tokens: 163840, effort: true, thinking: true, tools: true };
      Object.assign(data, {
        modes: { server: true }, default_mode: "server", model_choice: true, model_label: "Bird 35B",
        model_state: "ready", session_panel: true,
        models: [
          { id: "bird-35b", label: "Bird 35B", default: true, available: true, capabilities },
          { id: "bird-35b-fast", label: "Bird 35B Fast", available: true, capabilities },
        ],
      });
      return route.fulfill({ response, json: data });
    }
    if (url.pathname === "/api/chat") {
      const post = req.postDataJSON();
      delete post.model;
      return route.continue({ headers: { ...req.headers(), "x-bird-mode": "demo" }, postData: JSON.stringify(post) });
    }
    return route.continue();
  });
  await page.goto(base.href);
  await page.locator("#md-button").waitFor();
  await page.fill("#composer-input", "Crée une landing page pour une boulangerie");
  await page.keyboard.press("Control+Enter");
  await page.waitForFunction(() => document.querySelector(".cv-resizer")?.getBoundingClientRect().height > 0
    && !document.querySelector(".is-gliding"));
}

async function check(page, action, shot) {
  const view = await page.evaluate((action) => {
    const form = document.querySelector("#composer").getBoundingClientRect();
    const controls = ["btn-attach", "btn-tools", "rp-button", "sd-pick", "rf-button", "md-button", action].map((id) => {
      const node = document.getElementById(id);
      const { left, right, width, top, height } = node.getBoundingClientRect();
      return { id, left, right, width, y: top + height / 2,
        label: id === "btn-stop" ? node.textContent.trim() : node.ariaLabel };
    });
    const overflow = ["#composer", ".composer-row", ".dock-inner", "#scroll", ".app > .main"].filter((selector) => {
      const node = document.querySelector(selector);
      return node.scrollWidth > node.clientWidth + 1;
    });
    return { controls, overflow, left: form.left, right: form.right, model: document.querySelector("#md-button").innerText };
  }, action);
  assert.deepEqual(view.overflow, [], shot);
  assert.match(view.model, /35B/);
  let edge = view.left;
  for (const control of view.controls) {
    assert.ok(control.label && control.width >= 32, JSON.stringify(control));
    assert.ok(control.left >= edge && control.right <= view.right - 4, JSON.stringify(control));
    assert.ok(Math.abs(control.y - view.controls[0].y) <= 1, JSON.stringify(control));
    edge = control.right;
  }
  if (shots && shot) await page.screenshot({ path: path.join(shots, shot + ".png") });
}

async function split(browser, lang) {
  const zoom = lang === "en" ? 1.25 : 1;
  const page = await browser.newPage({
    viewport: { width: Math.round((lang === "fr" ? 1140 : 1320) / zoom), height: Math.round(900 / zoom) },
    locale: lang, deviceScaleFactor: zoom, hasTouch: lang === "en",
    reducedMotion: "reduce", colorScheme: lang === "fr" ? "light" : "dark",
  });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await prepare(page, lang);
  assert.equal(await page.locator("html").getAttribute("lang"), lang);
  assert.match(await page.locator("#rf-button").getAttribute("aria-label"), /Endurance/);
  await check(page, "btn-stop", lang + "-stop");
  await page.locator("#btn-send").waitFor();
  await page.fill("#composer-input", lang === "fr" ? "Suite" : "Continue");
  for (const [key, shot] of [["End", "minimum"], ["Shift+ArrowRight"], ["Shift+ArrowRight"], ["Home", "wide"], ["End"]]) {
    await page.locator(".cv-resizer").press(key);
    await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    if (key === "End") await page.waitForFunction(() => document.querySelector("#composer").clientWidth <= 380);
    await check(page, "btn-send", shot && lang + "-" + shot);
  }
  if (lang === "en") await page.locator("#md-button").tap();
  else await page.locator("#md-button").press("ArrowDown");
  await page.locator("#model-menu").waitFor();
  await page.keyboard.press("Escape");
  await page.locator("#model-menu").waitFor({ state: "hidden" });
  await page.evaluate(() => { document.documentElement.style.fontSize = "125%"; });
  await page.fill("#composer-input", "Lorem ipsum ".repeat(600));
  await page.locator("#composer-count").waitFor();
  await check(page, "btn-send", lang + "-large-text");
  assert.deepEqual(errors, []);
  await page.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    await Promise.all(["fr", "en"].map((lang) => split(browser, lang)));
    console.log("OK composer split, FR/EN, zoom, Stop, Send, long messages, keyboard and touch");
  } finally {
    await browser.close();
  }
})();
