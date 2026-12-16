"""Typing and profiling the columns of a table: what the data card shows, what the queries and suggestions use.

Types: ``number`` (with ``unit`` « € », « % », « h »…), ``date`` (with the ``grain`` the cells are written at),
``category``, ``bool``, ``id`` and ``text``. Each column also gets a role: ``measure`` (numbers to add up or
average), ``time``, ``dimension`` (categories to group by) or ``key`` (identifiers, free text).
"""

from __future__ import annotations

import datetime as dt
import math
import re
import statistics
from collections import Counter
from dataclasses import dataclass, field

from birds.harness.analysis.cells import (
    MONTHS,
    as_float,
    bool_column,
    date_order,
    is_gap,
    number_style,
    parse_bool,
    parse_date,
    parse_number,
    plain,
    unit_numbers,
)
from birds.harness.analysis.table import Table

HIST_BINS = 12
_ID_NAME = re.compile(r"^(?:id|code|ref|reference|n|no|num|numero|siren|siret|iban|e-?mail|mail|tel|telephone|"
                      r"uuid|matricule|sku|ean)\b|\b(?:id|n°|no|ref|code)$", re.I)  # fmt: skip
_YEAR_NAME = re.compile(r"\b(?:annee|annees|year|years|an|exercice|millesime)\b")
_MONTH_ONLY = set(MONTHS)
_COUNT_NAME = re.compile(r"\b(?:nombre|nb|qte|quantite|quantity|qty|volume|unites|units|count|effectif)\b")


@dataclass
class Column:
    name: str
    type: str
    values: list  # float | datetime | str | bool | None, one per row
    unit: str = ""
    grain: str = ""  # date columns: day / month / quarter / year
    order: list[str] = field(default_factory=list)  # categories with a natural order (month names)
    decimal: str = ","
    duration: bool = False  # hours read from « 1:25 », « 1h25 » (unit « h »): shown « 1 h 25 », added up
    clock: bool = False  # times of day (« 08:15 » under « Heure Départ »): text, never a dimension of an analysis
    cumulative: bool = False  # a running total (« Total cumulé 123:45 »): never added up row by row
    merged: dict = field(default_factory=dict)  # {« Lyon »: [« LYON », « lyon »]}: spellings read as one group
    sheet: str = ""  # a column looked up in another sheet of the workbook (« Direction », sheet « Services »)
    derived: bool = False  # computed by Bird from two columns of the file (« Montant (Quantité × Prix unitaire) »)

    @property
    def role(self) -> str:
        if self.type == "number":
            return "measure"
        if self.type == "date":
            return "time"
        if self.type in ("category", "bool"):
            return "dimension"
        return "key"


@dataclass
class Frame:
    name: str
    columns: list[Column]
    n: int
    meta: dict
    others: list = field(default_factory=list)  # the other sheets of the workbook, as frames (budget beside actuals)

    def col(self, name: str) -> Column:
        for c in self.columns:
            if c.name == name:
                return c
        raise KeyError(name)

    def by_role(self, role: str) -> list[Column]:
        return [c for c in self.columns if c.role == role]


def _month_word(v) -> str | None:
    s = plain(v).rstrip(".") if isinstance(v, str) else ""
    return s if s in _MONTH_ONLY else None


def type_column(name: str, raw: list, force_clock: bool = False) -> Column:
    filled = [v for v in raw if not is_gap(v)]
    n = len(filled)
    texts = [v for v in filled if isinstance(v, str)]
    if not n:
        return Column(name, "text", [None] * len(raw))
    pname = plain(name)
    # dates first: real datetimes (Excel) or text that reads as dates
    order = date_order(texts)
    dates, grains = [], Counter()
    for v in raw:
        if is_gap(v):
            dates.append(None)
            continue
        try:
            d, g = parse_date(v, order)
            dates.append(d)
            grains[g] += 1
        except ValueError:
            dates.append(None)
    ok_dates = sum(d is not None for d in dates)
    if ok_dates >= max(1, 0.9 * n) and not all(isinstance(v, int | float) for v in filled):
        grain = grains.most_common(1)[0][0] if grains else "day"
        return Column(name, "date", dates, grain=grain)
    hours = _durations(pname, raw, filled, force_clock)
    if isinstance(hours, list):
        return Column(name, "number", hours, unit="h", duration=True)
    clock = hours == "clock"  # « Heure Départ 08:15 »: kept as written, never a group to rank or a share
    if bool_column(texts) and len(texts) == n:
        return Column(name, "bool", [None if is_gap(v) else parse_bool(v) for v in raw])
    months = [_month_word(v) for v in filled]
    if all(months) and len(set(months)) >= 2:
        values = [None if is_gap(v) else str(v).strip() for v in raw]
        seen = sorted({str(v).strip() for v in filled}, key=lambda s: MONTHS[_month_word(s)])
        return Column(name, "category", values, order=seen)
    style = number_style(texts)
    nums, units = [], Counter()
    for v in raw:
        if is_gap(v):
            nums.append(None)
            continue
        try:
            x, u = parse_number(v, style)
            nums.append(None if x is None else float(x))
            if u:
                units[u] += 1
        except ValueError:
            nums.append(None)
    ok_nums = sum(x is not None for x in nums)
    distinct = len({str(v) for v in filled})
    if ok_nums >= max(1, 0.9 * n):
        ints = all(x is None or x.is_integer() for x in nums)
        if ints and _YEAR_NAME.search(pname) and all(1900 <= x <= 2100 for x in nums if x is not None):
            return Column(name, "date", [None if x is None else dt.datetime(int(x), 1, 1) for x in nums],
                          grain="year")  # fmt: skip
        if ints and (_ID_NAME.search(pname) or (distinct == n and n >= 20 and _sequential(nums))):
            return Column(name, "id", [None if is_gap(v) else _id_text(v) for v in raw])
        unit = units.most_common(1)[0][0] if units else _unit_from_name(name)
        return Column(name, "number", nums, unit=unit, decimal=style)
    suffixed = unit_numbers(raw, style)  # « 1026 hPa », « 4 °C », « 0,6 mm »: a number and always the same unit
    if suffixed is not None:
        return Column(name, "number", suffixed[0], unit=suffixed[1], decimal=style)
    values = [None if is_gap(v) else " ".join(str(v).split()) for v in raw]
    if _ID_NAME.search(pname) or (distinct == n and n >= 20 and all(len(str(v)) <= 24 for v in filled)):
        return Column(name, "id", values, clock=clock)
    avg = sum(len(str(v)) for v in filled) / n
    if avg <= 40 and (distinct <= 30 or distinct <= 0.5 * n):
        values, merged = _one_spelling(values)
        return Column(name, "category", values, clock=clock, merged=merged)
    return Column(name, "text", values, clock=clock)


def _one_spelling(values: list) -> tuple[list, dict]:
    """« LYON », « lyon » and « Lyon » are one group, written the way most rows write it (the first one on a tie):
    spellings that differ only by case, accents or spaces. Returns the values and {spelling kept: [the others]},
    which the answer states (« libellés regroupés »). Codes of one or two letters are left as written."""
    seen: dict[str, Counter] = {}
    for v in values:
        if v is not None and len(v) >= 3:
            seen.setdefault(plain(v), Counter())[v] += 1
    keep = {k: max(c, key=lambda s: (c[s], s[:1].isupper() and not s.isupper(), -list(c).index(s)))
            for k, c in seen.items() if len(c) > 1}  # fmt: skip
    if not keep:
        return values, {}
    merged = {keep[k]: sorted(s for s in seen[k] if s != keep[k]) for k in keep}
    return [keep.get(plain(v), v) if v is not None and len(v) >= 3 else v for v in values], merged


# a time of day (« Heure Départ 08:15 », « Début », « Fin ») is not a duration to add up; « Temps », « Durée »,
# « Heures de vol », « Total » are, and a header that says neither (« Nuit », « IFR », « CDB » in a logbook) holding
# « 1:25 » is a duration too, unless its values read as times of day (« OFF 08:15 », « ON 17:40 », see _clockish)
_CLOCK_NAME = re.compile(r"\b(?:heure|hour|horaire|clock|depart|departure|arrivee|arrival|debut|fin|start|end|"
                         r"decollage|takeoff|take-off|landing|atterr|atterrissage|rdv|rendez-vous|ouverture|"
                         r"fermeture|off|on|out|in|bloc\s+(?:off|on)|block\s+(?:off|on|out|in)|utc|lt|tu)\b")  # fmt: skip
_DURATION_NAME = re.compile(r"\b(?:duree|durees|duration|temps|heures|hours|total|totale|cumul|elapsed|"
                            r"time\s+(?:total|spent)|(?:total|flight|block|night|duty)\s+time)\b")  # fmt: skip
# decimal hours (« 1,42 ») are hours only under a header that says so (« Total » alone may be euros)
_HOURS_NAME = re.compile(r"\b(?:duree|durees|duration|temps|heures|hours|hrs|elapsed|"
                         r"(?:flight|block|night|duty|ifr|pic|dual)\s+time|time\s+spent)\b")  # fmt: skip
# « 42:15 » under « Chrono », « Allure », « Score »: minutes:seconds or a score, never hours
_MINSEC_NAME = re.compile(r"\b(?:chrono|chronometre|allure|pace|score|scores|resultat|result|lap|tour|split|"
                          r"min\s*/\s*km|minutes?|secondes?|seconds?|mm:ss|ratio|format)\b")  # fmt: skip
_MONEY = re.compile(r"[€$£]|\b(?:eur|euros?|ht|ttc|prix|price|montant|amount|cout|cost)\b")


def _clockish(hours: list) -> bool:
    """Values that read as times of day, not durations: all under 24 h and most of the day covered (a median past
    10 h, or a quarter of them past noon). « 1:25 », « 0:45 », a 7 h 30 working day are durations."""
    xs = [x for x in hours if x is not None]
    if len(xs) < 3 or max(xs) >= 24 or min(xs) < 0:
        return False
    return statistics.median(xs) >= 10 or sum(x >= 12 for x in xs) >= 0.25 * len(xs)


def _durations(pname: str, raw: list, filled: list, force_clock: bool = False) -> list | str | None:
    """Hours per row when the column holds durations (« 1:25 », « 1h25 », « 45 min »; bare numbers beside them are
    hours: « 7,5 » next to « 7h30 »; only bare decimals under « Temps de vol », « Heures »), « clock » for times of
    day (text, never summed), else None."""
    from birds.harness.analysis.cells import parse_duration

    if _MINSEC_NAME.search(pname):
        return None
    texts = [v for v in filled if isinstance(v, str)]
    explicit = bare = 0
    out: list = []
    for v in raw:
        if is_gap(v):
            out.append(None)
            continue
        try:
            out.append(parse_duration(v))
            explicit += 1
            continue
        except ValueError:
            pass
        x = as_float(v)
        if x is None:
            return None
        out.append(x)
        bare += 1
    n = len(filled)
    if not n or explicit + bare < 0.9 * n:
        return None
    if force_clock and explicit:
        return "clock"
    if explicit < max(1, 0.3 * n):
        # « Temps de vol 1,42 », « Heures 7,5 »: decimal hours, said by the header, each row within a day
        xs = [x for x in out if x is not None]
        named = _HOURS_NAME.search(pname) and not _MONEY.search(pname)
        if not (named and texts and xs and min(xs) >= 0 and sum(x <= 24 for x in xs) >= 0.95 * len(xs)):
            return None
        if not any(not float(x).is_integer() for x in xs):
            return None  # « Heures 8, 7, 8 »: counts as well as hours, left a plain number
        return out
    over_a_day = any(x is not None and x >= 24 for x in out)
    if not _DURATION_NAME.search(pname) and not over_a_day and (_CLOCK_NAME.search(pname) or _clockish(out)):
        return "clock"
    return out


def _sequential(nums: list) -> bool:
    xs = [x for x in nums if x is not None]
    # a row number: 0, 1, 2… or 1, 2, 3… (« Montant » 10, 11, 12… is a measure that happens to grow by one)
    return len(xs) >= 20 and xs[0] in (0, 1) and all(b - a == 1 for a, b in zip(xs, xs[1:], strict=False))


def _id_text(v) -> str:
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def _unit_from_name(name: str) -> str:
    """« CA (k€) », « Montant HT € », « Taux % »: the unit written in the header."""
    m = re.search(r"\(([^)]{1,6})\)\s*$|\[([^\]]{1,6})\]\s*$", name)
    u = (m.group(1) or m.group(2)).strip() if m else ""
    if u:
        return u
    low = name.lower()
    if "€" in low or re.search(r"\beur(os?)?\b", low):
        return "€"
    if "%" in low or re.search(r"\b(taux|pourcentage|part|percent)\b", plain(name)):
        return "%" if "%" in low or "pourcentage" in plain(name) or "percent" in plain(name) else ""
    return ""


def frame_of(table: Table) -> Frame:
    cols, raws = [], []
    for j, name in enumerate(table.columns):
        raw = [r[j] if j < len(r) else None for r in table.rows]
        raws.append(raw)
        cols.append(type_column(name, raw))
    for j in _clock_pairs(cols):  # « OFF 08:15 », « ON 09:40 » beside « Durée 1:25 »: times of day
        cols[j] = type_column(cols[j].name, raws[j], force_clock=True)
    _mark_running_totals(cols)
    for j, unit in (table.meta.get("units") or {}).items():  # « # ##0,00 € »: the unit of an Excel number format
        if j < len(cols) and cols[j].type == "number" and not cols[j].unit:
            cols[j].unit = unit
    f = Frame(table.name, cols, len(table.rows), {k: v for k, v in table.meta.items() if k not in ("others", "units")})
    f.others = [frame_of(t) for t in table.meta.get("others") or []]
    _join_lookups(f)
    _derive_amount(f)
    return f


_QUANTITY = re.compile(r"(?:quantites?|qtes?|qty|quantity|quantities|units?|unites?)(?: (?:vendues?|commandees?|sold|"
                       r"ordered))?")
_UNIT_PRICE = re.compile(r"(?:prix unitaire|prix de vente unitaire|p\.? ?u\.?|unit price|price per unit)"
                         r"(?: ht| hors taxes?| excl\.? tax| net)?")
# what makes quantity × unit price NOT the amount of the row: an amount already there, a discount, a tax or a
# shipping cost to apply, another price to choose from
_AMOUNT_NAME = re.compile(r"\b(?:ca|chiffre|ventes?|montant|revenue|sales|total|totaux|sous|subtotal|turnover|"
                          r"recettes?|amount|cout|cost|marge|margin|ht|ttc|net|remises?|rabais|reduction|discount|"
                          r"tva|vat|tax|taxes?|frais|port|shipping|prix|price|tarif)\b")
_CURRENCY_NAME = re.compile(r"\b(?:devises?|currency|currencies|monnaies?)\b")


def _bare(name: str) -> str:
    """« Prix unitaire (€) » → « prix unitaire »."""
    return " ".join(re.sub(r"\([^)]*\)|[€$£%]", " ", plain(name)).split())


def _derive_amount(f: Frame) -> None:
    """An order file with a quantity and a unit price but no amount column (« Quantité », « Prix unitaire »): the
    amount of each row is their product, added as a column whose name says how it is computed and marked
    ``derived`` (the card and the note say « calculé »; the file keeps its own columns). Without it « chiffre
    d'affaires par région » could only be answered on the quantity (production, 16/12/2026: 761 units given as the
    revenue). Never a guess: exactly a sold quantity and a UNIT price by their names (not « Stock », « Nombre de
    salariés », « Prix total », « Prix moyen »), no other amount, price, discount, tax or cost column, one
    currency."""
    nums = [c for c in f.columns if c.type == "number" and not c.cumulative]
    qty = [c for c in nums if _QUANTITY.fullmatch(_bare(c.name))]
    price = [c for c in nums if c not in qty and _UNIT_PRICE.fullmatch(_bare(c.name))]
    if len(qty) != 1 or len(price) != 1 or len(f.columns) >= 60:
        return
    q, p = qty[0], price[0]
    others = [c for c in f.columns if c is not q and c is not p]
    if any(_AMOUNT_NAME.search(_bare(c.name)) for c in others) or q.unit in ("%", "h", "€", "$", "£"):
        return
    for c in others:  # several currencies: the products cannot be added up
        if _CURRENCY_NAME.search(_bare(c.name)) and len({str(v).strip().upper() for v in c.values if v not in (None, "")}) > 1:
            return
    values = [round(a * b, 6) if isinstance(a, int | float) and isinstance(b, int | float) else None
              for a, b in zip(q.values, p.values, strict=True)]
    if sum(v is not None for v in values) < 2:
        return
    english = bool(re.search(r"quantit(?:y|ies)|qty|units?", plain(q.name))) and not re.search(r"prix", plain(p.name))
    name = f"{'Amount' if english else 'Montant'} ({q.name} × {p.name})"
    f.columns.append(Column(name, "number", values, unit=p.unit or "", decimal=p.decimal, derived=True))


def _join_lookups(f: Frame) -> None:
    """A workbook's reference sheet (« Services »: Service, Direction, Responsable) read beside the main table: when
    one of its columns has the header of a main column, holds each value once and covers the main column's values,
    its other category columns are added to the main table, looked up row by row (« Direction », from the sheet
    « Services »). A star schema only: one key column, never a guess on a partial match."""
    have = {plain(c.name) for c in f.columns}
    for o in f.others:
        for key in o.columns:
            main = next((c for c in f.columns if plain(c.name) == plain(key.name) and c.type in ("category", "id")),
                        None)  # fmt: skip
            if main is None or key.type not in ("category", "id", "text"):
                continue
            index = {plain(v): i for i, v in enumerate(key.values) if v is not None}
            filled = [v for v in key.values if v is not None]
            wanted = {plain(v) for v in main.values if v is not None}
            if len(index) != len(filled) or not wanted or len(wanted - set(index)) > 0.1 * len(wanted):
                continue
            for c in o.columns:
                if c is key or c.type not in ("category", "bool", "text", "id") or plain(c.name) in have or \
                        len(f.columns) >= 60:  # fmt: skip
                    continue
                vals = [c.values[index[plain(v)]] if v is not None and plain(v) in index else None for v in main.values]
                kind = "category" if c.type in ("text", "id") and len({x for x in vals if x is not None}) <= 30 \
                    else c.type  # fmt: skip
                f.columns.append(Column(c.name, kind, vals, sheet=str(o.meta.get("sheet") or o.name),
                                        merged=dict(c.merged)))  # fmt: skip
                have.add(plain(c.name))
            break


def _clock_pairs(cols: list[Column]) -> set[int]:
    """Indexes of hour columns A, B (named neither as a duration nor a time) where B − A is, row by row, another hour
    column C (to the minute, past midnight too): A and B are a departure and an arrival time, C the flight time."""
    hours = [j for j, c in enumerate(cols) if c.duration]
    free = [j for j in hours if not _DURATION_NAME.search(plain(cols[j].name))]
    out: set[int] = set()
    for a in free:
        for b in free:
            if a == b or a in out or b in out:
                continue
            for k in hours:
                if k in (a, b):
                    continue
                va, vb, vc = cols[a].values, cols[b].values, cols[k].values
                trio = [(x, y, z) for x, y, z in zip(va, vb, vc, strict=False)
                        if x is not None and y is not None and z]  # fmt: skip
                if len(trio) < 3:
                    continue
                ok = sum(abs(((y - x) % 24) - z) <= 2 / 60 for x, y, z in trio)
                if ok >= 0.8 * len(trio):
                    out |= {a, b}
                    break
    return out


def _mark_running_totals(cols: list[Column]) -> None:
    """A column that only grows, row after row (in date order when there is a date), and ends far above its typical
    value is a running total (« Total cumulé », « Heures totales » carried forward): summing it means nothing."""
    when = next((c.values for c in cols if c.type == "date"), None)
    for c in cols:
        if c.type != "number" or not (c.unit == "h" or re.search(r"\bcumul|running|carried|report", plain(c.name))):
            continue
        idx = [i for i, v in enumerate(c.values) if v is not None]
        if len(idx) < 6:
            continue
        if when is not None and all(when[i] is not None for i in idx):
            idx.sort(key=lambda i: when[i])
        xs = [c.values[i] for i in idx]
        ups = sum(b >= a for a, b in zip(xs, xs[1:], strict=False))
        if ups >= 0.95 * (len(xs) - 1) and xs[-1] > 0 and xs[-1] >= 3 * statistics.median(xs[: max(1, len(xs) // 4)]) \
                and len(set(xs)) >= 0.8 * len(xs) and xs[-1] - xs[0] > 0:  # fmt: skip
            c.cumulative = True


# ---------------------------------------------------------------- statistics


def _r(x: float | None, digits: int = 4) -> float | int | None:
    if x is None or not math.isfinite(x):
        return None
    x = round(x, digits)
    return int(x) if x.is_integer() and abs(x) < 2**53 else x


def quantile(xs: list[float], q: float) -> float:
    s = sorted(xs)
    if not s:
        return math.nan
    pos = (len(s) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def histogram(xs: list[float], bins: int = HIST_BINS) -> tuple[list[int], float, float]:
    lo, hi = min(xs), max(xs)
    if hi == lo:
        return [len(xs)], lo, hi
    counts = [0] * bins
    w = (hi - lo) / bins
    for x in xs:
        counts[min(bins - 1, int((x - lo) / w))] += 1
    return counts, lo, hi


def number_stats(xs: list[float]) -> dict:
    if not xs:
        return {}
    q1, q3 = quantile(xs, 0.25), quantile(xs, 0.75)
    iqr = q3 - q1
    lo_f, hi_f = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    out_lo = [x for x in xs if x < lo_f] if iqr > 0 else []
    out_hi = [x for x in xs if x > hi_f] if iqr > 0 else []
    return {
        "min": _r(min(xs)),
        "max": _r(max(xs)),
        "mean": _r(statistics.fmean(xs)),
        "median": _r(statistics.median(xs)),
        "sum": _r(math.fsum(xs)),
        "std": _r(statistics.pstdev(xs)) if len(xs) > 1 else 0,
        "q1": _r(q1),
        "q3": _r(q3),
        "outliers": {
            "n": len(out_lo) + len(out_hi),
            "low": [_r(x) for x in sorted(out_lo)[:3]],
            "high": [_r(x) for x in sorted(out_hi)[-3:]],
        },  # fmt: skip
        "negative": sum(x < 0 for x in xs),
    }


def _period_key(d: dt.datetime, grain: str) -> dt.datetime:
    if grain == "year":
        return dt.datetime(d.year, 1, 1)
    if grain == "quarter":
        return dt.datetime(d.year, 3 * ((d.month - 1) // 3) + 1, 1)
    if grain == "half":
        return dt.datetime(d.year, 1 if d.month <= 6 else 7, 1)
    if grain == "month":
        return dt.datetime(d.year, d.month, 1)
    if grain == "week":
        return dt.datetime.combine((d - dt.timedelta(days=d.weekday())).date(), dt.time())
    return dt.datetime(d.year, d.month, d.day)


def best_grain(dates: list[dt.datetime], cell_grain: str = "day") -> str:
    """The resample grain that gives a readable series: months for one to three years of daily data, etc."""
    if not dates:
        return "month"
    span = (max(dates) - min(dates)).days
    rank = {"day": 0, "week": 1, "month": 2, "quarter": 3, "year": 4}
    want = "day" if span <= 45 else "week" if span <= 120 else "month" if span <= 1100 else \
        "quarter" if span <= 2600 else "year"  # fmt: skip
    return want if rank[want] >= rank.get(cell_grain, 0) else cell_grain


def profile_column(c: Column, n: int) -> dict:
    filled = [v for v in c.values if v is not None]
    out = {"name": c.name, "type": c.type, "role": c.role, "unit": c.unit, "count": len(filled),
           "missing": n - len(filled), "distinct": len({str(v) for v in filled})}  # fmt: skip
    if c.type == "number" and filled:
        st = number_stats(filled)
        out["stats"] = st
        counts, lo, hi = histogram(filled)
        out["hist"] = counts
        out["range"] = [_r(lo), _r(hi)]
        out["integer"] = all(float(x).is_integer() for x in filled)
    elif c.type == "date" and filled:
        lo, hi = min(filled), max(filled)
        grain = best_grain(filled, c.grain)
        buckets = Counter(_period_key(d, grain) for d in filled)
        keys = sorted(buckets)
        out["span"] = {"start": lo.isoformat()[:10], "end": hi.isoformat()[:10], "days": (hi - lo).days,
                       "grain": c.grain, "resample": grain, "periods": len(keys)}  # fmt: skip
        out["spark"] = [buckets[k] for k in keys][-48:]
    elif c.type in ("category", "bool", "id", "text") and filled:
        counter = Counter(str(v) for v in filled)
        top = counter.most_common(6)
        out["top"] = [[k, v] for k, v in top]
        out["other"] = len(filled) - sum(v for _, v in top)
        if c.type == "text":
            out["avg_len"] = _r(sum(len(str(v)) for v in filled) / len(filled), 1)
    if c.order:
        out["order"] = c.order
    if c.duration:
        out["duration"] = True
    if c.clock:
        out["clock"] = True
    return out


def profile_table(table_or_frame) -> dict:
    """The JSON-safe profile of a table: rows × columns, one entry per column, notes about how it was read."""
    f = table_or_frame if isinstance(table_or_frame, Frame) else frame_of(table_or_frame)
    # a column Bird computed from two others (_derive_amount) is said as such and never counted as the file's
    cols = [{**profile_column(c, f.n), **({"derived": True} if c.derived else {})} for c in f.columns]
    missing = sum(c["missing"] for c in cols)
    meta = {k: v for k, v in f.meta.items() if k != "total_cells"}
    return {
        "name": f.name,
        "rows": f.n,
        "cols": sum(not c.derived for c in f.columns),
        "columns": cols,
        "missing": missing,
        "complete": _r(1 - missing / max(1, f.n * len(cols)), 4),
        "meta": meta,
    }


def numeric(c: Column) -> list[float]:
    return [v for v in c.values if isinstance(v, float)]


__all__ = ["Column", "Frame", "as_float", "best_grain", "frame_of", "profile_table", "quantile", "type_column"]
