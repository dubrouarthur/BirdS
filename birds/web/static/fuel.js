// Fuel-price card under an answer (fuel_prices): the cheapest stations for one fuel near a French commune, postcode
// or address, from the government's open data (the prices the stations declare). Each line carries its price, the
// day that price was declared (an old price is said in words, never by a colour alone), its address and its distance.
// The feed publishes no brand and no station name: none is shown. Data come only from the server's widget (the
// tool's result), never from model text; built with h() only (text nodes, no innerHTML with data).
import { button, copyText, h, icon, state } from "./core.js";
import { safeUrl } from "./markdown.js";

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const locale = () => (lang() === "en" ? "en-GB" : "fr-FR");

export const FUEL_STRINGS = {
  fr: {
    title: "Prix des carburants",
    "fuel.gazole": "Gazole",
    "fuel.e10": "SP95-E10",
    "fuel.sp95": "SP95",
    "fuel.sp98": "SP98",
    "fuel.e85": "Superéthanol E85",
    "fuel.gplc": "GPLc",
    "head.commune": "{fuel} · {place}",
    "head.postcode": "{fuel} · code postal {place}",
    "head.address": "{fuel} · près de l'adresse indiquée",
    "meta.radius": "{n} stations vendent ce carburant dans un rayon de {km} km",
    "meta.radius1": "1 station vend ce carburant dans un rayon de {km} km",
    "meta.postcode": "{n} stations vendent ce carburant dans ce code postal",
    "meta.postcode1": "1 station vend ce carburant dans ce code postal",
    sample: "Exemple de démonstration : stations et prix fictifs, pas des prix réels.",
    assumed: "Aucun carburant précisé : voici les prix pour {fuel}.",
    list: "Stations les moins chères",
    best: "Le moins cher",
    price: "{price} €/L",
    updated: "Prix déclaré le {date}",
    old: "Prix ancien : déclaré {n} jours avant la consultation",
    distance: "à {km} km",
    auto24: "Automate 24 h/24",
    row: "{rank}. {price} €/L, {where}",
    stale: "{n} stations écartées du classement : aucun prix déclaré depuis plus de {days} jours.",
    stale1: "1 station écartée du classement : aucun prix déclaré depuis plus de {days} jours.",
    note: "Prix déclarés par les stations : ils ont pu changer depuis. Distances à vol d'oiseau. Ces données ne publient ni l'enseigne ni le nom des stations.",
    official: "Site officiel prix-carburants.gouv.fr",
    copy: "Copier le résultat",
    copied: "Résultat copié",
    asof: "consulté le {date}",
    "ask.commune": "Prix du {fuel} à {place}",
    "ask.postcode": "Prix du {fuel} dans le {place}",
    data: "Données",
  },
  en: {
    title: "Fuel prices",
    "fuel.gazole": "Diesel (gazole)",
    "fuel.e10": "SP95-E10",
    "fuel.sp95": "SP95",
    "fuel.sp98": "SP98",
    "fuel.e85": "E85 (superéthanol)",
    "fuel.gplc": "LPG (GPLc)",
    "head.commune": "{fuel} · {place}",
    "head.postcode": "{fuel} · postcode {place}",
    "head.address": "{fuel} · near the address given",
    "meta.radius": "{n} stations sell this fuel within {km} km",
    "meta.radius1": "1 station sells this fuel within {km} km",
    "meta.postcode": "{n} stations sell this fuel in this postcode",
    "meta.postcode1": "1 station sells this fuel in this postcode",
    sample: "Demo sample: made-up stations and prices, not real prices.",
    assumed: "No fuel was named: here are the prices for {fuel}.",
    list: "Cheapest stations",
    best: "Cheapest",
    price: "€{price}/L",
    updated: "Price declared on {date}",
    old: "Old price: declared {n} days before it was read",
    distance: "{km} km away",
    auto24: "24-hour pump",
    row: "{rank}. €{price}/L, {where}",
    stale: "{n} stations left out of the ranking: no price declared for more than {days} days.",
    stale1: "1 station left out of the ranking: no price declared for more than {days} days.",
    note: "Prices declared by the stations: they may have changed since. Distances as the crow flies. These data publish neither the brand nor the name of a station.",
    official: "Official site prix-carburants.gouv.fr",
    copy: "Copy the result",
    copied: "Result copied",
    asof: "read on {date}",
    "ask.commune": "{fuel} price in {place}",
    "ask.postcode": "{fuel} price in {place}",
    data: "Data",
  },
};

const ft = (key, vars = {}) =>
  String(FUEL_STRINGS[lang()][key] ?? FUEL_STRINGS.fr[key] ?? key).replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? "");
const num = (n, digits = 0) =>
  new Intl.NumberFormat(locale(), { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(n);
// the other fuels of the feed, in the order the pumps show them (next asks; the pump's own short names, which the
// harness reads back in both languages)
const OTHER = [
  ["gazole", "gazole", "diesel"],
  ["e10", "SP95-E10"],
  ["sp98", "SP98"],
  ["e85", "E85"],
];
const KEYS = ["gazole", "e10", "sp95", "sp98", "e85", "gplc"];

/** The fuel's name in the reader's language (« Gazole », "Diesel (gazole)"); the server's label for an unknown key. */
export const fuelName = (w) => (KEYS.includes(w?.fuel?.key) ? ft(`fuel.${w.fuel.key}`) : String(w?.fuel?.label || ""));

export function fmtDay(iso) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(iso || ""))) return "";
  return new Intl.DateTimeFormat(locale(), { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }).format(
    new Date(`${iso}T12:00:00Z`),
  );
}

/** « 1,699 » (three decimals, as on the pump). */
export const priceText = (p) => num(Number(p) || 0, 3);

export function headLine(w) {
  const p = w?.place || {};
  const kind = p.kind === "postcode" || p.kind === "address" ? p.kind : "commune";
  return ft(`head.${kind}`, { fuel: fuelName(w), place: kind === "postcode" ? p.postcode || p.label : p.label || "" });
}

export function metaLine(w) {
  const n = Number(w?.total) || 0;
  if (!n) return "";
  const one = n === 1 ? "1" : "";
  return w?.place?.kind === "postcode"
    ? ft(`meta.postcode${one}`, { n: num(n) })
    : ft(`meta.radius${one}`, { n: num(n), km: num(Number(w.radius_km) || 0) });
}

const stations = (w) =>
  (Array.isArray(w?.stations) ? w.stations : []).filter((s) => s && Number.isFinite(s.price) && s.price > 0).slice(0, 8);

const whereLine = (s) => [s.address, [s.postcode, s.city].filter(Boolean).join(" ")].filter(Boolean).join(", ");

export function staleLine(w) {
  const n = Number(w?.stale) || 0;
  return n > 0 ? ft(n === 1 ? "stale1" : "stale", { n: num(n), days: w.max_days || 30 }) : "";
}

export function fuelAsks(w) {
  const p = w?.place || {};
  if (!w?.fuel?.key || p.kind === "address" || !(p.label || p.postcode)) return [];
  const key = p.kind === "postcode" ? "ask.postcode" : "ask.commune";
  const place = p.kind === "postcode" ? p.postcode || p.label : p.label;
  return OTHER.filter(([k]) => k !== w.fuel.key)
    .slice(0, 2)
    .map(([, fr, en]) => ft(key, { fuel: lang() === "en" && en ? en : fr, place }));
}

/** Plain-text summary (copy button, « copier la réponse », Markdown export). */
export function fuelText(w, markdown = false) {
  if (!w || w.type !== "fuel" || !w.fuel || !w.place) return "";
  const sep = lang() === "en" ? ": " : " : ";
  const lines = [`${ft("title")} — ${headLine(w)}`];
  if (w.sample) lines.push(ft("sample"));
  if (w.assumed) lines.push(ft("assumed", { fuel: fuelName(w) }));
  const meta = metaLine(w);
  if (meta) lines.push(meta);
  stations(w).forEach((s, i) => {
    const bits = [ft("row", { rank: i + 1, price: priceText(s.price), where: whereLine(s) })];
    if (Number.isFinite(s.distance_km)) bits.push(ft("distance", { km: num(s.distance_km, 1) }));
    bits.push(ft("updated", { date: fmtDay(s.updated) }));
    if (s.old) bits.push(ft("old", { n: s.age_days }));
    if (s.auto24) bits.push(ft("auto24"));
    lines.push(bits.join(", "));
  });
  const stale = staleLine(w);
  if (stale) lines.push(stale);
  lines.push(ft("note"));
  const src = [w.source, w.license]
    .filter((x) => x?.label)
    .map((x) => (markdown && safeUrl(x.url || "") ? `[${x.label}](${x.url})` : x.label))
    .join(" · ");
  if (src) lines.push(`${ft("data")}${sep}${[src, ft("asof", { date: fmtDay(w.asof) })].join(" · ")}`);
  return lines.join("\n");
}

const ext = (href, label, cls = "widget-link") => {
  const url = safeUrl(href || "");
  return url
    ? h(
        "a",
        { class: cls, href: url, target: "_blank", rel: "noopener noreferrer", referrerpolicy: "no-referrer" },
        h("span", { text: label }),
        icon("mail", "ext"),
      )
    : h("span", { text: label });
};

function row(s, i) {
  return h(
    "li",
    { class: `fuel-row${s.old ? " is-old" : ""}`, "data-station": s.id || "", "data-old": s.old ? "1" : "0" },
    h(
      "p",
      { class: "fuel-price" },
      h("span", { class: "fuel-big num", text: ft("price", { price: priceText(s.price) }) }),
      i === 0 && h("span", { class: "fuel-best", text: ft("best") }),
    ),
    h(
      "div",
      { class: "fuel-where" },
      h("p", { class: "fuel-address", text: s.address || [s.postcode, s.city].filter(Boolean).join(" ") }),
      h(
        "p",
        { class: "fuel-city muted" },
        s.address && h("span", { text: [s.postcode, s.city].filter(Boolean).join(" ") }),
        Number.isFinite(s.distance_km) && h("span", { class: "num", text: ft("distance", { km: num(s.distance_km, 1) }) }),
        s.auto24 && h("span", { text: ft("auto24") }),
      ),
      h("p", { class: "fuel-date muted num", text: ft("updated", { date: fmtDay(s.updated) }) }),
      s.old && h("p", { class: "fuel-old" }, icon("info"), h("span", { text: ft("old", { n: s.age_days }) })),
    ),
  );
}

export function renderFuel(w) {
  if (!w || w.type !== "fuel" || !w.fuel || !w.place) return null;
  const id = `w-fuel-${Math.random().toString(36).slice(2, 8)}`;
  const list = stations(w);
  if (!list.length) return null;
  const meta = metaLine(w);
  const stale = staleLine(w);
  return h(
    "section",
    { class: "widget widget-fuel od-card", "aria-labelledby": id, "data-widget": "fuel", "data-fuel": w.fuel.key || "" },
    h("h3", { class: "eyebrow widget-title", text: ft("title") }),
    h(
      "div",
      { class: "fuel-head" },
      h("h4", { class: "fuel-title", id, text: headLine(w) }),
      w.place.kind === "address" && w.place.label && h("p", { class: "fuel-meta muted", text: w.place.label }),
      meta && h("p", { class: "fuel-meta muted num", text: meta }),
    ),
    w.sample && h("p", { class: "fuel-banner", role: "note" }, icon("info"), h("span", { text: ft("sample") })),
    w.assumed && h("p", { class: "fuel-assumed", text: ft("assumed", { fuel: fuelName(w) }) }),
    h(
      "div",
      { class: "fuel-block" },
      h("h5", { class: "fuel-label muted", text: ft("list") }),
      h("ol", { class: "fuel-list" }, list.map(row)),
    ),
    stale && h("p", { class: "fuel-stale muted", text: stale }),
    h("p", { class: "widget-note", text: ft("note") }),
    h(
      "p",
      { class: "place-actions fuel-actions" },
      safeUrl(w.official || "") && ext(w.official, ft("official"), "btn btn-outline btn-small fuel-link"),
      button("btn-outline btn-small", "copy", ft("copy"), () => copyText(fuelText(w), ft("copied"))),
    ),
    h(
      "footer",
      { class: "widget-source od-source" },
      h("span", { text: `${ft("data")}${lang() === "en" ? ":" : " :"} ` }),
      ext(w.source?.url, w.source?.label || "data.economie.gouv.fr"),
      w.license?.label && [" · ", ext(w.license.url, w.license.label)],
      fmtDay(w.asof) && h("span", { text: ` · ${ft("asof", { date: fmtDay(w.asof) })}` }),
    ),
  );
}

export const FUEL_RENDER = { fuel: renderFuel };
