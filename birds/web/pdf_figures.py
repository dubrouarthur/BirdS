"""Compare the figures of a passage and of its translation by what they mean.

12h = 12:00 = 12 p.m. = noon, 16h = 4 p.m. (never 4 a.m.), 1 350 = 1,350,
11 juin 2021 = 11.06.2021 = June 11, 2021 = 2021年6月11日, 3 = three.

A translation may move a time of day before or after a count, because word order differs
between languages. It may not change, add, lose or swap two figures of the same kind.
"""

from __future__ import annotations

import re
import unicodedata

_MONTHS = {}
for _number, _names in enumerate((
    "janvier january jan januar enero gennaio janeiro januari", "février fevrier february feb februar febrero febbraio fevereiro februari",
    "mars march mar märz marz marzo março maart", "avril april apr abril aprile", "mai may mayo maggio maio mei",
    "juin june jun juni junio giugno junho", "juillet july jul juli julio luglio julho",
    "août aout august aug agosto augustus", "septembre september sept sep septiembre settembre setembro",
    "octobre october oct oktober octubre ottobre outubro", "novembre november nov noviembre",
    "décembre decembre december dec dezember diciembre dicembre dezembro",
), 1):
    _MONTHS.update(dict.fromkeys(_names.split(), _number))
_NUMBER_WORDS = {}
for _number, _names in enumerate((
    "deux two zwei dos due dois duas twee", "trois three drei tres tre três drie", "quatre four vier cuatro quattro quatro",
    "cinq five fünf cinco cinque vijf", "six sechs seis sei zes", "sept seven sieben siete sette sete zeven",
    "huit eight acht ocho otto oito", "neuf nine neun nueve nove negen", "dix ten zehn diez dieci dez tien",
    "onze eleven elf once undici", "douze twelve zwölf doce dodici doze twaalf",
), 2):
    _NUMBER_WORDS.update(dict.fromkeys(_names.split(), str(_number)))

_WORD = r"(?<![^\W\d_])(?:{})(?![^\W\d_])"
_M = "(?P<month>" + "|".join(sorted(map(re.escape, _MONTHS), key=len, reverse=True)) + r")\.?"
_NOT_LETTER = r"(?<![^\W\d_])"
_DAY_MONTH = re.compile(
    r"(?<![\d.,:/-])(?P<day>\d{1,2})(?:er|re|e|st|nd|rd|th|º|°|\.)?\s+(?:de\s+|of\s+)?" + _NOT_LETTER + _M
    + r"(?![^\W\d_])(?:,?\s+(?:de\s+|del\s+)?(?P<year>\d{4})(?!\d))?", re.I)
_MONTH_DAY = re.compile(
    _NOT_LETTER + _M + r"\s+(?P<day>\d{1,2})(?:st|nd|rd|th)?(?![\d:h]|\.\d)(?:,?\s+(?P<year>\d{4})(?!\d))?", re.I)
_MONTH_YEAR = re.compile(_NOT_LETTER + _M + r"\s+(?:de\s+|del\s+)?(?P<year>\d{4})(?!\d)", re.I)
_CJK_DATE = re.compile(r"(?:(?P<year>\d{4})\s?年\s?)?(?P<month>\d{1,2})\s?月(?:\s?(?P<day>\d{1,2})\s?[日号號])?")
_NUMERIC_DATE = re.compile(r"(?<![\d.,/-])(\d{1,4})([./-])(\d{1,2})\2(\d{1,4})(?![\d/-]|\.\d)")
_AFTERNOON = (r"(?:\s?(?P<late>de l['’]apr[eè]s-midi|du soir|nachmittags|abends|de la tarde|de la noche|"
              r"del pomeriggio|di sera|da tarde|da noite|['’]s middags|['’]s avonds|in the afternoon|"
              r"in the evening|at night)(?![^\W\d_]))?")
_CLOCK = re.compile(
    r"(?<![\dA-Za-zÀ-ÿ.,:/-])(?:"
    r"(?P<h2>[01]?\d|2[0-4])(?:[:.](?P<m2>[0-5]\d))?\s?(?P<half>[aApP])\.?\s?[mM]\b\.?"            # 4 p.m., 10:30 pm
    r"|(?P<h1>[01]?\d|2[0-4])\s?[hH]\s?(?P<m1>[0-5]\d)?(?![A-Za-zÀ-ÿ\d])"                           # 12h, 22h30, 15 h 00
    r"|(?P<h3>[01]?\d|2[0-4])(?:[:.](?P<m3>[0-5]\d))?\s?(?:Uhr|uur|o['’]clock)\b(?:\s(?P<n3>[0-5]\d)\b)?"  # 12 Uhr
    r"|(?P<part>上午|早上|凌晨|清晨|中午|下午|晚上|傍晚)?\s?(?P<h4>[01]?\d|2[0-4])\s?[点點时時]"
    r"(?:(?P<m4>[0-5]?\d)\s?分|(?P<half4>半))?"                                                       # 下午2点, 10点30分
    r"|(?P<h5>[01]?\d|2[0-4]):(?P<m5>[0-5]\d)(?![\d:])"                                             # 12:00
    r")" + _AFTERNOON)
_NOON = re.compile(r"(?<![\w-])(?:(?P<noon>midi|noon|midday|mittags?|mediod[ií]a|mezzogiorno|meio-dia)"
                   r"|(?P<night>minuit|midnight|mitternacht|medianoche|mezzanotte|meia-noite|middernacht))(?![\w-])"
                   r"|(?P<noon2>[中正]午)|(?P<night2>午夜)", re.I)
_THOUSANDS = re.compile(r"(?<![\d.,])\d{1,3}(?:[    .,'’]\d{3})+(?!\d)")
# "9 bis 18 Uhr", "2, 3 and 4 p.m.": the marker of the last hour also qualifies the ones before it.
_SHARED = re.compile(r"(?<![\d.,:/\uFFFC-])(\d{1,2})(?=\s*(?:,|-|–|—|to|and|or|et|ou|à|a|au|bis|und|oder|y|e|o|al|às|en|tot)"
                     r"\s*\uFFFC(\d+)\uFFFC)", re.I)
_MINUS = re.compile(r"(?:(?<![^\s(:=])-|(?<![^\W\d_])(?:minus|moins|menos|meno|min)\s)(?=\d)", re.I)


def _tokens(text):
    """Ordered typed figures: ("N", value, optional), ("C", hour, minute, written), ("D", year, month, day, pair, parts)."""
    text = unicodedata.normalize("NFKC", text).replace("−", "-")
    text = re.sub(r"\d", lambda m: str(unicodedata.digit(m[0])), text)
    found = []

    def keep(token):
        found.append(token)
        return f"\uFFFC{len(found) - 1}\uFFFC"

    def textual(match):
        day, year = match.groupdict().get("day"), match.groupdict().get("year")
        if day is not None and not 1 <= int(day) <= 31:
            return match[0]
        month = match["month"]
        month = int(month) if month.isdecimal() else _MONTHS[month.lower()]
        if not 1 <= month <= 12:
            return match[0]
        # Figures in reading order, for a range such as « du 1er au 30 septembre » / "September 1 to 30".
        parts = sorted((match.start(name), match[name]) for name in ("day", "year") if match.groupdict().get(name))
        return keep(("D", year, month, int(day) if day else None, None, tuple(str(int(p)) for _, p in parts)))

    def numeric(match):
        a, b, c = match[1], match[3], match[4]
        if len(a) == 4 and 1 <= int(b) <= 12 and 1 <= int(c) <= 31:
            return keep(("D", a, int(b), int(c), None, ()))
        if len(a) <= 2 and len(c) in (2, 4) and ((int(a) <= 31 and 1 <= int(b) <= 12) or (1 <= int(a) <= 12 and int(b) <= 31)):
            return keep(("D", c, None, None, (int(a), int(b)), ()))
        return match[0]

    def clock(match):
        g = match.groupdict()
        written = int(next(g[k] for k in ("h1", "h2", "h3", "h4", "h5") if g[k] is not None))
        minute = int(next((g[k] for k in ("m1", "m2", "m3", "n3", "m4", "m5") if g[k] is not None), "0"))
        if g["half4"]:
            minute = 30
        hour = written % 24
        late = g["late"] or g["part"] in ("下午", "晚上", "傍晚")
        if g["half"]:
            hour = written % 12 + (12 if g["half"] in "pP" else 0)
        elif late and hour < 12:
            hour += 12
        return keep(("C", hour, minute, written, g["half"]))

    for pattern in (_CJK_DATE, _DAY_MONTH, _MONTH_DAY, _MONTH_YEAR):
        text = pattern.sub(textual, text)
    text = _NUMERIC_DATE.sub(numeric, text)
    text = _CLOCK.sub(clock, text)
    text = _NOON.sub(lambda m: keep(("C", 12 if m["noon"] or m["noon2"] else 0, 0, None, None)), text)

    def shared(match):
        nxt = found[int(match[2])]
        if nxt[0] != "C" or int(match[1]) > 24:
            return match[0]
        written = int(match[1])
        hour = written % 12 + (12 if nxt[4] in ("p", "P") else 0) if nxt[4] else written % 24
        return keep(("C", hour, 0, written, nxt[4]))

    for _ in range(4):  # right to left, one hour at a time
        text, count = _SHARED.subn(shared, text)
        if not count:
            break
    text = _THOUSANDS.sub(lambda m: re.sub(r"\D", "", m[0]), text)
    text = _MINUS.sub(" -", text)
    ordered = []
    for match in re.finditer(r"\uFFFC(\d+)\uFFFC|(?<![^\s(:=])-\d+|\d+|[^\W\d_]+", text):
        if match[1]:
            ordered.append(found[int(match[1])])
        elif match[0][-1].isdecimal():
            ordered.append(("N", match[0], False))
        elif match[0].lower() in _NUMBER_WORDS:
            ordered.append(("N", _NUMBER_WORDS[match[0].lower()], True))
    return ordered


def _same_date(a, b, swap):
    if (a[1] is None) != (b[1] is None) or (a[1] and int(a[1]) % 100 != int(b[1]) % 100):
        return False
    if a[1] and len(a[1]) == len(b[1]) == 4 and a[1] != b[1]:
        return False
    if a[4] and b[4]:
        return a[4] == b[4]  # two numeric dates keep their order: 03/04 is not 04/03
    if a[4] or b[4]:
        pair, other = (a[4], b) if a[4] else (b[4], a)
        if other[3] is None:
            return False
        return pair == (other[3], other[2]) or (swap and pair == (other[2], other[3]))
    return a[2:4] == b[2:4]


def _same(a, b, swap, across):
    if a[0] == b[0] == "N":
        return a[1] == b[1]
    if a[0] == b[0] == "C":
        return a[1:3] == b[1:3]
    if a[0] == b[0] == "D":
        # A numeric date of the source may follow either convention. One written by the translation
        # follows the day-month order, or the month-day order in English.
        return _same_date(a, b, swap or bool(a[4]))
    if across and {a[0], b[0]} == {"N", "C"}:
        number, time = (a, b) if a[0] == "N" else (b, a)
        # « 12h de vol » / "12 hours of flight": the same number as written, never a converted hour.
        return not number[2] and not time[2] and time[3] is not None and number[1] == str(time[3])
    return False


def _aligned(first, second, swap, across=False):
    """Every figure of each side meets its counterpart, in the same order. A number word may stay unmatched."""
    def optional(token):
        return token[0] == "N" and token[2]

    reach = {(0, 0)}
    for i in range(len(first) + 1):
        for j in range(len(second) + 1):
            if (i, j) not in reach:
                continue
            if i < len(first) and optional(first[i]):
                reach.add((i + 1, j))
            if j < len(second) and optional(second[j]):
                reach.add((i, j + 1))
            if i < len(first) and j < len(second) and _same(first[i], second[j], swap, across):
                reach.add((i + 1, j + 1))
    return (len(first), len(second)) in reach


def _flat(tokens):
    out = []
    for token in tokens:
        if token[0] == "D":
            out.extend(("N", part, False) for part in token[5])
        else:
            out.append(token)
    return out


def same(source, value, language=None):
    """Whether ``value`` carries the figures of ``source``: same quantities, each kind in the same order."""
    first, second = _tokens(source), _tokens(value)
    if first == second:
        return True
    swap = language == "English"

    def kinds(a, b):
        return all(_aligned([t for t in a if t[0] == kind], [t for t in b if t[0] == kind], swap) for kind in "NCD")

    if kinds(first, second) or _aligned(first, second, swap, across=True):
        return True
    # One month, written dates on both sides: « du 1er au 30 septembre » / "September 1 to 30".
    dates = [[t for t in side if t[0] == "D"] for side in (first, second)]
    months = {t[2] for side in dates for t in side}
    if all(dates) and len(months) == 1 and None not in months and len(dates[0]) == len(dates[1]) <= 2:
        return kinds(_flat(first), _flat(second))
    return False
