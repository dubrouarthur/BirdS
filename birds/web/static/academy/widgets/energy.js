// Energy widgets (docs/ACADEMY.md § 5, course « Pourquoi l'IA consomme »): dc-bars, multiplier, energy-calc,
// water-explorer, grid-switch, giant-vs-bird, energy-map. Every figure comes from footprint-data.js (one set of
// sourced figures across Bird) or from the learner's own input; the data-centre totals are the IEA's (sources.json).

import { EQUIVALENTS, FLOPS, GRIDS, GRID_ORDER, REFERENCES, fmtAmount, fmtGrams, fmtWater, grams, water } from "../../footprint-data.js";
import { add, clamp, fill, h, live, num, prompt, s, sourceLine, strings, tr, urlLine } from "./kit.js";

export const STR = {
  fr: {
    fr: "France", eu: "Union européenne", world: "Monde", y2024: "2024", y2030: "2030 (projection)",
    twh: (v) => `${v} TWh`, dcCaption: "Consommation électrique des centres de données dans le monde",
    table: "Données du graphique", year: "Année", value: "TWh",
    whPer: "Énergie par réponse", published: "0,24 Wh (publié avec méthode, Google 2025)", stated: "0,34 Wh (déclaré, OpenAI 2025)",
    perDay: "Réponses par personne et par jour", people: "Personnes", days: "Jours", total: (x) => `Total : ${x}`,
    grid: "Réseau électrique", year1: "Sur une année", co2: "Émissions", waterL: "Eau", energy: "Énergie",
    equiv: "Équivalences", streaming: "de vidéo en streaming", car: "en voiture thermique", search: "recherches web",
    email: "courriels", phone: "recharges de smartphone",
    zone: { servers: "Serveurs et cartes graphiques", cooling: "Refroidissement", grid: "Production d'électricité" },
    zoneText: {
      servers: "Les calculs chauffent les puces : presque toute l'électricité consommée finit en chaleur.",
      cooling: "Pour évacuer cette chaleur, on souffle de l'air ou on fait circuler de l'eau ; certaines tours évaporent de l'eau.",
      grid: "Une partie de l'eau est consommée loin du centre de données, par les centrales qui produisent l'électricité.",
    },
    answers: "Nombre de réponses", waterFor: (n, ml) => `${n} réponses ≈ ${ml} d'eau (centre de données, électricité comprise)`,
    oneAnswer: "Une même réponse", gridBars: "Émissions de la même réponse selon le réseau",
    giant: "Modèle géant (milliards de paramètres)", light: "Modèle léger (milliards de paramètres)",
    ratio: (r) => `Le géant fait environ ${r} fois plus de calcul par jeton.`, perWord: (a, b) => `${a} contre ${b} opérations par jeton`,
    move: "Déplacez l'oiseau vers une source d'énergie", at: (x) => `L'oiseau est ${x}`,
    place: { fr: "sur le réseau français", eu: "sur le réseau européen", world: "sur le réseau mondial moyen", sun: "près d'un parc solaire", wind: "près d'un parc éolien", water: "près d'une centrale hydraulique" },
    local: "Installé près d'une source renouvelable, un modèle léger peut tourner quand l'énergie est là : c'est rapprocher les besoins de l'énergie disponible.",
    perAnswer: (g) => `${g} par réponse`, short: { sun: "Soleil", wind: "Vent", water: "Eau" },
  },
  en: {
    fr: "France", eu: "European Union", world: "World", y2024: "2024", y2030: "2030 (projection)",
    twh: (v) => `${v} TWh`, dcCaption: "Electricity used by data centres worldwide",
    table: "Chart data", year: "Year", value: "TWh",
    whPer: "Energy per answer", published: "0.24 Wh (published with a method, Google 2025)", stated: "0.34 Wh (stated, OpenAI 2025)",
    perDay: "Answers per person per day", people: "People", days: "Days", total: (x) => `Total: ${x}`,
    grid: "Electricity grid", year1: "Over one year", co2: "Emissions", waterL: "Water", energy: "Energy",
    equiv: "Equivalents", streaming: "of video streaming", car: "by petrol car", search: "web searches",
    email: "emails", phone: "smartphone charges",
    zone: { servers: "Servers and graphics cards", cooling: "Cooling", grid: "Electricity generation" },
    zoneText: {
      servers: "Computation heats the chips: almost all the electricity used ends up as heat.",
      cooling: "To remove that heat, air is blown or water circulates; some towers evaporate water.",
      grid: "Part of the water is used far from the data centre, by the power plants that generate the electricity.",
    },
    answers: "Number of answers", waterFor: (n, ml) => `${n} answers ≈ ${ml} of water (data centre, electricity included)`,
    oneAnswer: "One same answer", gridBars: "Emissions of the same answer by grid",
    giant: "Giant model (billions of parameters)", light: "Light model (billions of parameters)",
    ratio: (r) => `The giant does about ${r} times more computation per token.`, perWord: (a, b) => `${a} versus ${b} operations per token`,
    move: "Move the bird towards an energy source", at: (x) => `The bird is ${x}`,
    place: { fr: "on the French grid", eu: "on the European grid", world: "on the average world grid", sun: "near a solar farm", wind: "near a wind farm", water: "near a hydro plant" },
    local: "Installed near a renewable source, a light model can run when the energy is there: that is bringing needs closer to available energy.",
    perAnswer: (g) => `${g} per answer`, short: { sun: "Sun", wind: "Wind", water: "Water" },
  },
};

/** IEA, Energy and AI (2025): data centres used about 415 TWh in 2024, about 945 TWh projected for 2030 (base case). */
export const DC = [{ year: "2024", twh: 415 }, { year: "2030", twh: 945 }];

/** Pure: a value's share of the axis maximum, in [0, 1]. */
export const scale = (v, max) => (max > 0 ? clamp(v / max, 0, 1) : 0);

/** Pure: total Wh for wh per answer × answers per person per day × people × days. */
export const total = (wh, perDay, people = 1, days = 1) => Math.max(0, wh) * Math.max(0, perDay) * Math.max(0, people) * Math.max(0, days);

/** Pure: a year of answers on a grid (footprint-data.js figures): { wh, g, ml }. */
export function yearly(wh, perDay, gridKey = "fr") {
  const e = total(wh, perDay, 1, 365);
  return { wh: e, g: grams(e, (GRIDS[gridKey] || GRIDS.fr).g_per_kwh), ml: water(e) };
}

/** Pure: mL of water for an energy in Wh (WATER, footprint-data.js). */
export const waterFor = (wh) => water(wh);

/** Pure: g CO2e of an energy on a grid key. */
export const co2For = (wh, gridKey) => grams(wh, (GRIDS[gridKey] || GRIDS.fr).g_per_kwh);

/** Pure: how many times more computation per token a model of pBig parameters does than one of pSmall. */
export const ratio = (pBig, pSmall) => (pSmall > 0 ? (FLOPS.per_param * pBig) / (FLOPS.per_param * pSmall) : Infinity);

/** Wh, kWh, MWh, GWh: an energy in the unit that keeps it readable. */
export function fmtEnergy(wh, lang) {
  const v = Math.max(0, Number(wh) || 0);
  const units = [[1e9, "GWh"], [1e6, "MWh"], [1e3, "kWh"], [1, "Wh"]];
  for (const [k, u] of units) if (v >= k) return `${num(v / k, lang, v / k < 10 ? 2 : 0)} ${u}`;
  return `${num(v, lang, 3)} Wh`;
}

const pub = REFERENCES.find((r) => r.key === "published");
const stated = REFERENCES.find((r) => r.key === "stated");

function select(id, label, options, value, onChange) {
  const sel = h("select", { id, class: "aw-select", on: { change: (ev) => onChange(ev.target.value) } },
    options.map(([v, l]) => h("option", { value: v, text: l, selected: v === value })));
  return h("div", { class: "aw-field" }, h("label", { for: id, text: label }), sel);
}

function numberField(id, label, value, onChange, { min = 0, max = 1e9, step = 1 } = {}) {
  const input = h("input", { id, type: "number", class: "aw-number", min: String(min), max: String(max), step: String(step), value: String(value), inputmode: "decimal",
    on: { input: (ev) => { const v = Number(ev.target.value); if (Number.isFinite(v)) onChange(clamp(v, min, max)); } } });
  return h("div", { class: "aw-field" }, h("label", { for: id, text: label }), input);
}

const uid = (p) => `${p}-${Math.random().toString(36).slice(2, 8)}`;

function dcBars(el, props, ctx, t) {
  const lang = ctx.lang;
  const max = 1000;
  const svg = s("svg", { viewBox: "0 0 320 200", class: "aw-dc", role: "img", "aria-label": `${t("dcCaption")} : ${DC.map((d) => `${d.year} ${d.twh} TWh`).join(", ")}` });
  const bars = DC.map((d, i) => {
    const hgt = scale(d.twh, max) * 150;
    return s("g", {}, s("rect", { x: 60 + i * 130, y: 170 - hgt, width: 70, height: hgt, rx: 6, class: `aw-dc-bar is-${i}` }),
      s("text", { x: 95 + i * 130, y: 162 - hgt, "text-anchor": "middle", class: "aw-dc-val", text: t("twh", num(d.twh, lang)) }),
      s("text", { x: 95 + i * 130, y: 190, "text-anchor": "middle", class: "aw-axis-label", text: i ? t("y2030") : t("y2024") }));
  });
  svg.append(s("path", { d: "M40 170 H300", class: "aw-axis" }), ...bars);
  const table = h("table", { class: "ac-sr" }, h("caption", { text: t("table") }),
    h("tr", {}, h("th", { text: t("year") }), h("th", { text: t("value") })), DC.map((d) => h("tr", {}, h("td", { text: d.year }), h("td", { text: String(d.twh) }))));
  add(el, prompt(tr(props.prompt, lang)), h("p", { class: "aw-muted", text: t("dcCaption") }), svg, table, sourceLine(ctx, "iea-2025"));
}

function multiplier(el, props, ctx, t) {
  const lang = ctx.lang;
  const st = { wh: pub.wh, perDay: props.perDay ?? 10, people: props.people ?? 1000, days: props.days ?? 365 };
  const say = live(el);
  const out = h("p", { class: "aw-result aw-big" });
  const draw = () => {
    out.textContent = t("total", fmtEnergy(total(st.wh, st.perDay, st.people, st.days), lang));
  };
  const upd = (k) => (v) => { st[k] = Number(v); draw(); say(out.textContent); };
  add(el, prompt(tr(props.prompt, lang)), h("div", { class: "aw-fields" },
    select(uid("aw-wh"), t("whPer"), [[String(pub.wh), t("published")], [String(stated.wh), t("stated")]], String(st.wh), upd("wh")),
    numberField(uid("aw-pd"), t("perDay"), st.perDay, upd("perDay"), { max: 1000 }),
    numberField(uid("aw-pp"), t("people"), st.people, upd("people"), { max: 1e10 }),
    numberField(uid("aw-dd"), t("days"), st.days, upd("days"), { max: 3650 })), out,
    urlLine(lang, "Google 2025 · OpenAI 2025", pub.url));
  draw();
}

function energyCalc(el, props, ctx, t) {
  const lang = ctx.lang;
  const st = { wh: pub.wh, perDay: props.perDay ?? 20, grid: props.grid ?? "fr" };
  const say = live(el);
  const out = h("div", { class: "aw-figs" });
  const draw = () => {
    const y = yearly(st.wh, st.perDay, st.grid);
    const eq = EQUIVALENTS.map((e) => ({ ...e, amount: (e.per === "wh" ? y.wh : y.g) / e.value }));
    fill(out,
      h("p", { class: "aw-muted", text: t("year1") }),
      h("dl", { class: "aw-stats" },
        h("div", {}, h("dt", { text: t("energy") }), h("dd", { text: fmtEnergy(y.wh, lang) })),
        h("div", {}, h("dt", { text: t("co2") }), h("dd", { text: fmtGrams(y.g, lang) })),
        h("div", {}, h("dt", { text: t("waterL") }), h("dd", { text: fmtWater(y.ml, lang) }))),
      h("p", { class: "aw-muted", text: t("equiv") }),
      h("ul", { class: "aw-eq" }, eq.map((e) => h("li", {}, h("strong", { text: fmtAmount(e, lang) }), ` ${t(e.key)} `,
        h("a", { href: e.url, rel: "noopener noreferrer", class: "aw-src-mini", text: e.source.split(",")[0] })))),
      urlLine(lang, GRIDS[st.grid].source, GRIDS[st.grid].url), urlLine(lang, "Google 2025", pub.url));
    return y;
  };
  const upd = (k) => (v) => { st[k] = k === "grid" ? v : Number(v); const y = draw(); say(`${fmtEnergy(y.wh, lang)}, ${fmtGrams(y.g, lang)}, ${fmtWater(y.ml, lang)}`); };
  add(el, prompt(tr(props.prompt, lang)), h("div", { class: "aw-fields" },
    numberField(uid("aw-pd"), t("perDay"), st.perDay, upd("perDay"), { max: 1000 }),
    select(uid("aw-wh"), t("whPer"), [[String(pub.wh), t("published")], [String(stated.wh), t("stated")]], String(st.wh), upd("wh")),
    select(uid("aw-grid"), t("grid"), GRID_ORDER.map((k) => [k, `${t(k)} · ${num(GRIDS[k].g_per_kwh, lang)} g CO₂e/kWh`]), st.grid, upd("grid"))), out);
  draw();
}

function waterExplorer(el, props, ctx, t) {
  const lang = ctx.lang;
  let zone = "servers";
  let n = props.answers ?? 100;
  const say = live(el);
  const panel = h("div", { class: "aw-zone-panel" });
  const svg = s("svg", { viewBox: "0 0 320 170", class: "aw-water", "aria-hidden": "true" });
  const zones = ["servers", "cooling", "grid"];
  const res = h("p", { class: "aw-result" });
  const draw = () => {
    fill(svg,
      s("rect", { x: 20, y: 40, width: 150, height: 110, rx: 10, class: `aw-z ${zone === "servers" ? "is-on" : ""}` }),
      ...[0, 1, 2].map((i) => s("rect", { x: 36 + i * 44, y: 60, width: 30, height: 74, rx: 3, class: "aw-rack" })),
      s("path", { d: "M190 150 V70 q20 -30 40 0 V150z", class: `aw-z ${zone === "cooling" ? "is-on" : ""}` }),
      s("path", { d: "M200 60 q10 -14 0 -26 M220 58 q10 -14 0 -26", class: "aw-steam" }),
      s("path", { d: "M262 150 L276 60 L290 150z M262 104 h28", class: `aw-z ${zone === "grid" ? "is-on" : ""}` }),
      s("path", { d: "M170 120 H190 M230 130 H262", class: "aw-pipe" }));
    fill(panel, h("h4", { text: t("zone")[zone] }), h("p", { text: t("zoneText")[zone] }));
    res.textContent = t("waterFor", num(n, lang), fmtWater(waterFor(total(pub.wh, n)), lang));
  };
  add(el, prompt(tr(props.prompt, lang)), svg,
    h("div", { class: "aw-options", role: "group", "aria-label": t("zone").servers }, zones.map((z) => h("button", {
      type: "button", class: "aw-opt", "aria-pressed": "false", data: { zone: z },
      on: { click: (ev) => { zone = z; el.querySelectorAll("[data-zone]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.zone === z))); ev.currentTarget.setAttribute("aria-pressed", "true"); draw(); say(t("zoneText")[z]); } } }, t("zone")[z]))),
    panel, numberField(uid("aw-n"), t("answers"), n, (v) => { n = v; draw(); say(res.textContent); }, { max: 1e7 }), res,
    urlLine(lang, "Google 2025", pub.url), sourceLine(ctx, "lbnl-2024"));
  el.querySelector('[data-zone="servers"]').setAttribute("aria-pressed", "true");
  draw();
}

function gridSwitch(el, props, ctx, t) {
  const lang = ctx.lang;
  const wh = props.wh ?? pub.wh;
  const max = grams(wh, GRIDS.world.g_per_kwh);
  add(el, prompt(tr(props.prompt, lang)), h("p", { class: "aw-muted", text: `${t("gridBars")} (${num(wh, lang, 2)} Wh)` }),
    h("ul", { class: "aw-bars" }, GRID_ORDER.map((k) => {
      const g = grams(wh, GRIDS[k].g_per_kwh);
      return h("li", { class: "aw-barrow" }, h("span", { class: "aw-bar-label", text: t(k) }),
        h("span", { class: "aw-bar-track" }, h("span", { class: `aw-bar-fill is-grid-${k}`, style: { width: `${(scale(g, max) * 100).toFixed(1)}%` } })),
        h("span", { class: "aw-bar-val", text: fmtGrams(g, lang) }));
    })),
    ...GRID_ORDER.map((k) => urlLine(lang, `${GRIDS[k].source} (${num(GRIDS[k].g_per_kwh, lang)} g/kWh)`, GRIDS[k].url)));
}

function giantVsBird(el, props, ctx, t) {
  const lang = ctx.lang;
  const st = { big: props.big ?? 1000, small: props.small ?? 10 };
  const say = live(el);
  const beam = s("g", {});
  const svg = s("svg", { viewBox: "0 0 320 160", class: "aw-balance", "aria-hidden": "true" },
    s("path", { d: "M160 40 V150 M130 152 h60", class: "aw-balance-post" }), beam);
  const out = h("p", { class: "aw-result" });
  const draw = () => {
    const r = ratio(st.big, st.small);
    const tilt = clamp(Math.log10(Math.max(1, r)) * 9, 0, 22);
    // The heavier side, the giant's, goes down; each pan hangs straight under its end of the beam.
    const a = (tilt * Math.PI) / 180;
    const left = [160 - 120 * Math.cos(a), 40 - 120 * Math.sin(a)];
    const right = [160 + 120 * Math.cos(a), 40 + 120 * Math.sin(a)];
    const pan = ([x, y], r, cls) => [s("path", { d: `M${x} ${y} V${y + 10}`, class: "aw-balance-post" }),
      s("circle", { cx: x, cy: y + 10 + r, r, class: cls })];
    fill(beam, s("path", { d: `M${left[0]} ${left[1]} L${right[0]} ${right[1]}`, class: "aw-balance-beam" }),
      ...pan(right, 8 + Math.sqrt(st.big) * 0.6, "aw-giant"), ...pan(left, 5 + Math.sqrt(st.small) * 0.6, "aw-bird"));
    fill(out, h("strong", { text: t("ratio", num(r, lang, 0)) }), " ",
      h("span", { class: "aw-muted", text: t("perWord", num(FLOPS.per_param * st.big * 1e9, lang), num(FLOPS.per_param * st.small * 1e9, lang)) }));
  };
  const slider = (k, label, min, max) => {
    const id = uid("aw-g");
    const o = h("output", { for: id, text: num(st[k], lang) });
    return h("div", { class: "aw-slider" }, h("label", { for: id, text: label }),
      h("input", { type: "range", id, min: String(min), max: String(max), step: "1", value: String(st[k]),
        on: { input: (ev) => { st[k] = Number(ev.target.value); o.textContent = num(st[k], lang); draw(); say(out.textContent); } } }), o);
  };
  add(el, prompt(tr(props.prompt, lang)), h("div", { class: "aw-giant-row" }, ctx.art ? ctx.art("oiseau-academie", { cls: "aw-mini-art" }) : null,
    svg, ctx.art ? ctx.art("robot-geant", { cls: "aw-mini-art" }) : null), out,
    slider("big", t("giant"), 50, 2000), slider("small", t("light"), 1, 50), sourceLine(ctx, "kaplan-2020"));
  draw();
}

const SPOTS = ["fr", "eu", "world", "sun", "wind", "water"];

function energyMap(el, props, ctx, t) {
  const lang = ctx.lang;
  let at = 0;
  const wh = props.wh ?? pub.wh;
  const say = live(el);
  const coords = { fr: [70, 60], eu: [160, 50], world: [250, 60], sun: [70, 140], wind: [160, 150], water: [250, 140] };
  const map = s("svg", { viewBox: "0 0 320 190", class: "aw-map", tabindex: "0", role: "application", "aria-label": t("move") });
  const panel = h("div", { class: "aw-result" });
  const draw = (announce) => {
    const key = SPOTS[at];
    const [bx, by] = coords[key];
    fill(map,
      ...SPOTS.map((k) => s("g", {}, s("circle", { cx: coords[k][0], cy: coords[k][1], r: 22, class: `aw-spot is-${k} ${k === key ? "is-on" : ""}` }),
        s("text", { x: coords[k][0], y: coords[k][1] + 36, "text-anchor": "middle", class: "aw-axis-label", text: k in GRIDS ? t(k) : t("short")[k] }))),
      s("path", { d: `M${bx - 10} ${by - 2} q10 -16 22 -4 l8 -2 -6 6 q-8 10 -24 0z`, class: "aw-map-bird" }));
    fill(panel, h("p", {}, h("strong", { text: t("at", t("place")[key]) })),
      key in GRIDS ? h("p", { text: `${t("oneAnswer")} : ${t("perAnswer", fmtGrams(co2For(wh, key), lang))}` }) : h("p", { text: t("local") }),
      key in GRIDS ? urlLine(lang, GRIDS[key].source, GRIDS[key].url) : null);
    el.querySelectorAll(".aw-options .aw-opt").forEach((b, i) => b.setAttribute("aria-pressed", String(i === at)));
    if (announce) say(panel.textContent);
  };
  map.addEventListener("keydown", (ev) => {
    const d = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: 3, ArrowUp: -3 }[ev.key];
    if (d === undefined) return;
    ev.preventDefault();
    at = (at + d + SPOTS.length) % SPOTS.length;
    draw(true);
  });
  add(el, prompt(tr(props.prompt, lang) || t("move")), map,
    h("div", { class: "aw-options", role: "group", "aria-label": t("move") }, SPOTS.map((k, i) => h("button", {
      type: "button", class: "aw-opt", "aria-pressed": String(i === at), on: { click: () => { at = i; draw(true); } } },
      k in GRIDS ? t(k) : t("place")[k]))), panel);
  draw(false);
}

export function mount(el, key, props, ctx) {
  const t = strings(STR, ctx.lang);
  el.classList.add("aw-energy", `aw-${key}`);
  ({ "dc-bars": dcBars, multiplier, "energy-calc": energyCalc, "water-explorer": waterExplorer, "grid-switch": gridSwitch,
    "giant-vs-bird": giantVsBird, "energy-map": energyMap })[key](el, props, ctx, t);
}
