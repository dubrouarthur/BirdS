// Renders promo.html frame by frame (Playwright screenshots, 30 fps) over the recording made by capture.js, adds
// the generated soundtrack (audio.py) and encodes the LinkedIn masters (H.264 High, yuv420p, AAC 48 kHz).
// The same pipeline as docs/marketing/brief/render.js (the « Brief du matin » film), without the site loop.
//
//   node docs/marketing/deck/render.js [4x5|9x16|16x9 ...]        -> the masters, here (bird-deck-<f>.mp4)
//   node docs/marketing/deck/render.js stills 4x5 1.2,8,20         -> a few PNG stills in WORK (for checking)
//
// Inputs: WORK/capture/phone.mp4 + phone.json (4:5 and 9:16), desktop.mp4 + desktop.json (16:9), from capture.js
// (OUT=WORK/capture). WORK defaults to a temporary folder outside the repository; frames never land in it.
// AUDIO_PY: a Python with numpy (default: python3).
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");
const os = require("os");
const { execFileSync } = require("child_process");

const HERE = __dirname;
const WORK = process.env.WORK || path.join(os.tmpdir(), "bird-deck-video");
const FPS = 30;
const PY = process.env.AUDIO_PY || "python3";
const SIZES = { "4x5": [1080, 1350], "9x16": [1080, 1920], "16x9": [1920, 1080] };
const SOURCE = { "4x5": "phone", "9x16": "phone", "16x9": "desktop" };

/** The recording's frames as JPEG files (1-based, 30 fps), extracted once per source. */
function clipFrames(src) {
  const dir = path.join(WORK, `clip-${src}`);
  const mp4 = path.join(WORK, "capture", `${src}.mp4`);
  const stamp = path.join(dir, ".from");
  const want = String(fs.statSync(mp4).mtimeMs);
  if (!fs.existsSync(stamp) || fs.readFileSync(stamp, "utf8") !== want) {
    fs.rmSync(dir, { recursive: true, force: true });
    fs.mkdirSync(dir, { recursive: true });
    execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-i", mp4, "-vf", `fps=${FPS}`, "-q:v", "1", path.join(dir, "%05d.jpg")]);
    fs.writeFileSync(stamp, want);
  }
  return { dir, n: fs.readdirSync(dir).filter((f) => f.endsWith(".jpg")).length };
}

async function open(browser, f) {
  const [w, h] = SIZES[f];
  const src = SOURCE[f];
  const clip = clipFrames(src);
  const marks = fs.readFileSync(path.join(WORK, "capture", `${src}.json`), "utf8");
  const page = await browser.newPage({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
  const q = new URLSearchParams({ f, clip: "file://" + clip.dir, frames: String(clip.n), marks });
  await page.goto("file://" + path.join(HERE, "promo.html") + "?" + q.toString());
  await page.evaluate(() => document.fonts.ready);
  return page;
}

async function frameAt(page, t) {
  const n = await page.evaluate((t) => window.setTime(t), t);
  await page.evaluate((n) => window.showFrame(n), n);
}

async function render(browser, f) {
  const page = await open(browser, f);
  const duration = await page.evaluate(() => window.DURATION);
  const cues = await page.evaluate(() => window.AUDIO);
  const dir = path.join(WORK, `frames-${f}`);
  fs.rmSync(dir, { recursive: true, force: true });
  fs.mkdirSync(dir, { recursive: true });
  const total = Math.round(duration * FPS);
  for (let i = 0; i < total; i++) {
    await frameAt(page, i / FPS);
    await page.screenshot({ path: path.join(dir, `${String(i).padStart(5, "0")}.png`) });
    if (i % 150 === 0) console.log(`${f}: ${i}/${total}`);
  }
  await page.close();
  const cueFile = path.join(WORK, `cues-${f}.json`);
  const wav = path.join(WORK, `soundtrack-${f}.wav`);
  fs.writeFileSync(cueFile, JSON.stringify(cues));
  execFileSync(PY, ["-I", path.join(HERE, "audio.py"), cueFile, wav], { stdio: "inherit" });
  const out = path.join(HERE, `bird-deck-${f}.mp4`);
  execFileSync(
    "ffmpeg",
    ["-y", "-loglevel", "error", "-framerate", String(FPS), "-i", path.join(dir, "%05d.png"), "-i", wav,
      "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "slow", "-crf", f === "16x9" ? "20" : "19",
      "-profile:v", "high", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-shortest",
      "-movflags", "+faststart", out], // prettier-ignore
    { stdio: "inherit" },
  );
  fs.rmSync(dir, { recursive: true, force: true });
  console.log(out, `${duration.toFixed(1)} s`, `${(fs.statSync(out).size / 1e6).toFixed(1)} MB`);
}

(async () => {
  fs.mkdirSync(WORK, { recursive: true });
  const args = process.argv.slice(2);
  const browser = await chromium.launch();
  if (args[0] === "stills") {
    const f = args[1] || "4x5";
    const page = await open(browser, f);
    for (const t of (args[2] || "1.5,6,12,20").split(",").map(Number)) {
      await frameAt(page, t);
      const file = path.join(WORK, `still-${f}-${t}.png`);
      await page.screenshot({ path: file });
      console.log(file);
    }
  } else {
    for (const f of args.length ? args : Object.keys(SIZES)) await render(browser, f);
  }
  await browser.close();
})();
