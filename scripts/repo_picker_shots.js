// « Connecter un dépôt » in the real page (repo-picker.js): the git button on the empty chat, its menu before
// GitHub is connected, the person's GitHub repositories, the branch picker, the button with the repository's name,
// then the conversation's repository after its first message (read only until « Changer de dépôt »). Light / dark,
// 360 px and desktop, FR and EN; no third-party request, no horizontal scroll, no page error.
//
//   BIRD_CODE_DIR=/tmp/code .venv/bin/python scripts/serve.py --demo --port 9617 &
//   BIRD_URL=http://127.0.0.1:9617/ SHOTS=docs/screenshots/repo-picker node scripts/repo_picker_shots.js
//
// GitHub itself is never called: the page's three GitHub calls (/api/code/github/repos, /branches, /attach) are
// answered here with fixed data; « Nouveau projet » and the project behind the attached copy are the server's own.
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const pw = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9617/";
const SHOTS = process.env.SHOTS || path.join(process.cwd(), "repo-picker-shots");
const failures = [];
const check = (cond, what) => {
  console.log(`  ${cond ? "ok  " : "FAIL"}  ${what}`);
  if (!cond) failures.push(what);
};

const REPOS = [
  { full_name: "ada/site-vitrine", private: false, default_branch: "main", description: "Le site de l'atelier (HTML, CSS)" },
  { full_name: "ada/api-meteo", private: true, default_branch: "develop", description: "API Python des relevés" },
  { full_name: "ada/notes", private: false, default_branch: "main", description: "" },
];

async function run(browser, size, theme, lang) {
  const tag = `${lang}-${size[0]}-${theme}`;
  console.log(`# ${tag}`);
  const ctx = await browser.newContext({ locale: lang === "en" ? "en-GB" : "fr-FR", colorScheme: theme, ...size[1] });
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
  page.on("request", (r) => {
    const u = new globalThis.URL(r.url());
    if (!["127.0.0.1", "localhost"].includes(u.hostname) && !u.protocol.startsWith("data")) outside.push(r.url());
  });
  // the project the attached GitHub copy stands for: a real one on this server (its tools and note are real)
  let attached = null;
  await page.route("**/api/code/github/repos", (r) => r.fulfill({ json: { login: "ada", repos: REPOS, source: "GitHub" } }));
  await page.route("**/api/code/github/branches", (r) =>
    r.fulfill({ json: { repo: "ada/site-vitrine", branches: ["main", "refonte-2027", "fix/menu-mobile"], source: "GitHub" } }),
  );
  await page.route("**/api/code/github/attach", async (r) => {
    const body = JSON.parse(r.request().postData() || "{}");
    const made = await page.request.post(`${URL}api/code/project/new`, {
      data: { name: "site-vitrine", files: [{ path: "README.md", text: "# Site vitrine\n" }, { path: "index.html", text: "<h1>Atelier</h1>\n" }] },
    });
    attached = await made.json();
    r.fulfill({ json: { ...attached, branch: body.branch, source: { kind: "github", full_name: body.repo } } });
  });
  const shot = async (name) => {
    await page.waitForTimeout(250);
    const file = path.join(SHOTS, `repo-${name}-${tag}.png`);
    await page.screenshot({ path: file });
    const wide = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
    check(!wide, `${name}: no horizontal scroll`);
  };

  await page.goto(URL, { waitUntil: "networkidle" });
  await page.keyboard.press("Escape").catch(() => {});
  const btn = page.locator("#rp-button");
  await btn.waitFor({ state: "visible", timeout: 5000 });
  check(await btn.isVisible(), "the git button is visible on the empty chat");
  check(/dépôt|repository/i.test((await btn.getAttribute("aria-label")) || ""), "the button has a label");
  await shot("1-empty");

  // the menu, GitHub not connected yet
  await btn.click();
  await page.locator("#rp-menu").waitFor({ state: "visible" });
  check(await page.locator('[data-act="rp-gh-connect"]').isVisible(), "« Connecter GitHub » offered");
  check(await page.locator('[data-repo=""][aria-checked="true"]').count() === 1, "« Aucun dépôt » checked");
  await shot("2-menu");

  // « Nouveau projet »: a real project on this server, attached at once
  await page.locator('[data-act="rp-new"]').click();
  await page.waitForFunction(() => document.querySelector("#rp-button")?.classList.contains("is-on"), null, { timeout: 5000 });
  check(/Nouveau projet 1|New project 1/.test(await btn.innerText()), "the new project's name on the button");
  await shot("3-new-project");

  // GitHub connected (the sealed value the code canvas keeps): the person's repositories
  await page.evaluate(() => localStorage.setItem("bird.github", JSON.stringify({ sealed: "s".repeat(60), login: "ada" })));
  await btn.click();
  await page.locator('[data-gh="ada/site-vitrine"]').waitFor({ state: "visible", timeout: 5000 });
  check(await page.locator("[data-gh]").count() === 3, "three GitHub repositories listed");
  await shot("4-github");
  await page.fill('[data-k="rp-search"]', "python");
  await page.waitForTimeout(400);
  check(await page.locator("[data-gh]").count() === 1, "the search narrows the list");
  await page.fill('[data-k="rp-search"]', "");
  await page.waitForTimeout(400);

  // the branch picker, the default branch preselected
  await page.locator('[data-gh="ada/site-vitrine"]').click();
  await page.locator("#rp-branch option").nth(2).waitFor({ state: "attached", timeout: 5000 });
  check((await page.locator("#rp-branch").inputValue()) === "main", "the default branch preselected");
  await page.selectOption("#rp-branch", "refonte-2027");
  await shot("5-branch");
  await page.locator('[data-act="rp-attach"]').click();
  await page.waitForFunction(() => /site-vitrine/.test(document.querySelector("#rp-button")?.textContent || ""), null, { timeout: 8000 });
  check(/refonte-2027/.test((await btn.getAttribute("aria-label")) || ""), "the branch in the button's label");
  await shot("6-attached");

  // the first message carries the repository; afterwards the menu shows it read only
  let sent = null;
  page.on("request", (r) => {
    if (r.url().endsWith("/api/chat")) sent = JSON.parse(r.postData() || "{}");
  });
  await page.fill("#composer-input", lang === "en" ? "What does this site do?" : "Que fait ce site ?");
  if (size[0] === "360") {
    // a phone: once something is typed, the icon alone stays (the message keeps its room)
    const nameShown = await page.locator(".rp-pill-name").evaluate((el) => el.getBoundingClientRect().width > 2);
    check(!nameShown, "typing on a phone: the button folds to its icon");
    await shot("6b-typing");
  }
  await page.locator("#btn-send").click();
  await page.waitForFunction(() => document.querySelectorAll(".turn-bird").length > 0, null, { timeout: 30000 });
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
  check(sent?.repo?.id === attached?.project, "the turn sent the repository's capability");
  check(Object.keys(sent?.repo || {}).join() === "id", "and nothing else of it");
  await btn.click();
  await page.locator('[data-act="rp-change"]').waitFor({ state: "visible", timeout: 5000 });
  check(await page.locator("[data-gh], [data-repo]").count() === 0, "read only after the first message");
  await shot("7-locked");
  await page.locator('[data-act="rp-change"]').click();
  check(await page.locator("[data-repo]").count() > 1, "« Changer de dépôt » opens the list");
  await page.keyboard.press("Escape");

  // a new conversation starts with the last choice
  await page.locator("#btn-new").click({ timeout: 3000 }).catch(async () => page.locator("#btn-new-top").click());
  await page.waitForTimeout(300);
  check(/site-vitrine/.test(await btn.innerText()), "a new conversation starts with the last repository");

  check(errors.length === 0, `no page error ${errors.join(" | ")}`);
  check(outside.length === 0, `no third-party request ${outside.join(" ")}`);
  await ctx.close();
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  const browser = await pw.chromium.launch();
  const sizes = [
    ["360", { viewport: { width: 360, height: 760 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true }],
    ["1280", { viewport: { width: 1280, height: 820 } }],
  ];
  for (const lang of ["fr", "en"]) for (const size of sizes) for (const theme of ["light", "dark"]) await run(browser, size, theme, lang);
  await browser.close();
  console.log(failures.length ? `\n${failures.length} FAILED` : "\nall checks passed");
  process.exit(failures.length ? 1 : 0);
})();
