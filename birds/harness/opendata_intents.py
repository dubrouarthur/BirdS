"""Deterministic reading of the user's OWN words for the open-data tools (birds/harness/tools/opendata).

Bird S 4B was never trained on these tools, so the harness decides, as birds/harness/intents.py does for places,
companies, rates and weather: a confident parser returns the call itself (``Intent.args``), run before the first
generation; nothing is guessed from the model's text. Each parser says yes only on a clear ask and stays silent on
ordinary office prompts (« rédige un mail… », « comment calculer… », « c'est quoi un KPI ? »): see
scripts/trigger_bench.py (families opendata_*) and tests/test_opendata.py. Pure functions, no I/O.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

from birds.harness.intents import FIRST_NAMES, Intent, known_place
from birds.harness.tools.opendata import calendar as cal
from birds.harness.tools.opendata import countries
from birds.harness.tools.opendata.commune import looks_like_address
from birds.harness.tools.opendata.places_fr import where as fr_where
from birds.harness.tools.opendata.stats import indicator_of
from birds.opendata_schemas import CHART_TOOLS, OPENDATA_NAMES

OWN_ANSWER = set(OPENDATA_NAMES)  # the card answers: web tools withdrawn unless the words ask for the web


def own(prefill) -> bool:
    return bool(prefill is not None and prefill.tool in OWN_ANSWER)


def usable(prefill, cfg) -> bool:
    """False for a market quote this deployment cannot serve (shares without the licensed feed's key)."""
    if prefill is None or prefill.tool != "get_quote" or not prefill.args:
        return True
    from birds.harness.tools.opendata.finance import usable as quote_usable

    return quote_usable(prefill.args, cfg)


def withdraw(prefill) -> set[str]:
    """Tools to withdraw for this turn: a statistics chart is already drawn, so no second make_chart."""
    return {"make_chart"} if prefill is not None and prefill.tool in CHART_TOOLS else set()


def _clean(text: str) -> str:
    t = " ".join(str(text or "").replace("’", "'").split())
    return re.sub(r"^(?:bonjour|bonsoir|salut|hello|hi)\b[\s,!]*", "", t, flags=re.I)


# a piece of writing, a file, code or a how-to: the data is context there, never a card of its own
_DELIVERABLE = re.compile(
    r"\b(?:r[ée]dig\w*|[ée]cri(?:s|re|vez|t)\b|mail|e-mail|courriel|courrier|lettre|traduis\w*|traduire|reformule\w*|"
    r"r[ée]sum\w*|pr[ée]sentation|diapo\w*|slides?|pptx|powerpoint|deck|document|docx|rapport|report|note de|"
    r"tableur|excel|xlsx|spreadsheet|feuille de calcul|draft|write|compose|programme\w*|fonction|script|"
    r"code(?!\s+(?:postal|insee|naf|ape|commune))|python|"
    r"javascript|sql|formule|formula|macro|vba|api\b|tableau|table|"
    # a task on the user's text (« Translate into French: … », « Corrige l'orthographe : … », « Mets en forme : … »)
    r"translat\w*|summari[sz]\w*|proofread\w*|rewrit\w*|rephras\w*|paraphras\w*|corrige[sz]?|corriger|"
    r"orthographe|relis|relire|mets\s+en\s+forme|mettre\s+en\s+forme)\b",
    re.I,
)
_HOWTO = re.compile(
    r"\b(?:comment|how (?:do|to|can|should)|pourquoi|why|explique\w*|explain|d[ée]finition|define|qu'est-ce qu|"
    r"c'est quoi|what is|what's|que signifie|what does)\b",
    re.I,
)


# ---------------------------------------------------------------- calendar (holidays, working days)

_HOLIDAY = re.compile(r"\bjours?\s+f[ée]ri[ée]s?\b|\bf[ée]ri[ée]s?\b|\bpublic holidays?\b|\bbank holidays?\b|"
                      r"\bholidays?\s+in\b|\bnational holidays?\b", re.I)  # fmt: skip
_WORKDAYS = re.compile(r"\bjours?\s+ouvr(?:[ée]s?|ables?)\b|\bouvr[ée]s\b|\bworking days?\b|\bbusiness days?\b|"
                       r"\bwork days?\b|\bweekdays\b", re.I)  # fmt: skip
_MONTH = (r"janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre|d[ée]cembre|"
          r"january|february|march|april|may|june|july|august|september|october|november|december")  # fmt: skip
_DATE = (rf"(?:(?:le\s+|the\s+)?(?:1er|\d{{1,2}})\s+(?:{_MONTH})(?:\s+(?:19|20)\d\d)?|(?:{_MONTH})\s+\d{{1,2}}"
         rf"(?:st|nd|rd|th)?(?:,?\s+(?:19|20)\d\d)?|\d{{1,2}}/\d{{1,2}}(?:/(?:\d{{4}}|\d{{2}}))?|(?:19|20)\d\d-\d\d-\d\d)")  # fmt: skip
_RX_DATE = re.compile(_DATE, re.I)
_RX_MONTH_YEAR = re.compile(rf"\b(?:en\s+|in\s+|de\s+|du mois de\s+|pour\s+|for\s+)?({_MONTH})(?:\s+((?:19|20)\d\d))?\b",
                            re.I)  # fmt: skip
_RX_YEAR = re.compile(r"\b((?:19|20)\d\d)\b")
_RX_PLUS = re.compile(r"\b[jJ]\s*\+\s*(\d{1,3})\b(?:\s*(?:jours?\s+)?ouvr\w*)?|\b(\d{1,3})\s+(?:jours?\s+ouvr\w*|"
                      r"working days?|business days?)", re.I)  # fmt: skip
_RX_FROM = re.compile(rf"\b(?:[àa]\s+partir\s+du|[àa]\s+compter\s+du|apr[èe]s\s+le|depuis\s+le|du|from|after|starting)\s+"
                      rf"(?P<d>{_DATE})", re.I)  # fmt: skip
_RX_WEEKDAY = re.compile(
    rf"(?P<d>{_DATE})\s+(?:tombe|tombera|est|sera|c'est)\s+(?:un\s+)?quel\s+jour|quel\s+jour\s+(?:tombe|tombera|est|"
    rf"sera)\s+(?P<d2>{_DATE})|what\s+day\s+(?:is|does|will)\s+(?P<d3>{_DATE})|(?P<d4>{_DATE})\s+(?:est-il|est-ce|"
    rf"sera-t-il|c'est)\s+(?:un\s+jour\s+)?f[ée]ri[ée]|is\s+(?P<d5>{_DATE})\s+a\s+(?:public\s+|bank\s+)?holiday|"
    rf"(?P<d6>{_DATE})\s+(?:est\s+)?f[ée]ri[ée]\s*\?",
    re.I,
)
_NOT_CALENDAR = re.compile(r"\b(?:pose[rz]?|prendre|prends|cong[ée]s?\s+pay[ée]s|rtt|cale|planifie|organise|"
                           r"r[ée]union|rdv|rendez-vous|meeting|majoration|pay[ée]s?\s+double|travaill[ée]|"
                           r"heures?\s+sup|salaire)\b", re.I)  # fmt: skip

# the user's own leave, contract or project: a holiday calendar is not their balance or their deadline
_CAL_OWN = re.compile(r"\b(?:me|mon|ma|mes|my|I\s+have|do\s+I|il\s+me|cong[ée]s?|leaves?|vacances|contrats?|"
                      r"contracts?|projets?|projects?|solde|balance|reste-t-il|reste\s+t\s+il|left)\b", re.I)  # fmt: skip


def _zone_words(t: str) -> str:
    f = cal.fold(t)
    for w in sorted(cal._ZONE_WORDS, key=len, reverse=True):
        if w in ("france", "metropole") or len(w) < 4:
            continue
        if re.search(r"(?<![\w-])" + re.escape(w) + r"(?![\w-])", f):
            return cal._ZONE_WORDS[w]
    for w in sorted(cal._COUNTRY_WORDS, key=len, reverse=True):
        if len(w) <= 2:
            if re.search(r"(?<![\w-])" + w.upper() + r"(?![\w-])", t):
                return cal._COUNTRY_WORDS[w]
            continue
        if re.search(r"(?<![\w-])" + re.escape(w) + r"(?![\w-])", f):
            return cal._COUNTRY_WORDS[w]
    return "metropole"


def _iso(d: str, today: date) -> str:
    try:
        kind, y, m, day = cal.parse_period(re.sub(r"^(?:le|the)\s+", "", d.strip(), flags=re.I), today)
    except Exception:  # noqa: BLE001 - not a date this reader knows
        return ""
    return day.isoformat() if day else ""


_DAY1 = r"(?:le\s+|the\s+)?(?:1er|\d{1,2})(?:st|nd|rd|th)?"
_RX_RANGE = re.compile(
    rf"\b(?:entre|between|du|from)\s+(?:le\s+|the\s+)?(?P<a>{_DATE}|{_DAY1})\s+(?:et|and|au|to|until)\s+"
    rf"(?:le\s+|the\s+)?(?P<b>{_DATE})", re.I)  # fmt: skip
_RX_UNTIL = re.compile(
    rf"\b(?:(?P<x>avant|before)|d'ici(?:\s+au)?|jusqu'au|jusqu'[àa]|until|up\s+to)\s+(?:le\s+|the\s+)?(?P<b>{_DATE})",
    re.I)  # fmt: skip
_RX_HAS_YEAR = re.compile(r"(?:19|20)\d\d|/\d{2}$")


def _date(d: str, today: date) -> date:
    return date.fromisoformat(_iso(d, today))  # ValueError when the words are not a date


def _span(t: str, today: date) -> tuple[date, date] | None:
    """The two dates of « entre le 3 mars et le 17 avril 2027 », « du 1er au 20 mai », « d'ici le 24 décembre »
    (from today), « avant le 24 décembre » (the day before). A first date without a year or a month takes the
    second one's; the earlier date always comes first."""
    m = _RX_RANGE.search(t)
    if m:
        a, b = m.group("a"), m.group("b")
        num = re.fullmatch(r"(?:le\s+|the\s+)?(\d{1,2}|1er)(?:st|nd|rd|th)?", a.strip(), re.I)
        try:
            if num:  # « du 1er au 20 mai »: the first day is in the second date's month
                end = _date(b, today)
                start = end.replace(day=int(num.group(1).lower().replace("1er", "1")))
            elif _RX_HAS_YEAR.search(b) and not _RX_HAS_YEAR.search(a):  # « entre le 3 mars et le 17 avril 2027 »
                end = _date(b, today)
                start = _date(a, today).replace(year=end.year)
                if start > end:
                    start = start.replace(year=end.year - 1)
            else:  # the second date is the first one to come after the first
                start = _date(a, today)
                end = _date(b, start)
        except (ValueError, TypeError):  # « du 31 au 30 avril », a 29 February of a common year, not a date
            return None
        return (start, end) if start <= end else (end, start)
    m = _RX_UNTIL.search(t)
    if m:
        end_iso = _iso(m.group("b"), today)
        if not end_iso:
            return None
        end = date.fromisoformat(end_iso) - timedelta(days=1 if m.group("x") else 0)
        return (today, end) if end >= today else None
    return None


def calendar(text: str, lang: str = "fr", today: date | None = None) -> Intent | None:
    """« combien de jours ouvrés en mai 2027 », « jours fériés 2027 en Alsace-Moselle », « J+15 ouvrés à partir du
    20 avril », « le 8 mai tombe quel jour », « le 6 janvier est-il férié en Espagne ? »."""
    today = today or cal.today_paris()
    t = _clean(text)
    if not t or len(t) > 220 or _DELIVERABLE.search(t) or re.search(
            r"\b(?:comment|how (?:to|do|can)|diff[ée]rence|d[ée]finition|signifi\w*|veut dire|c'est quoi|qu'est-ce|"
            r"what is|what's the difference)\b", t, re.I):  # fmt: skip
        return None
    if _CAL_OWN.search(t):
        return None  # « combien de jours ouvrés de congés me reste-t-il ? », « … avant la fin du projet »
    hol, work, plus = _HOLIDAY.search(t), _WORKDAYS.search(t), _RX_PLUS.search(t)
    wd = _RX_WEEKDAY.search(t)
    if not (hol or work or plus or wd):
        return None
    if _NOT_CALENDAR.search(t) and not (plus or wd):
        return None  # « pose un congé le 8 mai », « réunion le jour férié »: an event or an HR question
    zone = _zone_words(t)
    if plus and not work:
        return None  # « J+30 sur la facture »: calendar days in France, a sum for the model, never working days
    if plus:
        n = int(plus.group(1) or plus.group(2))
        m = _RX_FROM.search(t)
        start = _iso(m.group("d"), today) if m else ""
        if not start and re.search(r"\b(?:dans|in|d'ici|from today|aujourd'hui|from now)\b", t, re.I):
            start = today.isoformat()
        if start and 0 < n <= cal.MAX_ADD:
            return Intent("work_calendar", {"period": start, "zone": zone, "add_days": n}, keep_web=False)
        return None  # « nos délais sont de 5 jours ouvrés »: no date to count from
    if wd:
        d = next(g for g in (wd.group(k) for k in ("d", "d2", "d3", "d4", "d5", "d6")) if g)
        iso = _iso(d, today)
        return Intent("work_calendar", {"period": iso, "zone": zone}, keep_web=False) if iso else None
    if not (hol or work):
        return None
    span = _span(t, today) if work else None
    if span and not re.search(r"\b(?:combien|nombre|how many|count|compte[rz]?|calcul\w*|reste)\b", t, re.I):
        span = None  # « on livre entre le 3 et le 17 mars, en jours ouvrés »: a statement
    if span and (span[1] - span[0]).days > cal.MAX_RANGE:
        return None  # more than three years: no card, the answer says why
    if span:
        a, b = span
        if a.day == 1 and b == cal._month_end(a.year, a.month):  # a whole month: the month card, with its grid
            return Intent("work_calendar", {"period": f"{a.year}-{a.month:02d}", "zone": zone}, keep_web=False)
        return Intent("work_calendar", {"period": a.isoformat(), "until": b.isoformat(), "zone": zone},
                      keep_web=False)  # fmt: skip
    # « combien de jours ouvrés en mai 2027 », « jours fériés de décembre »: a month; else a year (this one)
    mm = _RX_MONTH_YEAR.search(t)
    year_m = _RX_YEAR.search(t)
    if re.search(r"\b(?:ce mois|this month)\b", t, re.I):
        period = f"{today.year}-{today.month:02d}"
    elif re.search(r"\b(?:le mois prochain|next month)\b", t, re.I):
        period = f"{today.year + (today.month == 12)}-{today.month % 12 + 1:02d}"
    elif mm and not (mm.group(1).lower() == "mai" and re.search(r"\b8\s+mai|1er\s+mai\b", t, re.I) and hol):
        mo = cal._MONTH_WORDS.get(cal.fold(mm.group(1)))
        y = int(mm.group(2)) if mm.group(2) else (int(year_m.group(1)) if year_m else
                                                  (today.year if mo >= today.month else today.year + 1))  # fmt: skip
        period = f"{y}-{mo:02d}"
    elif year_m:
        period = year_m.group(1)
    elif re.search(r"\b(?:l'an prochain|l'ann[ée]e prochaine|next year)\b", t, re.I):
        period = str(today.year + 1)
    else:
        period = str(today.year)
    if work and not re.search(r"\b(?:combien|nombre|how many|count|compte|calcul\w*|liste|quels?|quelles?|y a-t-il|"
                              r"en\s+(?:" + _MONTH + r")|\d{4})\b", t, re.I):  # fmt: skip
        return None  # « on travaille en jours ouvrés » is a statement, not an ask
    if hol and not work and not (t.rstrip().endswith("?") or re.search(
            r"\b(?:quels?|quelles?|liste|combien|calendrier|dates?|which|list|when|how many|(?:19|20)\d\d|"
            r"l'an(?:n[ée]e)? prochaine?|cette ann[ée]e|next year|this year)\b|^(?:les\s+)?jours\s+f[ée]ri[ée]s(?:\s+(?:en|de|du|des|à|au|in|pour)\b|\s*(?:19|20)\d\d|\s*$)|"
            r"^public holidays",
            t, re.I)):  # fmt: skip
        return None
    return Intent("work_calendar", {"period": period, "zone": zone}, keep_web=False)


# ---------------------------------------------------------------- school holidays (work_calendar, ``school``)

_SCHOOL = re.compile(r"\bvacances\s+scolaires?\b|\bcong[ée]s\s+scolaires\b|\bcalendrier\s+scolaire\b|"
                     r"\bschool\s+(?:holidays?|vacations?|breaks?|calendar|term\s+dates)\b|\bhalf[- ]term\b|"
                     r"\brentr[ée]e\s+(?:scolaire|des\s+classes)\b|\bp[ée]riodes?\s+de\s+vacances\b|"
    r"\bvacances\b[^.?!]{0,20}\bzones?\s+[ABCabc]\b", re.I)  # fmt: skip
# a named break: (words, month it falls in)
_BREAKS = (
    (r"toussaint|autumn\s+(?:half[- ]term|break|holidays?)|october\s+(?:break|holidays?)", 10),
    (r"no[ëe]l|christmas", 12),
    (r"f[ée]vrier|hiver|winter|february|ski", 2),
    (r"printemps|p[âa]ques|spring|easter|avril|april", 4),
    (r"ascension", 5),
    (r"[ée]t[ée]|grandes\s+vacances|summer|juillet|ao[uû]t|july|august|rentr[ée]e", 7),
)
_BREAK = re.compile(r"\b(?:vacances\s+(?:de\s+(?:la\s+)?|d'|du\s+)?(?:" + "|".join(b for b, _ in _BREAKS) + r")|"
                    r"grandes\s+vacances|pont\s+de\s+l'ascension|rentr[ée]e(?:\s+scolaire|\s+des\s+classes)?|"
                    r"(?:christmas|easter|winter|spring|summer|february|autumn|october)\s+(?:school\s+)?"
                    r"(?:holidays?|break|vacation))\b", re.I)  # fmt: skip
_ZONE_LETTERS = re.compile(r"\bzones?\s+([ABCabc])\b((?:\s*(?:,|et|and|&|/|ou|or)\s*(?:zone\s+)?[ABCabc]\b)*)")
_ACADEMIE = re.compile(r"\bacad[ée]mie\s+(?:de\s+|d')?([A-ZÀ-Ý][\w'-]+(?:[- ][A-ZÀ-Ý][\w'-]+)?)")
# not dates: a trip, an activity, the user's own balance of leave, a piece of writing about the holidays
_SCHOOL_NOT = re.compile(r"\b(?:o[uù]\s+partir|destinations?|id[ée]es?|activit[ée]s?|que\s+faire|occuper|stages?|"
                         r"colonies?|s[ée]jours?|h[ôo]tels?|locations?|voyages?|billets?|trains?|vols?|"
                         r"where\s+to\s+go|things\s+to\s+do|ideas?|trips?|travel|solde|reste-t-il|reste\s+t\s+il|je\s+pars|"
                         r"nous\s+partons|on\s+part|partir\s+(?:en|au|à|a)\b|"
                         r"me\s+reste|left|balance|devoirs|homework|cahier|garde\s+d'enfants?|babysit\w*)\b", re.I)  # fmt: skip
_WHEN = re.compile(r"\b(?:quand|dates?|when|c'est\s+quand|[àa]\s+quelle\s+date|commencent|finissent|"
                   r"reprise|reprennent|jusqu'(?:à|au)\s+quand|zones?\s+[abc]\b|acad[ée]mie)\b", re.I)  # fmt: skip


# school days and the day classes resume (« ont-ils classe le 1er mars ? », « reprise des cours »)
_CLASS = re.compile(r"\b(?:ont|a|ai|avons|avez)[- ](?:t[- ])?(?:ils|elles|on|il|elle)?\s*(?:classe|cours|[ée]cole)\b|"
                    r"\bpas\s+(?:de\s+)?(?:classe|cours|d'[ée]cole)\b|\breprise\s+des\s+cours\b|"
                    r"\breprennent\s+les\s+cours\b|\bjours?\s+de\s+classe\b|\bschool\s+days?\b|"
                    r"\bback\s+to\s+school\b", re.I)  # fmt: skip


def school_cue(text: str) -> bool:
    """Looser than ``school_words``: any word of the school calendar (a named break, classes, the start of the year),
    for the router's checks (the model decides; the parser above stays strict)."""
    t = _clean(text)
    return bool(school_words(t) or _BREAK.search(t) or _CLASS.search(t))


def school_words(text: str) -> bool:
    """The words name the school calendar (school holidays, a named break with a zone, the start of the year)."""
    t = _clean(text)
    return bool(_SCHOOL.search(t) or (_BREAK.search(t) and (_ZONE_LETTERS.search(t) or _ACADEMIE.search(t))))


def _school_zone(t: str) -> str:
    """The ``school`` argument from the user's words: « B », « A, B, C », « Corse », an academy; default A, B, C."""
    from birds.harness.tools.opendata import school

    m = _ZONE_LETTERS.search(t)
    if m:
        letters = [m.group(1).upper()] + [x.upper() for x in re.findall(r"\b([ABCabc])\b", m.group(2) or "")]
        return ", ".join(dict.fromkeys(letters))
    m = _ACADEMIE.search(t)
    if m and school.zones_of(m.group(1))[1]:
        return school.zones_of(m.group(1))[1]
    f = cal.fold(t)
    for w in sorted(school._ZONE_WORDS, key=len, reverse=True):
        if len(w) < 4 or school._ZONE_WORDS[w] == "ABC":
            continue
        if re.search(r"(?<![\w-])" + re.escape(w) + r"(?![\w-])", f):
            return school.zone_label(school._ZONE_WORDS[w], "fr")
    for w in sorted(school._ACADEMY_WORDS, key=len, reverse=True):
        wf = cal.fold(w)
        if len(wf) >= 4 and re.search(
            r"(?<![\w-])(?:a|de|d'|en|sur|pour|academie de)\s+" + re.escape(wf) + r"(?![\w-])", f
        ):
            return school._ACADEMY_WORDS[w]
    return "A, B, C"


def school_holidays(text: str, lang: str = "fr", today: date | None = None) -> Intent | None:
    """« vacances de février zone B », « vacances scolaires 2026-2027 », « prochaines vacances scolaires à Rennes »,
    « le 22 février 2027, c'est les vacances en zone C ? », « quand sont les vacances de Pâques ? »."""
    today = today or cal.today_paris()
    t = _clean(text)
    if not t or len(t) > 220 or _DELIVERABLE.search(t) or _HOWTO.search(t) and not _WHEN.search(t):
        return None
    strong, brk = _SCHOOL.search(t), _BREAK.search(t)
    if not (strong or brk) or _SCHOOL_NOT.search(t):
        return None
    if not strong and not (_ZONE_LETTERS.search(t) or _ACADEMIE.search(t) or re.search(
            r"\b(?:quand|when)\b.{0,30}\bvacances\b|\bvacances\b.{0,40}\b(?:commencent|finissent|c'est\s+quand)\b|"
            r"\bdates?\s+des\s+vacances\b|\bdate\s+de\s+la\s+rentr[ée]e\b|\brentr[ée]e\s+scolaire\b", t, re.I)):  # fmt: skip
        return None  # « je pars en vacances de Noël » is a trip, not a calendar ask
    zone = _school_zone(t)
    sy = re.search(r"\b((?:19|20)\d\d)\s*[-/]\s*((?:19|20)\d\d|\d\d)\b", t)
    dm = _RX_DATE.search(t)
    year_m = _RX_YEAR.search(t)
    period = "prochaines"  # no date: the holidays under way and the next ones
    if sy and int(sy.group(2)[-2:]) == (int(sy.group(1)) + 1) % 100:
        period = f"{sy.group(1)}-{int(sy.group(1)) + 1}"
    elif dm and _iso(dm.group(0), today):
        period = _iso(dm.group(0), today)
    elif brk and not re.search(r"\bprochaines?\b|\bnext\b", t, re.I):
        word = brk.group(0)
        mo = next(m for b, m in _BREAKS if re.search(b, word, re.I)) if not re.search(
            r"grandes\s+vacances|rentr", word, re.I) else 7  # fmt: skip
        if re.search(r"pont\s+de\s+l'ascension", word, re.I):
            mo = 5
        y = int(year_m.group(1)) if year_m else (today.year if mo >= today.month else today.year + 1)
        if not year_m and mo == today.month and mo != 7:
            y = today.year
        period = f"{y}-{mo:02d}"
    else:
        mm = _RX_MONTH_YEAR.search(t)
        if mm and strong:
            mo = cal._MONTH_WORDS.get(cal.fold(mm.group(1)))
            y = int(mm.group(2)) if mm.group(2) else (int(year_m.group(1)) if year_m else
                                                      (today.year if mo >= today.month else today.year + 1))  # fmt: skip
            period = f"{y}-{mo:02d}"
        elif year_m and not re.search(r"\bprochaines?\b|\bnext\b", t, re.I):
            period = year_m.group(1)
    return Intent("work_calendar", {"period": period, "school": zone}, keep_web=False)


# ---------------------------------------------------------------- statistics (charts of real series)

_CHART_CUE = re.compile(
    r"\b(?:graphiques?|graphe|courbes?|en graphique|chart|graph|plot|visualis\w*|diagramme)\b", re.I
)
_COMPARE = re.compile(r"\b(?:vs\.?|versus|contre|compar\w*|et|and)\b", re.I)
_SINCE_YEAR = re.compile(
    r"\b(?:depuis|since|from|de|entre|between|d[ée]but)\s+(?:l'an\s+|the year\s+)?((?:19|20)\d\d)\b", re.I
)
_SINCE_N = re.compile(r"\b(?:sur|over|depuis|ces|les|the last|the past|last|past|des)\s+(\d{1,2})\s+(?:derni[èe]res\s+)?"
                      r"(ans|ann[ée]es|years|mois|months|derniers mois)\b", re.I)  # fmt: skip
_CREATIONS_ASK = re.compile(r"\bcombien\s+d'entreprises\s+(?:ont\s+[ée]t[ée]\s+)?cr[ée]{2}e?s|\bnombre\s+de\s+cr[ée]ations\s+"
                            r"d'entreprises|\bhow many (?:businesses|companies) (?:were )?(?:created|started)", re.I)  # fmt: skip
_BUSINESS = re.compile(
    r"\b(?:entreprises?|professionnels?|pros?|industriels?|business(?:es)?|companies|non-household)\b", re.I
)
_TOWN_OF = re.compile(r"\b(?i:population|habitants)\s+(?i:de|d'|du|of|à|a|in)\s*(?i:la\s+ville\s+de\s+)?"
                      r"(?P<t>[A-ZÀ-Ý][\w'-]+(?:\s+(?:sur|en|le|la|les|de|du|lès|sous)\s+[A-ZÀ-Ý][\w'-]+|"
                      r"\s+[A-ZÀ-Ý][\w'-]+){0,2})")  # fmt: skip
_FOREIGN_CITY = re.compile(r"\b(?:london|londres|berlin|madrid|rome|new york|tokyo|bruxelles|brussels|gen[èe]ve|"
                           r"montr[ée]al|barcelone|barcelona|milan|amsterdam|lisbonne|lisbon|munich|vienne|prague|"
                           r"dubai|duba[iï]|singapour|singapore|shanghai|p[ée]kin|beijing|sydney|los angeles|chicago)\b", re.I)  # fmt: skip


_RANKING = re.compile(r"\b(?:(?:des|les|de\s+nos|of\s+the)\s+(?:\d+\s+)?(?:plus\s+(?:grand|petit|peupl)\w*\s+)?(?:villes|communes|"
                      r"r[ée]gions|d[ée]partements|pays|entreprises|capitales|m[ée]tropoles|agences|cities|countries|"
                      r"regions)|top\s+\d+|classement|ranking|largest|biggest|plus\s+grandes?|plus\s+peupl[ée]e?s)\b", re.I)  # fmt: skip


def _since_of(t: str, today: date) -> str:
    m = _SINCE_N.search(t)
    if m:
        n, unit = int(m.group(1)), m.group(2).lower()
        return f"{n}m" if unit.startswith(("mois", "month", "derniers mois")) else f"{n}y"
    m = _SINCE_YEAR.search(t)
    if m and int(m.group(1)) <= today.year:
        return m.group(1)
    return ""


# the user's own figures (« inflation de mes loyers », « le chômage dans mon équipe », « exportations de notre PME »,
# « l'inflation des salaires »): an official national series would stand in for numbers it is not
_STATS_OWN = re.compile(r"\b(?:mes|mon|ma|notre|nos|my|our|[ée]quipes?|teams?|pme|tpe|salaires?|salari[ée]s|wages?|"
                        r"salar(?:y|ies)|loyers?|rents?)\b", re.I)  # fmt: skip


def own_data(tool: str, text: str) -> bool:
    """The words are about the user's own figures, leave or project: the open-data card cannot answer them."""
    t = _clean(text)
    if tool == "get_statistics":
        return bool(_STATS_OWN.search(t)) and not _CREATIONS_ASK.search(t)
    if tool == "work_calendar":
        if school_cue(t):  # « mes enfants sont en zone B » names the school calendar: only a balance is their own
            return bool(_SCHOOL_NOT.search(t))  # a trip, an activity, the user's balance of leave
        return bool(_CAL_OWN.search(t))
    if tool == "find_tenders":
        return bool(_TENDER_OWN.search(t))
    return False


def statistics(text: str, lang: str = "fr", today: date | None = None) -> Intent | None:
    """« évolution du chômage en France depuis 2015 », « PIB Allemagne vs France », « population de Lille sur 10
    ans », « inflation dans la zone euro sur 24 mois en graphique », « combien d'entreprises créées l'an dernier »."""
    from birds.harness.agent import figures_in, trend_ask  # the same readings as the chart router

    today = today or date.today()
    t = _clean(text)
    from birds.harness.intents import chart_insertion

    t = chart_insertion(t) or t  # « ajoute un graphique du chômage en France au rapport »: the series is the ask
    if not t or len(t) > 240 or _DELIVERABLE.search(t) or _HOWTO.search(t) or own_data("get_statistics", t):
        return None
    key = indicator_of(t)
    if not key or _RANKING.search(t) or figures_in(t):
        return None  # « la population des 3 plus grandes villes »: a ranking, not one series per place
    if key == "electricity" and not _BUSINESS.search(t):
        return None  # households' tariffs are another dataset, not drawn here
    places = countries.find(t)
    since = _since_of(t, today)
    trend = trend_ask(t) or bool(_CHART_CUE.search(t)) or bool(since) or bool(_SINCE_YEAR.search(t))
    compare = len(places) >= 2 and bool(_COMPARE.search(t))
    if key == "creations":
        if not (trend or _CREATIONS_ASK.search(t)):
            return None
        return Intent("get_statistics", {"indicator": key, "places": "France", "since": since}, keep_web=False)
    if key == "electricity":
        names = [countries.name(c, "fr") for c in places if countries.in_eurostat(c)] or ["France"]
        return Intent("get_statistics", {"indicator": key, "places": ", ".join(names), "since": since}, keep_web=False)
    if not (trend or compare):
        return None
    if not places:
        m = _TOWN_OF.search(t)
        if key == "population" and m:
            town = m.group("t").strip(" '-")
            if _FOREIGN_CITY.search(town) or cal.fold(town) in FIRST_NAMES:
                return None
            return Intent("get_statistics", {"indicator": key, "places": town, "since": since}, keep_web=False)
        if _FOREIGN_CITY.search(t):
            return None  # « la population de Londres depuis 2000 »: no series for a foreign city
        if key == "population" and re.search(r"\b(?:de|du|des|of|à|in)\s+[a-zà-ÿ]{3,}", t) and not re.search(
                r"\b(?:fran[cç]ais|france)\b", t, re.I):  # fmt: skip
            return None  # « la population de lyon » typed in lowercase: unclear, leave it to the chart router
        if not re.search(r"\b(?:fran[cç]ais(?:es)?|french|national\w*|hexagone)\b", t, re.I):
            return None  # no place in the user's words: never a France chart filled in for them (grounding)
        places = ["FR"]
    names = ", ".join(countries.name(c, "fr") for c in places[:5])
    return Intent("get_statistics", {"indicator": key, "places": names, "since": since}, keep_web=False)


# ---------------------------------------------------------------- entity card (Wikipedia + Wikidata)

# « c'est quoi X ? » as people type it (production 02/12/2026: « cest quoi un maine coon » got no card, « C'est quoi
# Maine Coon ? » did): the apostrophe left out, « c koi », « ckoi », « qu'est ce que », « kesako », "whats", typed
# lowercase. The words after it decide (``_proper``); a common noun after « un/une » is the model's to judge.
WHAT_LEAD = (r"(?:c'?\s?est|s'?est|c)\s+(?:quoi|koi)|ckoi|qu'?\s?est[\s-]*ce\s+qu(?:e\s+|')(?:c'?est\s+qu(?:e\s+|'))?|"
             r"kes?ke?\s+(?:c'?est\s+)?|kesako\s+|what\s+is|what's|whats|wat\s+is|what\s+are|who\s+are")
_RX_WHAT = re.compile(rf"^(?:et\s+)?(?:{WHAT_LEAD})\s*(?P<x>.{{2,60}}?)\s*\??$", re.I)
# « le Maine Coon, c'est quoi ? », « l'OCDE c koi », « axolotl kesako ? »: the same question, the name first
_RX_WHAT_AFTER = re.compile(r"^(?:et\s+)?(?P<x>[^,?!]{2,60}?)\s*,?\s*(?:c'?\s?est\s+(?:quoi|koi)|c\s+koi|ckoi|"
                            r"kesako|késako)\s*\??$", re.I)
_RX_SHEET = re.compile(
    r"^(?:(?:donne|fais|montre|affiche|pr[ée]pare)(?:-moi|\s+moi)?\s+)?(?:une\s+|la\s+)?(?:fiche|carte\s+d'identit[ée]|"
    r"pr[ée]sentation\s+rapide)\s+(?:pays\s+(?:(?:sur|de|du|des|d'|pour)\s*)?|(?:sur|de|du|des|d'|pour)\s*)(?P<x>[^(?!,:]{2,60}?)\s*(?:\(.*\))?\s*\??$",
    re.I,
)
_RX_FACT = re.compile(
    r"\b(?:quelle\s+est\s+la\s+|c'est\s+quoi\s+la\s+|la\s+)?(?:capitale|monnaie|devise|langue\s+officielle|superficie|"
    r"chef\s+de\s+l'[ée]tat|pr[ée]sident|capital|currency|official\s+language)\s+(?:de\s+la|de\s+l'|du|des|de|d'|of)\s*"
    r"(?P<x>[\w' -]{3,40}?)\s*\??$",
    re.I,
)
# « Qui était Marie Curie ? », « who was Napoleon? »: the past tense asks about a figure of history, the home screen's
# research example (quick-actions « search »). The present tense (« qui est Paul Martin ? ») may be a colleague: the
# model decides that one, never this hint.
_RX_WAS = re.compile(
    r"^(?:et\s+)?(?:qui\s+(?:[ée]tait|fut)|who\s+was)\s+(?P<x>.{2,60}?)\s*\??$",
    re.I,
)
# a figure's name is proper nouns only, joined by particles (« Léonard de Vinci », « Jeanne d'Arc », « Louis XIV »):
# « Thomas sur la photo », « Julie au téléphone », « Pierre, mon grand-père », « Apple's first CEO », « Lyon en 1990 »
# ask about a moment of the user's life or a role, never an encyclopedia entry
_CAP = r"[A-ZÀ-ÖØ-Ý][\w\-]*\.?"
_FIGURE = re.compile(rf"^{_CAP}(?:(?:\s+(?:de|du|des|la|le|von|van|der|den|da|di|del|della|y|el|al|bin|ibn)|\s+d'|\s*-)*"
                     rf"\s*{_CAP})*$")
# what is never a named thing: a possessive, a demonstrative, « le problème », « la suite » (« c'est quoi ton nom ? »,
# « c'est quoi ce bruit ? », « c'est quoi la suite ? »: the conversation or the moment, never an encyclopedia entry)
FALSE_FRIEND = re.compile(
    r"^(?:des|les|mon|ma|mes|ton|ta|tes|son|sa|ses|notre|nos|votre|vos|leur|leurs|ce|cet|cette|ces|ça|ca|cela|my|"
    r"our|your|his|her|their|this|that|these|those|it|le\s+meilleur|la\s+meilleure|le\s+mieux|"
    r"la\s+diff[ée]rence|le\s+probl[èe]me|la\s+proc[ée]dure|le\s+plus|la\s+suite|le\s+but|le\s+souci|"
    r"le\s+programme|le\s+plan|le\s+truc|le\s+principe|l'id[ée]e|la\s+question|la\s+r[ée]ponse|le\s+d[ée]lire|"
    r"the\s+(?:best|difference|problem|point|plan|next|matter|deal|catch)|next)\b",
    re.I,
)
_INDEF = re.compile(r"^(?:un|une|a|an)\s+", re.I)
# for the parsers alone: « un / a » and a lowercase "the …" (« the total population of France ») are the model's call
_GENERIC = re.compile(rf"^(?:un|une|a|an)\b|^the(?!\s+(?-i:[A-Z]))|{FALSE_FRIEND.pattern}", re.I)


def _after_name(x: str) -> str:
    """« Le Maine Coon, c'est quoi ? », « l'OCDE c koi », « NATO, c'est quoi ? »: the name typed first, when its form
    says it is one (an article before it, an acronym, a capital past the first word). The capital of the message's
    first word says nothing (« Bon, c'est quoi ? », « Merci, c'est quoi ? », « Paris, c'est quoi ? »): the model's
    call. '' otherwise."""
    x = x.strip(" '\"«»?.!")
    if re.match(r"(?i:le|la|les|l'|the)\s*\S", x):
        return x
    words = x.split()
    if (len(words) == 1 and len(x) >= 2 and x.isupper()) or any(w[:1].isupper() for w in words[1:]):
        return x
    return ""


def asked_thing(text: str) -> str:
    """The words a « c'est quoi … ? » / "what is …?" question asks about, as typed ('' for another question)."""
    t = _clean(text)
    m = _RX_WHAT.match(t) or _RX_WHAT_AFTER.match(t)
    return m.group("x").strip(" '\"«»?.!") if m else ""


def _proper(x: str, figure: bool = False) -> str:
    """The name of a thing, or '' (a common noun, a person's first name, a sentence). ``figure``: asked in the past
    tense (« qui était … »), a first name and a surname name a figure of history (« Marie Curie »), not a colleague."""
    x = x.strip(" '\"«»?.!")
    x = re.sub(r"\s+(?:exactement|en bref|en r[ée]sum[ée]|stp|svp|please|au juste)$", "", x, flags=re.I)
    if not x or _GENERIC.match(x) or len(x.split()) > 5 or re.search(r"(?i:\b(?:d'une?|un|une|des)\b)", x):
        return ""  # « le DOI d'un article », « le rôle d'une DRH »: a concept, not a named thing
    core = re.sub(r"^(?:le|la|les|l'|the)\s*", "", x, flags=re.I)
    if not core:
        return ""
    if countries.find(core) or (known_place(core) and " " not in core):
        return core
    if not core[:1].isupper() or core.lower() in FIRST_NAMES:
        return ""
    if figure and not _FIGURE.match(core):
        return ""  # « qui était Thomas sur la photo ? »: a first name and what the user saw, not a figure
    words = core.split()
    if len(words) == 2 and words[0].lower() in FIRST_NAMES and not figure:
        return ""  # « Marie Dupont »: a person, maybe a colleague; never looked up
    if re.search(r"\b(?:projet|project|dossier|client|fichier|file|r[ée]union|meeting|[ée]quipe|team)\b", core, re.I):
        return ""
    return core


def entity(text: str, lang: str = "fr") -> Intent | None:
    """« C'est quoi Airbus ? », « fiche sur le Portugal (capitale, population, monnaie) », « capitale du Kenya »,
    « qui était Marie Curie ? »."""
    t = _clean(text)
    if not t or len(t) > 160 or _DELIVERABLE.search(t):
        return None
    for rx in (_RX_SHEET, _RX_WHAT, _RX_WHAT_AFTER, _RX_WAS, _RX_FACT):
        m = rx.match(t) if rx is not _RX_FACT else rx.search(t)
        if not m:
            continue
        raw = m.group("x")
        if rx is _RX_WHAT_AFTER:
            raw = _after_name(raw)
        # « c'est quoi un Maine Coon / un Kpi / une Hypothèque ? »: after « un / a » the parsers never decide, even on
        # the user's capitals (a breed or a term to define: the model's judgement, its training examples); _proper
        # leaves them out, and the hybrid merge never adds a parser card the model did not choose there
        x = _proper(raw, figure=rx is _RX_WAS)
        if rx is _RX_FACT and not countries.find(x):
            continue  # « la capitale de notre réseau »: only a country's facts
        if rx is _RX_SHEET and re.search(r"\b(?:entreprise|soci[ée]t[ée]|poste|paie|produit|client|fournisseur)\b",
                                         m.group("x"), re.I):  # fmt: skip
            return None  # « fiche de poste », « fiche entreprise X »: a job sheet or the company register
        if x:
            return Intent("lookup_entity", {"name": x}, keep_web=False)
    # « qui est Camille Lefébure ? » (present tense, a first name and a surname): maybe a colleague, maybe a public
    # person; nothing is looked up by the parser, the tool is only offered next to the web (router off: the model
    # decides, and an empty lookup is followed by Bird's own web search)
    m = _RX_IS.match(t)
    if m:
        from birds.harness import person

        x = m.group("x").strip(" '\"«»?.!")
        if person.person_shaped(x) and all(w[:1].isupper() for w in x.split() if w.lower() not in ("de", "du", "d'")):
            return Intent("lookup_entity", None, keep_web=True)
    return None


_RX_IS = re.compile(r"^(?:et\s+)?(?:qui\s+est|c'est\s+qui|who\s+is|who's)\s+(?P<x>[^,;:()]{3,60}?)\s*\??$", re.I)


# ---------------------------------------------------------------- public tenders (BOAMP)

_TENDER = re.compile(r"\b(?:appels?\s+d'offres?|\bAO\b|march[ée]s\s+publics?|march[ée]\s+public|consultations?\s+"
                     r"publiques?|commande\s+publique|boamp|public\s+tenders?|tenders?|calls?\s+for\s+tenders?)\b", re.I)  # fmt: skip
_TENDER_NO = re.compile(r"\b(?:r[ée]pon\w+|candidat\w*|m[ée]moire\s+technique|dce|dossier|lettre|offre\s+de\s+prix|"
                        r"remport\w*|gagn\w*|perdu\w*|rejet\w*|attribu\w*|code\s+de\s+la\s+commande|seuils?|r[ée]glement\w*|"
                        r"proc[ée]dures?|formation|respond|bid\s+for|write)\b", re.I)  # fmt: skip
# the user's own bids (« que nous avons perdus », « nos appels d'offres en cours »): their history, not BOAMP
_TENDER_OWN = re.compile(r"(?<![\w-])(?:nous|notre|nos|we|our)\b|\b(?:perdu\w*|gagn[ée]\w*|won|lost)\b", re.I)
_TENDER_ASK = re.compile(r"\b(?:trouve|cherche|liste|montre|affiche|quels?|quelles?|y\s+a-t-il|y\s+a\s+t\s+il|il\s+y\s+a|"
                         r"des|derniers|r[ée]cents|nouveaux|veille|find|list|show|any|latest|new|recent)\b", re.I)  # fmt: skip
_TOPIC = re.compile(r"(?:\b(?:en|de|pour|sur|concernant|dans\s+le\s+domaine\s+(?:du|de\s+la|de\s+l')|in|for|on)\s+|"
                    r"(?:appels?\s+d'offres?|march[ée]s?\s+publics?|tenders?|\bAO\b)\s+)"
                    r"(?P<k>(?!(?:le|la|les|l'|cours|ligne|ce|cette|france|r[ée]gion|bretagne)\b)[a-zà-ÿ][\w'-]*(?:\s+(?:de|des|du|d'|"
                    r"et)?\s*[a-zà-ÿ][\w'-]*){0,3})", re.I)  # fmt: skip
_TOPIC_STOP = re.compile(r"\s+(?:publi\w+|dans|en|sur|du|de\s+la|cette|ce|depuis|pour|à|a|au|aux|in|on|this|since|"
                         r"near|pr[èe]s|stp|svp|r[ée]cent\w*|ouverts?)\b.*$", re.I)  # fmt: skip


def tenders(text: str, lang: str = "fr") -> Intent | None:
    """« appels d'offres en nettoyage de locaux publiés cette semaine », « marchés publics informatique dans le 59 »."""
    t = _clean(text)
    if not t or len(t) > 200 or not _TENDER.search(t) or _TENDER_NO.search(t) or _HOWTO.search(t):
        return None
    if _TENDER_OWN.search(t):
        return None
    # an ask word, or a search typed as a noun phrase (« marchés publics informatique dans le 59 »)
    if _DELIVERABLE.search(t) or not (_TENDER_ASK.search(t) or _TENDER.match(t)):
        return None
    after = t[_TENDER.search(t).end() :]
    # « appels d'offres nettoyage de locaux » : the subject right after the noun, before any preposition inside it
    after = re.sub(r"^(?:\s+(?:boamp|ouverts?|publi[ée]s?|en\s+cours))+", "", after, flags=re.I)
    lead = re.match(r"\s+(?:(?:en|de|des|du|pour|sur|concernant|in|for|on)\s+)?(?:(?:de\s+la|de\s+l'|la|le|les|l'|une?|d')\s*)?"
                    r"(?P<k>(?!(?:le|la|les|l'|cours|ligne|ce|cette|france|r[ée]gion|dans|à|a|au|aux)\b)[a-zà-ÿ]"
                    r"[\w'-]*(?:\s+(?:de|des|du|d'|et)?\s*[a-zà-ÿ][\w'-]*){0,3})", after, re.I)  # fmt: skip
    m = lead or _TOPIC.search(" " + after) or _TOPIC.search(t)
    kw = ""
    if m:
        kw = _TOPIC_STOP.sub("", m.group("k")).strip(" ,.?!")
        if re.fullmatch(r"(?i:publi\w*|ouverts?|r[ée]cents?|en\s+cours|france|ligne)", kw):
            kw = ""
    if len(kw) < 2 or re.match(r"(?i:qu[ei]|qu'|dont|o[uù]|that|which|who)\b", kw):
        return Intent("find_tenders", None)  # a relative clause (« que nous avons perdus ») is not a subject
    label, deps = fr_where(t)
    days = 7 if re.search(r"\bcette\s+semaine|this\s+week|7\s+derniers\s+jours|last\s+week\b", t, re.I) else (
        1 if re.search(r"\baujourd'hui|today\b", t, re.I) else 30)  # fmt: skip
    if label:  # the place is an argument of its own, not a keyword (« voirie Gironde »)
        name = re.escape(label.split(" (")[0])
        kw = re.sub(rf"(?i)\s*\b(?:dans\s+(?:le|la|les|l')\s*|en\s+|du\s+)?{name}\b.*$", "", kw).strip(" ,.?!")
        if len(kw) < 2:
            return Intent("find_tenders", None)
    args = {"query": kw, "days": days}
    if deps:
        args["where"] = deps[0] if len(deps) == 1 else label
    return Intent("find_tenders", args, keep_web=False)


# ---------------------------------------------------------------- scholarly works (OpenAlex, Crossref)

_PAPERS = re.compile(
    r"\b(?:articles?\s+(?:scientifiques?|de\s+recherche|acad[ée]miques?|r[ée]cents?|les\s+plus\s+cit[ée]s)|"
    r"publications?\s+(?:scientifiques?|r[ée]centes?|les\s+plus\s+cit[ée]es|crossref|openalex)?|"
    r"(?:les\s+)?publications?|[ée]tudes?\s+(?:scientifiques?|acad[ée]miques?|publi[ée]es)|(?:quelles?|des|les)\s+"
    r"[ée]tudes|papers?|scientific\s+(?:articles?|papers?|literature)|research\s+(?:papers?|articles?)|"
    r"litt[ée]rature\s+scientifique|travaux\s+de\s+recherche|studies)\s+(?:sur|about|on|concernant|portant\s+sur|"
    r"traitant\s+de)\s+(?P<q>.{3,120}?)\s*\??$",
    re.I,
)
_PAPERS_NO = re.compile(r"\b(?:presse|blog|journal\s+local|loi|code\s+du\s+travail|article\s+l\.?\s*\d|r[ée]dige|"
                        r"[ée]cri[st]|lis|march[ée]|faisabilit[ée]|comparative|de\s+cas|d'impact\s+(?:du|de)\s+projet|linkedin|facebook|"
                        r"instagram|twitter|r[ée]seaux\s+sociaux|newsletter|site|page|notre|nos|mon|ma|mes)\b", re.I)  # fmt: skip
_RX_DOI = re.compile(r"\b10\.\d{4,9}/[^\s\"<>]+", re.I)
_DOI_ASK = re.compile(r"\b(?:doi|v[ée]rifie|retrouve|r[ée]f[ée]rence|check|verify|cite|citation)\b", re.I)


def papers(text: str, lang: str = "fr") -> Intent | None:
    """« articles récents sur les batteries sodium-ion », « les publications les plus citées sur l'hydrogène vert »,
    « vérifie ce DOI 10.1038/nature12373 »."""
    t = _clean(text)
    if not t or len(t) > 220:
        return None
    d = _RX_DOI.search(t)
    if d and _DOI_ASK.search(t) and not re.search(r"\b(?:r[ée]dige|[ée]cri[st]|mail)\b", t, re.I):
        return Intent("find_papers", {"query": d.group(0).rstrip(".,;:)]")}, keep_web=False)
    m = _PAPERS.search(t)
    if not m or _PAPERS_NO.search(t) or _DELIVERABLE.search(t) or re.search(r"\b(?:comment|how)\b", t, re.I):
        return None
    q = re.sub(r"^(?:l'|le\s+|la\s+|les\s+|the\s+)", "", m.group("q").strip(" ?.!"), flags=re.I)
    q = re.sub(r"\s+(?:stp|svp|please|svp)$", "", q, flags=re.I)
    if len(q) < 3 or re.fullmatch(r"(?i:(?:le\s+|ce\s+)?sujet|[çc]a|cela|ce\s+(?:point|th[èe]me)|la\s+question|it|this)", q):
        return None
    order = ("cited" if re.search(r"plus\s+cit[ée]|most\s+cited|r[ée]f[ée]rence", t, re.I) else
             "recent" if re.search(r"r[ée]cent|derni[èe]r|latest|recent|new", t, re.I) else "relevance")  # fmt: skip
    args = {"query": q, "order": order}
    if re.search(r"\bcrossref\b", t, re.I):
        args["source"] = "crossref"
    return Intent("find_papers", args, keep_web=False)


# ---------------------------------------------------------------- communes and addresses

_RX_NORMALISE = re.compile(r"\b(?:normalis\w*|normaliz\w*|corrige\w*|v[ée]rifie\w*|formate\w*|standardis\w*|valide\w*|"
                           r"check|fix|clean)\s+(?:cette|l'|mon|notre|this|the|une?)?\s*adresse(?:\s+postale)?\s*[:：]?\s*"
                           r"(?P<a>.{6,140})$", re.I)  # fmt: skip
_RX_COMMUNE_FACT = re.compile(r"\b(?:code\s+postal|codes\s+postaux|code\s+insee|cp|postcode|zip\s+code)(?:\s+et\s+(?:la\s+)?"
                              r"population)?\s+(?:de|d'|du|of|pour|for)\s*(?P<x>[\w'À-ÿ -]{2,60}?)\s*\??$", re.I)  # fmt: skip
_RX_POP_TOWN = re.compile(r"^(?:quelle\s+est\s+la\s+)?(?:population|nombre\s+d'habitants)\s+(?:et\s+(?:le\s+)?code\s+postal\s+)?"
                          r"(?:de|d'|du|of)\s*(?P<x>[A-ZÀ-Ý][\w'À-ÿ -]{1,50}?)\s*\??$", re.I)  # fmt: skip
_RX_HOMONYMS = re.compile(r"\b(?:quelles?|combien\s+de|liste\s+des|les)\s+communes?\s+(?:s'appellent|nomm[ée]es|qui\s+"
                          r"s'appellent|portent\s+le\s+nom(?:\s+de)?|appel[ée]es)\s+(?P<x>[\w'À-ÿ -]{2,60}?)\s*\??$|"
                          r"\bcommunes?\s+(?:named|called)\s+(?P<y>[\w' -]{2,60}?)\s*\??$", re.I)  # fmt: skip


# the French départements d'outre-mer are communes of the Geo API too
_DOM = {"FR", "GP", "MQ", "GF", "RE", "YT"}


def _world_city(x: str) -> bool:
    """A city of the clock's world gazetteer outside France (« Canberra », « Ottawa »): not a commune."""
    from birds.harness import clock

    c = clock._ALIAS.get(clock.fold(x))
    return bool(c) and c["cc"] not in _DOM


def commune(text: str, lang: str = "fr") -> Intent | None:
    """« code postal et population de Roubaix », « quelles communes s'appellent Saint-Martin ? », « normalise cette
    adresse : 8 bd du port amiens »."""
    t = _clean(text)
    if not t or len(t) > 200:
        return None
    m = _RX_NORMALISE.search(t)
    # « corrige l'adresse … dans le courrier »: an edit of the user's text, not a lookup
    in_doc = re.search(r"\b(?:dans|sur|de)\s+(?:le|la|ce|cette|mon|ma|notre|l')\s*(?:courrier|lettre|mail|courriel|"
                       r"document|fichier|contrat|devis|facture|texte|signature)\b", t, re.I)  # fmt: skip
    if m and not in_doc and looks_like_address(m.group("a")):
        return Intent("find_commune", {"name": m.group("a").strip(" .?!")}, keep_web=False, mode="address")
    if _DELIVERABLE.search(t):
        return None
    m = _RX_HOMONYMS.search(t)
    if m:
        x = (m.group("x") or m.group("y") or "").strip(" '")
        return Intent("find_commune", {"name": x}, keep_web=False) if len(x) >= 2 else None
    for rx in (_RX_COMMUNE_FACT, _RX_POP_TOWN):
        m = rx.search(t)
        if not m:
            continue
        x = re.sub(r"^(?:la\s+ville\s+de\s+|la\s+commune\s+de\s+)", "", m.group("x").strip(" '"), flags=re.I)
        if re.search(
            r"\b(?:entreprise|soci[ée]t[ée]|client|fournisseur|bureau|agence|si[èe]ge|mon|ma|notre)\b", x, re.I
        ):
            return None
        if countries.find(x) or _FOREIGN_CITY.search(x) or _world_city(x) or cal.fold(x) in FIRST_NAMES:
            return None
        if not (x[:1].isupper() or known_place(x)):
            return None
        if re.search(r"\b(?:depuis|since|sur\s+\d+|évolution|evolution|graphique|courbe)\b", t, re.I):
            return None  # a trend: the statistics chart
        return Intent("find_commune", {"name": x}, keep_web=False)
    return None


# ---------------------------------------------------------------- road routes (route_travel)

# the mode, as said: « en voiture », « à pied », « à vélo », « by car », « on foot », « walking », « cycling »
_RT_MODE = re.compile(
    r"\s*(?:\b(?:en|à|a|par|by|on)\s+(?:(?:la|une|ma|sa|the|a)\s+)?(?P<m1>voiture|auto|automobile|v[ée]lo|"
    r"bicyclette|pied|car|bike|bicycle|foot|train\s+de\s+s[ée]nateur)\b|\b(?P<m2>en\s+marchant|en\s+roulant|"
    r"walking|driving|cycling|biking|piéton|pieton|walk|drive|cycle)\b|(?:(?<=raire\s)|(?<=trajet\s))(?P<m3>v[ée]lo|"
    r"voiture|pi[ée]ton|auto)\b)",
    re.I,
)
# public transport, a flight: not what the IGN road graph computes (the model answers, or the web)
_RT_TRANSIT = re.compile(r"\b(?:train|tgv|ter|ouigo|bus|car\s+(?:macron|blablacar)|blablacar|m[ée]tro|rer|tram\w*|"
                         r"transports?\s+(?:en\s+commun|publics?)|avion|vol|flight|fly|plane|ferry|bateau|subway|"
                         r"public\s+transport|covoiturage|uber|taxi|vtc)\b", re.I)  # fmt: skip
# a duration asked: the travel-time words become the route word the map parser reads (intents.places)
_RT_TIME = re.compile(
    r"^(?:et\s+)?(?:en\s+)?combien\s+de\s+temps\s+(?:il\s+faut\s+|faut-il\s+|met-on\s+|on\s+met\s+|ça\s+prend\s+|"
    r"ca\s+prend\s+|on\s+fait\s+|je\s+fais\s+|fait-on\s+|je\s+mets\s+|pour\s+faire\s+)?(?:pour\s+(?:aller|faire|rejoindre|se\s+rendre)\s+|de\s+(?:trajet|route|marche)\s+|"
    r"(?:pour\s+)?(?:faire\s+)?(?:le\s+trajet\s+)?)?|"
    r"^(?:quel(?:le)?\s+est\s+(?:le|la)\s+)?(?:temps|dur[ée]e)\s+(?:de\s+|du\s+)?(?:trajet|parcours|route|marche)\s+|"
    r"^how\s+long\s+(?:does\s+it\s+take\s+|is\s+(?:the|a)\s+(?:drive|trip|journey|ride|walk)\s+|would\s+it\s+take\s+)?"
    r"(?:(?:me\s+)?to\s+(?:get|go|travel|drive|walk|cycle|bike|ride)\s+)?|"
    r"^(?:what\s+is\s+the\s+|what's\s+the\s+)?(?:travel|driving|journey|walking|cycling)\s+time\s+",
    re.I,
)
_RT_TIME_TAIL = re.compile(r"[\s,]*(?:c'est\s+|ça\s+fait\s+|ca\s+fait\s+)?(?:combien\s+de\s+temps|en\s+combien\s+de\s+temps|"
                           r"how\s+long)\s*\??\s*$", re.I)  # fmt: skip
_RT_ARROW = re.compile(r"^(?:trajet|itin[ée]raire|route|directions?)\s*:?\s+(?P<a>[^→>\n]{2,80}?)\s*(?:→|->|=>|>)\s*"
                       r"(?P<b>[^→>\n]{2,80}?)\s*[?.!]?$", re.I)  # fmt: skip
_RT_ASK = re.compile(r"\b(?:itin[ée]raire|trajet|route|directions?|distances?|combien\s+de\s+(?:km|kilom[èe]tres|temps)|"
                     r"loin|far|how\s+long|how\s+many\s+(?:km|miles)|temps|dur[ée]e|aller|get|venir)\b", re.I)  # fmt: skip
_RT_FOREIGN = re.compile(r"\b(?:oxford|cambridge|manchester|edimbourg|edinburgh|dublin|zurich|b[âa]le|basel|turin|"
                         r"turin|li[èe]ge|anvers|antwerp|bruges|gand|ghent|lausanne|gen[eè]ve|geneva|luxembourg|"
                         r"cologne|francfort|frankfurt|st[ou]ttgart|san\s+sebasti[aá]n|saint-s[ée]bastien)\b", re.I)  # fmt: skip
_RT_MODES = {"piéton": "pedestrian", "pieton": "pedestrian", "voiture": "car", "auto": "car", "automobile": "car",
             "car": "car", "drive": "car", "driving": "car",
             "en roulant": "car", "velo": "bike", "vélo": "bike", "bicyclette": "bike", "bike": "bike", "bicycle": "bike",
             "cycle": "bike", "cycling": "bike", "biking": "bike", "pied": "pedestrian", "foot": "pedestrian",
             "walk": "pedestrian", "walking": "pedestrian", "en marchant": "pedestrian"}  # fmt: skip


def _abroad(x: str) -> bool:
    return bool(countries.find(x) or _FOREIGN_CITY.search(x) or _RT_FOREIGN.search(x) or _world_city(x))


def _split_dash(t: str) -> str:
    """« Paris-Lyon » -> « Paris - Lyon » when both halves are known towns and the whole is not one (Saint-Nazaire)."""
    from birds.harness.intents import known_place

    def rep(m):
        a, b = m.group(1), m.group(2)
        return f"{a} - {b}" if known_place(a) and known_place(b) and not known_place(m.group(0)) else m.group(0)

    return re.sub(r"\b([A-Za-zÀ-ÿ']{3,})-([A-Za-zÀ-ÿ']{3,})\b", rep, t)


def route_mode(text: str) -> str:
    """car | pedestrian | bike as the user's words say it, or ''."""
    m = _RT_MODE.search(text or "")
    if not m:
        return ""
    w = " ".join((m.group("m1") or m.group("m2") or m.group("m3") or "").lower().split())
    return _RT_MODES.get(w, "")


def route(text: str, lang: str = "fr") -> Intent | None:
    """« combien de temps Paris-Lyon en voiture », « trajet à pied de la gare de Lyon au Louvre », « how long to
    cycle from Nantes to Saint-Nazaire », « distance entre Lyon et Grenoble »: two places in France (a start and a
    destination) and, when said, the mode. One end only (« comment aller à la tour Eiffel ») stays the map's; an end
    abroad too (the IGN graph covers France)."""
    from birds.harness.intents import places

    t = _clean(text)
    if not t or len(t) > 200 or not _RT_ASK.search(t) or _DELIVERABLE.search(t) or _RT_TRANSIT.search(t):
        return None
    mode = route_mode(t)
    core, word = t, ""
    lead = _RT_TIME.match(core)
    if lead and lead.end() > 0:
        core = core[lead.end():]
        word = "trajet "
    tail = _RT_TIME_TAIL.search(core)
    if tail:  # « Paris Lyon en voiture, combien de temps ? »
        core = core[: tail.start()]
        word = "trajet "
    core = _RT_MODE.sub(" ", core) if mode else core
    core = " ".join(core.split()).strip(" ,?")
    if word:
        core = ("directions " if re.match(r"(?i:from)\b", core) else word) + core
    core = re.sub(r"\b(?i:trajet|itin[ée]raire)\s+entre\s+(.+?)\s+et\s+", r"trajet de \1 à ", core)
    core = _split_dash(core)
    arrow = _RT_ARROW.match(core)  # « Trajet gare de Lyon → Louvre à pied » (the card's own asks, or typed so)
    if arrow:
        from birds.harness.intents import _clean_name, _not_a_place, _ok, _placey, known_place

        a, b = (_clean_name(arrow.group(k)).strip(" ,.") for k in ("a", "b"))
        if not all(_ok(x) and (_placey(x) or known_place(x)) and not _not_a_place(x) for x in (a, b)):
            return None
    else:
        got = places(core, lang)
        if got is None or got.mode != "route" or not got.args or not got.args.get("near"):
            return None
        a, b = got.args["near"].strip(), got.args["query"].strip()
    if _abroad(a) or _abroad(b) or a.lower() == b.lower():
        return None
    args = {"from": a, "to": b}
    if mode:
        args["mode"] = mode
    return Intent("route_travel", args, keep_web=False, mode="travel")


# ---------------------------------------------------------------- all together


def detect(text: str, attached: bool = False, lang: str = "fr", today: date | None = None) -> list[Intent]:
    """The open-data intent of the user's own words (at most one), prefilled when sure. Next to an attached
    document nothing is looked up automatically: the tool is only offered."""
    from birds.harness.about_intents import about  # Bird's own facts: « qui t'a créé ? », « qui est Arthur Dubrou ? »
    from birds.harness.air_intents import air  # the air and the pollens at a place (Open-Meteo, CAMS)
    from birds.harness.brief_intents import brief  # the morning brief: « fais-moi mon brief du matin »
    from birds.harness.connector_intents import connectors  # the person's MCP connectors: add, remove, list
    from birds.harness.demarches_intents import demarche  # an administrative procedure (Service-Public fiche)
    from birds.harness.diagram_intents import (
        diagram,  # Bird's diagrams: before the drawings (« dessine un organigramme »)
    )
    from birds.harness.dpe_intents import dpe  # energy labels (DPE) of a commune or postcode (ADEME, aggregates)
    from birds.harness.draw_intents import draw  # Bird's drawings: after the grapher (« dessine la courbe de x² »)
    from birds.harness.energy_intents import energy  # the electricity mix now and the greener slot (RTE éCO2mix)
    from birds.harness.finance_intents import quote  # markets (get_quote): before statistics and entity cards
    from birds.harness.fuel_intents import fuel  # the cheapest stations for a fuel near a French place
    from birds.harness.groundwater_intents import groundwater
    from birds.harness.identifier_intents import identifier  # an IBAN, a VAT number, a SIREN to verify
    from birds.harness.medicine_intents import medicine  # a named medicine's official record (public database)
    from birds.harness.plot_intents import plot  # the scientific grapher: a formula to draw comes first
    from birds.harness.qr_intents import (
        qr,  # a QR code to make: before the identifier check (« QR code de paiement, IBAN … »)
    )
    from birds.harness.recipe_intents import recipe  # a recipe to cook (the page's schema.org/Recipe as a card)
    from birds.harness.risks_intents import risks  # known risks at a French address or commune (Géorisques)
    from birds.harness.school_intents import school  # the schools of a French commune (the Ministry's directory)
    from birds.harness.station_intents import station
    from birds.harness.water_intents import water  # tap water: before the commune card (« eau potable à Lille »)

    for fn in (lambda: about(text, lang), lambda: brief(text, lang), lambda: connectors(text, lang), lambda: qr(text, lang), lambda: diagram(text, lang), lambda: plot(text, lang), lambda: draw(text, lang), lambda: identifier(text, lang), lambda: water(text, lang),
               lambda: groundwater(text, lang), lambda: station(text, lang), lambda: energy(text, lang),
               lambda: air(text, lang), lambda: risks(text, lang),
               lambda: dpe(text, lang), lambda: medicine(text, lang),
               lambda: fuel(text, lang), lambda: school(text, lang),
               lambda: demarche(text, lang),
               lambda: recipe(text, lang),
               lambda: papers(text, lang), lambda: tenders(text, lang),
               lambda: school_holidays(text, lang, today), lambda: calendar(text, lang, today),
               lambda: route(text, lang), lambda: commune(text, lang), lambda: quote(text, lang), lambda: statistics(text, lang, today),
               lambda: entity(text, lang)):  # fmt: skip
        got = fn()
        if got is not None:
            if attached and got.args:
                return [Intent(got.tool, None)]
            return [got]
    return []


def merge(found: list[Intent], text: str, attached: bool = False, lang: str = "fr") -> list[Intent]:
    """The agent's intents with the open-data one: an address to normalise wins over the map; otherwise a prefill
    already made by intents.detect (company, rate, weather, places) keeps priority."""
    mine = detect(text, attached, lang)
    if not mine:
        return found
    # « bank holidays in the UK »: holiday words are unambiguous, the map's « bank » is not
    # « historique EUR/USD sur 1 an »: a rate's history is the market chart, not the day's conversion
    # « combien de temps Paris-Lyon en voiture »: a computed route, not the map's straight line
    # « vérifie le SIRET 383 474 814 00027 »: the key is checked first, the company card is one click away
    # « brief du matin à Lyon »: the day's brief holds the weather, never the weather card alone
    if mine[0].args and (mine[0].mode in ("address", "history", "travel", "verify", "brief")
                         # « qualité de l'air à Lyon demain », « risque d'inondation à Nice »: their own cards,
                         # never the weather's or the map's
                         or mine[0].tool in ("work_calendar", "about_bird", "air_quality", "natural_risks",
                                             "energy_label", "find_medicine",
                                             # « station la moins chère près de Nantes pour du SP95 », « écoles
                                             # maternelles à Annecy »: prices and the directory, never the map alone
                                             "fuel_prices", "find_school", "groundwater_level", "station_traffic",
                                             # « organigramme de l'équipe de Lyon », « QR code vers bird.fr »: the
                                             # diagram and the QR code are what is asked, never a map or a company
                                             "make_diagram", "make_qr",
                                             # « ajoute le connecteur Notion »: the connector card, never Notion's
                                             # encyclopedia card
                                             "connect_mcp")
                         or not any(i.args for i in found)):  # fmt: skip
        return mine + [i for i in found if not i.args][:1]
    return found + [Intent(mine[0].tool, None)]
