// ChatGPT-level basics in the browser, on the demo server:
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9231 &  (it sends ~10 requests per config)
//   BIRD_URL=http://127.0.0.1:9231/ SHOTS=/tmp/shots node tests/e2e/personal.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks:
//   - « Personnalisation » in Réglages: the two fields (counter, cap), the switch; the next /api/chat request carries
//     them, and none when the switch is off;
//   - « Conversation temporaire »: the top-bar switch on an empty chat, the banner, nothing written to localStorage
//     (no index entry, no conversation, no « current »), no sidebar row; gone after a reload;
//   - « Épingler » / « Archiver » from the « ⋯ » menu with the keyboard: « Épinglées » on top, the archived one out
//     of the list, « Archivées · 1 » under it, the Réglages section restores it;
//   - « Lire à voix haute »: with an on-device voice (a stubbed speechSynthesis), the button reads the answer with
//     that voice and stops; with network voices only, no button;
//   - no third-party request, no CSP or script error, no horizontal scroll.
// Screenshots at 360 px and 1440 px, light and dark (look at them). ONLY=<config part> narrows.
const { chromium } = require("playwright");
const { backToChat } = require("./nav-ui"); // the arrow, or the browser's Back on a desk with the sidebar open
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9231/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
fs.mkdirSync(OUT, { recursive: true });
const CONFIGS = [
  {
    name: "m360-light",
    viewport: { width: 360, height: 780 },
    deviceScaleFactor: 2,
    colorScheme: "light",
    isMobile: true,
    hasTouch: true,
  },
  {
    name: "m360-dark",
    viewport: { width: 360, height: 780 },
    deviceScaleFactor: 2,
    colorScheme: "dark",
    isMobile: true,
    hasTouch: true,
  },
  {
    name: "desk-light",
    viewport: { width: 1440, height: 900 },
    colorScheme: "light",
  },
  {
    name: "desk-dark",
    viewport: { width: 1440, height: 900 },
    colorScheme: "dark",
  },
];

// a speech engine with one on-device French voice, one on-device English voice and a network voice
const SPEECH = () => {
  const voices = [
    {
      name: "Réseau FR",
      lang: "fr-FR",
      localService: false,
      default: true,
      voiceURI: "net",
    },
    {
      name: "Thomas",
      lang: "fr-FR",
      localService: true,
      default: false,
      voiceURI: "thomas",
    },
    {
      name: "Daniel",
      lang: "en-GB",
      localService: true,
      default: false,
      voiceURI: "daniel",
    },
  ];
  const listeners = [];
  const fake = {
    spoken: [],
    voices,
    getVoices: () => fake.voices,
    speak(u) {
      fake.spoken.push({
        text: u.text,
        voice: u.voice && u.voice.name,
        lang: u.lang,
      });
      fake.speaking = true;
      fake.last = u;
    },
    cancel() {
      fake.speaking = false;
    },
    finish() {
      fake.speaking = false;
      fake.last?.onend?.();
    },
    addEventListener: (type, fn) =>
      type === "voiceschanged" && listeners.push(fn),
    networkOnly() {
      fake.voices = voices.filter((v) => !v.localService);
      for (const fn of listeners) fn();
    },
  };
  Object.defineProperty(window, "speechSynthesis", {
    value: fake,
    configurable: true,
  });
  // the stub's voices are plain objects: the browser's own utterance would refuse them
  window.SpeechSynthesisUtterance = class {
    constructor(text) {
      this.text = text;
    }
  };
};

async function send(page, text) {
  const before = await page.locator(".turn-user").count();
  for (let attempt = 0; attempt < 2; attempt++) {
    await page.fill("#composer-input", text);
    await page.press("#composer-input", "Control+Enter");
    await page.waitForTimeout(1000);
    if ((await page.locator(".turn-user").count()) > before) break;
  }
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
  await page.waitForFunction(
    () => !document.querySelector('.turn-bird[aria-busy="true"]'),
    null,
    { timeout: 60000 },
  );
  await page.waitForTimeout(300);
}

async function noScroll(page, label, problems) {
  const [sw, cw] = await page.evaluate(() => [
    document.documentElement.scrollWidth,
    document.documentElement.clientWidth,
  ]);
  if (sw > cw + 1) problems.push(`${label}: horizontal scroll ${sw} > ${cw}`);
}

const stored = (page) =>
  page.evaluate(() => ({
    convs: JSON.parse(localStorage.getItem("bird.convs") || "[]"),
    keys: Object.keys(localStorage).filter((k) => k.startsWith("bird.conv.")),
    current: localStorage.getItem("bird.current"),
  }));

async function openSide(page, narrow) {
  if (narrow && (await page.locator("#btn-menu").isVisible())) {
    if (
      (await page.locator("#btn-menu").getAttribute("aria-expanded")) !== "true"
    )
      await page.click("#btn-menu");
    await page.waitForTimeout(350);
  }
}
async function closeSide(page, narrow) {
  if (
    narrow &&
    (await page.locator("#btn-menu").getAttribute("aria-expanded")) === "true"
  ) {
    await page.keyboard.press("Escape");
    await page.waitForTimeout(300);
  }
}

(async () => {
  const browser = await chromium.launch();
  const problems = [];
  for (const cfg of CONFIGS) {
    if (ONLY && !cfg.name.includes(ONLY)) continue;
    const { name, ...opts } = cfg;
    const narrow = opts.viewport.width < 900;
    const ctx = await browser.newContext({
      ...opts,
      locale: "fr-FR",
      timezoneId: "Europe/Paris",
    });
    await ctx.addInitScript(SPEECH);
    const page = await ctx.newPage();
    const bodies = [];
    page.on("request", (r) => {
      const u = r.url();
      if (
        !u.startsWith("http://127.0.0.1") &&
        !u.startsWith("data:") &&
        !u.startsWith("blob:")
      )
        problems.push(`${name}: third-party request ${u}`);
      if (u.endsWith("/api/chat"))
        bodies.push(JSON.parse(r.postData() || "{}"));
    });
    page.on("console", (m) => {
      if (
        m.type() === "error" ||
        /Content Security Policy|Refused/.test(m.text())
      )
        problems.push(`${name}: console ${m.type()}: ${m.text()}`);
    });
    page.on("pageerror", (e) =>
      problems.push(`${name}: pageerror ${e.message}`),
    );
    try {
      await page.goto(URL, { waitUntil: "networkidle" });
      await page.waitForTimeout(900);
      await page.keyboard.press("Escape").catch(() => {});
      await page.waitForTimeout(300);

      // ---------------------------------------------------------------- temporary chat
      // a phone (UI/UX batch B, C12): the switch lives in the composer's model menu, not in the top bar
      const sw = page.locator("#pz-temp");
      const menuTemp = async () => {
        await page.click("#md-button");
        const item = page.locator('#model-menu:not([hidden]) [data-act="temp"]');
        await item.waitFor({ timeout: 5000 });
        return item;
      };
      if (narrow) {
        if (await sw.isVisible()) problems.push(`${name}: the temporary switch is still in the phone's top bar`);
        await (await menuTemp()).click();
        await page.waitForTimeout(200);
      } else {
        if (!(await sw.isVisible()))
          problems.push(`${name}: no temporary switch on the empty chat`);
        await sw.click();
      }
      if ((await sw.getAttribute("aria-pressed")) !== "true")
        problems.push(`${name}: the switch is not pressed`);
      // UX audit 03/12/2026: an empty temporary chat titles itself, one short line, no box over the home's hero
      if (!/Conversation temporaire|Temporary chat/.test(await page.locator("#pz-temp-title").innerText().catch(() => "")))
        problems.push(`${name}: the empty temporary chat does not title itself`);
      if (await page.locator("#pz-temp-banner").isVisible())
        problems.push(`${name}: a banner over the empty temporary chat`);
      if (await page.locator("#empty .empty-promise").isVisible())
        problems.push(`${name}: the home's promise stays over the temporary chat`);
      await page.screenshot({
        path: path.join(OUT, `personal-temp-empty-${name}.png`),
      });
      await send(page, "Bonjour");
      let st = await stored(page);
      if (st.convs.length || st.keys.length || st.current)
        problems.push(
          `${name}: a temporary chat was written: ${JSON.stringify(st)}`,
        );
      if (!(await page.locator("#pz-temp-banner").isVisible()))
        problems.push(`${name}: the banner went during the chat`);
      if (narrow) {
        const item = await menuTemp();
        if (!/is-on/.test((await item.getAttribute("class")) || ""))
          problems.push(`${name}: the model menu does not show the temporary chat as on`);
        await page.keyboard.press("Escape");
        await page.waitForTimeout(200);
      } else if (
        !(await sw.isVisible()) ||
        (await sw.getAttribute("aria-pressed")) !== "true"
      )
        problems.push(
          `${name}: the pressed switch is not shown during a temporary chat`,
        );
      await page.screenshot({
        path: path.join(OUT, `personal-temp-chat-${name}.png`),
      });
      await openSide(page, narrow);
      if (await page.locator("#conv-list [data-conv]").count())
        problems.push(`${name}: a temporary chat is in the sidebar`);
      await closeSide(page, narrow);
      await noScroll(page, `${name}/temp`, problems);
      await page.reload({ waitUntil: "networkidle" });
      await page.waitForTimeout(700);
      if (await page.locator(".turn-user").count())
        problems.push(`${name}: the temporary chat came back after a reload`);
      if (
        (await page.locator("#pz-temp").getAttribute("aria-pressed")) === "true"
      )
        problems.push(`${name}: still temporary after a reload`);

      // ---------------------------------------------------------------- custom instructions
      await page.goto(`${URL}#reglages`, { waitUntil: "networkidle" });
      // the open page follows the address since UI/UX batch B (hashchange): settled before the reload
      await page.waitForSelector("#view-settings:not([hidden])", { timeout: 10000 }).catch(() => {});
      await page.reload({ waitUntil: "networkidle" }); // the address is read again at start
      await page.waitForTimeout(600);
      // settings in sections: a phone shows the list first, then « Personnalisation »
      if (narrow) await page.click('.set-rail-item[data-set-section="perso"]');
      const panel = page.locator("#settings-personal");
      if (!(await panel.isVisible()))
        problems.push(`${name}: no Personnalisation section`);
      await page.fill(
        "#pz-about",
        "Je m'appelle Léa, je suis infirmière à Lyon.",
      );
      await page.fill(
        "#pz-style",
        "Tutoie-moi et réponds en trois phrases au plus.",
      );
      if (
        !/44 \/ 1\s500/.test(await page.locator("#pz-about-count").innerText())
      )
        problems.push(
          `${name}: the counter says ${await page.locator("#pz-about-count").innerText()}`,
        );
      const max = await page.locator("#pz-style").getAttribute("maxlength");
      if (max !== "1500") problems.push(`${name}: maxlength ${max}`);
      await page.waitForTimeout(700); // saved after a short pause
      await panel.scrollIntoViewIfNeeded();
      await panel.screenshot({
        path: path.join(OUT, `personal-settings-${name}.png`),
      });
      await noScroll(page, `${name}/settings`, problems);
      await backToChat(page);
      await page.waitForTimeout(300);
      bodies.length = 0;
      await send(page, "Bonjour");
      const sent = bodies[0]?.personal;
      if (
        !sent ||
        sent.about !== "Je m'appelle Léa, je suis infirmière à Lyon." ||
        !/Tutoie-moi/.test(sent.style)
      )
        problems.push(
          `${name}: the request did not carry the instructions: ${JSON.stringify(sent)}`,
        );

      // ---------------------------------------------------------------- read aloud
      const row = page.locator(".turn-bird").last().locator(".actions-row");
      const speakBtn = row.locator('[data-act="speak"]');
      if (!(await speakBtn.count()))
        problems.push(`${name}: no read-aloud button with an on-device voice`);
      else {
        await speakBtn.click();
        const spoken = await page.evaluate(() => window.speechSynthesis.spoken);
        if (!spoken.length || spoken.some((s) => s.voice !== "Thomas"))
          problems.push(
            `${name}: not read by the on-device French voice: ${JSON.stringify(spoken)}`,
          );
        if ((await speakBtn.getAttribute("aria-pressed")) !== "true")
          problems.push(`${name}: the button is not pressed`);
        await row.screenshot({
          path: path.join(OUT, `personal-speak-${name}.png`),
        });
        await speakBtn.click();
        if ((await speakBtn.getAttribute("aria-pressed")) !== "false")
          problems.push(`${name}: the reading did not stop`);
        await page.evaluate(() => window.speechSynthesis.networkOnly());
        await page.waitForTimeout(200);
        if (await page.locator('[data-act="speak"]').count())
          problems.push(`${name}: a button with network voices only`);
      }

      // switched off: no instructions in the request
      await page.evaluate(() => {
        const p = JSON.parse(localStorage.getItem("bird.prefs"));
        p.custom.on = false;
        localStorage.setItem("bird.prefs", JSON.stringify(p));
      });

      // ---------------------------------------------------------------- pin and archive
      await page.reload({ waitUntil: "networkidle" });
      await page.waitForTimeout(600);
      if (await page.locator("#btn-new-top").isVisible()) await page.click("#btn-new-top");
    else await page.click("#btn-new"); // the sidebar is open on a desktop: the pencil of the top bar is not shown
      await page.waitForTimeout(300);
      if (await page.locator(".turn-user").count())
        problems.push(`${name}: « Nouvelle conversation » did not start one`);
      bodies.length = 0;
      await send(page, "Cherche des sources sur les petits modèles");
      if (bodies[0]?.personal)
        problems.push(`${name}: instructions sent while switched off`);
      await openSide(page, narrow);
      const rows = page.locator("#conv-list [data-conv]");
      if ((await rows.count()) < 2)
        problems.push(
          `${name}: expected two conversations, got ${await rows.count()}`,
        );
      // pin the older one (the second row), with the keyboard
      const older = rows.nth(1);
      const olderId = await older.getAttribute("data-conv");
      await older.hover();
      await older.locator(".conv-more").focus();
      await page.keyboard.press("Enter");
      // the menu is open once its first item has the focus (a fixed pause lost the race on a busy machine)
      await page.waitForFunction(() => !!document.activeElement?.dataset?.convAct, null, { timeout: 5000 }).catch(() => {});
      for (let i = 0; i < 6; i++) {
        const act = await page.evaluate(
          () => document.activeElement?.dataset?.convAct,
        );
        if (act === "pin") break;
        await page.keyboard.press("ArrowDown");
      }
      await page.keyboard.press("Enter");
      await page.waitForFunction(() => /Épinglées/i.test(document.querySelector("#conv-list section h3")?.textContent || ""), null, { timeout: 5000 }).catch(() => {});
      const firstHead = await page
        .locator("#conv-list section h3")
        .first()
        .innerText();
      const firstRow = await page
        .locator("#conv-list [data-conv]")
        .first()
        .getAttribute("data-conv");
      if (!/Épinglées/i.test(firstHead) || firstRow !== olderId)
        problems.push(
          `${name}: the pinned conversation is not on top (${firstHead}, ${firstRow})`,
        );
      const focused = await page.evaluate(
        () => document.activeElement?.className || "",
      );
      if (!/conv-more/.test(focused))
        problems.push(`${name}: focus went to ${focused} after pinning`);
      await page
        .locator("#sidebar")
        .screenshot({ path: path.join(OUT, `personal-pinned-${name}.png`) });
      // archive the other one
      const other = page.locator("#conv-list [data-conv]").nth(1);
      const otherId = await other.getAttribute("data-conv");
      await other.locator(".conv-more").focus();
      await page.keyboard.press("Enter");
      await page.waitForTimeout(150);
      await page
        .locator(`[data-conv-menu="${otherId}"] [data-conv-act="archive"]`)
        .click();
      await page.waitForTimeout(300);
      await openSide(page, narrow);
      if (await page.locator(`#conv-list [data-conv="${otherId}"]`).count())
        problems.push(`${name}: the archived row is still listed`);
      const link = page.locator("#pz-arch-link");
      if (!(await link.isVisible()) || !/1/.test(await link.innerText()))
        problems.push(`${name}: no « Archivées · 1 » link`);
      const index = (await stored(page)).convs;
      if (
        !index.find((c) => c.id === otherId)?.arch ||
        !index.find((c) => c.id === olderId)?.pin
      )
        problems.push(
          `${name}: the flags are not stored: ${JSON.stringify(index)}`,
        );
      await page.locator("#sidebar").screenshot({
        path: path.join(OUT, `personal-archived-side-${name}.png`),
      });
      await link.click();
      await page.waitForTimeout(500);
      const arch = page.locator("#settings-archived");
      if (!(await arch.isVisible()))
        problems.push(`${name}: no archived section in Réglages`);
      else {
        await arch.scrollIntoViewIfNeeded();
        await arch.screenshot({
          path: path.join(OUT, `personal-archived-${name}.png`),
        });
        await noScroll(page, `${name}/archived`, problems);
        await arch.locator('[data-pz="restore"]').first().click();
        await page.waitForTimeout(300);
        if (await page.locator("#settings-archived").count())
          problems.push(`${name}: the section stays after the last restore`);
        await openSide(page, narrow);
        if (
          !(await page.locator(`#conv-list [data-conv="${otherId}"]`).count())
        )
          problems.push(`${name}: the restored row is missing`);
        if (await page.locator("#pz-arch-link").isVisible())
          problems.push(`${name}: the link stays with nothing archived`);
      }
    } catch (e) {
      problems.push(`${name}: ${e.message.split("\n")[0]}`);
      await page
        .screenshot({ path: path.join(OUT, `FAIL-personal-${name}.png`) })
        .catch(() => {});
    }
    await ctx.close();
  }
  await browser.close();
  if (problems.length) {
    console.error(problems.join("\n"));
    process.exit(1);
  }
  console.log("personal: ok");
})();
