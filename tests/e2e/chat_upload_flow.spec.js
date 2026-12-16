// Attaching and sending files over several messages on the local demo. Synthetic files only.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const site = new URL(process.env.BIRD_URL || "http://127.0.0.1:9411/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(site.hostname));
const shots = process.env.SHOTS;

function pdf(size = 3000, label = "Bird PDF 5734") {
  const ops = `BT /F1 14 Tf 50 700 Td (${label}) Tj ET`;
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
    `<< /Length ${ops.length} >>\nstream\n${ops}\nendstream`,
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
  ];
  let source = "%PDF-1.4\n";
  const offsets = [];
  for (const [i, obj] of objects.entries()) {
    offsets.push(String(source.length).padStart(10, "0"));
    source += `${i + 1} 0 obj\n${obj}\nendobj\n`;
  }
  const line = "% " + "x".repeat(197) + "\n";
  source += line.repeat(Math.max(0, Math.floor((size - source.length - 200) / line.length)));
  const xref = source.length;
  source += "xref\n0 6\n0000000000 65535 f \n";
  for (const pos of offsets) source += `${pos} 00000 n \n`;
  return Buffer.from(source + `trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`);
}
const file = (name, size, label) => ({ name, buffer: pdf(size, label), mimeType: "application/pdf" });

async function open(browser, mobile) {
  const width = mobile ? 360 : 1280, lang = mobile ? "fr" : "en";
  const context = await browser.newContext({ viewport: { width, height: 810 }, locale: lang, hasTouch: mobile,
    isMobile: mobile, colorScheme: mobile ? "light" : "dark", serviceWorkers: "block" });
  const page = await context.newPage();
  page.setDefaultTimeout(25000);
  const log = { errors: [], parts: [], posts: [] };
  page.on("pageerror", e => log.errors.push(e.message));
  page.on("request", r => {
    const url = new URL(r.url());
    if (url.pathname === "/api/chat/upload") log.parts.push(r.postDataJSON().part);
    if (url.pathname === "/api/chat") log.posts.push(r.postDataJSON());
  });
  await page.addInitScript(prefs => {
    if (!localStorage.getItem("bird.prefs")) localStorage.setItem("bird.prefs", JSON.stringify(prefs));
  }, { lang, theme: mobile ? "light" : "dark", welcomed: true });
  await page.goto(site.href);
  await page.waitForSelector("#starters .starter");
  const ui = {
    page, log, fr: mobile,
    attach: async (...files) => page.setInputFiles("#file-input", files),
    chips: () => page.locator("#attachments .att-tray .att-doc").evaluateAll(list => list.map(e => e.dataset.att)),
    toast: () => page.locator("#toasts .toast").last(),
    send: () => (mobile ? page.tap("#btn-send") : page.click("#btn-send")),
    answered: n => page.waitForFunction(count => document.querySelectorAll(".turn-bird").length === count &&
      !document.querySelector('.turn-bird[aria-busy="true"]') && !document.querySelector("#btn-send").hidden, n),
    cards: () => page.locator(".turn-user").evaluateAll(list => list.map(turn =>
      [...turn.querySelectorAll("[data-att]")].map(e => e.dataset.att))),
    shot: async name => shots && page.screenshot({ path: path.join(shots, `${lang}-${name}.png`) }),
    close: async () => {
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
      assert.deepEqual(log.errors, []);
      await context.close();
    },
  };
  return ui;
}

// A large file travels once: follow-up messages start at once, and a reference the server lost is renewed.
async function reuse(browser, mobile) {
  const ui = await open(browser, mobile), { page, log } = ui;
  await ui.attach(file("cinq.pdf", 5_000_000));
  await page.waitForFunction(() => document.querySelector('#attachments [data-att="cinq.pdf"] .st-ok'));
  // A document alone is a request: Send is offered without a typed message.
  assert.equal(await page.locator("#btn-send").isDisabled(), false);
  await ui.send();
  await ui.answered(1);
  assert.deepEqual(log.parts, [0, 1, 2]);
  assert.match(log.posts[0].messages.at(-1).content, ui.fr ? /Présente ce document/ : /Present this document/);
  const id = log.posts[0].attachments[0].upload_id;
  assert.match(id, /^[a-z2-7]{26}$/);
  await page.fill("#composer-input", ui.fr ? "Traduis-le en anglais." : "Translate it into French.");
  await ui.send();
  await ui.answered(2);
  assert.deepEqual(log.parts, [0, 1, 2], "the follow-up must not upload the file again");
  assert.equal(log.posts[1].attachments[0].upload_id, id);
  assert.equal(log.posts[1].attachments[0].content, "");
  // The server refuses the reference (gone: 410, or an incomplete or damaged copy: 422): one silent
  // renewal, then the answer. The server still holds this visitor's copy, so one small request renews it.
  let refused = 0;
  await page.route("**/api/chat", route => refused++ ? route.continue()
    : route.fulfill({ status: mobile ? 410 : 422, contentType: "application/json",
      body: JSON.stringify({ detail: { code: "attachment_invalid", message: "the document upload is unavailable", upload: true } }) }));
  await page.fill("#composer-input", ui.fr ? "Et maintenant un résumé." : "And now a summary.");
  await ui.send();
  await ui.answered(3);
  await page.unroute("**/api/chat");
  assert.deepEqual(log.parts, [0, 1, 2, 0], "the copy the server holds is joined at its first part");
  assert.equal(log.posts.length, 4);
  assert.equal(log.posts[3].attachments[0].upload_id, id);
  assert.equal(log.posts[3].attachments[0].content, "");
  assert.equal(await page.locator(".turn-bird .turn-error, .turn-bird [data-act='retry']").count(), 0);
  await ui.shot("reuse");
  await ui.close();
  console.log("reuse", mobile ? 360 : 1280, "3 parts for 2 messages, 1 renewal in one request after a", mobile ? 410 : 422);
}

// The file of a queued message leaves the composer and is shown on that message.
async function queued(browser, mobile) {
  const ui = await open(browser, mobile), { page, log } = ui;
  let hold;
  const gate = new Promise(resolve => { hold = resolve; });
  await page.route("**/api/chat", async route => {
    if (log.posts.length === 1) await gate;
    route.continue();
  });
  await ui.attach(file("un.pdf", 3000, "Un"));
  await page.fill("#composer-input", ui.fr ? "Premier message." : "First message.");
  await ui.send();
  await page.waitForSelector('.turn-bird[aria-busy="true"]');
  await page.fill("#composer-input", ui.fr ? "Deuxième message avec annexe." : "Second message with an annex.");
  await ui.attach(file("annexe.pdf", 3000, "Annexe"));
  await page.waitForFunction(() => document.querySelector('#attachments [data-att="annexe.pdf"] .st-ok'));
  await ui.send();
  await page.waitForSelector("#queue .qu-item, .qu-item");
  assert.deepEqual(await ui.chips(), [], "the queued file must leave the composer");
  assert.equal(await page.locator(".qu-item .qu-files").count(), 1);
  await ui.shot("queued");
  hold();
  await ui.answered(2);
  assert.deepEqual(await ui.cards(), [["un.pdf"], ["annexe.pdf"]]);
  assert.deepEqual(log.posts[1].attachments.map(a => [a.name, a.fresh]), [["un.pdf", false], ["annexe.pdf", true]]);
  assert.deepEqual(await ui.chips(), []);
  await ui.attach(file("trois.pdf", 3000, "Trois"));
  await page.fill("#composer-input", ui.fr ? "Troisième." : "Third.");
  await ui.send();
  await ui.answered(3);
  assert.deepEqual(await ui.cards(), [["un.pdf"], ["annexe.pdf"], ["trois.pdf"]]);
  // A queued message that is removed gives its file back to the composer.
  await page.unroute("**/api/chat");
  let hold2;
  const gate2 = new Promise(resolve => { hold2 = resolve; });
  await page.route("**/api/chat", async route => { await gate2; route.continue(); });
  await page.fill("#composer-input", ui.fr ? "Quatrième." : "Fourth.");
  await ui.send();
  await page.waitForSelector('.turn-bird[aria-busy="true"]');
  await page.fill("#composer-input", ui.fr ? "À retirer." : "To remove.");
  await ui.attach(file("retour.pdf", 3000, "Retour"));
  await page.waitForFunction(() => document.querySelector('#attachments [data-att="retour.pdf"] .st-ok'));
  await ui.send();
  await page.waitForSelector(".qu-item");
  assert.deepEqual(await ui.chips(), []);
  await page.locator('.qu-item [data-act="qu-remove"]').click();
  await page.waitForFunction(() => document.querySelector('#attachments .att-tray [data-att="retour.pdf"]'));
  hold2();
  await ui.answered(4);
  assert.deepEqual(await ui.chips(), ["retour.pdf"]);
  await ui.close();
  console.log("queued", mobile ? 360 : 1280, "file shown on its own message, given back on removal");
}

// Refusals are said when the file is attached, once, with the way forward.
async function refusals(browser, mobile) {
  const ui = await open(browser, mobile), { page, log } = ui;
  await ui.attach({ name: "vide.pdf", buffer: Buffer.alloc(0), mimeType: "application/pdf" });
  await ui.toast().waitFor();
  assert.match(await ui.toast().innerText(), ui.fr ? /vide\.pdf est vide/ : /vide\.pdf is empty/);
  assert.deepEqual(await ui.chips(), []);
  assert.equal(await page.locator("#btn-send").isDisabled(), true);
  await ui.shot("empty");
  // Several refused files of one batch: one toast that names them (a phone shows a single toast).
  await ui.attach({ name: "video.mp4", buffer: Buffer.from("x"), mimeType: "video/mp4" },
    { name: "son.mp3", buffer: Buffer.from("x"), mimeType: "audio/mpeg" }, file("ok.pdf"),
    { name: "vide.txt", buffer: Buffer.alloc(0), mimeType: "text/plain" });
  await page.waitForFunction(() => /video\.mp4/.test(document.querySelector("#toasts")?.textContent || ""));
  const batch = await page.locator("#toasts .toast").last().innerText();
  assert.match(batch, ui.fr ? /^3 fichiers non ajoutés/ : /^3 files not added/);
  assert.match(batch, /video\.mp4, son\.mp3 \(/);
  assert.match(batch, ui.fr ? /vide\.txt \(fichier vide\)/ : /vide\.txt \(empty file\)/);
  assert.deepEqual(await ui.chips(), ["ok.pdf"]);
  await ui.shot("batch");
  // A copied file pasted in the message box is attached like a dropped one.
  await page.evaluate(() => {
    const data = new DataTransfer();
    data.items.add(new File(["%PDF-1.4 colle"], "colle.pdf", { type: "application/pdf" }));
    const event = new ClipboardEvent("paste", { clipboardData: data, bubbles: true, cancelable: true });
    document.querySelector("#composer-input").dispatchEvent(event);
    window.pastePrevented = event.defaultPrevented;
  });
  await page.waitForFunction(() => document.querySelector('#attachments [data-att="colle.pdf"] .st-ok'));
  assert.equal(await page.evaluate(() => window.pastePrevented), true);
  // A text export too large to read says its size in the unit shown elsewhere, with a way out.
  await ui.attach({ name: "export.csv", buffer: Buffer.alloc(3_000_000, "a;b\n"), mimeType: "text/csv" });
  await page.waitForFunction(() => /export\.csv/.test(document.querySelector("#toasts")?.textContent || ""));
  const large = await page.locator("#toasts .toast").last().innerText();
  assert.match(large, ui.fr ? /3 Mo/ : /3 MB/);
  assert.match(large, /PDF|XLSX/);
  assert.doesNotMatch(large, ui.fr ? /3 000 000 caractères/ : /3,000,000 characters/);
  // Four documents are sent, a fifth says what to do and opens the documents of the conversation.
  await ui.attach(file("trois.pdf", 3000, "Trois"), file("quatre.pdf", 3000, "Quatre"));
  await page.waitForFunction(() => document.querySelectorAll("#attachments .att-tray .att-doc .st-ok").length === 4);
  await page.fill("#composer-input", ui.fr ? "Compare ces documents." : "Compare these documents.");
  await ui.send();
  await ui.answered(1);
  assert.equal(log.posts[0].attachments.length, 4);
  await ui.attach(file("cinq.pdf", 3000, "Cinq"));
  await page.waitForFunction(() => /cinq\.pdf/.test(document.querySelector("#toasts")?.textContent || ""));
  const fifth = page.locator("#toasts .toast").last();
  assert.match(await fifth.innerText(), ui.fr ? /maximum 4 documents par conversation\. Retirez-en un/ : /at most 4 documents per conversation\. Remove one/);
  await ui.shot("fifth");
  await fifth.locator(".toast-action").click();
  await page.waitForSelector('[data-act="ctx-pill"][aria-expanded="true"]');
  assert.equal(await page.locator('[data-act="ctx-remove"]').count(), 4);
  await ui.close();
  console.log("refusals", mobile ? 360 : 1280, "empty, batch, paste, large text, fifth document");
}

// The total size is checked when a file is attached, against every document of the conversation.
async function total(browser, mobile) {
  const ui = await open(browser, mobile), { page, log } = ui;
  await ui.attach(file("a12.pdf", 12_000_000, "A"));
  await page.waitForFunction(() => document.querySelector('#attachments [data-att="a12.pdf"] .st-ok'));
  await page.fill("#composer-input", ui.fr ? "Résume A." : "Summarise A.");
  await ui.send();
  await ui.answered(1);
  assert.equal(log.parts.length, 7);
  await ui.attach(file("b9.pdf", 9_000_000, "B"));
  await page.waitForFunction(() => /b9\.pdf/.test(document.querySelector("#toasts")?.textContent || ""));
  const toast = page.locator("#toasts .toast").last();
  const text = await toast.innerText();
  assert.match(text, ui.fr ? /b9\.pdf n'a pas été ajouté : avec a12\.pdf/ : /b9\.pdf was not added: with a12\.pdf/);
  assert.match(text, ui.fr ? /20 Mo au total/ : /20 MB in total/);
  assert.deepEqual(await ui.chips(), []);
  await ui.shot("total");
  await toast.locator(".toast-action").click();
  await page.locator('[data-act="ctx-remove"]').click();
  await ui.attach(file("b9.pdf", 9_000_000, "B"));
  await page.waitForFunction(() => document.querySelector('#attachments [data-att="b9.pdf"] .st-ok'));
  await ui.close();
  console.log("total", mobile ? 360 : 1280, "second file refused when attached, accepted once the first is removed");
}

// A short network drop and an upload rate limit do not fail the message.
async function resilient(browser, mobile) {
  const ui = await open(browser, mobile), { page, log } = ui;
  let cuts = 2, limits = 1;
  const notices = new Set();
  await page.exposeFunction("seenNotice", text => notices.add(text));
  await page.evaluate(() => new MutationObserver(() => {
    const text = document.querySelector(".turn-bird .act-now")?.textContent;
    if (text) window.seenNotice(text);
  }).observe(document.body, { childList: true, subtree: true, characterData: true }));
  await page.route("**/api/chat/upload", route => {
    const { part } = route.request().postDataJSON();
    if (part === 1 && cuts-- > 0) return route.abort("connectionreset");
    if (part === 2 && limits-- > 0)
      return route.fulfill({ status: 429, contentType: "application/json", headers: { "Retry-After": "2" },
        body: JSON.stringify({ detail: { code: "rate_limited", message: "too many upload requests", retry_after: 2 } }) });
    route.continue();
  });
  await ui.attach(file("cinq.pdf", 5_000_000));
  await page.waitForFunction(() => document.querySelector('#attachments [data-att="cinq.pdf"] .st-ok'));
  await page.fill("#composer-input", ui.fr ? "Résume ce document." : "Summarise this document.");
  await ui.send();
  await ui.answered(1);
  assert.deepEqual(log.parts, [0, 1, 1, 1, 2, 2]);
  assert.equal(log.posts.length, 1);
  assert.match(log.posts[0].attachments[0].upload_id, /^[a-z2-7]{26}$/);
  assert.ok([...notices].some(text => (ui.fr ? /en pause · reprise dans \d s/ : /paused · resuming in \d s/).test(text)), [...notices].join(" | "));
  assert.equal(await page.locator(".turn-bird [data-act='retry']").count(), 0);
  await ui.close();
  console.log("resilient", mobile ? 360 : 1280, "2 dropped parts retried, 1 rate-limit pause, 1 POST");
}

// A reload while the files travel leaves an interrupted answer with its retry, never a question alone.
async function reload(browser, mobile) {
  const ui = await open(browser, mobile), { page, log } = ui;
  await page.route("**/api/chat/upload", async route => {
    await new Promise(resolve => setTimeout(resolve, 1500));
    route.continue().catch(() => {});
  });
  await ui.attach(file("un.pdf", 2_500_000));
  await page.waitForFunction(() => document.querySelector('#attachments [data-att="un.pdf"] .st-ok'));
  await page.fill("#composer-input", ui.fr ? "Texte important avant rechargement." : "Important text before the reload.");
  await ui.send();
  await page.waitForFunction(() => /\d\s*%/.test(document.querySelector(".turn-bird")?.textContent || ""));
  await ui.shot("uploading");
  await page.reload();
  await page.unroute("**/api/chat/upload");
  await page.waitForSelector(".turn-user");
  const retry = page.locator(".turn-bird [data-act='retry']");
  await retry.waitFor();
  await ui.shot("reloaded");
  const before = log.posts.length;
  await retry.click();
  await ui.answered(1);
  assert.equal(log.posts.length, before + 1);
  assert.equal(log.posts.at(-1).attachments[0].name, "un.pdf");
  await ui.close();
  console.log("reload", mobile ? 360 : 1280, "interrupted answer with retry, answered after retry");
}

(async () => {
  const browser = await chromium.launch();
  try {
    // The heavy transfers alternate between the two screens to stay far below the upload rate limit.
    const plan = [[reuse, true], [queued, false], [refusals, true], [refusals, false], [resilient, false],
      [reload, true], [total, false]];
    for (const [run, mobile] of plan)
      if (!process.env.ONLY || process.env.ONLY === run.name) await run(browser, mobile);
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
