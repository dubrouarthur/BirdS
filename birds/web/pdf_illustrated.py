"""Rebuild illustrated PDF spreads from checked artwork and positioned text.

The input is never patched or imported. PDFium's glyph coordinates are already
in page space, including for text within nested graphic groups.
"""
from __future__ import annotations

import ctypes
import io
import math
import re
from collections import Counter
from contextlib import closing
from dataclasses import dataclass, replace

from PIL import Image
from pypdf import PdfReader

from birds.attachment_limits import MAX_ATTACHMENT_BYTES
from birds.canvas import pdf_text

from . import pdf_copy, pdf_layout, pdf_segments
from .pdf_layout import Block, Page

_MAX_PIXELS = 48_000_000  # rendered background of the whole document, held in memory


@dataclass(frozen=True)
class _Letter:
    char: str
    box: tuple[float, float, float, float]
    baseline: float
    size: float
    vertical: bool
    ptr: int
    space: bool
    slanted: bool


def _letter(api, layer, i, height, c, space):
    from . import pdf_artwork

    obj = api.FPDFText_GetTextObject(layer, i)
    matrix = api.FS_MATRIX()
    x, y = ctypes.c_double(), ctypes.c_double()
    if (not obj or not api.FPDFText_GetMatrix(layer, i, matrix)
            or not api.FPDFText_GetCharOrigin(layer, i, x, y)):
        raise ValueError("unpositioned PDF glyph")
    # The artwork pass left every other angle or size in the picture: reaching one here is a defect.
    place = pdf_artwork.placed(api, layer, i)
    if place is None or not c.isprintable() or c in "\ufffd\ufffe":
        raise ValueError("unreadable illustrated text")
    vertical, size = place
    x0, y0, x1, y1 = layer.get_charbox(i)
    box = x0, height - y1, x1, height - y0
    return _Letter(c, box, x.value if vertical else height - y.value, size, vertical,
                   ctypes.cast(obj, ctypes.c_void_p).value, space, not vertical and matrix.c > .05 * matrix.d), obj


def _row(api, line, objects):
    ptr = Counter(ch.ptr for ch in line).most_common(1)[0][0]
    sample = next(ch for ch in line if ch.ptr == ptr)
    obj = objects[ptr]
    name, bold, italic, _ = pdf_layout._font(api, obj)
    values = [ctypes.c_uint() for _ in range(4)]
    color = (api.FPDFPageObj_GetStrokeColor if api.FPDFTextObj_GetTextRenderMode(obj) == 1
             else api.FPDFPageObj_GetFillColor)
    if not color(obj, *values) or values[3].value < 128:
        raise ValueError("unknown illustrated text color")
    left, top, right, bottom = zip(*(ch.box for ch in line), strict=True)
    text = "".join((" " if ch.space else "") + ch.char for ch in line).strip()
    return Block(text, min(left), min(top), max(right), max(bottom), sample.size, bold,
                 tuple(v.value for v in values[:3]), "left", sample.size * 1.2,
                 sample.baseline, 1, name, italic or sample.slanted, vertical=sample.vertical)


def _rows(api, layer, height, excluded, items=None):
    """Lines of text in reading order. ``items`` receives the index of each line that follows a
    list marker left in the artwork: such a line opens its own paragraph."""
    objects, line = {}, []
    space = marker = False
    count = 0
    for i in range(layer.count_chars()):
        c = chr(api.FPDFText_GetUnicode(layer, i))
        if i in excluded or c in "\r\n":
            if line:
                yield _row(api, line, objects)
                count += 1
                line = []
            marker = marker or (i in excluded and c in "•↘→")
            space = False
            continue
        if c.isspace():
            space = True
            continue
        if c in ("\x02", "\xad"):
            c = "-"
        ch, obj = _letter(api, layer, i, height, c, space)
        objects[ch.ptr] = obj
        if line:
            prev = line[-1]
            gap = prev.box[1] - ch.box[3] if ch.vertical else ch.box[0] - prev.box[2]
            if (ch.vertical != prev.vertical or abs(ch.baseline - prev.baseline) > .5 * max(ch.size, prev.size)
                    or gap > 1.45 * ch.size or gap < -ch.size):
                yield _row(api, line, objects)
                count += 1
                line = []
        if marker and not line and items is not None:
            items.add(count)
        marker = False
        line.append(ch)
        space = False
    if line:
        yield _row(api, line, objects)


def _paragraphs(rows, items=()):
    # A title may be painted twice, offset by a point to make a shadow.
    # Only collapse identical text with near-identical ink bounds.
    unique, starts = [], set()
    for n, row in enumerate(rows):
        if n in items:
            row = replace(row, back=row.x0)  # never slide a list item over its marker
            starts.add(id(row))
        duplicate = next((i for i, old in enumerate(unique) if old.text == row.text
                          and row.vertical == old.vertical
                          and max(abs(a - b) for a, b in zip(row.box, old.box, strict=True))
                          < min(2, row.size * .12)), None)
        if duplicate is None:
            unique.append(row)
        else:
            if id(unique[duplicate]) in starts:
                starts.add(id(row))
            unique[duplicate] = row
    def ended(prev, row):
        """A sentence that stops short of its column although the next word had room: a line of
        its own (one statement per line on a slide), not a paragraph that wraps."""
        if not prev.text.rstrip().endswith((".", "!", "?", ";", "。")) or not row.text[:1].isupper():
            return False
        column = max(other.x1 for other in unique if not other.vertical and abs(other.x0 - row.x0) < .95 * row.size
                     and abs(other.size - row.size) < .35 and other.color == row.color)
        word = row.text.split()[0]
        width = (row.x1 - row.x0) * (len(word) + 1) / max(1, len(row.text))
        # Only a paragraph of one line so far: the right edge of a later line is not kept.
        return prev.lines == 1 and prev.x1 + width < column - .5 * row.size

    blocks = []
    for row in unique:
        if blocks and not row.vertical and id(row) not in starts:
            prev = blocks[-1]
            advance = row.baseline - (prev.baseline + (prev.lines - 1) * prev.leading)
            if (not prev.vertical and not ended(prev, row) and abs(prev.size - row.size) < .35
                    and .9 * row.size <= advance <= 1.45 * row.size
                    and abs(prev.x0 - row.x0) < .95 * row.size and row.color == prev.color
                    and row.bold == prev.bold and len(prev.text) + len(row.text) < 2800
                    and not re.match(r"[•↘→↗–-]|\d+[.)] ", row.text)):
                sep = "" if prev.text.endswith("-") else " "
                merged = replace(prev, text=prev.text + sep + row.text, x0=min(prev.x0, row.x0),
                                 x1=max(prev.x1, row.x1), y1=row.y1, lines=prev.lines + 1,
                                 leading=(row.baseline - prev.baseline) / prev.lines)
                if not any(other is not row and other is not prev and pdf_segments._intersects(merged.box, other.box)
                           for other in unique if other.y0 >= prev.y1):
                    blocks[-1] = merged
                    continue
        blocks.append(row)
    return blocks


def _page(api, layer, width, height, excluded):
    rows, items = [], set()
    for row in _rows(api, layer, height, excluded, items):
        rows.append(row)
        if len(rows) > 800:
            raise ValueError("oversized PDF text layout")
    return Page(width, height, _paragraphs(rows, items), illustrated=True)


def _even(strip, limit):
    """How many leading columns of ``strip`` continue one even surface: each column of a single
    colour, drifting slowly (a gradient), never a jump (the edge of a card, a picture, a rule)."""
    from PIL import ImageChops

    width, height = strip.size
    if width < 1 or height < 1:
        return 0
    means = strip.resize((width, 1), Image.Resampling.BOX)
    spread = ImageChops.difference(strip, means.resize((width, height), Image.Resampling.NEAREST))
    spread = spread.convert("L").point(lambda v: 255 if v > 14 else 0).resize((width, 1), Image.Resampling.BOX)
    colours, uneven = list(means.getdata()), list(spread.getdata())
    first = colours[0]
    for n in range(min(width, limit)):
        colour = colours[n]
        if (uneven[n] or max(abs(a - b) for a, b in zip(colour, colours[max(0, n - 1)], strict=True)) > 5
                or max(abs(a - b) for a, b in zip(colour, first, strict=True)) > 60):
            return n
    return min(width, limit)


def _room(image, page):
    """Give each line of a slide the free room its frame leaves: to the right, below, and on both
    sides of a title centred on the page. Read on the picture, where the text is already gone."""
    sx, sy = image.width / page.width, image.height / page.height
    blocks = []
    for block in page.blocks:
        if block.vertical or block.x1 - block.x0 < 2 or block.y1 - block.y0 < 2:
            blocks.append(block)
            continue
        pad = .12 * block.size
        top, bottom = int((block.y0 + pad) * sy), max(int((block.y0 + pad) * sy) + 1, int((block.y1 - pad) * sy))
        start = min(image.width - 1, int((block.x1 + pad) * sx) + 1)
        right = image.crop((start, top, image.width, bottom))
        inset = .4 * block.size  # the edge found is a frame: keep the text off it
        reach = (start + _even(right, image.width)) / sx - inset
        end = max(1, int((block.x0 - pad) * sx) - 1)
        left = image.crop((0, top, end, bottom)).transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        back = (end - _even(left, image.width)) / sx + inset
        centred = (block.lines == 1 and abs((block.x0 + block.x1) / 2 - page.width / 2) <= 1.5
                   and block.x0 > .08 * page.width)
        if centred:
            # Keep the title on its axis: the same room on both sides.
            room = max(0, min(reach - block.x1, block.x0 - back))
            block = replace(block, align="center", back=block.x0 - room, reach=block.x1 + room)
        else:
            block = replace(block, reach=max(reach, block.x1), back=block.back)
        # Below: as wide as the text itself, down to the first thing drawn there.
        x0, x1 = int((block.x0 + pad) * sx), max(int((block.x0 + pad) * sx) + 1, int((block.x1 - pad) * sx))
        low = min(image.height - 1, int((block.y1 + pad) * sy) + 1)
        under = image.crop((x0, low, x1, image.height)).transpose(Image.Transpose.TRANSPOSE)
        blocks.append(replace(block, drop=max(block.y1, (low + _even(under, image.height)) / sy - .25 * block.size)))
    return replace(page, blocks=blocks)


def _visible_pages(data):
    """A copy is rebuilt at the size a reader shows. Move a crop box, or a media box that
    does not start at the origin, to (0, 0) in a private working copy of the file."""
    from pypdf import PdfWriter, Transformation
    from pypdf.generic import NameObject, RectangleObject

    try:
        reader = PdfReader(io.BytesIO(data), strict=True)
        if reader.is_encrypted or not 1 <= len(reader.pages) <= pdf_layout._MAX_PAGES:
            return data
        boxes = []
        for page in reader.pages:
            media, crop = [float(v) for v in page.mediabox], [float(v) for v in page.cropbox]
            box = (max(media[0], crop[0]), max(media[1], crop[1]), min(media[2], crop[2]), min(media[3], crop[3]))
            if page.rotation or page.user_unit != 1 or not (box[0] < box[2] and box[1] < box[3]):
                return data
            boxes.append(box)
        if all(box[:2] == (0, 0) and page.cropbox == page.mediabox
               for box, page in zip(boxes, reader.pages, strict=True)):
            return data
        writer = PdfWriter(clone_from=reader)
        for page, (x0, y0, x1, y1) in zip(writer.pages, boxes, strict=True):
            page.add_transformation(Transformation().translate(-x0, -y0))
            for name in ("/CropBox", "/TrimBox", "/BleedBox", "/ArtBox"):
                page.pop(name, None)
            page[NameObject("/MediaBox")] = RectangleObject([0, 0, x1 - x0, y1 - y0])
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()
    except Exception:  # noqa: BLE001 - the unchanged file then meets the usual checks
        return data


def prepare(data: bytes, *, check=lambda: None) -> pdf_copy.Copy:
    import pypdfium2 as pdfium
    import pypdfium2.raw as api

    from . import pdf_art_layer, pdf_artwork

    if not isinstance(data, bytes) or len(data) > MAX_ATTACHMENT_BYTES:
        raise ValueError("oversized illustrated PDF")
    original, data = data, _visible_pages(data)
    pages, images, mapping = [], [], {}
    pixels = chars = left = 0
    try:
        try:
            reader = PdfReader(io.BytesIO(data), strict=True)
            if reader.is_encrypted or not 1 <= len(reader.pages) <= pdf_layout._MAX_PAGES:
                raise ValueError("encrypted or oversized PDF")
            pdf_artwork.validate(reader)
        except Exception as exc:
            raise ValueError("invalid illustrated PDF") from exc
        # A long brochure gets a coarser background instead of a refusal: the text is typeset
        # anew at full sharpness, only photographs and drawings lose resolution.
        area = sum(math.ceil(2 * float(p.mediabox.width)) * math.ceil(2 * float(p.mediabox.height)) for p in reader.pages)
        zoom = min(1, math.sqrt(_MAX_PIXELS / max(1, area)))
        if zoom < .55:
            raise ValueError("oversized PDF artwork")
        with pdf_text._LOCK, pdfium.PdfDocument(data) as document:
            if len(document) != len(reader.pages) or api.FPDF_GetSignatureCount(document):
                raise ValueError("inconsistent or signed PDF")
            for i, source in enumerate(reader.pages):
                check()
                with closing(document[i]) as page:
                    w, h = pdf_layout_size(source, page)
                    pixels += math.ceil(2 * zoom * w) * math.ceil(2 * zoom * h)
                    if pixels > 1.02 * _MAX_PIXELS:
                        raise ValueError("oversized PDF artwork")
                    with closing(page.get_textpage()) as layer:
                        count = layer.count_chars()
                        chars += count
                        if count > 20_000 or chars > pdf_layout._MAX_CHARS:
                            raise ValueError("scan or oversized text layer")
                        # A slide that is only a picture, or whose words are part of one, is kept as it is.
                        image, excluded, fixed = pdf_artwork.prepare_page(api, page, layer, i + 1, zoom)
                        left += fixed
                        images.append((w, h, image))
                        layout = _room(image, _page(api, layer, w, h, excluded))
                pdf_segments.zones(layout)
                pages.append(layout)
                for j, block in enumerate(pdf_segments.blocks(layout), 1):
                    mapping[f"p{i + 1}_b{j}"] = block.text
                if len(mapping) > pdf_layout._MAX_BLOCKS:
                    raise ValueError("oversized illustrated layout")
        check()
        if not mapping:
            raise ValueError("scanned PDF or no translatable text")
        return pdf_copy.Copy(pages, pdf_art_layer.build(images), mapping, None if data is original else data,
                             pictured=left, textless=sum(not page.blocks for page in pages))
    finally:
        for _, _, image in images:
            image.close()


def pdf_layout_size(source, page):
    w, h = page.get_size()
    if (source.rotation or source.user_unit != 1 or page.get_rotation() or not 1 <= min(w, h) <= max(w, h) <= 4000
            or page.get_bbox() != (0, 0, w, h) or any(
                abs(float(a) - b) > .01 for box in (source.cropbox, source.mediabox)
                for a, b in zip(box, (0, 0, w, h), strict=True))):
        raise ValueError("unsupported illustrated page geometry")
    return w, h


fit_check = pdf_copy.fit_check
