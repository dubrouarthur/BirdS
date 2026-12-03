"""The values of the formula engine: numbers (float), text (str), booleans, blanks (None), Excel errors, ranges and
arrays, with Excel's coercion rules (« "3" » + 1 = 4, TRUE + 1 = 2, a blank is 0 or « »)."""

from __future__ import annotations

import datetime as dt
import math

from birds.harness.workbook.numfmt import to_serial

FR_ERRORS = {"#DIV/0!": "#DIV/0!", "#N/A": "#N/A", "#REF!": "#REF!", "#NAME?": "#NOM?", "#VALUE!": "#VALEUR!",
             "#NUM!": "#NOMBRE!", "#NULL!": "#NUL!", "#CYCLE!": "#CYCLE!", "#SPILL!": "#PROPAGATION!",
             "#CALC!": "#CALC!", "#GETTING_DATA": "#GETTING_DATA"}  # fmt: skip
ERROR_CODES = tuple(FR_ERRORS)
_FROM_FR = {v: k for k, v in FR_ERRORS.items()}


class Text(str):
    """A text cell that starts like a formula (« =1+1 » typed as text in Excel, a CSV cell « =HYPERLINK(…) »): it is
    shown and kept as text, never computed nor written back as a formula (no injection from the data)."""

    __slots__ = ()

    def startswith(self, prefix, *args) -> bool:
        if prefix == "=" or (isinstance(prefix, tuple) and "=" in prefix):
            return False if not args else str.startswith(self, prefix, *args)
        return str.startswith(self, prefix, *args)


def put(cell, v):
    """Write a value into an openpyxl cell as data: a text starting with « = » stays text (openpyxl would otherwise
    store it as a formula). Formulas are written by the ops that check them, never through this."""
    cell.value = str(v) if isinstance(v, Text) else v
    if isinstance(v, str) and str.startswith(v, "="):
        cell.data_type = "s"
    return cell


class XLError:
    """An Excel error value (« #DIV/0! »). Errors are values: they flow through formulas, never raise."""

    __slots__ = ("code",)

    def __init__(self, code: str):
        code = _FROM_FR.get(code.upper(), code.upper())
        self.code = code if code in FR_ERRORS else "#VALUE!"

    def display(self, lang: str = "fr") -> str:
        return self.code if lang == "en" else FR_ERRORS[self.code]

    def __eq__(self, other) -> bool:
        return isinstance(other, XLError) and other.code == self.code

    def __hash__(self) -> int:
        return hash(self.code)

    def __repr__(self) -> str:
        return self.code


DIV0 = XLError("#DIV/0!")
NA = XLError("#N/A")
REF = XLError("#REF!")
NAME = XLError("#NAME?")
VALUE = XLError("#VALUE!")
NUM = XLError("#NUM!")
NULL = XLError("#NULL!")
CYCLE = XLError("#CYCLE!")


class Unsupported(Exception):
    """A function Bird does not evaluate (« non vérifiable par Bird »): the formula is kept, never guessed."""

    def __init__(self, name: str):
        super().__init__(name)
        self.name = name


class Budget(Exception):
    """The evaluation bounds were reached (cells or time)."""


class Range:
    """A rectangle of cells, values fetched from the book on demand (``rows()``)."""

    __slots__ = ("book", "sheet", "r0", "c0", "r1", "c1")

    def __init__(self, book, sheet: str, r0: int, c0: int, r1: int, c1: int):
        self.book, self.sheet, self.r0, self.c0, self.r1, self.c1 = book, sheet, r0, c0, r1, c1

    @property
    def height(self) -> int:
        return self.r1 - self.r0 + 1

    @property
    def width(self) -> int:
        return self.c1 - self.c0 + 1

    def rows(self) -> list[list]:
        return [[self.book.value(self.sheet, r, c) for c in range(self.c0, self.c1 + 1)]
                for r in range(self.r0, self.r1 + 1)]  # fmt: skip

    def flat(self) -> list:
        return [v for row in self.rows() for v in row]

    def at(self, i: int, j: int):
        return self.book.value(self.sheet, self.r0 + i, self.c0 + j)

    def cells(self):
        for r in range(self.r0, self.r1 + 1):
            for c in range(self.c0, self.c1 + 1):
                yield r, c


def grid(v) -> list[list]:
    """Any value as a 2-D list (a scalar is 1×1)."""
    if isinstance(v, Range):
        return v.rows()
    if isinstance(v, list):
        return v if v and isinstance(v[0], list) else [v]
    return [[v]]


def flat(v) -> list:
    return [x for row in grid(v) for x in row]


def scalar(v):
    """A range or array used where one value is expected: its first cell (implicit intersection, simplified)."""
    if isinstance(v, Range):
        return v.at(0, 0)
    if isinstance(v, list):
        g = grid(v)
        return g[0][0] if g and g[0] else None
    return v


def num(v):
    """Excel's coercion to a number, or an XLError."""
    v = scalar(v)
    if isinstance(v, XLError):
        return v
    if v is None:
        return 0.0
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, int | float):
        return float(v)
    if isinstance(v, dt.datetime | dt.date):
        return to_serial(v)
    if isinstance(v, str):
        s = v.strip().replace(" ", "").replace(" ", "")
        if not s:
            return VALUE
        pct = s.endswith("%")
        s = s.rstrip("%")
        try:
            x = float(s)
        except ValueError:
            try:
                x = float(s.replace(",", "."))
            except ValueError:
                return _date_text(v)
        return x / 100 if pct else x
    return VALUE


def _date_text(s: str):
    """« 15/03/2025 » or « 2025-03-15 » typed as text, coerced like Excel does (DATEVALUE)."""
    import re

    m = re.fullmatch(r"\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*", s) or None
    try:
        if m:
            return to_serial(dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1))))
        m = re.fullmatch(r"\s*(\d{4})-(\d{2})-(\d{2})\s*", s)
        if m:
            return to_serial(dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
    except ValueError:
        return VALUE
    return VALUE


def text(v, lang: str = "en") -> str | XLError:
    v = scalar(v)
    if isinstance(v, XLError):
        return v
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float | int):
        x = float(v)
        if x.is_integer() and abs(x) < 1e15:
            return str(int(x))
        s = repr(round(x, 15 - max(0, len(str(int(abs(x)))))))
        return s
    if isinstance(v, dt.datetime | dt.date):
        return text(to_serial(v))
    return str(v)


def boolean(v):
    v = scalar(v)
    if isinstance(v, XLError):
        return v
    if v is None:
        return False
    if isinstance(v, bool):
        return v
    if isinstance(v, int | float):
        return v != 0
    if isinstance(v, str):
        s = v.strip().upper()
        if s in ("TRUE", "VRAI"):
            return True
        if s in ("FALSE", "FAUX"):
            return False
    return VALUE


def is_num(v) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool)


def clean_number(x: float):
    if isinstance(x, float) and (math.isnan(x) or math.isinf(x)):
        return NUM
    return x


def compare(a, b) -> int:
    """Excel's ordering for comparisons: numbers < text < booleans; text case-insensitive; a blank is 0 or « »."""
    if a is None:
        a = "" if isinstance(b, str) else False if isinstance(b, bool) else 0.0
    if b is None:
        b = "" if isinstance(a, str) else False if isinstance(a, bool) else 0.0
    if isinstance(a, dt.datetime | dt.date):
        a = to_serial(a)
    if isinstance(b, dt.datetime | dt.date):
        b = to_serial(b)

    def rank(x) -> int:
        return 2 if isinstance(x, bool) else 1 if isinstance(x, str) else 0

    ra, rb = rank(a), rank(b)
    if ra != rb:
        return -1 if ra < rb else 1
    if ra == 1:
        a, b = a.lower(), b.lower()
    elif ra == 0 and a != b:  # Excel compares numbers on 15 significant digits: 0.1 + 0.2 = 0.3 is TRUE
        a, b = float(f"{a:.15g}"), float(f"{b:.15g}")
    return (a > b) - (a < b)


__all__ = ["CYCLE", "DIV0", "ERROR_CODES", "NA", "NAME", "NULL", "NUM", "REF", "VALUE", "Budget", "Range",
           "Unsupported", "XLError", "boolean", "compare", "flat", "grid", "is_num", "num", "scalar", "text"]  # fmt: skip
