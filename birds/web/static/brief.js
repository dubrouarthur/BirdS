// The morning brief card (get_brief, birds/harness/tools/opendata/brief.py): one card, five sections separated by
// hairlines — greeting with the date and the town, the day's weather (MET Norway) with the sun, the headlines (title,
// outlet, time, link: never a summary), the day (working day, next holiday, school holidays), the markets — each with
// its source and licence. A section that failed says so calmly; the others still show. Every word and figure comes
// from the server's widget (tool results), never from the model's text; built with h() only (text nodes).
// Place, privacy first: brief-place.js (« Ma ville » saved on purpose, a position rounded to ≈ 1 km sent once).
import { button, copyText, h, icon, state } from "./core.js";
import { safeUrl } from "./markdown.js";
import { BRIEF_STRINGS } from "./brief-i18n.js";
import { saveCity, savedCity, usePositionOnce } from "./brief-place.js";
import { et as energyT, hm, renderCurve, slotText } from "./energy.js";

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const locale = () => (lang() === "en" ? "en-GB" : "fr-FR");

export function bt(key, vars) {
  let s = BRIEF_STRINGS[lang()][key] ?? BRIEF_STRINGS.fr[key] ?? key;
  for (const [k, v] of Object.entries(vars || {})) s = s.replaceAll(`{${k}}`, String(v));
  return s;
}

// the weather glyphs are the weather card's own (widgets.js hands them over: no import cycle)
let wxIcon = null;
export function useBriefIcons(fn) {
  wxIcon = fn;
}

const ask = (q) => document.dispatchEvent(new CustomEvent("bird:ask", { detail: q }));
const nf = (o) => new Intl.NumberFormat(locale(), o);
export const deg = (v) =>
  v === null || v === undefined || !Number.isFinite(Number(v))
    ? "–"
    : `${nf({ maximumFractionDigits: 0 }).format(Math.round(Number(v))).replace(/^-/, "−")}°`;
const num = (v, d = 1) => nf({ maximumFractionDigits: d }).format(Number(v));
const isoDay = (iso) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ""));
  return m ? new Date(Date.UTC(+m[1], +m[2] - 1, +m[3], 12)) : null;
};
/** « lundi 23 novembre » / "Monday 23 November" of an ISO day (no time zone games: the server's local day). */
export function dayName(iso, opts = { weekday: "long", day: "numeric", month: "long" }) {
  const d = isoDay(iso);
  return d ? d.toLocaleDateString(locale(), { timeZone: "UTC", ...opts }) : "";
}
const shortDay = (iso) => dayName(iso, { day: "numeric", month: "short" });
const hh = (t) => String(t || "").slice(11, 16);

/** The headline's time as a person says it: « il y a 48 min », « 07:42 », « hier 20:05 ». */
export function newsTime(item, day) {
  if (!item?.at) return "";
  if (Number.isFinite(item.ago) && item.ago < 60) return bt("news.ago", { n: Math.max(1, item.ago) });
  const time = hh(item.at);
  return String(item.at).slice(0, 10) === day ? time : bt("news.yesterday", { time });
}

const ok = (s) => !!(s && s.ok);
const placeName = (w) => w?.place?.name || "";

/** 2 or 3 next asks from the card's own fields (a click sends the ask: app.js listens to « bird:ask »). */
export function briefAsks(w) {
  const place = placeName(w);
  const out = [];
  if (place && ok(w.weather))
    out.push(bt(w.day === "tomorrow" ? "ask.weather.tomorrow" : "ask.weather", { place }));
  if (place && w.day !== "tomorrow") out.push(bt("ask.tomorrow", { place }));
  const s = w.calendar?.school;
  if (ok(s) && s.zone) out.push(bt("ask.school", { zone: s.zone }));
  else if (ok(w.calendar)) out.push(bt("ask.holidays", { year: String(w.date || "").slice(0, 4) }));
  return [...new Set(out)].slice(0, 3);
}

/** One line under the greeting, from the card's own fields only: the sky and the range, then the day
 * (« Partiellement nuageux, 5° à 9° · jour ouvré · Jour de Noël dans 32 j »). Empty when nothing answered. */
export function daySummary(w) {
  if (!w || w.type !== "brief") return "";
  const parts = [];
  const wx = w.weather || {};
  if (ok(wx)) {
    const sky = wx.icon !== "unknown" && wx.label ? wx.label : "";
    const range = wx.min != null && wx.max != null ? bt("sum.range", { min: deg(wx.min), max: deg(wx.max) }) : "";
    const head = [sky, range].filter(Boolean).join(", ");
    if (head) parts.push(head);
  }
  const c = w.calendar || {};
  if (ok(c)) {
    parts.push(c.holiday ? bt("holiday", { name: c.holiday }) : bt(c.workday ? "sum.workday" : "sum.workday.no"));
    if (c.next_holiday && Number.isFinite(c.next_holiday.in_days))
      parts.push(bt("sum.next", { name: c.next_holiday.name, n: c.next_holiday.in_days }));
  }
  return parts.join(" · ");
}

function weatherBits(wx) {
  const out = [];
  if (wx.min != null && wx.max != null) out.push(bt("min.max", { min: deg(wx.min), max: deg(wx.max) }));
  // a figure never leaves its unit at a line's end (« pluie 1,2 / mm » on a phone, audit 4): narrow no-break spaces
  if (wx.rain_mm) out.push(bt("rain", { mm: `${num(wx.rain_mm)}\u202fmm` }));
  else if (wx.rain_mm === 0) out.push(bt("rain.none"));
  if (wx.wind_kmh != null) out.push(bt("wind", { kmh: wx.wind_kmh }));
  return out;
}

function sunLine(sun) {
  if (!ok(sun)) return "";
  if (sun.polar) return bt(`sun.${sun.polar}`);
  const m = Number(sun.length_min) || 0;
  return `${bt("sunrise", { time: sun.rise })} · ${bt("sunset", { time: sun.set })} · ${bt("daylight", {
    h: Math.floor(m / 60),
    m: String(m % 60).padStart(2, "0"),
  })}`;
}

function calendarLines(c) {
  if (!ok(c)) return [];
  const first = c.holiday ? bt("holiday", { name: c.holiday }) : bt(c.workday ? "workday" : "workday.no");
  const nh = c.next_holiday;
  const lines = [
    nh ? `${first} · ${bt("next.holiday", { name: nh.name, date: dayName(nh.d, { weekday: "long", day: "numeric", month: "long" }), n: nh.in_days })}` : first,
  ];
  const s = c.school;
  if (ok(s)) {
    if (s.status === "current")
      lines.push(s.resume ? bt("school.current", { name: s.name, zone: s.zone, date: dayName(s.resume) }) : bt("school.current.open", { name: s.name, zone: s.zone }));
    else if (s.status === "future")
      lines.push(
        s.last && s.last !== s.start
          ? bt("school.future", { name: s.name, zone: s.zone, n: s.in_days, from: shortDay(s.start), to: shortDay(s.last) })
          : bt("school.future.one", { name: s.name, zone: s.zone, n: s.in_days, from: shortDay(s.start) }),
      );
    else lines.push(bt("school.none", { zone: s.zone }));
  } else if (s && s.zone) lines.push(bt("school.unavailable", { zone: s.zone }));
  return lines;
}

function marketLine(it) {
  const ch = it.change_pct;
  const sign = ch > 0 ? "+" : ch < 0 ? "−" : "";
  const digits = it.name === "EUR/USD" ? 4 : 2;
  return {
    name: it.name,
    last: nf({ minimumFractionDigits: digits, maximumFractionDigits: digits }).format(it.last),
    change: ch == null ? "" : `${sign}${num(Math.abs(ch), 2)} %`.replace(" %", lang() === "en" ? "%" : " %"),
    dir: ch > 0 ? "up" : ch < 0 ? "down" : "flat",
    asof: bt(it.kind === "close" ? "mk.close" : "mk.reference", { date: shortDay(it.asof) }),
  };
}

/** Plain text (copy button, « copier la réponse », Markdown export). Links only in Markdown. */
export function briefText(w, markdown = false) {
  if (!w || w.type !== "brief") return "";
  const sep = lang() === "en" ? ": " : " : ";
  const lines = [[bt(w.day === "tomorrow" ? "title.tomorrow" : "title"), dayName(w.date), placeName(w)].filter(Boolean).join(" · ")];
  const wx = w.weather || {};
  if (ok(wx)) {
    const head = [wx.label && wx.icon !== "unknown" ? wx.label : "", wx.now != null ? `${deg(wx.now)} ${bt("now")}` : ""].filter(Boolean);
    lines.push(`${bt("weather")}${sep}${[...head, ...weatherBits(wx)].join(" · ")} (${bt("forecast")} MET Norway, CC BY 4.0)`);
  }
  const sl = sunLine(w.sun);
  if (sl) lines.push(sl);
  const news = w.news || {};
  if (ok(news)) {
    lines.push(`${bt("news")}${sep}`);
    for (const it of news.items || []) {
      const meta = [it.outlet, newsTime(it, w.date)].filter(Boolean).join(", ");
      lines.push(markdown && safeUrl(it.url || "") ? `- [${it.title}](${it.url}) (${meta})` : `- ${it.title} (${meta})${markdown ? "" : ` ${it.url}`}`);
    }
  }
  const cl = calendarLines(w.calendar);
  if (cl.length) lines.push(`${bt(w.day === "tomorrow" ? "tomorrow" : "today")}${sep}${cl.join(" ; ")}`);
  if (ok(w.markets))
    lines.push(`${bt("markets")}${sep}${(w.markets.items || []).map((it) => { const m = marketLine(it); return `${m.name} ${m.last}${m.change ? ` (${m.change})` : ""}, ${m.asof}`; }).join(" ; ")}`);
  const el = energyLines(w);
  if (el.length) lines.push(`${bt(w.day === "tomorrow" ? "energy.tomorrow" : "energy")}${sep}${el.join(" ; ")}`);
  if (w.demo) lines.push(bt("demo.note", { date: dayName(w.demo.recorded, { day: "numeric", month: "long", year: "numeric" }) }));
  return lines.join("\n");
}

// ------------------------------------------------------------------ DOM

const ext = (href, label, cls = "brief-link") => {
  const url = safeUrl(href || "");
  return url
    ? h("a", { class: cls, href: url, target: "_blank", rel: "noopener noreferrer", referrerpolicy: "no-referrer" }, label)
    : h("span", { text: label });
};

/** « MET Norway · CC BY 4.0 »-style line: 12 px, plain words, `·` between. */
function sourceLine(...parts) {
  const items = parts.flat(3).filter(Boolean);
  if (!items.length) return null;
  return h("p", { class: "brief-src" }, items.map((x, i) => [i > 0 && " · ", x]));
}

const srcLink = (s) => s && s.label && ext(s.url, s.label);
const licLink = (l) => l && l.label && (l.url ? ext(l.url, l.label) : l.label);

function calm(text) {
  return h("p", { class: "brief-calm", text });
}

function placeForm(w, note) {
  const id = `bf-${Math.random().toString(36).slice(2, 8)}`;
  const input = h("input", {
    id,
    class: "brief-input",
    type: "text",
    name: "city",
    autocomplete: "address-level2",
    maxlength: "80",
    placeholder: bt("place.placeholder"),
    value: savedCity() || "",
  });
  const status = h("p", { class: "brief-status", role: "status", "aria-live": "polite" });
  const tomorrow = w.day === "tomorrow";
  const form = h(
    "form",
    {
      class: "brief-place",
      onsubmit: (e) => {
        e.preventDefault();
        const place = input.value.replace(/\s+/g, " ").trim().slice(0, 80);
        if (!place) return input.focus();
        ask(bt(tomorrow ? "place.ask.tomorrow" : "place.ask", { place }));
      },
    },
    h("label", { class: "brief-label", for: id, text: bt("place.label") }),
    h("div", { class: "brief-place-row" }, input, h("button", { class: "btn btn-small brief-go", type: "submit", text: bt("place.go") })),
  );
  const pos = h(
    "button",
    {
      type: "button",
      class: "brief-textbtn",
      "data-act": "position",
      onclick: () => {
        if (!navigator.geolocation) return (status.textContent = bt("pos.unsupported"));
        status.textContent = bt("pos.asking");
        navigator.geolocation.getCurrentPosition(
          (p) => {
            usePositionOnce(p.coords.latitude, p.coords.longitude); // rounded to ≈ 1 km, sent once
            status.textContent = "";
            ask(bt(tomorrow ? "refresh.ask.tomorrow" : "pos.ask"));
          },
          () => (status.textContent = bt("pos.denied")),
          { enableHighAccuracy: false, maximumAge: 600000, timeout: 12000 },
        );
      },
    },
    icon("find_places"),
    h("span", { text: bt("pos.use") }),
  );
  return h("div", { class: "brief-ask" }, note && calm(note), form, h("p", { class: "brief-pos" }, pos), status);
}

function weatherSection(w) {
  const wx = w.weather || {};
  const sun = w.sun || {};
  if (!ok(wx)) {
    const why = wx.why || "unavailable";
    if (["no_place", "position_abroad", "position_failed", "not_found"].includes(why))
      return h(
        "div",
        { class: "brief-sec brief-wx is-ask", "data-sec": "weather" },
        placeForm(w, bt(`wx.${why}`, { place: w.place?.asked || "" })),
      );
    return h("div", { class: "brief-sec brief-wx", "data-sec": "weather" }, calm(bt("wx.unavailable")));
  }
  const label = wx.icon !== "unknown" && wx.label ? wx.label : bt("unknownSky");
  const hours = (wx.hours || []).slice(0, 4);
  return h(
    "div",
    { class: "brief-sec brief-wx", "data-sec": "weather" },
    h(
      "div",
      { class: "brief-hero" },
      h(
        "div",
        { class: "brief-now" },
        wxIcon && h("span", { class: "brief-glyph" }, wxIcon(wx.icon, 44, label)),
        h(
          "p",
          { class: "brief-temp num" },
          h("span", { class: "brief-temp-v", text: deg(wx.now ?? wx.max) }),
          h("span", { class: "brief-temp-k", text: wx.now != null ? bt("now") : "max" }),
        ),
        h(
          "div",
          { class: "brief-now-text" },
          h("p", { class: "brief-sky", text: label }),
          h("p", { class: "brief-meta num", text: weatherBits(wx).join(" · ") }),
        ),
      ),
      hours.length > 0 &&
        h(
          "ol",
          { class: "brief-hours num", "aria-label": bt("weather") },
          hours.map((x) =>
            h(
              "li",
              {},
              h("span", { class: "brief-h", text: `${Number(hh(x.t).slice(0, 2))} h` }),
              wxIcon && wxIcon(x.icon, 22, ""),
              h("span", { class: "brief-h-t", text: deg(x.temp) }),
            ),
          ),
        ),
    ),
    sunLine(sun) && h("p", { class: "brief-sun num", text: sunLine(sun) }),
    sourceLine(srcLink(wx.source), licLink(wx.license), bt("forecast"), ok(sun) && ext(sun.source?.url, bt("sun.source"))),
  );
}

function newsSection(w) {
  const n = w.news || {};
  const head = h(
    "p",
    { class: "brief-label" },
    bt("news"),
    w.demo && [" ", h("span", { class: "brief-tag", text: bt("news.demo.tag") })],
  );
  if (!ok(n))
    return h("div", { class: "brief-sec brief-news", "data-sec": "news" }, head, calm(bt(`news.${["none", "unavailable", "empty"].includes(n.why) ? n.why : "unavailable"}`)));
  const items = n.items || [];
  const list = (scope) =>
    items
      .filter((it) => (it.scope || "national") === scope)
      .map((it) =>
        h(
          "li",
          { class: "brief-item" },
          ext(it.url, it.title, "brief-headline"),
          h("span", { class: "brief-item-meta num", text: [it.outlet, newsTime(it, w.date)].filter(Boolean).join(" · ") }),
        ),
      );
  const nat = list("national");
  const loc = list("local");
  return h(
    "div",
    { class: "brief-sec brief-news", "data-sec": "news" },
    nat.length > 0 && [head, h("ul", { class: "brief-list" }, nat)],
    loc.length > 0 && [h("p", { class: "brief-label", text: bt("news.local", { place: placeName(w) }) }), h("ul", { class: "brief-list" }, loc)],
    sourceLine(w.demo ? bt("news.demo") : n.license?.label, n.via && bt("news.via", { engine: n.via })),
  );
}

function calendarSection(w) {
  const c = w.calendar || {};
  const head = h("p", { class: "brief-label", text: bt(w.day === "tomorrow" ? "tomorrow" : "today") });
  if (!ok(c)) return h("div", { class: "brief-sec brief-cal", "data-sec": "calendar" }, head, calm(bt(c.why === "country" ? "cal.country" : "cal.unavailable")));
  const s = c.school;
  return h(
    "div",
    { class: "brief-sec brief-cal", "data-sec": "calendar" },
    head,
    calendarLines(c).map((line) => h("p", { class: "brief-line", text: line })),
    sourceLine(srcLink(c.source), ok(s) && srcLink(s.source), licLink(c.license)),
  );
}

function marketsSection(w) {
  const m = w.markets || {};
  if (m.why === "off") return null;
  const head = h("p", { class: "brief-label", text: bt("markets") });
  if (!ok(m)) return h("div", { class: "brief-sec brief-mk", "data-sec": "markets" }, head, calm(bt("mk.unavailable")));
  return h(
    "div",
    { class: "brief-sec brief-mk", "data-sec": "markets" },
    head,
    h(
      "ul",
      { class: "brief-quotes num" },
      (m.items || []).map((it) => {
        const q = marketLine(it);
        return h(
          "li",
          {},
          h("span", { class: "brief-q-name", text: q.name }),
          h("span", { class: "brief-q-last", text: q.last }),
          q.change && h("span", { class: `brief-q-ch brief-${q.dir}`, text: q.change }),
          h("span", { class: "brief-q-asof", text: q.asof }),
        );
      }),
    ),
    sourceLine((m.sources || []).map((s) => [ext(s.url, s.label), s.license])),
  );
}

/** « L'énergie aujourd'hui »: the intensity now and the day's greener slot (estimated), or a calm line; nothing for
 * a town abroad (the national mix is mainland France's). */
export function energyLines(w) {
  const e = w?.energy;
  if (!ok(e)) return [];
  const verdict = energyT(`verdict.${["green", "usual", "higher"].includes(e.verdict) ? e.verdict : "unknown"}`);
  const out = [`${e.co2} ${energyT("unit")} ${bt("en.now", { time: hm(e.at) })} · ${verdict}`];
  const s = e.slot;
  if (s?.better) out.push(bt("en.slot", { when: slotText(s, e.at), v: s.co2 }));
  else if (s) out.push(bt(["green", "usual"].includes(e.verdict) ? "en.slot.none" : "en.slot.flat"));
  return out;
}

function energySection(w) {
  const e = w.energy || {};
  if (!e.why && !e.ok) return null; // an older card: no section
  if (e.why === "country") return null;
  const head = h("p", { class: "brief-label", text: bt(w.day === "tomorrow" ? "energy.tomorrow" : "energy") });
  if (!ok(e)) return h("div", { class: "brief-sec brief-en", "data-sec": "energy" }, head, calm(bt("en.unavailable")));
  const v = ["green", "usual", "higher"].includes(e.verdict) ? e.verdict : "unknown";
  const s = e.slot;
  const spark = renderCurve({ curve: e.curve, estimate: e.estimate, slot: s, asof: e.at }, { width: 600, height: 64, compact: true });
  return h(
    "div",
    { class: "brief-sec brief-en", "data-sec": "energy" },
    head,
    h(
      "p",
      { class: "brief-en-head num" },
      h("span", { class: "brief-en-v", text: String(e.co2) }),
      h("span", { class: "brief-en-u", text: `${energyT("unit")} ${bt("en.now", { time: hm(e.at) })}` }),
      h("span", { class: `brief-en-verdict is-${v}`, text: energyT(`verdict.${v}`) }),
    ),
    s && h("p", { class: "brief-line num", text: s.better ? bt("en.slot", { when: slotText(s, e.at), v: s.co2 }) : bt(["green", "usual"].includes(e.verdict) ? "en.slot.none" : "en.slot.flat") }),
    spark,
    sourceLine(srcLink(e.source), licLink(e.license), bt("en.note")),
  );
}

function privacyLine(w) {
  const via = w.place?.via || "none";
  const place = placeName(w);
  const saved = savedCity();
  const status = h("span", { class: "brief-status", role: "status", "aria-live": "polite" });
  let action = null;
  if (via === "home" && saved) {
    action = h("button", {
      type: "button",
      class: "brief-textbtn",
      "data-act": "forget",
      text: bt("home.forget"),
      onclick: (e) => {
        saveCity("");
        e.currentTarget.remove();
        status.textContent = bt("home.forgotten");
      },
    });
  } else if (place && (via === "words" || via === "position") && saved.toLowerCase() !== place.toLowerCase() && !w.demo) {
    action = h("button", {
      type: "button",
      class: "brief-textbtn",
      "data-act": "save",
      text: bt("home.save", { place }),
      onclick: (e) => {
        if (saveCity(place)) {
          e.currentTarget.remove();
          status.textContent = bt("home.saved", { place });
        }
      },
    });
  }
  return h(
    "div",
    { class: "brief-privacy" },
    h("p", { class: "brief-src" }, icon("shield"), h("span", { text: bt(`via.${["words", "home", "position", "demo"].includes(via) ? via : "none"}`) })),
    action && h("p", { class: "brief-src" }, action, status),
  );
}

function refreshAsk(w) {
  const place = w.place?.via === "words" ? placeName(w) : "";
  const tomorrow = w.day === "tomorrow";
  return bt(`refresh.ask${tomorrow ? ".tomorrow" : ""}${place ? ".place" : ""}`, { place });
}

/** Share the plain text where the system offers it (phones), else copy it: one button, never a dead end. */
function shareBrief(w) {
  const text = briefText(w);
  if (typeof navigator !== "undefined" && typeof navigator.share === "function")
    return navigator.share({ title: bt(w.day === "tomorrow" ? "title.tomorrow" : "title"), text }).catch(() => {});
  return copyText(text, bt("copied"));
}

export function renderBrief(w) {
  if (!w || w.type !== "brief") return null;
  const id = `w-brief-${Math.random().toString(36).slice(2, 8)}`;
  const hour = Number(String(w.at || "08").slice(0, 2));
  const hello = w.day === "tomorrow" ? bt("tomorrow") : bt(hour >= 18 ? "evening" : "hello");
  const where = placeName(w);
  const summary = daySummary(w);
  const canShare = typeof navigator !== "undefined" && typeof navigator.share === "function";
  return h(
    "section",
    { class: "widget widget-brief", "aria-labelledby": id, "data-widget": "brief", "data-day": w.day || "today" },
    h(
      "header",
      { class: "brief-head" },
      h(
        "div",
        { class: "brief-head-text" },
        h(
          "p",
          { class: "brief-eyebrow" },
          h("span", { class: "brief-eyebrow-mark" }, icon("get_brief")),
          bt(w.day === "tomorrow" ? "title.tomorrow" : "title"),
          w.demo && [" · ", h("span", { class: "brief-demo", text: bt("demo") })],
          w.at && [" · ", h("span", { class: "num", text: bt("updated", { time: w.at }) })],
        ),
        h(
          "h3",
          { class: "brief-hello", id },
          h("span", { class: "brief-hello-word", text: hello }),
          h("span", { class: "sr-only", text: ", " }),
          h(
            "span",
            { class: "brief-hello-day" },
            [dayName(w.date), where]
              .filter(Boolean)
              .map((part, i) => [i > 0 && h("span", { class: "brief-dot", "aria-hidden": "true", text: " · " }), i > 0 && h("span", { class: "sr-only", text: ", " }), part]),
          ),
        ),
        w.place?.region && h("p", { class: "brief-region", text: w.place.region }),
        summary && h("p", { class: "brief-summary", "data-part": "summary", text: summary }),
      ),
      h(
        "div",
        { class: "brief-tools" },
        button("btn-icon btn-ghost brief-tool", "retry", bt("refresh"), () => ask(refreshAsk(w)), { "data-act": "refresh" }),
        button("btn-icon btn-ghost brief-tool", "copy", bt("copy"), () => copyText(briefText(w), bt("copied")), { "data-act": "copy" }),
        canShare && button("btn-icon btn-ghost brief-tool", "upload", bt("share"), () => shareBrief(w), { "data-act": "share" }),
      ),
    ),
    weatherSection(w),
    newsSection(w),
    calendarSection(w),
    marketsSection(w),
    energySection(w),
    w.demo && h("p", { class: "brief-src brief-demo-note", text: [bt("demo.note", { date: dayName(w.demo.recorded, { day: "numeric", month: "long", year: "numeric" }) }), w.demo.position ? bt("demo.position") : ""].filter(Boolean).join(" ") }),
    h("div", { class: "brief-sec brief-foot" }, privacyLine(w)),
  );
}

export const BRIEF_RENDER = { brief: renderBrief };
