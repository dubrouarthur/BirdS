"""A tiny, safe query over a profiled table: filter, group by a category or a period, aggregate, sort, top-n, pivot,
year-over-year comparison and correlation. A query is plain JSON (never code); every column it names must exist and
every operation is from a fixed list, so a question can be turned into one without any risk.

    {"op": "aggregate", "measure": "CA", "agg": "sum", "by": "Région", "sort": "desc", "top": 5}
    {"op": "aggregate", "measure": "CA", "agg": "mean", "time": "Date", "period": "month"}
    {"op": "compare", "measure": "CA", "time": "Date", "years": [2024, 2025], "by": "Produit"}
    {"op": "corr", "x": "Prix", "y": "Volume"}
    {"op": "aggregate", "measure": "CA", "agg": "sum", "time": "Date", "period": "month", "window": 3, "change": true}
    {"op": "aggregate", "measures": ["Temps Nuit", "Temps IFR", "Temps CDB"], "agg": "sum"}

``measures`` (2 to 12 numeric columns of the same unit, no group) gives one row per column: the hours of a logbook
split into night, IFR, pilot in command… side by side.

``window`` adds a moving average over that many periods, ``change`` the percent change from the previous period,
``cumulative`` the running total (all three on a time series without pivot). More (``query_more.py``):

    {"op": "aggregate", "measure": "CA", "agg": "sum", "by": "Produit", "per": "Région", "top": 2}   top 2 per region
    {"op": "aggregate", "measure": "CA", "agg": "sum", "by": "Client", "rank": true}                rank, ties shared
    {"op": "aggregate", "agg": "count", "share": true, "filters": [{"col": "Temps", "op": "lt", "value": 100}]}
    {"op": "aggregate", "measure": "Montant", "agg": "sum", "by": "Service", "against": "Budget annuel"}
    {"op": "compare", "measure": "CA", "time": "Date", "spans": ["2024-T1", "2025-T1"]}
    {"op": "outliers", "measure": "Salaire"}        Tukey's rule, the rows listed
    {"op": "rows", "measure": "Salaire", "sort": "desc", "top": 5}      the 5 rows with the highest value

Filters also read a quarter, a month, a half-year (``{"col": "Date", "op": "quarter", "value": 2}``) and « the last
n months » of the file (``"op": "last", "value": 3``). The model writes such a query as structured output
(``planner.py``); the harness checks it here and computes it: no code from the model is ever run. Every result says
how it was computed (``method``) and on how many rows (``n`` kept by the filters, ``n_used`` with a value).
"""

from __future__ import annotations

import datetime as dt
import math
import statistics
from collections import defaultdict

from birds.harness.analysis.cells import fmt_period, plain
from birds.harness.analysis.profile import Column, Frame, _period_key, _r, best_grain

AGGS = ("sum", "mean", "median", "count", "min", "max", "distinct")
OPS = ("aggregate", "compare", "corr", "describe", "outliers", "rows")
FILTER_OPS = ("eq", "ne", "gt", "ge", "lt", "le", "in", "contains", "year", "between", "quarter", "month", "half",
              "last")  # fmt: skip
PERIODS = ("day", "week", "month", "quarter", "half", "year", "weekday")
LAST_UNITS = ("day", "week", "month", "year")
MAX_GROUPS = 60
MAX_TOP = 50
MAX_WINDOW = 24
_AGG_FR = {"sum": "Total", "mean": "Moyenne", "median": "Médiane", "count": "Nombre", "min": "Minimum",
           "max": "Maximum", "distinct": "Nombre distinct"}  # fmt: skip
_AGG_EN = {"sum": "Total", "mean": "Average", "median": "Median", "count": "Count", "min": "Minimum",
           "max": "Maximum", "distinct": "Distinct count"}  # fmt: skip
_PERIOD_FR = {"day": "jour", "week": "semaine", "month": "mois", "quarter": "trimestre", "year": "année",
              "half": "semestre", "weekday": "jour de la semaine"}  # fmt: skip
_PERIOD_EN = {"day": "day", "week": "week", "month": "month", "quarter": "quarter", "year": "year",
              "half": "half-year", "weekday": "weekday"}  # fmt: skip
WEEKDAYS = {"fr": ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"],
            "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]}  # fmt: skip


_TOTAL_WORD = __import__("re").compile(r"\b(?:total|totale|totaux|cumul|sum)\b")
MAX_MEASURES = 12


class QueryError(ValueError):
    pass


def _col(f: Frame, name, kinds: tuple[str, ...] | None = None) -> Column:
    if not isinstance(name, str):
        raise QueryError("a column name is missing")
    for c in f.columns:
        if c.name == name:
            if kinds and c.type not in kinds:
                raise QueryError(f"column '{name}' is {c.type}, expected {' or '.join(kinds)}")
            return c
    key = plain(name)
    for c in f.columns:
        if plain(c.name) == key:
            return _col(f, c.name, kinds)
    raise QueryError(f"unknown column '{name}'. Columns: {', '.join(c.name for c in f.columns)}")


def _match(v, op: str, target) -> bool:
    if v is None:
        return False
    if op == "year":
        return isinstance(v, dt.datetime) and v.year == int(target)
    if op in ("quarter", "month", "half"):
        if not isinstance(v, dt.datetime):
            return False
        return {"quarter": (v.month - 1) // 3 + 1, "month": v.month, "half": 1 if v.month <= 6 else 2}[op] == target
    if op == "last":  # the cut-off date was worked out from the column's latest date (``_rows_kept``)
        return isinstance(v, dt.datetime) and v >= target
    if op == "between":
        lo, hi = target
        return _cmp(v, lo) >= 0 and _cmp(v, hi) <= 0
    if isinstance(v, bool):  # « Cadre = Oui »: a yes / no column, compared as yes / no
        want = _truth(target)
        return want is not None and op in ("eq", "ne") and (v == want) == (op == "eq")
    if op in ("eq", "ne", "in", "contains") and not isinstance(v, float | dt.datetime):
        sv = plain(v)
        if op == "contains":
            return plain(target) in sv
        if op == "in":
            return sv in {plain(t) for t in target}
        return (sv == plain(target)) == (op == "eq")
    c = _cmp(v, target)
    return {"eq": c == 0, "ne": c != 0, "gt": c > 0, "ge": c >= 0, "lt": c < 0, "le": c <= 0}.get(op, False)


def _cmp(v, target) -> int:
    if isinstance(v, dt.datetime):
        if isinstance(target, int | float):
            target = dt.datetime(int(target), 1, 1)
        elif isinstance(target, str):
            target = dt.datetime.fromisoformat(target[:10])
    elif isinstance(v, float):
        target = float(target)
    else:
        v, target = plain(v), plain(target)
    return (v > target) - (v < target)


def _truth(target) -> bool | None:
    if isinstance(target, bool):
        return target
    t = plain(target)
    return True if t in ("oui", "yes", "vrai", "true", "1", "o", "y") else \
        False if t in ("non", "no", "faux", "false", "0", "n") else None  # fmt: skip


_SPAN_WORD = {"quarter": r"(?:t|q)\s*([1-4])", "half": r"(?:s|h)\s*([12])"}


def _filter(f: Frame, flt) -> dict:
    """One filter checked and written the one way the engine reads it. Raises QueryError (never another error: a
    model may send « between » with three values, « month: mars », « gt: "5 000 €" »)."""
    import re

    from birds.harness.analysis.cells import MONTHS

    if not isinstance(flt, dict) or flt.get("op") not in FILTER_OPS:
        raise QueryError("a filter needs {col, op, value} with op in " + ", ".join(FILTER_OPS))
    c = _col(f, flt.get("col"))
    op, value = flt["op"], flt.get("value")
    out = {"col": c.name, "op": op, "value": value}
    if op in ("year", "quarter", "month", "half", "last"):
        if c.type != "date":
            raise QueryError(f"filter '{op}' needs a date column, '{c.name}' is {c.type}")
        if op == "month" and isinstance(value, str) and plain(value).rstrip(".") in MONTHS:
            value = MONTHS[plain(value).rstrip(".")]
        if op in _SPAN_WORD and isinstance(value, str):
            m = re.fullmatch(_SPAN_WORD[op], plain(value))
            value = m.group(1) if m else value
        try:
            n = int(value)
        except (TypeError, ValueError):
            raise QueryError(f"filter '{op}' needs a whole number") from None
        lo, hi = {"year": (1900, 2100), "quarter": (1, 4), "month": (1, 12), "half": (1, 2), "last": (1, 120)}[op]
        if not lo <= n <= hi or isinstance(value, float) and not value.is_integer():
            raise QueryError(f"filter '{op}' needs a number between {lo} and {hi}")
        out["value"] = n
        if op == "last":
            unit = flt.get("unit") or "month"
            if unit not in LAST_UNITS:
                raise QueryError("last counts in " + ", ".join(LAST_UNITS))
            out["unit"] = unit
    elif op == "between":
        if not isinstance(value, list | tuple) or len(value) != 2 or any(isinstance(x, list | dict) for x in value):
            raise QueryError("between needs two values: [from, to]")
        out["value"] = [_bound(c, x) for x in value]
    elif op == "in":
        if not isinstance(value, list | tuple) or not value:
            raise QueryError("in needs a list of values")
        out["value"] = [x for x in value if not isinstance(x, list | dict)][:12]
    elif isinstance(value, list | dict) or value is None:
        raise QueryError(f"filter '{op}' needs one value")
    elif op in ("gt", "ge", "lt", "le") or (c.type in ("number", "date") and op in ("eq", "ne")):
        out["value"] = _bound(c, value)
    elif c.type == "bool" and op in ("eq", "ne"):
        if _truth(value) is None:
            raise QueryError(f"'{c.name}' is a yes / no column")
        out["value"] = _truth(value)
    return out


def _bound(c: Column, x):
    """A comparison value the column can be compared with: a number for a number, a date (ISO, a year) for a date."""
    from birds.harness.analysis.cells import as_float, parse_date

    if c.type == "number":
        v = x if isinstance(x, int | float) and not isinstance(x, bool) else as_float(x, c.decimal)
        if v is None:
            raise QueryError(f"'{c.name}' is a number: '{x}' is not")
        return float(v) if not float(v).is_integer() else int(v)
    if c.type == "date":
        if isinstance(x, int | float) and not isinstance(x, bool) and 1900 <= x <= 2100:
            return f"{int(x)}-01-01"
        try:
            d = dt.datetime.fromisoformat(str(x)[:10])
        except ValueError:
            try:
                d, _ = parse_date(x)
            except ValueError:
                raise QueryError(f"'{c.name}' is a date: '{x}' is not") from None
        return d.strftime("%Y-%m-%d")
    return x


def _last_start(c: Column, n: int, unit: str) -> dt.datetime | None:
    """The first day of « the last n months » of a date column: whole calendar periods ending with its latest date
    (never today's date: a file exported in March still has « its last 3 months »)."""
    dates = [v for v in c.values if v is not None]
    if not dates:
        return None
    end = max(dates)
    if unit == "day":
        return dt.datetime(end.year, end.month, end.day) - dt.timedelta(days=n - 1)
    if unit == "week":
        return dt.datetime(end.year, end.month, end.day) - dt.timedelta(days=end.weekday() + 7 * (n - 1))
    if unit == "year":
        return dt.datetime(end.year - n + 1, 1, 1)
    months = end.year * 12 + end.month - 1 - (n - 1)
    return dt.datetime(months // 12, months % 12 + 1, 1)


def _rows_kept(f: Frame, filters) -> list[int]:
    keep = list(range(f.n))
    for raw in filters or []:
        flt = _filter(f, raw)
        c = f.col(flt["col"])
        target = flt["value"]
        if flt["op"] == "last":
            target = _last_start(c, flt["value"], flt.get("unit") or "month")
            if target is None:
                return []
        try:
            keep = [i for i in keep if _match(c.values[i], flt["op"], target)]
        except (TypeError, ValueError) as e:
            raise QueryError(f"filter on '{c.name}' cannot be compared ({e})") from None
    return keep


def _agg(xs: list, agg: str) -> float | None:
    if agg == "count":
        return float(len(xs))
    if agg == "distinct":
        return float(len(set(xs)))
    nums = [x for x in xs if isinstance(x, float)]
    if not nums:
        return None
    if agg == "sum":
        return math.fsum(nums)
    if agg == "mean":
        return statistics.fmean(nums)
    if agg == "median":
        return statistics.median(nums)
    if agg == "min":
        return min(nums)
    if agg == "max":
        return max(nums)
    raise QueryError(f"unknown aggregate '{agg}'")


def _ordinal(f: Frame, by: str | None) -> bool:
    """A category whose values are periods or a sequence (« T1 … T4 », « S1, S2 », month names): with no sort
    asked, its groups keep the file's order (T1, T2, T3, T4), never a ranking by value that reads as a broken axis."""
    if not by:
        return False
    from birds.harness.tools.chart import label_shape

    c = f.col(by)
    if c.type != "category":
        return False
    seen = list(dict.fromkeys(str(v) for v in c.values if v is not None))
    return 2 <= len(seen) <= 60 and label_shape(seen) in ("period", "time")


def _label_of(v, c: Column, grain: str, lang: str) -> tuple[object, str]:
    """(sort key, label) of one group."""
    if isinstance(v, dt.datetime):
        if grain == "weekday":
            return v.weekday(), WEEKDAYS["en" if lang == "en" else "fr"][v.weekday()]
        k = _period_key(v, grain)
        return k, fmt_period(k, grain, lang)
    if isinstance(v, bool):
        return (not v), ("Oui" if v else "Non") if lang != "en" else ("Yes" if v else "No")
    if c.order and v in c.order:
        return c.order.index(v), str(v)
    return plain(v), str(v)


def _names(lang: str):
    return (_AGG_EN, _PERIOD_EN) if lang == "en" else (_AGG_FR, _PERIOD_FR)


def _title(q: dict, lang: str) -> str:
    aggs, periods = _names(lang)
    measure = q.get("measure")
    by = q.get("by")
    period = q.get("period")
    if q["agg"] in ("count", "distinct") and not measure:
        head = "Nombre de lignes" if lang != "en" else "Row count"
    elif q["agg"] == "sum" and _TOTAL_WORD.search(plain(str(measure))):
        head = str(measure)  # « Temps Total », « Total HT »: never « Total Temps Total »
    elif q["agg"] == "sum":
        head = f"{aggs['sum']} {measure}"
    elif lang == "en":
        head = f"{aggs[q['agg']]} {measure}"
    else:
        de = "d'" if plain(str(measure))[:1] in "aeiouyh" else "de "
        head = f"{aggs[q['agg']]} {de}{measure}"
    word = " by " if lang == "en" else " par "
    if q.get("top"):
        if not by:
            return head
        flop = q.get("sort") == "asc"
        lead = ("Bottom" if lang == "en" else "Flop") if flop else "Top"
        return f"{lead} {q['top']} {by}{word}{measure}" if measure else f"{lead} {q['top']} {by}"
    if period:
        head += word + periods[period]
    if by:
        head += (" and " if lang == "en" else " et ") + by if period else word + by
    return head


def normalize(f: Frame, q: dict) -> dict:
    """The query checked and completed (column names resolved, defaults set). Raises QueryError."""
    if not isinstance(q, dict):
        raise QueryError("a query is an object")
    op = q.get("op", "aggregate")
    if op not in OPS:
        raise QueryError(f"op must be one of {', '.join(OPS)}")
    out: dict = {"op": op}
    if q.get("filters"):
        if not isinstance(q["filters"], list):
            raise QueryError("filters is a list of {col, op, value}")
        out["filters"] = [_filter(f, x) for x in q["filters"]]
    if op == "corr":
        out["x"] = _col(f, q.get("x"), ("number",)).name
        out["y"] = _col(f, q.get("y"), ("number",)).name
        if out["x"] == out["y"]:
            raise QueryError("a correlation needs two different columns")
        return out
    if op in ("describe", "outliers"):
        out["measure"] = _col(f, q.get("measure"), ("number",)).name
        return out
    if op == "rows":
        from birds.harness.analysis import query_more

        return query_more.normalize_rows(f, q, out)
    agg = q.get("agg", "sum")
    if agg not in AGGS:
        raise QueryError(f"agg must be one of {', '.join(AGGS)}")
    if q.get("measures") is not None:
        names = q["measures"]
        if not isinstance(names, list) or not 2 <= len(names) <= MAX_MEASURES:
            raise QueryError(f"measures is a list of 2 to {MAX_MEASURES} numeric columns")
        if agg in ("count", "distinct") or any(q.get(k) for k in ("by", "period", "pivot", "measure", "top")):
            raise QueryError("measures takes no measure, by, period, pivot or top, and agg sum, mean, median, min, max")
        cols = [_col(f, x, ("number",)) for x in names]
        if len({c.unit for c in cols}) > 1:
            raise QueryError("measures must share one unit")
        out.update({"measures": list(dict.fromkeys(c.name for c in cols)), "agg": agg,
                    "sort": q.get("sort") if q.get("sort") in ("desc", "asc", "natural") else "natural"})
        if q.get("share"):
            out["share"] = True
        return out
    measure = q.get("measure")
    if measure is not None:
        mc = _col(f, measure, ("number",) if agg not in ("count", "distinct") else None)
        out["measure"] = mc.name
    elif agg not in ("count", "distinct"):
        raise QueryError(f"'{agg}' needs a numeric measure column")
    out["agg"] = agg
    q = dict(q)
    if q.get("by") and op == "aggregate" and _col(f, q["by"]).type == "date" and not q.get("time") and \
            not q.get("per"):  # fmt: skip
        # a date given as the group (« par Date »): the time series of that column, at a readable grain, never one
        # bar per day sorted by value
        q["time"], q["by"] = q["by"], None
        if q.get("sort") in ("desc", "asc") and not q.get("top"):
            q["sort"] = None
    if q.get("by"):
        out["by"] = _col(f, q["by"]).name
    if q.get("time") and not q.get("period") and op == "aggregate":
        t = _col(f, q["time"], ("date",))
        q["period"] = best_grain([v for v in t.values if v is not None], t.grain)
    if q.get("period") or op == "compare":
        t = _col(f, q.get("time") or next((c.name for c in f.columns if c.type == "date"), None), ("date",))
        out["time"] = t.name
        period = q.get("period")
        if period is not None and period not in PERIODS:
            raise QueryError(f"period must be one of {', '.join(PERIODS)}")
        dates = [v for v in t.values if v is not None]
        out["period"] = period or (best_grain(dates, t.grain) if op != "compare" else "month")
    if q.get("pivot"):
        out["pivot"] = _col(f, q["pivot"], ("category", "bool", "date")).name
    if op == "compare" and q.get("spans"):
        from birds.harness.analysis import query_more

        out["spans"] = query_more.normalize_spans(f.col(out["time"]), q["spans"])
        out.pop("period", None)
    elif op == "compare":
        years = q.get("years") or []
        t = f.col(out["time"])
        have = sorted({v.year for v in t.values if v is not None})
        if not years:
            years = have[-2:]
        try:
            years = [int(y) for y in years]
        except (TypeError, ValueError):
            raise QueryError("years are two whole numbers") from None
        if len(years) != 2 or any(y not in have for y in years):
            raise QueryError(f"compare needs two years present in the data ({', '.join(map(str, have))})")
        out["years"] = years
    sort = q.get("sort")
    if sort not in (None, "desc", "asc", "natural"):
        raise QueryError("sort must be desc, asc or natural")
    out["sort"] = sort or ("natural" if out.get("period") or _ordinal(f, out.get("by")) else "desc")
    if q.get("top") is not None:
        try:
            top = int(q["top"])
        except (TypeError, ValueError):
            raise QueryError("top must be a whole number") from None
        if not 1 <= top <= MAX_TOP:
            raise QueryError(f"top must be between 1 and {MAX_TOP}")
        out["top"] = top
    if q.get("share"):
        out["share"] = True
    if op == "aggregate":
        from birds.harness.analysis import query_more

        query_more.normalize_more(f, q, out)
    for key in ("window", "change", "cumulative"):
        if q.get(key) in (None, False, 0):
            continue
        if not out.get("period") or out.get("pivot") or out.get("by") or op != "aggregate" or \
                out["period"] == "weekday":  # fmt: skip
            raise QueryError(f"{key} needs a time series: op aggregate with time and period, no by, no pivot")
        if key == "cumulative":
            if out["agg"] not in ("sum", "count"):
                raise QueryError("cumulative adds up a sum or a count")
            out["cumulative"] = True
            continue
        if key == "change":
            out["change"] = True
            continue
        try:
            w = int(q["window"])
        except (TypeError, ValueError):
            raise QueryError("window must be a whole number of periods") from None
        if not 2 <= w <= MAX_WINDOW:
            raise QueryError(f"window must be between 2 and {MAX_WINDOW}")
        out["window"] = w
    return out


def run_query(f: Frame, q: dict, lang: str = "fr") -> dict:
    """Run a query. The result is JSON-safe: {title, kind, columns, rows, unit, scalar?, n, query, facts}, with how
    it was computed: ``method`` (the formula in words, the filters, the rows counted), ``n`` (rows kept by the
    filters), ``n_used`` (those with a value in every column the computation reads), ``n_total`` (rows of the table)."""
    from birds.harness.analysis import query_more

    q = normalize(f, q)
    keep = _rows_kept(f, q.get("filters"))
    res = _run(f, q, keep, lang)
    return query_more.with_method(f, q, keep, res, lang)


def _run(f: Frame, q: dict, keep: list[int], lang: str) -> dict:
    from birds.harness.analysis import query_more

    if q["op"] == "corr":
        return _corr(f, q, keep, lang)
    if q["op"] == "describe":
        return _describe(f, q, keep, lang)
    if q["op"] == "outliers":
        return query_more.outliers(f, q, keep, lang)
    if q["op"] == "rows":
        return query_more.top_rows(f, q, keep, lang)
    if q["op"] == "compare" and q.get("spans"):
        return query_more.compare_spans(f, q, keep, lang)
    if q["op"] == "compare":
        return _compare(f, q, keep, lang)
    if q.get("measures"):
        return _measures(f, q, keep, lang)
    if q.get("per"):
        return query_more.top_per_group(f, q, keep, lang)
    if q.get("against"):
        return query_more.against(f, q, keep, lang)
    if q.get("share") and not q.get("by") and not q.get("period"):
        return query_more.scalar_share(f, q, keep, lang)
    measure = f.col(q["measure"]) if q.get("measure") else None
    unit = measure.unit if measure and q["agg"] not in ("count", "distinct") else ""
    vals = (lambda i: measure.values[i]) if measure else (lambda i: 1.0)
    aggs, periods = _names(lang)
    title = _title(q, lang)
    value_name = (measure.name if measure else ("Lignes" if lang != "en" else "Rows")) if q["agg"] != "count" \
        else ("Nombre" if lang != "en" else "Count")  # fmt: skip
    if q["agg"] not in ("sum", "count") and measure:
        value_name = f"{measure.name} ({aggs[q['agg']].lower()})"
    keys = []
    if q.get("period"):
        keys.append((f.col(q["time"]), q["period"]))
    if q.get("by"):
        keys.append((f.col(q["by"]), ""))
    if not keys:  # one number
        xs = [vals(i) for i in keep if vals(i) is not None or q["agg"] == "count"]
        v = _agg(xs, q["agg"])
        return {"title": title, "kind": "scalar", "columns": [aggs[q["agg"]], value_name],
                "rows": [[aggs[q["agg"]], _r(v)]], "unit": unit, "scalar": _r(v), "n": len(keep), "query": q,
                "facts": [f"{title}: {_r(v)}{(' ' + unit) if unit else ''} ({len(keep)} rows)"]}  # fmt: skip
    pivot = f.col(q["pivot"]) if q.get("pivot") else None
    if pivot is None and len(keys) == 2:
        pivot, keys = keys[1][0], keys[:1]
    kc, grain = keys[0]
    groups: dict = defaultdict(list)
    labels: dict = {}
    series_keys: dict = {}
    for i in keep:
        v = kc.values[i]
        if v is None:
            continue
        k, label = _label_of(v, kc, grain, lang)
        labels[k] = label
        if pivot is not None:
            pv = pivot.values[i]
            if pv is None:
                continue
            pk, plabel = _label_of(pv, pivot, best_grain([x for x in pivot.values if x is not None], pivot.grain)
                                   if pivot.type == "date" else "", lang)  # fmt: skip
            series_keys[pk] = plabel
            groups[(k, pk)].append(vals(i))
        else:
            groups[k].append(vals(i))
    if pivot is not None:
        skeys = sorted(series_keys)[:6]
        rows = []
        for k in sorted(labels):
            row = [labels[k]]
            for pk in skeys:
                xs = [x for x in groups.get((k, pk), []) if x is not None or q["agg"] == "count"]
                row.append(_r(_agg(xs, q["agg"])) if xs else None)
            rows.append(row)
        columns = [kc.name if not grain else periods[grain].capitalize(), *[series_keys[k] for k in skeys]]
    else:
        rows = []
        for k in labels:
            xs = [x for x in groups[k] if x is not None or q["agg"] == "count"]
            rows.append((k, [labels[k], _r(_agg(xs, q["agg"]))]))
        ranked_periods = bool(grain and q.get("top") and q["sort"] in ("desc", "asc"))
        if q["sort"] == "natural" or grain and not ranked_periods:
            rows.sort(key=lambda kr: kr[0])
        else:
            rows.sort(key=lambda kr: (kr[1][1] is None, -(kr[1][1] or 0) if q["sort"] == "desc" else (kr[1][1] or 0)))
        rows = [r for _, r in rows]
        columns = [kc.name if not grain else periods[grain].capitalize(), value_name]
    folded = 0
    tied = 0
    if q.get("top"):
        if pivot is None and len(rows) > q["top"] and rows[q["top"] - 1][1] is not None:
            tied = sum(r[1] == rows[q["top"] - 1][1] for r in rows[q["top"] :])  # as many again at the last place
        rows = rows[: q["top"]]
    elif len(rows) > MAX_GROUPS and not grain:
        folded = len(rows) - (MAX_GROUPS - 1)
        rest = rows[MAX_GROUPS - 1 :]
        rows = rows[: MAX_GROUPS - 1]
        if q["agg"] in ("sum", "count") and pivot is None:
            rows.append([("Autres" if lang != "en" else "Other"), _r(math.fsum(r[1] or 0 for r in rest))])
    elif len(rows) > 400:
        rows, folded = rows[-400:], len(rows) - 400
    ranked_periods = bool(grain and pivot is None and q.get("top") and q["sort"] in ("desc", "asc"))
    kind = "time" if grain and grain != "weekday" and not ranked_periods else \
        "ranking" if q.get("top") or q["sort"] in ("desc", "asc") else "category"  # fmt: skip
    out = {"title": title, "kind": kind, "columns": columns, "rows": rows, "unit": unit, "n": len(keep),
           "query": q, "folded": folded}  # fmt: skip
    if tied:
        out["tied"] = tied
    if q.get("share") and pivot is None:
        total = math.fsum(r[1] or 0 for r in rows)
        if total > 0:
            out["columns"] = [*columns, "Part (%)" if lang != "en" else "Share (%)"]
            out["rows"] = [[*r, _r(100 * (r[1] or 0) / total, 1)] for r in rows]
            out["kind"] = "share"
    if pivot is None and kind == "time" and (q.get("window") or q.get("change") or q.get("cumulative")):
        _time_extras(out, q, lang)
    if pivot is None and q.get("rank") and not grain:
        from birds.harness.analysis import query_more

        query_more.add_rank(out, q, lang)
    if pivot is None and rows:
        total = math.fsum(r[1] or 0 for r in rows if isinstance(r[1], int | float))
        if q["agg"] in ("sum", "count"):
            out["total"] = _r(total)
        best = max((r for r in rows if r[1] is not None), key=lambda r: r[1], default=None)
        worst = min((r for r in rows if r[1] is not None), key=lambda r: r[1], default=None)
        out["facts"] = [f"{title}: {len(rows)} groups", f"highest: {best[0]} = {best[1]}" if best else "",
                        f"lowest: {worst[0]} = {worst[1]}" if worst else ""]  # fmt: skip
        if kind == "time" and len(rows) >= 2 and rows[0][1] not in (None, 0) and rows[-1][1] is not None:
            change = _r(100 * (rows[-1][1] - rows[0][1]) / abs(rows[0][1]), 1)
            out["change_pct"] = change
            out["facts"].append(f"change from {rows[0][0]} to {rows[-1][0]}: {change} %")
        out["facts"] = [x for x in out["facts"] if x]
    else:
        out["facts"] = [f"{title}: {len(rows)} rows × {len(out['columns']) - 1} series"]
    return out


def _time_extras(out: dict, q: dict, lang: str) -> None:
    """A moving average over ``window`` periods and / or the percent change from the previous period, as extra
    columns of a time series (first periods without enough history stay empty)."""
    rows = out["rows"]
    vals = [r[1] for r in rows]
    cols = list(out["columns"])
    if q.get("window"):
        w = q["window"]
        cols.append(f"Moyenne mobile ({w})" if lang != "en" else f"Moving average ({w})")
        for i, r in enumerate(rows):
            win = vals[i - w + 1 : i + 1] if i >= w - 1 else []
            r.append(_r(statistics.fmean(win)) if win and all(v is not None for v in win) else None)
    if q.get("change"):
        cols.append("Évolution (%)" if lang != "en" else "Change (%)")
        for i, r in enumerate(rows):
            prev = vals[i - 1] if i else None
            r.append(_r(100 * (vals[i] - prev) / abs(prev), 1) if prev not in (None, 0) and vals[i] is not None
                     else None)  # fmt: skip
    if q.get("cumulative"):
        cols.append("Cumul" if lang != "en" else "Running total")
        run = 0.0
        for i, r in enumerate(rows):
            run = math.fsum((run, vals[i] or 0))
            r.append(_r(run))
    out["columns"] = cols
    out["kind"] = "time"


def _measures(f: Frame, q: dict, keep: list[int], lang: str) -> dict:
    """One row per measure: the same aggregate of several columns of one unit (night, IFR, PIC hours…)."""
    aggs, _ = _names(lang)
    cols = [f.col(n) for n in q["measures"]]
    rows = []
    for c in cols:
        rows.append([c.name, _r(_agg([c.values[i] for i in keep if c.values[i] is not None], q["agg"]))])
    if q["sort"] in ("desc", "asc"):
        rows.sort(key=lambda r: (r[1] is None, -(r[1] or 0) if q["sort"] == "desc" else (r[1] or 0)))
    word = "Colonne" if lang != "en" else "Column"
    if cols[0].unit == "h" and q["agg"] == "sum":
        title = "Heures par catégorie" if lang != "en" else "Hours by kind"
    else:
        title = f"{aggs[q['agg']]} par colonne" if lang != "en" else f"{aggs[q['agg']]} by column"
    out = {"title": title, "kind": "category", "columns": [word, aggs[q["agg"]]], "rows": rows, "unit": cols[0].unit,
           "n": len(keep), "query": q, "folded": 0,
           "facts": [f"{r[0]}: {r[1]}" for r in rows]}  # fmt: skip
    if q.get("share"):
        total = math.fsum(r[1] or 0 for r in rows)
        if total > 0:
            out["columns"] = [*out["columns"], "Part (%)" if lang != "en" else "Share (%)"]
            out["rows"] = [[*r, _r(100 * (r[1] or 0) / total, 1)] for r in rows]
            out["kind"] = "share"
    return out


def _compare(f: Frame, q: dict, keep: list[int], lang: str) -> dict:
    t = f.col(q["time"])
    measure = f.col(q["measure"]) if q.get("measure") else None
    a, b = q["years"]
    aggs, periods = _names(lang)
    by = f.col(q["by"]) if q.get("by") else None
    groups: dict = defaultdict(list)
    labels: dict = {}
    for i in keep:
        d = t.values[i]
        if d is None or d.year not in (a, b):
            continue
        if by is not None:
            v = by.values[i]
            if v is None:
                continue
            k, label = _label_of(v, by, "", lang)
        else:
            grain = q["period"] if q["period"] in ("month", "quarter", "week") else "month"
            pk = _period_key(d, grain)
            if grain == "month":
                k, label = pk.month, fmt_period(pk, "month", lang).rsplit(" ", 1)[0]
            elif grain == "quarter":
                k, label = (pk.month - 1) // 3 + 1, f"{'T' if lang != 'en' else 'Q'}{(pk.month - 1) // 3 + 1}"
            else:
                k, label = pk.isocalendar()[1], f"{'S' if lang != 'en' else 'W'}{pk.isocalendar()[1]:02d}"
        labels[k] = label
        groups[(k, d.year)].append(measure.values[i] if measure else 1.0)
    agg = q["agg"]
    rows = []
    for k in sorted(labels):
        va = _agg([x for x in groups.get((k, a), []) if x is not None], agg) if groups.get((k, a)) else None
        vb = _agg([x for x in groups.get((k, b), []) if x is not None], agg) if groups.get((k, b)) else None
        delta = _r(100 * (vb - va) / abs(va), 1) if va not in (None, 0) and vb is not None else None
        rows.append([labels[k], _r(va), _r(vb), delta])
    if by is not None and q.get("sort") == "desc":
        rows.sort(key=lambda r: -(r[2] or 0))
    if q.get("top"):
        rows = rows[: q["top"]]
    ta = _agg([x for k in labels for x in groups.get((k, a), []) if x is not None], agg)
    tb = _agg([x for k in labels for x in groups.get((k, b), []) if x is not None], agg)
    change = _r(100 * (tb - ta) / abs(ta), 1) if ta not in (None, 0) and tb is not None else None
    name = measure.name if measure else ("Lignes" if lang != "en" else "Rows")
    title = (f"{name} : {a} vs {b}" if lang != "en" else f"{name}: {a} vs {b}") + \
        ((" par " if lang != "en" else " by ") + by.name if by else "")  # fmt: skip
    var = "Évolution (%)" if lang != "en" else "Change (%)"
    return {"title": title, "kind": "compare", "columns": [by.name if by else periods["month"].capitalize(),
            str(a), str(b), var], "rows": rows, "unit": measure.unit if measure else "", "n": len(keep), "query": q,
            "totals": [_r(ta), _r(tb)], "change_pct": change,
            "facts": [f"{agg} {name} {a}: {_r(ta)}", f"{agg} {name} {b}: {_r(tb)}",
                      f"change {a}->{b}: {change} %" if change is not None else ""]}  # fmt: skip


def _corr(f: Frame, q: dict, keep: list[int], lang: str) -> dict:
    x, y = f.col(q["x"]), f.col(q["y"])
    pts = [(x.values[i], y.values[i]) for i in keep if x.values[i] is not None and y.values[i] is not None]
    r = None
    if len(pts) >= 3:
        try:
            r = statistics.correlation([p[0] for p in pts], [p[1] for p in pts])
        except statistics.StatisticsError:
            r = None
    label = next((c for c in f.columns if c.type in ("category", "id")), None)
    rows = []
    for i in keep:
        if x.values[i] is None or y.values[i] is None:
            continue
        rows.append([str(label.values[i]) if label and label.values[i] is not None else str(i + 1),
                     _r(x.values[i]), _r(y.values[i])])  # fmt: skip
        if len(rows) >= 2000:
            break
    strength = "" if r is None else ("forte" if abs(r) >= 0.7 else "moyenne" if abs(r) >= 0.4 else "faible") \
        if lang != "en" else ("strong" if abs(r) >= 0.7 else "moderate" if abs(r) >= 0.4 else "weak")  # fmt: skip
    title = f"{'Corrélation' if lang != 'en' else 'Correlation'} {x.name} / {y.name}"
    return {"title": title, "kind": "scatter", "columns": [label.name if label else "#", x.name, y.name],
            "rows": rows, "unit": "", "units": [x.unit, y.unit], "n": len(pts), "query": q, "r": _r(r, 3),
            "strength": strength, "facts": [f"Pearson r = {_r(r, 3)} over {len(pts)} rows ({strength})"]}  # fmt: skip


def _describe(f: Frame, q: dict, keep: list[int], lang: str) -> dict:
    from birds.harness.analysis.profile import number_stats

    c = f.col(q["measure"])
    st = number_stats([c.values[i] for i in keep if c.values[i] is not None])
    names = [("min", "Minimum"), ("q1", "1er quartile" if lang != "en" else "1st quartile"),
             ("median", "Médiane" if lang != "en" else "Median"), ("mean", "Moyenne" if lang != "en" else "Mean"),
             ("q3", "3e quartile" if lang != "en" else "3rd quartile"), ("max", "Maximum")]  # fmt: skip
    rows = [[label, st.get(k)] for k, label in names]
    return {"title": f"{'Distribution' if lang == 'en' else 'Distribution de'} {c.name}", "kind": "describe",
            "columns": ["Statistique" if lang != "en" else "Statistic", c.name], "rows": rows, "unit": c.unit,
            "n": len(keep), "query": q, "stats": st, "values": [c.values[i] for i in keep if c.values[i] is not None],
            "facts": [f"{k}: {v}" for k, v in rows]}  # fmt: skip


def result_numbers(res: dict) -> list[float]:
    """Every number of a result (cells, totals, changes, scalar): what an answer may quote."""
    out = []
    for r in res.get("rows") or []:
        out.extend(float(v) for v in r[1:] if isinstance(v, int | float) and not isinstance(v, bool))
        if isinstance(r[0], int | float):
            out.append(float(r[0]))
    for k in ("scalar", "total", "change_pct", "r", "n", "n_used", "n_total", "tied"):
        if isinstance(res.get(k), int | float):
            out.append(float(res[k]))
    out.extend(float(v) for v in (res.get("figures") or {}).values() if isinstance(v, int | float))
    out.extend(float(v) for v in res.get("totals") or [] if isinstance(v, int | float))
    out.extend(float(v) for v in (res.get("stats") or {}).values() if isinstance(v, int | float))
    for b in res.get("breakdowns") or []:  # « 177 h 05 », then by aircraft, by year, by kind (hooks.breakdowns)
        out.extend(result_numbers(b))
    return out
