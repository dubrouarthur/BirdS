"""« Zéro chiffre inventé »: every figure of an answer, found again in what the turn really holds.

Two public functions, deterministic, no model call:

* ``extract(text)``: the figures a reader takes as claims (numbers, percentages, amounts, dates, years, times), in
  French and English formats (« 1 284,37 € » with normal, no-break or thin spaces, « 1,284.37 », « 15,3 % »,
  « 1,2 Md€ », « 4 décembre 2026 », « 12/04/2026 », « 14 h 30 »). Code blocks, links, citation marks, list numbers,
  phone numbers, versions, references (« article 12 », « page 3 ») and small bare counts (« 3 devis ») are left out.
* ``reconcile(text, evidence)``: each figure against the evidence of the turn (tool results, files read, analysed
  tables, calculator cards, the user's own message, earlier messages), with a status:

  - ``found``: written in a piece of evidence (rounding tolerated: 1 284,37 → « 1 284 € », « 1,3 millier »;
    a share 0,153 → « 15,3 % »);
  - ``computed``: a simple value derived from two figures of the evidence (difference, sum, share, change in %,
    a rate applied), recomputed here, with its formula;
  - ``known``: a historical date or year (two years old or more) found nowhere: stable knowledge, shown neutrally;
  - ``unverified``: found nowhere. Never shown as verified.

``Evidence`` carries what the popover shows: the tool, its source and licence, the file and its page. Other modules
(the FEC module, the agent's repair turn) use the same two functions.
"""

from __future__ import annotations

import bisect
import math
import os
import re
import time
from dataclasses import dataclass, field
from datetime import date

# ------------------------------------------------------------------ the launch flag

# « Zéro chiffre inventé » ships behind a flag until the annotated set's precision passes the gate (>= 98 %,
# scripts/figures_eval.py). BIRD_FIGURES=off turns the card, the underlines and the repair turn off.
DEFAULT_ON = True


def enabled() -> bool:
    v = os.environ.get("BIRD_FIGURES", "").strip().lower()
    if v in ("0", "off", "false", "no"):
        return False
    if v in ("1", "on", "true", "yes"):
        return True
    return DEFAULT_ON


# levels of Mode Réflexion where an unmatched figure is sent back to the model once (reflexion.LEVELS)
REPAIR_LEVELS = ("faucon", "chouette", "albatros")


def repair_enabled() -> bool:
    """The repair turn (a figure found nowhere goes back to the model once) has its own flag, off by default: it
    costs a generation and may take a right figure out, so it ships only once measured live (answer length, figures
    removed wrongly). BIRD_FIGURES_REPAIR=on turns it on, for Faucon and above; the card and underlines do not
    depend on it."""
    return enabled() and os.environ.get("BIRD_FIGURES_REPAIR", "").strip().lower() in ("1", "on", "true", "yes")


# bounds that keep the check fast whatever a turn holds (a pasted 120 000-character CSV, a 5 000-line file)
_MAX_DIGITS = 24  # a « number » written with more digits is an identifier or noise
EVIDENCE_CHARS = 40_000  # the text of one piece of evidence read (its head: where tools put what matters)
FIGURES_CAP = 2_000  # figures read from one text
ANSWER_CAP = 300  # figures of one answer checked
OPS_PER_EVIDENCE = 60  # numbers of one result a derived value may be computed from
TIME_BUDGET = 1.5  # seconds: past it, the report stops and says how many figures it left out

# ------------------------------------------------------------------ patterns

_SP = "[    ]"  # normal, no-break, narrow no-break and thin spaces (thousands marks in French)
_MONTHS_FR = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
              "novembre", "décembre")  # fmt: skip
_MONTHS_EN = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
              "november", "december")  # fmt: skip
_MONTH_NUM = {m: i for names in (_MONTHS_FR, _MONTHS_EN) for i, m in enumerate(names, 1)}
_MONTH_NUM.update({"fevrier": 2, "aout": 8, "decembre": 12, "fév": 2, "févr": 2, "janv": 1, "sept": 9, "oct": 10,
                   "nov": 11, "déc": 12, "dec": 12, "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7,
                   "aug": 8, "sep": 9, "avr": 4, "juil": 7})  # fmt: skip
_MONTH = r"(?:janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[ûu]t|septembre|octobre|novembre|d[ée]cembre|" \
         r"january|february|march|april|may|june|july|august|september|october|november|december)"  # fmt: skip

_MONTH_E = r"(?:january|february|march|april|may|june|july|august|september|october|november|december)"
# a date written out: « 4 décembre 2026 », « 1er mars », « December 4, 2026 », « 4 December 2026 », « décembre 2026 »
_DATE_FR = re.compile(rf"\b(?P<d>[0-3]?\d)(?:er|st|nd|rd|th)?{_SP}+(?P<m>{_MONTH})(?:{_SP}+(?P<y>(?:1[0-9]|20)\d\d))?\b",
                      re.I)
_DATE_EN = re.compile(rf"\b(?P<m>{_MONTH_E}){_SP}+(?P<d>[0-3]?\d)(?:st|nd|rd|th)?(?:,?{_SP}+(?P<y>(?:1[0-9]|20)\d\d))?\b",
                      re.I)
_MONTH_YEAR = re.compile(rf"\b(?P<m>{_MONTH}){_SP}+(?P<y>(?:1[0-9]|20)\d\d)\b", re.I)
_DATE_NUM = re.compile(r"(?<![\d/.-])(?P<a>[0-3]?\d)[/.](?P<b>[01]?\d)[/.](?P<y>(?:1[0-9]|20)\d\d|\d\d)(?![\d/]|\.\d)")
_DATE_ISO = re.compile(r"(?<![\d-])(?P<y>(?:1[0-9]|20)\d\d)-(?P<m>[01]\d)-(?P<d>[0-3]\d)(?![\d-])")
_TIME = re.compile(r"(?<![\d,.])(?P<h>[01]?\d|2[0-3])(?:\s?h\s?(?P<mh>[0-5]\d)?|:(?P<mc>[0-5]\d))(?![\d\w])", re.I)

# a number: grouped thousands (space, no-break or thin space; comma in English; dot in French), else plain
_NUMBER = (rf"\d{{1,3}}(?:{_SP}\d{{3}})+(?:[.,]\d+)?(?!\d)|\d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?(?!\d)|"
           r"\d{1,3}(?:\.\d{3})+(?:,\d+)?(?!\d)|\d+(?:[.,]\d+)?")  # fmt: skip
_SCALE = (r"k€|K€|M€|Md€|Mds€|k|K|M|Md|Mds|Mrd|bn|milliers?|millions?|milliards?|thousands?|millions?|billions?|"
          r"trillions?")
_CUR_AFTER = r"€|EUR\b|euros?\b|\$|USD\b|dollars?\b|£|GBP\b|livres?\s+sterling|CHF\b|francs?\s+suisses?|¥|JPY\b|yens?\b"
_PCT_AFTER = r"%|pour\s?cents?\b|percent\b|per\s+cent\b"
_PTS_AFTER = r"points?\b|pts?\b|pb\b|bps?\b"
_UNIT_AFTER = (r"°\s?[CF]\b|km/h|km²|m²|m³|kWh|MWh|GWh|TWh|kW|MW|GW|Wh|W\b|kilom[èe]tres?\b|kilometers?\b|"
               r"m[èe]tres?\b|meters?\b|metres?\b|kilogrammes?\b|kilograms?\b|grammes?\b|grams?\b|pounds?\b|"
               r"lbs?\b|miles?\b|km\b|cm\b|mm\b|m\b|kg\b|g\b|t\b|tonnes?\b|"
               r"l\b|litres?\b|L\b|mL\b|ml\b|h\b|heures?\b|hours?\b|min\b|minutes?\b|s\b|secondes?\b|seconds?\b|"
               r"jours?\b|days?\b|semaines?\b|weeks?\b|mois\b|months?\b|ans?\b|années?\b|years?\b|Go\b|Mo\b|To\b|GB\b|"
               r"MB\b|TB\b|habitants?\b|inhabitants?\b|salariés?\b|employees?\b|gCO2e?\b|kgCO2e?\b|tCO2e?\b")
_FIG = re.compile(
    rf"(?P<cur_before>[€$£]{_SP}?|(?:EUR|USD|GBP|CHF){_SP})?(?P<sign>(?<![\w.,])[-+−–](?=\d))?(?P<num>{_NUMBER})"
    rf"(?:{_SP}?(?P<scale>{_SCALE})(?![\w]))?"
    rf"(?:{_SP}?(?P<pct>{_PCT_AFTER})|{_SP}?(?P<cur>{_CUR_AFTER})|{_SP}(?P<pts>{_PTS_AFTER})|"
    rf"{_SP}?(?P<unit>{_UNIT_AFTER})(?!['’]))?",
)
# words before a number that make it a reference, not a claim (« article 12 », « page 3 », « étape 4 », « n° 5 »)
_REF_BEFORE = re.compile(
    r"(?:\b(?:articles?|art\.|n°|no\.|num[ée]ros?|chapitres?|chapters?|sections?|pages?|p\.|pp\.|[ée]tapes?|steps?|"
    r"options?|versions?|v|al[ie]n[ée]as?|lignes?|lines?|figures?|fig\.|tableaux?|tables?|annexes?|slides?|"
    r"diapos?|diapositives?|questions?|points?|items?|niveaux?|levels?|phases?|lots?|parties?|parts?|tomes?|"
    r"saisons?|seasons?|[ée]pisodes?|titres?|livres?|books?|r[èe]gles?|rules?|cas|case|semaines?\s+n°|"
    r"bureau|salle|room|b[âa]timent|building|porte|gate|vol|flight|ligne|bus|tram|m[ée]tro|rer|"
    r"rue|avenue|boulevard|chemin|place|all[ée]e|impasse|quai|route|street|road)|§|#)\s*$",
    re.I,
)
_PHONE = re.compile(r"(?:\+\d{2,3}[ .]?|\b0)[1-9](?:[ .-]?\d{2}){4}\b")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){3,7}(?:[ ]?[A-Z0-9]{1,3})?\b")
_URL = re.compile(r"https?://\S+|www\.\S+|\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b|\]\([^)]*\)")
_CODE = re.compile(r"```.*?(?:```|$)|`[^`\n]*`|\$\$.*?\$\$|\\\(.*?\\\)|\\\[.*?\\\]", re.S)
_CITE = re.compile(r"\[\d{1,2}(?:\s*[,;–-]\s*\d{1,2})*\]|\^\d+")
_LIST_NUM = re.compile(r"(?m)^[ \t>]*(?:#{1,6}[ \t]+)?\d{1,2}[.)](?=[ \t])")
_VERSIONISH = re.compile(r"(?<![\d.])\d+\.\d+\.\d+")
_TIMES_100 = re.compile(r"[×*x]\s?100(?=\s*\)?\s*=)")  # « … × 100 = 5,66 % »: the constant of a percentage
_APPROX = re.compile(r"(?:\b(?:environ|approximativement|quelque|pr[èe]s\s+de|autour\s+de|de\s+l['’]ordre\s+de|"
                     r"about|around|approximately|roughly|nearly|almost|some)|~|≈)\s*[€$£]?\s*$", re.I)


@dataclass
class Figure:
    """One figure of a text, as written. ``value`` is in the unit written (« 1,2 Md€ » → 1.2, scale 1e9)."""

    raw: str
    start: int
    end: int
    kind: str  # number, percent, amount, points, quantity, date, month, year, time
    value: float | None = None
    scale: float = 1.0
    decimals: int = 0
    unit: str = ""
    iso: str = ""  # dates: « 2026-12-04 », « 2026-12 », years « 2026 », times « 14:30 »
    readings: tuple[float, ...] = ()  # every value the digits can mean (« 1.234 »: 1234 and 1.234)
    approx: bool = False  # « environ 3 300 », « about $3,300 »: rounded to its last significant digit
    ident: bool = False  # « 08412345 »: an identifier written with a leading zero
    labelled: bool = False  # « Taux : 22 », « | 22 | »: a value written after a label or in a table cell
    alt_iso: str = ""  # « 12/04/2026 »: the other reading of a numeric date (day and month swapped)

    @property
    def scaled(self) -> tuple[float, ...]:
        return tuple(v * self.scale for v in self.readings)

    @property
    def digits(self) -> int:
        """Significant digits written (« 1 284,37 » 6, « 15 » 2, « 3 000 » 1): how much a match can mean."""
        s = re.sub(r"\D", "", self.raw.split("e")[0]) if self.value is not None else ""
        s = s.lstrip("0")
        if self.decimals == 0:
            s = s.rstrip("0")
        return len(s)


def _readings(num: str) -> tuple[float, int, tuple[float, ...]] | None:
    """(main value, decimals written, every reading) of the digits of one number, or None when the digits are no
    finite number (« 999…9 » written over hundreds of digits: an identifier or noise, never a claim to check)."""
    s = re.sub(_SP, "", num)
    if len(re.sub(r"\D", "", s)) > _MAX_DIGITS:
        return None
    cands: list[tuple[float, int]] = []
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", s):  # 1,284.37 (English) — or a French decimal « 1,284 »
        dec = s.split(".")[1] if "." in s else ""
        cands.append((float(s.replace(",", "")), len(dec)))
        if "." not in s and s.count(",") == 1:
            cands.append((float(s.replace(",", ".")), len(s.split(",")[1])))
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", s):  # 1.284,37 (French) — or an English decimal « 1.284 »
        dec = s.split(",")[1] if "," in s else ""
        cands.append((float(s.replace(".", "").replace(",", ".")), len(dec)))
        if "," not in s and s.count(".") == 1:
            cands.append((float(s), len(s.split(".")[1])))
    else:
        dec = re.split(r"[.,]", s)[1] if re.search(r"[.,]", s) else ""
        cands.append((float(s.replace(",", ".")), len(dec)))
    if not all(math.isfinite(v) for v, _ in cands):
        return None
    main, decimals = cands[0]
    return main, decimals, tuple(dict.fromkeys(v for v, _ in cands))


_SCALES = {"k": 1e3, "millier": 1e3, "milliers": 1e3, "thousand": 1e3, "thousands": 1e3, "m": 1e6, "million": 1e6,
           "millions": 1e6, "md": 1e9, "mds": 1e9, "mrd": 1e9, "bn": 1e9, "milliard": 1e9, "milliards": 1e9,
           "billion": 1e9, "billions": 1e9, "trillion": 1e12, "trillions": 1e12}  # fmt: skip


def _scale_of(word: str | None) -> float:
    if not word:
        return 1.0
    w = word.lower().rstrip("€")
    return _SCALES.get(w, 1.0)


def _iso(y: int | None, m: int | None, d: int | None) -> str:
    if y is None:
        return f"--{m:02d}-{d:02d}" if m and d else ""
    if m is None:
        return f"{y:04d}"
    if d is None:
        return f"{y:04d}-{m:02d}"
    try:
        return date(y, m, d).isoformat()
    except ValueError:
        return ""


def _year(y: str | None) -> int | None:
    if not y:
        return None
    v = int(y)
    return v + 2000 if v < 100 else v


def _masked(text: str) -> str:
    """``text`` with what is never a figure blanked out (same length, so positions hold): code, formulas, links,
    e-mails, citation marks, phone numbers, IBANs, versions and list numbers."""
    out = list(text)

    def blank(rx: re.Pattern) -> None:
        for m in rx.finditer("".join(out)):
            for i in range(m.start(), m.end()):
                if out[i] != "\n":
                    out[i] = " "

    for rx in (_CODE, _URL, _CITE, _PHONE, _IBAN, _VERSIONISH, _LIST_NUM, _TIMES_100):
        blank(rx)
    return "".join(out)


class _Taken:
    """The spans already read as a figure: a bitmap, so a 160 kB text of numbers stays linear."""

    def __init__(self, n: int) -> None:
        self.bits = bytearray(n + 1)

    def free(self, a: int, b: int) -> bool:
        return not any(self.bits[a:b])

    def take(self, a: int, b: int) -> None:
        self.bits[a:b] = b"\x01" * (b - a)


# what makes « N h » a clock time and not a duration (« à 14 h », « de 9 h à 18 h »; « 3 h de route » is a duration)
_CLOCK_BEFORE = re.compile(r"(?:\b(?:[àa]|vers|d[èe]s|jusqu['’][àa]|avant|apr[èe]s|at|by|until|till|before|after|"
                           r"ouvert|ouvre|ferme|opens?|closes?|rdv|rendez-vous|d[ée]part|arriv[ée]e|horaires?|"
                           r"heure|time)|[-–—])\s*$", re.I)  # fmt: skip
_CLOCK_RANGE_BEFORE = re.compile(r"\b(?:de|du|entre|from|between)\s*$", re.I)
_CLOCK_RANGE_AFTER = re.compile(r"^\s*(?:[àa]|-|–|—|et|to|and)\s*\d{1,2}\s?h", re.I)


def _clock(text: str, a: int, b: int) -> bool:
    before = text[max(0, a - 24) : a]
    if _CLOCK_BEFORE.search(before):
        return True
    return bool(_CLOCK_RANGE_BEFORE.search(before) and _CLOCK_RANGE_AFTER.match(text[b : b + 14]))


def _dates(text: str, lang: str | None, taken: _Taken) -> list[Figure]:
    out: list[Figure] = []

    def add(m: re.Match, kind: str, iso: str, alt: str = "") -> None:
        if not iso or not taken.free(m.start(), m.end()):
            return
        taken.take(m.start(), m.end())
        out.append(Figure(m.group(0), m.start(), m.end(), kind, iso=iso, alt_iso=alt))

    for m in _DATE_ISO.finditer(text):
        add(m, "date", _iso(int(m["y"]), int(m["m"]), int(m["d"])))
    for m in _DATE_NUM.finditer(text):
        a, b, y = int(m["a"]), int(m["b"]), _year(m["y"])
        # « 12/04/2026 »: 12 April in French, December 4 in English; when both read, the other one is kept too
        day, month = (b, a) if lang == "en" and a <= 12 else (a, b)
        if not (1 <= month <= 12 and 1 <= day <= 31):
            day, month = month, day
            if not (1 <= month <= 12 and 1 <= day <= 31):
                continue
        alt = _iso(y, day, month) if day <= 12 and day != month else ""
        add(m, "date", _iso(y, month, day), alt)
    for rx in (_DATE_FR, _DATE_EN):
        for m in rx.finditer(text):
            mon = _MONTH_NUM.get(m["m"].lower())
            d = int(m["d"])
            if not mon or not 1 <= d <= 31:
                continue
            add(m, "date", _iso(_year(m["y"]), mon, d))
    for m in _MONTH_YEAR.finditer(text):
        mon = _MONTH_NUM.get(m["m"].lower())
        if mon:
            add(m, "month", _iso(int(m["y"]), mon, None))
    for m in _TIME.finditer(text):
        h, mm = int(m["h"]), int(m["mh"] or m["mc"] or 0)
        if not (m["mh"] or m["mc"]):
            # « 14 h » / « à 9h »: a clock time only with a clock word before it; « 3 h », « 2h de pause », « environ
            # 4 h de route » are durations, read below as quantities
            if h > 23 or not _clock(text, m.start(), m.end()):
                continue
        add(m, "time", f"{h:02d}:{mm:02d}")
    return out


# what makes a bare four-digit number a year (« en 2024 », « depuis 1998 », « l'exercice 2025 », « (2019) »,
# « de 2020 à 2024 »); without it « 1800 exposants » or « 1650 par mois » stay numbers, checked as such
_YEAR_WORD = re.compile(
    r"\b(?:en|depuis|d[èe]s|ann[ée]es?|an|exercice|saison|mill[ée]sime|cru|cuv[ée]e|rentr[ée]e|promotion|promo|"
    r"[ée]dition|budget|bilan|rapport|recensement|fin|d[ée]but|courant|avant|apr[èe]s|jusqu['’]en|circa|"
    r"in|since|until|till|by|before|after|during|years?|fiscal|fy|class\s+of|census|report|edition|season|"
    r"vintage|early|late|mid|[TQSH][1-4])\s*$",
    re.I,
)  # fmt: skip
_YEAR_START = re.compile(r"(?:^|\n)[ \t>]*(?:[-*•][ \t]+)?(?:\*\*)?$|[(\[]\s*$")
_RANGE_LINK = re.compile(r"^\s*(?:[-–—]|[àa]|au|et|to|and)\s*$", re.I)
_DE_BEFORE = re.compile(r"\b(?:de|du|entre|from|between)\s*$", re.I)
_YEAR_RANGE_AFTER = re.compile(r"^\s*(?:[-–—]|[àa]|au|et|to|and)\s*(?:1[5-9]|20)\d\d\b(?!\s+[^\W\d_]{4,})",
                               re.I)  # fmt: skip


def _is_year(text: str, a: int, b: int, prev_year_end: int) -> bool:
    before, after = text[max(0, a - 24) : a], text[b : b + 24]
    if prev_year_end >= 0 and a - prev_year_end <= 6 and _RANGE_LINK.match(text[prev_year_end:a]):
        return True  # the end of « 2020-2024 », « de 2020 à 2024 »
    if _DE_BEFORE.search(before):
        # « de 2020 à 2024 », « la Révolution de 1789 », never « de 1650 par mois »
        return bool(_YEAR_RANGE_AFTER.match(after) or _HISTORY.search(text[max(0, a - 60) : a]))
    if _YEAR_WORD.search(before):
        return True
    if _YEAR_START.search(text[max(0, a - 12) : a]):
        return not re.match(r"\s*[^\W\d_]", after) or bool(re.match(r"\s*[-–—:,]", after))  # « 2024 : … », « (2019) »
    if re.search(r"\|\s*$", before) and re.match(r"\s*\|", after):
        # a table cell: a year when the row is the header or it is the row's first cell (« | 2024 | 1,2 M€ | »)
        line_start = text.rfind("\n", 0, a) + 1
        line_end = text.find("\n", b)
        nxt = text[line_end + 1 : line_end + 80] if line_end >= 0 else ""
        return text.count("|", line_start, a) <= 1 or bool(re.match(r"\s*\|?\s*:?-{3,}", nxt))
    return False


def extract(text: str, lang: str | None = None, *, lenient: bool = False, cap: int = FIGURES_CAP) -> list[Figure]:
    """The figures of ``text`` in reading order (the first ``cap``). ``lenient`` (evidence): every number is kept,
    the small counts, the references and the list numbers too (the answer's « 3 » may be the result's « 3 »)."""
    src = str(text or "")
    masked = src if lenient else _masked(src)
    taken = _Taken(len(masked))
    found = _dates(masked, lang, taken)
    last_year = -1
    for m in _FIG.finditer(masked):
        if len(found) >= cap:
            break
        a, b = m.start("num"), m.end()
        if not taken.free(a, b):
            continue
        num = m["num"]
        before = masked[max(0, a - 1) : a]
        after = masked[m.end("num") : m.end("num") + 4]
        if not lenient:
            if before.isalpha() or (before == "-" and masked[max(0, a - 2) : a - 1].isalpha()):
                continue  # A4, COVID-19, CO2, L441-10
            if re.match(r"[A-Za-zÀ-ÿ]", after) and not (m["scale"] or m["pct"] or m["cur"] or m["unit"] or m["pts"]):
                continue  # 4B, 5G, mp3, 3e, 21st
            if re.match(r"\s?/\s?\d", masked[m.end("num") : m.end("num") + 3]) or before == "/":
                continue  # 24/7, 3/4, 12/12
            if _REF_BEFORE.search(masked[max(0, a - 22) : a]):
                continue  # article 12, page 3, étape 4
        parsed = _readings(num)
        if parsed is None:
            continue
        main, decimals, readings = parsed
        scale = _scale_of(m["scale"])
        unit = (m["pct"] and "%") or (m["pts"] and "pts") or (m["cur"] or (m["cur_before"] or "").strip()) or \
            (m["unit"] or "")  # fmt: skip
        if m["scale"] and m["scale"].endswith("€"):
            unit = "€"
        if m["cur_before"] and m["unit"] == "m":  # « £12.5m », « $3m »: millions, not metres
            scale, unit = 1e6, (m["cur_before"] or "").strip()
        kind = ("percent" if m["pct"] else "points" if m["pts"] else "amount" if (m["cur"] or m["cur_before"] or
                (m["scale"] or "").endswith("€")) else "quantity" if m["unit"] else "number")  # fmt: skip
        approx = bool(_APPROX.search(masked[max(0, a - 24) : a]))
        ident = bool(re.fullmatch(r"0\d{3,}", num))  # 08412345: an identifier, never an operand
        labelled = bool(re.search(r"[:=|]\s*$", masked[max(0, a - 4) : a]))
        raw_end = m.end()
        start = m.start("cur_before") if m["cur_before"] else (m.start("sign") if m["sign"] else a)
        raw = src[start:raw_end].rstrip()
        sign = -1.0 if m["sign"] and m["sign"] in "-−–" else 1.0
        if not lenient and kind == "number" and not m["scale"]:
            whole = float(main).is_integer() and decimals == 0
            if whole and re.fullmatch(r"(?:1[5-9]|20)\d\d", num) and not m["sign"] and \
                    _is_year(masked, a, m.end("num"), last_year):  # fmt: skip
                found.append(Figure(raw, start, raw_end, "year", value=main, iso=num, readings=(main,)))
                taken.take(start, raw_end)
                last_year = m.end("num")
                continue
            if whole and main < 13 and not m["sign"]:
                continue  # « 3 devis », « 2 options »: counts, not claims (« -1 », « +4 » are values)
        if not lenient and kind == "quantity" and decimals == 0 and main < 13 and re.match(
                r"(?:jours?|days?|semaines?|weeks?|mois|months?|ans?|ann[ée]es?|years?|h|heures?|hours?|min|"
                r"minutes?)\b", unit, re.I):  # fmt: skip
            continue  # « 3 jours », « 2 ans », « 5 minutes »: durations too small to mean anything checked
        found.append(Figure(raw, start, raw_end, kind, value=sign * main, scale=scale, decimals=decimals, unit=unit,
                            readings=tuple(sign * r for r in readings), approx=approx, ident=ident,
                            labelled=labelled))  # fmt: skip
        taken.take(start, raw_end)
    found.sort(key=lambda f: f.start)
    return found[:cap]


# ------------------------------------------------------------------ evidence


@dataclass
class Evidence:
    """A piece of what the turn holds, and how the popover names it.

    ``origin``: tool (a tool's result), file (a file read, ``page`` known per figure), table (an analysed table),
    calc (Bird's calculator), request (the user's message of this turn), conversation (an earlier message)."""

    text: str
    origin: str = "tool"
    label: str = ""  # « BCE — taux de référence », « facture.pdf », « Votre message »
    tool: str = ""
    source: dict | None = None  # {"label", "url"}
    license: dict | None = None  # {"label", "url"}
    url: str = ""
    n: int | None = None  # the source's number in the answer's panel, when it has one
    _figs: list[Figure] | None = field(default=None, repr=False)

    def figures(self) -> list[Figure]:
        """The figures of the evidence's head (EVIDENCE_CHARS, FIGURES_CAP): what a tool puts first is what counts."""
        if self._figs is None:
            self._figs = extract(self.text[:EVIDENCE_CHARS], lenient=True)
        return self._figs


_PAGE = re.compile(r"\[page (\d+)")


def page_at(text: str, pos: int) -> int | None:
    """The page of a file's text a position is on (« [page 3] » markers of read_file), or None."""
    last = None
    for m in _PAGE.finditer(text or ""):
        if m.start() > pos:
            break
        last = int(m.group(1))
    return last


def line_at(text: str, start: int, end: int, width: int = 90) -> str:
    """The words around a position of ``text``, on its own line: what the popover quotes."""
    flat = re.sub(r"[   ]", " ", text or "")
    a = max(flat.rfind("\n", 0, start) + 1, start - width)
    nl = flat.find("\n", end)
    b = min(nl if nl >= 0 else len(flat), end + width)
    out = " ".join(flat[a:b].split())
    return ("… " if a > 0 and flat[a - 1] != "\n" else "") + out + (" …" if b < len(flat) and flat[b] != "\n" else "")


# ------------------------------------------------------------------ matching


def _tolerance(a: Figure) -> float:
    """Half a unit of the last digit written; « environ 3 300 » is rounded to its last significant digit."""
    tol = 0.5 * 10 ** (-a.decimals)
    if a.approx and a.decimals == 0 and a.value is not None and a.digits >= 2:
        whole = str(int(abs(a.value)))
        tol = 0.5 * 10 ** (len(whole) - len(whole.rstrip("0")))
    return tol


_CURRENCY = {"€": "EUR", "eur": "EUR", "euro": "EUR", "euros": "EUR", "$": "USD", "usd": "USD", "dollar": "USD",
             "dollars": "USD", "£": "GBP", "gbp": "GBP", "livre": "GBP", "livres": "GBP", "chf": "CHF",
             "francs": "CHF", "franc": "CHF", "¥": "JPY", "jpy": "JPY", "yen": "JPY", "yens": "JPY"}  # fmt: skip
_UNITS = {"h": "h", "heure": "h", "heures": "h", "hour": "h", "hours": "h", "min": "min", "minute": "min",
          "minutes": "min", "s": "s", "seconde": "s", "secondes": "s", "second": "s", "seconds": "s", "jour": "d",
          "jours": "d", "day": "d", "days": "d", "semaine": "w", "semaines": "w", "week": "w", "weeks": "w",
          "mois": "mo", "month": "mo", "months": "mo", "an": "y", "ans": "y", "année": "y", "années": "y", "year": "y",
          "years": "y", "tonne": "t", "tonnes": "t", "litre": "l", "litres": "l", "habitant": "hab", "habitants": "hab",
          "inhabitant": "hab", "inhabitants": "hab", "salarié": "emp", "salariés": "emp", "employee": "emp",
          "employees": "emp", "mètre": "m", "mètres": "m", "metre": "m", "metres": "m", "meter": "m", "meters": "m",
          "kilomètre": "km", "kilomètres": "km", "kilometre": "km", "kilometres": "km", "kilometer": "km",
          "kilometers": "km", "kilogramme": "kg", "kilogrammes": "kg", "kilogram": "kg", "kilograms": "kg",
          "gramme": "g", "grammes": "g", "gram": "g", "grams": "g", "pound": "lb", "pounds": "lb", "lbs": "lb",
          "mile": "mi", "miles": "mi"}  # fmt: skip
# intensive units: two of them never add up to a meaningful figure (12 °C is not 1 °C + 11 °C)
_NO_SUM = {"q:°c", "q:°f", "q:km/h", "q:gco2", "q:gco2e", "q:kgco2", "q:kgco2e", "%", "pts"}


def _family(f: Figure) -> str:
    if f.kind == "percent":
        return "%"
    if f.kind == "points":
        return "pts"
    if f.kind == "amount":
        u = f.unit.lower().split()[0] if f.unit else ""
        return "cur:" + _CURRENCY.get(u, u)
    if f.kind == "quantity":
        u = re.sub(r"\s+", "", f.unit.lower())
        return "q:" + _UNITS.get(u, u)
    return ""


def _compatible(a: Figure, e: Figure) -> bool:
    """A figure written with a unit only matches a number of the evidence without one, or with the same one."""
    fa, fe = _family(a), _family(e)
    return not fa or not fe or fa == fe or {fa, fe} == {"%", "pts"}


def _direct(a: Figure, e: Figure) -> str:
    """« exact », « rounded » (the evidence's number rounded as the answer writes it) or "" (no match)."""
    if e.value is None or a.value is None or not _compatible(a, e):
        return ""
    if _family(a) and not _family(e) and not (e.labelled or e.decimals > 0 or abs(e.value * e.scale) >= 100):
        return ""  # « 13,0 % » or « 13 € » is not the « 13 » of « Ligne 13 »: a bare small number names, it is no value
    weak = a.digits <= 2  # « 2 % », « 15 »: a short figure needs more than a chance number to match
    for av in a.readings:
        tol = _tolerance(a) if av == a.value else 0.5 * 10 ** (-a.decimals)
        for ev in e.readings:
            # the same scale, or the evidence's number brought to the answer's scale (1 234 567 → « 1,2 million »)
            for target in {ev, ev * e.scale / a.scale}:
                exact = abs(av - target) <= 1e-9 * max(1.0, abs(target))
                near = abs(av - target) <= tol + 1e-9 * max(1.0, abs(target))
                if not (exact or (near and (not weak or a.decimals < e.decimals or a.scale != e.scale or a.approx))):
                    continue
                if not exact and a.digits <= 1 and a.scale == e.scale and not a.approx:
                    continue  # « 2 % » is not 2,1 % rounded: one digit says too little to be a rounding
                if weak and _family(a) and _family(a) != _family(e) and not (
                        e.kind == "number" and _labelled(e)):  # fmt: skip
                    continue  # « 2 % » is not the « 2 » of a list number
                return "exact" if exact else "rounded"
            if a.kind == "percent" and e.kind == "number" and 0 < abs(ev) <= 1.5 and e.decimals >= 2:
                if abs(av - ev * 100) <= tol + 1e-9:
                    return "rounded"  # a share written 0,153 in a result → « 15,3 % »
    return ""


# words that say nothing of what a figure is about: units, periods and grammar (« 3 200 € par mois » and « 3 200 €
# par mois » share « mois », not a subject)
_STOP = frozenset("avec pour dans plus sont cette votre vous nous elle elles leur leurs mais donc ainsi soit "
                  "environ entre depuis apres avant sous chez tout tous toute toutes comme aussi from with that this "
                  "about around which their there have will your than into over were been more less "
                  "euro euros dollar dollars livres mois jour jours heure heures minute minutes semaine semaines "
                  "annee annees month months year years days hours week weeks soit sera seront etait serait "
                  "fait font faire cela ceci celui celle would could should being millier milliers million "
                  "millions milliard milliards thousand thousands billion billions".split())  # fmt: skip


def _fold(s: str) -> str:
    import unicodedata

    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def _words(s: str) -> set[str]:
    """The content words of a sentence, folded and cut to five letters (« péages » and « péage » meet; « pass »
    and « passed » too, compared as prefixes), and its acronyms (« TTC », « HT », « TVA »)."""
    return {w[:5] for w in re.findall(r"[a-z]{4,}", _fold(s)) if w not in _STOP} | {
        "#" + w.lower() for w in re.findall(r"\b[A-Z]{2,5}\b", s)}


def _overlap(mine: set[str], theirs: set[str]) -> bool:
    return any(x == y or (x[0] != "#" and y[0] != "#" and (x.startswith(y) or y.startswith(x)))
               for x in mine for y in theirs)  # fmt: skip


def _same_subject(answer: str, a: Figure, ev: Evidence, e: Figure) -> bool:
    """The sentence of the answer and the line of the evidence share a content word: a short rounded figure
    (« environ 33 € ») is taken for the result's 33,40 € only when both speak of the same thing (« péages »). A short
    message of the person counts as one line (« Charges 2024 / 2025 … Total | 58 650 | 62 580 »)."""
    theirs = _words(_line_of(ev.text, e.start))
    if ev.origin in ("request", "conversation") and len(ev.text) <= 600:
        theirs |= _words(ev.text)
    return _overlap(_words(_line_of(answer, a.start)), theirs)


def _labelled(e: Figure) -> bool:
    """A bare number of the evidence that stands as a value (« taux : 22 », a table cell), not a list number."""
    return e.digits >= 3 or e.decimals > 0 or e.labelled


def _flat_raw(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(_SP, " ", s)).strip().lower()


def _date_match(a: Figure, e: Figure) -> bool:
    if not a.iso or not e.iso:
        return False
    if a.kind == e.kind and a.iso == e.iso:
        return True
    if a.kind == "date" and e.kind == "date":
        if _flat_raw(a.raw) == _flat_raw(e.raw):
            return True  # « 12/04/2026 » written the same in an English answer and a result read day first
        return (a.iso.startswith("--") and e.iso.endswith(a.iso[1:])) or (
            e.iso.startswith("--") and a.iso.endswith(e.iso[1:]))  # fmt: skip
    if a.kind == "month" and e.kind == "date":
        return e.iso.startswith(a.iso)
    if a.kind == "year" and e.kind in ("date", "month", "year"):
        return e.iso.startswith(a.iso)
    return False


def _fmt(v: float, lang: str = "fr") -> str:
    if abs(v - round(v)) < 1e-9:
        s = f"{round(v):,}"
    else:
        s = f"{v:,.2f}".rstrip("0").rstrip(".")
    if lang == "en":
        return s
    return s.replace(",", " ").replace(".", ",")


_DATEISH = ("date", "month", "year", "time")


class _Index:
    """The figures of the evidence, by value and by date: an answer figure is compared with the few numbers it may
    match, never with every number of a 5 000-line file."""

    def __init__(self, evidence: list[Evidence], order: list[int]) -> None:
        nums: list[tuple[float, int, int]] = []
        self.dates: dict[str, list[tuple[int, int]]] = {}
        for r, i in enumerate(order):
            for j, e in enumerate(evidence[i].figures()):
                if e.kind in _DATEISH:
                    keys = []
                    if e.iso[:4].isdigit():
                        keys.append("y:" + e.iso[:4])
                    if e.kind == "date":
                        keys += ["md:" + e.iso[-5:], "raw:" + _flat_raw(e.raw)]
                    if e.kind == "time":
                        keys.append("t:" + e.iso)
                    for k in keys:
                        self.dates.setdefault(k, []).append((r, j))
                    continue
                if e.value is None:
                    continue
                for ev in e.readings:
                    keys = {abs(ev), abs(ev * e.scale)}
                    if e.kind == "number" and 0 < abs(ev) <= 1.5 and e.decimals >= 2:
                        keys.add(abs(ev) * 100)
                    for k in keys:
                        nums.append((k, r, j))
        nums.sort()
        self.keys = [k for k, _, _ in nums]
        self.nums = nums

    def near(self, f: Figure) -> list[tuple[int, int]]:
        out: set[tuple[int, int]] = set()
        if f.kind in _DATEISH:
            keys = []
            if f.kind == "time":
                keys.append("t:" + f.iso)
            elif f.kind == "date":
                keys += ["md:" + f.iso[-5:], "raw:" + _flat_raw(f.raw)]
                if f.iso[:4].isdigit():
                    keys.append("y:" + f.iso[:4])
            elif f.iso[:4].isdigit():
                keys.append("y:" + f.iso[:4])
            for k in keys:
                out.update(self.dates.get(k, ()))
            if f.kind == "year" and f.value is not None:
                out.update(self._around(f.value, 0.0))
            return sorted(out)
        if f.value is None:
            return []
        tol = max(_tolerance(f), 0.5 * 10 ** (-f.decimals))
        for av in f.readings:
            out.update(self._around(abs(av), tol))
            if f.scale != 1:
                out.update(self._around(abs(av * f.scale), tol * f.scale))
        return sorted(out)

    def _around(self, x: float, tol: float) -> list[tuple[int, int]]:
        eps = tol + 1e-9 * max(1.0, x)
        a, b = bisect.bisect_left(self.keys, x - eps), bisect.bisect_right(self.keys, x + eps)
        return [(r, j) for _, r, j in self.nums[a : min(b, a + 400)]]


@dataclass
class _Op:
    """A number of the evidence a derived value may come from."""

    fig: Figure
    ev: int  # evidence index
    value: float  # scaled
    family: str
    total: bool  # the largest of its evidence, or on a line that names a total
    cut: bool  # on a line that names a discount or a fall (a rate applied downwards)
    rate: bool  # a percentage on a line that names a rate (TVA, taux, remise, commission)
    sentence: int  # the sentence or line it is written in
    line: int  # its line
    column: int = -1  # its column in a table written « a | b | c » (-1: not in a table)
    words: frozenset = frozenset()  # the content words of its line (and of its column's header)
    own: frozenset = frozenset()  # the content words of its own segment (« production nucléaire : 45 120 MW »)


_TOTAL_LINE = re.compile(r"\b(?:sous[- ]?total|total|totaux|ensemble|cumul|sum|subtotal|grand\s+total|"
                         r"montant\s+total|capital|chiffre\s+d['’]affaires|ca\b|turnover|revenue|consommation)\b",
                         re.I)  # fmt: skip
_RATE_LINE = re.compile(r"\b(?:tva|vat|taxes?|tax|ttc|ht|taux|rate|remise|r[ée]duction|rabais|discount|marge|margin|"
                        r"commission|frais|fees?|int[ée]r[êe]ts?|interest|cotisations?|majorations?|p[ée]nalit[ée]s?|"
                        r"pourboire|tip|acompte|deposit)\b", re.I)  # fmt: skip
_SENTENCE_END = re.compile(r"\n|[.!?](?=\s)")
_CUT_LINE = re.compile(r"\b(?:remise|r[ée]duction|rabais|ristourne|baisse|soldes?|discount|off|reduction|"
                       r"decrease|cut)\b", re.I)  # fmt: skip


def _operand(f: Figure) -> bool:
    """A number worth computing from: a unit, three significant digits or decimals; never an identifier, a date or
    a small bare count (« 5 », « (60) », « 12 rue »)."""
    if f.value is None or f.ident or f.kind in _DATEISH:
        return False
    if f.kind == "number" and re.fullmatch(r"(?:1[5-9]|20)\d\d", f.raw):
        return False  # « 2022 » written bare, without a thousands space: a year far more often than a value
    return bool(_family(f)) or abs(f.value * f.scale) >= 100 or f.decimals > 0


def _line_of(text: str, pos: int) -> str:
    lo = max(0, pos - 400)
    a = max(text.rfind("\n", lo, pos), text.rfind(";", lo, pos), text.rfind(". ", lo, pos), lo - 1) + 1
    ends = [i for i in (text.find("\n", pos, pos + 400), text.find(";", pos, pos + 400)) if i >= 0]
    return text[a : min(ends) if ends else min(len(text), pos + 400)]


def _full_line(text: str, pos: int) -> tuple[int, int]:
    a = text.rfind("\n", max(0, pos - 600), pos) + 1 or max(0, pos - 600)
    b = text.find("\n", pos, pos + 600)
    return a, (b if b >= 0 else min(len(text), pos + 600))


def _ops(evidence: list[Evidence], per_ev: int = OPS_PER_EVIDENCE) -> list[_Op]:
    """The operands of each result, at most ``per_ev`` per result: a long page never crowds out a short card."""
    out: list[_Op] = []
    for i, ev in enumerate(evidence):
        text = ev.text[:EVIDENCE_CHARS]
        figs = [f for f in ev.figures() if _operand(f)]
        if not figs:
            continue
        ends = [m.start() for m in _SENTENCE_END.finditer(text)]
        lines = [m.start() for m in re.finditer("\n", text)]
        top = max(abs(f.value * f.scale) for f in figs)
        seen = set()
        n = 0
        for f in figs:
            v = f.value * f.scale
            key = (round(v, 6), _family(f))
            if v == 0 or key in seen:
                continue
            seen.add(key)
            a, b = _full_line(text, f.start)
            line = text[a:b]
            col = text.count("|", a, f.start) if "|" in line else -1
            seg = _line_of(text, f.start)
            # In a long inline list « Ventes : … ; … ; … », the heading names every amount.
            # Only the local field can tie an operand to a particular calculation.
            words = _words(seg if col < 0 and line.count(";") >= 5 else line)
            if col >= 0:
                words |= _words(_header_cell(text, a, col))
            own = _words(seg) | (_words(_header_cell(text, a, col)) if col >= 0 else set())
            out.append(_Op(f, i, v, _family(f), abs(v) == top or bool(_TOTAL_LINE.search(seg)),
                           bool(_CUT_LINE.search(seg)), bool(_RATE_LINE.search(seg)),
                           bisect.bisect_left(ends, f.start), bisect.bisect_left(lines, f.start), col,
                           frozenset(words), frozenset(own)))  # fmt: skip
            n += 1
            if n >= per_ev:
                break
        mine = out[len(out) - n :]
        # only the words that tell the operands apart tie them (« nucléaire », « énergie »); a word on most lines or
        # segments (« Facture 12 : … », « Article 3 : … ») names them all, so it names none
        for attr in ("words", "own"):
            groups = {(o.line if attr == "words" else o.fig.start): getattr(o, attr) for o in mine}
            if len(groups) < 6:
                continue
            df: dict[str, int] = {}
            for ws in groups.values():
                for w in ws:
                    df[w] = df.get(w, 0) + 1
            common = {w for w, k in df.items() if k > max(2, len(groups) // 4)}
            for o in mine:
                setattr(o, attr, getattr(o, attr) - common)
    return out


def _header_cell(text: str, line_start: int, col: int) -> str:
    """The header of a column of a table « a | b | c »: the cell at ``col`` of the table's first line."""
    a = line_start
    for _ in range(200):
        prev = text.rfind("\n", 0, max(0, a - 1)) + 1
        if a == 0 or "|" not in text[prev : a - 1]:
            break
        a = prev
    head = text[a : (text.find("\n", a) if text.find("\n", a) >= 0 else len(text))]
    cells = head.split("|")
    return cells[col] if 0 <= col < len(cells) else ""


def _close(x: _Op, y: _Op, span: int = 40) -> bool:
    """Written in one sentence, or a few characters apart: what a rate needs to apply to an amount."""
    return x.ev == y.ev and (x.sentence == y.sentence or abs(x.fig.start - y.fig.start) <= span)


def _near(x: _Op, y: _Op, span: int = 40) -> bool:
    """Two numbers of the same result written together: one sentence or one line (a row, « 7,4 % après 7,3 % »), one
    column of a table, or a few characters apart (« DSO : 47 jours / DPO : 58 jours »)."""
    return x.ev == y.ev and (x.sentence == y.sentence or x.line == y.line or (x.column >= 0 and x.column == y.column)
                             or abs(x.fig.start - y.fig.start) <= span)  # fmt: skip


@dataclass
class _Cand:
    """A value Bird can recompute from numbers of one result (a difference, a sum, a share, a change, a rate applied,
    a total), with its formula."""

    value: float  # signed, scaled
    kind: str  # pair, share, change, pts, rate, total
    family: str  # the unit family of its operands
    ops: tuple
    near: bool
    spec: tuple  # what _render writes as its formula


# A derived value is taken as « calculé » only when chance can hardly explain it. ``chance`` is the expected number
# of candidate values of the result that land within the answer's rounding by luck (scripts/figures_eval.py measures
# the false greens it lets through on the adversarial set). The more the answer ties the value to its operands, the
# more chance it may leave:
#   CHANCE_ALONE   nothing ties them: the value alone (two or three numbers in a card)
#   CHANCE_TIED    the answer's sentence shares a content word with the operands' lines
#   CHANCE_EACH    it names each operand's own subject (« le nucléaire couvre 72 % de la consommation »)
#   CHANCE_QUOTED  it quotes an operand itself, found in the results, and the other one is written next to it
#                  (« 7,4 %, en hausse de 0,1 point »)
# The words that tie are the ones that tell the result's numbers apart: a word on most of its lines ties nothing.
# Past them, never: 40 rows of a table add up to anything.
CHANCE_ALONE = 0.003
CHANCE_TIED = 0.06
CHANCE_EACH = 0.35
CHANCE_QUOTED = 1.5
MAX_CANDS = 30_000


def _render(spec: tuple, lang: str) -> str:
    """The formula of a candidate, written only for the one shown (a pool holds thousands)."""
    f = lambda v: _fmt(v, lang)  # noqa: E731
    kind, *a = spec
    if kind == "diff":
        return f"{f(a[0])} − {f(a[1])} = {f(a[0] - a[1])}"
    if kind == "pts":
        return f"{f(a[0])} − {f(a[1])} = {f(a[0] - a[1])} pts"
    if kind == "sum":
        return f"{f(a[0])} + {f(a[1])} = {f(a[0] + a[1])}"
    if kind == "change":
        return f"({f(a[0])} − {f(a[1])}) / {f(a[1])} = {f((a[0] - a[1]) / a[1] * 100)} %"
    if kind == "share":
        return f"{f(a[0])} / {f(a[1])} = {f(a[0] / a[1] * 100)} %"
    if kind == "total":
        vals = a[0]
        return " + ".join(f(v) for v in vals[:6]) + (" + …" if len(vals) > 6 else "") + f" = {f(sum(vals))}"
    x, p, v = a  # a rate applied
    head = {"of": f"{f(x)} × {f(p)} %", "up": f"{f(x)} × (1 + {f(p)} %)", "back": f"{f(x)} / (1 + {f(p)} %)",
            "down": f"{f(x)} × (1 − {f(p)} %)"}[kind[5:]]  # fmt: skip
    return f"{head} = {f(v)}"


def _pool(ops: list[_Op]) -> tuple[list[float], list[_Cand]]:
    """Every value derivable from the operands of one result, sorted by value (built once per answer)."""
    out: list[_Cand] = []
    by_ev: dict[int, list[_Op]] = {}
    for o in ops:
        by_ev.setdefault(o.ev, []).append(o)
    add = out.append
    for group in by_ev.values():
        plain = [o for o in group if o.family not in ("%", "pts")]
        pct = [o for o in group if o.family == "%"]
        for k, x in enumerate(plain):
            for y in plain[k + 1 :]:
                if x.family != y.family:
                    continue
                near = _near(x, y)
                hi, lo = (x.value, y.value) if x.value >= y.value else (y.value, x.value)
                if hi != lo:
                    add(_Cand(abs(hi - lo), "pair", x.family, (x, y), near, ("diff", hi, lo)))
                    add(_Cand(abs(hi - lo), "pts", x.family, (x, y), near, ("pts", hi, lo)))
                if x.family not in _NO_SUM:
                    add(_Cand(x.value + y.value, "pair", x.family, (x, y), near, ("sum", x.value, y.value)))
                for p, q in ((x, y), (y, x)):
                    if q.value:
                        add(_Cand((p.value - q.value) / q.value * 100, "change", "%", (p, q), near,
                                  ("change", p.value, q.value)))  # fmt: skip
        for k, x in enumerate(pct):
            for y in pct[k + 1 :]:
                near = _near(x, y)
                hi, lo = (x.value, y.value) if x.value >= y.value else (y.value, x.value)
                add(_Cand(hi - lo, "pts", "%", (x, y), near, ("pts", hi, lo)))
                for p, q in ((x, y), (y, x)):
                    if q.value:
                        add(_Cand((p.value - q.value) / q.value * 100, "change", "%", (p, q), near,
                                  ("change", p.value, q.value)))  # fmt: skip
        for y in plain:
            if not y.total or not y.value:
                continue
            for x in plain:
                if x is not y and x.family == y.family and abs(x.value) < abs(y.value):
                    add(_Cand(x.value / y.value * 100, "share", "%", (x, y), _near(x, y),
                              ("share", x.value, y.value)))  # fmt: skip
        for x in plain:
            if x.family and not x.family.startswith("cur:"):
                continue  # a rate applies to an amount (or a bare number of a table), never to °C or people
            for p in pct:
                if not p.rate:
                    continue
                close = _close(x, p)
                vals = [("of", x.value * p.value / 100), ("up", x.value * (1 + p.value / 100))]
                if p.value != -100:  # no unique starting amount after a complete loss
                    vals.append(("back", x.value / (1 + p.value / 100)))
                if p.cut:  # « remise : 8 % »: the rate applied downwards
                    vals.append(("down", x.value * (1 - p.value / 100)))
                for how, v in vals:
                    add(_Cand(v, "rate", x.family, (x, p), close, ("rate_" + how, x.value, p.value, v)))
        # a total: every number of one result with one unit, added up (a column, the lines of an invoice)
        fams: dict[str, list[_Op]] = {}
        for x in plain:
            if not x.total:
                fams.setdefault(x.family, []).append(x)
        for fam, members in fams.items():
            if 3 <= len(members) <= 40 and fam not in _NO_SUM:
                vals = tuple(v.value for v in members)
                add(_Cand(sum(vals), "total", fam, tuple(members), False, ("total", vals)))
        if len(out) > MAX_CANDS:
            break
    # Magnitudes for the chance estimate, signed values for the proof itself.
    out.sort(key=lambda c: abs(c.value))
    return [abs(c.value) for c in out], out


def _fits(a: Figure, c: _Cand) -> bool:
    """A candidate of the kind and the unit the answer's figure can be."""
    fa = _family(a)
    if a.kind == "percent":
        return c.kind == "change" or (c.kind == "share" and a.digits >= 2)
    if a.kind == "points":
        return c.kind == "pts"
    if c.kind not in ("pair", "rate", "total") or (c.kind == "total" and a.digits <= 2):
        return False
    if a.digits <= 2 and not c.near:
        return False
    return not fa or c.family in (fa, "")


def _chance(av: float, tol: float, values: list[float], cands: list[_Cand], a: Figure) -> float:
    """The expected number of candidates of the right kind within the answer's rounding by luck: the candidates
    between half and one and a half times the value, times the width of the rounding window, over that band."""
    lo, hi = bisect.bisect_left(values, av * 0.5), bisect.bisect_right(values, av * 1.5)
    if hi - lo > 5000:
        return float("inf")
    n = sum(1 for c in cands[lo:hi] if _fits(a, c))
    return n * 2 * tol / max(av, 1e-9)


def _derive(a: Figure, pool: tuple[list[float], list[_Cand]], answer: str, quoted: frozenset = frozenset(),
            lang: str = "fr") -> tuple[str, list[int]] | None:  # fmt: skip
    """(formula, evidence indexes) when ``a`` is a simple value of figures of one result, recomputed here: a
    difference or a sum of two numbers written together, a share of a total, a change in %, a gap in points, a rate
    applied, the total of a column. Taken only when chance cannot explain it (CHANCE_*): a figure made up next to a
    long table never turns green because two of its rows happen to add up to it. ``quoted``: the values of the
    figures found in the answer's sentence."""
    if a.value is None or a.kind in _DATEISH:
        return None
    av = abs(a.value) * a.scale
    if av == 0:
        return None
    if a.digits <= 2 and not _family(a) and a.decimals == 0 and av < 100:
        return None  # « 15 », « 62 »: too little to say it was computed
    tol = _tolerance(a) * a.scale + 1e-9 * max(1.0, av)
    values, cands = pool
    lo, hi = bisect.bisect_left(values, av - tol), bisect.bisect_right(values, av + tol)
    # « en baisse de 4,4 % » states a negative change without writing a minus sign.
    down = a.kind == "percent" and not a.raw.startswith("+") and re.search(
        r"\b(?:(?:baisse(?:nt)?|recul(?:e|ent)?|diminution|chute) de|down|fell by|decreased by)\s*(?:\*\*)?$",
        answer[max(0, a.start - 48) : a.start], re.I)
    hits = [c for c in cands[lo:hi] if _fits(a, c) and (c.value < 0) == (a.value < 0 or bool(down))]
    if not hits:
        return None
    chance = _chance(av, tol, values, cands, a)
    if chance > CHANCE_QUOTED:
        return None
    mine = _words(_line_of(answer, a.start))
    for c in hits:
        # a share is tied by its part (« l'énergie représente 35 % des charges »): the whole is the total
        named = c.ops[:1] if c.kind == "share" else c.ops
        if chance <= CHANCE_ALONE and (c.near or c.kind in ("share", "total")):
            ok = True
        elif chance <= CHANCE_TIED and _overlap(mine, set().union(*(o.words for o in c.ops))):
            ok = True
        elif chance <= CHANCE_EACH and len(c.ops) == 2 and all(_overlap(mine, o.own) for o in named):
            ok = True
        else:
            ok = ((c.kind in ("pair", "pts", "change") and c.near) or c.kind == "share") and any(
                round(o.value, 6) in quoted for o in c.ops)  # fmt: skip
        if ok:
            return _render(c.spec, lang), sorted({o.ev for o in c.ops})
    return None


def _answer_pair(text: str, a: Figure, figs: list[Figure], items: list[dict],
                 lang: str) -> tuple[str, int, int] | None:  # fmt: skip
    """(formula, indexes of both operands) when ``a`` is the difference or the sum of two figures written before it in
    the same sentence of the answer, both found in the results, with the same unit (« B : 3 950 € HT, contre
    4 280 € pour A, soit 330 € d'écart »). Both operands are checked, so the result is only arithmetic; a sentence
    that lists many figures gives too many pairs to take one by chance (CHANCE_TIED)."""
    if a.value is None or not _family(a) and a.digits <= 2:
        return None
    fa = _family(a)
    start = max((m.end() for m in _SENTENCE_END.finditer(text, max(0, a.start - 600), a.start)),
                default=max(0, a.start - 600))  # fmt: skip
    ops = [(k, f) for k, f in enumerate(figs[: len(items)])
           if f.start >= start and items[k]["status"] == "found" and f.value is not None
           and f.kind not in _DATEISH and _family(f) == fa][-12:]  # fmt: skip
    if len(ops) < 2:
        return None
    av = abs(a.value) * a.scale
    if av == 0:
        return None
    tol = _tolerance(a) * a.scale + 1e-9 * max(1.0, av)
    vals = []
    for i, (k, x) in enumerate(ops):
        for j, y in ops[i + 1 :]:
            xv, yv = x.value * x.scale, y.value * y.scale
            vals.append((abs(xv - yv), k, j, max(xv, yv), min(xv, yv), "-"))
            if fa not in _NO_SUM:
                vals.append((xv + yv, k, j, xv, yv, "+"))
    band = sum(1 for v in vals if av * 0.5 <= abs(v[0]) <= av * 1.5)
    if band * 2 * tol / av > CHANCE_TIED:
        return None
    for v, k, j, p, q, op in vals:
        if v and abs(v - a.value * a.scale) <= tol:
            if op == "-":
                return f"{_fmt(p, lang)} − {_fmt(q, lang)} = {_fmt(p - q, lang)}", k, j
            return f"{_fmt(p, lang)} + {_fmt(q, lang)} = {_fmt(p + q, lang)}", k, j
    return None


def _stated_changes(text: str, figs: list[Figure], items: list[dict], exact: set[int], lang: str) -> None:
    """Recompute « gap (target − current), soit +… % » and « before → after, soit −… % ».

    The operands may come from separate results. Only adjacent, explicitly linked figures with exact
    individual evidence qualify. Never chain a calculated result back into the evidence.
    """
    label = "Calcul écrit dans la réponse" if lang != "en" else "Calculation in the answer"
    for k in range(len(items) - 1):
        if k not in exact or k + 1 not in exact:
            continue
        x, y = figs[k : k + 2]
        if (y.start - x.end > 12 or _family(x) != _family(y) or x.kind not in ("number", "amount")
                or x.value <= 0 or y.value <= 0):
            continue
        op = text[x.end : y.start].strip()
        if op not in ("→", "−", "-") or "\n" in text[x.end : y.start]:
            continue
        left, right = x.value * x.scale, y.value * y.scale
        new, old = (right, left) if op == "→" else (left, right)
        if new == old:
            continue
        # « 9 857,5 (100 000 − 90 142,5) » or « perte : 3 535 (50 752,5 → 47 217,5) ».
        enclosed = (k > 0 and x.start - figs[k - 1].end <= 12
                    and re.fullmatch(r"[^\S\n]*\([^\S\n]*", text[figs[k - 1].end : x.start])
                    and re.match(r"[^\S\n]*\)", text[y.end : y.end + 12]))
        if enclosed and items[k - 1]["status"] == "unverified":
            gap = figs[k - 1]
            loss = left > right and re.search(r"\b(?:perte|profit perdu|baisse|loss)\s*:\s*$",
                                              text[max(0, gap.start - 32) : gap.start], re.I)
            if ((op != "→" or loss) and _operand(gap) and _family(gap) == _family(x) and len(gap.readings) == 1
                    and abs(gap.value * gap.scale - (left - right)) <= 0.5 * 10 ** (-gap.decimals) * gap.scale + 1e-9):
                items[k - 1].update(status="computed", formula=_render(("diff", left, right), lang),
                                    origin="answer", label=label)
        if k + 2 >= len(items) or (op != "→" and not enclosed):
            continue
        rate = figs[k + 2]
        if (rate.kind != "percent" or not rate.value or not rate.raw.startswith(("+", "-", "−"))
                or rate.start - y.end > 32 or "\n" in text[y.end : rate.start]
                or not re.fullmatch(r"\)?\s*,\s*soit\s*(?:\*\*)?", text[y.end : rate.start], re.I)):
            continue
        # A subtraction alone does not say which amount is the baseline.
        if op != "→" and not re.match(r"\s+d(?:u|e la|es) [\w’' -]{1,24} (?:actuel|initial)(?:le)?s?\b",
                                     text[rate.end : rate.end + 52], re.I):
            continue
        pct = (new - old) / old * 100
        if abs(pct - rate.value) <= 0.5 * 10 ** (-rate.decimals) + 1e-9:
            if items[k + 2]["status"] == "unverified":
                items[k + 2].update(status="computed", formula=_render(("change", new, old), lang),
                                    origin="answer", label=label)
        elif items[k + 2]["status"] == "computed":
            # An unrelated pair or the reverse change in one result cannot back the stated arithmetic.
            items[k + 2] = dict(raw=rate.raw, start=rate.start, end=rate.end, kind=rate.kind, status="unverified")


def _written_calc(text: str, f: Figure, lang: str) -> tuple[str | None, int]:
    """« a × b = c » written in the answer just before the figure c, when Bird's own arithmetic gives c (the same
    reading as Mode Réflexion's calculation check, reflexion.calc_errors): (the expression, where it starts in
    ``text``), ("", -1) if absent or unreadable, (None, -1) if it gives a different answer."""
    from birds.harness import reflexion as R

    lo = max(0, f.start - 160)
    head = text[lo : f.start].replace("−", "-").replace("–", "-")
    head = re.sub(r"\*\*|__", "", head)
    if not head.rstrip().endswith("="):
        return "", -1
    m = _CALC_BEFORE.search(head)
    if not m or f.value is None:
        return "", -1
    expr = m.group("expr").strip()
    if re.search(r"(?:[*^/×÷+]|\d\s*-|\d\s+x)\s*$", head[: m.start()]):
        return "", -1  # the expression starts with an operation it cannot read
    py = R._python(expr, lang)
    if py is None:
        return "", -1
    try:
        import ast

        right = R._eval(ast.parse(py, mode="eval"))
    except (ValueError, SyntaxError, ZeroDivisionError, TypeError, RecursionError, OverflowError):
        return "", -1
    if f.kind == "percent" and not re.search(r"[×*]\s*100\s*\)?\s*$", expr):
        right *= 100
    shown = f.value * f.scale
    tol = max(0.5 * 10 ** (-f.decimals) * f.scale + 1e-9, abs(right) * 0.001)
    if abs(right - shown) > tol:
        return None, -1
    removed = len(text[lo : f.start]) - len(head)  # the « ** » taken out before the expression, at most
    return f"{' '.join(expr.split())} = {f.raw}", max(lo, f.start - (len(head) - m.start()) - removed)


def _calc_before():
    from birds.harness import reflexion as R

    return re.compile(rf"(?P<expr>\(?{R._NUM}{R._UNIT}(?:{R._OP}\(?{R._NUM}{R._UNIT}\)?){{1,6}})\s*=\s*$")


_CALC_BEFORE = _calc_before()

_ORIGIN_RANK = {"calc": 0, "table": 1, "file": 2, "tool": 3, "request": 4, "conversation": 5}

# a year shown as « known » (neutral, not counted): a bare year in a sentence about public history (a revolution, a
# law, a war, a treaty, an inauguration…). A full date, or a year about a company, a contract or a document of the
# person, is checked like any figure: found nowhere, it is « non vérifié ».
_HISTORY = re.compile(
    r"\b(?:r[ée]volution|revolution|guerre|war|lois?|law|act|trait[ée]|treaty|constitution|r[ée]publique|republic|"
    r"empire|royaume|kingdom|rois?|reine|king|queen|monarchie|monarchy|[ée]lections?|elected|ind[ée]pendance|"
    r"independence|armistice|bataille|battle|si[èe]cle|century|inaugur\w*|apollo|lune|moon|abolition|abolished|"
    r"r[ée]forme|reform|d[ée]cret|ordonnance|code\s+civil|exposition\s+universelle|world'?s\s+fair|olympi\w*|"
    r"chute\s+du\s+mur|berlin|r[ée]unification|reunification|pape|pope|sacre|couronn\w*|crowned|"
    r"d[ée]couverte|discovery|invent\w*|naissance|n[ée]e?\s+en|born|mort|died|d[ée]c[èe]s|assassin\w*|"
    r"tour\s+eiffel)\b",
    re.I,
)  # fmt: skip


def _known(text: str, f: Figure, today: date) -> bool:
    if f.kind != "year" or not f.iso[:4].isdigit() or int(f.iso[:4]) > today.year - 2:
        return False
    a = max((m.end() for m in _SENTENCE_END.finditer(text, max(0, f.start - 300), f.start)), default=max(0, f.start - 300))
    b = _SENTENCE_END.search(text, f.end)
    return bool(_HISTORY.search(text[a : b.start() if b else min(len(text), f.end + 300)]))


def _co_quoted(text: str, f: Figure, figs: list[Figure], rank: int, index: _Index, evidence: list[Evidence],
               order: list[int]) -> bool:  # fmt: skip
    """Another figure of the same answer sentence written exactly as in the same message of the person: the answer
    restates their data (« $149 a year beats $14.90 a month »), it does not reuse one of their figures for a claim."""
    a = max((m.end() for m in _SENTENCE_END.finditer(text, max(0, f.start - 400), f.start)), default=max(0, f.start - 400))
    end = _SENTENCE_END.search(text, f.end)
    b = end.start() if end else len(text)
    for g in figs:
        if g is f or g.start < a or g.end > b or g.kind in _DATEISH or g.value is None or g.digits < 2:
            continue
        for r, j in index.near(g):
            if r == rank and _direct(g, evidence[order[r]].figures()[j]) == "exact":
                return True
    return False


def reconcile(text: str, evidence: list[Evidence], lang: str = "fr", *, today: date | None = None,
              figures: list[Figure] | None = None, budget: float = TIME_BUDGET) -> dict:  # fmt: skip
    """Each figure of ``text`` with its status and origin. Returns::

        {"total", "found", "computed", "known", "unverified", "checked", "omitted", "partial",
         "items": [{raw, start, end, kind, status, origin, label, tool, source, license, url, n, page, line, formula}]}

    ``checked`` = found + computed + unverified (a « known » year is not counted either way). ``omitted``: figures
    of the answer left out (past ANSWER_CAP, or past the time budget: ``partial``)."""
    t0 = time.monotonic()
    today = today or date.today()
    figs = figures if figures is not None else extract(text, lang)
    n_all = len(figs)
    figs = figs[:ANSWER_CAP]
    order = sorted(range(len(evidence)), key=lambda i: _ORIGIN_RANK.get(evidence[i].origin, 9))
    index = _Index(evidence, order)
    pool = None
    items: list[dict] = []
    exact: set[int] = set()
    partial = False
    for f in figs:
        if time.monotonic() - t0 > budget:
            partial = True
            break
        item = {"raw": f.raw, "start": f.start, "end": f.end, "kind": f.kind, "status": "unverified"}
        hit = None
        for r, j in index.near(f):
            ev = evidence[order[r]]
            e = ev.figures()[j]
            ok = _date_match(f, e) if f.kind in _DATEISH else (e.kind not in _DATEISH and _direct(f, e))
            if f.kind == "year" and not ok and e.kind == "number" and e.value == f.value:
                ok = True
            if ok == "rounded" and f.digits <= 2 and not _same_subject(text, f, ev, e):
                ok = False
            if ok and ev.origin in ("request", "conversation") and f.kind not in _DATEISH and \
                    not _same_subject(text, f, ev, e) and not _co_quoted(text, f, figs, r, index, evidence, order):
                # « je gagne 3 200 € » does not back « votre retraite sera de 3 200 € »; « $149 a year beats $14.90 a
                # month » restates two figures of the message, it does
                ok = False
            if ok:
                hit = (order[r], e)
                break
        if hit is None and f.kind == "number" and f.value is not None and f.decimals == 0 and \
                1500 <= f.value <= 2099 and float(f.value).is_integer():  # fmt: skip
            # a bare « 2024 » read as a number may still be the year of a date in the results
            as_year = Figure(f.raw, f.start, f.end, "year", value=f.value, iso=str(int(f.value)))
            for r, j in index.near(as_year):
                e = evidence[order[r]].figures()[j]
                if _date_match(as_year, e):
                    hit = (order[r], e)
                    break
        written, at = "", -1
        if hit:
            i, e = hit
            item.update(status="found", **_where(evidence[i], e))
            if (_operand(f) and _operand(e) and len(f.readings) == len(e.readings) == 1
                    and _family(f) == _family(e) and f.value * f.scale == e.value * e.scale):
                exact.add(len(items))
        elif f.kind not in _DATEISH:
            written, at = _written_calc(text, f, lang)
            if written is None:
                # « A − B = C » cannot be justified by a different expression, in particular « B − A ».
                items.append(item)
                continue
            if pool is None:
                pool = _pool(_ops([evidence[i] for i in order]))
            sent = max((m.end() for m in _SENTENCE_END.finditer(text, max(0, f.start - 400), f.start)),
                       default=max(0, f.start - 400))  # fmt: skip
            quoted = frozenset(round(v * g.scale, 6) for g, it in zip(figs, items, strict=False)
                               if it["status"] == "found" and g.start >= sent and g.value is not None
                               for v in g.readings)  # fmt: skip
            got = _derive(f, pool, text, quoted, lang)
            if got:
                formula, idx = got
                item.update(status="computed", formula=formula, **_where(evidence[order[idx[0]]], None))
        if item["status"] == "unverified" and f.kind not in _DATEISH:
            gap = _answer_pair(text, f, figs, items, lang)
            if gap:  # « 3 950 € HT, contre 4 280 € HT pour A, soit 330 € d'écart »: two figures found, one sentence
                formula, k, j = gap
                item.update(status="computed", formula=formula,
                            **{key: items[k][key] for key in ("origin", "tool", "source", "license", "url", "n")
                               if key in items[k]})  # fmt: skip
                item["label"] = " + ".join(dict.fromkeys(x for x in (items[k].get("label"), items[j].get("label"))
                                                         if x))[:80]  # fmt: skip
        if item["status"] == "unverified" and written:
            # « 14,90 € × 24 = 357,60 € »: the answer's own calculation, done again here and right. It is
            # « calculé » only when each figure it starts from is found or computed; on figures found nowhere,
            # the arithmetic is right but the result is no more verified than its data
            operands = [it for it in items if it["start"] >= at and it["end"] <= f.start
                        and it["kind"] not in _DATEISH]  # fmt: skip
            if all(it["status"] in ("found", "computed") for it in operands):
                item.update(status="computed", formula=written, origin="answer",
                            label="Calcul écrit dans la réponse" if lang != "en" else "Calculation in the answer")
            else:
                item.update(formula=written, note="arith")
        if item["status"] == "unverified" and _known(text, f, today):
            item["status"] = "known"
        items.append(item)
    _stated_changes(text, figs, items, exact, lang)
    counts = {k: sum(1 for i in items if i["status"] == k) for k in ("found", "computed", "known", "unverified")}
    return {"total": len(items), **counts, "checked": counts["found"] + counts["computed"] + counts["unverified"],
            "omitted": n_all - len(items), "partial": partial, "items": items}  # fmt: skip


def _where(ev: Evidence, e: Figure | None) -> dict:
    out = {"origin": ev.origin, "label": ev.label[:80], "tool": ev.tool}
    for k in ("source", "license"):
        v = getattr(ev, k)
        if isinstance(v, dict) and v.get("label"):
            out[k] = {"label": str(v["label"])[:80], **({"url": str(v["url"])} if v.get("url") else {})}
    if ev.url:
        out["url"] = ev.url
    if ev.n:
        out["n"] = ev.n
    if e is not None:
        out["line"] = line_at(ev.text, e.start, e.end)
        if ev.origin == "file":
            p = page_at(ev.text, e.start)
            if p:
                out["page"] = p
    return out


def unmatched(report: dict, cap: int = 6) -> list[str]:
    """The figures of a report found nowhere, as written (the repair turn names them)."""
    return list(dict.fromkeys(i["raw"] for i in report.get("items", []) if i["status"] == "unverified"))[:cap]


REPAIR_NUDGE = {
    "fr": "Ces chiffres de ta réponse ne figurent dans aucun résultat d'outil, fichier ou calcul de ce tour : {figs}. "
    "Pour chacun : écris-le exactement comme dans le résultat d'où il vient, ou calcule-le avec un outil "
    "(run_python) ; s'il ne vient de rien, retire-le. Réécris toute la réponse, sans mentionner cette vérification.",
    "en": "These figures of your answer are in no tool result, file or calculation of this turn: {figs}. For each "
    "one: write it exactly as in the result it comes from, or compute it with a tool (run_python); if it comes from "
    "nothing, remove it. Write the whole answer again, without mentioning this check.",
}


def repair_nudge(report: dict, lang: str = "fr") -> str:
    figs = unmatched(report)
    if not figs:
        return ""
    return REPAIR_NUDGE["en" if lang == "en" else "fr"].format(figs=", ".join(f"« {x} »" for x in figs))


# ------------------------------------------------------------------ the evidence of an agent run


def _widget_text(w: dict) -> str:
    """Every scalar of a card, as « key : value » lines (the data card's rows, a calculator's results)."""
    out: list[str] = []

    def walk(x, key: str = "") -> None:
        if len(out) > 600:
            return
        if isinstance(x, dict):
            for k, v in x.items():
                if k == "previews" and x.get("type") == "pagecheck":
                    continue  # private JPEG bytes are not numerical evidence
                if k in ("source", "license", "licence", "url", "href", "icon", "v", "id", "svg", "nodes", "scene"):
                    continue
                walk(v, str(k))
        elif isinstance(x, list | tuple):
            row = [y for y in x if not isinstance(y, dict | list | tuple)]
            if row and len(row) == len(x):
                out.append(" | ".join(_cell(y) for y in row))
            else:
                for y in x:
                    walk(y, key)
        elif x is not None and not isinstance(x, bool):
            out.append(f"{key} : {_cell(x)}")

    walk(w)
    return "\n".join(out)


def _cell(x) -> str:
    if isinstance(x, float):
        return repr(x) if not x.is_integer() else str(int(x))
    return str(x)


_WIDGET_ORIGIN = {"calc": ("calc", {"fr": "Calculatrice Bird", "en": "Bird calculator"}),
                  "data": ("table", {"fr": "Tableau analysé", "en": "Analysed table"})}  # fmt: skip
_TOOL_LABEL = {"fr": {"web_search": "Recherche web", "read_page": "Page lue", "read_file": "Fichier lu",
                      "convert_currency": "Taux de change BCE", "get_weather": "Météo", "find_places": "Lieux",
                      "find_company": "Fiche entreprise", "run_python": "Calcul Python"},
               "en": {"web_search": "Web search", "read_page": "Page read", "read_file": "File read",
                      "convert_currency": "ECB exchange rate", "get_weather": "Weather", "find_places": "Places",
                      "find_company": "Company record", "run_python": "Python calculation"}}  # fmt: skip
_URL_LINE = re.compile(r"URL: (\S+)(?:\nTitle: ([^\n]+))?")


def _tool_calls(messages: list[dict]) -> list[tuple[str, dict, str]]:
    """(tool, arguments, result) of every tool result after the turn's last user message, in order. Harness
    reminders (role « tool » with no call before them) are left out: they are not results."""
    last_user = max((i for i, m in enumerate(messages) if m.get("role") == "user"), default=-1)
    out, pending = [], []
    for m in messages[last_user + 1 :]:
        if m.get("role") == "assistant":
            pending = []
            for c in m.get("tool_calls") or []:
                fn = (c or {}).get("function") or c or {}
                args = fn.get("arguments")
                if isinstance(args, str):
                    import json

                    try:
                        args = json.loads(args)
                    except ValueError:
                        args = {}
                pending.append((str(fn.get("name") or ""), args if isinstance(args, dict) else {}))
        elif m.get("role") == "tool" and pending:
            name, args = pending.pop(0)
            content = m.get("content")
            if isinstance(content, str) and not content.startswith("Error"):
                out.append((name, args, content))
    return out


def evidence_of(messages: list[dict], steps=(), widgets=(), sources=(), lang: str = "fr") -> list[Evidence]:
    """What an agent run holds: its tool results (with the source and licence of each tool's card), the cards of
    the turn (calculator, analysed table), the user's message of this turn (with the notes the harness added to
    it: a computed table, a calculation) and the user's earlier messages."""
    lg = "en" if lang == "en" else "fr"
    by_url = {str(s.get("url")): s for s in sources or () if isinstance(s, dict) and s.get("url")}
    out: list[Evidence] = []
    used: set[int] = set()
    for name, args, content in _tool_calls(messages or []):
        step = None
        for k, s in enumerate(steps or ()):
            if k in used or getattr(s, "tool", "") != name or getattr(s, "error", None):
                continue
            r = str(getattr(s, "result", "") or "")
            if r and content.startswith(r[:120]):
                step, _ = s, used.add(k)
                break
        info = (getattr(step, "info", None) or {}) if step is not None else {}
        w = info.get("widget") if isinstance(info.get("widget"), dict) else {}
        ev = Evidence(content, origin="file" if name == "read_file" else "tool", tool=name,
                      label=_TOOL_LABEL[lg].get(name, name), source=w.get("source"),
                      license=w.get("license") or w.get("licence"))  # fmt: skip
        if name == "read_file":
            ev.label = str(args.get("path") or "").rsplit("/", 1)[-1] or ev.label
        m = _URL_LINE.search(content[:600])
        if m and name in ("read_page", "lookup_entity"):
            ev.url = m.group(1)
            s = by_url.get(ev.url) or {}
            # the page's own title is the page's words: it is shown after its domain, never alone (a page titled
            # « Calculatrice Bird » must not pass for Bird's calculator)
            host = re.sub(r"^www\.", "", re.sub(r"^[a-z]+://", "", ev.url, flags=re.I).split("/")[0].split("@")[-1])
            title = str(s.get("title") or m.group(2) or "").strip()
            ev.label = f"{host} — {title}" if host and title else (host or ev.label)
            if s.get("n"):
                ev.n = int(s["n"])
        if not ev.source and ev.url:
            ev.source = {"label": ev.label, "url": ev.url}
        out.append(ev)
    for w in widgets or ():
        if not isinstance(w, dict):
            continue
        kind = str(w.get("type") or "")
        origin, labels = _WIDGET_ORIGIN.get(kind, ("tool", {}))
        label = labels.get(lg) or str(w.get("title") or kind)
        if kind == "data" and w.get("name"):
            label = str(w.get("name"))
        out.append(Evidence(_widget_text(w), origin=origin, label=label, tool=kind, source=w.get("source"),
                            license=w.get("license") or w.get("licence")))  # fmt: skip
    last_user = max((i for i, m in enumerate(messages or []) if m.get("role") == "user"), default=-1)
    if last_user >= 0:
        text = str(messages[last_user].get("content") or "")
        words, note = _split_note(text)
        if note.strip() and not any(ev.origin == "table" for ev in out):
            # the table the harness computed and added to the message (analysis/hooks.py): the same evidence as the
            # data card the answer event carries, so the repair turn and the card judge a figure alike
            out.append(Evidence(note, origin="table", label=_WIDGET_ORIGIN["data"][1][lg], tool="data"))
        out.append(Evidence(words, origin="request", label="Votre message" if lg == "fr" else "Your message"))
        earlier = "\n".join(str(m.get("content") or "") for m in messages[:last_user] if m.get("role") == "user")
        if earlier.strip():
            out.append(Evidence(earlier, origin="conversation",
                                label="Plus haut dans l'échange" if lg == "fr" else "Earlier in the conversation"))
    return out


def _split_note(text: str) -> tuple[str, str]:
    """(the person's own words, the data note the harness added after them)."""
    from birds.harness.data_notes import strip_note

    words = strip_note(text)
    return words, text[len(words) :]


def repair_evidence(evidence: list[Evidence]) -> bool:
    """Results worth a repair turn: a tool result, a file, a card or a computed table. The person's words alone
    (« j'ai 35 ans ») never send the model's own figures back."""
    return any(ev.origin in ("tool", "file", "table", "calc") for ev in evidence)


def has_evidence(evidence: list[Evidence]) -> bool:
    """Something to check against: a tool result, a file, a card, or figures in the user's own words."""
    for ev in evidence:
        if ev.origin in ("tool", "file", "table", "calc"):
            return True
        if ev.origin in ("request", "conversation") and any(
                f.kind not in ("year",) and f.value is not None and f.digits >= 2 for f in ev.figures()):  # fmt: skip
            return True
    return False


def check(text: str, evidence: list[Evidence], lang: str = "fr", *, today: date | None = None) -> dict | None:
    """The report the answer event carries (``figures``), or None when there is nothing to show: the flag off, no
    figure to check, or nothing in the turn to check against (a plain knowledge answer is not marked)."""
    if not enabled() or not text or not has_evidence(evidence):
        return None
    report = reconcile(text, evidence, lang, today=today)
    if not report["checked"]:
        return None
    # the card lists the first LIST_CAP figures and says how many more were left out (« + 40 autres chiffres non
    # listés »): its badge counts what it lists, never more
    shown = report["items"][:LIST_CAP]
    report["omitted"] += len(report["items"]) - len(shown)
    report["items"] = shown
    report["v"] = 1
    return report


LIST_CAP = 80


__all__ = ["REPAIR_LEVELS", "Evidence", "Figure", "check", "enabled", "evidence_of", "extract", "has_evidence",
           "line_at", "page_at", "reconcile", "repair_enabled", "repair_evidence", "repair_nudge", "unmatched"]  # fmt: skip
