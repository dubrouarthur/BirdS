// Local demo only. Health, the served model and the complete chat stream are fixtures.
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require("playwright");
const { navTo } = require("./nav-ui");
const root = new URL(process.env.BIRD_URL || "http://127.0.0.1:9707/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(root.hostname));
const bird = "bird-35b";
const external = [
  {
    id: "gpt-oss-120b", label: "GPT-OSS 120B", short: "GPT-OSS", served: "openai/gpt-oss-120b:deepinfra",
    description: { fr: "Modèle externe pour le raisonnement et les outils", en: "External model for reasoning and tools" },
    capabilities: { images: null, context_tokens: 131072, effort: true, thinking: true, tools: true },
    intensity: "higher",
  },
  {
    id: "deepseek-v41-flash", label: "DeepSeek V4.1 Flash", short: "DeepSeek",
    served: "deepseek-ai/DeepSeek-V4.1-Flash-1214:cloudflare",
    description: { fr: "Modèle externe pour les textes longs et les images", en: "External model for long documents and images" },
    capabilities: { images: "native", context_tokens: 1048576, effort: true, thinking: true, tools: true },
    intensity: "high",
  },
];
const usage = { month: "2026-12", percent: 42, version: 2, simulation: true };
const factory = { id: "bird-35b-factory", label: "Bird Factory", available: true, local: false, intensity: "standard",
  description: { fr: "Demandes courantes", en: "Everyday questions" } };
const health = {
  modes: { server: true }, default_mode: "server", model_choice: true, bird_local: false,
  models_off: false, model_state: "ready", model_label: "Bird Full", accounts: true, cloud_usage: usage,
  models: [
    { id: bird, label: "Bird Full", available: true, default: true, intensity: "standard",
      description: { fr: "Documents et outils", en: "Documents and tools" } },
    ...external.map(({ id, label, description, capabilities, intensity }) =>
      ({ id, label, description, capabilities, intensity, available: true, local: false })),
    factory,
    ...[["qwen3-coder", "Qwen3 Coder"], ["qwen3-vl", "Qwen3 VL"], ["deepseek-v4-pro", "DeepSeek V4 Pro"],
      ["mimo-v26-pro", "MiMo V2.6 Pro"]].map(([id, label]) => ({ id, label, available: true, local: false, intensity: "high" })),
  ],
};

const oss = { ...external[0], id: "ext-oss-120b", short: "OSS 120B", available: true, local: false,
  description: { fr: "Raisonnement et outils", en: "Reasoning and tools" } };
const qwen = { id: "ext-qwen35-397b", label: "Qwen3.5 397B", short: "Qwen397B", available: true, local: false,
  description: { fr: "Documents longs et images", en: "Long documents and images" },
  intensity: "high", capabilities: { images: "native", context_tokens: 262144, thinking: false, tools: true } };

async function check(browser, lang, width, colorScheme, target) {
  const { id, label, short } = target;
  const plan = target === qwen || target === oss;
  // A former route is not permission to select another model with the same public name.
  const stored = plan ? "gpt-oss-120b" : "";
  const remaining = target === qwen ? [factory, oss] : [factory];
  const next = remaining.at(-1);
  const extension = id.startsWith("ext-");
  const changed = extension || (lang === "fr" && colorScheme === "dark" && target === external[0]);
  const tracking = extension && lang === "fr";
  const price = tracking ? "4" : "2";
  let latest = extension ? {
    ...health, ...(tracking && { cloud_usage: undefined, monthly_tracking: true, catalog_version: 4 }),
    models: plan ? [{ ...health.models[0], label: "Bird35B" }, oss, qwen] : [health.models[0], target, target, factory],
  } : health, usageChecks = 0, titles = 0;
  const phone = width === 320, height = phone ? 720 : 840;
  const page = await browser.newPage({ viewport: { width, height }, hasTouch: phone, isMobile: phone,
    locale: lang, colorScheme, serviceWorkers: "block" });
  page.setDefaultTimeout(7500);
  const errors = [], sent = [], tag = [lang, width, colorScheme, short].join("-");
  const prompt = lang === "fr" ? "Combien font deux et trois ?" : "What is two plus three?";
  const open = control => phone ? control.tap() : control.press("Enter");
  const shot = async name => {
    if (process.env.SHOTS) await page.screenshot({ animations: "disabled", path: path.join(process.env.SHOTS, tag + "-" + name + ".png") });
  };
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(({ lang, theme, hostedModel }) => {
    localStorage.setItem("bird.prefs", JSON.stringify({ lang, theme, hostedModel, mode: "server", welcomed: true }));
  }, { lang, theme: colorScheme, hostedModel: stored });
  await page.route("**/*", async r => {
    const req = r.request(), url = new URL(req.url());
    if (url.origin !== root.origin) return r.abort();
    if (url.pathname === "/api/health") return r.fulfill({ json: latest });
    if (url.pathname === "/api/auth/me") return r.fulfill({ json: {
      enabled: true, account: { email: "bird@example.test", tier: "free" },
    } });
    if (url.pathname === "/api/birdcloud/usage") {
      if (url.searchParams.get("summary") === "true") return r.fulfill({ json: {
        ok: true, account: { email: "bird@example.test" }, usage: latest.cloud_usage || usage,
      } });
      usageChecks++;
      latest = { ...latest, cloud_usage: { ...latest.cloud_usage, percent: 100 }, models: [], model_state: "down" };
      return r.fulfill({ json: { ok: true, account: { email: "bird@example.test" }, usage: latest.cloud_usage } });
    }
    if (url.pathname === "/api/title") titles++;
    if (url.pathname !== "/api/chat") {
      if (url.pathname.startsWith("/api/")) return r.fulfill({ json: {} });
      return r.continue();
    }
    sent.push({ displayed: req.headers()["x-bird-displayed-model"], version: req.headers()["x-bird-price-version"], body: req.postDataJSON() });
    if (changed && sent.length === 2) {
      latest = { ...latest, model_label: factory.label, models: [{ ...factory, default: true }, ...remaining.slice(1)],
        ...(tracking ? { catalog_version: 5, model_choice: remaining.length > 1 } : { cloud_usage: { ...usage, version: 3 } }) };
      return r.fulfill({ status: 409, json: { detail: { code: "cloud_price_changed" } } });
    }
    const active = sent.length >= 3 ? next : target;
    const events = [
      { type: "answer", content: "5" },
      { type: "usage", model_id: active.id, model_label: active.label, model: active.served || "private-name",
        prompt_tokens: 120, completion_tokens: 23, seconds: 2, tokens_kind: "counted",
        tool_calls: 0, bytes_fetched: 0, thinking: false },
      { type: "done" },
    ];
    return r.fulfill({ contentType: "text/event-stream",
      body: events.map(e => "data: " + JSON.stringify(e) + "\n\n").join("") });
  });
  try {
    await page.goto(root.href, { waitUntil: "domcontentloaded" });
    const picker = page.locator("#md-button"), menu = page.locator("#model-menu"), input = page.locator("#composer-input");
    await picker.waitFor();
    assert.equal(await picker.getAttribute("data-model"), stored ? "" : bird);
    if (stored) assert.equal(await picker.getAttribute("title"), lang === "fr" ? "Choisir" : "Choose");
    else if (phone) assert.equal(await picker.locator(".md-pill-short").innerText(), "Bird35B");
    await input.fill(prompt);
    await open(stored ? page.locator("#btn-send") : picker);
    await menu.waitFor();
    const choices = () => menu.locator(".md-opt").evaluateAll(nodes => nodes.map(el => el.dataset.model));
    if (target === external[0] && colorScheme === "light") {
      // Daily quota servers without monthly usage or a provider change still
      // need to refresh a visible model menu and the current message limits.
      latest = { ...health, cloud_usage:undefined, models:[health.models[0], oss],
        quota:{tier:"free", reset_in:1000, messages:{limit:30,remaining:2}} };
      await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
      await menu.locator('[data-model="ext-oss-120b"]').waitFor();
      latest = { ...latest, models:[health.models[0], qwen],
        quota:{tier:"free", reset_in:1000, messages:{limit:30,remaining:0}} };
      await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
      await menu.locator('[data-model="ext-qwen35-397b"]').waitFor();
      await page.locator('#quota-card[data-scope="messages"]').waitFor();
      assert.equal(await input.inputValue(),prompt);
      latest = {...health,quota:null};
      await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
      await menu.locator('[data-model="gpt-oss-120b"]').waitFor();
      await page.locator("#quota-card").waitFor({state:"hidden"});
      assert.equal(sent.length,0);
    }
    if (plan) {
      assert.deepEqual(await choices(), [bird, oss.id, qwen.id]);
      assert.equal(await menu.locator('.md-opt[aria-checked="true"]').count(), 0);
    }
    assert.equal(await menu.locator('[role="menuitemradio"][data-model^="bird-35b"]').count(), 1);
    assert.match(await menu.innerText(), /Bird35B/);
    assert.doesNotMatch(await menu.innerText(), /Bird (?:Factory|Full)/);
    const item = menu.locator('[role="menuitemradio"][data-model="' + id + '"]');
    assert.equal(await item.getAttribute("aria-checked"), "false");
    const hint = item.locator(".rf-opt-hint");
    const more = lang === "fr" ? "Consommation plus rapide" : "Uses your allowance faster";
    const high = lang === "fr" ? "Consommation élevée" : "High usage";
    const providers = /Hugging\s*Face|Inference Providers?|OVH(?:cloud)?/i;
    assert.doesNotMatch(await menu.textContent(), providers); // Includes collapsed details.
    const expected = lang === "fr" ? "Voit les images · Réflexion" : "Sees images · Reasoning";
    const capability = target.capabilities.effort ? expected + (lang === "fr" ? " approfondie" : "") : expected;
    const summary = lang === "en" && target.capabilities.effort ? "Sees images · Deep reasoning" : capability;
    const specialty = plan ? target.description[lang] : extension ? (target.summary || summary) : target === external[0]
      ? (lang === "fr" ? "Raisonnement et outils" : "Reasoning and tools")
      : (lang === "fr" ? "Textes longs et images" : "Long documents and images");
    assert.equal(await hint.innerText(), specialty + " · " + (target.intensity === "higher" ? more : high));
    if (tracking) assert.equal(await menu.locator("#md-month").count(), 0);
    else assert.match(await menu.locator("#md-month").innerText(), /42\s*% · Estima/);
    assert.doesNotMatch(await menu.innerText(), /€|crédits?|credits?|jetons?|tokens?/i);
    assert.ok(await hint.evaluate(el => el.scrollWidth <= el.clientWidth + 1 && el.scrollHeight <= el.clientHeight + 1),
      "The model hint must not be truncated");
    if (!phone) {
      const position = plan ? (await choices()).indexOf(id) : extension ? 1 : external.indexOf(target) + 1;
      for (let i = 0; i < position; i++) await page.keyboard.press("ArrowDown");
      assert.ok(await item.evaluate(el => document.activeElement === el));
    }
    await menu.evaluate(el => Promise.all(el.getAnimations().map(anim => anim.finished)));
    await shot("menu");
    if (plan) {
      assert.match(await menu.getByRole("status").innerText(), /Vérifiez votre offre|Review your plan/);
      assert.ok(await menu.evaluate(el => {
        const alerts = Array.from(document.querySelectorAll("#toasts .toast"), t => t.getBoundingClientRect());
        return [...el.querySelectorAll("#md-month, .md-opt")].every(choice => {
          const c = choice.getBoundingClientRect();
          return alerts.every(a => a.bottom <= c.top || a.top >= c.bottom || a.right <= c.left || a.left >= c.right);
        });
      }), "An expired choice must not cover the replacement models or their usage");
    }
    assert.ok(await menu.evaluate(el => {
      const box = el.getBoundingClientRect();
      return box.left >= 0 && box.right <= innerWidth + 1 && box.top >= 0 && box.bottom <= innerHeight + 1 &&
        el.scrollWidth <= el.clientWidth;
    }));
    if (phone) await item.tap();
    else await page.keyboard.press("Enter");
    await menu.waitFor({ state: "hidden" });
    assert.equal(await picker.getAttribute("data-model"), id);
    assert.ok((await picker.getAttribute("aria-label")).includes(label));
    assert.doesNotMatch(await picker.getAttribute("aria-label"), providers);
    assert.doesNotMatch(await picker.textContent(), providers);
    if (!phone) assert.ok(await picker.evaluate(el => document.activeElement === el));
    assert.equal(await input.inputValue(), prompt);
    assert.equal(sent.length, 0);
    await shot("selected");
    if (target === qwen) {
      const agent = lang === "fr" ? "Réglage de l’agent" : "Agent setting";
      const level = page.locator("#rf-button");
      assert.ok((await level.getAttribute("aria-label")).includes(agent));
      await open(level);
      await page.locator("#rf-menu").waitFor();
      assert.equal(await page.locator("#rf-menu-title").textContent(), agent);
      await page.locator("#rf-range").press("End");
      assert.equal(await page.locator("#rf-button").getAttribute("data-level"), "albatros");
      assert.doesNotMatch(await page.locator("#rf-menu").innerText(), providers);
      await shot("agent");
      await page.keyboard.press("Escape");
    }
    const visible = picker.locator(phone ? ".md-pill-short" : ".md-pill-name");
    assert.equal(await visible.innerText(), phone ? short : label);
    assert.ok(await visible.evaluate(async el => {
      await document.fonts.ready;
      const name = document.createRange();
      name.selectNodeContents(el);
      return el.clientWidth > 0 && name.getBoundingClientRect().width <= el.getBoundingClientRect().width;
    }), "The selected model name must not be truncated, even by a fraction of a pixel");
    if (phone) await page.locator("#btn-send").tap();
    else await input.press("Control+Enter");
    await page.waitForSelector("#conversation:not(.is-busy) .turn-bird .md");
    assert.equal(sent.length, 1);
    assert.equal(sent[0].body.messages.at(-1).content, prompt);
    assert.equal(sent[0].body.model, id);
    if (target === qwen) assert.equal(sent[0].body.reflexion, "albatros");
    assert.equal(sent[0].displayed, id);
    assert.equal(sent[0].version, price);
    const receipt = page.locator(".turn-bird .receipt-fold");
    await open(receipt.locator(".receipt-chip"));
    await open(receipt.locator(".receipt-detail > summary"));
    const model = receipt.getByRole("row", {
      name: (lang === "fr" ? "Modèle " : "Model ") + label, exact: true,
    }).locator("td");
    await model.waitFor();
    await model.evaluate(el => el.scrollIntoView({ block: "center", behavior: "instant" }));
    assert.ok(await model.evaluate(el => {
      const box = el.getBoundingClientRect();
      return el.contains(document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2));
    }), "The model name must be readable above the composer");
    await shot("receipt");
    assert.equal(await model.innerText(), label);
    assert.doesNotMatch(await receipt.innerText(), /Bird\s?35 Factory|bird-35b-factory/i);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    // History identifies the model which actually answered, even after the next model changes.
    await open(picker);
    await menu.waitFor();
    assert.equal(await item.getAttribute("aria-checked"), "true");
    if (phone) await menu.locator('[data-model="' + bird + '"]').tap();
    else {
      await page.keyboard.press("Home");
      await page.keyboard.press("Enter");
    }
    await menu.waitFor({ state: "hidden" });
    assert.equal(await picker.getAttribute("data-model"), bird);
    assert.equal(await model.innerText(), label);
    assert.equal(titles, 0, "No extra title request for an explicit model");
    assert.equal(sent.length, 1);
    if (extension) {
      await open(picker);
      await open(item);
      await menu.waitFor({ state: "hidden" });
    }
    if (changed) {
      await input.fill("Garde le brouillon");
      await page.setInputFiles("#file-input", { name: "note.txt", mimeType: "text/plain", buffer: Buffer.from("Note") });
      await page.locator("#attachments").getByText("note.txt").first().waitFor();
      await page.waitForSelector("#btn-send:enabled");
      await open(page.locator("#btn-send"));
      await page.waitForFunction(() => document.querySelector("#composer-input").value === "Garde le brouillon" &&
        document.querySelector("#md-button").dataset.model === "");
      assert.equal(sent.length, 2);
      assert.equal(sent[1].version, price);
      assert.equal(sent[1].body.model, extension ? id : bird);
      if (extension) assert.equal(sent[1].displayed, id);
      await page.locator("#attachments").getByText("note.txt").first().waitFor();
      await open(page.locator("#btn-send"));
      await menu.waitFor();
      assert.deepEqual(await choices(), remaining.map(m => m.id));
      assert.equal(await menu.locator('.md-opt[aria-checked="true"]').count(), 0);
      if (plan) {
        assert.ok(!(await menu.textContent()).includes(label));
        assert.equal(await input.inputValue(), "Garde le brouillon");
        assert.equal(await menu.locator('[data-act="arena"]').count(), remaining.length > 1 ? 1 : 0);
      }
      assert.equal(sent.length, 2);
      await shot("changed");
      await open(menu.locator('.md-opt[data-model="' + next.id + '"]'));
      await menu.waitFor({ state: "hidden" });
      assert.equal(await picker.getAttribute("data-model"), next.id);
      if (phone) assert.equal(await picker.locator(".md-pill-short").innerText(), next.short || "Bird35B");
      await open(page.locator("#btn-send"));
      await page.locator("#conversation:not(.is-busy) .turn-bird .md").nth(1).waitFor();
      assert.equal(sent.length, 3);
      assert.equal(sent[2].displayed, next.id);
      assert.equal(sent[2].version, tracking ? (next === oss ? "5" : undefined) : "3");
      assert.equal(sent[2].body.model, next === oss ? next.id : undefined);
      assert.equal(sent[2].body.attachments[0].content, "Note");
    }
    assert.equal(usageChecks, 0);
    if (target === external[1]) {
      if (phone) await page.locator("#btn-menu").tap();
      await navTo(page, "#nav-account");
      const account = page.locator("#account-panel");
      await account.locator('[role="progressbar"][aria-valuenow="100"]').waitFor();
      assert.equal(usageChecks, 1);
      assert.match(await account.innerText(), /100\s*%/);
      assert.doesNotMatch(await account.innerText(), /€|crédits?|credits?|jetons?|tokens?/i);
      await shot("account");
      await page.keyboard.press("Escape");
      await account.waitFor({ state: "hidden" });
      await open(picker);
      await menu.waitFor();
      assert.match(await menu.locator("#md-month").innerText(), /100\s*%/);
    }
    assert.deepEqual(errors, []);
    console.log(tag, "OK");
  } finally {
    await page.close();
  }
}

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.BROWSER_PATH || undefined });
  try {
    for (const [lang, width, theme, target] of [
      ["fr", 320, "dark", qwen], ["en", 320, "light", oss],
      ["fr", 1280, "light", oss], ["en", 1280, "dark", qwen],
    ]) await check(browser, lang, width, theme, target);
    for (const [lang, width, theme] of [["fr", 320, "dark"], ["en", 1280, "light"]]) {
      await check(browser, lang, width, theme, {
        id: "ext-inkling-2-small", label: "Inkling-2-Small", short: "Inkling", available: true, local: false,
        description: { fr: "Documents longs et images via Hugging Face", en: "Long documents and images via Hugging Face" },
        intensity: "higher", capabilities: { images: "native", context_tokens: 1048576, thinking: true,
          effort: true, effort_levels: { colibri: "minimal", faucon: "medium", albatros: "max" }, tools: true },
      });
    }
    for (const [lang, provider, label, short] of [
      ["fr", "Hugging Face Inference Providers", "Qwen3-Coder-30B-A3B-Instruct", "Qwen 30B"],
      ["en", "OVHcloud AI Endpoints", "Mistral Small 3.2 24B Instruct", "Mistral24B"],
      ["fr", "", "GPT-OSS-20B", "OSS 20B"],
    ]) {
      await check(browser, lang, 320, lang === "fr" ? "dark" : "light", {
        id: "ext-" + label.toLowerCase().replace(/[^a-z0-9]/g, "-"), label, short, available: true, local: false,
        description: provider ? { fr: "Modèle externe via " + provider, en: "External model via " + provider }
          : { fr: "Raisonnement et outils", en: "Reasoning and tools" },
        summary: provider ? "" : "Raisonnement et outils", intensity: "high",
        capabilities: { images: "native", context_tokens: 65536, thinking: true, tools: true },
      });
    }
    for (const width of [320, 1280]) for (const lang of ["fr", "en"]) {
      for (const theme of ["light", "dark"]) for (const target of external) {
        await check(browser, lang, width, theme, target);
      }
    }
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
