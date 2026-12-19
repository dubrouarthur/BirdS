"""Reconcile a native writer's manifest with the saved, size-checked workbook.

This checks structure, not the numerical meaning of a series or its rendered pixels.
Never put sheet names, values, exception details or other file text in a diagnostic.
"""

from __future__ import annotations

import math
import re
from io import BytesIO


def _filled(cell) -> bool:
    value = cell.value
    if isinstance(value, str):
        return bool(value.replace("\u200b", "").replace("\ufeff", "").strip())
    return value is not None  # includes zero, False and dates


# Restrict inspection to direct local references. Do not evaluate formulas or
# guess at the values of names, spilled ranges, external sheets or chart caches.
_LOCAL = re.compile(
    r"(?:'((?:[^']|'')+)'|([\w.]+))!(\$?[A-Za-z]{1,3}\$?[1-9]\d{0,6}(?::\$?[A-Za-z]{1,3}\$?[1-9]\d{0,6})?)"
)


def _chart_counts(book, formulas):
    """Count attached charts once. Exclude only sources we can prove unusable."""
    from openpyxl.utils import range_boundaries

    by_name = {s.title.casefold(): s for s in book.worksheets}
    probes = 100_000

    def possible(series):
        nonlocal probes
        values = series.val or series.yVal
        ref = values.numRef if values else None
        if ref is None or ref.numCache is not None:
            return True
        match = _LOCAL.fullmatch(ref.f or "")
        if not match:
            return True
        name = (match[1] or match[2]).replace("''", "'")
        if any(c in name for c in "[]:"):
            return True
        source = by_name.get(name.casefold())
        if source is None:
            return False
        left, top, right, bottom = range_boundaries(match[3])
        if right < left or bottom < top:
            return True
        probes -= (right - left + 1) * (bottom - top + 1)
        if probes < 0:
            return True
        for row in range(top, bottom + 1):
            for col in range(left, right + 1):
                cell = source._cells.get((row, col))
                if cell is None or cell.value is None:
                    if source.title in formulas:  # could be populated by a spill
                        return True
                elif cell.data_type in {"n", "d", "f", "b"}:
                    return True
                elif cell.data_type != "e":
                    try:
                        if not math.isfinite(float(cell.value)):
                            continue
                    except ValueError:
                        continue
                    except TypeError:
                        return True
                    return True
        return False

    return {
        sheet.title: sum(any(possible(s) for plot in chart._charts for s in plot.series)
                         for chart in sheet._charts)
        for sheet in book.worksheets
    }


def issue(data: bytes, manifest: dict, lang: str = "en") -> tuple[str, str] | None:
    """Used both on the runner output and on the sealed bytes returned to chat."""
    from openpyxl import load_workbook

    from birds.canvas.officemap import check_zip

    check_zip(data)
    fr = lang == "fr"
    missing_chart = ("incomplete", "Un graphique annoncé manque dans le classeur ou sa série est vide." if fr else
                     "A declared chart is missing from the workbook or has no usable data.")
    # Formula cells count even without a cached value. No calculation, macros or link updates.
    book = load_workbook(BytesIO(data), data_only=False, keep_links=False)
    try:
        sheets = {sheet.title: sheet for sheet in book.worksheets}
        formulas = set()
        for sheet in book.worksheets:
            for cell in sheet._cells.values():
                if cell.data_type == "f":
                    formulas.add(sheet.title)
                    # Direct broken reference only. Leave text and guarded formulas alone.
                    if isinstance(cell.value, str) and cell.value[1:].strip().upper() == "#REF!":
                        return "incomplete", ("Une formule contient une référence rompue." if fr else
                                              "A formula is a broken reference.")
        counts = _chart_counts(book, formulas)
        planned = manifest.get("sheets", [])
        if not isinstance(planned, list) or any(not isinstance(s, dict) for s in planned):
            raise ValueError("invalid sheet manifest")
        for item in planned:
            name = item.get("name")
            if name not in sheets:
                return "incomplete", ("Une feuille annoncée manque dans le classeur." if fr else
                                      "A declared worksheet is missing from the workbook.")
            if sum(block.get("kind") == "chart" for block in item.get("blocks", [])) > counts[name]:
                return missing_chart
        if manifest.get("charts", 0) > sum(counts.values()):
            return missing_chart
        # Iterate stored cells only. A single far-away formatted cell must not
        # cause iteration over every row and column in a rectangular grid.
        if not any(sheet.sheet_state == "visible" and (
                counts[name] or sheet._images or any(map(_filled, sheet._cells.values())))
                for name, sheet in sheets.items()):
            return "empty", ("Toutes les feuilles visibles sont vides." if fr else
                             "All visible worksheets are empty.")
    finally:
        book.close()
    return None
