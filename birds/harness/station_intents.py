"""Annual passenger counts at a named French railway station. Schedules and real-time crowds stay on the web."""

from __future__ import annotations

import re

from birds.harness.intents import Intent
from birds.harness.tools.opendata.stations import name_key

_CUE = re.compile(r"\b(?:fr[ée]quentation|voyageurs|passagers|passengers?|footfall|ridership)\b", re.I)
_OTHER = re.compile(
    r"\b(?:trains?(?! station\b)|m[ée]tro|bus|ratp|tickets?|billets?|horaires?|retards?|gr[èe]ves?|marchandises|"
    r"aujourd'hui|demain|hier|maintenant|temps r[ée]el|par jour|par mois|daily|monthly|today|now|live|"
    r"timetables?|delays?|commuters|[ée]volution|historique|compare\w*|since|depuis|pr[ée]visions?|forecast|"
    r"comment|pourquoi|why|explain|fichier|file|csv|pdf|ou|or|and|et|19\d\d|20(?:[01]\d|2[0-4]))\b", re.I)
_FR = re.compile(r"\bgare (?:de |d'|sncf de )?(.+?)$", re.I)
_EN = re.compile(r"\b(?:at|through|for|in) (.+?) (?:railway |train )?station$", re.I)


def veto(text: str) -> str:
    from birds.harness.opendata_intents import _DELIVERABLE
    from birds.harness.risks_intents import abroad

    text = text.replace("’", "'")
    if not _CUE.search(text) or not re.search(r"\b(?:gare|station)\b", text, re.I):
        return "not a station traffic request"
    if _OTHER.search(text) or _DELIVERABLE.search(text) or abroad(text):
        return "not a single annual French station count"
    return ""


def station(text: str, lang: str = "fr") -> Intent | None:
    if not text or len(text) > 200 or veto(text):
        return None
    t = " ".join(text.replace("’", "'").split()).rstrip(" ?!.")
    t = re.sub(r" (?:(?:en|in|for|pour) )?20[0-9]{2}$| (?:par an|per year|annually)$", "", t, flags=re.I)
    m = _FR.search(t) or _EN.search(t)
    if not m or not name_key(m[1]) or _CUE.search(m[1]):
        return None
    name = m[1]
    if name_key(name) in ("lyon", "du nord") and "gare " in t.lower():
        name = m[0]  # Gare de Lyon and Gare du Nord are station names in Paris.
    return Intent("station_traffic", {"station": name}, keep_web=False, mode="station")


def grounded(args: dict, src: str) -> str:
    from birds.harness.opendata_route import _grounded

    name = args.get("station")
    return "" if name_key(name) and _grounded(name, src) else "station not in the user's words"
