// Runs canvas code documents in the real preview frame (/canvas/frame of a running Bird server) and reports, for
// each: whether the page renders, its JavaScript errors (load, then one click on each of up to 6 buttons), the
// requests the frame's CSP blocked (external resources the model asked for), horizontal overflow at 360, 768 and
// 1280 px, a design rubric read from the computed styles (layout, typography, spacing, responsive, dark mode: one
// point each, 0-5), and the features a scripted probe exercises (fill, Enter, toggles, sort, filter, chart). Nothing
// is judged by eye: every number is counted from the browser's own events and computed styles.
//   node scripts/code_check.cjs http://127.0.0.1:9251/ docs.json [shots_dir] > report.json
// docs.json: [{"id": "...", "doc": {kind: "code", code: {...}}, "probe": {...}}]. Uses the preinstalled Playwright.
// probe (all optional): {"fill": "100", "expect": ["chart", "sort", "filter", "text:<s>", "changes", "invalid",
// "h1", "cta", "degree"]}.
const fs = require("fs");
const path = require("path");
const { watch } = require("../deploy/runner/page_probe.cjs");

const WIDTHS = [360, 768, 1280];

async function bundler() {
  const file = path.join(__dirname, "..", "birds", "web", "static", "canvas-code.js");
  if (!fs.existsSync(file)) return null; // the base before this track: one file, wrapped as the panel did
  return import(file);
}

function legacyHtml(code) {
  const lang = code.lang;
  const text = String(code.text || "");
  if (lang === "html")
    return /<html|<!doctype/i.test(text) ? text : `<!doctype html><meta charset="utf-8"><body>${text}</body>`;
  if (lang === "svg") return `<!doctype html><meta charset="utf-8">${text}`;
  if (lang === "js") return `<!doctype html><meta charset="utf-8"><body><script>${text}</script></body>`;
  return "";
}

async function open(browser, base, html, width, scheme = "light") {
  const ctx = await browser.newContext({ viewport: { width, height: 800 }, colorScheme: scheme });
  const page = await ctx.newPage();
  const { errors, blocked } = watch(page); // shared with Bird Runner's page check (deploy/runner/page_probe.cjs)
  await page.goto(new URL("canvas/frame", base).href);
  await page.evaluate((h) => window.postMessage({ bird: "render", html: h }, "*"), html);
  await page.waitForTimeout(900);
  return { ctx, page, errors, blocked };
}

// computed-style reading, inside the page
function shapeOf() {
  const b = document.body;
  const de = document.documentElement;
  const all = b ? [...b.querySelectorAll("*")] : [];
  const vis = all.filter((e) => {
    const r = e.getBoundingClientRect();
    return r.width > 4 && r.height > 4;
  });
  const lum = (c) => {
    const m = String(c).match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const [r, g, bl, a = 1] = m[1].split(/[ ,/]+/).filter(Boolean).map(Number);
    if (a === 0) return null;
    const f = (v) => {
      v /= 255;
      return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
    };
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(bl);
  };
  // the background seen behind the page: the first opaque one of body, html, or a full-width wrapper
  let bg = null;
  for (const el of [b, de, ...vis.slice(0, 6)]) {
    if (!el) continue;
    const l = lum(getComputedStyle(el).backgroundColor);
    if (l != null) {
      bg = l;
      break;
    }
  }
  if (bg == null) bg = 1; // nothing painted: the canvas default (white)
  const textEls = vis.filter((e) => [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim()));
  const ink = textEls.length ? lum(getComputedStyle(textEls[0]).color) : null;
  const bodyCs = b ? getComputedStyle(b) : null;
  const font = bodyCs ? bodyCs.fontFamily : "";
  const p = textEls.find((e) => /^(P|LI|SPAN|TD|LABEL)$/.test(e.tagName)) || textEls[0];
  const pCs = p ? getComputedStyle(p) : null;
  const fs = pCs ? parseFloat(pCs.fontSize) : 16;
  const lh = pCs ? (pCs.lineHeight === "normal" ? 1.2 : parseFloat(pCs.lineHeight) / fs) : 1.2;
  const h = document.querySelector("h1, h2");
  const hs = h ? parseFloat(getComputedStyle(h).fontSize) : 0;
  // two visible children side by side inside a flex or grid box: a designed layout
  let side = false;
  for (const el of vis) {
    const d = getComputedStyle(el).display;
    if (!/flex|grid/.test(d)) continue;
    const kids = [...el.children].filter((k) => {
      const r = k.getBoundingClientRect();
      return r.width > 40 && r.height > 16;
    });
    for (let i = 1; i < kids.length; i++) {
      const a = kids[i - 1].getBoundingClientRect();
      const c = kids[i].getBoundingClientRect();
      if (Math.abs(a.top - c.top) < 8 && c.left >= a.right - 1) {
        side = true;
        break;
      }
    }
    if (side) break;
  }
  const minLeft = textEls.length
    ? Math.min(...textEls.slice(0, 40).map((e) => e.getBoundingClientRect().left))
    : 0;
  return {
    visible: vis.length,
    text: (b?.innerText || "").trim().length,
    overflow: Math.max(de.scrollWidth, b?.scrollWidth || 0) - de.clientWidth,
    bg,
    ink,
    serifDefault: !font || /^(?:"?Times|serif)/i.test(font.trim()),
    lineHeight: Math.round(lh * 100) / 100,
    headingRatio: Math.round((hs / fs) * 100) / 100,
    side,
    minLeft: Math.round(minLeft),
  };
}


// accessibility basics and contrast, inside the page: lang, labelled fields, named buttons, alt texts, pictures that
// did not load (blocked or missing), and the share of text drawn at a WCAG AA contrast against its own background
function a11yOf() {
  const b = document.body;
  if (!b) return null;
  const rgb = (c) => {
    const m = String(c).match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const v = m[1].split(/[ ,/]+/).filter(Boolean).map(Number);
    return { r: v[0], g: v[1], b: v[2], a: v.length > 3 ? v[3] : 1 };
  };
  const L = (c) => {
    const f = (v) => {
      v /= 255;
      return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
    };
    return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b);
  };
  const bgOf = (el) => {
    for (let e = el; e; e = e.parentElement) {
      const cs = getComputedStyle(e);
      if (cs.backgroundImage && cs.backgroundImage !== "none") return null; // a gradient or a picture: not judged
      const c = rgb(cs.backgroundColor);
      if (c && c.a >= 0.9) return c;
    }
    return { r: 255, g: 255, b: 255, a: 1 };
  };
  const vis = (e) => {
    const r = e.getBoundingClientRect();
    const cs = getComputedStyle(e);
    return r.width > 1 && r.height > 1 && cs.visibility !== "hidden" && cs.opacity !== "0";
  };
  const texts = [...b.querySelectorAll("*")].filter(
    (e) => vis(e) && [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim().length > 1),
  );
  let judged = 0;
  let ok = 0;
  const low = [];
  for (const e of texts.slice(0, 200)) {
    const cs = getComputedStyle(e);
    const fg = rgb(cs.color);
    const bg = bgOf(e);
    if (!fg || !bg) continue;
    judged++;
    const a = L(fg);
    const c = L(bg);
    const ratio = (Math.max(a, c) + 0.05) / (Math.min(a, c) + 0.05);
    const size = parseFloat(cs.fontSize);
    const large = size >= 24 || (size >= 18.66 && Number(cs.fontWeight) >= 700);
    if (ratio >= (large ? 3 : 4.5)) ok++;
    else if (low.length < 4) low.push(`${e.tagName.toLowerCase()} ${ratio.toFixed(2)}`);
  }
  const name = (e) =>
    (e.getAttribute("aria-label") || e.getAttribute("aria-labelledby") || e.getAttribute("title") || e.innerText || e.value || "").trim();
  const fields = [...b.querySelectorAll("input, select, textarea")].filter(
    (e) => !["hidden", "submit", "button", "reset"].includes(e.type) && vis(e),
  );
  const unlabelled = fields.filter(
    (e) =>
      !(e.labels && e.labels.length) && !e.getAttribute("aria-label") && !e.getAttribute("aria-labelledby") && !e.title,
  ).length;
  const buttons = [...b.querySelectorAll("button, [role=button]")].filter(vis);
  const unnamed = buttons.filter((e) => !name(e)).length;
  const imgs = [...b.querySelectorAll("img")];
  const noAlt = imgs.filter((e) => !e.hasAttribute("alt")).length;
  const broken = imgs.filter((e) => e.complete && e.naturalWidth === 0).length;
  return {
    lang: !!document.documentElement.getAttribute("lang"),
    fields: fields.length,
    unlabelled,
    buttons: buttons.length,
    unnamed,
    images: imgs.length,
    noAlt,
    broken,
    contrast: judged ? Math.round((ok / judged) * 100) / 100 : 1,
    low,
  };
}

// the text a page shows when its own code failed (the preview's network refusal, a caught error)
const ERROR_SHOWN = /aperçu sans réseau|offline preview has no network|\b(?:erreur|error)\s*:|\bfailed to fetch\b/i;
const errorShown = (text) => ERROR_SHOWN.test(text || "");

// the « invalid » probe submits a form left empty: an error message the page shows is exactly the feature working
// there (code review 10/12/2026: the error_shown rule, written for « changes », had turned it into a failure)
const invalidHandled = (changes, shownError, markedInvalid) => Boolean(changes || shownError || markedInvalid);

async function sig(page) {
  return page.evaluate(() => {
    const b = document.body;
    if (!b) return "";
    // a checkbox's state, and the value of a field the page itself writes (a calculator's read-only display): never
    // the value the probe typed, which would count as a change by itself
    const vals = [...document.querySelectorAll("input, select, textarea")].map((e) =>
      e.type === "checkbox" || e.type === "radio" ? e.checked : e.readOnly || e.disabled ? e.value : "",
    );
    return `${b.innerText.length}:${b.innerText.slice(0, 4000)}|${b.querySelectorAll("*").length}|${vals.join(",")}|${
      [...b.querySelectorAll("[class]")].map((e) => e.className).join(" ").length
    }`;
  });
}

async function probe(page, spec) {
  const out = {};
  const expect = spec.expect || [];
  const start = await sig(page);
  const startText = await page.evaluate(() => (document.body?.innerText || "").toLowerCase());
  if (expect.includes("h1")) out.h1 = (await page.locator("h1:visible").count()) > 0;
  if (expect.includes("cta"))
    out.cta = (await page.locator("button:visible, a[href]:visible, input[type=submit]:visible").count()) > 0;
  if (expect.includes("chart"))
    out.chart = await page.evaluate(() => {
      for (const el of document.querySelectorAll("canvas, svg")) {
        const r = el.getBoundingClientRect();
        if (r.width < 120 || r.height < 80) continue;
        if (el.tagName === "svg") {
          if (el.querySelectorAll("rect, path, polyline, line, circle").length >= 3) return true;
          continue;
        }
        try {
          const c = el.getContext("2d");
          const d = c.getImageData(0, 0, el.width, el.height).data;
          let n = 0;
          for (let i = 3; i < d.length; i += 4 * 7) if (d[i] > 0) n++;
          if (n > 50) return true;
        } catch {
          return true; // a WebGL canvas or tainted: drawn, not readable
        }
      }
      return false;
    });
  if (expect.includes("degree")) out.degree = /\d\s?°/.test(await page.evaluate(() => document.body.innerText));
  if (expect.includes("sort")) {
    const first = () =>
      page.evaluate(() => {
        const row = document.querySelector("tbody tr");
        return row ? row.innerText : "";
      });
    const before = await first();
    const th = page.locator("th:visible").first();
    let ok = false;
    if (await th.count()) {
      try {
        const inner = th.locator("button").first();
        await ((await inner.count()) ? inner : th).click({ timeout: 800 });
        await page.waitForTimeout(150);
        let after = await first();
        if (after === before) {
          await ((await inner.count()) ? inner : th).click({ timeout: 800 });
          await page.waitForTimeout(150);
          after = await first();
        }
        ok = !!before && after !== before;
      } catch {
        ok = false;
      }
    }
    out.sort = ok;
  }
  if (expect.includes("filter")) {
    const rows = () =>
      page.evaluate(
        () =>
          [...document.querySelectorAll("tbody tr, [role=row]")].filter((r) => r.getBoundingClientRect().height > 2)
            .length,
      );
    const n0 = await rows();
    const box = page.locator("input[type=search]:visible, input[type=text]:visible").first();
    let ok = false;
    if ((await box.count()) && n0 > 1) {
      try {
        await box.fill("zzqzz");
        await page.waitForTimeout(250);
        ok = (await rows()) < n0;
        await box.fill("");
        await page.waitForTimeout(150);
      } catch {
        ok = false;
      }
    }
    out.filter = ok;
  }
  // a generic go: fill the first inputs, press Enter, change a select, toggle a switch, click the buttons
  const boxes = await page
    .locator(
      "input[type=text]:visible, input[type=number]:visible, input[type=email]:visible, input:not([type]):visible, textarea:visible",
    )
    .all();
  if (!expect.includes("invalid")) {
    for (const box of boxes.slice(0, 2)) {
      try {
        const type = await box.getAttribute("type");
        await box.fill(type === "number" ? String(spec.fill || "100").replace(/\D/g, "") || "100" : spec.fill || "100");
        await box.press("Enter");
      } catch {
        /* covered or read-only */
      }
    }
    const sel = page.locator("select:visible").first();
    if (await sel.count()) {
      try {
        const opts = await sel.locator("option").all();
        if (opts.length > 1) await sel.selectOption({ index: 1 });
      } catch {
        /* disabled */
      }
    }
    const toggles = await page.locator("input[type=checkbox]:visible, [role=switch]:visible").all();
    for (const t of toggles.slice(0, 2)) {
      try {
        await t.click({ timeout: 600 });
      } catch {
        /* covered */
      }
    }
  }
  let clicked = 0;
  const buttons = await page.locator("button:visible, input[type=button]:visible, input[type=submit]:visible").all();
  for (const btn of buttons.slice(0, 6)) {
    try {
      await btn.click({ timeout: 800 });
      clicked++;
    } catch {
      /* covered or detached: not an error of the page */
    }
  }
  await page.waitForTimeout(400);
  const end = await sig(page);
  out.changes = end !== start;
  // an error message that appeared (« Erreur : Aperçu sans réseau », a caught fetch) is not the feature working
  // (code review 10/12/2026: the converter's only « change » was its error text, counted as a pass)
  const shown = await page.evaluate(() => (document.body?.innerText || "").toLowerCase());
  out.error_shown = errorShown(shown) && !errorShown(startText);
  if (out.error_shown) out.changes = false;
  if (expect.includes("invalid"))
    out.invalid = invalidHandled(
      out.changes,
      out.error_shown,
      await page.evaluate(() => document.querySelectorAll(":invalid, [aria-invalid=true]").length > 0),
    );
  for (const e of expect.filter((x) => x.startsWith("text:"))) {
    const want = e.slice(5).toLowerCase();
    out[e] = (await page.evaluate(() => document.body.innerText.toLowerCase())).includes(want);
  }
  const pass = expect.every((k) => out[k] === true);
  return { ...out, clicked, pass };
}

module.exports = { errorShown, invalidHandled };

if (require.main === module) (async () => {
  const { chromium } = require("playwright");
  const [base, file, shots] = process.argv.slice(2);
  const docs = JSON.parse(fs.readFileSync(file, "utf8"));
  const mod = await bundler();
  const browser = await chromium.launch();
  if (shots) fs.mkdirSync(shots, { recursive: true });
  const out = [];
  for (const { id, doc, probe: spec } of docs) {
    const code = doc?.code || {};
    let html = "";
    if (mod && code.files) html = mod.bundle(doc).html;
    else html = legacyHtml(code);
    if (!html) {
      out.push({ id, previewable: false });
      continue;
    }
    const row = { id, previewable: true, widths: {} };
    const errs = new Set();
    let blocked = 0;
    for (const w of WIDTHS) {
      const r = await open(browser, base, html, w);
      const shape = await r.page.evaluate(shapeOf);
      row.widths[w] = shape;
      if (shots && (w === 360 || w === 1280))
        await r.page.screenshot({ path: path.join(shots, `${id}-${w}-light.png`), fullPage: false });
      if (w === 1280) row.a11y = await r.page.evaluate(a11yOf);
      if (w === 1280) {
        const p = await probe(r.page, spec || {});
        row.features = p;
        row.clicked = p.clicked;
      }
      r.errors.forEach((e) => errs.add(e));
      blocked = Math.max(blocked, r.blocked.length);
      await r.ctx.close();
    }
    // dark: the same page with the system in dark mode
    const d = await open(browser, base, html, 1280, "dark");
    const dark = await d.page.evaluate(shapeOf);
    const darkA11y = await d.page.evaluate(a11yOf);
    if (shots) await d.page.screenshot({ path: path.join(shots, `${id}-1280-dark.png`), fullPage: false });
    d.errors.forEach((e) => errs.add(e));
    await d.ctx.close();
    const d3 = await open(browser, base, html, 360, "dark");
    if (shots) await d3.page.screenshot({ path: path.join(shots, `${id}-360-dark.png`), fullPage: false });
    await d3.ctx.close();
    row.errors = [...errs];
    row.blocked = blocked;
    const wide = row.widths[1280];
    const narrow = row.widths[360];
    row.renders = wide.visible >= 3;
    row.responsive = WIDTHS.every((w) => row.widths[w].overflow <= 1);
    row.rubric = {
      layout: wide.side,
      typography: !wide.serifDefault && wide.lineHeight >= 1.3 && wide.headingRatio >= 1.5,
      spacing: narrow.minLeft >= 12 && wide.minLeft >= 12,
      responsive: row.responsive,
      dark: dark.bg < 0.2 && (dark.ink == null || dark.ink > 0.4) && wide.bg > 0.4,
    };
    row.design = Object.values(row.rubric).filter(Boolean).length;
    // accessibility basics (0-5): lang, labelled fields, named buttons, alt texts and no broken picture, contrast AA
    // on at least 90 % of the text in light AND dark
    const A = row.a11y || {};
    row.contrast = { light: A.contrast, dark: darkA11y ? darkA11y.contrast : null, low: A.low, lowDark: darkA11y?.low };
    row.access = {
      lang: !!A.lang,
      labels: !A.unlabelled,
      buttons: !A.unnamed,
      images: !A.noAlt && !A.broken,
      contrast: (A.contrast ?? 0) >= 0.9 && (darkA11y?.contrast ?? 0) >= 0.9,
    };
    row.a11yScore = Object.values(row.access).filter(Boolean).length;
    row.dark = { bg: Math.round(dark.bg * 1000) / 1000, ink: dark.ink && Math.round(dark.ink * 1000) / 1000 };
    out.push(row);
  }
  await browser.close();
  process.stdout.write(JSON.stringify(out, null, 1));
})();
