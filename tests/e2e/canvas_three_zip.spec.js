// Local demo server, deterministic code turn. No model or remote assets.
// BIRD_URL=http://127.0.0.1:9707/ node tests/e2e/canvas_three_zip.spec.js
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");

const url = process.env.BIRD_URL || "http://127.0.0.1:9707/";
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(new URL(url).hostname));
const aid = "ac123456789ab";
const text = '<!doctype html><button>Mesurer</button><output></output><script src="lib/three.min.js"></script>' +
  '<script>document.querySelector("button").onclick=()=>document.querySelector("output").value=' +
  'new THREE.Vector3(3,4,0).length()+":"+typeof THREE.OrbitControls</script>';
const files = [{ name: "index.html", lang: "html", text }];
const doc = { kind: "code", title: "Mesure", lang: "fr", v: 1, code: { files, entry: "index.html", lang: "html", text } };
const events = [
  { type: "canvas", aid, kind: "code", open: true, phase: "final", doc },
  { type: "answer", content: "Mesure", canvas: { aid, version: 1 } },
  { type: "final" }, { type: "done" },
];

async function test(scope) {
  await scope.locator("button").click();
  assert.equal(await scope.locator("output").textContent(), "5:function");
}

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined });
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "bird-zip-"));
  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
    page.setDefaultTimeout(15000);
    const external = [];
    await page.route(/^https?:/, route => {
      const address = route.request().url();
      if (new URL(address).origin === new URL(url).origin) return route.continue();
      external.push(address);
      return route.abort();
    });
    await page.route("**/api/chat", route => route.fulfill({
      contentType: "text/event-stream", body: events.map(e => "data: " + JSON.stringify(e) + "\n\n").join(""),
    }));
    await page.addInitScript(() => {
      if (top === self && location.protocol === "http:") localStorage.setItem("bird.prefs", JSON.stringify({ welcomed: true, lang: "fr" }));
    });
    await page.goto(url);
    await page.locator("#starters .starter").first().waitFor();
    await page.fill("#composer-input", "Crée un site avec Three.js");
    await page.keyboard.press("Control+Enter");
    const frame = await page.locator("#canvas .cv-frame:not(.cv-loading):only-of-type").elementHandle().then(el => el.contentFrame());
    await frame.waitForFunction(() => window.THREE && document.querySelector("button")?.onclick);
    await test(frame);
    const [download] = await Promise.all([
      page.waitForEvent("download"), page.locator('[data-act^="cv-zip-"]').first().click(),
    ]);
    execFileSync("unzip", ["-q", await download.path(), "-d", dir]);
    assert.equal(fs.readFileSync(path.join(dir, "bird-three/source/index.html"), "utf8"), text);
    assert.match(fs.readFileSync(path.join(dir, "bird-three/LICENSE"), "utf8"), /MIT License/);
    await page.context().setOffline(true);
    for (const name of ["index.html", "bird-three/three.min.js"]) {
      await page.route("https://zip.test/" + name, route => route.fulfill({ path: path.join(dir, name) }));
    }
    await page.goto("https://zip.test/index.html");
    await test(page);
    assert.deepEqual(external, []);
    console.log("OK preview and extracted ZIP run offline, sources and licence preserved");
  } finally {
    await browser.close();
    fs.rmSync(dir, { recursive: true, force: true });
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
