// « Espace de projets plein » in the real page (projectspace.js, birds/web/project_space.py): a signed-in account
// whose project space is full asks for a new site. Bird reads the space before coding and answers at once, with no
// canvas and no new project: the « projectspace » card (two meters with their numbers, « Gérer mes dépôts Bird ») and
// the « Relancer la demande » chip. The button (the keyboard here) opens the repository manager on the account's real
// projects; deleting one there says so on the card. After a reload, the card is drawn before the account answers: the
// button is there and opens the manager once the account is known. Light / dark, 360 px and desktop, FR and EN; no
// third-party request, no horizontal scroll, no page or console error.
//
//   .venv/bin/python scripts/project_space_demo.py --port 9291 &
//   BIRD_URL=http://127.0.0.1:9291/ SHOTS=docs/screenshots/project-space node scripts/project_space_shots.js
//
// The demo server takes every request as Ada's (app.state.account_of); the page is told so here: /api/health says
// accounts are on and /api/auth/me answers Ada's account (no sign-in flow in a shot). The project deleted in the last
// run is made again through the server's own API, so the space is full again for the next run. The PNGs are then
// recompressed without loss (Pillow, from the project's .venv). Uses the preinstalled Playwright
// (require('playwright')); never run `playwright install`.
const pw = require("playwright");
const fs = require("fs");
const path = require("path");
const { execFileSync } = require("child_process");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9291/";
const SHOTS = process.env.SHOTS || path.join(process.cwd(), "project-space-shots");
const failures = [];
const check = (cond, what) => {
  console.log(`  ${cond ? "ok  " : "FAIL"}  ${what}`);
  if (!cond) failures.push(what);
};
const plain = (s) => String(s || "").replace(/[\u00a0\u202f]/g, " ").replace(/\s+/g, " ").trim();

const ADA = { email: "ada@exemple.fr", name: "Ada Lovelace", tier: "free" };
const ASK = { fr: "Crée un site pour ma boulangerie à Nantes", en: "Build a website for my bakery in Nantes" };
const WORDS = {
  fr: { answer: /Votre espace de projets est plein \(12 projets sur 12\)/, chip: "Relancer la demande",
    manage: "Gérer mes dépôts Bird", freed: "1 projet supprimé : vous pouvez relancer la demande." },
  en: { answer: /Your project space is full \(12 of 12 projects\)/, chip: "Send the request again",
    manage: "Manage Bird repositories", freed: "1 project deleted: you can send the request again." },
};
const SIZES = {
  360: { viewport: { width: 360, height: 800 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true },
  1280: { viewport: { width: 1280, height: 820 } },
};
// ``manager``: « open » checks the dialog, « shot » keeps a picture of it; ``shots: false``: checked, no picture kept
// (few PNGs); ``reload``: the page reloaded first, /api/auth/me answering 2 s late. The last run deletes a project
// (then makes it again): every earlier run finds the space full
const RUNS = [
  { lang: "fr", size: "1280", theme: "dark" },
  { lang: "fr", size: "360", theme: "light", manager: "open", reload: true },
  { lang: "fr", size: "360", theme: "dark" },
  { lang: "en", size: "360", theme: "light" },
  { lang: "en", size: "1280", theme: "dark", shots: false },
  { lang: "fr", size: "1280", theme: "light", manager: "shot", free: "Convertisseur d'unités" },
];
const kept = [];

// the same pixels, a smaller file: Pillow's optimiser, when the project's .venv is there
function shrink(files) {
  const py = path.join(process.cwd(), ".venv", "bin", "python");
  if (!files.length || !fs.existsSync(py)) return;
  const code = "import sys\nfrom PIL import Image\nfor f in sys.argv[1:]:\n    im = Image.open(f)\n    im.load()\n" +
    "    im.save(f, optimize=True)\n";
  try {
    execFileSync(py, ["-I", "-c", code, ...files]);
  } catch (e) {
    console.log(`  (PNGs kept as taken: ${String(e.message).split("\n")[0]})`);
  }
}

async function space(page) {
  const res = await page.request.post(`${URL}api/code/project/list`, { data: { lang: "fr", projects: [] } });
  return (await res.json()).usage || {};
}

// the exchange as a person sees it: their request at the top, then as much of the answer as fits, the chip row
// above the composer (a phone scrolls down to it: the card and the chip matter more than the request)
async function frame(page) {
  await page.evaluate(() => {
    [...document.querySelectorAll(".turn-user")].pop()?.scrollIntoView({ block: "start" });
    const chips = [...document.querySelectorAll(".turn-bird")].pop()?.querySelector(".chips-row");
    const composer = document.getElementById("composer");
    let box = chips?.parentElement;
    while (box && !(box.scrollHeight > box.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(box).overflowY)))
      box = box.parentElement;
    if (!chips || !composer || !box) return;
    const over = chips.getBoundingClientRect().bottom - (composer.getBoundingClientRect().top - 16);
    if (over > 0) box.scrollTop += over;
  });
}

async function run(browser, { lang, size, theme, manager, free, reload, shots = true }) {
  const tag = `${lang}-${size}-${theme}`;
  const w = WORDS[lang];
  console.log(`# ${tag}`);
  const ctx = await browser.newContext({ locale: lang === "en" ? "en-GB" : "fr-FR", colorScheme: theme, ...SIZES[size] });
  await ctx.addInitScript((l) => {
    try {
      const p = JSON.parse(localStorage.getItem("bird.prefs") || "{}");
      localStorage.setItem("bird.prefs", JSON.stringify({ ...p, lang: l, welcomed: true }));
    } catch {}
  }, lang);
  const page = await ctx.newPage();
  const errors = [];
  const outside = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && errors.push(`console: ${m.text()}`));
  page.on("request", (r) => {
    const u = new globalThis.URL(r.url());
    if (!["127.0.0.1", "localhost"].includes(u.hostname) && !u.protocol.startsWith("data")) outside.push(r.url());
  });
  // the page learns that accounts are on and that Ada is signed in; the server already takes her as the caller
  await page.route("**/api/health", async (r) => {
    const res = await r.fetch();
    const json = await res.json();
    r.fulfill({ response: res, json: { ...json, accounts: true, auth: { ...json.auth, email: true } } });
  });
  let late = 0; // ms: /api/auth/me answering late, as on a slow network after a reload
  await page.route("**/api/auth/me", async (r) => {
    if (late) await new Promise((ok) => setTimeout(ok, late));
    await r.fulfill({ json: { enabled: true, account: ADA, offer: {} } }).catch(() => {});
  });
  const shot = async (name, keep = shots) => {
    const { width, height } = page.viewportSize();
    await page.mouse.move(width - 2, Math.round(height / 2)); // no hover left on a control by the last click
    await page.waitForTimeout(300);
    if (keep) {
      const file = path.join(SHOTS, `space-${name}-${tag}.png`);
      await page.screenshot({ path: file });
      kept.push(file);
    }
    const wide = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
    check(!wide, `${name}: no horizontal scroll`);
  };

  await page.goto(URL, { waitUntil: "networkidle" });
  await page.keyboard.press("Escape").catch(() => {});
  const before = await space(page);
  check(before.count === 12 && before.max_count === 12, `the space is full before asking (${before.count} / ${before.max_count})`);
  await page.fill("#composer-input", ASK[lang]);
  await page.locator("#btn-send").click();
  const card = page.locator(".mod-projectspace");
  await card.waitFor({ state: "visible", timeout: 30000 });
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 30000 });
  const turn = page.locator(".turn-bird").last();
  check(w.answer.test(plain(await turn.innerText())), "the answer says the space is full, with the numbers");
  check((await card.getAttribute("aria-label")) === (lang === "en" ? "Project space full" : "Espace de projets plein"),
    "the card is a named region");
  check((await card.locator(".ps-meter").count()) === 2, "two meters");
  check(plain(await card.locator('[data-kind="projects"] .ps-value').innerText()) === "12 / 12", "projects 12 / 12");
  check(/^8[,.]3 (Mo|MB) \/ 200 (Mo|MB)$/.test(plain(await card.locator('[data-kind="bytes"] .ps-value').innerText())),
    "storage in the page's units");
  check(await card.locator('[data-kind="projects"]').evaluate((el) => el.classList.contains("is-full")), "the projects meter is full");
  const said = plain((await card.locator(".sr-only").allTextContents()).join(" | "));
  check(/12 (sur|of) 12/.test(said), `the meters said in words (${said})`);
  check((await card.locator('[aria-hidden="true"]').count()) >= 4, "the drawn rows and bars are hidden from screen readers");
  const btn = card.locator('[data-act="ps-manage"]');
  check(await btn.isVisible(), "« Gérer mes dépôts Bird » offered to the signed-in account");
  check(plain(await btn.innerText()) === w.manage, "the button's words");
  const chip = turn.locator(".mchip", { hasText: w.chip });
  await chip.waitFor({ state: "visible", timeout: 8000 }).catch(() => {});
  check(await chip.isVisible(), `the « ${w.chip} » chip`);
  check((await chip.getAttribute("title")) === ASK[lang], "the chip sends the person's own request again");
  check((await turn.locator(".mchip").count()) === 1, "one chip, no model-made next steps");
  check(!(await page.locator("#canvas").isVisible().catch(() => false)), "no canvas opened");
  const after = await space(page);
  check(after.count === 12, "no project created");
  await frame(page);
  await shot("card");

  if (reload) {
    // a reload draws the conversation before the account answers (2 s late for the rest of this run): the button is
    // there at once (projectspace.js reads the account at the click) and the manager below opens once it is known
    late = 2000;
    await page.reload({ waitUntil: "domcontentloaded" });
    await card.waitFor({ state: "visible", timeout: 10000 });
    check((await btn.count()) === 1 && (await card.locator(".ps-elsewhere").count()) === 0,
      "after a reload, before the account answers: the button");
  }

  if (manager) {
    await btn.focus();
    await page.keyboard.press("Enter");
    if (reload) check((await btn.getAttribute("aria-busy")) === "true", "the click waits for the account (aria-busy)");
    const dlg = page.locator("dialog#repo-manager");
    await dlg.waitFor({ state: "visible", timeout: 8000 });
    await dlg.locator(".rm-card").first().waitFor({ state: "visible", timeout: 8000 });
    check((await dlg.locator(".rm-card").count()) === 12, "the manager lists the account's 12 projects");
    check(/12 \/ 12/.test(plain(await dlg.locator(".rm-progress").innerText())), "with the same count");
    await shot("manager", shots && manager === "shot");
    if (free) {
      await dlg.locator(".rm-card", { hasText: free }).locator(".rm-danger").click();
      const ask = page.locator("dialog.rm-check");
      await ask.waitFor({ state: "visible", timeout: 5000 });
      await ask.locator(".btn-danger-solid").click();
      await page.waitForFunction(() => document.querySelectorAll("#repo-manager .rm-card").length === 11, null, { timeout: 8000 });
      await page.keyboard.press("Escape");
      await dlg.waitFor({ state: "detached", timeout: 5000 });
      check(plain(await card.locator(".ps-note").innerText()) === w.freed, "the card says a project was deleted");
      check(await page.evaluate(() => document.activeElement?.dataset?.act === "ps-manage"), "focus back on the button");
      check((await space(page)).count === 11, "one place free on the server");
      await frame(page);
      await shot("freed");
      // the same project again: the space is full for the next run
      const made = await page.request.post(`${URL}api/code/project/new`, {
        data: { name: free, files: [{ path: "README.md", text: `# ${free}\n` }, { path: "index.html", text: `<h1>${free}</h1>\n` }] },
      });
      check(made.ok() && (await space(page)).count === 12, "the space is full again");
    } else {
      await page.keyboard.press("Escape");
      await dlg.waitFor({ state: "detached", timeout: 5000 });
      check(await page.evaluate(() => document.activeElement?.dataset?.act === "ps-manage"), "focus back on the button");
    }
  }

  check(errors.length === 0, `no page or console error ${errors.join(" | ")}`);
  check(outside.length === 0, `no third-party request ${outside.join(" ")}`);
  await ctx.close();
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  const browser = await pw.chromium.launch();
  for (const r of RUNS) await run(browser, r);
  await browser.close();
  shrink(kept);
  console.log(failures.length ? `\n${failures.length} FAILED` : "\nall checks passed");
  process.exit(failures.length ? 1 : 0);
})();
