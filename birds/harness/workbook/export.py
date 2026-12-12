"""The workbook given back: the same file with the patches applied, saved by openpyxl, with every formula's value
written as its cached value (previewers and other readers show it; Excel recalculates on opening anyway), the
macros kept in a .xlsm, pivot tables set to refresh on opening — and the preservation report: the parts of the
original file that the saved one no longer has, compared part by part (never a silent loss)."""

from __future__ import annotations

import csv
import io
import re
import tempfile
import zipfile
from pathlib import Path

from birds.harness.workbook import values as V
from birds.harness.workbook.model import inventory, predicted_losses
from birds.harness.workbook.numfmt import render, to_serial

MIME = {"xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "xlsm": "application/vnd.ms-excel.sheet.macroEnabled.12", "csv": "text/csv; charset=utf-8"}  # fmt: skip


_CSV_INJECTION = re.compile(r"^[=+\-@\t\r]")
_NUMBER = re.compile(r"[-+]?[\d\s\u202f\u00a0.,]+\s*(%|€)?")


def file_name(name: str, version: int, ext: str, sheet: str | None = None) -> str:
    """« classeur.xlsx », v3 → « classeur-bird-v3.xlsx »."""
    stem = re.sub(r"[^\w.\- ]+", "", Path(name).stem).strip()[:60] or "classeur"
    stem = re.sub(r"-bird-v\d+$", "", stem)
    if sheet:
        stem += "-" + re.sub(r"[^\w\- ]+", "", sheet)[:30]
    return f"{stem}-bird-v{version}.{ext}"


def _cached_xml(v) -> tuple[str | None, str | None]:
    """(cell type, <v> text) of a computed value, or (None, None) to leave the cell without a cached value."""
    if v is None:
        return None, None
    if isinstance(v, bool):
        return "b", "1" if v else "0"
    if isinstance(v, V.XLError):
        return "e", v.code if v.code != "#CYCLE!" else None
    if isinstance(v, int | float):
        x = float(v)
        if x != x or abs(x) > 1e300:
            return None, None
        return "n", repr(x) if not x.is_integer() else str(int(x))
    if hasattr(v, "year"):
        return "n", repr(to_serial(v))
    s = str(v)
    return "str", s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def write_cached(path: Path, book, *, calculated: dict | None = None) -> int:
    """Each formula cell of every sheet gets its computed value as cached <v> (functions Bird does not evaluate keep
    none: Excel computes them on opening). A freshly generated workbook may also have Calc results for this version.
    Never reuse these values for a user's patch: the inputs could have changed."""
    out = path.with_suffix(".tmp")
    count = _write_cached(path, out, book, calculated)
    out.replace(path)
    return count


def cache_bytes(data: bytes, book) -> bytes:
    """The same checked caches for an edit_office_file revision, without writing the attachment to disk."""
    out = io.BytesIO()
    count = _write_cached(io.BytesIO(data), out, book, None)
    return out.getvalue() if count else data


def _write_cached(source, out, book, calculated) -> int:
    book.compute_all()
    with zipfile.ZipFile(source) as z:
        items = [(i, z.read(i.filename)) for i in z.infolist()]
        names = {i.filename for i, _ in items}
        wb_xml = z.read("xl/workbook.xml").decode("utf-8")
        rels = z.read("xl/_rels/workbook.xml.rels").decode("utf-8")
    targets = dict(re.findall(r'<Relationship[^>]*Id="([^"]+)"[^>]*Target="([^"]+)"', rels))
    targets.update({k: v for v, k in re.findall(r'<Relationship[^>]*Target="([^"]+)"[^>]*Id="([^"]+)"', rels)})
    sheet_files = {}
    for name, rid in re.findall(r'<sheet [^>]*name="([^"]+)"[^>]*r:id="([^"]+)"', wb_xml):
        t = targets.get(rid, "")
        t = t.lstrip("/")
        t = t if t.startswith("xl/") else "xl/" + t
        if t in names:
            sheet_files[t] = _unescape(name)
    count = 0

    def fill_sheet(sheet: str, text: str) -> str:
        nonlocal count
        if not book.has_sheet(sheet):
            return text

        def fill(m: re.Match) -> str:
            nonlocal count
            open_tag, ref, f = m.group(1), m.group(2), m.group(3)
            from birds.harness.workbook.refs import parse_cell

            try:
                r, c = parse_cell(ref)
            except Exception:  # noqa: BLE001
                return m.group(0)
            key = (book.sheet_name(sheet), r, c)
            if calculated and key in calculated:
                value = calculated[key]
            elif key in book.engine.unverified:
                return m.group(0)
            else:
                value = book.value(sheet, r, c)
            t, val = _cached_xml(value)
            if val is None:
                return m.group(0)
            tag = re.sub(r'\s+t="[^"]*"', "", open_tag)
            if t != "n":
                tag = tag[:-1] + f' t="{t}">'
            count += 1
            return f"{tag}{f}<v>{val}</v></c>"

        return re.sub(r'(<c r="([A-Z]{1,3}\d{1,7})"[^>]*>)(<f>[^<]*</f>|<f [^>]*>[^<]*</f>)(?:<v></v>|<v ?/>|<v>[^<]*</v>)?</c>',
                      fill, text)  # fmt: skip

    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for info, data in items:
            if info.filename in sheet_files:
                data = fill_sheet(sheet_files[info.filename], data.decode("utf-8")).encode("utf-8")
            z.writestr(info, data)
    return count


def _unescape(s: str) -> str:
    return s.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&apos;", "'")


def save(state, fmt: str = "xlsx", sheet: str | None = None, lang: str = "fr") -> tuple[bytes, str, str, dict]:
    """(bytes, mime, file name, report). ``fmt`` xlsx (or xlsm when the file has macros) or csv (one sheet)."""
    if fmt == "csv":
        return _csv(state, sheet, lang)
    from . import chartcache

    chartcache.refresh(state.book)
    ext = "xlsm" if state.kind == "xlsm" else "xlsx"
    for ws in state.wb.worksheets:  # pivot tables: kept, refreshed by Excel on opening
        for pv in getattr(ws, "_pivots", []):
            cache = getattr(pv, "cache", None)
            if cache is not None:
                cache.refreshOnLoad = True
    with tempfile.TemporaryDirectory(prefix="bird-wb-") as tmp:
        path = Path(tmp) / f"out.{ext}"
        state.wb.save(str(path))
        n = write_cached(path, state.book)
        after = inventory(path)
        data = path.read_bytes()
    before = state.inventory or {}
    lost = {k: v - after.get(k, 0) for k, v in before.items() if v > after.get(k, 0) and k != "macro_signature"}
    if before.get("macro_signature"):
        lost["macro_signature"] = before["macro_signature"]
    report = {"lost": lost, "predicted": predicted_losses(before), "cached": n,
              "macros": bool(before.get("macros")), "pivots": before.get("pivots", 0),
              "external_links": before.get("external_links", 0)}  # fmt: skip
    return data, MIME[ext], file_name(state.name, state.version, ext), report


def _csv(state, sheet: str | None, lang: str) -> tuple[bytes, str, str, dict]:
    book = state.book
    s = book.sheet(sheet) if sheet else book.sheets[0]
    buf = io.StringIO()
    sep = ";" if lang != "en" else ","
    w = csv.writer(buf, delimiter=sep, lineterminator="\r\n")
    for r in range(1, s.max_row + 1):
        row = []
        for c in range(1, s.max_col + 1):
            v = book.value(s.name, r, c)
            if isinstance(v, float) and not isinstance(v, bool) and "€" not in book.fmt(s.name, r, c) and \
                    not re.search(r"[dmy]", book.fmt(s.name, r, c).lower().replace("general", "")):  # fmt: skip
                text = repr(v) if not v.is_integer() else str(int(v))
                row.append(text.replace(".", ",") if lang != "en" else text)
            else:
                text = render(v, book.fmt(s.name, r, c), lang)
                if isinstance(v, str) and _CSV_INJECTION.match(text) and not _NUMBER.fullmatch(text):
                    text = "'" + text  # a text read as a formula by a spreadsheet opening the CSV (OWASP)
                row.append(text)
        w.writerow(row)
    data = ("﻿" + buf.getvalue()).encode("utf-8")
    return data, MIME["csv"], file_name(state.name, state.version, "csv", s.name if len(book.sheets) > 1 else None), {}


__all__ = ["MIME", "cache_bytes", "file_name", "save", "write_cached"]
