// Bird, global film: rebuilds everything from scratch. Adapted from docs/marketing/bird-film/render.js.
//
//   node render.js                       capture (demo server started here) + compose the 3 formats + soundtrack + MP4s
//   node render.js capture [scene ...]   only (re)film scenes
//   node render.js compose [fmt ...]     only compose (16x9 4x5 9x16) from the existing captures, then encode
//   node render.js stills 3.2,12.5 [fmt] a few PNG stills of the composed film, for checking
//   node render.js audio [fmt ...]       only rebuild the soundtrack and re-mux it onto the composed videos
//   node render.js review [fmt ...]      1 frame a second of each output, for looking at
//
// Env: GLOBAL_WORK (working folder, default $TMPDIR/bird-global: captures, frames, soundtrack; never the repository),
//      PYTHON (runs the demo server, default: the repo's .venv/bin/python),
//      AUDIO_PY (a Python with numpy for audio.py, default: python3),
//      BIRD_URL (use an already running demo server instead of starting one; start it with BIRD_DEMO_DELAY=4 and
//      BIRD_RATE_LIMIT=0).
// Needs: Playwright (chromium, preinstalled), ffmpeg.
const { chromium } = require("playwright");
const { spawn, execFileSync } = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");
const http = require("http");

const HERE = __dirname;
const REPO = path.resolve(HERE, "..", "..", "..");
const WORK = process.env.GLOBAL_WORK || path.join(os.tmpdir(), "bird-global");
const OUT = HERE; // the masters sit next to the sources
const PY = process.env.PYTHON || path.join(REPO, ".venv", "bin", "python");
const AUDIO_PY = process.env.AUDIO_PY || "python3";
const FPS = 30;
const PORT = 9391;
const SIZES = { "16x9": [1920, 1080], "4x5": [1080, 1350], "9x16": [1080, 1920] };
const EDIT = require("./edit.js");

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const up = (url) =>
  new Promise((res) => http.get(url, (r) => { r.resume(); res(r.statusCode === 200); }).on("error", () => res(false)));

async function capture(scenes) {
  let server = null;
  let url = process.env.BIRD_URL;
  if (!url) {
    url = `http://127.0.0.1:${PORT}/`;
    // the demo backend, its scripted pauses x4: the capture runs about 4x slower than real time (see capture.js)
    server = spawn(PY, [path.join(REPO, "scripts", "serve.py"), "--demo", "--port", String(PORT)], {
      cwd: REPO,
      env: { ...process.env, BIRD_DEMO_DELAY: "4", BIRD_RATE_LIMIT: "0" },
      stdio: "ignore",
    });
    for (let i = 0; i < 60 && !(await up(url)); i++) await sleep(500);
  }
  try {
    execFileSync(process.execPath, [path.join(HERE, "capture.js"), ...scenes], {
      stdio: "inherit",
      env: { ...process.env, BIRD_URL: url, GLOBAL_WORK: WORK },
    });
  } finally {
    if (server) server.kill();
  }
}

function metas() {
  const m = {};
  for (const s of EDIT.scenes) {
    const f = path.join(WORK, "cap", s, "meta.json");
    if (!fs.existsSync(f)) {
      if (process.argv[2] === "stills") continue; // checking a few stills: the missing scenes just stay blank
      throw new Error(`no capture for « ${s} »: run node render.js capture ${s}`);
    }
    m[s] = JSON.parse(fs.readFileSync(f, "utf8"));
  }
  return m;
}

async function openFilm(browser, fmt) {
  const [W, H] = SIZES[fmt];
  const page = await browser.newPage({ viewport: { width: W, height: H }, deviceScaleFactor: 1 });
  const META = metas();
  await page.addInitScript(([work, meta]) => {
    window.WORK = work;
    window.META = meta;
  }, ["file://" + WORK, META]);
  await page.goto("file://" + path.join(HERE, "film.html") + "?fmt=" + fmt);
  await page.evaluate(() => window.ready);
  await page.waitForTimeout(300);
  return page;
}

async function compose(fmt, browser) {
  const dir = path.join(WORK, "frames", fmt);
  fs.rmSync(dir, { recursive: true, force: true });
  fs.mkdirSync(dir, { recursive: true });
  const page = await openFilm(browser, fmt);
  const cdp = await page.context().newCDPSession(page);
  const n = await page.evaluate(() => window.FRAMES);
  const t0 = Date.now();
  for (let f = 0; f < n; f++) {
    await page.evaluate((k) => window.seek(k), f);
    const r = await cdp.send("Page.captureScreenshot", { format: "png", optimizeForSpeed: true });
    fs.writeFileSync(path.join(dir, String(f).padStart(5, "0") + ".png"), Buffer.from(r.data, "base64"));
    if (f % 300 === 0) console.log(`  ${fmt}: frame ${f}/${n} (${((Date.now() - t0) / 1000).toFixed(0)} s)`);
  }
  // the camera never enlarges a captured pixel past 1:1 (captures at 2x; film.html records the largest zoom)
  const zoom = await page.evaluate(() => window.MAXZOOM || 0);
  console.log(`  ${fmt}: largest zoom ${zoom.toFixed(3)} output px per captured px`);
  if (zoom > 1.0001) throw new Error(`${fmt}: the camera upscales the capture (${zoom.toFixed(3)} > 1)`);
  await page.close();
  // H.264 High at level 4.1 (LinkedIn, Safari and phone decoders), yuv420p, BT.709 matrix and tags, capped well
  // under LinkedIn's limits and under 25 MB for the whole film
  const silent = path.join(WORK, `silent-${fmt}.mp4`);
  execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-framerate", String(FPS), "-i", path.join(dir, "%05d.png"),
    "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
    "-c:v", "libx264", "-preset", "slow", "-crf", "19", "-maxrate", "2.8M", "-bufsize", "5.6M",
    "-profile:v", "high", "-level:v", "4.1", "-tune", "animation",
    "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
    "-movflags", "+faststart", silent]);
  fs.rmSync(dir, { recursive: true, force: true });
  console.log(`  ${fmt}: ${n} frames composed and encoded in ${((Date.now() - t0) / 1000).toFixed(0)} s`);
}

function soundtrack() {
  const cues = path.join(WORK, "audio-cues.json");
  fs.writeFileSync(cues, JSON.stringify(EDIT.audio));
  const wav = path.join(WORK, "soundtrack.wav");
  execFileSync(AUDIO_PY, ["-I", path.join(HERE, "audio.py"), cues, wav], { stdio: "inherit" });
  return wav;
}

function mux(fmt, wav) {
  const out = path.join(OUT, `bird-global-${fmt}.mp4`);
  execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-i", path.join(WORK, `silent-${fmt}.mp4`), "-i", wav,
    "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
    "-shortest", "-movflags", "+faststart", out]);
  const mb = fs.statSync(out).size / 1e6;
  console.log(`  ${path.relative(REPO, out)}: ${mb.toFixed(1)} MB`);
  if (mb >= 25) throw new Error(`${out} is ${mb.toFixed(1)} MB (limit 25 MB)`);
}

function review(fmts) {
  for (const fmt of fmts) {
    const dir = path.join(WORK, "review", fmt);
    fs.rmSync(dir, { recursive: true, force: true });
    fs.mkdirSync(dir, { recursive: true });
    execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-i", path.join(OUT, `bird-global-${fmt}.mp4`),
      "-vf", "fps=1", path.join(dir, "%02d.png")]);
    console.log("  review frames:", dir);
  }
}

async function stills(times, fmts) {
  const browser = await chromium.launch();
  for (const fmt of fmts) {
    const page = await openFilm(browser, fmt);
    const dir = path.join(WORK, "stills");
    fs.mkdirSync(dir, { recursive: true });
    for (const t of times) {
      await page.evaluate((k) => window.seek(k), Math.round(t * FPS));
      const f = path.join(dir, `${fmt}-${t.toFixed(2)}.png`);
      await page.screenshot({ path: f });
      console.log(f);
    }
    await page.close();
  }
  await browser.close();
}

(async () => {
  const [cmd, ...rest] = process.argv.slice(2);
  const fmts = (x) => (x.length ? x : Object.keys(SIZES));
  if (cmd === "capture") return capture(rest);
  if (cmd === "stills") return stills(rest[0].split(",").map(Number), fmts(rest.slice(1)));
  if (cmd === "review") return review(fmts(rest));
  if (cmd === "audio") {
    const wav = soundtrack();
    for (const f of fmts(rest)) mux(f, wav);
    return;
  }
  if (!cmd || cmd === "all") await capture([]);
  if (!cmd || cmd === "all" || cmd === "compose") {
    const list = cmd === "compose" ? fmts(rest) : fmts([]);
    const browser = await chromium.launch();
    await Promise.all(list.map((f) => compose(f, browser)));
    await browser.close();
    const wav = soundtrack();
    for (const f of list) mux(f, wav);
    review(list);
  }
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
