// Local demo only. Real downloads, simulated accounts, Office codes and clipboard.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = new URL(process.env.BIRD_URL || "http://127.0.0.1:9716/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(root.hostname), "Local demo required");
const manifest = "/microsoft365/manifest.xml";
const link = "/api/microsoft365/link";

async function exercise(browser, mobile) {
  const lang = mobile ? "en" : "fr";
  const theme = mobile ? "light" : "dark";
  const viewport = { width: mobile ? 360 : 1280, height: 820 };
  const page = await browser.newPage({ viewport, colorScheme: theme, locale: mobile ? "en-US" : "fr-FR",
    hasTouch: mobile, isMobile: mobile, serviceWorkers: "block", acceptDownloads: true });
  page.setDefaultTimeout(7500);
  const errors = [], downloads = [], links = [];
  await page.addInitScript(()=>{
    Object.defineProperty(navigator,"clipboard",{value:{writeText:async text=>{
      if(window.copyBlocked) throw Error("Clipboard disabled");
      window.copied=text;
    }}});
  });
  let missing = false;
  const activate = loc => mobile ? loc.tap() : loc.press("Enter");
  const modal = page.locator("#office-install[open]");
  const draft = "Brouillon privé · draft left in chat";
  const shot = async name => {
    assert.ok(await modal.evaluate(d => {
      const box = d.getBoundingClientRect();
      return d.scrollWidth <= d.clientWidth + 1 && box.left >= 0 && box.right <= innerWidth + 1 &&
        box.top >= 0 && box.bottom <= innerHeight + 1;
    }), "The dialog should fit the viewport without horizontal scrolling");
    assert.ok(await modal.evaluate(d => d.contains(document.activeElement)), "Focus must stay in the open dialog");
    assert.doesNotMatch(await modal.innerText(), /\b(?:false|null|undefined)\b/);
    if (name === "retry") {
      await page.waitForFunction(() => {
        const dialog = document.querySelector("#office-install");
        const message = dialog.querySelector('[role="status"]').getBoundingClientRect();
        const bounds = dialog.getBoundingClientRect();
        return message.top >= bounds.top && message.bottom <= bounds.bottom + 1;
      });
    }
    if (!process.env.SHOTS) return;
    fs.mkdirSync(process.env.SHOTS, { recursive: true });
    await page.screenshot({ path: path.join(process.env.SHOTS, ["office-install",lang,theme,name].join("-") + ".png") });
  };
  page.on("pageerror", e => errors.push(e.message));
  page.on("download", d => downloads.push(d.suggestedFilename()));
  await page.addInitScript(prefs => localStorage.setItem("bird.prefs", JSON.stringify(prefs)),
    { lang, theme, mode: "server", welcomed: false });
  await page.context().route("**/*", route => {
    const req = route.request(), url = new URL(req.url());
    if (url.origin !== root.origin) {
      errors.push("External request blocked: " + url.origin);
      return route.abort();
    }
    if (url.pathname === link) {
      links.push([req.method(), req.headers()["x-bird-office"]]);
      if (req.postData()?.includes(draft)) errors.push("Draft was sent in sign-in request");
      return route.fulfill({ status: 401, json: { detail: { code: "unauthenticated" } } });
    }
    if (url.pathname === manifest && missing) return route.fulfill({ status: 404, body: "not found" });
    return route.continue();
  });
  await page.goto(new URL("/?office=install", root).href);
  await modal.waitFor();
  assert.equal(new URL(page.url()).search, "");
  assert.equal(await page.locator("dialog[open]").count(), 1);
  await page.getByRole("dialog", { name: mobile ? "Install in Microsoft 365" : "Installer dans Microsoft 365" }).waitFor();
  const privacy = await modal.locator(".oi-privacy").innerText();
  assert.match(privacy, mobile ? /read and write/ : /lecture et écriture/);
  assert.match(privacy, mobile ? /selected text/ : /texte sélectionné/);
  assert.deepEqual(await modal.locator(".oi-apps span").allTextContents(), ["Word", "Excel", "PowerPoint"]);
  const tab=key=>modal.locator('[data-os="'+key+'"]');
  for(const key of ["windows","mac"]){
    await activate(tab(key));
    const name=key==="windows"?"Bird-Windows.zip":"Bird-Mac.zip";
    await shot(key);
    const command=modal.locator("footer textarea");
    const line=await command.inputValue();
    const scriptPath=key==="windows"?"/office/windows.ps1":"/office/mac";
    assert.equal(await modal.locator(".oi-command code").textContent(),"www.askbird.io"+scriptPath);
    assert.ok(await modal.locator(".oi-command").evaluate(el=>el.clientWidth>=el.parentElement.clientWidth-2));
    assert.ok(line.includes("https://www.askbird.io"+scriptPath));
    const script=await page.request.get(root.origin+scriptPath,{maxRedirects:0});
    assert.equal(script.status(),200);
    assert.ok(line.includes(require("node:crypto").createHash("sha256").update(await script.body()).digest("hex")));
    assert.ok(!/[\r\n]/.test(line));
    assert.equal(await command.isVisible(),false);
    const action=modal.getByRole("button",{name:mobile?"Copy command":"Copier la commande"});
    await activate(action);
    await modal.locator('[role=status]').filter({hasText:mobile?"Command copied":"Commande copiée"}).waitFor();
    assert.equal(await page.evaluate(()=>window.copied),line);
    assert.deepEqual(downloads,key==="windows"?[]:["Bird-Windows.zip"]);
    await page.evaluate(()=>window.copyBlocked=true);
    await activate(action);
    await command.waitFor();
    assert.equal(await command.evaluate(el=>el.readOnly && el.selectionEnd-el.selectionStart===el.value.length),true);
    await shot(key+"-manual");
    await page.evaluate(()=>window.copyBlocked=false);
    await activate(modal.locator("footer summary").first());
    await activate(modal.locator("footer summary").last());
    const [archive,response]=await Promise.all([
      page.waitForEvent("download"),page.waitForResponse(root.origin+"/microsoft365/"+key+".zip"),
      activate(modal.locator("footer .btn-outline")),
    ]);
    assert.equal(response.status(),200);
    assert.equal(archive.suggestedFilename(),name);
    const raw=fs.readFileSync(await archive.path());
    assert.deepEqual(raw,await response.body());
    assert.ok(raw.includes(Buffer.from(key==="windows"?"Bird-Windows.ps1":"Bird-Mac.command")));
  }
  await activate(tab("web"));
  assert.equal(await modal.locator("textarea").count(),0);
  await shot("start");
  const download = modal.getByRole("button", { name: mobile ? "Download XML" : "Télécharger le XML" });
  assert.equal(await download.innerText(), mobile ? "Download XML" : "Télécharger le XML");
  const [file, response] = await Promise.all([
    page.waitForEvent("download"), page.waitForResponse(root.origin + manifest), activate(download),
  ]);
  assert.equal(response.status(), 200);
  assert.equal(file.suggestedFilename(), "bird-microsoft365.xml");
  const xml = fs.readFileSync(await file.path(), "utf8");
  assert.equal(xml, await response.text());
  assert.doesNotMatch(xml, /localhost|127\.0\.0\.1/i);
  assert.equal(await page.evaluate(text => new DOMParser().parseFromString(text, "application/xml")
    .getElementsByTagNameNS("*", "SourceLocation")[0]?.getAttribute("DefaultValue"), xml),
    "https://www.askbird.io/microsoft365/");
  await modal.getByText(mobile ? /Download started/ : /Téléchargement lancé/).waitFor();
  const focusBack = async () => {
    await modal.waitFor({ state: "detached" });
    await page.locator(mobile ? "#btn-menu:focus" : "#nav-office:focus").waitFor();
    assert.equal(await page.locator("dialog[open]").count(), 0);
  };
  await page.keyboard.press("Escape");
  await focusBack();

  const input = page.locator("#composer-input");
  await input.fill(draft);
  if (mobile) await page.tap("#btn-menu");
  await activate(page.locator("#nav-office"));
  await modal.waitFor();
  assert.equal(await page.locator("dialog[open]").count(), 1);
  assert.equal(await input.inputValue(), draft);
  await activate(tab("web"));
  missing = true;
  await activate(download);
  await modal.getByText(mobile ? /Could not download/ : /Téléchargement impossible/).waitFor();
  assert.ok(await download.isEnabled());
  await shot("retry");
  const admin = modal.locator("details").filter({ has: page.locator('a[href^="https://admin.microsoft.com/"]') });
  await activate(admin.locator("summary"));
  await admin.locator('a[href="https://admin.microsoft.com/#/Settings/IntegratedApps"]').waitFor();
  const copy = admin.getByRole("button", { name: mobile ? "Copy add-in link" : "Copier le lien du complément" });
  await copy.scrollIntoViewIfNeeded();
  assert.equal(await copy.innerText(), mobile ? "Copy add-in link" : "Copier le lien du complément");
  await shot("admin");
  await activate(admin.locator("summary"));
  assert.deepEqual(links, [], "Installation must not issue an Office sign-in code");
  await activate(modal.getByRole("button", { name: mobile ? "Close" : "Fermer", exact: true }));
  await focusBack();
  assert.equal(await input.inputValue(), draft);
  assert.deepEqual(downloads, ["Bird-Windows.zip","Bird-Mac.zip","bird-microsoft365.xml"]);
  assert.deepEqual(errors, []);
  await page.close();
  console.log("Office install", viewport.width, lang, theme, "download, 404, draft and focus passed");
}


async function pairing(browser, mobile) {
  const lang = mobile ? "en" : "fr", theme = mobile ? "dark" : "light";
  const viewport = { width: mobile ? 320 : 1280, height: mobile ? 568 : 800 };
  const page = await browser.newPage({ viewport, locale: lang, colorScheme: theme,
    hasTouch: mobile, isMobile: mobile, serviceWorkers: "block" });
  page.setDefaultTimeout(7500);
  await page.clock.install();
  await page.addInitScript(prefs => {
    localStorage.setItem("bird.prefs", JSON.stringify(prefs));
    Object.defineProperty(navigator, "clipboard", {value: {writeText: async value => {
      if (window.blocked) throw Error();
      window.copied = value;
    }}});
  }, { lang, theme, mode: "server", welcomed: false });
  const errors = [], draft = "Unsent draft from chat";
  const code = "bo1_" + "FAKE-Office_TEST".repeat(12) + "." + "x".repeat(43);
  const account = { email: "office-test@example.invalid" };
  let member = true, requests = 0, error = 0, pending, release;
  page.on("pageerror", e => errors.push(e.message));
  await page.context().route("**/*", async route => {
    const req = route.request(), url = new URL(req.url());
    const sent = JSON.stringify([req.url(), req.headers(), req.postData()]);
    if (url.origin !== root.origin || sent.includes(code) || sent.includes(draft)) {
      errors.push("External request, leaked code or sent draft");
      return route.abort();
    }
    if (url.pathname === "/api/health") {
      const health = await (await route.fetch()).json();
      return route.fulfill({ json: { ...health, accounts:true, auth:{email:true, sso:["google"]},
        modes:{server:true}, default_mode:"server", models_off:mobile, model_state: mobile ? "off" : "ready" } });
    }
    if (url.pathname === "/api/auth/start") return route.fulfill({ json: {ok:true} });
    if (url.pathname === "/api/auth/verify") {
      member = true;
      return route.fulfill({ json: {account} });
    }
    if (url.pathname === "/api/auth/me")
      return route.fulfill({ json: { enabled:true, account: member ? account : null,
        workspace:{ask:true, sync:{available:true}} } });
    if (url.pathname === "/api/auth/sso/google") {
      assert.equal(url.searchParams.get("next"), "/?office=1");
      member = true;
      return route.fulfill({ status:302, headers:{location:"/?office=1&signin=ok"} });
    }
    if (url.pathname !== link) return route.continue();
    assert.equal(req.method(), "POST");
    assert.equal(req.headers()["x-bird-office"], "1");
    assert.equal(req.postData(), null);
    requests++;
    if (pending) await pending;
    if (!member) return route.fulfill({status:401, json:{}});
    if (error === 1) return route.fulfill({status:503, json:{}});
    return route.fulfill({json: {code: error ? "invalid" : code, expires_in:900}});
  });
  const activate = loc => mobile ? loc.tap() : loc.press("Enter");
  const modal = page.getByRole("dialog",{name:mobile?"Bird code for Office":"Code Bird pour Office"});
  const field = modal.getByRole("textbox"), status = modal.getByRole("status");
  const button = name => modal.getByRole("button",{name,exact:true});
  const copy = button(mobile?"Copy":"Copier"), retry = button(mobile?"Try again":"Réessayer");
  const signin = button(mobile?"Sign in":"Se connecter");
  const url = new URL("/?office=1", root).href;
  const shot = async name => {
    assert.equal(new URL(page.url()).search, "");
    assert.equal(await page.locator("dialog[open]").count(), 1);
    assert.equal(await modal.locator("details, ol, a, .oi-switch").count(), 0);
    assert.ok(await modal.evaluate(d => {
      const box = d.getBoundingClientRect();
      return d.contains(document.activeElement) && d.scrollWidth <= d.clientWidth + 1 &&
        box.left >= 0 && box.right <= innerWidth + 1 && box.top >= 0 && box.bottom <= innerHeight + 1;
    }));
    if (process.env.SHOTS) await page.screenshot({animations:"disabled",path:path.join(process.env.SHOTS,"code-"+lang+"-"+name+".png")});
  };
  const selected = () => field.evaluate(el => el.readOnly && el.selectionStart === 0 && el.selectionEnd === el.value.length);
  const start = async name => {
    await copy.waitFor();
    assert.equal(await field.inputValue(), code);
    assert.equal(await page.evaluate(()=>window.copied), undefined);
    assert.match(await status.innerText(), /15 min/);
    await shot(name);
  };
  await page.goto(url);
  await start("ready");
  await (mobile ? field.tap() : field.click());
  assert.ok(await selected());
  await page.evaluate(()=>window.blocked=true);
  await activate(copy);
  await status.filter({hasText:mobile?"selected code":"code sélectionné"}).waitFor();
  assert.ok(await selected());
  await shot("manual");
  await page.evaluate(()=>window.blocked=false);
  await activate(copy);
  await status.filter({hasText:mobile?"Code copied":"Code copié"}).waitFor();
  assert.equal(await page.evaluate(()=>window.copied), code);
  assert.equal(requests, 1);
  assert.ok(!await page.evaluate(value=>JSON.stringify([localStorage,sessionStorage]).includes(value), code));
  await shot("copied");
  await page.clock.fastForward(901000);
  const renew = button(mobile?"New code":"Nouveau code");
  await renew.waitFor();
  assert.equal(await field.count(), 0);
  error = 1;
  await activate(renew);
  await retry.waitFor();
  await shot("retry");
  error = 2;
  await activate(retry);
  await retry.waitFor();
  assert.equal(await field.count(), 0);
  error = 0;
  await activate(retry);
  await copy.waitFor();
  assert.equal(requests,4);
  await page.keyboard.press("Escape");
  await modal.waitFor({state:"detached"});
  await page.locator(mobile?"#btn-menu:focus":"#nav-office:focus").waitFor();
  pending = new Promise(resolve=>release=resolve);
  await Promise.all([page.waitForRequest(root.origin+link), page.goto(url)]);
  await activate(button(mobile?"Close":"Fermer"));
  release();
  pending = null;
  await modal.waitFor({state:"detached"});
  assert.equal(await page.evaluate(()=>window.copied), undefined);

  member = false;
  await page.goto(url);
  await signin.waitFor();
  await shot("signin");
  // A chat draft may already be loaded in the page behind the dialog.
  await page.locator("#composer-input").evaluate((el,value)=>{el.value=value},draft);
  await activate(signin);
  await page.locator("#account-panel[open]").waitFor();
  assert.equal(await page.locator("dialog[open]").count(),1);
  if (mobile) await activate(page.locator("#acct-sso-google-panel"));
  else {
    await page.fill("#acct-email-panel",account.email);
    await page.press("#acct-email-panel","Enter");
    await page.fill("#acct-code-panel","123456");
  }
  await start("after-signin");
  assert.equal(await page.inputValue("#composer-input"),draft);
  assert.equal(requests,7);
  assert.deepEqual(errors,[]);
  await page.close();
  console.log("Office code",viewport.width,lang,theme,"copy, expiry, retry, cancellation, sign-in and draft passed");
}

(async () => {
  const executablePath = process.env.BROWSER_PATH || (fs.existsSync("/usr/bin/chromium") ? "/usr/bin/chromium" : undefined);
  const browser = await chromium.launch({ executablePath });
  try {
    await pairing(browser, false);
    await pairing(browser, true);
    await exercise(browser, false);
    await exercise(browser, true);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
