// Press documents as PDF (A4) with the pre-installed Playwright (Chromium); never run `playwright install`.
//   .venv/bin/python press/src/docs.py /tmp/press-docs && node press/src/pdf.js /tmp/press-docs
// Writes press/pdf/<name>.pdf from every <name>.html of the folder (pages made by docs.py), page numbers in the footer.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const SRC = path.resolve(process.argv[2] || "/tmp/press-docs");
const OUT = path.resolve(__dirname, "../pdf");
fs.mkdirSync(OUT, { recursive: true });

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  for (const f of fs.readdirSync(SRC).filter((x) => x.endsWith(".html")).sort()) {
    await p.goto("file://" + path.join(SRC, f), { waitUntil: "load" });
    await p.evaluate(() => document.fonts.ready);
    const en = (await p.getAttribute("html", "lang")) === "en";
    const fiche = ((await p.getAttribute("html", "class")) || "").includes("fiche"); // the fact sheet holds on one page
    await p.pdf({
      scale: fiche ? 0.84 : 1,
      path: path.join(OUT, f.replace(".html", ".pdf")),
      format: "A4",
      printBackground: true,
      displayHeaderFooter: true,
      headerTemplate: "<span></span>",
      footerTemplate:
        '<div style="width:100%;padding:0 20mm;font:7.5pt sans-serif;color:#52525B;display:flex;justify-content:space-between">' +
        `<span>Bird · askbird.io</span><span>${en ? "Page" : "Page"}&nbsp;<span class="pageNumber"></span> / <span class="totalPages"></span></span></div>`,
      margin: { top: "18mm", bottom: "20mm", left: "20mm", right: "20mm" },
    });
    console.log(path.join(OUT, f.replace(".html", ".pdf")));
  }
  await b.close();
})();
