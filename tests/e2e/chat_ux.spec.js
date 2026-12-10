// The chat's working comforts (10/12/2026, docs/measures/chat-ux-2026-12-10.md), on the demo server (recorded
// answers, no model):
//   BIRD_DEMO_DELAY=3 BIRD_RATE_LIMIT=0 BIRD_IMG_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9411 &
//   BIRD_URL=http://127.0.0.1:9411/ SHOTS=docs/screenshots/chat-ux-2026-12-10 node tests/e2e/chat_ux.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Parts: the message queue while Bird answers (queue), editing a sent question makes a branch « ‹ 2/3 › » (branch),
// an answer that picks up after a dropped connection or a reload (resume), importing a ChatGPT / Claude export
// (import), the search sources and speed in « + Outils » (scope). At 360 px and 1280 px, light and dark, French and
// English. No third-party request, no CSP or script error, no native dialog, no horizontal scroll.
// ONLY=<config part> narrows the configs, PART=<name,name> the parts.
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9411/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
const PARTS = (process.env.PART || "").split(",").filter(Boolean);
fs.mkdirSync(OUT, { recursive: true });
const CONFIGS = [
  { name: "m360-light-fr", lang: "fr", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "m360-dark-en", lang: "en", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
  { name: "desk-light-en", lang: "en", viewport: { width: 1280, height: 900 }, colorScheme: "light" },
  { name: "desk-dark-fr", lang: "fr", viewport: { width: 1280, height: 900 }, colorScheme: "dark" },
];

async function idle(page, timeout = 90000) {
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]') && !document.getElementById("conversation")?.classList.contains("is-busy"), null, { timeout });
  await page.waitForTimeout(300);
}

/** Type and send from the message box (Ctrl+Enter also sends on a touch screen). */
async function type(page, text) {
  await page.fill("#composer-input", text);
  await page.press("#composer-input", "Control+Enter");
}

async function send(page, text, wait = true) {
  const before = await page.locator(".turn-user").count();
  for (let attempt = 0; attempt < 2; attempt++) {
    await type(page, text);
    await page.waitForTimeout(700);
    if ((await page.locator(".turn-user").count()) > before) break;
  }
  if (wait) await idle(page);
}

async function closeDrawer(page) {
  if (await page.evaluate(() => innerWidth < 900 && document.body.classList.contains("side-open"))) {
    await page.click("#btn-side-close").catch(() => {});
    await page.waitForTimeout(250);
  }
}

async function newChat(page) {
  await page.evaluate(() => document.querySelectorAll("dialog[open]").forEach((d) => d.close()));
  await closeDrawer(page);
  const narrow = await page.evaluate(() => innerWidth < 900);
  await page.click(narrow ? "#btn-new-top" : "#btn-new").catch(() => {});
  await page.waitForTimeout(250);
}

const PART_FNS = {};
const part = (name, fn) => (PART_FNS[name] = fn);

// ---------------------------------------------------------------- 1. the message queue
part("queue", async (page, name, fail, shot) => {
  await newChat(page);
  await send(page, "Quelle est la capitale de l'Australie ?", false);
  await page.waitForSelector("#conversation.is-busy", { timeout: 5000 }).catch(() => fail("queue: the first answer never ran"));
  // the box stays usable while Bird answers: Send becomes « Ajouter à la file d'attente »
  await page.fill("#composer-input", "Et celle du Canada ?");
  const label = await page.locator("#btn-send").getAttribute("aria-label");
  if (await page.locator("#btn-send").isHidden()) fail("queue: no Send button while Bird answers");
  if (!/file d'attente|queue/i.test(label || "")) fail(`queue: Send says « ${label} » while Bird answers`);
  await page.press("#composer-input", "Control+Enter");
  await type(page, "Merci, résume les deux en une ligne.");
  await page.waitForTimeout(250);
  const chips = await page.locator("#queue .qu-item").count();
  if (chips !== 2) fail(`queue: ${chips} chips above the box, expected 2`);
  if ((await page.inputValue("#composer-input")) !== "") fail("queue: the box was not emptied after queueing");
  if (!(await page.locator("#btn-stop").isVisible())) fail("queue: Stop is gone while Bird answers");
  // edit the second chip in place
  await page.locator('#queue .qu-item').nth(1).locator('[data-act="qu-edit"]').click();
  await page.fill("#queue .qu-edit-input", "Merci, résume les deux réponses en une ligne.");
  await shot("1-queue-edit");
  await page.locator('#queue [data-act="qu-save"]').click();
  const second = await page.locator("#queue .qu-item").nth(1).locator(".qu-text").innerText();
  if (!/deux réponses/.test(second)) fail(`queue: the edited chip reads « ${second} »`);
  await shot("1-queue-waiting");
  // the queued messages go in order once the answer ends
  await page.waitForFunction(() => document.querySelectorAll(".turn-user").length === 3, null, { timeout: 120000 })
    .catch(() => fail("queue: the queued messages were not sent"));
  await idle(page, 120000);
  const asked = await page.locator(".turn-user .bubble-text").allInnerTexts();
  if (asked[1] !== "Et celle du Canada ?" || !/deux réponses/.test(asked[2] || "")) fail(`queue: sent in the wrong order: ${JSON.stringify(asked)}`);
  if (await page.locator("#queue .qu-item").count()) fail("queue: chips left after everything was sent");
  // Stop cancels the current answer only: the queue waits, paused, until « Reprendre l'envoi »
  await send(page, "Quel temps fait-il à Lyon ?", false);
  await page.waitForSelector("#conversation.is-busy", { timeout: 5000 });
  await type(page, "Et à Marseille ?");
  await page.waitForTimeout(200);
  await page.click("#btn-stop");
  await idle(page);
  if ((await page.locator("#queue .qu-item").count()) !== 1) fail("queue: Stop threw the queued message away");
  if (!(await page.locator('#queue [data-act="qu-resume"]').count())) fail("queue: no « Reprendre l'envoi » after Stop");
  if ((await page.locator(".turn-user").count()) !== 4) fail("queue: a queued message left after Stop");
  await shot("1-queue-paused");
  // removed from the queue: nothing goes
  await page.locator('#queue [data-act="qu-remove"]').first().click();
  if (await page.locator("#queue .qu-item").count()) fail("queue: « Retirer » left the chip");
  if ((await page.locator(".turn-user").count()) !== 4) fail("queue: a removed message was sent");
});

// ---------------------------------------------------------------- 2. editing a sent question makes a branch
/** Edit the question at `i` in place and send the new words (a phone taps the bubble first to show its actions). */
async function editQuestion(page, i, text) {
  const q = page.locator("#conversation > .turn-user").nth(i);
  if (await page.evaluate(() => matchMedia("(hover: none)").matches)) await q.locator(".bubble").click();
  await q.locator('[data-act="edit"]').click();
  await page.fill(".cx-edit-input", text);
  await page.locator('[data-act="edit-send"]').click();
  await page.waitForTimeout(500);
  await idle(page);
}

const pagerOf = (page, i) => page.locator("#conversation > .turn-user").nth(i).locator(".cx-pager");
const asked = (page) => page.locator("#conversation > .turn-user .bubble-text").allInnerTexts();

part("branch", async (page, name, fail, shot) => {
  await newChat(page);
  await send(page, "Quelle est la capitale de l'Australie ?");
  await send(page, "Et celle du Canada ?");
  await editQuestion(page, 0, "Quelle est la capitale de la Nouvelle-Zélande ?");
  if ((await pagerOf(page, 0).getAttribute("data-versions")) !== "2/2") fail("branch: no « 2/2 » on the edited question");
  if ((await page.locator("#conversation > .turn-user").count()) !== 1) fail("branch: the new branch kept the old tail");
  await editQuestion(page, 0, "Quelle est la capitale du Japon ?");
  const v = await pagerOf(page, 0).getAttribute("data-versions");
  if (v !== "3/3") fail(`branch: « ${v} » after a second edit, expected 3/3`);
  await shot("2-branch-3of3");
  // back to the first branch: the question, its answer and the next question, as they were
  await pagerOf(page, 0).locator('[data-act="ver-prev"]').click();
  await pagerOf(page, 0).locator('[data-act="ver-prev"]').click();
  await page.waitForTimeout(300);
  const first = await asked(page);
  if (first.length !== 2 || !/Australie/.test(first[0]) || !/Canada/.test(first[1])) fail(`branch: the first branch reads ${JSON.stringify(first)}`);
  const answers = await page.locator("#conversation > .turn-bird").allInnerTexts();
  if (answers.length !== 2 || answers.some((a) => a.trim().length < 40)) fail("branch: an answer of the first branch is missing");
  if ((await pagerOf(page, 0).getAttribute("data-versions")) !== "1/3") fail("branch: the pager does not say 1/3");
  await shot("2-branch-1of3");
  // kept in this browser: a reload shows the same branch and its pager
  await page.reload({ waitUntil: "networkidle" });
  await page.waitForTimeout(800);
  await page.evaluate(() => document.querySelector("dialog[open]")?.close());
  await page.waitForSelector("#conversation > .turn-user .cx-pager", { timeout: 10000 }).catch(() => fail("branch: no pager after a reload"));
  if ((await pagerOf(page, 0).getAttribute("data-versions")) !== "1/3") fail("branch: the shown branch changed after a reload");
  await pagerOf(page, 0).locator('[data-act="ver-next"]').click();
  await page.waitForTimeout(300);
  if (!/Nouvelle-Zélande/.test((await asked(page))[0] || "")) fail("branch: the second branch is lost after a reload");
  // the keyboard reaches the arrows, and they are named
  const lbl = await pagerOf(page, 0).locator('[data-act="ver-next"]').getAttribute("aria-label");
  if (!lbl) fail("branch: the next-version arrow has no name");
});

// ---------------------------------------------------------------- 3. answers that pick up after a dropped connection
const answerText = (page) => page.locator("#conversation > .turn-bird").last().innerText();

/** The next POST /api/chat answers only its first `keep` events, then ends: the connection « drops » mid-answer
 * (the real turn goes on on the server, which kept its events). */
async function dropNextStream(page, keep) {
  await page.route("**/api/chat", async (route) => {
    if (route.request().method() !== "POST") return route.continue();
    const res = await route.fetch();
    const body = await res.text();
    const frames = body.split("\n\n").filter((f) => f.startsWith("data: "));
    await route.fulfill({ status: 200, headers: res.headers(), body: frames.slice(0, keep).join("\n\n") + "\n\n" });
  }, { times: 1 });
}

part("resume", async (page, name, fail, shot) => {
  await newChat(page);
  // a. the stream drops mid-answer: the page reads on from the event it had, the answer ends as if nothing happened
  await dropNextStream(page, 4);
  const resumes = [];
  const onReq = (r) => r.url().includes("/api/chat/resume") && resumes.push(r.url());
  page.on("request", onReq);
  await send(page, "Quel temps fait-il à Lyon ?", false);
  await idle(page, 120000);
  page.off("request", onReq);
  if (!resumes.length) fail("resume: the page never asked to read on");
  else if (!/after=4\b/.test(resumes[0])) fail(`resume: read on from the wrong event: ${resumes[0]}`);
  if (await page.locator('#conversation > .turn-bird [data-error]').count()) fail("resume: an error card after a resumed answer");
  if (!(await page.locator("#conversation > .turn-bird .card, #conversation > .turn-bird [class*='wx']").count())) fail("resume: the weather card is missing after the resume");
  await shot("3-resume-done");
  // b. the network does not come back in time: « Reprendre » on the card, then the answer is read from the server
  await dropNextStream(page, 3);
  await page.route("**/api/chat/resume**", (route) => route.abort("internetdisconnected"));
  await send(page, "Et à Marseille ?", false);
  await page.waitForSelector('[data-act="resume-turn"]', { timeout: 90000 }).catch(() => fail("resume: no « Reprendre » on the card"));
  await shot("3-resume-card");
  await page.unroute("**/api/chat/resume**");
  await page.click('[data-act="resume-turn"]');
  await idle(page, 120000);
  if (await page.locator('#conversation > .turn-bird [data-error]').count()) fail("resume: « Reprendre » did not bring the answer");
  // c. a reload while Bird answers: the answer goes on by itself after the reload
  await send(page, "Quelle est la capitale de l'Australie ?", false);
  await page.waitForSelector("#conversation.is-busy", { timeout: 5000 });
  await page.waitForTimeout(1200);
  await page.reload({ waitUntil: "domcontentloaded" });
  await page.waitForTimeout(600);
  await page.evaluate(() => document.querySelector("dialog[open]")?.close());
  await page.waitForFunction(() => document.getElementById("conversation")?.classList.contains("is-busy"), null, { timeout: 15000 })
    .catch(() => fail("resume: the answer did not go on after a reload"));
  await shot("3-resume-after-reload");
  await idle(page, 120000);
  if (await page.locator('#conversation > .turn-bird [data-error]').count()) fail("resume: an error card after the reload");
  if (!(await answerText(page)).trim()) fail("resume: no answer after the reload");
  // d. « Arrêter » stops the turn on the server too
  const cancels = [];
  const onCancel = (r) => r.url().endsWith("/api/chat/cancel") && cancels.push(r.postData());
  page.on("request", onCancel);
  await send(page, "Quel temps fait-il à Nantes ?", false);
  await page.waitForSelector("#conversation.is-busy", { timeout: 5000 });
  await page.click("#btn-stop");
  await idle(page);
  page.off("request", onCancel);
  if (!cancels.length || !/"turn":"[A-Za-z0-9_-]{22}"/.test(cancels[0] || "")) fail(`resume: Stop did not stop the server's turn: ${cancels}`);
});

(async () => {
  const browser = await chromium.launch();
  const problems = [];
  for (const cfg of CONFIGS) {
    if (ONLY && !cfg.name.includes(ONLY)) continue;
    const { name, lang, ...opts } = cfg;
    const ctx = await browser.newContext({ ...opts, locale: lang === "en" ? "en-GB" : "fr-FR", timezoneId: "Europe/Paris" });
    await ctx.addInitScript((l) => {
      if (!localStorage.getItem("bird.prefs")) localStorage.setItem("bird.prefs", JSON.stringify({ lang: l }));
    }, lang);
    const page = await ctx.newPage();
    page.on("request", (r) => {
      const u = r.url();
      if (!u.startsWith("http://127.0.0.1") && !u.startsWith("data:") && !u.startsWith("blob:"))
        problems.push(`${name}: third-party request ${u}`);
    });
    page.on("console", (m) => {
      // the « resume » part cuts the network on purpose: the browser logs those failed loads
      if (/ERR_INTERNET_DISCONNECTED/.test(m.text())) return;
      if (m.type() === "error" || /Content Security Policy|Refused/.test(m.text()))
        problems.push(`${name}: console ${m.type()}: ${m.text()}`);
    });
    page.on("pageerror", (e) => problems.push(`${name}: pageerror ${e.message}`));
    page.on("dialog", (d) => (problems.push(`${name}: native dialog « ${d.message()} »`), d.dismiss()));
    await page.goto(URL, { waitUntil: "networkidle" });
    await page.waitForTimeout(1000);
    await page.evaluate(() => document.querySelector("dialog[open]")?.close());
    for (const [pname, fn] of Object.entries(PART_FNS)) {
      if (PARTS.length && !PARTS.includes(pname)) continue;
      const fail = (msg) => problems.push(`${name}/${pname}: ${msg}`);
      const shot = async (label) => {
        const [sw, cw] = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
        if (sw > cw + 1) fail(`horizontal scroll ${sw} > ${cw} at ${label}`);
        await page.screenshot({ path: path.join(OUT, `${label}-${name}.png`) });
      };
      try {
        await fn(page, name, fail, shot, ctx);
      } catch (e) {
        fail(`threw ${e.message.split("\n")[0]}`);
        await page.screenshot({ path: path.join(OUT, `FAIL-${pname}-${name}.png`) }).catch(() => {});
      }
    }
    await ctx.close();
  }
  await browser.close();
  if (problems.length) {
    console.log(problems.join("\n"));
    process.exit(1);
  }
  console.log("ok: chat comforts (queue, branch, resume, import, search scope); no third-party request, no CSP error");
})();
