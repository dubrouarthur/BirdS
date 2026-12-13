// Real 8-slide PPTX, simulated SSE and (on mobile) a small localStorage quota.
const { chromium } = require("playwright");
const { execFileSync } = require("node:child_process");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const root = new URL(process.env.BIRD_URL || "http://127.0.0.1:9411/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(root.hostname));

function presentation() {
  const dir = path.resolve(__dirname, "../..");
  return JSON.parse(execFileSync(path.join(dir, ".venv/bin/python"), ["-I", "-B", "-c", `
import base64, io, json, random, sys
from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.util import Inches
sys.path.insert(0, sys.argv[1])
from birds.harness import deckcode, deckrender

def jpeg(image):
    out = io.BytesIO()
    image.save(out, "JPEG", quality=86)
    return out.getvalue()

deck = Presentation()
deck.slide_height = Inches(5.625)
art = Image.frombytes("L", (200, 200), random.Random(7).randbytes(40000))
picture = jpeg(art)
pages, titles = [], []
for n in range(1, 9):
    title = f"La tour Eiffel {n:02}"
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.shapes.add_textbox(Inches(1), Inches(2), Inches(3), Inches(1)).text = title
    slide.shapes.add_picture(io.BytesIO(picture), Inches(5), Inches(0.8), width=Inches(4))
    # Distinct synthetic thumbnails, in the same format as a delivered rendering.
    page = Image.new("RGB", (640, 360), "white")
    page.paste(art.resize((256,256)), (320,52))
    ImageDraw.Draw(page).text((64,136), title, fill="#173627", font_size=32)
    pages.append(jpeg(page))
    titles.append({"title":title})
out = io.BytesIO()
deck.save(out)
assert len(Presentation(out).slides) == 8
manifest = {"title":"La tour Eiffel", "slides":titles, "fp":deckcode.fingerprint(out.getvalue())}
def issued(n):
    data = deckcode.embed(out.getvalue(), "deck = Deck('La tour Eiffel')", {**manifest, "seconds":n/10})
    return dict(name="la-tour-eiffel" + (f"-{n}" if n > 1 else "") + ".pptx", size=len(data),
        mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        data=base64.b64encode(data).decode())

print(json.dumps([{**issued(1), "preview":deckrender.preview(manifest, pages)}, issued(2), issued(3)]))
`, dir], { encoding:"utf8", maxBuffer:2_000_000 }));
}

async function check(browser, [file, second, third], lang, mobile) {
  assert.notEqual(file.data, second.data, "timer in the embedded script changes the ZIP");
  assert.notEqual(second.data, third.data);
  const page = await browser.newPage({serviceWorkers:"block", hasTouch:mobile, isMobile:mobile,
    viewport:{width:mobile ? 390 : 1320, height:845}, colorScheme:mobile ? "dark" : "light"});
  page.setDefaultTimeout(30000);
  const errors = [];
  let posts = 0;
  const cards = page.locator("#conversation .file-card");
  const content = lang === "fr" ? "Voici la présentation." : "Here is the presentation.";
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(({lang,mobile}) => {
    localStorage.setItem("bird.prefs", JSON.stringify({lang,welcomed:true}));
    if (!mobile) return;
    const put = Storage.prototype.setItem;
    window.refused = 0;
    window.restoreQuota = () => { Storage.prototype.setItem = put; };
    Storage.prototype.setItem = function(key, value) {
      if (key.startsWith("bird.conv.") && value.length > 200000) {
        window.refused++;
        throw new DOMException("Full", "QuotaExceededError");
      }
      return put.call(this, key, value);
    };
  }, {lang,mobile});
  await page.route("**/*", route => {
    const url = new URL(route.request().url());
    if (url.origin !== root.origin) return route.abort();
    if (url.pathname !== "/api/chat") return route.continue();
    const copies = [second, third].map(f => ({...f, preview:file.preview}));
    const files = posts++ ? [file, {...file, name:"la-tour-eiffel-v2.pptx"}] : [file, file, ...copies];
    const answer = {type:"answer", content, files, stop_reason:"answer"};
    const events = [answer, {type:"final"}, {type:"done"}];
    if (lang === "en") events.unshift({...answer, files:[file]});
    return route.fulfill({contentType:"text/event-stream",
      body:events.map(e => "data: " + JSON.stringify(e) + "\n\n").join("")});
  });
  const send = async text => {
    const turn = posts;
    await page.fill("#composer-input", text);
    await page.press("#composer-input", "Control+Enter");
    await page.locator("#conversation:not(.is-busy) .turn-bird").nth(turn).locator(".file-card").first().waitFor();
  };
  await page.goto(root.href, {waitUntil:"domcontentloaded"});
  await page.locator("#starters .starter").first().waitFor();
  await send(lang === "fr" ? "Crée une présentation de huit diapositives sur la tour Eiffel" : "Make eight slides about the Eiffel Tower");
  if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS,lang+(mobile?"-mobile":"")+".png")});
  assert.equal(await cards.count(), 1, "one card per delivered file, even on duplicate SSE");
  assert.equal(await page.locator("#deliverables-n").innerText(), "1");
  assert.match(await cards.locator(".card-meta").innerText(), /8 (slides|diapositives)/);
  assert.doesNotMatch(await cards.locator(".card-meta").innerText(), /(?:Fichier|File) \d+\//);
  assert.equal(await cards.locator('[data-act="open-office"]').count(), 1);
  if (mobile) assert.ok(await page.evaluate(() => window.refused > 0));
  assert.ok(!await page.locator("#chat-unsaved").isVisible());
  const stored = await page.evaluate(() => JSON.parse(localStorage.getItem(
    "bird.conv."+localStorage.getItem("bird.current"))).turns.at(-1));
  assert.equal(stored.answer.content,content);
  assert.deepEqual(stored.files.map(f=>f.name), [file.name]);
  assert.ok(stored.files[0].data === file.data);
  assert.equal(stored.files[0].preview.total, 8);
  if (mobile) {
    assert.ok(stored.files[0].localPreview);
    assert.equal(stored.files[0].preview.media, undefined);
  } else assert.ok(stored.files[0].preview.media);
  // A pre-fix saved turn also restores a single card, even if duplicates lack previews.
  await page.evaluate(([second,third]) => {
    window.restoreQuota?.();
    const key = "bird.conv." + localStorage.getItem("bird.current");
    const body = JSON.parse(localStorage.getItem(key));
    body.turns.at(-1).files.push(second,third);
    localStorage.setItem(key,JSON.stringify(body));
  }, mobile ? [second,third] : [second,third].map(f => ({...f, preview:file.preview})));
  await page.reload({waitUntil:"domcontentloaded"});
  // The compressed storage snapshot still restores a live slide preview from IndexedDB.
  await cards.first().locator(".deck-stage img").first().waitFor();
  await page.waitForFunction(() => document.querySelectorAll("#conversation .file-card").length === 1);
  assert.equal(await cards.count(), 1);
  assert.equal(await page.locator("#deliverables-n").innerText(), "1");
  const activate = el => mobile ? el.tap() : el.press("Enter");
  await activate(page.locator("#btn-deliverables"));
  await page.locator("#deliverables[open] .deliv-item").first().waitFor();
  assert.equal(await page.locator("#deliverables .deliv-item").count(), 1);
  await activate(page.locator("#deliverables-close"));
  await activate(cards.locator(".deck-next"));
  assert.equal(await cards.locator(".deck-stage img").getAttribute("alt"), "La tour Eiffel 02");
  if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS,lang+(mobile?"-mobile":"")+"-reopen.png")});
  const save = cards.locator(".card-dl");
  const pending = page.waitForEvent("download");
  await activate(save);
  const download = await pending;
  assert.equal(download.suggestedFilename(), file.name);
  assert.ok((await fs.readFile(await download.path())).equals(Buffer.from(file.data, "base64")));
  // Reload reinstalls the quota shim. Lift it before intentionally storing three real files.
  if (mobile) await page.evaluate(() => window.restoreQuota());
  // Distinct names and a new turn remain independent, even with the same bytes and title.
  await send(lang === "fr" ? "Donne les deux versions" : "Give me both versions");
  assert.deepEqual(await cards.evaluateAll(els => els.map(el=>el.dataset.file)),
    [file.name, file.name, "la-tour-eiffel-v2.pptx"]);
  for (const i of [1,2])
    assert.ok((await cards.nth(i).locator(".card-meta").innerText()).includes((lang === "fr" ? "Fichier " : "File ")+i+"/2"));
  assert.ok(!await page.locator("#chat-unsaved").isVisible());
  assert.equal(posts, 2);
  assert.deepEqual(errors, []);
  await page.context().close();
  console.log(lang, mobile ? "mobile quota" : "desktop", "PPTX deduplication, reload and download passed");
}

(async () => {
  const files = presentation();
  assert.ok(JSON.stringify(files[0].preview.media).length > 200000);
  const browser = await chromium.launch();
  try {
    for (const mobile of [true,false]) for (const lang of ["en","fr"]) await check(browser,files,lang,mobile);
  } finally { await browser.close(); }
})().catch(err => {console.error(err); process.exitCode = 1;});
