// The first screen's style sheet (birds/web/static/first-screen.css): the rules of the app's style sheets that the
// empty chat, its composer, the sidebar, the welcome and their menus use, copied rule for rule, in the sheets' order.
// The page blocks on it alone; the whole sheets (all.css) follow once it is drawn and replace it (app.js loadAllCss):
// every rule of this file is also in all.css, in the same order, so their arrival changes nothing on screen.
//
// A rule is kept when its selector, without its user states (:hover, :focus…), pseudo-elements, attribute values
// and the root's own state (html.kb-open, :root[data-theme]…), matches an element in one of the states below (the
// demo's, and the hosted model paused before the opening, paused or waking: HEALTH), at one of five widths; its
// @media / @supports conditions are not looked at (a dark theme, a phone in landscape, a
// keyboard: their rules come with their elements). @font-face rules are kept, and the @keyframes the kept rules name.
//
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9311 &
//   BIRD_URL=http://127.0.0.1:9311/ node scripts/first_screen_css.mjs          # writes the file
//   BIRD_URL=http://127.0.0.1:9311/ node scripts/first_screen_css.mjs --check  # compares the computed styles
// Uses the preinstalled Playwright; never run `playwright install`. tests/js/first_screen_css.test.mjs checks that
// the file is still a copy of the sheets (an edited rule: run this again).

import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
export const STATIC = path.join(HERE, "..", "birds", "web", "static");
export const OUT = path.join(STATIC, "first-screen.css");
const HEAD =
  "/* The first screen's rules, copied from the app's style sheets in their order (scripts/first_screen_css.mjs);\n" +
  "   all.css follows once the page is drawn and replaces this file. Generated: do not edit. */\n";

/** The style sheets index.html links, in the cascade's order (birds/web/assets.py sheets()). */
export function sheetNames() {
  const html = fs.readFileSync(path.join(STATIC, "index.html"), "utf8");
  return [...html.matchAll(/<link rel="stylesheet" href="\/static\/([\w.-]+\.css)" \/>/g)].map((m) => m[1]);
}

const GROUPS = /^@(media|supports|container|layer|document|scope|starting-style)\b/i;

/** A style sheet as a flat list of its rules, each with its grouping conditions (`ctx`, outermost first) and its
 * exact source text. Comments are dropped; strings, escapes and nested braces are respected. */
export function splitCss(text, ctx = []) {
  const out = [];
  let i = 0;
  const n = text.length;
  const skipComment = () => {
    const end = text.indexOf("*/", i + 2);
    i = end < 0 ? n : end + 2;
  };
  while (i < n) {
    // whitespace and comments between rules
    if (/\s/.test(text[i])) { i++; continue; }
    if (text.startsWith("/*", i)) { skipComment(); continue; }
    // the prelude, up to « { » or « ; » outside strings, parentheses and comments
    let j = i;
    let depth = 0;
    let prelude = "";
    let end = "";
    while (j < n) {
      const c = text[j];
      if (c === '"' || c === "'") {
        let k = j + 1;
        while (k < n && text[k] !== c) k += text[k] === "\\" ? 2 : 1;
        prelude += text.slice(j, k + 1);
        j = k + 1;
        continue;
      }
      if (text.startsWith("/*", j)) {
        const e = text.indexOf("*/", j + 2);
        j = e < 0 ? n : e + 2;
        prelude += " ";
        continue;
      }
      if (c === "(") depth++;
      if (c === ")") depth--;
      if (depth === 0 && (c === "{" || c === ";")) { end = c; break; }
      prelude += c;
      j++;
    }
    // Whitespace in quoted attribute selectors contributes to which elements match.
    prelude = prelude.replace(/"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\s+/g, (s) => /^\s/.test(s) ? " " : s).trim();
    if (end === ";" || !end) {
      if (prelude) out.push({ kind: "stmt", ctx, prelude, text: `${prelude};` });
      i = j + 1;
      continue;
    }
    // the block, up to its matching « } »
    let k = j + 1;
    let level = 1;
    while (k < n && level) {
      const c = text[k];
      if (c === '"' || c === "'") {
        let q = k + 1;
        while (q < n && text[q] !== c) q += text[q] === "\\" ? 2 : 1;
        k = q + 1;
        continue;
      }
      if (text.startsWith("/*", k)) {
        const e = text.indexOf("*/", k + 2);
        k = e < 0 ? n : e + 2;
        continue;
      }
      if (c === "{") level++;
      if (c === "}") level--;
      k++;
    }
    const body = text.slice(j + 1, k - 1);
    if (GROUPS.test(prelude)) out.push(...splitCss(body, [...ctx, prelude]));
    else if (prelude.startsWith("@")) {
      const name = prelude.match(/^@[\w-]+/)[0].toLowerCase();
      out.push({ kind: "at", name, ctx, prelude, text: `${prelude} {${body}}` });
    } else out.push({ kind: "rule", ctx, prelude, text: `${prelude} {${body}}` });
    i = k;
  }
  return out;
}

/** The rules of all the sheets, in the cascade's order, each with its sheet's name. */
export function allRules() {
  return sheetNames().flatMap((name) =>
    splitCss(fs.readFileSync(path.join(STATIC, name), "utf8")).map((r) => ({ ...r, sheet: name })),
  );
}

/** Compare the same serialization on both sides, including whitespace in values. */
export const ruleKey = (r) => `${r.ctx.join(" | ")} ## ${compactRule(r)}`;

/** Strip only declaration separators in flat blocks. Keep selectors, comments,
 * escapes and custom properties (their whitespace is observable) intact. */
function compactRule({ kind, prelude, text }) {
  if (text.includes("\\") || /[{;]\s*--/.test(text.replace(/\/\*[\s\S]*?\*\//g, ""))) return text;
  text = text.replace(/\/\*[\s\S]*?\*\/|\n[ \t]*/g, (s) => s.startsWith("/") ? s : " ");
  const body = text.slice(prelude.length + 2, -1);
  if (kind === "stmt" || /[{}]/.test(body)) return text;
  const declarations = [];
  let start = 0, depth = 0;
  // A comment, quoted value or function argument can itself contain a semicolon.
  for (const token of (body + ";").matchAll(/\/\*[\s\S]*?\*\/|"[^"]*"|'[^']*'|[;()[\]]/g)) {
    const c = token[0];
    if (c === "(" || c === "[") depth++;
    if (c === ")" || c === "]") depth--;
    if (depth < 0) return text;
    if (c !== ";" || depth) continue;
    const part = body.slice(start, token.index).replace(/^[ \t\r\n\f]+|[ \t\r\n\f]+$/g, "");
    if (part) declarations.push(part.replace(/^([-a-z]+):[ \t\r\n\f]+/i, "$1:"));
    start = token.index + 1;
  }
  return depth ? text : `${prelude} {${declarations.join(";")}}`;
}

/** The kept rules as one sheet: consecutive rules under the same conditions share their wrappers. */
export function writeCss(rules) {
  let css = HEAD;
  let open = [];
  for (const r of rules) {
    let same = 0;
    while (same < open.length && same < r.ctx.length && open[same] === r.ctx[same]) same++;
    css += "}\n".repeat(open.length - same);
    for (let d = same; d < r.ctx.length; d++) css += `${r.ctx[d]} {\n`;
    open = r.ctx.slice();
    css += compactRule(r) + "\n";
  }
  return css + "}\n".repeat(open.length);
}

// ------------------------------------------------------------------ the states looked at (Playwright)

const WIDTHS = [
  { name: "360", viewport: { width: 360, height: 640 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 },
  { name: "412", viewport: { width: 412, height: 915 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 },
  { name: "768", viewport: { width: 768, height: 1024 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 },
  { name: "1024", viewport: { width: 1024, height: 768 } },
  { name: "1440", viewport: { width: 1440, height: 900 } },
];

function conv(id, title, extra = {}) {
  return {
    id,
    title,
    created: Date.now() - 3600e3,
    updated: Date.now() - 60e3,
    attachments: [],
    turns: [
      { role: "user", id: `u-${id}`, content: title, attachments: [], images: [] },
      { role: "assistant", id: `a-${id}`, status: "done", steps: [], answer: { content: "Bonjour." }, files: [] },
    ],
    ...extra,
  };
}
/** Three stored conversations (one pinned), the current one empty: the sidebar has rows, the chat is empty. */
function storedConvs() {
  const list = [conv("c1", "Plan de lancement", { pinned: true }), conv("c2", "Budget 2027"), conv("c3", "Recette")];
  const out = {
    "bird.convs": JSON.stringify(list.map((c) => ({ id: c.id, title: c.title, created: c.created, updated: c.updated, n: 2, pinned: c.pinned }))),
  };
  for (const c of list) out[`bird.conv.${c.id}`] = JSON.stringify(c);
  return out;
}

// The hosted model's states the first screen also shows before any touch (so before all.css): /api/health of the
// demo, rewritten. Paused, the status line says so; waking, its own line (the waking sheet brings waking.css).
const HEALTH = {
  down: (h) => ({ ...h, modes: { ...h.modes, demo: false, server: true }, default_mode: "server", model_state: "down" }),
  waking: (h, now) => ({ ...h, modes: { ...h.modes, demo: false, server: true }, default_mode: "server", model_state: "waking", waking_since: now - 20 }),
};
async function withHealth(ctx, name) {
  if (!name) return;
  await ctx.route(/\/api\/health(\?.*)?$/, async (route) => {
    const res = await route.fetch();
    await route.fulfill({ response: res, json: HEALTH[name](await res.json(), Math.floor(Date.now() / 1000)) });
  });
}

const press = (page, sel) => page.locator(sel).first().click({ timeout: 1500 }).catch(() => {});
// The search field is disabled on first visit and hidden when the drawer closes.
// Neither state can accept input. Avoid two 30-second timeouts per screen size.
async function fillSearch(page, text) {
  const search = page.locator("#conv-search");
  if (await search.isVisible() && await search.isEnabled()) await search.fill(text);
}
const ACTIONS = [
  ["start", async () => {}],
  ["sidebar", async (page) => press(page, "#btn-menu")],
  ["conv-menu", async (page) => {
    // no row (a first visit): no click at all (a forced click on nothing crashed headless Chromium at 360 px, DPR 2)
    if (await page.locator(".conv-more").count()) await page.locator(".conv-more").first().click({ force: true, timeout: 1500 }).catch(() => {});
  }],
  ["search", async (page) => {
    await page.keyboard.press("Escape");
    await fillSearch(page, "a");
  }],
  ["tools", async (page) => {
    await fillSearch(page, "");
    await page.keyboard.press("Escape");
    if (await page.locator("body.side-open").count() && (page.viewportSize()?.width || 0) < 900) await press(page, "#btn-side-close");
    await press(page, "#btn-tools");
  }],
  ["slash", async (page) => {
    await page.keyboard.press("Escape");
    await page.fill("#composer-input", "/");
  }],
  ["typed", async (page) => {
    await page.keyboard.press("Escape");
    await page.fill("#composer-input", "Bonjour Bird, une question");
  }],
  ["model", async (page) => {
    await page.fill("#composer-input", "");
    await press(page, "#md-button");
  }],
  ["photo", async (page) => {
    await page.keyboard.press("Escape");
    await press(page, "#btn-photo");
  }],
  ["more", async (page) => {
    await page.keyboard.press("Escape");
    await press(page, "#starters-more");
  }],
  ["keys", async (page) => {
    await page.keyboard.press("Escape");
    await page.keyboard.press("Tab");
    await page.keyboard.press("Tab");
  }],
];

/** Each selector of the sheets without what a state, a pseudo-element or an attribute value adds. */
function matchAll(selectors) {
  const strip = (sel) =>
    sel
      .replace(/::?(before|after|first-line|first-letter|placeholder|selection|backdrop|marker|file-selector-button|-webkit-[\w-]+|-moz-[\w-]+)(?![\w-])(\([^)]*\))?/g, "")
      .replace(/:(hover|focus-visible|focus-within|focus|active|visited|checked|disabled|enabled|placeholder-shown|invalid|valid|user-invalid|user-valid|target|open|popover-open|modal|fullscreen|autofill|indeterminate|read-only|read-write|default|empty|required|optional|in-range|out-of-range|defined|link|any-link)(?![\w-])/g, "")
      .replace(/\[\s*([\w-]+)\s*[~|^$*]?=\s*("[^"]*"|'[^']*'|[^\]\s]+)\s*[is]?\s*\]/g, "[$1]")
      .replace(/^\s*(html|:root)[^\s>+~]*/, ":root")
      .replace(/^\s*body[^\s>+~]*/, "body")
      .trim();
  const parts = (list) => {
    const out = [];
    let depth = 0;
    let cur = "";
    for (const c of list) {
      if (c === "(" || c === "[") depth++;
      if (c === ")" || c === "]") depth--;
      if (c === "," && !depth) {
        out.push(cur);
        cur = "";
      } else cur += c;
    }
    return [...out, cur];
  };
  return selectors.map((list) =>
    parts(list).some((sel) => {
      const s = strip(sel);
      if (!s) return true;
      try {
        return !!document.querySelector(s);
      } catch {
        return true; // a selector this test cannot read: kept
      }
    }),
  );
}

async function collect(base) {
  const { chromium } = createRequire(import.meta.url)("playwright");
  const rules = allRules();
  const styleIdx = rules.map((r, i) => (r.kind === "rule" ? i : -1)).filter((i) => i >= 0);
  const selectors = styleIdx.map((i) => rules[i].prelude);
  const used = new Array(selectors.length).fill(false);
  const browser = await chromium.launch();
  const seeds = [
    { prefs: { welcomed: true } },
    { prefs: { welcomed: true }, extra: storedConvs() },
    { prefs: null }, // the welcome
    ...Object.keys(HEALTH).map((health) => ({ prefs: { welcomed: true }, health, still: true })),
    { prefs: { welcomed: true, mode: "local" }, still: true }, // Bird local chosen: its strip and status line
  ];
  for (const width of WIDTHS)
    for (const seed of seeds) {
      const ctx = await browser.newContext({ ...width, locale: "fr-FR", timezoneId: "Europe/Paris" });
      await ctx.addInitScript(({ prefs, extra }) => {
        if (sessionStorage.getItem("seeded")) return;
        localStorage.clear();
        if (prefs) localStorage.setItem("bird.prefs", JSON.stringify(prefs));
        for (const [k, v] of Object.entries(extra || {})) localStorage.setItem(k, v);
        sessionStorage.setItem("seeded", "1");
      }, seed);
      await withHealth(ctx, seed.health);
      const page = await ctx.newPage();
      await page.goto(base, { waitUntil: "networkidle" });
      await page.waitForTimeout(400);
      const actions = seed.prefs && !seed.still ? ACTIONS : ACTIONS.slice(0, 1);
      for (const [, act] of actions) {
        await act(page);
        await page.waitForTimeout(250);
        const got = await page.evaluate(matchAll, selectors);
        got.forEach((m, i) => (used[i] ||= m));
      }
      await ctx.close();
    }
  await browser.close();
  const keep = new Set(styleIdx.filter((_, k) => used[k]));
  // The picker can open before the deferred sheets arrive. Include native slider
  // pseudo-elements and drag states even when no test happened to drag it.
  for (const i of styleIdx) {
    if (rules[i].sheet === "reflexion.css" && /(?:#rf-(?:current|range)|\.rf-(?:heading|model|description|track|stops|thumb|local-note))/.test(rules[i].prelude)) keep.add(i);
  }
  const kept = rules.filter((r, i) => keep.has(i) || (r.kind === "at" && r.name === "@font-face"));
  const names = new Set();
  for (const r of kept) for (const m of r.text.matchAll(/animation(?:-name)?\s*:([^;}]+)/g)) for (const w of m[1].split(/[\s,]+/)) names.add(w);
  return rules.filter(
    (r, i) => keep.has(i) || (r.kind === "at" && (r.name === "@font-face" || r.name === "@property" || (/keyframes$/.test(r.name) && names.has(r.prelude.split(/\s+/)[1])))) || r.kind === "stmt",
  );
}

// ------------------------------------------------------------------ the check: nothing moves when all.css arrives

// Snapshot runs in the page twice. Async menus can insert siblings, and the set of
// animated elements varies. Compare the same control and its descendants, never
// the n-th visible node of the whole page (e.g. New chat's SVG against Send's).
function snapshot() {
  const out = [];
  const all = document.querySelectorAll("body *");
  for (const el of all) {
    if (el.closest("svg") && el.tagName.toLowerCase() !== "svg") continue;
    // caught mid-animation, itself or a parent (the starters rising, one after the other): no stable value
    let moving = false;
    for (let a = el; a && !moving; a = a.parentElement) moving = a.getAnimations().length > 0;
    if (moving) continue;
    if (el.closest(".wk-secs, .wk-fill")) continue; // a clock that ticks: its text moves, not a rule
    const cs = getComputedStyle(el);
    let node = el, key = "";
    while (node && !node.id && node.parentElement) {
      key = "/" + node.localName + "[" + Array.prototype.indexOf.call(node.parentElement.children, node) + "]" + key;
      node = node.parentElement;
    }
    key = (node?.id ? "#" + node.id : "root") + key;
    const r = el.getBoundingClientRect();
    const vals = { box: [r.left, r.top, r.width, r.height].map((v) => Math.round(v)).join(",") }; // a parent mid-animation moves it by a fraction
    // Lazy styles can change inside a hidden drawer. Keep its box so any
    // transition between hidden and visible still fails the check.
    if (!el.getClientRects().length) {
      out.push([key, vals]);
      continue;
    }
    for (let i = 0; i < cs.length; i++) {
      const p = cs[i];
      if (/^(transition|animation)/.test(p)) continue;
      vals[p] = cs.getPropertyValue(p);
    }
    out.push([key, vals]);
  }
  return out;
}

// a box moved by less than a pixel: a parent caught mid-animation (the starters rising), not a missing rule
const near = (a, b) => a.split(",").every((x, i) => Math.abs(x - b.split(",")[i]) <= 1);

async function check(base) {
  const { chromium } = createRequire(import.meta.url)("playwright");
  const browser = await chromium.launch();
  const problems = [];
  const only = (process.env.ONLY || "").split(",").filter(Boolean); // e.g. ONLY=360,light,typed
  const pick = (list, key) => list.filter((x) => !only.length || !list.some((y) => only.includes(key(y))) || only.includes(key(x)));
  for (const width of pick([WIDTHS[0], WIDTHS[1], WIDTHS[4]], (w) => w.name))
    for (const scheme of pick(["light", "dark"], (x) => x))
      for (const [name, act] of pick(ACTIONS.slice(0, 3).concat([ACTIONS[4], ACTIONS[6]]), (a) => a[0])) {
        const ctx = await browser.newContext({ ...width, colorScheme: scheme, locale: "fr-FR", timezoneId: "Europe/Paris" });
        await ctx.addInitScript((extra) => {
          if (sessionStorage.getItem("seeded")) return;
          localStorage.clear();
          localStorage.setItem("bird.prefs", JSON.stringify({ welcomed: true }));
          for (const [k, v] of Object.entries(extra)) localStorage.setItem(k, v);
          sessionStorage.setItem("seeded", "1");
        }, storedConvs());
        const page = await ctx.newPage();
        let release;
        const held = new Promise((r) => (release = r));
        await page.route(/\/all\.css$/, async (route) => {
          await held;
          await route.continue();
        });
        // the conversation's modules would ask for all.css at once on a touch: held, then let go
        await page.goto(base, { waitUntil: "domcontentloaded" });
        await page.waitForSelector("#starters li");
        await page.waitForTimeout(600);
        await act(page);
        await page.waitForTimeout(300);
        const before = await page.evaluate(snapshot);
        release();
        await page.waitForFunction(() => !document.querySelector("link[data-all]"), null, { timeout: 15000 }).catch(() => problems.push(`${width.name} ${scheme} ${name}: all.css never applied`));
        await page.waitForTimeout(300);
        const after = await page.evaluate(snapshot);
        const map = new Map(after);
        let n = 0;
        before.forEach(([k, v]) => {
          const w = map.get(k);
          if (!w) return;
          for (const p of Object.keys(v))
            // a used auto margin is sometimes read from a stale layout: the box says whether it moved
            if (v[p] !== w[p] && !(/^margin/.test(p) && near(v.box, w.box)) && !(p === "box" && near(v.box, w.box)) && n++ < 80) problems.push(`${width.name} ${scheme} ${name}: ${k} ${p}: ${v[p]} -> ${w[p]}`);
        });
        await ctx.close();
      }
  // the hosted model's states, untouched (nothing asks for all.css before a touch): a pause, waking
  for (const width of pick([WIDTHS[0], WIDTHS[4]], (w) => w.name))
    for (const scheme of pick(["light", "dark"], (x) => x))
      for (const health of pick(Object.keys(HEALTH), (x) => x)) {
        const ctx = await browser.newContext({ ...width, colorScheme: scheme, locale: "fr-FR", timezoneId: "Europe/Paris" });
        await ctx.addInitScript(() => {
          if (sessionStorage.getItem("seeded")) return;
          localStorage.clear();
          localStorage.setItem("bird.prefs", JSON.stringify({ welcomed: true }));
          sessionStorage.setItem("seeded", "1");
        });
        await withHealth(ctx, health);
        const page = await ctx.newPage();
        // Keep the live countdown and its progress bar at the same instant in both snapshots.
        await page.clock.setFixedTime(new Date());
        let release;
        const held = new Promise((r) => (release = r));
        await page.route(/\/all\.css$/, async (route) => {
          await held;
          await route.continue();
        });
        await page.goto(base, { waitUntil: "domcontentloaded" });
        await page.waitForTimeout(2500);
        const before = await page.evaluate(snapshot);
        release();
        await page.waitForFunction(() => !document.querySelector("link[data-all]"), null, { timeout: 15000 }).catch(() => problems.push(`${width.name} ${scheme} ${health}: all.css never applied`));
        await page.waitForTimeout(300);
        const after = await page.evaluate(snapshot);
        const map = new Map(after);
        let n = 0;
        before.forEach(([k, v]) => {
          const w = map.get(k);
          if (!w) return;
          for (const p of Object.keys(v))
            if (v[p] !== w[p] && !(/^margin/.test(p) && near(v.box, w.box)) && !(p === "box" && near(v.box, w.box)) && n++ < 80) problems.push(`${width.name} ${scheme} ${health}: ${k} ${p}: ${v[p]} -> ${w[p]}`);
        });
        await ctx.close();
      }
  await browser.close();
  return problems;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const base = process.env.BIRD_URL || "http://127.0.0.1:9311/";
  if (process.argv.includes("--check")) {
    const problems = await check(base);
    console.log(problems.length ? problems.join("\n") : "no computed style changes when all.css arrives");
    process.exit(problems.length ? 1 : 0);
  }
  const kept = await collect(base);
  const css = writeCss(kept);
  fs.writeFileSync(OUT, css);
  const total = sheetNames().reduce((a, n) => a + fs.statSync(path.join(STATIC, n)).size, 0);
  console.log(`${kept.length} rules, ${Buffer.byteLength(css)} bytes (of ${total})`);
}
