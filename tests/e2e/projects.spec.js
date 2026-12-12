// « Projets » in the browser, on the demo server (docs/PROJECTS.md):
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9477 &
//   BIRD_URL=http://127.0.0.1:9477/ SHOTS=/tmp/shots node tests/e2e/projects.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks:
//   - the sidebar's « Projets » section: absent on a first visit, then one labelled « Nouveau projet » action while there is
//     no project; the creation dialog (a name is required, icon and colour optional, Échap closes it);
//   - the project page: instructions (counter, cap, saved: said once, beside the button), a text file added (kept in
//     IndexedDB, never localStorage), « Pour bien démarrer » (two steps), no toast over a new page, the title focused
//     on a phone (no keyboard at once), « Nouvelle conversation dans ce projet »;
//   - a turn of a project's conversation carries the project's name, instructions and file names, and the file as
//     an attachment (fresh: false), within the attachments' limits; the top bar's chip opens the project's page;
//   - the conversation is listed under its project, not with the dates; « Déplacer vers un projet » (keyboard) and,
//     on a desktop, drag-and-drop onto a project row; everything survives a reload;
//   - deleting a project (confirmation): its conversations stay, outside any project;
//   - no third-party request, no CSP or script error, no horizontal scroll.
// Screenshots at 360 px and 1440 px, light and dark (look at them). ONLY=<config part> narrows.
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9477/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
fs.mkdirSync(OUT, { recursive: true });
const CONFIGS = [
  { name: "m360-light", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "m360-dark", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
  { name: "desk-light", viewport: { width: 1440, height: 900 }, colorScheme: "light" },
  { name: "desk-dark", viewport: { width: 1440, height: 900 }, colorScheme: "dark" },
];

async function send(page, text) {
  const before = await page.locator(".turn-user").count();
  for (let attempt = 0; attempt < 2; attempt++) {
    await page.fill("#composer-input", text);
    await page.press("#composer-input", "Control+Enter");
    await page.waitForTimeout(1000);
    if ((await page.locator(".turn-user").count()) > before) break;
  }
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
  await page.waitForTimeout(300);
}

async function noScroll(page, label, problems) {
  const [sw, cw] = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
  if (sw > cw + 1) problems.push(`${label}: horizontal scroll ${sw} > ${cw}`);
}

async function openSide(page, narrow) {
  if (narrow && (await page.locator("#btn-menu").isVisible())) {
    if ((await page.locator("#btn-menu").getAttribute("aria-expanded")) !== "true") await page.click("#btn-menu");
    await page.waitForTimeout(350);
  }
}

const stored = (page) =>
  page.evaluate(() => ({
    projects: JSON.parse(localStorage.getItem("bird.projects") || "[]"),
    convs: JSON.parse(localStorage.getItem("bird.convs") || "[]"),
  }));

(async () => {
  const browser = await chromium.launch();
  const problems = [];
  for (const cfg of CONFIGS) {
    if (ONLY && !cfg.name.includes(ONLY)) continue;
    const { name, ...opts } = cfg;
    const narrow = opts.viewport.width < 900;
    const ctx = await browser.newContext({ ...opts, locale: "fr-FR", timezoneId: "Europe/Paris" });
    const page = await ctx.newPage();
    const bodies = [];
    page.on("request", (r) => {
      const u = r.url();
      if (!u.startsWith("http://127.0.0.1") && !u.startsWith("data:") && !u.startsWith("blob:"))
        problems.push(`${name}: third-party request ${u}`);
      if (u.endsWith("/api/chat")) bodies.push(JSON.parse(r.postData() || "{}"));
    });
    page.on("console", (m) => {
      if (m.type() === "error" || /Content Security Policy|Refused/.test(m.text()))
        problems.push(`${name}: console ${m.type()}: ${m.text()}`);
    });
    page.on("pageerror", (e) => problems.push(`${name}: pageerror ${e.message}`));
    const shot = (what, el = page) => el.screenshot({ path: path.join(OUT, `projects-${what}-${name}.png`) });
    try {
      await page.goto(URL, { waitUntil: "networkidle" });
      await page.waitForTimeout(900);
      await page.keyboard.press("Escape").catch(() => {});
      await page.waitForTimeout(300);

      // ---------------------------------------------------------------- the sidebar, empty
      await openSide(page, narrow);
      if (await page.locator(".prj-side").count()) problems.push(`${name}: « Projets » on a first visit`);
      await page.keyboard.press("Escape").catch(() => {});
      await send(page, "Bonjour");
      const firstId = (await stored(page)).convs[0]?.id;
      await openSide(page, narrow);
      if ((await page.locator(".prj-side").count()) !== 1) problems.push(`${name}: no « Projets » section`);
      const create = page.locator('.prj-side [data-act="prj-new"]');
      if (await create.count() !== 1 || (await create.innerText()).trim() !== "Nouveau projet")
        problems.push(`${name}: no visible « Nouveau projet » action`);
      if (await page.locator(".prj-side-list").count()) problems.push(`${name}: an empty list is shown`);
      await shot("side-empty", page.locator("#sidebar"));

      // ---------------------------------------------------------------- create
      await page.click('.prj-side [data-act="prj-new"]');
      await page.waitForSelector(".prj-form[open]");
      await page.click('[data-act="prj-save"]');
      if (!(await page.locator("#prj-name-err").isVisible())) problems.push(`${name}: an empty name is not refused`);
      await page.fill("#prj-name", "Appel d'offres Lyon");
      await page.locator('.prj-pick-emoji label[title="📊"]').click();
      await page.locator('.prj-pick-color label[title="Bleu"]').click();
      await shot("form", page.locator(".prj-form"));
      await page.click('[data-act="prj-save"]');
      await page.waitForFunction(() => document.getElementById("view-project")?.hidden === false, null, { timeout: 5000 });
      if (!/Appel d'offres Lyon/.test(await page.locator("#prj-title").innerText())) problems.push(`${name}: the page has no title`);
      if ((await page.locator(".prj-step").count()) !== 2) problems.push(`${name}: not two « Pour bien démarrer » steps`);
      if (await page.locator('.prj-step[data-step="chat"]').count()) problems.push(`${name}: a step repeats the primary button`);
      // a phone: the page's title first (no keyboard over a page not yet seen); a desktop: the instructions
      const focusWant = narrow ? "prj-title" : "prj-instr";
      if ((await page.evaluate(() => document.activeElement?.id)) !== focusWant) problems.push(`${name}: a new project does not focus #${focusWant}`);
      if (/créé/.test(await page.locator("#toasts").innerText().catch(() => ""))) problems.push(`${name}: a toast covers the new page`);
      await page.waitForTimeout(400); // the drawer's closing (a phone) and the toast's arrival
      await shot("page-new");
      await noScroll(page, `${name}/page`, problems);

      // ---------------------------------------------------------------- instructions and a file
      const instr = "Nous répondons à l'appel d'offres de la Ville de Lyon. Cite les articles du CCTP, ton formel.";
      await page.fill("#prj-instr", instr);
      if ((await page.locator("#prj-instr").getAttribute("maxlength")) !== "4000") problems.push(`${name}: no 4 000 cap`);
      await page.click('[data-act="prj-instr-save"]');
      if (!/Consignes enregistrées/.test(await page.locator("#prj-instr-said").innerText())) problems.push(`${name}: the save is not said beside its button`);
      if (/Consignes enregistrées/.test(await page.locator("#toasts").innerText().catch(() => ""))) problems.push(`${name}: the save is said twice (a toast too)`);
      await page.setInputFiles("#prj-file-input", { name: "cctp.txt", mimeType: "text/plain", buffer: Buffer.from("Article 4 : le délai d'exécution est de 30 jours.") });
      await page.waitForSelector('.prj-files [data-att="cctp.txt"]', { timeout: 5000 });
      let st = await stored(page);
      const p = st.projects[0];
      if (!p || p.instructions !== instr || p.files?.[0]?.name !== "cctp.txt" || p.emoji !== "📊" || p.color !== "blue")
        problems.push(`${name}: the project is not stored: ${JSON.stringify(p)}`);
      // the words live in IndexedDB (keep.js « project:<id> »), never in localStorage
      const keptWords = await page.evaluate(
        (id) =>
          new Promise((resolve) => {
            const req = indexedDB.open("bird-files");
            req.onsuccess = () => {
              const get = req.result.transaction("files").objectStore("files").get(`project:${id}/doc/cctp.txt`);
              get.onsuccess = () => resolve(get.result?.value?.content || "");
              get.onerror = () => resolve("");
            };
            req.onerror = () => resolve("");
          }),
        p?.id,
      );
      if (!/30 jours/.test(keptWords)) problems.push(`${name}: the file's words are not kept in IndexedDB`);
      if (await page.evaluate(() => Object.keys(localStorage).some((k) => k.startsWith("bird.pfile.")))) problems.push(`${name}: a project file in localStorage`);
      await page.waitForTimeout(300);
      await shot("page", page);
      await page.screenshot({ path: path.join(OUT, `projects-page-full-${name}.png`), fullPage: true });

      // ---------------------------------------------------------------- a conversation in the project
      bodies.length = 0;
      await page.click('[data-act="prj-chat"]');
      await page.waitForFunction(() => document.getElementById("view-chat")?.hidden === false);
      if (!(await page.locator("#top-project").isVisible())) problems.push(`${name}: no project chip in the top bar`);
      await send(page, "Quel est le délai d'exécution ?");
      const body = bodies[0] || {};
      if (body.project?.name !== "Appel d'offres Lyon" || body.project?.instructions !== instr || JSON.stringify(body.project?.files) !== '["cctp.txt"]')
        problems.push(`${name}: the turn did not carry the project: ${JSON.stringify(body.project)}`);
      const att = (body.attachments || []).find((a) => a.name === "cctp.txt");
      if (!att || att.fresh !== false || !/30 jours/.test(att.content)) problems.push(`${name}: the project's file is not attached: ${JSON.stringify(body.attachments)}`);
      await shot("chat");
      st = await stored(page);
      const inId = st.convs.find((c) => c.project === p.id)?.id;
      if (!inId) problems.push(`${name}: the conversation is not in the project: ${JSON.stringify(st.convs)}`);
      await openSide(page, narrow);
      if (await page.locator(`#conv-list [data-conv="${inId}"]`).count()) problems.push(`${name}: the project's conversation is listed with the dates`);
      if (!/1/.test(await page.locator(`[data-project="${p.id}"] .prj-n`).innerText().catch(() => ""))) problems.push(`${name}: the project row has no count`);
      await shot("side", page.locator("#sidebar"));

      // ---------------------------------------------------------------- move (menu, keyboard)
      await page.locator(`[data-conv="${firstId}"] .conv-more`).focus();
      await page.keyboard.press("Enter");
      await page.locator(`[data-conv-menu="${firstId}"] [data-conv-act="move"]`).click();
      await page.waitForSelector(".prj-move[open]");
      await shot("move", page.locator(".prj-move"));
      await page.locator(`.prj-move input[value="${p.id}"]`).check();
      await page.click('[data-act="prj-move-go"]');
      await page.waitForTimeout(300);
      st = await stored(page);
      if (st.convs.find((c) => c.id === firstId)?.project !== p.id) problems.push(`${name}: « Déplacer » did not move it`);

      // ---------------------------------------------------------------- drag-and-drop (desktop)
      if (!narrow) {
        await page.locator(`[data-project="${p.id}"] .prj-open`).click();
        await page.waitForTimeout(200);
        // a second project, then the first conversation dragged back out of the first one onto it
        await page.click('.prj-side [data-act="prj-new"]');
        await page.fill("#prj-name", "RH 2027");
        await page.click('[data-act="prj-save"]');
        await page.waitForTimeout(300);
        const rh = (await stored(page)).projects.find((x) => x.name === "RH 2027");
        await page.evaluate((id) => {
          // the conversation back in the dates list (out of its project), to drag it from there
          const list = JSON.parse(localStorage.getItem("bird.convs"));
          for (const c of list) if (c.id === id) delete c.project;
          localStorage.setItem("bird.convs", JSON.stringify(list));
        }, firstId);
        await page.reload({ waitUntil: "networkidle" });
        await page.waitForTimeout(600);
        await page.dragAndDrop(`#conv-list li[data-conv="${firstId}"]`, `[data-project="${rh.id}"]`);
        await page.waitForTimeout(300);
        if ((await stored(page)).convs.find((c) => c.id === firstId)?.project !== rh.id) problems.push(`${name}: drag-and-drop did not move it`);
      }

      // ---------------------------------------------------------------- reload, the page, the chip
      await page.reload({ waitUntil: "networkidle" });
      await page.waitForTimeout(600);
      await openSide(page, narrow);
      await page.locator(`[data-project="${p.id}"] .prj-open`).click();
      await page.waitForFunction(() => document.getElementById("view-project")?.hidden === false);
      if (!(await page.locator(`.prj-conv[data-conv-open="${inId}"]`).count())) problems.push(`${name}: the page does not list its conversation`);
      if ((await page.locator("#prj-instr").inputValue()) !== instr) problems.push(`${name}: the instructions did not survive a reload`);
      await page.locator(`.prj-conv[data-conv-open="${inId}"]`).click();
      await page.waitForFunction(() => document.getElementById("view-chat")?.hidden === false);
      await page.click("#top-project");
      await page.waitForFunction(() => document.getElementById("view-project")?.hidden === false);

      // ---------------------------------------------------------------- delete
      await page.click('[data-act="prj-delete"]');
      await page.waitForSelector(".cx-confirm[open]");
      await shot("delete", page.locator(".cx-confirm"));
      await page.click('[data-act="confirm-ok"]');
      await page.waitForTimeout(400);
      st = await stored(page);
      if (st.projects.some((x) => x.id === p.id)) problems.push(`${name}: the project is still stored`);
      if (st.convs.some((c) => c.project === p.id)) problems.push(`${name}: a conversation still points to the deleted project`);
      if (!st.convs.some((c) => c.id === inId)) problems.push(`${name}: the project's conversation was deleted with it`);
      await openSide(page, narrow);
      if (!(await page.locator(`#conv-list [data-conv="${inId}"]`).count())) problems.push(`${name}: the conversation is not back in the dates`);
      await noScroll(page, `${name}/end`, problems);
    } catch (e) {
      problems.push(`${name}: ${e.message.split("\n")[0]}`);
      await page.screenshot({ path: path.join(OUT, `FAIL-projects-${name}.png`) }).catch(() => {});
    }
    await ctx.close();
  }
  await browser.close();
  if (problems.length) {
    console.error(problems.join("\n"));
    process.exit(1);
  }
  console.log("projects: ok");
})();
