"""Refresh native chart caches from the edited cells, without changing series references.

Openpyxl keeps the *old* cached points in imported charts and generally emits none for new charts.
Excel can recalculate the references, but a viewer may only have these cached labels and values.
"""

from __future__ import annotations

import datetime as dt
import math
import re

from . import values as V
from .refs import RefError, parse_area, parse_cell, quote_sheet, split_sheet

MAX_POINTS = 60_000  # one workbook, counting labels and titles as well as series
MAX_LABEL_CHARS = 1_000_000  # the same long labels may be referenced by many charts
_ABSOLUTE_CELL = r"\$[A-Za-z]{1,3}\$\d{1,7}"


def _fields(part):
    # A linked chart or axis title has its own strRef, separate from the legend.
    for owner in (part, *part._axes.values()):
        yield getattr(getattr(owner, "title", None), "tx", None), None
    for series in part.series:
        for attr in ("tx", "cat", "val", "xVal", "yVal", "bubbleSize"):
            yield getattr(series, attr, None), series if attr == "cat" else None


def sources(wb):
    """Linked titles and series, including standalone chart sheets, combinations and scatter axes."""
    for ws in (*wb.worksheets, *wb.chartsheets):
        for chart in ws._charts:
            if getattr(chart, "pivotSource", None):
                continue
            for part in chart._charts:
                for source, category_series in _fields(part):
                    ref = (getattr(source, "numRef", None) or getattr(source, "strRef", None)
                           or getattr(source, "multiLvlStrRef", None))
                    if not ref or not ref.f:
                        continue
                    yield ws.title, source, ref, category_series


def direct_area(expression, home=None):
    """Distinguish a single A1 cell from a short defined name such as CA (the column would be CA:CA)."""
    _, address = split_sheet(expression)
    if ":" not in address:
        parse_cell(address)
    return parse_area(expression, default_sheet=home)


def named_definition(book, expression):
    """Chart names use an explicit scope. A bare name (also [0]!Name in Calc) is workbook-wide."""
    scope, name = split_sheet(expression)
    if scope is None or scope == "[0]":
        return book.name_ref(name)
    if book.has_sheet(scope):
        return book.name_ref(f"{quote_sheet(scope)}!{name}")
    return None


def _source_area(book, home, ref):
    """Resolve a fixed, local range for the cache only. Keep the chart linked to the name itself."""
    try:
        return direct_area(ref.f, home)
    except RefError:
        pass
    target = named_definition(book, ref.f)
    if target == "#REF!":
        clear_cache(ref)
        return None
    if not isinstance(target, str):
        return None
    sheet, address = split_sheet(target)
    # Relative names depend on the caller's position. Never guess or execute a dynamic definition.
    if not sheet or not re.fullmatch(rf"{_ABSOLUTE_CELL}(?::{_ABSOLUTE_CELL})?", address):
        return None
    try:
        return parse_area(target)
    except RefError:
        return None


def clear_cache(ref):
    if hasattr(ref, "numCache"):
        ref.numCache = None
    elif hasattr(ref, "multiLvlStrCache"):
        ref.multiLvlStrCache = None
    else:
        ref.strCache = None


def _vertical_categories(book, home, series, ref, area):
    """Match the point count first. For a square range, follow the direction of the values."""
    values = getattr(getattr(series, "val", None), "numRef", None)
    if values and values.f:
        span = _source_area(book, home, values)
        if span and min(span.rows, span.cols) == 1:
            if span.size not in (area.rows, area.cols):
                return None
            return span.size == area.rows if area.rows != area.cols else span.cols == 1
    depth = len(ref.multiLvlStrCache.lvl) if ref.multiLvlStrCache else 0
    if area.rows != area.cols and depth in (area.rows, area.cols):
        return depth == area.cols
    return None  # Keep the formula, not a guess at which labels belong to each point.


def refresh(book) -> None:
    """Refresh local ranges. Leave literals, pivot charts and external sources alone."""
    from openpyxl.chart.data_source import (
        Level,
        MultiLevelStrData,
        MultiLevelStrRef,
        NumData,
        NumVal,
        StrData,
        StrRef,
        StrVal,
    )
    from openpyxl.descriptors.nested import NestedInteger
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

    # openpyxl 3.1.5 drops the axis IDs when reading areaChart and substitutes default axes.
    # On a second edit that would turn 60% into an unlabelled fraction or a currency amount.
    for sheet in (*book.wb.worksheets, *book.wb.chartsheets):
        for chart in sheet._charts:
            for part in chart._charts:
                if part.tagname == "areaChart" and part.grouping == "percentStacked" and not part.axId:
                    if part.y_axis.numFmt is None:
                        part.y_axis.numFmt = "0%"
                        part.y_axis.scaling.min, part.y_axis.scaling.max = 0, 1
                        part.x_axis.axPos, part.y_axis.axPos = "b", "l"
                        part.x_axis.delete = part.y_axis.delete = False

    left = MAX_POINTS
    chars = MAX_LABEL_CHARS

    class HierarchyCache(MultiLevelStrData):
        # openpyxl 3.1.5 declares a scalar attribute, but OOXML requires <ptCount val="…"/>.
        ptCount = NestedInteger(allow_none=True)
        __elements__ = ("ptCount", "lvl")

    def update(home, source, ref, category_series):
        nonlocal left, chars
        hierarchy = isinstance(ref, MultiLevelStrRef)
        if hierarchy:
            # Correct openpyxl's reversed XML order only on this link, not on the shared class.
            ref.__elements__ = ("f", "multiLvlStrCache")
        area = _source_area(book, home, ref)
        if area is None or not area.sheet or not book.has_sheet(area.sheet):
            return
        text = isinstance(ref, StrRef)
        if hierarchy:
            vertical = _vertical_categories(book, home, category_series, ref, area)
        elif min(area.cols, area.rows) != 1:
            return
        elif not text:
            fmt = getattr(ref.numCache, "formatCode", None)
        clear_cache(ref)
        # If any value is uncertain, omit this cache: a stale amount is worse than a pending recalculation.
        if area.size > left or (hierarchy and vertical is None):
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
        if hierarchy:
            depth, count = (area.cols, area.rows) if vertical else (area.rows, area.cols)
            levels = [Level() for _ in range(depth)]
            for i, v in points:
                row, col = divmod(i, area.cols)
                point, level = (row, col) if vertical else (col, row)
                levels[level].pt.append(StrVal(idx=point, v=str(v)))
            # Spreadsheet columns run from parent to child, OOXML levels start at the leaves.
            ref.multiLvlStrCache = HierarchyCache(ptCount=count, lvl=levels[::-1])
            return
        # Openpyxl set_categories() writes a numRef even for a column of month or place names.
        if category_series is not None and not text and any(isinstance(v, str) for _, v in points):
            source.strRef = ref = StrRef(f=ref.f)
            source.numRef = None
            text = True
        if text:
            ref.strCache = StrData(ptCount=area.size, pt=[StrVal(idx=i, v=str(v)) for i, v in points])
        else:
            ref.numCache = NumData(formatCode=fmt or book.fmt(sheet, area.r0, area.c0), ptCount=area.size,
                                   pt=[NumVal(idx=i, v=v) for i, v in points
                                       if isinstance(v, int | float) and math.isfinite(v)])

    for home, source, ref, category_series in sources(book.wb):
        update(home, source, ref, category_series)
