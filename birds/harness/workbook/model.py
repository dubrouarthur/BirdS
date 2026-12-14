"""The user's workbook as Bird reads it: every sheet with its formulas, cached values, number formats, merged cells,
frozen panes, Excel tables (ListObjects) and defined names — and its map (``WorkbookMap``): the data regions of
each sheet (header, typed columns, the formula pattern of each column, total row), sent to the planner as compact
text, and the inventory of what Bird keeps and what it cannot keep when it saves the file.

A ``.xlsx`` / ``.xlsm`` is opened with openpyxl (formulas kept, ``keep_vba`` for macros), then a second read-only
pass reads Excel's cached values. A CSV / TSV becomes a one-sheet workbook (typed cells). Values: the formula engine
computes every formula (``formula.Engine``); the cached value is only used for a function Bird does not evaluate.
"""

from __future__ import annotations

import datetime as dt
import re
import warnings
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from birds.harness.workbook import formula as F
from birds.harness.workbook import values as V
from birds.harness.workbook.numfmt import is_date_format, render
from birds.harness.workbook.refs import Area, cell_name, col_letter, parse_area, quote_sheet

MAX_CELLS = 600_000  # cells read from one workbook (all sheets)
MAX_SHEETS = 40
MAX_REGIONS = 6  # data regions per sheet in the map
WORKBOOK_EXT = (".xlsx", ".xlsm", ".xls")
TABULAR_EXT = (*WORKBOOK_EXT, ".csv", ".tsv", ".tab")
_TOTAL = re.compile(r"^\s*(?:total|totaux|sous-total|somme|ensemble|grand total|sum)\b", re.I)


class WorkbookError(ValueError):
    pass


@dataclass
class SheetData:
    name: str
    cells: dict = field(default_factory=dict)  # (r, c) -> constant, or the formula text « =… »
    fmts: dict = field(default_factory=dict)  # (r, c) -> number format other than General
    max_row: int = 0
    max_col: int = 0
    merged: list = field(default_factory=list)  # Area
    freeze: str | None = None
    hidden: bool = False
    widths: dict = field(default_factory=dict)  # letter -> width
    bold: set = field(default_factory=set)  # (r, c) of bold cells (header detection, the diff)
    cf: int = 0
    dv: int = 0
    charts: list = field(default_factory=list)  # anchors « G3 »
    images: int = 0


@dataclass
class Book:
    """The cells of a workbook, read by the engine, the audit, the map and the grid (the openpyxl workbook stays the
    one Bird edits and saves: ``wb``)."""

    name: str
    kind: str  # xlsx | xlsm | csv
    sheets: list[SheetData]
    names: dict = field(default_factory=dict)  # defined name -> « Prix!$E$2 »
    tables: dict = field(default_factory=dict)  # table name -> {sheet, area, columns, header, totals, ref, style}
    cache: dict = field(default_factory=dict)  # (sheet, r, c) -> Excel's cached value of a formula cell
    pivots: list = field(default_factory=list)
    wb: object = None
    meta: dict = field(default_factory=dict)

    def __post_init__(self):
        self._by = {s.name.lower(): s for s in self.sheets}
        self._name_refs = {k.lower(): v for k, v in self.names.items()}
        self._engine = None

    # -- the engine's interface
    def sheet(self, name: str) -> SheetData:
        s = self._by.get(str(name).lower())
        if s is None:
            raise WorkbookError(f"no sheet named {name!r}")
        return s

    def has_sheet(self, name: str) -> bool:
        return str(name).lower() in self._by

    def sheet_name(self, name: str) -> str:
        return self.sheet(name).name

    def raw(self, sheet: str, r: int, c: int):
        s = self._by.get(sheet.lower())
        return None if s is None else s.cells.get((r, c))

    def cached(self, sheet: str, r: int, c: int):
        return self.cache.get((self.sheet_name(sheet), r, c))

    def bounds(self, sheet: str) -> tuple[int, int]:
        s = self.sheet(sheet)
        return s.max_row, s.max_col

    def name_ref(self, name: str, sheet: str | None = None):
        # A local defined name shadows a workbook name only on its own sheet.
        key = name.lower()
        if sheet:
            local = f"{quote_sheet(sheet)}!{name}".lower()
            if local in self._name_refs:
                return self._name_refs[local]
        return self._name_refs.get(key)

    def table(self, name: str):
        for k, v in self.tables.items():
            if k.lower() == name.lower():
                return v
        return None

    def table_at(self, sheet: str, r: int, c: int):
        for t in self.tables.values():
            r0, c0, r1, c1 = t["area"]
            if t["sheet"].lower() == sheet.lower() and r0 <= r <= r1 and c0 <= c <= c1:
                return t
        return None

    # -- values
    @property
    def engine(self) -> F.Engine:
        if self._engine is None:
            self._engine = F.Engine(self)
        return self._engine

    def value(self, sheet: str, r: int, c: int):
        """The cell's value: its constant (a date stays a datetime), or its formula computed by Bird."""
        raw = self.raw(sheet, r, c)
        if isinstance(raw, str) and raw.startswith("=") and len(raw) > 1:
            return self.engine.value(self.sheet_name(sheet), r, c)
        return raw

    def is_formula(self, sheet: str, r: int, c: int) -> bool:
        raw = self.raw(sheet, r, c)
        return isinstance(raw, str) and raw.startswith("=") and len(raw) > 1

    def fmt(self, sheet: str, r: int, c: int) -> str:
        return self.sheet(sheet).fmts.get((r, c), "General")

    def display(self, sheet: str, r: int, c: int, lang: str = "fr") -> str:
        v = self.value(sheet, r, c)
        return render(v, self.fmt(sheet, r, c), lang)

    def formula_count(self) -> int:
        return sum(1 for s in self.sheets for v in s.cells.values() if isinstance(v, str) and v.startswith("="))

    def compute_all(self) -> None:
        """Every formula evaluated, sheet by sheet, top to bottom (dependencies mostly point up: shallow recursion)."""
        for s in self.sheets:
            for (r, c) in sorted((k for k, v in s.cells.items() if isinstance(v, str) and v.startswith("=")),
                                 key=lambda k: (k[0], k[1])):  # fmt: skip
                self.engine.value(s.name, r, c)

    def reset(self) -> None:
        self._engine = None
        self._by = {s.name.lower(): s for s in self.sheets}


# ---------------------------------------------------------------- reading


def _check(path: Path) -> None:
    from birds.harness.guard import ToolError
    from birds.harness.tools.files import _check_zip

    try:
        _check_zip(path)
    except ToolError as e:
        raise WorkbookError(str(e)) from None


def open_book(path: Path | str, name: str | None = None) -> Book:
    """The workbook at ``path`` (.xlsx, .xlsm, .xls, .csv, .tsv)."""
    p = Path(path)
    name = name or p.name
    suffix = p.suffix.lower()
    if suffix in (".csv", ".tsv", ".tab", ".txt"):
        return book_from_csv(p, name)
    if suffix == ".xls":
        from .legacy import normalized

        with normalized(p) as (source, values_only):
            book = open_book(source, name)
        if values_only:
            book.meta["source_format"] = "xls"
        return book
    if suffix not in WORKBOOK_EXT:
        raise WorkbookError("not a workbook")
    _check(p)
    import openpyxl

    keep_vba = suffix == ".xlsm"
    try:
        with warnings.catch_warnings():  # « Sparkline Group extension is not supported »: told in the inventory
            warnings.simplefilter("ignore")
            wb = openpyxl.load_workbook(str(p), data_only=False, keep_vba=keep_vba, keep_links=True)
    except Exception as e:  # noqa: BLE001 - a damaged or encrypted file
        raise WorkbookError(f"this workbook cannot be read ({type(e).__name__})") from None
    if getattr(wb, "vba_archive", None) is not None:
        # openpyxl keeps the macros in a ZipFile opened in « a » mode on a BytesIO: collected in a cycle, its __del__
        # seeks a closed buffer (« I/O operation on closed file »). A read-only copy is all the writer needs.
        import io
        import zipfile

        arc = wb.vba_archive
        buf = arc.fp
        arc.close()  # writes the central directory into ``buf`` (left open: the ZipFile did not open it)
        wb.vba_archive = zipfile.ZipFile(io.BytesIO(buf.getvalue()), "r")
    book = book_from_openpyxl(wb, name, "xlsm" if keep_vba else "xlsx")
    book.cache = _cached_values(p, book)
    book.meta["inventory"] = inventory(p)
    return book


def _cached_values(path: Path, book: Book) -> dict:
    """Excel's cached values of the formula cells (a second, read-only pass)."""
    import openpyxl

    want = {s.name: {k for k, v in s.cells.items() if isinstance(v, str) and v.startswith("=")} for s in book.sheets}
    if not any(want.values()):
        return {}
    out = {}
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            wb = openpyxl.load_workbook(str(path), data_only=True, read_only=True)
    except Exception:  # noqa: BLE001
        return {}
    try:
        for ws in wb.worksheets:
            cells = want.get(ws.title) or set()
            if not cells:
                continue
            top = max(r for r, _ in cells)
            for row in ws.iter_rows(min_row=1, max_row=top):
                for cell in row:
                    key = (getattr(cell, "row", None), getattr(cell, "column", None))
                    if key in cells:
                        out[(ws.title, *key)] = cell.value
    finally:
        wb.close()
    return out


def book_from_openpyxl(wb, name: str, kind: str = "xlsx") -> Book:
    from openpyxl.worksheet.formula import ArrayFormula

    sheets: list[SheetData] = []
    total = 0
    for ws in wb.worksheets[:MAX_SHEETS]:
        s = SheetData(ws.title)
        s.hidden = ws.sheet_state != "visible"
        s.freeze = ws.freeze_panes
        for (r, c), cell in ws._cells.items():
            v = cell.value
            if isinstance(v, ArrayFormula):
                v = v.text
            elif isinstance(v, dt.timedelta):  # « [h]:mm » 30:00: Excel's value, a number of days (1.25)
                v = v.total_seconds() / 86400
            elif v is not None and not isinstance(v, str | int | float | bool | dt.datetime | dt.date | dt.time):
                v = str(getattr(v, "text", v))
            if isinstance(v, dt.time):
                v = (v.hour * 3600 + v.minute * 60 + v.second) / 86400
            if isinstance(v, str) and cell.data_type != "f" and str.startswith(v, "="):
                v = V.Text(v)  # a text cell « =… »: shown as typed, never computed
            if v is None or v == "":
                if cell.has_style and cell.number_format not in ("General",):
                    s.fmts[(r, c)] = cell.number_format
                continue
            total += 1
            if total > MAX_CELLS:
                raise WorkbookError("this workbook is too large for Bird (more than 600 000 cells)")
            s.cells[(r, c)] = v
            if cell.has_style:
                if cell.number_format and cell.number_format != "General":
                    s.fmts[(r, c)] = cell.number_format
                if cell.font is not None and cell.font.b:
                    s.bold.add((r, c))
            s.max_row = max(s.max_row, r)
            s.max_col = max(s.max_col, c)
        s.merged = [Area(ws.title, m.min_row, m.min_col, m.max_row, m.max_col) for m in ws.merged_cells.ranges]
        s.widths = {k: d.width for k, d in ws.column_dimensions.items() if d.width}
        s.cf = sum(len(rng.rules) for rng in ws.conditional_formatting)
        s.dv = len(ws.data_validations.dataValidation) if ws.data_validations else 0
        s.charts = [_anchor(ch) for ch in getattr(ws, "_charts", [])]
        s.images = len(getattr(ws, "_images", []))
        sheets.append(s)
    names = {}
    for dn_name, dn in wb.defined_names.items():
        if dn_name.startswith("_xlnm"):
            continue
        names[dn_name] = dn.attr_text
    for ws in wb.worksheets:  # names scoped to a sheet
        for dn_name, dn in getattr(ws, "defined_names", {}).items():
            if not dn_name.startswith("_xlnm"):
                names[f"{quote_sheet(ws.title)}!{dn_name}"] = dn.attr_text
    tables = {}
    for ws in wb.worksheets[:MAX_SHEETS]:
        for t in ws.tables.values():
            try:
                a = parse_area(t.ref)
            except Exception:  # noqa: BLE001
                continue
            cols = [c.name for c in t.tableColumns] if t.tableColumns else []
            tables[t.displayName or t.name] = {
                "sheet": ws.title, "area": (a.r0, a.c0, a.r1, a.c1), "columns": cols,
                "header": (t.headerRowCount if t.headerRowCount is not None else 1) > 0,
                "totals": bool(t.totalsRowCount), "ref": t.ref,
                "style": t.tableStyleInfo.name if t.tableStyleInfo else "",
            }  # fmt: skip
    pivots = []
    for ws in wb.worksheets:
        for pv in getattr(ws, "_pivots", []):
            pivots.append({"name": getattr(pv, "name", "") or "", "sheet": ws.title})
    return Book(name, kind, sheets, names, tables, {}, pivots, wb, {})


def _anchor(chart) -> str:
    try:
        m = chart.anchor._from
        return cell_name(m.row + 1, m.col + 1)
    except AttributeError:
        return str(getattr(chart, "anchor", ""))[:12]


def book_from_csv(path: Path, name: str) -> Book:
    """A CSV / TSV as a one-sheet workbook: the header in row 1, typed cells (numbers, dates) below."""
    from birds.harness.analysis.profile import type_column
    from birds.harness.analysis.table import TableError, read_table

    try:
        t = read_table(path, name)
    except TableError as e:
        raise WorkbookError(str(e)) from None
    rows = list(t.rows)
    if t.meta.get("total_cells"):
        rows.append(t.meta["total_cells"])
    title = re.sub(r"[\\/*?:\[\]]", " ", Path(name).stem)[:31] or "Feuille1"
    s = SheetData(title)
    for j, h in enumerate(t.columns):
        s.cells[(1, j + 1)] = V.Text(h) if isinstance(h, str) and h.startswith("=") else h
        s.bold.add((1, j + 1))
    n_data = len(t.rows)
    for j, h in enumerate(t.columns):
        # typed on the data rows: « Total » under a date column must not turn the dates back into text
        col = type_column(h, [r[j] if j < len(r) else None for r in rows[:n_data]])
        if len(rows) > n_data:
            tail = rows[n_data][j] if j < len(rows[n_data]) else None
            got = type_column(h, [tail]) if col.type == "number" and tail not in (None, "") else None
            col.values.append(got.values[0] if got is not None and got.type == "number" else None)
        fmt = None
        if col.type == "number":
            fmt = '#,##0.00 "€"' if col.unit == "€" else ("#,##0.##" if any(
                v is not None and not float(v).is_integer() for v in col.values) else None)  # fmt: skip
        elif col.type == "date":
            fmt = "dd/mm/yyyy" if col.grain != "year" else "yyyy"
        # « 12 % » written in every cell stays the number 12, shown with its sign (a literal « % » in the format: the
        # value is never divided, so an edit, a formula, a stored patch log and the CSV export read what was written;
        # review of 07/12/2026). A « % » that is only in the header leaves the numbers as they are written
        raws = [r[j] for r in rows if j < len(r) and r[j] not in (None, "")]
        percent = col.type == "number" and col.unit == "%" and bool(raws) and all(
            isinstance(x, str) and x.rstrip().endswith("%") for x in raws)  # fmt: skip
        if percent:
            deep = max((len(f"{abs(float(v)):.2f}".rstrip("0").split(".")[1]) for v in col.values if v is not None),
                       default=0)  # fmt: skip
            fmt = ("0" if not deep else "0." + "0" * deep) + '" %"'
        for i, v in enumerate(col.values):
            raw = rows[i][j] if j < len(rows[i]) else None
            if col.type in ("number", "date") and v is not None:
                val = v
            else:
                val = None if raw is None or raw == "" else (raw.strip() if isinstance(raw, str) else raw)
            if val is None:
                continue
            if isinstance(val, str) and val.startswith("="):
                val = V.Text(val)  # a CSV holds data, never formulas (« =HYPERLINK(…) » stays text)
            s.cells[(i + 2, j + 1)] = val
            if fmt and col.type in ("number", "date") and not isinstance(val, str):
                s.fmts[(i + 2, j + 1)] = fmt
    s.max_row = len(rows) + 1
    s.max_col = len(t.columns)
    s.freeze = "A2"
    numeric = t.meta.get("numeric_first")
    if numeric:
        for j, raw in enumerate(numeric, 1):
            s.cells[(1, j)] = float(raw.replace(",", "."))
        s.bold.clear()
        s.freeze = None
    return Book(name, "csv", [s], meta={"csv": {"numeric_first": bool(numeric), "separator": t.meta.get("separator"), "skipped": t.meta.get("skipped"),
                                                 "encoding": t.meta.get("encoding")}})  # fmt: skip


# ---------------------------------------------------------------- inventory: what Bird keeps, what it cannot keep

LOST_KINDS = ("shapes", "slicers", "timelines", "sparklines", "form_controls", "x14_rules", "threaded_comments",
              "chart_styles", "custom_xml")  # fmt: skip
KEPT_NOTES = ("macros", "macro_signature", "pivots", "external_links")


def inventory(path: Path | str) -> dict:
    """Deterministic scan of the zip: {kind: count} for the parts openpyxl drops or changes on save, and those Bird
    keeps but does not refresh (macros, pivot caches, external links)."""
    out: Counter = Counter()
    try:
        z = zipfile.ZipFile(str(path))
    except (zipfile.BadZipFile, OSError):
        return {}
    with z:
        names = z.namelist()
        for n in names:
            low = n.lower()
            if low.endswith("vbaproject.bin"):
                out["macros"] += 1
            elif "vbaprojectsignature" in low:
                out["macro_signature"] += 1
            elif low.startswith("xl/pivottables/pivottable") and low.endswith(".xml"):
                out["pivots"] += 1
            elif low.startswith("xl/slicers/") and low.endswith(".xml"):
                out["slicers"] += 1
            elif low.startswith("xl/timelines/") and low.endswith(".xml"):
                out["timelines"] += 1
            elif low.startswith("xl/threadedcomments/"):
                out["threaded_comments"] += 1
            elif low.startswith("xl/externallinks/externallink"):
                out["external_links"] += 1
            elif low.startswith("xl/ctrlprops/"):
                out["form_controls"] += 1
            elif re.match(r"xl/charts/(style|colors)\d+\.xml$", low):
                out["chart_styles"] += 1
            elif low.startswith("customxml/") and low.endswith(".xml") and "props" not in low:
                out["custom_xml"] += 1
        for n in names:
            low = n.lower()
            if not low.endswith(".xml") or z.getinfo(n).file_size > 30_000_000:
                continue
            if low.startswith("xl/drawings/drawing"):
                data = z.read(n)
                out["shapes"] += len(re.findall(rb"<(?:xdr:)?sp[ >]", data))
            elif low.startswith("xl/worksheets/sheet"):
                data = z.read(n)
                out["sparklines"] += len(re.findall(rb"<x14:sparklineGroup[ >]", data))
                out["x14_rules"] += len(re.findall(rb"<x14:conditionalFormatting[ >]", data))
                out["x14_rules"] += len(re.findall(rb"<x14:dataValidation[ >]", data))
    return {k: v for k, v in out.items() if v}


def predicted_losses(inv: dict) -> dict:
    """What openpyxl does not write back (from the inventory): {kind: count}. Never hidden from the user."""
    return {k: v for k, v in inv.items() if k in LOST_KINDS}


# ---------------------------------------------------------------- regions (the tables inside a sheet)


@dataclass
class ColInfo:
    c: int
    letter: str
    header: str
    type: str = "text"
    unit: str = ""
    fmt: str = ""
    filled: int = 0
    formulas: int = 0
    pattern: str = ""  # majority R1C1 pattern of its formulas
    pattern_share: float = 0.0
    sample: list = field(default_factory=list)
    example: str = ""  # the first formula of the majority pattern, as written in its cell (A1)
    example_row: int = 0


@dataclass
class Region:
    sheet: str
    header: int  # header row
    r0: int  # first data row
    r1: int  # last data row
    c0: int
    c1: int
    columns: list[ColInfo] = field(default_factory=list)
    total_row: int | None = None
    table: str | None = None
    title: str | None = None

    @property
    def id(self) -> str:
        return Area(self.sheet, self.header, self.c0, self.total_row or self.r1, self.c1).text()

    @property
    def data_area(self) -> Area:
        return Area(self.sheet, self.r0, self.c0, self.r1, self.c1)

    @property
    def n(self) -> int:
        return self.r1 - self.r0 + 1

    def col(self, key: str) -> ColInfo | None:
        """A column by header (case- and accent-insensitive) or by letter."""
        from birds.harness.analysis.cells import plain

        k = plain(str(key))
        for ci in self.columns:
            if plain(ci.header) == k:
                return ci
        for ci in self.columns:
            if ci.letter.lower() == str(key).strip().lower():
                return ci
        return None


def _is_text(v) -> bool:
    return isinstance(v, str) and not v.startswith("=") and bool(v.strip()) and not re.fullmatch(
        r"[-+]?[\d\s.,]+\s*(%|€)?", v.strip())  # fmt: skip


def _text_share(s: SheetData, r: int, cols: list[int]) -> float:
    return sum(_is_text(s.cells.get((r, c))) for c in cols) / max(len(cols), 1)


def _row_cells(s: SheetData) -> dict[int, list[int]]:
    rows: dict[int, list[int]] = {}
    for (r, c), v in s.cells.items():
        if v is not None and v != "":
            rows.setdefault(r, []).append(c)
    for r in rows:
        rows[r].sort()
    return rows


def _title_row(s: SheetData, r: int, cols: list[int], width: int) -> bool:
    """A title above a table: one filled cell, or a merged cell spanning ≥ 80 % of the table's width (G3)."""
    if len(cols) == 1:
        return True
    for m in s.merged:
        if m.r0 <= r <= m.r1 and m.cols >= max(2, 0.8 * width):
            return True
    return False


def regions(book: Book, sheet: str) -> list[Region]:
    s = book.sheet(sheet)
    rows = _row_cells(s)
    out: list[Region] = []
    used: set[int] = set()
    for tname, t in book.tables.items():  # Excel tables first: their own header and columns
        if t["sheet"].lower() != s.name.lower():
            continue
        r0, c0, r1, c1 = t["area"]
        reg = Region(s.name, r0, r0 + (1 if t["header"] else 0), r1 - (1 if t["totals"] else 0), c0, c1,
                     total_row=r1 if t["totals"] else None, table=tname)  # fmt: skip
        out.append(reg)
        used.update(range(r0, r1 + 1))
    width = max((len(cs) for cs in rows.values()), default=0)
    r = 1
    ordered = sorted(rows)
    i = 0
    while i < len(ordered) and len(out) < MAX_REGIONS:
        r = ordered[i]
        i += 1
        if r in used:
            continue
        cols = rows[r]
        matrix = r == 1 and book.kind == "csv" and (book.meta.get("csv") or {}).get("numeric_first")
        if not matrix and (len(cols) < 2 or _title_row(s, r, cols, width)):
            continue
        vals = [s.cells.get((r, c)) for c in cols]
        if not matrix and sum(_is_text(v) for v in vals) < 0.6 * len(vals):
            continue
        nxt = r + 1
        if nxt not in rows or len([c for c in rows[nxt] if cols[0] <= c <= cols[-1] + 1]) < 1:
            continue
        if nxt not in used and len(rows[nxt]) > len(cols) and _text_share(s, nxt, rows[nxt]) >= 0.6:
            continue  # a group header above the real one (« Période | Montants » over « Date | Région | … »)
        c0, c1 = cols[0], cols[-1]
        last = r
        k = r + 1
        while True:
            if k in rows and any(c0 <= c <= c1 for c in rows[k]):
                last = k
                k += 1
                continue
            # one empty row inside the data (a forgotten line, a gap before « Total »): the table goes on when the
            # row after it fills the same columns and is not the header of another table
            after = [c for c in rows.get(k + 1, []) if c0 <= c <= c1]
            if k not in rows and k + 1 not in used and after and (
                    len(after) >= max(1, (c1 - c0 + 1) // 2) and _text_share(s, k + 1, after) < 0.6
                    or _TOTAL.match(str(s.cells.get((k + 1, after[0]))))):  # fmt: skip
                k += 1
                continue
            break
        if last == r:
            continue
        reg = Region(s.name, r, r if matrix else r + 1, last, c0, c1)
        title_cell = next((s.cells.get((r - d, c)) for d in (1, 2) for c in (rows.get(r - d) or [])[:1]
                           if isinstance(s.cells.get((r - d, c)), str)), None)  # fmt: skip
        reg.title = title_cell
        # the total row: « Total » in its first cells, or SUMs of the column above
        tail = [s.cells.get((last, c)) for c in range(c0, c1 + 1)]
        full_sums = all(isinstance(v, str) and re.fullmatch(
            rf"=SUM\({col_letter(c)}{reg.r0}:{col_letter(c)}{last-1}\)", v, re.I)
            for c, v in enumerate(tail, c0))
        if last > reg.r0 and (full_sums or any(isinstance(v, str) and _TOTAL.match(v) for v in tail[:2]) or (
                sum(isinstance(v, str) and re.match(r"=\s*(SUM|SUBTOTAL|SOMME)\(", v, re.I) is not None
                    for v in tail) >= 1 and sum(v is not None for v in tail) <= max(2, len(tail) // 2 + 1))):  # fmt: skip
            reg.total_row = last
            reg.r1 = last - 1
        out.append(reg)
        used.update(range(r, last + 1))
        while i < len(ordered) and ordered[i] <= last:
            i += 1
    for reg in out:
        _columns(book, reg)
    out.sort(key=lambda g: (g.header, g.c0))
    return out


def _columns(book: Book, reg: Region) -> None:
    from birds.harness.analysis.profile import type_column

    s = book.sheet(reg.sheet)
    reg.columns = []
    for c in range(reg.c0, reg.c1 + 1):
        head = None if reg.r0 == reg.header else s.cells.get((reg.header, c))
        header = " ".join(str(head).split()) if head is not None else f"Colonne {col_letter(c)}"
        vals, fmts, pats = [], Counter(), Counter()
        firsts: dict[str, tuple[str, int]] = {}
        nform = 0
        for r in range(reg.r0, reg.r1 + 1):
            raw = s.cells.get((r, c))
            fmt = s.fmts.get((r, c), "")
            if fmt:
                fmts[fmt] += 1
            if isinstance(raw, str) and raw.startswith("="):
                nform += 1
                pat = F.r1c1(raw, r, c)
                pats[pat] += 1
                firsts.setdefault(pat, (raw, r))
                v = book.value(reg.sheet, r, c)
                if isinstance(v, V.XLError):
                    v = None
                if isinstance(v, float) and is_date_format(fmt):
                    from birds.harness.workbook.numfmt import from_serial

                    v = from_serial(v)
            else:
                v = raw
            vals.append(v)
        col = type_column(header, vals)
        pattern, share = ("", 0.0)
        if pats:
            pattern, k = pats.most_common(1)[0]
            share = k / nform
        sample = []
        for v in col.values:
            if v is not None and str(v) not in sample:
                sample.append(v.strftime("%d/%m/%Y") if hasattr(v, "strftime") else str(v)[:24])
            if len(sample) >= 4:
                break
        fmt = fmts.most_common(1)[0][0] if fmts else ""
        unit = col.unit or ("€" if "€" in fmt else "%" if "%" in fmt else "")
        reg.columns.append(ColInfo(c, col_letter(c), header, col.type, unit, fmt, sum(v is not None for v in vals),
                                   nform, pattern, share, sample, *firsts.get(pattern, ("", 0))))  # fmt: skip


# ---------------------------------------------------------------- the map


@dataclass
class WorkbookMap:
    book: Book
    regions: dict  # sheet -> [Region]

    def all_regions(self) -> list[Region]:
        return [g for s in self.book.sheets for g in self.regions.get(s.name, [])]

    def region(self, rid: str) -> Region | None:
        rid_l = rid.replace("'", "").lower()
        for g in self.all_regions():
            if g.id.replace("'", "").lower() == rid_l or (g.table and g.table.lower() == rid_l):
                return g
        try:
            a = parse_area(rid)
        except Exception:  # noqa: BLE001
            return None
        for g in self.all_regions():
            if a.sheet and g.sheet.lower() == a.sheet.lower() and g.header <= a.r0 <= (g.total_row or g.r1) + 1 \
                    and a.c0 <= g.c1 and a.c1 >= g.c0:  # fmt: skip
                return g
        return None

    def main_region(self) -> Region | None:
        regs = self.all_regions()
        return max(regs, key=lambda g: g.n * len(g.columns)) if regs else None


def build_map(book: Book) -> WorkbookMap:
    return WorkbookMap(book, {s.name: regions(book, s.name) for s in book.sheets})


_TYPES = {"fr": {"number": "nombre", "date": "date", "category": "catégorie", "text": "texte", "bool": "oui/non",
                 "id": "identifiant"},
          "en": {"number": "number", "date": "date", "category": "category", "text": "text", "bool": "yes/no",
                 "id": "identifier"}}  # fmt: skip


def map_text(m: WorkbookMap, findings: list | None = None, lang: str = "fr", max_chars: int = 5200,
             a1: bool = False) -> str:
    """The map as compact text for the planner (≈ 1 500 tokens at most): sheets, regions and their columns, Excel
    tables, names, and the audit's findings (ids F1…). ``a1``: a column's formula is shown as it is written in its
    first cell (« =D4*E4, ligne 4 ») instead of its R1C1 pattern. Live 11/12/2026 (Bird 35B, ventes_2026.xlsx, « ajoute
    une colonne Marge = CA - Coût »): the model copied the R1C1 notation of the map into its patch (« =RC[-2]-RC[-1]
    »), which the workbook refused; a model writes the notation it reads. The R1C1 text stays the default: it is the
    one the trained planner prompts were built with (birds/synth/workbook_specs.py)."""
    fr = lang != "en"
    lines = []
    for s in m.book.sheets:
        head = (f"Feuille « {s.name} »" if fr else f"Sheet '{s.name}'") + f" (A1:{cell_name(max(s.max_row, 1), max(s.max_col, 1))}"
        if s.freeze:
            head += (", volets figés " if fr else ", frozen at ") + s.freeze
        if s.hidden:
            head += ", masquée" if fr else ", hidden"
        lines.append(head + ")")
        # Planner references must use the worksheet's native indexes, not the filtered preview order.
        anchors = [f"{i}={at}" for i, at in enumerate(s.charts[:8]) if re.fullmatch(r"[A-Z]{1,3}\d{1,7}", at)]
        if anchors:
            lines.append(("Graphiques (index=cellule) " if fr else "Charts (index=cell) ") + ", ".join(anchors))
        for g in m.regions.get(s.name, []):
            what = (f"  tableau Excel {g.table} " if g.table else "  région ") if fr else (
                f"  Excel table {g.table} " if g.table else "  region ")  # fmt: skip
            lines.append(what + f"{g.id} ({'en-tête ligne' if fr else 'header row'} {g.header}, {g.n} "
                         f"{'lignes' if fr else 'rows'}" + (f", total {'ligne' if fr else 'row'} {g.total_row}"
                                                             if g.total_row else "") + ") :")  # fmt: skip
            cols = []
            for ci in g.columns:
                bits = [_TYPES["fr" if fr else "en"].get(ci.type, ci.type)]
                if ci.unit:
                    bits.append(ci.unit)
                if ci.formulas and a1 and ci.example:
                    bits.append(("formule " if fr else "formula ") + ci.example[:60]
                                + (f" en ligne {ci.example_row}" if fr else f" in row {ci.example_row}"))
                elif ci.formulas:
                    bits.append(("formule " if fr else "formula ") + ci.pattern[:60])
                elif ci.type in ("category", "text") and ci.sample:
                    bits.append(", ".join(ci.sample[:3]))
                cols.append(f"{ci.letter} {ci.header} ({'; '.join(bits)})")
            lines.append("    " + " ; ".join(cols))
    if m.book.names:
        lines.append(("Noms : " if fr else "Names: ") + " ; ".join(f"{k} = {v}" for k, v in list(m.book.names.items())[:12]))
    if findings:
        lines.append(("Points à revoir : " if fr else "Findings: ") + " ; ".join(
            f"{f['id']} {f['code']} {f['range']}" for f in findings[:20]))  # fmt: skip
    text = "\n".join(lines)
    return text if len(text) <= max_chars else text[: max_chars - 1] + "…"


def sheet_label(sheet: str) -> str:
    return quote_sheet(sheet)


__all__ = ["Book", "ColInfo", "Region", "SheetData", "WorkbookError", "WorkbookMap", "book_from_csv",
           "book_from_openpyxl", "build_map", "inventory", "map_text", "open_book", "predicted_losses",
           "regions"]  # fmt: skip
