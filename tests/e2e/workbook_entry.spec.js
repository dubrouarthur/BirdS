// Real XLSX, workbook API, local patch log and export. Only the chat delivery is simulated.
const {chromium} = require("playwright");
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const root = new URL(process.env.BIRD_URL || "http://127.0.0.1:9716/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(root.hostname));
const python = path.resolve(__dirname, "../../.venv/bin/python");
const data = execFileSync(python, ["-I", "-c", [
  "from openpyxl import Workbook",
  "from openpyxl.styles import Font",
  "from io import BytesIO",
  "import sys",
  "book = Workbook()",
  "s = book.active",
  "s.title = 'Studio 26'",
  "s.append(['Studio', 'Paris', 'Lyon', 'Nice', 'Total'])",
  "for c in s[1]: c.font = Font(bold=True)",
  "for i in range(2, 8): s.append([100*i, 1, 2, 3, f'=SUM(B{i}:D{i})'])",
  "s['A8'] = 2",
  "b = BytesIO()",
  "book.save(b)",
  "sys.stdout.buffer.write(b.getvalue())"
].join("\n")]).toString("base64");

async function exercise(browser, lang, width, colorScheme) {
  const mobile = width < 500;
  const p = await browser.newPage({viewport:{width,height:800}, isMobile:mobile, hasTouch:mobile, colorScheme,
    serviceWorkers:"block"});
  p.setDefaultTimeout(12500);
  const errors = [], sent = [], writes = [];
  p.on("pageerror", e => errors.push(e.message));
  await p.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({lang,welcomed:true})), lang);
  await p.route("**/*", route => {
    const req = route.request(), url = new URL(req.url());
    if (url.origin !== root.origin) return route.abort();
    if (url.pathname === "/api/chat") {
      sent.push(req.postDataJSON());
      const files = sent.length === 1 ? [{name:"Studio.xlsx",data}] : [];
      const events = [{type:"answer", content:"OK", stop_reason:"answer", files},{type:"done"}];
      return route.fulfill({ contentType:"text/event-stream",
        body:events.map(e=>"data: "+JSON.stringify(e)+"\n\n").join("") });
    }
    if (url.pathname === "/api/workbook/apply") writes.push(req.postDataJSON().patch.ops);
    return route.continue();
  });
  const click = async el => mobile ? el.tap() : el.click();
  const send = async text => {
    const composer = p.locator("#composer-input");
    await composer.fill(text);
    await composer.press("Control+Enter");
  };
  const range = async ref => {
    await click(p.locator(".wb-namebox"));
    await p.locator(".wb-address").fill(ref);
    await p.locator(".wb-address").press("Enter");
    await p.locator(".wb-address").waitFor({state:"hidden"});
  };
  const version = n => p.waitForFunction(n => document.querySelector(".wb-vsel")?.value === String(n), n);
  const shot = async label => {
    if (process.env.SHOTS) await p.screenshot({path:path.join(process.env.SHOTS, [lang,width,label].join("-")+".png")});
  };
  await p.goto(root.href,{waitUntil:"networkidle"});
  await send("Studio");
  const open = p.locator('[data-act="open-workbook"]').first();
  await open.waitFor();
  if (!await p.locator(".wb-viewer").count()) await click(open);
  const bar = p.locator(".wb-fbar");
  await version(1);
  if (lang === "fr") {
    await range("C4");
    await bar.fill("77");
    await range("B2:D7");
    await bar.press("Control+Enter");
    await bar.fill("=$A2*$A$8");
    await bar.press("Control+Enter");
    assert.match(await p.locator('.wb-formula [role="alert"]:visible').innerText(),/C4/);
    assert.equal(writes.length,0);
    await range("C4");
    assert.equal(await bar.inputValue(),"77");
    await bar.press("Escape");
  }
  await range("B2:D7");
  await bar.fill("=$A2*$A$8");
  await shot("draft");
  assert.ok(await bar.evaluate(input => input.scrollWidth <= input.clientWidth));
  const fill = p.locator(".wb-entry-fill");
  if (width === 320) {
    await p.route("**/api/workbook/apply", route => route.abort(), {times:1});
    await click(fill);
    assert.match(await p.locator('.wb-formula [role="alert"]:visible').innerText(),/Fill B2:D7/);
    assert.equal(await bar.inputValue(),"=$A2*$A$8");
    assert.equal(writes.length,0);
  }
  assert.ok(await p.locator(".wb-entry").evaluate(row => {
    const box = row.getBoundingClientRect();
    return [...row.querySelectorAll("button")].every(el => {
      const b = el.getBoundingClientRect();
      return b.left >= box.left && b.right <= box.right && b.height >= 32;
    });
  }));
  if (mobile) await click(fill);
  else await bar.press(lang === "en" ? "Meta+Enter" : "Control+Enter");
  await version(2);
  assert.equal(writes.length, 1);
  assert.deepEqual(writes[0], [{op:"set_formula", range:"'Studio 26'!B2:D7", formula:"=$A2*$A$8", fill:"down"}]);
  await shot("result");
  await range("C4");
  assert.equal(await bar.inputValue(),"=$A4*$A$8");
  await bar.fill("777");
  await click(p.locator(".wb-entry-cancel"));
  assert.equal(await bar.inputValue(),"=$A4*$A$8");
  assert.equal(writes.length,1);
  await range("B2:D7");
  await bar.fill("12");
  const dialog = p.waitForEvent("dialog");
  const request = click(fill);
  await (await dialog).dismiss();
  await request;
  assert.equal(await bar.inputValue(),"12");
  await bar.press("Escape");
  assert.equal(await bar.inputValue(),"=$A2*$A$8");
  await p.locator(".wb-grid").press("Control+z");
  await version(1);
  await p.locator(".wb-grid").press("Control+y");
  await version(2);
  await range("B2:D7");
  if (!mobile) {
    const reply = p.waitForResponse(r => r.url().endsWith("/api/chat"));
    await send("Total ?");
    await (await reply).finished();
    const doc = sent[1].attachments[0];
    assert.equal(doc.content,data);
    assert.deepEqual(doc.selection,{sheet:"Studio 26",range:"B2:D7",soft:true});
    assert.equal(doc.patches.length,1);
    assert.deepEqual(doc.patches[0].ops,writes[0]);
  }
  if (lang === "en") {
    await range("A2:A4");
    await bar.fill("9.5");
    await click(fill);
    await version(3);
    assert.deepEqual(writes.at(-1), [{op:"set_values", range:"'Studio 26'!A2:A4", values:[["9.5"],["9.5"],["9.5"]]}]);
    await bar.fill("31");
    await click(p.locator(".wb-entry-save"));
    await version(4);
    assert.deepEqual(writes.at(-1), [{op:"set_values", range:"'Studio 26'!A2", values:[["31"]]}]);
    for (const n of [3,2]) {
      await p.locator(".wb-grid").press("Control+z");
      await version(n);
    }
  }
  await click(p.locator(".wb-close"));
  await p.reload({ waitUntil:"networkidle" });
  const download = p.waitForEvent("download");
  await click(p.locator('[data-file="Studio.xlsx"] .card-dl'));
  const file = await download;
  const raw = fs.readFileSync(await file.path());
  if (process.env.SHOTS) fs.writeFileSync(path.join(process.env.SHOTS, lang+width+".xlsx"),raw);
  execFileSync(python,["-I","-c",[
    "from openpyxl import load_workbook",
    "from io import BytesIO",
    "import sys",
    "data=sys.stdin.buffer.read()",
    "s = load_workbook(BytesIO(data)).active",
    "values = load_workbook(BytesIO(data), data_only=True).active",
    "assert s.title=='Studio 26' and s['A1'].font.bold",
    "for i in range(2,8):",
    "    assert all(s[f'{c}{i}'].value==f'=$A{i}*$A$8' for c in 'BCD')",
    "    assert values[f'E{i}'].value==600*i",
    "    assert s[f'E{i}'].value==f'=SUM(B{i}:D{i})'"
  ].join("\n")],{input:raw});
  assert.deepEqual(errors,[]);
  console.log(lang,width,colorScheme,"fill, cancel, undo, redo, reload and native export OK");
  await p.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    await exercise(browser,"fr",1366,"light");
    await exercise(browser,"en",320,"dark");
    await exercise(browser,"en",1280,"dark");
    await exercise(browser,"fr",390,"light");
  } finally {await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
