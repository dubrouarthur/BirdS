"""make_chart: check and normalise a chart a model asked for. The browser draws it (birds/web/static/chart.js).

The arguments have the make_sheet shape ({title, type?, columns, rows, unit?}); birds.harness.coerce already turned
the other shapes into it. Here every cell becomes a number (``"12,5 %"`` -> 12.5, unit %), and the chart is reshaped
where a reader would be misled otherwise (a Total row next to its parts, 20 pie slices). Every error names the cell
and says how to fix it, so a small model can call again. Nothing here writes a file or reaches the network.
"""

from __future__ import annotations

import math
import re
import unicodedata

from birds.harness.coerce import CHART_LABEL, CHART_SERIES, CHART_VALUE, _number
from birds.harness.guard import EXAMPLES, ToolError

MAX_ROWS, MAX_SERIES, MAX_CHARTS, MAX_SLICES = 50, 6, 3, 8
TYPES = ("bar", "line", "pie")
_EN_NAMES = {CHART_LABEL: "Label", CHART_VALUE: "Value"}
_OTHER = {"fr": "Autres", "en": "Other"}
_GAPS = {"", "-", "–", "—", "n/a", "na", "nd", "n.d.", "?", "null", "none", "nan"}
_SPACES = re.compile(r"[\s    ]+")
_PREFIX = re.compile(r"^([€$£])\s*")
_SPLIT = re.compile(r"^([-+−]?\s*[\d][\d\s.,]*)\s*([^\d\s.,][^\d]{0,7})?$")
_TOTAL = re.compile(r"^\s*(?:total|totaux|somme|sum|ensemble)\b", re.I)
_MONTHS = (
    "janvier|janv|jan|fevrier|fevr|fev|mars|mar|avril|avr|mai|juin|juillet|juil|aout|septembre|sept|sep|octobre|oct|"
    "novembre|nov|decembre|dec|january|february|feb|march|april|apr|may|june|jun|july|jul|august|aug|september|"
    "october|november|december"
)
_DAYS = (
    "lundi|lun|mardi|mercredi|mer|jeudi|jeu|vendredi|ven|samedi|sam|dimanche|dim|monday|mon|tuesday|tue|tues|"
    "wednesday|wed|thursday|thu|thurs|friday|fri|saturday|sat|sunday|sun"
)
_TEMPORAL = re.compile(
    rf"^(?:(?:19|20)\d\d\b|(?:{_MONTHS})\.?\b|[tqs]\d{{1,2}}\b|\d{{4}}-\d{{2}}(?:-\d{{2}})?\b|"
    rf"\d{{1,2}}/\d{{1,2}}(?:/\d{{2,4}})?\b|(?:{_DAYS})\.?\b|(?:semaine|week|mois|month|annee|year)\s*\d)",
    re.I,
)
_SHARE_WORDS = re.compile(r"r[ée]partition|\bparts?\b|\bshares?\b|camembert|\bpie\b", re.I)


def _plain(text: str) -> str:
    return unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower().strip()


class NotANumber(ValueError):
    pass


def chart_number(value, lang: str = "fr") -> tuple[float | int | None, str | None, bool]:
    """(number or None for a gap, unit peeled from the text or None, ambiguous). Raises NotANumber."""
    if value is None:
        return None, None, False
    if isinstance(value, bool):
        raise NotANumber("a true/false value is not a number")
    if isinstance(value, int | float):
        if not math.isfinite(value):
            raise NotANumber("not a finite number")
        return value, None, False
    s = _SPACES.sub(" ", str(value)).strip()
    if _plain(s) in _GAPS:
        return None, None, False
    if s.startswith("="):
        raise NotANumber("formula")
    if "," not in s:  # the plain case ("12", "12.5", "1 200"); a comma may be a decimal or a thousands separator
        try:
            return _number(s), None, False
        except ValueError:
            pass
    unit = None
    m = _PREFIX.match(s)
    if m:
        unit, s = m.group(1), s[m.end() :]
    m = _SPLIT.match(s)
    if not m:
        raise NotANumber("not a number")
    num, suffix = m.group(1).replace("−", "-"), (m.group(2) or "").strip()
    if suffix:
        if len(suffix) > 6 or unit:
            raise NotANumber("not a number")
        unit = suffix
    num = num.replace(" ", "")
    ambiguous = False
    if "." in num and "," in num:
        dec = "." if num.rfind(".") > num.rfind(",") else ","
        num = num.replace("," if dec == "." else ".", "").replace(",", ".")
    elif "," in num:
        if re.fullmatch(r"[-+]?\d{1,3}(?:,\d{3}){2,}", num):
            num = num.replace(",", "")
        elif re.fullmatch(r"[-+]?\d{1,3},\d{3}", num):
            ambiguous = True
            num = num.replace(",", ".") if lang != "en" else num.replace(",", "")
        else:
            num = num.replace(",", ".")
    elif re.fullmatch(r"[-+]?\d{1,3}(?:\.\d{3}){2,}", num):
        num = num.replace(".", "")
    try:
        n = float(num)
    except ValueError:
        raise NotANumber("not a number") from None
    if not math.isfinite(n):
        raise NotANumber("not a finite number")
    return (int(n) if n.is_integer() and "." not in num else n), unit, ambiguous


def _err(message: str) -> ToolError:
    return ToolError(
        f"invalid arguments for make_chart: {message}. Call make_chart again with corrected arguments, for example "
        f"{EXAMPLES['make_chart']}"
    )


def _label(value, i: int) -> str:
    if value is None or (isinstance(value, str) and not value.strip()):
        raise _err(f"rows/{i}/0: a label is missing")
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = " ".join(str(value).split())
    return text if len(text) <= 60 else text[:59].rstrip() + "…"


def _numbers_in(text: str) -> set[float]:
    """Every number written in a text, both readings of an ambiguous one ('1,234')."""
    out: set[float] = set()
    for m in re.finditer(r"[-+−]?\d[\d\s  .,]*", text or ""):
        raw = m.group(0).rstrip(" .,  ")
        for lang in ("fr", "en"):
            for cand in (raw, raw.replace(" ", "")):
                try:
                    n, _, _ = chart_number(cand, lang)
                except NotANumber:
                    continue
                if n is not None:
                    out.add(float(n))
        for part in re.split(r"[\s  ]+", raw):  # "10 et 12": each part on its own too
            try:
                n, _, _ = chart_number(part, "fr")
            except NotANumber:
                continue
            if n is not None:
                out.add(float(n))
    # « 2,1 millions » is also 2 100 000: the same figure, written out when rows of different scales are drawn
    # together (agent._same_scale; live 09/12/2026: Paris 2,1 millions next to Lyon 520 000)
    for m in _SCALED.finditer(text or ""):
        for lang in ("fr", "en"):
            try:
                n, _, _ = chart_number(m.group(1), lang)
            except NotANumber:
                continue
            if n is not None:
                out.add(round(float(n) * _SCALE[m.group(2).lower().rstrip("s")], 6))
    return out


_SCALE = {"k": 1e3, "millier": 1e3, "thousand": 1e3, "million": 1e6, "mn": 1e6, "milliard": 1e9, "md": 1e9,
          "billion": 1e9, "bn": 1e9}  # fmt: skip
_SCALED = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s?(k|milliers?|thousands?|millions?|mns?|milliards?|mds?|"
                     r"billions?|bn)\b", re.I)  # fmt: skip


# Periods compared side by side, not a time line: quarters, semesters, days of the week (« T1 », « 2e trimestre »,
# « Q3 », « lundi »). Months are a time line when they follow each other (janvier, février, mars), categories
# otherwise (« janvier, juillet »). Years, full dates, « T1 2025 », « semaine 12 »: a time series.
_PERIOD = re.compile(
    r"^(?:[tq]\s?[1-4]|s\s?[12]|h[12]|(?:trimestre|quarter|semestre|semester)\s*[1-4]|"
    r"[1-4]\s*(?:er|e|eme|nd|rd|th|st)?\s*(?:trimestre|semestre|quarter|semester)s?|"
    rf"(?:{_DAYS})\.?)$",
    re.I,
)
_MONTH_NO = (
    ("janv", 1), ("jan", 1), ("fev", 2), ("feb", 2), ("mars", 3), ("mar", 3), ("avr", 4), ("apr", 4), ("mai", 5),
    ("may", 5), ("juin", 6), ("jun", 6), ("juil", 7), ("jul", 7), ("aou", 8), ("aug", 8), ("sep", 9), ("oct", 10),
    ("nov", 11), ("dec", 12),
)
_MONTH_ONLY = re.compile(rf"^(?:{_MONTHS})\.?$", re.I)
# the user asks for a line (« courbe », « évolution », « trend »): the type the words name wins over the shape
LINE_ASK = re.compile(
    r"\b(?:courbes?|en\s+lignes?|line\s*(?:charts?|graphs?)?|[ée]volution|tendances?|trends?|progression|"
    r"au\s+fil\s+d|over\s+time)\b",
    re.I,
)


def _month_no(label: str) -> int | None:
    t = _plain(label).rstrip(".")
    if not _MONTH_ONLY.match(t):
        return None
    return next((n for k, n in _MONTH_NO if t.startswith(k)), None)


def label_shape(labels: list) -> str:
    """« time » (a time series: years, dates, « T1 2025 », months that follow each other), « period » (periods
    compared side by side: quarters, semesters, days, months that do not follow), or « category »."""
    plain = [_plain(x) for x in labels]
    if len(plain) < 2:
        return "category"
    if all(_PERIOD.match(x) for x in plain):
        return "period"
    months = [_month_no(x) for x in plain]
    if all(months):
        follow = all((b - a) % 12 == 1 for a, b in zip(months, months[1:], strict=False))
        return "time" if follow and len(months) >= 3 else "period"
    if all(_TEMPORAL.match(x) for x in plain):
        return "time"
    return "category"


def suggest_type(labels: list, values: list, unit: str | None = None, request: str = "", series: int = 1) -> tuple[str, str]:
    """(type, why) from the shape of the data: parts of a whole -> pie, a time series -> line, periods or
    categories compared -> bars. The words of the request (« courbe », « évolution ») may ask for a line."""
    vals = [v for v in values if v is not None]
    if series == 1 and vals and all(v >= 0 for v in vals) and len(labels) <= MAX_SLICES:
        total = sum(vals)
        if (unit == "%" and 95 <= total <= 105) or _SHARE_WORDS.search(request or ""):
            return "pie", "type 'pie' chosen (shares of a whole)"
    shape = label_shape(labels)
    if len(labels) >= 2 and LINE_ASK.search(request or ""):
        return "line", "type 'line' chosen (a trend is asked)"
    if shape == "time" and len(labels) >= 3:
        return "line", "type 'line' chosen (a time series)"
    if shape == "period":
        return "bar", "type 'bar' chosen (periods compared side by side)"
    return "bar", "type 'bar' chosen (categories compared)"


def _infer_type(rows: list[list], unit: str | None, request: str) -> tuple[str, str]:
    series = len(rows[0]) - 1 if rows else 0
    values = [r[1] for r in rows] if series == 1 else []
    return suggest_type([r[0] for r in rows], values, unit, request, series)


def normalize_chart(args: dict, lang: str = "fr", request: str = "", explicit: bool = False) -> tuple[dict, list[str]]:
    """(chart spec, notes). The spec is JSON-safe: {title, type, unit, columns, rows, notes, reshaped}."""
    notes: list[str] = []
    reshaped: list[dict] = []  # codes the browser translates (FR/EN); reshaped_text() says them to the model
    title = " ".join(str(args.get("title") or "").split())
    if len(title) > 120:
        title, _ = title[:119].rstrip() + "…", notes.append("title cut to 120 characters")
    columns = [" ".join(str(c).split())[:60] for c in (args.get("columns") or [])]
    if lang == "en":
        columns = [_EN_NAMES.get(c, re.sub(r"^Série (\d+)$", r"Series \1", c)) for c in columns]
    raw_rows = args.get("rows") or []
    if not raw_rows:
        raise _err("rows is empty: give at least one row, a label then its numbers")
    if len(raw_rows) > MAX_ROWS:
        raise _err(f"at most {MAX_ROWS} rows; group them (e.g. by month)")
    unit = " ".join(str(args.get("unit") or "").split())[:12] or None
    if not columns:
        raise _err("columns is empty: give the label column then one name per series")
    width = max(len(r) for r in raw_rows) if raw_rows else 0
    if len(columns) == 1 and width >= 2:
        columns.append(unit or ({"en": "Value"}.get(lang, CHART_VALUE)))
        notes.append("a series column was added")
    if len(columns) < 2:
        raise _err('columns needs the label column then at least one series, e.g. ["Mois", "Ventes"]')
    if len(columns) - 1 > MAX_SERIES:
        raise _err(f"at most {MAX_SERIES} series (columns after the label column)")
    rows: list[list] = []
    units: list[set[str]] = [set() for _ in columns[1:]]
    parsed_text, ambiguous = False, False
    for i, raw in enumerate(raw_rows):
        if not isinstance(raw, list):
            raise _err(f"rows/{i} must be a list: a label then its numbers")
        if len(raw) > len(columns):
            raise _err(
                f"rows/{i} has {len(raw)} cells but there are {len(columns)} columns. Give one label then one "
                "number per series"
            )
        if len(raw) < len(columns):
            notes.append(f"rows/{i}: missing cells left empty")
            raw = list(raw) + [None] * (len(columns) - len(raw))
        row = [_label(raw[0], i)]
        for j, cell in enumerate(raw[1:], 1):
            try:
                n, u, amb = chart_number(cell, lang)
            except NotANumber as e:
                if str(e) == "formula":
                    raise _err(f"rows/{i}/{j} is a formula; write the computed number") from None
                raise _err(
                    f"rows/{i}/{j}: {str(cell)[:40]!r} is not a number. Write numbers only, e.g. 12 or 12.5; put "
                    "the unit in 'unit'"
                ) from None
            if isinstance(cell, str) and n is not None:
                parsed_text = True
            ambiguous |= amb
            if u:
                units[j - 1].add(u)
            row.append(n)
        rows.append(row)
    if parsed_text:
        notes.append("numbers read from text")
    if ambiguous:
        notes.append(
            "'1,234'-style numbers read as " + ("1.234 (French decimal comma)" if lang != "en" else "1234 (thousands)")
        )
    for j, us in enumerate(units):
        if len(us) > 1:
            raise _err(f"series '{columns[j + 1]}' mixes {' and '.join(sorted(us))}: one unit per series")
    peeled = set().union(*units) if units else set()
    if not unit and len(peeled) == 1:
        unit = next(iter(peeled))
        notes.append(f"unit '{unit}' read from the values")
    elif not unit and len(peeled) > 1:
        notes.append("units differ between series: no common unit")
    for j in range(1, len(columns)):
        if all(r[j] is None for r in rows):
            raise _err(f"series '{columns[j]}' has no number: give at least one")
    kind = args.get("type") if args.get("type") in TYPES else None
    total_row = (
        len(rows) >= 3
        and _TOTAL.match(rows[-1][0])
        and all(
            rows[-1][j] is not None
            and abs(rows[-1][j] - sum(r[j] or 0 for r in rows[:-1])) <= 0.01 * max(abs(rows[-1][j]), 1e-9)
            for j in range(1, len(columns))
        )
    )
    if kind is None:
        kind, why = _infer_type(rows[:-1] if total_row else rows, unit, request)
        notes.append(why)
    elif (
        kind == "line"
        and not explicit
        and len(rows) >= 2
        and label_shape([r[0] for r in rows]) != "time"
        and not LINE_ASK.search(request or "")
    ):
        # a line drawn through categories or quarters compared side by side (« T1, T2, T3, T4 ») suggests a
        # continuity that is not there: bars, unless the user asked for a line (live, 02/12/2026)
        kind = "bar"
        notes.append("type 'bar' used: these labels are categories or periods compared, not a time series")
    if total_row and kind in ("bar", "pie"):
        rows_total_label = rows.pop()[0]
        reshaped.append({"code": "total_dropped", "label": rows_total_label})
    if kind == "line" and len(rows) < 2:
        kind = "bar"
        reshaped.append({"code": "line_to_bar"})
    if kind == "pie":
        if len(columns) > 2:
            raise _err("a pie shows one series; use type bar to compare several")
        if any(r[1] is not None and r[1] < 0 for r in rows):
            raise _err("a pie cannot show a negative value; use type bar")
        gaps = [r[0] for r in rows if r[1] is None]
        if gaps:
            rows = [r for r in rows if r[1] is not None]
            reshaped.append({"code": "empty_dropped", "n": len(gaps), "items": gaps[:5]})
        if sum(r[1] for r in rows) <= 0:
            raise _err("a pie needs a total above 0")
        if len(rows) > MAX_SLICES:
            keep = sorted(range(len(rows)), key=lambda k: -rows[k][1])[: MAX_SLICES - 1]
            folded = [rows[k] for k in range(len(rows)) if k not in keep]
            other = sum(r[1] for r in folded)
            rows = [rows[k] for k in sorted(keep)] + [[_OTHER.get(lang, _OTHER["fr"]), round(other, 10)]]
            reshaped.append(
                {"code": "folded", "n": len(folded), "label": rows[-1][0], "items": [r[0] for r in folded[:6]]}
            )
    spec = {
        "title": title or ("Graphique" if lang != "en" else "Chart"),
        "type": kind,
        "unit": unit or "",
        "columns": columns,
        "rows": rows,
        "notes": notes + [reshaped_text(r) for r in reshaped],
        "reshaped": reshaped,
    }
    return spec, spec["notes"]


def reshaped_text(item: dict) -> str:
    """One reshaping, in English, for the model and the logs (the browser shows its own FR/EN sentence)."""
    items = ", ".join(item.get("items") or [])
    return {
        "total_dropped": f"'{item.get('label')}' row dropped: it would dwarf the bars",
        "line_to_bar": "a line needs at least 2 points: shown as bars",
        "empty_dropped": f"empty slices dropped: {items}",
        "folded": f"{item.get('n')} small slices grouped in '{item.get('label')}': {items}",
    }.get(item.get("code"), str(item.get("code")))


def chart_source(spec: dict, ctx) -> str:
    """Where the numbers come from: the user's words, a file they gave, the web, or the model itself. A chart is
    credited to a file or the web only when every one of its numbers is in what those tools actually returned: a
    search that found no figures does not turn figures the model made up into web data."""
    values = [float(v) for r in spec["rows"] for v in r[1:] if v is not None]
    if not values:
        return "model"

    def found_in(*texts) -> bool:
        seen: set[float] = set()
        for text in texts:
            seen |= _numbers_in(text)
        return all(v in seen for v in values)

    if found_in(ctx.request):
        return "request"
    if getattr(ctx, "said", "") and found_in(ctx.request, ctx.said):
        # « fais un graphique de l'évolution du budget » two messages after « le budget évoluera de 100 à 120 puis
        # 165 puis 178 euros »: the person's own figures, given earlier in the conversation (owner report 09/12/2026)
        return "request"
    # « trie par valeur », « en camembert » under a chart: the rows of the chart just shown keep that chart's source
    # (the harness set it from the structured chart the app sent back, followup.previous_chart)
    carried = getattr(ctx, "carried_chart", None)
    prev = getattr(ctx, "edit_of", None)
    if not carried and isinstance(prev, dict) and prev.get("source") in ("request", "file", "web", "data", "example",
                                                                          "answer"):
        # an app that sent the memo line only (no structured chart): the chart it describes, with its own source
        carried = (prev["source"], [float(v) for r in prev.get("rows") or [] for v in r[1:]
                                    if isinstance(v, int | float) and not isinstance(v, bool)])  # fmt: skip
    if carried and carried[0] in ("request", "file", "web", "data", "example", "answer"):
        folded = {r.get("label") for r in spec.get("reshaped") or [] if r.get("code") == "folded"}  # « Autres »: a sum
        own = [float(v) for r in spec["rows"] if r[0] not in folded for v in r[1:] if v is not None]
        if all(v in set(carried[1]) | _numbers_in(ctx.request) for v in own):
            return carried[0]
    fetched = getattr(ctx, "fetched", [])
    files = [t for k, t in fetched if k == "file"]
    if (ctx.message != ctx.request or files) and found_in(ctx.message, *files):
        return "file"
    web = [t for k, t in fetched if k == "web"]
    if web and found_in(ctx.request, *web):
        return "web"
    if getattr(ctx, "prior", "") and found_in(ctx.request, ctx.prior):
        # « mets ça en graphique » under an answer with figures: the figures the user just read, charted as they are
        # and tagged as such (« Chiffres de la réponse précédente »), never as data Bird checked
        return "answer"
    if asks_example(ctx.request or ""):
        return "example"  # the user asked for made-up figures: drawn, labelled « Exemple fictif »
    return "model"


# the user asks in so many words for figures that are not real (« un exemple fictif », « avec des données inventées »,
# « dummy data », « invente des chiffres »): the one case where make_chart draws numbers no one gave, under an
# « Exemple fictif » tag. A guard, not a router: the word of fiction must qualify the figures themselves (« fake
# news », « personnages imaginaires », « billets factices » are subjects, not an ask), and a refusal of them (« sans
# chiffres inventés », « no dummy data », « pas des chiffres bidons ») is never read as one (review of audit 4).
# French puts the adjective after its noun (« données fictives », « un graphique fictif »), English before it
# (« dummy data », « a made-up chart »): each language in its own order, so « chart the sample of values » or « graphique
# des fake news » never reads as one
_FR_NOUN = r"(?:donn[ée]es|chiffres|valeurs|nombres|graphiques?|exemples?)"
_FR_AFTER = (
    r"(?:fictifs?|fictives?|fictionnel(?:le)?s?|invent[ée]e?s?|imaginaires?|bidons?|factices?|al[ée]atoires?|"
    r"d'exemple)"
)
_EN_NOUN = r"(?:data|numbers|figures|values|charts?|graphs?|examples?)"
_EN_BEFORE = r"(?:fictional|fictitious|made[-\s]up|dummy|fake|mock|placeholder|sample|example|random)"
_GLUE = r"(?!(?:of|de|des|du|d'|the|a|an|le|la|les|un|une)\b)"  # one word between, never « of », « de », « the »
EXAMPLE_ASK = re.compile(
    rf"\b(?:{_FR_NOUN}\s+(?:{_GLUE}[\w'-]+\s+)?{_FR_AFTER}|(?:fausses?|faux)\s+{_FR_NOUN}"
    rf"|{_EN_BEFORE}\s+(?:{_GLUE}[\w'-]+\s+)?{_EN_NOUN}"
    rf"|(?:inventez?|imagine[sz]?)\s+(?:des\s+|les\s+|quelques\s+)?{_FR_NOUN}|make\s+up\s+(?:some\s+)?{_EN_NOUN})\b",
    re.I,
)
# a refusal just before (same clause): « sans », « pas de / des », « aucun », « no », « without », « don't use »…
_REFUSED = re.compile(
    r"\b(?:sans|pas|aucune?s?|jamais|ni|no|not|without|never|avoid|[ée]vite[rz]?|don'?t|do\s+not)"
    r"(?:\s+[^\s,.;:!?()]+){0,2}\s*$",
    re.I,
)


def asks_example(text: str) -> bool:
    """Does the user ask for made-up figures (and not refuse them)?"""
    return any(not _REFUSED.search(text[: m.start()]) for m in EXAMPLE_ASK.finditer(text or ""))
MADE_UP = (
    "these figures are not in the request, a file or a tool result: nothing was drawn. Do not call make_chart with "
    "figures of your own. Ask the user for their figures, or fetch a source first (get_statistics for public "
    "statistics, web_search for the rest), then draw what it returned"
)


def _workbook_way(ctx) -> str:
    """One spreadsheet (owner 12/12/2026): the conversation holds a workbook Bird wrote with make_excel; a chart of
    its figures belongs IN it (live 12/12/2026: « fais-en un graphique » drew invented figures here, refused, and the
    workbook was not shown again). Its name, for the model's next call; « » when there is none."""
    if not getattr(ctx, "docs_native", False):
        return ""
    try:
        from birds.harness import doccode, officetools

        for f in reversed(officetools.families(ctx.workspace)):
            got = officetools.resolve(ctx.workspace, f["latest"])
            if got is not None and f["latest"].lower().endswith(".xlsx") and doccode.current(ctx, got[0]):
                return (f". The workbook {f['name']} of this conversation holds the figures: a chart of it is made IN "
                        f"it, with make_excel path=\"{f['name']}\" (s.chart in its script), or shown again as it is "
                        "with path alone when it already has that chart")  # fmt: skip
    except Exception:  # noqa: BLE001 - the refusal stands without the hint
        return ""
    return ""


def _fmt(v) -> str:
    return f"{v:g}" if isinstance(v, float) else str(v)


def _next_version(spec: dict, prev: dict) -> None:
    """« Trie par valeur », « en camembert plutôt » under a chart (followup.apply_chart_edit): the chart redrawn is
    the next version of the one shown, with the colours the user named on labels or series it still has, and its
    horizontal bars while it stays a bar chart (birds/harness/chartedit.py keeps the same state)."""
    labels, series = {str(r[0]) for r in spec["rows"]}, set(spec["columns"][1:])
    colors = {}
    for kind, names in (("points", labels), ("series", series)):
        keep = {k: v for k, v in ((prev.get("colors") or {}).get(kind) or {}).items() if k in names}
        if keep:
            colors[kind] = keep
    if colors:
        spec["colors"] = colors
    if prev.get("horizontal") and spec["type"] == "bar":
        spec["horizontal"] = True
    spec["version"] = int(prev.get("version") or 1) + 1


def make_chart(args: dict, ctx) -> str:
    if len(ctx.charts) >= MAX_CHARTS:
        raise ToolError(f"at most {MAX_CHARTS} charts per request: answer the user now")
    if args.get("type") in V2_TYPES:
        return _make_chart_v2(args, ctx)  # data analysis extension: richer types, values checked at the source
    spec, notes = normalize_chart(args, ctx.lang, ctx.request)
    spec = {"id": f"c{len(ctx.charts) + 1}", **spec, "source": chart_source(spec, ctx)}
    if spec["source"] == "model":  # CLAUDE.md: a widget comes from the user or a tool, never from the model's text
        raise ToolError(MADE_UP + _workbook_way(ctx))
    if (prev := getattr(ctx, "edit_of", None)) and not ctx.charts:
        _next_version(spec, prev)
        if spec["source"] == "data" and isinstance(prev.get("data_source"), dict):
            spec["data_source"] = prev["data_source"]  # « en camembert » under a public series: still its source
    ctx.charts.append(spec)
    series = spec["columns"][1:]
    values = [v for r in spec["rows"] for v in r[1:] if v is not None]
    unit = f" {spec['unit']}" if spec["unit"] else ""
    ctx.step_info = {"chart": spec["id"], "values": len(spec["rows"]), "series": len(series), "type": spec["type"]}
    kind = {"bar": "bar chart", "line": "line chart", "pie": "pie chart"}[spec["type"]]
    out = (
        f"Chart displayed to the user (do not quote this note): {kind} « {spec['title']} », {len(spec['rows'])} labels, "
        f"{len(series)} series ({', '.join(series)}), values from {_fmt(min(values))} to {_fmt(max(values))}{unit}. "
        "Do not draw it again or list its figures, in text or as a table: comment on it in 1 to 3 sentences."
    )
    if spec["reshaped"]:
        out += "\nAdjusted: " + "; ".join(reshaped_text(r) for r in spec["reshaped"])
    if spec["source"] == "example":
        out += "\nThese figures are a made-up example, as the user asked: say so in one short sentence."
    elif spec["source"] == "answer":
        out += "\nThese figures are those of your previous answer, charted as they are."
    return out


V2_TYPES = ("donut", "area", "hbar", "stacked", "scatter", "combo", "waterfall", "funnel")


def _make_chart_v2(args: dict, ctx) -> str:
    """A richer chart (spec v2, birds/harness/analysis/charts.py). Every value must be a number the user wrote, a
    file or a tool returned, or the harness computed (its note is in the message): an invented one is refused."""
    from birds.harness.analysis.charts import normalize_spec

    texts = [ctx.request or "", getattr(ctx, "message", "") or ""] + [t for _, t in getattr(ctx, "fetched", [])]
    allowed = sorted({n for t in texts for n in _numbers_in(t)})
    try:
        spec = normalize_spec(args, ctx.lang, ctx.request, allowed=allowed)
    except ToolError as e:
        raise ToolError(f"{e}. Call make_chart again with corrected arguments.") from None
    spec = {"id": f"c{len(ctx.charts) + 1}", **spec, "source": "file" if ctx.message != ctx.request else "request"}
    ctx.charts.append(spec)
    n = len(spec.get("labels") or spec.get("points") or [])
    ctx.step_info = {"chart": spec["id"], "values": n, "series": len(spec.get("series") or []), "type": spec["type"]}
    return (
        f"Chart displayed to the user (do not quote this note): {spec['type']} « {spec['title']} », {n} labels. "
        "Do not draw it again or list its figures: comment on it in 1 to 3 sentences."
    )


__all__ = ["CHART_SERIES", "chart_number", "chart_source", "label_shape", "make_chart", "normalize_chart",
           "reshaped_text", "suggest_type"]
