// The model selector says what each model can do (docs/MODELS.md): « Voit les images · Réflexion approfondie · Outils ·
// Contexte 256 k » under Bird 35B, the 4B's own line under it; a model chosen; the attach button refuses images
// plainly for a model that reads none; Mode Réflexion hidden for a model that cannot reason. Light and dark, 360 px
// and desktop, FR and EN. Enable manual selection and Bird 35B on the real server's /api/health. For the local
// demo without a registry, supply the two model entries. No model is called.
//   BIRD_BASE_URL=http://127.0.0.1:9/v1 BIRD_MODEL_35B_BASE_URL=http://127.0.0.1:9/v1 BIRD_MODEL_35B_CONTEXT=262144 \
//     .venv/bin/python scripts/serve.py --from-env --port 9081 &
//   BIRD_URL=http://127.0.0.1:9081/ SHOTS=/tmp/shots node tests/e2e/model_capabilities.spec.js
const { chromium } = require("playwright");
const fs = require("fs");
const os = require("os");
const path = require("path");

const root = new URL(process.env.BIRD_URL || "http://127.0.0.1:9081/");
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
const check = (cond, what) => {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
};
// a 600 x 400 PNG (above the image limits' minimum): one red pixel row repeated, written once
const PNG = path.join(os.tmpdir(), "bird-caps-photo.png");

function png() {
  const zlib = require("zlib");
  const w = 600, h = 400;
  const raw = Buffer.alloc((w * 3 + 1) * h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) raw.set([200, 60 + (x % 120), 40], y * (w * 3 + 1) + 1 + x * 3);
  const chunk = (type, data) => {
    const len = Buffer.alloc(4); len.writeUInt32BE(data.length);
    const td = Buffer.concat([Buffer.from(type), data]);
    const crc = Buffer.alloc(4); crc.writeUInt32BE(zlib.crc32 ? zlib.crc32(td) >>> 0 : 0);
    return Buffer.concat([len, td, crc]);
  };
  const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(w, 0); ihdr.writeUInt32BE(h, 4); ihdr[8] = 8; ihdr[9] = 2;
  fs.writeFileSync(PNG, Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk("IHDR", ihdr),
    chunk("IDAT", zlib.deflateSync(raw)), chunk("IEND", Buffer.alloc(0))]));
}

async function patchHealth(page, edit) {
  await page.route("**/*", route => new URL(route.request().url()).origin === root.origin
    ? route.continue() : route.abort());
  await page.route("**/api/health*", async (route) => {
    const res = await route.fetch();
    const body = await res.json();
    body.model_choice = true;
    body.models_off = false;
    body.model_state = "ready";
    if (!body.models?.length) {
      body.modes = { server: true };
      body.images_modes = { server: true };
      body.default_mode = "server";
      body.models = [
        { id: "bird-s-4b", label: "Bird S 4B", default: true, available: true, capabilities: { images: "read", context_tokens: 8192 } },
        { id: "bird-35b", label: "Bird 35B", capabilities: { images: "native", context_tokens: 262144, effort: true } },
      ];
    }
    // Both the image and the text-only scenarios start with a usable 4B, even on a paused local server.
    const small = body.models.find(m => m.id === "bird-s-4b");
    if (small) Object.assign(small, { available: true, reason: null, reason_text: null });
    edit(body);
    await route.fulfill({ response: res, json: body });
  });
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  png();
  const browser = await chromium.launch();
  for (const [vw, vh, tag] of [[360, 780, "phone"], [1280, 820, "desktop"]]) {
    for (const colorScheme of ["light", "dark"]) {
      for (const lang of ["fr", "en"]) {
        if (lang === "en" && colorScheme === "dark") continue; // EN once per size is enough to read the words
        const page = await browser.newPage({ viewport: { width: vw, height: vh }, colorScheme, deviceScaleFactor: 2 });
        await page.addInitScript((lg) => localStorage.setItem("bird.prefs", JSON.stringify({ lang: lg, welcomed: true, mode: "server" })), lang);
        await patchHealth(page, (b) => {
          const big = (b.models || []).find((m) => m.id === "bird-35b");
          if (big) Object.assign(big, { available: true, reason: null, reason_text: null });
        });
        await page.goto(root.href);
        const pill = page.locator("#md-button");
        await pill.waitFor({ state: "visible", timeout: 15000 });
        const name = `${tag}-${colorScheme}-${lang}`;
        await pill.click();
        const menu = page.locator("#model-menu");
        await menu.waitFor({ state: "visible" });
        await menu.locator('[data-act="details"]').click();
        const caps35 = await page.locator("#md-caps-bird-35b").innerText();
        const caps4 = await page.locator("#md-caps-bird-s-4b").innerText();
        if (lang === "fr") {
          check(/Voit les images/.test(caps35) && /Réflexion approfondie/.test(caps35) && /Contexte 256 k/.test(caps35),
            `${name}: Bird 35B says what it can do (${caps35.replace(/\s+/g, " ")})`);
          check(/Lit les images/.test(caps4) && /Contexte 8 k/.test(caps4), `${name}: Bird S 4B too`);
        } else {
          check(/Sees images/.test(caps35) && /Deep reasoning/.test(caps35) && /256k context/.test(caps35), `${name}: EN hints`);
        }
        const described = await menu.locator('[data-model="bird-35b"]').getAttribute("aria-describedby");
        check(/md-caps-bird-35b/.test(described || ""), `${name}: the hints are read with the row (aria-describedby)`);
        // nothing overflows the menu at 360 px
        const box = await menu.boundingBox();
        check(box && box.x >= 0 && box.x + box.width <= vw + 0.5, `${name}: the menu fits the screen`);
        await page.screenshot({ path: path.join(SHOTS, `model-caps-menu-${name}.png`) });
        await menu.locator('[data-model="bird-35b"]').click();
        await page.waitForFunction(() => document.getElementById("md-button")?.dataset.model === "bird-35b");
        check(true, `${name}: Bird 35B chosen`);
        check((await page.locator("#rf-button").getAttribute("hidden")) === null, `${name}: Mode Réflexion offered (the model reasons)`);
        await page.locator("#file-input").setInputFiles(PNG);
        await page.waitForTimeout(800);
        const errors = await page.locator(".toast-error").allTextContents();
        check(!errors.length, `${name}: an image is accepted for Bird 35B${errors.join(" ")}`);
        await page.screenshot({ path: path.join(SHOTS, `model-caps-chosen-${name}.png`) });
        await page.close();
      }
    }
  }
  // a model that reads no images and cannot reason (an older or a text-only model): said plainly, pill hidden
  for (const colorScheme of ["light", "dark"]) {
    const page = await browser.newPage({ viewport: { width: 360, height: 780 }, colorScheme, deviceScaleFactor: 2 });
    await page.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true, mode: "server" })));
    await patchHealth(page, (b) => {
      for (const m of b.models || []) {
        if (m.id === "bird-s-4b") Object.assign(m.capabilities, { images: null, thinking: false });
      }
    });
    await page.goto(root.href);
    await page.locator("#md-button").waitFor({ state: "visible", timeout: 15000 });
    check((await page.locator("#rf-button").getAttribute("hidden")) !== null, `${colorScheme}: no Mode Réflexion for a model that cannot reason`);
    await page.locator("#file-input").setInputFiles(PNG);
    const t = page.locator(".toast-error");
    await t.waitFor({ state: "visible", timeout: 5000 });
    const text = await t.innerText();
    check(/ne lit pas les images/.test(text), `${colorScheme}: the image is refused plainly (« ${text.trim()} »)`);
    check((await t.getAttribute("role")) === "alert", `${colorScheme}: announced (role=alert)`);
    await page.waitForTimeout(450); // the toast's entrance
    await page.screenshot({ path: path.join(SHOTS, `model-caps-noimages-${colorScheme}.png`) });
    await page.close();
  }
  await browser.close();
  console.log("model capabilities: all checks passed");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
