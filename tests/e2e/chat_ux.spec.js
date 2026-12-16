// The chat's working comforts (10/12/2026, docs/measures/chat-ux-2026-12-10.md), on the demo server (recorded
// answers, no model):
//   BIRD_DEMO_DELAY=3 BIRD_RATE_LIMIT=0 BIRD_IMG_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9411 &
//   BIRD_URL=http://127.0.0.1:9411/ SHOTS=docs/screenshots/chat-ux-2026-12-10 node tests/e2e/chat_ux.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Parts: the message queue while Bird answers (queue), editing a sent question makes a branch « ‹ 2/3 › » (branch),
// an answer that picks up after a dropped connection or a reload (resume), importing a ChatGPT / Claude export
// (import), direct catalogue access (connectors), the actions and search settings in « + Outils » (scope).
// At 360 px and 1280 px, light and dark, French and
// English. No third-party request, no CSP or script error, no native dialog, no horizontal scroll.
// ONLY=<config part> narrows the configs, PART=<name,name> the parts.
const { chromium } = require("playwright");
const { navTo, settingsSection } = require("./nav-ui"); // the profile menu's entries, Réglages sections (UI/UX batch B)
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
  const fresh = page.locator(narrow ? "#btn-new-top" : "#btn-new");
  // A phone already on an empty chat disables the pencil. Do not wait for a click timeout.
  if (await fresh.isEnabled()) await fresh.click();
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
  else await q.hover(); // with a mouse, the question's actions show when it is pointed at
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
  // Wait for this turn's actual checkpoint, then verify its GET, even if the replay finishes in a single frame.
  const opened = page.waitForResponse("**/api/chat");
  await type(page, "Quelle est la capitale de l'Australie ?");
  const id = (await opened).headers()["x-bird-turn"];
  await page.waitForFunction(id => {
    const conv = JSON.parse(localStorage.getItem("bird.conv." + localStorage.getItem("bird.current")));
    return id && conv?.turns.at(-1)?.resume?.id === id;
  }, id, { timeout: 5000 });
  const replay = page.waitForResponse(r => r.url().includes(`/api/chat/resume?turn=${id}&after=0`), { timeout: 15000 });
  await page.reload({ waitUntil: "domcontentloaded" });
  if (!(await replay).ok()) fail("resume: replay unavailable after reload");
  await page.evaluate(() => document.querySelector("dialog[open]")?.close());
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

// ---------------------------------------------------------------- 4. importing a ChatGPT / Claude export
const zlib = require("zlib");

/** A .zip as the services ship it (conversations.json deflated beside other files). */
function zipOf(files) {
  const locals = [];
  const central = [];
  let offset = 0;
  for (const [name, text] of files) {
    const raw = Buffer.from(text, "utf8");
    const data = zlib.deflateRawSync(raw);
    const n = Buffer.from(name, "utf8");
    const lh = Buffer.alloc(30);
    lh.writeUInt32LE(0x04034b50, 0);
    lh.writeUInt16LE(8, 8);
    lh.writeUInt32LE(data.length, 18);
    lh.writeUInt32LE(raw.length, 22);
    lh.writeUInt16LE(n.length, 26);
    const ch = Buffer.alloc(46);
    ch.writeUInt32LE(0x02014b50, 0);
    ch.writeUInt16LE(8, 10);
    ch.writeUInt32LE(data.length, 20);
    ch.writeUInt32LE(raw.length, 24);
    ch.writeUInt16LE(n.length, 28);
    ch.writeUInt32LE(offset, 42);
    locals.push(lh, n, data);
    central.push(ch, n);
    offset += 30 + n.length + data.length;
  }
  const cd = Buffer.concat(central);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(files.length, 8);
  end.writeUInt16LE(files.length, 10);
  end.writeUInt32LE(cd.length, 12);
  end.writeUInt32LE(offset, 16);
  return Buffer.concat([...locals, cd, end]);
}

/** A ChatGPT export of `titles`, each a question and an answer (a tree, as the service writes it). */
function chatgptExport(titles) {
  const t0 = Date.UTC(2026, 2, 3) / 1000;
  return titles.map(([title, q, a], i) => {
    const at = t0 + i * 86400 * 9;
    const msg = (id, role, text, dt) => ({ id, author: { role }, create_time: at + dt, content: { content_type: "text", parts: [text] }, metadata: {} });
    return {
      title,
      create_time: at,
      update_time: at + 60,
      conversation_id: `e2e-${i}`,
      current_node: "a",
      mapping: {
        r: { id: "r", parent: null, children: ["q"], message: null },
        q: { id: "q", parent: "r", children: ["a"], message: msg("q", "user", q, 0) },
        a: { id: "a", parent: "q", children: [], message: msg("a", "assistant", a, 20) },
      },
    };
  });
}

const IMPORT_TITLES = [
  ["Itinéraire vélo Loire", "Un itinéraire de 3 jours à vélo le long de la Loire ?", "Jour 1 : Orléans → Blois (60 km), par la Loire à Vélo. Jour 2 : Blois → Tours (65 km), avec un arrêt à Amboise. Jour 3 : Tours → Saumur (70 km)."],
  ["Lettre de motivation", "Aide-moi à écrire une lettre de motivation pour un poste de chargé de projet énergie.", "Madame, Monsieur,\n\nChargé de projet depuis cinq ans, je souhaite mettre mon expérience des réseaux de chaleur au service de votre équipe…"],
  ["Python : lire un CSV", "Comment lire un CSV avec pandas ?", "```python\nimport pandas as pd\ndf = pd.read_csv(\"donnees.csv\", sep=\";\")\nprint(df.head())\n```"],
  ["Recette de ratatouille", "Une ratatouille pour 4 personnes ?", "2 aubergines, 3 courgettes, 2 poivrons, 4 tomates, 2 oignons, ail, thym. Faites revenir chaque légume à part, puis mijotez 40 minutes."],
  ["Comprendre l'inflation", "Explique l'inflation simplement.", "L'inflation, c'est la hausse générale des prix : avec le même billet, on achète un peu moins qu'avant."],
  ["Plan d'un exposé sur l'eau", "Un plan d'exposé sur le cycle de l'eau ?", "1. Évaporation 2. Condensation 3. Précipitations 4. Ruissellement et infiltration."],
  ["Traduction d'un e-mail", "Traduis en anglais : « Merci pour votre retour rapide. »", "“Thank you for your quick reply.”"],
  ["Idées de week-end en Bretagne", "Des idées pour un week-end en Bretagne ?", "Saint-Malo et ses remparts, la côte de Granit rose, la presqu'île de Crozon."],
];

part("import", async (page, name, fail, shot) => {
  await newChat(page);
  const posts = [];
  const onPost = (r) => r.method() !== "GET" && posts.push(r.url());
  page.on("request", onPost);
  if (await page.evaluate(() => innerWidth < 900)) await page.click("#btn-menu");
  await page.waitForTimeout(300);
  await navTo(page, "#nav-settings");
  await page.waitForSelector('[data-act="hi-open"]', { state: "attached", timeout: 15000 });
  await settingsSection(page, '[data-act="hi-open"]'); // a phone opens Réglages as a list of sections: « Données »
  await page.waitForSelector('[data-act="hi-open"]', { timeout: 15000 });
  await page.locator('[data-act="hi-open"]').scrollIntoViewIfNeeded();
  await page.evaluate(() => scrollBy(0, 120));
  await page.waitForTimeout(500); // the drawer closing on a phone
  await shot("4-import-settings");
  const zip = zipOf([["chat.html", "<html></html>"], ["conversations.json", JSON.stringify(chatgptExport(IMPORT_TITLES))]]);
  await page.setInputFiles('[data-act="hi-file"]', { name: "chatgpt-export.zip", mimeType: "application/zip", buffer: zip });
  await page.waitForSelector("dialog.hi-dialog[open]", { timeout: 10000 }).catch(() => fail("import: no preview"));
  const rows = await page.locator(".hi-row").count();
  if (rows !== IMPORT_TITLES.length) fail(`import: ${rows} rows in the preview, ${IMPORT_TITLES.length} expected`);
  const sum = await page.locator(".hi-sum").innerText();
  if (!/8 conversations · 16 messages/.test(sum)) fail(`import: the summary says « ${sum} »`);
  await page.waitForTimeout(400); // the dialog's rise
  await shot("4-import-preview");
  // the newest first; untick one, filter, select again
  await page.locator(".hi-row input").first().uncheck();
  if (!/\(7\)/.test(await page.locator('[data-act="hi-go"]').innerText())) fail("import: the button does not count the ticked ones");
  await page.fill(".hi-filter", "vélo");
  if ((await page.locator(".hi-row").count()) !== 1) fail("import: the filter does not narrow the list");
  await page.fill(".hi-filter", "");
  if (await hasHScroll(page)) fail("import: horizontal scroll with the preview open");
  await page.click('[data-act="hi-go"]');
  await page.waitForSelector("dialog.hi-dialog", { state: "detached", timeout: 5000 });
  await page.waitForTimeout(300);
  const stored = await page.evaluate(() => JSON.parse(localStorage.getItem("bird.convs") || "[]").filter((c) => c.id.startsWith("gpt-")).length);
  if (stored !== 7) fail(`import: ${stored} conversations kept, 7 expected`);
  if (posts.some((u) => !/\/api\/(health|metrics|telemetry|events)/.test(u))) fail(`import: a request left the page: ${posts.join(", ")}`);
  page.off("request", onPost);
  // the imported conversation opens as any other, its words shown
  if (await page.evaluate(() => innerWidth < 900)) {
    if (await page.locator("#btn-back").isVisible()) await page.click("#btn-back");
    await page.waitForTimeout(300);
    await page.click("#btn-menu").catch(() => {});
  }
  await page.waitForTimeout(300);
  await page.locator("#conv-list").getByText("Python : lire un CSV").first().click().catch(() => fail("import: the conversation is not in the sidebar"));
  await page.waitForSelector("#conversation > .turn-bird", { timeout: 8000 }).catch(() => fail("import: the imported conversation does not open"));
  await closeDrawer(page);
  if (!/read_csv/.test(await page.locator("#conversation").innerText())) fail("import: the answer's words are missing");
  await shot("4-import-opened");
  // a file that is neither export: said, nothing written
  if (await page.evaluate(() => innerWidth < 900)) await page.click("#btn-menu").catch(() => {});
  await page.waitForTimeout(300);
  await navTo(page, "#nav-settings");
  await page.waitForSelector('[data-act="hi-open"]', { state: "attached", timeout: 15000 });
  await settingsSection(page, '[data-act="hi-open"]'); // a phone opens Réglages as a list of sections: « Données »
  await page.waitForSelector('[data-act="hi-open"]', { timeout: 15000 });
  await page.setInputFiles('[data-act="hi-file"]', { name: "notes.json", mimeType: "application/json", buffer: Buffer.from('{"a":1}') });
  await page.waitForFunction(() => /ChatGPT/.test(document.getElementById("toasts")?.innerText || ""), null, { timeout: 8000 })
    .catch(() => fail("import: no message for a foreign file"));
  if (await page.locator("dialog.hi-dialog").count()) fail("import: a preview for a foreign file");
});

const hasHScroll = (page) => page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1);

// ---------------------------------------------------------------- 5. search sources and speed in « + Outils »
async function openToolsMenu(page) {
  // a phone has one « + » (batch B: `[+] [Auto] … [send]`) whose menu holds « Outils et actions rapides »
  if (await page.locator("#btn-tools").isVisible()) await page.click("#btn-tools");
  else {
    await page.click("#btn-photo");
    await page.click("#plus-tools");
  }
  await page.waitForSelector("#slash-menu:not([hidden]) .ss-box", { timeout: 8000 });
}

part("connectors", async (page, name, fail, shot) => {
  await newChat(page);
  const phone = await page.locator("#btn-tools").isHidden();
  const draft = "Mon brouillon…";
  await page.fill("#composer-input", draft);
  const checkCatalog = async (target) => {
    await page.waitForSelector('.cn-catalog[open] input[type="search"]', { timeout: 8000 });
    if (phone && await page.locator("body.side-open, #photo-menu:not([hidden])").count()) fail("mobile menu did not close");
    await page.keyboard.press("Escape");
    await page.waitForSelector(".cn-catalog", { state: "detached", timeout: 3000 });
    if (!(await page.locator(target + ":focus").count())) fail("focus did not return to " + target);
    if ((await page.inputValue("#composer-input")) !== draft) fail("opening the catalogue changed the draft");
  };
  if (phone) await page.click("#btn-menu");
  await page.waitForSelector("#nav-connectors");
  await page.press("#nav-connectors", "Enter");
  await checkCatalog(phone ? "#btn-menu" : "#nav-connectors");
  if (phone) {
    await page.tap("#btn-photo");
    await shot("5-mobile-actions");
    await page.tap("#plus-connectors");
    await checkCatalog("#btn-photo");
  }
  await page.fill("#composer-input", "");
});

part("scope", async (page, name, fail, shot) => {
  await newChat(page);
  await page.evaluate(() => localStorage.removeItem("bird.searchScope"));
  await openToolsMenu(page);
  if (await page.locator(".ss-box details[open]").count()) fail("scope: settings expanded on open");
  const visible = await page.locator("#slash-menu").evaluate((menu) => {
    const r = menu.getBoundingClientRect();
    return [...menu.querySelectorAll(".ss-connect, [role=option], #ss-toggle, .nt-menu-open")].every((item) => {
      const { top, bottom, left, right, width } = item.getBoundingClientRect();
      return width && top >= r.top && bottom <= r.bottom && left >= r.left && right <= r.right;
    });
  });
  if (!visible) fail("scope: clipped quick actions");
  await shot("5-tools");
  const phone = await page.locator("#btn-tools").isHidden();
  const firstGroup = page.locator("#slash-list .slash-group").first();
  const creation = await firstGroup.locator("[role=option]").evaluateAll(nodes => nodes.map(n => n.id));
  if (creation.join(",") !== "slash-deck,slash-doc,slash-sheet,slash-site,slash-code,slash-chart")
    fail("scope: documents and code are not together");
  for (const [arrow, key] of [["Right", "doc"], ["Left", "deck"], ["Down", phone ? "sheet" : "site"], ["Up", "deck"]]) {
    await page.keyboard.press("Arrow" + arrow);
    if ((await page.getAttribute("#composer-input", "aria-activedescendant")) !== "slash-" + key)
      fail("scope: Arrow" + arrow + " did not move to " + key);
  }
  await page.press("#ss-toggle", "Enter");
  const checked = (sel) => page.getAttribute(`[data-ss="${sel}"]`, "aria-checked");
  if ((await checked("sources:web")) !== "true" || (await checked("depth:fast")) !== "true")
    fail("scope: the default is not Web · Quick");
  // a tap: chosen, kept in this browser, the menu stays open
  await page.click('[data-ss="sources:public"]');
  if ((await checked("sources:public")) !== "true") fail("scope: « Sources publiques » not chosen");
  const kept = await page.evaluate(() => localStorage.getItem("bird.searchScope"));
  if (kept !== '{"sources":"public","depth":"fast"}') fail(`scope: kept as ${kept}`);
  if (await page.locator("#slash-menu").isHidden()) fail("scope: the menu closed on a choice");
  // the keyboard: Shift+Tab from the message box reaches the choice, the arrows change it, Escape goes back
  await page.focus("#composer-input");
  await page.keyboard.press("Shift+Tab");
  // The optional notepad and Runner controls follow search in the same tools menu.
  for (const selector of [".nt-menu-open", "#ra-switch"]) {
    if (await page.locator(selector + ":focus").count()) await page.keyboard.press("Shift+Tab");
  }
  const at = await page.evaluate(() => document.activeElement?.dataset?.ss || "");
  if (at !== "depth:fast") fail(`scope: Shift+Tab reached « ${at} »`);
  await page.keyboard.press("ArrowRight");
  if ((await checked("depth:deep")) !== "true") fail("scope: the arrow did not choose « Approfondi »");
  if (await hasHScroll(page)) fail("scope: horizontal scroll with the menu open");
  await shot("5-scope-menu");
  await page.keyboard.press("Shift+Tab");
  if (!(await page.locator('[data-ss="sources:public"]:focus').count())) fail("scope: the selected source is not reachable");
  await page.keyboard.press("Shift+Tab");
  if (!(await page.locator("#ss-toggle:focus").count())) fail("scope: cannot collapse the settings");
  await page.keyboard.press("Shift+Tab");
  if (!(await page.locator('#slash-menu [data-act="cn-catalog"]:focus').count())) fail("scope: the connector catalogue is not reachable");
  await page.keyboard.press("Escape");
  await page.waitForTimeout(150);
  if (!(await page.locator("#slash-menu").isHidden())) fail("scope: Escape did not close the menu");
  if ((await page.evaluate(() => document.activeElement?.id)) !== "composer-input") fail("scope: Escape did not go back to the message box");
  if (!(await page.locator("#btn-tools.has-scope").count())) fail("scope: « + Outils » does not show the narrowed search");
  // the visible button carries the dot: « + Outils » on a desk, « + » on a phone (UI/UX batch B)
  const dot = await page.evaluate(() => {
    const b = ["btn-tools", "btn-photo"].map((id) => document.getElementById(id)).find((e) => e?.offsetParent);
    const pseudo = b?.id === "btn-photo" ? "::before" : "::after";
    return b ? getComputedStyle(b, pseudo).content !== "none" && b.classList.contains("has-scope") : false;
  });
  if (!dot) fail("scope: the visible « + » / « + Outils » shows no dot for the narrowed search");
  await shot("5-scope-mark");
  // the request carries the choice; the model still decides whether to search
  const bodies = [];
  const onReq = (r) => r.method() === "POST" && r.url().endsWith("/api/chat") && bodies.push(JSON.parse(r.postData() || "{}"));
  page.on("request", onReq);
  await send(page, "Quelles aides pour la rénovation énergétique ?");
  const first = bodies[0]?.search;
  if (!first || first.sources !== "public" || first.depth !== "deep") fail(`scope: sent ${JSON.stringify(first)}`);
  // back to the default: nothing kept, nothing sent
  await openToolsMenu(page);
  await page.click("#ss-toggle");
  await page.click('[data-ss="sources:web"]');
  await page.click('[data-ss="depth:fast"]');
  if (await page.evaluate(() => localStorage.getItem("bird.searchScope"))) fail("scope: the default is stored");
  await page.keyboard.press("Escape");
  await send(page, "Et pour une copropriété ?");
  page.off("request", onReq);
  if (bodies.length < 2 || "search" in bodies[1]) fail(`scope: the default sent ${JSON.stringify(bodies[1]?.search)}`);
  if (await page.locator("#btn-tools.has-scope").count()) fail("scope: the mark stayed after going back to the default");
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
  console.log("ok: chat comforts (queue, branch, resume, import, connectors, search scope); no third-party request, no CSP error");
})();
