// Real chat upload and reconstruction on the local demo. No provider, no remote files.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const path = require("node:path");
const site = new URL(process.env.BIRD_URL || "http://127.0.0.1:9411/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(site.hostname));

function pdf() {
  const ops = "BT /F1 14 Tf 50 700 Td (Bird PDF 5734) Tj ET";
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
  source += ("% " + "x".repeat(197) + "\n").repeat(26000);
  const xref = source.length;
  source += "xref\n0 6\n0000000000 65535 f \n";
  for (const pos of offsets) source += `${pos} 00000 n \n`;
  return Buffer.from(source + `trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`);
}

async function run(browser, mobile) {
  const width = mobile ? 360 : 1280, lang = mobile ? "fr" : "en", theme = mobile ? "light" : "dark";
  const page = await browser.newPage({ viewport: {width, height: 810}, locale: lang,
    hasTouch: mobile, isMobile: mobile, colorScheme: theme, serviceWorkers: "block" });
  page.setDefaultTimeout(25000);
  const bytes = pdf(), digest = crypto.createHash("sha256").update(bytes).digest("hex");
  const errors = [], parts = [], posts = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("request", r => {
    const url = new URL(r.url());
    if (url.pathname === "/api/chat/upload") {
      const {part, size, content, sha256} = r.postDataJSON();
      parts.push({part, size, sha256, length:content.length});
    }
    if (url.pathname === "/api/chat") posts.push(r.postDataJSON());
  });
  await page.addInitScript(prefs => localStorage.setItem("bird.prefs", JSON.stringify(prefs)), {lang, theme, welcomed:true});
  await page.addInitScript(() => {
    const real = window.fetch.bind(window);
    window.fetch = async (...args) => {
      const response = await real(...args);
      if (new URL(response.url, location.href).pathname === "/api/chat") {
        window.pdfAnswer = response.clone().text();
      }
      return response;
    };
  });
  await page.goto(site.href);
  await page.waitForSelector("#starters .starter");
  const name = "Rapport annuel et prévisions commerciales 2026.pdf";
  await page.setInputFiles("#file-input", {name, buffer:bytes, mimeType:"application/pdf"});
  await page.locator("#attachments .att-doc").first().waitFor();
  const input = page.locator("#composer-input");
  await input.fill(mobile ? "Retrouve le code imprimé dans ce document." : "Find the code printed in this document.");
  if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS,lang+"-ready.png")});
  const pending = page.waitForResponse(r => new URL(r.url()).pathname === "/api/chat");
  if (mobile) await page.tap("#btn-send");
  else await input.press("Control+Enter");
  const response = await pending;
  assert.equal(response.status(),200);
  const answer = await page.evaluate(() => window.pdfAnswer);
  assert.match(answer,/"type"\s*:\s*"answer"/);
  assert.doesNotMatch(answer,/JVBERi0x/);
  assert.match(answer,mobile ? /démo ne lit pas/ : /demo cannot read/);
  assert.equal(posts.length,1);
  const [a] = posts[0].attachments;
  assert.match(a.upload_id,/^[a-z2-7]{26}$/);
  assert.equal(a.content,"");
  assert.ok(JSON.stringify(posts[0]).length < 200000);
  assert.deepEqual(parts.map(p=>p.part),[0,1,2]);
  assert.ok(parts.every(p=>p.length <= 2400000 && p.size === bytes.length && p.sha256 === digest));
  await page.waitForFunction(()=>document.querySelector(".turn-bird") && !document.querySelector('.turn-bird[aria-busy="true"]'));
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth <= window.innerWidth+1));
  assert.deepEqual(errors,[]);
  if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS,lang+"-done.png")});
  console.log("PDF",width,lang,bytes.length,"bytes, 3 verified parts, 1 POST, demo response");
  await page.close();
}

(async()=>{
  const browser = await chromium.launch();
  try { for (const mobile of [true,false]) await run(browser,mobile); }
  finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});
