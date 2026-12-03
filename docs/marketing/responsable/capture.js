// Bird responsable (LinkedIn campaign): films real interactions with the Bird chat (demo backend), frame by frame.
// Adapted from docs/marketing/global/capture.js (same director, same virtual clock), with this campaign's scenes.
//
//   node capture.js [scene ...]      (default: every scene; needs the demo server, see render.js)
//   BIRD_URL     demo server (default http://127.0.0.1:9743/), started with BIRD_DEMO_DELAY=4 (see render.js)
//   BIRD_URL_SLOW the same server with BIRD_DEMO_DELAY=16 (default http://127.0.0.1:9744/), for the Colibri scene
//   RESP_WORK    working folder (default: $TMPDIR/bird-responsable); frames land in RESP_WORK/cap-<lang>/<scene>/
//   FILM_LANG    fr (default) or en: the app's language, and the requests typed in that language
//
// How it is filmed: Chromium at 1440 x 900 CSS px, device scale 2 (2880 x 1800 frames), the page clock on Chromium's
// virtual time. Each output frame advances the page by exactly 1/30 s, then is captured, so the app's own animations
// play at their true speed however slow the capture is. The demo server answers in real time, its scripted pauses
// slowed by BIRD_DEMO_DELAY to match the capture pace. Never started with --demo-energy: the film shows no figure of
// energy, water or emissions.
// Everything on screen is the real app: the requests go through the real composer, the answers, the Mode Réflexion
// menu and header, the agent board, the Empreinte page, the Bird local panel and the welcome card are what the app
// and its demo backend draw. Retouches, all listed here and in README.md:
//   - a mouse pointer drawn by the compositor (film.html; headless Chromium has none), at the positions of the real
//     mouse events, recorded frame by frame (meta.json « cursor », « clicks »);
//   - the demo's counters hidden: the live « 1 s, 2 s » (.live-time), the agent board's clocks (.crew-time,
//     .crew-now-time), the steps' times (.steps-time, .step-status .num), the token / time receipt under each answer
//     (.receipt-fold), the « scripté » tags (.tag-scripted). The server is slowed for the capture: these numbers would
//     show the capture's pace, not Bird's, and the campaign shows no speed or energy figure;
//   - in the Empreinte scene only (« fp »), the receipt is shown, and every value of the receipt and of the Empreinte
//     page is blurred (filter: blur): tokens, seconds, energy, the table's « Valeur » column, the chart's labels.
//     Names of the sources and their licences stay readable;
//   - the morning brief's demo headlines (fictional, example.org) blurred, as in ../bird-film/;
//   - the round scroll-to-end button (#btn-jump) and the home's demo line (#demo-note) hidden: the film's own overlay
//     « Interface réelle · scénario de démonstration » is on every app shot;
//   - scrollbars hidden (Chromium's --hide-scrollbars).
const { chromium } = require("playwright");
const fs = require("fs");
const os = require("os");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9743/";
// a second demo server, its pauses slowed further (BIRD_DEMO_DELAY=16), for the one scene whose live line is short
const URL_SLOW = process.env.BIRD_URL_SLOW || "http://127.0.0.1:9744/";
const WORK = process.env.RESP_WORK || path.join(os.tmpdir(), "bird-responsable");
const LANG = process.env.FILM_LANG === "en" ? "en" : "fr";
const FPS = 30;
const W = 1440;
const H = 900;
const CSV = path.join(__dirname, "..", "bird-film", "assets", "ventes-2025.csv");

// --------------------------------------------------------------------------- page retouches

const STYLE = `
  /* the demo's clocks and receipts (slowed for the capture: not Bird's speed; no figure of speed or energy) */
  .live-time, .crew-time, .crew-now-time, .steps-time, .step-status .num, .receipt-fold, .tag-scripted { display: none !important; }
  /* the round « Aller à la fin » button (it only floats over the answer); the home's demo line: the film's overlay
     « Interface réelle · scénario de démonstration » says it on every app shot */
  #btn-jump, #demo-note { display: none !important; }
  /* the morning brief's fictional headlines (the card marks them « Exemples fictifs ») */
  .brief-item > :not(.brief-item-meta) { filter: blur(6px) !important; }
`;
// the Empreinte scene: the receipt stays, every value is blurred (the names of the sources and licences stay legible)
const STYLE_FP = STYLE.replace(".receipt-fold, ", "") + `
  .receipt-chip-text, .receipt-main, .receipt-chips, .receipt-detail, .receipt .num,
  #scroll .num, .fp-hero-value, .fp-hero-sub, .fp-fig-value, .fp-fig-sub, .fp-chart-svg text, .chart-scale, .fp-table td:nth-child(2),
  .fp-vs-value, .fp-vs-times, .fp-vs-saved, .fp-art-rvalue, .fp-axis, .fp-chart-svg, .fp-method > p,
  .film-blur { filter: blur(9px) !important; }
  /* the story items about the graphics card: out of the film (no hardware on screen) */
  .film-hide { visibility: hidden !important; }
`;

function init([style, lang, welcomed]) {
  try {
    localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed }));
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

// --------------------------------------------------------------------------- the director (as global/capture.js)

const ease = (x) => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2);

class Director {
  constructor(page, cdp, dir) {
    Object.assign(this, { page, cdp, dir, n: 0, marks: {}, cursor: [], clicks: [], mouse: { x: W * 0.72, y: H * 0.78 } });
    this.seed = 7; // a fixed seed: the same film every time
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
    const bend = (this.rand() - 0.5) * 0.18; // a slight arc, as a hand moves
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
  /** scroll `scroller` so `sel` sits `at` (0 top .. 1 bottom) of the view, eased over `sec`. */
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

// these run in the page (page.evaluate): self-contained
const busy = () => {
  const b = document.getElementById("btn-stop");
  return !!b && !b.hidden && b.offsetParent !== null && getComputedStyle(b).visibility !== "hidden";
};
const idle = () => {
  const b = document.getElementById("btn-stop");
  return !b || b.hidden || b.offsetParent === null || getComputedStyle(b).visibility === "hidden";
};
// the live line names the bird the server announced (« Bird prend son vol en Colibri… »)
const flying = () => {
  const t = document.querySelectorAll(".turn-bird");
  const last = t[t.length - 1];
  return !!last && /(prend son vol|taking flight)/.test(last.innerText);
};
// the first words of the answer are on screen
const writing = () => {
  const t = document.querySelectorAll(".turn-bird");
  const last = t[t.length - 1];
  const md = last && last.querySelector(".md, .answer, .bird-text");
  return !!md && md.innerText.trim().length > 0;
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
async function ask(d, text, max = 120) {
  await prompt(d, text);
  await send(d);
  await answered(d, max);
}
const canvasOpen = () => {
  const c = document.querySelector(".cv-body");
  return !!c && c.offsetWidth > 0;
};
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

// --------------------------------------------------------------------------- the requests, in both languages

const P = {
  fr: {
    colibri: "Merci pour l'envoi !",
    hirondelle: "Réponds à Camille : son offre nous convient, demande-lui le délai et les conditions de paiement",
    faucon: "Un abonnement à 14,90 € par mois ou 149 € par an, lequel est le moins cher ?",
    agent: "Fais une recherche approfondie sur la filière hydrogène vert en France",
    plan: "Prépare une présentation sur notre plan de sobriété numérique et un mail pour l'équipe",
    brief: "Fais-moi mon brief du matin à Lyon",
    chart: "Fais un graphique en barres de ces ventes.",
    route: "Itinéraire de Nantes à Saint-Nazaire",
    slides: "Prépare une présentation sur le lancement de notre newsletter interne",
  },
  en: {
    colibri: "Thanks for sending it!",
    hirondelle: "Reply to Camille: her offer works for us, ask her for the lead time and payment terms",
    faucon: "A subscription at $14.90 a month or $149 a year, which is cheaper?",
    agent: "Do a deep research on the green hydrogen industry in France",
    plan: "Prepare a presentation on our digital sobriety plan and an email for the team",
    brief: "Give me my morning brief for Lyon",
    chart: "Make a bar chart of these sales.",
    route: "Route from Nantes to Saint-Nazaire",
    slides: "Prepare a presentation on the launch of our internal newsletter",
  },
}[LANG];

// --------------------------------------------------------------------------- scenes

const SCENES = {
  // Mode Réflexion: the composer's menu, the pointer down the five birds, then resting on « Auto »
  menu: {
    async run(d) {
      d.mouse = { x: 1100, y: 640 };
      await d.page.mouse.move(1100, 640);
      await d.wait(0.3);
      await d.click("#rf-button", 0.8);
      await d.wait(0.35);
      await d.mark("open", "#rf-menu");
      for (const k of ["colibri", "hirondelle", "faucon", "chouette", "albatros"]) {
        await d.moveTo(`.rf-opt[data-level="${k}"]`, 0.42);
        await d.mark(k);
        await d.wait(0.18);
      }
      await d.moveTo('.rf-opt[data-level="auto"]', 0.7);
      await d.mark("auto", "#rf-menu");
      await d.wait(1.4);
      await d.mark("end");
    },
  },

  // Colibri, chosen by Bird in Auto: the live line « Bird prend son vol en Colibri… »; the edit stops before the
  // answer's words (the demo's welcome text, not a reply to a thank-you)
  colibri: {
    slow: true, // the live line lasts 0.4 s of the demo's script: on the slower server, long enough to be read
    async run(d) {
      await prompt(d, P.colibri);
      await send(d);
      await d.until(flying, null, 10, "flying");
      await d.mark("flying");
      await d.until(writing, null, 20, "writing");
      await d.mark("writing");
      await answered(d);
      await d.wait(0.5);
      await d.mark("end");
    },
  },

  // Hirondelle: the live line names it while Bird reasons, then the draft, « Rien n'a été envoyé »
  hirondelle: {
    async run(d) {
      await prompt(d, P.hirondelle);
      await send(d);
      await d.until(flying, null, 10, "flying");
      await d.mark("flying");
      await answered(d);
      await d.wait(0.3);
      await d.scrollTo(".turn-bird .card-note", 0.8, 1.0);
      await d.mark("draft", ".turn-bird .card-note");
      await d.wait(1.4);
      await d.mark("end");
    },
  },

  // Faucon: « Bird a pris son vol en Faucon · Précis », opened on its checks
  faucon: {
    async run(d) {
      await prompt(d, P.faucon);
      await send(d);
      await d.until(flying, null, 10, "flying");
      await d.mark("flying");
      await answered(d);
      await d.wait(0.4);
      await d.mark("head", ".turn-bird .rf-flight");
      await d.click(".turn-bird .rf-flight > summary", 0.6);
      await d.wait(0.5);
      await d.mark("checks", ".turn-bird .rf-flight");
      await d.moveTo([1330, 470], 0.5);
      await d.wait(1.6);
      await d.mark("end");
    },
  },

  // Mode Agent: a deep research, the team board live; the demo's pages are fictional. The edit stops before the
  // board folds into its summary line (which states the run's duration)
  agent: {
    async run(d) {
      await prompt(d, P.agent);
      await send(d);
      await d.until(() => !!document.querySelector(".crew-board, [data-crew-now]"), null, 30, "board");
      await d.mark("board", ".crew-board, .turn-bird [data-crew-now]");
      await d.until(() => !document.querySelector("[data-crew-now]"), null, 120, "board folded");
      await d.mark("folded");
      await answered(d, 180);
      await d.wait(0.4);
      await d.mark("end");
    },
  },

  // Empreinte: the receipt under an answer (values blurred), then the Empreinte page (values blurred), its method
  // table (sources and licences legible) and the « Conçu en France » card of « Pourquoi les petits modèles »
  fp: {
    style: STYLE_FP,
    async run(d) {
      await ask(d, P.hirondelle);
      // the suggestion chips arrive after the answer and push the receipt down: wait for them, then scroll
      await d.until(() => !!document.querySelector(".turn-bird .chips-row:not(.chips-ghost) .mchip"), null, 6, "suggestions");
      await d.wait(0.6);
      await d.scrollTo(".turn-bird .receipt-chip", 0.55, 0.9);
      await d.click(".turn-bird .receipt-chip", 0.7);
      await d.wait(0.2);
      // the receipt opens under the dock: the conversation follows it
      await d.scrollTo(".turn-bird .receipt-fold", 0.62, 0.7);
      await d.mark("receipt", ".turn-bird .receipt-fold");
      await d.moveTo([1330, 470], 0.5);
      await d.wait(1.4);
      // then the whole Empreinte page, from the sidebar
      const nav = await d.page.evaluate(() => {
        const a = [...document.querySelectorAll("nav a, nav button, aside a, aside button")].find((b) => /^(Empreinte|Footprint)$/.test(b.textContent.trim()));
        if (!a) return null;
        a.classList.add("film-more");
        return true;
      });
      if (!nav) throw new Error("no « Empreinte » in the sidebar");
      await d.click(".film-more", 0.9);
      await d.wait(0.6);
      await d.mark("page");
      await d.moveTo([1330, 520], 0.6);
      await d.wait(1.6);
      // the folds « Pourquoi les petits modèles sont l'avenir » and « Méthode et sources », opened in place
      await d.page.evaluate(() => {
        document.querySelectorAll("details.fp-fold").forEach((x) => (x.open = true));
        // no hardware on screen: the story items that speak of the graphics card are hidden; the table rows that
        // compare with a large assistant (another AI, by its source) are blurred
        for (const it of document.querySelectorAll(".fp-story-item"))
          if (/carte graphique|GPU|graphics card/i.test(it.textContent)) it.classList.add("film-hide");
        for (const tr of document.querySelectorAll(".fp-table tr"))
          if (/Grand assistant|large assistant|samaltman|google/i.test(tr.textContent)) tr.classList.add("film-blur");
      });
      await d.wait(0.2);
      await d.scrollTo(".fp-story-fr", 0.45, 1.6);
      await d.mark("fr", ".fp-story-fr");
      await d.wait(1.6);
      // the method table, on the grid rows (RTE, Ember): the values blurred, the sources and licences legible
      await d.page.evaluate(() => {
        const rows = [...document.querySelectorAll(".fp-table tr")];
        const r = rows.find((x) => /RTE/.test(x.textContent));
        if (r) r.classList.add("film-row");
      });
      await d.scrollTo(".fp-table .film-row", 0.3, 1.6);
      await d.mark("table", ".fp-table .film-row");
      await d.mark("tablebox", ".fp-table");
      await d.wait(1.8);
      await d.mark("end");
    },
  },

  // Bird local: the model settings, the « Bird local · bêta » tile chosen, its panel (install in one command; the
  // manual install, with its commands, stays folded)
  local: {
    hash: "#reglages-modele",
    // the install command (a terminal line) stays out of the film: blurred, as the note says
    style: STYLE + ".local-cmd { filter: blur(9px) !important; }",
    async run(d) {
      await d.page.evaluate(() => {
        const tile = [...document.querySelectorAll(".mode-local")][0];
        tile && tile.scrollIntoView({ block: "start" });
        document.querySelector("#scroll").scrollTop -= 110;
      });
      d.mouse = { x: 1250, y: 650 };
      await d.page.mouse.move(1250, 650);
      await d.wait(0.6);
      await d.mark("tile", ".mode-local");
      await d.mark("card", ".mode-local");
      await d.click(".mode-local", 0.9);
      await d.wait(0.5);
      await d.mark("open", ".local-panel");
      await d.moveTo([1300, 560], 0.6);
      await d.wait(2.4);
      await d.mark("end");
    },
  },

  // the welcome card, as a first visit shows it: « Conçu en France », Bird's credo, Léger · Où vous voulez · Transparent
  welcome: {
    welcomed: false,
    async run(d) {
      d.mouse = { x: 1250, y: 700 };
      await d.page.mouse.move(1250, 700);
      await d.mark("dialog", "dialog.welcome");
      await d.wait(0.4);
      await d.moveTo(".w-values li:nth-child(1)", 0.8);
      await d.wait(0.4);
      await d.moveTo(".w-values li:nth-child(2)", 0.6);
      await d.wait(0.4);
      await d.moveTo(".w-values li:nth-child(3)", 0.6);
      await d.wait(1.2);
      await d.mark("end");
    },
  },

  // a task plan: one request, two deliverables (a deck and a mail), the checklist ticking, nothing sent
  plan: {
    async run(d) {
      await prompt(d, P.plan);
      await send(d);
      await d.until(() => !!document.querySelector(".tplan"), null, 20, "plan");
      await d.mark("plan", ".tplan");
      await d.until(canvasOpen, null, 40, "canvas");
      await d.mark("canvas");
      await answered(d);
      await d.wait(0.4);
      await d.scrollTo(".turn-bird .card-note", 0.85, 1.4);
      await d.mark("draft", ".turn-bird .card-note");
      await d.wait(1.4);
      await d.mark("end");
    },
  },

  // the morning brief (recorded weather, calendar and ECB rates; demo headlines blurred)
  brief: {
    async run(d) {
      await ask(d, P.brief);
      await d.wait(0.3);
      await d.scrollTo(".widget-brief", 0.0, 1.0);
      await d.mark("card", ".widget-brief");
      await d.wait(1.2);
      await d.scrollTo(".widget-brief .brief-list", 0.6, 1.4);
      await d.mark("news", ".widget-brief .brief-list");
      await d.wait(1.0);
      await d.mark("end");
    },
  },

  // a chart from the user's own file (../bird-film/assets/ventes-2025.csv)
  chart: {
    async run(d) {
      d.page.once("filechooser", (fc) => fc.setFiles(CSV));
      await d.click("#btn-attach", 0.8);
      await d.until(() => /ventes-2025/.test(document.body.innerText), null, 10, "chip");
      await d.wait(0.5);
      await prompt(d, P.chart);
      await send(d);
      await answered(d);
      await d.wait(0.5);
      await d.scrollTo(".dk-card", 0.0, 1.2);
      await d.mark("card", ".dk-card");
      await d.scrollTo(".dk-card .chart-card", 0.35, 0.9);
      await d.mark("chart", ".dk-card .chart-card");
      await d.moveTo([1330, 300], 0.5);
      await d.wait(2.0);
      await d.mark("end");
    },
  },

  // a route on the map (recorded open data)
  route: {
    async run(d) {
      await ask(d, P.route);
      await d.wait(0.4);
      await d.scrollTo(".widget-route", 0.0, 1.3);
      await d.mark("card", ".widget-route");
      await d.wait(2.0);
      await d.mark("end");
    },
  },

  // a deck: the canvas opens, the slides arrive one by one, then a walk down them
  slides: {
    async run(d) {
      await prompt(d, P.slides);
      await send(d);
      await d.until(canvasOpen, null, 30, "canvas");
      await d.mark("canvas");
      await answered(d);
      await d.wait(0.4);
      await d.mark("built");
      await canvasScroll(d, 0.35, 1.2);
      await d.mark("mid");
      await canvasScroll(d, 0.75, 1.2);
      await d.wait(0.5);
      await d.mark("end");
    },
  },
};

// --------------------------------------------------------------------------- run

async function film(browser, name) {
  const sc = SCENES[name];
  const dir = path.join(WORK, `cap-${LANG}`, name);
  fs.rmSync(dir, { recursive: true, force: true });
  fs.mkdirSync(dir, { recursive: true });
  // no timezone or colour-scheme emulation: with virtual time they stall the compositor (screenshots never return)
  const ctx = await browser.newContext({ viewport: null, locale: LANG === "en" ? "en-GB" : "fr-FR" });
  await ctx.addInitScript(init, [process.env.FILM_BARE ? "" : sc.style || STYLE, LANG, sc.welcomed !== false]);
  const page = await ctx.newPage();
  await page.goto((sc.slow ? URL_SLOW : URL) + (sc.hash || ""), { waitUntil: "networkidle" });
  await page.waitForTimeout(1400);
  await page.mouse.move(W * 0.72, H * 0.78);
  const cdp = await ctx.newCDPSession(page);
  await cdp.send("Emulation.setVirtualTimePolicy", { policy: "pause" });
  const d = new Director(page, cdp, dir);
  const t0 = Date.now();
  await d.wait(0.3);
  await d.mark("start");
  await sc.run(d);
  await d.wait(0.2);
  // the chat column's free band, between the top bar and the message dock: the edit's cameras stay inside it
  d.marks.band = { f: d.n, t: d.n / FPS, rect: await d.page.evaluate(() => {
    const top = document.querySelector("header.top");
    const dock = document.getElementById("dock");
    const db = dock && dock.offsetParent ? Math.round(dock.getBoundingClientRect().top) : 900;
    return [top ? Math.round(top.getBoundingClientRect().bottom) : 57, db];
  }) };
  fs.writeFileSync(path.join(dir, "meta.json"), JSON.stringify({ name, lang: LANG, fps: FPS, frames: d.n, size: [W, H], scale: 2, marks: d.marks, cursor: d.cursor, clicks: d.clicks }, null, 1));
  console.log(`${LANG}/${name}: ${d.n} frames (${(d.n / FPS).toFixed(1)} s) in ${((Date.now() - t0) / 1000).toFixed(0)} s`);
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
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
