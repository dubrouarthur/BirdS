// Local, scripted browser test, no live admin session, model request or network.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const web = path.resolve(__dirname, "../../birds/web");
const read = file => fs.readFileSync(path.join(web, file), "utf8");
const html = read("admin_images.py").split('PAGE = """')[1].split('"""')[0];

(async () => {
  const browser = await chromium.launch();
  try {
    for (const lang of ["fr", "en"]) {
      const page = await browser.newPage({ viewport: { width: lang === "fr" ? 360 : 1280, height:800 } });
      page.setDefaultTimeout(5000);
      await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ lang })), lang);
      const endpoint = {
        id: "hf-qwen-image", label: "Qwen-Image (Hugging Face)", model: "Qwen/Qwen-Image-2512",
        model_label: "Qwen-Image-2512", provider: "", key_env: "HF_TOKEN", enabled:true,
        default:true, kind:"hf_providers", license:"Apache-2.0", steps:0, base_url:"https://router.huggingface.co",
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
          return route.fulfill({ json:data });
        }
        if (file.startsWith("/admin/images/assets/"))
          return route.fulfill({ path:path.join(web,"admin_images_static",path.basename(file)) });
        if (file === "/admin/assets/admin.css") return route.fulfill({ path:path.join(web,"admin/admin.css") });
        return route.abort();
      });
      await page.goto("http://127.0.0.1/admin/images");
      const open = async () => {
        await page.locator(".img-actions button").nth(1).click();
        await page.locator("#img-form").waitFor();
        const visible = await page.locator("#main").evaluate(el => [el.innerText,
          ...Array.from(el.querySelectorAll("input:not([type=hidden])"), input => input.value)].join(" "));
        assert.doesNotMatch(visible, /qwen/i);
        assert.match(visible, /Bird Image/);
        assert.match(visible, /Apache-2.0/);
        assert.match(await page.title(), /^Bird Image/);
      };
      const save = async () => {
        await page.locator('#img-form button[type=submit]').click();
        await page.locator("#img-form").waitFor({ state:"detached" });
      };
      await open();
      await page.locator('input[name=steps]').fill("5");
      await save();
      assert.equal(writes[0].model, endpoint.model);
      assert.equal(writes[0].steps, 5);
      assert.equal(writes[0].license, endpoint.license);
      await open();
      await page.locator("#img-form .field button").click();
      await page.locator("input[name=model]").fill("publisher/model-id");
      await save();
      assert.equal(writes[1].model, "publisher/model-id");
      assert.deepEqual(errors, []);
      await page.close();
      console.log(lang, "Bird Image");
    }
  } finally { await browser.close(); }
})();
