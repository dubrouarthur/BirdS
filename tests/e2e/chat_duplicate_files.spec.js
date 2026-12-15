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
    info = {**manifest, "seconds":n/10}
    if n > 1:
        info["preview_keys"] = [s["shapes"][0]["img"] for s in deckrender.preview(manifest, pages)["slides"]]
    data = deckcode.embed(out.getvalue(), "deck = Deck('La tour Eiffel')", info)
    return dict(name="la-tour-eiffel" + (f"-{n}" if n > 1 else "") + ".pptx", size=len(data),
        mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        data=base64.b64encode(data).decode())

original = [{**issued(1), "preview":deckrender.preview(manifest, pages)}, issued(2), issued(3)]
# An agent retry really changed the editable notes. Both downloads must survive.
deck.slides[0].notes_slide.notes_text_frame.text = "Présenter la hauteur et le contexte historique."
out = io.BytesIO()
deck.save(out)
manifest["fp"] = deckcode.fingerprint(out.getvalue())

# A regenerated cover can change the title twice without renaming the base file.
def bus(title, suffix=""):
    doc = Presentation()
    doc.slide_height = Inches(5.625)
    slide = doc.slides.add_slide(doc.slide_layouts[6])
    slide.shapes.add_textbox(Inches(0.5), Inches(2), Inches(9), Inches(1)).text = title
    page = Image.new("RGB", (640, 360), "white")
    ImageDraw.Draw(page).text((32,136), title, fill="#173627", font_size=26)
    buf = io.BytesIO()
    doc.save(buf)
    preview = deckrender.preview({"title":title,"slides":[{"title":title}]}, [jpeg(page)])
    return dict(name="les-bus-a-aix-en-provence" + suffix + ".pptx", size=len(buf.getvalue()),
        mime=original[0]["mime"], data=base64.b64encode(buf.getvalue()).decode(), preview=preview)

buses = [bus("Les bus à Aix-en-Provence"), bus("Le réseau de bus à Aix-en-Provence"),
         bus("Aix-en-Provence en bus", "-v2")]
print(json.dumps([*original, issued(4), buses]))
`, dir], { encoding:"utf8", maxBuffer:2_000_000 }));
}

async function check(browser, [file, second, third, revised, buses], lang, mobile) {
  assert.notEqual(file.data, second.data, "timer in the embedded script changes the ZIP");
  assert.notEqual(second.data, third.data);
  const page = await browser.newPage({serviceWorkers:"block", hasTouch:mobile, isMobile:mobile,
    viewport:{width:mobile ? 390 : 1320, height:845}, colorScheme:mobile ? "dark" : "light"});
  page.setDefaultTimeout(30000);
  const errors = [];
  let posts = 0, indexReady;
  const cards = page.locator("#conversation .file-card");
  const code = {name:"comite-de-direction-2025-v3.script.txt",mime:"text/plain",data:Buffer.from("# edit").toString("base64")};
  const finalDeck = {...buses[2],name:"comite-de-direction-2025-v3.pptx"};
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
  await page.route("**/*", async route => {
    const url = new URL(route.request().url());
    if (url.origin !== root.origin) return route.abort();
    if (url.pathname.endsWith("/deck-reissue.js")) await indexReady;
    if (url.pathname === "/api/health") {
      const health = await (await route.fetch()).json();
      return route.fulfill({ json:{...health,session_panel:"1"} });
    }
    if (url.pathname !== "/api/chat") return route.continue();
    const copies = [second, third].map(f => ({...f, preview:file.preview}));
    const latest = {...revised, preview:file.preview};
    const files = [[file, file, ...copies], [file, ...copies, latest],
      [file, {...latest, name:"la-tour-eiffel-v2.pptx"}],
      [file, {...latest, name:"annexe.pptx"}], buses, [{...file, preview:undefined}, revised],
      [{...buses[0],name:"comite-de-direction-2025-v2.pptx"},finalDeck,code]][posts++];
    const answer = {type:"answer", content, files, stop_reason:"answer"};
    const events = [answer, {type:"final"}, {type:"done"}];
    if (posts === 7) events.unshift({type:"step", index:1, tool:"run_office_script", status:"done",
      info:{office:{file:finalDeck.name,how:"script",version:3}},arguments:{},summary:"OK"});
    if (lang === "en" && posts <= 2) events.unshift({...answer, files:[file]});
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
  // Reload reinstalls the quota shim. Lift it before storing the next real versions.
  // One grouped card, even when the retry changed something the thumbnails cannot show.
  if (mobile) await page.evaluate(() => window.restoreQuota());
  await send(lang === "fr" ? "Ajoute les notes de présentation" : "Add speaker notes");
  if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS,lang+(mobile?"-mobile":"")+"-versions.png")});
  assert.equal(await cards.count(), 2, "one card per turn, even with revised notes");
  const latest = cards.nth(1);
  const versions = latest.locator("select");
  assert.equal(await versions.locator("option").count(), 2);
  assert.equal(await latest.getAttribute("data-file"), revised.name);
  assert.equal(await page.locator("#deliverables-n").innerText(), "2");
  assert.ok(await latest.evaluate(el=>el.scrollWidth <= el.clientWidth+1));
  assert.equal(await latest.locator(".deck-stage img").first().getAttribute("alt"), "La tour Eiffel 01");
  const verifyDownload = async (expected, card=latest) => {
    const [download] = await Promise.all([page.waitForEvent("download"), activate(card.locator(".card-dl"))]);
    assert.equal(download.suggestedFilename(),expected.name);
    assert.ok((await fs.readFile(await download.path())).equals(Buffer.from(expected.data, "base64")));
  };
  const checkSession = async (version, index) => {
    await activate(page.locator("#btn-session"));
    const outputs = page.locator('#sp-body-outputs .sp-item');
    await outputs.first().waitFor();
    assert.equal(await outputs.count(), 2);
    const current = outputs.first();
    assert.match(await current.locator(".sp-meta").innerText(), new RegExp("v"+version+"/2\\b"));
    assert.ok((await current.getAttribute("data-key")).endsWith(":"+index));
    await activate(page.locator("#session-panel .sp-close"));
    await current.waitFor({state:"hidden"});
  };
  await verifyDownload(revised);
  await checkSession(2, 1);
  if (mobile) await versions.selectOption({index:0});
  else await versions.press("ArrowUp");
  assert.equal(await latest.getAttribute("data-file"), file.name);
  if (!mobile) assert.ok(await versions.evaluate(el=>el===document.activeElement));
  await verifyDownload(file);
  await checkSession(1, 0);
  await activate(page.locator("#btn-deliverables"));
  const rows = page.locator("#deliverables[open] .deliv-item");
  await rows.first().waitFor();
  assert.equal(await rows.count(), 2);
  const [picked] = await Promise.all([page.waitForEvent("download"), activate(rows.first().locator('[data-deliv="download"]'))]);
  assert.ok((await fs.readFile(await picked.path())).equals(Buffer.from(file.data,"base64")));
  await page.reload({waitUntil:"domcontentloaded"});
  await latest.locator(".deck-stage img").first().waitFor();
  assert.equal(await cards.count(),2);
  assert.equal(await latest.getAttribute("data-file"),revised.name);
  if (mobile) await page.evaluate(() => window.restoreQuota());
  // Explicit versions are selectable, unrelated documents sharing the title stay independent.
  await send(lang === "fr" ? "Donne les deux versions" : "Give me both versions");
  assert.equal(await cards.nth(2).locator("select option").count(),2);
  assert.equal(await cards.nth(2).getAttribute("data-file"), "la-tour-eiffel-v2.pptx");
  await send(lang === "fr" ? "Ajoute une annexe indépendante" : "Add a separate appendix");
  assert.deepEqual(await cards.evaluateAll(els => els.map(el=>el.dataset.file)),
    [file.name, revised.name, "la-tour-eiffel-v2.pptx", file.name, "annexe.pptx"]);
  await send(lang === "fr" ? "Présente les bus à Aix-en-Provence" : "Present the buses in Aix-en-Provence");
  const bus = page.locator("#conversation .turn-bird").last().locator(".file-card");
  assert.equal(await bus.count(), 1, "one card for two same-name revisions and an explicit v2 with a new title");
  const picker = bus.locator("select.deck-versions");
  assert.equal(await picker.locator("option").count(), 3);
  assert.equal(await picker.evaluate(el => el.selectedIndex), 2);
  assert.equal(await bus.getAttribute("data-file"), "les-bus-a-aix-en-provence-v2.pptx");
  for (const index of [2, 0, 1]) {
    if (index !== 2) await picker.selectOption({index});
    assert.equal(await bus.locator(".card-name").innerText(), buses[index].preview.title);
    await verifyDownload(buses[index], bus);
  }
  // Both distinct downloads survive a missing preview and a subsequent restore.
  await send(lang === "fr" ? "Corrige les notes" : "Correct the notes");
  const restored = page.locator("#conversation .turn-bird").last().locator(".file-card");
  for (const reload of [false, true]) {
    if (reload) {
      // Draw the saved turn before ZIP indexing. The file bytes will not change,
      // so the normal render cache cannot notice that the cards now belong together.
      let release;
      indexReady = new Promise(resolve => { release = resolve; });
      try {
        await page.reload({waitUntil:"domcontentloaded"});
        await restored.nth(1).waitFor();
      } finally { release(); }
    }
    const select = restored.locator("select.deck-versions");
    await select.waitFor();
    assert.equal(await restored.count(), 1);
    assert.equal(await select.locator("option").count(), 2);
    assert.equal(await select.evaluate(el => el.selectedIndex), 1);
    if (reload && process.env.SHOTS)
      await restored.screenshot({path:path.join(process.env.SHOTS,lang+(mobile?"-mobile":"")+"-no-preview.png")});
    await verifyDownload(revised, restored);
    await select.selectOption({index:0});
    await verifyDownload(file, restored);
  }
  assert.ok(!await page.locator("#chat-unsaved").isVisible());
  const before = Number(await page.locator("#deliverables-n").innerText());
  await send(lang === "fr" ? "Corrige la présentation du comité" : "Update the committee slides");
  const edited = page.locator("#conversation .turn-bird").last();
  const info = edited.locator(".edit-scripts");
  await info.waitFor();
  assert.equal(await edited.locator(".file-card").count(), 1);
  assert.equal(await edited.locator("select.deck-versions option").count(), 2);
  assert.equal(Number(await page.locator("#deliverables-n").innerText()), before + 1);
  assert.equal(await info.locator("button").isVisible(), false);
  await activate(info.locator("summary"));
  assert.ok(await info.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
  const [script] = await Promise.all([page.waitForEvent("download"), activate(info.locator("button"))]);
  assert.equal(script.suggestedFilename(), code.name);
  assert.equal(await fs.readFile(await script.path(),"utf8"), "# edit");
  if (process.env.SHOTS)
    await edited.screenshot({path:path.join(process.env.SHOTS,lang+(mobile?"-mobile":"")+"-edit-script.png")});
  assert.equal(posts, 7);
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
