// BIRD_URL=http://127.0.0.1:9411/ node tests/e2e/chat_image_edit.spec.js
// Local demo. Synthetic image cards and JPEGs only. No model or image provider is called.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");

const base = process.env.BIRD_URL || "http://127.0.0.1:9411/";
const name = n => `bird-image-00112233-v${n}.jpg`;
function answer(version, jpeg) {
  const title = version === 1 ? "Festival d’été" : "Summer Festival";
  const widget = {
    type: "image", v: 1, state: "ok", id: "00112233", file: name(version), version, title,
    width: 900, height: 900, aspect: "square", alt: title, prompt: "Summer poster", source: {},
    history: Array.from({length: version-1}, (_, i) => ({version:i+1, file:name(i+1), title:"Festival d’été"})),
    left: 0, limit: 1, resets: Math.floor(Date.now() / 1000) + 3600,
  };
  return {
    type: "answer", content: title, stop_reason: "answer", widgets: [widget],
    files: [{ name: name(version), mime: "image/jpeg", data: jpeg, size: Buffer.from(jpeg, "base64").length }],
  };
}

async function scenario(browser, lang, typed = false, source = "", scene = false) {
  const phone = lang === "fr";
  const p = await browser.newPage({ viewport: phone ? { width: 360, height: 780 } : { width: 1280, height: 840 },
    isMobile: phone, hasTouch: phone, colorScheme: phone ? "light" : "dark" });
  const errors = [], sent = [], external = [];
  p.setDefaultTimeout(12000);
  p.on("pageerror", e => errors.push(e.message));
  await p.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true })), lang);
  await p.route("**/*", route => {
    const url = new URL(route.request().url());
    if (url.origin === new URL(base).origin || ["blob:", "data:"].includes(url.protocol)) return route.continue();
    external.push(url.origin);
    return route.abort();
  });
  // Only the local demo needs the image tool enabled. A deployed build must advertise it itself.
  if (["localhost", "127.0.0.1", "[::1]"].includes(new URL(base).hostname)) await p.route("**/api/health*", async route => {
    const res = await route.fetch();
    const data = await res.json();
    data.tools = [...data.tools, "generate_image"];
    // Both a direct edit and the message typed after a failed edit use the chat's server mode.
    Object.assign(data,{modes:{server:true},default_mode:"server",images_modes:{server:true},
      model_label:"Bird 35B",model_state:"ready",model_choice:false,
      models:[{id:"bird-35b",label:"Bird 35B",default:true,available:true,caps:{images:"native"}}]});
    await route.fulfill({ response: res, json: data });
  });
  const health = p.waitForResponse(r => r.url().includes("/api/health"));
  await p.goto(base);
  assert.ok((await (await health).json()).tools.includes("generate_image"));
  const jpeg = await p.evaluate(() => {
    const c = document.createElement("canvas");
    c.width = c.height = 900;
    const g = c.getContext("2d");
    g.fillStyle = "#bdf2e0"; g.fillRect(0, 0, 900, 900);
    g.fillStyle = "#fc7b58"; g.beginPath(); g.arc(480, 520, 286, 0, 7); g.fill();
    g.fillStyle = "#1f355a"; g.font = "bold 92px sans-serif"; g.fillText("Festival d’été", 50, 180);
    return c.toDataURL("image/jpeg").split(",")[1];
  });
  const first = Buffer.concat([Buffer.from(jpeg, "base64"), Buffer.alloc(360000, 1)]).toString("base64");
  const third = Buffer.concat([Buffer.from(jpeg, "base64"), Buffer.from("version3")]).toString("base64");
  await p.route("**/api/chat", route => {
    sent.push(route.request().postDataJSON());
    const turn = sent.length === 1 ? answer(1, first) : sent.length === 2 ? answer(2, jpeg) :
      scene && sent.length === 3 ? answer(3, third) :
      typed && !scene ? answer(3, "QUJD") : // valid base64 but the picture cannot be decoded
      { type: "answer", content: "OK", stop_reason: "answer" };
    if (!typed && sent.length === 1) turn.files.push({ name: "annexe.txt", data: "QUJD", size: 3, mime: "text/plain" });
    const body = [turn, { type: "final", pending: [] }, { type: "done" }].map(e => `data: ${JSON.stringify(e)}\n\n`).join("");
    return route.fulfill({ contentType: "text/event-stream", body });
  });
  if (source) {
    const text = "fais un rendu ultra realiste de cette personne assise a un café a paris :";
    await p.fill("#composer-input", text);
    if (source === "paste") {
      // Exercise the real composer paste handler with a synthetic clipboard only.
      assert.equal(await p.locator("#composer-input").evaluate(async el => {
        const c = document.createElement("canvas");
        c.width = 920; c.height = 640;
        const g = c.getContext("2d");
        g.fillStyle = "#1f355a"; g.fillRect(0, 0, c.width, c.height);
        const blob = await new Promise(resolve => c.toBlob(resolve, "image/png"));
        const clipboardData = new DataTransfer();
        clipboardData.items.add(new File([blob], "image.png", { type: blob.type }));
        return !el.dispatchEvent(new ClipboardEvent("paste", { bubbles: true, cancelable: true, clipboardData }));
      }), true);
    } else {
      await p.setInputFiles("#file-input", { name: "image.jpg", mimeType: "image/jpeg", buffer: Buffer.from(jpeg, "base64") });
    }
    await p.locator(".att-tray .att-card img").waitFor();
    await p.click("#btn-send");
    await p.locator(".image-picture").waitFor();
    assert.equal(sent.length, 1);
    assert.equal(sent[0].messages.at(-1).content, text);
    assert.equal(sent[0].images?.length, 1);
    const [image] = sent[0].images;
    assert.equal(image.name, source === "paste" ? "image.png" : "image.jpg");
    assert.ok(image.url.startsWith("data:image/jpeg;base64,"));
    const size = await p.evaluate(async url => {
      const bitmap = await createImageBitmap(new Blob([Uint8Array.from(atob(url.split(",")[1]), c => c.charCodeAt(0))]));
      return [bitmap.width, bitmap.height];
    }, image.url);
    assert.deepEqual(size, source === "paste" ? [920, 640] : [900, 900]);
    assert.equal(sent[0].made, undefined);
    assert.deepEqual(sent[0].attachments, []);
    assert.deepEqual(errors, []);
    assert.deepEqual(external, []);
    console.log(lang, source, "one full-size reference, no duplicate made file");
    await p.close();
    return;
  }
  await p.setInputFiles("#file-input", [
    { name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("Excluded private file") },
    { name: "poster.jpg", mimeType: "image/jpeg", buffer: Buffer.from(jpeg, "base64") },
  ]);
  await p.locator(".att-tray .att-card").nth(1).waitFor();
  await p.fill("#composer-input", "Création originale");
  await p.click("#btn-send");
  const cards = p.locator('.widget-image[data-state="ok"]');
  const dialog = p.locator(".image-edit");
  const submit = dialog.locator('[data-act="image-submit"]');
  await cards.first().locator(".image-picture").waitFor();
  await p.waitForFunction(() => document.querySelector(".image-picture")?.naturalWidth > 0);
  const fileCard = version => p.locator('.file-card[data-file="' + name(version) + '"]');
  await fileCard(1).waitFor({state:"detached"});
  const download = p.waitForEvent("download");
  await cards.first().locator('[data-act="image-download"]').click();
  assert.match((await download).suggestedFilename(), /\.jpg$/);
  if (!typed) await p.locator('.file-card[data-file="annexe.txt"] .card-dl').waitFor();
  assert.match(await cards.first().innerText(), phone ? /image du jour/ : /image for today/);
  assert.match(await cards.first().innerText(), /Word.*PowerPoint.*\d\d:\d\d/);
  assert.equal(await p.locator("#image-edit-css").count(), 0);
  if(typed){
    const edit = async (version,words,bytes)=>{
      await p.fill("#composer-input",words);
      if (scene && version === 2 && process.env.SHOTS)
        await p.screenshot({path:path.join(process.env.SHOTS,"scene-request-"+lang+".png")});
      await p.click("#btn-send");
      await p.waitForFunction(n=>document.querySelectorAll(".turn-user").length===n && !document.querySelector("#conversation.is-busy"),version+1);
      const body=sent[version];
      assert.deepEqual(body?.messages,[{role:"user",content:words}]);
      assert.deepEqual(body.made,[{name:name(version),content:bytes,turn:2*version-1}]);
      assert.equal(body.images,undefined);
      assert.deepEqual(body.attachments,[]);
    };
    await edit(1,phone?"dans un style wes anderson":"in the style of Wes Anderson",first);
    await cards.nth(1).waitFor();
    await p.reload();
    await cards.nth(1).locator(".image-picture").waitFor();
    await fileCard(2).waitFor({state:"detached"});
    if (scene) {
      await edit(2, phone ? "elle bois un café et s'est fait un maquillage violet , elle dis que cest parce quelle a le teint jaune" :
        "She is drinking coffee and wearing purple makeup.", jpeg);
      await cards.nth(2).locator(".image-picture").waitFor();
      await p.reload();
      await cards.nth(2).locator(".image-picture").waitFor();
      const request = phone ? "Retouche l’image originale en aquarelle." : "Edit the original image, in watercolor.";
      await p.fill("#composer-input",request);
      if (process.env.SHOTS) await p.screenshot({path:path.join(process.env.SHOTS,"scene-"+lang+".png")});
      await p.click("#btn-send");
      await p.waitForFunction(()=>document.querySelectorAll(".turn-user").length===4 && !document.querySelector("#conversation.is-busy"));
      assert.deepEqual(sent[3].messages,[{role:"user",content:request}]);
      assert.deepEqual(sent[3].images,[{name:name(1), url:"data:image/jpeg;base64,"+first}]);
      assert.equal(sent[3].made,undefined);
      assert.deepEqual(sent[3].attachments,[]);
      // The last request has no image output. A fresh edit must still target v1, not v3.
      await p.reload();
      await cards.nth(2).locator(".image-picture").waitFor();
      assert.equal(sent.length,4);
      const next = phone ? "En aquarelle" : "She is wearing a jacket";
      await p.fill("#composer-input",next);
      await p.click("#btn-send");
      await p.waitForFunction(()=>document.querySelectorAll(".turn-user").length===5 && !document.querySelector("#conversation.is-busy"));
      assert.equal(sent.length,5);
      assert.deepEqual(sent[4].images,sent[3].images);
      assert.equal(sent[4].made,undefined);
      assert.deepEqual(sent[4].attachments,[]);
      assert.deepEqual(sent[4].messages,[{role:"user",content:(phone ? "Retouche cette image. " : "Edit this image. ")+next}]);
      const shown = await p.locator(".turn-user").last().innerText();
      assert.ok(shown.includes(next));
      assert.doesNotMatch(shown,/Retouche cette image\.|Edit this image\./);
      // An older generated version is still available after reload. Retry only that version.
      await p.reload();
      const retry = p.locator('.turn-bird [data-act="regenerate"]').last();
      if (phone) await retry.tap(); else await retry.press("Enter");
      await p.waitForFunction(() => document.querySelector('.turn-bird .cx-pager[data-versions="2/2"]') &&
        !document.querySelector("#conversation.is-busy"));
      assert.equal(sent.length,6);
      assert.deepEqual(sent[5].images,sent[3].images);
      assert.equal(sent[5].made,undefined);
      assert.deepEqual(sent[5].attachments,[]);
      assert.deepEqual(errors,[]);
      assert.deepEqual(external,[]);
      console.log(lang,"typed style → reload → scene from v2 → reload → explicit original v1 only");
      await p.close();
      return;
    }
    await edit(2,phone?"en aquarelle":"in watercolor",jpeg);
    await p.locator('.widget-image[data-state="gone"]').waitFor();
    await fileCard(3).locator(".card-dl").waitFor();
    assert.equal(await fileCard(1).count(),0);
    assert.deepEqual(errors,[]);
    assert.deepEqual(external,[]);
    console.log(lang,"typed style → latest JPEG, reload → version 2, no upload or notes");
    await p.close();
    return;
  }
  await p.fill("#composer-input", "Mon brouillon");
  await cards.first().locator('[data-act="image-edit"]').click();
  await dialog.waitFor();
  assert.equal(await submit.isDisabled(), true);
  await dialog.locator(".image-presets button").first().click();
  await p.waitForFunction(() => document.querySelector(".image-source img")?.naturalWidth === 900);
  if (process.env.SHOTS) await p.screenshot({ path: path.join(process.env.SHOTS, `edit-${lang}.png`) });
  assert.equal(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth + 1), true);
  assert.equal(sent.length, 1);
  await submit.click();
  await cards.nth(1).waitFor();
  assert.equal(sent.length, 2);
  assert.equal(sent[1].messages.length, 1);
  assert.match(sent[1].messages[0].content, phone ? /^Retouche cette image.*anglais/ : /^Edit this image.*English/);
  assert.equal(sent[1].made?.[0]?.content, first);
  assert.equal(sent[1].made.length, 1);
  assert.equal(sent[1].images, undefined);
  assert.deepEqual(sent[1].attachments, []);
  assert.equal(await p.inputValue("#composer-input"), "Mon brouillon");
  await cards.nth(1).locator('[data-act="image-versions"]').click();
  await cards.nth(1).locator('[data-act="image-restore"]').click();
  await dialog.waitFor();
  assert.match(await dialog.innerText(), /Version 1/);
  await dialog.locator("textarea").fill("Ajoute une étoile.");
  await submit.click();
  await p.waitForFunction(() => document.querySelectorAll(".turn-user").length === 3 && !document.querySelector("#conversation.is-busy"));
  assert.equal(sent[2].images?.[0]?.url, "data:image/jpeg;base64," + first);
  assert.equal(sent[2].made, undefined);
  await p.locator('[data-act="photo-edit"]').first().click();
  await dialog.locator(".image-presets button").nth(1).click();
  await p.keyboard.press("Escape");
  assert.equal(sent.length, 3);
  assert.equal(await p.inputValue("#composer-input"), "Mon brouillon");
  await p.locator('[data-act="photo-edit"]').first().click();
  await dialog.locator(".image-presets button").nth(1).click();
  await submit.click();
  await p.waitForFunction(() => document.querySelectorAll(".turn-user").length === 4 && !document.querySelector("#conversation.is-busy"));
  assert.equal(sent.length, 4);
  assert.deepEqual(sent[3].images, sent[0].images);
  assert.deepEqual(sent[3].attachments, []);
  assert.match(sent[3].messages[0].content, phone ? /dessin animé/ : /cartoon/);
  await p.reload();
  await cards.first().locator(".image-picture").waitFor();
  const last = p.locator(".turn-bird").last(), retry = last.locator('[data-act="regenerate"]');
  const press = el => phone ? el.tap() : el.press("Enter");
  const previous = await last.innerText();
  await p.fill("#composer-input", "Mon brouillon");
  await press(retry);
  const notice = p.locator("#toasts .toast").filter({ hasText: phone ? /Joignez/ : /Reattach/ }).last();
  await notice.waitFor();
  await notice.evaluate(el => Promise.all(el.getAnimations().map(animation => animation.finished)));
  if (process.env.SHOTS) await p.screenshot({path:path.join(process.env.SHOTS,"retry-missing-" + lang + ".png")});
  assert.equal(await last.innerText(), previous);
  assert.equal(await p.inputValue("#composer-input"), "Mon brouillon");
  assert.equal(sent.length, 4);
  const choose = async () => {
    const button = p.getByRole("button", {name: phone ? "Joindre l’image" : "Attach image", exact: true});
    assert.equal(await button.count(), 1);
    const picked = p.waitForEvent("filechooser");
    await press(button);
    return picked;
  };
  // Cancelling the system picker must leave the previous answer and the composer alone.
  if (!phone) assert.equal(await notice.locator("button").evaluate(el => document.activeElement === el), true);
  await (await choose()).setFiles([]);
  assert.equal(await dialog.count(), 0);
  assert.equal(await last.innerText(), previous);
  assert.equal(await p.inputValue("#composer-input"), "Mon brouillon");
  // The upload is gone after reload. Keep both drafts, without inventing a new version.
  const edit = p.locator('.turn-user [data-act="edit"]').last();
  await press(edit);
  const field = p.locator(".cx-edit-input");
  const changed = phone ? "Floute le fond de ma photo." : "Blur my photo’s background.";
  await field.fill(changed);
  await p.context().setOffline(true);
  const offline = p.locator("#toasts .toast").filter({ hasText: phone ? /Hors ligne/ : /Offline/ });
  await offline.waitFor();
  await press(p.locator('[data-act="edit-send"]'));
  if (process.env.SHOTS) await p.screenshot({path:path.join(process.env.SHOTS,"edit-offline-" + lang + ".png"), animations:"disabled"});
  assert.equal(await field.count(), 1);
  assert.equal(await field.inputValue(), changed);
  await p.context().setOffline(false);
  await offline.waitFor({state:"detached"});
  await press(p.locator('[data-act="edit-send"]'));
  await notice.waitFor();
  await notice.evaluate(el => Promise.all(el.getAnimations().map(animation => animation.finished)));
  if (process.env.SHOTS) await p.screenshot({path:path.join(process.env.SHOTS,"edit-missing-" + lang + ".png")});
  assert.equal(await field.inputValue(), changed);
  assert.equal(await p.inputValue("#composer-input"), "Mon brouillon");
  assert.equal(sent.length, 4);
  const replacement = {
    name: "new-photo.jpg", mimeType: "image/jpeg",
    buffer: Buffer.from(await p.evaluate(() => {
      const c = document.createElement("canvas");
      c.width = 960; c.height = 620;
      const g = c.getContext("2d");
      g.fillStyle = "#51678e"; g.fillRect(0, 0, 960, 620);
      g.fillStyle = "#f9c798"; g.beginPath(); g.arc(540, 310, 210, 0, 7); g.fill();
      return c.toDataURL("image/jpeg").split(",")[1];
    }), "base64"),
  };
  const preview = async text => {
    const before = sent.length;
    const chooser = await choose();
    await chooser.setFiles(replacement);
    await dialog.waitFor();
    await p.waitForFunction(() => document.querySelector(".image-source img")?.naturalWidth === 960);
    assert.equal(await dialog.locator("textarea").inputValue(), text);
    assert.match(await dialog.innerText(), phone ? /Nouvelle demande/ : /New request/);
    assert.equal(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth + 1), true);
    assert.equal(await submit.isEnabled(), !!text);
    assert.equal(sent.length, before);
  };
  await preview(changed);
  if (process.env.SHOTS) await p.screenshot({path:path.join(process.env.SHOTS,"reattach-" + lang + ".png"), animations:"disabled"});
  if (phone) await dialog.locator("footer .btn-ghost").tap(); else await p.keyboard.press("Escape");
  await dialog.waitFor({state:"detached"});
  assert.equal(await field.inputValue(), changed);
  assert.equal(await p.inputValue("#composer-input"), "Mon brouillon");
  assert.equal(sent.length, 4);
  if (phone) await p.locator('[data-act="edit-cancel"]').tap(); else await field.press("Escape");
  assert.equal(await edit.evaluate(el => document.activeElement === el), true);
  assert.equal(await last.innerText(), previous);
  await p.locator('[data-act="photo-edit"]').first().click();
  await notice.waitFor();
  await preview("");
  await p.keyboard.press("Escape");
  await dialog.waitFor({state:"detached"});
  const draft = phone ? "Améliore cette photo" : "Improve this photo";
  await p.fill("#composer-input",draft);
  await p.click("#btn-send");
  const lost = p.locator("#toasts .toast").filter({ hasText: phone ? /Joignez de nouveau l’image d’origine\./ :
    /Reattach the original picture\./ });
  await lost.waitFor();
  await lost.evaluate(el => Promise.all(el.getAnimations().map(animation => animation.finished)));
  if (process.env.SHOTS) await p.screenshot({path: path.join(process.env.SHOTS,"expired-" + lang + ".png")});
  assert.equal(await p.inputValue("#composer-input"),draft);
  assert.equal(sent.length, 4);
  await p.fill("#composer-input", "Brouillon privé");
  await preview(draft);
  if (phone) await submit.tap(); else await dialog.locator("textarea").press("Control+Enter");
  await p.waitForFunction(() => document.querySelectorAll(".turn-user").length === 5 && !document.querySelector("#conversation.is-busy"));
  assert.equal(await p.inputValue("#composer-input"), "Brouillon privé");
  assert.equal(sent.length, 5);
  assert.equal(sent[4].images.length, 1);
  assert.equal(sent[4].images[0].name, replacement.name);
  assert.notEqual(sent[4].images[0].url, sent[0].images[0].url);
  assert.deepEqual(sent[4].messages, [{role:"user",content:(phone ? "Retouche cette image. " : "Edit this image. ") + draft}]);
  assert.equal(sent[4].made, undefined);
  assert.deepEqual(sent[4].attachments, []);
  assert.equal(await p.locator(".turn-bird").nth(3).innerText(), previous);
  assert.equal(await p.evaluate(bytes => JSON.stringify(localStorage).includes(bytes), sent[4].images[0].url.split(",")[1]), false);
  // The replacement is available for a retry but cannot overwrite a previous request.
  await press(retry);
  await last.locator('.cx-pager[data-versions="2/2"]').waitFor();
  await p.waitForFunction(() => !document.querySelector("#conversation.is-busy"));
  assert.equal(sent.length, 6);
  assert.deepEqual(sent[5].images, sent[4].images);
  assert.deepEqual(sent[5].attachments, []);
  await p.reload();
  await press(edit);
  await field.fill(changed);
  // A late refresh after reload previously replaced this textarea and restored the old request.
  assert.equal(await field.evaluate(async el => {
    const entry = document.querySelector('script[src$="app.js"]').src;
    const turns = await import(new URL("turns.js", entry).href);
    turns.forgetRendered();
    turns.renderConversation();
    return el.isConnected;
  }), true);
  assert.equal(await field.inputValue(), changed);
  await press(p.locator('[data-act="edit-send"]'));
  await notice.waitFor();
  await preview(changed);
  await press(submit);
  await p.waitForFunction(() => document.querySelectorAll(".turn-user").length === 6 && !document.querySelector("#conversation.is-busy"));
  assert.equal(await field.count(), 0);
  assert.equal(await p.inputValue("#composer-input"), "Brouillon privé");
  assert.ok((await p.locator(".turn-user").nth(4).innerText()).includes(draft));
  assert.equal(sent.length, 7);
  assert.deepEqual(sent[6].messages, [{role:"user",content:(phone ? "Retouche cette image. " : "Edit this image. ") + changed}]);
  assert.deepEqual(sent[6].images, sent[4].images);
  assert.deepEqual(sent[6].attachments, []);
  // A delayed file chooser cannot attach pixels to a different chat.
  await p.reload();
  await press(retry);
  await notice.waitFor();
  const pending = await choose();
  await p.locator(phone ? "#btn-new-top" : "#btn-new").click();
  await p.locator(".turn-user").first().waitFor({state:"detached"});
  await pending.setFiles(replacement);
  assert.equal(await dialog.count(), 0);
  assert.equal(await p.locator(".att-tray .att-card").count(), 0);
  assert.equal(sent.length, 7);
  assert.deepEqual(errors, []);
  assert.deepEqual(external, []);
  console.log(lang, "original, latest and earlier images, edited prompts, draft, reload, local persistence OK");
  await p.close();
}
(async () => {
  const browser = await chromium.launch();
  try {
    await scenario(browser, "fr", true, "paste");
    await scenario(browser, "en", true, "picker");
    for (const lang of ["fr", "en"]) {
      await scenario(browser, lang);
      await scenario(browser, lang, true);
      await scenario(browser, lang, true, "", true);
    }
  } finally { await browser.close(); }
})().catch(err => { console.error(err.message.slice(0, 500), err.stack?.slice(-500)); process.exitCode = 1; });
