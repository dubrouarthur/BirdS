// Local demo, simulated event stream and a real one-slide presentation.
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const fs = require("node:fs/promises");
const path = require("node:path");
const { chromium } = require("playwright");

const root = new URL(process.env.BIRD_URL || "http://127.0.0.1:9411/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(root.hostname));
const deck = execFileSync(path.resolve(__dirname, "../../.venv/bin/python"), ["-I", "-B", "-c", `
import sys
from pptx import Presentation
p = Presentation()
slide = p.slides.add_slide(p.slide_layouts[0])
slide.shapes.title.text = "Hermès International"
slide.placeholders[1].text = "Birkin · Kelly"
p.save(sys.stdout.buffer)
`]);
const file = { name: "Produits.pptx", mime: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  data: deck.toString("base64"), size: deck.length };

function intercept(lang) {
  localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true }));
  const real = window.fetch.bind(window);
  const enc = new TextEncoder();
  window.fetch = async (input, init) => {
    if (new URL(input, location.href).pathname !== "/api/chat") return real(input, init);
    const stream = new ReadableStream({ start(c) {
      window.emit = event => {
        c.enqueue(enc.encode("data: " + JSON.stringify(event) + "\n\n"));
        if (event.type === "done") { c.close(); delete window.emit; }
      };
    } });
    return new Response(stream, {headers: {"content-type": "text/event-stream"}});
  };
}

async function check(browser, lang) {
  const fr = lang === "fr";
  const page = await browser.newPage({ viewport: fr ? {width: 360, height: 800} : {width: 1280, height: 840},
    isMobile: fr, hasTouch: fr, colorScheme: fr ? "dark" : "light", locale: lang });
  page.setDefaultTimeout(45000);
  const errors = [], observed = {};
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(intercept, lang);
  await page.route("**/*", route => new URL(route.request().url()).origin === root.origin ? route.continue() : route.abort());
  const titles = ["Hermès", "Hermès International"];
  const descriptions = fr ? ["Divinité grecque", "Maison française de luxe"] : ["Greek deity", "French luxury house"];
  const sources = titles.map((title, i) => ({n: i + 1, title, url: "https://example.org/source/" + i}));
  const widgets = titles.map((title, i) => ({type: "entity", v: 1, title, name: title,
    description: descriptions[i], facts: [], url: sources[i].url, step: i}));
  const prompt = fr ? "Prépare une présentation sur les produits de luxe Hermès." : "Create a presentation on Hermès luxury products.";
  const explicit = fr ? "Affiche la fiche encyclopédique d’Hermès International." : "Show me the encyclopedia card for Hermès International.";
  const plural = fr ? "Affiche les fiches encyclopédiques d’Hermès et d’Hermès International."
    : "Show me the encyclopedia cards for Hermès and Hermès International.";
  const content = fr ? "Voici la présentation sur les sacs Birkin et Kelly [2]." : "Here is the presentation on the Birkin and Kelly bags [2].";
  const turns = page.locator("#conversation .turn-bird");
  const first = turns.first(), second = turns.nth(1);
  const entities = turn => turn.locator('[data-widget="entity"]');
  const names = turn => entities(turn).locator(".od-main").allTextContents();
  const shot = async stage => {
    if (process.env.SHOTS) await page.screenshot({path: path.join(process.env.SHOTS, lang+"-"+stage+".png")});
  };
  const emit = (...events) => page.evaluate(events => events.forEach(window.emit), events);
  async function send(text, turn, cards) {
    await page.fill("#composer-input", text);
    await page.press("#composer-input", "Control+Enter");
    await page.waitForFunction(() => !!window.emit);
    await emit(...cards.flatMap((card, index) => [
      {type: "step", index, tool: "lookup_entity", status: "done", seconds: 0.1, arguments: {query: card.title}},
      {type: "widget", index, widgets: [card]},
    ]));
    // Open the live activity details: intermediate results are rendered only on demand.
    const activity = turn.locator("details.act:not(.act-flat)");
    await activity.waitFor();
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))));
    if (turn === first) observed.held = await turn.locator('[data-act="held"]:visible').count();
    if (!await activity.evaluate(el => el.open)) await activity.locator("summary").first().click();
    await activity.locator(".act-body .timeline").first().waitFor();
  }
  async function finish(turn, answer) {
    await emit({type: "answer", ...answer}, {type:"final"}, {type:"done"});
    await page.locator("#conversation:not(.is-busy)").waitFor();
    await turn.locator(".md").filter({hasText: answer.content.split(" [")[0]}).first().waitFor();
  }
  async function verifyDelivery() {
    const card = first.locator('.file-card[data-file="Produits.pptx"]');
    await card.waitFor();
    const [download] = await Promise.all([page.waitForEvent("download"), card.locator(".card-dl").click()]);
    assert.equal(download.suggestedFilename(), file.name);
    assert.ok((await fs.readFile(await download.path())).equals(deck));
    const pill = first.locator('[data-act="sources"]');
    if (await pill.getAttribute("aria-expanded") !== "true") await pill.click();
    const links = first.locator(".source-list .source-body a");
    await links.first().waitFor();
    assert.deepEqual(await links.evaluateAll(els => els.map(el => el.href)), sources.map(s => s.url));
    await pill.click();
    await first.locator(".md").first().evaluate(el => el.scrollIntoView({block:"start", behavior:"instant"}));
  }
  try {
    const ready = page.waitForResponse(r => r.url() === new URL("/api/health", root).href);
    await page.goto(root.href, {waitUntil:"domcontentloaded"});
    await ready;
    await page.locator("#rf-button").waitFor();
    await send(prompt, first, widgets);
    observed.live = await names(first);
    await shot("live");
    await finish(first, {content, widgets, files:[file], sources});
    await verifyDelivery();
    observed.done = await names(first);
    observed.chips = await first.locator(".mchip-text").filter({hasText:/Hermès/}).count();
    await shot("presentation");
    // A previous app version persisted both early results and final cards. Preserve that input on reload.
    await page.evaluate(widgets => {
      const key = "bird.conv."+localStorage.getItem("bird.current");
      const conv = JSON.parse(localStorage.getItem(key));
      const answer = conv.turns.at(-1);
      answer.widgets = answer.answer.widgets = widgets;
      localStorage.setItem(key, JSON.stringify(conv));
    }, widgets);
    await page.reload({waitUntil:"domcontentloaded"});
    // A file card can be drawn before the lazy widget module has even arrived.
    await page.evaluate(async () => {
      const app = document.querySelector('script[src$="/app.js"]').src;
      await (await import(new URL("./lazy.js", app).href)).load();
    });
    await verifyDelivery();
    observed.legacy = await names(first);
    observed.reloadedChips = await first.locator(".mchip-text").filter({hasText:/Hermès/}).count();
    await shot("reload");

    await send(explicit, second, widgets);
    await entities(second).last().waitFor();
    observed.requestedLive = await names(second);
    await finish(second, {content:descriptions[1], widgets});
    await entities(second).last().waitFor();
    observed.requested = await names(second);
    await shot("explicit");
    await page.reload({waitUntil:"domcontentloaded"});
    await entities(second).last().waitFor();
    observed.requestedReload = await names(second);
    observed.afterExplicit = await names(first);
    const third = turns.nth(2);
    await send(plural, third, widgets);
    await finish(third, {content:titles.join(" / "), widgets});
    assert.deepEqual(await names(third), titles);
    assert.deepEqual(errors, []);
    console.log(lang, JSON.stringify(observed));
    return observed;
  } catch (error) {
    await shot("failure");
    console.error(lang, observed, errors);
    throw error;
  } finally { await page.close(); }
}

(async () => {
  const browser = await chromium.launch();
  try {
    const card = ["Hermès International"];
    const clean = {held:0, live:[], done:[], chips:0, legacy:[], reloadedChips:0,
      requestedLive:card, requested:card, requestedReload:card, afterExplicit:[]};
    assert.deepEqual([await check(browser, "fr"), await check(browser, "en")], [clean, clean]);
  } finally { await browser.close(); }
})().catch(err => {console.error(err); process.exitCode = 1;});
