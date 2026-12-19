"""Reconcile a native writer's manifest with the saved, size-checked workbook.

This checks structure, not the numerical meaning of a series or its rendered pixels.
Never put sheet names, values, exception details or other file text in a diagnostic.
"""

from __future__ import annotations

from io import BytesIO


def _filled(cell) -> bool:
    value = cell.value
    if isinstance(value, str):
        return bool(value.replace("\u200b", "").replace("\ufeff", "").strip())
    return value is not None  # includes zero, False and dates


def _charts(sheet) -> int:
    # Count the charts bound to this worksheet, not orphan parts in the ZIP.
    # A combination chart has several plots within a single drawing.
    return sum(any(plot.series for plot in chart._charts) for chart in sheet._charts)


def issue(data: bytes, manifest: dict, lang: str = "en") -> tuple[str, str] | None:
    """Used both on the runner output and on the sealed bytes returned to chat."""
    from openpyxl import load_workbook

    from birds.canvas.officemap import check_zip

    check_zip(data)
    fr = lang == "fr"
    missing_chart = ("incomplete", "Un graphique annoncé manque dans le classeur." if fr else
                     "A declared chart is missing from the workbook.")
    # Formula cells count even without a cached value. No calculation, macros or link updates.
    book = load_workbook(BytesIO(data), data_only=False, keep_links=False)
    try:
        sheets = {sheet.title: sheet for sheet in book.worksheets}
        counts = {name: _charts(sheet) for name, sheet in sheets.items()}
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
