"""Charts that make sense, everywhere a chart is drawn in a deck or a document (docs/CHARTS.md § Présentations et
documents). One set of rules for the canvas writer (``::: chart``), the official series (get_statistics), the chat
chart inserted into a deck, the office files (make_slides / make_document) and the exports:

- ``sense``: the chart reshaped where a reader would be misled — a type that fits the data (a time series is a line,
  categories are bars sorted by value, parts of a whole of at most 5 slices may be a pie, several series compared are
  grouped bars), no pie of years or of more than 5 slices, no « Total » row next to its parts, at most 4 series.
  The model's explicit type stays unless it is one of these known false triggers. Returns None when the figures
  cannot be one honest chart (mixed units): the caller keeps them as a table;
- ``look``: the one layout every renderer reads (canvas preview, .pptx native chart, .docx picture): horizontal bars
  for long labels or many categories, bars from zero, a line on a round range, values or an axis, gaps kept;
- ``headlines``: two or three true statements computed from the figures (« Le chômage recule de 0,7 pt depuis 2020 »),
  the takeaway shown under the chart's title and offered to the writer; arithmetic on the chart's own figures only;
- ``describe``: the full text alternative (type, points, range with unit, trend, source) for screen readers and for
  the alt text of the exported chart;
- ``source_line``: « Source : Banque mondiale (…) · CC BY 4.0 »; the provenance keywords (request, model…) are never printed;
- ``guard``: the deterministic checks of the bench (scripts/bench_charts.py, family deck_chart_sense) — a safety net,
  never the choice itself (CLAUDE.md: le modèle décide, pas des regex).

Nothing here reaches the network or invents a figure: every number written comes from the chart's own rows.
"""

from __future__ import annotations

import math
import re

from birds.harness.tools.chart import _SHARE_WORDS, _TOTAL, LINE_ASK, label_shape, suggest_type

MAX_SERIES = 4  # more series than this cannot be told apart at 360 px
MAX_SLICES = 5  # a pie of more slices is read as bars
MAX_VALUE_LABELS = 16  # above this, an axis and gridlines instead of a value on every bar
LONG_LABEL = 14  # a label longer than this (or more than 8 categories): horizontal bars
MAX_VERTICAL = 8
_PROVENANCE = {"request", "file", "web", "model", "data", "user", "statistics", "market", "insert"}
_PIE_WORDS = re.compile(r"\b(?:camembert|pie|donut|secteurs?|anneau|doughnut)\b", re.I)


def _num(v) -> float | None:
    return float(v) if isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v) else None


def fmt(v: float | None, lang: str = "fr", unit: str = "") -> str:
    """12345.6 -> « 12 346 » (fr) / « 12,346 » (en); one decimal under 100 when it has one."""
    if v is None:
        return "—"
    s = f"{v:,.1f}" if abs(v) < 100 and not float(v).is_integer() else f"{v:,.0f}"
    if lang != "en":
        s = s.replace(",", " ").replace(".", ",")
    if unit:
        s += ("" if unit == "%" and lang == "en" else " " if unit in ("%", "€", "$", "£") else " ") + unit
    return s


def _values(part: dict) -> list[float]:
    return [x for r in part.get("rows") or [] for x in (_num(v) for v in list(r)[1:]) if x is not None]


def _is_total(rows: list[list], width: int) -> bool:
    if len(rows) < 3 or not _TOTAL.match(str(rows[-1][0])):
        return False
    for j in range(1, width):
        last = _num(rows[-1][j]) if j < len(rows[-1]) else None
        if last is None:
            return False
        parts = sum((_num(r[j]) or 0.0) for r in rows[:-1] if j < len(r))
        if abs(last - parts) > 0.01 * max(abs(last), 1e-9):
            return False
    return True


def _share(part: dict, request: str) -> bool:
    """Parts of a whole: shares in % that add up to about 100, or the words say so (« répartition », « part »)."""
    vals = [_num(r[1]) for r in part.get("rows") or [] if len(r) > 1]
    if not vals or any(v is None or v < 0 for v in vals):
        return False
    words = f"{request} {part.get('title') or ''}"
    return (part.get("unit") == "%" and 95 <= sum(vals) <= 105) or bool(_SHARE_WORDS.search(words))


def sense(part: dict, lang: str = "fr", request: str = "", explicit: bool = False) -> tuple[dict | None, list[str]]:
    """(the chart part reshaped, notes) — see the module doc. ``part`` has the canvas shape {type, unit, title,
    columns, rows}; ``explicit``: the USER named the type (never the model's own attribute). None: not one chart."""
    notes: list[str] = []
    cols = list(part.get("columns") or [])
    rows = [list(r) for r in part.get("rows") or [] if isinstance(r, list) and r]
    rows = [r for r in rows if any(_num(v) is not None for v in r[1:])]
    if len(rows) < 1 or len(cols) < 2:
        return None, ["no figure to draw"]
    width = len(cols)
    if width - 1 > MAX_SERIES:
        width = MAX_SERIES + 1
        cols, rows = cols[:width], [r[:width] for r in rows]
        notes.append(f"series_cut:{MAX_SERIES}")
    if _is_total(rows, width):
        notes.append(f"total_dropped:{rows[-1][0]}")
        rows = rows[:-1]
    out = {**part, "columns": cols, "rows": rows}
    labels = [str(r[0]) for r in rows]
    shape = label_shape(labels)
    series = width - 1
    asked = f"{request} {part.get('title') or ''}"
    kind = part.get("type") if part.get("type") in ("bar", "line", "pie") else None
    if kind is None:
        vals = [_num(r[1]) for r in rows] if series == 1 else []
        kind, _ = suggest_type(labels, vals, part.get("unit") or None, asked, series)
        notes.append(f"type_from_data:{kind}")
    if kind == "line" and len(rows) >= 2 and shape != "time" and not LINE_ASK.search(request or ""):
        kind = "bar"  # a line through categories or quarters compared suggests a continuity that is not there
        notes.append("line_to_bar:categories")
    if kind == "line" and len(rows) < 2:
        kind = "bar"
        notes.append("line_to_bar:one_point")
    if kind == "pie":
        why = (
            "series" if series > 1 else
            "time" if shape == "time" and not (explicit and _PIE_WORDS.search(request or "")) else
            "negative" if any((_num(r[1]) or 0) < 0 for r in rows) else
            "slices" if len(rows) > MAX_SLICES else
            "not_share" if not _share(out, request) and not (explicit and _PIE_WORDS.search(request or "")) else ""
        )  # fmt: skip
        if why:
            kind = "line" if why == "time" and len(rows) >= 3 else "bar"
            notes.append(f"pie_to_{kind}:{why}")
    if kind == "bar" and series == 1 and shape == "category" and len(rows) >= 3:
        order = sorted(range(len(rows)), key=lambda k: -(_num(rows[k][1]) if _num(rows[k][1]) is not None else -1e300))
        if order != list(range(len(rows))):
            out["rows"] = rows = [rows[k] for k in order]
            notes.append("sorted_by_value")
    if kind == "pie":
        out["rows"] = rows = sorted(rows, key=lambda r: -(_num(r[1]) or 0))
    out["type"] = kind
    out["look"] = look(out)
    lines = headlines(out, lang)
    if lines:
        out["headline"] = lines[0]
    return out, notes


def _nice(span: float) -> float:
    if span <= 0:
        return 1.0
    step = 10 ** math.floor(math.log10(span / 4))
    for m in (1, 2, 2.5, 5, 10):
        if span / (step * m) <= 5:
            return step * m
    return step * 10


def look(part: dict) -> dict:
    """The one layout every renderer follows: {'orient': 'v'|'h', 'ymin', 'ymax', 'step', 'labels': 'values'|'axis',
    'break': the value axis does not start at zero (a line only, said on the axis)}."""
    kind = part.get("type") or "bar"
    rows = part.get("rows") or []
    labels = [str(r[0]) for r in rows]
    series = max(1, len(part.get("columns") or []) - 1)
    vals = _values(part)
    out: dict = {"labels": "values" if len(rows) * series <= MAX_VALUE_LABELS else "axis"}
    if kind == "pie" or not vals:
        return out
    long_labels = max((len(x) for x in labels), default=0) > LONG_LABEL or len(labels) > MAX_VERTICAL
    out["orient"] = "h" if kind == "bar" and long_labels else "v"
    lo, hi = min(vals), max(vals)
    # a stock or a count the tool marked (``zero``: a population, a GDP) is drawn from zero, its true scale (owner's
    # report 11/12/2026: 29 000 → 30 200 read as a collapse); the chat card follows the same rule (chart.js lineAxis)
    zero = (part.get("look") or {}).get("zero") is True or part.get("zero") is True
    if zero and lo >= 0:
        out["zero"] = True
    if kind == "bar" or lo <= 0 or lo < 0.5 * hi or zero:
        lo = min(0.0, lo)  # bars always start at zero; a line too when its lowest point is not far from it
    step = _nice((max(hi, 0.0) if kind == "bar" else hi) - lo or abs(hi) or 1.0)
    ymin = math.floor(lo / step) * step
    ymax = math.ceil(hi / step) * step
    if ymax <= ymin:
        ymax = ymin + step
    if hi <= 0 and kind == "bar":
        ymax = 0.0
    out.update({"ymin": _clean(ymin), "ymax": _clean(ymax), "step": _clean(step), "break": bool(ymin > 0)})
    return out


def _clean(v: float) -> float | int:
    v = round(v, 10)
    return int(v) if float(v).is_integer() else v


def headlines(part: dict, lang: str = "fr") -> list[str]:
    """Two or three true statements about the chart, the most telling first. Arithmetic on its own figures only."""
    rows = [r for r in part.get("rows") or [] if len(r) > 1]
    cols = part.get("columns") or []
    unit = str(part.get("unit") or "")
    en = lang == "en"
    out: list[str] = []
    if not rows:
        return out
    series = len(cols) - 1
    shape = label_shape([str(r[0]) for r in rows])
    if series == 1 and (part.get("type") == "line" or shape == "time"):
        pts = [(str(r[0]), _num(r[1])) for r in rows if _num(r[1]) is not None]
        if len(pts) >= 2:
            (a_l, a), (b_l, b) = pts[0], pts[-1]
            if unit == "%":
                d = round(b - a, 1)
                verb = ("rises" if d > 0 else "falls" if d < 0 else "is stable") if en else (
                    "progresse" if d > 0 else "recule" if d < 0 else "est stable")  # fmt: skip
                gap = "" if d == 0 else f" {('by ' if en else 'de ')}{fmt(abs(d), lang)} pt"
                out.append(f"{_subject(part, lang)} {verb}{gap} {'since' if en else 'depuis'} {a_l}")
            elif a > 0:
                pct = round((b - a) / a * 100)
                sign = "+" if pct >= 0 else "−"
                out.append(f"{sign}{fmt(abs(pct), lang)} % {'between' if en else 'entre'} {a_l} "
                           f"{'and' if en else 'et'} {b_l}")  # fmt: skip
            out.append(f"{b_l} : {fmt(b, lang, unit)}" if not en else f"{b_l}: {fmt(b, lang, unit)}")
            top = max(pts, key=lambda p: p[1])
            if top[0] != b_l:
                out.append(f"Peak in {top[0]}: {fmt(top[1], lang, unit)}" if en else
                           f"Pic en {top[0]} : {fmt(top[1], lang, unit)}")  # fmt: skip
        return out[:3]
    if series == 1:
        pts = [(str(r[0]), _num(r[1])) for r in rows if _num(r[1]) is not None]
        if not pts:
            return out
        top = max(pts, key=lambda p: p[1])
        total = sum(v for _, v in pts)
        if part.get("type") == "pie" and total > 0:
            share = round(top[1] / total * 100)
            out.append(f"{top[0]}: {share} % of the total" if en else f"{top[0]} : {share} % du total")
        out.append(f"{top[0]} {'leads with' if en else 'en tête avec'} {fmt(top[1], lang, unit)}")
        low = min(pts, key=lambda p: p[1])
        if len(pts) >= 2 and low[1] > 0 and top[1] / low[1] >= 1.5:
            ratio = round(top[1] / low[1], 1)
            out.append(f"{top[0]} : {fmt(ratio, lang)} × {low[0]}" if not en else f"{top[0]}: {fmt(ratio, lang)}× {low[0]}")
        return out[:3]
    # Several series. Comparing them on the last row is only true for periods (« En 2025, B en tête ») and for series
    # in one unit: « Orders » against « Revenue (k€) » on the last region is no finding (audit 16/12/2026, DOC-6).
    own = [m[1].strip().lower() if (m := re.search(r"\(([^()]{1,12})\)\s*$", str(c))) else "" for c in cols[1:]]
    if shape == "time" and len(set(own)) == 1:
        last = rows[-1]
        vals = [(str(cols[j]), _num(last[j])) for j in range(1, len(cols)) if j < len(last) and _num(last[j]) is not None]
        if vals:
            top = max(vals, key=lambda p: p[1])
            out.append(f"{'In' if en else 'En'} {last[0]}, {top[0]} {'leads' if en else 'en tête'} "
                       f"({fmt(top[1], lang, unit)})")  # fmt: skip
        return out[:3]
    if shape == "time":
        return out
    # Categories: the leader of each series, with that series' own figure (its unit is in its name).
    for j in range(1, len(cols)):
        pts = [(str(r[0]), _num(r[j])) for r in rows if j < len(r) and _num(r[j]) is not None]
        if len(pts) >= 2:
            top = max(pts, key=lambda p: p[1])
            shared = unit if len(set(own)) == 1 and not own[0] else ""
            out.append(f"{cols[j]}{': ' if en else ' : '}{top[0]} {'leads' if en else 'en tête'} "
                       f"({fmt(top[1], lang, shared)})")  # fmt: skip
    return out[:3]


def _subject(part: dict, lang: str) -> str:
    cols = part.get("columns") or []
    name = str(cols[1]) if len(cols) > 1 and cols[1] and cols[1] not in ("%", "Valeur", "Value") else ""
    return name or ("The value" if lang == "en" else "La valeur")


_KIND = {"fr": {"bar": "Barres", "barh": "Barres horizontales", "line": "Courbe", "pie": "Anneau"},
         "en": {"bar": "Bar chart", "barh": "Horizontal bar chart", "line": "Line chart", "pie": "Doughnut chart"}}


def describe(part: dict, lang: str = "fr") -> str:
    """The full text alternative: type, title, points, range with unit, takeaway, source (screen readers, alt text
    of the exported chart). Never cut at a fixed length: the data table holds every figure."""
    lg = "en" if lang == "en" else "fr"
    lk = part.get("look") or look(part)
    kind = "barh" if part.get("type") == "bar" and lk.get("orient") == "h" else part.get("type") or "bar"
    rows = part.get("rows") or []
    unit = str(part.get("unit") or "")
    vals = _values(part)
    series = [str(c) for c in (part.get("columns") or [])[1:]]
    bits = [f"{_KIND[lg].get(kind, kind)} « {part.get('title') or ''} »".replace(" « »", "")]
    n = len(rows)
    bits.append(f"{n} {'points' if lg == 'en' else 'points'}" + (
        f", {len(series)} {'series' if lg == 'en' else 'séries'} ({', '.join(series)})" if len(series) > 1 else ""))
    if vals:
        bits.append(("from " if lg == "en" else "de ") + fmt(min(vals), lang, unit) + (" to " if lg == "en" else " à ")
                    + fmt(max(vals), lang, unit))  # fmt: skip
    if rows:
        bits.append(f"{rows[0][0]} → {rows[-1][0]}" if part.get("type") == "line" else "")
    if part.get("headline"):
        bits.append(str(part["headline"]))
    src = source_line(part.get("src") or part.get("source"), lang)
    if src:
        bits.append(src)
    return ". ".join(b[:1].upper() + b[1:] for b in bits if b) + "."


def src_of(spec: dict, filename: str = "") -> dict:
    """A structured source {label, url, licence} for a chart spec of the chat or a tool (data_source of an open-data
    series, the user's own figures, a file). {} when the figures have no source to print (the model's own)."""
    ds = spec.get("data_source") if isinstance(spec.get("data_source"), dict) else None
    if ds is None and isinstance(spec.get("src"), dict):
        ds = spec["src"]
    if ds and ds.get("label"):
        return {"label": str(ds.get("label"))[:120],
                "dataset": str(ds.get("dataset") or "")[:80],
                "url": str(ds.get("url") or "")[:300] if str(ds.get("url") or "").startswith("https://") else "",
                "licence": str(ds.get("licence") or ds.get("license") or "")[:60]}  # fmt: skip
    s = spec.get("source")
    if isinstance(s, dict) and s.get("label"):
        return src_of({"data_source": s})
    if s == "request":
        return {"label": "user", "dataset": "", "url": "", "licence": ""}
    if s == "file":
        return {"label": "file", "dataset": filename[:120], "url": "", "licence": ""}
    if isinstance(s, str) and s.strip() and s.strip().lower() not in _PROVENANCE:
        return {"label": s.strip()[:120], "dataset": "", "url": "", "licence": ""}
    return {}


def source_line(src, lang: str = "fr") -> str:
    """« Source : Eurostat (une_rt_a) · CC BY 4.0 » — or « Source : vos chiffres », « Source : ventes.xlsx »."""
    en = lang == "en"
    if isinstance(src, str):
        src = src_of({"source": src})
    if not isinstance(src, dict) or not src.get("label"):
        return ""
    label = str(src["label"])
    if label == "user":
        label = "your figures" if en else "vos chiffres"
    elif label == "file":
        label = str(src.get("dataset") or ("your file" if en else "votre fichier"))
    elif src.get("dataset") and src["dataset"] not in label:
        label += f" ({src['dataset']})"
    lic = str(src.get("licence") or "")
    head = str(src["label"]).strip()
    if head and lic.lower().startswith(head.lower() + ","):  # « Eurostat, réutilisation autorisée… »: named once
        lic = lic[len(head) + 1 :].strip()
    return ("Source: " if en else "Source : ") + label + (f" · {lic}" if lic else "")


# ------------------------------------------------------------------ the guard (bench and tests: a safety net)


def guard(part: dict, request: str = "") -> list[str]:
    """Every rule a deck or document chart breaks; [] when it passes. Checked on the final part (after ``sense``)."""
    bad: list[str] = []
    kind = part.get("type")
    rows = part.get("rows") or []
    cols = part.get("columns") or []
    labels = [str(r[0]) for r in rows]
    shape = label_shape(labels)
    lk = part.get("look") or {}
    if kind == "pie" and (len(rows) > MAX_SLICES or len(cols) > 2 or shape == "time"
                          or any((_num(r[1]) or 0) < 0 for r in rows)):  # fmt: skip
        bad.append("pie")
    if kind == "line" and shape != "time" and len(rows) >= 2 and not LINE_ASK.search(request or ""):
        bad.append("line_over_categories")
    if len(cols) - 1 > MAX_SERIES:
        bad.append("series")
    if _is_total(rows, len(cols)):
        bad.append("total_row")
    if kind == "bar" and _values(part) and (lk.get("ymin") or 0) > 0:  # no look: the renderers start bars at zero
        bad.append("bars_not_from_zero")
    if kind == "bar" and (max((len(x) for x in labels), default=0) > LONG_LABEL or len(labels) > MAX_VERTICAL) \
            and lk.get("orient") != "h":
        bad.append("unreadable_360")
    if not str(part.get("title") or "").strip():
        bad.append("no_title")
    if not part.get("headline"):
        bad.append("no_headline")
    if not source_line(part.get("src") or part.get("source")):
        bad.append("no_source")
    return bad


# ------------------------------------------------------------------ a whole deck or document (canvas)


def as_table(part: dict, lang: str = "fr") -> dict:
    """The figures of a chart that cannot be one honest chart, kept as a table (nothing is lost)."""
    cols = [str(c) for c in part.get("columns") or []]
    rows = [[str(r[0])] + [fmt(_num(v), lang) if _num(v) is not None else "—" for v in list(r)[1:]]
            for r in part.get("rows") or []]  # fmt: skip
    return {"t": "table", "rows": [cols] + rows}


def finish(part: dict, lang: str = "fr", request: str = "", explicit: bool = False) -> tuple[dict | None, list[str]]:
    """``sense`` then the text alternative: the part ready to show and export, or None (keep it as a table)."""
    if part.get("mixed"):
        return None, ["units differ between values"]
    out, notes = sense(part, lang, request, explicit)
    if out is not None:
        out["alt"] = describe(out, lang)[:1200]
    return out, notes


def grounded(spec: dict, known: str | None, user: str = "", lang: str = "fr",
             series: list[dict] | None = None) -> dict | None:  # fmt: skip
    """A chart the office engine read from the model's bullets or tables (office_plan.series_of,
    office_doc.table_series): drawn only when every value is a figure of ``known`` (the person's words, their files,
    the pages and tools of the run), made sensible, credited « vos chiffres » when they are all the person's. None:
    the figures stay as text. ``known`` None: no check asked (a direct call of the engine, its tests)."""
    from birds.canvas import figures

    vals = [float(v) for r in spec.get("rows") or [] for v in list(r)[1:] if _num(v) is not None]
    if known is not None:
        have = figures.numbers(known)
        if not vals or not all(any(abs(v - h) <= 1e-9 * max(1.0, abs(h)) for h in have) for v in vals):
            return None
    out, _ = finish({**spec}, lang, user)
    if out is None:
        return None
    if known is not None and figures.user_chart(out, user):
        out["src"] = {"label": "user"}
        out["alt"] = describe(out, lang)[:1200]
    elif known is not None:
        # every figure from one series a tool of the run returned (get_statistics…): its source and licence
        for c in series or []:
            have = {round(float(v), 9) for r in c.get("rows") or [] for v in list(r)[1:] if _num(v) is not None}
            src = src_of(c)
            if src and src.get("label") not in ("user", "file") and all(round(v, 9) in have for v in vals):
                out["src"] = src
                out["alt"] = describe(out, lang)[:1200]
                break
    return out


def _sig(p: dict) -> str:
    return repr((p.get("type"), p.get("unit"), p.get("rows")))


def _points(p: dict) -> set[tuple[str, int, float]]:
    """The (label, series, value) points of a chart, whatever its type or order."""
    return {(str(r[0]), j, round(float(v), 9)) for r in p.get("rows") or [] if r
            for j, v in enumerate(list(r)[1:]) if _num(v) is not None}  # fmt: skip


def _provenance(p: dict, base: list[dict]) -> dict | None:
    """The chart of the version before whose figures this one redraws (« passe le graphique en barres », reordered,
    fewer points): every point of ``p`` is a point of that chart, in the same unit. Its provenance (where the
    figures come from, their source and licence) goes on with them; None when a figure is new."""
    mine = _points(p)
    if not mine:
        return None
    for old in base:
        if (old.get("origin") or old.get("src")) and (old.get("unit") or "") == (p.get("unit") or "") \
                and mine <= _points(old):  # fmt: skip
            return old
    return None


def localize(part: dict, lang: str = "fr") -> dict:
    """The takeaway, the text alternative and the source line of a chart written again in ``lang`` (a chart of the
    chat placed into an English document says « Source: your figures », never « vos chiffres »)."""
    out = dict(part)
    lines = headlines(out, lang)
    if lines:
        out["headline"] = lines[0]
    else:
        out.pop("headline", None)
    if out.get("src"):
        out["source"] = source_line(out["src"], lang).split(":", 1)[-1].strip()[:200]
    out["alt"] = describe(out, lang)[:1200]
    return out


def settle_doc(doc: dict, request: str = "", lang: str = "fr", repairs: list[str] | None = None,
               base: dict | None = None) -> int:  # fmt: skip
    """Every chart of a deck or document new in this version made sensible (``finish``), in place; a chart already
    in ``base`` unchanged keeps its harness fields (origin, source) and is not reshaped again (a user's own order
    stays). Returns the number of charts reshaped or kept as a table."""
    repairs = repairs if repairs is not None else []
    before = {_sig(p): p for b in (base or {}).get("blocks") or [] for p in b.get("parts") or []
              if p.get("t") == "chart"}  # fmt: skip
    changed = 0
    for b in doc.get("blocks") or []:
        parts = b.get("parts") or []
        for k, p in enumerate(parts):
            if p.get("t") != "chart":
                continue
            old = before.get(_sig(p))
            if old is not None:
                for key in ("origin", "src", "source", "headline", "look", "alt"):
                    if old.get(key) and not p.get(key):
                        p[key] = old[key]
                continue
            if not p.get("origin") and (was := _provenance(p, list(before.values()))) is not None:
                # the same figures redrawn (another type, another order): their source and licence stay with them
                for key in ("origin", "src", "source"):
                    if was.get(key) and not p.get(key):
                        p[key] = was[key]
                cols, wcols = list(p.get("columns") or []), list(was.get("columns") or [])
                if len(cols) == len(wcols) and all(str(c) in ("", str(p.get("unit") or ""), "Valeur", "Value", f"S{j}")
                                                   for j, c in enumerate(cols)):  # fmt: skip
                    p["columns"] = wcols  # the series' names the rewrite dropped (« France », not « % »)
            name = p.get("title") or b.get("title") or ""
            out, notes = finish(p, lang, request)
            if out is None:
                parts[k] = as_table(p, lang)
                repairs.append(f"chart '{name}' kept as a table ({'; '.join(notes)})")
                changed += 1
                continue
            reshaped = [n for n in notes if not n.startswith("type_from_data")]
            if reshaped:
                repairs.append(f"chart '{name}': {'; '.join(reshaped)}")
                changed += 1
            out.pop("mixed", None)
            parts[k] = out
    return changed


__all__ = ["MAX_SERIES", "MAX_SLICES", "as_table", "describe", "finish", "fmt", "guard", "headlines", "localize", "look",
           "sense", "settle_doc", "source_line", "src_of"]
