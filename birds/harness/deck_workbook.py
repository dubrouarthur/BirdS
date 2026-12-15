"""Find a matching quarterly profit calculation in a workbook Bird created in this turn."""

from __future__ import annotations

import math
import re
from decimal import Decimal
from pathlib import Path

from birds.harness.workbook.refs import cell_name

_COLUMNS = {
    "period": ("période", "trimestre", "period", "quarter"),
    "sales": ("ventes", "sales"),
    "costs": ("coûts", "costs"),
    "target": ("objectif", "objectifs", "target", "targets"),
    "profit": ("bénéfice", "profit"),
}


def _totals(book, periods):
    if len(book.tables) != 1:
        return None
    table, = book.tables.values()
    sheet = table["sheet"]
    top, left, bottom, right = table["area"]
    if (not table["header"] or table["totals"] or book.sheet(sheet).hidden
            or bottom - top != len(periods) or right - left > 40):
        return None
    columns = {}
    for c in range(left, right + 1):
        header = str(book.raw(sheet, top, c)).strip().casefold()
        for field, labels in _COLUMNS.items():
            if header in labels:
                if field in columns:
                    return None
                columns[field] = c
    if columns.keys() != _COLUMNS.keys():
        return None

    seen = set()
    totals = dict.fromkeys(("sales", "costs", "target", "profit"), Decimal(0))
    for row in range(top + 1, bottom + 1):
        period = str(book.raw(sheet, row, columns["period"])).strip().casefold()
        if period in seen or period not in periods:
            return None
        seen.add(period)
        # Match the actual same-row operands before relying on any calculated or cached result.
        formula = f'={cell_name(row, columns["sales"])}-{cell_name(row, columns["costs"])}'
        raw = str(book.raw(sheet, row, columns["profit"])).replace("$", "").replace(" ", "").upper()
        if raw != formula:
            return None
        values = {}
        for field in totals:
            key = sheet, row, columns[field]
            if not re.fullmatch(r"General|(?:#,##)?0(?:\.0+)?", book.fmt(*key)):
                return None  # no implicit conversion between currencies, percentages or scales
            if field != "profit" and book.is_formula(*key):
                return None
            value = book.value(*key)
            cached = book.cached(*key)
            if (type(value) not in (int, float) or not math.isfinite(value)
                    or (cached is not None and not math.isclose(value, cached, rel_tol=1e-12, abs_tol=1e-12))):
                return None
            values[field] = Decimal(str(value))
        if (values["costs"] < 0 or values["sales"] < 0
                or any(values[f] != Decimal(str(periods[period][f])) for f in ("sales", "target"))):
            return None
        actual = values["sales"] - values["costs"]
        if not math.isclose(values["profit"], actual, rel_tol=1e-12, abs_tol=1e-12):
            return None
        values["profit"] = actual
        for field in totals:
            totals[field] += values[field]
    return totals if not book.engine.unverified and totals["sales"] > 0 else None


def matching_totals(ctx, periods):
    """Only one unmodified make_excel output. Never guess from prior turns, uploads or runner files."""
    from birds.harness import doccode
    from birds.harness.tools.files import OUT_DIR, _check_zip
    from birds.harness.workbook.made import open_checked

    try:
        books = {Path(rel) for rel in ctx.files if str(rel).lower().endswith((".xlsx", ".xlsm", ".xls"))}
        if len(books) != 1:
            return None
        rel, = books
        if rel.parent != Path(OUT_DIR) or rel.suffix.lower() != ".xlsx":
            return None
        path = Path(ctx.workspace).resolve() / rel
        if path.resolve() != path or not path.is_file() or path.stat().st_size > 2_000_000:
            return None
        _check_zip(path)
        source = doccode.current(ctx, path)
        if not source or source[1].get("defects"):
            return None
        return _totals(open_checked(path), periods)
    except Exception:  # noqa: BLE001 - optional evidence must never disable the other deck checks
        return None
