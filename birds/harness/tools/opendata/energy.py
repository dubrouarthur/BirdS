"""energy_now: « l'électricité est-elle verte en ce moment ? », « quand lancer ma machine ce soir ? » — the French
electricity mix right now, from RTE's éCO2mix real-time data as ODRÉ (Open Data Réseaux Énergies) publishes it,
keyless, under the Licence Ouverte v2.0 (Etalab).

One request to the ``eco2mix-national-tr`` export (metropolitan France, quarter-hourly): the last eight days of the
carbon intensity of the electricity produced in France (``taux_co2``, g CO₂/kWh, RTE's own figure), the production by
source and the physical exchanges. From it, computed here and nowhere else:

- **now**: the latest published point (its time and the publication lag shown), the mix by source, the low-carbon
  share, and how it ranks among the hours of the past seven days (the verdict: greener than usual, usual, or more
  carbon than usual: never a judgement on the person);
- **the curve**: the past 24 hours measured, hour by hour;
- **the next hours**: an ESTIMATE, labelled so everywhere: for each coming hour, the median of the same hour of the
  day over the past seven days. Open data publishes no carbon forecast; this is a habit of the grid, not a forecast;
- **the greener slot**: the two consecutive hours of lowest estimate in the window asked (the coming 24 h, tonight,
  the rest of today, tomorrow), with how much lower it is than now.

What the card never says: that this is the electricity Bird itself uses. The national mix is the grid's, not Bird's
supply (``NOTE``); « Rapprocher les besoins de l'énergie disponible » here means moving one's own heavy uses to the
hours when the grid is greenest. The answer is kept 15 minutes (``cachepolicy`` kind « energy »): RTE publishes every
quarter of an hour.
"""

from __future__ import annotations

import statistics
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from birds.harness.guard import ToolError

from . import http

DATASET = "eco2mix-national-tr"
API = f"https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets/{DATASET}/exports/json"
PAGE = f"https://odre.opendatasoft.com/explore/dataset/{DATASET}/"
SOURCE = {"label": "RTE éCO2mix · ODRÉ", "url": PAGE}
LICENSE = {"label": "Licence Ouverte v2.0 (Etalab)", "url": "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"}
PARIS = ZoneInfo("Europe/Paris")
V = 1
DAYS = 8  # the past week at the same hour (7 days) plus today
SLOT_HOURS = 2  # a heavy use (a wash, a dishwasher, a long computation) fits in two hours
MIN_DAYS = 3  # fewer days at an hour of the day: no estimate for it (never a guess from one day)
BETTER = 0.10  # a slot is « greener » when its estimate is at least 10 % below the latest measure

# the sources of the mix, in the card's order: low-carbon first, then fossil (key -> is it low-carbon)
SOURCES: tuple[tuple[str, bool], ...] = (
    ("nucleaire", True), ("hydraulique", True), ("eolien", True), ("solaire", True), ("bioenergies", True),
    ("gaz", False), ("charbon", False), ("fioul", False),
)  # fmt: skip
FIELDS = ",".join(["date_heure", "consommation", *[k for k, _ in SOURCES], "pompage", "ech_physiques", "taux_co2"])
WHENS = ("next", "tonight", "today", "tomorrow")
NAMES = {
    "fr": {"nucleaire": "Nucléaire", "hydraulique": "Hydraulique", "eolien": "Éolien", "solaire": "Solaire",
           "bioenergies": "Bioénergies", "gaz": "Gaz", "charbon": "Charbon", "fioul": "Fioul"},
    "en": {"nucleaire": "Nuclear", "hydraulique": "Hydro", "eolien": "Wind", "solaire": "Solar",
           "bioenergies": "Bioenergy", "gaz": "Gas", "charbon": "Coal", "fioul": "Oil"},
}  # fmt: skip


def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _when(raw) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(raw or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return (d if d.tzinfo else d.replace(tzinfo=UTC)).astimezone(PARIS)


def rows_of(data) -> list[dict]:
    """The export's rows (a JSON list; the records API's ``results`` too), each with its local time and its
    intensity, oldest first. A row without a time or an intensity is dropped (the coming quarters of the day carry
    only the consumption forecast)."""
    raw = data if isinstance(data, list) else (data or {}).get("results") if isinstance(data, dict) else None
    out = []
    for r in raw if isinstance(raw, list) else []:
        if not isinstance(r, dict):
            continue
        t, co2 = _when(r.get("date_heure")), _num(r.get("taux_co2"))
        if t is None or co2 is None or not 0 <= co2 < 2000:
            continue
        out.append({**r, "_t": t, "_co2": co2})
    out.sort(key=lambda r: r["_t"])
    return out


def hourly(rows: list[dict]) -> dict[datetime, float]:
    """Mean intensity per local hour (the quarter-hours of 10:00-10:45 make 10:00)."""
    by: dict[datetime, list[float]] = {}
    for r in rows:
        by.setdefault(r["_t"].replace(minute=0, second=0, microsecond=0), []).append(r["_co2"])
    return {h: sum(v) / len(v) for h, v in sorted(by.items())}


def _mix(r: dict, lang: str) -> dict:
    parts = []
    for key, low in SOURCES:
        mw = _num(r.get(key))
        if mw is not None and mw > 0:
            parts.append({"key": key, "name": NAMES[lang][key], "mw": round(mw), "low_carbon": low})
    total = sum(p["mw"] for p in parts)
    for p in parts:
        p["share"] = round(p["mw"] / total, 4) if total else 0.0
    low = sum(p["mw"] for p in parts if p["low_carbon"])
    exch = _num(r.get("ech_physiques"))
    return {
        "parts": parts, "total_mw": round(total), "low_carbon_share": round(low / total, 4) if total else None,
        "consumption_mw": round(c) if (c := _num(r.get("consommation"))) is not None else None,
        # physical exchanges: positive, France imports; negative, it exports
        "imports_mw": round(exch) if exch is not None and exch > 0 else 0,
        "exports_mw": round(-exch) if exch is not None and exch < 0 else 0,
    }  # fmt: skip


def profile(hours: dict[datetime, float], before: datetime) -> dict[int, float]:
    """Median intensity per hour of the day over the seven days before ``before`` (MIN_DAYS at least)."""
    by: dict[int, list[float]] = {}
    for h, v in hours.items():
        if before - timedelta(days=7) <= h < before:
            by.setdefault(h.hour, []).append(v)
    return {k: statistics.median(v) for k, v in by.items() if len(v) >= MIN_DAYS}


def window(when: str, now: datetime) -> tuple[datetime, datetime]:
    """The hours a slot is looked for in: the coming 24 h, tonight (18 h-8 h), the rest of today, tomorrow."""
    nxt = now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    if when == "tonight":
        if now.hour < 8:  # « cette nuit » asked at 2 a.m.: what is left of the night
            return nxt, max(nxt, now.replace(hour=8, minute=0, second=0, microsecond=0))
        start = max(nxt, now.replace(hour=18, minute=0, second=0, microsecond=0))
        end = (now + timedelta(days=1)).replace(hour=8, minute=0, second=0, microsecond=0)
        return start, max(end, start)
    if when == "today":
        return nxt, midnight
    if when == "tomorrow":
        return midnight, midnight + timedelta(days=1)
    return nxt, nxt + timedelta(hours=24)


def _rank(value: float, past: list[float]) -> float | None:
    """Share of the past week's hours with a LOWER intensity than ``value`` (0: the greenest of the week)."""
    if len(past) < 24:
        return None
    return sum(1 for v in past if v < value) / len(past)


def verdict(rank: float | None) -> str:
    """green (among the greenest third of the week's hours) | usual | higher | unknown."""
    if rank is None:
        return "unknown"
    return "green" if rank <= 1 / 3 else "usual" if rank <= 2 / 3 else "higher"


def _iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M")


def card(data, now: datetime, lang: str = "fr", when: str = "next") -> dict | None:
    """The card's data from éCO2mix rows (pure: the tests, the brief and the demo call it on recorded answers)."""
    now = now.astimezone(PARIS)
    when = when if when in WHENS else "next"
    rows = [r for r in rows_of(data) if r["_t"] <= now + timedelta(minutes=5)]
    if not rows:
        return None
    last = rows[-1]
    lag = int((now - last["_t"]).total_seconds() // 60)
    if lag > 36 * 60:  # nothing published for a day and a half: the data are not « now »
        return None
    hours = hourly(rows)
    co2 = round(last["_co2"])
    past = [v for h, v in hours.items() if last["_t"] - timedelta(days=7) <= h < last["_t"]]
    rank = _rank(last["_co2"], past)
    day_ago = last["_t"] - timedelta(hours=24)
    curve = [{"t": _iso(h), "co2": round(v, 1)} for h, v in hours.items() if h > day_ago]
    prof = profile(hours, last["_t"].replace(minute=0, second=0, microsecond=0))
    start, end = window(when, now)
    horizon_end = max(end, now + timedelta(hours=24))
    est, h = [], now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    while h < horizon_end and len(est) < 48:
        if h.hour in prof:
            est.append({"t": _iso(h), "co2": round(prof[h.hour], 1)})
        h += timedelta(hours=1)
    slot = _slot(est, start, end, last["_co2"])
    return {
        "type": "energy", "v": V, "scope": "france", "when": when,
        "now": {"at": _iso(last["_t"]), "lag_min": max(0, lag), "co2": co2, "rank": round(rank, 3) if rank is not None
                else None, "verdict": verdict(rank), "mix": _mix(last, lang)},  # fmt: skip
        "week": {"min": round(min(past)) if past else None, "max": round(max(past)) if past else None,
                 "median": round(statistics.median(past)) if past else None, "hours": len(past)},  # fmt: skip
        "curve": curve, "estimate": est, "slot": slot,
        "window": {"start": _iso(start), "end": _iso(end)},
        "asof": _iso(now),
        "source": SOURCE, "license": LICENSE,
    }  # fmt: skip


def _slot(est: list[dict], start: datetime, end: datetime, now_co2: float) -> dict | None:
    """The SLOT_HOURS consecutive estimated hours of lowest mean intensity inside [start, end), or None."""
    pts = [(datetime.fromisoformat(p["t"]).replace(tzinfo=PARIS), p["co2"]) for p in est]
    pts = [(t, v) for t, v in pts if start <= t and t + timedelta(hours=SLOT_HOURS) <= end + timedelta(minutes=1)]
    best = None
    for i in range(len(pts) - SLOT_HOURS + 1):
        run = pts[i : i + SLOT_HOURS]
        if run[-1][0] - run[0][0] != timedelta(hours=SLOT_HOURS - 1):
            continue  # a gap in the estimate (an hour with too few days): not one slot
        mean = sum(v for _, v in run) / SLOT_HOURS
        if best is None or mean < best[1] - 1e-9:
            best = (run[0][0], mean)
    if best is None:
        return None
    t0, mean = best
    delta = (mean - now_co2) / now_co2 if now_co2 > 0 else 0.0
    return {"start": _iso(t0), "end": _iso(t0 + timedelta(hours=SLOT_HOURS)), "co2": round(mean),
            "vs_now_pct": round(delta * 100), "better": delta <= -BETTER, "estimate": True}  # fmt: skip


def fetch(ctx, now: datetime):
    """One request: the export of the past eight days, oldest first (cached 15 minutes, shared: public data)."""
    since = (now.astimezone(PARIS) - timedelta(days=DAYS - 1)).date().isoformat()
    return http.get(ctx, http.url(API, {"select": FIELDS, "where": f"taux_co2 is not null and date_heure >= date'{since}'",
                                        "order_by": "date_heure", "timezone": "Europe/Paris"}))  # fmt: skip


def now_of(ctx) -> datetime:
    now = getattr(ctx, "now", None) or datetime.now(UTC)
    return now if now.tzinfo else now.replace(tzinfo=UTC)


def hm(iso: str, lang: str) -> str:
    """« 13 h » / « 13 h 30 » (FR), « 1 pm » / "1:30 pm" (EN) of a local « YYYY-MM-DDTHH:MM »."""
    h, m = int(iso[11:13]), int(iso[14:16])
    if lang == "fr":
        return f"{h} h" + (f" {m:02d}" if m else "")
    suffix = "am" if h < 12 else "pm"
    h12 = h % 12 or 12
    return f"{h12}{f':{m:02d}' if m else ''} {suffix}"


def _day_word(iso: str, now: datetime, lang: str) -> str:
    d = datetime.fromisoformat(iso).date()
    today = now.astimezone(PARIS).date()
    if d == today:
        return "aujourd'hui" if lang == "fr" else "today"
    if d == today + timedelta(days=1):
        return "demain" if lang == "fr" else "tomorrow"
    return d.isoformat()


_V = {"fr": {"green": "parmi les heures les plus décarbonées de la semaine", "usual": "dans la moyenne de la semaine",
             "higher": "plus carbonée que d'habitude cette semaine", "unknown": "sans comparaison possible"},
      "en": {"green": "among the greenest hours of the week", "usual": "around the week's average",
             "higher": "more carbon than usual this week", "unknown": "with no comparison possible"}}  # fmt: skip


def energy_now(args: dict, ctx) -> str:
    lang = http.lang_of(ctx)
    when = str(args.get("when") or "next")
    now = now_of(ctx)
    w = card(fetch(ctx, now), now, lang, when)
    if w is None:
        ctx.step_info = {"found": 0}
        raise ToolError("éCO2mix returned no data for the past hours (no recent point published)")
    n = http.cite(ctx, PAGE)
    ctx.step_info = {"widget": w, "label": "RTE éCO2mix", "found": 1}
    return _text(w, lang, now, n)


def _text(w: dict, lang: str, now: datetime, n: int) -> str:
    fr = lang == "fr"
    s, nw, wk, slot = w["now"], w["now"], w["week"], w["slot"]
    mix = nw["mix"]
    low = mix["low_carbon_share"]
    top = sorted(mix["parts"], key=lambda p: -p["mw"])[:3]
    pct = " %" if fr else "%"
    tops = ", ".join(f"{p['name'].lower() if fr else p['name']} {round(p['share'] * 100)}{pct}" for p in top)
    at = hm(s["at"], lang)
    if fr:
        bits = [f"Mix électrique national (France métropolitaine, RTE éCO2mix) à {at} : {s['co2']} g CO₂/kWh, "
                f"{_V['fr'][s['verdict']]}"
                + (f" (semaine : {wk['min']} à {wk['max']} g)" if wk["min"] is not None else "")
                + (f" ; {round(low * 100)} % bas carbone ({tops})" if low is not None else "")]  # fmt: skip
        if slot and slot["better"]:
            bits.append(f"Créneau plus vert ESTIMÉ ({_win_fr(w['when'])}) : {_day_word(slot['start'], now, 'fr')} de "
                        f"{hm(slot['start'], 'fr')} à {hm(slot['end'], 'fr')}, environ {slot['co2']} g "
                        f"({slot['vs_now_pct']} % par rapport à maintenant) ; estimation d'après les 7 derniers jours à "
                        "la même heure, pas une prévision de RTE")  # fmt: skip
        elif slot:
            bits.append(f"Aucun créneau nettement plus vert estimé ({_win_fr(w['when'])}) : maintenant est déjà un "
                        f"bon moment (meilleure estimation : {slot['co2']} g de {hm(slot['start'], 'fr')} à "
                        f"{hm(slot['end'], 'fr')})")  # fmt: skip
        return (". ".join(bits) + f". Source [{n}]. Une fiche « Énergie maintenant » est affichée sous ta réponse : "
                "réponds en 2 phrases avec ces faits exacts (le verdict, puis le créneau s'il y en a un, dit "
                "« estimé »), sans chiffre ajouté ni culpabiliser personne. C'est le mix du réseau national, pas "
                "l'électricité de Bird : ne dis jamais que Bird tourne à cette énergie.")  # fmt: skip
    bits = [f"National electricity mix (mainland France, RTE éCO2mix) at {at}: {s['co2']} g CO₂/kWh, "
            f"{_V['en'][s['verdict']]}"
            + (f" (week: {wk['min']} to {wk['max']} g)" if wk["min"] is not None else "")
            + (f"; {round(low * 100)}% low-carbon ({tops})" if low is not None else "")]  # fmt: skip
    if slot and slot["better"]:
        bits.append(f"ESTIMATED greener slot ({_win_en(w['when'])}): {_day_word(slot['start'], now, 'en')} from "
                    f"{hm(slot['start'], 'en')} to {hm(slot['end'], 'en')}, about {slot['co2']} g ({slot['vs_now_pct']}% "
                    "vs now); estimated from the same hour over the past 7 days, not an RTE forecast")  # fmt: skip
    elif slot:
        bits.append(f"No clearly greener slot estimated ({_win_en(w['when'])}): now is already a good time (best "
                    f"estimate: {slot['co2']} g from {hm(slot['start'], 'en')} to {hm(slot['end'], 'en')})")  # fmt: skip
    return (". ".join(bits) + f". Source [{n}]. An « Energy now » card is shown under your answer: answer in 2 "
            "sentences with these exact facts (the verdict, then the slot if there is one, said « estimated »), no "
            "added figure, never blaming anyone. This is the national grid's mix, not Bird's own electricity: never "
            "say Bird runs on it.")  # fmt: skip


def _win_fr(when: str) -> str:
    return {"tonight": "ce soir et cette nuit", "today": "d'ici ce soir", "tomorrow": "demain"}.get(when, "sur 24 h")


def _win_en(when: str) -> str:
    return {"tonight": "tonight", "today": "for the rest of today", "tomorrow": "tomorrow"}.get(when, "next 24 h")


# ---------------------------------------------------------------- the morning brief's section


def brief_section(ctx, now: datetime, lang: str, tomorrow: bool = False) -> dict:
    """« L'énergie aujourd'hui » in the morning brief: the intensity now and the day's greener slot (estimated), or a
    calm « unavailable ». The same request and cache as the card."""
    try:
        w = card(fetch(ctx, now), now, lang, "tomorrow" if tomorrow else "today")
    except ToolError:
        return {"ok": False, "why": "unavailable"}
    if w is None:
        return {"ok": False, "why": "unavailable"}
    if w["slot"] is None and not tomorrow:  # late in the evening: the rest of the day is too short, look ahead
        w["slot"] = card(fetch(ctx, now), now, lang, "next")["slot"]
    http.cite(ctx, PAGE)
    s = w["now"]
    return {"ok": True, "at": s["at"], "lag_min": s["lag_min"], "co2": s["co2"], "verdict": s["verdict"],
            "low_carbon_share": s["mix"]["low_carbon_share"], "slot": w["slot"], "curve": w["curve"][-24:],
            "estimate": w["estimate"][:24], "source": w["source"], "license": w["license"]}  # fmt: skip
