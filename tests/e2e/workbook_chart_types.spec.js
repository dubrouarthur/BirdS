// BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9727
// Real workbook reader and viewer, using a local workbook generated in memory.
const { chromium } = require("playwright");
const { execFileSync } = require("node:child_process");
const path = require("node:path");
const assert = require("node:assert/strict");

const data = execFileSync(path.resolve(__dirname, "../../.venv/bin/python"), ["-I", "-B", "-c", `
from openpyxl import Workbook
from openpyxl.chart import RadarChart, BarChart, BubbleChart, ScatterChart, Series, Reference
import io, sys
wb = Workbook()
wb.remove(wb.active)
for kind in ("radar", "radar_filled", "stacked_hbar", "scatter", "bubble"):
    sheet = wb.create_sheet(kind)
    sheet.append(["Axe", "Paris", "Lyon", "x", "Taille"])
    labels = ["Vitesse", "Fiabilité", "Coût", "Autonomie", "Simplicité", "Connectivité"]
    if kind == "radar_filled":
        labels.extend("Indicateur étendu " + str(n) for n in range(10))
    for i, label in enumerate(labels):
        sheet.append([label, 4+i, 12-i%4, i+1, 1+i])
    def col(k):
        return Reference(sheet, min_col=k, min_row=2, max_row=len(labels)+1)
    if kind in ("scatter", "bubble"):
        chart = BubbleChart() if kind == "bubble" else ScatterChart()
        for i, title in enumerate(("Paris", "Lyon"), 2):
            chart.series.append(Series(col(i), col(4), col(5) if kind == "bubble" else None, title=title))
    else:
        if kind.startswith("radar"):
            chart = RadarChart()
            chart.radarStyle = "filled" if kind.endswith("filled") else "marker"
        else:
            chart = BarChart()
            chart.type, chart.grouping = "bar", "percentStacked"
        chart.add_data(Reference(sheet, min_col=2, max_col=3, min_row=1, max_row=len(labels)+1), titles_from_data=True)
        chart.set_categories(col(1))
    chart.title = "Paris et Lyon"
    sheet.add_chart(chart, "A2")
out = io.BytesIO()
wb.save(out)
sys.stdout.buffer.write(out.getvalue())
`]).toString("base64");

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined });
  try {
    for (const phone of [false, true]) {
      const page = await browser.newPage({ viewport: { width: phone ? 360 : 1280, height: 840 },
        isMobile: phone, hasTouch: phone, colorScheme: phone ? "dark" : "light" });
      page.setDefaultTimeout(7500);
      const errors = [];
      page.on("pageerror", (e) => errors.push(e.message));
      await page.goto(process.env.BIRD_URL || "http://127.0.0.1:9727/", { waitUntil: "networkidle" });
      if (await page.locator("#welcome-start").isVisible()) await page.click("#welcome-start");
      await page.addStyleTag({ url: "/static/workbook.css" });
      const read = await page.evaluate(async ({ data, phone }) => {
        const { __test: { Viewer } } = await import("/static/workbook.js");
        window.viewer = new Viewer({ name: "comparaison.xlsx", content: data, encoding: "base64" }, phone ? "en" : "fr");
        await viewer.open("full");
        return viewer.sheets.map((s) => [s.name, s.charts?.[0]?.spec?.type]);
      }, { data, phone });
      assert.deepEqual(read.map(([name, type]) => type), ["radar", "radar_filled", "stacked_hbar", "scatter", "bubble"]);
      for (const [kind] of read) {
        await page.evaluate(async (name) => {
          await viewer.switchSheet(name);
          viewer.revealChart();
        }, kind);
        const chart = page.locator(".wb-chartbox");
        await chart.locator(".c2-kind-" + kind).waitFor();
        await chart.locator(".c2-title-row button").click();
        const box = page.locator(".wb-plot[open]");
        const plot = box.locator(".c2-plot");
        await plot.focus();
        await plot.press("Home");
        const tip = box.locator(".chart-tip.is-shown");
        assert.match(await tip.innerText(), /Paris/);
        if (kind === "stacked_hbar") {
          assert.match(await tip.innerText(), /25\s*%/);
          assert.equal(await box.locator("tbody tr").first().locator("td").first().textContent(), "4");
        }
        if (kind === "bubble") {
          assert.equal(await box.locator("thead th").count(), 4);
          assert.match(await tip.innerText(), phone ? /Size/ : /Taille/);
        }
        if (kind.startsWith("radar")) {
          assert.equal(await box.locator(".c2-area").count(), kind === "radar_filled" ? 2 : 0);
          assert.equal(await box.locator(".chart-label").count(), kind === "radar" ? 6 : 16);
          const overlaps = await plot.evaluate((p) => {
            const labels = [...p.querySelectorAll(".chart-label")].map((e) => e.getBoundingClientRect());
            return labels.some((a, i) => labels.slice(i + 1).some((b) =>
              Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 &&
              Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1));
          });
          assert.equal(overlaps, false, kind);
        }
        await plot.press("Escape");
        const first = box.getByRole("button", { name: "Paris", exact: true });
        await first.click();
        assert.equal(await first.getAttribute("aria-pressed"), "false");
        assert.equal(await box.locator(".c2-mark.series-1").count(), 0);
        assert.ok(await box.locator(".c2-mark.series-2").count() > 0);
        await first.click();
        assert.equal(await first.getAttribute("aria-pressed"), "true");
        assert.ok(await box.locator(".c2-mark.series-1").count() > 0);
        assert.ok(await box.evaluate((d) => d.scrollWidth <= d.clientWidth + 1));
        if (process.env.SHOTS) await box.screenshot({ path: path.join(process.env.SHOTS, kind + (phone ? "-phone" : "") + ".png") });
        await page.keyboard.press("Escape");
        await box.waitFor({ state: "detached" });
      }
      assert.deepEqual(errors, []);
      await page.close();
      console.log(phone ? "Mobile EN" : "Desktop FR", "five Excel charts inspected");
    }
  } finally {
    await browser.close();
  }
})().catch((e) => { console.error(e); process.exitCode = 1; });
