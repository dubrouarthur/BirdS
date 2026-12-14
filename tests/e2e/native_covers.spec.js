// BIRD_URL=http://127.0.0.1:9241/ node tests/e2e/native_covers.spec.js
// Simulate only the chat delivery. The original v9 deck, edits and download are real.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const { createHash } = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const { openEditor } = require("./native_coedit.spec.js");
const repo = path.resolve(__dirname, "../..");
const python = path.join(repo, ".venv/bin/python");

const script = `from birddeck import Deck
d = Deck("Ravioli", "Histoire, préparation et variantes d'une pâte farcie millénaire", theme="warm")
d.cover(kicker="SPÉCIALITÉ CULINAIRE", notes="Introduction")
d.bullets("Préparation", ["Préparer la pâte.", "Ajouter la farce.", "Replier et sceller.", "Cuire les raviolis."], notes="Recette")
d.bullets("Variantes", ["Ricotta et épinards.", "Courge et sauge."], notes="Garnitures")
d.save(sources_slide=False)
`;
const file = execFileSync(python, ["-IB", "-c", `
import base64, contextlib, json, sys, tempfile
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from birds.canvas import birddeck
from birds.harness import deckcode
sys.modules["birddeck"] = birddeck
birddeck.ART_VERSION = 9
code = sys.argv[2]
assert not deckcode.check(code)
with tempfile.TemporaryDirectory() as root, contextlib.chdir(root):
    ${script.trim().replaceAll("\n", "\n    ")}
    data = Path("out.pptx").read_bytes()
    manifest = json.loads(Path("deck.json").read_text(encoding="utf8"))
    manifest.update(defects=[], seconds=1.0, fp=deckcode.fingerprint(data), pictures=[])
    blob = deckcode.embed(data, code, manifest)
    assert deckcode.embedded(blob) == (code, manifest)
    assert deckcode.fingerprint(blob) == manifest["fp"]
    print(base64.b64encode(blob).decode())
`, repo, script], { encoding: "utf8" }).trim();

function verifyDownload(bytes) {
  execFileSync(python, ["-IB", "-c", `
import base64, io, json, sys, zipfile
from pptx import Presentation
from pptx.enum.dml import MSO_FILL_TYPE
sys.path.insert(0, sys.argv[1])
from birds.canvas.birddeck import THEMES

source, revision = [base64.b64decode(b) for b in json.load(sys.stdin)]
with zipfile.ZipFile(io.BytesIO(revision)) as archive:
    # A stale script would recreate the arches on a subsequent generation.
    assert "customXml/birdDeck.xml" not in archive.namelist()
old, new = Presentation(io.BytesIO(source)), Presentation(io.BytesIO(revision))
assert len(old.slides) == len(new.slides) == 3
assert [s.notes_slide.notes_text_frame.text for s in new.slides] == ["Introduction", "Recette", "Garnitures"]
before, after = old.slides[0].shapes, new.slides[0].shapes
assert any(s.name == "Bird · arches" for s in before)
assert not any(s.name == "Bird · arches" for s in after)
assert before.title.text == after.title.text == "Ravioli"
assert before.title.width < old.slide_width * .6 and after.title.width > new.slide_width * .85
assert any(s.width >= new.slide_width * .99 and s.height >= new.slide_height * .99
           and s.fill.type == MSO_FILL_TYPE.SOLID and str(s.fill.fore_color.rgb) == THEMES["warm"]["accent"]
           for s in after)
def copy(shapes):
    return sorted(s.text for s in shapes if s.has_text_frame and s.text)
assert copy(before) == copy(after)
for i in (1, 2):
    assert old.slides[i].element.xml == new.slides[i].element.xml
`, repo], { input: JSON.stringify([file, bytes.toString("base64")]) });
}

async function check(browser, width) {
  const { panel, page, mobile, source, writes, errors } =
    await openEditor(browser, width, "pptx", file, "Ravioli", false);
  assert.equal(source.theme, "warm");
  assert.equal(source.sha256, createHash("sha256").update(file, "base64").digest("hex"));
  const tap = el => mobile ? el.tap() : el.click();
  const open = panel.locator(".nt-cover-open");
  const dialog = panel.locator(".nt-cover-dialog[open]");
  const apply = dialog.locator(".btn-primary");
  const shot = async name => {
    if (!process.env.SHOTS) return;
    await page.locator("#toasts .toast").first().waitFor({ state: "hidden" });
    await page.screenshot({ path: path.join(process.env.SHOTS, name + "-" + width + ".png"), animations: "disabled" });
  };
  await open.waitFor();
  await shot("original");
  await tap(open);
  assert.equal(await dialog.getAttribute("aria-label"), mobile ? "Couverture" : "Cover");
  const layouts = await dialog.getByRole("radio").evaluateAll(els => els.map(el => el.value).sort());
  assert.deepEqual(layouts, [...source.covers].sort());
  assert.ok(layouts.includes("poster") && layouts.length <= 4);
  assert.ok(await apply.isDisabled());
  await page.keyboard.press("Escape");
  await dialog.waitFor({ state: "detached" });
  assert.ok(await open.evaluate(el => el === document.activeElement));
  assert.equal(writes.length, 0);
  await tap(open);
  await tap(dialog.getByRole("radio", { name: mobile ? "Affiche" : "Poster" }));
  assert.ok(await apply.isEnabled());
  assert.ok(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth + 1 &&
    el.getBoundingClientRect().bottom <= innerHeight + 1));
  await shot("cover");
  const [response] = await Promise.all([page.waitForResponse(r => r.url().endsWith("/api/office/native") &&
    r.request().postDataJSON().edits?.length), tap(apply)]);
  assert.equal(response.status(), 200);
  assert.equal(writes.length, 1);
  assert.deepEqual(writes[0].edits, [{ id: "deck", cover: "poster" }]);
  const saved = await response.json();
  assert.equal(saved.theme, source.theme);
  assert.notEqual(saved.sha256, source.sha256);
  await panel.locator(".wb-ver").filter({ hasText: "v2" }).waitFor();
  await panel.locator(".ne-text").filter({ hasText: "Ravioli" }).first().waitFor();
  await shot("poster");
  const [download] = await Promise.all([page.waitForEvent("download"), tap(panel.locator(".dr-download"))]);
  assert.equal(download.suggestedFilename(), "Rapport-v2.pptx");
  const bytes = fs.readFileSync(await download.path());
  assert.equal(createHash("sha256").update(bytes).digest("hex"), saved.sha256);
  verifyDownload(bytes);
  assert.deepEqual(errors, []);
  await page.close();
  console.log("native v9 cover → poster", width, "OK");
}

(async () => {
  const browser = await chromium.launch();
  try { for (const width of [1366, 360]) await check(browser, width); }
  finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
