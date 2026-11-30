"""School holidays of work_calendar: zones A, B and C, Corsica and the overseas academies, from the Ministry of
Education's open dataset « Calendrier scolaire » (data.education.gouv.fr, ``fr-en-calendrier-scolaire``, Opendatasoft
Explore v2.1, keyless, Licence Ouverte 2.0).

One request per answer: the school years the window touches, deduplicated server side (``group_by``: the academies of a
zone share their dates), never a date in the URL, so the cache and the demo recording match whatever the day. Each
period comes from the dataset as it is: ``start`` is the first day without class, ``resume`` the day classes start
again (``end_date`` in the dataset), a one-day bridge has no resume date, and « Début des vacances d'été » has no end
yet. The working days inside a period (the leave to take to cover it) are counted here with the public-holiday table
of the same territory, never by the model.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from birds.harness.guard import ToolError

from . import http

BASE = "https://data.education.gouv.fr/api/explore/v2.1/catalog/datasets/fr-en-calendrier-scolaire/records"
PAGE = "https://data.education.gouv.fr/explore/dataset/fr-en-calendrier-scolaire/"
LICENSE = ("Licence Ouverte 2.0", "https://www.etalab.gouv.fr/licence-ouverte-open-licence/")
LABEL = "data.education.gouv.fr"
MAX_ZONES = 3
PARIS = ZoneInfo("Europe/Paris")

# key -> (dataset « zones », FR label, EN label, public-holiday zone of calendar.py)
ZONES: dict[str, tuple[str, str, str, str]] = {
    "A": ("Zone A", "Zone A", "Zone A", "metropole"),
    "B": ("Zone B", "Zone B", "Zone B", "metropole"),
    "C": ("Zone C", "Zone C", "Zone C", "metropole"),
    "corse": ("Corse", "Corse", "Corsica", "metropole"),
    "guadeloupe": ("Guadeloupe", "Guadeloupe", "Guadeloupe", "guadeloupe"),
    "guyane": ("Guyane", "Guyane", "French Guiana", "guyane"),
    "martinique": ("Martinique", "Martinique", "Martinique", "martinique"),
    "mayotte": ("Mayotte", "Mayotte", "Mayotte", "mayotte"),
    "reunion": ("Réunion", "La Réunion", "Réunion", "la-reunion"),
    "nouvelle-caledonie": ("Nouvelle Calédonie", "Nouvelle-Calédonie", "New Caledonia", "nouvelle-caledonie"),
    "polynesie": ("Polynésie", "Polynésie française", "French Polynesia", "polynesie-francaise"),
    "saint-pierre-et-miquelon": ("Saint Pierre et Miquelon", "Saint-Pierre-et-Miquelon", "Saint Pierre and Miquelon",
                                 "saint-pierre-et-miquelon"),
    "wallis-et-futuna": ("Wallis et Futuna", "Wallis-et-Futuna", "Wallis and Futuna", "wallis-et-futuna"),
}  # fmt: skip
METRO = ("A", "B", "C")

# academy of metropolitan France (dataset « location ») -> zone
ACADEMIES = {
    "Besançon": "A", "Bordeaux": "A", "Clermont-Ferrand": "A", "Dijon": "A", "Grenoble": "A", "Limoges": "A",
    "Lyon": "A", "Poitiers": "A",
    "Aix-Marseille": "B", "Amiens": "B", "Lille": "B", "Nancy-Metz": "B", "Nantes": "B", "Nice": "B",
    "Normandie": "B", "Orléans-Tours": "B", "Reims": "B", "Rennes": "B", "Strasbourg": "B",
    "Créteil": "C", "Montpellier": "C", "Paris": "C", "Toulouse": "C", "Versailles": "C",
}  # fmt: skip
# words of the user (folded) -> academy: the academy's own name, its main towns and its region's usual names
_ACADEMY_WORDS = {
    **{k: k for k in ACADEMIES},
    "besancon": "Besançon", "clermont": "Clermont-Ferrand", "clermont-ferrand": "Clermont-Ferrand",
    "aix": "Aix-Marseille", "marseille": "Aix-Marseille", "aix-marseille": "Aix-Marseille", "toulon": "Nice",
    "nancy": "Nancy-Metz", "metz": "Nancy-Metz", "nancy-metz": "Nancy-Metz", "orleans": "Orléans-Tours",
    "tours": "Orléans-Tours", "orleans-tours": "Orléans-Tours", "caen": "Normandie", "rouen": "Normandie",
    "le havre": "Normandie", "creteil": "Créteil", "saint-etienne": "Lyon", "angers": "Nantes", "le mans": "Nantes",
    "brest": "Rennes", "mulhouse": "Strasbourg", "colmar": "Strasbourg", "alsace": "Strasbourg",
    "nimes": "Montpellier", "perpignan": "Montpellier",
}  # fmt: skip
_ZONE_WORDS = {
    "a": "A", "b": "B", "c": "C", "zone a": "A", "zone b": "B", "zone c": "C",
    "corse": "corse", "corsica": "corse", "ajaccio": "corse", "bastia": "corse",
    "guadeloupe": "guadeloupe", "guyane": "guyane", "french guiana": "guyane", "martinique": "martinique",
    "mayotte": "mayotte", "reunion": "reunion", "la reunion": "reunion", "la-reunion": "reunion",
    "nouvelle-caledonie": "nouvelle-caledonie", "nouvelle caledonie": "nouvelle-caledonie",
    "new caledonia": "nouvelle-caledonie", "polynesie": "polynesie", "polynesie francaise": "polynesie",
    "polynesie-francaise": "polynesie", "french polynesia": "polynesie", "tahiti": "polynesie",
    "saint-pierre-et-miquelon": "saint-pierre-et-miquelon", "saint pierre et miquelon": "saint-pierre-et-miquelon",
    "wallis": "wallis-et-futuna", "wallis-et-futuna": "wallis-et-futuna", "wallis et futuna": "wallis-et-futuna",
    "metropole": "ABC", "france": "ABC", "france metropolitaine": "ABC", "toutes": "ABC", "all": "ABC",
    "toutes zones": "ABC", "toutes les zones": "ABC", "all zones": "ABC", "a b c": "ABC", "abc": "ABC",
}  # fmt: skip


def fold(text: str) -> str:
    from .calendar import fold as _fold

    return _fold(text)


def _academy_of(word: str) -> str:
    w = fold(word)
    for k, v in _ACADEMY_WORDS.items():
        if fold(k) == w:
            return v
    return ""


def zones_of(text: str) -> tuple[list[str], str]:
    """([zone keys], academy or '') from the ``school`` argument: « B », « zone B », « A, B et C », « Corse »,
    « Rennes » (academy), « toutes ». Empty list: not a school zone. Raises nothing."""
    t = fold(text).strip(" .?!")
    t = re.sub(r"^(?:l'|la\s+|en\s+|a\s+|au\s+|les\s+)?(?:academie\s+(?:de\s+|d')?|zones?\s+(?=[abc](?:\W|$)))", "", t)
    if not t:
        return list(METRO), ""
    if t in _ZONE_WORDS:
        z = _ZONE_WORDS[t]
        return (list(METRO) if z == "ABC" else [z]), ""
    acad = _academy_of(t)
    if acad:
        return [ACADEMIES[acad]], acad
    parts = [p.strip() for p in re.split(r"\s*(?:,|/|\bet\b|\band\b|&|\+)\s*|\s+(?=zone\b)", t) if p.strip()]
    out: list[str] = []
    for p in parts:
        p = re.sub(r"^zones?\s+", "", p)
        z = _ZONE_WORDS.get(p) or (ACADEMIES.get(_academy_of(p), "") if _academy_of(p) else "")
        if not z:
            return [], ""
        for k in METRO if z == "ABC" else [z]:
            if k not in out:
                out.append(k)
    return out[:MAX_ZONES], ""


def zone_label(key: str, lang: str) -> str:
    z = ZONES.get(key)
    return (z[1] if lang == "fr" else z[2]) if z else key


def holiday_zone(keys: list[str], academy: str) -> str:
    """The public-holiday table that goes with the school zone (Strasbourg: Alsace-Moselle's two extra days)."""
    if academy == "Strasbourg":
        return "alsace-moselle"
    zs = {ZONES[k][3] for k in keys}
    return zs.pop() if len(zs) == 1 else "metropole"


# ---------------------------------------------------------------- dataset


def school_years(first: date, last: date) -> list[str]:
    """« 2026-2027 »-style school years a window touches (a school year runs from September to the next summer's
    end, its summer holidays included)."""
    a = first.year - 1 if first.month < 9 else first.year
    if first.month == 9:
        a -= 1  # early September still ends the previous school year's summer
    b = last.year - 1 if last.month < 9 else last.year
    return [f"{y}-{y + 1}" for y in range(a, b + 1)][:4]


def _day(s: str) -> date | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(PARIS).date()
    except ValueError:
        return None


def query_url(keys: list[str], years: list[str], academy: str = "") -> str:
    zones = ", ".join(f'"{ZONES[k][0]}"' for k in keys)
    where = f"zones in ({zones}) and annee_scolaire in ({', '.join(chr(34) + y + chr(34) for y in years)})"
    if academy:
        where += f' and location="{academy}"'
    return http.url(BASE, {
        "select": "zones,description,population,start_date,end_date,annee_scolaire",
        "group_by": "zones,description,population,start_date,end_date,annee_scolaire",
        "where": where, "order_by": "start_date", "limit": 100,
    })  # fmt: skip


_TEACHERS = re.compile(r"enseignant", re.I)
# a territory's own variant (Saint-Martin, Saint-Barthélemy): not the main calendar of the zone
_SUBTERRITORY = re.compile(r"^saint[- ](?:martin|barth)", re.I)


def periods(ctx, keys: list[str], first: date, last: date, academy: str = "") -> list[dict]:
    """The holiday periods of these zones that touch [first, last], in date order. Each: {zone, name, start, last,
    resume, who, open} (``last``: last day without class; ``resume``: the day classes start again or None)."""
    years = school_years(first, last)
    data = http.get(ctx, query_url(keys, years, academy))
    rows = data.get("results") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        raise ToolError("the school calendar service returned no table")
    by_zone = {ZONES[k][0]: k for k in keys}
    out, seen = [], set()
    for r in rows:
        if not isinstance(r, dict):
            continue
        key = by_zone.get(str(r.get("zones", "")))
        who = http.clean(r.get("population"), 50)
        if not key or _TEACHERS.search(who) or _SUBTERRITORY.match(who):
            continue
        s, e = _day(r.get("start_date")), _day(r.get("end_date"))
        if not s:
            continue
        name = http.clean(r.get("description"), 60)
        marker = name.lower().startswith("début")  # « Début des Vacances d'Été »: the end is not published yet
        if marker:
            name = re.sub(r"^D[ée]but\s+des\s+", "", name, flags=re.I)
            name = name[:1].upper() + name[1:]
        if e is None or e < s:
            e = s
        one_day = e == s and not marker
        resume = None if (one_day or marker) else e
        end = s if one_day else (s if marker else e - timedelta(days=1))
        if end < first or s > last:
            continue
        k = (key, name, s, end)
        if k in seen:
            continue
        seen.add(k)
        out.append({"zone": key, "name": name, "start": s.isoformat(), "last": end.isoformat(),
                    "resume": resume.isoformat() if resume else None,
                    "who": "" if who in ("-", "Élèves") else who, "open": marker,
                    "year": str(r.get("annee_scolaire") or "")})  # fmt: skip
    out.sort(key=lambda p: (p["start"], keys.index(p["zone"])))
    return out[:36]


def leave_days(p: dict, table_for) -> int | None:
    """Working days (Monday to Friday, public holidays excluded) inside a period: the leave that covers it."""
    from .calendar import workday

    if p.get("open"):
        return None  # the end of an open period is not published: no count
    d, last, n = date.fromisoformat(p["start"]), date.fromisoformat(p["last"]), 0
    while d <= last:
        n += workday(d, table_for(d.year))
        d += timedelta(days=1)
    return n


def status(p: dict, today: date) -> str:
    s, e = date.fromisoformat(p["start"]), date.fromisoformat(p["last"])
    if p.get("open") and s <= today:
        return "current"
    return "past" if e < today else ("current" if s <= today else "future")
