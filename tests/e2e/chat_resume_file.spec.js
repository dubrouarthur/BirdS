// Local demo, no model. BIRD_URL=http://127.0.0.1:9411/ node tests/e2e/chat_resume_file.spec.js
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");

const base = process.env.BIRD_URL || "http://127.0.0.1:9411/";
const note = "Journal de la visite\n";
const answer = { type: "answer", content: "Visite terminée. Retrouvez le journal en pièce jointe.",
  files: [{ name: "journal.txt", mime: "text/plain", size: Buffer.byteLength(note), data: Buffer.from(note).toString("base64") }] };

function intercept({ lang, scenario }) {
  if (location.protocol === "about:") return;
  localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true }));
  const real = window.fetch.bind(window);
  const enc = new TextEncoder();
  const stream = (init, start) => {
    const body = new ReadableStream({ start(c) {
      window.write = e => c.enqueue(enc.encode(`data: ${JSON.stringify(e)}\n\n`));
      window.cut = () => c.close();
      init.signal.addEventListener("abort", () => { try { c.error(init.signal.reason); } catch {} });
      start();
    }});
    return new Response(body, { headers: { "content-type": "text/event-stream", "x-bird-turn": "ABCDEFGHIJKLMN12345678" } });
  };
  window.fetch = (input, init) => {
    const url = new URL(input, location.href);
    if (url.pathname === "/api/tool" && scenario.startsWith("retry"))
      return new Promise(resolve => {
        window.finishRetry = files => {
          delete window.finishRetry;
          resolve(Response.json({ ok: true, files }));
        };
      });
    if (!url.pathname.startsWith("/api/chat")) return real(input, init);
    const count = key => localStorage.setItem(key, Number(localStorage.getItem(key)) + 1);
    if (url.pathname === "/api/chat") {
      count("posts");
      if (scenario === "confirm" && localStorage.getItem("posts") === "2") {
        const req = JSON.parse(init.body);
        localStorage.setItem("decision", JSON.stringify([req.approved, req.denied]));
      }
      return Promise.resolve(stream(init, () => window.write({ type: "delta", content: "Préparation du journal" })));
    }
    if (url.pathname === "/api/chat/cancel") {
      count("cancels");
      return Promise.resolve(new Response("{}"));
    }
    if (url.pathname === "/api/chat/resume") {
      count("gets");
      if (scenario === "confirm") return Promise.resolve(stream(init, () => {
        window.write({ type: "answer", content: lang === "fr" ? "Décision enregistrée." : "Decision recorded.", files: [] });
        window.write({ type: "done" });
        window.cut();
      }));
      if (scenario === "continue") return Promise.resolve(stream(init, () => {
        localStorage.setItem("after", url.searchParams.get("after"));
        // A second reload before replay has caught up must preserve both files.
        if (lang === "en" && localStorage.getItem("gets") === "1") {
          window.write({ type: "delta", content: "And" });
          return;
        }
        JSON.parse(localStorage.getItem("suffix")).forEach(window.write);
        window.write({ type: "done" });
        window.cut();
      }));
      if (scenario === "gone") return Promise.resolve(new Response("{}", { status: 404 }));
      if (scenario === "empty") return Promise.resolve(stream(init, windowClose));
      return new Promise((resolve, reject) => init.signal.addEventListener("abort", () => reject(init.signal.reason)));
    }
    return real(input, init);
  };
  function windowClose() { window.cut(); }
}

async function test(browser, lang, scenario) {
  const mobile = lang === "fr";
  const context = await browser.newContext({ viewport: mobile ? { width: 360, height: 780 } : { width: 1280, height: 840 },
    isMobile: mobile, hasTouch: mobile, colorScheme: mobile ? "light" : "dark" });
  await context.addInitScript(intercept, { lang, scenario });
  const errors = [];
  async function visit() {
    const p = await context.newPage();
    p.on("pageerror", e => errors.push(e.message));
    p.setDefaultTimeout(9000);
    const health = p.waitForResponse(r => r.url().includes("/api/health"));
    await p.goto(base);
    await health;
    return p;
  }
  let p = await visit();
  await p.fill("#composer-input", mobile ? "Prépare le rapport de visite." : "Prepare the visit report.");
  await p.press("#composer-input", "Control+Enter");
  if (scenario === "pdf" || scenario === "confirm" || scenario.startsWith("retry")) {
    // Keep the test offline and the document small on disk, but above the inline threshold.
    const print = await browser.newPage();
    await print.setContent('<style>body{margin:8% 10%;font:17px sans-serif;color:#142942}h1{color:#106b64}</style>' +
      (mobile ? "<h1>Rapport de visite</h1>Bibliothèque centrale · 11 mai" : "<h1>Visit report</h1>Central library · 11 May"));
    const bytes = await print.pdf();
    await print.close();
    const xref = bytes.lastIndexOf("startxref");
    assert.ok(xref > 0);
    const pdf = Buffer.concat([bytes.subarray(0,xref), Buffer.from("% Test metadata\n".repeat(20000)), bytes.subarray(xref)]);
    const file = { name: "visit.pdf", mime: "application/pdf", size: pdf.length, data: pdf.toString("base64") };
    await p.waitForFunction(() => localStorage.getItem("posts") === "1");
    const report = { ...answer, content: mobile ? "Le rapport est prêt." : "The report is ready.", files: [file] };
    const events = scenario === "confirm"
      ? [{ type: "step", index: 0, status: "done", tool: "make_document" },
         { type: "confirm", tool: "send_email", arguments: { to: "test@example.invalid" },
           reason: mobile ? "Partager le rapport" : "Share the report", token: "ask", files: [file, ...answer.files] }]
      : scenario.startsWith("retry")
        ? [{ type: "step", index: 0, status: "error", tool: "make_document", arguments: { title: "Visit" } },
           { ...report, content: mobile ? "Échec de la création." : "Could not create the file.", files: [] }]
        : [report];
    await p.evaluate(events => {
      events.forEach(window.write);
      window.write({ type: "done" });
      window.cut();
    }, events);
    const dl = p.locator('.file-card[data-file="visit.pdf"] .card-dl');
    const id = await p.evaluate(() => localStorage.getItem("bird.current"));
    if (scenario.startsWith("retry")) {
      await p.waitForSelector("#conversation:not(.is-busy) .turn-bird");
      await p.evaluate(() => document.querySelectorAll(".turn-bird details").forEach(d => d.open = true));
      await p.locator("[data-retry-step]").click();
      await p.waitForFunction(() => !!window.finishRetry);
      if (scenario === "retry") {
        // A successful HTTP response with nothing to download is still a failed file step.
        await p.evaluate(() => window.finishRetry([]));
        await p.locator('[data-act="retry-ask"]').waitFor();
        assert.equal(await p.locator(".file-card").count(), 0);
        await p.locator("[data-retry]").click();
        await p.waitForFunction(() => !!window.finishRetry);
        console.log(lang, "empty retry stays actionable");
      }
      if (scenario === "retry-replaced") {
        const status = await p.evaluate(async file => {
          const { state } = await import(new URL("core.js", document.querySelector('script[src$="app.js"]').src));
          const turn = state.conv.turns.at(-1);
          turn.steps[0] = { ...turn.steps[0], arguments: { title: "Another report" } };
          window.finishRetry([file]);
          await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
          return [turn.steps[0].status, turn.files.length];
        }, file);
        assert.deepEqual(status, ["error", 0]);
        assert.deepEqual(errors, []);
        console.log(lang, "stale retry cannot overwrite a replacement step");
        await context.close();
        return;
      }
      if (scenario === "retry-switch") await p.click("#btn-new");
      if (scenario === "retry-delete") {
        await p.locator("[data-conv-more]").first().click();
        await p.click('[data-conv-act="delete"]');
      }
      await p.evaluate(file => window.finishRetry([file]), file);
      if (scenario === "retry-delete") {
        const remains = await p.evaluate(async id => {
          const K = await import(new URL("keep.js", document.querySelector('script[src$="app.js"]').src));
          return [localStorage.getItem("bird.conv." + id), (await K.load(id)).size];
        }, id);
        assert.deepEqual(remains, [null, 0]);
        assert.deepEqual(errors, []);
        console.log(lang, "retry never restores a deleted conversation");
        await context.close();
        return;
      }
      if (scenario === "retry-switch") {
        await p.waitForFunction(id => JSON.parse(localStorage.getItem("bird.conv." + id)).turns.at(-1).files.length === 1, id);
        assert.equal(await p.locator(".file-card").count(), 0);
        await p.locator(`[data-conv="${id}"] .conv-open`).click();
      }
    }
    if (scenario === "confirm") {
      const decision = p.locator(mobile ? "[data-confirm-allow]" : "[data-confirm-deny]");
      if (mobile) await decision.tap();
      else await decision.press("Enter");
      await p.waitForFunction(() => localStorage.getItem("posts") === "2");
      const [approved, denied] = await p.evaluate(() => JSON.parse(localStorage.getItem("decision")));
      assert.deepEqual(mobile ? approved : denied, ["ask"]);
      await p.waitForFunction(id => !!JSON.parse(localStorage.getItem("bird.conv." + id)).turns.at(-1).resume, id);
    } else await dl.waitFor();
    const saved = await p.evaluate(id => JSON.parse(localStorage.getItem("bird.conv." + id)).turns.at(-1).files[0], id);
    assert.equal(saved.data, null);
    await p.reload();
    await p.waitForSelector("#conversation:not(.is-busy) .turn-bird");
    if (scenario === "confirm") {
      await p.waitForFunction(id => JSON.parse(localStorage.getItem("bird.conv." + id)).turns.at(-1).status === "done", id);
      assert.equal(await p.locator('.file-card[data-file="journal.txt"]').count(), 1);
      assert.equal(await p.locator(".file-card").count(), 2);
      const step = await p.evaluate(id => JSON.parse(localStorage.getItem("bird.conv." + id)).turns.at(-1).steps[0], id);
      assert.equal(step.tool, "make_document");
      assert.equal(step.index, 0);
      assert.equal(await p.evaluate(() => +localStorage.getItem("gets")), 1);
    }
    assert.match(saved.localRevision || "", /^[a-f0-9]{32}$/);
    const [download] = await Promise.all([p.waitForEvent("download"), dl.click()]);
    const copy = await fs.readFile(await download.path());
    assert.ok(pdf.equals(copy));
    const recovered = p.locator('.file-card[data-file="visit.pdf"] [data-recovered]');
    if (scenario.startsWith("retry")) {
      assert.equal(await recovered.count(), 1);
      assert.equal(await recovered.innerText(), lang === "fr" ? "Fichier récupéré" : "File recovered");
      assert.ok(await recovered.evaluate(el => el.scrollWidth <= el.clientWidth));
    } else assert.equal(await recovered.count(), 0);
    if (process.env.SHOTS) await p.screenshot({path: path.join(process.env.SHOTS, `${scenario}-${lang}.png`)});
    if (process.env.SHOTS && scenario === "pdf") await fs.writeFile(path.join(process.env.SHOTS, `visit-${lang}.pdf`), copy);
    const limits = await p.evaluate(async () => {
      const K = await import(new URL("keep.js", document.querySelector('script[src$="app.js"]').src));
      const id = localStorage.getItem("bird.current");
      const turn = JSON.parse(localStorage.getItem("bird.conv." + id)).turns.at(-1);
      const key = "generated/" + K.generatedKey(turn, turn.files[0]);
      const file = { ...turn.files[0], data: (await K.load(id)).get(key).content };
      const tmp = await K.keepGenerated({id: "other", temp: true}, turn, {...file});
      const shared = await K.keepGenerated({id: "other"}, {...turn, shared:true}, {...file});
      const cross = (await K.load("other")).size;
      const large = await K.keepGenerated({id: "other"}, turn, {...file, data: "A".repeat(K.KEEP_BYTES / 4 + 1)});
      const count = (await K.load(id)).size;
      await K.drop(id);
      return {tmp, shared, cross, large, count, remaining: (await K.load(id)).size};
    });
    assert.deepEqual(limits, {tmp: false, shared: false, cross: 0, large: false, count: 1, remaining: 0});
    assert.equal(await p.evaluate(() => +localStorage.getItem("posts")), scenario === "confirm" ? 2 : 1);
    assert.deepEqual(errors, []);
    console.log(lang, scenario, "large generated PDF survives reload", copy.length);
    await context.close();
    return;
  }
  if (scenario === "continue") {
    const first = mobile ? "Voici le journal." : "Here is your journal.";
    const next = mobile ? "Et son annexe." : "And the appendix.";
    const step = { type: "step", index: 0, status: "done", tool: "read_file", summary: "Journal" };
    const suffix = [{ ...step, summary: "Annex" }, { ...answer, content: next, sig: "tail-only",
      files: [{ ...answer.files[0], name: "annex.txt", data: Buffer.from("Appendix").toString("base64"), size: 8 }] }];
    await p.waitForFunction(() => localStorage.getItem("posts") === "1");
    await p.evaluate(events => {
      events.forEach(window.write);
      window.cut();
    }, [step, { ...answer, content: first, stop_reason: "length" }, { type: "done" }]);
    const again = p.locator('[data-act="continue"]');
    if (mobile) await again.tap();
    else await again.press("Enter");
    await p.waitForFunction(() => localStorage.getItem("posts") === "2");
    await p.evaluate(events => {
      localStorage.setItem("suffix", JSON.stringify(events));
      events.forEach(window.write);
    }, suffix);
    const stored = () => JSON.parse(localStorage.getItem("bird.conv." + localStorage.getItem("bird.current"))).turns.at(-1);
    await p.waitForSelector('.file-card[data-file="annex.txt"]');
    const before = await p.evaluate(stored);
    assert.equal(before.answer.content, first + " " + next);
    await p.reload();
    await p.waitForFunction(() => localStorage.getItem("gets") === "1");
    if (!mobile) {
      await p.waitForSelector("#conversation.is-busy");
      await p.evaluate(() => window.dispatchEvent(new Event("pagehide")));
      const interrupted = await p.evaluate(stored);
      assert.deepEqual(interrupted.files, before.files);
      assert.equal(interrupted.answer.content, before.answer.content);
      assert.deepEqual(interrupted.steps, before.steps);
      await p.reload();
      await p.waitForFunction(() => localStorage.getItem("gets") === "2");
    }
    await p.waitForFunction(() => JSON.parse(localStorage.getItem("bird.conv." + localStorage.getItem("bird.current"))).turns.at(-1).status === "done");
    const after = await p.evaluate(stored);
    if (process.env.SHOTS) await p.screenshot({path: path.join(process.env.SHOTS, `continued-${lang}.png`)});
    assert.equal(after.answer.content, before.answer.content);
    assert.equal(after.answer.sig, undefined);
    assert.deepEqual(after.steps, before.steps);
    assert.deepEqual(after.files, before.files);
    assert.equal(await p.locator(".file-card").count(), 2);
    assert.deepEqual(await p.evaluate(() => ["posts", "gets", "after"].map(k => localStorage.getItem(k))), ["2", mobile ? "1" : "2", "0"]);
    assert.deepEqual(errors, []);
    console.log(lang, "continued answer, files and steps intact after replay");
    await context.close();
    return;
  }
  // Wait past the coalesced write at stream start. The actual work comes later.
  await p.waitForFunction(() => {
    const conv = JSON.parse(localStorage.getItem("bird.conv." + localStorage.getItem("bird.current")));
    return conv?.turns.at(-1)?.resume?.n === 1;
  });
  await p.evaluate(answer => {
    window.write({ type: "delta", content: " du mois de mai. ".repeat(120) });
    window.write(answer);
  }, answer);
  const dl = '.file-card[data-file="journal.txt"] .card-dl';
  await p.waitForSelector(dl);
  if (scenario === "empty") {
    await p.evaluate(() => window.cut());
    await p.waitForSelector('[data-act="resume-turn"]', { timeout: 17500 });
    assert.equal(await p.evaluate(() => +localStorage.getItem("gets")), 4);
  } else {
    await p.goto("about:blank");
    await p.close();
    p = await visit();
    await p.waitForFunction(() => localStorage.getItem("gets"));
    if (scenario === "stop") {
      await p.click("#btn-stop");
      await p.waitForFunction(() => +localStorage.getItem("cancels") === 1);
    }
    await p.waitForSelector("#conversation:not(.is-busy) .turn-bird");
    assert.equal(await p.evaluate(() => +localStorage.getItem("gets")), scenario === "gone" ? 2 : 1);
  }
  const turn = p.locator(".turn-bird").last();
  if (process.env.SHOTS) await p.screenshot({ path: path.join(process.env.SHOTS, `reopen-${lang}-${scenario}.png`) });
  assert.match(await turn.innerText(), /Visite terminée/);
  if (scenario === "gone") {
    assert.match(await turn.innerText(), /Réponse conservée|Answer saved/);
    assert.match(await turn.innerText(), /plus disponible|no longer available/);
    assert.equal(await turn.locator(".notice-details").count(), 0);
  }
  if (scenario === "stop") assert.equal(await turn.locator(".notice-error").count(), 0);
  assert.equal(await p.evaluate(() => +localStorage.getItem("posts")), 1);
  const download = p.waitForEvent("download");
  await p.click(dl);
  assert.equal(await fs.readFile(await (await download).path(), "utf8"), note);
  assert.deepEqual(errors, []);
  console.log(lang, scenario, "message and file intact, one submission");
  await context.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    await test(browser, "fr", "retry");
    await test(browser, "en", "retry-replaced");
    await test(browser, "en", "retry-switch");
    await test(browser, "en", "retry-delete");
    await test(browser, "fr", "confirm");
    await test(browser, "en", "confirm");
    await test(browser, "fr", "pdf");
    await test(browser, "en", "pdf");
    await test(browser, "fr", "continue");
    await test(browser, "en", "continue");
    await test(browser, "fr", "gone");
    await test(browser, "en", "stop");
    await test(browser, "fr", "empty");
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
