"""get_brief: « Fais-moi mon brief du matin » — one card for the day, built from Bird's own tools.

Every section comes from a tool result, never from the model:

- the place: the town in the user's words; else « Ma ville », remembered in the browser and sent with the request
  (``ctx.home = {"name": …}``); else, only after a tap on « Utiliser ma position », coordinates rounded to about
  1 km by the browser (``ctx.home = {"lat", "lon"}``), turned into a French commune by geo.api.gouv.fr (DINUM,
  Licence Ouverte 2.0) and then forgotten: they are neither logged, stored, nor put in the card. Never an IP lookup;
- the weather: ``get_weather`` itself (MET Norway, CC BY 4.0): the same geocoding, cache and figures as the weather
  card, cut to the day (now, min/max, sky, rain, wind, four hours);
- sunrise and sunset: computed here (NOAA's solar equations, about a minute of accuracy), no network;
- the day: ``calendar.holidays`` (calendrier.api.gouv.fr, Licence Ouverte 2.0; Nager.Date abroad, MIT): working
  day or not, the next public holiday; and in metropolitan France the school holidays of the town's zone
  (``school.periods``, data.education.gouv.fr, Licence Ouverte 2.0): current or next;
- the headlines: the deployment's search engine, news category of the past 24 hours (SearXNG « news », Brave
  News). Title, outlet, time and link only: never article text, never a summary. The headlines are external data:
  they go to the card, NOT to the model (no prompt injection can ride on them), and the model is told to write no
  news of its own;
- markets (optional): the ECB's EUR/USD reference rate (free reuse, source quoted), and the CAC 40's last close when
  the licensed feed is configured (``finance._twelve``); nothing scraped;
- the energy of the day (« L'énergie aujourd'hui », mainland France only): the national electricity mix now and the
  day's greener two-hour slot, ESTIMATED from the past week (``energy.brief_section``: RTE éCO2mix via ODRÉ, Licence
  Ouverte 2.0). The grid's mix, never Bird's own electricity.

A section that fails says so calmly in the card (``{"ok": false, "why": …}``); the others still show.
"""

from __future__ import annotations

import math
import re
from datetime import UTC, date, datetime, timedelta
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from birds.harness import toolcache
from birds.harness.guard import ToolError

from . import calendar as cal
from . import http

V = 1
GEO_COMMUNES = "https://geo.api.gouv.fr/communes"
GEO_PAGE = "https://geo.api.gouv.fr/decoupage-administratif/communes"
SUN_SRC = {"label": "Calcul Bird (équations solaires NOAA)", "label_en": "Computed by Bird (NOAA solar equations)",
           "url": "https://gml.noaa.gov/grad/solcalc/calcdetails.html"}  # fmt: skip
NEWS_LICENSE = {"label": "Titres © leurs éditeurs · lien vers l'article", "label_en": "Headlines © their publishers · "
                "link to the article"}  # fmt: skip
NATIONAL, LOCAL = 4, 3  # headlines shown
NEWS_ASK = {"fr": "actualité", "en": "news"}
MAX_TITLE = 140

# the 13 regions of metropolitan France -> school zone (since 2016 the zones follow the regions)
REGION_ZONE = {
    "auvergne-rhone-alpes": "A", "bourgogne-franche-comte": "A", "nouvelle-aquitaine": "A",
    "bretagne": "B", "centre-val de loire": "B", "grand est": "B", "hauts-de-france": "B", "normandie": "B",
    "pays de la loire": "B", "provence-alpes-cote d'azur": "B",
    "ile-de-france": "C", "occitanie": "C", "corse": "corse",
}  # fmt: skip

# a few outlets' names (the host otherwise): the card names who wrote the headline
OUTLETS = {
    "lemonde.fr": "Le Monde", "lefigaro.fr": "Le Figaro", "liberation.fr": "Libération", "leparisien.fr": "Le Parisien",
    "francetvinfo.fr": "franceinfo", "radiofrance.fr": "Radio France", "20minutes.fr": "20 Minutes",
    "ouest-france.fr": "Ouest-France", "bfmtv.com": "BFMTV", "lesechos.fr": "Les Échos", "rfi.fr": "RFI",
    "france24.com": "France 24", "lexpress.fr": "L'Express", "lepoint.fr": "Le Point", "humanite.fr": "L'Humanité",
    "la-croix.com": "La Croix", "latribune.fr": "La Tribune", "leprogres.fr": "Le Progrès", "lyoncapitale.fr":
    "Lyon Capitale", "ladepeche.fr": "La Dépêche", "sudouest.fr": "Sud Ouest", "lavoixdunord.fr": "La Voix du Nord",
    "nicematin.com": "Nice-Matin", "laprovence.com": "La Provence", "dna.fr": "DNA", "letelegramme.fr": "Le Télégramme",
    "midilibre.fr": "Midi Libre", "ledauphine.com": "Le Dauphiné libéré", "actu.fr": "actu.fr", "tf1info.fr":
    "TF1 Info", "europe1.fr": "Europe 1", "rtl.fr": "RTL", "lci.fr": "LCI", "afp.com": "AFP", "reuters.com": "Reuters",
    "apnews.com": "AP", "bbc.com": "BBC", "bbc.co.uk": "BBC", "theguardian.com": "The Guardian", "nytimes.com":
    "The New York Times", "ft.com": "Financial Times", "euronews.com": "Euronews", "politico.eu": "Politico",
}  # fmt: skip

_DOW = {"fr": cal.DOW_FR, "en": cal.DOW_EN}
_MON = {"fr": cal.MONTHS_FR, "en": cal.MONTHS_EN}


def _t(lang: str, fr: str, en: str) -> str:
    return en if lang == "en" else fr


# ---------------------------------------------------------------- the sun (no network)


def _jd_to_dt(jd: float) -> datetime:
    return datetime.fromtimestamp((jd - 2440587.5) * 86400.0, UTC)


def sun_times(lat: float, lon: float, d: date) -> tuple[datetime | None, datetime | None, str]:
    """(sunrise, sunset) in UTC for the day ``d`` at lat/lon, and '' — or (None, None, « polar_night » |
    « midnight_sun »). The sunrise equation with refraction and the sun's radius (-0.833°), as NOAA writes it."""
    rad = math.radians
    n = d.toordinal() + 1721425 - 2451545 + 0.0008  # days since J2000.0, at noon UT of d
    j_star = n - lon / 360.0
    m = (357.5291 + 0.98560028 * j_star) % 360
    c = 1.9148 * math.sin(rad(m)) + 0.0200 * math.sin(rad(2 * m)) + 0.0003 * math.sin(rad(3 * m))
    lam = (m + c + 180 + 102.9372) % 360
    transit = 2451545.0 + j_star + 0.0053 * math.sin(rad(m)) - 0.0069 * math.sin(rad(2 * lam))
    sin_d = math.sin(rad(lam)) * math.sin(rad(23.4397))
    cos_d = math.cos(math.asin(sin_d))
    cos_w = (math.sin(rad(-0.833)) - math.sin(rad(lat)) * sin_d) / (math.cos(rad(lat)) * cos_d)
    if cos_w > 1:
        return None, None, "polar_night"
    if cos_w < -1:
        return None, None, "midnight_sun"
    w = math.degrees(math.acos(cos_w))
    return _jd_to_dt(transit - w / 360.0), _jd_to_dt(transit + w / 360.0), ""


def sun_section(lat: float, lon: float, d: date, zone: ZoneInfo, lang: str) -> dict:
    rise, set_, polar = sun_times(lat, lon, d)
    src = {"label": SUN_SRC["label_en" if lang == "en" else "label"], "url": SUN_SRC["url"]}
    if polar:
        return {"ok": True, "polar": polar, "source": src}
    length = int(round((set_ - rise).total_seconds() / 60))
    return {"ok": True, "rise": rise.astimezone(zone).strftime("%H:%M"), "set": set_.astimezone(zone).strftime("%H:%M"),
            "length_min": length, "source": src}  # fmt: skip


# ---------------------------------------------------------------- the place


def _fold(s: str) -> str:
    return cal.fold(s)


def reverse_commune(ctx, lat: float, lon: float) -> dict | None:
    """The French commune at rounded coordinates (geo.api.gouv.fr), or None (abroad, at sea, service down)."""
    from .commune import FIELDS, _commune

    lat, lon = round(float(lat), 2), round(float(lon), 2)  # ≈ 1 km: never more precise than that leaves Bird
    data = http.get(ctx, http.url(GEO_COMMUNES, {"lat": f"{lat:.2f}", "lon": f"{lon:.2f}", "fields": FIELDS}),
                    store=False)  # a position is never written to the cache  # fmt: skip
    rows = [c for c in (_commune(x) for x in (data if isinstance(data, list) else [])) if c]
    return rows[0] if rows else None


def resolve_place(args: dict, ctx, lang: str) -> tuple[str, str, str]:
    """(what to look up, how it was given: words | home | position | '', why not: '' | position_abroad |
    position_failed)."""
    asked = " ".join(str(args.get("place") or "").split())[:80]
    if asked:
        return asked, "words", ""
    home = getattr(ctx, "home", None)
    if not isinstance(home, dict):
        return "", "", ""
    name = " ".join(str(home.get("name") or "").split())[:80]
    if name and not re.search(r"[<>{}\[\]\\|\"\n]", name):
        return name, "home", ""
    lat, lon = home.get("lat"), home.get("lon")
    if isinstance(lat, (int, float)) and isinstance(lon, (int, float)) and -90 <= lat <= 90 and -180 <= lon <= 180:
        try:
            c = reverse_commune(ctx, lat, lon)
        except ToolError:
            return "", "", "position_failed"
        if c is None:
            return "", "", "position_abroad"
        http.cite(ctx, GEO_PAGE)
        dept = (c.get("dept") or {}).get("name") or ""
        return (f"{c['name']}, {dept}" if dept and dept != c["name"] else c["name"]), "position", ""
    return "", "", ""


# ---------------------------------------------------------------- sections


def weather_section(ctx, query: str, lang: str, tomorrow: bool = False) -> tuple[dict, dict | None]:
    """(section, the weather card it was cut from) — get_weather itself, on the same context (cache, caps)."""
    from birds.harness.tools.weather import get_weather

    saved = ctx.step_info
    try:
        get_weather({"place": query, **({"day": _t(lang, "demain", "tomorrow")} if tomorrow else {})}, ctx)
        w = (ctx.step_info or {}).get("widget")
    except ToolError as e:
        return {"ok": False, "why": "not_found" if "no place" in str(e).lower() else "unavailable"}, None
    finally:
        ctx.step_info = saved
    if not isinstance(w, dict):
        return {"ok": False, "why": "not_found"}, None
    s = w["summary"]
    picked, seen = [], set()
    marks = (9, 12, 15, 18) if tomorrow else (6, 9, 12, 15, 18, 21)
    for h in w.get("hours") or []:
        hh = int(h["t"][11:13])
        if hh in marks and h["t"] not in seen and len(picked) < 4:
            seen.add(h["t"])
            picked.append({"t": h["t"], "temp": round(h["temp"]), "icon": h.get("icon") or "unknown",
                           "rain": h.get("rain")})  # fmt: skip
    return {
        "ok": True, "now": s.get("temp") if s.get("kind") == "now" else None, "min": s.get("min"), "max": s.get("max"),
        "icon": s.get("icon"),
        "label": s.get("label"), "rain_mm": s.get("rain_mm"), "rain_prob": s.get("rain_prob"),
        "wind_kmh": s.get("wind_kmh"), "at": s.get("at", ""), "hours": picked, "updated": w.get("updated", ""),
        "source": w["source"], "license": w["license"],
    }, w  # fmt: skip


def school_zone(place: dict) -> str:
    """A, B, C or corse for a town of metropolitan France (its region), else ''."""
    if place.get("cc") != "FR":
        return ""
    for part in str(place.get("region") or "").split(","):
        z = REGION_ZONE.get(_fold(part).replace("’", "'"))
        if z:
            return z
    return ""


def calendar_section(ctx, today: date, place: dict, lang: str) -> dict:
    """Working day or not, the next public holiday (France unless the town is in a country Nager.Date covers),
    and in metropolitan France the school holidays of the town's zone."""
    cc = place.get("cc") or "FR"
    zone = "metropole" if cc == "FR" else (cc if cc in cal.COUNTRIES else "")
    if not zone:
        return {"ok": False, "why": "country"}
    table, page = cal.holidays(ctx, zone, today.year)
    nxt = None
    for y in (today.year, today.year + 1):
        t = table if y == today.year else cal.holidays(ctx, zone, y)[0]
        for k, h in sorted(t.items()):
            d = date.fromisoformat(k)
            if d > today and not h["regional"]:
                nxt = {"d": k, "name": (h.get("en") or h["name"]) if lang == "en" else h["name"],
                       "in_days": (d - today).days, "wd": d.weekday()}  # fmt: skip
                break
        if nxt:
            break
    h = table.get(today.isoformat())
    fr_side = zone in cal.FR_ZONES
    out = {
        "ok": True, "zone": cal.zone_label(zone, lang), "wd": today.weekday(), "workday": cal.workday(today, table),
        "holiday": ((h.get("en") or h["name"]) if lang == "en" else h["name"]) if h else None, "next_holiday": nxt,
        "source": {"label": "calendrier.api.gouv.fr" if fr_side else "Nager.Date", "url": page},
        "license": dict(zip(("label", "url"), cal.FR_LICENSE if fr_side else cal.NAGER_LICENSE, strict=True)),
    }  # fmt: skip
    http.cite(ctx, page)
    z = school_zone(place)
    if z:
        out["school"] = _school(ctx, z, today, lang)
    return out


def _school(ctx, z: str, today: date, lang: str) -> dict:
    from . import school

    try:
        got = school.periods(ctx, [z], today, today + timedelta(days=300))
    except ToolError:
        return {"ok": False, "zone": school.zone_label(z, lang)}
    p = next((p for p in got if school.status(p, today) in ("current", "future")), None)
    http.cite(ctx, school.PAGE)
    base = {"ok": True, "zone": school.zone_label(z, lang), "source": {"label": school.LABEL, "url": school.PAGE},
            "license": dict(zip(("label", "url"), school.LICENSE, strict=True))}  # fmt: skip
    if p is None:
        return base | {"status": "none"}
    st = school.status(p, today)
    return base | {"status": st, "name": p["name"], "start": p["start"], "last": p["last"], "resume": p["resume"],
                   "in_days": (date.fromisoformat(p["start"]) - today).days if st == "future" else 0}  # fmt: skip


def _outlet(url: str, given: str) -> str:
    host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    for h, name in OUTLETS.items():
        if host == h or host.endswith("." + h):
            return name
    g = http.clean(given, 40)
    return g if g and not g.lower().startswith(("bing", "google", "yahoo", "qwant", "duckduckgo", "brave")) else host


def _when(raw: str, now: datetime, zone: ZoneInfo) -> tuple[str, int | None]:
    """(local « YYYY-MM-DDTHH:MM », minutes ago) of a headline's date, or ('', None) when unreadable or too old."""
    s = str(raw or "").strip()
    if not s:
        return "", None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return "", None
    if d.tzinfo is None:
        d = d.replace(tzinfo=UTC)
    ago = int((now - d).total_seconds() // 60)
    if ago < -60 or ago > 36 * 60:  # a date in the future or older than a day and a half: not shown as fresh
        return "", None
    return d.astimezone(zone).strftime("%Y-%m-%dT%H:%M"), max(0, ago)


def news_section(ctx, town: str, lang: str, now: datetime, zone: ZoneInfo) -> dict:
    """Headlines of the past day from the search engine's news search: national first, then the town's own."""
    from birds.harness import safety
    from birds.harness.tools import search as S

    if ctx.search is None:
        return {"ok": False, "why": "none"}
    items: list[dict] = []
    seen: set[str] = set()
    label, codes = "", []
    for scope, query, n in (("national", NEWS_ASK[lang], NATIONAL), ("local", town, LOCAL)):
        if not query:
            continue
        got, lab, code = S.news(ctx.search, query, n + 4, lang)
        codes.append(code)
        label = label or lab
        kept = 0
        for r in safety.clean_results(got):
            url = http.link(r.get("url"))
            title = http.clean(r.get("title"), MAX_TITLE)
            key = _fold(title)[:60]
            if not url or len(title) < 12 or key in seen or url in seen:
                continue
            at, ago = _when(r.get("date"), now, zone)
            seen |= {key, url}
            items.append({"title": title, "url": url, "outlet": _outlet(url, r.get("outlet", "")), "at": at,
                          "ago": ago, "scope": scope})  # fmt: skip
            kept += 1
            if kept >= n:
                break
    if not items:
        why = "none" if all(c == "none" for c in codes) else "unavailable" if "unavailable" in codes else "empty"
        return {"ok": False, "why": why}
    return {"ok": True, "items": items, "via": label, "license": {"label": NEWS_LICENSE["label_en" if lang == "en"
                                                                                       else "label"]}}  # fmt: skip


def markets_section(ctx, now: datetime, lang: str) -> dict:
    """EUR/USD at the ECB's reference rate and, with the licensed feed's key, the CAC 40's last close. Only what was
    published at ``now``: the ECB's rate of a day comes out around 16:00 in Frankfurt (a morning shows the day
    before's); a session still open is not a close (``finance._closed_only``)."""
    from . import finance as F
    from .markets import resolve

    items, srcs = [], []
    paris = now.astimezone(ZoneInfo("Europe/Paris"))
    today = paris.date()

    def add(name: str, rows: list, kind: str, src: dict, digits: int):
        cut = today.isoformat() if kind != "reference" or paris.hour >= 16 else (today - timedelta(days=1)).isoformat()
        rows = [r for r in rows if r[0] <= cut]
        if len(rows) < 2:
            return
        (_, v0), (d1, v1) = rows[-2], rows[-1]
        items.append({"name": name, "last": round(v1, digits), "change_pct": round((v1 / v0 - 1) * 100, 2) if v0 else None,
                      "asof": d1, "kind": kind})  # fmt: skip
        if src not in srcs:
            srcs.append(src)

    if F.licensed(ctx.config):  # the key, or (Bird local) the relay of Bird's site
        inst = resolve("CAC 40")
        try:
            rows, _ = F._twelve(ctx, inst, 14)
            add("CAC 40", rows, "close", {"label": F.TWELVE_SRC["label"], "url": F.TWELVE_SRC["url"],
                                         "license": F.TWELVE_SRC["license_en" if lang == "en" else "license"]}, 2)  # fmt: skip
        except ToolError:
            pass
    try:
        rows, _ = F._ecb(ctx, resolve("euro dollar"), 14, today)
        add("EUR/USD", rows, "reference", {"label": F.ECB_SRC["label_en" if lang == "en" else "label"],
                                           "url": F.ECB_SRC["url"],
                                           "license": F.ECB_SRC["license_en" if lang == "en" else "license"]}, 4)  # fmt: skip
    except ToolError:
        pass
    if not items:
        return {"ok": False, "why": "unavailable"}
    for s in srcs:
        http.cite(ctx, s["url"])
    return {"ok": True, "items": items, "sources": srcs}


# ---------------------------------------------------------------- the tool


def _day_words(d: date, lang: str) -> str:
    if lang == "fr":
        return f"{cal.DOW_FR[d.weekday()]} {d.day}{'er' if d.day == 1 else ''} {cal.MONTHS_FR[d.month - 1]}"
    return f"{cal.DOW_EN[d.weekday()]} {d.day} {cal.MONTHS_EN[d.month - 1]}"


def get_brief(args: dict, ctx) -> str:
    lang = http.lang_of(ctx)
    now = getattr(ctx, "now", None) or datetime.now(UTC)
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    tomorrow = args.get("day") == "tomorrow"
    query, via, why = resolve_place(args, ctx, lang)
    with toolcache.private(via == "position"):  # a place found from the person's position: nothing of it is shared
        return _brief(args, ctx, lang, now, tomorrow, query, via, why)


def _brief(args: dict, ctx, lang: str, now: datetime, tomorrow: bool, query: str, via: str, why: str) -> str:
    place: dict = {"name": "", "region": "", "cc": "", "via": via}
    zone_name = "Europe/Paris"
    weather, sun = {"ok": False, "why": why or "no_place"}, {"ok": False, "why": why or "no_place"}
    card = None
    if query:
        weather, card = weather_section(ctx, query, lang, tomorrow)
        if card:
            p = card["place"]
            region = p.get("region") or ""
            country = region.split(", ")[-1] if region else ""
            place |= {"name": p["name"], "region": region.removesuffix(", " + country) if country != region else "",
                      "cc": _country_code(country)}  # fmt: skip
            zone_name = card.get("tz") or zone_name
        else:
            sun = {"ok": False, "why": weather.get("why", "not_found")}
            place["asked"] = query.split(",")[0][:60] if via == "words" else ""
    zone = ZoneInfo(zone_name)
    day = now.astimezone(zone).date() + timedelta(days=1 if tomorrow else 0)
    if card:
        sun = sun_section(card["place"]["lat"], card["place"]["lon"], day, zone, lang)
    try:
        calendar = calendar_section(ctx, day, place, lang)
    except ToolError:
        calendar = {"ok": False, "why": "unavailable"}
    news = news_section(ctx, place["name"], lang, now, zone)
    markets = markets_section(ctx, now, lang) if args.get("markets") != "no" else {"ok": False, "why": "off"}
    energy = energy_section(ctx, now, lang, place, tomorrow)
    w = {
        "type": "brief", "v": V, "date": day.isoformat(), "day": "tomorrow" if tomorrow else "today", "tz": zone_name,
        "at": now.astimezone(zone).strftime("%H:%M"), "place": place, "weather": weather, "sun": sun,
        "calendar": calendar, "news": news, "markets": markets, "energy": energy,
    }  # fmt: skip
    ok = sum(1 for k in ("weather", "calendar", "news", "markets") if w[k].get("ok"))
    if not ok and not sun.get("ok"):
        raise ToolError("none of the brief's sources answered: say so calmly and offer to try again in a minute")
    ctx.step_info = {"widget": w, "label": _t(lang, "Brief du matin", "Morning brief"), "found": ok}
    return _text(w, lang, ctx)


def energy_section(ctx, now: datetime, lang: str, place: dict, tomorrow: bool) -> dict:
    """The day's energy (energy.brief_section): only where the national mix is the grid's, mainland France. A town
    abroad shows no section at all (``why: country``), nor a town whose country is unknown; with no town at all, the
    national mix is shown (the brief speaks French first). A failure, a calm « unavailable »."""
    from . import energy

    unknown = place.get("name") and place.get("cc") != "FR"  # a town found, its country not: never assume France
    if unknown or place.get("cc") not in ("", "FR") or (place.get("region") and re.search(
            r"guadeloupe|martinique|guyane|r[ée]union|mayotte|corse", _fold(place["region"]))):  # fmt: skip
        return {"ok": False, "why": "country"}
    return energy.brief_section(ctx, now, lang, tomorrow)


def _country_code(country: str) -> str:
    from birds.harness.tools.opendata import countries

    got = countries.find(country) if country else []
    return str(got[0]) if got and len(str(got[0])) == 2 else ""


def _num(x, lang: str) -> str:
    s = f"{x:g}" if isinstance(x, float) else str(x)
    return s.replace(".", ",") if lang == "fr" else s


def _text(w: dict, lang: str, ctx) -> str:
    """What the model reads: the day's facts with their numbers, and how to write about them. No headline."""
    d = date.fromisoformat(w["date"])
    p, wx, sun, c, news, mk = w["place"], w["weather"], w["sun"], w["calendar"], w["news"], w["markets"]
    en = w.get("energy") or {}
    fr = lang == "fr"
    bits = [(f"Brief du {_day_words(d, lang)}" if fr else f"Brief for {_day_words(d, lang)}")
            + (f", {p['name']}" if p["name"] else "")]  # fmt: skip
    if wx.get("ok"):
        n = http.cite(ctx, wx["source"]["url"])
        t = [wx["label"].lower()] if wx.get("icon") != "unknown" and wx.get("label") else []
        if wx.get("now") is not None:
            t.append(f"{_num(wx['now'], lang)} °C " + ("maintenant" if fr else "now"))
        if wx.get("min") is not None:
            t.append(f"{wx['min']} à {wx['max']} °C" if fr else f"{wx['min']} to {wx['max']} °C")
        if wx.get("rain_mm"):
            t.append(f"pluie {_num(wx['rain_mm'], lang)} mm" if fr else f"rain {_num(wx['rain_mm'], lang)} mm")
        elif wx.get("rain_mm") == 0:
            t.append("pas de pluie prévue" if fr else "no rain expected")
        bits.append(("Météo (prévision MET Norway) : " if fr else "Weather (MET Norway forecast): ") + ", ".join(t)
                     + f" [{n}]")  # fmt: skip
    elif wx.get("why") == "no_place":
        bits.append("Aucune ville connue : la fiche propose de la saisir ou d'utiliser la position ; ne devine pas la "
                    "ville de l'utilisateur" if fr else "No town known: the card offers to type one or use the "
                    "position; do not guess the user's town")  # fmt: skip
    elif wx.get("why") in ("position_abroad", "position_failed"):
        bits.append("La position n'a pas pu être reliée à une commune française : la fiche demande la ville" if fr
                    else "The position could not be matched to a French commune: the card asks for the town")  # fmt: skip
    else:
        bits.append(
            f"Météo indisponible pour « {p.get('asked') or ''} »" if fr else "Weather unavailable for that place"
        )
    if sun.get("ok") and sun.get("rise"):
        bits.append(f"Soleil : lever {sun['rise']}, coucher {sun['set']} (calcul de Bird)" if fr else
                    f"Sun: rises {sun['rise']}, sets {sun['set']} (computed by Bird)")  # fmt: skip
    if c.get("ok"):
        n = http.cite(ctx, c["source"]["url"])
        day = (f"jour férié ({c['holiday']})" if c["holiday"] else "jour ouvré" if c["workday"] else "pas un jour ouvré"
               ) if fr else (f"public holiday ({c['holiday']})" if c["holiday"] else "working day" if c["workday"]
                             else "not a working day")  # fmt: skip
        nh = c.get("next_holiday")
        if nh:
            day += (f" ; prochain jour férié : {nh['name']} le {nh['d']}, dans {nh['in_days']} jours" if fr else
                    f"; next public holiday: {nh['name']} on {nh['d']}, in {nh['in_days']} days")  # fmt: skip
        s = c.get("school") or {}
        if s.get("ok") and s.get("status") == "current":
            day += f" ; {s['name']} en cours ({s['zone']})" if fr else f"; {s['name']} under way ({s['zone']})"
        elif s.get("ok") and s.get("status") == "future":
            day += (f" ; prochaines vacances ({s['zone']}) : {s['name']} le {s['start']}" if fr else
                    f"; next school holidays ({s['zone']}): {s['name']} on {s['start']}")  # fmt: skip
        bits.append(("Calendrier : " if fr else "Calendar: ") + day + f" [{n}]")
    if mk.get("ok"):
        parts = []
        for it in mk["items"]:
            ch = it.get("change_pct")
            parts.append(f"{it['name']} {_num(it['last'], lang)} ({it['asof']}"
                         + (f", {'+' if ch > 0 else ''}{_num(ch, lang)} %" if ch is not None else "") + ")")  # fmt: skip
        n = http.cite(ctx, mk["sources"][0]["url"])
        bits.append(("Marchés : " if fr else "Markets: ") + "; ".join(parts) + f" [{n}]")
    if en.get("ok"):
        from .energy import hm

        n = http.cite(ctx, en["source"]["url"])
        s = en.get("slot") or {}
        line = (f"Énergie (mix électrique national, RTE éCO2mix) : {en['co2']} g CO₂/kWh à {hm(en['at'], lang)}"
                if fr else f"Energy (national electricity mix, RTE éCO2mix): {en['co2']} g CO₂/kWh at {hm(en['at'], lang)}")
        if s.get("better"):
            line += (f", créneau plus vert estimé {hm(s['start'], lang)}-{hm(s['end'], lang)} (≈ {s['co2']} g)" if fr
                     else f", estimated greener slot {hm(s['start'], lang)}-{hm(s['end'], lang)} (≈ {s['co2']} g)")
        bits.append(line + f" [{n}]")
    k = len(news.get("items") or [])
    if fr:
        news_line = (f"{k} titres de presse des dernières 24 h sont listés dans la fiche, avec leurs liens. Ne les "
                     "résume pas et n'écris aucune actualité toi-même : tu ne les as pas lus."
                     if k else "Pas de titres de presse disponibles : n'en invente aucun.")  # fmt: skip
        return ". ".join(bits) + ". " + news_line + (
            " Une fiche « Brief du matin » est affichée sous ta réponse : écris 1 ou 2 phrases chaleureuses et "
            "utiles (la tenue à prévoir, le jour), sans recopier tous les chiffres ; cite les sources [n] des faits "
            "que tu reprends ; n'invente rien.")  # fmt: skip
    news_line = (f"{k} news headlines from the past 24 h are listed in the card, with their links. Do not summarise "
                 "them and write no news yourself: you have not read them." if k else
                 "No headlines available: invent none.")  # fmt: skip
    return (
        ". ".join(bits)
        + ". "
        + news_line
        + (
            " A « Morning brief » card is shown under your answer: write 1 or 2 warm, useful sentences (what to wear, "
            "the day), without repeating every figure; cite the sources [n] of the facts you use; invent nothing."
        )
    )
