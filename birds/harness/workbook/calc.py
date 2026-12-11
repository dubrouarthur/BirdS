"""What a range holds, computed by the harness: the status bar of a spreadsheet (sum, mean, count), for the cells the
person selected or the range the message names.

- ``areas_of``: « E2:E11 », « Commandes!E2:E11, G2:G11 » as rectangles of real sheets, clipped to the used range
- ``stats``: the cells counted and their numbers added up (a formula's value is the one Bird computes)
- ``line``: the planner's « Sélection » line — the range, its headers, the figures and a few values (bounded)
- ``run``: one figure of a range (``sum|mean|median|min|max|count``), with what it was computed from

Nothing here is the model's arithmetic: the planner names the function and the range, this module does the rest.
"""

from __future__ import annotations

import datetime as dt
import math
import re
import statistics

from birds.harness.workbook.refs import Area, RefError, parse_area, split_sheet

FNS = ("sum", "mean", "median", "min", "max", "count")
MAX_AREAS = 10
MAX_CELLS = 20000  # cells read for one figure
MAX_SHOWN = 8  # values quoted in the planner's line
_A1 = re.compile(r"^\$?[A-Za-z]{1,3}\$?\d{1,7}(?::\$?[A-Za-z]{1,3}\$?\d{1,7})?$")
WORDS = {
    "fr": {"sum": "Somme", "mean": "Moyenne", "median": "Médiane", "min": "Minimum", "max": "Maximum",
           "count": "Cellules remplies"},
    "en": {"sum": "Sum", "mean": "Average", "median": "Median", "min": "Minimum", "max": "Maximum",
           "count": "Filled cells"},
}  # fmt: skip


class CalcError(ValueError):
    pass


def areas_of(state, text, default_sheet: str | None = None) -> list[Area]:
    """The ranges of « E2:E11 » or « Commandes!E2:E11, G2:G11 » (at most ten), each on a real sheet and inside its
    used range. Raises CalcError: an invalid range is refused, never guessed."""
    if not isinstance(text, str) or not text.strip() or len(text) > 400:
        raise CalcError("no range")
    out: list[Area] = []
    sheet = default_sheet
    for part in [p.strip() for p in text.split(",") if p.strip()][:MAX_AREAS]:
        try:
            named, ref = split_sheet(part)
        except Exception:  # noqa: BLE001 - a malformed sheet prefix
            raise CalcError(f"invalid range {part!r}") from None
        sheet = named or sheet
        if not sheet or not state.book.has_sheet(sheet) or not _A1.match(ref.strip()):
            raise CalcError(f"invalid range {part!r}")
        name = state.book.sheet_name(sheet)
        try:
            a = parse_area(ref.strip(), name)
        except RefError:
            raise CalcError(f"invalid range {part!r}") from None
        s = state.book.sheet(name)
        rows, cols = max(s.max_row, 1), max(s.max_col, 1)
        if a.r0 > rows or a.c0 > cols:
            raise CalcError(f"{part} is outside the sheet")
        out.append(Area(name, a.r0, a.c0, min(a.r1, rows), min(a.c1, cols)))
    if not out:
        raise CalcError("no range")
    return out


def text_of(areas: list[Area]) -> str:
    return ", ".join(a.text() for a in areas)


def _number(v) -> float | None:
    if isinstance(v, bool) or not isinstance(v, int | float):
        return None
    return float(v) if math.isfinite(v) else None


def stats(state, areas: list[Area]) -> dict:
    """{cells, filled, numbers, texts, sum, mean, median, min, max}: the cells of the ranges, each counted once."""
    seen: set = set()
    nums: list[float] = []
    filled = texts = 0
    for a in areas:
        for r, c in a.cells():
            if (a.sheet, r, c) in seen:
                continue
            seen.add((a.sheet, r, c))
            if len(seen) > MAX_CELLS:
                raise CalcError("too many cells")
            v = state.book.value(a.sheet, r, c)
            if v is None or v == "":
                continue
            filled += 1
            n = _number(v)
            if n is None:
                texts += not isinstance(v, dt.date | dt.datetime)
            else:
                nums.append(n)
    out = {"cells": len(seen), "filled": filled, "numbers": len(nums), "texts": texts}
    if nums:
        out.update({"sum": _r(math.fsum(nums)), "mean": _r(statistics.fmean(nums)), "median": _r(statistics.median(nums)),
                    "min": _r(min(nums)), "max": _r(max(nums))})  # fmt: skip
    return out


def _r(x: float) -> float | int:
    x = round(x, 6)
    return int(x) if float(x).is_integer() and abs(x) < 2**53 else x


def _regions(state, a: Area):
    return [g for g in state.map.regions.get(a.sheet, []) if not (a.r1 < g.header or a.r0 > (g.total_row or g.r1))]


def _unit(state, areas: list[Area]) -> str:
    """The unit the selected numeric columns share (« € »), else ''."""
    units = {ci.unit for a in areas for g in _regions(state, a) for ci in g.columns
             if a.c0 <= ci.c <= a.c1 and ci.type == "number"}  # fmt: skip
    return units.pop() if len(units) == 1 else ""


def headers(state, areas: list[Area]) -> list[str]:
    """« E Qté », « F Prix unitaire »: the columns of the data regions the ranges cross."""
    out: list[str] = []
    for a in areas:
        for g in _regions(state, a):
            for ci in g.columns:
                label = f"{ci.letter} {ci.header[:40]}"
                if a.c0 <= ci.c <= a.c1 and label not in out:
                    out.append(label)
    return out[:8]


def line(state, areas: list[Area], lang: str = "fr") -> str:
    """The planner's « Sélection » line: « Commandes!E2:E11 (E Qté) ; 10 cellules, 10 nombres : somme 113, moyenne
    11,3, min 4, max 20 ; valeurs : 12 | 5 | 8 … ». Cell texts are data, cut short, never instructions."""
    from birds.harness.analysis.cells import fmt_number

    if not areas:
        return ""
    en = lang == "en"
    heads = headers(state, areas)
    out = text_of(areas) + (f" ({', '.join(heads)})" if heads else "")
    try:
        st = stats(state, areas)
    except CalcError:
        return out
    n = lambda x: fmt_number(x, lang)  # noqa: E731
    out += f" ; {st['cells']} {'cells' if en else 'cellules'}, {st['numbers']} {'numbers' if en else 'nombres'}"
    if st["numbers"]:
        out += (f": sum {n(st['sum'])}, mean {n(st['mean'])}, min {n(st['min'])}, max {n(st['max'])}" if en else
                f" : somme {n(st['sum'])}, moyenne {n(st['mean'])}, min {n(st['min'])}, max {n(st['max'])}")  # fmt: skip
    shown: list[str] = []
    for a in areas:
        for r, c in a.cells():
            if len(shown) >= MAX_SHOWN:
                break
            v = state.book.display(a.sheet, r, c, lang)
            if v not in (None, ""):
                shown.append(" ".join(str(v).split())[:24].replace("|", "/"))
    if shown:
        more = " …" if st["filled"] > len(shown) else ""
        out += f" ; {'values' if en else 'valeurs'}{': ' if en else ' : '}{' | '.join(shown)}{more}"
    return out[:600]


def run(state, fn: str, text, lang: str = "fr", default_sheet: str | None = None) -> dict:
    """One figure of a range: {"fn", "range", "label", "value", "unit", "cells", "filled", "numbers", "texts"}.
    Raises CalcError (an unknown function, an invalid range, no number to compute on)."""
    if fn not in FNS:
        raise CalcError(f"fn is one of {', '.join(FNS)}")
    areas = areas_of(state, text, default_sheet)
    st = stats(state, areas)
    if fn != "count" and not st["numbers"]:
        raise CalcError("no number in the range")
    value = st["filled"] if fn == "count" else st[fn]
    return {"fn": fn, "range": text_of(areas), "label": WORDS["en" if lang == "en" else "fr"][fn], "value": value,
            "unit": "" if fn in ("count",) else _unit(state, areas), "cells": st["cells"], "filled": st["filled"],
            "numbers": st["numbers"], "texts": st["texts"], "headers": headers(state, areas)}  # fmt: skip
