// A signed-in account: a document attached to a conversation never leaves it silently (audit MT-1, 16/12/2026).
// The account history carries the file's name, not its bytes: the tab that holds the file keeps sending it after
// another tab's turn arrives; a reload, another tab and a new sign-in show « à joindre de nouveau », hold Send and
// offer the file picker in one tap. Every /api/chat body is read. Real local API, in-memory stores, synthetic PDF.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { createServer } = require("node:net");
const { once } = require("node:events");
const { setTimeout: sleep } = require("node:timers/promises");
const path = require("node:path");
const fs = require("node:fs");
const { navTo } = require("./nav-ui");

function pdf(label) {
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
  const xref = source.length;
  source += "xref\n0 6\n0000000000 65535 f \n";
  for (const pos of offsets) source += `${pos} 00000 n \n`;
  return Buffer.from(source + `trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`);
}
const note = { name: "note.pdf", buffer: pdf("Note de service 4521"), mimeType: "application/pdf" };

async function shot(page, name) {
  if (!process.env.SHOTS) return;
  fs.mkdirSync(process.env.SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(process.env.SHOTS, name + ".png") });
}

async function run(browser, url, phone) {
  const tag = phone ? "360" : "1280";
  const context = await browser.newContext(phone
    ? { locale: "fr-FR", viewport: { width: 360, height: 780 }, isMobile: true, hasTouch: true }
    : { locale: "fr-FR", viewport: { width: 1280, height: 900 } });
  context.setDefaultTimeout(15000);
  await context.addInitScript(() => {
    if (window === window.top && location.hostname === "127.0.0.1" && !localStorage.getItem("bird.prefs"))
      localStorage.setItem("bird.prefs", JSON.stringify({ welcomed: true, lang: "fr" }));
  });
  const errors = [], bodies = [];
  context.on("page", p => p.on("pageerror", e => errors.push(e.message)));
  context.on("request", r => {
    if (r.method() !== "POST" || new URL(r.url()).pathname !== "/api/chat") return;
    const body = r.postDataJSON();
    bodies.push({ q: body.messages.at(-1).content.split("\n")[0], files: (body.attachments || []).map(a => a.name) });
  });
  const email = `docs${Date.now()}${tag}@example.test`;
  const signIn = async page => {
    await navTo(page, "#nav-account");
    await page.fill("#acct-email-panel", email);
    await page.click("#account-panel .acct-go");
    await page.fill("#acct-code-panel", "123456");
    await page.waitForFunction(() => !document.querySelector("#account-panel")?.open &&
      !document.querySelector("#acct-code-panel")?.offsetParent, null, { timeout: 15000 }).catch(() => {});
    if (!(await page.locator("#composer-input").isVisible())) await page.goto(url);
    await page.locator("#composer-input").waitFor();
  };
  const ask = async (page, text, n) => {
    await page.fill("#composer-input", text);
    await page.waitForFunction(() => !document.querySelector("#btn-send").disabled);
    await page.click("#btn-send");
    await page.waitForFunction(count => document.querySelectorAll(".turn-bird").length === count &&
      !document.querySelector('.turn-bird[aria-busy="true"]') && !document.querySelector("#btn-send").hidden, n);
  };
  const pill = page => page.locator("#attachments .cx-pill").innerText().then(s => s.trim(), () => "");
  const turns = (page, n) => page.waitForFunction(count => document.querySelectorAll(".turn-bird").length === count, n);
  const saved = page => page.waitForResponse(r => r.request().method() === "PUT" &&
    r.url().includes("/api/workspace/convs/") && r.ok());

  const a = await context.newPage();
  await a.goto(url);
  await a.locator("#composer-input").waitFor();
  await signIn(a);

  // 1. Two turns with the document, in the tab that attached it.
  await a.setInputFiles("#file-input", note);
  await a.waitForSelector('#attachments [data-att="note.pdf"] .st-ok');
  let put = saved(a);
  await ask(a, "Résume ce document.", 1);
  await put;
  put = saved(a);
  await ask(a, "Deuxième question", 2);
  await put;
  assert.equal(await pill(a), "1 document en contexte");

  // 2. Another tab opens the conversation: it never held the file. It says so and holds Send.
  const b = await context.newPage();
  await b.goto(url);
  await b.locator("#composer-input").waitFor();
  await b.locator("#conv-list .conv-open").first().waitFor({ state: "attached" });
  if (phone) await b.click("#btn-menu");
  await b.locator("#conv-list .conv-open").first().click();
  await turns(b, 2);
  await b.waitForSelector("#attachments .cx-pill.is-lost");
  assert.equal(await pill(b), "1 document à joindre de nouveau");
  await b.fill("#composer-input", "Et le fichier ?");
  assert.equal(await b.locator("#btn-send").isDisabled(), true, "Send is held while the document is missing");
  assert.match(await b.locator("#send-why").innerText(), /Joignez de nouveau note\.pdf/);
  await b.waitForTimeout(450); // (the drawer has finished closing on a phone)
  await shot(b, `acct-docs-${tag}-peer-lost`);

  // One tap from that sentence opens the file picker; the same file takes its place back and is sent.
  const [chooser] = await Promise.all([b.waitForEvent("filechooser"), b.click('#send-why [data-act="lost-reattach"]')]);
  await chooser.setFiles(note);
  await b.waitForFunction(() => !document.querySelector("#attachments .cx-pill.is-lost") &&
    !document.querySelector("#btn-send").disabled);
  assert.equal(await pill(b), "1 document en contexte");
  put = saved(b);
  await ask(b, "Et le fichier ?", 3);
  await put;
  assert.deepEqual(bodies.at(-1), { q: "Et le fichier ?", files: ["note.pdf"] });

  // 3. The first tab receives that turn and still holds its file: no notice, the document goes on travelling.
  await a.bringToFront();
  await turns(a, 3);
  await a.waitForFunction(() => document.querySelector("#attachments .cx-pill") &&
    !document.querySelector("#attachments .cx-pill.is-lost"));
  assert.equal(await pill(a), "1 document en contexte");
  put = saved(a);
  await ask(a, "Encore le document", 4);
  await put;
  assert.deepEqual(bodies.at(-1), { q: "Encore le document", files: ["note.pdf"] });
  await shot(a, `acct-docs-${tag}-origin-kept`);

  // 4. A reload empties the tab's memory: the conversation comes back with the document to attach again.
  await a.reload();
  await a.locator("#composer-input").waitFor();
  await turns(a, 4);
  await a.waitForSelector("#attachments .cx-pill.is-lost");
  assert.equal(await pill(a), "1 document à joindre de nouveau");
  await a.fill("#composer-input", "Et après rechargement ?");
  assert.equal(await a.locator("#btn-send").isDisabled(), true);
  const before = bodies.length;
  await a.keyboard.press("Enter");
  await sleep(600);
  assert.equal(bodies.length, before, "nothing is sent without the document");
  await shot(a, `acct-docs-${tag}-reload-lost`);
  // Removing it is the other way out: the question then goes without a file, knowingly.
  await a.click('#attachments [data-act="ctx-pill"]');
  await shot(a, `acct-docs-${tag}-reload-pill-open`);
  await a.click('#attachments [data-act="ctx-remove"]');
  await a.waitForFunction(() => !document.querySelector("#attachments .cx-pill"));
  put = saved(a);
  await ask(a, "Et après rechargement ?", 5);
  await put;
  assert.deepEqual(bodies.at(-1), { q: "Et après rechargement ?", files: [] });

  assert.deepEqual(bodies.map(x => x.files.length), [1, 1, 1, 1, 0]);
  assert.deepEqual(errors, []);
  await context.close();
  console.log(`Account documents ${tag}: kept in the origin tab, named to attach again elsewhere, never dropped silently`);
}

(async () => {
  const project = path.resolve(__dirname, "../..");
  const socket = createServer().listen(0, "127.0.0.1");
  await once(socket, "listening");
  const port = socket.address().port, url = "http://127.0.0.1:" + port;
  await new Promise(resolve => socket.close(resolve));
  const env = Object.fromEntries(Object.entries(process.env)
    .filter(([name]) => ["PATH", "HOME", "LANG", "TMPDIR", "SystemRoot"].includes(name)));
  const server = spawn(process.env.PYTHON || path.join(project, ".venv/bin/python"),
    ["-B", "tests/fixtures/account_server.py", "--port", String(port), "--account-history", "--personalize", "--messages", "100"],
    { cwd: project, env, stdio: ["ignore", "ignore", "inherit"] });
  const browser = await chromium.launch();
  try {
    for (let i = 0; i < 100; ++i) {
      if (server.exitCode !== null) throw Error("Account fixture did not start");
      if (await fetch(url + "/api/health").then(r => r.ok, () => false)) break;
      await sleep(150);
    }
    await run(browser, url, false);
    await run(browser, url, true);
  } finally {
    await browser.close();
    server.kill();
  }
})().catch(e => { console.error(e); process.exit(1); });
