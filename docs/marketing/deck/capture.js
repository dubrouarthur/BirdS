// Records the REAL presentation flow of the demo server with Playwright, at 3× (phone) and 2.25× (laptop) pixel
// density (the camera of promo.html then never enlarges a captured pixel): the empty chat → a tap on the « Présentation » starter → the request waits in the message box
// (« Fais une présentation sur la tour Eiffel ») → sent → the deck builds in the canvas, slide by slide → a glide
// through its slides → one change, version 2 → the .pptx download. Nothing is mocked: this is the app's own page on
// the demo server (scripted demo content, which the deck's cover itself labels « Exemple de démonstration (contenu
// scripté) »). Only a soft tap ring is drawn where the finger lands.
//
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9571 &
//   BIRD_URL=http://127.0.0.1:9571/ OUT=/tmp/deck-capture node docs/marketing/deck/capture.js [phone|desktop]
//
// Writes OUT/<name>.mp4 (30 fps, near-lossless H.264) and OUT/<name>.json (the moments of the flow, in seconds
// from the start of the clip: promo.html places its captions and camera on them), and OUT/<name>.pptx (the file
// the download handed over: checked to be a real PowerPoint file). Uses the preinstalled Playwright.
//
// The change, per device, is the one the demo really plays on that screen:
//   - laptop: typed in the message box, « Passe la présentation en thème Nuit » (the demo applies the theme and
//     answers « Thème appliqué : Nuit. », version 2 in the canvas);
//   - phone: the canvas sheet's theme swatch « Nuit » (a change made by hand is a version too). Picking a swatch
//     closes the tools; they are opened again so that « v2 · Thème Nuit » is on screen while the caption says so.
//     On a phone the sheet covers the chat; going back to the chat would show the answer's footer (below).
//
// How, and why not recordVideo: same as docs/marketing/brief/capture.js. With deviceScaleFactor > 1, recordVideo
// hands over 1× frames, so the page is captured with real screenshots while its clock runs SLOW times slower (CSS
// and Web animations through the Animation domain's playback rate, our own waits, glides and typing by hand); each
// screenshot is stamped at its moment divided by SLOW and the sequence is resampled to a constant 30 fps.
//
// Time, honestly: the demo server's answers are not slowed, so under capture they would play SLOW times too fast.
// A first pass therefore runs the same flow WITHOUT capture and measures, for a person, how long each answer takes
// (from « sent » to the end of the answer); in the film each answer lasts exactly that (`real` in the JSON). Every
// other moment is in real time.
//
// Never on screen: the demo's time and token counters (the live « Bird prend son vol… 1 s » line while it writes,
// the answer's footer after). On the laptop both sit in the chat column, left: the camera of promo.html moves onto
// the canvas side as the request is sent, and the chat is scrolled back up (a reader's gesture) before the camera
// frames the message box. On the phone the film dissolves from the request being sent to the answer's card, framed
// above the live line, until the sheet covers the chat (see promo.html).
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
const { execFileSync } = require("child_process");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9571/";
const OUT = process.env.OUT || path.join(__dirname, "capture");
fs.mkdirSync(OUT, { recursive: true });

const ASK = "Passe la présentation en thème Nuit"; // the laptop's change, typed in the message box

const SETUPS = {
  // the vertical formats (4:5, 9:16): a phone, 390 × 844 CSS px at 2× (780 × 1688 frames)
  phone: { viewport: { width: 390, height: 844 }, scale: 3, isMobile: true, slow: 3 },
  // the 16:9 cut: a laptop window, 1280 × 720 CSS px at 2.25× (2880 × 1620 frames)
  desktop: { viewport: { width: 1280, height: 720 }, scale: 2.25, isMobile: false, slow: 4 },
};

/** The flow, once: `shoot` false is the measuring pass (real time, no capture), true the recording. */
async function flow(name, shoot) {
  const s = SETUPS[name];
  const SLOW = shoot ? s.slow : 1;
  const browser = await chromium.launch();
  const size = { width: s.viewport.width * s.scale, height: s.viewport.height * s.scale };
  const ctx = await browser.newContext({
    viewport: s.viewport,
    deviceScaleFactor: s.scale,
    isMobile: s.isMobile,
    hasTouch: s.isMobile,
    colorScheme: "light",
    locale: "fr-FR",
    acceptDownloads: true,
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
    if (SLOW === 1) return;
    await cdp.send("Animation.enable");
    await cdp.send("Animation.setPlaybackRate", { playbackRate: 1 / SLOW });
  };
  await slowDown();
  const wait = (ms) => page.waitForTimeout(ms * SLOW);

  /** A soft tap ring where the finger lands (CSSOM + Web Animations: the app's strict CSP is untouched). */
  async function tap(locator, ring = true) {
    const box = await locator.boundingBox();
    if (!box) return;
    if (shoot && ring)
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

  /** Scrolls `sel` so that the scroll position moves by `dy` CSS px over `ms` of video time, eased like a thumb. */
  const glide = (sel, dy, ms) =>
    page.evaluate(
      ([sel, dy, ms]) =>
        new Promise((done) => {
          const el = document.querySelector(sel);
          const from = el.scrollTop;
          const to = Math.max(0, Math.min(from + dy, el.scrollHeight - el.clientHeight));
          const t0 = performance.now();
          const ease = (k) => (k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2);
          // performance.now(), not the frame time handed to the callback: the slowed animation clock drives that one
          const step = () => {
            const k = Math.min(1, (performance.now() - t0) / ms);
            el.scrollTop = from + (to - from) * ease(k);
            if (k < 1) requestAnimationFrame(step);
            else done();
          };
          requestAnimationFrame(step);
        }),
      [sel, dy, ms * SLOW],
    );
  const BODY = "#canvas .cv-body"; // the canvas's scroller (the panel on a laptop, the sheet on a phone)
  /** How far to scroll the canvas so that slide `i` (0 = cover) starts just under its header. */
  const toSlide = (i) =>
    page.evaluate(
      ([sel, i]) => {
        const body = document.querySelector(sel);
        const slide = document.querySelectorAll("#canvas .cv-slide")[i];
        const top = (slide.closest(".cv-block") || slide).getBoundingClientRect().top;
        return top - body.getBoundingClientRect().top - 8;
      },
      [BODY, i],
    );

  // the screenshots, back to back, each stamped at the middle of its capture and written at once
  const dir = path.join(OUT, `${name}-frames`);
  const frames = [];
  let shooting = shoot;
  let shooter = Promise.resolve();
  if (shoot) {
    fs.rmSync(dir, { recursive: true, force: true });
    fs.mkdirSync(dir, { recursive: true });
    shooter = (async () => {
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
  }
  const marksAt = {};
  const mark = (k) => {
    marksAt[k] = Date.now() / 1000;
    if (process.env.DEBUG) console.log(name, shoot ? "rec" : "measure", k, frames.length, "frames");
  };
  const idle = () => page.waitForSelector("#btn-send:not([hidden])", { state: "attached", timeout: 120000 });

  await page.goto(URL);
  await slowDown(); // a new document: its timeline slowed too
  await page.waitForSelector('#starters [data-starter="deck"]');
  await page.evaluate(() => document.fonts.ready);
  mark("home");
  await wait(1700); // the mark rises, the cards settle: the empty chat, as it is
  const tile = page.locator('#starters [data-starter="deck"]');
  mark("tap");
  await tap(tile);
  await tile.click();
  mark("filled");
  await wait(1500); // « Fais une présentation sur la tour Eiffel », the subject selected
  const send = page.locator("#btn-send");
  await tap(send);
  await send.click();
  mark("sent");
  if (name === "phone") {
    // the answer's card comes first; « Ouvrir » brings up the canvas sheet while Bird is still writing
    const open = page.locator(".turn-bird .btn", { hasText: "Ouvrir" }).first();
    await open.waitFor({ timeout: 30000 });
    mark("card");
    await wait(250);
    await tap(open);
    await open.click();
    await page.waitForSelector("#canvas:not([hidden]) .cv-slide", { timeout: 30000 });
    mark("canvas");
  } else {
    await page.waitForSelector("#canvas:not([hidden]) .cv-slide", { timeout: 30000 });
    mark("canvas");
  }
  await idle();
  mark("done");
  if (name === "phone") await wait(1500); // the finished deck
  else {
    // the laptop's panel shows the cover while the slides land below it: a first glide down, to the agenda
    await wait(300);
    await glide(BODY, await toSlide(1), 900);
  }
  // through the slides: the key figures, then the timeline and the comparison
  mark("slides");
  await glide(BODY, await toSlide(3), 1100);
  await wait(name === "phone" ? 1300 : 1100);
  mark("more");
  await glide(BODY, await toSlide(name === "phone" ? 5 : 4), 1100);
  await wait(name === "phone" ? 1000 : 700);
  if (name === "desktop") {
    // the chat back to the top of the answer (the footer below the fold), then the change, typed
    await glide("#scroll", -2000, 700);
    await wait(300);
    mark("ask");
    await wait(700); // the camera settles on the message box before a letter is typed
    const box = page.locator("#composer-input");
    await tap(box);
    await box.click();
    await box.pressSequentially(ASK, { delay: 35 * SLOW });
    await wait(500);
    await tap(send);
    await send.click();
    mark("sent2");
    await idle();
    mark("done2");
    await wait(1100);
    mark("v2");
    await glide(BODY, await toSlide(3), 900);
    await wait(1200);
    mark("export");
    const dl = page.locator('#canvas [data-k="download"]');
    await tap(dl);
    await dl.click();
    await wait(1300); // the formats offered, PowerPoint first
  } else {
    // the sheet's tools (versions, themes, copy, download), at the bottom: the camera is there first. The « ⋯ »
    // button is at the top of the sheet, out of that frame: no ring for it, the tools rising are the cause on screen.
    mark("menu");
    await wait(700);
    const more = page.locator('#canvas [data-k="more"]');
    await tap(more, false);
    await more.click();
    await wait(1300); // the tools, the swatches, held before the tap
    const night = page.locator('#canvas [data-k="theme-night"]');
    await tap(night);
    await night.click();
    mark("theme");
    await wait(1100); // the whole deck in the new theme (picking a swatch closes the tools)
    await tap(more, false);
    await more.click();
    mark("v2"); // « v2 · Thème Nuit » in the version list
    await wait(1800);
    mark("export");
    const dl = page.locator('#canvas [data-k="download"]');
    await tap(dl);
    await dl.click();
    await wait(1300); // the formats offered, PowerPoint first
  }
  const pptx = page.locator("#canvas .cv-menu-item", { hasText: "PowerPoint" });
  mark("pptx");
  await tap(pptx);
  const [download] = await Promise.all([page.waitForEvent("download", { timeout: 30000 }), pptx.click()]);
  await wait(1900);
  mark("end");
  const file = path.join(OUT, `${name}${shoot ? "" : "-measure"}.pptx`);
  await download.saveAs(file);
  shooting = false;
  await shooter;
  await ctx.close();
  await browser.close();
  return { marksAt, frames, size, SLOW, dir, pptx: { name: download.suggestedFilename(), bytes: fs.statSync(file).size } };
}

async function record(name) {
  // 1. for a person: how long each answer takes, in real time
  const m = (await flow(name, false)).marksAt;
  const real = { build: +(m.done - m.sent).toFixed(2) };
  if (m.sent2) real.change = +(m.done2 - m.sent2).toFixed(2);
  console.log(name, "measured", JSON.stringify(real));
  // 2. the recording
  const r = await flow(name, true);
  const { marksAt, frames, size, SLOW } = r;
  // video time: wall time / SLOW, except each answer (sent → done), which lasts what it lasts for a person
  const spans = [[marksAt.sent, marksAt.done, real.build]];
  if (marksAt.sent2) spans.push([marksAt.sent2, marksAt.done2, real.change]);
  const start = marksAt.home - 0.4 * SLOW;
  const vt = (t) => {
    let v = 0;
    let at = start;
    for (const [a, b, d] of spans) {
      if (t <= a) break;
      v += (a - at) / SLOW;
      if (t <= b) return v + ((t - a) / (b - a)) * d;
      v += d;
      at = b;
    }
    return v + (t - at) / SLOW;
  };
  const keep = frames.filter((f) => f.t >= start).sort((a, b) => a.t - b.t);
  await new Promise((res) => setTimeout(res, 500)); // the last writes
  const lines = [];
  keep.forEach((f, i) => {
    const to = i + 1 < keep.length ? keep[i + 1].t : marksAt.end;
    const d = vt(to) - vt(f.t);
    if (d > 0) lines.push(`file '${f.file}'`, `duration ${d.toFixed(4)}`);
  });
  lines.push(lines[lines.length - 2]); // the concat demuxer wants the last file twice
  const list = path.join(OUT, `${name}.txt`);
  fs.writeFileSync(list, lines.join("\n") + "\n");
  const mp4 = path.join(OUT, `${name}.mp4`);
  execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", list, "-vf", "fps=30,format=yuv420p",
    "-c:v", "libx264", "-preset", "slow", "-crf", "12", mp4], { stdio: "inherit" }); // prettier-ignore
  const marks = Object.fromEntries(Object.entries(marksAt).map(([k, v]) => [k, +vt(v).toFixed(3)]));
  const fps = keep.length / vt(marksAt.end);
  const shot = { build: +((marksAt.done - marksAt.sent) / SLOW).toFixed(2) }; // what it would have shown, uncorrected
  fs.writeFileSync(
    path.join(OUT, `${name}.json`),
    JSON.stringify({ size, slow: SLOW, frames: keep.length, fps: +fps.toFixed(1), real, captured: shot, pptx: r.pptx, marks }, null, 2),
  );
  console.log(name, keep.length, "frames,", fps.toFixed(1), "captured per video second", JSON.stringify(marks));
}

(async () => {
  const names = process.argv.slice(2).length ? process.argv.slice(2) : Object.keys(SETUPS);
  for (const n of names) await record(n);
})();
