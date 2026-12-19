"""Read-only, offline checks on the final Office file. No model, rendering or script execution."""

from __future__ import annotations

import argparse
import json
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


def _check(data: bytes, ext: str, sheets: list[str], charts: int) -> tuple[str, str] | None:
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
    return office_evidence.content_issue(data, ext, manifest, meta, unplanned_deck=descriptor not in names)


def main(argv: list[str] | None = None) -> int:
    parser = _Parser(prog="bird-check", description=__doc__, allow_abbrev=False)
    parser.add_argument("file", type=Path, help="Local XLSX, DOCX or PPTX file, up to 20 MiB")
    parser.add_argument("--sheet", action="append", default=[], help="Required worksheet name (repeatable, XLSX only)")
    parser.add_argument("--charts", type=int, help="Minimum native charts with a series (XLSX only)")
    args = parser.parse_args(argv)
    ext = args.file.suffix[1:].lower()
    if (ext not in _MAIN or (ext != "xlsx" and (args.sheet or args.charts is not None))
            or len(args.sheet) > 128 or any(not s.strip() or len(s) > 31 for s in args.sheet)
            or not 0 <= (args.charts or 0) <= 1000):
        parser.error("invalid request")
    try:
        # Library warnings can include cell contents. Never print parser exceptions.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            issue = _check(_read(args.file), ext, args.sheet, args.charts or 0)
    except ImportError:
        issue = "dependency", "Install Bird's Office dependencies."
    except Exception:
        issue = "unreadable", "Cannot read this local file within the Office limits."
    code, message = issue or ("ok", "Office structure and content checks passed.")
    print(json.dumps({"ok": issue is None, "format": ext, "code": code, "message": message}))
    return int(issue is not None)


if __name__ == "__main__":
    raise SystemExit(main())
