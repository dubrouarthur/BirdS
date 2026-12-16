// Chat audit 4 (2026-12-03): the first screen fits a laptop, the sign-up card is the only content at the day's limit,
// « Se connecter » sits in the top bar, the sidebar says when conversations are archived, the « / » menu speaks
// French, an English visitor gets an English first frame, a time question gets the time, an entity's chips read well,
// the footprint's labels stay in their card, a phone's toast never covers the drawer's controls, an image too small
// says the real rule, a long conversation is drawn in slices, messages carry their language. On the demo server.
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9600 &
//   BIRD_URL=http://127.0.0.1:9600/ SHOTS=/tmp/shots node tests/e2e/chat_audit4.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9600/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
fs.mkdirSync(SHOTS, { recursive: true });
let failed = 0;
function check(cond, what) {
  if (!cond) {
    failed += 1;
    console.log(`  FAIL ${what}`);
  } else console.log(`  ok  ${what}`);
}

const VARIANTS = [
  [1280, 800, "light"],
  [1280, 800, "dark"],
  [360, 740, "light"],
  [360, 740, "dark"],
];

async function open(browser, [w, h, scheme], { locale = "fr-FR", prefs = { welcomed: true }, ls = {}, hash = "" } = {}) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, colorScheme: scheme, locale, isMobile: w < 500, hasTouch: w < 500 });
  await ctx.addInitScript(
    ([p, extra]) => {
      if (sessionStorage.getItem("__seeded")) return;
      sessionStorage.setItem("__seeded", "1");
      if (p) localStorage.setItem("bird.prefs", JSON.stringify(p));
      for (const [k, v] of Object.entries(extra)) localStorage.setItem(k, v);
    },
    [prefs, ls],
  );
  const p = await ctx.newPage();
  p.errors = [];
  p.external = [];
  p.on("pageerror", (e) => p.errors.push(String(e)));
  p.on("request", (r) => {
    const u = r.url();
    if (!u.startsWith(URL) && !u.startsWith("data:") && !u.startsWith("blob:")) p.external.push(u);
  });
  p.tag = `${w}-${scheme}`;
  p.shot = (name) => p.screenshot({ path: path.join(SHOTS, `${name}-${p.tag}.png`) });
  p.ctx = ctx;
  await p.goto(URL + hash, { waitUntil: "networkidle" });
  await p.waitForTimeout(700);
  return p;
}
async function close(p) {
  check(!p.errors.length, `${p.tag}: no page error ${p.errors.slice(0, 2).join(" | ")}`);
  check(!p.external.length, `${p.tag}: no third-party request ${p.external.slice(0, 2).join(" ")}`);
  await p.ctx.close();
}
const rect = (p, sel) => p.evaluate((s) => {
  const el = document.querySelector(s);
  if (!el || el.hidden || !el.getClientRects().length) return null;
  const r = el.getBoundingClientRect();
  return { top: r.top, bottom: r.bottom, left: r.left, right: r.right, width: r.width, height: r.height };
}, sel);
async function ask(p, words) {
  await p.fill("#composer-input", words);
  await p.click("#btn-send"); // Enter is a new line on a touch keyboard
  await p.waitForTimeout(400);
  await p.waitForFunction(() => { const s = document.querySelector("#btn-stop"); return !s || s.hidden; }, null, { timeout: 30000 });
  await p.waitForTimeout(1500);
}

(async () => {
  const browser = await chromium.launch();
  for (const v of VARIANTS) {
    const [w] = v;
    console.log(`== ${w}-${v[2]}`);

    // 1. the home screen: the « Bird local » line ends above the message box (a 1280 × 800 laptop)
    {
      const p = await open(browser, v);
      const strip = await rect(p, "#local-strip");
      const dock = await rect(p, "#dock");
      // UI/UX batch B: the line sits under the message box, with the chips, never over it
      const box = await rect(p, "#composer");
      if (w > 900) check(!strip || !box || strip.top >= box.bottom - 1, `home: local strip (${strip?.top}) under the message box (${box?.bottom})`);
      await p.shot("home");
      // the « / » menu in French
      await p.fill("#composer-input", "/");
      await p.waitForTimeout(300);
      const names = await p.locator("#slash-list .slash-name").allInnerTexts();
      check(names.includes("/meteo") && names.includes("/graphique") && !names.includes("/weather"), `slash: French commands (${names.join(" ")})`);
      await p.shot("slash");
      await p.fill("#composer-input", "");
      // the model menu: no « Utilisé · » before the line (the chip is in the top bar on a wide screen only)
      if (await p.locator("#btn-model").isVisible()) {
        await p.click("#btn-model");
        await p.waitForTimeout(300);
        const subs = await p.locator("#model-menu:not([hidden]) .rf-opt-hint").allInnerTexts(); // the one model menu (batch B)
        check(subs.length && subs.every((s) => !/^Utilisé/.test(s)), "model menu: no « Utilisé · » prefix");
        await p.keyboard.press("Escape");
      }
      await close(p);
    }

    // 2. the day's limit with accounts on: the sign-up card alone on the first screen, « Se connecter » in the top bar
    {
      const p = await open(browser, v);
      await p.route("**/api/health*", async (route) => {
        const r = await route.fetch();
        const d = await r.json();
        const now = Math.floor(Date.now() / 1000);
        Object.assign(d, { default_mode: "server", modes: { demo: true, server: true, user: true }, accounts: true,
          auth: { email: true, sso: [] }, quota: { messages: { limit: 10, remaining: 0 }, agent: { limit: 2, remaining: 2 },
            warn_at: 3, reset_at: now + 3 * 3600, reset_in: 3 * 3600, tier: "anon", scope: "messages" } }); // prettier-ignore
        await route.fulfill({ response: r, json: d });
      });
      await p.route("**/api/auth/me*", (r) => r.fulfill({ json: { enabled: true, account: null, offer: { messages: 50, agent: 5 } } }));
      await p.reload({ waitUntil: "networkidle" });
      await p.waitForTimeout(1200);
      check(!!(await rect(p, "#account-wall")), "wall: the sign-up card shows");
      check(!(await rect(p, "#starters")) && !(await rect(p, "#local-strip")) && !(await rect(p, ".fi-try")), "wall: no starters, no Bird local line, no « Par quoi commençons »");
      const top = await rect(p, "#btn-signin-top");
      check(!!top && top.top < 60, "top bar: « Se connecter » for a visitor without an account");
      await p.shot("wall");
      await close(p);
    }

    // 3. the sidebar with only an archived conversation; a search that only finds archived ones says so
    {
      const now = Date.now();
      const conv = { id: "carch01", title: "Quelle météo à Lyon demain ?", created: now, updated: now, lang: "fr",
        turns: [{ role: "user", id: "u1", content: "Quelle météo à Lyon demain ?" }, { role: "assistant", id: "a1", answer: "Il fera doux à Lyon.", steps: [], files: [] }] }; // prettier-ignore
      const p = await open(browser, v, {
        ls: { "bird.convs": JSON.stringify([{ id: conv.id, title: conv.title, created: now, updated: now, n: 2, arch: true }]), [`bird.conv.${conv.id}`]: JSON.stringify(conv) },
      });
      if (w < 900) await p.click("#btn-menu");
      await p.waitForTimeout(300);
      const empty = await p.locator("#conv-list .side-empty").first().innerText();
      check(/Aucune conversation active/.test(empty), `sidebar: « ${empty} »`);
      await p.fill("#conv-search", "Lyon");
      await p.waitForTimeout(500);
      const hits = await p.locator(".side-arch-hits").innerText().catch(() => "");
      check(/1 conversation archivée correspond/.test(hits), `search: archived hit said (« ${hits} »)`);
      await p.shot("side-archived");
      // a toast with « Annuler » while the drawer is open (a phone): never over the search box
      const toast = await p.evaluate(async () => {
        const href = [...document.querySelectorAll('link[rel="modulepreload"]')].map((l) => l.href).find((u) => u.endsWith("/core.js"));
        const core = await import(href);
        core.toast("« Quelle météo à Lyon demain ? » est archivée.", "info", { action: { label: "Annuler", run() {} } });
        await new Promise((r) => setTimeout(r, 400));
        const t = document.querySelector("#toasts > *")?.getBoundingClientRect();
        const s = document.querySelector("#conv-search")?.getBoundingClientRect();
        return t && s ? { t: [t.top, t.bottom, t.left, t.right], s: [s.top, s.bottom, s.left, s.right] } : null;
      });
      // beside the sidebar (a computer) or under it (a phone): the two boxes never intersect
      const apart = !toast || toast.t[1] <= toast.s[0] || toast.t[0] >= toast.s[1] || toast.t[3] <= toast.s[2] || toast.t[2] >= toast.s[3];
      check(apart, `toast off the drawer's search ${JSON.stringify(toast)}`);
      await p.shot("side-toast");
      await close(p);
    }

    // 4. « Quelle heure est-il à Tokyo ? »: the time first, the slot folded, a chip to find one
    {
      const p = await open(browser, v);
      await ask(p, "Quelle heure est-il à Tokyo ?");
      const md = await p.locator(".turn-bird .md").last().innerText();
      check(/^Il est \d\d:\d\d à Tokyo/.test(md), `clock: « ${md.slice(0, 60)} »`);
      check(await p.locator("details.ck-more:not([open])").count() === 1, "clock: the office-hours board folded");
      const chips = await p.locator(".chips-row button").allInnerTexts();
      check(chips.some((c) => /Trouver un créneau .*Tokyo/.test(c)), `clock: chip « ${chips.join(" | ")} »`);
      await p.shot("clock");
      await close(p);
    }

    // 5. an entity card's chips: no « photos de Unesco »
    {
      const p = await open(browser, v);
      await ask(p, "C'est quoi l'Unesco ?");
      const chips = await p.locator(".chips-row button").allInnerTexts();
      check(!chips.some((c) => /de Unesco|sur Unesco/.test(c)), `entity chips read well: ${chips.join(" | ")}`);
      await p.shot("entity");
      await close(p);
    }

    // 6. an image too small: the real rule in the chip, the remove button in the card
    {
      const p = await open(browser, v);
      const png = await p.evaluate(() => {
        const c = document.createElement("canvas");
        c.width = 400;
        c.height = 400;
        const g = c.getContext("2d");
        g.fillStyle = "#3a7";
        g.fillRect(0, 0, 400, 400);
        return c.toDataURL("image/png").split(",")[1];
      });
      const input = p.locator('input[type="file"]').first();
      await input.setInputFiles([
        { name: "petite.png", mimeType: "image/png", buffer: Buffer.from(png, "base64") },
        { name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("Bonjour, voici mes notes.") },
      ]);
      await p.waitForTimeout(1200);
      const body = await p.locator("#attachments, .attachments").first().innerText().catch(() => "");
      check(/200[\s  ]000 pixels/.test(body), `image too small: « ${body.replace(/\s+/g, " ").slice(0, 120)} »`);
      const xs = await p.evaluate(() =>
        [...document.querySelectorAll(".att-x")].map((x) => {
          const r = x.getBoundingClientRect();
          const c = (x.closest(".att-wrap")?.querySelector(".att-card") || x.parentElement).getBoundingClientRect();
          return r.right <= c.right + 1 && r.top >= c.top - 1;
        }),
      );
      check(xs.length >= 1 && xs.every(Boolean), `remove buttons inside their card (${xs})`);
      await p.shot("attach");
      await close(p);
    }

    // 7. the footprint page: the two names of « Moins de calcul par mot » stay in their card
    {
      const p = await open(browser, v, { hash: "#empreinte" });
      await p.waitForTimeout(800);
      const story = p.locator(".fp-story summary, details.fp-story > summary").first();
      if (await story.count()) await story.click().catch(() => {});
      await p.waitForTimeout(500);
      const ok = await p.evaluate(() => {
        const leg = document.querySelector(".fp-art-legend");
        if (!leg) return null;
        const card = leg.closest("figure, .fp-card, section, article") || leg.parentElement;
        const c = card.getBoundingClientRect();
        return [...leg.querySelectorAll(".fp-key")].every((k) => k.getBoundingClientRect().right <= c.right + 1);
      });
      check(ok !== false, `footprint: labels inside the card (${ok})`);
      const legend = await p.locator(".fp-art-legend").first();
      if (await legend.count()) await legend.scrollIntoViewIfNeeded();
      await p.shot("footprint");
      await close(p);
    }

    // 8. English: the first frame is English, the legal links open the English pages, messages carry their language
    {
      const now = Date.now();
      const conv = { id: "cfr00001", title: "Un mail", created: now, updated: now, lang: "fr",
        turns: [{ role: "user", id: "u1", content: "Écris un mail court pour remercier Camille." }, { role: "assistant", id: "a1", answer: { content: "Bonjour Camille, merci pour ton aide précieuse." }, steps: [], files: [] }] }; // prettier-ignore
      const p = await open(browser, v, {
        locale: "en-US",
        prefs: { welcomed: true, lang: "en" },
        ls: { "bird.convs": JSON.stringify([{ id: conv.id, title: conv.title, created: now, updated: now, n: 2 }]), [`bird.conv.${conv.id}`]: JSON.stringify(conv), "bird.current": conv.id },
      });
      const first = await (await p.request.get(URL, { headers: { "Accept-Language": "en-US,en;q=0.9" } })).text();
      check(first.includes('<html lang="en"') && first.includes('placeholder="Write to Bird…"'), "English: the served page is already English");
      const hrefs = await p.$$eval(".dock-legal a", (as) => as.map((a) => a.getAttribute("href")));
      check(hrefs.length === 2 && /en\/privacy$/.test(hrefs[0]) && /en\/terms$/.test(hrefs[1]), `English: legal links ${hrefs}`);
      const langs = await p.$$eval("#conversation .md, #conversation .bubble-text", (els) => els.map((e) => e.lang));
      check(langs.length === 2 && langs.every((l) => l === "fr"), `English UI, French messages marked lang=fr (${langs})`);
      await p.shot("en-conv");
      await close(p);
    }

    // 9. a long conversation: the last exchanges at once, all of them a moment later
    {
      const now = Date.now();
      const turns = [];
      for (let i = 0; i < 24; i++)
        turns.push({ role: "user", id: `u${i}`, content: `Question ${i}` }, { role: "assistant", id: `a${i}`, answer: { content: `Réponse **${i}**, assez courte.` }, steps: [], files: [] });
      const conv = { id: "clong001", title: "Longue", created: now, updated: now, lang: "fr", turns };
      const p = await open(browser, v, {
        ls: { "bird.convs": JSON.stringify([{ id: conv.id, title: conv.title, created: now, updated: now, n: 48 }]), [`bird.conv.${conv.id}`]: JSON.stringify(conv), "bird.current": conv.id },
      });
      await p.waitForTimeout(1500);
      const n = await p.locator("#conversation .turn-user, #conversation .turn-bird").count();
      check(n === 48, `long conversation: all 48 entries drawn after a moment (${n})`);
      const atEnd = await p.evaluate(() => { const s = document.getElementById("scroll"); return s.scrollHeight - s.scrollTop - s.clientHeight < 200; });
      check(atEnd, "long conversation: the view stays on its last exchange");
      await close(p);
    }

    // 10. a long French conversation read in the English interface: the exchanges drawn later (idle slices) carry
    // lang="fr" too, not only the last ones drawn at once (review of audit 4)
    {
      const now = Date.now();
      const turns = [];
      for (let i = 0; i < 24; i++)
        turns.push({ role: "user", id: `u${i}`, content: `Question ${i}` }, { role: "assistant", id: `a${i}`, answer: { content: `Réponse ${i}.` }, steps: [], files: [] });
      const conv = { id: "clongfr1", title: "Longue", created: now, updated: now, lang: "fr", turns };
      const p = await open(browser, v, {
        locale: "en-US",
        prefs: { welcomed: true, lang: "en" },
        ls: { "bird.convs": JSON.stringify([{ id: conv.id, title: conv.title, created: now, updated: now, n: 48 }]), [`bird.conv.${conv.id}`]: JSON.stringify(conv), "bird.current": conv.id },
      });
      await p.waitForTimeout(1500);
      const langs = await p.$$eval("#conversation .md, #conversation .bubble-text", (els) => els.map((e) => e.lang));
      check(langs.length === 48 && langs.every((l) => l === "fr"), `long conversation: every message marked lang=fr (${langs.filter((l) => l === "fr").length}/${langs.length})`);
      await close(p);
    }
  }
  await browser.close();
  console.log(failed ? `${failed} FAILED` : "all ok");
  process.exit(failed ? 1 : 0);
})();
