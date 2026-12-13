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
    answers: "Nombre de réponses", waterFor: (n, ml) => `${n} réponse${n === "1" ? "" : "s"} ≈ ${ml} d’eau de refroidissement`,
    giant: "Modèle géant (milliards de paramètres)", light: "Modèle léger (milliards de paramètres)",
    same: "Les deux modèles effectuent le même nombre d’opérations par jeton.",
    ratio: (r) => `Le géant effectue environ ${r} fois le nombre d’opérations du modèle léger.`, perWord: (a, b) => `${a} contre ${b} opérations par jeton`,
    move: "Déplacez l'oiseau vers une source d'énergie", at: (x) => `L'oiseau est ${x}`,
    place: { fr: "sur le réseau français", eu: "sur le réseau européen", world: "sur le réseau mondial moyen", sun: "près d'un parc solaire", wind: "près d'un parc éolien", water: "près d'une centrale hydraulique" },
    local: {
      sun: "Le soleil est au plus haut. Lancez un calcul flexible à midi plutôt que pendant la nuit.",
      wind: "Le vent se lève. Un entraînement qui pouvait attendre profite maintenant de la production éolienne.",
      water: "Un barrage peut stocker l’eau. Le moment du calcul dépend du débit et des autres usages de la rivière.",
    },
    euShort: "UE", growth: "Quelle hausse annuelle permet d’atteindre la projection de 2030 ?", guess: "Votre essai",
    gap: (x) => `Écart de ${x} TWh avec la projection.`, close: "À moins de 2 % de la projection !",
    short: { sun: "Soleil", wind: "Vent", water: "Eau" },
    whole: x => "Saisissez un entier entre 0 et " + x + ".",
    training: "Entraînement de GPT-3", usage: "Usage", team: "Calculer pour mon équipe",
    early: x => "Encore " + x + " pour atteindre le seuil.",
    late: "Le seuil était déjà franchi la veille. Reculez d’un jour.",
    crossed: (a, b) => "Trouvé ! L’usage passe de " + a + " à " + b + " en un jour.",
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
    answers: "Number of answers", waterFor: (n, ml) => `${n} answer${n === "1" ? "" : "s"} ≈ ${ml} of cooling water`,
    giant: "Giant model (billions of parameters)", light: "Light model (billions of parameters)",
    same: "Both models perform the same number of operations per token.",
    ratio: (r) => `The giant performs about ${r} times as many operations as the light model.`, perWord: (a, b) => `${a} versus ${b} operations per token`,
    move: "Move the bird towards an energy source", at: (x) => `The bird is ${x}`,
    place: { fr: "on the French grid", eu: "on the European grid", world: "on the average world grid", sun: "near a solar farm", wind: "near a wind farm", water: "near a hydro plant" },
    local: {
      sun: "The sun is high. Schedule a flexible task for midday instead of running it at night.",
      wind: "The wind picks up. A training run that could wait can now use wind power.",
      water: "A dam can store water. When to run a task depends on the flow and other uses of the river.",
    },
    euShort: "EU", growth: "What annual growth rate meets the 2030 projection?", guess: "Your estimate",
    gap: (x) => `Difference from the projection is ${x} TWh.`, close: "Within 2% of the projection!",
    short: { sun: "Sun", wind: "Wind", water: "Water" },
    whole: x => "Enter a whole number between 0 and " + x + ".",
    training: "GPT-3 training", usage: "Usage", team: "Calculate for my team",
    early: x => x + " left to reach the threshold.",
    late: "Usage was already higher the previous day. Go back one day.",
    crossed: (a, b) => "You found it! Usage rises from " + a + " to " + b + " in one day.",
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
  const ref = REFERENCES.find(r => r.wh === wh);
  return { wh: e, g: co2For(e, gridKey), ml: ref ? total(ref.ml, perDay, 1, 365) : water(e) };
}

/** Pure: mL of water for an energy in Wh (WATER, footprint-data.js). */
export const waterFor = (wh) => water(wh);

/** Life-cycle CO₂e for RTE, generation CO₂ for Ember. */
export const co2For = (wh, gridKey) => grams(wh, (GRIDS[gridKey] || GRIDS.fr).g_per_kwh);
const gas = k => k === "fr" ? "CO₂e" : "CO₂";
const emissions = (g, k, lang) => fmtGrams(g, lang).replace("CO₂e", gas(k));
const intensity = (k, lang) => num(GRIDS[k].g_per_kwh, lang) + " g " + gas(k) + "/kWh";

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

function numberField(lang, label, value, onChange, max) {
  const id = uid("aw-n");
  const warning = h("small", { id: id + "-hint", role: "status" });
  const input = h("input", { id, type: "number", class: "aw-number", min: "0", max: String(max), required: true,
    value: String(value), inputmode: "numeric", "aria-describedby": warning.id });
  input.addEventListener("input", () => {
    const ok = input.validity.valid;
    input.setAttribute("aria-invalid", String(!ok));
    warning.textContent = ok ? "" : strings(STR, lang)("whole", num(max, lang));
    onChange(ok ? input.valueAsNumber : null);
  });
  return h("div", { class: "aw-field" }, h("label", { for: id, text: label }), input, warning);
}

const waterText = (ml, lang) => ml ? fmtWater(ml, lang) : "0 mL";
const whSource = (wh, lang) => wh === pub.wh ? urlLine(lang, "Google 2025", pub.url) : urlLine(lang, "OpenAI 2025", stated.url);

const uid = (p) => `${p}-${Math.random().toString(36).slice(2, 8)}`;

function dcBars(el, props, ctx, t) {
  const lang = ctx.lang;
  const max = 1300;
  const svg = s("svg", { viewBox: "0 0 320 200", class: "aw-dc", role: "img", "aria-label": `${t("dcCaption")} : ${DC.map((d) => `${d.year} ${d.twh} TWh`).join(", ")}` });
  const bars = [...DC, DC[0]].map((d, i) => {
    const hgt = scale(d.twh, max) * 150;
    return s("g", {}, s("rect", { x: 22 + i * 107, y: 170 - hgt, width: 62, height: hgt, rx: 6, class: `aw-dc-bar is-${i}` }),
      s("text", { x: 53 + i * 107, y: 162 - hgt, "text-anchor": "middle", class: "aw-dc-val", text: t("twh", num(d.twh, lang)) }),
      s("text", { x: 53 + i * 107, y: 190, "text-anchor": "middle", class: "aw-axis-label", text: [t("y2024"), t("y2030"), t("guess")][i] }));
  });
  svg.append(s("path", { d: "M10 170 H310", class: "aw-axis" }), ...bars);
  const table = h("table", { class: "ac-sr" }, h("caption", { text: t("table") }),
    h("tr", {}, h("th", { text: t("year") }), h("th", { text: t("value") })), DC.map((d) => h("tr", {}, h("td", { text: d.year }), h("td", { text: String(d.twh) }))));
  const id = uid("aw-growth");
  const out = h("output", { for: id });
  const result = h("p", { role: "status" });
  const draw = (rate) => {
    const [base, target] = DC;
    const v = Math.round(base.twh * (1 + rate / 100) ** (target.year - base.year));
    const height = scale(v, max) * 150;
    const [bar, value] = bars[2].children;
    bar.setAttribute("height", height);
    bar.setAttribute("y", 170 - height);
    value.setAttribute("y", 162 - height);
    value.textContent = t("twh", num(v, lang));
    out.textContent = num(rate, lang, 1) + " %";
    const diff = Math.abs(v - target.twh);
    const close = diff < .02 * target.twh;
    result.className = "aw-result" + (close ? " is-right" : "");
    result.textContent = value.textContent + " · " + (close ? t("close") : t("gap", num(diff, lang)));
  };
  add(el, prompt(tr(props.prompt, lang)), h("p", { class: "aw-muted", text: t("dcCaption") }), svg, table,
    h("div", { class: "aw-slider" }, h("label", { for: id, text: t("growth") }),
      h("input", { type: "range", id, min: "0", max: "20", step: "0.5", value: "5",
        on: { input: (ev) => draw(ev.target.valueAsNumber) } }), out), result, sourceLine(ctx, "iea-2025"));
  draw(5);
}

// Patterson et al. (2021), MWh. Different services, a hypothetical volume, one common scale.
const TRAINING = 1287;
const daily = wh => total(wh, 1e9) / 1e6;

function multiplier(el, props, { lang }, t) {
  let wh = pub.wh;
  const refs = [pub, stated];
  const unit = n => num(n, lang) + " MWh";
  const width = n => 100 * n / (8 * daily(stated.wh)) + "%";
  const row = (label, amount, bars) => h("div", { class: "aw-load" }, label, amount,
    h("span", { class: "aw-bar-track", "aria-hidden": "true" }, bars));
  const slices = Array.from({ length: 8 }, () => h("span", { class: "aw-bar-fill is-grid-fr" }));
  const count = h("span"), amount = h("strong");
  const result = h("div", { class: "aw-result", role: "status", "aria-atomic": "true" });
  const source = h("div");
  const id = uid("aw-day");
  const slider = h("input", { id, type: "range", min: "1", max: "8", value: "1" });
  const mark = h("output", { for: id, "aria-hidden": "true" });
  const buttons = refs.map(ref => h("button", { type: "button", class: "aw-chip", title: t(ref.key),
    text: fmtEnergy(ref.wh, lang), on: { click: () => { wh = ref.wh; draw(); team(); } } }));
  const draw = () => {
    const days = slider.valueAsNumber, step = daily(wh), used = days * step, prev = used - step;
    mark.textContent = days;
    count.textContent = t("usage") + " · " + days + " × " + unit(step);
    amount.textContent = unit(used);
    slices.forEach((bar, i) => { bar.style.width = width(i < days ? step : 0); });
    const first = used > TRAINING && prev <= TRAINING;
    result.classList.toggle("is-right", first);
    result.textContent = first ? t("crossed", unit(prev), unit(used))
      : used <= TRAINING ? t("early", unit(TRAINING - used)) : t("late");
    buttons.forEach((b, i) => b.setAttribute("aria-pressed", String(wh === refs[i].wh)));
    fill(source, whSource(wh, lang));
  };
  slider.addEventListener("input", draw);

  const out = h("p", { class: "aw-big", role: "status" });
  const factors = [props.perDay ?? 10, props.people ?? 1000, props.days ?? 365];
  const team = () => {
    out.textContent = factors.includes(null) ? "" : t("total", fmtEnergy(total(wh, ...factors), lang));
  };
  const fields = ["perDay", "people", "days"].map((k, i) =>
    numberField(lang, t(k), factors[i], v => { factors[i] = v; team(); }, [1000, 1e10, 3650][i]));
  add(el, prompt(tr(props.prompt, lang)),
    h("div", { class: "aw-muted", text: t("whPer") }),
    h("div", { class: "aw-chips", role: "group", "aria-label": t("whPer") }, buttons),
    row(t("training"), h("strong", { text: unit(TRAINING) }),
      h("span", { class: "aw-bar-fill", style: { width: width(TRAINING) } })),
    row(count, amount, slices),
    h("div", { class: "aw-slider" }, h("label", { for: id, text: t("days") }), slider, mark),
    result, source, h("details", { class: "ac-term" }, h("summary", { text: t("team") }),
      h("div", { class: "aw-fields" }, fields), out));
  draw();
  team();
}

function energyCalc(el, props, ctx, t) {
  const lang = ctx.lang;
  const st = { wh: pub.wh, perDay: props.perDay ?? 20, grid: props.grid ?? "fr" };
  const say = live(el);
  const out = h("div", { class: "aw-figs" });
  const draw = () => {
    if (st.perDay === null) { fill(out); return; }
    const y = yearly(st.wh, st.perDay, st.grid);
    const eq = EQUIVALENTS.map((e) => ({ ...e, amount: (e.per === "wh" ? y.wh : y.g) / e.value }));
    fill(out,
      h("p", { class: "aw-muted", text: t("year1") }),
      h("dl", { class: "aw-stats" },
        h("div", {}, h("dt", { text: t("energy") }), h("dd", { text: fmtEnergy(y.wh, lang) })),
        h("div", {}, h("dt", { text: t("co2") }), h("dd", { text: emissions(y.g, st.grid, lang) })),
        h("div", {}, h("dt", { text: t("waterL") }), h("dd", { text: waterText(y.ml, lang) }))),
      y.wh > 0 && h("p", { class: "aw-muted", text: t("equiv") }),
      y.wh > 0 && h("ul", { class: "aw-eq" }, eq.map((e) => h("li", {}, h("strong", { text: fmtAmount(e, lang) }), ` ${t(e.key)} `,
        h("a", { href: e.url, rel: "noopener noreferrer", class: "aw-src-mini", text: e.source.split(",")[0] })))),
      urlLine(lang, GRIDS[st.grid].source, GRIDS[st.grid].url), whSource(st.wh, lang));
    return y;
  };
  const upd = (k) => (v) => { st[k] = k === "wh" ? Number(v) : v; const y = draw(); if (y) say(`${fmtEnergy(y.wh, lang)}, ${emissions(y.g, st.grid, lang)}, ${waterText(y.ml, lang)}`); };
  add(el, prompt(tr(props.prompt, lang)), h("div", { class: "aw-fields" },
    numberField(lang, t("perDay"), st.perDay, upd("perDay"), 1000),
    select(uid("aw-wh"), t("whPer"), [[String(pub.wh), fmtEnergy(pub.wh, lang) + " · Google"],
      [String(stated.wh), fmtEnergy(stated.wh, lang) + " · OpenAI"]], String(st.wh), upd("wh")),
    select(uid("aw-grid"), t("grid"), GRID_ORDER.map((k) => [k, `${t(k === "eu" ? "euShort" : k)} · ${intensity(k, lang)}`]), st.grid, upd("grid"))), out);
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
    res.textContent = n === null ? "" : t("waterFor", num(n, lang), waterText(waterFor(total(pub.wh, n)), lang));
  };
  const buttons = zones.map((z) => h("button", {
    type: "button", class: "aw-opt", "aria-pressed": String(z === zone), data: { zone: z },
    on: { click: () => {
      zone = z;
      buttons.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.zone === zone)));
      draw();
      say(t("zoneText")[z]);
    } },
  }, t("zone")[z]));
  // The rack and steam shapes overlap their surfaces. Hit-test the entire zone, not only its path.
  svg.addEventListener("click", (ev) => {
    const { x } = new DOMPoint(ev.clientX, ev.clientY).matrixTransform(svg.getScreenCTM().inverse());
    buttons[x < 180 ? 0 : x < 246 ? 1 : 2].click();
  });
  add(el, prompt(tr(props.prompt, lang)), svg,
    h("div", { class: "aw-options", role: "group", "aria-label": t("waterL") }, buttons),
    panel, numberField(lang, t("answers"), n, (v) => { n = v; draw(); say(res.textContent); }, 1e7), res,
    urlLine(lang, "Google 2025", pub.url), sourceLine(ctx, "lbnl-2024"));
  draw();
}

function gridSwitch(el, props, ctx, t) {
  const lang = ctx.lang;
  const wh = props.wh ?? pub.wh;
  const max = grams(wh, GRIDS.world.g_per_kwh);
  const totalWh = h("p", { class: "aw-muted" });
  const values = GRID_ORDER.map(() => h("span", { class: "aw-bar-val" }));
  const draw = (n) => {
    totalWh.textContent = t("total", fmtEnergy(n * wh, lang));
    GRID_ORDER.forEach((k, i) => { values[i].textContent = emissions(co2For(n * wh, k), k, lang); });
  };
  const say = live(el);
  add(el, prompt(tr(props.prompt, lang)),
    select(uid("aw-count"), t("answers"), [1, 100, 10000, 1000000].map(n => [String(n), num(n, lang)]), "1",
      (n) => { draw(Number(n)); say([totalWh.textContent, ...values.map(v => v.parentNode.innerText)].join(", ")); }),
    totalWh,
    h("ul", { class: "aw-bars" }, GRID_ORDER.map((k, i) => {
      const g = grams(wh, GRIDS[k].g_per_kwh);
      return h("li", { class: "aw-barrow" }, h("span", { class: "aw-bar-label", text: t(k) }),
        h("span", { class: "aw-bar-track" }, h("span", { class: `aw-bar-fill is-grid-${k}`, style: { width: `${(scale(g, max) * 100).toFixed(1)}%` } })),
        values[i]);
    })),
    ...GRID_ORDER.map((k) => urlLine(lang, `${GRIDS[k].source} (${intensity(k, lang)})`, GRIDS[k].url)));
  draw(1);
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
    const tilt = clamp(Math.log10(Math.max(1, r)) * 9, 0, 18);
    // The heavier side, the giant's, goes down; each pan hangs straight under its end of the beam.
    const a = (tilt * Math.PI) / 180;
    const left = [160 - 120 * Math.cos(a), 40 - 120 * Math.sin(a)];
    const right = [160 + 120 * Math.cos(a), 40 + 120 * Math.sin(a)];
    const pan = ([x, y], r, cls) => [s("path", { d: `M${x} ${y} V${y + 10}`, class: "aw-balance-post" }),
      s("circle", { cx: x, cy: y + 10 + r, r, class: cls })];
    fill(beam, s("path", { d: `M${left[0]} ${left[1]} L${right[0]} ${right[1]}`, class: "aw-balance-beam" }),
      ...pan(right, 8 + Math.sqrt(st.big) * 0.6, "aw-giant"), ...pan(left, 8 + Math.sqrt(st.small) * 0.6, "aw-bird"));
    fill(out, h("strong", { text: r === 1 ? t("same") : t("ratio", num(r, lang, 2)) }), " ",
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
  const map = h("div", { class: "aw-map", role: "group", "aria-label": t("move") });
  const bird = h("span", { class: "aw-flight", "aria-hidden": "true" },
    s("svg", { viewBox: "0 0 64 56" }, s("path", { d: "M5 49Q27 44 40 30Q27 25 15 5Q32 9 40 29Q41 16 54 7Q50 18 52 26Q55 25 58 30L63 31L56 34Q42 50 5 49Z" })));
  const panel = h("div", { class: "aw-result" });
  const draw = (announce) => {
    const key = SPOTS[at];
    const grid = GRIDS[key];
    bird.style.transform = `translate(${(at % 3) * 100}%, ${Math.floor(at / 3) * 100}%)`;
    fill(panel, h("strong", { text: t("at", t("place")[key]) }),
      h("p", { text: grid ? `${num(wh / 1000, lang, 6)} kWh × ${intensity(key, lang)} ≈ ${emissions(co2For(wh, key), key, lang)}`
        : t("local")[key] }), grid ? urlLine(lang, grid.source, grid.url) : null);
    buttons.forEach((b, i) => b.setAttribute("aria-pressed", String(i === at)));
    if (announce) say(panel.innerText);
  };
  const buttons = SPOTS.map((k, i) => h("button", {
    type: "button", "aria-label": k in GRIDS ? t(k) : t("short")[k],
    on: { click: () => { at = i; draw(true); } },
  }, k === "eu" ? t("euShort") : k in GRIDS ? t(k) : t("short")[k],
  k in GRIDS && h("small", { text: emissions(co2For(wh, k), k, lang) })));
  map.addEventListener("keydown", (ev) => {
    const d = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: 3, ArrowUp: -3 }[ev.key];
    if (!d) return;
    ev.preventDefault();
    const target = buttons[(buttons.indexOf(ev.target) + d + SPOTS.length) % SPOTS.length];
    target.focus();
    target.click();
  });
  // Drag only from the current location. Everywhere else a swipe still scrolls the lesson.
  let start;
  map.addEventListener("pointerdown", (ev) => {
    if (!ev.isPrimary || ev.button || ev.target.closest("button") !== buttons[at]) return;
    start = { id: ev.pointerId, x: ev.clientX, y: ev.clientY };
    map.setPointerCapture(ev.pointerId);
  });
  map.addEventListener("pointermove", (ev) => {
    if (start?.id !== ev.pointerId) return;
    const x = ev.clientX - start.x, y = ev.clientY - start.y;
    const w = bird.offsetWidth, h = bird.offsetHeight;
    bird.style.transition = "none";
    bird.style.transform = `translate(${clamp(x + (at % 3) * w, 0, 2 * w)}px, ${clamp(y + Math.floor(at / 3) * h, 0, h)}px)`;
  });
  const release = (ev) => {
    if (start?.id !== ev.pointerId) return;
    start = null;
    bird.style.transition = "";
    const target = document.elementFromPoint(ev.clientX, ev.clientY)?.closest("button");
    if (ev.type === "pointerup" && buttons.includes(target) && target !== buttons[at]) {
      target.click();
      target.focus({ preventScroll: true });
    } else draw(false);
  };
  for (const event of ["pointerup", "pointercancel", "lostpointercapture"]) map.addEventListener(event, release);
  map.append(...buttons, bird);
  add(el, prompt(tr(props.prompt, lang) || t("move")), map, panel);
  draw(false);
}

export function mount(el, key, props, ctx) {
  const t = strings(STR, ctx.lang);
  el.classList.add("aw-energy", `aw-${key}`);
  ({ "dc-bars": dcBars, multiplier, "energy-calc": energyCalc, "water-explorer": waterExplorer, "grid-switch": gridSwitch,
    "giant-vs-bird": giantVsBird, "energy-map": energyMap })[key](el, props, ctx, t);
}
