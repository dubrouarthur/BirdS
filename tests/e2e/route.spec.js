// Route cards in the browser, on the demo server (IGN route answers and geocoding recorded by scripts/route_live.py,
// pre-rendered maps, no model):
//   .venv/bin/python scripts/serve.py --demo --port 9081 &
//   BIRD_URL=http://127.0.0.1:9081/ SHOTS=/tmp/shots node tests/e2e/route.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks per ask: one route card with the trip « A → B », the duration and distance tiles as the recording says
// them, the mode, the line drawn over the map (an SVG path with points inside the frame) and the A/B pins, the
// « Données : IGN … · Licence Ouverte 2.0 » footer with both links, an OpenStreetMap link, 3 « Pour continuer »
// chips; the bike time said as an estimate; a chip click sends its ask and shows a NEW card (continuity);
// no request to any third party, no CSP or script error, no horizontal scroll, nothing outside the card.
// Screenshots at 360 px and 1280 px, light and dark (look at them). ONLY=<config part>, P=<case id> narrow it.
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9081/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
fs.mkdirSync(OUT, { recursive: true });
// [id, prompt, trip, duration, distance, mode pill (desktop), estimate?, chip to click, trip of the chip's card]
const CASES = [
  ["car", "combien de temps Paris-Lyon en voiture ?", "Paris → Lyon", "4 h 43", "465 km", "Voiture", false,
    "Trajet Lyon → Paris en voiture", "Lyon → Paris"],
  ["walk", "trajet à pied de la gare de Lyon au Louvre", "Gare de Lyon → Musée du Louvre", "1 h 01", "3,7 km", "À pied", false,
    "Trajet Louvre → gare de Lyon à pied", "Musée du Louvre → Gare de Lyon"],
  ["bike", "temps de trajet à vélo de Nantes à Saint-Nazaire", "Nantes → Saint-Nazaire", "4 h 05", "61,4 km", "Vélo",
    true, "Trajet Nantes → Saint-Nazaire en voiture", "Nantes → Saint-Nazaire"],
]; // prettier-ignore
const CONFIGS = [
  { name: "m360-light", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light",
    isMobile: true, hasTouch: true },
  { name: "m360-dark", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark",
    isMobile: true, hasTouch: true },
  { name: "desk-light", viewport: { width: 1280, height: 900 }, colorScheme: "light" },
  { name: "desk-dark", viewport: { width: 1280, height: 900 }, colorScheme: "dark" },
]; // prettier-ignore

async function ask(page, text) {
  const before = await page.locator(".turn-user").count();
  for (let i = 0; i < 3; i++) {
    await page.fill("#composer-input", text);
    await page.press("#composer-input", "Control+Enter");
    await page.waitForTimeout(1200);
    if ((await page.locator(".turn-user").count()) > before) break; // the first keystrokes can land before the app is ready
  }
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, {
    timeout: 60000,
  });
  await page.waitForTimeout(500);
}

async function checkCard(page, name, id, card, want, problems) {
  const [, , trip, dur, dist, pill, estimate] = want;
  const label = `${name}/${id}`;
  const txt = (sel) => card.locator(sel).first().innerText().catch(() => "");
  // the visible trip: the « à » between the two names is for screen readers only
  const got = (await card.locator(".rt-trip > span:not(.sr-only)").allInnerTexts()).join("").replace(/\s+/g, " ").trim();
  if (got !== trip && !got.startsWith(trip)) problems.push(`${label}: trip « ${got} » ≠ « ${trip} »`);
  const tiles = await card.locator(".rt-kpi .kpi-value").allInnerTexts();
  if (tiles[0] !== dur) problems.push(`${label}: duration ${tiles[0]} ≠ ${dur}`);
  if (tiles[1] !== dist) problems.push(`${label}: distance ${tiles[1]} ≠ ${dist}`);
  if (!name.startsWith("m360") && (await txt(".rt-mode")) !== pill)
    problems.push(`${label}: mode pill ${await txt(".rt-mode")} ≠ ${pill}`);
  const note = await txt(".rt-note");
  if (estimate !== /Estimation/.test(note)) problems.push(`${label}: estimate note « ${note} »`);
  // the line: one path with many points, inside the frame; the two pins
  const line = await card.evaluate((el) => {
    const p = el.querySelector(".map-line-path");
    const f = el.querySelector(".map-frame");
    if (!p || !f) return null;
    const d = p.getAttribute("d") || "";
    const pts = d.match(/[ML][\d.-]+ [\d.-]+/g) || [];
    const inside = pts.filter((s) => {
      const [x, y] = s.slice(1).split(" ").map(Number);
      return x >= -1 && x <= 101 && y >= -1 && y <= 101;
    }).length;
    const r = p.getBoundingClientRect();
    return { n: pts.length, inside, w: r.width, h: r.height, pins: el.querySelectorAll(".map-pin:not([hidden])").length };
  });
  if (!line) problems.push(`${label}: no map or no line`);
  else {
    if (line.n < 20 || line.inside < line.n) problems.push(`${label}: line ${line.inside}/${line.n} points inside`);
    if (line.w < 20 && line.h < 20) problems.push(`${label}: line not drawn (${line.w}x${line.h})`);
    if (line.pins !== 2) problems.push(`${label}: ${line.pins} pins`);
  }
  const foot = await txt(".od-source");
  if (!/IGN Géoplateforme/.test(foot) || !/Licence Ouverte 2\.0/.test(foot) || !/OpenStreetMap/.test(foot))
    problems.push(`${label}: footer « ${foot} »`);
  if ((await card.locator(".od-source a").count()) < 2) problems.push(`${label}: footer links`);
  if (!(await card.locator('a[href^="https://www.openstreetmap.org/directions"]').count()))
    problems.push(`${label}: no OpenStreetMap link`);
  const chips = await page.locator(".turn-bird").last().locator(".chips-row .mchip").count(); // the shared chip row
  if (chips !== 3) problems.push(`${label}: ${chips} chips`);
  // accessibility: a named region, the map image described
  if (!(await card.getAttribute("aria-labelledby"))) problems.push(`${label}: no accessible name`);
  const alt = await card.locator(".map-img").getAttribute("alt");
  if (!alt || !alt.includes("itinéraire")) problems.push(`${label}: map alt « ${alt} »`);
  const overflow = await card.evaluate((root) => {
    const box = root.getBoundingClientRect();
    const out = [];
    for (const el of root.querySelectorAll("*")) {
      if (el.closest(".map-pins, .map-line")) continue; // pins near the frame's edge are clipped by design
      const r = el.getBoundingClientRect();
      if (r.width && (r.right > box.right + 1 || r.left < box.left - 1))
        out.push(`${el.className?.baseVal ?? el.className} ${Math.round(r.left)}-${Math.round(r.right)}`);
    }
    return out.slice(0, 4);
  });
  if (overflow.length) problems.push(`${label}: overflow ${overflow.join(" | ")}`);
}

(async () => {
  const browser = await chromium.launch();
  const problems = [];
  let checked = 0;
  for (const cfg of CONFIGS) {
    if (ONLY && !cfg.name.includes(ONLY)) continue;
    const { name, ...opts } = cfg;
    const ctx = await browser.newContext({ ...opts, locale: "fr-FR", timezoneId: "Europe/Paris" });
    const page = await ctx.newPage();
    page.on("request", (r) => {
      const u = r.url();
      if (!u.startsWith("http://127.0.0.1") && !u.startsWith("data:") && !u.startsWith("blob:"))
        problems.push(`${name}: third-party request ${u}`);
    });
    page.on("console", (m) => {
      if (m.type() === "error" || /Content Security Policy|Refused/.test(m.text()))
        problems.push(`${name}: console ${m.type()}: ${m.text()}`);
    });
    page.on("pageerror", (e) => problems.push(`${name}: pageerror ${e.message}`));
    await page.goto(URL, { waitUntil: "networkidle" });
    await page.locator("#welcome-start").click({ timeout: 6000 }).catch(() => {}); // the first-visit sheet
    await page.waitForTimeout(1200);
    for (const want of CASES) {
      const [id, prompt, , , , , , chip, chipTrip] = want;
      if (process.env.P && !id.includes(process.env.P)) continue;
      const narrow = await page.evaluate(() => innerWidth < 900);
      await page.click(narrow ? "#btn-new-top" : "#btn-new").catch(() => {});
      await page.waitForTimeout(200);
      await ask(page, prompt);
      const card = page.locator(".turn-bird .widget-route").last();
      if (!(await card.count())) {
        problems.push(`${name}/${id}: no route card`);
        await page.screenshot({ path: path.join(OUT, `FAIL-route-${id}-${name}.png`) });
        continue;
      }
      await card.scrollIntoViewIfNeeded();
      await page.waitForFunction(() => {
        const i = [...document.querySelectorAll(".widget-route .map-img")].pop();
        return i && i.complete && i.naturalWidth > 0;
      }, null, { timeout: 15000 }).catch(() => problems.push(`${name}/${id}: map image not loaded`));
      await checkCard(page, name, id, card, want, problems);
      checked += 1;
      const answer = await page.locator(".turn-bird").last().locator(".md").first().innerText().catch(() => "");
      if (!answer.includes(want[3])) problems.push(`${name}/${id}: answer does not say ${want[3]}`);
      const [sw, cw] = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
      if (sw > cw + 1) problems.push(`${name}/${id}: horizontal scroll ${sw} > ${cw}`);
      const vp = page.viewportSize();
      await page.setViewportSize({ width: vp.width, height: 2600 });
      await page.waitForTimeout(300);
      await card.screenshot({ path: path.join(OUT, `route-${id}-${name}.png`) });
      if (name.startsWith("m360"))
        await page.locator(".turn-bird").last().screenshot({ path: path.join(OUT, `route-${id}-${name}-turn.png`) });
      await page.setViewportSize(vp);
      // continuity: the chip sends its ask, a new turn shows the updated card
      const before = await page.locator(".turn-bird .widget-route").count();
      const button = page.locator(".turn-bird").last().locator(".chips-row .mchip", { hasText: chip });
      if (!(await button.count())) {
        problems.push(`${name}/${id}: chip « ${chip} » missing`);
        continue;
      }
      const turns = await page.locator(".turn-bird").count();
      await button.click();
      await page.waitForFunction((n) => document.querySelectorAll(".turn-bird").length > n, turns, { timeout: 30000 })
        .catch(() => problems.push(`${name}/${id}: the chip sent nothing`));
      await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
      await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
      await page.waitForTimeout(500);
      const after = await page.locator(".turn-bird .widget-route").count();
      const next = page.locator(".turn-bird").last().locator(".widget-route");
      const nextTrip = (await next.locator(".rt-trip > span:not(.sr-only)").allInnerTexts().catch(() => []))
        .join("").replace(/\s+/g, " ").trim();
      if (after <= before || !nextTrip.startsWith(chipTrip))
        problems.push(`${name}/${id}: chip card « ${nextTrip} » (cards ${before} -> ${after})`);
      else if (name === "desk-light" || name === "m360-dark")
        await next.screenshot({ path: path.join(OUT, `route-${id}-chip-${name}.png`) });
    }
    await ctx.close();
  }
  await browser.close();
  if (problems.length) {
    console.log(problems.join("\n"));
    process.exit(1);
  }
  console.log(`ok: ${checked} route cards x checks, chips answered, no third-party request, no CSP error, no overflow`);
})();
