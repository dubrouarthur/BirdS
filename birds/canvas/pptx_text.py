"""Translate native PowerPoint text without rebuilding a presentation.

Addresses follow presentation order and remain stable across text changes. A unit is
a paragraph or part of one, bounded by manual breaks, fields and hyperlink changes.
Keep templates, slide numbers, chart formulas, workbook caches and image text out of
the map. Only edited text and, if it overflows a fixed box, its point size can change.
"""

from __future__ import annotations

import io
import posixpath
import re
import unicodedata
import zipfile
from copy import copy
from xml.parsers import expat

from lxml import etree as ET

from . import office_text, officecode, officemap

P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
DGM = "{http://schemas.openxmlformats.org/drawingml/2006/diagram}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
PRES = "ppt/presentation.xml"
MAX_PARTS, MAX_UNITS, MAX_CHARS = 6000, 20_000, 1_000_000
# Approximate advances in thousandths of an em measured with Liberation Sans.
# The web service can run without fonts. Never load a typeface supplied by a document.
_ADVANCES = tuple(
    {char: width for width, chars in (*groups, (200, "\u202f"), (278, "\xa0"), (400, "°")) for char in chars}
    for groups in (
        ((191, "'"), (222, "ijl’‘"), (278, " !,./:;I[\\]ft"), (333, "()-{}r"), (355, '"'),
         (500, "Jcksvxyz"), (611, "FTZ"), (667, "&ABEKPSVXY"), (722, "CDHNRUw"), (778, "GOQ"),
         (833, "Mm"), (889, "%"), (944, "Wœ"), (1000, "@—…Œ")),
        ((238, "'"), (278, " ,./I\\ijl’‘"), (333, "!()-:;[]ft"), (389, "*r{}"), (474, '"'),
         (500, "z"), (611, "?FLTZbdghnopqu"), (667, "EPSVXY"), (722, "&ABCDHKNRU"), (778, "GOQw"),
         (833, "M"), (889, "%m"), (944, "Wœ"), (1000, "@—…Œ")),
    )
)


def _xml(raw):
    root = ET.fromstring(raw, ET.XMLParser(resolve_entities=False, load_dtd=False, no_network=True))
    info = root.getroottree().docinfo
    if info.doctype or info.encoding.lower() not in ("utf-8", "utf8", "us-ascii"):
        raise ValueError("unsupported PowerPoint XML")
    return root


def _relations(archive, part):
    directory, name = posixpath.split(part)
    path = f"{directory}/_rels/{name}.rels"
    if path not in archive.NameToInfo:
        return {}
    found = {}
    for rel in _xml(archive.read(path)).iter(REL + "Relationship"):
        if rel.get("TargetMode", "Internal") != "Internal":
            continue
        kind = rel.get("Type", "").removeprefix(R[1:-1] + "/")
        folder = {"slide": "slides", "notesSlide": "notesSlides", "chart": "charts"}.get(kind)
        if not folder:
            continue
        target = posixpath.normpath(posixpath.join(directory, rel.get("Target", ""))).lstrip("/")
        rid = rel.get("Id")
        if not rid or rid in found or not re.fullmatch(rf"ppt/{folder}/[^/]+\.xml", target):
            raise ValueError("invalid presentation relationship")
        found[rid] = (kind, target)
    return found


def _displayed(root, *tags):
    """Keep concealed shapes and covered cells out of the model's translation request.

    cNvPr belongs to the shape's non-visual properties. Its visibility applies to the
    enclosing shape and its descendants, including chart references inside groups.
    """
    flags = {"1", "true", "on"}
    hidden = {nv.getparent().getparent() for nv in root.iter(P + "cNvPr") if nv.get("hidden") in flags}
    hidden.update(cell for cell in root.iter(A + "tc")
                  if cell.get("vMerge") in flags or cell.get("hMerge") in flags)
    for node in root.iter(*tags):
        if not hidden or hidden.isdisjoint(node.iterancestors()):
            yield node


def _parts(archive, preserved=None):
    pres = _xml(archive.read(PRES))
    rels = _relations(archive, PRES)
    ordered = pres.findall(f"{P}sldIdLst/{P}sldId")
    if pres.tag != P + "presentation" or not 1 <= len(ordered) <= 500:
        raise ValueError("invalid presentation")
    seen = set()
    linked_charts = set()
    for number, item in enumerate(ordered, 1):
        prefix = f"s{number}"
        kind, slide = rels[item.get(R + "id")]
        if kind != "slide" or slide in seen:
            raise ValueError("invalid slide")
        seen.add(slide)
        raw = archive.read(slide)
        root = _xml(raw)
        if root.tag != P + "sld":
            raise ValueError("invalid slide part")
        yield prefix, slide, raw, root
        used = set()
        for ref in _displayed(root, C + "chart", A + "blip", DGM + "relIds"):
            if ref.tag == C + "chart":
                used.add(ref.get(R + "id"))
            elif preserved is not None:
                key = "image" if ref.tag == A + "blip" else "smartart"
                preserved.setdefault(key, set()).add(number)
        charts = 0
        for rid, (kind, part) in _relations(archive, slide).items():
            if kind not in ("notesSlide", "chart") or (kind == "chart" and rid not in used):
                continue
            if part in seen:
                # Translate a shared chart once, but flag every slide that displays it.
                if preserved is not None and part in linked_charts:
                    preserved.setdefault("chart", set()).add(number)
                continue
            seen.add(part)
            raw = archive.read(part)
            root = _xml(raw)
            if root.tag != (C + "chartSpace" if kind == "chart" else P + "notes"):
                raise ValueError("invalid chart or notes part")
            if kind == "chart":
                if preserved is not None and next(root.iter(C + "strRef", C + "multiLvlStrRef"), None) is not None:
                    linked_charts.add(part)
                    preserved.setdefault("chart", set()).add(number)
                charts += 1
                yield f"{prefix}.chart{charts}", part, raw, root
            else:
                yield f"{prefix}.notes", part, raw, root


def _paragraph(p):
    runs, link = [], None
    for run in p:
        if run.tag != A + "r":
            if runs:
                yield runs
                runs = []
            continue
        t = run.find(A + "t")
        if t is None or not t.text:
            continue
        links = tuple((el.tag, tuple(sorted(el.attrib.items()))) for el in run.findall(f"{A}rPr/*")
                      if el.tag in (A + "hlinkClick", A + "hlinkMouseOver"))
        if runs and link != links:
            yield runs
            runs = []
        link = links
        runs.append(t)
    if runs:
        yield runs


def _units(root):
    for element in _displayed(root, A + "p", C + "v"):
        parent = element.getparent()
        if element.tag == A + "p" and parent.tag in (P + "txBody", A + "txBody", C + "rich"):
            yield from _paragraph(element)
        elif element.tag == C + "v" and element.text and (
            parent.tag == C + "tx" or (parent.tag == C + "pt" and parent.getparent().tag == C + "strLit")
        ):
            yield [element]  # literal chart labels only, never formulas, string caches or numeric values


def _metrics(style):
    latin = style.find(A + "latin") if style is not None else None
    if latin is None or latin.get("typeface") not in ("Arial", "Liberation Sans"):
        return None
    try:
        size = int(style.get("sz", 0))  # hundredths of points
        tracking = int(style.get("spc", 0))  # fixed hundredths between characters
    except ValueError:
        return None
    if not 0 < size <= 40000:
        return None
    return _ADVANCES[style.get("b") in ("1", "true")], size, tracking


def _cell_area(body, paragraph):
    """Usable EMUs of a native table cell, including all columns and rows it spans."""
    cell = body.getparent()
    if cell.tag != A + "tc" or cell.getparent().tag != A + "tr":
        return None
    row = cell.getparent()
    table = row.getparent()
    grid = table.find(A + "tblGrid")
    props = cell.find(A + "tcPr")
    margins = props.attrib if props is not None else {}
    if table.tag != A + "tbl" or grid is None or margins.get("vert", "horz") != "horz":
        return None
    # An indented, bulleted or specially spaced paragraph needs a full layout engine.
    style = paragraph.find(A + "pPr")
    if style is not None and (
        any(style.get(attr, "0") != "0" for attr in ("marL", "marR", "indent", "lvl"))
        or any(e.tag in (A + "buChar", A + "buAutoNum", A + "buBlip") for e in style)
        or any(value.get("val") not in ("0", "0%")
               for e in style if e.tag in (A + "spcBef", A + "spcAft") for value in e)
    ):
        return None
    try:
        col = row.index(cell)
        cols, rows = int(cell.get("gridSpan", 1)), int(cell.get("rowSpan", 1))
        if not (0 < cols <= len(grid) - col and rows > 0):
            return None
        width = sum(int(e.get("w", 0)) for e in grid[col:col + cols])
        height = int(row.get("h", 0))
        if rows > 1:
            start = table.index(row)
            if rows > len(table) - start:
                return None
            height += sum(int(e.get("h", 0)) for e in table[start + 1:start + rows])
        width -= int(margins.get("marL", 91440)) + int(margins.get("marR", 91440))
        height -= int(margins.get("marT", 45720)) + int(margins.get("marB", 45720))
    except ValueError:
        return None
    return width, height


def _fit(paragraph, edits, *, slide, review):
    """Measure all runs together after translation, including unchanged link labels."""
    body = paragraph.getparent()
    cell = body.tag == A + "txBody"
    if (body.tag not in (P + "txBody", A + "txBody")
            or body.find(A + "p") is not paragraph or len(body.findall(A + "p")) != 1
            or any(e.tag not in (A + "pPr", A + "r", A + "br", A + "fld", A + "endParaRPr") for e in paragraph)):
        return None
    box = body.find(A + "bodyPr")
    linespace = paragraph.find(f"{A}pPr/{A}lnSpc")
    spacing = linespace.find(A + "spcPts") if linespace is not None else None
    if box is None or box.get("vert", "horz") != "horz" or box.get("rot", "0") != "0":
        return None
    if cell:
        area = _cell_area(body, paragraph)
        if (not area or box.get("wrap", "square") != "square" or box.find(A + "normAutofit") is not None
                or box.find(A + "spAutoFit") is not None):
            return None
        if linespace is not None and spacing is None:
            relative = linespace.find(A + "spcPct")
            if relative is None or relative.get("val") not in ("100000", "100%"):
                return None
        width, height = area
    try:
        if not cell:
            extent = body.find(f"../{P}spPr/{A}xfrm/{A}ext")
            if (extent is None or spacing is None or box.find(A + "noAutofit") is None
                    or box.get("wrap") != "square"):
                return None
            width = int(extent.get("cx", 0)) - int(box.get("lIns", 91440)) - int(box.get("rIns", 91440))
            height = int(extent.get("cy", 0)) - int(box.get("tIns", 45720)) - int(box.get("bIns", 45720))
        line = int(spacing.get("val", 0)) * 127 if spacing is not None else None  # to EMU
    except ValueError:
        return None
    if not (0 < width <= 51_206_400 and height > 0 and (line is None or 0 < line <= height)):
        return None
    lines, sizes = [[]], {}
    has_field = paragraph.find(A + "fld") is not None
    for run in paragraph:
        if run.tag == A + "br":
            if line and len(lines) >= height // line:
                if review is not None:
                    review.add(slide)
                return None
            lines.append([])
            continue
        # The native editor retains empty runs to hold the style for future typing.
        node = run.find(A + "t")
        style = run.find(A + "rPr")
        metrics = _metrics(style) if node is not None and node.text else None
        if run.tag == A + "fld" and metrics is None:
            # A field with an inherited font or no cached text has unknown width.
            # A zero-width word boundary gives a lower bound for the surrounding text.
            lines[-1].append(None)
            continue
        if node is None or not node.text:
            continue
        if metrics is None:
            return None
        # A figure can move to the start of the translated title, leaving
        # its lead-in run empty. Keep that run for measuring the source,
        # but its font must neither shrink nor constrain the visible text.
        if edits.get(node, node.text):
            sizes[style] = metrics[1]
        lines[-1].append((node, *metrics))
    if not sizes:
        return None
    smallest, size = min(sizes.values()), max(sizes.values())

    def measure(runs, changes):
        # Weight each character by its own point size, even across a mid-word
        # style change. A space may have a different size than either word.
        words = []
        word = gap = word_extra = gap_extra = previous = 0
        for run in runs:
            if run is None:
                if word:
                    words.append((gap, word, gap_extra, word_extra))
                word = gap = word_extra = gap_extra = previous = 0
                continue
            node, advances, points, extra = run
            text = changes.get(node, node.text)
            for char in unicodedata.normalize("NFD", text):
                if unicodedata.combining(char):
                    continue
                # Neither French thousands separator permits breaking a single amount.
                if char.isspace() and char not in ("\xa0", "\u202f"):
                    if word:
                        words.append((gap, word, gap_extra, word_extra))
                        word = gap = word_extra = gap_extra = 0
                    gap += advances[" "] * points
                    gap_extra += previous
                else:
                    if word:
                        word_extra += previous
                    else:
                        gap_extra += previous
                    word += advances.get(char, 556) * points
                previous = extra
        if word:
            words.append((gap, word, gap_extra, word_extra))
        return words

    def fits(lengths, hundredths, *, reserve=False):
        # Each manual break starts a new row, even when the row is blank.
        # Only the remaining rows can be used for automatic word wrapping.
        # Native tables normally omit lnSpc. Single spacing for these two
        # typefaces is about 1.15 em. Fixed spacing never scales with the font.
        rows = height // line if line else max(1, height * 100 // (115 * 127 * hundredths))
        spare = rows - len(lengths)
        if spare < 0:
            return False
        # Reserve 0.1% or half a point when resizing. LibreOffice still wrapped
        # a 147 pt label with 0.45 pt left after accounting for letter spacing.
        available = width - max(width // 1000, 6350) if reserve else width
        # Glyph advances scale with type size. Character spacing stays fixed,
        # and the spacing around a word break disappears when it wraps.
        max_width = available * 1000 * size // 127
        for words in lengths:
            used = 0
            for gap, word, gap_extra, word_extra in words:
                gap = gap * hundredths + gap_extra * 1000 * size
                word = word * hundredths + word_extra * 1000 * size
                if word > max_width:
                    return False
                if used and used + gap + word > max_width:
                    if not spare:
                        return False
                    spare -= 1
                    used = 0
                used += word + (gap if used else 0)
        return True

    lengths = [measure(runs, edits) for runs in lines]
    if fits(lengths, size):
        return None  # The source may overflow even though the translation fits.
    # The cached text of an automatic field can change on open. Its current
    # width can flag a collision, but never change its formatting to fix one.
    # Some tables already grow beyond their declared row heights on opening.
    # Only reduce a cell whose original text fitted the saved row geometry.
    if has_field or (cell and not fits([measure(runs, {}) for runs in lines], size)):
        if review is not None:
            review.add(slide)
        return None
    # Search half-point steps on the largest run, preserving the line grid and
    # the size ratios. Even the smallest run must stay at or above 12 pt.
    lo, hi = max((24 * size + smallest - 1) // smallest, (size * 2 + 299) // 300), (size - 1) // 50
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if fits(lengths, mid * 50, reserve=True):
            lo = mid
        else:
            hi = mid - 1
    if lo * 50 >= size or not fits(lengths, lo * 50):
        # A caller that can show a warning can still deliver the complete text,
        # with the original styles, even if this particular box needs attention.
        if review is not None:
            review.add(slide)
        elif len(lines) == 1 and smallest > 1200 and fits([measure(lines[0], {})], size):
            raise ValueError("translated text cannot fit the fixed PowerPoint box at a readable size")
        return None
    return {style: points * lo * 50 // size for style, points in sizes.items()}


def _scan(archive, changes, review, preserved=None):
    parts, texts, size = {}, {}, 0
    for prefix, path, raw, root in _parts(archive, preserved):
        edits = {}
        for index, nodes in enumerate(_units(root), 1):
            text = "".join(node.text for node in nodes)
            if not text.strip():
                continue
            key = f"{prefix}.p{index}"
            size += len(text)
            if key in texts or len(texts) >= MAX_UNITS or size > MAX_CHARS:
                raise ValueError("ambiguous or oversized text map")
            texts[key] = text
            value = changes.get(key, text)
            if value != text:
                pieces = office_text.divide_translation(nodes, text, value)
                edits.update((n, v) for n, v in zip(nodes, pieces, strict=True) if n.text != v)
        if edits and root.tag == P + "sld":
            # Links split translation units, not layout. Measure each changed paragraph just once.
            paragraphs = dict.fromkeys(n.getparent().getparent() for n in edits if n.tag == A + "t")
            for paragraph in paragraphs:
                if fit := _fit(paragraph, edits, slide=int(prefix[1:]), review=review):
                    edits.update(fit)
        if edits:
            parts[path] = office_text.patch(raw, root, edits)
    return texts, parts


def _process(data, changes, review=None, preserved=None):
    if not isinstance(data, bytes) or len(data) > officecode.MAX_FILE:
        raise ValueError("invalid PowerPoint size")
    officemap.check_zip(data)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = archive.namelist()
            if (len(names) > MAX_PARTS or len({n.lower() for n in names}) != len(names)
                    or any("vbaproject" in n.lower() or n.startswith("/") or ".." in n.split("/") or "\\" in n
                           for n in names)):
                raise ValueError("unsupported PowerPoint package")
            types = _xml(archive.read("[Content_Types].xml"))
            if (not any(el.get("PartName") == "/" + PRES and
                        el.get("ContentType", "").endswith("presentationml.presentation.main+xml") for el in types)
                    or any("macroenabled" in el.get("ContentType", "").lower() for el in types)):
                raise ValueError("unsupported PowerPoint package")
            texts, parts = _scan(archive, changes, review, preserved)
            if changes.keys() - texts.keys():
                raise ValueError("unknown PowerPoint text address")
            if not parts:
                return texts, data
            output = io.BytesIO()
            with zipfile.ZipFile(output, "w") as dst:
                dst.comment = archive.comment
                for item in archive.infolist():
                    dst.writestr(copy(item), parts[item.filename] if item.filename in parts else archive.read(item))
            return texts, output.getvalue()
    except (KeyError, OSError, RuntimeError, zipfile.BadZipFile, ET.XMLSyntaxError, expat.ExpatError) as exc:
        raise ValueError("invalid PowerPoint package") from exc


def map_text(data: bytes, *, preserved: dict[str, set[int]] | None = None) -> dict[str, str]:
    """Ordered text units of slides, speaker notes and literal chart labels.

    Optionally report slides with pictures, SmartArt or data-linked chart labels
    without opening images, workbooks or external resources.
    """
    found = {} if preserved is not None else None
    texts = _process(data, {}, preserved=found)[0]
    if preserved is not None:
        preserved.update(found)
    return texts


def replace_text(data: bytes, changes: dict[str, str], *, review_slides: set[int] | None = None) -> bytes:
    """Apply a subset atomically. Reject unknown addresses, invalid XML and changes that fail to reopen.

    Pass a set to accept a complete copy with unresolved text overflow and
    receive the one-based slide numbers to check after verification.
    """
    if (not isinstance(changes, dict) or len(changes) > MAX_UNITS
            or any(not isinstance(k, str) or not isinstance(v, str) or not v.strip()
                   or len(v) > 40_000 or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", v)
                   for k, v in changes.items()) or sum(map(len, changes.values())) > MAX_CHARS):
        raise ValueError("invalid PowerPoint text changes")
    review = set() if review_slides is not None else None
    original, out = _process(data, changes, review)
    if out is not data and (map_text(out) != original | changes or officecode.validate(out, "pptx")):
        raise ValueError("PowerPoint verification failed")
    if review:
        review_slides.update(review)
    return out
