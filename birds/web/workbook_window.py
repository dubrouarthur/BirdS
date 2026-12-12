"""Stateless window of a large, unedited XLSX data sheet. Never used to save or analyse the workbook.

Validate the entire sheet and keep only the requested rows in a temporary in-memory copy. Openpyxl reads
the original styles, date system, shared strings, column widths and frozen panes. Workbooks with
dependencies between cells or other sheets take the regular path, including every edit and export.
"""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

MIN_FILE = 350_000
_SHEET = "xl/worksheets/sheet1.xml"
_STRINGS = "xl/sharedStrings.xml"
_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_COMPLEX = re.compile(rb"<(?:[\w.-]+:)?(?:f|mergeCells|drawing|extLst|tableParts|hyperlinks)(?:\s|/?>)")
_REF = re.compile(r"([A-Z]{1,3})([1-9][0-9]{0,6})")


def _part(archive: zipfile.ZipFile, name: str) -> bytes:
    """Refuse DTDs and entities before XML parsing. These errors must not retry on the regular path."""
    from birds.harness.workbook.model import WorkbookError

    data = archive.read(name)
    if name.lower().endswith((".xml", ".rels")):
        markup = data.replace(b"\0", b"") if b"\0" in data else data
        if b"<!DOCTYPE" in markup or b"<!ENTITY" in markup:
            raise WorkbookError("XML declarations of document types or entities are not allowed")
    return data


def _compact_dense(xml: bytes, start: int, end: int, limit: int) -> bytes:
    """Clip a strictly rectangular, unprefixed sheet of scalar cells before building XML nodes.

    Only the usual dense OpenXML layout qualifies. Check every coordinate against its row and
    column, including cells outside the window. Keep both boundary rows for the normal dimension
    checks. Unsupported layouts, styles-only cells, rich/shared strings, etc. keep the full scan.
    """
    from xml.parsers.expat import ParserCreate

    from openpyxl.utils.cell import column_index_from_string, get_column_letter

    if not xml.startswith(b'<worksheet xmlns="' + _NS[1:-1].encode() + b'">'):
        return xml
    dim = re.search(rb'<dimension ref="A1:([A-Z]{1,3})([1-9][0-9]{0,6})"/>', xml[:1024])
    if not dim:
        return xml
    width, height = column_index_from_string(dim[1].decode()), int(dim[2])
    if width > 32 or height <= end - start + 3 or width * height > limit:
        return xml
    opening, closing = b"<sheetData>", b"</sheetData>"
    pos = xml.find(opening)
    stop = xml.rfind(closing)
    if pos < 0 or stop <= pos:
        return xml
    pos += len(opening)
    # A full row has exactly one value per column. No skipped cells, child tags or extra attributes.
    cell = rb'\1"(?: s="[0-9]{1,6}")? t="(?:inlineStr"><is><t>[^<]{1,32767}</t></is>|[nb]"><v>[^<]{1,64}</v>)</c>'
    cells = b"".join(b'<c r="' + get_column_letter(c).encode() + cell for c in range(1, width + 1))
    row = re.compile(rb'<row r="([1-9][0-9]{0,6})">' + cells + b"</row>")
    keep = [xml[:pos]]
    for n in range(1, height + 1):
        match = row.match(xml, pos, stop)
        if not match or int(match[1]) != n:
            return xml
        if n == 1 or n == height or start <= n <= end:
            keep.append(match[0])
        pos = match.end()
    if pos != stop:
        return xml
    # Validate XML including character references and encoding in the discarded rows. _slice has
    # already rejected all declarations and entities. Expat builds no tree and uses no resolver.
    ParserCreate(namespace_separator="|").Parse(xml, True)
    keep.append(xml[stop:])
    return b"".join(keep)


def _slice(xml: bytes, start: int, end: int, shared: list[str]):
    from lxml import etree
    from openpyxl.utils.cell import column_index_from_string

    from birds.harness.workbook.model import MAX_CELLS

    if b"<!" in xml or b"\x00" in xml or _COMPLEX.search(xml):
        return None
    xml = _compact_dense(xml, start, end, MAX_CELLS)
    row_tag, data_tag, cell_tag = (_NS + tag for tag in ("row", "sheetData", "c"))
    value_tag, inline_tag, text_tag = (_NS + tag for tag in ("v", "is", "t"))
    stream = etree.iterparse(io.BytesIO(xml), events=("end",), tag=row_tag, resolve_entities=False,
                             load_dtd=False, no_network=True, huge_tree=False)
    last = height = width = count = 0
    for _, row in stream:
        parent = row.getparent()
        number = row.get("r")
        if parent is None or parent.tag != data_tag or not number or not last < int(number) <= 1_048_576:
            return None
        last = int(number)
        count += len(row)
        if count > MAX_CELLS:
            return None
        col = 0
        for cell in row:
            ref = _REF.fullmatch(cell.get("r", ""))
            if cell.tag != cell_tag or not ref or ref[2] != number:
                return None
            current = column_index_from_string(ref[1])
            if not col < current <= 16384:
                return None
            col = current
            # The workbook model counts values (including zero and False), never a style or an
            # empty row. Retain styled blanks inside the requested window for openpyxl to render.
            if not len(cell):
                continue
            if len(cell) != 1:
                return None
            child = cell[0]
            kind = cell.get("t", "n")
            if kind == "inlineStr":
                if child.tag != inline_tag or len(child) != 1 or child[0].tag != text_tag:
                    return None  # rich strings take the complete parser
                filled = child[0].text
            elif child.tag == value_tag and kind in ("n", "s", "str", "b", "e", "d"):
                filled = child.text
                if filled and kind == "s":
                    index = int(filled)
                    if not 0 <= index < len(shared):
                        return None
                    filled = shared[index]
            else:
                return None
            if filled:
                height, width = last, max(width, col)
        if not start <= last <= end:
            parent.remove(row)
    if not height or stream.root.tag != _NS + "worksheet":
        return None
    return etree.tostring(stream.root, encoding="utf-8"), height, width


def read(path: Path, first: int, last: int):
    """Return a grid-only State or None for the full parser. Never cache file data across requests."""
    if path.suffix.lower() != ".xlsx" or path.stat().st_size < MIN_FILE:
        return None
    from birds.harness.workbook import model, ops

    model._check(path)
    try:
        import openpyxl
        from openpyxl.reader.strings import read_string_table

        buf = io.BytesIO()
        with zipfile.ZipFile(path) as src:
            names = src.namelist()
            if [n for n in names if n.startswith("xl/worksheets/")] != [_SHEET]:
                return None
            if len(names) != len(set(names)) or len(names) > 100:
                return None
            with zipfile.ZipFile(buf, "w") as out:
                # The archive has already passed the same expanded-size and compression limits as a full open.
                # Check all of this candidate workbook's XML parts before parsing cell data.
                for name in names:
                    if name != _SHEET:
                        out.writestr(name, _part(src, name))
                xml = _part(src, _SHEET)
                shared = []
                if _STRINGS in names:
                    with out.open(_STRINGS) as strings:
                        shared = read_string_table(strings)
                part = _slice(xml, first, last, shared)
                del shared, xml
                if part is None:
                    return None
                clipped, height, width = part
                out.writestr(_SHEET, clipped)
        buf.seek(0)
        wb = openpyxl.load_workbook(buf)
        if len(wb.sheetnames) != 1 or len(wb.worksheets) != 1:
            return None
        book = model.book_from_openpyxl(wb, path.name)
        book.sheets[0].max_row = height
        book.sheets[0].max_col = width
        book.meta["grid_only"] = True
        return ops.State(book)
    except model.WorkbookError:
        raise
    except Exception:  # noqa: BLE001 - unsupported syntax or a damaged file goes to the normal validation path
        return None
