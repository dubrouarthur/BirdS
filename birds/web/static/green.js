// « Votre empreinte avec Bird »: the Empreinte page's picture of the person's own figures (a water drop against a large
// assistant's, a smartphone battery), the saving against a large assistant as an estimate, the « carte sobriété » (a
// PNG or SVG drawn here from the same numbers, nothing sent anywhere) and the empty page's drawing.
// Loaded on first need by footprint.js (mountFootprintPage); arithmetic and the card's SVG in green-data.js, strings
// in green-i18n.js. Every number on screen is the meter's (energy_wh summed) or a sourced constant of footprint-data.js.
import { download, h, icon, state, t, toast } from "./core.js";
import * as F from "./footprint-data.js";
import * as G from "./green-data.js";
import { GREEN_STRINGS } from "./green-i18n.js";
import { STRINGS } from "./i18n.js";

for (const [lang, strings] of Object.entries(GREEN_STRINGS)) Object.assign(STRINGS[lang], strings);

/** The style sheet, loaded with the module; `ready` resolves once it applies (no unstyled flash). */
export const ready = new Promise((done) => {
  const href = new URL("./green.css", import.meta.url).href; // versioned like this file (birds/web/assets.py)
  if (document.querySelector(`link[href="${href}"]`)) return done();
  const link = Object.assign(document.createElement("link"), { rel: "stylesheet", href });
  link.onload = link.onerror = () => done();
  document.head.append(link);
});

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const approx = (s) => `≈ ${s}`;
const SVG_NS = "http://www.w3.org/2000/svg";
function svg(tag, attrs, ...children) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs || {}))
    if (value !== null && value !== undefined) el.setAttribute(key, value);
  for (const c of children.flat()) if (c) el.append(c);
  return el;
}
const link = (url, text) => h("a", { class: "fp-src", href: url, target: "_blank", rel: "noopener noreferrer", text });
let ids = 0;

// ------------------------------------------------------------------ the two drawings

/** The drop: dashed outline = a large assistant's water for the same answers; the fill rising from the bottom = Bird's. */
function drop(share, label) {
  const id = `sob-drop-${(ids += 1)}`;
  const level = G.dropLevel(G.visibleShare(share));
  // a short wave on the water line: it rolls once while the water rises, then rests
  const wave = `M-100 ${level} q12.5 -3.2 25 0 t25 0 t25 0 t25 0 t25 0 t25 0 t25 0 t25 0 t25 0 t25 0 t25 0 t25 0 V132 H-100z`;
  return svg(
    "svg",
    { class: "sob-drop", viewBox: "0 0 100 132", role: "img", "aria-label": label },
    svg("clipPath", { id }, svg("path", { d: G.DROP_PATH })),
    svg("path", { class: "sob-drop-bg", d: G.DROP_PATH }),
    svg("g", { "clip-path": `url(#${id})` }, svg("g", { class: "sob-drop-water" }, svg("path", { class: "sob-drop-fill", d: wave }))),
    svg("path", { class: "sob-drop-outline", d: G.DROP_PATH }),
  );
}

/** The battery: filled by the electricity of these answers, a smartphone charge being the US EPA's 19 Wh. */
function battery(share, label) {
  const shown = G.visibleShare(share);
  return svg(
    "svg",
    { class: "sob-battery", viewBox: "0 0 120 64", role: "img", "aria-label": label },
    svg("rect", { class: "sob-batt-body", x: 2, y: 6, width: 104, height: 52, rx: 11 }),
    svg("rect", { class: "sob-batt-cap", x: 109, y: 22, width: 8, height: 20, rx: 3 }),
    svg("rect", { class: "sob-batt-fill", x: 8, y: 12, width: (92 * shown).toFixed(2), height: 40, rx: 6 }),
    svg("path", { class: "sob-batt-bolt", d: "M58 18l-9 16h8l-3 12 10-17h-8z" }),
  );
}

// ------------------------------------------------------------------ the panel

function refLine(v) {
  const L = lang();
  return [t(`green.ref.${v.key}`, { wh: F.fmtWh(v.wh, L), ml: F.fmtWater(v.ml, L) }), " · ", link(v.url, t("footprint.vs.source"))];
}

function headline(s) {
  const b = s.base;
  if (!b || b.ratio === null) return null;
  if (b.times) return t("green.times", { n: F.int(b.times, lang()) });
  return b.ratio > 1 ? t("green.less") : t("green.more");
}

/**
 * The panel for a sum of answers. `ctx`: { scope, since, demo, refs, grid }. Null when no answer carries an energy
 * figure (nothing honest to draw).
 */
export function greenPanel(sum, ctx) {
  const s = G.sobriety(sum, ctx.refs);
  if (!s.n) return null;
  const L = lang();
  const b = s.base;
  const phoneText =
    s.phoneFull >= 1
      ? t("green.phone.full", { n: F.num(s.phoneShare, L) })
      : t("green.phone.share", { v: F.num(s.phoneShare * 100, L) });
  const title = h(
    "p",
    { class: "fp-eyebrow sob-eyebrow" },
    t("green.title"),
    " · ",
    t(ctx.scope === "all" ? "green.scope.all" : "green.scope.conv"),
  );
  const water = h(
    "figure",
    { class: "sob-item", "data-gr": "water" },
    b && drop(s.drop, t("green.drop.aria", { bird: F.fmtWater(s.ml, L), ref: F.fmtWater(b.refMl, L) })),
    h(
      "figcaption",
      { class: "sob-cap" },
      h("span", { class: "fp-fig-label", text: t("green.water") }),
      h("span", { class: "sob-value num", text: approx(F.fmtWater(s.ml, L)) }),
      b && h("span", { class: "fp-fig-sub num", text: t("green.water.vs", { ref: F.fmtWater(b.refMl, L) }) }),
      b &&
        h(
          "span",
          { class: "sob-legend", "aria-hidden": "true" },
          h("span", { class: "sob-key sob-key-bird" }),
          t("green.drop.bird"),
          h("span", { class: "sob-key sob-key-ref" }),
          t("green.drop.ref"),
        ),
    ),
  );
  const energy = h(
    "figure",
    { class: "sob-item", "data-gr": "battery" },
    battery(s.phoneShare, t("green.battery.aria", { v: F.num(Math.min(1, s.phoneShare) * 100, L) })),
    h(
      "figcaption",
      { class: "sob-cap" },
      h("span", { class: "fp-fig-label", text: t("green.energy") }),
      h("span", { class: "sob-value num", text: approx(F.fmtWh(s.wh, L)) }),
      h("span", { class: "fp-fig-sub num", text: phoneText }),
      s.answersPerCharge &&
        h(
          "span",
          { class: "fp-fig-sub num" },
          t("green.phone.per", { n: F.int(Number(s.answersPerCharge.toPrecision(2)), L) }),
          " · ",
          link(G.PHONE.url, "EPA"),
        ),
    ),
  );
  const head = headline(s);
  const vs =
    b &&
    h(
      "div",
      { class: "sob-vs", "data-gr": "versus" },
      head && h("p", { class: "sob-headline num", text: head }),
      b.saved > 0 &&
        h("p", {
          class: "sob-saved num",
          text: t("green.saved", { wh: F.fmtWh(b.saved, L), ml: F.fmtWater(Math.max(0, b.savedMl), L) }),
        }),
      h(
        "p",
        { class: "fp-note sob-refs" },
        t("green.estimate"),
        " ",
        s.vs.map((v, i) => [i ? " · " : "", ...refLine(v)]),
      ),
    );
  const open = h(
    "button",
    {
      class: "btn btn-outline btn-small sob-card-open",
      type: "button",
      "aria-haspopup": "dialog",
      onclick: (e) => openCard(cardModel(s, sum, ctx), e.currentTarget),
    },
    icon("download"),
    h("span", { text: t("green.card.open") }),
  );
  return h(
    "section",
    { class: "panel sob-panel", "data-fp": "green" },
    title,
    h("div", { class: "sob-art" }, water, energy),
    vs,
    h("div", { class: "sob-acts" }, open),
  );
}

// ------------------------------------------------------------------ the carte sobriété

function gridName(grid) {
  const L = lang();
  const g = `${F.num(grid.g_per_kwh, L, 3)} g/kWh`;
  return grid.key === "operator" ? `${t("footprint.grid.operator")}, ${g}` : `${t(`footprint.grid.${grid.key}`)}, ${g} (${grid.source})`;
}

export function cardModel(s, sum, ctx) {
  const L = lang();
  const date = ctx.since
    ? new Intl.DateTimeFormat(L === "en" ? "en-GB" : "fr-FR", { dateStyle: "long" }).format(new Date(ctx.since))
    : null;
  const kicker =
    ctx.scope === "all"
      ? date
        ? t("green.card.kicker.all", { date })
        : t("green.card.kicker.all.nodate")
      : t("green.card.kicker.conv");
  const b = s.base;
  const stats = [
    {
      label: t("green.card.stat.co2", { grid: ctx.grid.key === "operator" ? t("footprint.grid.operator") : t(`footprint.grid.${ctx.grid.key}`) }),
      value: approx(F.fmtGrams(F.grams(s.wh, ctx.grid.g_per_kwh), L)),
    },
    {
      label: t("green.card.stat.phone"),
      value: s.phoneFull >= 1 ? `× ${F.num(s.phoneShare, L)}` : `${F.num(s.phoneShare * 100, L)}${L === "en" ? "%" : "\u202f%"}`,
    },
    b && b.saved > 0 && { label: t("green.card.stat.saved"), value: approx(F.fmtWh(b.saved, L)) },
  ].filter(Boolean);
  const who = s.vs.map((v) => t(`green.ref.${v.key}`, { wh: F.fmtWh(v.wh, L), ml: F.fmtWater(v.ml, L) })).join(" · ");
  const site = state.health?.site_url;
  return {
    lang: L,
    kicker,
    title: t("green.card.title"),
    big: approx(F.fmtWh(s.wh, L)),
    bigLabel: t("green.card.big.label", {
      n: F.int(s.n, L),
      s: (L === "en" ? Number(s.n) !== 1 : Number(s.n) > 1) ? "s" : "",
      ml: F.fmtWater(s.ml, L),
    }),
    stats,
    headline: headline(s),
    notes: [t("green.card.note.method", { grid: gridName(ctx.grid) }), b && t("green.card.note.ref", { who })].filter(Boolean),
    demo: ctx.demo ? t("green.card.demo") : "",
    drop: s.drop,
    dropLabel: b ? t("green.card.drop") : "",
    tagline: t("green.card.tagline"),
    url: /^https:\/\//.test(site || "") ? site.replace(/^https:\/\//, "").replace(/\/$/, "") : "",
  };
}

/** The card as a PNG, drawn from its SVG on a canvas at twice its size (a crisp picture on a phone). */
export async function cardPng(svgText) {
  const { width: W, height: H } = G.CARD;
  const url = URL.createObjectURL(new Blob([svgText], { type: "image/svg+xml" }));
  try {
    const img = new Image();
    img.src = url;
    await img.decode();
    const canvas = Object.assign(document.createElement("canvas"), { width: W * 2, height: H * 2 });
    const ctx = canvas.getContext("2d");
    ctx.scale(2, 2);
    ctx.drawImage(img, 0, 0, W, H);
    return await new Promise((done) => canvas.toBlob(done, "image/png"));
  } finally {
    URL.revokeObjectURL(url);
  }
}

export function openCard(model, returnTo) {
  const text = G.cardSvg(model);
  const url = URL.createObjectURL(new Blob([text], { type: "image/svg+xml" }));
  const dialog = h("dialog", { class: "cx-dialog sob-card-dialog", "aria-labelledby": "sob-card-title" });
  dialog.addEventListener("close", () => {
    URL.revokeObjectURL(url);
    dialog.remove();
    if (returnTo?.isConnected) returnTo.focus();
  });
  dialog.addEventListener("click", (e) => e.target === dialog && dialog.close());
  const name = (ext) => G.cardName(model.lang, new Date(), ext);
  const close = h(
    "button",
    { class: "btn btn-quiet btn-icon btn-small cx-dialog-x", type: "button", "aria-label": t("green.card.close"), title: t("green.card.close"), onclick: () => dialog.close() },
    icon("cross"),
  );
  const png = h(
    "button",
    {
      class: "btn btn-primary sob-card-png",
      type: "button",
      "data-act": "card-png",
      onclick: async () => {
        png.disabled = true;
        try {
          const blob = await cardPng(text);
          if (blob) {
            download(name("png"), "image/png", blob);
            toast(t("green.card.saved"), "ok");
          }
        } finally {
          png.disabled = false;
        }
      },
    },
    icon("download"),
    h("span", { text: t("green.card.png") }),
  );
  const svgBtn = h("button", {
    class: "btn btn-outline",
    type: "button",
    "data-act": "card-svg",
    text: t("green.card.svg"),
    onclick: () => {
      download(name("svg"), "image/svg+xml", text);
      toast(t("green.card.saved"), "ok");
    },
  });
  dialog.append(
    h("header", { class: "cx-dialog-head" }, h("h2", { class: "cx-dialog-title", id: "sob-card-title", text: model.title }), close),
    h("div", { class: "sob-card-frame" }, h("img", { class: "sob-card-img", src: url, alt: `${model.kicker} · ${model.big} ${model.bigLabel}`, width: G.CARD.width, height: G.CARD.height })),
    h("p", { class: "cx-dialog-sub sob-card-hint", text: t("green.card.hint") }),
    h("div", { class: "cx-dialog-acts" }, svgBtn, png),
  );
  document.body.append(dialog);
  dialog.showModal();
  png.focus();
  return dialog;
}

// ------------------------------------------------------------------ the empty page

/** No answer yet: a bird on a branch, the promise of the page, one way to start. */
export function emptyPanel() {
  const art = svg(
    "svg",
    { class: "sob-empty-art", viewBox: "0 0 240 120", "aria-hidden": "true", focusable: "false" },
    // the flight path the bird came by, drawn once
    svg("path", { class: "sob-empty-path", d: "M14 30c34-24 68-22 88 22" }),
    svg("path", { class: "sob-empty-branch", d: "M20 102c48-10 104-14 160-20 18-2 32-6 44-12" }),
    svg("path", { class: "sob-empty-twig", d: "M168 84c6-10 14-16 24-18" }),
    svg("path", { class: "sob-empty-leaf sob-leaf-1", d: "M70 98c-2-12 6-22 20-24 1 12-7 22-20 24z" }),
    svg("path", { class: "sob-empty-leaf sob-leaf-2", d: "M190 66c4-11 14-16 26-14-4 11-14 16-26 14z" }),
    svg("path", { class: "sob-empty-leaf sob-leaf-3", d: "M162 84c-6-9-4-20 6-27 5 10 3 20-6 27z" }),
    // the Bird mark (index.html), perched
    svg(
      "g",
      { class: "sob-empty-bird", transform: "translate(98 54) scale(0.72)" },
      svg("path", { d: "M5 49C15 45.5 26 40.5 36 34.5c3-1.8 5.2-5.1 8.4-7.1 3.9-2.4 8.6-1.5 10.8 1.9L61.5 30.4l-5.6 2.3c-1 3.1-3.4 5.7-6.9 7.4C38 45.2 22 49.5 5 49z" }),
      svg("path", { d: "M40.5 31.5C38.5 21 30 10.5 14.5 5.5c4.2 6.8 6.2 14.2 8.2 20.9 1.3 4.3 3.3 8.2 6.8 11.3z" }),
      svg("path", { d: "M43.5 28.5c.5-7.8 3.8-15.8 10.8-22.3-1 5.9-.3 10.7-.8 15.3-.3 3.2-1.7 5.8-4.6 7.6z" }),
    ),
  );
  return h(
    "section",
    { class: "panel sob-empty", "data-fp": "empty" },
    art,
    h("h3", { class: "sob-empty-title", text: t("green.empty.title") }),
    h("p", { class: "sob-empty-p", text: t("green.empty.p") }),
    h(
      "button",
      {
        class: "btn btn-primary btn-small sob-empty-cta",
        type: "button",
        onclick: () => {
          const back = document.getElementById("btn-back");
          if (back && !back.hidden) back.click();
          document.getElementById("composer-input")?.focus();
        },
      },
      h("span", { text: t("green.empty.cta") }),
    ),
  );
}
