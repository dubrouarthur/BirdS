"""Read-only, offline checks on the final Office file. No model, rendering or script execution."""

from __future__ import annotations

import argparse
import json
import math
import os
import stat
import warnings
import zipfile
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree

from birds.canvas.officecode import MAX_FILE
from birds.canvas.officemap import check_zip
from birds.harness import deckcode, doccode, office_evidence

_MAIN = {"xlsx": "xl/workbook.xml", "docx": "word/document.xml", "pptx": "ppt/presentation.xml"}


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse's default diagnostics can echo private paths and worksheet names.
        self.exit(2, "Invalid arguments. See bird-check --help.\n")


def _read(path: Path) -> bytes:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE:
        raise ValueError
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError
        data = stream.read(MAX_FILE + 1)
    if not data or len(data) > MAX_FILE:
        raise ValueError
    return data


def _merged_cells(xml: bytes) -> int:
    # openpyxl allocates every merged cell even when the XML stores a single short range.
    from openpyxl.utils import range_boundaries

    cells = 0
    for _, node in ElementTree.iterparse(BytesIO(xml)):
        if node.tag.rsplit("}", 1)[-1] == "mergeCell":
            left, top, right, bottom = range_boundaries(node.attrib["ref"])
            if right < left or bottom < top:
                raise ValueError
            cells += (right - left + 1) * (bottom - top + 1)
        node.clear()
    return cells


def _chart_populated(chart) -> bool:
    # Inspect literal/cached values only, never follow formulas or allocate by ptCount.
    ns = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"

    def points(container):
        indexes = set()
        for source in (f"{ns}numLit", f"{ns}numRef/{ns}numCache"):
            for point in container.iterfind(f"{source}/{ns}pt"):
                value = point.findtext(ns + "v") or ""
                idx = point.get("idx", "")
                try:
                    if idx.isdecimal() and math.isfinite(float(value)):
                        indexes.add(idx)
                except ValueError:
                    continue
        return indexes

    series = chart.element.findall(f"{ns}chart/{ns}plotArea/*/{ns}ser")
    for item in series:
        values = item.find(ns + "val")
        if values is not None:
            if not points(values):
                return False
            continue
        x, y = item.find(ns + "xVal"), item.find(ns + "yVal")
        if x is None or y is None or not points(x).intersection(points(y)):
            return False
    return bool(series)


def _deck_issue(data: bytes, slides: int | None, charts: int):
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    pages = Presentation(BytesIO(data)).slides
    if slides is not None and len(pages) != slides:
        return "incomplete", "The slide count differs from the requested count."
    if charts:
        found = set()
        for page in pages:
            stack = list(page.shapes)
            while stack:
                shape = stack.pop()
                if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                    stack.extend(shape.shapes)
                elif shape.has_chart and _chart_populated(shape.chart):
                    found.add(shape.chart.part.partname)
                    if len(found) >= charts:
                        return None
        return "incomplete", "Too few native charts with populated numeric series."
    return None


def _table_count(data: bytes) -> int:
    from docx import Document
    from docx.oxml.ns import qn

    table, text = qn("w:tbl"), qn("w:t")
    total = 0
    for node in Document(BytesIO(data)).element.body.iter(table):
        # A nested table contributes its own text once, never to its container.
        stack = list(node.iterfind(qn("w:tr") + "/" + qn("w:tc")))
        while stack:
            child = stack.pop()
            if child.tag == qn("w:r"):
                hidden = child.find(qn("w:rPr") + "/" + qn("w:vanish"))
                if hidden is not None and hidden.get(qn("w:val"), "1").lower() in {"1", "on", "true"}:
                    continue
            if child.tag == text and (child.text or "").replace("\u200b", "").replace("\ufeff", "").strip():
                total += 1
                break
            if child.tag != table:
                stack.extend(child)
    return total


def _check(data: bytes, ext: str, sheets: list[str], charts: int,
           slides: int | None = None, tables: int = 0) -> tuple[str, str] | None:
    check_zip(data)
    descriptor = "customXml/birdDeck.xml" if ext == "pptx" else doccode.PART
    policy = "refused", "The package contains a disallowed part or relationship."
    with zipfile.ZipFile(BytesIO(data)) as archive:
        names = archive.namelist()
        if len(names) > 4096 or len(set(names)) != len(names) or _MAIN[ext] not in names:
            raise ValueError
        if b"macroenabled" in archive.read("[Content_Types].xml").replace(b"\0", b"").lower():
            return policy
        merged = 0
        for part in archive.infolist():
            name = part.filename.lower()
            if "vbaproject" in name or name.startswith("xl/macrosheets/") or part.flag_bits & 1:
                return policy
            body = archive.read(part)  # CRC, even for parts the reader may skip
            if name.endswith((".xml", ".rels")) and b"<!DOCTYPE" in body.replace(b"\0", b""):
                return policy
            if ext == "xlsx" and name.startswith("xl/worksheets/") and name.endswith(".xml"):
                merged += _merged_cells(body)
                if merged > 500_000:
                    raise ValueError

    problems = deckcode.package_problems(data) if ext == "pptx" else doccode.package_problems(data, ext)
    if problems:
        return policy  # The detailed errors can contain private URLs or paths.
    manifest = {}
    if descriptor in names:
        embedded = (deckcode if ext == "pptx" else doccode).embedded(data)
        if not embedded:
            raise ValueError
        manifest = embedded[1]  # The script at index 0 is never run.
    if ext == "xlsx":
        manifest["sheets"] = manifest.get("sheets", []) + [{"name": name} for name in sheets]
        manifest["charts"] = max(manifest.get("charts", 0), charts)
    meta = {"slides": len(manifest.get("slides", []))} if ext == "pptx" else {}
    issue = office_evidence.content_issue(data, ext, manifest, meta, unplanned_deck=descriptor not in names)
    if issue is None:
        if ext == "pptx" and (slides is not None or charts):
            return _deck_issue(data, slides, charts)
        if ext == "docx" and tables and _table_count(data) < tables:
            return "incomplete", "Too few native body tables containing text."
    return issue


def main(argv: list[str] | None = None) -> int:
    parser = _Parser(prog="bird-check", description=__doc__, allow_abbrev=False)
    parser.add_argument("file", type=Path, help="Local XLSX, DOCX or PPTX file, up to 20 MiB")
    parser.add_argument("--sheet", action="append", default=[], help="Required worksheet name (repeatable, XLSX only)")
    parser.add_argument("--charts", type=int, help="Minimum native charts (XLSX series or PPTX series with numeric data)")
    parser.add_argument("--slides", type=int, help="Exact number of slides (PPTX only)")
    parser.add_argument("--tables", type=int, help="Minimum native body tables containing text (DOCX only)")
    args = parser.parse_args(argv)
    ext = args.file.suffix[1:].lower()
    if (ext not in _MAIN or (ext != "xlsx" and args.sheet)
            or (args.charts is not None and ext not in {"xlsx", "pptx"})
            or (args.slides is not None and (ext != "pptx" or not 1 <= args.slides <= 1000))
            or (args.tables is not None and (ext != "docx" or not 0 <= args.tables <= 1000))
            or len(args.sheet) > 128 or any(not s.strip() or len(s) > 31 for s in args.sheet)
            or not 0 <= (args.charts or 0) <= 1000):
        parser.error("invalid request")
    try:
        # Library warnings can include cell contents. Never print parser exceptions.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            issue = _check(_read(args.file), ext, args.sheet, args.charts or 0, args.slides, args.tables or 0)
    except ImportError:
        issue = "dependency", "Install Bird's Office dependencies."
    except Exception:
        issue = "unreadable", "Cannot read this local file within the Office limits."
    code, message = issue or ("ok", "Office structure and content checks passed.")
    print(json.dumps({"ok": issue is None, "format": ext, "code": code, "message": message}))
    return int(issue is not None)


if __name__ == "__main__":
    raise SystemExit(main())
