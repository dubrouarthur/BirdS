// Renders film.html frame by frame (Chromium, deterministic seek) and encodes it with ffmpeg.
//   node press/film/src/render.js [--lang fr|en] [--fps 30] [--out file.mp4] [--audio file.wav]
//   node press/film/src/render.js --stills 3,12.5,40 --dir /tmp/stills     (PNG stills only, to look at)
const { chromium } = require("playwright");
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");

const arg = (k, d) => { const i = process.argv.indexOf("--" + k); return i > 0 ? process.argv[i + 1] : d; };
const lang = arg("lang", "fr"), fps = +arg("fps", 30), W = 1080, H = 1350;
const url = "file://" + path.join(__dirname, "film.html") + "?lang=" + lang;
const WORKERS = +arg("workers", 4);

async function open(browser) {
  const page = await browser.newPage({ viewport: { width: W, height: H }, deviceScaleFactor: 1 });
  page.on("pageerror", e => { console.error("page error:", e.message); process.exitCode = 1; });
  await page.goto(url);
  await page.evaluate(() => window.ready);
  return page;
}

(async () => {
  const browser = await chromium.launch();
  const stills = arg("stills");
  if (stills) {
    const dir = arg("dir", "."); fs.mkdirSync(dir, { recursive: true });
    const page = await open(browser);
    for (const t of stills.split(",")) {
      await page.evaluate(t => window.seek(t), +t);
      await page.screenshot({ path: path.join(dir, `${lang}-${(+t).toFixed(2).padStart(5, "0")}.png`), clip: { x: 0, y: 0, width: W, height: H } });
    }
    await browser.close(); return;
  }
  const out = arg("out", path.join(__dirname, "..", `bird-petit-par-conviction-${lang}.mp4`));
  const audio = arg("audio");
  const tmp = fs.mkdtempSync(path.join(require("os").tmpdir(), "birdfilm-"));
  const pages = await Promise.all([...Array(WORKERS)].map(() => open(browser)));
  const dur = await pages[0].evaluate(() => window.DUR), total = Math.round(dur * fps);
  let next = 0, done = 0;
  await Promise.all(pages.map(async page => {
    for (;;) {
      const i = next++; if (i >= total) return;
      await page.evaluate(t => window.seek(t), i / fps);
      await page.screenshot({ path: path.join(tmp, `f${String(i).padStart(5, "0")}.jpg`), type: "jpeg", quality: 96, clip: { x: 0, y: 0, width: W, height: H } });
      if (++done % 300 === 0) console.log(`${done}/${total}`);
    }
  }));
  await browser.close();
  const args = ["-y", "-loglevel", "error", "-framerate", String(fps), "-i", path.join(tmp, "f%05d.jpg")];
  if (audio) args.push("-i", audio);
  args.push("-c:v", "libx264", "-preset", "slow", "-crf", arg("crf", "19"), "-pix_fmt", "yuv420p", "-profile:v", "high", "-movflags", "+faststart");
  if (audio) args.push("-c:a", "aac", "-b:a", "160k", "-shortest");
  args.push(out);
  await new Promise((res, rej) => spawn("ffmpeg", args, { stdio: "inherit" }).on("exit", c => c ? rej(new Error("ffmpeg " + c)) : res()));
  fs.rmSync(tmp, { recursive: true, force: true });
  console.log("wrote", out);
})();
