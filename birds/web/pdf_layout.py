"""Read-only, geometric text extraction for a *separate* translated copy.

No rendering, OCR, form filling, action execution, signature validation or changes to
the input. Coordinates are PDF points from the top left. Order follows the content
stream, so parallel columns never have to be interleaved by their y coordinate.
Signature widgets are excluded from text and marked as protected rectangles. The
caller must not copy their appearances or present a derivative as a signed original.
"""

from __future__ import annotations

import ctypes
import io
import math
import re
from collections import Counter
from dataclasses import dataclass, field, replace

from birds.attachment_limits import MAX_ATTACHMENT_BYTES
from birds.canvas import pdf_text

_MAX_PAGES = 64
_MAX_CHARS = 200_000
_MAX_OBJECTS = 30_000
_MAX_BLOCKS = 5000
_Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class Block:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    size: float
    bold: bool
    color: tuple[int, int, int]
    align: str
    leading: float
    baseline: float
    lines: int
    font: str
    italic: bool
    vertical: bool = False
    # Free, evenly coloured room found around the text in the picture of an illustrated page
    # (pdf_illustrated._room): how far a longer translation may run. None: stay in the source's frame.
    back: float | None = None  # left edge
    reach: float | None = None  # right edge
    drop: float | None = None  # bottom edge

    @property
    def box(self) -> _Box:
        return self.x0, self.y0, self.x1, self.y1


@dataclass(frozen=True)
class Page:
    width: float
    height: float
    blocks: list[Block]
    protected: list[_Box] = field(default_factory=list)
    signatures: list[_Box] = field(default_factory=list)
    illustrated: bool = False


def _annotations(reader):
    """Only passive, already signed widgets. Neither values nor appearances are extracted."""
    from . import pdf_verify

    root = reader.root_object
    fine = pdf_verify.harmless(root)
    names = root.get("/Names")
    if names is not None and not (names.get_object().keys() - {"/Dests"}):
        fine.add("/Names")  # named places in the document, nothing embedded or scripted
    if any(key in root and key not in fine for key in ("/Perms", "/OpenAction", "/AA", "/Names", "/OCProperties", "/AF")):
        raise ValueError("interactive or layered PDF")
    if "/AcroForm" not in root or "/AcroForm" in fine:
        return set()
    form = root["/AcroForm"]
    fields = form["/Fields"]
    if "/XFA" in form or "/CO" in form or not 1 <= len(fields) <= 16:
        raise ValueError("unsupported PDF form")
    signatures = set()
    for ref in fields:
        obj = ref.get_object()
        if (obj.get("/FT") != "/Sig" or obj.get("/Subtype") != "/Widget"
                or any(k in obj for k in ("/Kids", "/AA", "/A", "/Parent"))
                or "/V" not in obj or obj["/V"].get("/Type") != "/Sig"
                or "/ByteRange" not in obj["/V"] or "/Contents" not in obj["/V"]):
            raise ValueError("unsupported PDF field")
        signatures.add((ref.idnum, ref.generation))
    return signatures


def _bounds(box, width, height):
    x0, bottom, x1, top = map(float, box)
    if not (0 <= x0 < x1 <= width and 0 <= bottom < top <= height):
        raise ValueError("invalid or clipped PDF geometry")
    return x0, height - top, x1, height - bottom


def _font(api, obj):
    font = api.FPDFTextObj_GetFont(obj)
    name = ctypes.create_string_buffer(256)
    get_name = getattr(api, "FPDFFont_GetBaseFontName", None) or api.FPDFFont_GetFontName
    if not font or not 1 < get_name(font, name, len(name)) <= len(name):
        raise ValueError("unsupported PDF font")
    family = name.value.decode("utf-8")
    flags = api.FPDFFont_GetFlags(font)
    bold = api.FPDFFont_GetWeight(font) >= 600 or bool(re.search("bold|black|demi", family, re.I))
    italic = bool(flags & 64 or re.search("italic|oblique", family, re.I))
    return family, bold, italic, bool(flags & 4)


def _ink_box(api, layer, obj, box, text, width):
    """Some word processors emit a final space extending outside the sheet.
    Accept only when the page text layer proves that all non-space ink fits.
    """
    if box[2] <= width or not text.endswith((" ", "\xa0")):
        return box
    ptr = ctypes.cast(obj, ctypes.c_void_p).value
    letters, right = [], box[0]
    for i in range(layer.count_chars()):
        if ctypes.cast(api.FPDFText_GetTextObject(layer, i), ctypes.c_void_p).value != ptr:
            continue
        ch = chr(api.FPDFText_GetUnicode(layer, i))
        if not ch.isspace():
            letters.append(ch)
            x0, _, x1, _ = layer.get_charbox(i)
            if not 0 <= x0 <= x1 <= width:
                return box
            right = max(right, x1)
    if "".join(letters) != "".join(text.split()):
        return box
    return box[0], box[1], right, box[3]


def _web_link(obj):
    action = obj.get("/A")
    if obj.get("/Subtype") != "/Link" or action is None or any(
        k in obj for k in ("/AA", "/AP", "/Dest", "/FS", "/OC", "/Popup", "/RichMediaContent")
    ):
        return False
    action = action.get_object()
    return (set(action) <= {"/Type", "/S", "/URI", "/IsMap"} and action.get("/S") == "/URI"
            and re.match(r"https?://", str(action.get("/URI", "")), re.I))


def _read(api, page, width, height, count, protected, available, *, plain=False, rules=None):
    out = []
    chars = pixels = horizontal = vertical = 0
    layer = page.get_textpage()
    try:
        if not 1 <= layer.count_chars() <= 20_000:
            raise ValueError("scan or oversized text layer")
        for index in range(count):
            obj = api.FPDFPage_GetObject(page, index)
            kind = api.FPDFPageObj_GetType(obj)
            bounds = [ctypes.c_float() for _ in range(4)]
            if not api.FPDFPageObj_GetBounds(obj, *bounds):
                raise ValueError("invalid PDF object")
            box = tuple(x.value for x in bounds)
            if not all(map(math.isfinite, box)):
                raise ValueError("invalid PDF geometry")
            if kind == api.FPDF_PAGEOBJ_PATH:
                w, h = box[2] - box[0], box[3] - box[1]
                horizontal += w >= 30 and h < 3
                vertical += h >= 30 and w < 3
                if rules is not None and h >= 30 and 0 < w < 3:
                    # Do not let a longer sentence run through a callout border.
                    left, top, right, bottom = _bounds(box, width, height)
                    rules.append((max(0, left - 3), top, min(width, right + 3), bottom))
                if horizontal >= 3 and vertical >= 3:
                    raise ValueError("unsupported PDF grid")
                continue
            if kind == api.FPDF_PAGEOBJ_IMAGE:
                w, h = ctypes.c_uint(), ctypes.c_uint()
                if not api.FPDFImageObj_GetImagePixelSize(obj, w, h):
                    raise ValueError("invalid PDF image")
                pixels += w.value * h.value
                if pixels > 24_000_000 or (box[2] - box[0]) * (box[3] - box[1]) > width * height / 2:
                    raise ValueError("scan or oversized PDF image")
                continue
            if kind != api.FPDF_PAGEOBJ_TEXT:
                raise ValueError("unsupported PDF form or graphical object")
            length = api.FPDFTextObj_GetText(obj, layer, None, 0)
            if length % 2 or not 2 <= length <= 8194:
                raise ValueError("unsupported PDF text length")
            buf = (api.FPDF_WCHAR * (length // 2))()
            if api.FPDFTextObj_GetText(obj, layer, buf, length) != length:
                raise ValueError("inconsistent PDF text length")
            text = bytes(buf)[:-2].decode("utf-16-le")
            chars += len(text)
            if chars > available:
                raise ValueError("too much PDF text")
            if not text.strip():
                continue
            # PDFium signals a discretionary line-end hyphen with U+0002.
            if "\ufffd" in text or any(not (c.isprintable() or c in "\x02\xa0\xad\u202f") for c in text):
                raise ValueError("unreadable PDF text")
            m, size = api.FS_MATRIX(), ctypes.c_float()
            rgba = [ctypes.c_uint() for _ in range(4)]
            if (not api.FPDFPageObj_GetMatrix(obj, m) or not api.FPDFTextObj_GetFontSize(obj, size)
                    or not all(math.isfinite(v) for v in (m.a, m.b, m.c, m.d, m.e, m.f))
                    or not api.FPDFPageObj_GetFillColor(obj, *rgba) or rgba[-1].value != 255
                    or api.FPDFTextObj_GetTextRenderMode(obj) != 0 or m.a <= 0 or abs(m.b) > .001 or abs(m.c) > .001
                    or not 2 <= size.value * m.d <= 180 or not 0 <= m.f <= height):
                raise ValueError("unsupported PDF text orientation, visibility or size")
            family, bold, italic, symbolic = _font(api, obj)
            if plain:
                box = _ink_box(api, layer, obj, box, text, width)
            coords = _bounds(box, width, height)
            scale = size.value * m.d
            if (symbolic and len(text.strip()) == 1 and scale >= 20) or coords[3] - coords[1] > 2 * scale:
                # A single symbolic glyph or a barcode should be preserved as artwork.
                protected.append(coords)
            out.append(Block(text, *coords, scale, bold, tuple(v.value for v in rgba[:3]),
                             "left", scale * 1.2, height - m.f, 1, family, italic))
    finally:
        layer.close()
    if not out or (pixels and chars < 40):
        raise ValueError("scanned PDF page")
    return out, chars


def _same_style(a, b):
    return (a.font == b.font and a.bold == b.bold and a.italic == b.italic and a.color == b.color
            and abs(a.size - b.size) < .1)


def _union(a, b, text):
    return replace(a, text=text, x0=min(a.x0, b.x0), y0=min(a.y0, b.y0),
                   x1=max(a.x1, b.x1), y1=max(a.y1, b.y1))


def _group(spans, width, *, plain=False):
    lines = []
    for span in spans:
        if lines:
            prev = lines[-1]
            gap = span.x0 - prev.x1
            if (_same_style(prev, span) and abs(prev.baseline - span.baseline) < .5
                    and -.2 * span.size <= gap <= .7 * span.size):
                space = " " if gap > .21 * span.size else ""
                lines[-1] = _union(prev, span, prev.text + space + span.text)
                continue
        lines.append(span)
    if len(lines) > 400 or (len(lines) >= 12 and sum(len(s.text.strip()) < 4 for s in lines) > len(lines) * .75):
        raise ValueError("fragmented PDF text")
    # A borderless numerical grid can masquerade as multi-column prose. Do not
    # detach its values from their headings or discard the cells individually.
    numeric = Counter(round(s.baseline) for s in lines if re.fullmatch(r"[\d.,%+−$€£()\s-]+", s.text))
    if sum(count >= 2 for count in numeric.values()) >= 3:
        raise ValueError("unsupported PDF table")
    blocks = []
    for line in lines:
        text = " ".join(line.text.split())
        center = abs(line.x0 + line.x1 - width) < 6 and line.x0 > .18 * width
        align = "center" if center else "right" if line.x0 > .68 * width else "left"
        if blocks:
            prev = blocks[-1]
            # Do not let a heading, list item or another column become the end of a paragraph.
            advance = (line.baseline - prev.baseline) / prev.lines
            same_left = abs(line.x0 - prev.x0) < 2 or 0 < prev.x0 - line.x0 < 1.65 * line.size
            continuation = (same_left and prev.x1 - prev.x0 > 14 * line.size and
                            not re.match(r"^(?:[«“]?(?:\d{1,3}[.)]|[^\W\d_]{1,3}\))\s|[•▪])", text))
            if (_same_style(prev, line) and continuation and prev.lines < 30 and len(prev.text) + len(text) < 5000
                    and .9 * line.size <= advance <= (1.55 if plain else 1.47) * line.size and line.y0 >= prev.y1 - .5
                    and (prev.lines == 1 or abs(prev.baseline + prev.leading * prev.lines - line.baseline) < 1.5)):
                joined = prev.text[:-1] + text if prev.text.endswith(("\x02", "\xad")) else prev.text + " " + text
                blocks[-1] = replace(_union(prev, line, joined), lines=prev.lines + 1, leading=advance)
                continue
        blocks.append(replace(line, text=text, align=align))
    return [replace(b, text=b.text.replace("\x02", "-").replace("\xad", "-")) for b in blocks]


def _prose(spans, number, height):
    # Rejoin text runs split for tracking, hyperlinks or inline emphasis.
    # A bullet, a gutter or a separate column must stay a separate block.
    runs = []
    for span in spans:
        if (span.color == (255, 255, 255) and span.text.strip() == str(number)
                and (span.y0 > .95 * height or span.y1 < .05 * height)):
            continue
        if runs:
            prev = runs[-1]
            gap = (span.x0 - prev.x1) / prev.size
            if (abs(prev.baseline - span.baseline) < .6 and -.15 < gap < 1.05
                    and abs(prev.size - span.size) <= .2 * prev.size and prev.text.strip() not in ("•", "▪")):
                space = " " if gap > .21 or prev.text.endswith(" ") else ""
                label = prev.text.rstrip() + space + span.text
                merged = _union(prev, span, label)
                if span.x1 - span.x0 > prev.x1 - prev.x0:
                    merged = replace(merged, bold=span.bold, italic=span.italic, color=span.color)
                runs[-1] = merged
                continue
        runs.append(span)
    # Subset prefixes vary even on consecutive lines set in the same face.
    return [replace(b, font=re.sub(r"^[A-Z]{6}\+", "", b.font)) for b in runs]


def _extract(data, *, plain=False):
    import pypdfium2 as pdfium
    import pypdfium2.raw as api
    from pypdf import PdfReader

    from . import pdf_verify

    source = PdfReader(io.BytesIO(data), strict=True)
    if source.is_encrypted or not 1 <= len(source.pages) <= _MAX_PAGES:
        raise ValueError("encrypted or oversized PDF")
    signatures = _annotations(source)
    if plain and signatures:
        raise ValueError("signed document requires signature handling")
    pages = []
    objects = chars = blocks = output = 0
    with pdfium.PdfDocument(data) as document:
        if len(document) != len(source.pages):
            raise ValueError("inconsistent PDF page count")
        for i, original in enumerate(source.pages):
            if original.rotation or "/AA" in original or original.get("/UserUnit", 1) != 1:
                raise ValueError("unsupported page transform or action")
            view = document[i]
            try:
                width, height = view.get_size()
                if (not 1 <= width <= 4000 or not 1 <= height <= 4000
                        or view.get_bbox() != (0, 0, width, height)):
                    raise ValueError("unsupported PDF page geometry")
                widgets = []
                annots = original["/Annots"] if "/Annots" in original else []
                if len(annots) > (256 if plain else 16) or len(annots) != api.FPDFPage_GetAnnotCount(view):
                    raise ValueError("unsupported PDF annotations")
                for ref in annots:
                    if plain and (_web_link(ref.get_object()) or pdf_verify._link(ref)):
                        continue  # never open or transfer its target
                    key = ref.idnum, ref.generation
                    if key not in signatures:
                        raise ValueError("unsupported PDF annotation")
                    signatures.remove(key)
                    widgets.append(_bounds(ref.get_object()["/Rect"], width, height))
                protected = list(widgets)
                count = api.FPDFPage_CountObjects(view)
                objects += count
                if not 1 <= count <= 6000 or objects > _MAX_OBJECTS:
                    raise ValueError("unsupported PDF complexity")
                rules = [] if plain else None
                spans, n = _read(api, view, width, height, count, protected, _MAX_CHARS - chars,
                                 plain=plain, rules=rules)
                if plain:
                    spans = _prose(spans, i + 1, height)
                    if protected or not spans:
                        raise ValueError("unsupported nontext PDF symbols")
                    protected.extend(rules)
                chars += n
                grouped = _group(spans, width, plain=plain)
                blocks += len(grouped)
                output += sum(len(block.text) for block in grouped)
                if blocks > _MAX_BLOCKS or output > _MAX_CHARS:
                    raise ValueError("too much PDF content")
                pages.append(Page(width, height, grouped, protected, widgets))
            finally:
                view.close()
    if signatures:
        raise ValueError("unlocated signature fields")
    return pages


def extract(data: bytes, *, plain=False) -> list[Page]:
    """Extract native text and geometry, or raise ValueError without producing partial output."""
    if not isinstance(data, bytes) or len(data) > MAX_ATTACHMENT_BYTES or not data.startswith(b"%PDF-"):
        raise ValueError("invalid or oversized PDF")
    with pdf_text._LOCK:
        try:
            return _extract(data, plain=plain)
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("malformed PDF or unsupported layout") from exc
