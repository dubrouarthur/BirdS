// Bird film: rebuilds everything from scratch.
//
//   node render.js                 capture (demo server started here) + compose the 3 formats + soundtrack + MP4s
//   node render.js capture [scene ...]   only (re)film scenes
//   node render.js compose [fmt ...]     only compose (16x9 4x5 9x16) from the existing captures, then encode
//   node render.js stills 3.2,12.5 [fmt] a few PNG stills of the composed film, for checking
//   node render.js audio                 only rebuild the soundtrack and re-mux it onto the composed videos
//   node render.js review               1 frame a second of each output, for looking at
//
// Env: FILM_WORK (working folder, default $TMPDIR/bird-film), PYTHON (default: repo .venv/bin/python),
//      BIRD_URL (use an already running demo server instead of starting one; start it with BIRD_DEMO_DELAY=4).
// Needs: Playwright (chromium), ffmpeg, Python with numpy (for the soundtrack).
const { chromium } = require("playwright");
const { spawn, execFileSync } = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");
const http = require("http");

const HERE = __dirname;
const REPO = path.resolve(HERE, "..", "..", "..");
const WORK = process.env.FILM_WORK || path.join(os.tmpdir(), "bird-film");
const OUT = HERE; // the masters sit next to the sources (out/ is git-ignored repo-wide)
const PY = process.env.PYTHON || path.join(REPO, ".venv", "bin", "python");
const FPS = 30;
const PORT = 9381;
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
    // the demo backend, its scripted pauses x4: the capture runs about 4x slower than the film (see capture.js)
    server = spawn(PY, [path.join(REPO, "scripts", "serve.py"), "--demo", "--port", String(PORT)], {
      cwd: REPO,
      env: { ...process.env, BIRD_DEMO_DELAY: "4" },
      stdio: "ignore",
    });
    for (let i = 0; i < 60 && !(await up(url)); i++) await sleep(500);
  }
  try {
    execFileSync(process.execPath, [path.join(HERE, "capture.js"), ...scenes], {
      stdio: "inherit",
      env: { ...process.env, BIRD_URL: url, FILM_WORK: WORK },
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
  await page.close();
  // the silent picture: H.264 High at level 4.1 (what LinkedIn, Safari and phone decoders all take; without it x264
  // picks 5.0 for its reference frames), yuv420p, BT.709 matrix and tags (untagged HD is read as BT.709: the sRGB
  // frames are converted with that matrix so cobalt and azure stay true), capped well under LinkedIn's limits
  const silent = path.join(WORK, `silent-${fmt}.mp4`);
  execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-framerate", String(FPS), "-i", path.join(dir, "%05d.png"),
    "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
    "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-maxrate", "6M", "-bufsize", "12M",
    "-profile:v", "high", "-level:v", "4.1", "-tune", "animation",
    "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
    "-movflags", "+faststart", silent]);
  console.log(`  ${fmt}: ${n} frames composed and encoded in ${((Date.now() - t0) / 1000).toFixed(0)} s`);
}

function soundtrack() {
  const cues = path.join(WORK, "audio-cues.json");
  fs.writeFileSync(cues, JSON.stringify(EDIT.audio));
  const wav = path.join(WORK, "soundtrack.wav");
  // the repo's soundtrack tool (docs/marketing/video2/audio.py): the licensed track cut on its beat grid, -14 LUFS
  execFileSync(PY, [path.join(HERE, "..", "video2", "audio.py"), cues, wav], { stdio: "inherit" });
  return wav;
}

function mux(fmt, wav) {
  fs.mkdirSync(OUT, { recursive: true });
  const out = path.join(OUT, `bird-film-${fmt}.mp4`);
  execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-i", path.join(WORK, `silent-${fmt}.mp4`), "-i", wav,
    "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
    "-shortest", "-movflags", "+faststart", out]);
  const mb = fs.statSync(out).size / 1e6;
  console.log(`  ${path.relative(REPO, out)}: ${mb.toFixed(1)} MB`);
}

function review(fmts) {
  for (const fmt of fmts) {
    const dir = path.join(WORK, "review", fmt);
    fs.rmSync(dir, { recursive: true, force: true });
    fs.mkdirSync(dir, { recursive: true });
    execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-i", path.join(OUT, `bird-film-${fmt}.mp4`),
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
