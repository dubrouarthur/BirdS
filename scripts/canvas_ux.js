// Canvas UX checks (docs/measures/canvas-ux-2026-12-02.md): a deck, a document and a sheet from the demo server at
// 360x760 (touch), 1024, 1100 and 1440 wide, light and dark. For each: the screenshots (look at them) and a few
// numbers read in the page — the slide number of each toolbar against its slide's footer, the header's title and
// kind widths, the chat composer's width with « Agrandir », buttons always visible on the slides, the presenter's
// slide box on a phone, the version list, the sheet's add buttons, the theme swatch size, the « prête » toast over
// the card.
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9583 &
//   BIRD_URL=http://127.0.0.1:9583/ SHOTS=/tmp/cvux [ONLY=deck,doc] [SIZES=360,1440] node scripts/canvas_ux.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
const URL = process.env.BIRD_URL || "http://127.0.0.1:9583/";
const OUT = process.env.SHOTS || "/tmp/cvux";
const ONLY = (process.env.ONLY || "").split(",").filter(Boolean);
const SIZES = (process.env.SIZES || "360,1024,1100,1440").split(",").map(Number);
const SCHEMES = (process.env.SCHEMES || "light,dark").split(",");
fs.mkdirSync(OUT, { recursive: true });

const ASK = {
  deck: "Fais une présentation sur le vélo en ville",
  doc: "Rédige un rapport sur la sobriété numérique au bureau",
  sheet: "Crée un fichier Excel de suivi de budget mensuel",
};

async function mk(browser, w, scheme) {
  const phone = w < 600;
  const ctx = await browser.newContext({
    viewport: { width: w, height: phone ? 760 : 800 },
    colorScheme: scheme,
    isMobile: phone,
    hasTouch: phone,
    deviceScaleFactor: 1,
  });
  const p = await ctx.newPage();
  const errs = [];
  p.on("pageerror", (e) => errs.push(String(e)));
  await p.addInitScript(() => {
    try {
      if (!sessionStorage.getItem("a")) {
        localStorage.clear();
        localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true }));
      }
      sessionStorage.setItem("a", "1");
    } catch {}
  });
  await p.goto(URL);
  await p.waitForTimeout(900);
  return { ctx, p, errs };
}

async function ask(p, q) {
  await p.locator("#composer-input").fill(q);
  await p.locator("#btn-send").click();
  try {
    await p.waitForFunction(() => !document.querySelector("#btn-stop") || document.querySelector("#btn-stop").hidden, null, {
      timeout: 60000,
    });
  } catch {}
  await p.waitForTimeout(2500);
}

const MEASURE = () => {
  const box = (sel) => {
    const e = document.querySelector(sel);
    if (!e) return null;
    const r = e.getBoundingClientRect();
    return Math.round(r.width);
  };
  const vis = (e) => {
    const r = e.getBoundingClientRect();
    const s = getComputedStyle(e);
    // an ancestor's opacity counts too (the desktop toolbars fade their groups in on hover)
    const seen = e.checkVisibility ? e.checkVisibility({ opacityProperty: true, visibilityProperty: true }) : true;
    return seen && r.width > 0 && r.height > 0 && s.visibility !== "hidden" && +s.opacity > 0.05 && s.pointerEvents !== "none";
  };
  const slides = [...document.querySelectorAll(".cv .cv-slide-wrap")].map((w) => ({
    tool: w.querySelector(".cv-block-n")?.textContent || null,
    foot: (w.querySelector(".cv-slide-foot span:last-child")?.textContent || "").trim() || null,
  }));
  const toolBtns = [...document.querySelectorAll(".cv .cv-block-tools button, .cv .cv-doc-tools button")].filter(vis).length;
  const sw = document.querySelector(".cv .cv-swatch");
  const toast = document.querySelector(".toast");
  const card = document.querySelector(".cv-card");
  let toastOverCard = false;
  if (toast && card && vis(toast)) {
    const a = toast.getBoundingClientRect();
    const b = card.getBoundingClientRect();
    toastOverCard = a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;
  }
  return {
    panel: box(".cv"),
    title: box(".cv-title"),
    kindH: Math.round(document.querySelector(".cv-kind")?.getBoundingClientRect().height || 0),
    composer: box("#composer-input") ,
    topTitle: box(".topbar-title, #conv-title, .top-title"),
    slides: slides.slice(0, 4),
    toolBtnsVisible: toolBtns,
    swatch: sw ? Math.round(sw.getBoundingClientRect().width) : null,
    toastOverCard,
    hscroll: document.documentElement.scrollWidth > innerWidth + 1,
  };
};

async function openCanvas(p) {
  if (await p.locator(".cv:not([hidden])").count()) return;
  const b = p.locator(".cv-card-open").last();
  if (await b.count()) await b.click();
  await p.waitForTimeout(800);
}

(async () => {
  const browser = await chromium.launch();
  for (const kind of Object.keys(ASK)) {
    if (ONLY.length && !ONLY.includes(kind)) continue;
    for (const w of SIZES)
      for (const scheme of SCHEMES) {
        const { ctx, p, errs } = await mk(browser, w, scheme);
        const tag = `${kind}-${w}-${scheme}`;
        try {
          await ask(p, ASK[kind]);
          const before = await p.evaluate(MEASURE); // the toast, if any, over the card
          await p.screenshot({ path: path.join(OUT, `${tag}-0chat.png`) });
          await openCanvas(p);
          await p.screenshot({ path: path.join(OUT, `${tag}-1open.png`) });
          const m = await p.evaluate(MEASURE);
          m.toastOverCard = before.toastOverCard;
          if (w > 1000 && (await p.locator(".cv-wide").isVisible().catch(() => false))) {
            await p.locator(".cv-wide").click();
            await p.waitForTimeout(400);
            const big = await p.evaluate(MEASURE);
            m.wide = { panel: big.panel, composer: big.composer, topTitle: big.topTitle };
            await p.screenshot({ path: path.join(OUT, `${tag}-2wide.png`) });
            await p.locator(".cv-wide").click();
            await p.waitForTimeout(300);
          }
          if (w < 600) {
            const more = p.locator(".cv-head .cv-more");
            if (await more.isVisible()) {
              await more.click();
              await p.waitForTimeout(300);
              await p.screenshot({ path: path.join(OUT, `${tag}-2more.png`) });
              await p.keyboard.press("Escape");
              await p.waitForTimeout(200);
            }
            if (kind === "deck") {
              await p.locator(".cv-slide-wrap .cv-slide").nth(2).click();
              await p.waitForTimeout(600);
              const r = await p.evaluate(() => {
                const s = document.querySelector(".cv-present-slide")?.getBoundingClientRect();
                return s && { left: Math.round(s.left), right: Math.round(s.right), top: Math.round(s.top), bottom: Math.round(s.bottom) };
              });
              m.present = r;
              await p.screenshot({ path: path.join(OUT, `${tag}-3present.png`) });
              await p.keyboard.press("Escape");
            }
          }
          console.log(tag, JSON.stringify(m), errs.length ? `errs=${errs.slice(0, 2)}` : "");
        } catch (e) {
          console.log("ERR", tag, String(e).slice(0, 300));
        }
        await ctx.close();
      }
  }
  await browser.close();
})();
