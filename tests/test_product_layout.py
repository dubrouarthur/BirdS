"""Product template with the shared kit styles in a real, offline Chromium."""
import json
import subprocess
import tempfile

from birds.canvas import codekit
from tests.test_runner_check import CHROMIUM, NODE, PLAYWRIGHT, needs_browser

CHECK = """
const { chromium } = require(process.env.BIRD_PLAYWRIGHT);
const files = JSON.parse(require("fs").readFileSync(0, "utf8"));
(async () => {
  const browser = await chromium.launch({ executablePath: process.env.BIRD_CHROMIUM });
  const result = {};
  try {
    for (const width of [360, 700, 1280]) {
      const page = await browser.newPage({ viewport: { width, height: 800 } });
      page.setDefaultTimeout(3000);
      await page.route("**/*", route => {
        const {origin, pathname} = new URL(route.request().url());
        const name = pathname.slice(1);
        if (origin !== "https://product.invalid" || !Object.hasOwn(files, name)) return route.abort();
        const type = name.endsWith(".css") ? "text/css" : name.endsWith(".js") ? "text/javascript" : "text/html";
        return route.fulfill({ contentType: type + "; charset=utf-8", body: files[name] });
      });
      await page.goto("https://product.invalid/index.html");
      await page.getByRole("button", { name: "Vue de dos" }).click();
      await page.locator("#plus").click();
      await page.locator("#add").click();
      result[width] = await page.evaluate(() => {
        const title = document.querySelector("h1").getBoundingClientRect();
        // Measure the actual buttons. Their grid container can fit even when they escape it.
        const images = [...document.querySelectorAll(".shot")].map(e => e.getBoundingClientRect());
        const tone = e => e.style.getPropertyValue("--tone");
        const selected = tone(document.querySelector("#hero"));
        return {
          count: images.length,
          separated: images.every(r => r.width > 0 && r.height > 0 &&
            (r.right <= title.left || r.bottom <= title.top)),
          overflow: document.documentElement.scrollWidth - innerWidth,
          imageChanged: !!selected && selected === tone(document.querySelectorAll(".thumbs button")[1]),
          cart: document.querySelector("#cart-count").textContent,
        };
      });
      await page.close();
    }
    console.log(JSON.stringify(result));
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
"""


@needs_browser
def test_product_gallery_keeps_clear_of_title_and_cart_works():
    files = {f["name"]: f["text"] for f in codekit.apply_kit(codekit.template_files("product"))}
    # Chromium creates a Unix socket under TMPDIR. Nested release directories
    # can exceed the platform's socket path limit before the page even opens.
    with tempfile.TemporaryDirectory(prefix="product", dir="/tmp") as profile:
        env = {"LANG": "C.UTF-8", "PATH": "/usr/bin:/bin", "HOME": profile, "TMPDIR": profile,
               "BIRD_CHROMIUM": CHROMIUM, "BIRD_PLAYWRIGHT": PLAYWRIGHT}
        result = subprocess.run([NODE, "-e", CHECK], input=json.dumps(files), env=env, check=False,
                                capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        str(width): {"count": 4, "separated": True, "overflow": 0, "imageChanged": True, "cart": "2"}
        for width in (360, 700, 1280)
    }
