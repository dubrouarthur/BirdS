// Code projects in the canvas (docs/CODE_PROJECTS.md) on the demo server: the project a page Bird made becomes by
// itself (no click: the « branche · sha » chip in the tab bar), its files as a tree, a change asked in the chat committed by itself, the history and one version's changes,
// « Restaurer », the export as .zip and reimported through « Importer un projet », and « Publier sur GitHub » up to
// the confirmation card and the links. GitHub's side is answered by the page's own routes here (the server's path
// to GitHub's MCP server is covered with a fake in tests/test_codegit_web.py): nothing reaches GitHub.
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9262 &
//   BIRD_URL=http://127.0.0.1:9262/ SHOTS=docs/screenshots/code-git-2026-12-10 node tests/e2e/canvas_code_git.spec.js [desktop|phone]
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium, devices } = require("playwright");
const fs = require("fs");
const path = require("path");
const { openReady } = require("./canvas-ui.js");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9262/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.argv[2] || "";

function check(cond, what) {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
}

async function idle(page) {
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
}

async function say(page, text) {
  if (await page.evaluate(() => !!document.querySelector(".main")?.inert))
    await page.locator('#canvas [data-k="close"]').click();
  const previous = await page.locator(".turn-bird").count();
  await page.fill("#composer-input", text);
  if (await page.evaluate(() => navigator.maxTouchPoints > 0)) await page.locator("#btn-send").tap();
  else await page.keyboard.press("Control+Enter");
  await page.locator(".turn-bird").nth(previous).waitFor({ state: "attached" });
  await idle(page);
  if (await page.evaluate(() => matchMedia("(max-width: 1000px)").matches)) await openReady(page);
}

const commits = (page) => page.locator("#canvas .cg-commit").count();

// GitHub, as Bird's server would answer once connected (the token stays on the server: only a sealed value here)
async function fakeGithub(page, signed) {
  const json = (route, body, status = 200) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
  const asked = [];
  const access = { sealed: signed ? "account" : "bsk1.FAKEsealedvalueforthetest", oauth: false, linked: false, outage: false, expired: false, asked };
  // The actual OAuth callback notifies the original window from another same-origin tab.
  await page.context().route("**/api/code/github/oauth/start*", (r) => r.fulfill({ contentType: "text/html", body: "<title>GitHub mock</title>" }));
  await page.route("**/api/code/github/config", (r) => access.outage
    ? json(r, {}, 503)
    : json(r, { oauth: access.oauth, account: signed && access.linked, signed }));
  await page.route("**/api/code/github/connect", (r) => {
    const body = r.request().postDataJSON();
    asked.push(["connect", body]);
    return json(r, { sealed: body.sealed, login: "octo-test" });
  });
  await page.route("**/api/code/github/repos", (r) => {
    asked.push(["repos", r.request().postDataJSON()]);
    return json(r, { repos: [{ full_name: "octo-test/boulangerie", private: true, default_branch: "main" }] });
  });
  await page.route("**/api/code/github/prepare", async (r) => {
    const body = JSON.parse(r.request().postData() || "{}");
    asked.push(["prepare", body]);
    if (access.expired) return json(r, { detail: { code: "github_lost" } }, 401);
    json(r, {
      confirm: "signed.card",
      full_name: `octo-test/${body.repo}`,
      target: { mode: body.mode, repo: body.repo, private: body.private, branch: "main", base: "main", pr: false },
      message: "Ajoute la page de la boulangerie",
      count: 4,
      bytes: 5120,
      files: ["index.html", "style.css", "script.js", ".env"],
      last_changes: [{ path: "style.css", status: "modified", plus: 2, minus: 1 }],
      report: { secrets: [{ path: ".env", why: "name" }], executables: [], binary: [], large: [] },
      ack: ["secrets"],
    });
  });
  await page.route("**/api/code/github/publish", (r) => {
    asked.push(["publish", JSON.parse(r.request().postData() || "{}")]);
    json(r, { full_name: "octo-test/boulangerie", branch: "main", url: "https://github.com/octo-test/boulangerie", pr: null, skipped_binary: [] });
  });
  return access;
}

async function run(name, options, { scheme = "light" } = {}) {
  console.log(`${name} ${scheme}`);
  const browser = await chromium.launch();
  const en = scheme === "dark";
  const ctx = await browser.newContext({ ...options, locale: en ? "en-US" : "fr-FR", colorScheme: scheme, acceptDownloads: true });
  const page = await ctx.newPage();
  await page.addInitScript((lang) => {
    if (window.top === window) localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true }));
  }, en ? "en" : "fr");
  const errors = [];
  const external = [];
  page.on("pageerror", (e) => /\b(?:script\.js|index\.html@\d+):\d+/.test(e.stack || "") || errors.push(String(e)));
  page.on("console", (m) => {
    if (m.type() !== "error") return;
    const s = m.text();
    if (/\/api\/code\/github\/(config|prepare)$/.test(m.location().url) && /Failed to load resource.*(401|503)/.test(s)) return;
    if (/Content Security Policy|Refused to|Blocked|sandboxed|frame refused|ERR_BLOCKED|Not allowed/i.test(s)) return;
    errors.push(s);
  });
  page.on("request", (r) => {
    if (!r.url().startsWith(URL) && !/^(blob|data|about):/.test(r.url()) && r.frame() === page.mainFrame())
      external.push(r.url());
  });
  const tag = `${name}-${scheme}`;
  const shot = async (what) => {
    await page.waitForTimeout(260); // a dialog's opening animation done
    await page.screenshot({ path: path.join(SHOTS, `${what}-${tag}.png`) });
  };
  const access = await fakeGithub(page, scheme === "light");
  const { asked } = access;

  await page.goto(URL);
  await page.locator("#starters .starter").first().waitFor();

  await say(page, "Crée une landing page pour une boulangerie");
  await page.waitForSelector("#canvas:not([hidden]) [data-k='tab-project']", { timeout: 20000 });

  // 1. the project, made by itself (canvas-autogit.js): the chip says its branch and first commit, no click asked
  // On compact screens the preview toolbar gives priority to the device controls.
  if (page.viewportSize().width <= 400) {
    await page.locator('#canvas [data-k="tab-code"]').tap();
  }
  await page.waitForSelector('#canvas [data-k="git-chip"]', { timeout: 15000 });
  const chip = await page.locator('#canvas [data-k="git-chip"]').textContent();
  check(/^[0-9a-f]{7}$/.test(chip.trim()), `the project was made by itself: « ${chip.trim()} »`);
  const label = await page.locator('#canvas [data-k="git-chip"]').getAttribute("aria-label");
  check(label.includes(en ? "branch main" : "branche main"), `its label says the branch and the last commit: « ${label} »`);
  await shot("project-auto-chip");

  // 2. the repository: the page's three files, its first version (the chip opens the « Projet » tab)
  await page.locator('#canvas [data-k="git-chip"]').click();
  await page.waitForSelector("#canvas .cg-seg", { timeout: 10000 });
  const names = await page.locator("#canvas .cg-file-name").allTextContents();
  check(names.length === 3 && names.includes("index.html"), `the tree lists the files: ${names.join(", ")}`);
  await page.locator('#canvas [data-k="git-history"]').click();
  check((await commits(page)) === 1, "one version in the history");
  await shot("project-files");

  // 3. a change asked in the chat: committed by itself, its message written for it
  await say(page, "mets le bouton en vert");
  await page.locator('#canvas [data-k="tab-project"]').click();
  await page.locator('#canvas [data-k="git-history"]').click();
  await page.waitForFunction(() => document.querySelectorAll("#canvas .cg-commit").length === 2, null, { timeout: 15000 });
  const subject = await page.locator("#canvas .cg-commit-subject").first().textContent();
  check(subject.length > 3 && subject.length <= 72 && !/```|https?:/.test(subject), `the new version is a commit: « ${subject} »`);
  await shot("project-history");

  // 4. one version's changes, then « Restaurer » the first
  await page.locator("#canvas .cg-commit-btn").first().click();
  await page.waitForSelector("#canvas .cg-diff-file", { timeout: 10000 });
  check((await page.locator("#canvas .cg-add, #canvas .cg-del").count()) > 0, "the diff shows the lines added and removed");
  check((await page.locator('#canvas [data-k="git-restore"]').count()) === 0, "the current version offers no « Restaurer »");
  await shot("project-diff");
  await page.locator('#canvas [data-k="git-back"]').click();
  await page.locator("#canvas .cg-commit-btn").nth(1).click();
  await page.locator('#canvas [data-k="git-restore"]').click();
  await page.waitForFunction(() => document.querySelectorAll("#canvas .cg-commit").length === 3, null, { timeout: 10000 });
  check((en ? /Restore/ : /Restaure/).test(await page.locator("#canvas .cg-commit-subject").first().textContent()), "« Restaurer » is a new version");

  // 5. export as .zip, imported back as a new project
  await page.locator('#canvas [data-k="git-more"]').click();
  const [dl] = await Promise.all([page.waitForEvent("download"), page.locator('#canvas [data-k="git-zip"]').click()]);
  const zipPath = path.join(SHOTS, `boulangerie-${tag}.zip`);
  await dl.saveAs(zipPath);
  check(fs.statSync(zipPath).size > 200 && dl.suggestedFilename().endsWith(".zip"), `the .zip downloads (${dl.suggestedFilename()})`);
  await page.locator('#canvas [data-k="git-more"]').click();
  await page.locator('#canvas [data-k="git-import-2"]').click();
  await page.waitForSelector(".cg-dialog[open]");
  await shot("import-dialog");
  await page.setInputFiles('.cg-dialog [data-k="imp-file"]', zipPath);
  await page.locator('.cg-dialog [data-k="imp-go"]').click();
  await page.waitForSelector(".cg-dialog", { state: "detached", timeout: 15000 });
  await page.waitForFunction(() => document.querySelectorAll("#canvas .cg-file-name").length > 0, null, { timeout: 10000 }).catch(() => {});
  await shot("project-imported");
  const imported = await page.locator("#canvas .cg-file-name").allTextContents();
  check(imported.length === 3, `the imported project opens on its files: ${imported.join(", ")}`);
  fs.unlinkSync(zipPath);

  // 6. « Publier sur GitHub »: connect, the target, the card (a secret file to acknowledge), the links
  await page.locator('#canvas [data-k="git-publish"]').click();
  const gh = (id) => page.locator(`.cg-dialog [data-k="gh-${id}"]`);
  const message = page.locator(".cg-dialog .cg-note");
  await gh("retry").waitFor();
  check((await message.innerText()).includes(en ? "unavailable" : "indisponible") && !(await gh("oauth").count()), "OAuth unavailable: retry without asking for a token");
  access.outage = true;
  await gh("retry").click();
  await message.filter({ hasText: en ? "reach GitHub" : "Impossible de joindre" }).waitFor();
  check(!(await page.locator('.cg-dialog input[type="password"]').count()), "a server failure never asks for credentials");
  access.outage = false;
  access.oauth = true;
  await gh("retry").click();
  await gh("oauth").waitFor();
  check((await gh("oauth").innerText()) === (en ? "Sign in with GitHub" : "Se connecter avec GitHub"), "direct GitHub sign-in");
  await shot("publish-connect");
  const authorize = async () => {
    const [tab] = await Promise.all([ctx.waitForEvent("page"), gh("oauth").click()]);
    await tab.waitForURL("**/api/code/github/oauth/start*");
    check(await tab.evaluate(() => !window.opener), "authorization opens without access to the project window");
    access.linked = true;
    access.expired = false;
    // Load the real callback module with the same response metadata as the local server.
    await tab.evaluate((sealed) => {
      const meta = document.createElement("meta");
      meta.name = "bird-github";
      meta.content = sealed;
      meta.dataset.connector = "c-ca602dd499edea08";
      document.head.append(meta, Object.assign(document.createElement("script"), { type: "module", src: "/static/github-done.js" }));
    }, access.sealed);
    await gh("name").waitFor();
    check(!asked.some(([operation]) => operation === "publish"), "authorization never publishes");
  };
  await authorize();
  await gh("mode-existing").check();
  await gh("repo").locator('option[value="octo-test/boulangerie"]').waitFor({ state: "attached" });
  access.expired = true;
  await gh("check").click();
  await gh("oauth").waitFor();
  check((await message.innerText()).includes(en ? "expired" : "expiré"), "a lost connection can be authorized again without unlinking");
  await shot("publish-expired");
  await authorize();
  check(asked.filter(([operation]) => operation === "prepare").length === 1, "reconnection waits for a new review");
  await gh("check").click();
  await page.waitForSelector(".cg-dialog .cg-card");
  check(await page.locator('.cg-dialog [data-k="gh-publish"]').isDisabled(), "a secret file: « Publier » waits for the tick");
  await shot("publish-card");
  await page.locator('.cg-dialog [data-k="gh-ack-secrets"]').check();
  check(!asked.some(([operation]) => operation === "publish"), "the acknowledgement alone does not publish");
  await page.locator('.cg-dialog [data-k="gh-publish"]').click();
  await page.waitForSelector('.cg-dialog [data-k="gh-open"]');
  const pub = asked.find((x) => x[0] === "publish")?.[1] || {};
  check(pub.confirm === "signed.card" && pub.ack?.includes("secrets"), "the publish carries the signed card and the acknowledgement");
  check(asked.filter(([operation]) => operation === "publish").length === 1, "only the explicit publish click sends the request");
  check(asked.every(([, body]) => body.sealed === access.sealed && !("token" in body)), "the same account or guest reference is used for all GitHub requests");
  check(await page.evaluate(() => !localStorage.getItem("bird.github") && !JSON.stringify(localStorage).includes("octo-test")), "no account identity saved by the dialog");
  await shot("publish-done");
  await page.keyboard.press("Escape");

  check(errors.length === 0, `no page error: ${errors.join(" / ")}`);
  check(external.length === 0, `no third-party request: ${external.join(" ")}`);
  await browser.close();
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  if (!ONLY || ONLY === "desktop") {
    await run("desktop", { viewport: { width: 1280, height: 860 } });
    await run("desktop", { viewport: { width: 1280, height: 860 } }, { scheme: "dark" });
  }
  if (!ONLY || ONLY === "phone") {
    const phone = { ...devices["Pixel 5"], viewport: { width: 360, height: 780 } };
    await run("phone-360", phone);
    await run("phone-360", phone, { scheme: "dark" });
  }
  console.log("canvas code git e2e: all good");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
