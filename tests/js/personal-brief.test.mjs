import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFile } from "node:fs/promises";
import { test } from "node:test";

import { briefText } from "../../birds/web/static/brief.js";
import { latestBrief, personalDay, personalLink, stamp } from "../../birds/web/static/personal-brief.js";

const card = { type: "brief", date: "2026-03-29", tz: "Europe/Paris", day: "today" };
const now = new Date("2026-03-28T23:10:00Z");
test("private morning sections follow the town's civil date, including spring and autumn DST changes", () => {
  assert.equal(personalDay(card, now), card.tz);
  assert.equal(personalDay({ ...card, day: "tomorrow", date: "2026-03-30" }, now), card.tz);
  assert.equal(personalDay({ ...card, day: "tomorrow", date: "2026-10-26" }, new Date("2026-10-24T22:10:00Z")), card.tz);
  assert.equal(personalDay({ ...card, day: "tomorrow", date: "2027-01-01" }, new Date("2026-12-31T12:00Z")), card.tz);
  assert.equal(stamp("2026-03-29T04:05:00Z", card.date, card.tz), "06:05");
  assert.notEqual(stamp("2026-03-28T05:05:00Z", card.date, card.tz), "06:05");
  assert.equal(stamp("malformed", card.date, card.tz), "");
});
test("no preview data on old days, mismatched days, invalid zones or demos", () => {
  for (const change of [{ date: "2026-03-28" }, { day: "tomorrow" }, { day: "today", date: "2026-03-30" },
    { date: null }, { day: null }, { tz: "bad-zone" }, { demo: { recorded: card.date } }])
    assert.equal(personalDay({ ...card, ...change }, now), null);
});
test("only the latest server brief in this conversation may request private sections", () => {
  const turn = { role: "assistant", mode: "server", answer: { widgets: [card] } };
  const chat = { turns: [turn, { role: "user", content: "Merci" }] };
  assert.ok(latestBrief(chat, turn));
  for (const change of [{ mode: "user" }, { shared: true }, { hidden: true }, { mode: "demo" }, { mode: "local" }]) {
    const other = { ...turn, ...change };
    assert.equal(latestBrief({ turns: [other] }, other), false);
  }
  const next = { ...turn, answer: null, widgets: [card] };
  chat.turns.push(next);
  assert.equal(latestBrief(chat, turn), false);
  assert.ok(latestBrief(chat, next));
  assert.equal(latestBrief({ turns: [] }, next), false);
});
test("links are canonical, scoped to the named source, and never forwarded to other sites", () => {
  const mail = "https://mail.google.com/mail/#inbox/ABc_124-a";
  const event = "https://calendar.google.com/calendar/event?eid=ABC%2F123%3D%3D";
  assert.equal(personalLink("gmail", mail), mail);
  assert.equal(personalLink("calendar", event), event);
  assert.equal(personalLink("gmail", event), "");
  assert.equal(personalLink("calendar", mail), "");
  for (const url of ["https://mail.google.com.evil.test/mail/#inbox/12", "https://a@calendar.google.com/calendar/event?eid=ABC",
    "javascript:void(0)", "", mail + "?x=y", mail + "/1", event + "&return=https://example.com", event + "#here", null]) {
    for (const kind of ["calendar", "gmail"]) assert.equal(personalLink(kind, url), "");
  }
});
test("even unexpected personal fields are absent from public plain text and Markdown", () => {
  const secret = { items: [{ title: "MAIL-PRIVATE", sender: "user@example.test" }] };
  for (const md of [false, true]) assert.equal(briefText({ ...card, gmail: secret, personal: { calendar: secret } }, md), briefText(card, md));
});

// Only the view and its assets run in Chromium. Responses are deliberately resolved out of order.
const require = createRequire(import.meta.url);
let chromium;
try { ({ chromium } = require("playwright")); } catch {}
test("a private brief waits for visibility and sign-in, discards late results, and clears on logout", {skip: !chromium}, async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage({viewport: {width: 320, height: 700}});
    page.setDefaultTimeout(15000);
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    await page.route("**/*", async r => {
      const url = new URL(r.request().url());
      if (url.origin !== "https://bird.test") return r.abort();
      const p = url.pathname;
      if (p === "/") return r.fulfill({ contentType: "text/html", body: '<div id="conversation" hidden></div>' });
      if (p === "/personal-api.js") return r.fulfill({contentType:"text/javascript", body:`
        export const personalOwner = () => window.owner;
        export const personalRequest = () => new Promise(resolve => window.reads.push(resolve));
      `});
      if (!/^\/[a-z0-9-]+\.(js|css)$/.test(p)) return r.abort();
      const body = await readFile(new URL("../../birds/web/static" + p, import.meta.url));
      await r.fulfill({ body, contentType: p.endsWith(".js") ? "text/javascript" : "text/css" });
    });
    await page.goto("https://bird.test/");
    await page.evaluate(async () => {
      const { state } = await import("/core.js");
      const { attach } = await import("/personal-brief.js");
      const w = {type:"brief", day:"today", tz:"UTC", date:new Date().toISOString().slice(0,10)};
      const turn = {role:"assistant", mode:"server", answer:{widgets:[w]}};
      state.conv = {turns:[turn]};
      state.health = {accounts:true, modes:{server:true}};
      window.reads = [];
      window.respond = (n, sources, available = true) => reads[n]({date:w.date, tz:w.tz, available, sources});
      window.signIn = who => {
        window.owner = who;
        document.dispatchEvent(new CustomEvent("bird:account", {detail:{email:who}}));
      };
      const card = document.createElement("section");
      card.className = "widget-brief";
      card.innerHTML = '<header class="brief-head">Public</header><div class="brief-foot"></div>';
      document.getElementById("conversation").append(card);
      window.mount = () => attach(card, w, turn);
      await window.mount();
    });
    const settle = () => page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))));
    await settle();
    assert.equal(await page.evaluate(() => reads.length), 0);
    await page.evaluate(() => { document.getElementById("conversation").hidden = false; });
    await settle();
    assert.equal(await page.evaluate(() => reads.length), 0);
    await page.evaluate(() => signIn("first@example.test"));
    await page.waitForFunction(() => reads.length === 1);
    await page.evaluate(() => {
      document.dispatchEvent(new Event("bird:personal-changed"));
      respond(1, {});
      respond(0, { gmail: {status:"ok", items:[{title:"Obsolete"}]} });
    });
    await page.locator('[data-act="brief-personal-manage"]').waitFor();
    assert.equal(await page.getByText("Obsolete").count(), 0);
    await page.evaluate(() => {
      document.dispatchEvent(new Event("bird:personal-changed"));
      respond(2, {calendar:{status:"ok",items:[{title:"Private",all_day:true}]}, gmail:{status:"ok",items:[]}});
    });
    await page.getByText("Private", {exact:true}).waitFor();
    await page.waitForFunction(() => getComputedStyle(document.querySelector(".bp-note")).display === "flex");
    await page.emulateMedia({media:"print"});
    assert.equal(await page.locator(".brief-personal").isVisible(), false);
    await page.emulateMedia({media:"screen"});
    await page.evaluate(() => signIn(null));
    assert.equal(await page.locator(".brief-personal").count(), 0);
    await page.evaluate(async () => { signIn("second@example.test"); await window.mount(); });
    await page.waitForFunction(() => reads.length === 4);
    await page.evaluate(() => respond(3, {gmail:{status:"ok", items:[{title:"Inactive"}]}}, false));
    await settle();
    assert.equal(await page.locator(".brief-personal").count(), 0);
    await page.evaluate(() => document.dispatchEvent(new Event("bird:personal-changed")));
    await page.waitForFunction(() => reads.length === 5);
    await page.evaluate(() => {
      signIn("third@example.test");
      respond(4, {gmail:{status:"ok", items:[{title:"Leaked"}]}});
    });
    await settle();
    assert.equal(await page.locator(".brief-personal").count(), 0);
    assert.deepEqual(errors, []);
  } finally { await browser.close(); }
});
