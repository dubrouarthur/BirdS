// Route card under an answer (route_travel): the trip « A → B », its duration and road distance as tiles, the mode
// (car, on foot, by bike — the bike time an estimate, said in words), the route drawn on the shared map frame, an
// OpenStreetMap link, a copy button and « Pour continuer » asks (other modes, the way back, the weather there).
// Data come only from the server's widget (the IGN route service's answer, never model text); built with h() only
// (text nodes, no innerHTML with data); the line is an SVG path positioned by the map frame (no style attribute).
import { button, copyText, h, icon, state } from "./core.js";
import { safeUrl } from "./markdown.js";

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const locale = () => (lang() === "en" ? "en-GB" : "fr-FR");
const nf = (o) => new Intl.NumberFormat(locale(), o);
const MAP_SRC =
  /^(\/api\/map\?t=[A-Za-z0-9_\-.]+|\/static\/demo\/[0-9a-f]{16}\.webp)$/;
const MODES = ["car", "pedestrian", "bike"];

export const ROUTE_STRINGS = {
  fr: {
    title: "Itinéraire",
    duration: "Durée",
    distance: "Distance",
    straight: "À vol d'oiseau",
    "by.car": "en voiture",
    "by.pedestrian": "à pied",
    "by.bike": "à vélo",
    "mode.car": "Voiture",
    "mode.pedestrian": "À pied",
    "mode.bike": "Vélo",
    "dist.road": "par la route",
    "dist.path": "par les chemins",
    "note.car": "Hors trafic, pauses et péages.",
    "note.bike":
      "Estimation : distance de l'itinéraire piéton à {kmh} km/h (le service IGN ne calcule pas d'itinéraire cyclable).",
    "note.autoWalk": "Trajet court : calculé à pied.",
    "note.autoCar": "Aucun mode précisé : calculé en voiture.",
    legs: "Principaux axes",
    from: "Départ",
    to: "Arrivée",
    osm: "Ouvrir sur OpenStreetMap",
    copy: "Copier l'itinéraire",
    copied: "Itinéraire copié",
    next: "Pour continuer",
    data: "Données",
    map: "Carte",
    alt: "Carte de l'itinéraire de {a} à {b}, {mode}",
    "ask.mode": "Trajet {a} → {b} {mode}",
    "ask.back": "Trajet {b} → {a} {mode}",
    "ask.weather": "Météo à {b} demain",
    graph: "réseau {graph} du {date}",
  },
  en: {
    title: "Route",
    duration: "Time",
    distance: "Distance",
    straight: "Straight line",
    "by.car": "by car",
    "by.pedestrian": "on foot",
    "by.bike": "by bike",
    "mode.car": "Car",
    "mode.pedestrian": "Walk",
    "mode.bike": "Bike",
    "dist.road": "by road",
    "dist.path": "on foot paths",
    "note.car": "No traffic, breaks or tolls.",
    "note.bike":
      "Estimate: the walking route's distance at {kmh} km/h (the IGN service computes no cycle route).",
    "note.autoWalk": "A short trip: computed on foot.",
    "note.autoCar": "No mode given: computed by car.",
    legs: "Main roads",
    from: "Start",
    to: "Destination",
    osm: "Open in OpenStreetMap",
    copy: "Copy the route",
    copied: "Route copied",
    next: "Next steps",
    data: "Data",
    map: "Map",
    alt: "Map of the route from {a} to {b}, {mode}",
    "ask.mode": "Route {a} → {b} {mode}",
    "ask.back": "Route {b} → {a} {mode}",
    "ask.weather": "Weather in {b} tomorrow",
    graph: "{graph} network of {date}",
  },
};

export function rt(key, vars) {
  let s = ROUTE_STRINGS[lang()][key] ?? ROUTE_STRINGS.fr[key] ?? key;
  for (const [k, v] of Object.entries(vars || {}))
    s = s.replaceAll(`{${k}}`, String(v));
  return s;
}

/** « 4 h 48 », « 24 min », « 1 h » (FR) / « 4 h 48 min » (EN): the same rounding as the tool's text. */
export function fmtDuration(seconds) {
  const m = Math.round((Number(seconds) || 0) / 60);
  if (m < 1) return lang() === "en" ? "< 1 min" : "< 1 min";
  const hh = Math.floor(m / 60);
  const mm = m % 60;
  if (!hh) return `${mm} min`;
  if (!mm) return `${hh} h`;
  return lang() === "en"
    ? `${hh} h ${mm} min`
    : `${hh} h ${String(mm).padStart(2, "0")}`;
}

/** « 465 km », « 61,4 km », « 820 m »: one decimal under 100 km. */
export function fmtDistance(m) {
  const v = Number(m) || 0;
  if (v < 1000) return `${nf({ maximumFractionDigits: 0 }).format(v)} m`;
  const km = v / 1000;
  return `${nf({ maximumFractionDigits: km < 100 ? 1 : 0, minimumFractionDigits: 0 }).format(km)} km`;
}

const MODE_ICON = { car: "car", pedestrian: "walk", bike: "bike" };
const placeName = (p) => String(p?.name || p?.asked || "");
const askName = (p) => String(p?.asked || p?.name || "");

/** The town of an end for the weather ask: « 75001 Paris » in its address, else its name. */
const townOf = (p) =>
  (/\b\d{5}\s+([^,]{2,40})$/.exec(String(p?.address || "")) || [])[1] || placeName(p);

let mapFrameFn = null;
/** widgets.js hands over its map frame (pins, zoom, broken-image fallback, the line overlay). */
export function useRouteMap(fn) {
  mapFrameFn = fn;
}

const ext = (href, label) => {
  const url = safeUrl(href || "");
  return url
    ? h(
        "a",
        {
          class: "widget-link",
          href: url,
          target: "_blank",
          rel: "noopener noreferrer",
          referrerpolicy: "no-referrer",
        },
        h("span", { text: label }),
        icon("mail", "ext"),
      )
    : h("span", { text: label });
};

function tile(label, value, sub, cls = "") {
  return h(
    "div",
    { class: `kpi rt-kpi ${cls}`.trim() },
    h("span", { class: "kpi-label", text: label }),
    h("span", { class: "kpi-value rt-kpi-value num", text: value }),
    sub && h("span", { class: "rt-kpi-sub muted", text: sub }),
  );
}

function nextAsks(w) {
  const a = askName(w.from);
  const b = askName(w.to);
  const others = MODES.filter((m) => m !== w.mode);
  // walking more than ~25 km is rarely the next question: the bike then the car come first
  const far = (w.distance_m || 0) > 25000;
  const order = far ? others.filter((m) => m !== "pedestrian").concat(others.filter((m) => m === "pedestrian")) : others;
  return [
    rt("ask.mode", { a, b, mode: rt(`by.${order[0]}`) }),
    rt("ask.back", { a, b, mode: rt(`by.${w.mode}`) }),
    rt("ask.weather", { b: townOf(w.to) }),
  ];
}

function nextSteps(asks) {
  const list = [...new Set(asks.filter(Boolean))].slice(0, 3);
  if (!list.length) return null;
  return h(
    "div",
    { class: "od-next", role: "group", "aria-label": rt("next") },
    list.map((q) =>
      h(
        "button",
        {
          type: "button",
          class: "od-next-chip",
          onclick: () =>
            document.dispatchEvent(new CustomEvent("bird:ask", { detail: q })),
        },
        h("span", { text: q }),
      ),
    ),
  );
}

/** The roads taken, as the server folded the service's steps (name and metres; anything else is dropped). */
function legsOf(w) {
  return (Array.isArray(w.legs) ? w.legs : [])
    .filter((x) => x && typeof x.road === "string" && x.road && Number(x.distance_m) > 0)
    .slice(0, 6);
}

function legsList(w) {
  const roads = legsOf(w);
  if (roads.length < 2) return null;
  const id = `w-route-legs-${Math.random().toString(36).slice(2, 8)}`;
  return h(
    "div",
    { class: "rt-legs" },
    h("h4", { class: "rt-legs-title muted", id, text: rt("legs") }),
    h(
      "ol",
      { class: "rt-legs-list", "aria-labelledby": id },
      roads.map((x) =>
        h(
          "li",
          { class: "rt-leg" },
          h("span", { class: "rt-leg-road", text: x.road }),
          h("span", { class: "rt-leg-dist num muted", text: fmtDistance(x.distance_m) }),
        ),
      ),
    ),
  );
}

/** Plain-text summary (copy button, « copier la réponse », Markdown export). */
export function routeText(w, markdown = false) {
  if (!w || w.type !== "route") return "";
  const lines = [
    `${placeName(w.from)} → ${placeName(w.to)} (${rt(`by.${w.mode}`)})`,
    `${rt("duration")} : ${fmtDuration(w.duration_s)}${w.estimated ? ` (${rt("note.bike", { kmh: w.speed_kmh || 15 })})` : ""}`,
    `${rt("distance")} : ${fmtDistance(w.distance_m)}`,
  ];
  const roads = legsOf(w);
  if (roads.length)
    lines.push(
      `${rt("legs")} : ${roads.map((x) => `${x.road} (${fmtDistance(x.distance_m)})`).join(", ")}`,
    );
  const src = `${rt("data")} : ${w.source?.label || ""}${w.license?.label ? ` (${w.license.label})` : ""}`;
  lines.push(
    markdown && safeUrl(w.source?.url || "") ? `[${src}](${w.source.url})` : src,
  );
  return lines
    .map((l) => (lang() === "en" ? l.replace(" : ", ": ") : l))
    .join("\n");
}

export function renderRoute(w) {
  if (!w || !w.from || !w.to) return null;
  const id = `w-route-${Math.random().toString(36).slice(2, 8)}`;
  const a = placeName(w.from);
  const b = placeName(w.to);
  const mode = MODES.includes(w.mode) ? w.mode : "car";
  const note = w.estimated
    ? rt("note.bike", { kmh: nf({ maximumFractionDigits: 0 }).format(w.speed_kmh || 15) })
    : w.auto_mode
      ? rt(mode === "pedestrian" ? "note.autoWalk" : "note.autoCar")
      : mode === "car"
        ? rt("note.car")
        : "";
  const map =
    mapFrameFn && w.map && MAP_SRC.test(String(w.map.src || ""))
      ? mapFrameFn(
          w,
          [
            { n: "A", lat: w.from.lat, lon: w.from.lon, name: a },
            { n: "B", lat: w.to.lat, lon: w.to.lon, name: b },
          ],
          null,
          {
            alt: rt("alt", { a, b, mode: rt(`by.${mode}`) }),
            line: Array.isArray(w.line) ? w.line : [],
          },
        )
      : null;
  const endRow = (key, p, pin) =>
    h(
      "div",
      { class: "rt-end" },
      h("span", { class: `rt-pin rt-pin-${pin}`, "aria-hidden": "true", text: pin }),
      h(
        "div",
        { class: "rt-end-text" },
        h("span", { class: "rt-end-label muted", text: rt(key) }),
        h("span", { class: "rt-end-name", text: placeName(p) }),
        p.address &&
          p.address !== p.name &&
          h("span", { class: "rt-end-addr muted", text: p.address }),
      ),
    );
  const version = String(w.graph_version || "");
  const date = /^\d{4}-\d{2}-\d{2}$/.test(version)
    ? new Intl.DateTimeFormat(locale(), { day: "numeric", month: "long", year: "numeric" }).format(
        new Date(`${version}T12:00:00Z`),
      )
    : "";
  return h(
    "section",
    {
      class: "widget widget-route od-card",
      "aria-labelledby": id,
      "data-widget": "route",
      "data-mode": mode,
    },
    h("h3", { class: "eyebrow widget-title", id, text: rt("title") }),
    h(
      "div",
      { class: "rt-head" },
      h("span", { class: "rt-mode-icon", "aria-hidden": "true" }, icon(MODE_ICON[mode])),
      h(
        "p",
        { class: "od-main rt-trip" },
        h("span", { text: a }),
        h("span", { class: "rt-arrow", "aria-hidden": "true", text: " → " }),
        h("span", { class: "sr-only", text: lang() === "en" ? " to " : " à " }),
        h("span", { text: b }),
      ),
      h("span", { class: "pill rt-mode", text: rt(`mode.${mode}`) }),
    ),
    h(
      "div",
      { class: "kpi-row rt-kpis" },
      tile(
        w.estimated ? `${rt("duration")} ≈` : rt("duration"),
        fmtDuration(w.duration_s),
        rt(`by.${mode}`),
        "rt-kpi-main",
      ),
      tile(
        rt("distance"),
        fmtDistance(w.distance_m),
        rt(mode === "car" ? "dist.road" : "dist.path"),
      ),
      w.straight_m != null && tile(rt("straight"), fmtDistance(w.straight_m), ""),
    ),
    note &&
      h(
        "p",
        { class: `rt-note ${w.estimated ? "is-estimate" : "muted"}` },
        w.estimated && icon("info"),
        h("span", { text: note }),
      ),
    map,
    h("div", { class: "rt-ends" }, endRow("from", w.from, "A"), endRow("to", w.to, "B")),
    legsList(w),
    h(
      "p",
      { class: "place-actions rt-actions" },
      w.osm && ext(w.osm, rt("osm")),
      button("btn-outline btn-small", "copy", rt("copy"), () =>
        copyText(routeText(w), rt("copied")),
      ),
    ),
    nextSteps(nextAsks(w)),
    h(
      "footer",
      { class: "widget-source od-source" },
      h("span", { text: `${rt("data")}${lang() === "en" ? ":" : " :"} ` }),
      ext(w.source?.url, w.source?.label || ""),
      w.license?.label && [" · ", ext(w.license.url, w.license.label)],
      date && [" · ", h("span", { text: rt("graph", { graph: "BD TOPO®", date }) })],
      map && [" · ", h("span", { text: `${rt("map")} ${w.attribution || "© OpenStreetMap contributors"}` })],
    ),
  );
}

export const ROUTE_RENDER = { route: renderRoute };
