// Local canvas, real Chromium touch events. Only the chat delivery is simulated.
// The remote runner still replays a desktop journey, not a touch gesture.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");
const { openReady } = require("./canvas-ui.js");

const url = new URL(process.env.BIRD_URL || "http://127.0.0.1:9707/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(url.hostname));
const shots = process.env.SHOTS;
if (shots) fs.mkdirSync(shots, { recursive: true });

function game(lang) {
  const fr = lang === "fr", title = fr ? "Le vol" : "Flight";
  // A registered but inert left control and a working right control share the same board.
  const text = `<!doctype html><html lang="${lang}"><head><meta charset="utf-8"><title>${title}</title>
    <style>body{margin:16px;text-align:center;font:18px system-ui;color:#e5f6ff;background:#183345}
    canvas{display:block;width:100%;margin-bottom:20px;background:#0b2132;border-radius:12px}
    button{min-width:100px;min-height:48px;font:inherit;border:0;border-radius:12px;background:#ffd981}
    output{display:block;margin:16px}</style></head>
    <body><h1>${title}</h1><canvas width="270" height="135"></canvas>
    <button id="start">${fr ? "Jouer" : "Play"}</button>
    <section hidden><button id="left">${fr ? "Gauche" : "Left"}</button>
      <button id="right">${fr ? "Droite" : "Right"}</button><output>Score 0</output></section>
    <script>
    const board = document.querySelector("canvas").getContext("2d");
    function draw(x) {
      board.clearRect(0,0,270,135);
      board.fillStyle = "#ffd981";
      board.fillRect(x,50,30,30);
    }
    function onTap(id, action) {
      document.getElementById(id).addEventListener("pointerup", event => {
        if (!event.isTrusted || event.pointerType !== "touch") return;
        event.currentTarget.dataset.touched = "yes";
        action();
      });
    }
    onTap("start", () => {
      document.querySelector("#start").hidden = true;
      document.querySelector("section").hidden = false;
      draw(120);
    });
    onTap("left", () => {});
    onTap("right", () => { draw(210); document.querySelector("output").textContent = "Score 1"; });
    </script></body></html>`;
  return { kind: "code", title, lang, v: 1, code: { entry: "index.html", lang: "html", text,
    files: [{ name: "index.html", lang: "html", text }] } };
}

async function run(browser, lang, colorScheme) {
  const page = await browser.newPage({ viewport: { width: 360, height: 800 }, locale: lang, colorScheme,
    hasTouch: true, isMobile: true });
  page.setDefaultTimeout(20000);
  const errors = [], doc = game(lang);
  const shot = async name => {
    if (shots) await page.screenshot({path: path.join(shots, `${lang}-360-${colorScheme}-${name}.png`)});
  };
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(lang => {
    if (window === window.top) localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true }));
  }, lang);
  await page.route("**/*", route => new URL(route.request().url()).origin === url.origin ?
    route.continue() : route.abort());
  await page.route("**/api/chat", route => {
    const canvas = { type: "canvas", aid: "ac123456789ab", base: null, kind: "code", open: true, doc };
    const events = [{ ...canvas, phase: "stream" }, { ...canvas, phase: "final" },
      { type: "answer", content: doc.title, canvas: { aid: canvas.aid, version: 1 } }, { type: "final" }, { type: "done" }];
    return route.fulfill({ contentType: "text/event-stream", body: events.map(e => "data: " + JSON.stringify(e) + "\n\n").join("") });
  });
  try {
    await page.goto(url.href);
    await page.waitForSelector("#starters .starter");
    await page.fill("#composer-input", lang === "fr" ? "Crée un jeu de vol tactile" : "Build a touch flight game");
    await page.locator("#btn-send").tap();
    await page.waitForSelector(".turn-bird .cv-card");
    await page.waitForSelector("#btn-send:not([hidden])");
    await openReady(page);
    const frame = page.frameLocator("#canvas .cv-frame:not(.cv-loading)");
    const board = frame.locator("canvas");
    const state = () => board.evaluate(canvas => {
      const ctx = canvas.getContext("2d");
      const at = x => ctx.getImageData(x, 65, 1, 1).data[3];
      return [at(45), at(135), at(225), document.querySelector("output").textContent];
    });
    const tap = async id => {
      const button = frame.locator("#" + id);
      await button.tap();
      assert.equal(await button.getAttribute("data-touched"), "yes", id + " received a trusted touch");
    };
    await frame.locator("#start").waitFor();
    assert.equal(await page.evaluate(() => innerWidth === 360 && document.documentElement.scrollWidth <= 360), true);
    assert.equal(await board.evaluate(() => innerWidth <= 360 && document.documentElement.scrollWidth <= innerWidth), true);
    await shot("menu");
    await tap("start");
    assert.equal(await frame.locator("#start").isVisible(), false);
    const playing = await state();
    assert.deepEqual(playing, [0, 255, 0, "Score 0"]);
    await tap("left");
    assert.deepEqual(await state(), playing, "an inert handler cannot take credit for closing the menu");
    await shot("inert");
    await tap("right");
    assert.deepEqual(await state(), [0, 0, 255, "Score 1"], "the marker moved and the score changed");
    await shot("moved");
    assert.deepEqual(errors, []);
    console.log("PASS", lang, colorScheme, "360 px, touch start, inert left, right moves and scores");
  } catch (error) {
    await shot("error");
    throw error;
  } finally { await page.close(); }
}

(async () => {
  const browser = await chromium.launch({ args: ["--disable-background-networking",
    "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1"] });
  try {
    await run(browser, "fr", "light");
    await run(browser, "en", "dark");
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
