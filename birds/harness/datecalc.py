"""Exact date arithmetic, from the user's own words. No tool, no network, no model for the numbers.

« combien de jours entre le 3 mars et le 15 juin 2026 ? », « dans combien de jours est Noël ? », « quel âge a
quelqu'un né le 14/03/1987 ? », « quelle date dans 90 jours ? », « 45 jours ouvrés après le 12 janvier 2027, ça tombe
quand ? », « quel jour tombe le 14 juillet 2027 ? », « on est quelle semaine ? » -> ``detect`` reads the ask and its
dates, ``card`` computes with ``datetime.date`` (the proleptic Gregorian calendar, ISO 8601 weeks) and gives a
calculator card (``type: "calc"``, ``kind: "date"``) whose dates stay editable: the browser recomputes with the same
rules (``static/modules.js``). A small model counts days wrong and guesses weekdays; the harness does not.

Nothing fires without a date question in the words: a date in a mail, a meeting to plan, school holidays or bank
holidays (the calendar tools) are not sums. Working days are Monday to Friday; bank holidays are not removed, and
the card says so: in the agent an ask in working days goes first to ``work_calendar`` (French bank holidays
removed), this card is what is left when that tool is off.
"""

from __future__ import annotations

import calendar
import re
import unicodedata
from datetime import date, timedelta

MIN_YEAR, MAX_YEAR = 1600, 2999
MAX_STEP = 100_000  # days, weeks, months or years added: far enough for a lease, never an overflow

_MONTHS = {
    "janvier": 1, "janv": 1, "january": 1, "jan": 1, "fevrier": 2, "fev": 2, "february": 2, "feb": 2, "mars": 3,
    "march": 3, "mar": 3, "avril": 4, "avr": 4, "april": 4, "apr": 4, "mai": 5, "may": 5, "juin": 6, "june": 6,
    "jun": 6, "juillet": 7, "juil": 7, "july": 7, "jul": 7, "aout": 8, "august": 8, "aug": 8, "septembre": 9,
    "september": 9, "sept": 9, "sep": 9, "octobre": 10, "october": 10, "oct": 10, "novembre": 11, "november": 11,
    "nov": 11, "decembre": 12, "december": 12, "dec": 12,
}  # fmt: skip
_M = "(?:" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + ")"
_D = r"(?:1er|\d{1,2})(?:st|nd|rd|th|e)?"
_Y = r"(?:1[6-9]|2\d)\d{2}"

_ISO = re.compile(rf"\b(?P<y>{_Y})-(?P<m>\d{{1,2}})-(?P<d>\d{{1,2}})\b")
_NUMERIC = re.compile(r"\b(?P<a>\d{1,2})[/.](?P<b>\d{1,2})[/.](?P<y>\d{4}|\d{2})\b")
# « du 3 au 15 juin 2026 », « entre le 3 et le 15 juin », « from 3 to 15 June »: the first day takes the month
_PAIR = re.compile(
    rf"\b(?P<d1>{_D})\s+(?:au|et(?:\s+le)?|and|to|-|–)\s+(?:the\s+)?(?P<d2>{_D})\s+(?:of\s+)?(?P<m>{_M})\b\.?"
    rf"(?:,?\s+(?P<y>{_Y})\b)?"
)
_DAY_MONTH = re.compile(rf"\b(?P<d>{_D})\s+(?:of\s+)?(?P<m>{_M})\b\.?(?:,?\s+(?P<y>{_Y})\b)?")
_MONTH_DAY = re.compile(rf"\b(?P<m>{_M})\b\.?\s+(?:the\s+)?(?P<d>{_D})\b(?!\s*[/.:h%€])(?:,?\s+(?P<y>{_Y})\b)?")
# a day everybody names: (month, day), or an offset from today
_NAMED = (
    (re.compile(r"\b(?:aujourd'?hui|today|ce jour|maintenant|now)\b"), 0),
    (re.compile(r"\b(?:apres-demain|the day after tomorrow)\b"), 2),
    (re.compile(r"\b(?:demain|tomorrow)\b"), 1),
    (re.compile(r"\b(?:avant-hier|the day before yesterday)\b"), -2),
    (re.compile(r"\b(?:hier|yesterday)\b"), -1),
    (re.compile(r"\b(?:noel|christmas|xmas)\b"), (12, 25)),
    (re.compile(r"\b(?:nouvel an|jour de l'an|new year(?:'?s)?(?: day)?)\b"), (1, 1)),
    (re.compile(r"\b(?:saint[- ]sylvestre|reveillon du nouvel an|new year'?s eve|fin de l'annee|end of the year)\b"), (12, 31)),
    (re.compile(r"\b(?:saint[- ]valentin|valentine'?s?(?: day)?)\b"), (2, 14)),
    (re.compile(r"\bhalloween\b"), (10, 31)),
)  # fmt: skip

_UNIT = (
    r"(?P<u>jours?\s+ouvr(?:e|able)s?|business\s+days?|working\s+days?|week\s?days|jours?|semaines?|mois|ans?|annees?|"
    r"days?|weeks?|months?|years?)"
)
_QTY = re.compile(rf"(?<![\d/.,-])(?P<n>\d{{1,6}})\s?{_UNIT}\b")
_BACK = re.compile(r"\b(?:avant|before|ago|plus tot|earlier|il y a|moins)\b|[-−–]\s?\d")
_FORWARD = re.compile(
    r"\b(?:dans|in|d'ici|apres|after|from|plus tard|later|a partir|a compter|suivant|following|ajoute|add|plus)\b|"
    r"\+\s?\d"
)
_ASK_DATE = re.compile(
    r"\b(?:quelle\s+(?:sera\s+|est\s+|etait\s+)?(?:la\s+)?date|quel\s+jour|on\s+sera\s+(?:le\s+)?(?:combien|quel)|"
    r"le\s+combien|[çc]a\s+(?:tombe|donne|fait)|tombe\s+quand|c'(?:est|etait|sera)\s+(?:quand|quelle\s+date|quel\s+jour)|"
    r"what(?:'s|\s+is|\s+was|\s+will\s+be)?\s+(?:the\s+)?(?:date|day)|which\s+(?:date|day)|when\s+is\s+\d|"
    r"date\s+d'echeance|due\s+date)\b"
)
_ASK_SPAN = re.compile(
    r"\b(?:combien\s+de\s+(?:jours|semaines|mois|temps|nuits|dodos)(?!\s+(?:de|d'|des)\b)|"
    r"(?:nombre|nb)\s+de\s+jours\s+(?:ouvr\w+\s+)?(?:entre|avant|jusqu|depuis|d'ici|du|qui)|"
    r"how\s+many\s+(?:business\s+|working\s+)?(?:days|weeks|months|nights|sleeps)(?!\s+of\b)|how\s+long\s+(?:is\s+it\s+)?"
    r"(?:between|until|till|til|before|since|from)|number\s+of\s+(?:business\s+|working\s+)?days\s+"
    r"(?:between|until|till|before|since|from)|days\s+(?:between|until|till|since|left)|"
    r"jours\s+(?:entre|restants?|ecoules))\b"
)
_ASK_SINCE = re.compile(r"\b(?:depuis|since|ecoules?|passed|elapsed|ago|il y a)\b")
_ASK_AGE = re.compile(r"\b(?:quel\s+age|j'ai\s+quel\s+age|how\s+old|age\s+(?:de|d'|of)|mon\s+age|my\s+age)\b")
_BORN = re.compile(r"\b(?:nee?s?|born|naissance|birth(?:day|date)?|anniversaire)\b")
_ASK_WEEK = re.compile(
    r"\b(?:(?:en\s+|dans\s+|a\s+)?quelle\s+semaine|numero\s+de\s+(?:la\s+)?semaine|semaine\s+numero|"
    r"on\s+est\s+(?:en\s+)?semaine\s+combien|what\s+week|which\s+week|week\s+number)\b"
)
_ASK_DAY = re.compile(r"\b(?:quel\s+jour|jour\s+de\s+la\s+semaine|what\s+day|which\s+day|day\s+of\s+the\s+week)\b")
# another module's ask, or words to write: never a date sum
_NOT = re.compile(
    r"\b(?:vacances|ferie\w*|holidays?|pont|paques|easter|meteo|weather|temps\s+fera|train|vol|flight|redige\w*|ecri\w*|"
    r"mail|courriel|lettre|write|draft|excel|formule|formula|python|sql|javascript|code\w*|fonction|function|script|"
    r"tableur|sheet|rappel\w*|remind\w*|agenda|calendrier|calendar|rdv|rendez-vous|reunion|meeting|evenement|event|"
    r"planifi\w*|schedule|conges?|rtt|leave|livraison|delivery|film|movie|match|concert|solde\w*|explique|explain|"
    r"pourquoi|why|histoire|history)\b"
)


def fold(text: str) -> str:
    """Lower case without accents, one character for one (positions stay those of the text)."""
    out = []
    for c in str(text or "").lower().replace("’", "'"):
        d = unicodedata.normalize("NFD", c)
        out.append(d[0] if len(d) > 1 and unicodedata.combining(d[1]) else c)
    return "".join(out)


def _mk(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d) if MIN_YEAR <= y <= MAX_YEAR else None
    except ValueError:
        return None


def _day(raw: str) -> int:
    return int(re.match(r"\d+", raw)[0])


def find_dates(text: str, lang: str = "fr", today: date | None = None) -> list[dict]:
    """The dates written in ``text`` (already folded), in order: [{at, end, date, year (written or not), named}];
    ``date`` is None for one that does not exist.
    A date without its year is given this year's; ``detect`` moves it when the ask says which occurrence."""
    today = today or date.today()
    found: list[dict] = []

    def free(a: int, b: int) -> bool:
        return all(b <= f["at"] or a >= f["end"] for f in found)

    def add(a: int, b: int, d: date | None, year: bool, named: bool = False) -> None:
        if not free(a, b):
            return
        # a date that does not exist (« 31/02/2026 ») keeps its place: the ask is then left to the model's words
        found.append({"at": a, "end": b, "date": d, "year": year, "named": named})

    for m in _ISO.finditer(text):
        add(m.start(), m.end(), _mk(int(m["y"]), int(m["m"]), int(m["d"])), True)
    for m in _NUMERIC.finditer(text):
        a, b, y = int(m["a"]), int(m["b"]), int(m["y"])
        if len(m["y"]) == 2:
            y += 2000 if y <= today.year % 100 + 10 else 1900
        # « 14/03/1987 » is the 14th of March; in English the month comes first unless it cannot (« 14/03 »)
        # (« 3/14/2027 » has one reading in any language)
        day, month = (b, a) if lang == "en" and a <= 12 else (a, b)
        add(m.start(), m.end(), _mk(y, month, day) or _mk(y, day, month), True)
    for m in _PAIR.finditer(text):
        month, y = _MONTHS[m["m"]], int(m["y"]) if m["y"] else today.year
        d1, d2 = _mk(y, month, _day(m["d1"])), _mk(y, month, _day(m["d2"]))
        if free(m.start(), m.end()):
            add(m.start(), m.end("d1"), d1, bool(m["y"]))
            add(m.start("d2"), m.end(), d2, bool(m["y"]))
    for rx in (_DAY_MONTH, _MONTH_DAY):
        for m in rx.finditer(text):
            y = int(m["y"]) if m["y"] else today.year
            add(m.start(), m.end(), _mk(y, _MONTHS[m["m"]], _day(m["d"])), bool(m["y"]))
    for rx, what in _NAMED:
        for m in rx.finditer(text):
            if isinstance(what, int):
                add(m.start(), m.end(), today + timedelta(days=what), True, named=True)
            else:
                add(m.start(), m.end(), _mk(today.year, *what), False, named=True)
    found.sort(key=lambda f: f["at"])
    # « entre le 3 mars et le 15 juin 2026 »: the year written once is the year of both
    for a, b in zip(found, found[1:], strict=False):
        if a["date"] and b["date"] and not a["year"] and b["year"] and not a["named"]:
            d = _mk(b["date"].year, a["date"].month, a["date"].day)
            if d and d > b["date"]:
                d = _mk(b["date"].year - 1, a["date"].month, a["date"].day)
            if d:
                a["date"], a["year"] = d, True
    return found


def _occurrence(d: date, today: date, past: bool = False) -> date:
    """The next (or the last) time this day of the year comes, today included."""
    for step in (0, -1, 1) if past else (0, 1, 2):
        got = _mk(today.year + step, d.month, d.day)  # 29 February: the next year that has one
        if got and (got <= today if past else got >= today):
            return got
    for step in range(1, 9):
        got = _mk(today.year + (-step if past else step), d.month, d.day)
        if got:
            return got
    return d


def detect(text: str, lang: str = "fr", today: date | None = None) -> dict | None:
    """The date sum asked in the user's own words, or None: {kind: "date", op: span|add|age|day, …} with
    ``datetime.date`` values."""
    raw = " ".join(str(text or "").split())
    if not raw or len(raw) > 300:
        return None
    t = fold(raw)
    if _NOT.search(t):
        return None
    today = today or date.today()
    lang = "en" if lang == "en" else "fr"
    dates = find_dates(t, lang, today)
    if any(f["date"] is None for f in dates):
        return None
    base = {"kind": "date", "today": today}

    if _ASK_AGE.search(t) and _BORN.search(t):
        born = next((f["date"] for f in dates if f["year"] and not f["named"]), None)
        return {**base, "op": "age", "born": born} if born and born <= today else None

    if _ASK_WEEK.search(t):
        d = dates[0]["date"] if dates else today
        return {**base, "op": "day", "date": d, "main": "week"}

    qty = next((m for m in _QTY.finditer(t) if all(m.end() <= f["at"] or m.start() >= f["end"] for f in dates)), None)
    if qty and _ASK_DATE.search(t):
        n, unit = int(qty["n"]), _unit(qty["u"])
        around = t[max(0, qty.start() - 12): qty.end() + 14]
        back = bool(_BACK.search(around)) and not re.search(r"\b(?:dans|in|apres|after|from)\b", around)
        if 0 < n <= MAX_STEP and (back or _FORWARD.search(around)):
            start = next((f["date"] for f in dates if f["date"] != today or not f["named"]), today)
            got = {**base, "op": "add", "start": start, "n": n, "unit": unit, "back": back}
            return got if _shift(start, n, unit, back) else None

    if _ASK_SPAN.search(t):
        business = bool(re.search(r"\b(?:ouvr\w+|business|working)\b", t))
        if len(dates) >= 2:
            a, b = dates[0], dates[1]
            da, db = a["date"], b["date"]
            if not b["year"] and db < da:  # « du 20 décembre au 5 janvier »
                db = _occurrence(db, da)
            return {**base, "op": "span", "a": da, "b": db, "business": business}
        if len(dates) == 1 and not (dates[0]["named"] and dates[0]["date"] == today):
            f = dates[0]
            since = bool(_ASK_SINCE.search(t))
            d = f["date"] if f["year"] else _occurrence(f["date"], today, past=since)
            a, b = (d, today) if d < today else (today, d)
            return {**base, "op": "span", "a": a, "b": b, "business": business, "countdown": True, "past": d < today}
        return None

    if _ASK_DAY.search(t) and dates and not qty:
        return {**base, "op": "day", "date": dates[0]["date"], "main": "weekday"}
    return None


def _unit(word: str) -> str:
    w = re.sub(r"\s+", " ", word)
    if re.search(r"ouvr|business|working|week ?days", w):
        return "bday"
    return "day" if w[0] in "jd" else "week" if w[0] in "sw" else "month" if w[0] == "m" else "year"


# ------------------------------------------------------------------ the sums


def add_months(d: date, n: int) -> date | None:
    """``n`` months later, on the same day or the month's last one (31 January + 1 month = 28 or 29 February)."""
    k = d.year * 12 + d.month - 1 + n
    y, m = divmod(k, 12)
    if not MIN_YEAR <= y <= MAX_YEAR:
        return None
    return date(y, m + 1, min(d.day, calendar.monthrange(y, m + 1)[1]))


def add_business(d: date, n: int) -> date:
    """``n`` working days (Monday to Friday) after ``d`` (before, when negative)."""
    step = 1 if n >= 0 else -1
    while n and d.weekday() >= 5:  # from a week-end, the count starts at the working day just before (after)
        d -= timedelta(days=step)
    weeks, rest = divmod(abs(n), 5)
    d += timedelta(weeks=weeks * step)
    while rest:
        d += timedelta(days=step)
        if d.weekday() < 5:
            rest -= 1
    return d


def business_between(a: date, b: date) -> int:
    """Working days after ``a`` up to ``b`` included (as the days between: the first day is not counted)."""
    if b < a:
        return -business_between(b, a)
    days = (b - a).days
    weeks, rest = divmod(days, 7)
    return weeks * 5 + sum(1 for i in range(1, rest + 1) if (a + timedelta(days=weeks * 7 + i)).weekday() < 5)


def _shift(start: date, n: int, unit: str, back: bool) -> date | None:
    n = -n if back else n
    try:
        if unit == "bday":
            got = add_business(start, n) if abs(n) <= 40_000 else None
        elif unit in ("day", "week"):
            got = start + timedelta(days=n * (7 if unit == "week" else 1))
        else:
            got = add_months(start, n * (12 if unit == "year" else 1))
    except OverflowError:
        return None
    return got if got and MIN_YEAR <= got.year <= MAX_YEAR else None


def ymd_between(a: date, b: date) -> tuple[int, int, int]:
    """Whole years, months and days from ``a`` to ``b`` (a <= b), as a birthday counts them: a month is whole once
    the day of the month is reached (born on 29 February, one year old on 1 March of a common year)."""
    months = (b.year - a.year) * 12 + b.month - a.month - (1 if b.day < a.day else 0)
    return months // 12, months % 12, (b - add_months(a, months)).days


def next_birthday(born: date, today: date) -> date:
    """The next birthday, today included; someone born on 29 February has it on 1 March in a common year."""
    for y in (today.year, today.year + 1):
        d = _mk(y, born.month, born.day) or date(y, 3, 1)
        if d >= today:
            return d
    return today


# ------------------------------------------------------------------ words

_DAYS = {"fr": ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"),
         "en": ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")}  # fmt: skip
_MONTH_NAMES = {
    "fr": ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
           "novembre", "décembre"),
    "en": ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December"),
}  # fmt: skip
_WORDS = {
    "fr": {"day": ("jour", "jours"), "bday": ("jour ouvré", "jours ouvrés"), "week": ("semaine", "semaines"),
           "month": ("mois", "mois"), "year": ("an", "ans"), "and": " et "},
    "en": {"day": ("day", "days"), "bday": ("working day", "working days"), "week": ("week", "weeks"),
           "month": ("month", "months"), "year": ("year", "years"), "and": " and "},
}  # fmt: skip


def num(n: int, lang: str) -> str:
    return f"{n:,}".replace(",", " " if lang == "fr" else ",")


def count(n: int, unit: str, lang: str) -> str:
    """« 1 jour », « 104 jours », « 1 working day »."""
    return f"{num(n, lang)} {_WORDS[lang][unit][0 if abs(n) <= 1 else 1]}"


def join(parts: list[str], lang: str) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + _WORDS[lang]["and"] + parts[-1]


def short(d: date, lang: str, year: bool = True) -> str:
    """« 1er mars 2026 », « 1 March 2026 »."""
    day = "1er" if lang == "fr" and d.day == 1 else str(d.day)
    return f"{day} {_MONTH_NAMES[lang][d.month - 1]}" + (f" {d.year}" if year else "")


def long(d: date, lang: str) -> str:
    """« mardi 3 mars 2026 », « Tuesday 3 March 2026 »."""
    return f"{_DAYS[lang][d.weekday()]} {short(d, lang)}"


def relative(d: date, today: date, lang: str) -> str:
    """« dans 217 jours », « il y a 3 jours », « aujourd'hui »."""
    n = (d - today).days
    if n == 0:
        return "aujourd'hui" if lang == "fr" else "today"
    if lang == "fr":
        return f"dans {count(n, 'day', lang)}" if n > 0 else f"il y a {count(-n, 'day', lang)}"
    return f"in {count(n, 'day', lang)}" if n > 0 else f"{count(-n, 'day', lang)} ago"


def weeks_text(days: int, lang: str) -> str:
    w, d = divmod(abs(days), 7)
    parts = ([count(w, "week", lang)] if w else []) + ([count(d, "day", lang)] if d or not w else [])
    return join(parts, lang)


def ymd_text(a: date, b: date, lang: str) -> str:
    y, m, d = ymd_between(a, b)
    parts = [count(v, u, lang) for v, u in ((y, "year"), (m, "month"), (d, "day")) if v]
    return join(parts or [count(0, "day", lang)], lang)


def week_text(d: date, lang: str) -> str:
    """« 28 (du lundi 12 au dimanche 18 juillet 2027) »: the ISO 8601 week and its seven days."""
    monday = d - timedelta(days=d.weekday())
    sunday = monday + timedelta(days=6)
    first = short(monday, lang, year=monday.year != sunday.year)
    if monday.month == sunday.month:
        first = ("1er" if lang == "fr" and monday.day == 1 else str(monday.day))
    span = f"du {first} au {short(sunday, lang)}" if lang == "fr" else f"{first} to {short(sunday, lang)}"
    return f"{d.isocalendar().week} ({span})"


def year_day_text(d: date, lang: str) -> str:
    n, total = d.timetuple().tm_yday, 366 if calendar.isleap(d.year) else 365
    if lang == "fr":
        return f"{n}{'er' if n == 1 else 'e'} sur {total}"
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix} of {total}"


# ------------------------------------------------------------------ the card

_UNIT_LABEL = {
    "fr": {"day": "Jours", "bday": "Jours ouvrés", "week": "Semaines", "month": "Mois", "year": "Années"},
    "en": {"day": "Days", "bday": "Working days", "week": "Weeks", "month": "Months", "year": "Years"},
}
_BUSINESS_NOTE = {"fr": "Jours ouvrés : du lundi au vendredi, jours fériés non déduits.",
                  "en": "Working days: Monday to Friday, bank holidays not removed."}  # fmt: skip


def rows_for(got: dict, lang: str) -> tuple[str, list[dict]]:
    """(caption, rows) of a date sum; every value is written out, ``raw`` is what a copy or a check reads."""
    fr = lang == "fr"
    today, op = got["today"], got["op"]

    def row(label: str, value: str, raw: object = "", main: bool = False) -> dict:
        return {"label": label, "value": value, "raw": str(raw), **({"main": True} if main else {})}

    if op == "span":
        a, b = got["a"], got["b"]
        sign = -1 if b < a else 1
        lo, hi = (a, b) if sign > 0 else (b, a)
        days = (hi - lo).days
        if got.get("countdown"):
            target = lo if got.get("past") else hi
            caption = ("Depuis le " if fr else "Since ") + long(target, lang) if got.get("past") else (
                ("Jusqu'au " if fr else "Until ") + long(target, lang))
            label = ("Jours écoulés" if fr else "Days elapsed") if got.get("past") else (
                "Jours restants" if fr else "Days left")
        else:
            caption = f"Du {long(a, lang)} au {long(b, lang)}" if fr else f"From {long(a, lang)} to {long(b, lang)}"
            label = "Durée" if fr else "Duration"
        work = business_between(lo, hi)
        rows = [row(label, count(days, "day", lang), days, main=not got.get("business")),
                row("En semaines" if fr else "In weeks", weeks_text(days, lang), days),
                row("En mois" if fr else "In months", ymd_text(lo, hi, lang), days),
                row("Jours ouvrés (lun.–ven.)" if fr else "Working days (Mon–Fri)", count(work, "bday", lang), work,
                    main=bool(got.get("business")))]  # fmt: skip
        return caption, rows
    if op == "add":
        res = _shift(got["start"], got["n"], got["unit"], got["back"])
        what = count(got["n"], got["unit"], lang)
        if fr:
            caption = f"{what} {'avant' if got['back'] else 'après'} le {long(got['start'], lang)}"
        else:
            caption = f"{what} {'before' if got['back'] else 'after'} {long(got['start'], lang)}"
        return caption, [row("Date", long(res, lang), res.isoformat(), main=True),
                         row("Semaine ISO" if fr else "ISO week", week_text(res, lang), res.isocalendar().week),
                         row("Par rapport à aujourd'hui" if fr else "From today", relative(res, today, lang),
                             (res - today).days)]  # fmt: skip
    if op == "age":
        born = got["born"]
        y, _, _ = ymd_between(born, today)
        nxt = next_birthday(born, today)
        caption = ("Naissance le " if fr else "Born ") + long(born, lang)
        return caption, [row("Âge" if fr else "Age", count(y, "year", lang), y, main=True),
                         row("Précisément" if fr else "Exactly", ymd_text(born, today, lang), y),
                         row("Prochain anniversaire" if fr else "Next birthday",
                             f"{long(nxt, lang)}, {relative(nxt, today, lang)}", nxt.isoformat()),
                         row("Jours vécus" if fr else "Days lived", count((today - born).days, "day", lang),
                             (today - born).days)]  # fmt: skip
    d = got["date"]
    week = got.get("main") == "week"
    return long(d, lang), [
        row("Jour" if fr else "Day", _DAYS[lang][d.weekday()], d.isoweekday(), main=not week),
        row("Semaine ISO" if fr else "ISO week", week_text(d, lang), d.isocalendar().week, main=week),
        row("Jour de l'année" if fr else "Day of the year", year_day_text(d, lang), d.timetuple().tm_yday),
        row("Par rapport à aujourd'hui" if fr else "From today", relative(d, today, lang), (d - today).days),
    ]


_TITLES = {"span": ("Durée entre deux dates", "Time between two dates"), "countdown": ("Compte à rebours", "Countdown"),
           "since": ("Temps écoulé", "Time elapsed"), "add": ("Calcul de date", "Date calculation"),
           "age": ("Âge", "Age"), "day": ("Jour de la semaine", "Day of the week"),
           "week": ("Numéro de semaine", "Week number")}  # fmt: skip


def card(got: dict, lang: str = "fr") -> dict:
    """The date card: a calculator card (``type: "calc"``, ``kind: "date"``) whose inputs are dates. ``today`` is
    the user's day when it was computed: the browser recomputes from it, so the card says the same later."""
    lang = "en" if lang == "en" else "fr"
    fr = lang == "fr"
    op = got["op"]
    caption, rows = rows_for(got, lang)
    inputs: list[dict] = []

    def inp(key: str, label: str, value: date | int, kind: str = "date") -> None:
        inputs.append({"key": key, "label": label, "type": kind, "unit": "",
                       "value": value.isoformat() if isinstance(value, date) else str(value)})  # fmt: skip

    extra: dict = {}
    title = op
    if op == "span":
        if got.get("countdown"):
            title = "since" if got.get("past") else "countdown"
            inp("b", "Date", got["a"] if got.get("past") else got["b"])
            extra = {"countdown": True}
        else:
            inp("a", "Du" if fr else "From", got["a"])
            inp("b", "Au" if fr else "To", got["b"])
        extra["business"] = bool(got.get("business"))
    elif op == "add":
        inp("start", "Date de départ" if fr else "Start date", got["start"])
        inp("n", _UNIT_LABEL[lang][got["unit"]], got["n"], "number")
        extra = {"unit": got["unit"], "back": bool(got["back"])}
    elif op == "age":
        inp("born", "Date de naissance" if fr else "Date of birth", got["born"])
    else:
        inp("date", "Date", got["date"])
        extra = {"main": got.get("main") or "weekday"}
        title = "week" if extra["main"] == "week" else "day"
    business = op == "span" or (op == "add" and got["unit"] == "bday")
    return {"type": "calc", "v": 1, "kind": "date", "op": op, "title": _TITLES[title][0 if fr else 1],
            "lang": lang, "caption": caption, "inputs": inputs, "rows": rows, "formula": "", "today": got["today"].isoformat(),
            "note": _BUSINESS_NOTE[lang] if business else "", **extra}  # fmt: skip


def summary(w: dict, lang: str = "fr") -> str:
    """The results for the model, one line: « Du mardi 3 mars 2026 au lundi 15 juin 2026. Durée : 104 jours ; … »."""
    sep = " : " if lang != "en" else ": "
    return f"{w.get('caption', '')}. " + " ; ".join(f"{r['label']}{sep}{r['value']}" for r in w.get("rows", [])) + "."
