// Real Excel API, synthetic assistant delivery. No inference backend or account required.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const path = require("node:path");

(async () => {
  const b = await chromium.launch();
  try {
    // Keep the original cells and chart. Whitespace in an uncompressed XML part pushes
    // the real workbook past the inline storage limit, without checking in a large fixture.
    const data = execFileSync(path.resolve(__dirname, "../../.venv/bin/python"), ["-I", "-c", `
import io, sys, zipfile
out = io.BytesIO()
with zipfile.ZipFile(sys.argv[1]) as src, zipfile.ZipFile(out, 'w') as dst:
    for name in src.namelist():
        dst.writestr(name, src.read(name) + (b' ' * 310000 if name == 'docProps/core.xml' else b''))
sys.stdout.buffer.write(out.getvalue())
`, path.resolve(__dirname, "../fixtures/data/classeur_ventes.xlsx")]).toString("base64");
    assert.ok(data.length > 400000);
    const page = await b.newPage({ viewport: { width: 1440, height: 900 }, locale: "fr-FR" });
    const errors = [], sent = [];
    page.setDefaultTimeout(7500);
    page.on("pageerror", e => errors.push(e.message));
    await page.route("**/api/chat", route => {
      sent.push(route.request().postDataJSON());
      const files = sent.length === 1 ? [{ name: "Ventes-v2.xlsx", data }] : [];
      const events = [{ type: "answer", content: "Voici le résultat.", stop_reason: "answer", files },
        { type: "final" }, { type: "done" }];
      return route.fulfill({ contentType: "text/event-stream",
        body: events.map(event => "data: " + JSON.stringify(event) + "\n\n").join("") });
    });
    // Wait for the chat to be interactive, independently of background asset requests.
    await page.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true })));
    await page.goto(process.env.BIRD_URL || "http://127.0.0.1:9716/", { waitUntil: "domcontentloaded" });
    await page.locator("#starters .starter").first().waitFor();
    const send = async text => {
      await page.fill("#composer-input", text);
      await page.press("#composer-input", "Control+Enter");
    };
    await send("Prépare un fichier Excel avec un graphique.");
    const opener = page.locator('[data-act="open-workbook"]').first();
    const readState = async () => {
      await opener.waitFor();
      await page.evaluate(async () => {
        const core = performance.getEntriesByType("resource").find(r => r.name.endsWith("/core.js")).name;
        const { state } = await import(core);
        const K = await import(new URL("workbook-core.js", core));
        const file = state.conv.turns.find(t => t.files?.length).files[0];
        window.book = { file, state, current: () => K.workbookDocs(state.conv, [], {})[0] };
      });
    };
    await readState();
    if (!await page.locator(".wb-viewer").count()) await opener.click();
    const bar = page.locator(".wb-fbar");
    await bar.waitFor();
    assert.equal(await page.locator(".wb-viewer").count(), 1);
    assert.equal(await page.locator("dialog.wb-viewer").count(), 0);
    const version = n => page.waitForFunction(n => document.querySelector(".wb-vsel")?.value === String(n), n);
    await version(1);
    for (const [id, input, n] of [["#wbc-4-4", "179", 2], ["#wbc-4-6", "=D4*2", 3]]) {
      await page.locator(id).click();
      await bar.fill(input);
      await bar.press("Enter");
      await version(n);
    }
    const handle = page.locator(".wb-chartmove").first();
    await handle.press("ArrowDown");
    await version(4);
    assert.equal(await page.locator(".wb-chartbox").first().getAttribute("data-at"), "J4");
    const actual = await page.evaluate(() => {
      const d = {};
      document.dispatchEvent(new CustomEvent("bird:selection-request", { detail: d }));
      const doc = window.book.current();
      return { d, name: doc.name, ops: doc.wb.patches.map(p => p.ops[0].op), unchanged: doc.content === window.book.file.data };
    });
    assert.equal(actual.d.workbookSource, true);
    assert.equal(actual.d.scope.name, "Ventes-v2.xlsx");
    assert.equal(actual.name, "Ventes-v2.xlsx");
    assert.equal(actual.unchanged, true);
    assert.deepEqual(actual.ops, ["set_values", "set_formula", "move_chart"]);
    await page.locator("#wbc-4-6").click();
    await send("Quelle est la nouvelle valeur de cette cellule ?");
    await page.waitForFunction(() => window.book.state.conv.turns.length >= 4 && !window.book.state.busy);
    const next = sent[1];
    assert.equal(next.attachments.length, 1);
    assert.equal(next.attachments[0].name, "Ventes-v2.xlsx");
    assert.equal(next.attachments[0].content === data, true);
    assert.equal(next.attachments[0].patches.length, 3);
    assert.deepEqual(next.attachments[0].selection, { sheet: "Ventes", range: "F4", soft: true });
    assert.equal((next.made || []).length, 0);
    await page.locator(".wb-close").click();
    await page.locator(".wb-viewer").waitFor({ state: "detached" });
    assert.equal(await page.evaluate(() => window.book.current().wb.patches.length), 3);
    const save = page.locator('[data-file="Ventes-v2.xlsx"] .card-dl').first();
    const downloads = [];
    page.on("download", d => downloads.push(d));
    await page.route("**/api/workbook/export", r => r.fulfill({ status: 422, json: { detail: { message: "Export refusé" } } }), { times: 1 });
    await save.click();
    await page.locator("#toasts").getByText("Export refusé").waitFor();
    assert.equal(downloads.length, 0);
    const exported = page.waitForRequest(r => r.url().endsWith("/api/workbook/export"));
    const done = page.waitForEvent("download");
    await save.click();
    assert.equal((await exported).postDataJSON().patches.length, 3);
    assert.equal(await (await done).failure(), null);
    await page.reload({ waitUntil: "networkidle" });
    const ref = await page.evaluate(() => JSON.parse(localStorage.getItem("bird.conv." +
      localStorage.getItem("bird.current"))).turns.find(t => t.files?.length).files[0]);
    assert.equal(ref.data, null);
    assert.match(ref.localRevision || "", /^[a-f0-9]{32}$/);
    await readState();
    assert.equal(await page.evaluate(() => window.book.file.wb.patches.length), 3);
    await opener.click();
    await version(4);
    await page.locator('.wb-chartbox[data-at="J4"]').first().waitFor({ state: "attached" });
    await page.locator("#wbc-4-6").click();
    assert.equal(await bar.inputValue(), "=D4*2");
    assert.equal(await page.locator("#wbc-4-4").textContent(), "179");
    await page.locator(".wb-vsel").evaluate(sel => {
      sel.value = "1";
      sel.dispatchEvent(new Event("change"));
    });
    await version(1);
    await page.locator('.wb-chartbox[data-at="J3"]').first().waitFor({ state: "attached" });
    assert.equal(await page.evaluate(() => window.book.file.wb.patches.length), 0);
    assert.equal(await page.evaluate(data => window.book.file.data === data, data), true);
    assert.notEqual(await page.locator("#wbc-4-4").textContent(), "179");
    assert.deepEqual(errors, []);
    console.log("Delivered Excel in one side panel, value, formula, chart, selection, chat, export, reload and restore passed");
  } finally { await b.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
