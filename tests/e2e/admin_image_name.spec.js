// Local, scripted browser test, no live admin session, model request or network.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const web = path.resolve(__dirname, "../../birds/web");
const read = file => fs.readFileSync(path.join(web, file), "utf8");
const html = read("admin_images.py").split('PAGE = """')[1].split('"""')[0];

(async () => {
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM || undefined});
  try {
    for (const lang of ["fr", "en"]) {
      const mobile = lang === "fr";
      const page = await browser.newPage({ viewport: { width: mobile ? 360 : 1280, height:800 },
        hasTouch:mobile, colorScheme:mobile ? "dark" : "light" });
      page.setDefaultTimeout(5000);
      await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ lang })), lang);
      const endpoint = {
        id: "hf-qwen-image", label: "Qwen-Image (Hugging Face)", model: "Qwen/Qwen-Image-2512",
        model_label: "Qwen-Image-2512", provider: "", key_env: "HF_TOKEN", enabled:true,
        default:true, kind:"hf_providers", license:"Apache-2.0", steps:0, base_url:"https://router.huggingface.co",
        rate_defaults:{cost_micros:20000, price_micros:33334, edit_cost_micros:30000, edit_price_micros:50000},
      };
      const data = { source:"console", max:12, endpoints:[endpoint], active:endpoint.id,
        kinds:[{ id:endpoint.kind, fr:"Hugging Face", en:"Hugging Face" }] };
      const writes = [], errors = [];
      page.on("pageerror", e => errors.push(e.message));
      await page.route("**/*", route => {
        const request = route.request(), url = new URL(request.url());
        const file = url.pathname;
        if (file === "/admin/images") return route.fulfill({ contentType:"text/html", body:html });
        if (file === "/api/admin/images") return route.fulfill({ json:data });
        if (file === "/api/admin/images/" + endpoint.id && request.method() === "PUT") {
          writes.push(request.postDataJSON());
          Object.assign(endpoint, writes.at(-1));
          return route.fulfill({ json:data });
        }
        if (file.startsWith("/admin/images/assets/"))
          return route.fulfill({ path:path.join(web,"admin_images_static",path.basename(file)) });
        if (file === "/admin/assets/cloud-margin.js") return route.fulfill({ path:path.join(web,"admin/cloud-margin.js") });
        if (file === "/admin/assets/admin.css") return route.fulfill({ path:path.join(web,"admin/admin.css") });
        return route.abort();
      });
      await page.goto("http://127.0.0.1/admin/images");
      await page.locator(".img-ep").waitFor();
      assert.doesNotMatch(await page.locator("#main").innerText(), /\bnull\b/); // no form open: no stray text
      const open = async () => {
        await page.locator(".img-actions button").nth(1).click();
        await page.locator("#img-form").waitFor();
        const visible = await page.locator("#main").evaluate(el => [el.innerText,
          ...Array.from(el.querySelectorAll("input:not([type=hidden])"), input => input.value)].join(" "));
        assert.doesNotMatch(visible, /qwen/i);
        assert.doesNotMatch(visible, /birdimage/); // the internal id stays in the data
        assert.match(visible, /BirdImage v1/);
        assert.match(visible, /Apache-2.0/);
        assert.match(await page.title(), /^BirdImage v1 · /);
      };
      const save = async () => {
        await page.locator('#img-form button[type=submit]').click();
        await page.locator("#img-form").waitFor({ state:"detached" });
      };
      const hints = page.locator('.img-prices [role="status"]');
      const clean = text => text.replace(/\s+/g," ");
      await open();
      const pricing = clean(await page.locator(".img-prices").innerText());
      assert.match(pricing, mobile ? /1 crédit vaut 1 € HT/ : /1 credit is €1 excl. VAT/);
      assert.match(pricing, mobile ? /tarif automatique de Bird.*40 % de marge/ : /Bird’s automatic rate.*40% margin/);
      assert.doesNotMatch(pricing, /minimum|fees|reserve|frais|réserve|5 €|€5/i);
      assert.match(clean(await hints.first().innerText()), mobile ?
        /Marge brute HT · 40 % Suggestion pour 40 % de marge · 0,033334 crédits/ :
        /Gross margin excl. VAT · 40% Suggested for a 40% margin · 0.033334 credits/);
      assert.match(clean(await hints.last().innerText()), /· 40 ?%.*0[,.]05/);
      assert.equal(await page.locator("[name=price_micros]").getAttribute("placeholder"), mobile ? "0,033334" : "0.033334");
      assert.equal(await page.locator("[name=edit_price_micros]").getAttribute("placeholder"), mobile ? "0,05" : "0.05");
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      await page.locator('input[name=steps]').fill("5");
      await save();
      // the form shows the public name; kept as it is, the label is stored as the internal id, as the server wrote it
      assert.equal(writes[0].label, "birdimage");
      assert.equal(writes[0].model, endpoint.model);
      assert.equal(writes[0].steps, 5);
      assert.equal(writes[0].license, endpoint.license);
      await open();
      await page.locator("#img-form .field button").click();
      assert.equal(await page.locator("[name=cost_micros]").getAttribute("placeholder"), mobile ? "0,02" : "0.02");
      await page.locator("input[name=model]").fill("publisher/model-id");
      assert.doesNotMatch(await page.locator("[name=cost_micros]").getAttribute("placeholder"), /[0-9]/);
      assert.equal(await hints.first().textContent(), "");
      await save();
      assert.equal(writes[1].model, "publisher/model-id");
      assert.equal(writes[1].cost_micros, undefined);
      await open();
      const cost = page.locator("[name=cost_micros]"), price = page.locator("[name=price_micros]");
      const submit = page.locator("#img-form [type=submit]");
      const send = () => mobile ? submit.tap() : submit.press("Enter");
      await cost.fill("0,020001");
      await send();
      assert.equal(await price.evaluate(el => el === document.activeElement), true);
      for (const invalid of ["0", "-1", "100.000001", "0.1123651"]) {
        await price.fill(invalid);
        await send();
        assert.equal(await price.evaluate(el => el === document.activeElement), true);
        assert.equal(writes.length, 2);
      }
      await price.fill("0.060003");
      assert.match(clean(await hints.first().innerText()), /· 66[,.]67 ?%/);
      await price.fill("0.012");
      assert.match(clean(await hints.first().innerText()), /· -66[,.]68 ?%.*0[,.]033335/);
      await page.locator("[name=edit_cost_micros]").fill(".03");
      await page.locator("[name=edit_price_micros]").fill("0,04");
      assert.match(clean(await hints.last().innerText()), /· 25 ?%.*0[,.]05/);
      assert.equal(await page.locator("#img-form-error").isVisible(), false);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      if (process.env.BIRD_IMAGE_PROOF) {
        await page.locator(".img-prices").evaluate(el => el.scrollIntoView({block:"center"}));
        await page.locator(".img-prices").screenshot({
          path:path.join(process.env.BIRD_IMAGE_PROOF, "image-" + lang + ".png") });
      }
      await send();
      await page.locator("#img-form").waitFor({ state:"detached" });
      assert.deepEqual([writes[2].cost_micros,writes[2].price_micros,writes[2].edit_cost_micros,
        writes[2].edit_price_micros], [20001,12000,30000,40000]);
      assert.match(clean(await page.locator(".img-facts").innerText()), /· -66[,.]68 ?%.*· 25 ?%/);
      await open();
      assert.equal(await price.inputValue(), mobile ? "0,012" : "0.012");
      await cost.fill("");
      await price.fill("");
      await save();
      assert.deepEqual([writes[3].cost_micros,writes[3].price_micros,writes[3].edit_cost_micros,
        writes[3].edit_price_micros],[null,null,30000,40000]);
      await open();
      await page.locator("input[name=model]").fill("publisher/another-model");
      page.once("dialog", async dialog => {
        assert.match(dialog.message(), /fournisseur|provider/i);
        await dialog.dismiss();
      });
      await send();
      assert.equal(writes.length, 4);
      assert.equal(await page.locator("input[name=model]").inputValue(), "publisher/another-model");
      page.once("dialog", dialog => dialog.accept());
      await save();
      assert.equal(writes[4].model, "publisher/another-model");
      assert.equal(writes[4].edit_cost_micros, 30000);
      assert.deepEqual(errors, []);
      await page.close();
      console.log(lang, "BirdImage v1");
    }
  } finally { await browser.close(); }
})();
