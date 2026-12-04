// The owner's four-turn mail exchange (04/12/2026), replayed on the demo server: each change to the draft shows its
// next version (« Version n », earlier versions folded under it), the signature field, the mail's own chips, and no
// request to a third party. 1440 px and 360 px, light and dark. docs/measures/email-followups-2026-12-04.md.
//
//   .venv/bin/python scripts/serve.py --demo --port 9377 &
//   node scripts/email_followups_shots.js http://127.0.0.1:9377/ /tmp/email-shots
//
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");
const fs = require("fs");

const URL = process.argv[2] || "http://127.0.0.1:9377/";
const OUT = process.argv[3] || "email-shots";
const ASKS = [
  "Rédige un mail pour décaler la réunion de lundi à mardi",
  "dis lui aussi qu'il faudra apporter des pains au chocolat",
  "fais lui une blague",
  "fais lui une blague",
];
const SIZES = [["desk", { width: 1440, height: 900 }], ["m360", { width: 360, height: 780 }]];
const ONLY = (process.env.ONLY || "").split(",").filter(Boolean);
const last4 = (p) => p.locator(".turn-bird").last();

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const launch = () => chromium.launch({ args: ["--disable-dev-shm-usage", "--single-process", "--no-zygote"] });
  for (const [tag, viewport] of SIZES) {
    for (const theme of ["light", "dark"]) {
      const name = `${tag}-${theme}`;
      if (ONLY.length && !ONLY.includes(name)) continue;
      const b = await launch(); // one browser per run: with --single-process, closing a context ends it
      const ctx = await b.newContext({ viewport, locale: "fr-FR", colorScheme: theme });
      await ctx.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true })));
      const p = await ctx.newPage();
      const outside = [];
      const errors = [];
      p.on("pageerror", (e) => errors.push(String(e)));
      p.on("request", (r) => {
        const u = new globalThis.URL(r.url());
        if (!["127.0.0.1", "localhost"].includes(u.hostname) && !/^(data|blob):/.test(u.protocol)) outside.push(r.url());
      });
      await p.goto(URL);
      await p.waitForTimeout(1500);
      const rows = [];
      for (const [i, ask] of ASKS.entries()) {
        await p.locator("#composer-input").fill(ask);
        await p.locator("#btn-send").click();
        await p.waitForFunction((n) => document.querySelectorAll(".turn-bird").length >= n
          && !document.querySelector('.turn-bird[aria-busy="true"]'), i + 1, { timeout: 120000 }).catch(() => {});
        await p.waitForTimeout(1800);
        const last = p.locator(".turn-bird").last();
        const card = last.locator(".email-card");
        const row = {
          turn: i + 1,
          card: await card.count(),
          version: (await card.count()) ? await card.getAttribute("data-version") : null,
          body: (await card.count()) ? (await card.locator(":scope > .email-body").innerText()).slice(-160) : null,
          sign: await card.locator(".email-sign-input").count(),
          // the signature typed on version 1 stays on the next versions (review 04/12/2026)
          signValue: await card.locator(".email-sign-input").inputValue().catch(() => null),
          answer: (await last.locator(".answer, .md, .bubble").first().innerText().catch(() => "")).slice(0, 160),
          chips: await last.locator(".chips-row .mchip-text").allInnerTexts().catch(() => []),
          note: (await card.count()) ? await card.locator(".card-note").innerText() : null,
        };
        rows.push(row);
        if (i === 0) await card.locator(".email-sign-input").fill("Camille Martin").catch(() => {});
        console.log(name, JSON.stringify(row));
      }
      // the last card: its signature carried from version 1 (never typed again), the earlier versions opened
      const card = p.locator(".turn-bird").last().locator(".email-card");
      const href = await card.locator("a[data-mailto]").getAttribute("href").catch(() => "");
      // the head of the last card (subject, « Version 4 », recipient) under its answer, then its foot (signature,
      // earlier versions, actions, chips)
      await last4(p).evaluate((el) => el.scrollIntoView({ block: "start" })).catch(() => {});
      await p.waitForTimeout(400);
      await p.screenshot({ path: `${OUT}/${name}-head.png` });
      await card.locator(".email-versions > summary").click().catch(() => {});
      await p.waitForTimeout(400);
      await card.locator(".email-versions").evaluate((el) => el.scrollIntoView({ block: "center" })).catch(() => {});
      await p.waitForTimeout(400);
      await p.screenshot({ path: `${OUT}/${name}-versions.png` });
      await p.locator(".turn-bird").last().locator(".card-actions").evaluate((el) => el.scrollIntoView({ block: "center" })).catch(() => {});
      await p.waitForTimeout(400);
      await p.screenshot({ path: `${OUT}/${name}-page.png` });
      // the whole exchange, for the record
      await p.screenshot({ path: `${OUT}/${name}-full.png`, fullPage: true }).catch(() => {});
      const overflow = await p.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
      const signCarried = rows.slice(1).every((r) => r.signValue === "Camille Martin");
      const summary = { name, rows, signCarried, signedMailto: /Camille%20Martin/.test(href || ""), overflow, outside, errors };
      fs.writeFileSync(`${OUT}/${name}.json`, JSON.stringify(summary, null, 2));
      console.log(JSON.stringify({ name, signCarried, signedMailto: summary.signedMailto, overflow, outside: outside.length, errors }));
      await b.close();
    }
  }

})();
