// Bird film: films real interactions with the Bird chat (demo backend), frame by frame.
//
//   node capture.js [scene ...]      (default: every scene; needs the demo server, see render.js)
//   BIRD_URL   demo server (default http://127.0.0.1:9381/), started with BIRD_DEMO_DELAY (see render.js)
//   FILM_WORK  working folder (default: $TMPDIR/bird-film); frames land in FILM_WORK/cap/<scene>/
//
// How it is filmed: Chromium at 1440 x 900 CSS px, device scale 2 (2880 x 1800 frames), with the page clock on
// Chromium's virtual time. Each output frame advances the page by exactly 1/30 s, then is captured, so typing,
// transitions and the app's own animations play at their true speed in the film however slow the capture is.
// The demo server answers in real time, slowed by BIRD_DEMO_DELAY to match the capture pace.
// Everything on screen is the real app: the requests are typed into the real composer, the answers, cards,
// canvas and maps are what the demo backend returns. Retouches, all listed here and in README.md:
//   - a mouse pointer drawn by the compositor (film.html; headless Chromium has none), at the positions of the
//     real mouse events that drive the page, recorded here frame by frame (meta.json « cursor », « clicks »);
//   - the demo-only badges hidden, as on the site's screenshots (site/README.md « Captures et scènes »):
//     .badge-demo, .tag-scripted and the home's « Mode démo » line; the film says « scénario de démonstration »
//     on every app shot instead;
//   - the demo's scripted step timings and token receipt hidden: the server is slowed to match the capture, so
//     they would show the capture's pace, not Bird's (the film shows no speed or energy figure from the demo);
//   - the morning brief's demo headlines (fictional, example.org) blurred;
//   - scrollbars hidden (Chromium's --hide-scrollbars).
const { chromium } = require("playwright");
const fs = require("fs");
const os = require("os");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9381/";
const WORK = process.env.FILM_WORK || path.join(os.tmpdir(), "bird-film");
const FPS = 30;
const W = 1440;
const H = 900;

const FILES = path.join(__dirname, "assets");

// --------------------------------------------------------------------------- page retouches

const STYLE = `
  .badge-demo, .tag-scripted, #demo-note { display: none !important; }
  /* the demo's scripted timings and token counts (slowed for the capture: not Bird's speed) */
  .steps-time, .receipt-fold { display: none !important; }
  .brief-item > :not(.brief-item-meta) { filter: blur(6px) !important; }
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
async function prompt(d, text, cps) {
  await d.click("#composer-input", 0.6);
  await d.wait(0.2);
  await d.mark("typing");
  await d.type(text, cps);
  await d.mark("typed");
  await d.wait(0.25);
}

// --------------------------------------------------------------------------- scenes

const SCENES = {
  // the empty chat: the promise, the starter cards, a glance across them
  async home(d) {
    await d.mark("hero", ".empty-hero, #view-chat .hero, #view-chat h2");
    await d.mark("starters", "#starters");
    await d.wait(0.6);
    await d.moveTo(".starter-deck", 0.9);
    await d.wait(0.5);
    await d.moveTo(".starter-site", 0.6);
    await d.wait(0.4);
    await d.moveTo(".starter-search", 0.6);
    await d.wait(0.4);
    await d.moveTo(".starter-chart", 0.6);
    await d.wait(0.6);
    await d.mark("end");
  },

  // a deck built in the canvas, then presented
  async deck(d) {
    await prompt(d, "Prépare une présentation sur le lancement de notre newsletter interne");
    await send(d);
    await d.until(() => !!document.querySelector("#canvas") && document.querySelector("#canvas").offsetWidth > 0, null, 20, "canvas");
    await d.mark("canvas");
    await answered(d);
    await d.wait(1.2);
    await d.mark("built");
    await d.click(await presentButton(d), 0.8);
    await d.wait(1.6);
    await d.mark("present");
    for (let k = 0; k < 3; k++) {
      await d.page.keyboard.press("ArrowRight");
      await d.wait(k === 0 ? 1.1 : 1.6);
      await d.mark("slide" + (k + 2));
    }
    await d.page.keyboard.press("ArrowRight");
    await d.wait(1.6);
    await d.mark("slide5");
    await d.page.keyboard.press("ArrowRight");
    await d.wait(1.8);
    await d.mark("end");
  },

  // a sourced answer: steps, citations, a source opened
  async search(d) {
    await prompt(d, "Cherche des sources sur la consommation d'énergie des petits modèles de langage", 17);
    await send(d);
    await answered(d);
    await d.wait(0.6);
    await d.mark("answer", ".turn-bird");
    const cite = await firstCite(d);
    if (cite) {
      await d.moveTo(cite, 0.8);
      await d.wait(1.6);
      await d.mark("cite");
    }
    await d.click(".turn-bird .src-pill", 0.7);
    await d.wait(0.5);
    await d.scrollTo(".turn-bird .sources", 0.75, 0.9);
    await d.mark("sources", ".turn-bird .sources");
    await d.wait(1.2);
    await d.mark("end");
  },

  // a chart from the user's own file
  async chart(d) {
    d.page.once("filechooser", (fc) => fc.setFiles(path.join(FILES, "ventes-2025.csv")));
    await d.click("#btn-attach", 0.8);
    await d.until(() => /ventes-2025/.test(document.body.innerText), null, 10, "chip");
    await d.wait(0.5);
    await prompt(d, "Fais un graphique en barres de ces ventes.");
    await send(d);
    await answered(d);
    await d.wait(0.5);
    await d.scrollTo(".dk-card", 0.0, 1.2);
    await d.wait(0.5);
    await d.mark("card", ".dk-card");
    await d.scrollTo(".dk-card .chart-card", 0.35, 0.9);
    await d.mark("chart", ".dk-card .chart-card");
    // bars, as asked, the quarters in order (T1 … T4): the pointer reads the last one (T4, its tooltip)
    const plot = await d.rect(".dk-card .chart-plot");
    if (plot) {
      await d.moveTo([plot[0] + plot[2] * 0.62, plot[1] + plot[3] * 0.55], 0.8);
      await d.moveTo([plot[0] + plot[2] * 0.86, plot[1] + plot[3] * 0.45], 0.6);
    }
    await d.wait(1.6);
    await d.mark("end");
  },

  // a route on the map (recorded open data)
  async route(d) {
    await prompt(d, "Itinéraire de Nantes à Saint-Nazaire");
    await send(d);
    await answered(d);
    await d.wait(0.4);
    await d.scrollTo(".widget-route", 0.0, 1.3);
    await d.mark("card", ".widget-route");
    await d.wait(2.0);
    await d.mark("end");
  },

  // a mail draft, ready to send by the user
  async mail(d) {
    await prompt(d, "Réponds à Camille : son offre nous convient, demande-lui le délai de livraison et les conditions de paiement.", 19);
    await send(d);
    await answered(d);
    await d.wait(0.3);
    await d.scrollTo(".email-card", 0.5, 1.0);
    await d.mark("card", ".email-card");
    await d.wait(2.0);
    await d.mark("end");
  },

  // Mode Réflexion: the five birds, then a checked calculation
  async reflexion(d) {
    await d.click("#rf-button", 0.8);
    await d.wait(0.5);
    await d.mark("menu", "#rf-menu");
    for (const lv of ["colibri", "hirondelle", "faucon", "chouette", "albatros"]) {
      await d.moveTo(`#rf-menu .rf-opt-icon[data-level='${lv}']`, 0.32);
      await d.wait(0.22);
    }
    await d.click("#rf-menu .rf-opt-icon[data-level='faucon']", 0.5);
    await d.wait(0.4);
    await prompt(d, "Abonnement à 14,90 € par mois ou 149 € par an : lequel est le plus avantageux sur deux ans ?", 18);
    await send(d);
    await answered(d);
    await d.wait(0.5);
    await d.mark("answer");
    await d.click(".rf-flight summary, .rf-flight .rf-sumtext", 0.7);
    await d.wait(1.0);
    await d.mark("open", ".rf-flight");
    await d.wait(2.0);
    await d.mark("end");
  },

  // the morning brief (recorded weather, calendar and ECB rates; demo headlines blurred)
  async brief(d) {
    await prompt(d, "Fais-moi mon brief du matin à Lyon");
    await send(d);
    await answered(d);
    await d.wait(0.3);
    await d.scrollTo(".widget-brief", 0.0, 1.3);
    await d.mark("card", ".widget-brief");
    await d.wait(1.6);
    // down the card: the headlines (blurred, marked « Exemples fictifs » by the card itself), the day, the markets
    await d.scrollTo(".widget-brief .brief-mk", 1.0, 2.2);
    await d.mark("markets", ".widget-brief .brief-mk");
    await d.wait(1.4);
    await d.mark("end");
  },
};

async function presentButton(d) {
  // the canvas's own « Présenter » button
  return d.page.evaluate(() => {
    const b = [...document.querySelectorAll("button")].find((x) => x.textContent.trim() === "Présenter" && x.offsetParent);
    if (!b) return null;
    b.setAttribute("data-film", "present");
    return "[data-film='present']";
  });
}
async function firstCite(d) {
  return d.page.evaluate(() => {
    const all = [...document.querySelectorAll("sup.cite")].filter((x) => x.offsetParent);
    const el = all[0];
    if (!el) return null;
    el.setAttribute("data-film", "cite");
    return "[data-film='cite']";
  });
}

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
