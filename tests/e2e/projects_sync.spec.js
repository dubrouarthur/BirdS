// « Projets » and the synced workspace, end to end (docs/PROJECTS.md), on the real server path:
// tests/fixtures/account_server.py --workspace (the real app, Supabase and the workspace store in memory, code 123456).
//   node tests/e2e/projects_sync.spec.js          (starts and stops the server itself; port 9496, or PRJ_PORT)
//   SHOTS=/tmp/shots node tests/e2e/projects_sync.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks:
//   1. A project made signed out (its text file left in localStorage by an earlier version) is NOT sent when the
//      person signs in and turns the sync on: step 2 asks; « Garder sur cet appareil seulement » keeps it here, never
//      sent, never asked again; the file's words moved to IndexedDB; a project created now, while syncing, is sent.
//   2. Another account (360 px, dark): « Ajouter le projet » sends it, sealed, and the server hands it back.
//   3. « Effacer mes conversations synchronisées »: the projects stay here, unlinked (no owner, no revision).
// Screenshots of step 2 (look at them). No script or CSP error, no third party, no horizontal scroll.
const { chromium } = require("playwright");
const { navTo, settingsSection } = require("./nav-ui"); // the profile menu's entries (UI/UX batch B)
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const http = require("http");

const ROOT = path.resolve(__dirname, "..", "..");
const PY = process.env.PYTHON || path.join(ROOT, ".venv", "bin", "python");
const PORT = Number(process.env.PRJ_PORT || 9496);
const URL = `http://127.0.0.1:${PORT}/`;
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
fs.mkdirSync(OUT, { recursive: true });

let failures = 0;
const check = (cond, what) => {
  if (!cond) {
    failures += 1;
    console.error(`  FAILED  ${what}`);
  } else console.log(`  ok  ${what}`);
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const up = () =>
  new Promise((resolve) => {
    http.get(URL + "api/health", (res) => (res.resume(), resolve(res.statusCode === 200))).on("error", () => resolve(false));
  });

const OFFLINE = (id, name) => ({
  "bird.projects": JSON.stringify([{ id, name, emoji: "🌱", instructions: "Rapport RSE, ton sobre.", files: [{ name: "notes.txt", size: 30, encoding: "text" }], created: 1, updated: 2, dirty: true }]),
  [`bird.pfile.${id}/notes.txt`]: "Bilan carbone 2026 : 412 tCO2e.",
}); // prettier-ignore

async function device(browser, opts, seed) {
  const context = await browser.newContext({ locale: "fr-FR", ...opts });
  const page = await context.newPage();
  const seen = { errors: [], third: [], projectPuts: [] };
  page.on("console", (m) => m.type() === "error" && !/status of (4\d\d)|Failed to load resource/.test(m.text()) && seen.errors.push(m.text()));
  page.on("pageerror", (e) => seen.errors.push(String(e)));
  page.on("request", (r) => {
    if (r.method() === "PUT" && r.url().includes("/api/workspace/projects/")) seen.projectPuts.push(r.url().split("/").pop());
    if (!r.url().startsWith(URL) && !/^(data|blob):/.test(r.url())) seen.third.push(r.url());
  });
  await page.addInitScript((s) => {
    if (sessionStorage.getItem("seeded")) return;
    sessionStorage.setItem("seeded", "1");
    localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true }));
    for (const [k, v] of Object.entries(s)) localStorage.setItem(k, v);
  }, seed);
  await page.goto(URL);
  await page.waitForSelector("#composer-input");
  return { context, page, seen, mobile: !!opts.isMobile };
}

async function openSide(d) {
  if (d.mobile) {
    await d.page.click("#btn-menu");
    await sleep(350);
  }
}

async function signInAndSync(d, email) {
  await openSide(d);
  await navTo(d.page, "#nav-account");
  await d.page.waitForSelector("#account-panel[open]");
  await d.page.fill("#acct-email-panel", email);
  await d.page.click("#account-panel .acct-go");
  await d.page.waitForSelector("#acct-code-panel");
  await d.page.evaluate(() => {
    const el = document.getElementById("acct-code-panel");
    el.value = "123456";
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await d.page.waitForFunction(() => !document.getElementById("account-panel")?.open, null, { timeout: 8000 });
  await d.page.waitForSelector("#ws-consent[open]", { timeout: 8000 });
  await d.page.click('[data-act="ws-sync-yes"]');
  await sleep(300);
  if (await d.page.locator('[data-act="ws-memory-no"]').count()) await d.page.click('[data-act="ws-memory-no"]');
  await d.page.waitForSelector('[data-act="ws-adopt"]', { timeout: 8000 });
}

const projects = (page) => page.evaluate(() => JSON.parse(localStorage.getItem("bird.projects") || "[]"));
const idbWords = (page, id, name) =>
  page.evaluate(
    ([id, name]) =>
      new Promise((resolve) => {
        const req = indexedDB.open("bird-files");
        req.onsuccess = () => {
          const get = req.result.transaction("files").objectStore("files").get(`project:${id}/doc/${name}`);
          get.onsuccess = () => resolve(get.result?.value?.content || "");
          get.onerror = () => resolve("");
        };
        req.onerror = () => resolve("");
      }),
    [id, name],
  );
const serverProjects = (page) => page.evaluate(() => fetch("/api/workspace/projects").then((r) => r.json()));
const noScroll = (page) => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 0.5);

async function keepHere(browser) {
  console.log("\n[1] signed out, then signed in: « Garder sur cet appareil seulement »");
  const A = await device(browser, { viewport: { width: 1440, height: 900 }, colorScheme: "light" }, OFFLINE("pOffline01", "Rapport RSE"));
  await sleep(800);
  check(/412 tCO2e/.test(await idbWords(A.page, "pOffline01", "notes.txt")), "an earlier version's text file moved to IndexedDB");
  check(!(await A.page.evaluate(() => Object.keys(localStorage).some((k) => k.startsWith("bird.pfile.")))), "and left localStorage");
  await signInAndSync(A, "ana@example.org");
  const step2 = await A.page.locator("#ws-consent").innerText();
  check(/1 projet sur cet appareil/.test(step2) && /Ajouter le projet/.test(step2), "step 2 asks about the project made signed out");
  check(A.seen.projectPuts.length === 0, "nothing of the project is sent before the answer");
  await A.page.locator("#ws-consent .ws-card").screenshot({ path: path.join(OUT, "projects-adopt-desk-light.png") });
  await A.page.click('[data-act="ws-keep"]');
  await sleep(2500);
  check(A.seen.projectPuts.length === 0, "« Garder sur cet appareil seulement »: never sent");
  const kept = (await projects(A.page)).find((p) => p.id === "pOffline01");
  check(kept?.device === true && !kept.own, "marked as this device's own");
  check((await serverProjects(A.page)).items.length === 0, "the server has no project");
  // a project created now, while syncing: the account's, sent
  await A.page.click('.prj-side [data-act="prj-new"]');
  await A.page.fill("#prj-name", "Synchronisé");
  await A.page.click('[data-act="prj-save"]');
  await sleep(2500);
  check(A.seen.projectPuts.length === 1, `a project made while syncing is sent (${A.seen.projectPuts.join(",")})`);
  const items = (await serverProjects(A.page)).items;
  check(items.length === 1 && items[0].project?.name === "Synchronisé", "and only that one is on the server");
  // a reload: the question is not asked again
  await A.page.reload();
  await A.page.waitForSelector("#composer-input");
  await sleep(2500);
  check(!(await A.page.locator('[data-act="ws-adopt"]').count()), "never asked again after « Garder »");
  check(!A.seen.errors.length && !A.seen.third.length, `no script error, no third party (${A.seen.errors.slice(0, 2).join(" | ")})`);
  return A;
}

async function wipe(A) {
  console.log("\n[3] « Effacer mes conversations synchronisées »: the projects stay here, unlinked");
  if (A.mobile) await A.page.click("#btn-menu");
  await navTo(A.page, "#nav-settings");
  await A.page.waitForSelector('[data-act="ws-wipe"]', { state: "attached" });
  await settingsSection(A.page, '[data-act="ws-wipe"]'); // a phone: the section's own page (UI/UX batch B)
  await A.page.waitForSelector('[data-act="ws-wipe"]');
  await A.page.click('[data-act="ws-wipe"]');
  const ask = await A.page.locator("#ws-wipe-q").innerText();
  check(/projets/.test(ask), "the wipe says what happens to the projects");
  await A.page.click("#ws-wipe-go");
  await sleep(1200);
  const list = await projects(A.page);
  const synced = list.find((p) => p.name === "Synchronisé");
  check(synced && !synced.own && !synced.rev, "the synced project stays here, unlinked");
  check((await serverProjects(A.page).catch(() => ({ items: [] }))).items?.length !== 1, "the server's copy is gone");
}

async function addIt(browser) {
  console.log("\n[2] another account, 360 px dark: « Ajouter le projet »");
  const B = await device(browser, { viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true }, OFFLINE("pOffline02", "Thèse"));
  await signInAndSync(B, "bob@example.org");
  check(B.seen.projectPuts.length === 0, "nothing sent before the answer");
  check(await noScroll(B.page), "no horizontal scroll at 360 px");
  await B.page.locator("#ws-consent .ws-card").screenshot({ path: path.join(OUT, "projects-adopt-m360-dark.png") });
  await B.page.click('[data-act="ws-adopt"]');
  await sleep(2500);
  check(B.seen.projectPuts.includes("pOffline02"), "« Ajouter le projet » sends it");
  const item = (await serverProjects(B.page)).items.find((x) => x.id === "pOffline02");
  check(item?.project?.name === "Thèse" && item.project.files[0]?.content === "Bilan carbone 2026 : 412 tCO2e.", "the server hands it back with its text file");
  check(!B.seen.errors.length && !B.seen.third.length, `no script error, no third party (${B.seen.errors.slice(0, 2).join(" | ")})`);
  await B.context.close();
}

(async () => {
  let server = null;
  if (!(await up())) {
    server = spawn(PY, [path.join(ROOT, "tests", "fixtures", "account_server.py"), "--port", String(PORT), "--workspace", "--messages", "100"], { cwd: ROOT, stdio: "inherit" });
    for (let i = 0; i < 80 && !(await up()); i++) await sleep(150);
  }
  const browser = await chromium.launch({ executablePath: process.env.CHROME || undefined });
  try {
    const A = await keepHere(browser);
    await addIt(browser);
    await wipe(A);
    await A.context.close();
  } catch (e) {
    failures += 1;
    console.error(e);
  } finally {
    await browser.close();
    if (server) server.kill();
  }
  console.log(failures ? `\n${failures} check(s) failed` : "\nprojects_sync: all checks passed");
  process.exit(failures ? 1 : 0);
})();
