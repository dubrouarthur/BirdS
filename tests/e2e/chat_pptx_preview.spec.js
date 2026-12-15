// Two revisions with the same cover. Only slide 3 changes, so a stale image cache is visible.
// Set BIRD_PPTX_FIXTURES to a folder containing {en,review-en}/{out.pptx,text.json,1.jpg,...,4.jpg}
// to replay actual renders. The default decks embed each synthetic JPEG as a full-slide picture.
const { chromium } = require("playwright");
const { execFileSync } = require("node:child_process");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const root = new URL(process.env.BIRD_URL || "http://127.0.0.1:9411/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(root.hostname));

function presentations() {
  const dir = path.resolve(__dirname, "../..");
  return JSON.parse(execFileSync(path.join(dir, ".venv/bin/python"), ["-I", "-B", "-c", `
import base64, io, json, sys
from pathlib import Path
from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.util import Inches
sys.path.insert(0, sys.argv[1])
from birds.harness import deckrender

def synthetic(titles):
    deck, pages = Presentation(), []
    deck.slide_width, deck.slide_height = Inches(40/3), Inches(7.5)
    for n, title in enumerate(titles, 1):
        image = Image.new("RGB", (960, 540), "#eff5fa")
        draw = ImageDraw.Draw(image)
        draw.text((64, 56), title, fill="#143a54", font_size=36)
        draw.text((64, 210), "38%" if n == 3 else str(n), fill="#166e63", font_size=120)
        out = io.BytesIO()
        image.save(out, "JPEG", quality=90)
        pages.append(out.getvalue())
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        slide.shapes.add_picture(out, 0, 0, deck.slide_width, deck.slide_height)
    out = io.BytesIO()
    deck.save(out)
    assert Presentation(out).slides[2].shapes[0].image.blob == pages[2]
    return out.getvalue(), pages

def revision(i, title):
    if sys.argv[2]:
        folder = Path(sys.argv[2]) / ("review-en" if i else "en")
        data = (folder / "out.pptx").read_bytes()
        pages = [(folder / f"{n}.jpg").read_bytes() for n in range(1, 5)]
        titles = [s.strip().splitlines()[0] for s in json.loads((folder / "text.json").read_text())]
        slides = Presentation(io.BytesIO(data)).slides
        assert len(slides) == len(titles) == 4 and titles[2] == title
        assert any(title in getattr(s, "text", "") for s in slides[2].shapes)
    else:
        titles = ["Library board briefing", "Visits rose in June", title, "Two practical next steps"]
        data, pages = synthetic(titles)
    manifest = dict(title=titles[0], slides=[dict(title=t) for t in titles])
    file = dict(name="Library-v2.pptx" if i else "Library.pptx", size=len(data),
                mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                data=base64.b64encode(data).decode(), preview=deckrender.preview(manifest, pages))
    return dict(file=file, title=title, reference=base64.b64encode(pages[2]).decode())

print(json.dumps([revision(0, "Evening sessions are the leading preference"),
                  revision(1, "Evening sessions for library members")]))
`, dir, process.env.BIRD_PPTX_FIXTURES || ""], {encoding:"utf8", maxBuffer:4_000_000}));
}

async function check(browser, versions, lang) {
  const mobile = lang === "fr";
  const page = await browser.newPage({serviceWorkers:"block", hasTouch:mobile, isMobile:mobile,
    viewport:{width:mobile ? 360 : 1280, height:mobile ? 800 : 850}, reducedMotion:"reduce",
    colorScheme:mobile ? "dark" : "light"});
  page.setDefaultTimeout(30000);
  const errors = [];
  let posts = 0;
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({lang,welcomed:true})), lang);
  await page.route("**/*", route => {
    const url = new URL(route.request().url());
    if (url.origin !== root.origin) return route.abort();
    if (url.pathname !== "/api/chat") return route.continue();
    const content = mobile ? "Voici la présentation." : "Here is the presentation.";
    const files = versions.slice(0, ++posts).map(v => v.file);
    const events = [{type:"answer", content, files, stop_reason:"answer"},
      {type:"final"}, {type:"done"}];
    return route.fulfill({contentType:"text/event-stream",
      body:events.map(e => "data: " + JSON.stringify(e) + "\n\n").join("")});
  });
  const cards = page.locator("#conversation:not(.is-busy) .file-card.file-slides");
  const activate = el => mobile ? el.tap() : el.press("Enter");
  const send = async text => {
    const card = cards.nth(posts);
    await page.fill("#composer-input", text);
    await page.press("#composer-input", "Control+Enter");
    await card.locator(".deck-stage img").waitFor();
  };
  const third = async card => {
    if (mobile) return card.locator(".deck-thumb").nth(2).tap();
    const stage = card.locator(".deck-stage");
    await stage.press("Home");
    await stage.press("ArrowRight");
    await stage.press("ArrowRight");
  };
  const verify = async (container, version, name) => {
    const {title, reference} = versions[version];
    const stage = container.locator(".deck-stage img");
    await stage.waitFor();
    assert.equal(await stage.getAttribute("alt"), title);
    assert.equal((await container.locator(".deck-count .sr-only").textContent()).replace(/\s+/g, " "),
      (mobile ? "Diapositive 3 sur 4 : " : "Slide 3 of 4: ") + title);
    // Compare decoded pixels with the independent original JPEG, including the selected thumbnail.
    for (const img of [stage, container.locator('.deck-thumb[aria-current="true"] img')]) {
      const match = await img.evaluate(async (img, jpeg) => {
        await img.decode();
        const bytes = Uint8Array.from(atob(jpeg), c => c.charCodeAt(0));
        const ref = await createImageBitmap(new Blob([bytes], {type:"image/jpeg"}));
        const canvas = document.createElement("canvas");
        canvas.width = ref.width;
        canvas.height = ref.height;
        if (img.naturalWidth !== ref.width || img.naturalHeight !== ref.height) return false;
        const ctx = canvas.getContext("2d", {willReadFrequently:true});
        const pixels = source => {
          ctx.drawImage(source, 0, 0);
          return ctx.getImageData(0, 0, canvas.width, canvas.height).data;
        };
        const actual = pixels(img), expected = pixels(ref);
        ref.close();
        return actual.every((v,i) => v === expected[i]);
      }, reference);
      assert.ok(match, lang + " " + name + " wrong pixels on " + img);
    }
    await stage.evaluate(el => el.scrollIntoView({block:"center", behavior:"instant"}));
    const box = await stage.boundingBox();
    assert.ok(box.width > 225 && box.height > 125);
    assert.ok(await stage.evaluate(img => {
      const {x, y, width, height} = img.getBoundingClientRect();
      return [0.2, 0.5, 0.8].every(f => document.elementFromPoint(x + width/2, y + height*f) === img);
    }), name + " slide is covered");
    if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS,lang+"-"+name+".png")});
    // Confirm which title was actually painted, independently of alt text, image src and the preview cache.
    const captured = (await stage.screenshot()).toString("base64");
    const distances = await page.evaluate(async images => {
      const canvas = document.createElement("canvas");
      canvas.width = 160;
      canvas.height = 90;
      const ctx = canvas.getContext("2d", {willReadFrequently:true});
      ctx.imageSmoothingQuality = "high";
      const samples = [];
      for (const encoded of images) {
        const bytes = Uint8Array.from(atob(encoded), c => c.charCodeAt(0));
        const image = await createImageBitmap(new Blob([bytes]));
        ctx.drawImage(image, 0, 0, 160, 90);
        image.close();
        samples.push(ctx.getImageData(1, 1, 158, 30).data);
      }
      const [shot, ...references] = samples;
      return references.map(ref => ref.reduce((d, v, i) => d + Math.abs(v - shot[i]), 0));
    }, [captured, ...versions.map(v => v.reference)]);
    assert.ok(distances[version] < distances[1-version] && distances[version] / (158*30*4) < 20,
      name + " title mismatch: " + distances);
  };

  await page.goto(root.href, {waitUntil:"domcontentloaded"});
  await page.locator("#starters .starter").first().waitFor();
  await send(mobile ? "Crée la présentation de la bibliothèque" : "Make the library presentation");
  await third(cards.first());
  await verify(cards.first(),0,"original");
  await send(mobile ? "Change le titre de la diapo 3" : "Change the title of slide 3");
  await third(cards.last());
  await verify(cards.last(),1,"revision");
  // Change slides in the dialog while the chat underneath is still on slide 2.
  await activate(cards.last().locator(".deck-prev"));
  await activate(cards.last().getByRole("button", {name:mobile ? "Plein écran" : "Full screen"}));
  const dialog = page.locator("dialog.deck-dialog[open]");
  await activate(dialog.locator(".deck-next"));
  await verify(dialog,1,"fullscreen");
  assert.equal(await cards.last().locator(".deck-thumb").nth(1).getAttribute("aria-current"), "true");
  await activate(dialog.locator(".deck-close"));
  await dialog.waitFor({state:"detached"});
  const card = cards.last();
  await verify(card,1,"after-close");
  const picker = card.locator(".deck-versions");
  assert.equal(await picker.locator("option").count(), 2);
  for (const index of [0,1]) {
    if (mobile) await picker.selectOption({index});
    else await picker.press(index ? "ArrowDown" : "ArrowUp");
    assert.ok(await picker.evaluate(el => el === document.activeElement));
    await verify(card,index,"compare-"+index);
    assert.ok(await card.locator('.deck-thumb[aria-current="true"]').evaluate(el => {
      const box = el.getBoundingClientRect(), film = el.closest(".deck-film").getBoundingClientRect();
      return box.left >= film.left && box.right <= film.right;
    }), "Current thumbnail must stay visible");
  }
  // The cover (index zero) must carry across revisions even if the other version last showed slide 3.
  await activate(card.locator(".deck-thumb").first());
  for (const index of [0,1]) {
    await picker.selectOption({index});
    assert.equal(await card.locator(".deck-thumb").first().getAttribute("aria-current"), "true");
  }
  // The saved deck is usable before the catalogue arrives. Release it between two key presses.
  let release;
  const held = new Promise(resolve => { release = resolve; });
  await page.route("**/api/health", async route => { await held; await route.continue(); }, {times:1});
  const restored = cards.nth(1).locator(".deck-stage");
  try {
    await page.reload({waitUntil:"domcontentloaded"});
    await restored.locator("img").waitFor();
    assert.equal(await cards.count(), 2);
    if (mobile) await third(cards.nth(1));
    else await restored.press("ArrowRight");
    assert.equal(await page.locator("body.ready").count(), 0);
  } finally { release(); }
  await page.locator("body.ready").waitFor();
  if (!mobile) {
    assert.ok(await restored.evaluate(el => el === document.activeElement), "restore focus to the active slide");
    await page.keyboard.press("ArrowRight");
  }
  await verify(cards.nth(1),1,"reload");
  const [download] = await Promise.all([page.waitForEvent("download"), activate(cards.nth(1).locator(".card-dl"))]);
  assert.equal(download.suggestedFilename(), versions[1].file.name);
  assert.ok((await fs.readFile(await download.path())).equals(Buffer.from(versions[1].file.data, "base64")));
  assert.equal(posts, 2);
  assert.deepEqual(errors, []);
  await page.context().close();
  console.log(lang, "PPTX revision, decoded slide and thumbnail, fullscreen, reload and download passed");
}

(async () => {
  const versions = presentations();
  assert.ok(versions[0].reference !== versions[1].reference);
  const browser = await chromium.launch({args:["--disable-gpu"]});
  try {
    for (const lang of ["fr","en"]) await check(browser,versions,lang);
  } finally { await browser.close(); }
})().catch(err => {console.error(err); process.exitCode = 1;});
