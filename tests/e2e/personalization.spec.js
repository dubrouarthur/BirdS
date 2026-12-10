// Personalization P0 end to end (docs/PERSONALIZATION.md), against the real server path:
// tests/fixtures/account_server.py --workspace --personalize (the real app, Supabase and the store in memory; the
// scripted model emits the turn's « personal » event from the real ``applied``, runs the real recall tools, and keeps
// the proposal candidate it is given).
//   node tests/e2e/personalization.spec.js        (starts and stops the server; port 9476, or PZ_PORT)
//   SHOTS=docs/screenshots node tests/e2e/personalization.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
//   1. Sign-in, consent (Oui / Oui), then « Faisons connaissance »: Tu + Concises in two taps.
//   2. A message: « Personnalisé » under the answer, « Pourquoi ? » lists what applied, « Pas cette fois » sends the
//      same question with {nopers: true}; the request carries the tone (never hints in a temporary chat).
//   3. The proposal chip: clicks counted (« En liste » in two conversations) → the candidate travels, the model keeps
//      it, one row « Préférence · … Oui · Non merci · Pas cette fois »; Oui sets the default, the row goes.
//   4. Recall: « retrouve notre échange sur les fournisseurs » → a dated card from the synced copy, « Ouvrir » opens it.
//   5. « oublie que je tutoie » → the confirmation card; nothing erased before « Oublier »; then the note is gone.
//   6. Réglages › Personnalisation: « Votre ton » (preview, provenance), the notes' provenance, « Vos habitudes »,
//      « Tout oublier » (type the word).
// Then screenshots at 360 and 1440 px, light and dark: look at them. No CSP or script error, no third party, no
// horizontal scroll.
const { chromium } = require("playwright");
const { navTo, settingsSection } = require("./nav-ui"); // the profile menu's entries (UI/UX batch B)
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const http = require("http");

const ROOT = path.resolve(__dirname, "..", "..");
const PY = process.env.PYTHON || path.join(ROOT, ".venv", "bin", "python");
const PORT = Number(process.env.PZ_PORT || 9476);
const URL = `http://127.0.0.1:${PORT}/`;
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
fs.mkdirSync(OUT, { recursive: true });

let failures = 0;
const check = (cond, what) => {
  if (!cond) {
    failures += 1;
    console.error(`  FAILED  ${what}`);
  } else console.log(`  ok  ${what}`);
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const up = () =>
  new Promise((resolve) => {
    http.get(URL + "api/health", (res) => (res.resume(), resolve(res.statusCode === 200))).on("error", () => resolve(false));
  });

async function device(browser, { width = 1440, height = 900, scheme = "light", mobile = false, seed = null } = {}) {
  const context = await browser.newContext({ viewport: { width, height }, colorScheme: scheme, isMobile: mobile, hasTouch: mobile });
  const page = await context.newPage();
  const seen = { errors: [], third: [], bodies: [] };
  page.on("console", (m) => m.type() === "error" && !/status of (4\d\d)|Failed to load resource/.test(m.text()) && seen.errors.push(m.text()));
  page.on("pageerror", (e) => seen.errors.push(String(e)));
  page.on("request", (r) => {
    if (!r.url().startsWith(URL) && !/^(data|blob):/.test(r.url())) seen.third.push(r.url());
    if (r.url().endsWith("/api/chat") && r.method() === "POST") seen.bodies.push(JSON.parse(r.postData() || "{}"));
  });
  await page.addInitScript((s) => {
    if (sessionStorage.getItem("seeded")) return;
    sessionStorage.setItem("seeded", "1");
    localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true }));
    if (s) for (const [k, v] of Object.entries(s)) localStorage.setItem(k, v);
  }, seed);
  await page.goto(URL);
  await page.waitForSelector("#composer-input");
  return { context, page, seen, mobile };
}

async function openSide(d) {
  if (d.mobile) {
    await d.page.click("#btn-menu");
    await sleep(350);
  }
}

async function signIn(d, email) {
  await openSide(d);
  await navTo(d.page, "#nav-account");
  await d.page.waitForSelector("#account-panel[open]");
  await d.page.fill("#acct-email-panel", email);
  await d.page.click("#account-panel .acct-go");
  await d.page.waitForSelector("#acct-code-panel");
  await d.page.evaluate(() => {
    const el = document.getElementById("acct-code-panel");
    el.value = "123456";
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await d.page.waitForFunction(() => !document.getElementById("account-panel")?.open, null, { timeout: 8000 });
}

async function newChat(page) {
  if (await page.locator("#btn-back").isVisible()) await page.click("#btn-back");
  await sleep(150);
  if (await page.locator("#btn-new-top").isVisible()) {
    if (await page.locator("#btn-new-top").isEnabled()) await page.click("#btn-new-top");
  }
  else if (await page.locator("#btn-new").isVisible()) await page.click("#btn-new");
  await sleep(200);
}

async function say(page, text) {
  await page.fill("#composer-input", text);
  await page.click("#btn-send", { timeout: 8000 }).catch(async (e) => {
    await page.screenshot({ path: path.join(OUT, "pz-fail.png") });
    throw e;
  });
  await page.waitForFunction(() => !document.getElementById("btn-send").hidden, null, { timeout: 15000 });
  await sleep(250);
}

async function settings(d, anchor) {
  await openSide(d);
  await navTo(d.page, "#nav-settings");
  await d.page.waitForSelector(anchor, { state: "attached" });
  await settingsSection(d.page, anchor);
  await d.page.waitForSelector(anchor);
  await d.page.locator(anchor).scrollIntoViewIfNeeded();
  await sleep(250);
}

const noScroll = (page) =>
  page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 0.5);
const shot = (page, file, locator) =>
  locator ? page.locator(locator).first().screenshot({ path: path.join(OUT, file) }) : page.screenshot({ path: path.join(OUT, file) });

async function flow(browser) {
  console.log("\n[1] sign-in, consent, « Faisons connaissance »");
  const A = await device(browser);
  await signIn(A, "camille@example.org");
  await A.page.waitForSelector("#ws-consent[open]", { timeout: 8000 });
  await A.page.click('[data-act="ws-sync-yes"]');
  await sleep(300);
  await A.page.click('[data-act="ws-memory-yes"]');
  await A.page.waitForSelector("#pz-j0[open]", { timeout: 8000 });
  check((await A.page.locator("#pz-j0").innerText()).includes("Faisons connaissance"), "the first-day step follows the consent");
  await shot(A.page, "pz-j0-1440-light.png", "#pz-j0 .ws-card");
  await A.page.fill("#pz-j0-name", "Camille");
  await A.page.click('#pz-j0 [data-k="voice-address-tu"]');
  await A.page.click('#pz-j0 [data-k="voice-length-short"]');
  await A.page.click('[data-act="j0-continue"]');
  await sleep(300);
  const voice = await A.page.evaluate(() => JSON.parse(localStorage.getItem("bird.prefs")).voice);
  check(voice?.address === "tu" && voice?.length === "short" && voice?.name === "Camille", "two taps set the tone (and the name)");
  check(voice?.prov?.address?.src === "you", "each field says who set it");

  console.log("\n[2] « Personnalisé · Pourquoi ? » and « Pas cette fois »");
  await newChat(A.page);
  await say(A.page, "Fais-moi un tableau des fournisseurs, et je te tutoie");
  const body = A.seen.bodies.at(-1);
  check(body?.personal?.voice?.address === "tu" && body.personal.voice.length === "short", "the request carries the typed tone");
  await A.page.waitForSelector('[data-act="why"]', { timeout: 6000 });
  await A.page.click('[data-act="why"]');
  const pop = await A.page.locator(".pz-why-pop").innerText();
  check(/Tutoiement/.test(pop) && /Réponses courtes/.test(pop), `« Pourquoi ? » says what applied (${pop.replace(/\n/g, " · ")})`);
  await shot(A.page, "pz-why-1440-light.png", ".pz-why-wrap");
  await A.page.click('[data-act="why-notnow"]');
  await A.page.waitForFunction(() => !document.getElementById("btn-send").hidden, null, { timeout: 15000 });
  check(A.seen.bodies.at(-1)?.nopers === true && !A.seen.bodies.at(-1)?.personal, "« Pas cette fois »: the same question without any personalization");

  console.log("\n[3] a temporary chat: the tone only");
  await newChat(A.page);
  await A.page.click("#pz-temp");
  await say(A.page, "Un message temporaire");
  const tb = A.seen.bodies.at(-1);
  check(tb.temp === true && tb.personal?.voice && !tb.personal.hints, "temporary: the tone travels, never a hint or a candidate");

  console.log("\n[4] clicks counted, the proposal chip, Oui");
  await newChat(A.page);
  await A.page.evaluate(() => {
    const now = Date.now();
    const ev = [["transform.list", "x1"], ["transform.list", "x2"], ["transform.table", "x2"]].map(([k, c], i) => ({ k, c, t: now - 1000 + i }));
    localStorage.setItem("bird.habits", JSON.stringify({ v: 1, since: now, ev }));
  });
  await say(A.page, "Liste les étapes d'un recrutement");
  await say(A.page, "Et pour un stagiaire ?");
  await say(A.page, "Et pour un alternant ?");
  const cand = A.seen.bodies.at(-1)?.personal?.hints?.candidate;
  check(cand === "voice.layout=bullets", `the 3rd message carries the candidate (${cand})`);
  await A.page.waitForSelector(".pz-pref", { timeout: 6000 });
  const row = await A.page.locator(".pz-pref").innerText();
  check(/Préférence/.test(row) && /listes à puces/.test(row) && /Pas cette fois/.test(row), "one discreet row, the page's own words");
  await shot(A.page, "pz-chip-1440-light.png", ".pz-pref");
  await A.page.click('[data-act="pref-yes"]');
  await sleep(300);
  const v2 = await A.page.evaluate(() => JSON.parse(localStorage.getItem("bird.prefs")).voice);
  check(v2.layout === "bullets" && v2.prov.layout.src === "confirmed", "Oui: the default is set, marked « proposé par Bird, accepté »");
  check(!(await A.page.locator(".pz-pref").count()), "the row goes once answered");
  await say(A.page, "Et pour un CDD ?");
  check(!A.seen.bodies.at(-1)?.personal?.hints?.candidate, "never twice in the same conversation");

  console.log("\n[5] recall: a dated card from the synced copy, « Ouvrir »");
  await sleep(2600); // the conversations reach the account
  await newChat(A.page);
  await say(A.page, "retrouve notre échange sur les fournisseurs");
  await A.page.waitForSelector('[data-widget="recall"]', { timeout: 6000 });
  const card = await A.page.locator('[data-widget="recall"]').innerText();
  check(/fournisseurs/i.test(card) && /Ouvrir/.test(card), "the card shows the past exchange with « Ouvrir »");
  await shot(A.page, "pz-recall-1440-light.png", '[data-widget="recall"]');
  await A.page.locator('[data-act="rc-open"]').first().click();
  await sleep(500);
  const shown = await A.page.locator("#conversation").innerText();
  check(/tableau des fournisseurs/.test(shown) && !/retrouve notre échange/.test(shown), "« Ouvrir » opens that conversation in one click");

  console.log("\n[6] « oublie que … »: the confirmation, nothing erased before the tap");
  await A.page.evaluate(() =>
    fetch("/api/workspace/memory/items/mtutoie01", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ kind: "tone", text: "Tutoie Bird, ton direct." }) }),
  );
  await newChat(A.page);
  await say(A.page, "oublie que je tutoie Bird");
  await A.page.waitForSelector('[data-widget="memory_notes"]', { timeout: 6000 });
  const still = await A.page.evaluate(async () => (await (await fetch("/api/workspace/memory")).json()).items.map((i) => i.id));
  check(still.includes("mtutoie01"), "the note is still there before « Oublier »");
  await shot(A.page, "pz-forget-1440-light.png", '[data-widget="memory_notes"]');
  await A.page.click('[data-act="mn-forget"]');
  await A.page.waitForSelector(".rc-done", { timeout: 6000 });
  const after = await A.page.evaluate(async () => (await (await fetch("/api/workspace/memory")).json()).items.map((i) => i.id));
  check(!after.includes("mtutoie01"), "« Oublier »: gone");

  console.log("\n[7] Réglages › Personnalisation");
  await A.page.evaluate(() =>
    fetch("/api/workspace/memory/items/mrh0000001", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ kind: "role", text: "Responsable RH." }) }),
  );
  await settings(A, "#settings-voice");
  const vtext = await A.page.locator("#settings-voice").innerText();
  check(/Votre ton/.test(vtext) && /Réglé par vous/.test(vtext) && /Proposé par Bird, accepté/.test(vtext), "« Votre ton » with each field's provenance");
  await A.page.click('#settings-voice [data-k="voice-warmth-formal"]');
  await sleep(200);
  check(/Veuillez trouver/.test(await A.page.locator("#pz-voice-preview").innerText()), "the preview follows, without a model call");
  await A.page.keyboard.press("ArrowRight");
  check(await A.page.evaluate(() => document.activeElement?.dataset.k === "voice-warmth-neutral"), "arrows move within the choices");
  check(await noScroll(A.page), "no horizontal scroll");
  await A.page.locator("#settings-habits").scrollIntoViewIfNeeded();
  await A.page.click("#settings-habits > summary");
  await shot(A.page, "pz-settings-1440-light.png", "#settings-voice");
  await shot(A.page, "pz-habits-1440-light.png", "#settings-habits");
  await A.page.click('[data-act="forget-all"]');
  await A.page.fill("#pz-forget-input", "oublier");
  await shot(A.page, "pz-data-1440-light.png", "#settings-pz-data");
  await A.page.click('[data-act="forget-go"]');
  await sleep(600);
  const prefs = await A.page.evaluate(() => JSON.parse(localStorage.getItem("bird.prefs")));
  const mem = await A.page.evaluate(async () => (await (await fetch("/api/workspace/memory")).json()).items);
  check(!prefs.voice && mem.length === 0, "« Tout oublier »: the tone and the notes are gone");
  check(A.seen.errors.length === 0, `no script error (${A.seen.errors.join(" | ")})`);
  check(A.seen.third.length === 0, "no third party");
  return A;
}

async function looks(browser) {
  console.log("\n[8] screenshots: 360 and 1440, light and dark");
  for (const [width, height, mobile] of [[360, 780, true], [1440, 900, false]])
    for (const scheme of ["light", "dark"]) {
      const seed = {
        // light: the first day is shown and answered; dark: a tone already set (one accepted from a proposal)
        "bird.prefs": JSON.stringify(scheme === "light" ? { lang: "fr", welcomed: true } : { lang: "fr", welcomed: true, voice: { address: "tu", length: "short", name: "Camille", prov: { address: { src: "you", at: Date.now() }, length: { src: "confirmed", at: Date.now() } } }, defaults: { theme_deck: "forest", prov: { theme_deck: { src: "confirmed", at: Date.now() } } } }),
      };
      const d = await device(browser, { width, height, scheme, mobile, seed });
      await signIn(d, `look-${width}-${scheme}@example.org`);
      await d.page.waitForSelector("#ws-consent[open]", { timeout: 8000 }).catch(() => {});
      if (await d.page.locator("#ws-consent[open]").count()) {
        await d.page.click('[data-act="ws-sync-yes"]');
        await sleep(300);
        await d.page.click('[data-act="ws-memory-yes"]');
        await sleep(900);
      }
      await d.page.waitForSelector("#pz-j0[open]", { timeout: 3000 }).catch(() => {});
      if (await d.page.locator("#pz-j0[open]").count()) {
        await shot(d.page, `pz-j0-${width}-${scheme}.png`);
        await d.page.fill("#pz-j0-name", "Camille");
        await d.page.click('#pz-j0 [data-k="voice-address-tu"]');
        await d.page.click('#pz-j0 [data-k="voice-length-short"]');
        await d.page.click('[data-act="j0-continue"]');
      }
      await d.page.evaluate(() => {
        const now = Date.now();
        localStorage.setItem("bird.habits", JSON.stringify({ v: 1, since: now, ev: [["transform.shorter", "y1"], ["transform.shorter", "y2"], ["transform.shorter", "y2"]].map(([k, c], i) => ({ k, c, t: now - 9 + i })) }));
      });
      await newChat(d.page);
      for (const q of ["Explique la TVA", "Et pour un auto-entrepreneur ?", "Et à l'export ?"]) await say(d.page, q);
      if (await d.page.locator('[data-act="why"]').count()) await d.page.locator('[data-act="why"]').last().click();
      await sleep(200);
      await shot(d.page, `pz-chat-${width}-${scheme}.png`);
      check(await noScroll(d.page), `${width} ${scheme}: no horizontal scroll in the chat`);
      await settings(d, "#settings-voice");
      await shot(d.page, `pz-settings-${width}-${scheme}.png`);
      check(await noScroll(d.page), `${width} ${scheme}: no horizontal scroll in Réglages`);
      check(d.seen.errors.length === 0, `${width} ${scheme}: no script error (${d.seen.errors.join(" | ")})`);
      await d.context.close();
    }
}

(async () => {
  let server = null;
  if (!(await up())) {
    server = spawn(PY, [path.join(ROOT, "tests", "fixtures", "account_server.py"), "--port", String(PORT), "--workspace", "--personalize", "--messages", "200"], { cwd: ROOT, stdio: "inherit" });
    for (let i = 0; i < 80 && !(await up()); i++) await sleep(150);
  }
  const browser = await chromium.launch({ executablePath: process.env.CHROME || undefined });
  try {
    await flow(browser);
    await looks(browser);
  } catch (err) {
    failures += 1;
    console.error(err);
  } finally {
    await browser.close();
    server?.kill();
  }
  console.log(failures ? `\n${failures} FAILED` : "\nall passed");
  process.exit(failures ? 1 : 0);
})();
