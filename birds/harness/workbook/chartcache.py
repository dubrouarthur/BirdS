"""Refresh native chart caches from the edited cells, without changing series references.

Openpyxl keeps the *old* cached points in imported charts and generally emits none for new charts.
Excel can recalculate the references, but a viewer may only have these cached labels and values.
"""

from __future__ import annotations

import datetime as dt
import math

from . import values as V
from .refs import RefError, parse_area, parse_cell, split_sheet

MAX_POINTS = 60_000  # one workbook, counting labels and titles as well as series
MAX_LABEL_CHARS = 1_000_000  # the same long labels may be referenced by many charts


def _fields(part):
    # A linked chart or axis title has its own strRef, separate from the legend.
    for owner in (part, *part._axes.values()):
        yield getattr(getattr(owner, "title", None), "tx", None), False
    for series in part.series:
        for attr in ("tx", "cat", "val", "xVal", "yVal", "bubbleSize"):
            yield getattr(series, attr, None), attr == "cat"


def sources(wb):
    """Linked titles and series, including standalone chart sheets, combinations and scatter axes."""
    for ws in (*wb.worksheets, *wb.chartsheets):
        for chart in ws._charts:
            if getattr(chart, "pivotSource", None):
                continue
            for part in chart._charts:
                for source, categories in _fields(part):
                    ref = getattr(source, "numRef", None) or getattr(source, "strRef", None)
                    if not ref or not ref.f:
                        continue
                    # A short name such as CA denotes a defined name, not the column CA:CA.
                    # Preserve both its reference and its opaque cache.
                    address = split_sheet(ref.f)[1]
                    if ":" not in address:
                        try:
                            parse_cell(address)
                        except RefError:
                            continue
                    yield ws.title, source, ref, categories


def refresh(book) -> None:
    """Local, one-dimensional A1 refs only. Leave literals, pivot charts and external sources alone."""
    from openpyxl.chart.data_source import NumData, NumVal, StrData, StrRef, StrVal
    from openpyxl.drawing.spreadsheet_drawing import AbsoluteAnchor
    from openpyxl.utils.datetime import to_excel
    from openpyxl.utils.units import cm_to_EMU

    # Chartsheet.add_chart replaces the anchor on load. A zero-sized chart then
    # exports as a blank page in Calc. Never resize an existing nonzero drawing.
    for sheet in book.wb.chartsheets:
        for chart in sheet._charts:
            anchor = chart.anchor
            if isinstance(anchor, AbsoluteAnchor) and anchor.ext.cx == anchor.ext.cy == 0:
                anchor.ext.cx = cm_to_EMU(chart.width)
                anchor.ext.cy = cm_to_EMU(chart.height)

    left = MAX_POINTS
    chars = MAX_LABEL_CHARS

    def update(home, source, ref, categories):
        nonlocal left, chars
        try:
            area = parse_area(ref.f, default_sheet=home)
        except RefError:
            return
        if not area.sheet or not book.has_sheet(area.sheet) or min(area.cols, area.rows) != 1:
            return
        text = isinstance(ref, StrRef)
        if text:
            ref.strCache = None
        else:
            fmt = getattr(ref.numCache, "formatCode", None)
            ref.numCache = None
        # If any value is uncertain, omit this cache: a stale amount is worse than a pending recalculation.
        if area.size > left:
            return
        left -= area.size
        sheet = book.sheet_name(area.sheet)
        points = []
        for i, (row, col) in enumerate(area.cells()):
            v = book.value(sheet, row, col)
            if (sheet, row, col) in book.engine.unverified:
                return
            if v is None or isinstance(v, V.XLError):
                continue
            if isinstance(v, dt.date):
                v = to_excel(v, book.wb.epoch)
            if isinstance(v, str):
                chars -= len(v)
                if chars < 0:
                    return
            points.append((i, v))
        # Openpyxl set_categories() writes a numRef even for a column of month or place names.
        if categories and not text and any(isinstance(v, str) for _, v in points):
            source.strRef = ref = StrRef(f=ref.f)
            source.numRef = None
            text = True
        if text:
            ref.strCache = StrData(ptCount=area.size, pt=[StrVal(idx=i, v=str(v)) for i, v in points])
        else:
            ref.numCache = NumData(formatCode=fmt or book.fmt(sheet, area.r0, area.c0), ptCount=area.size,
                                   pt=[NumVal(idx=i, v=v) for i, v in points
                                       if isinstance(v, int | float) and math.isfinite(v)])

    for home, source, ref, categories in sources(book.wb):
        update(home, source, ref, categories)
