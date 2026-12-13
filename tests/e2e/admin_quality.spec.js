// Real local Python aggregation and real admin UI, synthetic logs and session.
const { chromium } = require("playwright");
const { execFileSync } = require("node:child_process");
const assert = require("node:assert/strict");
const path = require("node:path");
const root = path.resolve(__dirname, "../../birds/web");
const turn = (outcome, preview_repair, commits, stage = "finished") =>
  ({ event:"atelier_turn", ms:20000, outcome, preview_repair, commits, stage });
const events = [
  ...Array(14).fill(turn("completed", "", 1)), ...Array(3).fill(turn("completed", "rechecked", 1)),
  turn("partial", "rechecked", 1, "page"), turn("failed", "pending", 0, "engine"), turn("cancelled", "", 0),
  ...Array(20).fill({event:"engine_relay", k:"work-code", stream:true, status:200, ms:6300, waited_ms:250,
    ttft_ms:570, first_content_ms:980, n_tool_calls:1, first_tool_ms:1200, tool_ready_ms:1750}),
  {event:"engine_relay", k:"work-code", status:429},
];
const report = execFileSync("python3", ["-I", path.resolve(root, "../../scripts/atelier_report.py")], {
  input:events.map(e => JSON.stringify(e)).join("\n"),
});

async function check(browser, lang, width) {
  const mobile = width < 600;
  const page = await browser.newPage({ viewport:{width, height:mobile ? 840 : 960}, isMobile:mobile,
    hasTouch:mobile, serviceWorkers:"block", locale:lang, colorScheme:lang === "en" ? "dark" : "light" });
  page.setDefaultTimeout(16000);
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({lang})), lang);
  const errors = [], requests = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.route("**/*", route => {
    const req = route.request(), url = new URL(req.url()), file = url.pathname;
    requests.push(file);
    if (url.hostname !== "127.0.0.1" || req.method() !== "GET") {
      errors.push("unexpected request");
      return route.abort();
    }
    if (file === "/admin") return route.fulfill({ path:path.join(root, "admin/index.html") });
    if (file.startsWith("/admin/assets/")) return route.fulfill({path:path.join(root,"admin",path.basename(file))});
    if (file.startsWith("/static/")) return route.fulfill({path:path.join(root,file)});
    const json = {session:{signed_in:true}, overview:{counts:{users:1}}, users:{rows:[],total:0,page:1},
      models:{models:[],shared:true}, "agent-systems":{models:[],shared:true}}[path.basename(file)];
    return json ? route.fulfill({json}) : route.fulfill({status:404});
  });
  await page.goto("http://127.0.0.1/admin");
  const activate = async el => mobile ? el.tap() : el.press("Enter");
  await activate(page.locator("#tab-models"));
  const view = page.locator(".quality");
  await view.waitFor();
  await page.evaluate(() => document.fonts.ready);
  const before = requests.length;
  const [picker] = await Promise.all([page.waitForEvent("filechooser"), activate(view.getByRole("button").first())]);
  const input = view.locator("input");
  const file = buffer => ({name:"private-example.json", mimeType:"application/json", buffer});
  await picker.setFiles(file(report));
  await view.getByRole("table").waitFor();
  const body = await view.innerText();
  assert.ok(body.includes(lang === "en" ? "Agent quality" : "Qualité de l’agent"));
  assert.ok(body.includes("320 ms") && body.includes("550 ms") && !body.includes("private-example"));
  assert.equal(await view.locator("dd").nth(7).textContent(), "3");
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  assert.ok(await view.evaluate(v => v.scrollWidth <= v.clientWidth));
  await view.evaluate(v => v.scrollIntoView({block:"start"}));
  assert.ok(await view.evaluate(v => v.querySelector("button").getBoundingClientRect().top >=
    document.querySelector(".top").getBoundingClientRect().bottom));
  if (process.env.SHOTS) {
    const shot = suffix => page.screenshot({path:path.join(process.env.SHOTS,lang+"-"+width+suffix+".png")});
    await shot("");
    if (mobile) {
      await view.getByRole("table").evaluate(t => t.scrollIntoView({block:"end"}));
      await shot("-timings");
    }
  }
  await input.setInputFiles(file(Buffer.from('{"events":12}')));
  await view.getByText(/incomplet|Invalid/).waitFor();
  assert.equal(await view.locator("dd").count(), 0);
  await input.setInputFiles(file(report));
  await view.getByRole("table").waitFor();
  await activate(view.getByRole("button").last());
  assert.equal(await view.getByRole("table").count(), 0);
  assert(await view.getByRole("button").first().evaluate(b => b === document.activeElement));
  assert.equal(before, requests.length);
  assert.deepEqual(errors, []);
  await page.close();
  console.log("OK", lang, width);
}

(async () => {
  const browser = await chromium.launch({executablePath:process.env.BROWSER_PATH || undefined});
  try {
    for (const [lang, width] of [["fr",1366],["en",360],["fr",320],["en",1200]]) await check(browser, lang, width);
  } finally { await browser.close(); }
})().catch(err => {console.error(err); process.exitCode = 1;});
