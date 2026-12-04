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

import os
import re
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
    rf"{_SP}?(?P<unit>{_UNIT_AFTER}))?",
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
_VERSIONISH = re.compile(r"\d+\.\d+\.\d+")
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


def _readings(num: str) -> tuple[float, int, tuple[float, ...]]:
    """(main value, decimals written, every reading) of the digits of one number."""
    s = re.sub(_SP, "", num)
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


def _dates(text: str, lang: str | None) -> list[Figure]:
    out: list[Figure] = []
    taken: list[tuple[int, int]] = []

    def free(a: int, b: int) -> bool:
        return all(b <= x or a >= y for x, y in taken)

    def add(m: re.Match, kind: str, iso: str) -> None:
        if not iso or not free(m.start(), m.end()):
            return
        taken.append((m.start(), m.end()))
        out.append(Figure(m.group(0), m.start(), m.end(), kind, iso=iso))

    for m in _DATE_ISO.finditer(text):
        add(m, "date", _iso(int(m["y"]), int(m["m"]), int(m["d"])))
    for m in _DATE_NUM.finditer(text):
        a, b, y = int(m["a"]), int(m["b"]), _year(m["y"])
        day, month = (b, a) if lang == "en" and a <= 12 and b > 12 else (a, b)
        if lang == "en" and a <= 12 and b <= 31 and not (b <= 12):
            day, month = b, a
        if not (1 <= month <= 12 and 1 <= day <= 31):
            continue
        add(m, "date", _iso(y, month, day))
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
        raw = m.group(0)
        if raw.lower().endswith("h") and not m["mh"]:
            # « 14 h » / « 9h »: a time; « 24 h » or « 48 h » are durations, kept as quantities below
            if h > 23:
                continue
        add(m, "time", f"{h:02d}:{mm:02d}")
    return out


def extract(text: str, lang: str | None = None, *, lenient: bool = False) -> list[Figure]:
    """The figures of ``text`` in reading order. ``lenient`` (evidence): every number is kept, the small counts,
    the references and the list numbers too (the answer's « 3 » may be the result's « 3 »)."""
    src = str(text or "")
    masked = src if lenient else _masked(src)
    found = _dates(masked, lang)
    taken = [(f.start, f.end) for f in found]
    for m in _FIG.finditer(masked):
        a, b = m.start("num"), m.end()
        if any(not (b <= x or a >= y) for x, y in taken):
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
        main, decimals, readings = _readings(num)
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
            if whole and re.fullmatch(r"(?:1[5-9]|20)\d\d", num):
                found.append(Figure(raw, start, raw_end, "year", value=main, iso=num, readings=(main,)))
                taken.append((start, raw_end))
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
        taken.append((start, raw_end))
    found.sort(key=lambda f: f.start)
    return found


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
        if self._figs is None:
            self._figs = extract(self.text, lenient=True)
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
    weak = a.digits <= 2  # « 2 % », « 15 »: a short figure needs more than a chance number to match
    for av in a.readings:
        tol = _tolerance(a) if av == a.value else 0.5 * 10 ** (-a.decimals)
        for ev in e.readings:
            # the same scale, or the evidence's number brought to the answer's scale (1 234 567 → « 1,2 million »)
            for target in {ev, ev * e.scale / a.scale}:
                exact = abs(av - target) <= 1e-9 * max(1.0, abs(target))
                near = abs(abs(av) - abs(target)) <= tol + 1e-9 * max(1.0, abs(target))
                if not (exact or (near and (not weak or a.decimals < e.decimals or a.scale != e.scale or a.approx))):
                    continue
                if not exact and a.digits <= 1 and a.scale == e.scale and not a.approx:
                    continue  # « 2 % » is not 2,1 % rounded: one digit says too little to be a rounding
                if weak and _family(a) and _family(a) != _family(e) and not (
                        e.kind == "number" and _labelled(e)):  # fmt: skip
                    continue  # « 2 % » is not the « 2 » of a list number
                return "exact" if exact else "rounded"
            if a.kind == "percent" and e.kind == "number" and 0 < abs(ev) <= 1.5 and e.decimals >= 2:
                if abs(abs(av) - abs(ev) * 100) <= tol + 1e-9:
                    return "rounded"  # a share written 0,153 in a result → « 15,3 % »
    return ""


_STOP = frozenset("avec pour dans plus sont cette votre vous nous elle elles leur leurs mais donc ainsi soit "
                  "environ entre depuis apres avant sous chez tout tous toute toutes comme aussi from with that this "
                  "about around which their there have will your than into over were been more less".split())


def _fold(s: str) -> str:
    import unicodedata

    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def _words(s: str) -> set[str]:
    """The content words of a sentence, folded and cut to five letters (« péages » and « péage » meet; « pass »
    and « passed » too, compared as prefixes)."""
    return {w[:5] for w in re.findall(r"[a-z]{4,}", _fold(s)) if w not in _STOP}


def _same_subject(answer: str, a: Figure, ev: Evidence, e: Figure) -> bool:
    """The sentence of the answer and the line of the evidence share a content word: a short rounded figure
    (« environ 33 € ») is taken for the result's 33,40 € only when both speak of the same thing (« péages »)."""
    mine, theirs = _words(_line_of(answer, a.start)), _words(_line_of(ev.text, e.start))
    return any(x.startswith(y) or y.startswith(x) for x in mine for y in theirs)


def _labelled(e: Figure) -> bool:
    """A bare number of the evidence that stands as a value (« taux : 22 », a table cell), not a list number."""
    return e.digits >= 3 or e.decimals > 0 or e.labelled


def _date_match(a: Figure, e: Figure) -> bool:
    if not a.iso or not e.iso:
        return False
    if a.kind == e.kind and a.iso == e.iso:
        return True
    if a.kind == "date" and e.kind == "date":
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
    column: int = -1  # its column in a table written « a | b | c » (-1: not in a table)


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
    if f.value is None or f.ident or f.kind in ("date", "month", "year", "time"):
        return False
    return bool(_family(f)) or abs(f.value * f.scale) >= 100 or f.decimals > 0


def _line_of(text: str, pos: int) -> str:
    a = max(text.rfind("\n", 0, pos), text.rfind(";", 0, pos), text.rfind(". ", 0, pos)) + 1
    ends = [i for i in (text.find("\n", pos), text.find(";", pos)) if i >= 0]
    return text[a : min(ends) if ends else len(text)]


def _ops(evidence: list[Evidence], cap: int = 80) -> list[_Op]:
    out: list[_Op] = []
    seen = set()
    for i, ev in enumerate(evidence):
        figs = [f for f in ev.figures() if _operand(f)]
        if not figs:
            continue
        top = max(abs(f.value * f.scale) for f in figs)
        for f in figs:
            v = f.value * f.scale
            key = (round(v, 6), _family(f), i)
            if v == 0 or key in seen:
                continue
            seen.add(key)
            line = _line_of(ev.text, f.start)
            out.append(_Op(f, i, v, _family(f), abs(v) == top or bool(_TOTAL_LINE.search(line)),
                           bool(_CUT_LINE.search(line)), bool(_RATE_LINE.search(line)),
                           len(_SENTENCE_END.findall(ev.text, 0, f.start)), _column(ev.text, f.start)))  # fmt: skip
            if len(out) >= cap:
                return out
    return out


def _column(text: str, pos: int) -> int:
    """The column of a position in a table line « a | b | c », or -1."""
    a = text.rfind("\n", 0, pos) + 1
    b = text.find("\n", pos)
    line = text[a : b if b >= 0 else len(text)]
    return text.count("|", a, pos) if line.count("|") >= 1 else -1


def _near(x: _Op, y: _Op, span: int = 40) -> bool:
    """Two numbers of the same result written close together: one line or one sentence (a table row, « 7,4 %
    après 7,3 % »), one column of a table, or a few characters apart (« DSO : 47 jours / DPO : 58 jours »)."""
    return x.ev == y.ev and (abs(x.fig.start - y.fig.start) <= span or x.sentence == y.sentence
                             or (x.column >= 0 and x.column == y.column))  # fmt: skip


def _derive(a: Figure, ops: list[_Op], lang: str) -> tuple[str, list[int]] | None:
    """(formula, evidence indexes) when ``a`` is a simple value of figures of the evidence, recomputed here:
    a difference or a sum of two numbers, a share of a total, a change in %, a gap in points, a rate applied, the
    total of a column. A short result (two significant digits or less) is only taken from two numbers written close
    together in one result, so that chance pairs never make a figure « calculé »."""
    if a.value is None or a.kind in ("date", "month", "year", "time"):
        return None
    av = abs(a.value) * a.scale
    tol = _tolerance(a) * a.scale + 1e-9 * max(1.0, av)
    fa = _family(a)
    short = a.digits <= 2
    minus, times = "−", "×"

    def hit(v: float) -> bool:
        return abs(abs(v) - av) <= tol

    def pair_ok(x: _Op, y: _Op) -> bool:
        return not short or _near(x, y)

    pct = [o for o in ops if o.family == "%"]
    plain = [o for o in ops if o.family not in ("%", "pts")]
    if a.kind == "percent":
        for x in plain:
            for y in plain:
                if x is y or y.value == 0 or x.family != y.family:
                    continue
                if a.digits >= 2 and y.total and abs(x.value) < abs(y.value) and x.ev == y.ev and \
                        hit(x.value / y.value * 100):  # fmt: skip
                    return f"{_fmt(x.value, lang)} / {_fmt(y.value, lang)} = {_fmt(x.value / y.value * 100, lang)} %", \
                        [x.ev]  # fmt: skip
                if _near(x, y) and hit((x.value - y.value) / y.value * 100):
                    return f"({_fmt(x.value, lang)} {minus} {_fmt(y.value, lang)}) / {_fmt(y.value, lang)} = " \
                           f"{_fmt((x.value - y.value) / y.value * 100, lang)} %", [x.ev]  # fmt: skip
        for x in pct:
            for y in pct:
                if x is not y and y.value and _near(x, y) and hit((x.value - y.value) / y.value * 100):
                    return f"({_fmt(x.value, lang)} {minus} {_fmt(y.value, lang)}) / {_fmt(y.value, lang)} = " \
                           f"{_fmt((x.value - y.value) / y.value * 100, lang)} %", [x.ev]  # fmt: skip
        return None
    if a.kind == "points":
        for group in (pct, plain):
            for k, x in enumerate(group):
                for y in group[k + 1 :]:
                    if x.family == y.family and _near(x, y) and hit(x.value - y.value):
                        hi, lo = (x, y) if x.value >= y.value else (y, x)
                        return f"{_fmt(hi.value, lang)} {minus} {_fmt(lo.value, lang)} = " \
                               f"{_fmt(hi.value - lo.value, lang)} pts", [x.ev]  # fmt: skip
        return None
    if short and not fa and a.decimals == 0 and av < 100:
        return None  # « 15 », « 62 »: too little to say it was computed
    same = [o for o in plain if not fa or o.family in (fa, "")]
    for k, x in enumerate(same):
        for y in same[k + 1 :]:
            if x.family != y.family or not pair_ok(x, y):
                continue
            if hit(x.value - y.value):
                hi, lo = (x, y) if x.value >= y.value else (y, x)
                return f"{_fmt(hi.value, lang)} {minus} {_fmt(lo.value, lang)} = {_fmt(hi.value - lo.value, lang)}", \
                    [x.ev, y.ev]  # fmt: skip
            if x.family not in _NO_SUM and hit(x.value + y.value):
                return f"{_fmt(x.value, lang)} + {_fmt(y.value, lang)} = {_fmt(x.value + y.value, lang)}", [x.ev, y.ev]
    for x in same:
        if x.family and not x.family.startswith("cur:"):
            continue  # a rate applies to an amount (or a bare number of a table), never to °C or people
        for p in pct:
            if not p.rate or p.ev != x.ev or not pair_ok(x, p):
                continue
            cands = [(x.value * p.value / 100, f"{_fmt(x.value, lang)} {times} {_fmt(p.value, lang)} %"),
                     (x.value * (1 + p.value / 100), f"{_fmt(x.value, lang)} {times} (1 + {_fmt(p.value, lang)} %)"),
                     (x.value / (1 + p.value / 100), f"{_fmt(x.value, lang)} / (1 + {_fmt(p.value, lang)} %)")]
            if p.cut:  # « remise : 8 % »: the rate applied downwards
                cands.append((x.value * (1 - p.value / 100), f"{_fmt(x.value, lang)} {times} (1 {minus} "
                                                             f"{_fmt(p.value, lang)} %)"))  # fmt: skip
            for out, formula in cands:
                if hit(out):
                    return f"{formula} = {_fmt(out, lang)}", [x.ev, p.ev]
    # a total: every number of one result with the answer's unit, added up (a column, the lines of an invoice)
    if not short:
        by_ev: dict[int, list[float]] = {}
        for x in same:
            if not x.total:
                by_ev.setdefault(x.ev, []).append(x.value)
        for i, vals in by_ev.items():
            if 3 <= len(vals) <= 40 and hit(sum(vals)):
                shown = " + ".join(_fmt(v, lang) for v in vals[:6]) + (" + …" if len(vals) > 6 else "")
                return f"{shown} = {_fmt(sum(vals), lang)}", [i]
    return None


def _answer_pair(text: str, a: Figure, figs: list[Figure], items: list[dict],
                 lang: str) -> tuple[str, int, int] | None:  # fmt: skip
    """(formula, indexes of both operands) when ``a`` is the difference or the sum of two figures written before it in
    the same sentence of the answer, both found in the results, with the same unit (« B : 3 950 € HT, contre
    4 280 € pour A, soit 330 € d'écart »). Both operands are checked, so the result is only arithmetic."""
    if a.value is None or not _family(a) and a.digits <= 2:
        return None
    fa = _family(a)
    start = max((m.end() for m in _SENTENCE_END.finditer(text, 0, a.start)), default=0)
    ops = [(k, f) for k, f in enumerate(figs[: len(items)])
           if f.start >= start and items[k]["status"] == "found" and f.value is not None
           and f.kind not in ("date", "month", "year", "time") and _family(f) == fa]  # fmt: skip
    av = abs(a.value) * a.scale
    tol = _tolerance(a) * a.scale + 1e-9 * max(1.0, av)
    for i, (k, x) in enumerate(ops):
        for j, y in ops[i + 1 :]:
            xv, yv = x.value * x.scale, y.value * y.scale
            if xv == yv:
                continue
            hi, lo = max(xv, yv), min(xv, yv)
            if abs(hi - lo - av) <= tol:
                return f"{_fmt(hi, lang)} − {_fmt(lo, lang)} = {_fmt(hi - lo, lang)}", k, j
            if fa not in _NO_SUM and abs(xv + yv - av) <= tol:
                return f"{_fmt(xv, lang)} + {_fmt(yv, lang)} = {_fmt(xv + yv, lang)}", k, j
    return None


def _written_calc(text: str, f: Figure, lang: str) -> str:
    """« a × b = c » written in the answer just before the figure c, when Bird's own arithmetic gives c (the same
    reading as Mode Réflexion's calculation check, reflexion.calc_errors): the expression, or ""."""
    from birds.harness import reflexion as R

    head = text[max(0, f.start - 160) : f.start].replace("−", "-").replace("–", "-")
    head = re.sub(r"\*\*|__", "", head)
    m = _CALC_BEFORE.search(head)
    if not m or f.value is None:
        return ""
    expr = m.group("expr").strip()
    if re.search(r"(?:[*^/×÷+]|\d\s*-|\d\s+x)\s*$", head[: m.start()]):
        return ""  # the expression starts with an operation it cannot read
    py = R._python(expr, lang)
    if py is None:
        return ""
    try:
        import ast

        right = R._eval(ast.parse(py, mode="eval"))
    except (ValueError, SyntaxError, ZeroDivisionError, TypeError, RecursionError):
        return ""
    if f.kind == "percent" and not re.search(r"[×*]\s*100\s*\)?\s*$", expr):
        right *= 100
    shown = abs(f.value) * f.scale
    tol = max(0.5 * 10 ** (-f.decimals) * f.scale + 1e-9, abs(right) * 0.001)
    return f"{' '.join(expr.split())} = {f.raw}" if abs(abs(right) - shown) <= tol else ""


def _calc_before():
    from birds.harness import reflexion as R

    return re.compile(rf"(?P<expr>\(?{R._NUM}{R._UNIT}(?:{R._OP}\(?{R._NUM}{R._UNIT}\)?){{1,6}})\s*=\s*$")


_CALC_BEFORE = _calc_before()

_ORIGIN_RANK = {"calc": 0, "table": 1, "file": 2, "tool": 3, "request": 4, "conversation": 5}


def reconcile(text: str, evidence: list[Evidence], lang: str = "fr", *, today: date | None = None,
              figures: list[Figure] | None = None) -> dict:  # fmt: skip
    """Each figure of ``text`` with its status and origin. Returns::

        {"total", "found", "computed", "known", "unverified", "checked", "items": [{raw, start, end, kind, status,
         origin, label, tool, source, license, url, n, page, line, formula}]}

    ``checked`` = found + computed + unverified (a « known » date is not counted either way)."""
    today = today or date.today()
    figs = figures if figures is not None else extract(text, lang)
    order = sorted(range(len(evidence)), key=lambda i: _ORIGIN_RANK.get(evidence[i].origin, 9))
    pool = None
    items = []
    for f in figs:
        item = {"raw": f.raw, "start": f.start, "end": f.end, "kind": f.kind, "status": "unverified"}
        hit = None
        for i in order:
            ev = evidence[i]
            for e in ev.figures():
                ok = _date_match(f, e) if f.kind in ("date", "month", "year", "time") else (
                    e.kind not in ("date", "month", "year", "time") and _direct(f, e))
                if ok == "rounded" and f.digits <= 2 and not _same_subject(text, f, ev, e):
                    ok = False
                if f.kind == "year" and not ok and e.kind in ("number",) and e.value == f.value:
                    ok = True
                if ok:
                    hit = (i, e)
                    break
            if hit:
                break
        if hit:
            i, e = hit
            ev = evidence[i]
            item.update(status="found", **_where(ev, e))
        elif f.kind not in ("date", "month", "year", "time"):
            if pool is None:
                pool = _ops([evidence[i] for i in order])
            got = _derive(f, pool, lang)
            if got:
                formula, idx = got
                ev = evidence[order[idx[0]]]
                item.update(status="computed", formula=formula, **_where(ev, None))
        if item["status"] == "unverified" and f.kind not in ("date", "month", "year", "time"):
            gap = _answer_pair(text, f, figs, items, lang)
            if gap:  # « 3 950 € HT, contre 4 280 € HT pour A, soit 330 € d'écart »: two figures found, one sentence
                formula, k, j = gap
                item.update(status="computed", formula=formula,
                            **{key: items[k][key] for key in ("origin", "tool", "source", "license", "url", "n")
                               if key in items[k]})  # fmt: skip
                item["label"] = " + ".join(dict.fromkeys(x for x in (items[k].get("label"), items[j].get("label"))
                                                         if x))[:80]  # fmt: skip
        if item["status"] == "unverified" and f.kind not in ("date", "month", "year", "time"):
            written = _written_calc(text, f, lang)
            if written:  # « 14,90 € × 24 = 357,60 € »: the answer's own calculation, done again here and right
                item.update(status="computed", formula=written, origin="answer",
                            label="Calcul écrit dans la réponse" if lang != "en" else "Calculation in the answer")
        if item["status"] == "unverified" and f.kind in ("date", "month", "year") and f.iso:
            y = int(f.iso[:4]) if f.iso[:4].isdigit() else None
            if y is not None and y <= today.year - 2:
                item["status"] = "known"
        items.append(item)
    counts = {k: sum(1 for i in items if i["status"] == k) for k in ("found", "computed", "known", "unverified")}
    return {"total": len(items), **counts, "checked": counts["found"] + counts["computed"] + counts["unverified"],
            "items": items}  # fmt: skip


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
            ev.label = str(s.get("title") or m.group(2) or ev.label)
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
        out.append(Evidence(text, origin="request", label="Votre message" if lg == "fr" else "Your message"))
        earlier = "\n".join(str(m.get("content") or "") for m in messages[:last_user] if m.get("role") == "user")
        if earlier.strip():
            out.append(Evidence(earlier, origin="conversation",
                                label="Plus haut dans l'échange" if lg == "fr" else "Earlier in the conversation"))
    return out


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
    report["items"] = report["items"][:80]
    report["v"] = 1
    return report


__all__ = ["REPAIR_LEVELS", "Evidence", "Figure", "check", "enabled", "evidence_of", "extract", "has_evidence",
           "line_at", "page_at", "reconcile", "repair_nudge", "unmatched"]  # fmt: skip
