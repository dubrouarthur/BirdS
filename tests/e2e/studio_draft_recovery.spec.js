// Local demo with simulated model responses and a synthetic account for publication.
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require("playwright");

const base = new URL(process.env.BIRD_URL || "http://127.0.0.1:9241/");
assert.ok(["127.0.0.1", "localhost", "[::1]"].includes(base.hostname), "Local demo only");

async function check(browser, lang, width, account = false) {
  const fr = lang === "fr", mobile = width === 360;
  const page = await browser.newPage({ locale: lang, isMobile: mobile, hasTouch: mobile,
    viewport: { width, height: mobile ? 780 : 960 }, colorScheme: fr ? "light" : "dark", serviceWorkers: "block" });
  page.setDefaultTimeout(9000);
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.route("**/*", r => {
    const url = new URL(r.request().url());
    if (url.origin === base.origin || ["data:", "blob:"].includes(url.protocol)) return r.continue();
    errors.push("external request");
    return r.abort();
  });
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({lang, welcomed: true})), lang);
  if (account) await page.route("**/api/studio?library=1", async r => {
    const info = await (await r.fetch()).json();
    await r.fulfill({ json: { ...info, storage: "account", library: { agents: [], skills: [], servers: [] } } });
  });
  await page.goto(base.href);
  await page.waitForSelector("#composer-input");
  const act = selector => mobile ? page.tap(selector) : page.click(selector);
  if (mobile) await act("#btn-menu");
  await act("#nav-studio");
  if (account) {
    await publication(page, act, lang);
    assert.deepEqual(errors, []);
    await page.close();
    return;
  }
  await act('.sd-tpl-btn[data-template="minutes"]');
  const name = fr ? "Réunions du lundi" : "Monday meetings";
  const manual = fr ? "Garde les décisions et les dates." : "Keep decisions and dates.";
  const request = fr ? "Ajoute un résumé." : "Add a summary.";
  const accepted = fr ? "Commence par un résumé." : "Start with a summary.";
  const refine = page.locator("#sd-refine");
  const gap = await page.locator(".sd-jumps").evaluate(nav => {
    const shadow = getComputedStyle(nav).boxShadow.match(/-?[\d.]+px/g);
    const top = nav.getBoundingClientRect().top + Math.min(0, parseFloat(shadow?.[1]) || 0);
    return top - document.querySelector(".sd-refine").getBoundingClientRect().bottom;
  });
  assert.ok(gap >= 3, "The navigation hides the Improve control or its focus ring, gap " + gap);
  const notice = page.locator('#toasts [data-scope="studio"]');
  let calls = 0;
  async function pending() {
    let release;
    const gate = new Promise(resolve => { release = resolve; });
    const url = "**/api/studio/draft";
    await page.route(url, async r => {
      calls++;
      await r.fulfill(await gate);
    }, { times: 1 });
    const sent = page.waitForRequest(url);
    await refine.fill(request);
    const button = await page.locator("#sd-refine-go").elementHandle();
    if (mobile) await act("#sd-refine-go");
    else await refine.press("Enter");
    const { current } = (await sent).postDataJSON();
    return async (reply = { json: { source:"model", agent:{...current, instructions:accepted} } }) => {
      const response = page.waitForResponse(url);
      release(reply);
      await (await response).finished();
      // A redraw or navigation creates a different button with the same id.
      await page.waitForFunction(btn => !btn.hasAttribute("data-busy"), button);
      await button.dispose();
    };
  }

  // Changing either field invalidates the whole proposal. Don't steal focus, clear or auto-resend the request.
  for (const [selector, value] of [["#sd-name", name], ["#sd-instructions", manual]]) {
    const respond = await pending();
    await page.fill(selector, value);
    await respond();
    assert.equal(await page.inputValue(selector), value);
    assert.equal(await refine.inputValue(), request);
    assert.equal(await page.evaluate(() => document.activeElement.id), selector.slice(1));
    assert.match(await notice.innerText(), fr ? /Relancez/ : /Improve again/);
  }
  assert.equal(calls, 2);
  await notice.evaluate(el => Promise.all(el.getAnimations().map(a => a.finished)));
  if (process.env.SHOTS) await page.screenshot({path: path.join(process.env.SHOTS, "studio-conflict-" + lang + ".png")});
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  await page.reload();
  await page.waitForSelector("#sd-instructions");
  assert.equal(await page.inputValue("#sd-name"), name);
  assert.equal(await page.inputValue("#sd-instructions"), manual);

  // An incomplete success must not replace even a single field.
  const incomplete = await pending();
  await incomplete({ json: { agent: { name:"Partial" } } });
  assert.equal(await page.inputValue("#sd-name"), name);
  assert.equal(await page.inputValue("#sd-instructions"), manual);
  assert.equal(await refine.inputValue(), request);
  await notice.filter({hasText: fr ? /Réessayez/ : /Try again/}).waitFor();

  const stale = await pending();
  await refine.fill(request + " ");
  await stale({ status:422, json: {detail:{code:"draft_unchanged"}} });
  assert.equal(await refine.inputValue(), request + " ");
  assert.equal(await page.locator("#sd-ai-close").count(), 0);

  // A new request based on the actual draft succeeds normally.
  const valid = await pending();
  await valid();
  assert.equal(await page.inputValue("#sd-instructions"), accepted);
  assert.equal(await refine.inputValue(), "");
  assert.equal(await page.inputValue("#sd-name"), name);

  const other = await pending();
  await act(".sd-back");
  await act("#sd-new");
  await page.fill("#sd-name", "Other");
  await other();
  assert.equal(await page.inputValue("#sd-name"), "Other");
  assert.equal(await page.inputValue("#sd-instructions"), "");
  assert.equal(calls, 6);
  assert.deepEqual(errors, []);
  await page.close();
  console.log("Studio", lang, width, "manual changes, draft recovery, incomplete reply, retry and navigation OK");
}

async function publication(page, act, lang) {
  const fr = lang === "fr";
  await page.locator("#sd-where").filter({ hasText: fr ? /Compte Bird/ : /Bird account/ }).waitFor();
  await act('.sd-tpl-btn[data-template="blank"]');
  await page.fill("#sd-name", "Agent A");
  await page.fill("#sd-instructions", "A1");
  const endpoint = "**/api/studio/agents/*";
  // A successful status without the saved object or version must leave a retryable draft.
  for (const reply of [() => ({ version: 1 }), agent => ({ agent, version: null })]) {
    await page.route(endpoint, r => r.fulfill({ json: reply(r.request().postDataJSON().agent) }), { times: 1 });
    const response = page.waitForResponse(endpoint);
    await act("#sd-save");
    await (await response).finished();
    await page.waitForSelector("#sd-save:not([data-busy])");
    assert.equal(await page.textContent("#sd-test-status"), "");
    assert.equal(await page.inputValue("#sd-instructions"), "A1");
    assert.match(await page.textContent("#sd-save .sd-publish-long"), /1/);
    await page.locator('#toasts [data-scope="studio"]').filter({ hasText: fr ? /Réessayez/ : /Try again/ }).waitFor();
  }
  await act(".sd-back");
  assert.equal(await page.locator('#toasts .toast-error[data-scope="studio"]').count(), 0);
  assert.equal(await page.locator(".sd-card:not(.is-draft):not(.sd-card-new)").count(), 0);
  await act(".sd-card.is-draft .sd-card-link");
  assert.equal(await page.inputValue("#sd-instructions"), "A1");
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  await page.route(endpoint, async r => {
    await gate;
    await r.fulfill({ json: { agent: r.request().postDataJSON().agent, version: 1 } });
  }, { times: 1 });
  const sent = page.waitForRequest(endpoint);
  const button = await page.locator("#sd-save").elementHandle();
  await act(fr ? "#sd-save" : "#sd-use");
  const { agent } = (await sent).postDataJSON();
  assert.equal(agent.instructions, "A1");
  await page.fill("#sd-instructions", "A2");
  await act(".sd-back");
  await act("#sd-new");
  await page.fill("#sd-name", "Agent B");
  await page.fill("#sd-instructions", "B1");
  const url = page.url();
  release();
  await page.waitForFunction(btn => !btn.hasAttribute("data-busy"), button);
  await button.dispose();
  assert.equal(page.url(), url);
  assert.equal(await page.evaluate(() => document.activeElement.id), "sd-instructions");
  assert.equal(await page.textContent("#sd-test-status"), "");
  assert.match(await page.textContent("#sd-save .sd-publish-long"), /1/);
  assert.equal(await page.inputValue("#sd-instructions"), "B1");
  if (process.env.SHOTS) await page.screenshot({ path: path.join(process.env.SHOTS, "studio-publish-" + lang + ".png") });

  // Deleting and undoing the second draft must restore only that draft.
  await act(".sd-back");
  await act(".sd-card.is-draft .sd-more");
  await act('.sd-pop-item[data-act="delete-draft"]');
  await act('#toasts [data-scope="studio"] .toast-action');
  for (const [label, instructions, next] of [["A", "A2", 2], ["B", "B1", 1]]) {
    await page.getByRole("button", { name: "Agent " + label, exact: true }).click();
    assert.equal(await page.inputValue("#sd-name"), "Agent " + label);
    assert.equal(await page.inputValue("#sd-instructions"), instructions);
    assert.ok((await page.textContent("#sd-save .sd-publish-long")).includes(String(next)));
    assert.equal(await page.locator("#sd-stale-mine").count(), 0);
    await act(".sd-back");
  }
  console.log("Studio", lang, "late publish, editor isolation and undo OK");
}

(async () => {
  const browser = await chromium.launch();
  try {
    await check(browser, "fr", 1280);
    await check(browser, "en", 360);
    await check(browser, "fr", 1280, true);
    await check(browser, "en", 360, true);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
