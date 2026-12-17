// Rich result cards under an answer: places + static map, company, currency, weather, world clock, event (.ics).
// Data come from the server's `widgets` list (tool results and the user's own words, never model text).
// Built with h() only (text nodes, no innerHTML with data); positions set through CSSOM (CSP: no style attribute).
import {
  button,
  copyText,
  download,
  fmtNum,
  h,
  icon,
  state,
  t,
  toast,
} from "./core.js";
import { safeUrl } from "./markdown.js";
import { buildIcs, icsName } from "./ics.js";
import { MODULES, moduleText } from "./modules.js";
import { REPORT_MODULES, reportText } from "./research.js";
import { dataCardText, renderDataCard } from "./datakit.js"; // data analysis hook: the data card
import { OPENDATA_RENDER, opendataAsks, opendataText, useMapFrame } from "./opendata.js"; // open data
import { FINANCE_RENDER, quoteText } from "./finance.js"; // markets: the quote card
import { PLOT_RENDER, plotText } from "./plot.js"; // the scientific graph (plot_function)
import { DRAW_RENDER, drawText } from "./draw.js"; // Bird's drawings (draw_scene)
import { DIAGRAM_RENDER, diagramText } from "./diagram.js"; // diagrams (make_diagram)
import { QR_RENDER, qrText } from "./qr.js"; // QR codes (make_qr)
import { IMAGE_RENDER, imageText } from "./image-card.js"; // generated pictures (generate_image)
export { imageProgress } from "./image-card.js";
import { IMAGE_SET_RENDER, groupImages } from "./image-set.js"; // several pictures in one answer: one carousel
import { ROUTE_RENDER, routeAsks, routeText, useRouteMap } from "./route.js"; // road routes: the route card
import { IDENT_RENDER, identifierAsks, identifierText } from "./identifier.js"; // identifiers: the verification card
import { WATER_RENDER, waterAsks, waterText } from "./water.js"; // tap water: the sanitary-check card
import { LEDGER_RENDER, ledgerAsks, ledgerText } from "./ledger.js"; // « Mes comptes »: the FEC's accounts card
import { ENERGY_RENDER, energyAsks, energyText } from "./energy.js"; // the electricity mix now (energy_now)
import { AIR_RENDER, airAsks, airText } from "./air.js"; // the air and the pollens at a place (air_quality)
import { RISKS_RENDER, risksAsks, risksText } from "./risks.js"; // known risks of a French place (natural_risks)
import { DPE_RENDER, dpeAsks, dpeText } from "./dpe.js"; // energy labels of a commune or postcode (energy_label)
import { MEDICINE_RENDER, medicineAsks, medicineText } from "./medicine.js"; // a medicine's official record (find_medicine)
import { FUEL_RENDER, fuelAsks, fuelText } from "./fuel.js"; // the cheapest stations for a fuel near a place (fuel_prices)
import { SCHOOLS_RENDER, schoolsAsks, schoolsText } from "./schools.js"; // the schools of a commune (find_school)
import { DEMARCHE_RENDER, demarcheText } from "./demarche.js"; // Service-Public fiches: the « Fiche démarche » card
import { RECIPE_RENDER, recipeText } from "./recipe.js"; // recipes: the « Fiche recette » card (find_recipe)
import { BRIEF_RENDER, briefAsks, briefText, useBriefIcons } from "./brief.js"; // the morning brief card
import { CONNECTOR_RENDER, connectorAsks, connectorsText } from "./connectors.js"; // MCP connectors (connect_mcp)
import { TERMINAL_RENDER, terminalText } from "./terminal.js"; // the runs on Bird's remote computer
import { threadCards } from "./terminal-data.js"; // their console is never among the cards (it is in the details)
export { feedLive } from "./terminal.js"; // a running program's output, written in its console as it comes (app.js)
export { stepConsole } from "./terminal.js"; // the console of one run, opened from its step in the turn's details (turns.js)
import { TOOLDOWN_RENDER, unavailableText } from "./tooldown.js"; // a data source down: the calm card
import { ASK_USER_RENDER, askUserText } from "./ask-user.js"; // Bird's clarifying question (clarify.py)
import { RECALL_RENDER, recallText } from "./recall.js"; // the person's own past exchanges and notes (personal recall)
import { KNOWLEDGE_RENDER, knowledgeText } from "./knowledge-card.js"; // the passages of the person's documents
import { unknownTypes } from "./update-data.js"; // a card this page is too old to draw (a deployment since)

const OSM_COPYRIGHT = "https://www.openstreetmap.org/copyright";
const ODBL = "https://opendatacommons.org/licenses/odbl/";
const MAP_SRC =
  /^(\/api\/map\?t=[A-Za-z0-9_\-.]+|\/static\/demo\/[0-9a-f]{16}\.webp)$/;
const CLUSTER_MIN = 9; // pins on the map before close ones are grouped
const CLUSTER_R = 26; // px: pins closer than this to a group's first pin join it
const TEL = /^\+?[0-9 .()-]{6,20}$/;
const locale = () => (state.prefs.lang === "en" ? "en-GB" : "fr-FR");
// formatters are costly to build (≈ 0.3 ms each at 4x CPU): one per language and options, reused (a weather card
// built dozens of them, audit 4)
const fmts = new Map();
function memoFmt(Kind, o) {
  const key = `${Kind.name}|${locale()}|${JSON.stringify(o || {})}`;
  let f = fmts.get(key);
  if (!f) {
    if (fmts.size > 200) fmts.clear();
    fmts.set(key, (f = new Kind(locale(), o)));
  }
  return f;
}
const nf = (o) => memoFmt(Intl.NumberFormat, o);

// ------------------------------------------------------------------ Web-Mercator (mirrors birds/harness/geo.py)

export function worldXY(lat, lon, z) {
  const la = Math.max(-85.05112878, Math.min(85.05112878, lat));
  const scale = 256 * 2 ** z;
  const phi = (la * Math.PI) / 180;
  return [
    ((lon + 180) / 360) * scale,
    ((1 - Math.log(Math.tan(phi) + 1 / Math.cos(phi)) / Math.PI) / 2) * scale,
  ];
}

/** Position of a point in a w x h map centred on c at zoom z, in % of the frame (may be outside 0..100). */
export function pinPos(lat, lon, c, z, w = 640, h_ = 360) {
  const [cx, cy] = worldXY(c[0], c[1], z);
  const [x, y] = worldXY(lat, lon, z);
  return [((x - cx + w / 2) / w) * 100, ((y - cy + h_ / 2) / h_) * 100];
}

const ext = (href, label, cls = "widget-link", extra = {}) =>
  href &&
  h(
    "a",
    {
      class: cls,
      href,
      target: "_blank",
      rel: "noopener noreferrer",
      referrerpolicy: "no-referrer",
      ...extra,
    },
    h("span", { text: label }),
    icon("mail", "ext"),
  );

function fmtDist(m) {
  if (m === null || m === undefined) return "";
  return m < 1000
    ? `${nf({ maximumFractionDigits: 0 }).format(m)} m`
    : `${nf({ maximumFractionDigits: 1 }).format(m / 1000)} km`;
}

// find_places' query keywords (intents.KINDS) -> the OSM kind keys of the label tables
const KIND_ALIAS = {
  coworking: "coworking_space",
  bookshop: "books",
  "subway station": "subway_entrance",
};
const kindKey = (kind) =>
  KIND_ALIAS[kind] ||
  String(kind || "")
    .trim()
    .replace(/\s+/g, "_");

function kindLabel(kind) {
  const key = `place.kind.${kindKey(kind)}`;
  const v = t(key);
  return v === key ? String(kind || "").replace(/_/g, " ") : v;
}

/** "8 restaurants", "1 hôpital", "3 bornes de recharge": explicit plural forms, never a bare "+s". */
export function kindCount(kind, n) {
  const key = `place.kinds.${kindKey(kind)}`;
  const plural = t(key);
  const one = kindLabel(kind).toLocaleLowerCase(locale());
  if (n === 1) return `1 ${one}`;
  return `${nf({ maximumFractionDigits: 0 }).format(n)} ${plural === key ? one : plural}`;
}

// the cuisines said as an adjective (« chinoise »): in French they need their noun, « cuisine chinoise », never
// « Restaurant · chinoise » (audit 4); « pizza », « brasserie » are nouns of their own
const CUISINE_ADJ = new Set(("french italian chinese japanese indian thai vietnamese korean lebanese regional asian " +
  "mediterranean vegetarian vegan mexican greek spanish").split(" "));

export function detailLabel(detail) {
  // OSM "cuisine" values are lists like "chinese;asian": only the values with a translation are shown (free text
  // such as "cave a manger, epicerie de terroirs" or a description is in no known language: dropped)
  const [cuisine] = String(detail || "").split(" · ");
  const adj = [];
  const nouns = [];
  for (const c of cuisine.split(/[;,]/).map((x) => x.trim().toLowerCase()).filter(Boolean)) {
    const key = `cuisine.${c}`;
    const v = t(key);
    if (v !== key) (CUISINE_ADJ.has(c) ? adj : nouns).push(v);
  }
  return [adj.length ? t("cuisine.label", { list: adj.join(", ") }) : "", ...nouns].filter(Boolean).join(", ");
}

// ------------------------------------------------------------------ opening hours (a small subset of OSM syntax)

const OSM_DAYS = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"];

/** OSM opening_hours -> {today, rules: [[days, hours]]} in the UI language, or null (shown raw) when the value uses
 * syntax beyond "Mo-Fr 09:00-12:00,14:00-18:00; Sa 10:00-13:00; Su off; PH off; 24/7". ``day``: 0 = Monday. */
export function fmtHours(raw, day = (new Date().getDay() + 6) % 7) {
  const text = String(raw || "").trim();
  if (!text) return null;
  const names = t("hours.days").split(",");
  const clock = (hm) => {
    const [h, m] = hm.split(":").map(Number);
    if (state.prefs.lang === "en") return hm;
    if (h === 0 && m === 0) return t("hours.midnight");
    return m ? `${h} h ${String(m).padStart(2, "0")}` : `${h} h`;
  };
  const SPAN = /^([01]?\d|2[0-4]):([0-5]\d)\+?-([01]?\d|2[0-4]):([0-5]\d)\+?$/;
  if (text === "24/7")
    return {
      today: t("hours.always"),
      rules: [[t("hours.everyDay"), t("hours.always")]],
    };
  const rules = [];
  const byDay = new Array(7).fill(null);
  for (const part of text
    .split(";")
    .map((x) => x.trim())
    .filter(Boolean)) {
    const m =
      /^((?:(?:Mo|Tu|We|Th|Fr|Sa|Su|PH)(?:-(?:Mo|Tu|We|Th|Fr|Sa|Su))?)(?:,(?:Mo|Tu|We|Th|Fr|Sa|Su|PH)(?:-(?:Mo|Tu|We|Th|Fr|Sa|Su))?)*)?\s*(.*)$/.exec(
        part,
      );
    if (!m) return null;
    const daysSpec = m[1] || "Mo-Su";
    const rest = m[2].trim();
    let hours;
    if (/^(off|closed)$/i.test(rest)) hours = t("hours.closed");
    else {
      const spans = rest.split(",").map((x) => x.trim());
      if (!spans.length || !spans.every((x) => SPAN.test(x))) return null;
      hours = spans
        .map((x) => {
          const [, a, b, c, d] = SPAN.exec(x);
          return `${clock(`${a.padStart(2, "0")}:${b}`)} – ${clock(`${c.padStart(2, "0")}:${d}`)}`;
        })
        .join(", ");
    }
    const labels = [];
    for (const spec of daysSpec.split(",")) {
      if (spec === "PH") {
        labels.push(t("hours.holidays"));
        continue;
      }
      const [a, b] = spec.split("-").map((d) => OSM_DAYS.indexOf(d));
      const end = b === undefined ? a : b;
      for (let i = a; ; i = (i + 1) % 7) {
        byDay[i] = hours;
        if (i === end) break;
      }
      if (a === 0 && end === 6) labels.push(t("hours.everyDay"));
      else
        labels.push(b === undefined ? names[a] : `${names[a]}–${names[end]}`);
    }
    rules.push([labels.join(", "), hours]);
  }
  return { today: byDay[day] ?? (m0(text) ? t("hours.closed") : null), rules };
}
const m0 = (text) => /\b(Mo|Tu|We|Th|Fr|Sa|Su)\b/.test(text);

function hoursBlock(raw) {
  const got = fmtHours(raw);
  const colon = state.prefs.lang === "en" ? ": " : " : ";
  const label = h("span", { class: "muted", text: `${t("places.hours")} · ` });
  if (!got)
    return h("p", { class: "place-hours" }, label, h("span", { text: raw }));
  const single = got.rules.length === 1;
  const cap = (x) => x.charAt(0).toLocaleUpperCase(locale()) + x.slice(1);
  return h(
    "div",
    { class: "place-hours" },
    h(
      "p",
      null,
      label,
      h("span", {
        text: single
          ? `${cap(got.rules[0][0])}${colon}${got.rules[0][1]}`
          : `${cap(t("hours.today"))}${colon}${got.today ?? "—"}`,
      }),
    ),
    !single &&
      h(
        "details",
        { class: "place-hours-all" },
        h("summary", { text: t("hours.all") }),
        h(
          "ul",
          null,
          got.rules.map(([d, x]) => h("li", { text: `${cap(d)}${colon}${x}` })),
        ),
      ),
  );
}

function section(type, title, ...body) {
  const id = `w-${type}-${Math.random().toString(36).slice(2, 8)}`;
  return h(
    "section",
    {
      class: `widget widget-${type}`,
      "aria-labelledby": id,
      "data-widget": type,
    },
    h("h3", { class: "eyebrow widget-title", id, text: title }),
    ...body,
  );
}

function footer(...parts) {
  return h("footer", { class: "widget-source" }, ...parts);
}

/** The card's last line, the same anatomy as the open-data cards (opendata.js dataFooter): « Source : <source> ·
 * <licence> », both linked, then the card's own notes. */
function sourceFooter(w, fallback, ...extra) {
  return h(
    "footer",
    { class: "widget-source od-source" },
    h("span", { text: `${t("widget.source")}${state.prefs.lang === "en" ? ":" : " :"} ` }),
    ext(safeUrl(w.source?.url || ""), w.source?.label || fallback) || (w.source?.label || fallback),
    w.license?.label && [
      " · ",
      ext(safeUrl(w.license.url || ""), w.license.label) || w.license.label,
    ],
    ...extra.filter(Boolean).map((x) => [" · ", x]),
  );
}

// ------------------------------------------------------------------ pin declutter

const PIN = 26; // label size in CSS px (.map-pin, border-box)
const TAIL = 7; // .map-pin --tail: from the point to the label's bottom

/** Offsets [dx, dy] in px for pins whose labels would overlap: the first pin stays, the next ones try nearby
 * slots (right, left, up, diagonals, below the point, then farther). Rings ({ring: true}) never move but are
 * avoided. ``pts``: [{x, y, ring?}] in px (the point each pin marks). ``frame`` ({w, h} in px): a label never leaves
 * it (audit 4: at 360 px a pin of the top band was cut by the map's top edge); a point near the top tries the slots
 * below it first. */
export function declutter(pts, size = PIN, gap = 3, frame = null) {
  const step = size + gap;
  const below = size + TAIL + gap; // the label under its point instead of above
  const near = [[0, 0]];
  for (const k of [1, 2, 3])
    near.push(
      [k * step, 0], [-k * step, 0], [0, -k * step], [k * step, -k * step], [-k * step, -k * step],
      [k * step, k * step * 0.5], [-k * step, k * step * 0.5], [0, below + (k - 1) * step],
      [k * step, below], [-k * step, below],
    ); // prettier-ignore
  const downFirst = [...near].sort((a, b) => (b[1] > 0) - (a[1] > 0));
  const boxes = [];
  const hit = (cx, cy) =>
    boxes.some(([bx, by, r]) => Math.abs(bx - cx) < r && Math.abs(by - cy) < r);
  // the frame's own controls (zoom, full screen: ``frame.keep``, [x0, y0, x1, y1] boxes) are never under a label
  const clear = (cx, cy) =>
    !(frame?.keep || []).some(([x0, y0, x1, y1]) =>
      cx + size / 2 > x0 && cx - size / 2 < x1 && cy + size / 2 > y0 && cy - size / 2 < y1);
  const inside = (cx, cy) =>
    !frame ||
    (cx - size / 2 >= 0 && cx + size / 2 <= frame.w && cy - size / 2 >= 0 && cy + size / 2 <= frame.h && clear(cx, cy));
  for (const q of pts)
    if (q.ring) boxes.push([q.x, q.y, (size + 16) / 2 + gap]);
  return pts.map((q) => {
    if (q.ring) return [0, 0];
    const cy0 = q.y - TAIL - size / 2;
    const slots = frame && cy0 - size / 2 < 0 ? downFirst : near;
    for (const [dx, dy] of slots) {
      const cx = q.x + dx;
      const cy = cy0 + dy;
      if (inside(cx, cy) && !hit(cx, cy)) {
        boxes.push([cx, cy, size + gap]);
        return [dx, dy];
      }
    }
    // nowhere free: inside the frame all the same (an overlap reads better than a label cut by the edge)
    const [dx, dy] = slots.find(([x, y]) => inside(q.x + x, cy0 + y)) || [0, 0];
    boxes.push([q.x + dx, cy0 + dy, size + gap]);
    return [dx, dy];
  });
}

// ------------------------------------------------------------------ map frame (shared by places and company)

function mapFrame(w, places, center, opts = {}) {
  const m = w.map;
  if (!m || !MAP_SRC.test(String(m.src || ""))) return null;
  let dz = 0;
  // live maps: an @2x render (same area, zoom + 1, 1280 px) for dense screens and for a frame wider than 640 px,
  // so the map takes the card's whole width (UX audit 03/12/2026); a static map keeps its 640 px cap (no @2x)
  const frame = h("div", { class: `map-frame${m.static ? "" : " is-wide"}` });
  const srcset = (src) => (m.static ? null : `${src} 640w, ${src}&s=2 1280w`);
  const SIZES = "(max-width: 800px) 100vw, 800px";
  const img = h("img", {
    class: "map-img",
    src: m.src,
    srcset: srcset(m.src),
    sizes: m.static ? null : SIZES,
    width: String(m.w || 640),
    height: String(m.h || 360),
    alt: opts.alt || t("map.alt.one"),
    decoding: "async",
    referrerpolicy: "no-referrer",
  });
  img.addEventListener("error", () => {
    frame.classList.add("is-broken");
    img.hidden = true;
  });
  const pins = [];
  // a route (route.js): the tool's points drawn as one SVG path in the frame's percent space, under the pins
  const NS = "http://www.w3.org/2000/svg";
  const line = Array.isArray(opts.line) && opts.line.length > 1 ? opts.line : null;
  let lineSvg = null;
  const lineParts = [];
  if (line) {
    lineSvg = document.createElementNS(NS, "svg");
    for (const [k, v] of Object.entries({
      class: "map-line",
      viewBox: "0 0 100 100",
      preserveAspectRatio: "none",
      "aria-hidden": "true",
      focusable: "false",
    }))
      lineSvg.setAttribute(k, v);
    for (const cls of ["map-line-case", "map-line-path"]) {
      const p = document.createElementNS(NS, "path");
      p.setAttribute("class", cls);
      lineSvg.append(p);
      lineParts.push(p);
    }
  }
  const layer = h("div", { class: "map-pins", "aria-hidden": "true" });
  const addPin = (p, label, cls) => {
    const pin = h(
      "button",
      {
        class: `map-pin ${cls}`,
        type: "button",
        tabindex: "-1",
        "aria-hidden": "true",
        "data-n": String(p.n ?? ""),
      },
      h("span", { text: label }),
    );
    pin.addEventListener("click", () => opts.onPin?.(p));
    // a thin leader from the true point to a pin moved aside by declutter()
    const leader = h("span", { class: "map-leader", hidden: true });
    pins.push([pin, p, leader]);
    layer.append(leader, pin);
  };
  // the centre of a "near" search is a ring drawn under the numbered pins, not a pin of its own
  if (center) {
    const ring = h("span", { class: "map-center" });
    pins.push([ring, { ...center, n: "★" }, null]);
    layer.append(ring);
  }
  for (const p of places) addPin(p, String(p.n), "");
  // dense maps: pins that would overlap are drawn as one numbered group; a tap zooms in (or opens the list)
  const clusters = h("div", { class: "map-clusters" });
  layer.append(clusters);
  const group = (pts) => {
    clusters.replaceChildren();
    const solo = pts.filter((q) => !q.ring);
    if (solo.length < CLUSTER_MIN) return pts;
    const groups = [];
    for (const q of solo) {
      const g = groups.find((x) => Math.hypot(x.x - q.x, x.y - q.y) < CLUSTER_R);
      if (g) g.members.push(q);
      else groups.push({ x: q.x, y: q.y, members: [q] });
    }
    const out = pts.filter((q) => q.ring);
    for (const g of groups) {
      if (g.members.length < 3) {
        out.push(...g.members);
        continue;
      }
      const cx = g.members.reduce((s, q) => s + q.x, 0) / g.members.length;
      const cy = g.members.reduce((s, q) => s + q.y, 0) / g.members.length;
      for (const q of g.members) {
        q.pin.hidden = true;
        q.leader.hidden = true;
      }
      const ps = g.members.map((q) => q.p);
      const bubble = h(
        "button",
        {
          class: "map-cluster",
          type: "button",
          tabindex: "-1",
          "aria-hidden": "true",
          title: t("map.cluster", { n: ps.length, list: ps.map((p) => p.n).join(", ") }),
        },
        h("span", { text: String(ps.length) }),
      );
      bubble.style.setProperty("--x", `${((cx / (frame.clientWidth || 1)) * 100).toFixed(2)}%`);
      bubble.style.setProperty("--y", `${((cy / (frame.clientHeight || 1)) * 100).toFixed(2)}%`);
      bubble.addEventListener("click", () => {
        if (!m.static && dz < 3) zoom(1)();
        else opts.onCluster?.(ps);
      });
      clusters.append(bubble);
    }
    return out;
  };
  const place = () => {
    const z = (m.z || 15) + dz;
    const W = frame.clientWidth || 0;
    const H = frame.clientHeight || 0;
    if (line) {
      const d = line
        .map(([la, lo], i) => {
          const [x, y] = pinPos(la, lo, m.c, z, m.w || 640, m.h || 360);
          return `${i ? "L" : "M"}${x.toFixed(2)} ${y.toFixed(2)}`;
        })
        .join("");
      for (const p of lineParts) p.setAttribute("d", d);
    }
    const pts = [];
    for (const [pin, p, leader] of pins) {
      const [x, y] = pinPos(p.lat, p.lon, m.c, z, m.w || 640, m.h || 360);
      pin.style.setProperty("--x", `${x.toFixed(2)}%`);
      pin.style.setProperty("--y", `${y.toFixed(2)}%`);
      if (leader) {
        leader.style.setProperty("--x", `${x.toFixed(2)}%`);
        leader.style.setProperty("--y", `${y.toFixed(2)}%`);
      }
      pin.hidden = x < 1 || x > 99 || y < 2 || y > 98;
      if (!pin.hidden)
        pts.push({
          x: (x / 100) * W,
          y: (y / 100) * H,
          pin,
          leader,
          ring: !leader,
          p,
        });
    }
    pts.splice(0, pts.length, ...(W ? group(pts) : pts));
    // overlapping pins are fanned out (in CSS px, once the frame has a size), each with a leader to its point
    const box = (el) => (typeof el?.getBoundingClientRect === "function" ? el.getBoundingClientRect() : null);
    const fr = box(frame);
    const keep = fr
      ? [...frame.querySelectorAll(".map-zoom")].map(box).filter((r) => r?.width)
          .map((r) => [r.left - fr.left, r.top - fr.top, r.right - fr.left, r.bottom - fr.top])
      : [];
    const moves = W ? declutter(pts, PIN, 3, { w: W, h: H, keep }) : pts.map(() => [0, 0]);
    pts.forEach((q, i) => {
      if (q.ring) return;
      const [dx, dy] = moves[i];
      const moved = dx !== 0 || dy !== 0;
      q.pin.style.setProperty("--dx", `${dx}px`);
      q.pin.style.setProperty("--dy", `${dy}px`);
      q.pin.classList.toggle("is-moved", moved);
      q.leader.hidden = !moved;
      if (moved) {
        // from the point to the bottom of the moved label (TAIL above the point, plus the move)
        const lx = dx;
        const ly = dy - TAIL;
        q.leader.style.setProperty(
          "--len",
          `${Math.hypot(lx, ly).toFixed(1)}px`,
        );
        q.leader.style.setProperty(
          "--angle",
          `${Math.atan2(ly, lx).toFixed(4)}rad`,
        );
      }
    });
  };
  place();
  if (typeof ResizeObserver === "function")
    new ResizeObserver(place).observe(frame);
  // zoom: the new image is loaded first, then swapped with the pins in one go (they never sit on the old image)
  let pending = null;
  const zoom = (step) => () => {
    const next = Math.max(-2, Math.min(3, dz + step));
    if (next === dz) return;
    const src = `${m.src}${next ? `&dz=${next}` : ""}`;
    const pre = new Image();
    if (srcset(src)) {
      pre.sizes = SIZES;
      pre.srcset = srcset(src);
    }
    pending = pre;
    frame.classList.add("is-loading");
    frame.setAttribute("aria-busy", "true");
    const done = (okay) => {
      if (pending !== pre) return; // a later click won
      pending = null;
      frame.classList.remove("is-loading");
      frame.setAttribute("aria-busy", "false");
      if (!okay) {
        toast(t("map.unavailable"), "error");
        return;
      }
      dz = next;
      frame.classList.remove("is-broken");
      img.hidden = false;
      img.src = src;
      img.srcset = srcset(src) || "";
      place();
      zin.disabled = dz >= 3;
      zout.disabled = dz <= -2;
    };
    pre.onload = () => done(true);
    pre.onerror = () => done(false);
    pre.src = src;
  };
  const zin = button("btn-icon map-zoom-in", "plus", t("map.zoomIn"), zoom(1));
  const zout = button(
    "btn-icon map-zoom-out",
    "minus",
    t("map.zoomOut"),
    zoom(-1),
  );
  // native append() would print `false` as a text node: falsy children are filtered first (h() does it itself)
  const children = [
    img,
    lineSvg,
    layer,
    // the tiles did not load: the pins stay where they are (their places come from the tool, not the image), with
    // « Carte indisponible » and one way out, « Réessayer » (audit 4: an empty box with live zoom buttons)
    h("div", { class: "map-unavailable" },
      h("span", { text: t("map.unavailable") }),
      button("btn-outline btn-small map-retry", "retry", t("turn.retry"), () => {
        frame.classList.remove("is-broken");
        img.hidden = false;
        const src = img.src;
        img.removeAttribute("src");
        img.src = src;
      }),
    ), // prettier-ignore
    h(
      "a",
      {
        class: "map-attr",
        href: OSM_COPYRIGHT,
        target: "_blank",
        rel: "noopener noreferrer",
        referrerpolicy: "no-referrer",
      },
      h("span", { text: w.attribution || "© OpenStreetMap contributors" }),
    ),
    (!m.static || opts.onFull) &&
      h(
        "div",
        { class: "map-zoom" },
        !m.static && zin,
        !m.static && zout,
        opts.onFull && button("btn-icon map-full", "expand", t("map.full"), () => opts.onFull()),
      ),
  ];
  frame.append(...children.filter(Boolean));
  frame._pins = pins;
  frame._place = place;
  return frame;
}

function linkPins(frame, list) {
  if (!frame) return;
  const pinFor = (n) =>
    frame._pins.find(([, p]) => String(p.n) === String(n))?.[0];
  for (const li of list.querySelectorAll("[data-n]")) {
    const on = () => pinFor(li.dataset.n)?.classList.add("is-active");
    const off = () => pinFor(li.dataset.n)?.classList.remove("is-active");
    li.addEventListener("mouseenter", on);
    li.addEventListener("mouseleave", off);
    li.addEventListener("focusin", on);
    li.addEventListener("focusout", off);
  }
}

// ------------------------------------------------------------------ places

const LIST_MAX = 25; // tools/places.py MAX_LIST
const MAX_CARDS = 8;

function placeCard(p, mode, uidPrefix, leg = null, from = "") {
  const meta = [
    p.kind && kindLabel(p.kind),
    p.detail && detailLabel(p.detail),
    mode !== "list" && mode !== "where" && fmtDist(p.distance_m),
    leg && t("places.leg", { d: fmtDist(leg.m), n: leg.a }),
  ].filter(Boolean);
  const site = safeUrl(p.website || "");
  const tel = TEL.test(String(p.phone || ""))
    ? `tel:${String(p.phone).replace(/[^+0-9]/g, "")}`
    : null;
  const address = p.address && p.address !== p.name ? p.address : "";
  const copy = p.address || p.name;
  return h(
    "li",
    {
      class: "place-card",
      id: `${uidPrefix}-${p.n}`,
      "data-n": String(p.n),
      tabindex: "-1",
    },
    h("span", { class: "place-n", "aria-hidden": "true", text: String(p.n) }),
    h(
      "div",
      { class: "place-body" },
      h("h4", { class: "place-name", text: p.name }),
      meta.length > 0 &&
        h("p", { class: "place-meta", text: meta.join(" · ") }),
      address && h("p", { class: "place-address", text: address }),
      p.hours && hoursBlock(p.hours),
      placeActions(p, from, { copy, site, tel }),
    ),
  );
}

/** The ask that draws the route card in Bird (route_travel), from the place the search was made around: on foot up
 * to 2,5 km, else by car. The destination carries its address so the geocoder finds THIS place. */
export function placeRouteAsk(p, from) {
  if (!from || !p?.name) return "";
  const place = p.address && p.address !== p.name ? `${p.name} (${p.address})` : p.name;
  // « au Train Bleu », « aux Deux Magots », « à La Coupole »: never « à Le … »
  const to = state.prefs.lang === "en" ? `to ${place}`
    : /^les\s/i.test(place) ? `aux ${place.slice(4)}`
    : /^le\s/i.test(place) ? `au ${place.slice(3)}`
    : `à ${place}`;
  // « de Gare de Lyon », « du Havre », « des Halles »: never « de Le … »
  const src = state.prefs.lang === "en" ? from
    : /^les\s/i.test(from) ? `des ${from.slice(4)}`
    : /^le\s/i.test(from) ? `du ${from.slice(3)}`
    : `de ${from}`;
  const walk = !(Number(p.distance_m) > 2500);
  return t(walk ? "places.ask.walk" : "places.ask.drive", { from: src, to });
}

/** One primary action per place (« Itinéraire »: Bird's own route card when the search had a centre, else the
 * routing site), the rest (copy, OpenStreetMap, site, call, Wikipédia) behind « ⋯ »: a few elements, never a row of
 * five links per place (twelve stacked pills on a phone). */
function placeActions(p, from, { copy, site, tel }) {
  const ask = placeRouteAsk(p, from);
  const primary = ask
    ? h(
        "button",
        {
          type: "button",
          class: "btn btn-outline btn-small place-route-btn",
          "data-act": "place-route",
          "aria-label": t("places.route.aria", { name: p.name }),
          onclick: () => document.dispatchEvent(new CustomEvent("bird:ask", { detail: ask })),
        },
        icon(Number(p.distance_m) > 2500 ? "car" : "walk"),
        h("span", { text: t("places.route") }),
      )
    : ext(safeUrl(p.directions || ""), t("places.route"), "btn btn-outline btn-small");
  const more = [
    h(
      "button",
      { class: "widget-link place-copy", type: "button", onclick: () => copyText(copy, t("places.copied")) },
      h("span", { text: t("places.copy") }),
    ),
    ask && ext(safeUrl(p.directions || ""), t("places.routeOsmShort")),
    ext(safeUrl(p.osm || ""), t("places.osm"), "widget-link", { title: t("widget.openOsm") }),
    site && ext(site, t("places.site")),
    tel && h("a", { class: "widget-link", href: tel }, h("span", { text: t("places.call") })),
    ext(safeUrl(p.wiki || ""), "Wikipédia"),
  ].filter(Boolean);
  return h("div", { class: "place-actions place-actions-row" }, primary, placeMenu(p, more));
}

/** The « ⋯ » menu of a place: a <details> that behaves as a menu, closed by Escape (focus back on « ⋯ »), by a
 * click or a tap outside it, and once one of its actions is used. */
export function placeMenu(p, items) {
  const summary = h(
    "summary",
    { class: "btn btn-ghost btn-small place-menu-btn", "aria-label": t("places.moreActions", { name: p.name }) },
    icon("more"),
  );
  const menu = h("details", { class: "place-menu" }, summary, h("div", { class: "place-menu-list" }, items));
  const outside = (e) => {
    if (!menu.contains(e.target)) menu.open = false;
  };
  menu.addEventListener("toggle", () => {
    if (menu.open) document.addEventListener("pointerdown", outside, true);
    else document.removeEventListener("pointerdown", outside, true);
  });
  menu.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !menu.open) return;
    e.stopPropagation(); // the menu only: a full-screen map around it stays open
    menu.open = false;
    summary.focus();
  });
  // an action used (copied, opened in a new tab): the menu has done its job
  menu.addEventListener("click", (e) => {
    if (e.target?.closest?.(".place-menu-list a, .place-menu-list button")) menu.open = false;
  });
  return menu;
}

function placesTitle(w) {
  const n = (w.places || []).length;
  if (w.mode === "near" && w.center) {
    // "8 restaurants · autour de : Gare de Lyon": no article to guess before the place's name
    const [count, ...kinds] = kindCount(w.query, n).split(" ");
    return t("places.title.near", {
      n: count,
      kinds: kinds.join(" "),
      near: w.center.name,
    });
  }
  if (w.mode === "route" && w.center)
    return t("places.title.route", {
      a: w.center.name,
      b: w.places[1]?.name || "",
    });
  if (w.mode === "list")
    return n > 1 ? t("places.title.listN", { n }) : t("places.title.list");
  return t("places.title.where", { q: w.places?.[0]?.name || w.query });
}

/** "1 → 3 → 2 → 4": the visit order of a list (card numbers). */
export function orderLine(order) {
  return (order || []).map(String).join(" → ");
}

function planBlock(w, prefix) {
  if (w.mode !== "list" || !w.plan || !(w.legs || []).length) return null;
  const total = fmtDist(w.total_m);
  const head =
    w.plan === "order"
      ? h(
          "p",
          { class: "place-plan-line" },
          h("strong", { text: `${t("places.order")} · ` }),
          h("span", {
            class: "place-plan-seq",
            text: t("places.orderLine", { seq: orderLine(w.order), d: total }),
          }),
        )
      : h(
          "p",
          { class: "place-plan-line" },
          h("strong", { text: `${t("places.legs")} · ` }),
          h("span", {
            text: w.legs
              .map((x) => `${x.a}–${x.b} ${fmtDist(x.m)}`)
              .join(" · "),
          }),
        );
  const matrix =
    Array.isArray(w.matrix) &&
    w.matrix.length > 2 &&
    h(
      "details",
      { class: "place-matrix" },
      h("summary", { text: t("places.matrix") }),
      h(
        "div",
        { class: "place-matrix-scroll" },
        h(
          "table",
          null,
          h(
            "thead",
            null,
            h(
              "tr",
              null,
              h("th", { scope: "col", text: "" }),
              w.matrix.map((_, j) =>
                h("th", { scope: "col", text: String(j + 1) }),
              ),
            ),
          ),
          h(
            "tbody",
            null,
            w.matrix.map((row, i) =>
              h(
                "tr",
                null,
                h("th", { scope: "row", text: String(i + 1) }),
                row.map((m, j) =>
                  h("td", { text: i === j ? "—" : fmtDist(m) }),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  return h(
    "div",
    { class: "place-plan", id: `${prefix}-plan` },
    head,
    matrix,
    ext(
      safeUrl(w.itinerary || ""),
      t("places.itinerary"),
      "btn btn-outline btn-small",
    ),
  );
}

// the places of a list that are not on the map, each kind said for what it is: not found (the provider answered
// with nothing), not checked (the map service failed or was busy: never shown as « not found ») or not shown
// (past the 25 places or the size of one card)
const LEFT_OUT = [
  ["missing", "places.missing"],
  ["unchecked", "places.unchecked"],
  ["not_shown", "places.notShown"],
];

function missingLine(w) {
  const lines = LEFT_OUT.map(([field, key]) => {
    const names = (w[field] || []).map(String).filter(Boolean);
    if (!names.length) return null;
    return h(
      "p",
      { class: "place-missing", role: "note" },
      icon("alert"),
      h("span", {
        text: t(names.length === 1 ? `${key}.one` : `${key}.many`, {
          n: names.length,
          list: names.join(" ; "),
        }),
      }),
    );
  }).filter(Boolean);
  return lines.length ? lines : null;
}

function renderPlaces(w, turn) {
  const max = w.mode === "list" ? LIST_MAX : MAX_CARDS;
  const places = (w.places || [])
    .filter((p) => Number.isFinite(p.lat) && Number.isFinite(p.lon))
    .slice(0, max);
  if (!places.length) return null;
  const prefix = `pl-${turn.id}-${Math.random().toString(36).slice(2, 6)}`;
  const shown = w.mode === "list" ? 5 : 3;
  let sec = null;
  let cards = [];
  let open = false;
  let more = null;
  const showAll = (on) => {
    open = on;
    cards.forEach(
      (c, i) => (c.hidden = !open && i >= shown && cards.length > shown + 1),
    );
    if (more) {
      more.setAttribute("aria-expanded", String(open));
      more.querySelector(".btn-label").textContent = moreLabel();
      more.classList.toggle("is-open", open);
    }
  };
  const focusCard = (p) => {
    const card = document.getElementById(`${prefix}-${p.n}`);
    if (!card) return;
    if (card.hidden) showAll(true);
    card.scrollIntoView({
      block: "nearest",
      behavior: matchMedia("(prefers-reduced-motion: reduce)").matches
        ? "auto"
        : "smooth",
    });
    card.focus({ preventScroll: true });
    card.classList.add("is-cited");
    window.setTimeout(() => card.classList.remove("is-cited"), 1600);
  };
  const center = w.mode === "near" && w.center ? w.center : null;
  const alt =
    w.mode === "near" && w.center
      ? t("map.alt", { n: places.length, near: w.center.name })
      : t("map.alt.list", { names: places.map((p) => p.name).join(", ") });
  const frame = mapFrame(w, places, center, {
    alt,
    onPin: focusCard,
    onCluster: (members) => focusCard(members[0]),
    onFull: () => toggleFull(),
  });
  // a planned list (« dans quel ordre les visiter ») is listed in its visit order, each card with its leg
  const byN = new Map(places.map((p) => [p.n, p]));
  const legTo = new Map((w.legs || []).map((x) => [x.b, x]));
  const ordered =
    w.mode === "list" && w.plan === "order" && Array.isArray(w.order)
      ? w.order.map((n) => byN.get(n)).filter(Boolean)
      : places;
  // « autour de » a place: each place's « Itinéraire » asks Bird for the route from there
  const from = w.mode === "near" ? String(w.center?.name || w.near || "") : "";
  cards = ordered.map((p) => placeCard(p, w.mode, prefix, legTo.get(p.n), from));
  const list = h(
    "ol",
    { class: "place-list", "aria-label": placesTitle(w), id: `${prefix}-list` },
    cards,
  );
  const hiddenN = Math.max(0, cards.length - shown);
  const moreLabel = () =>
    open ? t("places.less") : t("places.more", { n: hiddenN });
  // a toggle, not a self-removing button: keyboard focus never drops to <body>
  if (cards.length > shown + 1)
    more = button(
      "btn-outline btn-small place-more",
      "down",
      moreLabel(),
      () => {
        showAll(!open);
        if (open) cards[shown].focus();
      },
      { "aria-expanded": "false", "aria-controls": `${prefix}-list` },
    );
  showAll(false);
  linkPins(frame, list);
  const first = places[0];
  const osmAll = safeUrl(
    center
      ? `https://www.openstreetmap.org/?mlat=${center.lat}&mlon=${center.lon}#map=16/${center.lat}/${center.lon}`
      : first.osm || "",
  );
  // « Vous pensiez à Boulogne-sur-Mer ? »: other towns of the name asked, each a ready ask in the conversation's
  // language (written by the server, places.py)
  const alts = (w.alternatives || []).filter((a) => a && a.ask);
  const others =
    alts.length > 0 &&
    h(
      "p",
      { class: "place-route place-alts" },
      w.alt_lead && h("span", { text: String(w.alt_lead) }),
      alts.map((a) =>
        button("btn-outline btn-small", "search", String(a.name || a.ask), () =>
          document.dispatchEvent(new CustomEvent("bird:ask", { detail: String(a.ask) })),
        ),
      ),
    );
  const route =
    w.mode === "route" &&
    h(
      "p",
      { class: "place-route" },
      h("span", { text: t("places.crow", { d: fmtDist(w.distance_m) }) }),
      ext(
        safeUrl(w.directions || ""),
        t("places.routeOsm"),
        "btn btn-primary btn-small",
      ),
    );
  // full screen: the map and its list fill the window (the list is a bottom sheet on a phone); Escape closes
  let back = null;
  const close = button(
    "btn-icon map-full-close",
    "cross",
    t("map.fullClose"),
    () => toggleFull(false),
  );
  // a modal: Escape closes, Tab wraps inside it, and the page behind is inert (keyboard and screen readers)
  let inerted = [];
  const onKey = (e) => {
    if (e.key === "Escape") {
      e.stopPropagation();
      toggleFull(false);
    } else if (e.key === "Tab") {
      const all = focusables(sec);
      if (!all.length) return;
      const first = all[0];
      const last = all[all.length - 1];
      const inside = sec.contains(document.activeElement);
      if (e.shiftKey && (!inside || document.activeElement === first)) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && (!inside || document.activeElement === last)) {
        e.preventDefault();
        first.focus();
      }
    }
  };
  // the turn is redrawn while the model writes: what it adds next to the card is not inert yet, focus comes back
  const onFocus = (e) => {
    if (!sec.contains(e.target)) close.focus({ preventScroll: true });
  };
  function toggleFull(force) {
    const on = force ?? !sec.classList.contains("is-full");
    if (on === sec.classList.contains("is-full")) return;
    sec.classList.toggle("is-full", on);
    document.documentElement.classList.toggle("has-map-full", on);
    if (on) {
      back = document.activeElement;
      sec.setAttribute("role", "dialog");
      sec.setAttribute("aria-modal", "true");
      document.addEventListener("keydown", onKey, true);
      document.addEventListener("focusin", onFocus, true);
      inerted = inertAround(sec);
      showAll(true);
      close.focus({ preventScroll: true });
    } else {
      sec.removeAttribute("role");
      sec.removeAttribute("aria-modal");
      document.removeEventListener("keydown", onKey, true);
      document.removeEventListener("focusin", onFocus, true);
      for (const el of inerted) el.inert = false;
      inerted = [];
      showAll(false);
      // the button that opened it may be gone (the card was drawn again): this card's own button then
      (back?.isConnected ? back : sec.querySelector(".map-full"))?.focus?.({
        preventScroll: true,
      });
    }
    frame?._place?.();
  }
  const itinerary =
    w.mode === "list" && !w.plan && places.length >= 2
      ? ext(safeUrl(w.itinerary || ""), t("places.itinerary"))
      : null;
  sec = section(
    "places",
    placesTitle(w),
    close,
    h(
      "div",
      { class: "widget-head-links" },
      ext(osmAll, t("widget.openOsm")),
      itinerary, // side by side with a gap, no « · » left dangling when the second link wraps on a phone
    ),
    frame,
    route,
    others,
    planBlock(w, prefix),
    missingLine(w),
    h("div", { class: "place-sheet" }, list, more),
    h(
      "footer",
      { class: "widget-source od-source" },
      ext(safeUrl(OSM_COPYRIGHT), t("places.attr.osm")),
      // « (ODbL) » never cut after its « ( » on a phone (audit 4)
      h("span", { class: "nowrap" }, " (", ext(safeUrl(w.license?.url || ODBL), w.license?.label || "ODbL"), ")"),
      " · ",
      ext(
        safeUrl(first.source?.url || ""),
        w.provider === "ban"
          ? "Base Adresse Nationale"
          : w.provider === "photon"
            ? "Photon"
            : w.provider === "overpass"
              ? "Overpass API"
              : "Nominatim",
      ),
      // the address register's own licence (Licence Ouverte 2.0), named like every source of a card
      w.provider_license?.label &&
        h("span", { class: "nowrap" }, " (", ext(safeUrl(w.provider_license.url || ""), w.provider_license.label), ")"),
      w.mode === "near" &&
        h("span", { class: "muted", text: ` — ${t("places.incomplete")}` }),
    ),
  );
  sec._full = toggleFull; // turns.js: a card drawn again hands its full screen over (moveFull)
  // turns.js, after each redraw of the turn: what was drawn next to an open card is made inert too, and a focus
  // lost when the card was moved in the page comes back to it
  sec._reinert = () => {
    if (!sec.classList.contains("is-full")) return;
    for (const el of inerted) el.inert = false;
    inerted = inertAround(sec);
    // the turn may be drawn before it is put back in the page: the focus is checked once it is there
    requestAnimationFrame(() => {
      if (sec.classList.contains("is-full") && !sec.contains(document.activeElement))
        close.focus({ preventScroll: true });
    });
  };
  return sec;
}

// a <details>'s own <summary> is a tab stop too (the places' « ⋯ » menus): without it Tab left the full-screen map
export const FOCUSABLE =
  'a[href],button:not([disabled]),input:not([disabled]),select,textarea,details > summary:first-of-type,[tabindex]:not([tabindex="-1"])';

/** Tab stops inside ``root``, in order. What a closed <details> holds is no stop (Chromium still gives it boxes):
 *  only its summary is. */
export function focusables(root) {
  return [...root.querySelectorAll(FOCUSABLE)].filter(
    (el) =>
      !el.closest("[hidden],[inert]") &&
      !inClosedDetails(el) &&
      el.getClientRects().length,
  );
}
function inClosedDetails(el) {
  for (let d = el.parentElement?.closest("details"); d; d = d.parentElement?.closest("details"))
    if (!d.open && !(el.matches("summary") && el.parentElement === d)) return true;
  return false;
}

/** Make everything but ``el`` and its ancestors inert; returns what was changed (to undo it). */
function inertAround(el) {
  const out = [];
  for (let n = el; n && n.parentElement && n !== document.body; n = n.parentElement) {
    for (const sib of n.parentElement.children) {
      if (sib === n || sib.inert || sib.tagName === "SCRIPT") continue;
      sib.inert = true;
      out.push(sib);
    }
  }
  return out;
}

/** A card list drawn again (the answer's cards replace the early ones): a map open in full screen in ``old`` is
 * closed there, so the page is never left locked, and opened on the same card of ``next``. */
export function moveFull(old, next) {
  const cards = (root) => [...(root?.querySelectorAll?.(".widget-places") || [])];
  const i = cards(old).findIndex((s) => s.classList.contains("is-full"));
  if (i < 0) return;
  cards(old)[i]._full?.(false);
  const target = cards(next)[i];
  if (target?._full) requestAnimationFrame(() => target.isConnected && target._full(true));
}

// ------------------------------------------------------------------ company

/** "383 474 814" (SIREN), "383 474 814 00100" (SIRET): the groups used by the register. */
export function fmtSiren(v) {
  const d = String(v || "");
  if (/^\d{9}$/.test(d))
    return `${d.slice(0, 3)} ${d.slice(3, 6)} ${d.slice(6)}`;
  if (/^\d{14}$/.test(d))
    return `${d.slice(0, 3)} ${d.slice(3, 6)} ${d.slice(6, 9)} ${d.slice(9)}`;
  return d;
}

function renderCompany(w) {
  const official = safeUrl(w.source?.url || "");
  if (w.public === false)
    return section(
      "company",
      t("company.title"),
      h("p", { class: "widget-note", text: t("company.nonPublic") }),
      footer(ext(official, t("company.official"))),
    );
  const siren = String(w.siren || "");
  const sirenFmt = fmtSiren(siren);
  const fmtDate = (d) => {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(d || ""));
    return m
      ? new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])).toLocaleDateString(
          locale(),
          { timeZone: "UTC", day: "numeric", month: "long", year: "numeric" },
        )
      : "";
  };
  const rows = [
    [
      "company.siren",
      h(
        "span",
        { class: "num-row" },
        h("span", { class: "num", text: sirenFmt }),
        button("btn-icon btn-small", "copy", t("company.copySiren"), () =>
          copyText(siren),
        ),
      ),
    ],
    w.siret && [
      "company.siret",
      h("span", { class: "num", text: fmtSiren(w.siret) }),
    ],
    w.legal_form && ["company.legalForm", w.legal_form],
    w.naf && [
      "company.activity",
      w.naf_label ? `${w.naf_label} (NAF ${w.naf})` : `NAF ${w.naf}`,
    ],
    w.staff && ["company.staff", w.staff],
    w.created && ["company.created", fmtDate(w.created)],
    (w.address || w.commune) && ["company.address", w.address || w.commune],
  ].filter(Boolean);
  const money = (v) =>
    nf({
      notation: "compact",
      maximumFractionDigits: 1,
      style: "currency",
      currency: "EUR",
    }).format(v);
  const fin = w.finances;
  const tiles =
    fin &&
    h(
      "div",
      { class: "kpi-row" },
      fin.revenue != null &&
        h(
          "div",
          { class: "kpi" },
          h("span", {
            class: "kpi-label",
            text: t("company.revenue", { year: fin.year }),
          }),
          h("span", { class: "kpi-value num", text: money(fin.revenue) }),
        ),
      fin.net_income != null &&
        h(
          "div",
          { class: "kpi" },
          h("span", {
            class: "kpi-label",
            text: t("company.netIncome", { year: fin.year }),
          }),
          h("span", { class: "kpi-value num", text: money(fin.net_income) }),
        ),
    );
  const pin =
    w.lat != null && !w.natural_person
      ? [{ n: 1, lat: w.lat, lon: w.lon, name: w.name }]
      : [];
  const frame = pin.length
    ? mapFrame(w, pin, null, { alt: t("map.alt.company", { name: w.name }) })
    : null;
  const closed = w.status === "closed";
  return section(
    "company",
    t("company.title"),
    h(
      "div",
      { class: "company-head" },
      h(
        "p",
        { class: "company-name" },
        h("strong", { text: w.name }),
        w.sigle && h("span", { class: "muted", text: ` (${w.sigle})` }),
      ),
      h("span", {
        class: `pill ${closed ? "pill-closed" : "pill-active"}`,
        text: closed
          ? t("company.closed", { date: fmtDate(w.closed_on) })
          : t("company.active"),
      }),
    ),
    w.natural_person &&
      h("p", { class: "widget-note", text: t("company.naturalPerson") }),
    h(
      "dl",
      { class: "kv company-kv" },
      rows.map(([k, v]) =>
        h("div", null, h("dt", { text: t(k) }), h("dd", null, v)),
      ),
    ),
    tiles,
    frame,
    (w.candidates || []).length > 1 &&
      h(
        "div",
        { class: "company-candidates" },
        h("p", { class: "muted", text: t("company.pick") }),
        h(
          "ul",
          null,
          w.candidates.map((c) => {
            const shown = String(c.siren) === siren;
            const label = [c.name, fmtSiren(c.siren), c.commune]
              .filter(Boolean)
              .join(" · ");
            return h(
              "li",
              shown ? { "aria-current": "true", class: "is-current" } : null,
              shown
                ? [
                    h("span", { text: label }),
                    h("span", { class: "pill", text: t("company.shown") }),
                  ]
                : /^\d{9}$/.test(String(c.siren))
                  ? // a namesake opens ITS card in the chat (a new turn), never a page outside Bird
                    h(
                      "button",
                      {
                        type: "button",
                        class: "company-pick",
                        "data-act": "company-pick",
                        "aria-label": t("company.open", { label }),
                        onclick: () =>
                          document.dispatchEvent(
                            new CustomEvent("bird:ask", { detail: t("company.ask.siren", { siren: c.siren }) }),
                          ),
                      },
                      h("span", { text: label }),
                    )
                  : h("span", { text: label }),
            );
          }),
        ),
      ),
    // one style for the card's actions; the map above already opens OpenStreetMap (no « Carte » repeating it)
    h(
      "p",
      { class: "place-actions" },
      ext(official, t("company.official"), "btn btn-outline btn-small"),
      ext(safeUrl(w.directors_url || ""), t("company.directors"), "btn btn-outline btn-small"),
    ),
    sourceFooter(w, "Annuaire des entreprises", h("span", { class: "muted", text: t("company.check") })),
  );
}

// ------------------------------------------------------------------ currency

function renderFx(w) {
  let from = w.from;
  let to = w.to;
  let rate = Number(w.rate);
  if (!(rate > 0)) return null;
  const money = (v, cur) => {
    try {
      return nf({
        style: "currency",
        currency: cur,
        maximumFractionDigits: v < 10 ? 4 : 2,
      }).format(v);
    } catch {
      return `${nf({ maximumFractionDigits: 2 }).format(v)} ${cur}`;
    }
  };
  const input = h("input", {
    class: "fx-amount",
    type: "number",
    min: "0",
    step: "any",
    inputmode: "decimal",
    value: String(w.amount ?? 1),
    "aria-label": t("fx.amount"),
  });
  const curLabel = h("span", { class: "fx-cur", text: from });
  const result = h("output", { class: "fx-result num", "aria-live": "polite" });
  const inverse = h("p", { class: "fx-inverse muted num" });
  const paint = () => {
    const raw = String(input.value).trim().replace(",", ".");
    const amount = Number(raw);
    curLabel.textContent = from;
    // empty, negative or not a number: no figure at all rather than "0,00 €" or "-4,55 €"
    result.textContent =
      raw === "" || !Number.isFinite(amount) || amount < 0
        ? "—"
        : money(amount * rate, to);
    inverse.textContent = `1 ${from} = ${nf({ maximumFractionDigits: 4 }).format(rate)} ${to} · 1 ${to} = ${nf({ maximumFractionDigits: 4 }).format(1 / rate)} ${from}`;
  };
  input.addEventListener("input", paint);
  const swap = button(
    "btn-outline btn-small fx-swap",
    "swap",
    t("fx.swap"),
    () => {
      [from, to, rate] = [to, from, 1 / rate];
      paint();
    },
  );
  paint();
  const date = /^\d{4}-\d{2}-\d{2}$/.test(String(w.date))
    ? new Date(`${w.date}T12:00:00Z`).toLocaleDateString(locale(), {
        day: "numeric",
        month: "long",
        year: "numeric",
      })
    : "";
  return section(
    "fx",
    t("fx.title"),
    h(
      "div",
      { class: "fx-row" },
      h("label", { class: "fx-in" }, input, curLabel),
      h("span", { class: "fx-eq", "aria-hidden": "true", text: "=" }),
      result,
    ),
    inverse,
    h("p", { class: "place-actions" }, swap),
    sourceFooter(w, "BCE", h("span", { text: t("fx.reference", { date }) })),
  );
}

// ------------------------------------------------------------------ event

/** The event card's chips for the fields as they are now: [["warn" | "info", label], ...]. */
export { placesTitle };

export function eventChips(f, holidays = {}, warnings = []) {
  const out = [];
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(f.date || ""));
  if (m) {
    const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
    const known = warnings.find(
      (x) => x.kind === "holiday" && x.date === f.date,
    );
    const name = holidays[f.date] || known?.label;
    if (name) out.push(["warn", t("event.holiday", { name })]);
    const wd = d.getUTCDay();
    if (wd === 0 || wd === 6)
      out.push([
        "warn",
        t("event.weekend", {
          day: d.toLocaleDateString(locale(), {
            weekday: "long",
            timeZone: "UTC",
          }),
        }),
      ]);
  }
  if (!f.start) out.push(["info", t("event.allDay")]);
  else if (f.assumedEnd || !f.end)
    out.push(["info", t("event.defaultDuration")]);
  return out;
}

function renderEvent(w) {
  const m = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/.exec(String(w.start || ""));
  const e = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/.exec(String(w.end || ""));
  if (!m || !e) return null;
  const tz = String(w.tz || "Europe/Paris");
  const field = (key, el) =>
    h(
      "label",
      { class: `ev-field ev-${key}` },
      h("span", { class: "ev-label", text: t(`event.${key}`) }),
      el,
    );
  const title = h("input", {
    type: "text",
    value: w.title || "",
    maxlength: "120",
    autocomplete: "off",
  });
  const date = h("input", { type: "date", value: m[1], required: true });
  const start = h("input", {
    type: "time",
    value: w.all_day ? "" : m[2],
    step: "300",
  });
  const end = h("input", {
    type: "time",
    value: w.all_day ? "" : e[2],
    step: "300",
  });
  const loc = h("input", {
    type: "text",
    value: w.location || "",
    maxlength: "120",
    autocomplete: "off",
  });
  const leaf = h(
    "div",
    { class: "ev-leaf", "aria-hidden": "true" },
    h("span", { class: "ev-month" }),
    h("span", { class: "ev-day num" }),
    h("span", { class: "ev-weekday" }),
  );
  const paintLeaf = () => {
    const d = new Date(`${date.value || m[1]}T12:00:00Z`);
    leaf.children[0].textContent = d.toLocaleDateString(locale(), {
      month: "short",
      timeZone: "UTC",
    });
    leaf.children[1].textContent = String(d.getUTCDate());
    leaf.children[2].textContent = d.toLocaleDateString(locale(), {
      weekday: "long",
      timeZone: "UTC",
    });
  };
  date.addEventListener("input", paintLeaf);
  paintLeaf();
  const current = () => {
    const allDay = !start.value;
    let endDate = date.value;
    if (!allDay && end.value && end.value <= start.value) {
      const d = new Date(`${date.value}T12:00:00Z`);
      d.setUTCDate(d.getUTCDate() + 1);
      endDate = d.toISOString().slice(0, 10);
    }
    let endTime = end.value;
    if (!allDay && !endTime) {
      const [hh, mm] = start.value.split(":").map(Number);
      endTime = `${String(Math.min(23, hh + 1)).padStart(2, "0")}:${String(mm).padStart(2, "0")}`;
    }
    return {
      title: title.value.trim() || t("event.untitled"),
      date: date.value,
      start: start.value,
      end: endTime,
      endDate,
      allDay,
      tz,
      location: loc.value.trim(),
      description: w.description || "",
    };
  };
  const text = () => {
    const ev = current();
    const day = new Date(`${ev.date}T12:00:00Z`).toLocaleDateString(locale(), {
      weekday: "long",
      day: "numeric",
      month: "long",
      year: "numeric",
      timeZone: "UTC",
    });
    return [
      ev.title,
      ev.allDay ? day : `${day}, ${ev.start}–${ev.end}`,
      ev.location,
    ]
      .filter(Boolean)
      .join("\n");
  };
  // the chips follow the fields: a holiday or a weekend for the day now shown, "all day" when there is no start,
  // "default duration" only while the end is still the one assumed from the words
  let assumedEnd = (w.assumptions || []).includes("default_duration");
  const chipBox = h("p", { class: "ev-chips", "aria-live": "polite" });
  const paintChips = () => {
    const flags = eventChips(
      { date: date.value, start: start.value, end: end.value, assumedEnd },
      w.holidays || {},
      (w.warnings || []).map((x) => ({ ...x, date: x.date || m[1] })),
    );
    const chips = flags.map(([kind, label]) =>
      kind === "warn"
        ? h(
            "span",
            { class: "ev-chip ev-chip-warn" },
            icon("alert"),
            h("span", { text: label }),
          )
        : h("span", { class: "ev-chip", text: label }),
    );
    chipBox.replaceChildren(...chips);
    chipBox.hidden = chips.length === 0;
  };
  date.addEventListener("input", paintChips);
  start.addEventListener("input", paintChips);
  end.addEventListener("input", () => {
    assumedEnd = false;
    paintChips();
  });
  paintChips();
  return section(
    "event",
    t("event.title"),
    h(
      "div",
      { class: "ev-grid" },
      leaf,
      h(
        "div",
        { class: "ev-fields" },
        field("name", title),
        h(
          "div",
          { class: "ev-when" },
          field("date", date),
          field("start", start),
          field("end", end),
        ),
        field("place", loc),
      ),
    ),
    chipBox,
    w.weather &&
      h(
        "p",
        { class: "ev-weather" },
        wxIcon(w.weather.icon, 22),
        h("span", {
          text: t("event.weather", {
            place: w.weather.place,
            sky: String(w.weather.label || "").toLowerCase(),
            min: deg(w.weather.min),
            max: deg(w.weather.max),
          }),
        }),
        w.weather.rain > 0 &&
          h("span", { class: "muted", text: ` · ${mm(w.weather.rain)}` }),
      ),
    w.matched &&
      h("p", {
        class: "muted ev-matched",
        text: t("event.matched", { words: w.matched }),
      }),
    h(
      "p",
      { class: "place-actions" },
      button(
        "btn-primary btn-small",
        "download",
        t("event.add"),
        () => {
          const ev = current();
          if (!ev.date) return;
          download(
            icsName(ev.title, ev.date),
            "text/calendar;charset=utf-8",
            buildIcs(ev),
          );
        },
        { "data-act": "ics" },
      ),
      button("btn-outline btn-small", "copy", t("event.copy"), () =>
        copyText(text()),
      ),
    ),
    footer(h("span", { text: t("event.nothingSent") })),
  );
}

// ------------------------------------------------------------------ weather (MET Norway forecast, drawn here)

const SVGNS = "http://www.w3.org/2000/svg";
function sv(tag, attrs, ...children) {
  const el = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs || {}))
    if (v !== null && v !== undefined && v !== false)
      el.setAttribute(k, String(v));
  for (const c of children.flat())
    if (c) el.append(c.nodeType ? c : document.createTextNode(String(c)));
  return el;
}

// weather glyphs on a 32 x 32 grid: unions of plain shapes, coloured by class (tokens in app.css, light and dark)
const rays = (cx, cy, r1, r2, cls = "wx-ray") =>
  [0, 45, 90, 135, 180, 225, 270, 315].map((a) => {
    const c = Math.cos((a * Math.PI) / 180);
    const s = Math.sin((a * Math.PI) / 180);
    return sv("line", {
      class: cls,
      x1: (cx + r1 * c).toFixed(2),
      y1: (cy + r1 * s).toFixed(2),
      x2: (cx + r2 * c).toFixed(2),
      y2: (cy + r2 * s).toFixed(2),
    });
  });
const sun = (cx, cy, r) => [
  ...rays(cx, cy, r + 2.6, r + 5.2),
  sv("circle", { class: "wx-sun", cx, cy, r }),
];
const moon = (tf = null) =>
  sv("path", {
    class: "wx-moon",
    d: "M13.1 8.23A8 8 0 1 0 22.77 17.9A7 7 0 0 1 13.1 8.23z",
    transform: tf,
  });
// a cloud: three discs and a base; ``high`` leaves room below for rain or snow
function cloud(high, cls = "wx-cloud", dx = 0, dy = 0) {
  const y = (high ? 0 : 4) + dy;
  return sv(
    "g",
    { class: cls },
    sv("circle", { cx: 11 + dx, cy: 15 + y, r: 5 }),
    sv("circle", { cx: 17.5 + dx, cy: 11.5 + y, r: 6.5 }),
    sv("circle", { cx: 23 + dx, cy: 15.5 + y, r: 4.5 }),
    sv("rect", { x: 11 + dx, y: 14.5 + y, width: 12, height: 5.5, rx: 1 }),
  );
}
const drops = (xs, len = 4) =>
  xs.map((x) =>
    sv("line", { class: "wx-drop", x1: x, y1: 23, x2: x - 1.4, y2: 23 + len }),
  );
const flakes = (pts) =>
  pts.map(([x, y]) =>
    sv("circle", { class: "wx-flake", cx: x, cy: y, r: 1.6 }),
  );

const GLYPHS = {
  sun: () => sun(16, 16, 6),
  moon: () => [moon()],
  partly_day: () => [...sun(11.5, 11.5, 4.4), cloud(false, "wx-cloud", 2, 1)],
  partly_night: () => [
    moon("translate(-2.5 -3.5) scale(0.78)"),
    cloud(false, "wx-cloud", 2, 1),
  ],
  cloud: () => [cloud(false)],
  fog: () => [
    cloud(true, "wx-cloud wx-cloud-fog", 0, -2),
    ...[20, 24, 28].map((y, i) =>
      sv("line", {
        class: "wx-fog",
        x1: 6 + (i % 2) * 3,
        y1: y,
        x2: 26 - (i % 2) * 2,
        y2: y,
      }),
    ),
  ],
  drizzle: () => [
    cloud(true, "wx-cloud wx-cloud-rain"),
    ...drops([13, 20], 3.2),
  ],
  rain: () => [
    cloud(true, "wx-cloud wx-cloud-rain"),
    ...drops([11, 16.5, 22], 5),
  ],
  showers: () => [
    ...sun(10.5, 9.5, 3.8),
    cloud(true, "wx-cloud wx-cloud-rain", 2, 0),
    ...drops([15, 21], 4.2),
  ],
  sleet: () => [
    cloud(true, "wx-cloud wx-cloud-rain"),
    ...drops([12], 4.5),
    ...flakes([[19.5, 25.5]]),
  ],
  snow: () => [
    cloud(true, "wx-cloud"),
    ...flakes([
      [11, 24.5],
      [16.5, 28],
      [22, 24.5],
    ]),
  ],
  // no symbol from MET, or one we do not know: a dashed ring, never a cloud that would say « cloudy »
  unknown: () => [
    sv("circle", { class: "wx-unknown", cx: 16, cy: 16, r: 9 }),
    sv("line", { class: "wx-unknown", x1: 12, y1: 16, x2: 20, y2: 16 }),
  ],
  thunder: () => [
    cloud(true, "wx-cloud wx-cloud-rain"),
    sv("polygon", {
      class: "wx-bolt",
      points: "17.5,19 12.5,25.5 16,25.5 14,31 21,23.5 17.4,23.5 19.6,19",
    }),
  ],
};

/** An inline SVG weather icon (decorative: the label is written next to it). */
export function wxIcon(name, size = 32, label = "") {
  const draw = GLYPHS[name] || GLYPHS.unknown;
  return sv(
    "svg",
    {
      class: `wx-icon wx-${GLYPHS[name] ? name : "unknown"}`,
      viewBox: "0 0 32 32",
      width: size,
      height: size,
      role: label ? "img" : null,
      "aria-label": label || null,
      "aria-hidden": label ? null : "true",
      focusable: "false",
    },
    label ? sv("title", null, label) : null,
    draw(),
  );
}

const deg = (v) =>
  v === null || v === undefined
    ? "–"
    : `${nf({ maximumFractionDigits: 0 }).format(Math.round(v) || 0).replace(/^-/, "−")}°`;
const mm = (v) => `${nf({ maximumFractionDigits: 1 }).format(v)}\u202fmm`; // never « 1,2 / mm » on two lines

function wxDate(iso, opts) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ""));
  return m ? memoFmt(Intl.DateTimeFormat, { timeZone: "UTC", ...opts }).format(new Date(Date.UTC(+m[1], +m[2] - 1, +m[3], 12))) : "";
}

/** A day tile as a screen reader hears it: « jeudi 26 : 8° / 5°, pluie 1,7 mm ». */
export function wxTileLabel(d) {
  const rain = d.rain == null ? t("weather.rainUnknown") : d.rain > 0 ? `${t("weather.rain").toLowerCase()} ${mm(d.rain)}`
    : t("weather.noRain");
  return t("weather.tileAria", {
    day: wxDate(d.d, { weekday: "long", day: "numeric" }),
    max: deg(d.max),
    min: deg(d.min),
    rain,
  });
}

/** The hourly strip's values in words, for screen readers (the SVG alone is a picture): every few hours the
 * temperature, then the rain where it falls (« 0 h 5°, 4 h 4°, … ; pluie : 0,9 mm à 22 h »). */
export function stripText(hours) {
  const pts = (hours || []).filter((p) => /T\d{2}:\d{2}$/.test(p?.t) && Number.isFinite(p.temp));
  if (pts.length < 2) return "";
  const hourOf = (p) => (state.prefs.lang === "en" ? `${Number(p.t.slice(11, 13))}:00` : `${Number(p.t.slice(11, 13))} h`);
  const every = Math.max(1, Math.ceil(pts.length / 8));
  const temps = pts.filter((_, i) => i % every === 0 || i === pts.length - 1).map((p) => `${hourOf(p)} ${deg(p.temp)}`);
  const wet = pts.filter((p) => Number(p.rain) > 0).slice(0, 6).map((p) => t("weather.stripRainAt", { mm: mm(p.rain), at: hourOf(p) }));
  const en = state.prefs.lang === "en";
  const rain = wet.length ? `${t("weather.rain").toLowerCase()}${en ? ": " : " : "}${wet.join(", ")}` : t("weather.noRain");
  return `${temps.join(", ")}${en ? "; " : " ; "}${rain}`;
}

/** The hourly strip: temperature line with labels, rain bars, hours. Redrawn at the real width (text at 12 px). */
export function hourlyStrip(hours, width) {
  const pts = (hours || []).filter(
    (p) => /T\d{2}:\d{2}$/.test(p.t) && Number.isFinite(p.temp),
  );
  const W = Math.max(260, Math.round(width || 640));
  const H = 148;
  const padX = 14;
  if (pts.length < 2) return null;
  const tOf = (p) => {
    const [d, hm] = p.t.split("T");
    const [y, mo, da] = d.split("-").map(Number);
    const [hh, mi] = hm.split(":").map(Number);
    return Date.UTC(y, mo - 1, da, hh, mi) / 3600000;
  };
  const t0 = tOf(pts[0]);
  const last = pts[pts.length - 1];
  const t1 = Math.max(tOf(last) + (last.step || 1), t0 + 6);
  const x = (t) => padX + ((t - t0) / (t1 - t0)) * (W - 2 * padX);
  const temps = pts.map((p) => p.temp);
  let lo = Math.min(...temps);
  let hi = Math.max(...temps);
  if (hi - lo < 4) {
    const mid = (hi + lo) / 2;
    lo = mid - 2;
    hi = mid + 2;
  }
  const yT = (v) => 44 + (1 - (v - lo) / (hi - lo)) * 42; // line between y 44 and 86
  const rains = pts.map((p) => (p.rain || 0) / (p.step || 1));
  const rMax = Math.max(1, ...rains);
  const base = 122;
  const g = [];
  // light grid: the bar baseline
  g.push(
    sv("line", {
      class: "wx-axis",
      x1: padX,
      y1: base + 0.5,
      x2: W - padX,
      y2: base + 0.5,
    }),
  );
  const hourW = (W - 2 * padX) / (t1 - t0);
  for (const p of pts) {
    const r = p.rain || 0;
    if (r <= 0) continue;
    const step = p.step || 1;
    const bh = Math.max(2, (r / step / rMax) * 30);
    g.push(
      sv("rect", {
        class: "wx-bar",
        x: (x(tOf(p)) + 1).toFixed(1),
        y: (base - bh).toFixed(1),
        width: Math.max(2, hourW * step - 2).toFixed(1),
        height: bh.toFixed(1),
        rx: 1.5,
      }),
    );
  }
  const line = pts
    .map(
      (p, i) =>
        `${i ? "L" : "M"}${x(tOf(p)).toFixed(1)} ${yT(p.temp).toFixed(1)}`,
    )
    .join(" ");
  const area = `${line} L${x(tOf(last)).toFixed(1)} 92 L${x(t0).toFixed(1)} 92 Z`;
  g.push(sv("path", { class: "wx-area", d: area }));
  g.push(sv("path", { class: "wx-line", d: line }));
  // labels: every 3 h on wide screens, every 4 or 6 h on narrow ones, always on 6-hour points
  const every = W < 340 ? 4 : W < 480 ? 3 : 2;
  const hiIdx = temps.indexOf(Math.max(...temps));
  const loIdx = temps.indexOf(Math.min(...temps));
  let lastX = -99;
  pts.forEach((p, i) => {
    const hh = Number(p.t.slice(11, 13));
    const xi = x(tOf(p));
    const keyPoint = i === 0 || i === hiIdx || i === loIdx;
    const regular = (p.step || 1) >= 6 || hh % every === 0;
    if (!(regular || keyPoint) || xi - lastX < 34) return;
    lastX = xi;
    g.push(
      sv("circle", {
        class: "wx-dot",
        cx: xi.toFixed(1),
        cy: yT(p.temp).toFixed(1),
        r: 2.6,
      }),
    );
    g.push(
      sv(
        "text",
        {
          class: "wx-t",
          x: xi.toFixed(1),
          y: (yT(p.temp) - 8).toFixed(1),
          "text-anchor": "middle",
        },
        deg(p.temp),
      ),
    );
    if (p.icon) {
      const ic = wxIcon(p.icon, 18);
      ic.setAttribute("x", (xi - 9).toFixed(1));
      ic.setAttribute("y", "2");
      g.push(ic);
    }
    g.push(
      sv(
        "text",
        {
          class: "wx-h",
          x: xi.toFixed(1),
          y: H - 6,
          "text-anchor": i === 0 ? "start" : xi > W - 30 ? "end" : "middle",
        },
        i === 0 && hours.now ? t("weather.nowShort") : `${hh}h`,
      ),
    );
  });
  // rain amounts above the wettest bar only (the rest is in the tooltip-free table below for screen readers)
  const wet = rains.indexOf(Math.max(...rains));
  if (rains[wet] > 0) {
    const p = pts[wet];
    g.push(
      sv(
        "text",
        {
          class: "wx-r",
          x: (x(tOf(p)) + (hourW * (p.step || 1)) / 2).toFixed(1),
          y: (base - Math.max(2, (rains[wet] / rMax) * 30) - 4).toFixed(1),
          "text-anchor": "middle",
        },
        mm(p.rain),
      ),
    );
  }
  return sv(
    "svg",
    {
      class: "wx-strip",
      viewBox: `0 0 ${W} ${H}`,
      width: W,
      height: H,
      role: "img",
      "aria-label": [t("weather.stripAlt"), stripText(hours)].filter(Boolean).join(". "),
    },
    g,
  );
}

function renderWeather(w) {
  const s = w.summary || {};
  const place = w.place || {};
  const day = String(w.day || "");
  const dayName =
    w.day_kind === "today"
      ? t("weather.today")
      : w.day_kind === "tomorrow"
        ? t("weather.tomorrow")
        : wxDate(day, { weekday: "long" });
  const dayFull = wxDate(day, {
    weekday: "long",
    day: "numeric",
    month: "long",
  });
  const label = String(s.label || "");
  const big = h(
    "div",
    { class: "wx-now" },
    wxIcon(s.icon, 64),
    h(
      "div",
      { class: "wx-now-text" },
      h("span", { class: "wx-temp num", text: deg(s.temp) }),
      h("span", { class: "wx-sky", text: label }),
      h("span", {
        class: "wx-when muted",
        text:
          s.kind === "now"
            ? t("weather.nowAt", { time: String(s.at || "").slice(11, 16) })
            : t("weather.dayMax"),
      }),
    ),
  );
  const head = h(
    "div",
    { class: "wx-head" },
    h(
      "div",
      { class: "wx-place" },
      h("strong", { class: "wx-name", text: place.name || "" }),
      place.region &&
        h("span", { class: "muted wx-region", text: place.region }),
      h(
        "span",
        { class: "wx-day" },
        w.day_kind !== "date" && h("span", { class: "pill wx-pill", text: dayName }),
        h("span", { class: w.day_kind === "date" ? "wx-date" : "muted", text: dayFull }),
      ),
    ),
    big,
  );
  const facts = [
    s.min != null &&
      s.max != null && [t("weather.minmax"), `${deg(s.min)} / ${deg(s.max)}`],
    s.rain_mm != null && [
      t("weather.rain"),
      mm(s.rain_mm) +
        (s.rain_prob != null
          ? ` · ${nf({ maximumFractionDigits: 0 }).format(s.rain_prob)} %`
          : ""),
    ],
    s.wind_kmh != null && [t("weather.wind"), `${s.wind_kmh}\u202fkm/h`],
  ].filter(Boolean);
  const kv = h(
    "dl",
    { class: "wx-facts" },
    facts.map(([k, v]) =>
      h(
        "div",
        { class: "wx-fact" },
        h("dt", { text: k }),
        h("dd", { class: "num", text: v }),
      ),
    ),
  );
  // the hourly strip, redrawn at the width it really has
  const hours = (w.hours || []).slice(0, 30);
  hours.now = s.kind === "now";
  const six = hours.some((p) => (p.step || 1) >= 6);
  const stripBox = h("div", { class: "wx-strip-box" });
  const draw = () => {
    const width = stripBox.clientWidth || 640;
    if (Math.abs((stripBox._w || 0) - width) < 2 && stripBox.firstChild) return;
    stripBox._w = width;
    const svg = hourlyStrip(hours, width);
    stripBox.replaceChildren(...(svg ? [svg] : []));
  };
  draw();
  if (typeof ResizeObserver !== "undefined")
    new ResizeObserver(draw).observe(stripBox);
  const hourly =
    hours.length > 1 &&
    h(
      "div",
      { class: "wx-block" },
      h(
        "p",
        { class: "wx-block-title" },
        h("span", { text: six ? t("weather.hourly6") : t("weather.hourly") }),
        h(
          "span",
          { class: "wx-legend muted" },
          h("span", { class: "wx-key wx-key-line", "aria-hidden": "true" }),
          t("weather.temp"),
          h("span", { class: "wx-key wx-key-bar", "aria-hidden": "true" }),
          t("weather.rainMm"),
        ),
      ),
      stripBox,
    );
  const tiles = (w.days || []).slice(0, 7);
  const week =
    tiles.length > 1 &&
    h(
      "div",
      { class: "wx-block" },
      h(
        "p",
        { class: "wx-block-title" },
        h("span", { text: t("weather.days", { n: tiles.length }) }),
      ),
      h(
        "ol",
        { class: "wx-days" },
        tiles.map((d) =>
          h(
            "li",
            null,
            h(
            // another day is a new turn with its own card (continuity); the day shown is marked, not a button
            d.d === day || !place.name ? "span" : "button",
            {
              class: `wx-tile${d.d === day ? " is-current" : ""}`,
              "aria-current": d.d === day ? "date" : null,
              title: d.label || null,
              ...(d.d === day || !place.name
                ? {}
                : {
                    type: "button",
                    "data-act": "wx-day",
                    "aria-label": wxTileLabel(d),
                    onclick: () =>
                      document.dispatchEvent(
                        new CustomEvent("bird:ask", {
                          detail: t("weather.ask.day", {
                            place: place.name,
                            day: wxDate(d.d, { weekday: "long", day: "numeric", month: "long" }),
                          }),
                        }),
                      ),
                  }),
            },
            h("span", {
              class: "wx-dow",
              text: wxDate(d.d, { weekday: "short" }),
            }),
            wxIcon(d.icon, 26, d.label || ""),
            h("span", { class: "wx-hi num", text: deg(d.max) }),
            h("span", { class: "wx-lo num", text: deg(d.min) }),
            h("span", {
              class: `wx-mm num${d.rain > 0 ? "" : " is-dry"}`,
              // null: MET gave no precipitation for that day, which is not « 0 »
              text:
                d.rain == null
                  ? "–"
                  : d.rain > 0
                    ? nf({ maximumFractionDigits: 1 }).format(d.rain)
                    : "0",
              "aria-label":
                d.rain == null
                  ? t("weather.rainUnknown")
                  : d.rain > 0
                    ? mm(d.rain)
                    : t("weather.noRain"),
            }),
            ),
          ),
        ),
      ),
      h("p", { class: "wx-unit muted", text: t("weather.tileUnit") }),
    );
  const upd = /T(\d{2}:\d{2})/.exec(String(w.updated || ""));
  const tz = String(w.tz || "UTC");
  return section(
    "weather",
    t("weather.title"),
    head,
    facts.length && kv,
    hourly,
    week,
    footer(
      h("span", { text: `${t("weather.forecast")} · ` }),
      ext(safeUrl(w.source?.url || ""), t("weather.data")),
      " · ",
      ext(safeUrl(w.license?.url || ""), `${t("weather.license")} ${w.license?.label || "CC BY 4.0"}`),
      upd &&
        h("span", {
          text: ` · ${t("weather.updated", { time: `${upd[1]} UTC` })}`,
        }),
      h("span", {
        class: "muted",
        text: ` · ${tz === "UTC" ? t("weather.tzUtc") : t("weather.tz", { tz: tz.split("/").pop().replace(/_/g, " ") })}`,
      }),
    ),
  );
}

// ------------------------------------------------------------------ world clock + common slot

const hhmm = (zone, at = new Date()) => {
  try {
    return new Intl.DateTimeFormat(locale(), {
      timeZone: zone,
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    }).format(at);
  } catch {
    return "";
  }
};
const dayIn = (zone, at = new Date()) => {
  try {
    return new Intl.DateTimeFormat(locale(), {
      timeZone: zone,
      weekday: "short",
    }).format(at);
  } catch {
    return "";
  }
};

/** "+6 h", "−4 h 30" (minutes of difference with the user's zone). */
export function fmtDiff(min) {
  if (!min) return t("clock.same");
  const a = Math.abs(min);
  const hh = Math.floor(a / 60);
  const mi = a % 60;
  const span = mi ? `${hh} h ${String(mi).padStart(2, "0")}` : `${hh} h`;
  return `${min > 0 ? "+" : "−"}${span}`;
}

const isWeekend = (iso) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || ""));
  return !!m && [0, 6].includes(new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])).getUTCDay());
};

/** The text copied by « Copier le créneau ». */
export function slotText(w, slot, wide = false) {
  const rows = w.cities || [];
  const day = wxDate(w.timeline?.date, {
    weekday: "long",
    day: "numeric",
    month: "long",
  });
  const parts = rows.map(
    (r, i) => `${slot.local[i][0]}–${slot.local[i][1]} ${r.name}`,
  );
  return `${t(wide ? "clock.wideShort" : "clock.common")} (${day}) : ${parts.join(" · ")}`;
}

/** The meeting of a slot for an .ics file: its first hour (or the whole slot when shorter), as UTC instants, with
 * every city's local time in the description. Pure: the times come from the card's own slot. */
export function slotEvent(w, slot, wide = false) {
  const m = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})Z$/;
  const a = m.exec(String(slot?.start || ""));
  const b = m.exec(String(slot?.end || ""));
  const rows = w?.cities || [];
  if (!a || !b || !rows.length) return null;
  const start = Date.parse(`${a[1]}T${a[2]}:00Z`);
  const end = Math.min(Date.parse(`${b[1]}T${b[2]}:00Z`), start + 3600000);
  if (!(end > start)) return null;
  const stamp = (ms) => new Date(ms).toISOString();
  const local = (ms, zone) => hhmm(zone, new Date(ms));
  const lines = rows.map((r) => {
    const from = local(start, r.zone);
    const to = local(end, r.zone);
    const colon = state.prefs.lang === "en" ? ": " : " : ";
    return from && to
      ? `${r.name}${colon}${from}–${to} (${dayIn(r.zone, new Date(start))})`
      : "";
  });
  return {
    title: t("clock.ics.title", { cities: rows.map((r) => r.name).join(", ") }),
    date: stamp(start).slice(0, 10),
    start: stamp(start).slice(11, 16),
    endDate: stamp(end).slice(0, 10),
    end: stamp(end).slice(11, 16),
    tz: "UTC",
    description: [
      t(wide ? "clock.ics.wide" : "clock.ics.common"),
      ...lines.filter(Boolean),
      t("clock.foot"),
    ].join("\n"),
  };
}

function renderClock(w) {
  const rows = w.cities || [];
  if (!rows.length) return null;
  const timeEls = [];
  const list = h(
    "ul",
    { class: "ck-list" },
    rows.map((r) => {
      const time = h("span", {
        class: "ck-time num",
        text: hhmm(r.zone) || String(r.local || "").slice(11, 16),
      });
      const dayEl = h("span", { class: "ck-dow", text: dayIn(r.zone) });
      timeEls.push([time, dayEl, r.zone]);
      return h(
        "li",
        { class: `ck-row${r.user ? " is-user" : ""}` },
        h(
          "span",
          { class: "ck-city" },
          h("strong", { text: r.name }),
          r.user && h("span", { class: "pill ck-you", text: t("clock.you") }),
          h(
            "span",
            { class: "muted ck-meta" },
            [
              r.offset,
              !r.user ? fmtDiff(r.diff_min) : "",
              r.multi ? t("clock.multi") : "",
            ]
              .filter(Boolean)
              .join(" · "),
          ),
        ),
        h("span", { class: "ck-clock" }, dayEl, time),
      );
    }),
  );
  // live: the times follow the browser's clock (the zone database is the browser's own: no request)
  const timer = window.setInterval(() => {
    if (!list.isConnected) {
      if (list._seen) window.clearInterval(timer); // the turn was removed: stop
      return;
    }
    list._seen = true;
    for (const [el, d, zone] of timeEls) {
      el.textContent = hhmm(zone) || el.textContent;
      d.textContent = dayIn(zone) || d.textContent;
    }
  }, 15000);
  const tl = w.timeline;
  let board = null;
  let actions = null;
  let note = null;
  if (tl && Array.isArray(tl.rows) && tl.rows.length === rows.length) {
    const cols = 24;
    const grid = h("div", {
      class: "ck-grid",
      role: "img",
      "aria-label": t("clock.gridAlt"),
    });
    const place = (el, c1, c2, r1, r2) => {
      el.style.gridColumn = `${c1} / ${c2}`;
      el.style.gridRow = `${r1} / ${r2}`;
      return el;
    };
    // hours of the user's day, every 3 h
    tl.user_hours.forEach((hh, i) => {
      if (i % 3 === 0)
        grid.append(
          place(
            h("span", { class: "ck-hour", text: `${hh}h` }),
            i + 2,
            i + 5,
            1,
            2,
          ),
        );
    });
    rows.forEach((r, ri) => {
      grid.append(
        place(
          h("span", {
            class: `ck-label${r.user ? " is-user" : ""}`,
            text: r.name,
          }),
          1,
          2,
          ri + 2,
          ri + 3,
        ),
      );
      const row = tl.rows[ri];
      for (let i = 0; i < cols; i++) {
        const q = row.office[i] || 0; // quarters of this hour within office hours
        const lh = Math.floor(row.hours[i]);
        const night = lh < 7 || lh >= 21;
        const cell = h("span", {
          class: `ck-cell${q === 4 ? " is-office" : q > 0 ? " is-part" : night ? " is-night" : ""}`,
        });
        if (i % 3 === 0) cell.dataset.h = String(lh);
        if (i % 6 === 0) cell.classList.add("is-major");
        grid.append(place(cell, i + 2, i + 3, ri + 2, ri + 3));
      }
    });
    const slots = (w.common || []).length ? w.common : w.wide || [];
    const wide = !(w.common || []).length && slots.length > 0;
    const uz = w.user_tz;
    // columns from the board's first hour (the user's local midnight, an UTC instant computed by the server)
    const t0 = Date.parse(String(tl.start || "").replace(/Z$/, ":00Z"));
    const startCol = (iso) =>
      (Date.parse(String(iso).replace(/Z$/, ":00Z")) - t0) / 3600000;
    for (const sl of slots) {
      const a = startCol(sl.start);
      const b = startCol(sl.end);
      const c1 = Math.max(0, Math.floor(a));
      const c2 = Math.min(24, Math.ceil(b));
      if (c2 <= c1) continue;
      grid.append(
        place(
          h("span", {
            class: `ck-band${wide ? " is-wide" : ""}`,
            "aria-hidden": "true",
          }),
          c1 + 2,
          c2 + 2,
          2,
          rows.length + 2,
        ),
      );
    }
    // now, when the board shows today
    const now = new Date();
    const todayHere = new Intl.DateTimeFormat("en-CA", { timeZone: uz }).format(
      now,
    );
    if (todayHere === tl.date) {
      const [hh, mi] = (hhmm(uz, now) || "0:0").split(":").map(Number);
      const nowEl = h("span", { class: "ck-now", "aria-hidden": "true" });
      nowEl.style.setProperty("--at", String((hh + mi / 60) / 24));
      grid.append(place(nowEl, 2, 26, 2, rows.length + 2));
    }
    const me = Math.max(
      0,
      rows.findIndex((r) => r.user),
    );
    const dayLabel = wxDate(tl.date, {
      weekday: "long",
      day: "numeric",
      month: "long",
    });
    note = slots.length
      ? h(
          "div",
          { class: `ck-slot${wide ? " is-wide" : ""}` },
          h("span", {
            class: "ck-slot-title",
            text: wide ? t("clock.none") : t("clock.common"),
          }),
          wide && h("span", { class: "muted", text: t("clock.wide") }),
          h(
            "ul",
            { class: "ck-slot-list" },
            slots.slice(0, 3).map((sl) =>
              h(
                "li",
                null,
                h("strong", {
                  class: "num",
                  text: `${sl.local[me][0]}–${sl.local[me][1]}`,
                }),
                h("span", {
                  class: "muted",
                  text: ` ${t("clock.yourTime", { city: rows[me].name })}`,
                }),
                h(
                  "span",
                  { class: "ck-slot-others" },
                  rows
                    .map((r, i) =>
                      i === me
                        ? ""
                        : `${r.name} ${sl.local[i][0]}–${sl.local[i][1]}`,
                    )
                    .filter(Boolean)
                    .join(" · "),
                ),
              ),
            ),
          ),
        )
      : h("p", {
          class: "widget-note",
          text: t(isWeekend(tl.date) ? "clock.weekend" : "clock.noneAtAll"),
        });
    board = h(
      "div",
      { class: "ck-board" },
      h(
        "p",
        { class: "wx-block-title" },
        h("span", { text: t("clock.board", { day: dayLabel }) }),
        h(
          "span",
          { class: "wx-legend muted" },
          h("span", { class: "ck-key is-office", "aria-hidden": "true" }),
          t("clock.office"),
        ),
      ),
      grid,
    );
    if (slots.length)
      actions = h(
        "p",
        { class: "place-actions" },
        button(
          "btn-outline btn-small",
          "copy",
          t("clock.copy"),
          () => copyText(slotText(w, slots[0], wide)),
          {
            "data-act": "copy-slot",
          },
        ),
        button(
          "btn-outline btn-small",
          "download",
          t("clock.ics"),
          () => {
            const ev = slotEvent(w, slots[0], wide);
            if (!ev) return;
            download(
              icsName(ev.title, ev.date),
              "text/calendar;charset=utf-8",
              buildIcs(ev),
            );
          },
          { "data-act": "ics", title: t("clock.ics.hint") },
        ),
      );
  }
  // « quelle heure est-il à Tokyo ? »: the times first; the office-hours board and the slot stay one click away
  // (a slot of the day, maybe already past, is not the answer to a time question)
  const plan =
    board && w.mode === "time"
      ? h(
          "details",
          { class: "ck-more" },
          h("summary", { class: "ck-more-sum", text: t("clock.findSlot") }),
          board,
          note,
          actions,
        )
      : null;
  return section(
    "clock",
    t("clock.title"),
    list,
    plan || board,
    !plan && note,
    !plan && actions,
    footer(h("span", { text: t("clock.foot") })),
  );
}
// ------------------------------------------------------------------ registry

/** A chip's label from the request it sends: short and capitalised (« Comparer avec Ethereum » for « compare le
 * cours de Bitcoin avec Ethereum »), the prompt itself unchanged. */
export function askLabel(prompt) {
  const p = String(prompt || "").replace(/\s+/g, " ").trim();
  const cmp = /^compare\s+.+?\s+(avec|with)\s+(.+)$/i.exec(p);
  const label = cmp ? (cmp[1].toLowerCase() === "with" ? `Compare with ${cmp[2]}` : `Comparer avec ${cmp[2]}`) : p;
  return label.charAt(0).toUpperCase() + label.slice(1);
}

/** The next asks of a card, built from its own fields (tool results, never the model's text): [{label, prompt,
 * kind?}]. followups.js draws them first in the ONE chip row under the answer: no card carries its own chips, and
 * every card ends on its source and licence line. */
export function widgetAsks(w) {
  if (!w || typeof w !== "object") return [];
  // an ask is a request (its label derived from it) or already {label, prompt} (a short label of its own)
  const plain = (list) =>
    (list || [])
      .map((a) => (typeof a === "string" ? { label: askLabel(a), prompt: a } : a))
      .filter((a, i, all) => a && typeof a.prompt === "string" && a.prompt.trim() && typeof a.label === "string" &&
        all.findIndex((b) => b?.prompt === a.prompt) === i);
  switch (w.type) {
    case "calendar":
    case "entity":
    case "tenders":
    case "papers":
    case "commune":
      return plain(opendataAsks(w));
    case "route":
      return plain(routeAsks(w));
    case "water":
      return plain(waterAsks(w));
    case "ledger": // « Comparer à N-1 », « 3 diapos pour le CA », « Exporter en .xlsx » (the engine's own asks)
      return plain(ledgerAsks(w));
    case "energy":
      return plain(energyAsks(w));
    case "air":
      return plain(airAsks(w));
    case "risks":
      return plain(risksAsks(w));
    case "dpe":
      return plain(dpeAsks(w));
    case "medicine":
      return plain(medicineAsks(w));
    case "fuel":
      return plain(fuelAsks(w));
    case "schools":
      return plain(schoolsAsks(w));
    case "recipe": // the recipe's next asks (tools/opendata/recipe.py asks): more people, vegetarian, shopping list
      return plain(w.asks);
    case "demarche": // the fiche's own next asks (tools/opendata/demarches.py asks): another situation, a delay, a question
      return plain(w.asks);
    case "brief":
      return plain(briefAsks(w));
    case "connector": // add / remove / list a connector (birds/harness/tools/connectors.py asks)
      return plain(connectorAsks(w));
    case "identifier":
      return plain(identifierAsks(w));
    case "draw": // the drawing's next steps (birds/harness/draw.py asks): each re-draws the next version
      // « Une autre version » can be asked again and again: the one chip offered under its own result
      return plain(w.asks).map((a) => (/^(?:une autre version|another version)$/i.test(a.prompt) ? { ...a, repeat: true } : a));
    case "projectspace": // « Relancer la demande » (birds/web/project_space.py relaunch): the person's own request,
      // offered again under the answer that says the space is full, for once room is made
      return plain(w.asks).slice(0, 1).map((a) => ({ ...a, repeat: true }));
    case "diagram": // the diagram's next changes (birds/harness/diagram.py asks)
    case "qr": // the QR code's next asks (birds/harness/qrmake.py asks)
      return plain(w.asks);
    case "plot": // the grapher's asks (tools/opendata/plot.py), as the quote's
    case "quote":
      return plain(w.asks); // written by the tool (tools/opendata/finance.py _asks)
    case "company":
      return companyAsks(w);
    case "places":
      return placesAsks(w);
    case "unavailable":
      return unavailableAsks(w);
    case "clock":
      return clockAsks(w);
    case "ask_user": // the options ARE the answer to Bird's question, in its card: never repeated as next steps
    default:
      return [];
  }
}

/** A time card's next step (« quelle heure est-il à Tokyo ? »): the common meeting slot of the same cities. A slot
 * card has its slot already: nothing to add. */
export function clockAsks(w) {
  if (w?.mode !== "time") return [];
  const names = (w.cities || []).map((c) => String(c?.name || "").trim()).filter(Boolean).slice(0, 3);
  if (names.length < 2) return [];
  const en = state.prefs.lang === "en";
  return [
    {
      label: en ? `Find a slot ${names.join("–")}` : `Trouver un créneau ${names.join("–")}`,
      prompt: en
        ? `Find a common slot between ${names.slice(0, -1).join(", ")} and ${names.at(-1)}`
        : `Trouve un créneau commun entre ${names.slice(0, -1).join(", ")} et ${names.at(-1)}`,
    },
  ];
}

/** A company card's next steps: compare it with another one (the user names it), its news. Never its directors by
 * name (the tool's privacy rule: the card links the official page). */
function companyAsks(w) {
  const name = String(w.name || "").trim();
  if (w.public === false || !name || name.length > 60) return [];
  const out = [
    { label: t("company.chip.compare"), prompt: t("company.chip.compare.ask", { name }), kind: "fill" },
  ];
  if (!w.natural_person) out.push({ label: t("company.chip.news"), prompt: t("company.chip.news.ask", { name }) });
  return out;
}

/** Places found around a spot: the route to the nearest one, drawn by Bird (route_travel). */
function placesAsks(w) {
  if (w.mode !== "near" || w.asks === false) return []; // asks: false, a demo card whose route is not recorded
  const from = String(w.center?.name || w.near || "");
  const first = (w.places || [])[0];
  const ask = placeRouteAsk(first, from);
  return ask ? [{ label: t("places.chip.nearest"), prompt: ask }] : [];
}

/** A source down: the card has « Réessayer »; the chip row offers the other way, the web, for the same words. */
function unavailableAsks(w) {
  const ask = String(w.ask || "").trim();
  if (!ask || ["web_search", "read_page", "research"].includes(String(w.tool || ""))) return [];
  return [{ label: t("tooldown.chip.web"), prompt: t("tooldown.chip.web.ask", { ask: ask.slice(0, 160) }) }];
}

const RENDER = {
  places: renderPlaces,
  company: renderCompany,
  fx: renderFx,
  weather: renderWeather,
  clock: renderClock,
  event: renderEvent,
  ...MODULES, // research, graph, timeline, matrix, calc, checklist (modules.js)
  ...REPORT_MODULES, // the deep research report card and its full-screen view (research.js)
  datacard: renderDataCard, // data analysis hook (datakit.js)
  workbook: renderWorkbookLazy, // the user's workbook (workbook.js, loaded on first need)
  ...OPENDATA_RENDER, // open data (opendata.js)
  ...FINANCE_RENDER, // markets (finance.js)
  ...PLOT_RENDER, // the scientific graph (plot.js)
  ...DRAW_RENDER, // Bird's drawings (draw.js)
  ...DIAGRAM_RENDER, // diagrams (diagram.js)
  ...QR_RENDER, // QR codes (qr.js)
  ...IMAGE_RENDER, // generated pictures (image-card.js)
  ...IMAGE_SET_RENDER, // two or more of them in one answer: one carousel (image-set.js)
  ...ROUTE_RENDER, // road routes (route.js)
  ...IDENT_RENDER, // identifiers (identifier.js)
  ...WATER_RENDER, // tap water (water.js)
  ...LEDGER_RENDER, // the FEC's accounts card (ledger.js)
  ...ENERGY_RENDER, // the electricity mix now (energy.js)
  ...AIR_RENDER, // the air and the pollens (air.js)
  ...RISKS_RENDER, // known risks of a French place (risks.js)
  ...DPE_RENDER, // energy labels of a commune or postcode (dpe.js)
  ...MEDICINE_RENDER, // a medicine's official record (medicine.js)
  ...FUEL_RENDER, // the cheapest stations for a fuel near a place (fuel.js)
  ...SCHOOLS_RENDER, // the schools of a commune or postcode (schools.js)
  ...DEMARCHE_RENDER, // Service-Public fiches (demarche.js)
  ...RECIPE_RENDER, // recipes read from a page's schema.org/Recipe (recipe.js)
  ...BRIEF_RENDER, // the morning brief (brief.js)
  ...CONNECTOR_RENDER, // MCP connectors: the « Connecteur » card (connectors.js)
  ...TERMINAL_RENDER, // a run on Bird's remote computer (terminal.js)
  ...TOOLDOWN_RENDER, // a data source down (tooldown.js)
  ...ASK_USER_RENDER, // Bird's clarifying question (ask-user.js)
  ...RECALL_RENDER, // the personal recall: past exchanges, deliverables, notes (recall.js)
  ...KNOWLEDGE_RENDER, // « Bases de connaissances »: the passages kept (knowledge-card.js)
};
useBriefIcons(wxIcon); // the morning brief draws the weather card's own glyphs
useMapFrame(mapFrame); // open data: the commune card's map is the same frame as the others
useRouteMap(mapFrame); // road routes: the same frame, with the route's line drawn over it

/** The workbook card (« Classeur »): workbook.js and its stylesheet load on first need; a quiet frame holds the
 * place meanwhile (never the first screen's weight). */
function renderWorkbookLazy(w, turn) {
  const slot = h("article", { class: "card widget wb-card is-wbloading", "data-card": w.id, "aria-busy": "true" },
    h("p", { class: "card-name", text: w.name || "" })); // prettier-ignore
  import("./workbook.js")
    .then((m) => slot.replaceWith(m.renderWorkbookCard(w, turn)))
    .catch((err) => {
      console.error("workbook card", err);
      slot.removeAttribute("aria-busy");
    });
  return slot;
}

export function renderWidgets(turn, widgets = turn.answer?.widgets || []) {
  // the console of Bird Runner is never drawn among the cards, in the chat as on a shared page (owner, 11/12/2026:
  // « pas besoin d'afficher le runner dans l'UI si on clique pas sur le détail du think »): it opens from its step in
  // the turn's details (terminal.js stepConsole); the pictures a run drew stay as their own card (threadCards)
  // the pictures of an answer, when it made two or more, are one carousel at the place of the first (image-set.js)
  const list = groupImages(threadCards(widgets || []).filter((w) => w && RENDER[w.type]));
  // a card of a type this page does not know, from a server deployed since it loaded (state.stale): never dropped in
  // silence, one line under the answer says a reload shows it (the card is kept with the turn, drawn after it)
  const newer = state.stale && unknownTypes(widgets, KNOWN).length ? newerNote() : null;
  if (!list.length) return newer && h("div", { class: "widgets" }, newer);
  const els = [];
  for (const w of list) {
    try {
      const el = RENDER[w.type](w, turn);
      if (el) els.push(el);
    } catch (err) {
      console.warn("widget", w.type, err);
    }
  }
  if (newer) els.push(newer);
  return els.length ? h("div", { class: "widgets" }, els) : null;
}
const KNOWN = new Set(Object.keys(RENDER));

/** « Cet élément demande la nouvelle version de Bird · Recharger » (update.js draws it, on first need). */
function newerNote() {
  const slot = h("div", { class: "update-need-slot" });
  import("./update.js").then((m) => slot.replaceWith(m.needNote()), () => {});
  return slot;
}

/** The widgets as plain text (copy) or Markdown (export). */
export function widgetsText(turn, markdown = false) {
  const out = [];
  for (const w of turn.answer?.widgets || []) {
    if (w.type === "places") {
      for (const p of w.places || [])
        out.push(
          `${p.n}. ${p.name}${p.address ? ` — ${p.address}` : ""}${markdown && p.osm ? ` — ${p.osm}` : ""}`,
        );
      out.push(t("places.attr"));
    } else if (w.type === "company" && w.public !== false) {
      out.push(
        `${w.name} — SIREN ${w.siren}${w.legal_form ? ` — ${w.legal_form}` : ""}${w.address || w.commune ? ` — ${w.address || w.commune}` : ""}`,
        w.source?.url || "",
      );
    } else if (w.type === "fx") {
      out.push(
        `${w.amount} ${w.from} = ${w.result} ${w.to} (${t("fx.short", { date: w.date })})`,
      );
    } else if (w.type === "weather") {
      const s = w.summary || {};
      out.push(
        // the day and the figures in the reader's language (« lundi 23 novembre », « 1,2 mm »), never the ISO date
        `${w.place?.name || ""}, ${wxDate(w.day, { weekday: "long", day: "numeric", month: "long" }) || w.day} — ${s.label || ""}${s.min != null ? ` ${fmtNum(s.min)}…${fmtNum(s.max)} °C` : ""}${s.rain_mm ? ` — ${mm(s.rain_mm)}` : ""}${s.wind_kmh != null ? ` — ${fmtNum(s.wind_kmh, 0)} km/h` : ""} (${t("weather.forecast")}, ${t("weather.data")} CC BY 4.0)`,
      );
    } else if (w.type === "clock") {
      out.push(
        (w.cities || [])
          .map(
            (r) =>
              `${r.name} ${String(r.local || "").slice(11, 16)} (${r.offset})`,
          )
          .join(" · "),
      );
      const sl = (w.common || [])[0] || (w.wide || [])[0];
      if (sl) out.push(slotText(w, sl, !(w.common || []).length));
    } else if (w.type === "report") {
      out.push(reportText(w));
    } else if (MODULES[w.type]) {
      out.push(moduleText(w, turn, markdown));
    } else if (w.type === "datacard") {
      out.push(dataCardText(w)); // data analysis hook (datakit.js)
    } else if (w.type === "workbook") {
      out.push([w.name, ...(w.patch?.lines || []), w.audit?.line || ""].filter(Boolean).join("\n")); // workbook.js
    } else if (w.type === "event") {
      out.push(
        `${w.title} — ${String(w.start).slice(0, 16).replace("T", " ")}${w.all_day ? "" : `–${String(w.end).slice(11, 16)}`}${w.location ? ` — ${w.location}` : ""}`,
      );
    } else if (w.type === "quote") {
      out.push(quoteText(w)); // markets (finance.js)
    } else if (w.type === "plot") {
      out.push(plotText(w)); // the scientific graph (plot.js)
    } else if (w.type === "draw") {
      out.push(drawText(w)); // Bird's drawings (draw.js)
    } else if (w.type === "diagram") {
      out.push(diagramText(w)); // diagrams (diagram.js)
    } else if (w.type === "qr") {
      out.push(qrText(w)); // QR codes (qr.js): never the password or the full IBAN
    } else if (w.type === "image") {
      out.push(imageText(w)); // generated pictures (image-card.js)
    } else if (w.type === "brief") {
      out.push(briefText(w, markdown)); // the morning brief (brief.js)
    } else if (w.type === "identifier") {
      out.push(identifierText(w, markdown)); // identifiers (identifier.js)
    } else if (w.type === "water") {
      out.push(waterText(w, markdown)); // tap water (water.js)
    } else if (w.type === "ledger") {
      out.push(ledgerText(w, markdown)); // the FEC's accounts card (ledger.js)
    } else if (w.type === "energy") {
      out.push(energyText(w, markdown)); // the electricity mix now (energy.js)
    } else if (w.type === "air") {
      out.push(airText(w, markdown)); // the air and the pollens (air.js)
    } else if (w.type === "risks") {
      out.push(risksText(w, markdown)); // known risks of a French place (risks.js)
    } else if (w.type === "dpe") {
      out.push(dpeText(w, markdown)); // energy labels of a commune or postcode (dpe.js)
    } else if (w.type === "medicine") {
      out.push(medicineText(w, markdown)); // a medicine's official record (medicine.js)
    } else if (w.type === "fuel") {
      out.push(fuelText(w, markdown)); // the cheapest stations for a fuel near a place (fuel.js)
    } else if (w.type === "schools") {
      out.push(schoolsText(w, markdown)); // the schools of a commune or postcode (schools.js)
    } else if (w.type === "demarche") {
      out.push(demarcheText(w, markdown)); // Service-Public fiches (demarche.js)
    } else if (w.type === "recipe") {
      out.push(recipeText(w, markdown)); // recipes (recipe.js)
    } else if (w.type === "connector") {
      out.push(connectorsText(w, markdown)); // MCP connectors (connectors.js): never a token
    } else if (w.type === "terminal") {
      out.push(terminalText(w)); // a run on Bird's remote computer (terminal.js)
    } else if (w.type === "unavailable" || w.type === "place_alts") {
      out.push(unavailableText(w)); // a data source down (tooldown.js)
    } else if (w.type === "route") {
      out.push(routeText(w, markdown)); // road routes (route.js)
    } else if (w.type === "recall" || w.type === "memory_notes") {
      out.push(recallText(w)); // the personal recall (recall.js)
    } else if (w.type === "knowledge") {
      out.push(knowledgeText(w)); // the passages of the person's documents (knowledge-card.js)
    } else if (w.type === "ask_user") {
      out.push(askUserText(w)); // Bird's clarifying question (ask-user.js)
    } else out.push(opendataText(w, markdown)); // open data ("" for other types)
  }
  return out.filter(Boolean).join("\n");
}
