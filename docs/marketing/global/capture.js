// Bird, global film: films real interactions with the Bird chat (demo backend), frame by frame.
// Adapted from docs/marketing/bird-film/capture.js (same director, same virtual clock), with this film's scenes.
//
//   node capture.js [scene ...]      (default: every scene; needs the demo server, see render.js)
//   BIRD_URL   demo server (default http://127.0.0.1:9391/), started with BIRD_DEMO_DELAY=4 (see render.js)
//   GLOBAL_WORK working folder (default: $TMPDIR/bird-global); frames land in GLOBAL_WORK/cap/<scene>/
//
// How it is filmed: Chromium at 1440 x 900 CSS px, device scale 2 (2880 x 1800 frames), with the page clock on
// Chromium's virtual time. Each output frame advances the page by exactly 1/30 s, then is captured, so the app's own
// animations play at their true speed however slow the capture is. The demo server answers in real time, its
// scripted pauses slowed by BIRD_DEMO_DELAY to match the capture pace.
// Everything on screen is the real app: the requests go through the real composer, the answers, cards, canvas,
// maps and the agent board are what the demo backend returns. The demo's own labels stay visible (« démo »,
// « Exemples fictifs », « scénario de démonstration », « contenu scripté »). Retouches, all listed here and in
// README.md:
//   - a mouse pointer drawn by the compositor (film.html; headless Chromium has none), at the positions of the
//     real mouse events, recorded frame by frame (meta.json « cursor », « clicks »);
//   - the demo's counters hidden: the live « 1 s, 2 s » while Bird writes (.live-time), the agent board's running
//     clocks (.crew-time, .crew-now-time), the steps' total and each step's time (.steps-time, .step-status .num) and the token / time receipt under each
//     answer (.receipt-fold). The server is slowed for the capture: these numbers would show the capture's pace,
//     not Bird's, and the film shows no speed or energy figure;
//   - the round scroll-to-end button (#btn-jump) and the home's demo line (#demo-note) hidden: the film's own overlay
//     « Interface réelle · scénario de démonstration » is on every app shot, and « Bird S 4B · démo » stays visible;
//   - scrollbars hidden (Chromium's --hide-scrollbars).
const { chromium } = require("playwright");
const fs = require("fs");
const os = require("os");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9391/";
const WORK = process.env.GLOBAL_WORK || path.join(os.tmpdir(), "bird-global");
const FPS = 30;
const W = 1440;
const H = 900;


// --------------------------------------------------------------------------- page retouches

const STYLE = `
  /* the demo's clocks and receipts (slowed for the capture: not Bird's speed; no figure of speed or energy) */
  .live-time, .crew-time, .crew-now-time, .steps-time, .step-status .num, .receipt-fold { display: none !important; }
  /* the round « Aller à la fin » button (it only floats over the answer); the home's demo line: the film's overlay
     « Interface réelle · scénario de démonstration » says it on every app shot */
  #btn-jump, #demo-note { display: none !important; }
`;

function init(style) {
  try {
    localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true }));
  } catch (e) {}
  const add = () => {
    // a constructed sheet: the app's strict CSP stays on (no inline <style>, nothing third-party loads)
    const st = new CSSStyleSheet();
    st.replaceSync(style);
    document.adoptedStyleSheets = [...document.adoptedStyleSheets, st];
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", add);
  else add();
}

// --------------------------------------------------------------------------- the director

const ease = (x) => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2);

class Director {
  constructor(page, cdp, dir) {
    Object.assign(this, { page, cdp, dir, n: 0, marks: {}, cursor: [], clicks: [], mouse: { x: W * 0.72, y: H * 0.78 } });
    // a fixed seed: the same film every time
    this.seed = 7;
  }
  rand() {
    this.seed = (this.seed * 16807) % 2147483647;
    return (this.seed - 1) / 2147483646;
  }
  async frame() {
    const done = new Promise((res) => this.cdp.once("Emulation.virtualTimeBudgetExpired", () => res("ok")));
    await this.cdp.send("Emulation.setVirtualTimePolicy", { policy: "advance", budget: 1000 / FPS });
    const how = await Promise.race([done, new Promise((res) => setTimeout(() => res("late"), 8000))]);
    if (how === "late") console.warn(`  ! frame ${this.n + 1}: virtual time did not advance`);
    let r = null;
    for (let k = 0; k < 6 && !r; k++) {
      const shot = this.cdp.send("Page.captureScreenshot", { format: "jpeg", quality: 92, optimizeForSpeed: true });
      r = await Promise.race([shot.catch(() => null), new Promise((res) => setTimeout(() => res(null), 4000))]);
      if (!r) {
        // the compositor waits for a frame virtual time does not give: let 1 ms pass, then ask again
        console.warn(`  ! frame ${this.n + 1}: screenshot retry ${k + 1}`);
        await this.cdp.send("Emulation.setVirtualTimePolicy", { policy: "advance" });
        await new Promise((res) => setTimeout(res, 150));
        await this.cdp.send("Emulation.setVirtualTimePolicy", { policy: "pause" });
      }
    }
    if (!r) throw new Error(`frame ${this.n + 1}: screenshot timed out`);
    this.n += 1;
    this.cursor.push([Math.round(this.mouse.x * 10) / 10, Math.round(this.mouse.y * 10) / 10]);
    if (process.env.FILM_DEBUG && this.n % 30 === 0) console.log("  frame", this.n);
    fs.writeFileSync(path.join(this.dir, String(this.n).padStart(5, "0") + ".jpg"), Buffer.from(r.data, "base64"));
  }
  async wait(sec) {
    const k = Math.round(sec * FPS);
    for (let i = 0; i < k; i++) await this.frame();
  }
  async until(fn, arg, max = 60, label = "") {
    for (let i = 0; i < max * FPS; i++) {
      if (await this.page.evaluate(fn, arg).catch(() => false)) return true;
      await this.frame();
    }
    console.warn(`  ! timeout ${label}`);
    return false;
  }
  async rect(sel, last = true) {
    return this.page.evaluate(
      ([s, l]) => {
        const all = document.querySelectorAll(s);
        const el = l ? all[all.length - 1] : all[0];
        if (!el) return null;
        const r = el.getBoundingClientRect();
        return [r.x, r.y, r.width, r.height].map((v) => Math.round(v * 10) / 10);
      },
      [sel, last],
    );
  }
  /** mark: the current frame (and, given a selector, that element's box in CSS px), for the edit. */
  async mark(name, sel) {
    this.marks[name] = { f: this.n, t: this.n / FPS, rect: sel ? await this.rect(sel) : null };
    if (process.env.FILM_DEBUG) console.log("  mark", name, this.n, JSON.stringify(this.marks[name].rect));
  }
  async moveTo(target, sec = 0.7) {
    let x, y;
    if (Array.isArray(target)) [x, y] = target;
    else {
      const r = await this.rect(target, true);
      if (!r) throw new Error("no element " + target);
      [x, y] = [r[0] + r[2] / 2, r[1] + r[3] / 2];
    }
    const a = { ...this.mouse };
    const k = Math.max(1, Math.round(sec * FPS));
    // a slight arc, as a hand moves
    const bend = (this.rand() - 0.5) * 0.18;
    for (let i = 1; i <= k; i++) {
      const p = ease(i / k);
      const nx = a.x + (x - a.x) * p - (y - a.y) * bend * Math.sin(Math.PI * p);
      const ny = a.y + (y - a.y) * p + (x - a.x) * bend * Math.sin(Math.PI * p);
      await this.page.mouse.move(nx, ny);
      this.mouse = { x: nx, y: ny };
      await this.frame();
    }
    this.mouse = { x, y };
  }
  async click(target, sec = 0.7) {
    if (target) await this.moveTo(target, sec);
    await this.wait(0.12);
    await this.page.mouse.down();
    this.clicks.push(this.n + 1);
    await this.frame();
    await this.frame();
    await this.page.mouse.up();
    await this.wait(0.15);
  }
  /** type at a human pace: ~`cps` characters a second, a little slower after a space or a comma. */
  async type(text, cps = 15) {
    for (const ch of text) {
      if (ch === "\n") await this.page.keyboard.press("Shift+Enter");
      else await this.page.keyboard.insertText(ch);
      let f = FPS / cps;
      if (" ,:;".includes(ch)) f *= 1.35;
      f *= 0.75 + this.rand() * 0.5;
      this.carry = (this.carry || 0) + f;
      while (this.carry >= 1) {
        await this.frame();
        this.carry -= 1;
      }
    }
  }
  /** scroll the conversation so `sel` sits `at` (0 top .. 1 bottom) of the view, eased over `sec`. */
  async scrollTo(sel, at = 0.5, sec = 1, scroller = "#scroll") {
    const [from, to] = await this.page.evaluate(
      ([s, a, sc]) => {
        const box = document.querySelector(sc);
        const all = document.querySelectorAll(s);
        const el = all[all.length - 1];
        if (!box || !el) return [0, 0];
        const r = el.getBoundingClientRect();
        const b = box.getBoundingClientRect();
        const want = box.scrollTop + (r.top - b.top) - (b.height - r.height) * a;
        return [box.scrollTop, Math.max(0, Math.min(want, box.scrollHeight - box.clientHeight))];
      },
      [sel, at, scroller],
    );
    const k = Math.max(1, Math.round(sec * FPS));
    for (let i = 1; i <= k; i++) {
      await this.page.evaluate(([sc, v]) => (document.querySelector(sc).scrollTop = v), [scroller, from + (to - from) * ease(i / k)]);
      await this.frame();
    }
  }
}

// both run in the page (page.evaluate): self-contained
const busy = () => {
  const b = document.getElementById("btn-stop");
  return !!b && !b.hidden && b.offsetParent !== null && getComputedStyle(b).visibility !== "hidden";
};
const idle = () => {
  const b = document.getElementById("btn-stop");
  return !b || b.hidden || b.offsetParent === null || getComputedStyle(b).visibility === "hidden";
};

async function send(d) {
  await d.click("#btn-send", 0.45);
  await d.mark("sent");
  // the pointer leaves the send button at once: resting on it while it turns into « Stop » stalls Chromium's
  // virtual-time compositor (the screenshot never comes back)
  await d.moveTo(d.rest || [1330, 470], 0.45);
  await d.until(busy, null, 6, "start");
}
async function answered(d, max = 90) {
  await d.until(idle, null, max, "answer");
  await d.mark("done");
}
async function prompt(d, text) {
  // the film opens each exchange on the request already sent: the words go into the real composer at once
  await d.click("#composer-input", 0.5);
  await d.page.keyboard.insertText(text);
  await d.wait(0.3);
  await d.mark("typed");
}
// a whole exchange: the request put into the real composer, sent, answered
async function ask(d, text, max = 120) {
  await prompt(d, text);
  await send(d);
  await answered(d, max);
}
const canvasOpen = () => {
  const c = document.querySelector(".cv-body");
  return !!c && c.offsetWidth > 0;
};
/** scroll the canvas (.cv-body) to `to` of its range (a fraction), eased over `sec`. */
async function canvasScroll(d, to, sec) {
  const [from, want] = await d.page.evaluate((v) => {
    const c = document.querySelector(".cv-body");
    if (!c) return [0, 0];
    const max = c.scrollHeight - c.clientHeight;
    return [c.scrollTop, Math.max(0, Math.min(max, v * max))];
  }, to);
  const k = Math.max(1, Math.round(sec * FPS));
  for (let i = 1; i <= k; i++) {
    await d.page.evaluate((v) => (document.querySelector(".cv-body").scrollTop = v), from + (want - from) * ease(i / k));
    await d.frame();
  }
}

// --------------------------------------------------------------------------- scenes

const SCENES = {
  // the empty chat: Bird's own promise (« Des petits modèles pour de vrais usages »), the starters
  async home(d) {
    d.mouse = { x: 1300, y: 700 };
    await d.page.mouse.move(1300, 700);
    await d.wait(0.4);
    await d.moveTo(".starter-deck", 1.0);
    await d.wait(0.3);
    await d.moveTo(".starter-brief", 0.9);
    await d.wait(0.6);
    await d.mark("end");
  },

  // the morning brief (recorded weather, calendar and ECB rates; the card marks its headlines « Exemples fictifs »)
  async brief(d) {
    await ask(d, "Fais-moi mon brief du matin à Lyon");
    await d.wait(0.3);
    await d.scrollTo(".widget-brief", 0.0, 1.0);
    await d.mark("card", ".widget-brief");
    await d.wait(1.2);
    await d.scrollTo(".widget-brief .brief-list", 0.6, 1.4);
    await d.mark("news", ".widget-brief .brief-list");
    await d.wait(1.0);
    await d.mark("end");
  },

  // a deck: the canvas opens, the slides arrive one by one, then a walk down them
  async deck(d) {
    await prompt(d, "Fais une présentation sur la tour Eiffel");
    await send(d);
    await d.until(canvasOpen, null, 30, "canvas");
    await d.mark("canvas");
    await answered(d);
    await d.wait(0.4);
    await d.mark("built");
    await canvasScroll(d, 0.35, 1.2);
    await d.mark("mid");
    await canvasScroll(d, 0.75, 1.2);
    await d.mark("late");
    await d.wait(0.5);
    await d.mark("end");
  },

  // a chart from the user's own figures, typed in the request
  async chart(d) {
    await ask(d, "Fais un graphique : ventes par trimestre, T1 120, T2 150, T3 170, T4 210");
    await d.wait(0.4);
    await d.mark("chart", ".turn-bird .cards .card");
    // no hover on the bars: the chart's tooltip writes the bar and its value with an em dash the film's text rules leave out
    await d.wait(2.5);
    await d.mark("end");
  },

  // an encyclopedia card (Wikipedia extract, Wikidata facts), its source and licence (recorded in the demo)
  async wiki(d) {
    await ask(d, "C'est quoi l'Unesco ?");
    await d.wait(0.4);
    await d.mark("answer", ".turn-bird .od-ent");
    await d.scrollTo(".turn-bird .widget", 1.0, 1.3);
    await d.mark("card", ".turn-bird .widget");
    await d.wait(1.4);
    await d.mark("end");
  },

  // places on a map (recorded OpenStreetMap data)
  async map(d) {
    await ask(d, "Montre sur une carte les restaurants près de la gare de Lyon");
    await d.wait(0.3);
    await d.scrollTo(".turn-bird .map-frame", 0.45, 1.2);
    await d.mark("card", ".turn-bird .map-frame");
    await d.wait(1.6);
    await d.mark("end");
  },

  // a Word document, written in the canvas, offered as .docx
  async doc(d) {
    await prompt(d, "Rédige une note de synthèse sur la Révolution française");
    await send(d);
    await d.until(canvasOpen, null, 30, "canvas");
    await d.mark("canvas");
    await answered(d);
    await d.wait(0.4);
    await d.mark("built", ".turn-bird .cv-card");
    await canvasScroll(d, 0.25, 1.4);
    await d.mark("table");
    await d.wait(1.0);
    await d.mark("end");
  },

  // Mode Agent: a deep research, the team board live (plan, searches, reading, checks); the demo's pages are fictional
  async agent(d) {
    await prompt(d, "Fais une recherche approfondie sur la filière hydrogène vert en France");
    await send(d);
    await d.until(() => !!document.querySelector(".crew-board"), null, 30, "board");
    await d.mark("board", ".crew-board");
    // the live board folds into its summary line (which states the run's duration: never on screen) once the team is
    // done; the edit stops before this mark
    await d.until(() => !document.querySelector("[data-crew-now]"), null, 120, "board folded");
    await d.mark("folded");
    await answered(d, 180);
    await d.wait(0.6);
    await d.mark("end");
  },
};

// --------------------------------------------------------------------------- run

async function film(browser, name) {
  const dir = path.join(WORK, "cap", name);
  fs.rmSync(dir, { recursive: true, force: true });
  fs.mkdirSync(dir, { recursive: true });
  // no timezone or colour-scheme emulation: with virtual time they stall the compositor (screenshots never return)
  const ctx = await browser.newContext({ viewport: null, locale: "fr-FR" });
  await ctx.addInitScript(init, process.env.FILM_BARE ? "" : STYLE);
  const page = await ctx.newPage();
  await page.goto(URL, { waitUntil: "networkidle" });
  await page.waitForTimeout(1200);
  await page.mouse.move(W * 0.72, H * 0.78);
  const cdp = await ctx.newCDPSession(page);
  await cdp.send("Emulation.setVirtualTimePolicy", { policy: "pause" });
  const d = new Director(page, cdp, dir);
  const t0 = Date.now();
  await d.wait(0.3);
  await d.mark("start");
  await SCENES[name](d);
  await d.wait(0.2);
  // the chat column's free band, between the top bar and the message dock: the edit's cameras stay inside it
  // (never half a top bar or half a composer on screen)
  d.marks.band = { f: d.n, t: d.n / FPS, rect: await d.page.evaluate(() => {
    const top = document.querySelector("header.top");
    const dock = document.getElementById("dock");
    return [top ? Math.round(top.getBoundingClientRect().bottom) : 57, dock ? Math.round(dock.getBoundingClientRect().top) : 770];
  }) };
  fs.writeFileSync(path.join(dir, "meta.json"), JSON.stringify({ name, fps: FPS, frames: d.n, size: [W, H], scale: 2, marks: d.marks, cursor: d.cursor, clicks: d.clicks }, null, 1));
  console.log(`${name}: ${d.n} frames (${(d.n / FPS).toFixed(1)} s) in ${((Date.now() - t0) / 1000).toFixed(0)} s`);
  await ctx.close();
}

(async () => {
  const names = process.argv.slice(2).length ? process.argv.slice(2) : Object.keys(SCENES);
  const browser = await chromium.launch({ args: ["--force-device-scale-factor=2", `--window-size=${W},${H}`, "--hide-scrollbars"] });
  for (const n of names) {
    if (!SCENES[n]) throw new Error("unknown scene " + n);
    await film(browser, n);
  }
  await browser.close();
})();
