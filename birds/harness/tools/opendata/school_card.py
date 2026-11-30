"""work_calendar with ``school``: the school holidays of one to three zones on the calendar card already designed for
public holidays (birds/web/static/opendata.js, ``renderCalendar``). Data: school.py (Ministry of Education) and the
public-holiday table of the same territory (calendar.py), for the working days inside each period.

Four answers from the same call: the coming holidays (no period), a calendar year or a school year (« 2026-2027 »),
a month on the grid (« vacances de février » is February), or one date (« le 20 février, c'est les vacances ? »).
"""

from __future__ import annotations

import re
from datetime import date, timedelta

from birds.harness.guard import ToolError

from . import http, school
from .calendar import (
    DOW_EN,
    DOW_FR,
    FR_LICENSE,
    FR_PAGE,
    FR_ZONES,
    MONTHS_EN,
    MONTHS_FR,
    _month_end,
    counts,
    fold,
    holidays,
    parse_period,
    workday,
    zone_label,
    zone_of,
)

_UPCOMING = {"", "prochaines", "prochaines vacances", "prochaine", "a venir", "next", "upcoming", "now",
             "maintenant", "en ce moment", "today", "aujourd'hui", "bientot", "soon"}  # fmt: skip
_SCHOOL_YEAR = re.compile(r"^(?:annee\s+scolaire\s+|school\s+year\s+)?((?:19|20)\d\d)\s*[-/]\s*((?:19|20)?\d\d)$")


def _d(iso: str, lang: str, year: bool = True, weekday: bool = True) -> str:
    d = date.fromisoformat(iso)
    if lang == "fr":
        s = f"{d.day}{'er' if d.day == 1 else ''} {MONTHS_FR[d.month - 1]}" + (f" {d.year}" if year else "")
        return f"{DOW_FR[d.weekday()]} {s}" if weekday else s
    s = f"{d.day} {MONTHS_EN[d.month - 1]}" + (f" {d.year}" if year else "")
    return f"{DOW_EN[d.weekday()]} {s}" if weekday else s


def window(period: str, today: date) -> tuple[str, date, date, list[str] | None, int | None, date | None]:
    """(mode, first, last, school years or None, month or None, day or None) of the ``period`` argument."""
    t = fold(period).strip(" .?!,")
    if t in _UPCOMING:
        return "next", today, today + timedelta(days=365), None, None, None
    m = _SCHOOL_YEAR.match(t)
    a, b = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
    if m and (b == a + 1 or (b < 100 and b == (a + 1) % 100)):  # « 2026-2027 », « 2026/27 »; never « 2027-02 »
        b = a + 1
        return "schoolyear", date(a, 7, 1), date(b, 9, 30), [f"{a}-{b}"], None, None
    kind, year, month, day = parse_period(period, today)
    if kind == "day":
        return "day", day, day, None, day.month, day
    if kind == "month":
        return "month", date(year, month, 1), _month_end(year, month), None, month, None
    return "year", date(year, 1, 1), date(year, 12, 31), None, None, None


def school_calendar(args: dict, ctx, lang: str, today: date) -> str:
    keys, academy = school.zones_of(str(args.get("school") or ""))
    if not keys:
        raise ToolError(f"unknown school zone '{args.get('school')}': give A, B, C, Corse, a DOM or an academy; say so")
    mode, first, last, years, month, day = window(str(args.get("period") or ""), today)
    if not 2000 <= first.year <= 2100:
        raise ToolError("year out of range")
    if years:
        data_years = years
    else:
        data_years = school.school_years(first, last)
    hz = zone_of(str(args.get("zone") or "")) if args.get("zone") else ""
    if hz not in FR_ZONES:  # a country's table has nothing to do with French school holidays
        hz = school.holiday_zone(keys, academy)
    if years:
        got = _school_year(ctx, keys, years, academy)
    elif mode == "day":  # the period of that day and the ones around it
        got = school.periods(ctx, keys, day - timedelta(days=75), day + timedelta(days=120), academy)
    else:
        got = school.periods(ctx, keys, first, last, academy)
    if not got:
        raise ToolError(
            f"no school holidays published for {', '.join(keys)} in {'/'.join(data_years)} (the Ministry publishes "
            "about three school years ahead); say so"
        )
    cache: dict[int, dict] = {}

    def table_for(y: int) -> dict:
        if y not in cache:
            cache[y] = holidays(ctx, hz, y)[0]
        return cache[y]

    for p in got:
        p["leave"] = school.leave_days(p, table_for)
        p["status"] = school.status(p, today)
    got = _merge(got, keys)
    if mode == "day":
        got = _around(got, day)
    if mode == "next":  # the period under way and the ones to come, never last year's
        got = [p for p in got if p["status"] != "past"][:8]
    n_src = http.cite(ctx, school.PAGE)
    http.cite(ctx, FR_PAGE)
    zones = [{"code": k, "label": school.zone_label(k, lang)} for k in keys]
    label = academy and (f"académie de {academy}" if lang == "fr" else f"{academy} academy")
    zlabel = " · ".join(z["label"] for z in zones) + (f" ({label})" if label else "")
    w: dict = {
        "type": "calendar", "v": 1, "mode": "school" if mode in ("next", "year", "schoolyear") else mode,
        "zone": {"code": hz, "label": zone_label(hz, lang), "fr": True}, "year": (day or first).year,
        "source": {"label": school.LABEL, "url": school.PAGE},
        "license": dict(zip(("label", "url"), school.LICENSE, strict=True)),
        "source2": {"label": "calendrier.api.gouv.fr", "url": FR_PAGE,
                    "license": dict(zip(("label", "url"), FR_LICENSE, strict=True))},
        "school": {"zones": zones, "academy": academy, "label": zlabel, "scope": mode,
                   "years": data_years, "periods": got, "today": today.isoformat()},
    }  # fmt: skip
    if mode == "schoolyear":
        w["school"]["title"] = years[0]
    elif mode == "year":
        w["school"]["title"] = str(first.year)
    if mode in ("month", "day"):
        y, mo = (day or first).year, (day or first).month
        m_first, m_last = date(y, mo, 1), _month_end(y, mo)
        table = {**table_for(y)}
        w["month"] = mo
        w["holidays"] = [{"d": k, "name": h["name"], "alt": "", "wd": date.fromisoformat(k).weekday(),
                          "regional": h["regional"]} for k, h in sorted(table.items())
                         if m_first <= date.fromisoformat(k) <= m_last]  # fmt: skip
        w["counts"] = counts(m_first, m_last, table)
        if len(keys) == 1:  # the working days of the month that fall in the holidays: the leave to take this month
            off = {
                (p0 + timedelta(days=i)).isoformat()
                for p in got
                if not p.get("open")
                for p0 in [date.fromisoformat(p["start"])]
                for i in range((date.fromisoformat(p["last"]) - p0).days + 1)
            }
            w["school"]["month_leave"] = sum(
                1
                for i in range((m_last - m_first).days + 1)
                if (d := m_first + timedelta(days=i)).isoformat() in off and workday(d, table)
            )
    if mode == "day":
        inside = [p for p in got if p["start"] <= day.isoformat() <= p["last"]]
        w["day"] = {"d": day.isoformat(), "wd": day.weekday(),
                    "holiday": (h := table_for(day.year).get(day.isoformat())) and h["name"] or None,
                    "regional": False, "workday": False,
                    "school": [{"zone": p["zone"], "name": p["name"]} for p in inside]}  # fmt: skip
    ctx.step_info = {"widget": w, "label": school.LABEL, "found": len(got)}
    return _text(w, got, mode, lang, n_src, day)


def _around(got: list[dict], day: date) -> list[dict]:
    """The three periods nearest a date (the one it falls in first), in date order."""

    def gap(p):
        s, e = date.fromisoformat(p["start"]), date.fromisoformat(p["last"])
        return 0 if s <= day <= e else min(abs((s - day).days), abs((e - day).days))

    return sorted(sorted(got, key=gap)[:3], key=lambda p: p["start"])


def _merge(got: list[dict], keys: list[str]) -> list[dict]:
    """The same dates in several zones make one period with their zones (« Noël : zones A, B et C »)."""
    out: dict[tuple, dict] = {}
    for p in got:
        k = (p["name"], p["start"], p["last"], p["resume"], p["who"])
        if k in out:
            out[k]["zones"].append(p["zone"])
        else:
            out[k] = {**p, "zones": [p["zone"]]}
    for p in out.values():
        p["zones"].sort(key=keys.index)
    return sorted(out.values(), key=lambda p: (p["start"], keys.index(p["zones"][0])))


def _school_year(ctx, keys, years, academy):
    a = int(years[0][:4])
    rows = school.periods(ctx, keys, date(a, 7, 1), date(a + 1, 9, 30), academy)
    return [p for p in rows if p.get("year") == years[0]]


def _line(p: dict, lang: str, multi: bool) -> str:
    zs = p.get("zones") or [p["zone"]]
    if lang == "fr":
        names = [school.zone_label(z, lang) for z in zs]
        zone = (", ".join(names[:-1]) + " et " + names[-1] if len(names) > 1 else names[0]) + ", " if multi else ""
    else:
        zone = (
            (
                " and ".join([", ".join(school.zone_label(z, lang) for z in zs[:-1]), school.zone_label(zs[-1], lang)])
                if len(zs) > 1
                else school.zone_label(zs[0], lang)
            )
            + ", "
            if multi
            else ""
        )
    who = f" ({p['who']})" if p.get("who") else ""
    if p.get("open"):
        span = f"à partir du {_d(p['start'], lang)}" if lang == "fr" else f"from {_d(p['start'], lang)}"
    elif p["start"] == p["last"]:
        span = f"le {_d(p['start'], lang)}" if lang == "fr" else f"on {_d(p['start'], lang)}"
    else:
        same_year = p["start"][:4] == p["last"][:4]
        span = (f"du {_d(p['start'], lang, year=not same_year)} au {_d(p['last'], lang)}" if lang == "fr" else
                f"from {_d(p['start'], lang, year=not same_year)} to {_d(p['last'], lang)}")  # fmt: skip
    resume = ""
    if p.get("resume"):
        resume = (f", reprise des cours le {_d(p['resume'], lang, year=False)}" if lang == "fr" else
                  f", classes resume on {_d(p['resume'], lang, year=False)}")  # fmt: skip
    leave = "" if p.get("leave") is None else (f", {p['leave']} jour{'s' if p['leave'] > 1 else ''} ouvré{'s' if p['leave'] > 1 else ''}"
             if lang == "fr" else f", {p['leave']} working day{'s' if p['leave'] > 1 else ''}")  # fmt: skip
    return f"{zone}{p['name']}{who} : {span}{resume}{leave}" if lang == "fr" else \
        f"{zone}{p['name']}{who}: {span}{resume}{leave}"  # fmt: skip


def _text(w: dict, got: list[dict], mode: str, lang: str, n: int, day: date | None) -> str:
    s = w["school"]
    multi = len(s["zones"]) > 1
    if mode == "day":
        inside = w["day"]["school"]
        dd = _d(day.isoformat(), lang)
        names = "; ".join(f"{school.zone_label(x['zone'], lang)} : {x['name']}" for x in inside)
        if lang == "fr":
            head = (
                f"Le {dd} : vacances scolaires ({names})"
                if inside
                else f"Le {dd} : pas de vacances scolaires ({s['label']}), jour de classe hors week-end et férié"
            )
        else:
            head = (
                f"{dd}: school holidays ({names.replace(' :', ':')})"
                if inside
                else f"{dd}: no school holidays ({s['label']}), a school day unless a weekend or a holiday"
            )
        facts = (
            head
            + (". Périodes proches : " if lang == "fr" else ". Periods around it: ")
            + "; ".join(_line(p, lang, multi) for p in _around(got, day))
        )
    else:
        what = {"next": ("Prochaines vacances scolaires", "Next school holidays"),
                "schoolyear": (f"Vacances scolaires {s.get('title')}", f"School holidays {s.get('title')}"),
                "year": (f"Vacances scolaires {s.get('title')}", f"School holidays {s.get('title')}"),
                "month": ("Vacances scolaires du mois", "School holidays this month")}[mode][lang != "fr"]  # fmt: skip
        facts = f"{what} ({s['label']}) : " if lang == "fr" else f"{what} ({s['label']}): "
        facts += "; ".join(_line(p, lang, multi) for p in got[:18]) or ("aucune" if lang == "fr" else "none")
        if mode == "month":
            c = w["counts"]
            facts += (f". Le mois compte {c['workdays']} jours ouvrés" if lang == "fr" else
                      f". The month has {c['workdays']} working days")  # fmt: skip
    if lang == "fr":
        return (f"{facts}. « jours ouvrés » = jours de congés à poser pour couvrir la période. Source : "
                f"{school.LABEL} [{n}] (Licence Ouverte 2.0). Une fiche calendrier est affichée sous ta réponse : "
                "donne la réponse exacte en 1 ou 2 phrases (dates et reprise), sans recopier toute la liste ni "
                "recalculer.")  # fmt: skip
    return (
        f'{facts}. "working days" = days of leave that cover the period. Source: {school.LABEL} [{n}] '
        "(Licence Ouverte 2.0). A calendar card is shown under your answer: give the exact answer in 1 or 2 "
        "sentences (dates and the day classes resume), without copying the whole list or computing again."
    )
