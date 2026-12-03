// Bird responsable (LinkedIn campaign): rebuilds the five films from scratch. Adapted from docs/marketing/global/render.js.
//
//   node render.js                                 capture (demo servers started here) + every film, every format
//   node render.js capture [scene ...]             only (re)film scenes (FILM_LANG=en for the English captures)
//   node render.js compose <film|all> [fmt ...]    compose from the existing captures, encode, sound, mux, review
//   node render.js stills <film> 3.2,12.5 [fmt]    a few PNG stills of the composed film, for checking
//   node render.js audio <film|all>                only rebuild the soundtrack and re-mux it
//   node render.js review <film|all> [fmt ...]     1 frame a second of each output, for looking at
//   node render.js covers                          the cover of each film (its first frame, 4:5), next to the masters
//   node render.js srt                             the subtitles of each film, French and English (.srt)
//   node render.js carousel                        the 7-card carousel (1080 x 1350 PNGs and a PDF)
//
// Films: manifeste, oiseau, mesurer, energie, quotidien (edit.js). Formats: 16x9 4x5 9x16.
// Env: RESP_WORK (working folder, default $TMPDIR/bird-responsable: captures, frames, soundtracks; never the
//      repository), FILM_LANG (fr, default, or en: the captures and the words of the films),
//      PYTHON (runs the demo server, default: the repo's .venv/bin/python),
//      AUDIO_PY (a Python with numpy for audio.py, default: python3),
//      BIRD_URL / BIRD_URL_SLOW (use already running demo servers, started with BIRD_DEMO_DELAY=4 and 16 and
//      BIRD_RATE_LIMIT=0; never --demo-energy).
// Needs: Playwright (chromium, preinstalled), ffmpeg.
const { chromium } = require("playwright");
const { spawn, execFileSync } = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");
const http = require("http");

const HERE = __dirname;
const REPO = path.resolve(HERE, "..", "..", "..");
const WORK = process.env.RESP_WORK || path.join(os.tmpdir(), "bird-responsable");
const LANG = process.env.FILM_LANG === "en" ? "en" : "fr";
const OUT = HERE; // the masters sit next to the sources
const PY = process.env.PYTHON || path.join(REPO, ".venv", "bin", "python");
const AUDIO_PY = process.env.AUDIO_PY || "python3";
const FPS = 30;
const PORTS = [9743, 9744]; // this campaign's demo servers (BIRD_DEMO_DELAY 4 and 16)
const SIZES = { "16x9": [1920, 1080], "4x5": [1080, 1350], "9x16": [1080, 1920] };
const EDIT = require("./edit.js");
const NUM = { manifeste: 1, oiseau: 2, mesurer: 3, energie: 4, quotidien: 5 };
const name = (film, fmt, lang = LANG) => `responsable-${NUM[film]}-${film}${lang === "en" ? "-en" : ""}${fmt ? "-" + fmt : ""}`;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const up = (url) =>
  new Promise((res) => http.get(url, (r) => { r.resume(); res(r.statusCode === 200); }).on("error", () => res(false)));

async function capture(scenes) {
  const servers = [];
  let url = process.env.BIRD_URL;
  let slow = process.env.BIRD_URL_SLOW;
  if (!url) {
    // the demo backend, its scripted pauses x4 (and x16 for the Colibri scene): the capture runs slower than real time
    for (const [port, delay] of [[PORTS[0], "4"], [PORTS[1], "16"]]) {
      servers.push(spawn(PY, [path.join(REPO, "scripts", "serve.py"), "--demo", "--port", String(port)], {
        cwd: REPO,
        env: { ...process.env, BIRD_DEMO_DELAY: delay, BIRD_RATE_LIMIT: "0", PYTHONPATH: REPO },
        stdio: "ignore",
      }));
    }
    url = `http://127.0.0.1:${PORTS[0]}/`;
    slow = `http://127.0.0.1:${PORTS[1]}/`;
    for (let i = 0; i < 60 && !((await up(url)) && (await up(slow))); i++) await sleep(500);
  }
  try {
    execFileSync(process.execPath, [path.join(HERE, "capture.js"), ...scenes], {
      stdio: "inherit",
      env: { ...process.env, BIRD_URL: url, BIRD_URL_SLOW: slow || url, RESP_WORK: WORK, FILM_LANG: LANG },
    });
  } finally {
    for (const s of servers) s.kill();
  }
}

function metas(film, lenient) {
  const m = {};
  for (const s of EDIT.FILMS[film].scenes) {
    const f = path.join(WORK, `cap-${LANG}`, s, "meta.json");
    if (!fs.existsSync(f)) {
      if (lenient) continue; // checking a few stills: the missing scenes just stay blank
      throw new Error(`no capture for « ${LANG}/${s} »: run FILM_LANG=${LANG} node render.js capture ${s}`);
    }
    m[s] = JSON.parse(fs.readFileSync(f, "utf8"));
  }
  return m;
}

async function openFilm(browser, film, fmt, lenient = false) {
  const [W, H] = SIZES[fmt];
  const page = await browser.newPage({ viewport: { width: W, height: H }, deviceScaleFactor: 1 });
  const META = metas(film, lenient);
  page.on("pageerror", (e) => console.error(`  ! ${film}/${fmt}: ${e.message}`));
  await page.addInitScript(([work, meta]) => {
    window.WORK = work;
    window.META = meta;
  }, ["file://" + WORK, META]);
  await page.goto("file://" + path.join(HERE, "film.html") + `?film=${film}&fmt=${fmt}&lang=${LANG}`);
  await page.evaluate(() => window.ready);
  await page.waitForTimeout(300);
  return page;
}

async function compose(film, fmt, browser) {
  // frames already in the folder (a render cut short, RESP_RESUME=1) are kept and skipped; the folder is removed
  // once the film is encoded
  const dir = path.join(WORK, "frames", `${film}-${LANG}-${fmt}`);
  if (!process.env.RESP_RESUME) fs.rmSync(dir, { recursive: true, force: true });
  fs.mkdirSync(dir, { recursive: true });
  let page = null, cdp = null, zoom = 0;
  const open = async () => {
    if (page) {
      zoom = Math.max(zoom, await page.evaluate(() => window.MAXZOOM || 0));
      await page.close();
    }
    page = await openFilm(browser, film, fmt);
    cdp = await page.context().newCDPSession(page);
  };
  await open();
  const n = await page.evaluate(() => window.FRAMES);
  const t0 = Date.now();
  for (let f = 0; f < n; f++) {
    if (fs.existsSync(path.join(dir, String(f).padStart(5, "0") + ".png"))) continue;
    // a fresh page every 200 frames: the decoded captures otherwise pile up in the page's memory
    if (f % 200 === 0 && f > 0) await open();
    await page.evaluate((k) => window.seek(k), f);
    // on a loaded machine the compositor can miss a frame: wait a little and ask again
    let r = null;
    for (let k = 0; k < 6 && !r; k++) {
      r = await cdp.send("Page.captureScreenshot", { format: "png", optimizeForSpeed: true }).catch((e) => {
        console.warn(`  ! ${film}/${fmt} frame ${f}: ${e.message.split("\n")[0]}, retry ${k + 1}`);
        return null;
      });
      if (!r) await sleep(800);
    }
    if (!r) throw new Error(`${film}/${fmt}: frame ${f} could not be captured`);
    fs.writeFileSync(path.join(dir, String(f).padStart(5, "0") + ".png"), Buffer.from(r.data, "base64"));
    if (f % 300 === 0) console.log(`  ${film}/${fmt}: frame ${f}/${n} (${((Date.now() - t0) / 1000).toFixed(0)} s)`);
  }
  // the camera never enlarges a captured pixel past 1:1 (captures at 2x; film.html records the largest zoom)
  zoom = Math.max(zoom, await page.evaluate(() => window.MAXZOOM || 0));
  await page.close();
  console.log(`  ${film}/${fmt}: largest zoom ${zoom.toFixed(3)} output px per captured px`);
  if (zoom > 1.0001) throw new Error(`${film}/${fmt}: the camera upscales the capture (${zoom.toFixed(3)} > 1)`);
  // H.264 High at level 4.1 (LinkedIn, Safari and phone decoders), yuv420p, BT.709 matrix and tags, capped well
  // under LinkedIn's limits and under 25 MB a film
  const silent = path.join(WORK, `silent-${film}-${LANG}-${fmt}.mp4`);
  execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-framerate", String(FPS), "-i", path.join(dir, "%05d.png"),
    "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
    "-c:v", "libx264", "-preset", "slow", "-crf", "19", "-maxrate", "2.8M", "-bufsize", "5.6M",
    "-profile:v", "high", "-level:v", "4.1", "-tune", "animation",
    "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
    "-movflags", "+faststart", silent]);
  fs.rmSync(dir, { recursive: true, force: true });
  console.log(`  ${film}/${fmt}: ${n} frames composed and encoded in ${((Date.now() - t0) / 1000).toFixed(0)} s`);
}

function soundtrack(film) {
  const cues = path.join(WORK, `audio-cues-${film}.json`);
  fs.writeFileSync(cues, JSON.stringify(EDIT.audio(EDIT.FILMS[film])));
  const wav = path.join(WORK, `soundtrack-${film}.wav`);
  execFileSync(AUDIO_PY, ["-I", path.join(HERE, "audio.py"), cues, wav], { stdio: "inherit" });
  return wav;
}

function mux(film, fmt, wav) {
  const out = path.join(OUT, name(film, fmt) + ".mp4");
  execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-i", path.join(WORK, `silent-${film}-${LANG}-${fmt}.mp4`), "-i", wav,
    "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
    "-shortest", "-movflags", "+faststart", out]);
  const mb = fs.statSync(out).size / 1e6;
  console.log(`  ${path.relative(REPO, out)}: ${mb.toFixed(1)} MB`);
  if (mb >= 25) throw new Error(`${out} is ${mb.toFixed(1)} MB (limit 25 MB)`);
}

function review(film, fmts) {
  for (const fmt of fmts) {
    const dir = path.join(WORK, "review", `${film}-${LANG}-${fmt}`);
    fs.rmSync(dir, { recursive: true, force: true });
    fs.mkdirSync(dir, { recursive: true });
    execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-i", path.join(OUT, name(film, fmt) + ".mp4"),
      "-vf", "fps=1", path.join(dir, "%02d.png")]);
    console.log("  review frames:", dir);
  }
}

async function stills(film, times, fmts) {
  const browser = await chromium.launch();
  for (const fmt of fmts) {
    const page = await openFilm(browser, film, fmt, true);
    const dir = path.join(WORK, "stills");
    fs.mkdirSync(dir, { recursive: true });
    for (const t of times) {
      await page.evaluate((k) => window.seek(k), Math.round(t * FPS));
      const f = path.join(dir, `${film}-${LANG}-${fmt}-${t.toFixed(2)}.png`);
      await page.screenshot({ path: f });
      console.log(f);
    }
    await page.close();
  }
  await browser.close();
}

// the cover of each film: its first frame in 4:5 (the hook, whole from frame 0), as LinkedIn shows it before play
async function covers() {
  const browser = await chromium.launch();
  for (const film of Object.keys(EDIT.FILMS)) {
    const page = await openFilm(browser, film, "4x5", true);
    await page.evaluate(() => window.seek(0));
    const png = path.join(WORK, `cover-${film}.png`);
    await page.screenshot({ path: png });
    const out = path.join(OUT, name(film, "cover") + ".jpg");
    execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-i", png, "-q:v", "2", out]);
    console.log(" ", path.relative(REPO, out));
    await page.close();
  }
  await browser.close();
}

function srt() {
  for (const film of Object.keys(EDIT.FILMS)) {
    for (const lang of ["fr", "en"]) {
      const out = path.join(OUT, "srt", `${name(film, null, "fr").replace(/-en$/, "")}.${lang}.srt`);
      fs.mkdirSync(path.dirname(out), { recursive: true });
      fs.writeFileSync(out, EDIT.subtitles(EDIT.FILMS[film], lang));
      console.log(" ", path.relative(REPO, out));
    }
  }
}

// the carousel: 7 cards of 1080 x 1350 (carousel.html), PNGs then one PDF (LinkedIn « document » post)
async function carousel() {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1080, height: 1350 }, deviceScaleFactor: 1 });
  page.on("pageerror", (e) => console.error("  !", e.message));
  const capMenu = path.join(WORK, `cap-${LANG}`, "menu", "meta.json");
  const meta = fs.existsSync(capMenu) ? JSON.parse(fs.readFileSync(capMenu, "utf8")) : null;
  await page.addInitScript(([work, meta]) => { window.WORK = work; window.MENU = meta; }, ["file://" + WORK, meta]);
  await page.goto("file://" + path.join(HERE, "carousel.html") + `?lang=${LANG}`);
  await page.evaluate(() => window.ready);
  const n = await page.evaluate(() => window.CARDS);
  const dir = path.join(OUT, "carrousel");
  fs.mkdirSync(dir, { recursive: true });
  const pngs = [];
  for (let i = 0; i < n; i++) {
    await page.evaluate((k) => window.show(k), i);
    await page.waitForTimeout(150);
    const png = path.join(WORK, `carousel-${LANG}-${i + 1}.png`);
    await page.screenshot({ path: png });
    const jpg = path.join(dir, `carrousel${LANG === "en" ? "-en" : ""}-${i + 1}.jpg`);
    execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-i", png, "-q:v", "2", jpg]);
    pngs.push(jpg);
  }
  // the PDF: one card a page, printed from the same page (vector text)
  await page.evaluate(() => window.printAll());
  const pdf = path.join(dir, `responsable-carrousel${LANG === "en" ? "-en" : ""}.pdf`);
  await page.pdf({ path: pdf, width: "1080px", height: "1350px", printBackground: true, pageRanges: `1-${n}` });
  console.log(" ", path.relative(REPO, pdf), `(${(fs.statSync(pdf).size / 1e6).toFixed(1)} MB)`);
  await browser.close();
}

(async () => {
  const [cmd, ...rest] = process.argv.slice(2);
  const fmts = (x) => (x.length ? x : Object.keys(SIZES));
  const films = (f) => (!f || f === "all" ? Object.keys(EDIT.FILMS) : [f]);
  if (cmd === "capture") return capture(rest);
  if (cmd === "stills") return stills(rest[0], rest[1].split(",").map(Number), fmts(rest.slice(2)));
  if (cmd === "review") { for (const f of films(rest[0])) review(f, fmts(rest.slice(1))); return; }
  if (cmd === "covers") return covers();
  if (cmd === "srt") return srt();
  if (cmd === "carousel") return carousel();
  if (cmd === "audio") {
    for (const f of films(rest[0])) {
      const wav = soundtrack(f);
      for (const fmt of fmts(rest.slice(1))) mux(f, fmt, wav);
    }
    return;
  }
  if (!cmd || cmd === "all") await capture([]);
  if (!cmd || cmd === "all" || cmd === "compose") {
    const list = cmd === "compose" ? fmts(rest.slice(1)) : fmts([]);
    for (const f of films(cmd === "compose" ? rest[0] : "all")) {
      const browser = await chromium.launch();
      // one format at a time: three compositors at once can exhaust the memory of a shared machine
      for (const fmt of list) await compose(f, fmt, browser);
      await browser.close();
      const wav = soundtrack(f);
      for (const fmt of list) mux(f, fmt, wav);
      review(f, list);
    }
  }
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
