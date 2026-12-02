// Records the REAL morning-brief flow of the demo server with Playwright, at 2× pixel density: the empty chat → a
// tap on the large « Brief du matin » card → the request waits in the message box (the town selected) → sent → the
// card builds → a slow scroll through its sections. Nothing is mocked: this is the app's own page on the demo
// server (recorded weather, holidays and ECB answers; fictional demo headlines, labelled « Exemples fictifs » on
// the card itself). Only a soft tap ring is drawn where the finger lands.
//
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9561 &
//   BIRD_URL=http://127.0.0.1:9561/ OUT=/tmp/brief-capture node docs/marketing/brief/capture.js [phone|desktop]
//
// Writes OUT/<name>.mp4 (30 fps, near-lossless H.264) and OUT/<name>.json (the moments of the flow, in seconds
// from the start of the clip: promo.html places its captions on them). Uses the preinstalled Playwright.
//
// How, and why not recordVideo: with deviceScaleFactor 2, recordVideo (and the Chromium screencast it is built on)
// hands over frames at 1× (checked 2/12/2026: a 390 px page gives 390 px frames, or a 1× page in the corner of a
// 780 px video). So the page is captured with real 2× screenshots (≈ 20 a second at 780 × 1688) while its clock
// runs SLOW times slower: CSS and Web animations through the Animation domain's playback rate, our own waits and
// scrolls by hand. Each screenshot is stamped at its moment divided by SLOW, held until the next one, and the
// sequence is resampled to a constant 30 fps (ffmpeg concat). Scrolls time themselves with performance.now(): the
// frame time handed to requestAnimationFrame follows the slowed animation clock.
// One guard on time, said here: the demo server's answer is not slowed. If, under capture, the stretch from « sent »
// to the end of the answer ever takes longer than it does for a person (BUILD seconds: the card appears about
// 1.3 s after sending and the answer ends about 0.8 s later, measured 2/12/2026), it is played back at that pace,
// never slower; every other moment is in real time. The JSON says what the build took (`real.build`).
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
const { execFileSync } = require("child_process");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9561/";
const OUT = process.env.OUT || path.join(__dirname, "capture");
fs.mkdirSync(OUT, { recursive: true });

const BUILD = 2.2; // video seconds from « sent » to the end of the answer (the pace measured without capture)

const SETUPS = {
  // the vertical formats (4:5, 9:16): a phone, 390 × 844 CSS px at 2× (780 × 1688 frames)
  phone: { viewport: { width: 390, height: 844 }, scale: 2, isMobile: true, slow: 2 },
  // the 16:9 cut: a laptop window, 1280 × 720 CSS px at 1.5× (1920 × 1080 frames)
  desktop: { viewport: { width: 1280, height: 720 }, scale: 1.5, isMobile: false, slow: 3 },
};

async function record(name) {
  const s = SETUPS[name];
  const SLOW = s.slow;
  const browser = await chromium.launch();
  const size = { width: s.viewport.width * s.scale, height: s.viewport.height * s.scale };
  const ctx = await browser.newContext({
    viewport: s.viewport,
    deviceScaleFactor: s.scale,
    isMobile: s.isMobile,
    hasTouch: s.isMobile,
    colorScheme: "light",
    locale: "fr-FR",
  });
  await ctx.addInitScript(() => {
    try {
      localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true }));
    } catch {
      /* sandboxed frames have no storage */
    }
  });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => console.error("pageerror", String(e)));
  const cdp = await ctx.newCDPSession(page);
  const slowDown = async () => {
    await cdp.send("Animation.enable");
    await cdp.send("Animation.setPlaybackRate", { playbackRate: 1 / SLOW });
  };
  await slowDown();
  const wait = (ms) => page.waitForTimeout(ms * SLOW);

  /** A soft tap ring where the finger lands (CSSOM + Web Animations: the app's strict CSP is untouched). */
  async function tap(locator) {
    const box = await locator.boundingBox();
    if (!box) return;
    await page.evaluate(
      ([x, y]) => {
        const d = document.createElement("div");
        Object.assign(d.style, {
          position: "fixed",
          left: `${x - 22}px`,
          top: `${y - 22}px`,
          width: "44px",
          height: "44px",
          borderRadius: "50%",
          background: "rgba(29, 78, 216, 0.28)",
          border: "2px solid rgba(29, 78, 216, 0.8)",
          boxShadow: "0 0 0 6px rgba(29, 78, 216, 0.12)",
          pointerEvents: "none",
          zIndex: "99999",
        });
        document.body.append(d);
        d.animate(
          [
            { transform: "scale(0.4)", opacity: 0 },
            { transform: "scale(1)", opacity: 1, offset: 0.35 },
            { transform: "scale(1.5)", opacity: 0 },
          ],
          { duration: 900, easing: "cubic-bezier(.2,.8,.2,1)" }, // slowed by the playback rate, like the page
        ).finished.then(() => d.remove());
      },
      [box.x + box.width / 2, box.y + box.height / 2],
    );
    await wait(300);
  }

  /** Scrolls the conversation by `dy` CSS px over `ms` of video time, eased, like a thumb would. */
  const glide = (dy, ms) =>
    page.evaluate(
      ([dy, ms]) =>
        new Promise((done) => {
          const el = document.querySelector("#scroll");
          const from = el.scrollTop;
          const to = Math.min(from + dy, el.scrollHeight - el.clientHeight);
          const t0 = performance.now();
          const ease = (k) => (k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2);
          // performance.now(), not the frame time handed to the callback: the slowed animation clock drives that one
          const step = () => {
            const now = performance.now();
            const k = Math.min(1, (now - t0) / ms);
            el.scrollTop = from + (to - from) * ease(k);
            if (k < 1) requestAnimationFrame(step);
            else done();
          };
          requestAnimationFrame(step);
        }),
      [dy, ms * SLOW],
    );

  // the screenshots, back to back, each stamped at the middle of its capture and written at once
  const dir = path.join(OUT, `${name}-frames`);
  fs.rmSync(dir, { recursive: true, force: true });
  fs.mkdirSync(dir, { recursive: true });
  const frames = [];
  let shooting = true;
  const shooter = (async () => {
    while (shooting) {
      const a = Date.now();
      try {
        const { data } = await cdp.send("Page.captureScreenshot", { format: "jpeg", quality: 94, optimizeForSpeed: true });
        const file = path.join(dir, `${String(frames.length).padStart(5, "0")}.jpg`);
        frames.push({ t: (a + Date.now()) / 2000, file });
        fs.writeFile(file, Buffer.from(data, "base64"), () => {});
      } catch {
        /* a navigation in between: the next one */
      }
    }
  })();
  const marksAt = {};
  const T0 = Date.now();
  const mark = (k) => {
    marksAt[k] = Date.now() / 1000;
    if (process.env.DEBUG) console.log(k, frames.length, "frames", ((Date.now() - T0) / 1000).toFixed(1), "s");
  };

  if (process.env.DEBUG) console.log("goto");
  await page.goto(URL);
  if (process.env.DEBUG) console.log("loaded", frames.length);
  await slowDown(); // a new document: its timeline slowed too
  await page.waitForSelector('#starters [data-starter="brief"]');
  await page.evaluate(() => document.fonts.ready);
  mark("home");
  await wait(2600); // the mark rises, the cards settle: the empty chat, as it is
  const tile = page.locator('#starters [data-starter="brief"]');
  mark("tap");
  await tap(tile);
  await tile.click();
  mark("filled");
  await wait(1500); // « Fais-moi mon brief du matin à Lyon », the town selected
  const send = page.locator("#btn-send");
  await tap(send);
  await send.click();
  mark("sent");
  await page.waitForSelector(".widget-brief", { timeout: 60000 });
  mark("card");
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 120000 });
  mark("done");
  await wait(name === "phone" ? 1800 : 2600); // the answer and the top of the card, read
  /** How far to scroll so that `sel` (inside the card) starts just under the header, or, with `bottom`, so that it
   * ends just above the message box. */
  const offset = (sel, bottom = false) =>
    page.evaluate(
      ([sel, bottom]) => {
        const el = document.querySelector("#scroll");
        const box = el.getBoundingClientRect();
        const card = [...document.querySelectorAll(".widget-brief")].pop();
        const target = sel ? card.querySelector(sel) : card;
        const r = target.getBoundingClientRect();
        if (bottom) {
          const dock = document.querySelector("#composer").getBoundingClientRect().top;
          return r.bottom - (Math.min(dock, box.bottom) - 14);
        }
        return r.top - box.top - 10;
      },
      [sel, bottom],
    );
  // the card's top near the top of the screen: the greeting, the summary line (and, on a laptop, the weather)
  const top = await offset(null);
  if (top > 4) await glide(top, 800);
  mark("hero");
  await wait(2600);
  // each section glides in; its caption is placed on the moment it starts to move (promo.html)
  const steps =
    name === "phone"
      ? [["weather", '[data-sec="weather"]'], ["news", '[data-sec="news"]'], ["day", '[data-sec="calendar"]'], ["markets", '[data-sec="markets"]']]
      : [["news", '[data-sec="news"]'], ["day", '[data-sec="calendar"]']]; // prettier-ignore
  for (const [k, sel] of steps) {
    mark(k);
    // never past the card's end: the answer's footer (the demo's token and time counter) stays off screen
    await glide(Math.min(await offset(sel), await offset(".brief-foot", true)), 1100);
    await wait(k === "news" ? 2300 : 1800);
  }
  // the end of the card (privacy line, next asks) just above the message box; the answer's footer stays below
  mark("next");
  const rest = await offset(".brief-foot", true);
  if (rest > 4) await glide(rest, 1100);
  await wait(2400);
  mark("end");
  shooting = false;
  await shooter;
  await ctx.close();
  await browser.close();

  // video time = real time / SLOW, from 0.4 s before the empty chat is ready; « sent » → « done » lasts BUILD s
  const start = marksAt.home - 0.4 * SLOW;
  const a = marksAt.sent;
  const b = marksAt.done;
  const k = Math.min(1, (BUILD * SLOW) / Math.max(b - a, 1e-3)); // only ever quicker, never slowed
  const vt = (t) => (t <= a ? t - start : t <= b ? a - start + (t - a) * k : a - start + (b - a) * k + (t - b)) / SLOW;
  const keep = frames.filter((f) => f.t >= start).sort((a, b) => a.t - b.t);
  await new Promise((r) => setTimeout(r, 500)); // the last writes
  const lines = [];
  keep.forEach((f, i) => {
    const file = f.file;
    const to = i + 1 < keep.length ? keep[i + 1].t : marksAt.end;
    const d = vt(to) - vt(f.t);
    if (d > 0) lines.push(`file '${file}'`, `duration ${d.toFixed(4)}`);
  });
  lines.push(lines[lines.length - 2]); // the concat demuxer wants the last file twice
  const list = path.join(OUT, `${name}.txt`);
  fs.writeFileSync(list, lines.join("\n") + "\n");
  const file = path.join(OUT, `${name}.mp4`);
  execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", list, "-vf", "fps=30,format=yuv420p",
    "-c:v", "libx264", "-preset", "slow", "-crf", "12", file], { stdio: "inherit" }); // prettier-ignore
  const marks = Object.fromEntries(Object.entries(marksAt).map(([k, v]) => [k, +vt(v).toFixed(3)]));
  const fps = keep.length / vt(marksAt.end);
  const real = { build: +((b - a) / SLOW).toFixed(2) }; // what the build took on screen, under capture (video s)
  fs.writeFileSync(path.join(OUT, `${name}.json`), JSON.stringify({ size, slow: SLOW, frames: keep.length, fps: +fps.toFixed(1), real, marks }, null, 2));
  console.log(name, keep.length, "frames,", fps.toFixed(1), "captured per video second", JSON.stringify(marks));
}

(async () => {
  const names = process.argv.slice(2).length ? process.argv.slice(2) : Object.keys(SETUPS);
  for (const n of names) await record(n);
})();
