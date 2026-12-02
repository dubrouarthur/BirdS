// UX audit (docs/UX.md, lot 3): for each view (home, welcome, settings, footprint, about, a picture ask, weather,
// chart, code canvas, deck canvas, phone menu) at 360 px and 1280 px, light and dark, on the demo server:
// interactive elements and elements on screen, elements without an accessible name, targets under 44 px, horizontal
// overflow, text under 4.5:1 (3:1 large), starter tiles under the message box, starter titles of one row at different
// heights (tilesMisaligned) or touching their card's border (titlesTight), the welcome's « Commencer » off screen,
// ordinary spaces before « : ; ? ! » in French text, pictures shown, third-party requests, page errors. Screenshots
// in SHOTS (look at them).
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9471 &
//   BIRD_URL=http://127.0.0.1:9471/ SHOTS=/tmp/ux [ONLY=home,photos] [LANG_UI=en] node scripts/ux_audit.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
const URL = process.env.BIRD_URL || "http://127.0.0.1:9471/";
const OUT = process.env.SHOTS || "/tmp/ux";
const LANG = process.env.LANG_UI || "fr";
const ONLY = process.env.ONLY || "";
fs.mkdirSync(OUT, { recursive: true });

const MEASURE = () => {
  const vis = (e) => {
    const r = e.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return false;
    const s = getComputedStyle(e);
    if (s.visibility === "hidden" || s.display === "none" || +s.opacity === 0)
      return false;
    if (e.closest("[hidden],[inert],dialog:not([open])")) return false;
    // inside a closed dialog / offscreen
    if (
      r.bottom < 0 ||
      r.right < 0 ||
      r.top > innerHeight ||
      r.left > innerWidth
    )
      return false;
    return true;
  };
  const inter = [
    ...document.querySelectorAll(
      'a[href],button,input,select,textarea,[role=button],[role=menuitem],[role=tab],[role=link],[tabindex]:not([tabindex="-1"]),summary',
    ),
  ].filter(vis);
  const name = (e) => {
    const l = e.getAttribute("aria-label") || "";
    if (l.trim()) return l;
    const lb = e.getAttribute("aria-labelledby");
    if (lb)
      return lb
        .split(/\s+/)
        .map((i) => document.getElementById(i)?.textContent || "")
        .join(" ");
    if (e.labels && e.labels.length)
      return [...e.labels].map((x) => x.textContent).join(" ");
    const t = (e.innerText || e.textContent || "").trim();
    if (t) return t;
    if (e.getAttribute("title")) return e.getAttribute("title");
    if (e.placeholder) return e.placeholder;
    const img = e.querySelector("img[alt]");
    if (img && img.alt.trim()) return img.alt;
    return "";
  };
  const desc = (e) =>
    (e.id
      ? "#" + e.id
      : e.tagName.toLowerCase() +
        (e.className && typeof e.className === "string"
          ? "." + e.className.trim().split(/\s+/).slice(0, 2).join(".")
          : "")) +
    " «" +
    (name(e) || "").trim().slice(0, 30) +
    "»";
  const noName = inter
    .filter(
      (e) =>
        !name(e).trim() &&
        e.type !== "hidden" &&
        !(e.tagName === "INPUT" && e.type === "file"),
    )
    .map(desc);
  const small = inter
    .filter((e) => {
      if (e.tagName === "A" && getComputedStyle(e).display === "inline")
        return false; // inline links in text exempt (WCAG)
      if (e.tagName === "INPUT" && e.type === "file") return false;
      // a checkbox or radio inside its label: the label is the target
      const lab = e.matches("input[type=checkbox],input[type=radio]") && e.closest("label");
      const r = (lab || e).getBoundingClientRect();
      return r.width < 44 || r.height < 44;
    })
    .map((e) => {
      const r = e.getBoundingClientRect();
      return desc(e) + ` ${Math.round(r.width)}x${Math.round(r.height)}`;
    });
  // overflow
  const W = document.documentElement.clientWidth;
  const over = [];
  for (const e of document.querySelectorAll("body *")) {
    if (!vis(e)) continue;
    const r = e.getBoundingClientRect();
    if (r.right > W + 1 || r.left < -1) {
      // ignore if clipped by a scrolling/hidden ancestor
      let p = e.parentElement,
        clipped = false;
      while (p && p !== document.body) {
        const s = getComputedStyle(p);
        if (/(auto|scroll|hidden|clip)/.test(s.overflowX)) {
          const pr = p.getBoundingClientRect();
          if (pr.right <= W + 1 && pr.left >= -1) {
            clipped = true;
            break;
          }
        }
        p = p.parentElement;
      }
      if (!clipped)
        over.push(desc(e) + ` [${Math.round(r.left)},${Math.round(r.right)}]`);
    }
  }
  const hscroll = document.documentElement.scrollWidth > W + 1;
  // contrast
  const parse = (c) => {
    const m = c.match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const p = m[1]
      .split(/[ ,/]+/)
      .filter(Boolean)
      .map(Number);
    return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
  };
  const lum = ({ r, g, b }) => {
    const f = (v) => {
      v /= 255;
      return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
    };
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
  };
  const bgOf = (e) => {
    let layers = [];
    let p = e;
    while (p) {
      const s = getComputedStyle(p);
      if (p === e && s.backgroundImage && s.backgroundImage.includes("url(")) return null; // a picture: unknown
      const c = parse(s.backgroundColor);
      if (c && c.a > 0) {
        layers.push(c);
        if (c.a >= 1) break;
      }
      p = p.parentElement;
    }
    let base = { r: 255, g: 255, b: 255 };
    if (!layers.length || layers[layers.length - 1].a < 1)
      base = matchMedia("(prefers-color-scheme: dark)").matches
        ? { r: 0, g: 0, b: 0 }
        : base;
    for (let i = layers.length - 1; i >= 0; i--) {
      const l = layers[i];
      if (l.a >= 1 && i === layers.length - 1) {
        base = l;
        continue;
      }
      base = {
        r: l.r * l.a + base.r * (1 - l.a),
        g: l.g * l.a + base.g * (1 - l.a),
        b: l.b * l.a + base.b * (1 - l.a),
      };
    }
    return base;
  };
  const low = [];
  const seen = new Set();
  for (const e of document.querySelectorAll("body *")) {
    if (!vis(e)) continue;
    const own = [...e.childNodes].some(
      (n) => n.nodeType === 3 && n.textContent.trim(),
    );
    if (!own) continue;
    if (e.closest("svg,canvas,iframe,.cv-page,.cv-slide,[aria-hidden=true]"))
      continue;
    const s = getComputedStyle(e);
    const fg = parse(s.color);
    if (!fg) continue;
    const bg = bgOf(e);
    if (!bg) continue;
    const op = +s.opacity * (e.parentElement ? 1 : 1);
    const a = fg.a * op;
    const f = {
      r: fg.r * a + bg.r * (1 - a),
      g: fg.g * a + bg.g * (1 - a),
      b: fg.b * a + bg.b * (1 - a),
    };
    const L1 = lum(f),
      L2 = lum(bg);
    const cr = (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05);
    const size = parseFloat(s.fontSize),
      bold = +s.fontWeight >= 700;
    const need = size >= 24 || (bold && size >= 18.66) ? 3 : 4.5;
    if (cr < need) {
      const k = desc(e) + " " + cr.toFixed(2);
      if (!seen.has(k)) {
        seen.add(k);
        low.push(k + " «" + e.textContent.trim().slice(0, 25) + "»");
      }
    }
  }
  // visible elements count on screen (leaf-ish: text nodes blocks + interactive + images)
  const items = [
    ...document.querySelectorAll(
      "button,a,input,textarea,select,img,svg,h1,h2,h3,p,li,label",
    ),
  ]
    .filter(vis)
    .filter((e) => !e.closest("button,a") || e.matches("button,a"));
  const comp = document.getElementById("composer")?.getBoundingClientRect();
  const tiles = [...document.querySelectorAll("#starters > li")].filter(vis);
  const tilesHidden = comp && document.getElementById("empty") && vis(document.getElementById("empty"))
    ? tiles.filter((li) => li.getBoundingClientRect().bottom > comp.top + 1).length : 0;
  // the starter grid: titles in one row start at the same height (± 2 px), and no title runs to its card's border
  let tilesMisaligned = 0;
  let titlesTight = 0;
  const rows = new Map();
  for (const li of tiles) {
    const title = [...li.querySelectorAll(".starter-title, .starter-title-short")].find(vis);
    if (!title) continue;
    const card = li.querySelector(".starter")?.getBoundingClientRect();
    const tr = title.getBoundingClientRect();
    if (card && tr.right > card.right - 8) titlesTight += 1; // under 8 px of padding left: it touches the border
    const key = Math.round(li.getBoundingClientRect().top);
    rows.set(key, [...(rows.get(key) || []), tr.top + tr.height / 2]);
  }
  for (const mids of rows.values()) if (Math.max(...mids) - Math.min(...mids) > 2) tilesMisaligned += 1;
  const cta = document.querySelector("#welcome[open] .btn-cta");
  const ctaOff = cta ? +(cta.getBoundingClientRect().bottom > innerHeight + 1) : 0;
  // French typography: an ordinary space before : ; ? ! in the text shown (a line may start with it)
  let badPunct = 0;
  const tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = tw.nextNode(); n; n = tw.nextNode()) {
    const el = n.parentElement;
    if (!el || !vis(el) || el.closest("pre,code,textarea,input,script,style,.md,.answer-text,.bubble,.cv-frame,iframe")) continue;
    if (document.documentElement.lang !== "fr") continue;
    badPunct += (n.textContent.match(/[^\s] [:;?!]/g) || []).length;
  }
  const pics = [...document.querySelectorAll(".web-image img")].filter((i) => i.complete && i.naturalWidth > 0).length;
  return {
    tilesHidden,
    tilesMisaligned,
    titlesTight,
    ctaOff,
    badPunct,
    pics,
    interactive: inter.length,
    onScreen: items.length,
    noName,
    small,
    over: over.slice(0, 40),
    overCount: over.length,
    hscroll,
    low: low.slice(0, 60),
    lowCount: low.length,
  };
};

async function mk(browser, c, welcomed = true) {
  const ctx = await browser.newContext({
    viewport: { width: c.w, height: c.w < 600 ? 740 : 800 },
    colorScheme: c.scheme,
    isMobile: c.w < 600,
    hasTouch: c.w < 600,
    deviceScaleFactor: 1,
  });
  const third = [];
  const p = await ctx.newPage();
  p.on("request", (r) => {
    const u = r.url();
    if (
      !u.startsWith(URL.replace(/\/$/, "")) &&
      !u.startsWith("data:") &&
      !u.startsWith("blob:") &&
      !u.startsWith("about:")
    )
      third.push(u);
  });
  const errs = [];
  p.on("pageerror", (e) => errs.push(String(e)));
  p.on("console", (m) => {
    if (m.type() === "error") errs.push(m.text());
  });
  await p.addInitScript(
    ([l, welcomed]) => {
      try {
        if (!sessionStorage.getItem("a")) {
          localStorage.clear();
          localStorage.setItem(
            "bird.prefs",
            JSON.stringify({ lang: l, welcomed }),
          );
        }
        sessionStorage.setItem("a", "1");
      } catch {}
    },
    [LANG, welcomed],
  );
  await p.goto(URL);
  await p.waitForTimeout(900);
  return { ctx, p, third, errs };
}

const results = {};
async function shot(p, tag, view) {
  const m = await p.evaluate(MEASURE);
  results[`${view}|${tag}`] = m;
  await p.screenshot({ path: path.join(OUT, `${view}-${tag}.png`) });
  return m;
}

async function ask(p, q, wait = 9000) {
  await p.locator("#composer-input").fill(q);
  await p.locator("#btn-send").click();
  try {
    await p.waitForFunction(
      () =>
        !document.querySelector("#btn-stop") ||
        document.querySelector("#btn-stop").hidden,
      null,
      { timeout: 40000 },
    );
  } catch {}
  await p.waitForTimeout(wait > 1500 ? 1500 : wait);
}

(async () => {
  const browser = await chromium.launch();
  const CONFIGS = [
    { tag: "m360-light", w: 360, scheme: "light" },
    { tag: "m360-dark", w: 360, scheme: "dark" },
    { tag: "d1280-light", w: 1280, scheme: "light" },
    { tag: "d1280-dark", w: 1280, scheme: "dark" },
  ];
  const VIEWS = {
    home: async (p) => {},
    welcome: async (p) => {
      await p.evaluate(() => {
        document.querySelector("#welcome").showModal?.();
      });
      await p.waitForTimeout(300);
    },
    settings: async (p) => {
      await p.evaluate(() => (document.getElementById("nav-settings").click()));
      await p.waitForTimeout(600);
    },
    footprint: async (p) => {
      await p.evaluate(() => (document.getElementById("nav-footprint").click()));
      await p.waitForTimeout(600);
    },
    about: async (p) => {
      await p.evaluate(() => (document.getElementById("nav-about").click()));
      await p.waitForTimeout(600);
    },
    photos: async (p) => {
      await ask(
        p,
        LANG === "fr"
          ? "Montre-moi des photos du Mont-Saint-Michel"
          : "Show me pictures of Mont-Saint-Michel",
      );
    },
    weather: async (p) => {
      await ask(
        p,
        LANG === "fr"
          ? "Quel temps fera-t-il à Lyon demain ?"
          : "What's the weather in Lyon tomorrow?",
      );
    },
    chart: async (p) => {
      await ask(
        p,
        LANG === "fr"
          ? "Fais un graphique de la population de la France depuis 1990"
          : "Chart France's population since 1990",
      );
    },
    code: async (p) => {
      await ask(
        p,
        LANG === "fr"
          ? "Crée un mini-site vitrine pour ma boulangerie à Lyon"
          : "Build a small showcase website for my bakery in Lyon",
      );
      await p.waitForTimeout(2500);
    },
    deck: async (p) => {
      await ask(
        p,
        LANG === "fr"
          ? "Fais une présentation de 5 diapos sur le Mont-Saint-Michel avec des photos"
          : "Make a 5-slide presentation about Mont-Saint-Michel with photos",
      );
      await p.waitForTimeout(2500);
    },
    menu: async (p) => {
      const b = p.locator("#btn-menu");
      if (await b.isVisible()) {
        await b.click();
        await p.waitForTimeout(500);
      }
    },
  };
  for (const c of CONFIGS) {
    for (const [v, fn] of Object.entries(VIEWS)) {
      if (ONLY && !ONLY.split(",").includes(v)) continue;
      if (v === "menu" && c.w > 600) continue;
      const { ctx, p, third, errs } = await mk(browser, c, v !== "welcome");
      try {
        await fn(p);
        const m = await shot(p, c.tag + "-" + LANG, v);
        m.third = third.slice(0, 5);
        m.errs = errs.slice(0, 5);
        console.log(
          v,
          c.tag,
          JSON.stringify({
            i: m.interactive,
            on: m.onScreen,
            noName: m.noName.length, tilesHidden: m.tilesHidden, tilesMisaligned: m.tilesMisaligned, titlesTight: m.titlesTight, ctaOff: m.ctaOff, badPunct: m.badPunct, pics: m.pics,
            small: m.small.length,
            over: m.overCount,
            h: m.hscroll,
            low: m.lowCount,
            third: third.length,
            errs: errs.length,
          }),
        );
      } catch (e) {
        console.log("ERR", v, c.tag, String(e).slice(0, 200));
      }
      await ctx.close();
    }
  }
  fs.writeFileSync(
    path.join(OUT, `metrics-${LANG}.json`),
    JSON.stringify(results, null, 1),
  );
  await browser.close();
})();
