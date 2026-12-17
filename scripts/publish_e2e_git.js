// « Publier » through the person's GitHub repository, in a real browser, against scripts/publish_demo.py (the real
// app, a FAKE Vercel and a FAKE GitHub: docs/PUBLISH.md § Par le dépôt GitHub):
//   python scripts/publish_demo.py --port 9591 --github &
//   BIRD_URL=http://127.0.0.1:9591/ [SHOTS=dir] [SIZES=1280,360] [SCHEMES=light,dark] node scripts/publish_e2e_git.js
// It walks: a project linked to ines/invites, the checklist, the card and its route « Via votre dépôt … », the steps
// (the repository first, no upload), « Mise en ligne depuis votre dépôt »; then Vercel that cannot read the
// repository (the upload comes back, the sentence that says how to link them); then a commit made outside Bird (the
// card says « Envoi direct » and why, nothing is pushed). Asserts along the way; with SHOTS, a screenshot of each.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
const URL0 = process.env.BIRD_URL || "http://127.0.0.1:9591/";
const OUT = process.env.SHOTS || "";
const SIZES = (process.env.SIZES || "1280").split(",").map(Number);
const SCHEMES = (process.env.SCHEMES || "light").split(",");
const LANG = process.env.BIRD_LANG || "fr";
if (OUT) fs.mkdirSync(OUT, { recursive: true });
const failures = [];
const check = (ok, what) => { if (!ok) { failures.push(what); console.log("FAIL", what); } };

async function shot(p, name, w, scheme) {
  if (!OUT) return;
  await p.waitForTimeout(250);
  await p.screenshot({ path: path.join(OUT, `${name}-${w}-${scheme === "dark" ? "sombre" : "clair"}.png`) });
}

async function walk(browser, w, scheme) {
  const phone = w < 600;
  const ctx = await browser.newContext({ viewport: { width: w, height: phone ? 760 : 860 }, colorScheme: scheme, isMobile: phone, hasTouch: phone, deviceScaleFactor: 2, locale: LANG === "en" ? "en-US" : "fr-FR" });
  await ctx.route((u) => u.origin !== new URL(URL0).origin, (r) => r.abort());
  const third = [];
  ctx.on("request", (r) => { const u = new URL(r.url()); if (u.origin !== new URL(URL0).origin) third.push(r.url()); });
  const p = await ctx.newPage();
  const errs = [];
  p.on("pageerror", (e) => errs.push(String(e)));
  await p.addInitScript((lang) => {
    try {
      if (!sessionStorage.getItem("seen")) { localStorage.clear(); localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true })); }
      sessionStorage.setItem("seen", "1");
    } catch {}
  }, LANG);
  const get = (url) => p.evaluate(async (u) => (await fetch(u)).json(), url);
  await p.goto(URL0);
  await p.waitForTimeout(900);
  await get("/__fake/reset");
  const seed = await get("/__fake/seed");
  await get(`/__fake/link?project=${seed.project}`);
  await get(`/__fake/commit?project=${seed.project}`); // one version made in Bird since the repository was copied
  const reopen = () => p.evaluate(async (project) => {
    const base = [...document.querySelectorAll("script[type=module]")].map((s) => s.src).find((s) => s.includes("/static/")).replace(/[^/]+$/, "");
    const st = await (await fetch("/api/code/project/state", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ project }) })).json();
    const lazy = await import(base + "lazy.js");
    await lazy.load();
    // the canvas records a project's new head when a version is made (canvas-git.js): the same here
    const { state } = await import(base + "core.js");
    for (const a of Object.values(state.conv?.canvas?.list || {})) if (a.project?.id === project) a.project.head = st.head;
    await lazy.mods.canvas.openRepo(st, () => true);
  }, seed.project);
  await reopen();
  await p.waitForSelector(".cv-tabs");
  await p.locator("#cv-tab-preview").click().catch(() => {});
  const chip = p.locator('[data-k="publish"]');
  await chip.waitFor({ timeout: 8000 });

  // --- the checklist: Vercel to connect, GitHub already connected, the linked repository named
  await chip.click();
  await p.locator('[data-k="pub-vercel"]').waitFor();
  const [tab] = await Promise.all([ctx.waitForEvent("page"), p.locator('[data-k="pub-vercel"]').click()]);
  await tab.waitForURL(/__fake\/vercel\/install/);
  await tab.locator("#allow").click();
  await tab.waitForSelector(".pd.is-ok, .pd.is-failed");
  await tab.close();
  await p.locator('.pb-line.is-done[data-line="vercel"]').waitFor({ timeout: 8000 });
  const line3 = p.locator('.pb-line[data-line="github"]');
  check((await line3.innerText()).includes("ines/invites"), "line 3 names the linked repository");
  check(await p.locator('[data-k="pub-github-keep"]').isChecked(), "saving each version there is ticked");
  await shot(p, "g1-lignes", w, scheme);

  // --- the card: the route through the repository
  await p.locator('[data-k="pub-continue"]').click();
  await p.locator(".pb-card").waitFor();
  const route = p.locator('[data-k="pub-route"]');
  check((await route.getAttribute("data-route")) === "git", "the card's route is the repository");
  check(await p.locator('[data-k="pub-route-keep"]').isChecked(), "the card offers « Enregistrer cette version dans … », ticked");
  check(/Via votre dépôt ines\/invites, branche main|Through your repository ines\/invites, branch main/.test(await route.innerText()), "« Via votre dépôt ines/invites, branche main »");
  check((await p.locator(".pb-card").innerText()).includes("invites-de-la-fete.vercel.app"), "the address is still on the card");
  await shot(p, "g2-carte-depot", w, scheme);
  await p.locator(".pb-card").evaluate((el) => el.querySelector('[data-k="pub-route"]').scrollIntoView({ block: "center" }));
  await shot(p, "g2-carte-depot-trajet", w, scheme);

  // --- the publication: the repository first, no upload, Vercel deploys the pushed commit
  await p.locator('[data-k="pub-go"]').click();
  await p.locator(".pb-steps").waitFor();
  await p.locator('.pb-steps li.is-run[data-step="deploy"]').waitFor({ timeout: 15000 });
  check((await p.locator('.pb-steps li[data-step="upload"]').count()) === 0, "no upload step on the repository route");
  check((await p.locator('.pb-steps li.is-ok[data-step="github"]').count()) === 1, "the repository step is done first");
  await shot(p, "g3-en-cours", w, scheme);
  await p.locator('[data-k="pub-open"]').waitFor({ timeout: 30000 });
  check((await p.locator(".pb-steps li.is-ok").count()) === 4, "four steps done");
  check(/depuis votre dépôt ines\/invites|from your repository ines\/invites/.test(await p.locator('[data-k="pub-done-code"]').innerText()), "« Mise en ligne depuis votre dépôt »");
  let st = await get("/__fake/github");
  check(st.pushes === 1 && st.uploads === 0 && st.git_deploys.length === 1 && st.git_deploys[0].sha === st.tip, "one push, no upload, the pushed commit deployed");
  await shot(p, "g3-en-ligne-depot", w, scheme);
  await p.locator('[data-k="pub-close"]').click();
  await p.locator('[data-k="publish"].is-live').waitFor({ timeout: 8000 });

  // --- straight to the card (the chip of a new version): the box is there too; unticked, nothing goes to the repository
  await get(`/__fake/commit?project=${seed.project}&text=${encodeURIComponent("<p>Fromages</p>")}`);
  await reopen();
  await p.locator('[data-k="publish"].is-behind').click();
  await p.locator('[data-k="pub-route-keep"]').waitFor({ timeout: 8000 });
  check(await p.locator('[data-k="pub-route-keep"]').isChecked(), "straight to the card: the box is ticked");
  await p.locator('[data-k="pub-route-keep"]').uncheck();
  await p.locator('[data-k="pub-route"][data-route="direct"]').waitFor({ timeout: 8000 });
  check(!(await p.locator('[data-k="pub-route-keep"]').isChecked()), "unticked: a new card, a direct upload, the box still there to tick again");
  check(await p.evaluate(() => document.activeElement?.dataset.k === "pub-route-keep"), "the focus stays on the box on the new card");
  await p.locator(".pb-card").evaluate((el) => el.querySelector('[data-k="pub-route"]').scrollIntoView({ block: "center" }));
  await shot(p, "g3b-carte-decochee", w, scheme);
  await p.locator('[data-k="pub-go"]').click();
  await p.locator('[data-k="pub-open"]').waitFor({ timeout: 30000 });
  st = await get("/__fake/github");
  check(st.pushes === 1 && st.uploads > 0, "unticked on the card: nothing pushed, the files uploaded");
  await p.locator('[data-k="pub-close"]').click();
  // the next dialog keeps that choice; ticked again, the version goes through the repository
  await get(`/__fake/commit?project=${seed.project}&text=${encodeURIComponent("<p>Pain</p>")}`);
  await reopen();
  await p.locator('[data-k="publish"].is-behind').click();
  await p.locator('[data-k="pub-route-keep"]').waitFor({ timeout: 8000 });
  check(!(await p.locator('[data-k="pub-route-keep"]').isChecked()), "the person's choice is remembered for this project");
  check((await p.locator('[data-k="pub-route"]').getAttribute("data-route")) === "direct", "remembered: a direct upload");
  await p.locator('[data-k="pub-route-keep"]').check();
  await p.locator('[data-k="pub-route"][data-route="git"]').waitFor({ timeout: 8000 });
  await p.locator('[data-k="pub-go"]').click();
  await p.locator('[data-k="pub-open"]').waitFor({ timeout: 30000 });
  st = await get("/__fake/github");
  check(st.pushes === 2 && st.git_deploys.length === 2, "ticked again: pushed and put online from the repository");
  await p.locator('[data-k="pub-close"]').click();
  await p.locator('[data-k="publish"].is-live').waitFor({ timeout: 8000 });

  // --- Vercel cannot read the repository: still pushed, the files are uploaded, the sentence says how to link
  await get(`/__fake/commit?project=${seed.project}&text=${encodeURIComponent("<p>Dessert</p>")}`);
  await get("/__fake/github?vercel=0");
  await reopen();
  await p.locator('[data-k="publish"].is-behind').waitFor({ timeout: 8000 });
  await p.locator('[data-k="publish"].is-behind').click();
  await p.locator(".pb-card").waitFor({ timeout: 8000 });
  await p.locator('[data-k="pub-go"]').click();
  await p.locator('[data-k="pub-open"]').waitFor({ timeout: 30000 });
  const note = p.locator('[data-k="pub-note"]');
  check((await note.count()) === 1 && /application GitHub de Vercel|Vercel's GitHub app/.test(await note.innerText()), "the fallback says how to link Vercel and the repository");
  check((await p.locator('.pb-steps li.is-ok[data-step="upload"]').count()) === 1, "the upload step came back");
  st = await get("/__fake/github");
  check(st.pushes === 3 && st.uploads > 0, "still pushed to the repository, then the files uploaded");
  await shot(p, "g4-repli-envoi-direct", w, scheme);
  await p.locator('[data-k="pub-close"]').click();

  // --- a commit made outside Bird: the card says « Envoi direct » and why; nothing is pushed
  await get(`/__fake/commit?project=${seed.project}&text=${encodeURIComponent("<p>Musique</p>")}`);
  const outside = await get("/__fake/github?outside=1&vercel=1");
  await reopen();
  await p.locator('[data-k="publish"].is-behind').waitFor({ timeout: 8000 });
  await p.locator('[data-k="publish"].is-behind').click();
  await p.locator(".pb-card").waitFor({ timeout: 8000 });
  check((await p.locator('[data-k="pub-route"]').getAttribute("data-route")) === "direct", "a diverged repository: direct upload on the card");
  check(/ne connaît pas|does not know/.test(await p.locator(".pb-card").innerText()), "the card says why");
  await p.locator(".pb-card").evaluate((el) => el.querySelector('[data-k="pub-route"]').scrollIntoView({ block: "center" }));
  await shot(p, "g5-carte-envoi-direct", w, scheme);
  await p.locator('[data-k="pub-go"]').click();
  await p.locator('[data-k="pub-open"]').waitFor({ timeout: 30000 });
  st = await get("/__fake/github");
  check(st.pushes === 3 && st.tip === outside.tip, "nothing was pushed over the commit made outside Bird");
  await shot(p, "g5-en-ligne-direct", w, scheme);
  await p.locator('[data-k="pub-close"]').click();
  check(errs.length === 0, "no page error: " + errs.join(" | "));
  check(third.length === 0, "the page contacted no third party: " + third.join(" "));
  await ctx.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const scheme of SCHEMES) for (const w of SIZES) await walk(browser, w, scheme);
  } finally {
    await browser.close();
  }
  if (failures.length) { console.log(failures.length + " failure(s)"); process.exit(1); }
  console.log("ok");
})().catch((e) => { console.error(e); process.exit(1); });
