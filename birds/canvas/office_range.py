"""Read one explicitly named XLSX rectangle, never revise the file or follow its links."""

from __future__ import annotations

import io
import json
import re
import zipfile
from contextlib import closing

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter, quote_sheetname, range_boundaries

from . import officemap

_CELL = r"\$?[A-Za-z]{1,3}\$?[1-9][0-9]{0,6}"
_ADDRESS = re.compile(rf"{_CELL}(?::{_CELL})?")
MAX_CELLS = 500


def _bounds(address):
    if not isinstance(address, str) or not _ADDRESS.fullmatch(address):
        raise ValueError("use an A1 address or rectangle (e.g. B2:D8), with sheet specified separately")
    left, top, right, bottom = range_boundaries(address)
    if left > right or top > bottom or right > 16384 or bottom > 1048576:
        raise ValueError("invalid Excel range: use ordered corners within A1:XFD1048576")
    if (bottom - top + 1) * (right - left + 1) > MAX_CELLS:
        raise ValueError(f"range exceeds {MAX_CELLS} cells; request a smaller rectangle")
    return left, top, right, bottom


def _read(data, sheet, bounds, cached=False):
    left, top, right, bottom = bounds
    with closing(load_workbook(io.BytesIO(data), read_only=True, keep_links=False, data_only=cached)) as wb:
        if sheet not in wb.sheetnames:
            return None
        found = {}
        for row in wb[sheet].iter_rows(min_row=top, max_row=bottom, min_col=left, max_col=right):
            for cell in row:
                if cell.value is not None and top <= cell.row <= bottom and left <= cell.column <= right:
                    found[cell.row, cell.column] = (cell.data_type, cell.value)
        return found


def _engine(data, size):
    # The formula engine needs all dependencies, never an incomplete workbook in
    # which omitted inputs look like zero. Limit the optional non-streaming pass.
    if size > 2_000_000:
        return None
    try:
        from lxml import etree

        remaining = 30_000
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for name in archive.namelist():
                if not name.lower().endswith(".xml"):
                    continue
                root = etree.fromstring(archive.read(name), etree.XMLParser(resolve_entities=False, no_network=True))
                remaining -= sum(1 for _ in root.iter("{*}c"))
                if remaining < 0:
                    return None
                for el in root.iter("{*}mergeCell", "{*}hyperlink"):
                    # openpyxl materializes every cell of these ranges, even on a sparse sheet.
                    left, top, right, bottom = range_boundaries(el.get("ref"))
                    if left > right or top > bottom:
                        return None
                    remaining -= (bottom - top + 1) * (right - left + 1)
                    if remaining < 0:
                        return None
        with closing(load_workbook(io.BytesIO(data), keep_links=False)) as wb:
            return officemap._engine(wb)
    except Exception:  # noqa: BLE001 - optional calculation must not hide a readable formula
        return None


def _literal(value):
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    return str(value)


def _formula(value, key, cached, engine):
    text = value if isinstance(value, str) else getattr(value, "text", None)
    expr = json.dumps(text, ensure_ascii=False)[1:-1] if text else "(formule spéciale)"
    if cached is not None:
        return f"{expr} (= {_literal(cached)}) [cache]"
    if engine:
        try:
            result = engine.value(*key)
            if result is not None and key not in engine.unverified:
                # Preserve raw decimal precision, while matching map notation for errors and integers.
                literal = _literal(result)
                if hasattr(result, "code") or (isinstance(result, float) and result.is_integer()):
                    literal = officemap._value_text(result)
                return f"{expr} (= {literal}) [recalculé]"
        except Exception:  # noqa: BLE001 - unsupported expressions and deadlines have no trustworthy result
            pass
    return expr + " (sans valeur en cache)"


def _page(items, start, max_chars):
    start = min(len(items), max(0, start))
    room = max(1, min(max_chars, officemap.MAX_PAGE_CHARS))
    page, cursor, size = [], start, 0
    while cursor < min(len(items), start + officemap.MAX_LINES):
        item = items[cursor]
        line = f"[{item['id']}] {item['text']}"
        suffix = f"\n… next page: start={cursor + 1}" if cursor + 1 < len(items) else ""
        left = room - size - len(suffix)
        if len(line) > left:
            if page:
                break
            if suffix and left < len(item["id"]) + 4:
                short = room - len(f"\n… start={cursor + 1}")
                left = short if short >= len(item["id"]) + 4 else room
            if len(line) > left:
                line = line[:left - 1] + "…"
        page.append(line)
        size += len(line) + 1
        cursor += 1
    text = "\n".join(page)
    nxt = cursor if cursor < len(items) else None
    if nxt:
        suffix = f"\n… next page: start={nxt}"
        if len(text) + len(suffix) > room:
            suffix = f"\n… start={nxt}"
        if len(text) + len(suffix) <= room:
            text += suffix
    return {"kind": "xlsx", "text": text, "items": items, "lines": len(items), "next": nxt}


def outline(data: bytes, sheet: str, address: str, *, start: int = 0, max_chars: int = 16000) -> dict:
    """One line per cell in row-major order, including empty cells. Offsets count cells, starting at zero."""
    if not isinstance(sheet, str) or not sheet.strip() or len(sheet) > 31 or re.search(r"[\x00-\x1f\x7f]", sheet):
        raise ValueError("specify an exact worksheet name")
    if type(start) is not int or type(max_chars) is not int:
        raise ValueError("start and max_chars must be integers")
    bounds = _bounds(address)
    officemap.check_zip(data)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos = z.infolist()
            if len(infos) > 4000 or len({i.filename.casefold() for i in infos}) != len(infos):
                raise ValueError
            size = sum(i.file_size for i in infos)
        cells = _read(data, sheet, bounds)
        formulas = {p for p, (kind, _) in (cells or {}).items() if kind == "f"}
        values = _read(data, sheet, bounds, cached=True) if formulas else {}
    except Exception as exc:  # noqa: BLE001 - never disclose workbook contents through a parser diagnostic
        raise ValueError("unreadable XLSX workbook") from exc
    if cells is None:
        raise ValueError("worksheet not found: use its exact name, including accents and spaces")
    engine = _engine(data, size) if formulas.difference(values) else None
    name = sheet if re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]*", sheet) else quote_sheetname(sheet)
    left, top, right, bottom = bounds
    items = []
    for r in range(top, bottom + 1):
        for c in range(left, right + 1):
            ident = f"{name}!{get_column_letter(c)}{r}"
            kind, value = cells.get((r, c), (None, None))
            if kind == "f":
                text = _formula(value, (sheet, r, c), values.get((r, c), (None, None))[1], engine)
            else:
                text = "(empty)" if value is None else _literal(value)
            items.append({"id": ident, "type": "cell", "text": text})
    return _page(items, start, max_chars)
