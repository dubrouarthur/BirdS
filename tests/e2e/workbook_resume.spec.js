// Real local Excel engine. Only assistant frames are simulated: a reload after
// the answer (before done) requests the same bytes from the start of the stream.
const { chromium } = require("playwright");
const { execFileSync } = require("node:child_process");
const assert = require("node:assert/strict");
const path = require("node:path");
const root = new URL(process.env.BIRD_URL || "http://127.0.0.1:9716/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(root.hostname));

function workbook(large) {
  return execFileSync(path.resolve(__dirname, "../../.venv/bin/python"), ["-I", "-B", "-c", [
    "import io, sys, zipfile",
    "from openpyxl import Workbook",
    "from openpyxl.styles import Font",
    "book = Workbook()",
    "sheet = book.active",
    "sheet.title = '2026'",
    "sheet.append(['Region', 'Units'] if sys.argv[1] else ['Région', 'Quantité'])",
    "for cell in sheet[1]: cell.font = Font(bold=True, color='166A50')",
    "sheet.column_dimensions['A'].width = 16",
    "for city, qty in [('Paris',75), ('Lyon',39), ('Nantes',12), ('Lille',157)]: sheet.append([city,qty])",
    "sheet.append(['Total', '=SUM(B2:B5)'])",
    "output = io.BytesIO()",
    "book.save(output)",
    "if sys.argv[1]:",
    "    source, output = output, io.BytesIO()",
    "    with zipfile.ZipFile(source) as src, zipfile.ZipFile(output, 'w') as dst:",
    "        for name in src.namelist():",
    "            dst.writestr(name,src.read(name) + (b' ' * 310000 if name == 'docProps/core.xml' else b''))",
    "sys.stdout.buffer.write(output.getvalue())",
  ].join("\n"), large ? "1" : ""]).toString("base64");
}

async function exercise(browser, mobile) {
  const lang = mobile ? "en" : "fr";
  const data = workbook(mobile);
  const name = mobile ? "Orders.xlsx" : "Commandes.xlsx";
  const answer = {type:"answer", content:mobile ? "Orders by city" : "Commandes par ville", files:[{name,data}]};
  const page = await browser.newPage({ viewport:mobile ? {width:390,height:844} : {width:1440,height:900},
    isMobile:mobile, hasTouch:mobile, colorScheme:mobile ? "dark" : "light", serviceWorkers:"block" });
  page.setDefaultTimeout(45000);
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(({lang,answer}) => {
    localStorage.setItem("bird.prefs", JSON.stringify({lang, welcomed:true}));
    window.last = () => JSON.parse(localStorage.getItem("bird.conv." + localStorage.getItem("bird.current")))?.turns.at(-1);
    const real = window.fetch.bind(window);
    window.fetch = (input, init) => {
      const url = new URL(input instanceof Request ? input.url : input, location.href);
      if (url.origin !== location.origin) return Promise.reject(new Error("Local demo only"));
      if (!["/api/chat","/api/chat/resume"].includes(url.pathname)) return real(input,init);
      const resume = url.pathname.endsWith("/resume");
      const key = resume ? "gets" : "posts";
      localStorage.setItem(key, Number(localStorage.getItem(key)) + 1);
      if (resume) window.after = url.searchParams.get("after");
      const follow = !resume && localStorage.getItem("posts") === "2";
      if (follow) window.sent = JSON.parse(init.body);
      const stream = new ReadableStream({ start(c) {
        const emit = e => c.enqueue(new TextEncoder().encode("data: " + JSON.stringify(e) + "\n\n"));
        emit(follow ? {type:"answer",content:"179"} : answer);
        if (resume || follow) { emit({type:"done"}); c.close(); }
      }});
      return Promise.resolve(new Response(stream, {headers:{"content-type":"text/event-stream","x-bird-turn":"ABCDEFGHIJKLMN12345678"}}));
    };
  }, {lang,answer});
  const send = async text => {
    await page.fill("#composer-input", text);
    await page.press("#composer-input", "Control+Enter");
  };
  const shot = async step => {
    if (process.env.SHOTS) await page.screenshot({ animations:"disabled",
      path:path.join(process.env.SHOTS, lang + "-" + step + ".png") });
  };
  const open = page.locator('[data-act="open-workbook"]');
  const activate = button => mobile ? button.tap() : button.press("Enter");
  const cell = page.locator("#wbc-4-2");
  await page.goto(root.href, {waitUntil:"domcontentloaded"});
  await page.locator("#starters .starter").first().waitFor();
  await send(mobile ? "List orders by city in Excel." : "Liste les commandes par ville dans Excel.");
  await activate(open);
  if (mobile) await cell.tap(); else await cell.click();
  const formula = page.locator(".wb-fbar");
  await formula.fill("179");
  await formula.press("Enter");
  await page.waitForFunction(() => window.last()?.resume?.id && window.last().files[0].wb?.patches?.length === 1);
  assert.equal(await page.evaluate(() => window.last().files[0].data === null), mobile);
  await shot("edited");
  await page.reload({waitUntil:"domcontentloaded"});
  await page.waitForFunction(() => window.last()?.status === "done" && !window.last().resume, null, {polling:100});
  assert.deepEqual(await page.evaluate(() => [localStorage.posts,localStorage.gets,window.after]), ["1","1","0"]);
  await activate(open);
  await cell.waitFor();
  await shot("replayed");
  assert.equal(await cell.innerText(), "179");
  assert.equal(await page.locator("#wbc-6-2").innerText(), "450");
  assert.equal(await page.locator(".wb-vsel").inputValue(), "2");
  await activate(page.locator(".wb-close"));
  await page.locator(".wb-viewer").waitFor({state:"detached"});
  await send(mobile ? "What is in B4 now?" : "Quelle est la nouvelle quantité en B4 ?");
  await page.waitForFunction(() => window.sent && !document.querySelector("#conversation.is-busy"));
  const sent = await page.evaluate(() => window.sent);
  assert.equal(sent.attachments?.length, 1);
  assert.equal(sent.attachments[0].name, name);
  assert.ok(sent.attachments[0].content === data);
  assert.equal(sent.attachments[0].patches.length, 1);
  assert.deepEqual(sent.attachments[0].patches[0].ops[0].values, [["179"]]);
  assert.equal(sent.made?.length || 0, 0);
  assert.deepEqual(errors, []);
  await page.close();
  console.log(lang, "one replay, Excel edit preserved once on the same workbook and sent once");
}

(async () => {
  const browser = await chromium.launch();
  try { for (const mobile of [false,true]) await exercise(browser,mobile); }
  finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
