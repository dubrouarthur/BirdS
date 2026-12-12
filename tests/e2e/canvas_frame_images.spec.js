// The preview frame and pictures: it has no network (img-src data: blob:), so every picture a page names that cannot
// load there — an online src, a srcset, a <picture> source, a protocol-relative URL, a file the page does not carry —
// becomes a placeholder that says why, in the page's language, never a broken icon; a page's own data: picture is
// left alone. Nothing leaves the browser (CSP).
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9252 &
//   BIRD_URL=http://127.0.0.1:9252/ SHOTS=/tmp/shots node tests/e2e/canvas_frame_images.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9252/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
const DOT =
  "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==";

function check(cond, what) {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
}

const page = (
  lang,
) => `<!doctype html><html lang="${lang}"><head><meta name="viewport"
content="width=device-width,initial-scale=1"><style>img{width:300px;max-width:100%}</style></head><body>
<img id="abs" alt="A" src="https://example.com/a.jpg">
<img id="rel" alt="B" src="images/photo.jpg">
<img id="set" alt="C" src="https://example.com/c.jpg" srcset="https://example.com/c2.jpg 2x">
<picture><source srcset="https://example.com/d.webp" type="image/webp"><img id="pic" alt="D" src="https://example.com/d.jpg"></picture>
<img id="proto" alt="E" src="//cdn.example.com/e.jpg">
<img id="only" alt="F" srcset="https://example.com/f.jpg 1x">
<img id="own" alt="G" src="${DOT}">
</body></html>`;

async function run(lang, width, scheme) {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({
    viewport: { width, height: 800 },
    colorScheme: scheme,
  });
  const p = await ctx.newPage();
  const answered = [];
  p.on("response", (r) => {
    if (!r.url().startsWith(URL) && !/^(data|blob|about):/.test(r.url()))
      answered.push(r.url());
  });
  await p.goto(URL + "canvas/frame");
  await p.waitForTimeout(300);
  await p.evaluate(
    (h) => window.postMessage({ bird: "render", html: h }, "*"),
    page(lang),
  );
  await p.waitForFunction(
    () =>
      document.images.length === 7 &&
      [...document.images].every((i) => i.complete),
    null,
    {
      timeout: 5000,
    },
  );
  await p.waitForTimeout(300);
  check(await p.evaluate(() => document.compatMode === "CSS1Compat"), "standards mode, like the export");
  const imgs = await p.evaluate(() =>
    [...document.images].map((i) => ({
      id: i.id,
      ok: i.naturalWidth > 0,
      ph: i.dataset.birdPh === "1",
      text: decodeURIComponent(i.src).replace(
        /^.*<text[^>]*>([^<]*)<.*$/s,
        "$1",
      ),
      alt: i.alt,
      srcset: i.hasAttribute("srcset"),
    })),
  );
  const tag = `${lang} ${width}px ${scheme}`;
  for (const i of imgs)
    check(i.ok, `${tag}: ${i.id} shows a picture, not a broken icon`);
  for (const i of imgs.filter((x) => x.id !== "own")) {
    check(
      i.ph && !i.srcset && i.alt,
      `${tag}: ${i.id} is a placeholder that keeps its alt`,
    );
  }
  check(
    !imgs.find((x) => x.id === "own").ph,
    `${tag}: the page's own data: picture is left alone`,
  );
  const online =
    lang === "en"
      ? "External image blocked in this preview"
      : "Image externe bloquée dans cet aperçu";
  const absent =
    lang === "en" ? "Picture not in the preview" : "Image absente de l’aperçu";
  check(
    imgs.find((x) => x.id === "abs").text === online,
    `${tag}: an online picture says so (${online})`,
  );
  check(
    imgs.find((x) => x.id === "rel").text === absent,
    `${tag}: a missing file says so (${absent})`,
  );
  const over = await p.evaluate(
    () =>
      document.documentElement.scrollWidth -
      document.documentElement.clientWidth,
  );
  check(over <= 1, `${tag}: no horizontal scroll`);
  check(answered.length === 0, `${tag}: nothing loaded from a third party`);
  await p.screenshot({
    path: path.join(SHOTS, `frame-images-${lang}-${width}-${scheme}.png`),
    fullPage: true,
  });
  await browser.close();
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  await run("fr", 1280, "light");
  await run("en", 1280, "dark");
  await run("fr", 360, "dark");
  console.log("canvas frame images e2e: all good");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
