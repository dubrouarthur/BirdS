"""air_quality: the air and the pollens at a place, now and over the coming days, from the Open-Meteo Air Quality
API (keyless; forecasts of the Copernicus Atmosphere Monitoring Service, CAMS; data under CC BY 4.0).

« Qualité de l'air à Lille », « pollens à Lyon cette semaine », « air quality in Paris today »: the place is found with
Bird's own geocoder (birds/harness/geo.py, as the weather card), then **one** request reads the current hour (the
European Air Quality Index and its sub-indices for PM2.5, PM10, NO₂ and O₃, their concentrations, six pollens) and four
days of hourly index and pollens. The card says the index's band **in words** (the bands are those of the European
index: 0-20 good, 20-40 fair, 40-60 moderate, 60-80 poor, 80-100 very poor, above 100 extremely poor), the pollutant
that drives it, each pollutant with its own band, the coming 24 hours, a line per day, and the pollens (Europe only:
elsewhere the API gives none, and the card says so). Bird adds no threshold of its own: a pollen has a concentration,
never a « risk level »; the note says it is a modelled landmark, not a medical opinion.

Verified live on 2026-12-09 (tests/fixtures/openmeteo_air_*.json): fields and units as below, ``null`` pollens
outside Europe, zeros out of season, HTTP 400 ``{"error": true, "reason": …}`` on a bad coordinate, a current time
that may sit between two hours (« 21:30 » in Asia/Kolkata).
"""

from __future__ import annotations

import math
import re

from birds.harness import geo
from birds.harness.guard import ToolError

from . import http

API = "https://air-quality-api.open-meteo.com/v1/air-quality"
PAGE = "https://open-meteo.com/en/docs/air-quality-api"
SOURCE = {"label": "Open-Meteo.com", "url": "https://open-meteo.com/"}
# the model behind the figures: Open-Meteo asks for CAMS to be credited with it
PROVIDER = {"label": "CAMS (Copernicus Atmosphere Monitoring Service)", "url": "https://atmosphere.copernicus.eu/"}
LICENSE = {"label": "CC BY 4.0", "url": "https://creativecommons.org/licenses/by/4.0/"}
POLLUTANTS = ("pm2_5", "pm10", "nitrogen_dioxide", "ozone")
POLLENS = ("alder", "birch", "grass", "mugwort", "olive", "ragweed")
CURRENT = ("european_aqi," + ",".join(f"european_aqi_{p}" for p in POLLUTANTS) + "," + ",".join(POLLUTANTS) + ","
           + ",".join(f"{p}_pollen" for p in POLLENS))  # fmt: skip
HOURLY = "european_aqi," + ",".join(f"{p}_pollen" for p in POLLENS)
DAYS = 4
HOURS_SHOWN = 24
# the European Air Quality Index's bands (upper bound excluded), worst last
BANDS = ((20, "good"), (40, "fair"), (60, "moderate"), (80, "poor"), (100, "very_poor"), (math.inf, "extreme"))
BAND_FR = {"good": "bon", "fair": "moyen", "moderate": "dégradé", "poor": "mauvais", "very_poor": "très mauvais",
           "extreme": "extrêmement mauvais"}  # fmt: skip
BAND_EN = {"good": "good", "fair": "fair", "moderate": "moderate", "poor": "poor", "very_poor": "very poor",
           "extreme": "extremely poor"}  # fmt: skip
NAME_FR = {"pm2_5": "particules fines PM2,5", "pm10": "particules PM10", "nitrogen_dioxide": "dioxyde d'azote (NO₂)",
           "ozone": "ozone (O₃)", "alder": "aulne", "birch": "bouleau", "grass": "graminées", "mugwort": "armoise",
           "olive": "olivier", "ragweed": "ambroisie"}  # fmt: skip
NAME_EN = {"pm2_5": "fine particles PM2.5", "pm10": "PM10 particles", "nitrogen_dioxide": "nitrogen dioxide (NO₂)",
           "ozone": "ozone (O₃)", "alder": "alder", "birch": "birch", "grass": "grass", "mugwort": "mugwort",
           "olive": "olive", "ragweed": "ragweed"}  # fmt: skip
_TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d")


def band(index) -> str:
    """The European index's band of an index value ('' when there is none)."""
    v = _num(index)
    if v is None or v < 0:
        return ""
    return next(name for top, name in BANDS if v < top)


def _num(v) -> float | None:
    ok = isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and abs(v) < 1e6
    return float(v) if ok else None


def _r(v, digits: int = 1):
    x = _num(v)
    if x is None:
        return None
    x = round(x, digits)
    return int(x) if x == int(x) else x


def _series(hourly: dict, key: str, n: int) -> list:
    got = hourly.get(key)
    out = [_num(x) for x in got[:n]] if isinstance(got, list) else []
    return out + [None] * (n - len(out))


def card(place: dict, data: dict) -> dict | None:
    """The card's data from one Open-Meteo answer (pure: the tests and the demo call it on recorded answers).
    ``None`` when the answer holds no current index (nothing is shown rather than a card of dashes)."""
    cur = data.get("current") if isinstance(data, dict) else None
    hourly = data.get("hourly") if isinstance(data, dict) else None
    if not isinstance(cur, dict) or not isinstance(hourly, dict):
        return None
    at = str(cur.get("time") or "")[:16]
    aqi = _num(cur.get("european_aqi"))
    if aqi is None or not _TIME.fullmatch(at):
        return None
    times = [str(t)[:16] for t in hourly.get("time") or [] if _TIME.fullmatch(str(t)[:16])][: DAYS * 24 + 24]
    n = len(times)
    idx = _series(hourly, "european_aqi", n)
    pollutants = []
    for key in POLLUTANTS:
        value, sub = _num(cur.get(key)), _num(cur.get(f"european_aqi_{key}"))
        if value is not None:
            pollutants.append({"key": key, "value": _r(value), "index": _r(sub, 0), "band": band(sub)})
    ranked = sorted((p for p in pollutants if p["index"] is not None), key=lambda p: -p["index"])
    # the coming hours, from the current one (« 21:30 » sits in the hour that began at 21:00)
    start = max((i for i, t in enumerate(times) if t <= at), default=0)
    hours = [{"t": times[i], "aqi": _r(idx[i], 0), "band": band(idx[i])}
             for i in range(start, min(start + HOURS_SHOWN, n)) if idx[i] is not None]  # fmt: skip
    pol = {p: _series(hourly, f"{p}_pollen", n) for p in POLLENS}
    days = []
    for d in sorted({t[:10] for t in times})[:DAYS]:
        rows = [i for i, t in enumerate(times) if t[:10] == d]
        vals = [idx[i] for i in rows if idx[i] is not None]
        if not vals:
            continue
        peaks = {p: max((pol[p][i] for i in rows if pol[p][i] is not None), default=None) for p in POLLENS}
        top = max(((v, p) for p, v in peaks.items() if v), default=None)
        days.append({"d": d, "min": _r(min(vals), 0), "max": _r(max(vals), 0), "band": band(max(vals)),
                     "pollen": {"key": top[1], "value": _r(top[0])} if top else None})  # fmt: skip
    # pollens: ``null`` everywhere outside Europe (no card section, said); zeros out of season (said too)
    now_pol = {p: _num(cur.get(f"{p}_pollen")) for p in POLLENS}
    covered = any(v is not None for v in now_pol.values()) or any(x is not None for s in pol.values() for x in s)
    items = []
    for p in POLLENS:
        peak = max((x for x in pol[p][start:] if x is not None), default=None)
        if (now_pol[p] or 0) > 0 or (peak or 0) > 0:
            items.append({"key": p, "value": _r(now_pol[p] or 0.0), "peak": _r(peak or 0.0)})
    items.sort(key=lambda x: -max(x["value"], x["peak"]))
    return {
        "type": "air", "v": 1,
        "place": {"name": http.clean(place.get("name"), 80), "region": http.clean(place.get("region"), 120),
                  "country_code": str(place.get("country_code") or "")[:2].upper(),
                  "lat": place.get("lat"), "lon": place.get("lon")},
        "tz": http.clean(data.get("timezone"), 40), "at": at,
        "now": {"aqi": _r(aqi, 0), "band": band(aqi), "lead": ranked[0]["key"] if ranked else "",
                "pollutants": pollutants},
        "hours": hours, "days": days,
        "pollen": {"covered": covered, "items": items},
        "unit": "µg/m³", "pollen_unit": "grains/m³",
        "source": SOURCE, "provider": PROVIDER, "license": LICENSE,
    }  # fmt: skip


def fetch(ctx, lat: float, lon: float) -> dict:
    # two decimals (about a kilometre; the model's grid is ten times coarser): one cache entry per town, and never
    # the exact point of an address
    data = http.get(ctx, http.url(API, {"latitude": f"{lat:.2f}", "longitude": f"{lon:.2f}", "current": CURRENT,
                                        "hourly": HOURLY, "timezone": "auto", "forecast_days": DAYS}))  # fmt: skip
    return data if isinstance(data, dict) else {}


def _fr(x) -> str:
    return f"{x:g}".replace(".", ",") if isinstance(x, (int, float)) else "?"


def air_quality(args: dict, ctx) -> str:
    lang = http.lang_of(ctx)
    q = " ".join(str(args.get("place") or args.get("name") or "").split())[:120]
    if len(q) < 2:
        raise ToolError("place is empty: ask the user which town")
    if getattr(ctx, "attached", False):
        from birds.harness.tools.places import own_words

        if not own_words(q, ctx.request):  # a town read in an attached file is never looked up
            raise ToolError("a place read in an attached file is never looked up; ask the user to type the town")
    hits = geo.Geocoder(ctx).search(q, limit=5, lang=lang)
    if not hits:
        ctx.step_info = {"found": 0}
        return (f"Aucun lieu trouvé pour « {q} ». Demande à l'utilisateur de préciser la ville ; n'invente aucun "
                "indice de qualité de l'air." if lang == "fr" else
                f"No place found for '{q}'. Ask the user which town; invent no air-quality figure.")  # fmt: skip
    # « Valence », « Aix »: the most important place of that name (a city before villages), as the weather card
    hit = sorted(hits, key=lambda h: -(h.importance or 0.0))[0]
    region = ", ".join(x for x in (hit.region if hit.region != hit.name else "", hit.country) if x)
    place = {"name": hit.name, "region": region, "country_code": hit.country_code,
             "lat": round(hit.lat, 2), "lon": round(hit.lon, 2)}  # fmt: skip
    w = card(place, fetch(ctx, hit.lat, hit.lon))
    if w is None:
        ctx.step_info = {"found": 0}
        return (f"Open-Meteo ne donne pas d'indice de qualité de l'air pour {hit.name} en ce moment. Dis-le "
                "simplement ; n'invente aucun chiffre." if lang == "fr" else
                f"Open-Meteo gives no air-quality index for {hit.name} right now. Say so; invent no figure.")  # fmt: skip
    n = http.cite(ctx, PAGE)
    ctx.step_info = {"widget": w, "label": "Open-Meteo", "found": 1}
    now, names, bands = w["now"], (NAME_FR if lang == "fr" else NAME_EN), (BAND_FR if lang == "fr" else BAND_EN)
    num = _fr if lang == "fr" else (lambda x: f"{x:g}" if isinstance(x, (int, float)) else "?")
    pols = "; ".join(f"{names[p['key']]} {num(p['value'])} µg/m³" + (f" ({bands[p['band']]})" if p["band"] else "")
                     for p in now["pollutants"])  # fmt: skip
    days = "; ".join(f"{d['d']} : {num(d['min'])}-{num(d['max'])} ({bands[d['band']]})" for d in w["days"])
    pl = w["pollen"]
    if lang == "fr":
        pollen = ("pollens non disponibles ici (Europe seulement)" if not pl["covered"] else
                  "aucun pollen modélisé sur ces jours" if not pl["items"] else
                  "pollens : " + ", ".join(f"{names[i['key']]} {num(i['value'])} grains/m³ (pic à venir "
                                           f"{num(i['peak'])})" for i in pl["items"][:4]))  # fmt: skip
        lead = f", tiré par {names[now['lead']]}" if now["lead"] else ""
        return (f"Qualité de l'air à {hit.name} (Open-Meteo, prévisions CAMS / Copernicus), à {w['at'][11:]} heure "
                f"locale : indice européen {num(now['aqi'])}, « {bands[now['band']]} »{lead}. {pols}. Par jour (mini-"
                f"maxi de l'indice) : {days}. {pollen[:1].upper() + pollen[1:]}. Une fiche est affichée sous ta réponse : réponds en "
                f"2 phrases avec ces faits exacts ; c'est un repère modélisé, pas une mesure de station ni un avis "
                f"médical ; n'ajoute aucun chiffre ni conseil de santé. Source à citer : [{n}].")  # fmt: skip
    pollen = ("pollens not available here (Europe only)" if not pl["covered"] else
              "no pollen modelled over these days" if not pl["items"] else
              "pollens: " + ", ".join(f"{names[i['key']]} {num(i['value'])} grains/m³ (coming peak {num(i['peak'])})"
                                      for i in pl["items"][:4]))  # fmt: skip
    lead = f", driven by {names[now['lead']]}" if now["lead"] else ""
    return (f"Air quality in {hit.name} (Open-Meteo, CAMS / Copernicus forecasts), at {w['at'][11:]} local time: "
            f"European index {num(now['aqi'])}, '{bands[now['band']]}'{lead}. {pols}. Per day (index min-max): {days}. "
            f"{pollen[:1].upper() + pollen[1:]}. A card is shown under your answer: answer in 2 sentences with these exact facts; "
            f"it is a modelled landmark, not a station measurement nor medical advice; add no figure and no health "
            f"advice. Source to cite: [{n}].")  # fmt: skip
