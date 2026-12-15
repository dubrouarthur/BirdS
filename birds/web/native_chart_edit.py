"""Update an unambiguous category plot and its own embedded data, without rebuilding Office parts."""
from __future__ import annotations

import io
import posixpath
import re
import zipfile
from collections import Counter
from copy import copy
from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import unquote

from .native_chart import C, _index, _number

S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
SHEET = "xl/worksheets/sheet1.xml"
WORKBOOK = "xl/workbook.xml"
LINKS = "xl/_rels/workbook.xml.rels"


class ChartReadOnly(ValueError):
    """Missing, shared, ambiguous or unsupported source."""


class ChartValues(ValueError):
    """Values do not fit the original plot."""


def _check(condition):
    if not condition:
        raise ChartReadOnly


def _valid(value):
    return (type(value) in (int, float) and abs(value) <= 10**12
            and (value == 0 or abs(value) >= 1e-100)
            and len(Decimal(str(value)).normalize().as_tuple().digits) <= 15)


def validate_matrix(rows):
    if (not isinstance(rows, list) or not 1 <= len(rows) <= 8
            or any(not isinstance(row, list) or not 1 <= len(row) <= 64
                   or any(not _valid(n) for n in row) for row in rows)):
        raise ChartValues


def _one(root, path):
    node, = root.iterfind(path)
    return node


def _simple(fmt, unit=None):
    # A quoted suffix is a label, not a multiplier. Accept it only if the
    # chart exposes the same literal unit on every series.
    if unit and fmt.endswith(f'"{unit}"'):
        fmt = fmt[:-(len(unit) + 2)].rstrip(" ")
    # Locale markers used by Bird's own FR/EN KPI column labels do not rescale values.
    if fmt.startswith(("[$-40C]", "[$-409]")):
        fmt = fmt[7:]
    return fmt == "General" or bool(re.fullmatch(r"(?:#,##)?0(?:\.[0#]{1,15})?", fmt))


def _bounds(root, spec):
    ring = spec["kind"] in {"pie", "doughnut"}
    _check(ring or spec["kind"] in {"line", "bar", "column", "area"})
    _check(not spec.get("percent") and not spec.get("format"))
    unit = spec.get("unit")
    if unit is not None:
        _check(re.fullmatch(r"[^\W\d_]+|[A-Za-z]*[€$£](?: HT| TTC)?", unit) and len(unit) <= 16)
    for name in ("pivotSource", "pivotFmts", "extLst", "dateAx", "logBase", "dispUnits", "trendline", "errBars"):
        _check(root.find(".//" + C + name) is None)
    for node in root.iter(C + "numFmt", C + "formatCode"):
        _check(_simple(node.get("formatCode", node.text) or "", unit))
    _check(all(n.get("val") in ("0", "false") for n in root.iter(C + "showPercent")))
    bounds = {"chartMin": 0} if ring else {}
    for kind in ("min", "max"):
        for node in root.iter(C + kind):
            _check(not bounds and node.getparent().tag == C + "scaling"
                   and node.getparent().getparent().tag == C + "valAx" and _number(node.get("val", "")) == 0)
            bounds["chart" + kind.title()] = 0
    return bounds


def _worksheet(book, unit=None):
    from .native_slides import _xml

    # A single-sheet workbook. No tables, linked parts, calculations or indirect sources.
    _check(set(book.namelist()) <= {
        "[Content_Types].xml", "_rels/.rels", LINKS, WORKBOOK, SHEET, "docProps/core.xml", "docProps/app.xml",
        "xl/sharedStrings.xml", "xl/styles.xml", "xl/theme/theme1.xml",
    })
    links = _xml(book, LINKS)
    for group in (_xml(book, "_rels/.rels"), links):
        _check(all(n.get("TargetMode", "Internal") == "Internal" for n in group))
        _check(len({n.get("Id") for n in group if n.get("Id")}) == len(group))
    expected = {"worksheet": SHEET, "styles": "xl/styles.xml", "sharedStrings": "xl/sharedStrings.xml"}
    for kind, path in expected.items():
        # openpyxl stores string cells inline. It omits both the part and its relationship.
        if kind == "sharedStrings" and path not in book.NameToInfo:
            _check(not any(n.get("Type") == R[1:-1] + "/sharedStrings" for n in links))
            continue
        link, = [n for n in links if n.get("Type") == R[1:-1] + "/" + kind]
        _check(link.get("Target") in (path[3:], "/" + path))
    wb = _xml(book, WORKBOOK)
    _check(all(wb.find(".//" + S + tag) is None for tag in
               ("externalReferences", "definedName", "workbookProtection", "pivotCaches")))
    sheet = _one(wb, f"{S}sheets/{S}sheet")
    link, = [n for n in links if n.get("Type") == R[1:-1] + "/worksheet"]
    _check(link.get("Id") == sheet.get(R + "id"))
    name = sheet.get("name", "")
    _check(re.fullmatch(r"[\w -]{1,31}", name))
    styles = _xml(book, "xl/styles.xml")
    formats = {}
    for fmt in styles.iterfind(f"{S}numFmts/{S}numFmt"):
        key = fmt.get("numFmtId", "")
        _check(key.isdigit() and int(key) >= 164 and key not in formats)
        formats[key] = fmt.get("formatCode", "")
    numeric = [n.get("numFmtId") in {"0", "1", "2", "3", "4"} or _simple(formats.get(n.get("numFmtId"), ""), unit)
               for n in _one(styles, S + "cellXfs").iterfind(S + "xf")]
    shared = []
    if "xl/sharedStrings.xml" in book.NameToInfo:
        shared = [_one(item, S + "t").text for item in _xml(book, "xl/sharedStrings.xml").iterfind(S + "si")]
    xml = _xml(book, SHEET)
    _check(xml.tag == S + "worksheet")
    _check(all(xml.find(".//" + S + tag) is None for tag in (
        "f", "sheetProtection", "mergeCells", "conditionalFormatting", "dataValidations", "autoFilter", "extLst")))
    cells = {}
    seen = set()
    for row in _one(xml, S + "sheetData").iterfind(S + "row"):
        index = row.get("r", "")
        _check(re.fullmatch("[1-9][0-9]?", index) and index not in seen and row.get("hidden", "0") in ("0", "false"))
        seen.add(index)
        for cell in row.iterfind(S + "c"):
            key = cell.get("r", "")
            _check(re.fullmatch("[A-I]" + index, key) and key not in cells)
            if cell.get("t") == "inlineStr":
                inline = _one(cell, S + "is")
                text = _one(inline, S + "t")
                _check(len(cell) == len(inline) == 1 and not len(text) and text.text)
                cells[key] = text.text
                continue
            v = _one(cell, S + "v")
            _check(len(cell) == 1 and not len(v) and v.text)
            if cell.get("t") == "s":
                cells[key] = shared[_index(v.text)]
            else:
                style = _index(cell.get("s", "0"))
                _check(cell.get("t", "n") == "n" and numeric[style])
                cells[key] = v
    return xml, name, cells


def _cache(node, kind, sheet, address, count):
    ref = _one(node, C + kind + "Ref")
    formula = _one(ref, C + "f")
    cache = _one(ref, C + kind + "Cache")
    _check(len(node) == 1 and len(ref) == 2 and not len(formula))
    _check(formula.text in {f"{sheet}!{address}", f"'{sheet}'!{address}"})
    _check(_one(cache, C + "ptCount").get("val") == str(count))
    points = sorted(cache.iterfind(C + "pt"), key=lambda p: _index(p.get("idx")))
    _check(len(points) == count and all(pt.get("idx") == str(i) and len(pt) == 1 for i, pt in enumerate(points)))
    values = [_one(pt, C + "v") for pt in points]
    _check(all(not len(v) for v in values))
    return values


def _pairs(root, spec, sheet, cells, *, compare=False):
    # Restrict to A2:A<n> categories and B2:B<n>, C2:C<n>, ... data. Display
    # order is c:order, not the physical order of XML elements or worksheet columns.
    series = spec["series"]
    n = len(spec["labels"])
    _check(1 <= n <= 64 and len(cells) == n + (n + 1) * len(series))
    plot, = [node for node in _one(root, f"{C}chart/{C}plotArea") if str(node.tag).endswith("Chart")]
    nodes = sorted(plot.iterfind(C + "ser"), key=lambda node: _index(_one(node, C + "order").get("val")))
    _check(len(list(root.iter(C + "f"))) == 3 * len(nodes))
    _check(sorted(_index(_one(node, C + "idx").get("val")) for node in nodes) == list(range(len(nodes))))
    rows = []
    for i, (node, data) in enumerate(zip(nodes, series, strict=True)):
        _check(_one(node, C + "order").get("val") == str(i))
        col = chr(66 + _index(_one(node, C + "idx").get("val")))
        title, = _cache(_one(node, C + "tx"), "str", sheet, "$" + col + "$1", 1)
        _check(title.text and title.text.strip() and title.text == cells[col + "1"])
        labels = _cache(_one(node, C + "cat"), "str", sheet, "$A$2:$A$" + str(n + 1), n)
        _check(all(pt.text and pt.text.strip() and pt.text == cells[f"A{j}"] for j, pt in enumerate(labels, 2)))
        address = "$" + col + "$2:$" + col + "$" + str(n + 1)
        values = _cache(_one(node, C + "val"), "num", sheet, address, n)
        row = []
        for j, (pt, old) in enumerate(zip(values, data["values"], strict=True), 2):
            cell = cells[f"{col}{j}"]
            _check(not isinstance(cell, str) and _valid(old) and Decimal(pt.text) == Decimal(str(old)))
            value = _number(cell.text)
            _check(_valid(value) and Decimal(cell.text) == Decimal(str(value)))
            _check(compare or value == old)
            row.append((pt, cell))
        rows.append(row)
    return rows


def _fits(matrix, spec, bounds):
    return (len(matrix) == len(spec["series"]) and all(
        len(row) == len(spec["labels"]) and min(row) >= bounds.get("chartMin", -10**12)
        and max(row) <= bounds.get("chartMax", 10**12)
        and (spec["kind"] not in {"pie", "doughnut"} or max(row) > 0) for row in matrix))


def _owners(z):
    """Changing a shared chart or worksheet would silently modify other objects."""
    from .native_slides import _xml

    counts = Counter()
    paths = [key for key in z.NameToInfo if key.lower().endswith(".rels")]
    _check(len(paths) <= 2000 and sum(z.getinfo(key).file_size for key in paths) <= 2_000_000)
    for name in paths:
        base = posixpath.dirname(posixpath.dirname(name))
        links = _xml(z, name)
        _check(len({n.get("Id") for n in links if n.get("Id")}) == len(links))
        for link in links:
            if link.get("TargetMode", "Internal") == "Internal":
                path = unquote(link.get("Target", "")).split("#", 1)[0]
                counts[posixpath.normpath(posixpath.join(base, path)).lstrip("/").casefold()] += 1
    return counts


def _rewrite(book, sheet):
    from .native_slides import _bytes

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as new:
        new.comment = book.comment
        for item in book.infolist():
            new.writestr(copy(item), _bytes(sheet) if item.filename == SHEET else book.read(item))
    return out.getvalue()


@dataclass
class Source:
    """A plot with a unique, local worksheet and verified references for every point."""

    path: str
    book_path: str
    data: bytes
    root: object
    xml: object
    rows: list
    spec: dict
    bounds: dict

    def write(self, matrix, changes):
        from .native_slides import _bytes

        validate_matrix(matrix)
        if not _fits(matrix, self.spec, self.bounds):
            raise ChartValues
        cache = sheet = False
        for series, values, row in zip(self.spec["series"], matrix, self.rows, strict=True):
            for (pt, cell), value in zip(row, values, strict=True):
                if _number(pt.text) != value:
                    pt.text = str(value)
                    cache = True
                if _number(cell.text) != value:
                    cell.text = str(value)
                    sheet = True
            series["values"] = values
        if cache:
            changes[self.path] = _bytes(self.root)
        if sheet:
            with zipfile.ZipFile(io.BytesIO(self.data)) as book:
                changes[self.book_path] = _rewrite(book, self.xml)


class ChartEdits:
    """Budget all extra reads per presentation. Unsupported previews remain read-only."""

    def __init__(self, z, changes, pending):
        self.z, self.changes, self.pending = z, changes, pending
        self.owners = None
        self.remaining = [1000, 8_000_000]

    def source(self, name, shape, link, spec=None, *, compare=False):
        from lxml.etree import XMLSyntaxError

        from .native_chart import chart_spec
        from .native_slides import TYPES, _chart_parts, _xml

        try:
            if self.owners is None:
                self.owners = Counter()  # do not retry an invalid relationship graph
                self.owners = _owners(self.z)
                self.types = _xml(self.z, TYPES)
            _check(bool(self.owners))
            slide = shape.getroottree().getroot()
            _check(sum(node.get(R + "id") == link.get("Id") for node in slide.iter(C + "chart")) == 1)
            path, root, _, book_path, data = _chart_parts(self.z, name, link, self.types, self.remaining)
            _check(self.owners[path.casefold()] == self.owners[book_path.casefold()] == 1)
            spec = spec or chart_spec(root, {})
            _check(spec is not None)
            bounds = _bounds(root, spec)
            with zipfile.ZipFile(io.BytesIO(data)) as book:
                xml, sheet, cells = _worksheet(book, spec.get("unit"))
                rows = _pairs(root, spec, sheet, cells, compare=compare)
                # Reconciliation must still see invalid script edits. Source.write checks the final bounds.
                _check(compare or _fits([s["values"] for s in spec["series"]], spec, bounds))
            return Source(path, book_path, data, root, xml, rows, spec, bounds)
        except (ValueError, KeyError, TypeError, IndexError, ArithmeticError, XMLSyntaxError, zipfile.BadZipFile):
            # Leave any requested edit pending so the entire save fails, not just this chart.
            return None

    def offer(self, name, shape, link, block):
        source = self.source(name, shape, link, block["chart"])
        if source is not None:
            if block["id"] in self.pending:
                source.write(self.pending.pop(block["id"]), self.changes)
            block.update(chartEditable=True, **source.bounds)
