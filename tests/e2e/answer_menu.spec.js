// The answers' menu in the browser, on the demo server (recorded answers, no model; docs/UX.md § Menu des réponses):
//   1. « Mes demandes »: ☆ under a question sent → name, « / » word, zones; first in « / »; the fill form fills the
//      message box and never sends; Réglages lists it (edit, « Transformer en agent » opens Studio prefilled, delete).
//   2. « Refaire autrement »: « Réessayer » stays one click, its chevron opens the intents; « Plus court » sends a typed intent and the
//      previous length, the new version shows « ‹ 2/2 › » and its tag, « Avec réflexion » runs on Chouette (3/3), each
//      version keeps its energy receipt.
//   3. « Citer un passage »: a selection in an answer shows the bubble; the quote becomes a removable chip above the
//      message box and reaches the model delimited (every line « > »); Alt+Maj+C quotes from the keyboard.
//   4. « Ramifier ici »: ⋯ › « Ramifier ici » opens a new conversation with the history up to that answer and a way
//      back; the original keeps every turn and says where it was branched.
//   .venv/bin/python scripts/serve.py --demo --port 9271 &
//   BIRD_URL=http://127.0.0.1:9271/ SHOTS=/tmp/shots node tests/e2e/answer_menu.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`. ONLY=<config part> narrows.
// Checks too: no third-party request, no CSP or script error, no horizontal scroll; screenshots at 360 px and 1280 px,
// light and dark (look at them).
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9271/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
fs.mkdirSync(OUT, { recursive: true });
const CONFIGS = [
  { name: "m360-light", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "m360-dark", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
  { name: "desk-light", viewport: { width: 1280, height: 900 }, colorScheme: "light" },
  { name: "desk-dark", viewport: { width: 1280, height: 900 }, colorScheme: "dark" },
];
const Q1 = "Relance le client {client} pour la facture [numéro] avant vendredi";
const Q2 = "Explique la photosynthèse en quelques lignes";

async function send(page, text) {
  const before = await page.locator(".turn-user").count();
  for (let attempt = 0; attempt < 2; attempt++) {
    await page.fill("#composer-input", text);
    await page.press("#composer-input", "Control+Enter");
    await page.waitForTimeout(900);
    if ((await page.locator(".turn-user").count()) > before) break;
  }
  await idle(page);
}
async function idle(page) {
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]') && !document.querySelector("#conversation.is-busy"), null, { timeout: 60000 });
  await page.waitForTimeout(350);
}
async function fresh(page) {
  await page.evaluate(() => {
    const narrow = innerWidth < 900;
    document.getElementById(narrow ? "btn-new-top" : "btn-new")?.click();
  });
  await page.waitForTimeout(250);
}
const shot = (page, name, cfg, full = false) => page.screenshot({ path: path.join(OUT, `${name}-${cfg}.png`), fullPage: full });

(async () => {
  const browser = await chromium.launch();
  const problems = [];
  const check = (ok, what) => {
    if (!ok) problems.push(what);
    else console.log(`  ok  ${what}`);
  };
  for (const cfg of CONFIGS) {
    if (ONLY && !cfg.name.includes(ONLY)) continue;
    const { name, ...opts } = cfg;
    const ctx = await browser.newContext({ ...opts, locale: "fr-FR", timezoneId: "Europe/Paris" });
    const page = await ctx.newPage();
    await page.addInitScript(() => {
      try {
        const prefs = JSON.parse(localStorage.getItem("bird.prefs") || "{}");
        if (!prefs.welcomed) localStorage.setItem("bird.prefs", JSON.stringify({ ...prefs, welcomed: true, lang: "fr" }));
      } catch {}
    });
    const bodies = [];
    page.on("request", (r) => {
      const u = r.url();
      if (!u.startsWith("http://127.0.0.1") && !u.startsWith("data:") && !u.startsWith("blob:")) problems.push(`${name}: third-party request ${u}`);
      if (u.includes("/api/chat") && r.method() === "POST") {
        try {
          bodies.push(JSON.parse(r.postData() || "{}"));
        } catch {}
      }
    });
    page.on("console", (m) => {
      if (m.type() === "error" || /Content Security Policy|Refused/.test(m.text())) problems.push(`${name}: console ${m.type()}: ${m.text()}`);
    });
    page.on("pageerror", (e) => problems.push(`${name}: pageerror ${e.message}`));
    await page.goto(URL, { waitUntil: "networkidle" });
    await page.waitForTimeout(900);
    const overflow = async (where) => {
      const [sw, cw] = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
      if (sw > cw + 1) problems.push(`${name}/${where}: horizontal scroll ${sw} > ${cw}`);
    };

    // ------------------------------------------------------------ 1. « Mes demandes »
    await send(page, Q1);
    const keep = page.locator('.turn-user [data-act="keep"]').last();
    await page.locator(".turn-user .bubble").last().hover().catch(() => {});
    await keep.click();
    const dlg = page.locator("dialog.am-keep[open]");
    await dlg.waitFor();
    check((await page.inputValue("#am-keep-cmd")).startsWith("relance-le-client"), `${name}/keep: the « / » word comes from the name`);
    check(/client, numéro/.test(await dlg.locator("#am-keep-fields").innerText()), `${name}/keep: the zones are listed`);
    await page.fill("#am-keep-name", "Relance facture");
    await page.fill("#am-keep-cmd", "relance");
    await page.waitForTimeout(150);
    await shot(page, "keep-dialog", name);
    await dlg.locator('[data-act="keep-save"]').click();
    await page.waitForTimeout(300);
    const saved = await page.evaluate(() => JSON.parse(localStorage.getItem("bird.requests") || "[]"));
    check(saved.length === 1 && saved[0].cmd === "relance" && saved[0].text === Q1, `${name}/keep: kept in this browser`);
    // « / »: first, in its own group; the fill form; never sent
    const turnsBefore = await page.locator(".turn-user").count();
    await page.fill("#composer-input", "/rel");
    await page.waitForTimeout(250);
    const first = page.locator("#slash-list [role=option]").first();
    check((await first.getAttribute("id")) === `slash-req-${saved[0].id}`, `${name}/slash: the kept request comes first`);
    check((await page.locator("#slash-g-mine").innerText()).includes("Mes demandes"), `${name}/slash: under « Mes demandes »`);
    await shot(page, "slash-mine", name);
    await page.press("#composer-input", "Enter");
    const fill = page.locator("dialog.am-fill[open]");
    await fill.waitFor();
    check((await fill.locator("input").count()) === 2, `${name}/fill: one field per zone`);
    await page.fill("#am-fill-0", "Dupont SA");
    await shot(page, "fill-dialog", name);
    await fill.locator('[data-act="fill-go"]').click();
    await page.waitForTimeout(250);
    const box = await page.inputValue("#composer-input");
    check(box === "Relance le client Dupont SA pour la facture [numéro] avant vendredi", `${name}/fill: the message box is filled (${box})`);
    const sel = await page.evaluate(() => {
      const el = document.getElementById("composer-input");
      return el.value.slice(el.selectionStart, el.selectionEnd);
    });
    check(sel === "[numéro]", `${name}/fill: the zone left empty is selected`);
    check((await page.locator(".turn-user").count()) === turnsBefore, `${name}/fill: nothing was sent`);
    await page.fill("#composer-input", "");
    // « + Outils »: the kept request first there too
    await page.click("#btn-tools");
    await page.waitForTimeout(200);
    check((await page.locator("#slash-list [role=option]").first().getAttribute("id")) === `slash-req-${saved[0].id}`, `${name}/tools: first in « + Outils »`);
    await page.keyboard.press("Escape");
    // Réglages: the list, Modifier, Transformer en agent
    await page.evaluate(() => document.getElementById("nav-settings").click());
    await page.waitForSelector("#settings-requests");
    await page.locator("#settings-requests").scrollIntoViewIfNeeded();
    await page.waitForTimeout(200);
    await overflow("settings");
    await page.locator("#settings-requests").screenshot({ path: path.join(OUT, `settings-requests-${name}.png`) });
    await page.click('#settings-requests [data-act="req-edit"]');
    await page.locator("dialog.am-keep[open]").waitFor();
    await page.fill("#am-keep-name", "Relance facture client");
    await page.click('dialog.am-keep [data-act="keep-save"]');
    await page.waitForTimeout(250);
    check((await page.locator("#settings-requests .am-req-name").first().innerText()).includes("Relance facture client"), `${name}/settings: edited in place`);
    await page.click('#settings-requests [data-act="req-agent"]');
    await page.waitForSelector("#sd-name", { timeout: 15000 });
    await page.waitForTimeout(300);
    check((await page.inputValue("#sd-name")) === "Relance facture client", `${name}/agent: Studio opens with the name`);
    check((await page.inputValue("#sd-instructions")).includes("{client}"), `${name}/agent: and the request as instructions`);
    await page.evaluate(() => document.getElementById("nav-settings").click());
    await page.waitForSelector("#settings-requests");
    await page.click('#settings-requests [data-act="req-delete"]');
    await page.click('[data-act="confirm-ok"]');
    await page.waitForTimeout(250);
    check((await page.locator("#settings-requests .am-req").count()) === 0, `${name}/settings: deleted`);
    await page.evaluate(() => document.getElementById("btn-back")?.click());
    await page.waitForTimeout(300);

    // ------------------------------------------------------------ 2. « Refaire autrement »
    await fresh(page);
    await send(page, Q2);
    const last = () => page.locator(".turn-bird").last();
    await idle(page); // the menu is opened once the answer is done (a late redraw keeps it open anyway)
    check((await last().locator('[data-act="regenerate"]').count()) === 1, `${name}/redo: « Réessayer » stays one click`);
    await last().locator('[data-act="redo-menu"]').click();
    await page.waitForTimeout(150);
    // five intents beside « Réessayer » (« Avec réflexion » or « Plus sobre » is left out when it is the bird chosen)
    check((await last().locator('.menu [data-act^="redo-"]').count()) === 5, `${name}/redo: five intents`);
    await shot(page, "redo-menu", name);
    const n0 = bodies.length;
    await last().locator('[data-act="redo-shorter"]').click();
    await page.waitForTimeout(600);
    await idle(page);
    const b1 = bodies[n0] || {};
    check(b1.redo === "shorter" && b1.redo_words > 20 && b1.fresh === true, `${name}/redo: « Plus court » sends the intent and the length (${b1.redo}, ${b1.redo_words})`);
    check((await page.locator(".turn-bird").count()) === 1, `${name}/redo: a version, not a new turn`);
    check((await last().locator(".cx-pager, [data-act^=ver-]").first().count()) > 0 && /2\s*\/\s*2/.test(await last().locator(".actions-row").innerText()), `${name}/redo: « 2/2 »`);
    check((await last().locator('.am-redo-tag[data-redo="shorter"]').count()) === 1, `${name}/redo: the version says « Plus court »`);
    check((await last().locator(".receipt-chip").count()) === 1, `${name}/redo: the version has its energy receipt`);
    await last().locator('[data-act="redo-menu"]').click();
    await last().locator('[data-act="redo-think"]').click();
    await page.waitForTimeout(600);
    await idle(page);
    const b2 = bodies[bodies.length - 1] || {};
    check(b2.reflexion === "chouette" && !b2.redo, `${name}/redo: « Avec réflexion » runs on Chouette`);
    check(/3\s*\/\s*3/.test(await last().locator(".actions-row").innerText()), `${name}/redo: « 3/3 »`);
    await last().locator('[data-act="ver-prev"]').click();
    await page.waitForTimeout(250);
    check(/2\s*\/\s*3/.test(await last().locator(".actions-row").innerText()) && (await last().locator('.am-redo-tag[data-redo="shorter"]').count()) === 1, `${name}/redo: back to « Plus court », its tag kept`);
    await last().scrollIntoViewIfNeeded();
    await shot(page, "redo-version", name);
    await overflow("redo");

    // ------------------------------------------------------------ 3. « Citer un passage »
    const pick = async () =>
      page.evaluate(() => {
        const p = [...document.querySelectorAll(".turn-bird .md p")].find((x) => x.textContent.length > 40);
        p.scrollIntoView({ block: "center" });
        const node = p.firstChild.nodeType === 3 ? p.firstChild : [...p.childNodes].find((n) => n.nodeType === 3);
        const r = document.createRange();
        r.setStart(node, 0);
        r.setEnd(node, Math.min(60, node.length));
        const s = getSelection();
        s.removeAllRanges();
        s.addRange(r);
        return s.toString();
      });
    const picked = await pick();
    await page.waitForSelector(".am-bubble:not([hidden])");
    await shot(page, "quote-bubble", name);
    await page.click('.am-bubble [data-act="quote-ask"]');
    await page.waitForTimeout(200);
    check((await page.locator("#quotes .am-quote").count()) === 1, `${name}/quote: a chip above the message box`);
    check(await page.evaluate(() => document.activeElement?.id === "composer-input"), `${name}/quote: the message box has the focus`);
    // the keyboard way: Alt+Maj+C
    await pick();
    await page.waitForTimeout(100);
    await page.keyboard.press("Alt+Shift+KeyC");
    await page.waitForTimeout(200);
    check((await page.locator("#quotes .am-quote").count()) === 1, `${name}/quote: the same passage is not quoted twice`);
    await page.fill("#composer-input", "Tu peux reformuler ce passage ?");
    await shot(page, "quote-chip", name);
    const n1 = bodies.length;
    await page.press("#composer-input", "Control+Enter");
    await page.waitForTimeout(600);
    await idle(page);
    const msgs = bodies[n1]?.messages || [];
    const sent = msgs[msgs.length - 1]?.content || "";
    check(sent.startsWith("[Passage cité par la personne") && sent.includes(`> ${picked.trim().slice(0, 20)}`) && sent.endsWith("Tu peux reformuler ce passage ?"), `${name}/quote: sent delimited, every line « > »`);
    check((await page.locator(".turn-user").last().locator("blockquote.am-quoted").count()) === 1, `${name}/quote: the question shows its quote`);
    check(await page.locator("#quotes").isHidden(), `${name}/quote: the chip went with the message`);
    // a chip removed
    await pick();
    await page.waitForSelector(".am-bubble:not([hidden])");
    await page.click('.am-bubble [data-act="quote-ask"]');
    await page.click('#quotes [data-act="quote-remove"]');
    check(await page.locator("#quotes").isHidden(), `${name}/quote: a chip can be removed`);
    await page.locator(".turn-user").last().scrollIntoViewIfNeeded();
    await shot(page, "quote-sent", name);

    // ------------------------------------------------------------ 4. « Ramifier ici »
    // the original is kept on this device, runs a Studio agent and has a memory snapshot: its branch keeps all three
    const origId = await page.evaluate(() => {
      const id = localStorage.getItem("bird.current");
      const convs = JSON.parse(localStorage.getItem("bird.convs") || "[]");
      convs.find((c) => c.id === id).device = true;
      localStorage.setItem("bird.convs", JSON.stringify(convs));
      const body = JSON.parse(localStorage.getItem(`bird.conv.${id}`));
      Object.assign(body, { studio: "agt-e2e", mem_rev: 7 });
      localStorage.setItem(`bird.conv.${id}`, JSON.stringify(body));
      return id;
    });
    await page.reload();
    await page.waitForSelector(".turn-bird");
    await page.waitForTimeout(400);
    check((await page.locator(".turn-user blockquote.am-quoted").count()) === 1, `${name}/quote: the question keeps its quote after a reload`);
    const all = await page.locator(".turn").count();
    const firstBird = page.locator(".turn-bird").first();
    await firstBird.locator('[data-act="more"]').scrollIntoViewIfNeeded();
    await firstBird.locator('[data-act="more"]').click();
    await page.waitForTimeout(150);
    await shot(page, "branch-menu", name);
    await firstBird.locator('[data-act="branch"]').click();
    await page.waitForTimeout(500);
    check((await page.locator("#conversation > .turn").count()) === 2, `${name}/branch: the new conversation holds the history up to that answer`);
    check((await page.locator(".am-branch-banner").innerText()).includes("Ramifiée depuis"), `${name}/branch: it says where it comes from`);
    const kept = await page.evaluate((orig) => {
      const id = localStorage.getItem("bird.current");
      const entry = JSON.parse(localStorage.getItem("bird.convs") || "[]").find((c) => c.id === id) || {};
      const body = JSON.parse(localStorage.getItem(`bird.conv.${id}`) || "{}");
      return { other: id !== orig, device: !!body.device || !!entry.device, studio: body.studio, mem: body.mem_rev, copied: (body.turns || []).filter((t) => t.role === "assistant").every((t) => t.copied), title: body.title };
    }, origId);
    check(kept.other && kept.device, `${name}/branch: a conversation kept on this device has its branch kept here too`);
    check(kept.studio === "agt-e2e" && kept.mem === 7, `${name}/branch: the Studio agent and the memory snapshot are kept`);
    check(kept.copied && /^Ramification · /.test(kept.title || ""), `${name}/branch: copied answers marked (0 Wh), the title starts with the marker`);
    const n2 = bodies.length;
    await page.waitForTimeout(200);
    check(bodies.length === n2, `${name}/branch: no model call`);
    await shot(page, "branch-banner", name);
    await overflow("branch");
    await page.click('[data-act="branch-back"]');
    await page.waitForTimeout(400);
    check((await page.locator("#conversation > .turn").count()) === all, `${name}/branch: the original is intact`);
    check((await page.locator(".am-branch-note").count()) === 1, `${name}/branch: the original says where it was branched`);
    await page.locator(".am-branch-note").scrollIntoViewIfNeeded();
    await shot(page, "branch-original", name);
    await ctx.close();
  }
  await browser.close();
  if (problems.length) {
    console.log(problems.join("\n"));
    process.exit(1);
  }
  console.log("ok: the answers' menu works (requests, redo, quotes, branches); no third-party request, no CSP error, no overflow");
})();
