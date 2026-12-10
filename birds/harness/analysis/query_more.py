"""More of the query engine (``query.py``): what a spreadsheet user asks next, each computed by the harness.

- ``top_per_group``: the top N of a category inside each value of another (« les 2 meilleurs produits par région »)
- ``add_rank``: a rank column where equal values share their place (1, 2, 2, 4)
- ``scalar_share``: the share of the rows a filter keeps in the whole table (« part des temps partiels »)
- ``against``: a measure of the main table beside a measure of another sheet, by the same key (réalisé / budget)
- ``compare_spans``: two periods side by side (« T1 2025 / T1 2024 », « S1 / S2 », « janvier / décembre »)
- ``outliers``: Tukey's rule, the rows found listed
- ``top_rows``: the rows with the highest or lowest value (« les 5 salaires les plus élevés », « qui gagne le plus »)
- ``with_method``: how a result was computed, in words, with the rows counted (``method.py`` writes the sentence)
"""

from __future__ import annotations

import datetime as dt
import math
import re
from collections import defaultdict

from birds.harness.analysis.cells import MONTHS, fmt_period, plain
from birds.harness.analysis.profile import Column, Frame, _r, number_stats

ONLY = ("over", "under")
MAX_PER = 10  # top N inside each group
MAX_LISTED = 50
_NAME_COL = re.compile(r"\b(?:nom|noms|name|names|prenom|client|customer|libelle|label|designation|intitule|titre|"
                       r"title|produit|product|article|salarie|employe|employee|collaborateur|fournisseur|supplier|"
                       r"raison sociale|societe|company)\b")  # fmt: skip


def _q():
    from birds.harness.analysis import query

    return query


# ---------------------------------------------------------------- normalisation


def normalize_more(f: Frame, q: dict, out: dict) -> None:
    """``per``, ``rank``, ``against`` / ``only`` of an aggregate, checked into ``out``. Raises QueryError."""
    Q = _q()
    plain_group = out.get("by") and not out.get("pivot") and not out.get("period")
    if q.get("per"):
        per = Q._col(f, q["per"], ("category", "bool", "id", "text"))
        if not plain_group or per.name == out["by"]:
            raise Q.QueryError("per needs by (another column) and top, without pivot or period")
        out["per"] = per.name
        out["top"] = min(int(out.get("top") or 3), MAX_PER)
        out["sort"] = "asc" if out.get("sort") == "asc" else "desc"
        out.pop("share", None)
    if q.get("rank"):
        if not plain_group:
            raise Q.QueryError("rank needs by, without pivot or period")
        if not out.get("per"):
            out["rank"] = True
            out["sort"] = "asc" if out.get("sort") == "asc" else "desc"
    if q.get("against"):
        if not plain_group or out.get("per") or out["agg"] not in ("sum", "mean", "count"):
            raise Q.QueryError("against needs by (a category), agg sum, without pivot, period or per")
        other, col, key = other_measure(f, q["against"], out["by"])
        if other is None:
            names = ", ".join(sorted({c.name for o in f.others for c in o.columns if c.type == "number"})) or "none"
            raise Q.QueryError(f"against names a numeric column of another sheet that also has '{out['by']}' "
                               f"(found: {names})")  # fmt: skip
        out["against"] = col.name
        if q.get("only") is not None:
            if q["only"] not in ONLY:
                raise Q.QueryError("only is over or under")
            out["only"] = q["only"]
        out.pop("share", None)
        out.pop("rank", None)
    if out.get("share") and not out.get("by") and not out.get("period"):
        if not out.get("filters") or out["agg"] not in ("sum", "count") or out.get("pivot"):
            raise Q.QueryError("share without by needs filters (the part kept) and agg sum or count")


def other_measure(f: Frame, name, by: str) -> tuple[Frame | None, Column | None, Column | None]:
    """(sheet, its numeric column ``name``, its column with the header of ``by``) among the other sheets."""
    if not isinstance(name, str):
        return None, None, None
    for o in f.others:
        col = next((c for c in o.columns if c.type == "number" and plain(c.name) == plain(name)), None)
        key = next((c for c in o.columns if plain(c.name) == plain(by) and c.type != "number"), None)
        if col is not None and key is not None:
            return o, col, key
    return None, None, None


def against_columns(f: Frame) -> list[str]:
    """The numeric columns of the other sheets that share a category header with the main table (the planner's
    enum for ``against``): « Budget annuel » of the sheet « Budget », which has « Service » and « Poste » too."""
    mine = {plain(c.name) for c in f.columns if c.type in ("category", "bool", "id", "text") and not c.sheet}
    out = []
    for o in f.others:
        if any(plain(c.name) in mine and c.type != "number" for c in o.columns):
            out += [c.name for c in o.columns if c.type == "number" and c.name not in out]
    return out


def normalize_rows(f: Frame, q: dict, out: dict) -> dict:
    Q = _q()
    out["measure"] = Q._col(f, q.get("measure"), ("number",)).name
    out["sort"] = "asc" if q.get("sort") == "asc" else "desc"
    try:
        top = int(q.get("top") or 5)
    except (TypeError, ValueError):
        raise Q.QueryError("top must be a whole number") from None
    if not 1 <= top <= Q.MAX_TOP:
        raise Q.QueryError(f"top must be between 1 and {Q.MAX_TOP}")
    out["top"] = top
    return out


# « 2024 », « 2024-T1 » (« T1 2024 », « Q1 2024 »), « 2024-S1 » (« S1 », « H2 2025 »), « 2025-03 » (« mars 2025 »,
# « 03/2025 », « janvier »): a year is taken from the data when the span gives none
_SPAN = (
    ("year", re.compile(r"^((?:19|20)\d\d)$")),
    ("quarter", re.compile(r"^(?:((?:19|20)\d\d)[\s\-/]*)?(?:t|q|trimestre|quarter)\s*([1-4])(?:[\s\-/]*((?:19|20)\d\d))?$")),
    ("half", re.compile(r"^(?:((?:19|20)\d\d)[\s\-/]*)?(?:s|h|semestre|half)\s*([12])(?:[\s\-/]*((?:19|20)\d\d))?$")),
    ("month", re.compile(r"^((?:19|20)\d\d)[\-/](\d{1,2})$|^(\d{1,2})[\-/]((?:19|20)\d\d)$")),
)  # fmt: skip


def _span(text, years: list[int]) -> tuple[str, int | None, int]:
    """(grain, year or None, index) of one span as written."""
    Q = _q()
    t = plain(text).replace(".", "").strip()
    for grain, rx in _SPAN:
        m = rx.match(t)
        if not m:
            continue
        g = m.groups()
        if grain == "year":
            return grain, int(g[0]), 0
        if grain == "month":
            y, mo = (int(g[0]), int(g[1])) if g[0] else (int(g[3]), int(g[2]))
            if not 1 <= mo <= 12:
                break
            return grain, y, mo
        return grain, int(g[0] or g[2]) if (g[0] or g[2]) else None, int(g[1])
    m = re.match(r"^([a-z]+)\s*((?:19|20)\d\d)?$", t)
    if m and m.group(1) in MONTHS:
        return "month", int(m.group(2)) if m.group(2) else None, MONTHS[m.group(1)]
    raise Q.QueryError(f"a span is a year, a quarter (2025-T1), a half-year (2025-S1) or a month (2025-03): '{text}'")


def normalize_spans(t: Column, spans) -> list[str]:
    """Two spans in their one written form (« 2024-T1 », « 2025-S2 », « 2025-03 », « 2024 »), each with data."""
    Q = _q()
    if not isinstance(spans, list | tuple) or len(spans) != 2:
        raise Q.QueryError("spans are two periods: [a, b]")
    dates = [v for v in t.values if v is not None]
    years = sorted({d.year for d in dates})
    out = []
    for raw in spans:
        grain, y, k = _span(raw, years)
        if y is None:  # « S1 », « janvier »: the latest year of the file that has it
            y = next((yy for yy in reversed(years) if any(_in_span(d, grain, yy, k) for d in dates)), None)
            if y is None:
                raise Q.QueryError(f"no row in '{raw}'")
        if not any(_in_span(d, grain, y, k) for d in dates):
            raise Q.QueryError(f"no row in '{raw}' (the file covers {years[0]}–{years[-1]})" if years else "no date")
        out.append(str(y) if grain == "year" else f"{y}-{k:02d}" if grain == "month"
                   else f"{y}-{'T' if grain == 'quarter' else 'S'}{k}")  # fmt: skip
    if out[0] == out[1]:
        raise Q.QueryError("spans are two different periods")
    return out


def _in_span(d: dt.datetime, grain: str, y: int, k: int) -> bool:
    if d.year != y:
        return False
    return grain == "year" or (grain == "month" and d.month == k) or \
        (grain == "quarter" and (d.month - 1) // 3 + 1 == k) or (grain == "half" and (d.month > 6) + 1 == k)  # fmt: skip


def _canon(span: str) -> tuple[str, int, int]:
    grain, y, k = _span(span, [])
    return grain, y, k


def span_label(span: str, lang: str) -> str:
    grain, y, k = _canon(span)
    if grain == "year":
        return str(y)
    month = {"month": k, "quarter": 3 * k - 2, "half": 6 * k - 5}[grain]
    return fmt_period(dt.datetime(y, month, 1), grain, lang)


# ---------------------------------------------------------------- the operations


def _value_name(f: Frame, q: dict, lang: str) -> tuple[Column | None, str, str]:
    Q = _q()
    aggs, _ = Q._names(lang)
    measure = f.col(q["measure"]) if q.get("measure") else None
    unit = measure.unit if measure and q["agg"] not in ("count", "distinct") else ""
    if q["agg"] == "count":
        name = "Nombre" if lang != "en" else "Count"
    elif measure is None:
        name = "Lignes" if lang != "en" else "Rows"
    elif q["agg"] == "sum":
        name = measure.name
    else:
        name = f"{measure.name} ({aggs[q['agg']].lower()})"
    return measure, unit, name


def _values(measure: Column | None, agg: str, idx: list[int]) -> list:
    if measure is None:
        return [1.0] * len(idx)
    return [measure.values[i] for i in idx if measure.values[i] is not None or agg == "count"]


def top_per_group(f: Frame, q: dict, keep: list[int], lang: str) -> dict:
    """The top (or bottom) N of ``by`` inside each ``per``: one row per pair, groups in their natural order."""
    Q = _q()
    measure, unit, vname = _value_name(f, q, lang)
    by, per = f.col(q["by"]), f.col(q["per"])
    groups: dict = defaultdict(list)
    labels: dict = {}
    for i in keep:
        a, b = per.values[i], by.values[i]
        if a is None or b is None:
            continue
        ka, la = Q._label_of(a, per, "", lang)
        kb, lb = Q._label_of(b, by, "", lang)
        labels[ka], labels[("by", kb)] = la, lb
        groups[(ka, kb)].append(i)
    rows = []
    for ka in sorted(k for k in labels if not isinstance(k, tuple)):
        vals = [(kb, Q._agg(_values(measure, q["agg"], idx), q["agg"])) for (a, kb), idx in groups.items() if a == ka]
        vals = [(kb, v) for kb, v in vals if v is not None]
        vals.sort(key=lambda kv: (-kv[1] if q["sort"] == "desc" else kv[1], str(kv[0])))
        rows += [[labels[ka], labels[("by", kb)], _r(v)] for kb, v in vals[: q["top"]]]
    lead = ("Bottom" if lang == "en" else "Flop") if q["sort"] == "asc" else "Top"
    word = " by " if lang == "en" else " par "
    title = f"{lead} {q['top']} {by.name}{word}{per.name}" + (f" ({measure.name})" if measure else "")
    return {"title": title, "kind": "grouped", "columns": [per.name, by.name, vname], "rows": rows, "unit": unit,
            "n": len(keep), "query": q, "folded": 0,
            "facts": [f"{title}: {len(rows)} rows"]}  # fmt: skip


def add_rank(out: dict, q: dict, lang: str) -> None:
    """A « Rang » column: equal values share their place and the next place is skipped (1, 2, 2, 4)."""
    rows = out["rows"]
    place, last = 0, object()
    for i, r in enumerate(rows):
        if r[1] != last:
            place, last = i + 1, r[1]
        r.append(place if r[1] is not None else None)
    out["columns"] = [*out["columns"], "Rang" if lang != "en" else "Rank"]
    out["ranked"] = True
    ties = len(rows) - len({r[1] for r in rows})
    if ties:
        out["ties"] = ties


def scalar_share(f: Frame, q: dict, keep: list[int], lang: str) -> dict:
    """The part the filters keep, out of the whole table: rows (count) or a measure's total (sum)."""
    Q = _q()
    measure = f.col(q["measure"]) if q.get("measure") and q["agg"] == "sum" else None
    part = Q._agg(_values(measure, q["agg"], keep), q["agg"]) or 0.0
    whole = Q._agg(_values(measure, q["agg"], list(range(f.n))), q["agg"]) or 0.0
    pct = _r(100 * part / whole, 1) if whole else None
    scope = filters_text(f, q.get("filters"), lang)
    if lang == "en":
        title = (f"Share of {measure.name}: {scope}" if measure else f"Share of the rows: {scope}")[:120]
    else:
        title = (f"Part de {measure.name} : {scope}" if measure else f"Part des lignes : {scope}")[:120]
    unit = measure.unit if measure else ""
    return {"title": title, "kind": "scalar", "columns": ["Part" if lang != "en" else "Share", "%"],
            "rows": [[title, pct]], "unit": "%", "scalar": pct, "n": len(keep), "query": q,
            "figures": {"part": _r(part), "whole": _r(whole)}, "share_of": {"unit": unit},
            "facts": [f"{title}: {pct} % ({_r(part)} of {_r(whole)})"]}  # fmt: skip


def against(f: Frame, q: dict, keep: list[int], lang: str) -> dict:
    """The main table's measure beside another sheet's, by the same key: value, reference, gap, percent used."""
    Q = _q()
    measure, unit, vname = _value_name(f, q, lang)
    by = f.col(q["by"])
    other, ref, key = other_measure(f, q["against"], q["by"])
    mine: dict = defaultdict(list)
    labels: dict = {}
    for i in keep:
        v = by.values[i]
        if v is None:
            continue
        mine[plain(v)].append(i)
        labels.setdefault(plain(v), str(v))
    theirs: dict = defaultdict(list)
    for i, v in enumerate(key.values):
        if v is not None and ref.values[i] is not None:
            theirs[plain(v)].append(ref.values[i])
            labels.setdefault(plain(v), str(v))
    rows = []
    for k in sorted(labels):
        a = Q._agg(_values(measure, q["agg"], mine[k]), q["agg"]) if k in mine else None
        b = math.fsum(theirs[k]) if k in theirs else None
        gap = _r(a - b) if a is not None and b is not None else None
        used = _r(100 * a / b, 1) if a is not None and b not in (None, 0) else None
        rows.append([labels[k], _r(b), _r(a), gap, used])
    if q.get("only"):
        rows = [r for r in rows if r[3] is not None and (r[3] > 0 if q["only"] == "over" else r[3] < 0)]
    if q.get("sort") in ("desc", "asc"):
        rows.sort(key=lambda r: (r[3] is None, -(r[3] or 0) if q["sort"] == "desc" else (r[3] or 0)))
    if q.get("top"):
        rows = rows[: q["top"]]
    en = lang == "en"
    ta = math.fsum(r[2] or 0 for r in rows)
    tb = math.fsum(r[1] or 0 for r in rows)
    title = f"{vname} / {ref.name}" + ((" by " if en else " par ") + by.name)
    if q.get("only"):
        title += (" — over" if q["only"] == "over" else " — under") if en else \
            (" — dépassements" if q["only"] == "over" else " — en dessous")  # fmt: skip
    return {"title": title, "kind": "versus", "unit": unit or ref.unit, "n": len(keep), "query": q, "folded": 0,
            "columns": [by.name, ref.name, vname, "Écart" if not en else "Gap", "Consommé (%)" if not en else "Used (%)"],
            "rows": rows, "totals": [_r(tb), _r(ta)], "other": {"sheet": str(other.meta.get("sheet") or other.name),
                                                               "rows": other.n},
            "figures": {"gap": _r(ta - tb), "used": _r(100 * ta / tb, 1) if tb else None},
            "facts": [f"{title}: {len(rows)} rows", f"total {vname}: {_r(ta)}", f"total {ref.name}: {_r(tb)}"]}  # fmt: skip


def compare_spans(f: Frame, q: dict, keep: list[int], lang: str) -> dict:
    """Two periods side by side: the same aggregate over each, the gap and the percent change (b against a)."""
    Q = _q()
    measure, unit, vname = _value_name(f, q, lang)
    t = f.col(q["time"])
    by = f.col(q["by"]) if q.get("by") else None
    spans = [_canon(s) for s in q["spans"]]
    groups: dict = defaultdict(list)
    labels: dict = {}
    for i in keep:
        d = t.values[i]
        if d is None:
            continue
        side = next((j for j, (g, y, k) in enumerate(spans) if _in_span(d, g, y, k)), None)
        if side is None:
            continue
        key: object = ""
        if by is not None:
            if by.values[i] is None:
                continue
            key, label = Q._label_of(by.values[i], by, "", lang)
            labels[key] = label
        groups[(key, side)].append(i)
    la, lb = (span_label(s, lang) for s in q["spans"])
    agg = q["agg"]

    def val(key, side):
        idx = groups.get((key, side))
        return Q._agg(_values(measure, agg, idx), agg) if idx else None

    def pct(a, b):
        return _r(100 * (b - a) / abs(a), 1) if a not in (None, 0) and b is not None else None

    rows = []
    for key in sorted(labels) if by is not None else [""]:
        a, b = val(key, 0), val(key, 1)
        rows.append([labels.get(key) or vname, _r(a), _r(b), pct(a, b)])
    if by is not None and q.get("sort") == "desc":
        rows.sort(key=lambda r: -(r[2] or 0))
    if q.get("top"):
        rows = rows[: q["top"]]
    both = [[i for (_k, side), idx in groups.items() if side == j for i in idx] for j in (0, 1)]
    ta, tb = (Q._agg(_values(measure, agg, idx), agg) if idx else None for idx in both)
    change = pct(ta, tb)
    en = lang == "en"
    title = f"{vname}{': ' if en else ' : '}{la} vs {lb}" + (((" by " if en else " par ") + by.name) if by else "")
    return {"title": title, "kind": "compare", "unit": unit, "n": len(both[0]) + len(both[1]), "query": q,
            "columns": [by.name if by else ("Mesure" if not en else "Measure"), la, lb,
                        "Évolution (%)" if not en else "Change (%)"],
            "rows": rows, "totals": [_r(ta), _r(tb)], "change_pct": change,
            "figures": {"gap": _r(tb - ta) if ta is not None and tb is not None else None, "rows_a": len(both[0]),
                        "rows_b": len(both[1])},
            "facts": [f"{agg} {vname} {la}: {_r(ta)}", f"{agg} {vname} {lb}: {_r(tb)}",
                      f"change {la}->{lb}: {change} %" if change is not None else ""]}  # fmt: skip


def label_column(f: Frame, exclude: str = "") -> Column | None:
    """What names a row: a column of names (« Nom », « Client », « Produit ») that tells the rows apart, else the
    first identifier."""
    ids = [c for c in f.columns if c.type in ("id", "text", "category") and c.name != exclude and not c.sheet]
    named = [c for c in ids if _NAME_COL.search(plain(c.name))]
    unique = lambda c: len({v for v in c.values if v is not None}) >= 0.9 * max(1, f.n)  # noqa: E731
    for pool in ([c for c in named if unique(c)], [c for c in ids if c.type != "category" and unique(c)]):
        if pool:
            return pool[0]
    return None


def _row_label(label: Column | None, i: int, lang: str, f: Frame | None = None, exclude: str = "") -> str:
    if label is not None and label.values[i] is not None:
        return str(label.values[i])
    row = f"{'ligne' if lang != 'en' else 'row'} {i + 1}"
    if f is None:
        return row
    # no column tells the rows apart (an order of a sales export): the row said by its date and its first labels
    parts = []
    d = next((c for c in f.columns if c.type == "date" and c.values[i] is not None), None)
    if d is not None:
        parts.append(d.values[i].strftime("%Y-%m-%d" if lang == "en" else "%d/%m/%Y"))
    for c in f.columns:
        if c.type in ("category", "id", "text") and c.name != exclude and not c.sheet and c.values[i] is not None:
            parts.append(str(c.values[i])[:24])
        if len(parts) >= 3:
            break
    return f"{row} · {' · '.join(parts)}" if parts else row


def outliers(f: Frame, q: dict, keep: list[int], lang: str) -> dict:
    """Tukey's rule on one measure: the rows outside [Q1 − 1,5 × IQR ; Q3 + 1,5 × IQR], the farthest first."""
    from birds.harness.analysis.profile import quantile

    c = f.col(q["measure"])
    pairs = [(i, c.values[i]) for i in keep if c.values[i] is not None]
    xs = [v for _, v in pairs]
    en = lang == "en"
    title = f"{'Outliers of' if en else 'Valeurs atypiques de'} {c.name}"
    label = label_column(f, c.name)
    out = {"title": title, "kind": "outliers", "columns": [label.name if label else ("Ligne" if not en else "Row"),
                                                           c.name], "rows": [], "unit": c.unit, "n": len(keep),
           "query": q, "folded": 0, "figures": {"count": 0}, "values": xs}  # fmt: skip
    if len(xs) < 4:
        out["facts"] = [f"{title}: not enough values ({len(xs)})"]
        return out
    q1, q3 = quantile(xs, 0.25), quantile(xs, 0.75)
    iqr = q3 - q1
    lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    found = [(i, v) for i, v in pairs if (v < lo or v > hi)] if iqr > 0 else []
    found.sort(key=lambda iv: -max(lo - iv[1], iv[1] - hi))
    out["rows"] = [[_row_label(label, i, lang), _r(v)] for i, v in found[:MAX_LISTED]]
    out["stats"] = number_stats(xs)
    out["figures"] = {"count": len(found), "low": _r(lo), "high": _r(hi), "q1": _r(q1), "q3": _r(q3),
                      "median": out["stats"]["median"]}  # fmt: skip
    out["folded"] = max(0, len(found) - MAX_LISTED)
    out["facts"] = [f"{title}: {len(found)} outside [{_r(lo)} ; {_r(hi)}] over {len(xs)} values"]
    return out


def top_rows(f: Frame, q: dict, keep: list[int], lang: str) -> dict:
    """The rows with the highest (or lowest) value of a measure, named by what tells them apart."""
    c = f.col(q["measure"])
    label = label_column(f, c.name)
    pairs = [(i, c.values[i]) for i in keep if c.values[i] is not None]
    pairs.sort(key=lambda iv: (-iv[1] if q["sort"] == "desc" else iv[1], iv[0]))
    top = q["top"]
    tied = sum(v == pairs[top - 1][1] for _, v in pairs[top:]) if len(pairs) > top else 0
    rows = [[_row_label(label, i, lang, f, c.name), _r(v)] for i, v in pairs[:top]]
    en = lang == "en"
    if top == 1:
        title = f"{c.name}{': ' if en else ' : '}" + (("highest" if q["sort"] == "desc" else "lowest") if en else
                                                      ("le plus élevé" if q["sort"] == "desc" else "le plus bas"))  # fmt: skip
    else:
        lead = ("Bottom" if en else "Flop") if q["sort"] == "asc" else "Top"
        title = f"{lead} {top} {c.name}"
    out = {"title": title, "kind": "ranking", "columns": [label.name if label else ("Ligne" if not en else "Row"),
                                                          c.name], "rows": rows, "unit": c.unit, "n": len(keep),
           "query": q, "folded": 0, "facts": [f"{title}: " + ", ".join(f"{r[0]} = {r[1]}" for r in rows[:5])]}  # fmt: skip
    if tied:
        out["tied"] = tied
    return out


# ---------------------------------------------------------------- how it was computed


def filters_text(f: Frame, filters, lang: str) -> str:
    """« Région = Nord ; Date en 2025 ; CA (€) > 5 000 »: the filters as a reader writes them."""
    from birds.harness.analysis.cells import fmt_number

    en = lang == "en"
    Q = _q()
    out = []
    for flt in filters or []:
        c, op, v = flt["col"], flt["op"], flt["value"]
        col = f.col(c)

        def show(x, col=col):
            if isinstance(x, bool):
                return ("oui" if x else "non") if not en else ("yes" if x else "no")
            if isinstance(x, int | float):
                return fmt_number(x, lang) + (f" {col.unit}" if col.unit and col.type == "number" else "")
            if col.type == "date" and re.fullmatch(r"\d{4}-\d\d-\d\d", str(x)):
                d = dt.date.fromisoformat(str(x))
                return d.strftime("%Y-%m-%d") if en else d.strftime("%d/%m/%Y")
            return str(x)

        if op == "year":
            out.append(f"{c} {'in' if en else 'en'} {v}")
        elif op == "quarter":
            out.append(f"{c} : {'Q' if en else 'T'}{v}")
        elif op == "half":
            out.append(f"{c} : {'H' if en else 'S'}{v}")
        elif op == "month":
            from birds.harness.analysis.cells import MONTH_EN

            names = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
                     "novembre", "décembre"]  # fmt: skip
            out.append(f"{c} : {(MONTH_EN if en else names)[v - 1]}")
        elif op == "last":
            unit = flt.get("unit") or "month"
            word = {"day": ("jours", "days"), "week": ("semaines", "weeks"), "month": ("mois", "months"),
                    "year": ("années", "years")}[unit][en]  # fmt: skip
            start = Q._last_start(col, v, unit)
            since = f" ({'from' if en else 'depuis le'} {show(start.strftime('%Y-%m-%d'))})" if start else ""
            last = f"last {v} {word}" if en else f"les {v} {'dernières' if unit in ('week', 'year') else 'derniers'} {word}"
            out.append(f"{c} : {last}{since}")
        elif op == "between":
            out.append(f"{c} {'from' if en else 'de'} {show(v[0])} {'to' if en else 'à'} {show(v[1])}")
        elif op == "in":
            out.append(f"{c} = {(' or ' if en else ' ou ').join(show(x) for x in v)}")
        elif op == "contains":
            out.append(f"{c} {'contains' if en else 'contient'} « {v} »")
        else:
            sign = {"eq": "=", "ne": "≠", "gt": ">", "ge": "≥", "lt": "<", "le": "≤"}[op]
            out.append(f"{c} {sign} {show(v)}")
    return " ; ".join(out)


def _reads(f: Frame, q: dict) -> list[Column]:
    """The columns whose empty cells take a row out of the computation."""
    names = [q.get(k) for k in ("measure", "by", "pivot", "per", "x", "y")]
    if q.get("period") or q.get("spans") or q.get("years"):
        names.append(q.get("time"))
    if q.get("agg") == "count" and q["op"] == "aggregate":
        names = [n for n in names if n != q.get("measure")]
    return [f.col(n) for n in dict.fromkeys(n for n in names if n)]


def with_method(f: Frame, q: dict, keep: list[int], res: dict, lang: str) -> dict:
    """The result with its rows counted and its method written (``method.method_line``)."""
    from birds.harness.analysis.method import method_line

    cols = _reads(f, q)
    if q.get("spans") or q.get("years"):
        t = f.col(q["time"])
        spans = [_canon(s) for s in q.get("spans") or [str(y) for y in q["years"]]]
        inside = [i for i in keep if t.values[i] is not None and any(_in_span(t.values[i], g, y, k) for g, y, k in spans)]
        used = sum(1 for i in inside if all(c.values[i] is not None for c in cols))
        res["n"] = len(inside)  # the two periods narrow the rows as a filter does
    elif q.get("share") and not q.get("by") and not q.get("period"):
        used = len(keep)
    else:
        used = sum(1 for i in keep if all(c.values[i] is not None for c in cols))
    res["n_used"] = used
    res["n_total"] = f.n
    res["method"] = method_line(f, q, res, lang)
    return res
