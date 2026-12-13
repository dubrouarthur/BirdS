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
from bisect import bisect_left
from copy import copy
from xml.parsers import expat
from xml.sax.saxutils import escape

from lxml import etree as ET

from . import officecode, officemap

P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
PRES = "ppt/presentation.xml"
MAX_PARTS, MAX_UNITS, MAX_CHARS = 6000, 20_000, 1_000_000
# Approximate advances in thousandths of an em measured with Liberation Sans.
# The web service can run without fonts. Never load a typeface supplied by a document.
_ADVANCES = tuple(
    {char: width for width, chars in groups for char in chars}
    for groups in (
        ((191, "'"), (222, "ijl’‘"), (278, " !,./:;I[\\]ft"), (333, "()-{}r"), (355, '"'),
         (500, "Jcksvxyz"), (611, "FTZ"), (667, "&ABEKPSVXY"), (722, "CDHNRUw"), (778, "GOQ"),
         (833, "Mm"), (889, "%"), (944, "Wœ"), (1000, "@—…Œ")),
        ((238, "'"), (278, " ,./I\\ijl’‘"), (333, "!()-:;[]ft"), (389, "*r{}"), (474, '"'),
         (500, "z"), (611, "?FLTZbdghnopqu"), (667, "EPSVXY"), (722, "&ABCDHKNRU"), (778, "GOQw"),
         (833, "M"), (889, "%m"), (944, "Wœ"), (1000, "@—…Œ")),
    )
)
_SIZE = re.compile(rb"""<[^\s/>]+(?:\s+[^\s=/>]+\s*=\s*(?:"[^"]*"|'[^']*'))*?\s+sz\s*=\s*['"](\d+)['"]""")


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


def _parts(archive):
    pres = _xml(archive.read(PRES))
    rels = _relations(archive, PRES)
    ordered = pres.findall(f"{P}sldIdLst/{P}sldId")
    if pres.tag != P + "presentation" or not 1 <= len(ordered) <= 500:
        raise ValueError("invalid presentation")
    seen = set()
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
        used = {c.get(R + "id") for c in root.iter(C + "chart")}
        charts = 0
        for rid, (kind, part) in _relations(archive, slide).items():
            if kind not in ("notesSlide", "chart") or part in seen or (kind == "chart" and rid not in used):
                continue
            seen.add(part)
            raw = archive.read(part)
            root = _xml(raw)
            if root.tag != (C + "chartSpace" if kind == "chart" else P + "notes"):
                raise ValueError("invalid chart or notes part")
            if kind == "chart":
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
    for element in root.iter(A + "p", C + "v"):
        parent = element.getparent()
        if element.tag == A + "p" and parent.tag in (P + "txBody", A + "txBody", C + "rich"):
            yield from _paragraph(element)
        elif element.tag == C + "v" and element.text and (
            parent.tag == C + "tx" or (parent.tag == C + "pt" and parent.getparent().tag == C + "strLit")
        ):
            yield [element]  # literal chart labels only, never formulas, string caches or numeric values


def _divide(nodes, value):
    """Keep the original runs and their fonts. Prefer word boundaries at the original relative positions."""
    if len(nodes) == 1:
        return [value]
    # A label and explanation can change length independently in translation.
    # Preserve an unambiguous separator on its own side of the style boundary.
    if len(nodes) == 2:
        left, right = (n.text for n in nodes)
        for marker in (" — ", " – ", " : ", ": "):
            if value.count(marker) == 1 and (left + right).count(marker) == 1:
                if left.endswith(marker):
                    cut = value.index(marker) + len(marker)
                    return [value[:cut], value[cut:]]
                if right.startswith(marker):
                    cut = value.index(marker)
                    return [value[:cut], value[cut:]]
    # Keep unchanged runs (notably styled figures or units) at either end on their own.
    left, right, start, end = 0, len(nodes), 0, len(value)
    while left + 1 < right and value.startswith(nodes[left].text, start, end):
        start += len(nodes[left].text)
        left += 1
    while left + 1 < right and value.endswith(nodes[right - 1].text, start, end):
        right -= 1
        end -= len(nodes[right].text)
    if start or end != len(value):
        return ([n.text for n in nodes[:left]] + _divide(nodes[left:right], value[start:end])
                + [n.text for n in nodes[right:]])
    total = sum(len(n.text) for n in nodes)
    before = [m.start() for m in re.finditer(r"\s+", value)]
    after = [m.end() for m in re.finditer(r"\s+", value)]
    cuts, passed = [0], 0
    for left, right in zip(nodes, nodes[1:], strict=False):
        passed += len(left.text)
        at = round(passed * len(value) / total)
        boundaries = after if left.text[-1].isspace() else before if right.text[0].isspace() else []
        if boundaries:
            i = bisect_left(boundaries, at)
            at = min(boundaries[max(0, i - 1):i + 1], key=lambda b: abs(b - at))
        cuts.append(max(cuts[-1], at))
    cuts.append(len(value))
    return [value[a:b] for a, b in zip(cuts, cuts[1:], strict=False)]


def _fit(nodes, values, *, slide, review):
    """Fit one whole fixed paragraph. An inline edit may split a word across several runs."""
    if nodes[0].tag != A + "t":
        return None
    first = nodes[0].getparent()
    paragraph = first.getparent()
    body = paragraph.getparent()
    # A link boundary, field or manual break can split a paragraph into several translation units.
    # Never treat only one of those units as if it had the entire box to itself.
    if (body.tag != P + "txBody" or paragraph.find(A + "r") is not first
            or body.find(A + "p") is not paragraph or len(body.findall(A + "p")) != 1
            or len(paragraph.findall(A + "r")) != len(nodes)
            or any(e.tag not in (A + "pPr", A + "r", A + "endParaRPr") for e in paragraph)):
        return None
    box = body.find(A + "bodyPr")
    extent = body.find(f"../{P}spPr/{A}xfrm/{A}ext")
    spacing = paragraph.find(f"{A}pPr/{A}lnSpc/{A}spcPts")
    if (extent is None or box is None or spacing is None
            or box.find(A + "noAutofit") is None or box.get("wrap") != "square"
            or box.get("vert", "horz") != "horz" or box.get("rot", "0") != "0"):
        return None
    props, fonts, sizes, tracking = [], [], [], []
    for node in nodes:
        style = node.getparent().find(A + "rPr")
        if style is None:
            return None
        latin = style.find(A + "latin")
        if latin is None or latin.get("typeface") not in ("Arial", "Liberation Sans"):
            return None
        props.append(style)
        fonts.append(_ADVANCES[style.get("b") in ("1", "true")])
        sizes.append(int(style.get("sz", 0)))  # hundredths of points
        try:
            tracking.append(int(style.get("spc", 0)))  # fixed hundredths between characters
        except ValueError:
            return None
    width = int(extent.get("cx", 0)) - int(box.get("lIns", 91440)) - int(box.get("rIns", 91440))
    height = int(extent.get("cy", 0)) - int(box.get("tIns", 45720)) - int(box.get("bIns", 45720))
    smallest, size = min(sizes), max(sizes)
    line = int(spacing.get("val", 0)) * 127  # to EMU
    if not (0 < smallest <= size <= 40000 and 0 < width <= 51_206_400 and 0 < line <= height):
        return None
    rows = height // line

    def measure(pieces):
        # Weight each character by its own point size, even across a mid-word
        # style change. A space may have a different size than either word.
        words = []
        word = gap = word_extra = gap_extra = previous = 0
        for text, advances, points, extra in zip(pieces, fonts, sizes, tracking, strict=True):
            for char in unicodedata.normalize("NFD", text):
                if unicodedata.combining(char):
                    continue
                if char.isspace():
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

    def fits(words, hundredths, *, reserve=False):
        remaining, used = rows, 0
        # Reserve 0.1% or half a point when resizing. LibreOffice still wrapped
        # a 147 pt label with 0.45 pt left after accounting for letter spacing.
        available = width - max(width // 1000, 6350) if reserve else width
        # Glyph advances scale with type size. Character spacing stays fixed,
        # and the spacing around a word break disappears when it wraps.
        max_width = available * 1000 * size // 127
        for gap, word, gap_extra, word_extra in words:
            gap = gap * hundredths + gap_extra * 1000 * size
            word = word * hundredths + word_extra * 1000 * size
            if word > max_width:
                return False
            if used and used + gap + word > max_width:
                remaining -= 1
                if not remaining:
                    return False
                used = 0
            used += word + (gap if used else 0)
        return True

    lengths = measure(values)
    if fits(lengths, size):
        return None  # The source may overflow even though the translation fits.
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
        elif smallest > 1200 and fits(measure(n.text for n in nodes), size):
            raise ValueError("translated text cannot fit the fixed PowerPoint box at a readable size")
        return None
    return {style: points * lo * 50 // size for style, points in zip(props, sizes, strict=True)}


def _patch(raw, root, edits):
    # lxml identified the exact nodes. Locate their UTF-8 byte ranges with a real
    # XML parser, so even prefixes, comments and attribute quoting survive unchanged.
    parser = expat.ParserCreate(namespace_separator="}")
    elements = iter(e for e in root.iter() if isinstance(e.tag, str))
    pieces, cursor, active = [], 0, None

    def start(name, attrs):
        nonlocal active, cursor
        element = next(elements, None)
        if element is None or element.tag != ("{" + name if "}" in name else name):
            raise ValueError("ambiguous XML address")
        if element in edits:
            if element.tag == A + "rPr":
                # Only the numeric value of this exact run's size attribute.
                attr = _SIZE.match(raw, parser.CurrentByteIndex)
                if not attr or int(attr[1]) != int(attrs["sz"]):
                    raise ValueError("cannot identify PowerPoint run size")
                pieces.extend((raw[cursor:attr.start(1)], str(edits.pop(element)).encode("ascii")))
                cursor = attr.end(1)
                return
            if len(element):
                raise ValueError("non-text run")
            active = element

    def content(*_):
        if active is not None and active in edits:
            pieces.append(raw[cursor:parser.CurrentByteIndex])
            pieces.append(escape(edits.pop(active), {"\r": "&#13;"}).encode("ascii", "xmlcharrefreplace"))

    def end(name):
        nonlocal cursor, active
        if active is not None:
            cursor = parser.CurrentByteIndex
            active = None

    parser.StartElementHandler, parser.EndElementHandler = start, end
    parser.CharacterDataHandler = parser.StartCdataSectionHandler = content
    parser.Parse(raw, True)
    if edits:
        raise ValueError("missing text node")
    return b"".join([*pieces, raw[cursor:]])


def _scan(archive, changes, review):
    parts, texts, size = {}, {}, 0
    for prefix, path, raw, root in _parts(archive):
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
                pieces = _divide(nodes, value)
                edits.update((n, v) for n, v in zip(nodes, pieces, strict=True) if n.text != v)
                if root.tag == P + "sld" and (fit := _fit(nodes, pieces, slide=int(prefix[1:]), review=review)):
                    edits.update(fit)
        if edits:
            parts[path] = _patch(raw, root, edits)
    return texts, parts


def _process(data, changes, review=None):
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
            texts, parts = _scan(archive, changes, review)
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


def map_text(data: bytes) -> dict[str, str]:
    """Ordered text units of the actual slides, their speaker notes and literal chart labels."""
    return _process(data, {})[0]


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
