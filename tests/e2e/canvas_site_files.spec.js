// No model credentials or server. Real Python canvas turns, sandbox CSP, JS bundler and ZIP.
// PYTHON=.venv/bin/python node tests/e2e/canvas_site_files.spec.js
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");

const root = path.resolve(__dirname, "../..");
const fixture = JSON.parse(execFileSync(process.env.PYTHON || "python", ["-c", `
import json
from birds.web import canvas_web as w
from tests.test_canvas_webfiles import versions
print(json.dumps(dict(docs=versions(), frame=w.FRAME_HTML, csp=w.FRAME_CSP, sandbox=w.FRAME_SANDBOX)))
`], { cwd: root, encoding: "utf8" }));

async function check(scope, v) {
  const title = await scope.locator("h1").textContent();
  assert.equal(title, v === 2 ? "Circuit" : "Val de Loire");
  assert.equal(await scope.locator("body").evaluate(node => getComputedStyle(node).color),
    v === 0 ? "rgb(8, 77, 51)" : "rgb(21, 62, 133)");
  await scope.locator("button").click();
  assert.equal(await scope.locator("output").textContent(), "1");
  assert.ok(await scope.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
}

async function run(browser, canvas, width, tmp) {
  const page = await browser.newPage({ viewport: { width, height: 800 } });
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("console", m => { if (m.type() === "error" || m.type() === "warning") errors.push(m.text()); });
  // Supply the production frame from the imported module. Any attempted network request fails the test.
  await page.route(/^https?:/, route => {
    const url = route.request().url();
    if (url === "https://bird.test/") return route.fulfill({ contentType: "text/html", body: "<!doctype html>" });
    if (url === "https://bird.test/canvas/frame") return route.fulfill({
      contentType: "text/html", headers: { "Content-Security-Policy": fixture.csp }, body: fixture.frame,
    });
    errors.push(url);
    return route.abort();
  });
  for (const [v, doc] of fixture.docs.entries()) {
    const { html, used } = canvas.bundle(doc);
    assert.deepEqual(used.sort(), ["index.html", "script.js", "style.css"]);
    await page.goto("https://bird.test/");
    await page.evaluate(({ html, sandbox }) => {
      const frame = document.createElement("iframe");
      frame.setAttribute("sandbox", sandbox);
      frame.style.width = "100%";
      window.addEventListener("message", ev => {
        if (ev.source === frame.contentWindow && ev.data.bird === "frame")
          frame.contentWindow.postMessage({ bird: "render", html }, "*");
      });
      frame.src = "/canvas/frame";
      document.body.append(frame);
    }, { html, sandbox: fixture.sandbox });
    const frame = await page.locator("iframe").elementHandle().then(el => el.contentFrame());
    await check(frame, v);
    assert.equal(await frame.evaluate(() => self.origin), "null");

    const zip = path.join(tmp, "site.zip");
    fs.writeFileSync(zip, canvas.zip(canvas.filesOf(doc)));
    const dir = path.join(tmp, width + "-v" + v);
    execFileSync("unzip", ["-q", zip, "-d", dir]);
    assert.deepEqual(fs.readdirSync(dir).sort(), ["index.html", "script.js", "style.css"]);
    // Serve only the extracted bytes at the corresponding paths. Managed Chromium can block file://.
    const origin = "https://zip.test/" + v + "/";
    const read = [];
    for (const name of fs.readdirSync(dir)) {
      await page.route(origin + name, route => {
        read.push(name);
        return route.fulfill({ path: path.join(dir, name) });
      });
    }
    await page.goto(origin + "index.html");
    assert.deepEqual(read.sort(), ["index.html", "script.js", "style.css"]);
    await check(page, v);
    assert.deepEqual(errors, []);
    console.log("OK", width, "px v" + (v + 1), "sandbox + extracted ZIP");
  }
  await page.close();
}

(async () => {
  const canvas = await import("../../birds/web/static/canvas-code.js");
  const browser = await chromium.launch();
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "bird-site-"));
  try {
    for (const width of [1280, 360]) await run(browser, canvas, width, tmp);
  } finally {
    await browser.close();
    fs.rmSync(tmp, { recursive: true, force: true });
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
