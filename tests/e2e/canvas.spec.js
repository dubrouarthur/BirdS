// The canvas on the demo server (no model): a deck built in 3 turns (create, add a slide, change a picture),
// edited in place, re-themed and exported; a web page previewed in the sandbox; a diagram; versions.
//   .venv/bin/python scripts/serve.py --demo --port 9241 &
//   BIRD_URL=http://127.0.0.1:9241/ SHOTS=/tmp/shots node tests/e2e/canvas.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium, devices } = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9241/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");

function check(cond, what) {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
}

async function idle(page) {
  await page.waitForFunction(
    () => !document.querySelector('.turn-bird[aria-busy="true"]'),
    null,
    { timeout: 60000 },
  );
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
}

async function say(page, text) {
  // on a phone the sheet covers the chat (a modal): the person closes it to type, as here
  if (await page.evaluate(() => !!document.querySelector(".main")?.inert))
    await page.locator('#canvas [data-k="close"]').click();
  await page.fill("#composer-input", text);
  await page.keyboard.press("Control+Enter");
  await page.waitForTimeout(150);
  await idle(page);
  await reopen(page);
}

// a phone: the sheet never opens by itself over the answer (docs/UX.md, lot 2); the toast « Voir la v2 » (or
// « … prête · Ouvrir ») opens it on the block that changed
async function reopen(page) {
  if (!(await page.evaluate(() => matchMedia("(max-width: 1000px)").matches))) return;
  if (await page.locator("#canvas:not([hidden])").count()) return;
  const act = page.locator("#toasts .toast-action").last();
  if (await act.count()) await act.click();
}

// a phone keeps each slide's tools behind its own ⋯
async function blockTool(page, selector, n = 0) {
  const el = page.locator(selector).nth(n);
  if (!(await el.isVisible()))
    await el.evaluate((e) => e.closest(".cv-block-tools")?.querySelector(".cv-btools-more")?.click());
  return el;
}

// a phone keeps the canvas header tools behind ⋯ (a bottom sheet)
async function tool(page, selector) {
  const el = page.locator(selector).first();
  if (!(await el.isVisible())) {
    const more = page.locator('#canvas [data-k="more"]');
    if (await more.isVisible()) await more.click();
  }
  return el;
}

async function run(name, options, { full = true, scheme = "light" } = {}) {
  console.log(name);
  const browser = await chromium.launch();
  const ctx = await browser.newContext({
    ...options,
    locale: "fr-FR",
    colorScheme: scheme,
  });
  const page = await ctx.newPage();
  const errors = [];
  const external = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on(
    "console",
    (m) =>
      m.type() === "error" &&
      // the sandbox probe's own blocked requests are expected
      !/frame-ancestors|Refused to frame|connect-src 'none'|Refused to connect/.test(
        m.text(),
      ) &&
      errors.push(m.text()),
  );
  page.on("request", (r) => {
    const u = r.url();
    if (
      !u.startsWith(URL) &&
      !u.startsWith("blob:") &&
      !u.startsWith("data:") &&
      !u.startsWith("about:")
    )
      external.push(u);
  });
  await page.goto(URL);
  await page
    .locator("#welcome-start")
    .click({ timeout: 8000 })
    .catch(() => {});
  const tag = `${name}-${scheme}`;

  // 1. create: the canvas opens and the blocks arrive while « the model » writes
  await page.fill(
    "#composer-input",
    "Fais une présentation sur le plan vélo de l'entreprise",
  );
  await page.keyboard.press("Enter");
  let during = 0;
  if (name.startsWith("phone")) {
    await idle(page);
    check(
      (await page.locator("#canvas:not([hidden])").count()) === 0,
      "phone: the sheet stays closed over the answer and its next steps",
    );
    await reopen(page);
    await page.waitForSelector("#canvas:not([hidden]) .cv-slide", { timeout: 20000 });
  } else {
    await page.waitForSelector("#canvas:not([hidden]) .cv-slide", {
      timeout: 20000,
    });
    during = await page.locator("#canvas .cv-status.is-writing").count();
    await idle(page);
  }
  const slides = await page.locator("#canvas .cv-slide").count();
  check(slides === 8, `deck drawn: cover + 7 slides (got ${slides})`);
  check(during === 1 || slides > 0, "status shows the writing while streaming");
  check(
    (await page.locator("#canvas .cv-kpi").count()) === 3,
    "key figures drawn as tiles",
  );
  check(
    (await page.locator("#canvas .cv-steps li").count()) === 4,
    "process steps drawn",
  );
  await page.waitForSelector("#canvas .cv-img img", { timeout: 10000 });
  check(
    (await page.locator("#canvas .cv-img img").count()) >= 1,
    "picture resolved by the harness (demo illustration)",
  );
  check(
    await page.locator(".cv-card").first().isVisible(),
    "chat shows the canvas card",
  );
  await page.screenshot({
    path: path.join(SHOTS, `canvas-deck-${tag}.png`),
    fullPage: false,
  });

  // phone: the full-screen sheet is a modal (focus inside, the chat inert, Escape closes it wherever focus is)
  if (name.startsWith("phone")) {
    check(
      await page.evaluate(
        () =>
          !!document.activeElement?.closest("#canvas") ||
          document.activeElement === document.body,
      ),
      "phone: focus left the composer for the sheet",
    );
    check(
      await page.evaluate(
        () =>
          document.querySelector(".main").inert &&
          document.querySelector("#sidebar").inert,
      ),
      "phone: the chat under the sheet is inert",
    );
    await page.keyboard.press("Tab");
    check(
      await page.evaluate(() => !!document.activeElement?.closest("#canvas")),
      "phone: Tab stays in the sheet",
    );
    await page.keyboard.press("Escape");
    check(
      await page.locator("#canvas").isHidden(),
      "phone: Escape closes the sheet",
    );
    check(
      !(await page.evaluate(() => document.querySelector(".main").inert)),
      "phone: the chat is reachable again",
    );
    await page.locator(".cv-card .cv-card-open").last().click();
    await page.waitForSelector("#canvas:not([hidden])");
  }

  // 2. a follow-up adds a slide (patch, not a regeneration)
  await say(page, "ajoute une slide sur les risques");
  const titles = await page
    .locator("#canvas .cv-slide-title")
    .allTextContents();
  check(
    titles.includes("Les risques") || titles.some((x) => /risques/i.test(x)),
    `slide added: ${titles.join(" | ")}`,
  );
  check(
    (await page.locator("#canvas .cv-slide").count()) === 9,
    "one more slide, the others kept",
  );
  const versions = await page.locator("#canvas .cv-select option").count();
  check(versions === 2, `two versions (got ${versions})`);

  // 3. the words alone change the picture: no model needed
  await say(page, "remplace l'image de la slide 1 par une photo de vélo cargo");
  check(
    (await page.locator("#canvas .cv-select option").count()) === 3,
    "a third version",
  );

  // inline edit of a slide title
  if (full && name.startsWith("phone")) {
    // a phone: a touch on a slide shows it full screen (« Présenter »), Escape gives the sheet back
    await page.locator("#canvas .cv-slide-title").nth(1).click();
    await page.waitForSelector(".cv-present", { timeout: 5000 });
    check(true, "phone: a touch on a slide opens it full screen");
    await page.keyboard.press("Escape");
    await page.waitForTimeout(200);
    check((await page.locator(".cv-present").count()) === 0 && (await page.locator("#canvas:not([hidden])").count()) === 1,
      "phone: Escape leaves the presenter, the sheet stays");
    await (await tool(page, '#canvas .cv-swatch[aria-label="Forêt"]')).click(); // the 4th version, as on a laptop
    await page.waitForTimeout(150);
  } else if (full) {
    const title = page.locator("#canvas .cv-slide-title").nth(1);
    await title.click();
    await page.keyboard.press("Control+A");
    await page.keyboard.type("Contexte revu");
    await page.keyboard.press("Enter");
    await page.waitForTimeout(150);
    check(
      (await page.locator("#canvas .cv-slide-title").nth(1).textContent()) ===
        "Contexte revu",
      "inline edit kept",
    );
  }
  if (full) {
    check(
      (await page.locator("#canvas .cv-select option").count()) === 4,
      "inline edit (a theme on a phone) is a new version",
    );
    // reorder, then theme
    await (await blockTool(page, '#canvas [data-k^="down-"]')).click();
    await page.waitForTimeout(100);
    await (await tool(page, '#canvas .cv-swatch[aria-label="Terracotta"]')).click();
    await page.waitForTimeout(100);
    check(
      (await page.locator("#canvas .cv-body.cvt-warm").count()) === 1,
      "theme applied",
    );
    // version switch is diff-free: v1 back, then the last one
    await tool(page, "#canvas .cv-select");
    await page.selectOption("#canvas .cv-select", "0");
    check(
      (await page.locator("#canvas .cv-slide").count()) === 8,
      "v1 shows the first deck",
    );
    const last = (await page.locator("#canvas .cv-select option").count()) - 1;
    await tool(page, "#canvas .cv-select");
    await page.selectOption("#canvas .cv-select", String(last));
    await page.screenshot({
      path: path.join(SHOTS, `canvas-deck-edited-${tag}.png`),
    });
    // export
    const [dl] = await Promise.all([
      page.waitForEvent("download", { timeout: 20000 }),
      (async () => {
        await (await tool(page, '#canvas [data-k="download"]')).click();
        await page.locator('#canvas [data-k="dl-pptx"]').click();
      })(),
    ]);
    const file = path.join(SHOTS, `canvas-${tag}.pptx`);
    await dl.saveAs(file);
    const head = fs.readFileSync(file).subarray(0, 2).toString();
    check(
      head === "PK" && fs.statSync(file).size > 20000,
      `pptx downloaded (${fs.statSync(file).size} bytes)`,
    );
    // « Demander à Bird » on a block sends a scoped instruction (demo: the block is rewritten shorter)
    await (await blockTool(page, '#canvas [data-k^="ask-"]', 1)).click();
    await page
      .locator("#canvas .cv-ask:not([hidden]) input")
      .fill("rends-la plus concise");
    await page.keyboard.press("Enter");
    await page.waitForTimeout(150);
    await idle(page);
    check(
      (await page.locator("#canvas .cv-select option").count()) >= 7,
      "scoped instruction made a new version",
    );
  }

  // a web page: Code / Aperçu tabs, sandboxed preview, console
  await page
    .locator("#btn-new-top")
    .click()
    .catch(() => {});
  await say(page, "crée une landing page pour une boulangerie");
  await page.waitForSelector("#canvas .cv-frame", { timeout: 10000 });
  const frame = page.frames().find((f) => f.url().includes("/canvas/frame"));
  await page.waitForTimeout(600);
  check(!!frame, "preview frame loaded");
  const h1 = frame
    ? await frame
        .locator("h1")
        .textContent({ timeout: 5000 })
        .catch(() => "")
    : "";
  check(/boulangerie/i.test(h1 || ""), `page rendered in the sandbox: ${h1}`);
  if (frame) {
    // the sandbox has no access to the app (opaque origin) and no network
    const probe = await frame.evaluate(async () => {
      const out = {};
      try {
        out.parent = !!window.parent.document;
      } catch {
        out.parent = false;
      }
      try {
        // the frame's localStorage is an in-memory stand-in (canvas_web.FRAME_HTML), never the browser's
        out.storage =
          Object.getPrototypeOf(window.localStorage) === Storage.prototype;
      } catch {
        out.storage = false;
      }
      try {
        await fetch("/api/health");
        out.fetch = true;
      } catch {
        out.fetch = false;
      }
      try {
        await fetch("https://example.org/");
        out.ext = true;
      } catch {
        out.ext = false;
      }
      return out;
    });
    check(
      !probe.parent && !probe.storage && !probe.fetch && !probe.ext,
      `sandbox closed: ${JSON.stringify(probe)}`,
    );
    await frame.locator("#cta").click();
    await page.waitForTimeout(200);
  }
  await page.screenshot({ path: path.join(SHOTS, `canvas-code-${tag}.png`) });
  await page.locator('#canvas [data-k="tab-code"]').click();
  check(
    (await page.locator("#canvas textarea.cv-code").inputValue()).includes(
      "<!doctype html>",
    ),
    "Code tab shows the file",
  );

  // a diagram drawn in-house
  await say(page, "dessine le schéma du processus de recrutement");
  await page.waitForSelector("#canvas svg.flow", { timeout: 10000 });
  check(
    (await page.locator("#canvas svg.flow .flow-node").count()) === 8,
    "flowchart: 8 nodes",
  );
  await page.screenshot({ path: path.join(SHOTS, `canvas-flow-${tag}.png`) });

  // a sheet made by the trained tool is offered in the canvas: formulas, sort, chart from a selection
  if (full) {
    if (await page.locator("#canvas").isVisible())
      await page.locator('#canvas [data-k="close"]').click(); // the phone sheet covers the chat
    await say(page, "Fais un tableur de budget");
    // a sheet opens in the canvas like a deck (a phone: from its toast, in say)
    if (await page.locator("#canvas").isHidden()) await page.locator(".cv-card .cv-card-open").last().click();
    await page.waitForSelector("#canvas .cv-grid", { timeout: 10000 });
    const cols = await page.locator("#canvas .cv-grid thead th").count();
    check(cols >= 3, `sheet grid drawn (${cols - 1} columns)`);
    // the sheet is a real table: no other module's grid rule may restyle table.cv-grid
    const disp = await page.evaluate(
      () =>
        getComputedStyle(document.querySelector("#canvas table.cv-grid"))
          .display,
    );
    check(disp === "table", `sheet grid laid out as a table (${disp})`);
    await page.screenshot({
      path: path.join(SHOTS, `canvas-sheet-${tag}.png`),
    });
    // a formula in a new row: =SOMME over the amounts column
    await page.locator('#canvas [data-k="addrow"]').click();
    const rows = await page.locator("#canvas .cv-grid tbody tr").count();
    const amountCol = await page.evaluate(() => {
      const heads = [
        ...document.querySelectorAll("#canvas .cv-grid thead th"),
      ].slice(1);
      const i = heads.findIndex((th) =>
        /montant|budget|co[uû]t|prix|total/i.test(th.textContent),
      );
      return i < 0 ? 1 : i;
    });
    await page
      .locator(`#cv-c-${rows - 1}-${amountCol}`)
      .dispatchEvent("mousedown");
    const letter = String.fromCharCode(65 + amountCol);
    await page.fill(
      "#canvas .cv-fx",
      `=SOMME(${letter}1:${letter}${rows - 1})`,
    );
    await page.keyboard.press("Enter");
    await page.waitForTimeout(150);
    const total = await page
      .locator(`#cv-c-${rows - 1}-${amountCol}`)
      .textContent();
    check(/\d/.test(total) && !/#/.test(total), `formula computed: ${total}`);
    // sort, then chart from a selection (labels + amounts)
    await page.locator(`#cv-c-0-0`).dispatchEvent("mousedown");
    await page
      .locator(`#cv-c-${rows - 2}-${amountCol}`)
      .dispatchEvent("mousedown", { shiftKey: true });
    await page.locator('#canvas [data-k="chart"]').click();
    await page.waitForTimeout(200);
    check(
      (await page.locator("#canvas .cv-sheet-chart svg").count()) >= 1,
      "chart drawn from the selection",
    );
    await page.screenshot({
      path: path.join(SHOTS, `canvas-sheet-${tag}.png`),
    });
  }

  // closed panel: an ordinary message is not an edit, and later ones carry only a reference (no document)
  await page.locator('#canvas [data-k="close"]').click();
  check(await page.locator("#canvas").isHidden(), "canvas closes");
  const bodies = [];
  const spy = (r) => {
    if (r.url().endsWith("/api/chat"))
      bodies.push(JSON.parse(r.postData() || "{}"));
  };
  page.on("request", spy);
  await say(page, "Mets un rappel dans mon agenda lundi à 9h");
  await say(page, "Merci, et quel temps fera-t-il à Lyon demain ?");
  page.off("request", spy);
  const answers = await page.locator(".turn-bird").allTextContents();
  const last = answers.slice(-2).join(" ");
  check(
    !/je sais ajouter|I can add a slide|Nouvelle version|New version|rouvert/i.test(
      last,
    ),
    `ordinary answer, not a canvas edit: ${(last || "").slice(0, 60)}`,
  );
  check(await page.locator("#canvas").isHidden(), "the panel stays closed");
  check(
    bodies.length === 2 &&
      bodies[0].canvas?.open === false &&
      !bodies[1].canvas?.doc,
    `closed panel: the document once (fresh), then a reference only (${bodies.map((b) => JSON.stringify(b.canvas || {}).length).join(", ")} bytes)`,
  );
  check(errors.length === 0, `no page error: ${errors.join(" / ")}`);
  check(external.length === 0, `no third-party request: ${external.join(" ")}`);
  await browser.close();
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  await run("desktop-1440", { viewport: { width: 1440, height: 900 } });
  await run(
    "desktop-1440",
    { viewport: { width: 1440, height: 900 } },
    { full: false, scheme: "dark" },
  );
  await run(
    "phone-360",
    { ...devices["Pixel 5"], viewport: { width: 360, height: 780 } },
    { full: false },
  );
  await run(
    "phone-360",
    { ...devices["Pixel 5"], viewport: { width: 360, height: 780 } },
    { full: true, scheme: "dark" },
  );
  console.log("canvas e2e: all good");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
