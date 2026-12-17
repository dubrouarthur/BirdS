// BIRD_URL=http://127.0.0.1:9411/ [SHOTS=dir] node tests/e2e/image_carousel.spec.js
// Several pictures in one answer (image-set.js): one carousel card, not a stack. Local demo, synthetic image cards and
// JPEGs only: no model or image service is called. 360 px and 1280 px, light and dark: one picture at a time with its
// name, caption, source and licence; arrows, thumbnails, keys, swipe; the card's height does not move; the same actions
// on the current picture (« Régénérer » on slide 2 sends that very file); the viewer goes from one picture to the
// next; a reload draws the same carousel; one picture alone keeps its own card; a portrait among landscapes shares
// one frame with them, as tall as the portrait and as wide as a landscape, in the card and in the viewer (whose
// previous / next stay in place). Review round: two fingers zoom the page (no swipe, no slide change), a key from a
// folded control (« Copier la description », « Reprendre la v1 ») never drops the focus to the page, forced colours
// still mark the current picture, eight pictures keep the current thumbnail in view when the answer is drawn again,
// and « nothing scrolls sideways » measures the chat's own scroller (the page never scrolls: it clips).
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");

const base = new URL(process.env.BIRD_URL || "http://127.0.0.1:9411/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const SLIDES = [
  ["Rocher de Monaco au lever du jour", "0a1b2c3d", "#f2b880", "#28446b"],
  ["Port Hercule et ses yachts", "1b2c3d4e", "#9fd3f0", "#123a5c"],
  ["Casino de Monte-Carlo, façade Belle Époque au crépuscule", "2c3d4e5f", "#e9d6a6", "#5a2e1d"],
  // more pictures than a 360 px strip shows (the "many" run)
  ["Jardin exotique", "3d4e5f60", "#c8e6a0", "#2f5d3a"],
  ["Musée océanographique", "4e5f6071", "#a8d8e8", "#1d3f5e"],
  ["Palais princier", "5f607182", "#f0d0c0", "#6b2f2f"],
  ["Plage du Larvotto", "60718293", "#fbe3a1", "#2c6e8f"],
  ["Port de Fontvieille", "718293a4", "#d9c8f0", "#35295e"],
];
const file = (id, v = 1) => `bird-image-${id}-v${v}.jpg`;
const card = (title, id, v = 1, [width, height] = [1344, 768]) => ({
  type: "image", v: 1, state: "ok", id, version: v, file: file(id, v), mime: "image/jpeg", width, height,
  title, alt: "Image générée par IA : " + title, prompt: "Monaco, " + title, aspect: "wide", lang: "fr", seed: 7,
  source: { label: "Hugging Face Inference Providers", model: "birdimage", license: "Apache-2.0" },
  history: Array.from({ length: v - 1 }, (_, k) => ({ version: k + 1, file: file(id, k + 1), title })),
});
const sse = events => [...events, { type: "final", pending: [] }, { type: "done" }].map(e => `data: ${JSON.stringify(e)}\n\n`).join("");

// kind: "" (three pictures), "one", "mixed" (a portrait between two landscapes), "many" (eight), "folded" (three
// pictures in their version 2, version 1 in the history)
async function scenario(browser, width, scheme, kind = "") {
  const phone = width < 500;
  const tag = `${width}-${scheme}${kind ? "-" + kind : ""}`;
  const mixed = kind === "mixed";
  const count = kind === "one" ? 1 : kind === "many" ? 8 : 3;
  const version = kind === "folded" ? 2 : 1;
  const shape = k => (mixed && k === 1 ? [768, 1344] : [1344, 768]); // the mixed run: the second picture is a portrait
  const page = await browser.newPage({ viewport: { width, height: phone ? 780 : 900 }, colorScheme: scheme,
    deviceScaleFactor: 1, isMobile: phone, hasTouch: phone, reducedMotion: phone ? "no-preference" : "reduce" });
  const errors = [], external = [], sent = [];
  page.setDefaultTimeout(12000);
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true })));
  await page.route("**/*", route => {
    const url = new URL(route.request().url());
    if (url.origin === base.origin || ["blob:", "data:"].includes(url.protocol)) return route.fallback();
    external.push(url.origin);
    return route.abort();
  });
  await page.route("**/api/health*", async route => {
    const res = await route.fetch();
    const data = await res.json();
    data.tools = [...data.tools, "generate_image"];
    Object.assign(data, { modes: { server: true }, default_mode: "server", images_modes: { server: true },
      model_label: "Bird 35B", model_state: "ready", model_choice: false,
      models: [{ id: "bird-35b", label: "Bird 35B", default: true, available: true, caps: { images: "native" } }] });
    await route.fulfill({ response: res, json: data });
  });
  await page.goto(base.href);
  await page.waitForSelector("#composer-input");
  const slides = SLIDES.slice(0, count);
  // the three pictures, then the regenerated port (its version 2)
  const jpegs = await page.evaluate(list => list.map(([title, , a, b, [w, h]], k) => {
    const c = document.createElement("canvas");
    c.width = w; c.height = h;
    const g = c.getContext("2d");
    const grad = g.createLinearGradient(0, 0, 0, h);
    grad.addColorStop(0, a); grad.addColorStop(1, b);
    g.fillStyle = grad; g.fillRect(0, 0, w, h);
    g.fillStyle = "#ffffffd0"; g.font = "bold 72px sans-serif";
    g.fillText(k < 3 ? `${k + 1}. ${title.slice(0, w > h ? 26 : 10)}` : title, 60, h - 88);
    return c.toDataURL("image/jpeg", 0.8).split(",")[1];
  }), [...slides.map((x, k) => [...x, shape(k)]), [SLIDES[1][0] + " (v2)", "", "#f7d08a", "#0d5c63", shape(0)]]);
  const files = slides.flatMap(([, id], k) => Array.from({ length: version }, (_, v) => ({ name: file(id, v + 1), mime: "image/jpeg",
    data: jpegs[k], size: Buffer.from(jpegs[k], "base64").length })));
  await page.route("**/api/chat", route => {
    sent.push(route.request().postDataJSON());
    if (sent.length === 1) return route.fulfill({ contentType: "text/event-stream", body: sse([{ type: "answer",
      content: "Voici les visuels de votre présentation sur Monaco.", stop_reason: "answer",
      widgets: slides.map(([title, id], k) => card(title, id, version, shape(k))), files }]) });
    // « Régénérer » on slide 2: version 2 of that very picture, its version 1 in the history
    return route.fulfill({ contentType: "text/event-stream", body: sse([{ type: "answer", content: "Nouvelle version du port.",
      stop_reason: "answer", widgets: [card(SLIDES[1][0], SLIDES[1][1], 2)],
      files: [{ name: file(SLIDES[1][1], 2), mime: "image/jpeg", data: jpegs[3], size: Buffer.from(jpegs[3], "base64").length }] }]) });
  });
  const shot = async name => process.env.SHOTS && page.screenshot({ path: path.join(process.env.SHOTS, `${name}-${tag}.png`) });
  await page.fill("#composer-input", "Fais-moi les images de ma présentation sur Monaco");
  await page.click("#btn-send");
  await page.waitForFunction(n => [...document.querySelectorAll(".image-picture")].filter(i => i.naturalWidth).length === n, count);
  // every picture loaded: its « Chargement… » line is gone (a slide still loading is one line taller)
  await page.waitForFunction(() => !document.querySelector(".image-figure[data-loading]"));
  // nothing scrolls sideways: the page clips (body overflow-x: clip), the chat scrolls inside #scroll: both measured
  const noSideScroll = () => page.evaluate(() =>
    [document.documentElement, document.getElementById("scroll")].every(el => el && el.scrollWidth <= el.clientWidth + 1));
  // the answer's entrance (a short scale and fade) is over before anything is measured
  const settle = () => page.evaluate(() => Promise.all(document.getAnimations()
    .filter(a => a.effect?.getComputedTiming().iterations !== Infinity).map(a => a.finished.catch(() => {}))));
  await settle();
  // two frames: a focused control that has just been hidden loses the focus by then (the browser's focus fixup)
  const frames = () => page.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))));
  const focused = () => page.evaluate(() => {
    const a = document.activeElement;
    return `${a.dataset?.act || a.tagName} ${a.closest(".image-slide")?.getAttribute("aria-label") || "-"}`;
  });

  if (count === 1) { // one picture: its own card, as before
    assert.equal(await page.locator(".image-set").count(), 0);
    const one = page.locator('.widget-image[data-state="ok"]');
    assert.equal(await one.count(), 1);
    assert.match(await one.locator(".image-head").innerText(), /Image\s+Rocher de Monaco/);
    assert.deepEqual(await one.locator(".image-actions [data-act]").evaluateAll(b => b.map(x => x.dataset.act)),
      ["image-edit", "image-download", "image-regen", "image-vary", "image-zoom"]);
    assert.ok(await noSideScroll());
    await one.scrollIntoViewIfNeeded();
    await shot("single");
    assert.deepEqual(errors, []);
    assert.deepEqual(external, []);
    console.log(tag, "one picture: its own card");
    await page.unrouteAll({ behavior: "ignoreErrors" });
    return page.close();
  }

  const set = page.locator(".image-set");
  if (mixed) { // one frame for every slide: the landscape fills its width, the portrait its height, the card never moves
    const next = set.locator('[data-act="image-next"]');
    const tall = (await set.boundingBox()).height;
    const shown = () => set.locator(".image-slide.is-current .image-picture").evaluate(i => {
      const r = i.getBoundingClientRect(), k = Math.min(r.width / i.naturalWidth, r.height / i.naturalHeight);
      return { fw: Math.round(r.width), fh: Math.round(r.height), w: i.naturalWidth * k, h: i.naturalHeight * k };
    });
    const one = await shown();
    assert.ok(Math.abs(one.w - one.fw) <= 3, JSON.stringify(one)); // within the frame's borders and rounding
    await (phone ? next.tap() : next.click());
    await page.waitForFunction(() => document.querySelector(".image-set-count").textContent === "2 / 3");
    await settle();
    const two = await shown();
    assert.ok(Math.abs(two.h - two.fh) <= 3, JSON.stringify(two));
    assert.deepEqual([two.fw, two.fh], [one.fw, one.fh]);
    if (!phone) assert.ok(one.w > two.w * 1.5, "the landscape is not shrunk to the portrait's width");
    const after = (await set.boundingBox()).height;
    assert.ok(Math.abs(after - tall) < 1, `the card keeps its height: ${tall} then ${after}`);
    assert.ok(await noSideScroll());
    await page.evaluate(() => document.querySelector(".image-set").scrollIntoView({ block: "start" }));
    await shot("mixed");
    // « Agrandir » over these shapes: one frame for the group, its previous / next in place: a click (a tap) left in
    // place goes on to the next picture, never onto the backdrop (which closes the viewer) nor onto the picture
    await (phone ? set.locator('[data-act="image-prev"]').tap() : set.locator('[data-act="image-prev"]').click());
    await page.waitForFunction(() => document.querySelector(".image-set-count").textContent === "1 / 3");
    await set.locator('.image-slide.is-current [data-act="image-zoom"]').click();
    const viewer = page.locator("dialog.image-zoom");
    await viewer.waitFor();
    const zoomNext = viewer.locator('[data-act="zoom-next"]');
    const frame = async () => [...Object.values(await viewer.boundingBox()), ...Object.values(await zoomNext.boundingBox())].map(Math.round);
    const first = await frame();
    const b = await zoomNext.boundingBox();
    for (const want of ["2 / 3", "3 / 3"]) {
      await (phone ? page.touchscreen.tap(b.x + b.width / 2, b.y + b.height / 2) : page.mouse.click(b.x + b.width / 2, b.y + b.height / 2));
      await page.waitForFunction(w => document.querySelector(".image-zoom-name")?.textContent.startsWith(w), want);
      assert.deepEqual(await frame(), first, `the viewer and its « Image suivante » stay in place (${want})`);
      if (want === "2 / 3") await shot("mixed-viewer"); // the portrait in the group's frame
    }
    assert.equal(await page.evaluate(() => document.querySelector(".image-set-count").textContent), "3 / 3");
    await page.keyboard.press("Escape");
    await viewer.waitFor({ state: "detached" });
    assert.deepEqual(errors, []);
    assert.deepEqual(external, []);
    console.log(tag, "a portrait among landscapes: one frame, in the card and in the viewer,", JSON.stringify([one, two]));
    await page.unrouteAll({ behavior: "ignoreErrors" });
    return page.close();
  }
  if (kind === "many") { // eight pictures: more thumbnails than the strip shows; the current one stays in its view
    const inView = () => set.locator(".image-set-thumbs").evaluate(s => {
      const t = s.querySelector('[aria-current="true"]'), a = s.getBoundingClientRect(), b = t.getBoundingClientRect();
      return { left: Math.round(s.scrollLeft), shown: b.left >= a.left - 1 && b.right <= a.right + 1, wide: s.scrollWidth > s.clientWidth };
    });
    assert.equal((await inView()).wide, true, "more thumbnails than the strip's width");
    await set.locator(".image-set-thumb").first().focus();
    await page.keyboard.press("End");
    assert.equal(await set.locator(".image-set-count").innerText(), "8 / 8");
    const end = await inView();
    assert.ok(end.shown && end.left > 0, JSON.stringify(end));
    // 👍 draws the answer again: its carousel is attached again, a scroller then starts at its beginning; the
    // current thumbnail comes back into view
    await page.evaluate(() => (window.__strip = document.querySelector(".image-set-thumbs")));
    await page.locator('.turn-bird [data-act="up"]').last().click();
    await page.waitForFunction(() => document.querySelector('.turn-bird [data-act="up"]')?.getAttribute("aria-pressed") === "true");
    await frames();
    const again = await inView();
    assert.equal(await set.locator(".image-set-count").innerText(), "8 / 8");
    assert.ok(again.shown, `the current thumbnail in view after the redraw: ${JSON.stringify(again)}`);
    assert.ok(await noSideScroll());
    await page.evaluate(() => document.querySelector(".image-set").scrollIntoView({ block: "start" }));
    await shot("many");
    assert.deepEqual(errors, []);
    assert.deepEqual(external, []);
    console.log(tag, "eight pictures: the current thumbnail in view, also once the answer is drawn again",
      await page.evaluate(() => (document.querySelector(".image-set-thumbs") === window.__strip ? "(re-attached)" : "(rebuilt)")));
    await page.unrouteAll({ behavior: "ignoreErrors" });
    return page.close();
  }
  if (kind === "folded") { // a key from a folded control: the focus goes to what unfolds it on the next slide
    const current = set.locator(".image-slide.is-current");
    await current.locator(".image-details summary").click(); // « Description envoyée à birdimage »
    await current.locator('.image-details [data-act="image-copy"]').focus();
    await page.keyboard.press("ArrowRight");
    await frames();
    assert.equal(await focused(), "image-details 2 sur 3 : " + SLIDES[1][0]); // slide 2's is closed: its summary
    await current.locator('[data-act="image-versions"]').click(); // « Versions précédentes »
    await current.locator('[data-act="image-restore"]').first().focus();
    await page.keyboard.press("ArrowRight");
    await frames();
    assert.equal(await focused(), "image-versions 3 sur 3 : " + SLIDES[2][0]); // slide 3's list is hidden: its button
    await page.evaluate(() => document.querySelector(".image-set").scrollIntoView({ block: "start" }));
    await shot("folded");
    assert.deepEqual(errors, []);
    assert.deepEqual(external, []);
    console.log(tag, "keys from « Copier la description » and « Reprendre la v1 »: the focus on what unfolds them");
    await page.unrouteAll({ behavior: "ignoreErrors" });
    return page.close();
  }
  assert.equal(await set.count(), 1);
  assert.equal(await set.getAttribute("role"), "region");
  assert.equal(await set.getAttribute("aria-roledescription"), "carrousel");
  const slide = set.locator(".image-slide");
  assert.equal(await slide.count(), 3);
  assert.deepEqual(await slide.evaluateAll(s => s.map(x => [x.getAttribute("role"), x.getAttribute("aria-roledescription"), x.getAttribute("aria-label")])), [
    ["group", "diapositive", "1 sur 3 : " + SLIDES[0][0]], ["group", "diapositive", "2 sur 3 : " + SLIDES[1][0]], ["group", "diapositive", "3 sur 3 : " + SLIDES[2][0]],
  ]);
  // the three JPEGs are the carousel's: no file card repeats them under the answer
  for (const [, id] of slides) await page.locator(`.file-card[data-file="${file(id)}"]`).waitFor({ state: "detached" });
  const current = set.locator(".image-slide.is-current");
  const count_ = set.locator(".image-set-count");
  const live = set.locator("[aria-live=polite]");
  const next = set.locator('[data-act="image-next"]'), prev = set.locator('[data-act="image-prev"]');
  assert.equal(await count_.innerText(), "1 / 3");
  assert.match(await current.innerText(), /Rocher de Monaco[\s\S]*BirdImage v1 · licence Apache-2.0/);
  assert.doesNotMatch(await current.innerText(), /Hugging Face|modèle birdimage/); // the short credit only
  assert.equal(await prev.getAttribute("aria-disabled"), "true");
  assert.equal(await set.locator(".image-slide:not(.is-current) .image-name").evaluateAll(n => n.every(e => getComputedStyle(e).visibility === "hidden")), true);
  // 44 px to touch: the arrows and the thumbnails
  for (const b of [next, ...await set.locator(".image-set-thumb").all()]) {
    const box = await b.boundingBox();
    assert.ok(box.width >= 44 && box.height >= 44, JSON.stringify(box));
  }
  // the arrows sit over the picture, the thumbnails right under it
  const fig = await current.locator(".image-figure").boundingBox();
  const arrow = await next.boundingBox(), strip = await set.locator(".image-set-thumbs").boundingBox();
  assert.ok(arrow.y > fig.y && arrow.y + arrow.height < fig.y + fig.height && arrow.x + arrow.width <= fig.x + fig.width + 1);
  assert.ok(Math.abs(strip.y - (fig.y + fig.height + 12)) <= 2, `${strip.y} ${fig.y + fig.height}`);
  assert.ok(await noSideScroll());
  if (phone && scheme === "light") { // the check can fail: a carousel wider than the chat scrolls #scroll sideways
    const wide = v => set.evaluate((el, v) => ["inline-size", "max-inline-size"].forEach(k => v ? el.style.setProperty(k, v) : el.style.removeProperty(k)), v);
    await wide("900px");
    assert.equal(await noSideScroll(), false);
    await wide("");
    assert.ok(await noSideScroll());
  }
  const height = async () => (await set.boundingBox()).height;
  const tall = await height();
  await set.scrollIntoViewIfNeeded();
  await page.evaluate(() => document.querySelector(".image-set").scrollIntoView({ block: "start" }));
  await shot("carousel");

  const tap = el => (phone ? el.tap() : el.click());
  await tap(next);
  await page.waitForFunction(() => document.querySelector(".image-set-count").textContent === "2 / 3");
  assert.equal(await current.getAttribute("aria-label"), "2 sur 3 : " + SLIDES[1][0]);
  assert.equal(await live.innerText(), "Image 2 sur 3 : " + SLIDES[1][0]);
  assert.equal(await set.locator('.image-set-thumb[aria-current="true"]').getAttribute("aria-label"), "Image 2 : " + SLIDES[1][0]);
  assert.ok(Math.abs((await height()) - tall) < 1, "the card keeps its height");
  await page.waitForTimeout(300);
  await shot("slide2");

  // the arrow keys while the carousel has the focus; never past the last picture
  await next.focus();
  await page.keyboard.press("ArrowRight");
  assert.equal(await count_.innerText(), "3 / 3");
  await page.keyboard.press("ArrowRight");
  assert.equal(await count_.innerText(), "3 / 3");
  assert.equal(await next.getAttribute("aria-disabled"), "true");
  assert.equal(await next.evaluate(b => document.activeElement === b), true, "the focus stays on the arrow");
  await page.keyboard.press("ArrowLeft");
  assert.equal(await count_.innerText(), "2 / 3");
  // from an action of the slide, the key moves the focus to the same action of the next picture
  await current.locator('[data-act="image-download"]').focus();
  await page.keyboard.press("ArrowRight");
  assert.equal(await count_.innerText(), "3 / 3");
  assert.equal(await page.evaluate(() => document.activeElement.dataset.act + " " + document.activeElement.closest(".image-slide")?.getAttribute("aria-label")),
    "image-download 3 sur 3 : " + SLIDES[2][0]);
  await page.keyboard.press("ArrowLeft");
  // a thumbnail jumps; on a thumbnail, Home goes to the first
  await tap(set.locator(".image-set-thumb").nth(2));
  assert.equal(await count_.innerText(), "3 / 3");
  await set.locator(".image-set-thumb").nth(2).focus();
  await page.keyboard.press("Home");
  assert.equal(await count_.innerText(), "1 / 3");
  assert.equal(await set.locator(".image-set-thumb").nth(0).evaluate(b => document.activeElement === b), true);
  if (phone) { // swipes: one picture per move, started on the picture or on the arrow over its edge (not two steps)
    const touch = await page.context().newCDPSession(page);
    const swipe = async (from, to, want) => {
      await settle();
      const box = await set.locator(".image-set-view").boundingBox(), fig = await current.locator(".image-figure").boundingBox();
      for (const [type, f] of [["touchStart", from], ["touchMove", (from + to) / 2], ["touchMove", to], ["touchEnd", 0]])
        await touch.send("Input.dispatchTouchEvent", { type, touchPoints: f ? [{ x: box.x + box.width * f, y: fig.y + fig.height / 2 }] : [] });
      await page.waitForFunction(w => document.querySelector(".image-set-count").textContent === w, want);
    };
    await settle();
    const view = await set.locator(".image-set-view").boundingBox(), arrow = await next.boundingBox();
    await swipe((arrow.x + arrow.width / 2 - view.x) / view.width, .3, "2 / 3"); // started on the next arrow
    await page.waitForTimeout(400);
    assert.equal(await count_.innerText(), "2 / 3", "one step: the arrow under the finger is not clicked as well");
    await swipe(.6, .15, "3 / 3");
    await swipe(.3, .8, "2 / 3");
  } else await next.click();
  assert.equal(await count_.innerText(), "2 / 3");

  // « Agrandir » on slide 2: the viewer moves between the pictures, the carousel follows it
  await current.locator('[data-act="image-zoom"]').click();
  const viewer = page.locator("dialog.image-zoom");
  await viewer.waitFor();
  assert.match(await viewer.locator(".image-zoom-name").innerText(), /^2 \/ 3 · Port Hercule/);
  await page.keyboard.press("ArrowRight");
  assert.match(await viewer.locator(".image-zoom-name").innerText(), /^3 \/ 3 · Casino/);
  await shot("viewer");
  await page.keyboard.press("Escape");
  await viewer.waitFor({ state: "detached" });
  assert.equal(await count_.innerText(), "3 / 3");
  assert.equal(await current.locator('[data-act="image-zoom"]').evaluate(b => document.activeElement === b), true);

  // « Régénérer » on slide 2: the edit dialog holds that picture, the request sends that very file
  await tap(prev);
  assert.equal(await count_.innerText(), "2 / 3");
  await tap(current.locator('[data-act="image-regen"]'));
  const dialog = page.locator(".image-edit");
  await dialog.waitFor();
  assert.match(await dialog.innerText(), /Port Hercule/);
  assert.match(await dialog.locator("textarea").inputValue(), /^Régénère cette image/);
  await page.waitForFunction(() => document.querySelector(".image-source img")?.naturalWidth > 0);
  assert.equal(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth + 1), true);
  await page.waitForTimeout(400); // the tap highlight of a phone fades first
  await shot("regen-dialog");
  await dialog.locator('[data-act="image-submit"]').click();
  await page.waitForFunction(() => document.querySelectorAll(".turn-user").length === 2 && !document.querySelector("#conversation.is-busy"));
  assert.equal(sent.length, 2);
  assert.deepEqual(sent[1].made.map(m => [m.name, m.content]), [[file(SLIDES[1][1]), jpegs[1]]]);
  assert.match(sent[1].messages.at(-1).content, /^Retouche cette image\. Régénère cette image/);
  const fresh = page.locator(".turn-bird").last().locator('.widget-image[data-state="ok"]');
  await fresh.locator(".image-picture").waitFor();
  assert.equal(await page.locator(".turn-bird").last().locator(".image-set").count(), 0);
  assert.equal(await fresh.getAttribute("data-version"), "2");
  await fresh.locator('[data-act="image-versions"]').click();
  await fresh.locator(".image-versions .image-thumb").first().waitFor();
  assert.match(await fresh.locator(".image-versions").innerText(), /v1 · Port Hercule/);
  await fresh.scrollIntoViewIfNeeded();
  await shot("regen-result");

  // the conversation reopened: the same carousel, its pictures from this device
  await page.reload();
  await page.waitForFunction(() => [...document.querySelectorAll(".image-set .image-picture")].filter(i => i.naturalWidth).length === 3);
  assert.equal(await page.locator(".image-set").count(), 1);
  assert.equal(await page.locator(".image-set .image-slide").count(), 3);
  assert.equal(await page.locator(".image-set .image-set-count").textContent(), "1 / 3"); // maybe off screen (content-visibility)
  assert.ok(await noSideScroll());
  // « Livrables » → the third picture: its slide comes forward, its first action takes the focus
  await tap(page.locator("#btn-deliverables"));
  await tap(page.locator(".deliv-item").filter({ hasText: SLIDES[2][1] }).locator("button").first());
  await page.waitForFunction(() => document.querySelector(".image-set-count").textContent === "3 / 3");
  assert.equal(await page.evaluate(() => document.activeElement.closest(".image-slide")?.getAttribute("aria-label")),
    "3 sur 3 : " + SLIDES[2][0], tag + " " + await page.evaluate(() => document.activeElement.outerHTML.slice(0, 160)));

  if (!phone && scheme === "dark") { // forced colours (Windows High Contrast): the strip still marks the current picture
    await page.emulateMedia({ forcedColors: "active" });
    const marks = () => set.locator(".image-set-thumb").evaluateAll(bs => bs.map(b => {
      const t = getComputedStyle(b), d = getComputedStyle(b.querySelector(".image-set-dot"));
      return { on: b.getAttribute("aria-current") === "true", ring: `${t.borderTopWidth} ${t.borderTopColor}`, dot: d.display === "none" ? "" : d.backgroundColor };
    }));
    const canvas = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
    const thumbs = await marks();
    const on = thumbs.find(t => t.on);
    assert.ok(on.ring.startsWith("3px ") && thumbs.filter(t => !t.on).every(t => t.ring !== on.ring && t.ring.startsWith("1px ")), JSON.stringify(thumbs));
    await set.scrollIntoViewIfNeeded();
    await shot("forced-thumbs");
    await set.evaluate(el => el.style.setProperty("max-inline-size", "240px")); // dots in place of the thumbnails
    await frames();
    assert.ok(await set.locator(".image-set-view").evaluate(v => v.clientWidth < 250));
    const dots = await marks();
    assert.ok(dots.every(t => t.dot && t.dot !== canvas), `every dot shows on the page (${canvas}): ${JSON.stringify(dots)}`);
    assert.ok(dots.filter(t => !t.on).every(t => t.dot !== dots.find(x => x.on).dot), JSON.stringify(dots));
    await shot("forced-dots");
    await set.evaluate(el => el.style.removeProperty("max-inline-size"));
    await page.emulateMedia({ forcedColors: "none" });
  }
  if (phone) { // two fingers zoom the page as anywhere else: no swipe; zoomed in, a sideways move is no swipe either
    const touch = await page.context().newCDPSession(page);
    const send = (type, touchPoints) => touch.send("Input.dispatchTouchEvent", { type, touchPoints });
    // CDP touch points: CSS px from the visual viewport's corner; d spreads two fingers around (x, y)
    const pinch = async (x, y, from, to) => {
      const at = d => [{ x: x + d, y, id: 0 }, { x: x - d, y, id: 1 }]; // the first finger, the primary one, on the right
      await send("touchStart", at(from));
      for (let k = 1; k <= 8; k += 1) await send("touchMove", at(from + ((to - from) * k) / 8));
      await send("touchEnd", []);
    };
    const drag = async (x0, x1, y) => {
      await send("touchStart", [{ x: x0, y, id: 0 }]);
      for (let k = 1; k <= 6; k += 1) await send("touchMove", [{ x: x0 + ((x1 - x0) * k) / 6, y, id: 0 }]);
      await send("touchEnd", []);
    };
    await current.locator(".image-figure").scrollIntoViewIfNeeded();
    await settle();
    const box = await current.locator(".image-figure").boundingBox();
    const [cx, cy] = [box.x + box.width / 2, box.y + box.height / 2];
    assert.equal(await page.evaluate(([x, y]) => !!document.elementFromPoint(x, y)?.closest(".image-slide.is-current .image-figure"), [cx, cy]), true);
    // the primary finger moves right: as a swipe it would bring back picture 2
    await pinch(cx, cy, 40, 80);
    await page.waitForFunction(() => visualViewport.scale > 1.2);
    await page.waitForTimeout(300);
    assert.equal(await count_.innerText(), "3 / 3", "a pinch zooms, it never changes the picture");
    assert.equal(await set.getAttribute("data-zoomed"), "");
    await shot("pinched");
    // zoomed in: a sideways move on the picture (as the page lays out now) is no swipe
    const spot = await current.locator(".image-figure").evaluate(fig => {
      const v = visualViewport;
      let best = null;
      for (let y = 4; y < v.height; y += 4) {
        const xs = [];
        for (let x = 2; x < v.width; x += 2) if (fig.contains(document.elementFromPoint(v.offsetLeft + x, v.offsetTop + y))) xs.push(x);
        if (xs.length && (!best || xs.length > best.w)) best = { x: (xs[0] + xs.at(-1)) / 2, y, w: xs.at(-1) - xs[0] };
      }
      return best;
    });
    assert.ok(spot && spot.w > 40, JSON.stringify(spot));
    await drag(spot.x - spot.w / 3, spot.x + spot.w / 3, spot.y);
    await page.waitForTimeout(300);
    assert.equal(await count_.innerText(), "3 / 3", "zoomed in, a sideways move is no swipe");
    // back to the page's own size: the swipe again
    const vv = await page.evaluate(() => ({ w: visualViewport.width, h: visualViewport.height }));
    await pinch(vv.w / 2, vv.h / 2, 80, 8);
    await page.waitForFunction(() => visualViewport.scale < 1.01);
    await page.waitForFunction(() => !document.querySelector(".image-set").hasAttribute("data-zoomed"));
    await current.locator(".image-figure").scrollIntoViewIfNeeded();
    await settle();
    const fig = await current.locator(".image-figure").boundingBox();
    await drag(fig.x + fig.width * .3, fig.x + fig.width * .8, fig.y + fig.height / 2);
    await page.waitForFunction(() => document.querySelector(".image-set-count").textContent === "2 / 3");
  }
  assert.deepEqual(errors, []);
  assert.deepEqual(external, []);
  console.log(tag, "carousel: arrows, keys, thumbnails,", phone ? "swipe, pinch-zoom," : "(no touch),",
    "viewer, regenerate slide 2, reload, Livrables" + (!phone && scheme === "dark" ? ", forced colours" : ""));
  await page.unrouteAll({ behavior: "ignoreErrors" });
  await page.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const [w, s] of [[1280, "light"], [1280, "dark"], [360, "light"], [360, "dark"]]) await scenario(browser, w, s);
    for (const [w, s] of [[1280, "light"], [360, "dark"]]) await scenario(browser, w, s, "one");
    for (const [w, s] of [[1280, "dark"], [360, "light"]]) await scenario(browser, w, s, "mixed");
    await scenario(browser, 360, "light", "many");
    await scenario(browser, 1280, "light", "folded");
  } finally {
    await browser.close();
  }
})().catch(e => {
  console.error(e);
  process.exit(1);
});
