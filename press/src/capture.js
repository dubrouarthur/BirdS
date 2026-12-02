// Press screenshots from the real demo app at 2x, light and dark. Demo-only badges are masked (site/README.md).
const pw = require("playwright");
const fs = require("fs");
const URL = process.env.BIRD_URL || "http://127.0.0.1:8857/";
const OUT = process.env.OUT;
const ONLY = (process.env.ONLY || "").split(",").filter(Boolean);
fs.mkdirSync(OUT, { recursive: true });

// Masks what exists only because the app runs in demo mode: the « démo » labels, never the content of a real-data card.
function scrub() {
  const style = document.getElementById("press-scrub") || document.head.appendChild(Object.assign(document.createElement("style"), { id: "press-scrub" }));
  style.textContent = `.demo-note,.brief-demo-note,.fp-demo,.sd-demo,.brief-sec[data-sec="news"],#btn-scroll-bottom,.scroll-bottom,.toast,#toasts{display:none!important}
  *{caret-color:transparent!important}`;
  document.querySelectorAll(".brief-demo").forEach((x) => { const pr = x.previousSibling; if (pr && pr.nodeType === 3) pr.nodeValue = ""; x.remove(); });
  const exact = /^(scripté|scripted|Illustration \(démo\)|Démo|démo|Exemple de démonstration|Image de démonstration)$/;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const nodes = [];
  while (walker.nextNode()) nodes.push(walker.currentNode);
  for (const n of nodes) {
    const v = n.nodeValue;
    if (exact.test(v.trim())) { const el = n.parentElement; if (el && el.textContent.trim() === v.trim()) el.style.visibility = "hidden"; else n.nodeValue = ""; continue; }
    const w = v.replace(/\s*·\s*démo\b/g, "").replace(/\s*\(démo\)/g, "").replace(/Démo\s*·\s*/g, "").replace(/\s*·\s*Démo\b/g, "");
    if (w !== v) n.nodeValue = w;
  }
}

async function open(b, theme, vp) {
  const ctx = await b.newContext({ locale: "fr-FR", viewport: vp || { width: 1440, height: 900 }, deviceScaleFactor: 2, colorScheme: theme, reducedMotion: "reduce", bypassCSP: true });
  await ctx.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true })));
  const p = await ctx.newPage();
  await p.goto(URL, { waitUntil: "networkidle" });
  await p.waitForTimeout(700);
  return { ctx, p };
}
async function send(p, t) {
  const before = await p.locator(".turn-user").count();
  await p.fill("#composer-input", t);
  await p.press("#composer-input", "Enter");
  await p.waitForTimeout(500);
  if ((await p.locator(".turn-user").count()) === before) await p.locator("#btn-send").click();
  await p.waitForTimeout(300);
  await p.waitForSelector("#btn-send:not([hidden])", { timeout: 90000 });
  await p.waitForTimeout(1500);
}
async function clipShot(p, file, sels, pad = 28, maxH = 0) {
  await p.evaluate(scrub);
  await p.waitForTimeout(200);
  let box = null;
  for (const s of sels) {
    const l = p.locator(s).last();
    await l.evaluate((e) => e.scrollIntoView({ block: "center" })).catch(() => {});
    await p.waitForTimeout(150);
  }
  for (const s of sels) {
    const r = await p.locator(s).last().boundingBox();
    if (!r) throw new Error("no box " + s);
    box = box ? { x: Math.min(box.x, r.x), y: Math.min(box.y, r.y), x2: Math.max(box.x2, r.x + r.width), y2: Math.max(box.y2, r.y + r.height) } : { x: r.x, y: r.y, x2: r.x + r.width, y2: r.y + r.height };
  }
  const vp = p.viewportSize();
  const x = Math.max(0, box.x - pad), y = Math.max(0, box.y - pad);
  let h = Math.min(vp.height - y, box.y2 - box.y + 2 * pad);
  if (maxH) h = Math.min(h, maxH);
  await p.screenshot({ path: file, clip: { x, y, width: Math.min(vp.width - x, box.x2 - box.x + 2 * pad), height: h } });
}
async function hideComposer(p) {
  await p.addStyleTag({ content: ".composer-wrap,#composer,.composer,footer.chat-foot,.foot-note{visibility:hidden!important}" });
}

const SHOTS = {
  async "chat-empty"(b, theme) {
    const { ctx, p } = await open(b, theme);
    await p.evaluate(scrub);
    await p.waitForTimeout(200);
    await p.screenshot({ path: `${OUT}/chat-empty-${theme}.png` });
    await ctx.close();
  },
  async "deck-canvas"(b, theme) {
    const { ctx, p } = await open(b, theme);
    await send(p, "Fais une présentation sur la sobriété numérique en entreprise");
    await p.waitForTimeout(1500);
    await p.evaluate(scrub);
    await p.waitForTimeout(200);
    await p.screenshot({ path: `${OUT}/deck-canvas-${theme}.png` });
    await ctx.close();
  },
  async "sourced-answer"(b, theme) {
    const { ctx, p } = await open(b, theme, { width: 1440, height: 1700 });
    await send(p, "articles scientifiques sur les batteries sodium-ion");
    await hideComposer(p);
    await clipShot(p, `${OUT}/sourced-answer-${theme}.png`, [".turn-user", ".turn-bird .widget-papers"], 28, 1400);
    await ctx.close();
  },
  async "chart"(b, theme) {
    const { ctx, p } = await open(b, theme, { width: 1440, height: 1700 });
    await send(p, "le chômage en France et en Allemagne depuis 2015");
    await hideComposer(p);
    await clipShot(p, `${OUT}/chart-${theme}.png`, [".turn-user", ".turn-bird *:has(> .od-chart-src)"], 28);
    await ctx.close();
  },
  async "morning-brief"(b, theme) {
    const { ctx, p } = await open(b, theme, { width: 1440, height: 1900 });
    await send(p, "brief du matin à Lyon");
    await hideComposer(p);
    await clipShot(p, `${OUT}/morning-brief-${theme}.png`, [".widget-brief"], 28);
    await ctx.close();
  },
  async "footprint"(b, theme) {
    const { ctx, p } = await open(b, theme, { width: 1440, height: 2800 });
    await send(p, "le chômage en France et en Allemagne depuis 2015");
    await p.locator(".turn-bird").last().locator(".receipt-chip").click();
    await p.waitForTimeout(1200);
    await hideComposer(p);
    await p.evaluate(() => document.querySelectorAll(".turn-bird .chips-row, .turn-bird .od-next").forEach((e) => (e.style.visibility = "hidden")));
    await clipShot(p, `${OUT}/footprint-${theme}.png`, [".turn-bird .receipt-chip", ".turn-bird .receipt-fold"], 28);
    await ctx.close();
  },
  async "reasoning"(b, theme) {
    const { ctx, p } = await open(b, theme);
    await send(p, "Bonjour");
    await p.evaluate(() => document.querySelectorAll(".turn").forEach((e) => (e.style.visibility = "hidden")));
    await p.locator("#rf-button").click();
    await p.waitForTimeout(700);
    await p.evaluate(() => document.activeElement && document.activeElement.blur());
    await clipShot(p, `${OUT}/reasoning-${theme}.png`, ["#rf-menu", "#composer-input", "#rf-button"], 32);
    await ctx.close();
  },
  async "studio"(b, theme) {
    const { ctx, p } = await open(b, theme);
    await p.click("#nav-studio");
    await p.waitForTimeout(1200);
    await p.click("#sd-new");
    await p.waitForTimeout(500);
    await p.fill("#sd-name", "Assistant appels d'offres");
    await p.fill("#sd-description", "Veille des marchés publics et réponses types");
    await p.fill("#sd-instructions", "Cherche les appels d'offres qui correspondent à nos métiers, résume chaque avis en trois puces et cite toujours la source BOAMP.");
    await p.evaluate(() => document.activeElement && document.activeElement.blur());
    await p.waitForTimeout(400);
    await p.evaluate(scrub);
    await p.screenshot({ path: `${OUT}/studio-${theme}.png` });
    await ctx.close();
  },
};

(async () => {
  const b = await pw.chromium.launch();
  for (const [name, fn] of Object.entries(SHOTS)) {
    if (ONLY.length && !ONLY.includes(name)) continue;
    for (const theme of ["light", "dark"]) {
      try { await fn(b, theme); console.log("ok", name, theme); } catch (e) { console.log("FAIL", name, theme, String(e).slice(0, 300)); }
    }
  }
  await b.close();
})();
