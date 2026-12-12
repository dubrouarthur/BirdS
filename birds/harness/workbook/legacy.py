"""Read an .xls attachment without changing its bytes, filename, or the keys of its patch history.

Some senders give genuine OOXML workbooks the old extension. Use the existing OOXML reader for
these, including its VBA preservation checks. True BIFF workbooks are data imports. Only cell
values and basic number formats go into the editable copy. No Excel process, macro or link is run.
"""

from __future__ import annotations

import math
import os
import shutil
import tempfile
import zipfile
from contextlib import contextmanager
from pathlib import Path

from .model import MAX_CELLS, MAX_SHEETS, WorkbookError, _check
from .values import put

NOTICE = {
    "fr": "Bird travaille sur une copie des valeurs du fichier .xls. Les formules d’origine, les graphiques et les "
          "macros ne sont pas repris. Vos modifications seront exportées en .xlsx. L’original reste intact.",
    "en": "Bird is working on a copy of the saved .xls values. Original formulas, charts and macros are omitted. "
          "Changes are exported as .xlsx. The original is unchanged.",
}
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_BOF = (b"\x09\x00", b"\x09\x02", b"\x09\x04", b"\x09\x08")  # unwrapped BIFF 2–8
_TOO_LARGE = "this .xls workbook exceeds the import limits"


@contextmanager
def normalized(path: Path):
    """Yield (temporary OOXML path, values_only). Never use a sibling path in the user's workspace."""
    from birds.harness.tools.files import ZIP_MAX_BYTES

    if path.stat().st_size > ZIP_MAX_BYTES:
        raise WorkbookError(_TOO_LARGE)
    with path.open("rb") as src:
        head = src.read(8)
    with tempfile.TemporaryDirectory(prefix="bird-xls-") as tmp:
        if head.startswith(b"PK\x03\x04"):
            try:
                _check(path)  # bound total expanded size and compression ratio before reading an entry
                with zipfile.ZipFile(path) as z:
                    names = set(z.namelist())
                    if not {"xl/workbook.xml", "[Content_Types].xml"} <= names:
                        raise WorkbookError("this archive is not an Excel workbook")
                    macros = "xl/vbaProject.bin" in names or b"macroenabled" in z.read("[Content_Types].xml").lower()
            except WorkbookError:
                raise
            except Exception:
                raise WorkbookError("this Excel archive is damaged or encrypted") from None
            target = Path(tmp) / ("book.xlsm" if macros else "book.xlsx")
            shutil.copyfile(path, target)
            yield target, False
        elif head == _OLE or head.startswith(_BOF):
            target = Path(tmp) / "book.xlsx"
            try:
                _convert(path, target, ZIP_MAX_BYTES)
            except WorkbookError:
                raise
            except Exception:
                raise WorkbookError("this .xls workbook is damaged, encrypted or unsupported") from None
            yield target, True
        else:
            raise WorkbookError("this file is not an Excel workbook")


def _convert(path: Path, target: Path, budget: int) -> None:
    import openpyxl
    import xlrd

    # Process one worksheet at a time. Count the expanded cells and repeated shared strings too.
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    remaining = MAX_CELLS
    with open(os.devnull, "w") as log, xlrd.open_workbook(
        str(path), logfile=log, on_demand=True, ragged_rows=True, formatting_info=True
    ) as src:
        if not 0 < src.nsheets <= MAX_SHEETS:
            raise WorkbookError(_TOO_LARGE)
        for i in range(src.nsheets):
            sheet = src.sheet_by_index(i)
            remaining -= sheet.nrows * sheet.ncols
            if remaining < 0:
                raise WorkbookError(_TOO_LARGE)
            ws = wb.create_sheet(sheet.name)
            if ws.title != sheet.name:
                raise WorkbookError("duplicate or invalid .xls sheet name")
            ws.sheet_state = ("visible", "hidden", "veryHidden")[sheet.visibility]
            for r in range(sheet.nrows):
                for c in range(sheet.row_len(r)):
                    old = sheet.cell(r, c)
                    if old.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                        continue
                    value = old.value
                    if old.ctype == xlrd.XL_CELL_BOOLEAN:
                        value = bool(value)
                    elif old.ctype == xlrd.XL_CELL_DATE:
                        date = xlrd.xldate_as_datetime(value, src.datemode)
                        value = date.time() if 0 <= value < 1 else date
                    elif old.ctype == xlrd.XL_CELL_ERROR:
                        value = xlrd.error_text_from_code.get(value, "#VALUE!")
                    elif old.ctype == xlrd.XL_CELL_TEXT:
                        budget -= len(value.encode("utf-8"))
                        if budget < 0 or len(value) > 32767:
                            raise WorkbookError(_TOO_LARGE)
                    elif not math.isfinite(value):
                        raise WorkbookError("invalid number in .xls workbook")
                    cell = put(ws.cell(r + 1, c + 1), value)
                    if old.ctype == xlrd.XL_CELL_TEXT:
                        cell.data_type = "s"  # includes literal '=…' or '#N/A' typed as text
                    if old.ctype in (xlrd.XL_CELL_DATE, xlrd.XL_CELL_NUMBER):
                        fmt = src.format_map.get(src.xf_list[old.xf_index].format_key)
                        if fmt and fmt.format_str and fmt.format_str != "General":
                            cell.number_format = fmt.format_str
            src.unload_sheet(i)
    wb.save(target)
