// Renders promo.html frame by frame (Playwright screenshots, 30 fps) over the recording made by capture.js, adds
// the generated soundtrack (audio.py) and encodes the LinkedIn masters (H.264 High, yuv420p, AAC 48 kHz).
//
//   node docs/marketing/brief/render.js [4x5|9x16|16x9 ...]       -> the masters, here (bird-brief-<f>.mp4)
//   node docs/marketing/brief/render.js stills 4x5 1.2,8,20        -> a few PNG stills in WORK (for checking)
//   node docs/marketing/brief/render.js site                       -> the site loop (site/assets/video): MP4, WebM, poster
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
const WORK = process.env.WORK || path.join(os.tmpdir(), "bird-brief-video");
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
  const out = path.join(HERE, `bird-brief-${f}.mp4`);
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

/** The site's loop (site/assets/video): the phone recording from just before the tap to the headlines, 480 px wide,
 * no sound, a short fade from and to the page's canvas so the loop has no jump; H.264 (MP4) and VP9 (WebM), and
 * the poster (the card's greeting) as WebP. Kept small: the page loads it only when it nears the screen. */
function siteLoop() {
  const marks = JSON.parse(fs.readFileSync(path.join(WORK, "capture", "phone.json"), "utf8")).marks;
  const mp4 = path.join(WORK, "capture", "phone.mp4");
  const dir = path.join(HERE, "..", "..", "..", "site", "assets", "video");
  fs.mkdirSync(dir, { recursive: true });
  const t0 = Math.max(0, marks.tap - 1.2);
  const t1 = marks.day + 0.2; // the headlines read, before the day
  const d = t1 - t0;
  const vf = `scale=480:-2:flags=lanczos,fade=t=in:st=0:d=0.35:color=0xFAFAFC,fade=t=out:st=${(d - 0.45).toFixed(2)}:d=0.45:color=0xFAFAFC,fps=30`;
  const common = ["-y", "-loglevel", "error", "-ss", t0.toFixed(2), "-t", d.toFixed(2), "-i", mp4, "-an", "-vf", vf];
  execFileSync("ffmpeg", [...common, "-c:v", "libx264", "-preset", "veryslow", "-crf", "30", "-profile:v", "high",
    "-pix_fmt", "yuv420p", "-movflags", "+faststart", path.join(dir, "brief.mp4")]); // prettier-ignore
  execFileSync("ffmpeg", [...common, "-c:v", "libvpx-vp9", "-b:v", "0", "-crf", "42", "-row-mt", "1", "-deadline", "good",
    "-cpu-used", "1", "-pix_fmt", "yuv420p", path.join(dir, "brief.webm")]); // prettier-ignore
  execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-ss", (marks.done + 0.9).toFixed(2), "-i", mp4, "-frames:v", "1",
    "-vf", "scale=480:-2:flags=lanczos", "-c:v", "libwebp", "-quality", "82", path.join(dir, "brief-poster.webp")]); // prettier-ignore
  for (const f of ["brief.mp4", "brief.webm", "brief-poster.webp"])
    console.log(path.join(dir, f), `${(fs.statSync(path.join(dir, f)).size / 1e3).toFixed(0)} kB`);
  console.log(`loop: ${d.toFixed(1)} s`);
}

(async () => {
  fs.mkdirSync(WORK, { recursive: true });
  const args = process.argv.slice(2);
  if (args[0] === "site") return siteLoop();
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
