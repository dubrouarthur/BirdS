// Bird Academy: every widget of the registry mounted with its default props, on a real Academy page (same CSP, same
// stylesheet), to look at them all before a course uses them. One picture per widget, light or dark.
//
//   .venv/bin/python scripts/academy_demo.py --port 9281 &
//   BIRD_URL=http://127.0.0.1:9281 SHOTS=docs/screenshots/academy/widgets THEME=dark node scripts/academy_gallery.js
//
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const pw = require("playwright");
const fs = require("fs");
const path = require("path");

const BASE = (process.env.BIRD_URL || "http://127.0.0.1:9281").replace(/\/$/, "");
const SHOTS = process.env.SHOTS || path.join(process.cwd(), "academy-gallery");
const THEME = process.env.THEME || "light";
const WIDTH = Number(process.env.WIDTH || 1280);

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  const browser = await pw.chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: WIDTH, height: 900 }, colorScheme: THEME, reducedMotion: "reduce" });
  await ctx.addInitScript((th) => localStorage.setItem("bird.prefs", JSON.stringify({ theme: th })), THEME);
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  await page.goto(`${BASE}/academie/decouvrir/une-idee`, { waitUntil: "networkidle" });
  await page.waitForFunction(() => document.documentElement.classList.contains("ac-ready"));
  const keys = await page.evaluate(async () => {
    const base = document.querySelector('script[type="module"]').src.replace(/js\/app\.js$/, "");
    const { REGISTRY, mountWidget } = await import(`${base}widgets/index.js`);
    const { translator } = await import(`${base}js/i18n.js`);
    const { art } = await import(`${base}js/art.js`);
    const sources = await (await fetch(`${base}sources.json`)).json();
    const main = document.getElementById("ac");
    main.replaceChildren();
    document.getElementById("ac-head").style.setProperty("position", "static");
    const out = [];
    for (const key of Object.keys(REGISTRY)) {
      const box = document.createElement("section");
      box.className = "ac-widget";
      box.dataset.key = key;
      const title = document.createElement("p");
      title.className = "ac-widget-k";
      title.textContent = key;
      const host = document.createElement("div");
      box.append(title, host);
      const wrap = document.createElement("div");
      wrap.className = "ac-article";
      wrap.append(box);
      main.append(wrap);
      let pledges = [];
      const ok = await mountWidget(host, key, {}, { lang: "fr", t: translator("fr"), sources, art: (n, o = {}) => art(n, { lang: "fr", ...o }),
        pledges: () => pledges, savePledges: (l) => (pledges = l) });
      out.push([key, ok, host.textContent.includes("null") || host.textContent.includes("undefined") || host.textContent.includes("NaN")]);
    }
    return out;
  });
  for (const [key, ok, odd] of keys) {
    console.log(`${ok ? "ok  " : "FAIL"} ${odd ? "ODD " : "    "} ${key}`);
    await page.locator(`[data-key="${key}"]`).screenshot({ path: path.join(SHOTS, `${key}-${THEME}.png`) });
  }
  console.log(errors.length ? `errors: ${errors.join(" | ")}` : "no page error");
  await browser.close();
})();
