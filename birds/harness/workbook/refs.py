"""A1 references: cells and ranges up to XFD1048576, sheet-qualified (« 'Mes ventes'!$A$1:C9 »), whole columns and
rows. Pure functions, no openpyxl: shared by the formula engine, the audit, the patch ops and the query pipeline."""

from __future__ import annotations

import re
from dataclasses import dataclass

MAX_ROW = 1_048_576
MAX_COL = 16_384
_CELL = re.compile(r"^\$?([A-Za-z]{1,3})\$?(\d{1,7})$")
_COLS = re.compile(r"^\$?([A-Za-z]{1,3})$")
_ROWS = re.compile(r"^\$?(\d{1,7})$")
# Innermost structured fields. A tick can escape a bracket in the column label.
STRUCTURED_FIELD = re.compile(r"\[(@?)((?:'.|[^\[\]'])+)\]")


class RefError(ValueError):
    pass


def col_index(letters: str) -> int:
    """« A » → 1, « XFD » → 16384."""
    n = 0
    for ch in letters.upper().lstrip("$"):
        if not "A" <= ch <= "Z":
            raise RefError(f"bad column {letters!r}")
        n = n * 26 + ord(ch) - 64
    if not 1 <= n <= MAX_COL:
        raise RefError(f"column out of range: {letters!r}")
    return n


def col_letter(n: int) -> str:
    if not 1 <= n <= MAX_COL:
        raise RefError(f"column out of range: {n}")
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def cell_name(r: int, c: int, abs_r: bool = False, abs_c: bool = False) -> str:
    return f"{'$' if abs_c else ''}{col_letter(c)}{'$' if abs_r else ''}{r}"


def parse_cell(text: str) -> tuple[int, int]:
    m = _CELL.match(text.strip())
    if not m:
        raise RefError(f"bad cell {text!r}")
    r = int(m.group(2))
    if not 1 <= r <= MAX_ROW:
        raise RefError(f"row out of range: {text!r}")
    return r, col_index(m.group(1))


def quote_sheet(name: str) -> str:
    """A sheet name as written in a formula: quoted when it has spaces or punctuation."""
    if re.fullmatch(r"[A-Za-z_À-ÿ][\wÀ-ÿ.]*", name) and not re.fullmatch(r"[A-Za-z]{1,3}\d+", name):
        return name
    return "'" + name.replace("'", "''") + "'"


def _unquote(sheet: str) -> str:
    if sheet.startswith("'") and sheet.endswith("'") and len(sheet) >= 2:
        return sheet[1:-1].replace("''", "'")
    return sheet


def compact_range(text: str) -> str:
    """« Sales!$D2:Sales!D$4 » is a single range. Keep 3D, external and structured links untouched."""
    if ":" not in text or text.count("!") < 2 or "[" in text:
        return text
    left, _, right = text.partition(":")
    first, _, start = left.rpartition("!")
    second, _, end = right.rpartition("!")
    if not first or not second or _unquote(first).lower() != _unquote(second).lower():
        return text
    # Each qualified endpoint must itself be a cell. CA and TVA could be scoped names.
    try:
        parse_cell(start)
        parse_cell(end)
    except RefError:
        return text
    return left + ":" + end


def split_sheet(text: str) -> tuple[str | None, str]:
    """« 'Mes ventes'!A1:B2 » → (« Mes ventes », « A1:B2 »)."""
    text = text.strip()
    if "!" not in text:
        return None, text
    sheet, _, ref = compact_range(text).rpartition("!")
    return _unquote(sheet), ref


@dataclass(frozen=True)
class Area:
    """A rectangle of one sheet (1-based, inclusive). ``r1``/``c1`` may be MAX_ROW / MAX_COL for whole columns or rows."""

    sheet: str | None
    r0: int
    c0: int
    r1: int
    c1: int

    @property
    def rows(self) -> int:
        return self.r1 - self.r0 + 1

    @property
    def cols(self) -> int:
        return self.c1 - self.c0 + 1

    @property
    def size(self) -> int:
        return self.rows * self.cols

    def cells(self):
        for r in range(self.r0, self.r1 + 1):
            for c in range(self.c0, self.c1 + 1):
                yield r, c

    def contains(self, r: int, c: int) -> bool:
        return self.r0 <= r <= self.r1 and self.c0 <= c <= self.c1

    def clip(self, max_row: int, max_col: int) -> Area:
        return Area(self.sheet, self.r0, self.c0, max(self.r0, min(self.r1, max_row)),
                    max(self.c0, min(self.c1, max_col)))  # fmt: skip

    def text(self, with_sheet: bool = True) -> str:
        whole_cols = self.r0 == 1 and self.r1 == MAX_ROW
        whole_rows = self.c0 == 1 and self.c1 == MAX_COL
        if whole_cols:
            ref = f"{col_letter(self.c0)}:{col_letter(self.c1)}"
        elif whole_rows:
            ref = f"{self.r0}:{self.r1}"
        elif self.r0 == self.r1 and self.c0 == self.c1:
            ref = cell_name(self.r0, self.c0)
        else:
            ref = f"{cell_name(self.r0, self.c0)}:{cell_name(self.r1, self.c1)}"
        return f"{quote_sheet(self.sheet)}!{ref}" if with_sheet and self.sheet else ref


def parse_area(text: str, default_sheet: str | None = None) -> Area:
    """« Ventes!A3:F15 », « C:C », « 3:5 », « B4 » → Area (the sheet name not checked here)."""
    sheet, ref = split_sheet(text)
    sheet = sheet if sheet is not None else default_sheet
    ref = ref.strip()
    if not ref:
        raise RefError("empty reference")
    a, _, b = ref.partition(":")
    b = b or a
    if _COLS.match(a) and _COLS.match(b):
        c0, c1 = col_index(_COLS.match(a).group(1)), col_index(_COLS.match(b).group(1))
        return Area(sheet, 1, min(c0, c1), MAX_ROW, max(c0, c1))
    if _ROWS.match(a) and _ROWS.match(b):
        r0, r1 = int(_ROWS.match(a).group(1)), int(_ROWS.match(b).group(1))
        if not (1 <= r0 <= MAX_ROW and 1 <= r1 <= MAX_ROW):
            raise RefError(f"row out of range: {text!r}")
        return Area(sheet, min(r0, r1), 1, max(r0, r1), MAX_COL)
    r0, c0 = parse_cell(a)
    r1, c1 = parse_cell(b)
    return Area(sheet, min(r0, r1), min(c0, c1), max(r0, r1), max(c0, c1))


def compress(cells: list[tuple[int, int]], sheet: str | None = None, max_parts: int = 6) -> str:
    """Cells → « Ventes!E4:E6,E9,E11 » (vertical runs per column), at most ``max_parts`` parts then « … »."""
    by_col: dict[int, list[int]] = {}
    for r, c in sorted(set(cells), key=lambda x: (x[1], x[0])):
        by_col.setdefault(c, []).append(r)
    parts: list[str] = []
    for c, rows in by_col.items():
        start = prev = rows[0]
        for r in rows[1:] + [None]:
            if r is not None and r == prev + 1:
                prev = r
                continue
            parts.append(cell_name(start, c) if start == prev else f"{cell_name(start, c)}:{cell_name(prev, c)}")
            if r is not None:
                start = prev = r
    more = len(parts) > max_parts
    text = ",".join(parts[:max_parts]) + (",…" if more else "")
    return f"{quote_sheet(sheet)}!{text}" if sheet else text


__all__ = ["MAX_COL", "MAX_ROW", "STRUCTURED_FIELD", "Area", "RefError", "cell_name", "col_index", "col_letter",
           "compact_range", "compress", "parse_area", "parse_cell", "quote_sheet", "split_sheet"]  # fmt: skip
